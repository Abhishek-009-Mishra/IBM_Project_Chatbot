import pytest

from app.config import AppConfig
from app.llm.base import NullProvider, ProviderError
from app.llm.factory import create_provider


def cfg(**kw):
    base = {k: getattr(AppConfig, k) for k in dir(AppConfig) if k.isupper()}
    base.update(WATSONX_API_KEY=None, WATSONX_PROJECT_ID=None, GROQ_API_KEY=None)
    base.update(kw)
    return base


def test_default_is_none_and_starts_without_credentials():
    p = create_provider(cfg(LLM_PROVIDER='none'))
    assert isinstance(p, NullProvider) and not p.is_configured()
    with pytest.raises(ProviderError):
        p.generate([{'role': 'user', 'content': 'hi'}])


def test_unknown_provider_is_reported_not_guessed():
    p = create_provider(cfg(LLM_PROVIDER='openai'))
    assert not p.is_configured()
    with pytest.raises(ProviderError, match='Unknown LLM_PROVIDER'):
        p.generate([{'role': 'user', 'content': 'hi'}])


def test_watsonx_reports_missing_credentials():
    p = create_provider(cfg(LLM_PROVIDER='watsonx'))
    assert p.name == 'watsonx' and not p.is_configured()
    assert set(p.missing_settings()) == {'WATSONX_API_KEY', 'WATSONX_PROJECT_ID'}
    assert 'granite' in p.model


def test_no_silent_switch_to_groq_when_watsonx_selected():
    """Even with a Groq key present, selecting watsonx must never use Groq."""
    p = create_provider(cfg(LLM_PROVIDER='watsonx', GROQ_API_KEY='gsk_present'))
    assert p.name == 'watsonx'
    with pytest.raises(ProviderError) as e:
        p.generate([{'role': 'user', 'content': 'hi'}])
    assert e.value.provider == 'watsonx'


def test_groq_configured_flag_and_status_hides_secrets():
    p = create_provider(cfg(LLM_PROVIDER='groq', GROQ_API_KEY='gsk_secret'))
    st = p.status()
    assert st['configured'] and st['provider'] == 'groq'
    assert 'gsk_secret' not in str(st)
