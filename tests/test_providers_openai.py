"""Tests for OpenAI, OpenRouter, and Custom providers."""

from __future__ import annotations

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from melissa_sage.providers import ProviderError, get_provider


def _install_fake_openai(monkeypatch, text="Hi", prompt_tokens=8, completion_tokens=3):
    """Install a fake `openai` module so providers can import it lazily."""
    fake = MagicMock()
    fake.APIError = type("APIError", (Exception,), {})

    usage = SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens)
    message = SimpleNamespace(content=text)
    choice = SimpleNamespace(message=message)
    response = SimpleNamespace(choices=[choice], usage=usage)

    sync_client = MagicMock()
    sync_client.chat.completions.create.return_value = response
    fake.OpenAI.return_value = sync_client

    async_client = MagicMock()

    async def _async_create(**kwargs):
        return response

    async_client.chat.completions.create = _async_create
    fake.AsyncOpenAI.return_value = async_client

    monkeypatch.setitem(sys.modules, "openai", fake)
    return fake, sync_client, response


def test_get_provider_openai(monkeypatch):
    _install_fake_openai(monkeypatch)
    provider = get_provider("openai", api_key="sk-test")
    from melissa_sage.providers.openai_provider import OpenAIProvider

    assert isinstance(provider, OpenAIProvider)


def test_get_provider_openrouter(monkeypatch):
    _install_fake_openai(monkeypatch)
    provider = get_provider("openrouter", api_key="or-test")
    from melissa_sage.providers.openrouter import OpenRouterProvider

    assert isinstance(provider, OpenRouterProvider)


def test_get_provider_custom(monkeypatch):
    _install_fake_openai(monkeypatch)
    provider = get_provider("custom")
    from melissa_sage.providers.custom import CustomProvider

    assert isinstance(provider, CustomProvider)


def test_openai_system_prompt_goes_first(monkeypatch):
    fake, sync_client, _ = _install_fake_openai(monkeypatch)
    from melissa_sage.providers.openai_provider import OpenAIProvider

    provider = OpenAIProvider(api_key="sk-test")
    provider.complete("You are helpful", [{"role": "user", "content": "hi"}])
    # Inspect the messages the SDK was called with.
    call = sync_client.chat.completions.create.call_args
    messages = call.kwargs["messages"]
    assert messages[0] == {"role": "system", "content": "You are helpful"}
    assert messages[1] == {"role": "user", "content": "hi"}


def test_openai_complete_returns_text_and_usage(monkeypatch):
    _install_fake_openai(monkeypatch, text="Hello world", prompt_tokens=42, completion_tokens=7)
    from melissa_sage.providers.openai_provider import OpenAIProvider

    provider = OpenAIProvider(api_key="sk-test")
    result = provider.complete("s", [{"role": "user", "content": "hi"}])
    assert result == {
        "text": "Hello world",
        "usage": {"input_tokens": 42, "output_tokens": 7},
    }


def test_openai_usage_none_fallback(monkeypatch):
    fake = MagicMock()
    fake.APIError = type("APIError", (Exception,), {})
    # Build a response where usage is None (common with local servers).
    message = SimpleNamespace(content="ok")
    choice = SimpleNamespace(message=message)
    response = SimpleNamespace(choices=[choice], usage=None)
    sync_client = MagicMock()
    sync_client.chat.completions.create.return_value = response
    fake.OpenAI.return_value = sync_client
    monkeypatch.setitem(sys.modules, "openai", fake)

    from melissa_sage.providers.openai_provider import OpenAIProvider

    provider = OpenAIProvider(api_key="sk-test")
    result = provider.complete("s", [])
    assert result["usage"] == {"input_tokens": 0, "output_tokens": 0}


def test_openai_uses_base_url_when_api_base_set(monkeypatch):
    fake, _, _ = _install_fake_openai(monkeypatch)
    from melissa_sage.providers.openai_provider import OpenAIProvider

    provider = OpenAIProvider(api_key="sk-test", api_base="https://example.com/v1")
    provider.complete("s", [])
    fake.OpenAI.assert_called_once()
    kwargs = fake.OpenAI.call_args.kwargs
    assert kwargs["base_url"] == "https://example.com/v1"


def test_openai_does_not_pass_base_url_by_default(monkeypatch):
    fake, _, _ = _install_fake_openai(monkeypatch)
    from melissa_sage.providers.openai_provider import OpenAIProvider

    provider = OpenAIProvider(api_key="sk-test")
    provider.complete("s", [])
    kwargs = fake.OpenAI.call_args.kwargs
    assert "base_url" not in kwargs


def test_openrouter_base_url_default(monkeypatch):
    _install_fake_openai(monkeypatch)
    from melissa_sage.providers.openrouter import OpenRouterProvider

    provider = OpenRouterProvider(api_key="or-test")
    assert provider.api_base == "https://openrouter.ai/api/v1"


def test_openrouter_headers_include_referer_and_title(monkeypatch):
    monkeypatch.setenv("OPENROUTER_REFERRER", "https://mysite.example")
    monkeypatch.setenv("OPENROUTER_APP_TITLE", "MyApp")
    _install_fake_openai(monkeypatch)
    from melissa_sage.providers.openrouter import OpenRouterProvider

    provider = OpenRouterProvider(api_key="or-test")
    assert provider.extra_headers["HTTP-Referer"] == "https://mysite.example"
    assert provider.extra_headers["X-Title"] == "MyApp"


def test_openrouter_default_model_is_claude_sonnet(monkeypatch):
    _install_fake_openai(monkeypatch)
    from melissa_sage.providers.openrouter import OpenRouterProvider

    provider = OpenRouterProvider(api_key="or-test")
    assert provider.model == "anthropic/claude-sonnet-4"


def test_openrouter_custom_model_accepted(monkeypatch):
    _install_fake_openai(monkeypatch)
    from melissa_sage.providers.openrouter import OpenRouterProvider

    provider = OpenRouterProvider(api_key="or-test", model="openrouter/auto")
    assert provider.model == "openrouter/auto"


def test_custom_defaults(monkeypatch):
    _install_fake_openai(monkeypatch)
    from melissa_sage.providers.custom import CustomProvider

    provider = CustomProvider()
    assert provider.api_base == "http://localhost:11434/v1"
    assert provider.api_key == "not-needed"
    assert provider.model == "llama3.2"


def test_openai_429_is_retryable(monkeypatch):
    fake = MagicMock()
    fake.APIError = type("APIError", (Exception,), {})

    def raise_error(**kwargs):
        err = fake.APIError("rate limited")
        err.status_code = 429
        raise err

    sync_client = MagicMock()
    sync_client.chat.completions.create.side_effect = raise_error
    fake.OpenAI.return_value = sync_client
    monkeypatch.setitem(sys.modules, "openai", fake)

    from melissa_sage.providers.openai_provider import OpenAIProvider

    provider = OpenAIProvider(api_key="sk-test")
    # Patch the retry decorator out for a single attempt so the test runs fast.
    with pytest.raises(ProviderError) as excinfo:
        provider.complete.__wrapped__(provider, "s", [])  # bypass retry
    assert excinfo.value.retryable is True
