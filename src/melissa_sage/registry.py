"""Section registry for melissa-sage.

Registers explainable sections with their templates, examples, and per-section
system prompt overrides.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Callable

logger = logging.getLogger("melissa_sage")


@dataclass
class SectionConfig:
    """Configuration for a single explainable section.

    Every section the assistant can explain is represented by one
    `SectionConfig` instance. The registry stores them by `section_id`.

    Attributes:
        section_id: Unique identifier used as the cache key component and as
            the argument passed to `Melissa.explain()`.
        label: Human-readable label shown to the user (e.g. `"Salaries Base"`).
        template: Callable `(data: dict) -> str` that renders cached data into
            a context message.
        examples: List of `{user, assistant}` few-shot example pairs. Defaults
            to an empty list.
        required_keys: Keys that cached data MUST contain for this section.
            Used by `Melissa.cache_data()` for upfront schema validation.
            Defaults to an empty list.
        system_prompt_override: Optional per-section system prompt that
            replaces the global default. Defaults to `None`.
    """

    section_id: str
    label: str
    template: Callable[[dict], str]
    examples: list[dict] = field(default_factory=list)
    required_keys: list[str] = field(default_factory=list)
    system_prompt_override: str | None = None


class SectionRegistry:
    """Registry of explainable sections.

    Each `Melissa` instance owns its own `SectionRegistry`. A module-level
    `melissa_registry` singleton is also exposed for convenience when you
    only need one global registry.

    Example:
        >>> registry = SectionRegistry()
        >>> registry.register("salarios", "Salaries", lambda d: str(d))
        >>> registry.get("salarios").label
        'Salaries'
    """

    def __init__(self) -> None:
        """Create an empty registry."""
        self._sections: dict[str, SectionConfig] = {}

    def register(
        self,
        section_id: str,
        label: str,
        template: Callable[[dict], str],
        examples: list[dict] | None = None,
        required_keys: list[str] | None = None,
        system_prompt_override: str | None = None,
    ) -> SectionConfig:
        """Register a new section, replacing any existing one with the same id.

        Args:
            section_id: Unique identifier for the section.
            label: Human-readable label (shown in the prompt context message).
            template: Callable `(data: dict) -> str` that renders cached data
                into a context message. Typically produced by
                `melissa_sage.loaders.load_template`.
            examples: Optional list of `{user, assistant}` few-shot example
                pairs. Defaults to an empty list.
            required_keys: Optional list of keys that cached data must
                contain. Defaults to an empty list (no validation).
            system_prompt_override: Optional per-section system prompt that
                replaces the global default.

        Returns:
            The `SectionConfig` instance that was stored in the registry.
        """
        section = SectionConfig(
            section_id=section_id,
            label=label,
            template=template,
            examples=examples or [],
            required_keys=required_keys or [],
            system_prompt_override=system_prompt_override,
        )
        self._sections[section_id] = section
        logger.debug("Registered section %r (label=%r)", section_id, label)
        return section

    def get(self, section_id: str) -> SectionConfig | None:
        """Look up a section by id.

        Args:
            section_id: Section identifier to look up.

        Returns:
            The `SectionConfig` for that id, or `None` if not registered.
        """
        return self._sections.get(section_id)

    def get_or_raise(self, section_id: str) -> SectionConfig:
        """Look up a section by id, raising if not present.

        Args:
            section_id: Section identifier to look up.

        Returns:
            The `SectionConfig` for that id.

        Raises:
            KeyError: When the section is not registered. The error message
                lists the currently registered section ids for debugging.
        """
        section = self._sections.get(section_id)
        if section is None:
            known = sorted(self._sections.keys())
            raise KeyError(
                f"Section {section_id!r} is not registered. "
                f"Known sections: {known}"
            )
        return section

    def list_sections(self) -> list[dict]:
        """Return a list of every registered section's id and label.

        Returns:
            A list of dicts in the form `[{"id": str, "label": str}, ...]`.
        """
        return [
            {"id": sid, "label": section.label}
            for sid, section in self._sections.items()
        ]

    def unregister(self, section_id: str) -> None:
        """Remove a section from the registry.

        Args:
            section_id: Section identifier to remove. No-op if absent.
        """
        self._sections.pop(section_id, None)


melissa_registry = SectionRegistry()
"""Module-level `SectionRegistry` singleton.

Convenient when you only need one global registry. Each `Melissa` instance
creates its own private registry internally, so the singleton is optional —
it exists mostly for scripts and interactive sessions.
"""
