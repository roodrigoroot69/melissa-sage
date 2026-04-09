"""Tests for melissa_sage.registry."""

from __future__ import annotations

import pytest

from melissa_sage.registry import SectionConfig, SectionRegistry, melissa_registry


def _dummy_template(data: dict) -> str:
    return str(data)


def test_section_config_defaults():
    section = SectionConfig(section_id="s1", label="S1", template=_dummy_template)
    assert section.examples == []
    assert section.required_keys == []
    assert section.system_prompt_override is None


def test_section_config_with_required_keys():
    section = SectionConfig(
        section_id="s1",
        label="S1",
        template=_dummy_template,
        required_keys=["employees", "total"],
    )
    assert section.required_keys == ["employees", "total"]


def test_register_and_get():
    registry = SectionRegistry()
    registry.register("salarios", "Salarios", _dummy_template)
    section = registry.get("salarios")
    assert section is not None
    assert section.section_id == "salarios"
    assert section.label == "Salarios"
    assert section.template is _dummy_template


def test_get_missing_returns_none():
    registry = SectionRegistry()
    assert registry.get("missing") is None


def test_get_or_raise_lists_known_sections():
    registry = SectionRegistry()
    registry.register("salarios", "Salarios", _dummy_template)
    with pytest.raises(KeyError) as excinfo:
        registry.get_or_raise("unknown")
    assert "salarios" in str(excinfo.value)


def test_list_sections_returns_id_and_label():
    registry = SectionRegistry()
    registry.register("salarios", "Salarios Base", _dummy_template)
    registry.register("comisiones", "Comisiones", _dummy_template)
    listed = registry.list_sections()
    assert {"id": "salarios", "label": "Salarios Base"} in listed
    assert {"id": "comisiones", "label": "Comisiones"} in listed
    assert len(listed) == 2


def test_unregister_removes_section():
    registry = SectionRegistry()
    registry.register("salarios", "Salarios", _dummy_template)
    registry.unregister("salarios")
    assert registry.get("salarios") is None


def test_unregister_missing_is_noop():
    registry = SectionRegistry()
    registry.unregister("never-registered")  # must not raise


def test_register_with_required_keys_stores_them():
    registry = SectionRegistry()
    registry.register(
        "salarios",
        "Salarios",
        _dummy_template,
        required_keys=["employees", "total"],
    )
    section = registry.get("salarios")
    assert section.required_keys == ["employees", "total"]


def test_register_with_examples_stores_them():
    examples = [{"user": "hi", "assistant": "hello"}]
    registry = SectionRegistry()
    registry.register("salarios", "Salarios", _dummy_template, examples=examples)
    section = registry.get("salarios")
    assert section.examples == examples


def test_register_with_system_prompt_override():
    registry = SectionRegistry()
    registry.register(
        "salarios",
        "Salarios",
        _dummy_template,
        system_prompt_override="You are X",
    )
    section = registry.get("salarios")
    assert section.system_prompt_override == "You are X"


def test_module_singleton_is_registry_instance():
    assert isinstance(melissa_registry, SectionRegistry)
