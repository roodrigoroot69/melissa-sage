"""Tests for melissa_sage.config."""

from __future__ import annotations

import pytest

from melissa_sage.config import DEFAULTS, Config


def test_defaults_populated():
    config = Config()
    assert config.provider == "anthropic"
    assert config.cache_backend == "memory"
    assert config.max_tokens == 1024
    assert isinstance(config.system_prompt, str)
    assert len(config.system_prompt) > 0


def test_system_prompt_default_is_english():
    config = Config()
    # The default system prompt MUST be in English (slice 1 criterion).
    assert "You are" in config.system_prompt
    assert "RULES" in config.system_prompt


def test_overrides_replace_defaults():
    config = Config({"provider": "openai", "max_tokens": 2048})
    assert config.provider == "openai"
    assert config.max_tokens == 2048
    # Non-overridden keys still default.
    assert config.cache_backend == "memory"


def test_getattr_raises_on_unknown_key():
    config = Config()
    with pytest.raises(AttributeError):
        _ = config.does_not_exist


def test_get_returns_default_when_missing():
    config = Config()
    assert config.get("missing", "fallback") == "fallback"
    assert config.get("provider") == "anthropic"


def test_to_dict_returns_plain_dict():
    config = Config({"provider": "openai"})
    data = config.to_dict()
    assert isinstance(data, dict)
    assert data["provider"] == "openai"
    # Mutation of the returned dict must not affect the Config internals.
    data["provider"] = "something-else"
    assert config.provider == "openai"


def test_defaults_contains_required_keys():
    required = {
        "provider",
        "model",
        "api_key",
        "api_base",
        "max_tokens",
        "cache_backend",
        "cache_url",
        "cache_prefix",
        "cache_ttl",
        "system_prompt",
    }
    assert required.issubset(DEFAULTS.keys())
