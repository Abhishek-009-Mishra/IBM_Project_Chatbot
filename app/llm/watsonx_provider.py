"""IBM watsonx.ai provider (IBM Granite) via langchain-ibm.

Only imported / initialised when LLM_PROVIDER=watsonx. The app starts fine
without IBM credentials; calls then fail with a clear ProviderError.
"""

import logging
from typing import List, Optional

from app.llm.base import LLMProvider, LLMResponse, Message, ProviderError

logger = logging.getLogger(__name__)


class WatsonxProvider(LLMProvider):
    name = 'watsonx'

    def __init__(self, api_key: Optional[str], url: str, project_id: Optional[str],
                 model_id: str, temperature: float = 0.2, max_tokens: int = 2048):
        self.api_key = api_key
        self.url = url
        self.project_id = project_id
        self.model = model_id
        self.temperature = temperature
        self.max_tokens = max_tokens
        self._chat = None
        self._chat_key = None

    def missing_settings(self) -> List[str]:
        missing = []
        if not self.api_key:
            missing.append('WATSONX_API_KEY')
        if not self.project_id:
            missing.append('WATSONX_PROJECT_ID')
        return missing

    def is_configured(self) -> bool:
        return not self.missing_settings()

    def _get_chat(self, temperature: float, max_tokens: int):
        key = (temperature, max_tokens)
        if self._chat is not None and self._chat_key == key:
            return self._chat
        try:
            from langchain_ibm import ChatWatsonx
        except ImportError as exc:
            raise ProviderError(
                self.name, f'langchain-ibm is not installed (pip install langchain-ibm): {exc}')
        try:
            self._chat = ChatWatsonx(
                model_id=self.model,
                url=self.url,
                apikey=self.api_key,
                project_id=self.project_id,
                params={'temperature': temperature, 'max_tokens': max_tokens},
            )
            self._chat_key = key
        except Exception as exc:
            raise ProviderError(self.name, f'Could not initialise watsonx.ai client: {exc}')
        return self._chat

    @staticmethod
    def _to_lc(messages: List[Message]):
        from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
        mapping = {'system': SystemMessage, 'user': HumanMessage, 'assistant': AIMessage}
        return [mapping.get(m['role'], HumanMessage)(content=m['content']) for m in messages]

    def generate(self, messages: List[Message], temperature: Optional[float] = None,
                 max_tokens: Optional[int] = None) -> LLMResponse:
        if not self.is_configured():
            raise ProviderError(
                self.name, 'watsonx.ai is not configured. Missing: ' + ', '.join(self.missing_settings()))
        chat = self._get_chat(self.temperature if temperature is None else temperature,
                              max_tokens or self.max_tokens)
        try:
            msg = chat.invoke(self._to_lc(messages))
        except Exception as exc:
            logger.error('watsonx.ai call failed: %s', exc)
            raise ProviderError(self.name, f'watsonx.ai request failed: {exc}')
        usage = getattr(msg, 'usage_metadata', None) or {}
        content = msg.content
        if isinstance(content, list):
            content = ''.join(c if isinstance(c, str) else c.get('text', '') for c in content)
        return LLMResponse(
            text=(content or '').strip(), provider=self.name, model=self.model,
            prompt_tokens=usage.get('input_tokens', 0) or 0,
            completion_tokens=usage.get('output_tokens', 0) or 0,
        )
