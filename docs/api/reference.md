# API Reference

This page is auto-generated from the docstrings in `src/melissa_sage/` via [mkdocstrings](https://mkdocstrings.github.io/). Every public class, function, and method is documented here with its full signature, parameters, and return types.

## Main facade

::: melissa_sage.Melissa

---

## Exceptions

::: melissa_sage.ConfigError

::: melissa_sage.providers.ProviderError

---

## Configuration

::: melissa_sage.config.Config

::: melissa_sage.config.DEFAULTS

---

## Section registry

::: melissa_sage.registry.SectionConfig

::: melissa_sage.registry.SectionRegistry

::: melissa_sage.registry.melissa_registry

---

## Prompt builder

::: melissa_sage.prompt.PromptBuilder

---

## Cache backends

::: melissa_sage.cache.BaseCache

::: melissa_sage.cache.MemoryCache

::: melissa_sage.cache.RedisCache

::: melissa_sage.cache.create_cache

::: melissa_sage.cache.register_cache_backend

::: melissa_sage.cache.BACKEND_MAP

---

## Providers

::: melissa_sage.providers.BaseProvider

::: melissa_sage.providers.get_provider

::: melissa_sage.providers.register_provider

::: melissa_sage.providers.PROVIDER_MAP

### Concrete providers

::: melissa_sage.providers.anthropic.AnthropicProvider

::: melissa_sage.providers.openai_provider.OpenAIProvider

::: melissa_sage.providers.openrouter.OpenRouterProvider

::: melissa_sage.providers.custom.CustomProvider

### Retry decorator

::: melissa_sage.providers.retry.with_retries

---

## Loaders

::: melissa_sage.loaders.resolve_env_vars

::: melissa_sage.loaders.load_examples

::: melissa_sage.loaders.load_template

::: melissa_sage.loaders.load_config_file
