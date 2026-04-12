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
    """Builds the system prompt and messages list for one section and context.

    `PromptBuilder` is the bridge between the `SectionRegistry`, the
    `BaseCache`, and the provider call. `Melissa` creates one per
    `explain()` call and uses it to assemble the exact payload sent to
    the LLM.

    Attributes:
        section_id: Id of the section being explained.
        context_key: Cache scope key (tenant/user/session/etc.).
        registry: Registry used to look up the section config.
        cache: Cache instance used to read the injected data.
        default_system_prompt: Fallback system prompt used when the
            section has no `system_prompt_override`.
        section: The resolved `SectionConfig` for `section_id`.
    """

    def __init__(
        self,
        section_id: str,
        context_key: str,
        registry: SectionRegistry,
        cache: BaseCache,
        default_system_prompt: str = "",
    ) -> None:
        """Build a prompt assembler for a specific section and cache scope.

        Args:
            section_id: Id of the section to explain.
            context_key: Cache scope key (tenant, user, session, etc.).
            registry: Registry used to resolve `section_id` to its
                `SectionConfig`.
            cache: Cache instance used to read injected data.
            default_system_prompt: Fallback system prompt used when the
                section does not declare a `system_prompt_override`.

        Raises:
            KeyError: When `section_id` is not registered. Fails fast at
                construction time instead of at render time.
        """
        self.section_id = section_id
        self.context_key = context_key
        self.registry = registry
        self.cache = cache
        self.default_system_prompt = default_system_prompt
        # Fail fast if the section is not registered.
        self.section: SectionConfig = registry.get_or_raise(section_id)

    def get_cached_data(self) -> dict | None:
        """Read cached data for this section and context.

        Returns:
            The cached dict, or `None` if nothing is cached for the
            `(context_key, section_id)` pair.
        """
        return self.cache.get_context(self.context_key, self.section_id)

    def build_system_prompt(self) -> str:
        """Return the base system prompt for this section.

        This method **never** includes few-shot examples. Few-shot examples
        live exclusively in `build_messages()` as conversation turns —
        including them here would double-send them to the model and waste
        tokens.

        Returns:
            The section's `system_prompt_override` if set, otherwise the
            `default_system_prompt` passed to the constructor.
        """
        if self.section.system_prompt_override:
            return self.section.system_prompt_override
        return self.default_system_prompt

    def build_context_message(self, question: str | None = None) -> str:
        """Render the final user message containing the injected context.

        Reads cached data, applies the section template, and appends the
        user's question (or a default "explain this section" instruction
        if no question is provided).

        When the template raises during render, this method logs the error
        and falls back to a JSON dump of the data. It never propagates the
        exception.

        Args:
            question: Optional user question to append to the context.

        Returns:
            The formatted string to use as the final user message.
        """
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

    def build_messages(self, question: str | None = None) -> list[dict]:
        """Return the full messages list to send to the provider.

        The shape is `[user, assistant, user, assistant, ..., user]`. Every
        pair before the final message is a few-shot example from the
        `SectionConfig`. The final message is the real, data-bearing user
        turn produced by `build_context_message(question)`.

        Args:
            question: Optional user question appended to the final message.

        Returns:
            A list of `{"role": "user"|"assistant", "content": str}` dicts.
            If the section has no few-shot examples, the list has a single
            entry (the real user message).
        """
        messages: list[dict] = []
        for example in self.section.examples:
            messages.append({"role": "user", "content": example["user"]})
            messages.append({"role": "assistant", "content": example["assistant"]})
        messages.append(
            {"role": "user", "content": self.build_context_message(question)}
        )
        return messages
