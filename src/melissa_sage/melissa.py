"""Melissa facade — the main user-facing class.

Composes SectionRegistry + BaseCache + BaseProvider + PromptBuilder into a
single, small API surface for registering sections, caching data, and asking
for natural-language explanations (sync, async, streaming, async streaming).
"""

from __future__ import annotations

import logging

from .cache import BACKEND_MAP, BaseCache, create_cache, register_cache_backend
from .config import Config
from .loaders import load_config_file, load_examples, load_template
from .prompt import PromptBuilder
from .providers import (
    BaseProvider,
    ProviderError,
    get_provider,
    register_provider,
)
from .registry import SectionRegistry

logger = logging.getLogger("melissa_sage")


class Melissa:
    """The main class: register sections, cache data, call explain()."""

    # ------------------------------------------------------------- construction

    def __init__(self, config: dict | None = None, **kwargs) -> None:
        merged = {**(config or {}), **kwargs}
        self._config = Config(merged)
        self._registry = SectionRegistry()
        self._base_dir = merged.get("_base_dir", ".")

        # Cache: user-provided instance takes priority, otherwise build from config.
        if isinstance(merged.get("cache"), BaseCache):
            self._cache: BaseCache = merged["cache"]
        else:
            self._cache = create_cache(
                backend=self._config.cache_backend,
                url=self._config.get("cache_url"),
                prefix=self._config.cache_prefix,
                ttl=self._config.cache_ttl,
            )

        # Provider: user-provided instance takes priority, otherwise build from config.
        if isinstance(merged.get("provider_instance"), BaseProvider):
            self._provider: BaseProvider = merged["provider_instance"]
        else:
            self._provider = get_provider(
                name=self._config.provider,
                model=self._config.model,
                api_key=self._config.api_key,
                api_base=self._config.api_base,
            )

    # --------------------------------------------------------------- from_config

    @classmethod
    def from_config(cls, path: str) -> "Melissa":
        """Load a YAML/TOML/JSON config file and register all sections."""
        from . import ConfigError  # local import to avoid a circular import

        data = load_config_file(path)

        flat: dict = {}
        assistant = data.get("assistant") or {}
        if not assistant:
            raise ConfigError(
                "No 'assistant:' block found in config file. The top-level key "
                "must be named exactly 'assistant:' (this is hardcoded). "
                "Add one with at least 'provider' and 'api_key'. Example:\n\n"
                "  assistant:\n"
                "    provider: anthropic\n"
                "    model: claude-sonnet-4-20250514\n"
                "    api_key: ${ANTHROPIC_API_KEY}\n\n"
                "See the README 'Provider cookbook' section for openrouter, openai, "
                "and custom (self-hosted) examples."
            )
        for key in (
            "provider",
            "model",
            "api_key",
            "api_base",
            "max_tokens",
        ):
            if key in assistant:
                flat[key] = assistant[key]

        cache = data.get("cache") or {}
        if "backend" in cache:
            flat["cache_backend"] = cache["backend"]
        if "url" in cache:
            flat["cache_url"] = cache["url"]
        if "prefix" in cache:
            flat["cache_prefix"] = cache["prefix"]
        if "ttl" in cache:
            flat["cache_ttl"] = cache["ttl"]

        prompt_cfg = data.get("prompt") or {}
        if "system" in prompt_cfg:
            flat["system_prompt"] = prompt_cfg["system"]

        flat["_base_dir"] = data.get("_base_dir", ".")

        instance = cls(flat)

        sections = data.get("sections") or {}
        for section_id, section_def in sections.items():
            instance.register(
                section_id=section_id,
                label=section_def.get("label", section_id),
                examples=section_def.get("examples"),
                template=section_def.get("template"),
                required_keys=section_def.get("required_keys"),
                system_prompt_override=section_def.get("system_prompt_override"),
            )
        return instance

    # ----------------------------------------------------------- section registration

    def register(
        self,
        section_id: str,
        label: str = "",
        examples=None,
        template=None,
        required_keys: list[str] | None = None,
        system_prompt_override: str | None = None,
    ) -> None:
        resolved_examples = load_examples(examples, base_dir=self._base_dir)
        resolved_template = load_template(template, base_dir=self._base_dir)
        self._registry.register(
            section_id=section_id,
            label=label,
            template=resolved_template,
            examples=resolved_examples,
            required_keys=required_keys,
            system_prompt_override=system_prompt_override,
        )

    def list_sections(self) -> list[dict]:
        return self._registry.list_sections()

    # -------------------------------------------------------------------- cache API

    def cache_data(
        self,
        section_id: str,
        data: dict,
        context_key: str = "default",
        ttl: int | None = None,
    ) -> None:
        section = self._registry.get_or_raise(section_id)
        if section.required_keys:
            missing = [k for k in section.required_keys if k not in data]
            if missing:
                raise ValueError(
                    f"cache_data: section {section_id!r} is missing required keys: {missing}. "
                    f"Required: {section.required_keys}"
                )
        self._cache.set_context(
            context_key,
            section_id,
            data,
            ttl if ttl is not None else self._config.cache_ttl,
        )

    def get_cached_data(
        self, section_id: str, context_key: str = "default"
    ) -> dict | None:
        return self._cache.get_context(context_key, section_id)

    def invalidate(self, section_id: str, context_key: str = "default") -> None:
        self._cache.delete_context(context_key, section_id)

    # --------------------------------------------------------------- explain

    def _build_prompt(
        self, section_id: str, context_key: str
    ) -> tuple[PromptBuilder, str, list[dict]]:
        builder = PromptBuilder(
            section_id=section_id,
            context_key=context_key,
            registry=self._registry,
            cache=self._cache,
            default_system_prompt=self._config.system_prompt,
        )
        return builder, builder.build_system_prompt(), []  # messages filled per-call

    def _make_result(
        self,
        section_id: str,
        section_label: str,
        text: str,
        usage: dict,
        cached: bool,
    ) -> dict:
        return {
            "reply": text,
            "section_id": section_id,
            "section_label": section_label,
            "provider": repr(self._provider),
            "cached": cached,
            "usage": usage,
        }

    def explain(
        self,
        section_id: str,
        context_key: str = "default",
        question: str | None = None,
    ) -> dict:
        section = self._registry.get_or_raise(section_id)
        builder = PromptBuilder(
            section_id=section_id,
            context_key=context_key,
            registry=self._registry,
            cache=self._cache,
            default_system_prompt=self._config.system_prompt,
        )
        system_prompt = builder.build_system_prompt()
        messages = builder.build_messages(question=question)
        cached = builder.get_cached_data() is not None
        try:
            result = self._provider.complete(
                system_prompt, messages, self._config.max_tokens
            )
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError(
                str(exc),
                provider="unknown",
                original_error=exc,
                retryable=False,
            ) from exc
        return self._make_result(
            section_id=section_id,
            section_label=section.label,
            text=result["text"],
            usage=result["usage"],
            cached=cached,
        )

    async def aexplain(
        self,
        section_id: str,
        context_key: str = "default",
        question: str | None = None,
    ) -> dict:
        section = self._registry.get_or_raise(section_id)
        builder = PromptBuilder(
            section_id=section_id,
            context_key=context_key,
            registry=self._registry,
            cache=self._cache,
            default_system_prompt=self._config.system_prompt,
        )
        system_prompt = builder.build_system_prompt()
        messages = builder.build_messages(question=question)
        cached = builder.get_cached_data() is not None
        try:
            result = await self._provider.acomplete(
                system_prompt, messages, self._config.max_tokens
            )
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError(
                str(exc),
                provider="unknown",
                original_error=exc,
                retryable=False,
            ) from exc
        return self._make_result(
            section_id=section_id,
            section_label=section.label,
            text=result["text"],
            usage=result["usage"],
            cached=cached,
        )

    def explain_stream(
        self,
        section_id: str,
        context_key: str = "default",
        question: str | None = None,
    ):
        self._registry.get_or_raise(section_id)
        builder = PromptBuilder(
            section_id=section_id,
            context_key=context_key,
            registry=self._registry,
            cache=self._cache,
            default_system_prompt=self._config.system_prompt,
        )
        system_prompt = builder.build_system_prompt()
        messages = builder.build_messages(question=question)
        for chunk in self._provider.stream(
            system_prompt, messages, self._config.max_tokens
        ):
            yield chunk

    async def aexplain_stream(
        self,
        section_id: str,
        context_key: str = "default",
        question: str | None = None,
    ):
        self._registry.get_or_raise(section_id)
        builder = PromptBuilder(
            section_id=section_id,
            context_key=context_key,
            registry=self._registry,
            cache=self._cache,
            default_system_prompt=self._config.system_prompt,
        )
        system_prompt = builder.build_system_prompt()
        messages = builder.build_messages(question=question)
        async for chunk in self._provider.astream(
            system_prompt, messages, self._config.max_tokens
        ):
            yield chunk

    # ------------------------------------------------------------------ properties

    @property
    def registry(self) -> SectionRegistry:
        return self._registry

    @property
    def cache(self) -> BaseCache:
        return self._cache

    @property
    def provider(self) -> BaseProvider:
        return self._provider

    @property
    def config(self) -> Config:
        return self._config

    # ----------------------------------------------------------- static extension

    @staticmethod
    def register_cache_backend(name: str, cls: type[BaseCache]) -> None:
        register_cache_backend(name, cls)

    @staticmethod
    def register_provider(name: str, dotted_path: str) -> None:
        register_provider(name, dotted_path)
