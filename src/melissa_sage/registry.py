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

    Attributes:
        section_id: unique identifier
        label: human-readable label shown to the user
        template: callable that takes cached data dict and returns context string
        examples: list of {user, assistant} few-shot example pairs
        required_keys: keys that cached data MUST contain for this section
        system_prompt_override: optional per-section system prompt
    """

    section_id: str
    label: str
    template: Callable[[dict], str]
    examples: list[dict] = field(default_factory=list)
    required_keys: list[str] = field(default_factory=list)
    system_prompt_override: str | None = None


class SectionRegistry:
    """Registry of explainable sections."""

    def __init__(self) -> None:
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
        """Register a new section, replacing any existing one with the same id."""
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
        """Return the section or None if not found."""
        return self._sections.get(section_id)

    def get_or_raise(self, section_id: str) -> SectionConfig:
        """Return the section or raise KeyError with the list of known ids."""
        section = self._sections.get(section_id)
        if section is None:
            known = sorted(self._sections.keys())
            raise KeyError(
                f"Section {section_id!r} is not registered. "
                f"Known sections: {known}"
            )
        return section

    def list_sections(self) -> list[dict]:
        """Return a list of {id, label} dicts."""
        return [
            {"id": sid, "label": section.label}
            for sid, section in self._sections.items()
        ]

    def unregister(self, section_id: str) -> None:
        """Remove a section. No-op if absent."""
        self._sections.pop(section_id, None)


# Module-level singleton for convenience.
melissa_registry = SectionRegistry()
