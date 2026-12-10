"""Provider abstraction. Every response says which model produced it."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, List, Optional

Message = Dict[str, str]  # {"role": "system"|"user"|"assistant", "content": "..."}


class ProviderError(Exception):
    """Raised when the selected provider cannot produce a response.

    The app reports this error as-is. It never retries on another provider.
    """

    def __init__(self, provider: str, message: str):
        super().__init__(message)
        self.provider = provider
        self.message = message


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


class LLMProvider(ABC):
    name: str = 'base'
    model: str = ''

    @abstractmethod
    def is_configured(self) -> bool: ...

    @abstractmethod
    def generate(self, messages: List[Message], temperature: Optional[float] = None,
                 max_tokens: Optional[int] = None) -> LLMResponse: ...

    def missing_settings(self) -> List[str]:
        return []

    def status(self) -> dict:
        return {
            'provider': self.name,
            'model': self.model,
            'configured': self.is_configured(),
            'missing': self.missing_settings(),
        }

    @property
    def label(self) -> str:
        return f'{self.name}:{self.model}' if self.model else self.name


class NullProvider(LLMProvider):
    """Used when no provider is selected (or the name is unknown)."""
    name = 'none'

    def __init__(self, reason: str = 'No LLM provider selected. Set LLM_PROVIDER=watsonx or groq in .env.'):
        self.reason = reason
        self.model = ''

    def is_configured(self) -> bool:
        return False

    def missing_settings(self) -> List[str]:
        return ['LLM_PROVIDER']

    def generate(self, messages, temperature=None, max_tokens=None) -> LLMResponse:
        raise ProviderError(self.name, self.reason)
