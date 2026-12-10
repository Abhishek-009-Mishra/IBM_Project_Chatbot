"""FAISS vector store with a JSON metadata sidecar (no pickle)."""

import json
import logging
import os
import threading
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

import numpy as np

from app.rag.embeddings import Embedder

logger = logging.getLogger(__name__)


class VectorStore:
    def __init__(self, directory: str):
        self.dir = directory
        self._index = None
        self._chunks: List[Dict] = []
        self._meta: Dict = {}
        self._lock = threading.RLock()

    @property
    def index_path(self):
        return os.path.join(self.dir, 'index.faiss')

    @property
    def chunks_path(self):
        return os.path.join(self.dir, 'chunks.json')

    @property
    def meta_path(self):
        return os.path.join(self.dir, 'meta.json')

    @property
    def is_ready(self) -> bool:
        return self._index is not None and bool(self._chunks)

    @property
    def meta(self) -> Dict:
        return dict(self._meta)

    @property
    def num_chunks(self) -> int:
        return len(self._chunks)

    def load(self) -> bool:
        import faiss
        with self._lock:
            if not (os.path.exists(self.index_path) and os.path.exists(self.chunks_path)):
                return False
            try:
                index = faiss.read_index(self.index_path)
                with open(self.chunks_path, encoding='utf-8') as f:
                    chunks = json.load(f)
                meta = {}
                if os.path.exists(self.meta_path):
                    with open(self.meta_path, encoding='utf-8') as f:
                        meta = json.load(f)
            except Exception as exc:
                logger.error('Failed to load vector store: %s', exc)
                return False
            if index.ntotal != len(chunks):
                logger.error('Vector store is inconsistent (%d vectors vs %d chunks); rebuild it.',
                             index.ntotal, len(chunks))
                return False
            self._index, self._chunks, self._meta = index, chunks, meta
            return True

    def build(self, chunks: List[Dict], embedder: Embedder, batch_size: int = 64,
              progress: Optional[Callable[[str], None]] = None, extra_meta: Optional[Dict] = None) -> None:
        import faiss
        if not chunks:
            raise ValueError('No chunks to index.')
        vecs = []
        for start in range(0, len(chunks), batch_size):
            batch = chunks[start:start + batch_size]
            vecs.append(embedder.embed([c['text'] for c in batch]))
            if progress:
                progress(f'Embedded {min(start + batch_size, len(chunks))}/{len(chunks)} chunks')
        matrix = np.ascontiguousarray(np.vstack(vecs), dtype='float32')
        index = faiss.IndexFlatIP(matrix.shape[1])   # inner product == cosine on normalised vectors
        index.add(matrix)

        os.makedirs(self.dir, exist_ok=True)
        meta = {
            'embedding_model': embedder.name, 'dim': int(matrix.shape[1]),
            'num_chunks': len(chunks),
            'built_at': datetime.now(timezone.utc).isoformat(), **(extra_meta or {}),
        }
        tmp_idx, tmp_chunks, tmp_meta = (p + '.tmp' for p in (self.index_path, self.chunks_path, self.meta_path))
        faiss.write_index(index, tmp_idx)
        with open(tmp_chunks, 'w', encoding='utf-8') as f:
            json.dump(chunks, f, ensure_ascii=False)
        with open(tmp_meta, 'w', encoding='utf-8') as f:
            json.dump(meta, f, indent=2)
        os.replace(tmp_idx, self.index_path)
        os.replace(tmp_chunks, self.chunks_path)
        os.replace(tmp_meta, self.meta_path)
        with self._lock:
            self._index, self._chunks, self._meta = index, chunks, meta

    def clear(self) -> None:
        with self._lock:
            self._index, self._chunks, self._meta = None, [], {}
            for p in (self.index_path, self.chunks_path, self.meta_path):
                if os.path.exists(p):
                    os.remove(p)

    def search(self, qvec: np.ndarray, k: int, subject: Optional[str] = None,
               kinds: Optional[List[str]] = None) -> List[Dict]:
        with self._lock:
            if not self.is_ready:
                return []
            total = self._index.ntotal
            fetch = total if total <= 3000 else min(total, max(k * 25, 200))
            scores, ids = self._index.search(np.asarray(qvec, dtype='float32').reshape(1, -1), fetch)
            results = []
            for score, idx in zip(scores[0], ids[0]):
                if idx < 0:
                    continue
                c = self._chunks[idx]
                if subject and c.get('subject') != subject:
                    continue
                if kinds and c.get('kind') not in kinds:
                    continue
                results.append({**c, 'score': float(score)})
                if len(results) >= k:
                    break
            return results
