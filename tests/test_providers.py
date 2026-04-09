"""Tests for melissa_sage.providers (BaseProvider, ProviderError, Anthropic, retry)."""

from __future__ import annotations

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from melissa_sage.providers import (
    PROVIDER_MAP,
    BaseProvider,
    ProviderError,
    get_provider,
    register_provider,
)
from melissa_sage.providers.retry import with_retries


# -----------------------------------------------------------------------------
# BaseProvider and ProviderError
# -----------------------------------------------------------------------------


def test_base_provider_cannot_be_instantiated():
    with pytest.raises(TypeError):
        BaseProvider()  # type: ignore[abstract]


def test_provider_error_retryable_true():
    err = ProviderError("rate limited", provider="anthropic", retryable=True)
    assert err.retryable is True
    assert "[anthropic]" in str(err)


def test_provider_error_retryable_false():
    err = ProviderError("auth", provider="openai", retryable=False)
    assert err.retryable is False


def test_provider_error_default_not_retryable():
    assert ProviderError("x").retryable is False


# -----------------------------------------------------------------------------
# Factory
# -----------------------------------------------------------------------------


def test_get_provider_anthropic_returns_correct_class(monkeypatch):
    # Patch the anthropic SDK so AnthropicProvider can import without the real package.
    mock_anthropic = MagicMock()
    monkeypatch.setitem(sys.modules, "anthropic", mock_anthropic)
    provider = get_provider("anthropic", api_key="sk-test")
    from melissa_sage.providers.anthropic import AnthropicProvider

    assert isinstance(provider, AnthropicProvider)
    assert provider.api_key == "sk-test"


def test_get_provider_invalid_raises_valueerror():
    with pytest.raises(ValueError) as excinfo:
        get_provider("does-not-exist")
    assert "anthropic" in str(excinfo.value)


def test_register_provider_extends_map():
    class DummyProvider(BaseProvider):
        def complete(self, system_prompt, messages, max_tokens=1024):
            return {"text": "dummy", "usage": {"input_tokens": 0, "output_tokens": 0}}

        async def acomplete(self, system_prompt, messages, max_tokens=1024):
            return self.complete(system_prompt, messages, max_tokens)

        def stream(self, system_prompt, messages, max_tokens=1024):
            yield {"type": "done", "usage": {"input_tokens": 0, "output_tokens": 0}}

        async def astream(self, system_prompt, messages, max_tokens=1024):
            yield {"type": "done", "usage": {"input_tokens": 0, "output_tokens": 0}}

    # Register a module-global reference so importlib can find the class.
    import melissa_sage.providers as providers_pkg

    providers_pkg._DummyProvider = DummyProvider  # type: ignore[attr-defined]
    try:
        register_provider("dummy", "melissa_sage.providers._DummyProvider")
        provider = get_provider("dummy")
        assert isinstance(provider, DummyProvider)
    finally:
        PROVIDER_MAP.pop("dummy", None)
        del providers_pkg._DummyProvider  # type: ignore[attr-defined]


# -----------------------------------------------------------------------------
# AnthropicProvider
# -----------------------------------------------------------------------------


def _mock_anthropic_sdk(monkeypatch, response_text="Hello", input_tokens=10, output_tokens=5):
    """Install a fake `anthropic` module under sys.modules."""
    fake = MagicMock()
    # APIError class needs to be a real Exception subclass.
    fake.APIError = type("APIError", (Exception,), {})
    text_block = SimpleNamespace(type="text", text=response_text)
    usage = SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens)
    response = SimpleNamespace(content=[text_block], usage=usage)
    client = MagicMock()
    client.messages.create.return_value = response
    fake.Anthropic.return_value = client
    async_client = MagicMock()

    async def _async_create(**kwargs):
        return response

    async_client.messages.create = _async_create
    fake.AsyncAnthropic.return_value = async_client
    monkeypatch.setitem(sys.modules, "anthropic", fake)
    return fake, client, response


def test_anthropic_complete_returns_text_and_usage(monkeypatch):
    _mock_anthropic_sdk(monkeypatch, response_text="Hi there", input_tokens=12, output_tokens=4)
    from melissa_sage.providers.anthropic import AnthropicProvider

    provider = AnthropicProvider(api_key="sk-test")
    result = provider.complete("system", [{"role": "user", "content": "hi"}])
    assert result == {
        "text": "Hi there",
        "usage": {"input_tokens": 12, "output_tokens": 4},
    }


def test_anthropic_repr_includes_model(monkeypatch):
    _mock_anthropic_sdk(monkeypatch)
    from melissa_sage.providers.anthropic import AnthropicProvider

    provider = AnthropicProvider(model="claude-sonnet-4-20250514")
    text = repr(provider)
    assert "AnthropicProvider" in text
    assert "claude-sonnet-4-20250514" in text


def test_anthropic_api_key_from_env(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-env")
    _mock_anthropic_sdk(monkeypatch)
    from melissa_sage.providers.anthropic import AnthropicProvider

    provider = AnthropicProvider()
    assert provider.api_key == "sk-env"


def test_anthropic_missing_sdk_raises_provider_error(monkeypatch):
    # Remove `anthropic` from sys.modules and block its import.
    monkeypatch.delitem(sys.modules, "anthropic", raising=False)
    real_import = __import__

    def fake_import(name, *args, **kwargs):
        if name == "anthropic":
            raise ImportError("No module named 'anthropic'")
        return real_import(name, *args, **kwargs)

    with patch("builtins.__import__", side_effect=fake_import):
        from melissa_sage.providers.anthropic import AnthropicProvider

        provider = AnthropicProvider(api_key="sk-test")
        with pytest.raises(ProviderError) as excinfo:
            provider.complete("system", [])
    assert "pip install anthropic" in str(excinfo.value)


def test_anthropic_classifies_429_as_retryable(monkeypatch):
    fake = MagicMock()
    fake.APIError = type("APIError", (Exception,), {})
    client = MagicMock()

    def raise_error(**kwargs):
        err = fake.APIError("rate limited")
        err.status_code = 429
        raise err

    client.messages.create.side_effect = raise_error
    fake.Anthropic.return_value = client
    monkeypatch.setitem(sys.modules, "anthropic", fake)

    from melissa_sage.providers.anthropic import AnthropicProvider

    provider = AnthropicProvider(api_key="sk-test")
    with pytest.raises(ProviderError) as excinfo:
        provider.complete("system", [])
    assert excinfo.value.retryable is True


def test_anthropic_classifies_401_as_not_retryable(monkeypatch):
    fake = MagicMock()
    fake.APIError = type("APIError", (Exception,), {})
    client = MagicMock()

    def raise_error(**kwargs):
        err = fake.APIError("unauthorized")
        err.status_code = 401
        raise err

    client.messages.create.side_effect = raise_error
    fake.Anthropic.return_value = client
    monkeypatch.setitem(sys.modules, "anthropic", fake)

    from melissa_sage.providers.anthropic import AnthropicProvider

    provider = AnthropicProvider(api_key="sk-test")
    with pytest.raises(ProviderError) as excinfo:
        provider.complete("system", [])
    assert excinfo.value.retryable is False


# -----------------------------------------------------------------------------
# Retry decorator behavior
# -----------------------------------------------------------------------------


def test_retry_recovers_after_transient_failures():
    calls = {"n": 0}

    @with_retries(max_attempts=3, min_wait=0.001, max_wait=0.01)
    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ProviderError("temporary", provider="test", retryable=True)
        return "ok"

    assert flaky() == "ok"
    assert calls["n"] == 3


def test_retry_does_not_retry_permanent_errors():
    calls = {"n": 0}

    @with_retries(max_attempts=3, min_wait=0.001, max_wait=0.01)
    def fails_permanently():
        calls["n"] += 1
        raise ProviderError("auth", provider="test", retryable=False)

    with pytest.raises(ProviderError):
        fails_permanently()
    assert calls["n"] == 1  # never retried


def test_retry_exhausts_and_reraises():
    calls = {"n": 0}

    @with_retries(max_attempts=3, min_wait=0.001, max_wait=0.01)
    def always_transient():
        calls["n"] += 1
        raise ProviderError("still broken", provider="test", retryable=True)

    with pytest.raises(ProviderError):
        always_transient()
    assert calls["n"] == 3


def test_retry_ignores_non_provider_errors():
    calls = {"n": 0}

    @with_retries(max_attempts=3, min_wait=0.001, max_wait=0.01)
    def raises_runtime():
        calls["n"] += 1
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        raises_runtime()
    assert calls["n"] == 1  # non-ProviderError is not retried
