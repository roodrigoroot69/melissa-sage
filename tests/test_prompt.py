"""Tests for melissa_sage.prompt."""

from __future__ import annotations

import pytest

from melissa_sage.cache.memory import MemoryCache
from melissa_sage.prompt import PromptBuilder
from melissa_sage.registry import SectionRegistry


def _mk_registry(
    examples: list[dict] | None = None,
    template=None,
    system_prompt_override: str | None = None,
) -> SectionRegistry:
    registry = SectionRegistry()
    registry.register(
        "salarios",
        "Salarios Base",
        template or (lambda d: f"TPL:{d}"),
        examples=examples or [],
        system_prompt_override=system_prompt_override,
    )
    return registry


def test_constructor_raises_on_unknown_section():
    registry = SectionRegistry()
    cache = MemoryCache()
    with pytest.raises(KeyError):
        PromptBuilder("missing", "c1", registry, cache, default_system_prompt="d")


def test_build_system_prompt_default():
    registry = _mk_registry()
    cache = MemoryCache()
    builder = PromptBuilder(
        "salarios", "c1", registry, cache, default_system_prompt="You are X"
    )
    assert builder.build_system_prompt() == "You are X"


def test_build_system_prompt_override():
    registry = _mk_registry(system_prompt_override="You are Y")
    cache = MemoryCache()
    builder = PromptBuilder(
        "salarios", "c1", registry, cache, default_system_prompt="You are X"
    )
    assert builder.build_system_prompt() == "You are Y"


def test_build_system_prompt_never_contains_example_text():
    examples = [
        {"user": "UNIQUE-MARKER-1", "assistant": "UNIQUE-REPLY-1"},
        {"user": "UNIQUE-MARKER-2", "assistant": "UNIQUE-REPLY-2"},
    ]
    registry = _mk_registry(examples=examples)
    cache = MemoryCache()
    builder = PromptBuilder(
        "salarios", "c1", registry, cache, default_system_prompt="You are X"
    )
    prompt = builder.build_system_prompt()
    assert "UNIQUE-MARKER-1" not in prompt
    assert "UNIQUE-MARKER-2" not in prompt
    assert "UNIQUE-REPLY-1" not in prompt
    assert "UNIQUE-REPLY-2" not in prompt


def test_build_context_message_no_cache():
    registry = _mk_registry()
    cache = MemoryCache()
    builder = PromptBuilder("salarios", "c1", registry, cache, default_system_prompt="d")
    msg = builder.build_context_message()
    assert "[Context —" in msg
    assert "Salarios Base" in msg
    assert "No data available." in msg


def test_build_context_message_with_cache():
    registry = _mk_registry(template=lambda d: f"Employees: {d['employees']}")
    cache = MemoryCache()
    cache.set_context("c1", "salarios", {"employees": ["Sofía"]})
    builder = PromptBuilder(
        "salarios", "c1", registry, cache, default_system_prompt="d"
    )
    msg = builder.build_context_message()
    assert "Sofía" in msg
    assert "Explain this section clearly" in msg


def test_build_context_message_with_question_appended():
    registry = _mk_registry(template=lambda d: "CTX")
    cache = MemoryCache()
    cache.set_context("c1", "salarios", {"ok": True})
    builder = PromptBuilder(
        "salarios", "c1", registry, cache, default_system_prompt="d"
    )
    msg = builder.build_context_message(question="Why?")
    assert msg.endswith("User question: Why?")


def test_build_context_message_template_error_falls_back(caplog):
    def bad_template(data: dict) -> str:
        raise RuntimeError("boom")

    registry = _mk_registry(template=bad_template)
    cache = MemoryCache()
    cache.set_context("c1", "salarios", {"x": 1})
    builder = PromptBuilder(
        "salarios", "c1", registry, cache, default_system_prompt="d"
    )
    msg = builder.build_context_message()
    # Fallback is a JSON dump + instruction; must not raise.
    assert '"x": 1' in msg


def test_build_messages_without_examples():
    registry = _mk_registry(template=lambda d: "CTX")
    cache = MemoryCache()
    cache.set_context("c1", "salarios", {"ok": True})
    builder = PromptBuilder(
        "salarios", "c1", registry, cache, default_system_prompt="d"
    )
    messages = builder.build_messages()
    assert len(messages) == 1
    assert messages[0]["role"] == "user"
    assert "CTX" in messages[0]["content"]


def test_build_messages_with_two_examples():
    examples = [
        {"user": "u1", "assistant": "a1"},
        {"user": "u2", "assistant": "a2"},
    ]
    registry = _mk_registry(examples=examples, template=lambda d: "CTX")
    cache = MemoryCache()
    cache.set_context("c1", "salarios", {"ok": True})
    builder = PromptBuilder(
        "salarios", "c1", registry, cache, default_system_prompt="d"
    )
    messages = builder.build_messages(question="why?")
    assert len(messages) == 5
    roles = [m["role"] for m in messages]
    assert roles == ["user", "assistant", "user", "assistant", "user"]
    assert messages[0]["content"] == "u1"
    assert messages[1]["content"] == "a1"
    assert messages[2]["content"] == "u2"
    assert messages[3]["content"] == "a2"
    assert "CTX" in messages[4]["content"]
    assert "why?" in messages[4]["content"]
