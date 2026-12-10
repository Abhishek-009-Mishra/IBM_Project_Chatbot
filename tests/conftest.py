"""Test fixtures.

IMPORTANT: these tests use a FAKE LLM provider and a FAKE hashing embedder. They verify
the application logic (routing, parsing, retrieval filtering, persistence, HTTP behaviour).
They do NOT verify real model output quality, real sentence-transformers embeddings, or any
network API (Groq / watsonx.ai). Use scripts/verify_provider.py for a real provider check.
"""

import hashlib
import re
from typing import Callable, List

import numpy as np
import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app import create_app
from app.config import AppConfig
from app.llm.base import LLMProvider, LLMResponse
from app.rag.embeddings import Embedder


class HashingEmbedder(Embedder):
    """Deterministic bag-of-words embedder (TEST ONLY)."""
    name = 'test-hashing-embedder'

    def embed(self, texts: List[str]) -> np.ndarray:
        out = np.zeros((len(texts), 256), dtype='float32')
        for i, t in enumerate(texts):
            for w in re.findall(r'[a-z0-9]+', t.lower()):
                out[i, int(hashlib.md5(w.encode()).hexdigest(), 16) % 256] += 1.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        norms[norms == 0] = 1
        return out / norms


class FakeProvider(LLMProvider):
    name = 'fake'
    model = 'fake-model-1'

    def __init__(self, responder: Callable = None, configured: bool = True):
        self.responder = responder or (lambda messages: 'Fake answer [S1].')
        self.configured = configured
        self.calls = []

    def is_configured(self):
        return self.configured

    def generate(self, messages, temperature=None, max_tokens=None):
        from app.llm.base import ProviderError
        if not self.configured:
            raise ProviderError(self.name, 'fake provider not configured')
        self.calls.append(messages)
        return LLMResponse(text=self.responder(messages), provider=self.name, model=self.model)


def make_pdf(path, pages: List[str], header: str = 'RUNNING HEADER TEXT'):
    c = canvas.Canvas(str(path), pagesize=A4)
    for i, body in enumerate(pages, 1):
        c.setFont('Helvetica', 9)
        c.drawString(72, 800, header)
        c.setFont('Helvetica', 11)
        y = 760
        for line in body.split('\n'):
            c.drawString(72, y, line)
            y -= 16
        c.drawString(300, 40, str(i))
        c.showPage()
    c.save()


BIO = ['Photosynthesis is the process by which green plants convert light energy into chemical energy.\n'
       'Chlorophyll in the chloroplast absorbs sunlight. Oxygen is released during the light reaction.\n'
       'The Calvin cycle fixes carbon dioxide into sugar in the stroma of the chloroplast.',
       'Mitosis is a type of cell division that produces two identical daughter cells with the same chromosome number.\n'
       'The stages of mitosis are prophase, metaphase, anaphase and telophase in that order.',
       'Meiosis is reduction division that produces four haploid gametes and involves crossing over in prophase one.'] \
      + [f'Filler paragraph number {i} about ecology and biodiversity in forest ecosystems and food chains.' for i in range(4)]
PHY = ["Newton's second law states that force equals mass times acceleration, F = m a, for a body of constant mass.\n"
       'The unit of force is the newton and momentum is the product of mass and velocity.',
       'Thermodynamics first law states that heat supplied equals change in internal energy plus work done by the gas.'] \
      + [f'Filler paragraph {i} about optics, lenses and refraction of light through a glass prism.' for i in range(5)]
PYQ = ['NEET 2019 Question 12. Which of the following organelles is the site of photosynthesis in plant cells? '
       '(1) Mitochondria (2) Chloroplast (3) Ribosome (4) Golgi apparatus'] + \
      [f'NEET 2019 question paper page {i} about various topics in chemistry and physics.' for i in range(6)]


@pytest.fixture
def pdfs(tmp_path):
    make_pdf(tmp_path / 'bio.pdf', BIO)
    make_pdf(tmp_path / 'phy.pdf', PHY, header='PHYSICS HEADER')
    make_pdf(tmp_path / 'pyq.pdf', PYQ, header='NEET QUESTION PAPER')
    return tmp_path


@pytest.fixture
def make_app(tmp_path):
    def _make(provider=None, **overrides):
        attrs = {k: getattr(AppConfig, k) for k in dir(AppConfig) if k.isupper()}
        attrs.update(BOOKS_FOLDER=str(tmp_path / 'books'), DATA_FOLDER=str(tmp_path / 'data'),
                     DB_PATH=str(tmp_path / 'data' / 'test.db'), VECTOR_DIR=str(tmp_path / 'data' / 'vec'),
                     TESTING=True, RETRIEVAL_MIN_SCORE=0.05, SECRET_KEY='test', ADMIN_TOKEN=None,
                     LLM_PROVIDER='none')
        attrs.update(overrides)
        cfg = type('TestConfig', (), attrs)
        return create_app(cfg, llm_provider=provider, embedder=HashingEmbedder())
    return _make


@pytest.fixture
def indexed_app(make_app, pdfs):
    """App with bio (ncert), physics (ncert) and a PYQ paper, indexed."""
    from werkzeug.datastructures import FileStorage
    app = make_app(FakeProvider())
    lib = app.rag.library
    for fname, subj, kind, title in [('bio.pdf', 'biology', 'ncert', 'NCERT Biology XI'),
                                     ('phy.pdf', 'physics', 'ncert', 'NCERT Physics XI'),
                                     ('pyq.pdf', 'biology', 'pyq', 'NEET 2019 Paper')]:
        with open(pdfs / fname, 'rb') as f:
            lib.add_pdf(FileStorage(f, filename=fname), subj, kind, title)
    app.rag.rebuild()
    return app
