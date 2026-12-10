"""Provider selection. The choice is explicit (LLM_PROVIDER) and never changes at runtime."""

from app.llm.base import LLMProvider, NullProvider


def create_provider(config) -> LLMProvider:
    name = (config.get('LLM_PROVIDER') or 'none').strip().lower()
    temperature = config.get('LLM_TEMPERATURE', 0.2)
    max_tokens = config.get('LLM_MAX_TOKENS', 2048)

    if name == 'watsonx':
        from app.llm.watsonx_provider import WatsonxProvider
        return WatsonxProvider(
            api_key=config.get('WATSONX_API_KEY'), url=config.get('WATSONX_URL'),
            project_id=config.get('WATSONX_PROJECT_ID'), model_id=config.get('WATSONX_MODEL_ID'),
            temperature=temperature, max_tokens=max_tokens)
    if name == 'groq':
        from app.llm.groq_provider import GroqProvider
        return GroqProvider(
            api_key=config.get('GROQ_API_KEY'), model=config.get('GROQ_MODEL'),
            temperature=temperature, max_tokens=max_tokens)
    if name in ('none', ''):
        return NullProvider()
    return NullProvider(f"Unknown LLM_PROVIDER '{name}'. Use 'watsonx', 'groq' or 'none'.")
