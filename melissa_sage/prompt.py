"""Prompt assembly for melissa-sage.

PromptBuilder combines:
- the base system prompt (or per-section override)
- few-shot examples as alternating user/assistant conversation turns
- the final user message with injected context from the template + optional question

Few-shot examples are emitted ONLY as conversation turns. They are intentionally
absent from the system prompt to avoid double-sending and token waste.
"""

from __future__ import annotations

import json
import logging

from .cache.base import BaseCache
from .registry import SectionConfig, SectionRegistry

logger = logging.getLogger("melissa_sage")


class PromptBuilder:
    """Builds the system prompt and messages list for a given section and context."""

    def __init__(
        self,
        section_id: str,
        context_key: str,
        registry: SectionRegistry,
        cache: BaseCache,
        default_system_prompt: str = "",
    ) -> None:
        self.section_id = section_id
        self.context_key = context_key
        self.registry = registry
        self.cache = cache
        self.default_system_prompt = default_system_prompt
        # Fail fast if the section is not registered.
        self.section: SectionConfig = registry.get_or_raise(section_id)

    # ------------------------------------------------------------------ cache

    def get_cached_data(self) -> dict | None:
        return self.cache.get_context(self.context_key, self.section_id)

    # ----------------------------------------------------------- system prompt

    def build_system_prompt(self) -> str:
        """Return the base system prompt.

        IMPORTANT: this method NEVER includes few-shot examples. Few-shot
        examples live exclusively in build_messages() as conversation turns.
        """
        if self.section.system_prompt_override:
            return self.section.system_prompt_override
        return self.default_system_prompt

    # ---------------------------------------------------------- context message

    def build_context_message(self, question: str | None = None) -> str:
        data = self.get_cached_data()
        if data is None:
            base = f"[Context — {self.section.label}]\nNo data available."
        else:
            try:
                base = self.section.template(data)
            except Exception as exc:
                logger.error(
                    "Template for section %r failed: %s. Falling back to JSON dump.",
                    self.section_id,
                    exc,
                )
                base = json.dumps(data, ensure_ascii=False, indent=2)

        if question:
            return f"{base}\n\nUser question: {question}"
        return f"{base}\n\nExplain this section clearly and concisely."

    # ------------------------------------------------------------------ messages

    def build_messages(self, question: str | None = None) -> list[dict]:
        """Return the list of messages to send to the provider.

        Shape:
            [user, assistant, user, assistant, ..., user]

        The last user message is the real, data-bearing one. Every pair before
        it is a few-shot example from the SectionConfig.
        """
        messages: list[dict] = []
        for example in self.section.examples:
            messages.append({"role": "user", "content": example["user"]})
            messages.append({"role": "assistant", "content": example["assistant"]})
        messages.append(
            {"role": "user", "content": self.build_context_message(question)}
        )
        return messages
