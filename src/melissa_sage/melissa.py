"""Melissa facade — the main user-facing class.

Composes SectionRegistry + BaseCache + BaseProvider + PromptBuilder into a
single, small API surface for registering sections, caching data, and asking
for natural-language explanations (sync, async, streaming, async streaming).
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Iterator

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
    """Main user-facing class: register sections, cache data, call explain().

    `Melissa` composes a `SectionRegistry`, a `BaseCache`, a
    `BaseProvider`, and a `PromptBuilder` into a small API surface. Users
    register sections (what to explain), cache data (the real values for
    each section), and then call `explain()` (or `aexplain()`,
    `explain_stream()`, `aexplain_stream()`) to get a natural-language
    explanation that includes the real data.

    The class accepts either a config dict (via `Melissa({...})`),
    keyword arguments (via `Melissa(provider="anthropic", ...)`), or a
    YAML/TOML/JSON config file (via `Melissa.from_config("path.yaml")`).

    Example:
        ```python
        from melissa_sage import Melissa

        melissa = Melissa.from_config("melissa_sage.yaml")
        melissa.cache_data(
            "salarios",
            {"employees": [{"name": "Sofía", "salary": 15800}]},
            context_key="tenant_1",
        )
        result = melissa.explain("salarios", context_key="tenant_1")
        print(result["reply"])
        ```
    """

    def __init__(self, config: dict | None = None, **kwargs: object) -> None:
        """Build a Melissa instance.

        The `config` dict and `kwargs` are merged (with `kwargs` taking
        precedence) and fed to `Config`. A pre-built cache or provider
        instance can be injected via the `cache` and `provider_instance`
        keys to bypass the factory — useful for tests.

        Args:
            config: Optional dict of config overrides. Any keys missing
                from this dict fall back to `melissa_sage.config.DEFAULTS`.
            **kwargs: Same as `config`, but passed as keyword arguments.
                Merged over `config`.

        Example:
            ```python
            # Via config dict:
            Melissa({"provider": "openai", "model": "gpt-4o"})

            # Via kwargs:
            Melissa(provider="openai", model="gpt-4o")

            # With a pre-built provider (e.g. for tests):
            Melissa(provider_instance=MockProvider(), cache=MemoryCache())
            ```
        """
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
        """Build a `Melissa` from a YAML / TOML / JSON config file.

        The config file is loaded, `${VAR}` substitutions are resolved,
        and the `[assistant]`, `[cache]`, `[prompt]`, and `[sections.*]`
        blocks are flattened into kwargs for the constructor. Every
        section declared under `[sections.*]` is registered via
        `register()`.

        Args:
            path: Filesystem path to the config file. Supported
                extensions: `.yaml`, `.yml`, `.json`, `.toml`.

        Returns:
            A fully configured `Melissa` instance.

        Raises:
            ConfigError: When the config file has no `assistant:`
                top-level key. The top-level key must be named exactly
                `assistant:` — this is hardcoded.
            EnvironmentError: When a `${VAR}` in the config references
                an unset environment variable.
            FileNotFoundError: When `path` does not exist.
            ValueError: When the file extension is unsupported.
        """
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
        examples: object = None,
        template: object = None,
        required_keys: list[str] | None = None,
        system_prompt_override: str | None = None,
    ) -> None:
        """Register a section with the internal registry.

        Runs `examples` and `template` through `load_examples` and
        `load_template` so both accept the full range of supported
        source types (file paths, inline lists, inline dicts, etc.).

        Args:
            section_id: Unique identifier for the section.
            label: Human-readable label shown in the context message.
            examples: Few-shot examples. Accepts any form supported by
                `load_examples` (list of dicts, file path, URL, etc.).
            template: Template source. Accepts any form supported by
                `load_template` (callable, string path, inline Jinja
                string, dict with `content` key).
            required_keys: Optional list of keys that cached data must
                contain. `cache_data` validates against this list.
            system_prompt_override: Optional per-section system prompt.
        """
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
        """Return every registered section's id and label.

        Returns:
            A list of dicts `[{"id": str, "label": str}, ...]`.
        """
        return self._registry.list_sections()

    # -------------------------------------------------------------------- cache API

    def cache_data(
        self,
        section_id: str,
        data: dict,
        context_key: str = "default",
        ttl: int | None = None,
    ) -> None:
        """Cache the real data for a section.

        If the section declared `required_keys`, this method validates
        that every required key is present in `data` before writing to
        the cache. Missing keys produce a clear `ValueError` at cache
        time, long before the template would fail at `explain()` time.

        Args:
            section_id: Section identifier.
            data: Data dict that the section template will render.
            context_key: Cache scope (tenant, user, session, etc.).
                Defaults to `"default"`.
            ttl: Time-to-live in seconds. When `None`, `cache_ttl` from
                the config is used.

        Raises:
            KeyError: When `section_id` is not registered.
            ValueError: When the section has `required_keys` and one or
                more of them are missing from `data`. The error message
                lists the missing keys.
        """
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
        """Read cached data for a section.

        Args:
            section_id: Section identifier.
            context_key: Cache scope (tenant, user, session, etc.).

        Returns:
            The cached dict, or `None` if nothing is cached for the
            `(context_key, section_id)` pair.
        """
        return self._cache.get_context(context_key, section_id)

    def invalidate(self, section_id: str, context_key: str = "default") -> None:
        """Delete cached data for a section.

        Args:
            section_id: Section identifier.
            context_key: Cache scope (tenant, user, session, etc.).
        """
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
        """Generate a natural-language explanation for a section.

        The flow is: look up the section, build the prompt (system +
        few-shot examples + rendered context + question), call the
        provider, and return a structured result dict including token
        usage.

        Args:
            section_id: Section identifier previously registered with
                `register()`.
            context_key: Cache scope (tenant, user, session, etc.).
                Used to locate the cached data.
            question: Optional user question appended to the context.
                When `None`, the model is asked to explain the section
                generally.

        Returns:
            A dict with keys:

            - `reply` (str): The model's generated text.
            - `section_id` (str): Echoed from the argument.
            - `section_label` (str): From the registered `SectionConfig`.
            - `provider` (str): `repr(self._provider)`.
            - `cached` (bool): Whether the cache had data for this call.
            - `usage` (dict): `{"input_tokens": int, "output_tokens": int}`.

        Raises:
            KeyError: When `section_id` is not registered.
            ProviderError: When the LLM call fails after retries. Catch
                and inspect `e.retryable` to decide how to handle it.
        """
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
        """Async version of `explain()`.

        Same arguments, same return shape, same error contract. Uses
        the provider's `acomplete()` under the hood. Use this in async
        web frameworks (FastAPI, Starlette, async Django handlers) to
        avoid blocking the event loop.

        Args:
            section_id: Section identifier.
            context_key: Cache scope.
            question: Optional user question.

        Returns:
            Same dict shape as `explain()`.

        Raises:
            KeyError: When `section_id` is not registered.
            ProviderError: When the async LLM call fails after retries.
        """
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
    ) -> Iterator[dict]:
        """Stream an explanation as it is generated (sync generator).

        Delegates to the provider's `stream()` method and re-yields
        every chunk unchanged. Use for progressive rendering in CLIs
        and scripts.

        Args:
            section_id: Section identifier.
            context_key: Cache scope.
            question: Optional user question.

        Yields:
            dict: Each chunk is either `{"type": "text", "content": str}`
                for text deltas or a single final
                `{"type": "done", "usage": dict}` item.

        Raises:
            KeyError: When `section_id` is not registered.
            ProviderError: When the stream cannot be established.
        """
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
    ) -> AsyncIterator[dict]:
        """Stream an explanation asynchronously (async generator).

        Delegates to the provider's `astream()` method and re-yields
        every chunk unchanged. Use for progressive rendering in async
        web frameworks like FastAPI.

        Args:
            section_id: Section identifier.
            context_key: Cache scope.
            question: Optional user question.

        Yields:
            dict: Same shape as `explain_stream()` — text deltas
                followed by a final `done` item with `usage`.

        Raises:
            KeyError: When `section_id` is not registered.
            ProviderError: When the stream cannot be established.

        Example:
            ```python
            async for chunk in melissa.aexplain_stream("salarios", context_key="t1"):
                if chunk["type"] == "text":
                    await response.write(chunk["content"])
            ```
        """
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
        """The internal `SectionRegistry` instance."""
        return self._registry

    @property
    def cache(self) -> BaseCache:
        """The cache backend used for `cache_data()` and friends."""
        return self._cache

    @property
    def provider(self) -> BaseProvider:
        """The LLM provider used for `explain()` and friends."""
        return self._provider

    @property
    def config(self) -> Config:
        """The merged `Config` instance."""
        return self._config

    @staticmethod
    def register_cache_backend(name: str, cls: type[BaseCache]) -> None:
        """Register a third-party cache backend globally.

        Delegates to `melissa_sage.cache.register_cache_backend`.

        Args:
            name: Name to register under.
            cls: Subclass of `BaseCache`.
        """
        register_cache_backend(name, cls)

    @staticmethod
    def register_provider(name: str, dotted_path: str) -> None:
        """Register a third-party provider globally.

        Delegates to `melissa_sage.providers.register_provider`.

        Args:
            name: Name to register under.
            dotted_path: Dotted import path to a `BaseProvider` subclass,
                e.g. `"my_pkg.providers.MyProvider"`.
        """
        register_provider(name, dotted_path)
