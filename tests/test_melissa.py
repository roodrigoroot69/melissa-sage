"""Tests for the Melissa facade."""

from __future__ import annotations

import asyncio

import pytest

from melissa_sage import Melissa
from melissa_sage.cache.memory import MemoryCache
from melissa_sage.providers import BaseProvider, ProviderError


class MockProvider(BaseProvider):
    """Fully sync+async+stream mock used throughout the facade tests."""

    def __init__(self, text="Mock response", error=None, **kwargs):
        super().__init__(**kwargs)
        self._text = text
        self._error = error

    def complete(self, system_prompt, messages, max_tokens=1024):
        if self._error:
            raise self._error
        return {
            "text": self._text,
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }

    async def acomplete(self, system_prompt, messages, max_tokens=1024):
        return self.complete(system_prompt, messages, max_tokens)

    def stream(self, system_prompt, messages, max_tokens=1024):
        yield {"type": "text", "content": "Mock "}
        yield {"type": "text", "content": "response"}
        yield {"type": "done", "usage": {"input_tokens": 10, "output_tokens": 5}}

    async def astream(self, system_prompt, messages, max_tokens=1024):
        yield {"type": "text", "content": "Mock "}
        yield {"type": "text", "content": "response"}
        yield {"type": "done", "usage": {"input_tokens": 10, "output_tokens": 5}}


def _mk_melissa(**extra) -> Melissa:
    return Melissa(
        provider_instance=MockProvider(**extra.pop("mock_kwargs", {})),
        cache=MemoryCache(),
        **extra,
    )


# -----------------------------------------------------------------------------
# Construction
# -----------------------------------------------------------------------------


def test_create_with_direct_instances():
    mock = MockProvider()
    cache = MemoryCache()
    melissa = Melissa(provider_instance=mock, cache=cache)
    assert melissa.provider is mock
    assert melissa.cache is cache


def test_create_with_config_dict_builds_provider_and_cache():
    # With cache_backend="memory" and provider_instance=... we avoid the anthropic SDK.
    melissa = Melissa(
        provider_instance=MockProvider(),
        cache_backend="memory",
    )
    assert isinstance(melissa.cache, MemoryCache)


# -----------------------------------------------------------------------------
# register + inline examples and template
# -----------------------------------------------------------------------------


def test_register_with_inline_examples_and_template():
    melissa = _mk_melissa()
    melissa.register(
        section_id="salarios",
        label="Salarios",
        examples=[{"user": "hi", "assistant": "hello"}],
        template=lambda d: f"Employees: {d.get('employees', [])}",
    )
    sections = melissa.list_sections()
    assert {"id": "salarios", "label": "Salarios"} in sections


def test_register_template_inline_jinja_string():
    melissa = _mk_melissa()
    melissa.register(
        section_id="salarios",
        label="Salarios",
        template="Name: {{ name }}",
    )
    section = melissa.registry.get("salarios")
    assert section.template({"name": "Sofía"}) == "Name: Sofía"


# -----------------------------------------------------------------------------
# cache_data / get_cached_data / invalidate
# -----------------------------------------------------------------------------


def test_cache_data_and_get():
    melissa = _mk_melissa()
    melissa.register("salarios", "Salarios", template=lambda d: "x")
    melissa.cache_data("salarios", {"employees": ["Sofía"]}, context_key="tenant_1")
    assert melissa.get_cached_data("salarios", context_key="tenant_1") == {
        "employees": ["Sofía"]
    }


def test_cache_data_validates_required_keys():
    melissa = _mk_melissa()
    melissa.register(
        "salarios",
        "Salarios",
        template=lambda d: "x",
        required_keys=["employees", "total"],
    )
    with pytest.raises(ValueError) as excinfo:
        melissa.cache_data("salarios", {"employees": []})
    assert "total" in str(excinfo.value)


def test_cache_data_passes_with_all_required_keys():
    melissa = _mk_melissa()
    melissa.register(
        "salarios",
        "Salarios",
        template=lambda d: "x",
        required_keys=["a", "b"],
    )
    melissa.cache_data("salarios", {"a": 1, "b": 2})  # must not raise
    assert melissa.get_cached_data("salarios") == {"a": 1, "b": 2}


def test_invalidate_removes_cached_entry():
    melissa = _mk_melissa()
    melissa.register("salarios", "Salarios", template=lambda d: "x")
    melissa.cache_data("salarios", {"x": 1})
    melissa.invalidate("salarios")
    assert melissa.get_cached_data("salarios") is None


def test_context_key_isolation():
    melissa = _mk_melissa()
    melissa.register("salarios", "Salarios", template=lambda d: "x")
    melissa.cache_data("salarios", {"x": 1}, context_key="t1")
    melissa.cache_data("salarios", {"x": 2}, context_key="t2")
    assert melissa.get_cached_data("salarios", "t1") == {"x": 1}
    assert melissa.get_cached_data("salarios", "t2") == {"x": 2}


# -----------------------------------------------------------------------------
# explain / aexplain / stream / astream
# -----------------------------------------------------------------------------


def test_explain_returns_full_dict():
    melissa = _mk_melissa()
    melissa.register("salarios", "Salarios Base", template=lambda d: "x")
    melissa.cache_data("salarios", {"x": 1}, context_key="t1")
    result = melissa.explain("salarios", context_key="t1")
    assert result["reply"] == "Mock response"
    assert result["section_id"] == "salarios"
    assert result["section_label"] == "Salarios Base"
    assert "provider" in result
    assert result["cached"] is True
    assert result["usage"] == {"input_tokens": 10, "output_tokens": 5}


def test_explain_cached_false_when_no_data():
    melissa = _mk_melissa()
    melissa.register("salarios", "Salarios", template=lambda d: "x")
    result = melissa.explain("salarios", context_key="t1")
    assert result["cached"] is False


def test_explain_unknown_section_raises_keyerror():
    melissa = _mk_melissa()
    with pytest.raises(KeyError):
        melissa.explain("missing")


def test_explain_propagates_provider_error():
    err = ProviderError("rate limited", provider="mock", retryable=True)
    melissa = Melissa(
        provider_instance=MockProvider(error=err),
        cache=MemoryCache(),
    )
    melissa.register("salarios", "Salarios", template=lambda d: "x")
    with pytest.raises(ProviderError) as excinfo:
        melissa.explain("salarios")
    assert excinfo.value.retryable is True


def test_explain_wraps_generic_exception_in_provider_error():
    err = RuntimeError("boom")
    melissa = Melissa(
        provider_instance=MockProvider(error=err),
        cache=MemoryCache(),
    )
    melissa.register("salarios", "Salarios", template=lambda d: "x")
    with pytest.raises(ProviderError) as excinfo:
        melissa.explain("salarios")
    assert "boom" in str(excinfo.value)


def test_aexplain_returns_same_shape():
    melissa = _mk_melissa()
    melissa.register("salarios", "Salarios Base", template=lambda d: "x")
    result = asyncio.run(melissa.aexplain("salarios"))
    assert result["reply"] == "Mock response"
    assert result["section_label"] == "Salarios Base"


def test_explain_stream_yields_text_and_done():
    melissa = _mk_melissa()
    melissa.register("salarios", "Salarios", template=lambda d: "x")
    chunks = list(melissa.explain_stream("salarios"))
    assert len(chunks) == 3
    assert chunks[0] == {"type": "text", "content": "Mock "}
    assert chunks[2]["type"] == "done"
    assert chunks[2]["usage"] == {"input_tokens": 10, "output_tokens": 5}


def test_aexplain_stream_yields_text_and_done():
    melissa = _mk_melissa()
    melissa.register("salarios", "Salarios", template=lambda d: "x")

    async def collect():
        result = []
        async for chunk in melissa.aexplain_stream("salarios"):
            result.append(chunk)
        return result

    chunks = asyncio.run(collect())
    assert len(chunks) == 3
    assert chunks[0] == {"type": "text", "content": "Mock "}
    assert chunks[2]["type"] == "done"


# -----------------------------------------------------------------------------
# from_config
# -----------------------------------------------------------------------------


def test_from_config_raises_when_assistant_missing(tmp_path):
    # A config without an `assistant:` block should raise ConfigError with a
    # helpful message naming the missing key — not silently fall back to the
    # AnthropicProvider default and fail later at request time.
    from melissa_sage import ConfigError

    path = tmp_path / "no_assistant.yaml"
    path.write_text(
        "cache:\n"
        "  backend: memory\n"
        "prompt:\n"
        "  system: |\n"
        "    You are helpful.\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError) as excinfo:
        Melissa.from_config(str(path))
    msg = str(excinfo.value)
    assert "assistant:" in msg
    assert "provider" in msg
    assert "api_key" in msg


def test_config_error_exported_from_package():
    # ConfigError must be importable from the top-level package.
    from melissa_sage import ConfigError

    assert issubclass(ConfigError, Exception)


def test_from_config_with_yaml(tmp_path, monkeypatch):
    import sys
    from unittest.mock import MagicMock

    # Mock the anthropic SDK since from_config with provider: anthropic will try to load it.
    monkeypatch.setitem(sys.modules, "anthropic", MagicMock())

    # Build a minimal YAML config with one section.
    template_path = tmp_path / "tpl.yaml"
    template_path.write_text("content: |\n  Section: {{ name }}\n", encoding="utf-8")

    examples_path = tmp_path / "examples.yaml"
    examples_path.write_text(
        "examples:\n  - user: hi\n    assistant: hello\n",
        encoding="utf-8",
    )

    config_path = tmp_path / "melissa.yaml"
    config_path.write_text(
        f"""assistant:
  provider: anthropic
  model: claude-sonnet-4-20250514
  api_key: sk-fake

cache:
  backend: memory
  prefix: test
  ttl: 300

prompt:
  system: |
    You are a test assistant.

sections:
  salarios:
    label: Salarios Base
    examples: {examples_path.name}
    template: {template_path.name}
    required_keys:
      - employees
""",
        encoding="utf-8",
    )

    melissa = Melissa.from_config(str(config_path))
    sections = melissa.list_sections()
    assert {"id": "salarios", "label": "Salarios Base"} in sections
    section = melissa.registry.get("salarios")
    assert section.required_keys == ["employees"]
    assert len(section.examples) == 1
    assert section.examples[0] == {"user": "hi", "assistant": "hello"}
    # Template should render correctly.
    assert section.template({"name": "foo"}).startswith("Section: foo")


# -----------------------------------------------------------------------------
# Static extension methods
# -----------------------------------------------------------------------------


def test_register_cache_backend_static_delegates():
    from melissa_sage.cache import BACKEND_MAP
    from melissa_sage.cache.base import BaseCache

    class NoopCache(BaseCache):
        def get(self, key):
            return None

        def set(self, key, data, ttl=None):
            pass

        def delete(self, key):
            pass

    try:
        Melissa.register_cache_backend("noop", NoopCache)
        assert "noop" in BACKEND_MAP
    finally:
        BACKEND_MAP.pop("noop", None)


def test_register_provider_static_delegates():
    from melissa_sage.providers import PROVIDER_MAP

    Melissa.register_provider("dummy", "melissa_sage.providers.anthropic.AnthropicProvider")
    try:
        assert PROVIDER_MAP["dummy"] == "melissa_sage.providers.anthropic.AnthropicProvider"
    finally:
        PROVIDER_MAP.pop("dummy", None)
