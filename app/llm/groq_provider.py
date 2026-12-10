"""Groq provider - development fallback (used only when LLM_PROVIDER=groq)."""

import logging
from typing import List, Optional

from app.llm.base import LLMProvider, LLMResponse, Message, ProviderError

logger = logging.getLogger(__name__)


class GroqProvider(LLMProvider):
    name = 'groq'

    def __init__(self, api_key: Optional[str], model: str, temperature: float = 0.2,
                 max_tokens: int = 2048):
        self.api_key = api_key
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self._client = None

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def missing_settings(self) -> List[str]:
        return [] if self.api_key else ['GROQ_API_KEY']

    def _get_client(self):
        if self._client is None:
            try:
                import groq
            except ImportError as exc:
                raise ProviderError(self.name, f'The groq package is not installed: {exc}')
            self._client = groq.Groq(api_key=self.api_key)
        return self._client

    def generate(self, messages: List[Message], temperature: Optional[float] = None,
                 max_tokens: Optional[int] = None) -> LLMResponse:
        if not self.is_configured():
            raise ProviderError(self.name, 'GROQ_API_KEY is not set.')
        client = self._get_client()
        try:
            resp = client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=self.temperature if temperature is None else temperature,
                max_tokens=max_tokens or self.max_tokens,
            )
        except Exception as exc:
            logger.error('Groq call failed: %s', exc)
            raise ProviderError(self.name, f'Groq request failed: {exc}')
        usage = getattr(resp, 'usage', None)
        text = (resp.choices[0].message.content or '').strip()
        return LLMResponse(
            text=text, provider=self.name, model=self.model,
            prompt_tokens=getattr(usage, 'prompt_tokens', 0) or 0,
            completion_tokens=getattr(usage, 'completion_tokens', 0) or 0,
        )
