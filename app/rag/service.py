"""RAGService: library + embeddings + FAISS + retrieval, with background rebuild."""

import logging
import threading
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from app.rag.embeddings import Embedder, EmbeddingError, SentenceTransformerEmbedder
from app.rag.ingest import chunk_pages, extract_pages
from app.rag.library import Library
from app.rag.store import VectorStore

logger = logging.getLogger(__name__)


@dataclass
class RetrievalResult:
    chunks: List[Dict] = field(default_factory=list)

    @property
    def found(self) -> bool:
        return bool(self.chunks)

    def as_context_text(self) -> str:
        parts = []
        for i, c in enumerate(self.chunks, 1):
            parts.append(f"[Source {i} | {c['title']}, page {c['page']}]\n{c['text'].strip()}")
        return '\n\n'.join(parts)

    def as_sources(self, excerpt_chars: int = 320) -> List[Dict]:
        """Citations built only from index metadata (never from model output)."""
        seen, out = set(), []
        for c in self.chunks:
            key = (c['source_file'], c['page'])
            if key in seen:
                continue
            seen.add(key)
            out.append({
                'title': c['title'], 'subject': c['subject'], 'kind': c['kind'],
                'file': c['source_file'], 'page': c['page'], 'page_label': c.get('page_label'),
                'score': round(c.get('score', 0.0), 3),
                'excerpt': c['text'][:excerpt_chars] + ('…' if len(c['text']) > excerpt_chars else ''),
            })
        return out


class RAGService:
    def __init__(self, config, embedder: Optional[Embedder] = None):
        self.config = config
        self.library = Library(config['BOOKS_FOLDER'], config['DATA_FOLDER'],
                               config['SUBJECTS'], config['DOC_KINDS'])
        self.store = VectorStore(config['VECTOR_DIR'])
        self._embedder = embedder
        self._build_lock = threading.Lock()
        self.build_state: Dict = {'status': 'idle', 'message': '', 'warnings': []}
        self.store.load()

    # ── embedder (lazy: the app starts without sentence-transformers or internet) ──
    @property
    def embedder(self) -> Embedder:
        if self._embedder is None:
            self._embedder = SentenceTransformerEmbedder(
                self.config['EMBEDDING_MODEL'], self.config['EMBEDDING_BATCH_SIZE'])
        return self._embedder

    # ── status ──
    @property
    def is_ready(self) -> bool:
        return self.store.is_ready

    def status(self) -> Dict:
        docs = self.library.list_documents()
        meta = self.store.meta
        return {
            'index_ready': self.is_ready, 'num_chunks': self.store.num_chunks,
            'embedding_model': meta.get('embedding_model'), 'built_at': meta.get('built_at'),
            'documents': len(docs),
            'kinds_available': sorted({d['kind'] for d in docs}),
            'stale_model': bool(meta.get('embedding_model') and
                                meta['embedding_model'] != self.embedder_name()),
            'build': dict(self.build_state),
        }

    def embedder_name(self) -> str:
        return self._embedder.name if self._embedder else self.config['EMBEDDING_MODEL']

    # ── building ──
    def rebuild(self, progress: Optional[Callable[[str], None]] = None) -> Dict:
        """Re-extract every PDF in the library and rebuild the FAISS index (blocking)."""
        if not self._build_lock.acquire(blocking=False):
            raise RuntimeError('A rebuild is already running.')
        try:
            say = progress or (lambda m: None)
            warnings: List[str] = []
            docs = self.library.list_documents()
            if not docs:
                raise ValueError('The library is empty. Upload at least one PDF first.')
            all_chunks: List[Dict] = []
            per_doc: Dict[str, Dict] = {}
            for d in docs:
                say(f"Reading {d['title']} ({d['subject']}/{d['kind']})…")
                try:
                    pages, warns = extract_pages(self.library.path_of(d))
                except Exception as exc:
                    warns, pages = [f'Could not read file: {exc}'], []
                warnings += [f"{d['title']}: {w}" for w in warns]
                meta = {'subject': d['subject'], 'kind': d['kind'], 'title': d['title'],
                        'source_file': d['filename']}
                chunks = chunk_pages(pages, meta, self.config['CHUNK_SIZE_CHARS'],
                                     self.config['CHUNK_OVERLAP_CHARS'])
                per_doc[d['id']] = {'pages': len(pages), 'chunks': len(chunks)}
                all_chunks += chunks
            if not all_chunks:
                raise ValueError('No extractable text in any PDF (scanned PDFs need OCR first).')
            say(f'Embedding {len(all_chunks)} chunks…')
            self.store.build(all_chunks, self.embedder, self.config['EMBEDDING_BATCH_SIZE'], say,
                             extra_meta={'documents': len(docs)})
            for d in docs:
                info = per_doc[d['id']]
                self.library.update(d['id'], indexed=info['chunks'] > 0, pages=info['pages'],
                                    chunks=info['chunks'])
            return {'chunks': len(all_chunks), 'documents': len(docs), 'warnings': warnings}
        finally:
            self._build_lock.release()

    def rebuild_async(self) -> bool:
        """Start a background rebuild. Returns False if one is already running."""
        if self.build_state.get('status') == 'building':
            return False
        self.build_state = {'status': 'building', 'message': 'Starting…', 'warnings': []}

        def run():
            try:
                out = self.rebuild(lambda m: self.build_state.update(message=m))
                self.build_state = {'status': 'done', 'message': f"Indexed {out['chunks']} chunks "
                                    f"from {out['documents']} document(s).", 'warnings': out['warnings']}
            except Exception as exc:
                logger.exception('Index rebuild failed')
                self.build_state = {'status': 'error', 'message': str(exc), 'warnings': []}

        threading.Thread(target=run, daemon=True).start()
        return True

    # ── retrieval ──
    def retrieve(self, query: str, subject: Optional[str] = None, kinds: Optional[List[str]] = None,
                 top_k: Optional[int] = None) -> RetrievalResult:
        """Raises EmbeddingError if the embedding model cannot be loaded."""
        if not self.is_ready:
            return RetrievalResult()
        subject = subject if subject in self.config['SUBJECTS'] else None
        qvec = self.embedder.embed([query])[0]
        hits = self.store.search(qvec, top_k or self.config['RETRIEVAL_TOP_K'], subject, kinds)
        min_score = self.config['RETRIEVAL_MIN_SCORE']
        return RetrievalResult([h for h in hits if h['score'] >= min_score])
