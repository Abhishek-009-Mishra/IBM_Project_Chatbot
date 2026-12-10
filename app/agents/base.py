"""Shared building blocks for all agents."""

import logging
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional

from app.llm.base import LLMProvider, LLMResponse, Message, ProviderError
from app.rag.embeddings import EmbeddingError
from app.rag.service import RAGService, RetrievalResult
from app.services.progress_service import ProgressStore

logger = logging.getLogger(__name__)

TEXTBOOK_KINDS = ['ncert', 'reference']


@dataclass
class Services:
    """Reusable services shared by every agent (one model config, one index, one DB)."""
    llm: LLMProvider
    rag: RAGService
    progress: ProgressStore
    config: Mapping[str, Any]


class AgentError(Exception):
    def __init__(self, message: str, status: int = 400, provider: Optional[str] = None):
        super().__init__(message)
        self.message, self.status, self.provider = message, status, provider


def strip_markdown(text: str) -> str:
    """Safety net: the UI renders plain text."""
    if not text:
        return text
    text = re.sub(r'```[a-zA-Z]*\n?', '', text)
    text = re.sub(r'\*\*(.+?)\*\*', r'\1', text)
    text = re.sub(r'(?<!\*)\*(?!\*)(?=\S)(.+?)(?<=\S)\*(?!\*)', r'\1', text)
    text = re.sub(r'^#{1,6}\s+', '', text, flags=re.MULTILINE)
    text = re.sub(r'`([^`\n]+)`', r'\1', text)
    return text.strip()


def extract_topic(query: str) -> str:
    """Pull the topic out of requests like 'quiz me on thermodynamics'."""
    q = query.strip().rstrip('?.! ')
    m = re.search(r'\b(?:on|about|for|of|regarding)\s+(.+)$', q, re.I)
    topic = m.group(1) if m else q
    topic = re.sub(r'\b(please|quiz|mcqs?|questions?|revision|notes|flash ?cards?|me|test)\b', ' ', topic, flags=re.I)
    return re.sub(r'\s+', ' ', topic).strip() or q


class BaseAgent:
    name = 'base'
    description = ''

    def __init__(self, services: Services):
        self.s = services

    # standard result envelope used by every agent and by the UI
    def result(self, text: str, **extra) -> Dict:
        out = {'agent': self.name, 'text': text, 'sources': [], 'provider': None, 'model': None,
               'error': None, 'data': None}
        out.update(extra)
        return out

    def with_llm(self, resp: LLMResponse, text: str, **extra) -> Dict:
        return self.result(text, provider=resp.provider, model=resp.model, **extra)

    def error_result(self, message: str, **extra) -> Dict:
        return self.result(message, error=message, **extra)

    def call_llm(self, messages: List[Message], **kw) -> LLMResponse:
        try:
            return self.s.llm.generate(messages, **kw)
        except ProviderError as exc:
            raise AgentError(f'Model unavailable ({exc.provider}): {exc.message}', 503, exc.provider)

    def retrieve(self, query: str, subject: Optional[str], kinds: List[str],
                 top_k: Optional[int] = None) -> RetrievalResult:
        try:
            return self.s.rag.retrieve(query, subject, kinds, top_k)
        except EmbeddingError as exc:
            raise AgentError(f'Retrieval unavailable: {exc}', 503)

    def run(self, state: Dict) -> Dict:  # pragma: no cover - overridden
        raise NotImplementedError
