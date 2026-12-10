"""Embedding models. sentence-transformers is imported lazily so the app starts without it."""

from abc import ABC, abstractmethod
from typing import List

import numpy as np


class EmbeddingError(RuntimeError):
    pass


class Embedder(ABC):
    name: str = ''

    @abstractmethod
    def embed(self, texts: List[str]) -> np.ndarray:
        """Return an (n, dim) float32 array of L2-normalised vectors."""


class SentenceTransformerEmbedder(Embedder):
    def __init__(self, model_name: str, batch_size: int = 64):
        self.name = model_name
        self.batch_size = batch_size
        self._model = None

    def _load(self):
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:
                raise EmbeddingError(f'sentence-transformers is not installed: {exc}')
            try:
                self._model = SentenceTransformer(self.name)
            except Exception as exc:
                raise EmbeddingError(
                    f"Could not load embedding model '{self.name}' (first run needs internet "
                    f'to download it): {exc}')
        return self._model

    def embed(self, texts: List[str]) -> np.ndarray:
        model = self._load()
        vecs = model.encode(texts, batch_size=self.batch_size, normalize_embeddings=True,
                            convert_to_numpy=True, show_progress_bar=False)
        return np.ascontiguousarray(vecs, dtype='float32')
