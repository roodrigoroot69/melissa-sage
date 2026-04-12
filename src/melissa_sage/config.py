"""Configuration management for melissa-sage.

Dict-backed Config class with sensible defaults, zero framework dependencies.
"""

from __future__ import annotations

DEFAULTS: dict = {
    "provider": "anthropic",
    "model": "claude-sonnet-4-20250514",
    "api_key": None,
    "api_base": None,
    "max_tokens": 1024,
    "cache_backend": "memory",
    "cache_url": "redis://localhost:6379/1",
    "cache_prefix": "msa",
    "cache_ttl": 3600,
    "system_prompt": (
        "You are an assistant embedded in a web platform. "
        "Your job is to explain data the user is currently viewing on screen.\n\n"
        "RULES:\n"
        "- Use the EXACT values from the injected context\n"
        "- Conversational format, clear and concise\n"
        "- If there are calculations, show step-by-step breakdown\n"
        "- Maximum 200 words\n"
        "- Respond in the same language as the user"
    ),
}
"""Default configuration values used by `Config` when no overrides are supplied.

Every key in this dict has a sensible default so `Melissa()` can be constructed
with zero arguments. Keys cover four concerns:

- **Provider**: `provider`, `model`, `api_key`, `api_base`, `max_tokens`.
- **Cache**: `cache_backend`, `cache_url`, `cache_prefix`, `cache_ttl`.
- **Prompt**: `system_prompt` (in English by default; override per-section via
    `SectionConfig.system_prompt_override` or globally via the `prompt.system`
    key in a YAML config file).
"""


class Config:
    """Dict-backed configuration with defaults and attribute access.

    `Config` merges a user-supplied overrides dict over the built-in
    `DEFAULTS`, then exposes every key as both an attribute and via
    dict-style `.get()`. It is intentionally framework-free — no pydantic,
    no dataclasses, no validation beyond "key exists or not".

    Attributes:
        provider: Name of the LLM provider (e.g. `"anthropic"`).
        model: Model identifier to pass to the provider.
        api_key: API key, or `None` if the provider reads it from the
            environment.
        api_base: Override for the provider's base URL, or `None` to use the
            default.
        max_tokens: Maximum tokens to request from the provider.
        cache_backend: Name of the cache backend (`"memory"` or `"redis"`).
        cache_url: Connection URL for the cache (used by the Redis backend).
        cache_prefix: String prefix prepended to every cache key.
        cache_ttl: Default time-to-live (seconds) for cached entries.
        system_prompt: Default system prompt sent with every `explain()` call.

    Example:
        >>> config = Config()
        >>> config.provider
        'anthropic'
        >>> config = Config({"provider": "openai", "max_tokens": 2048})
        >>> config.provider
        'openai'
        >>> config.get("missing", "fallback")
        'fallback'
    """

    def __init__(self, overrides: dict | None = None) -> None:
        """Build a `Config` by merging overrides over `DEFAULTS`.

        Args:
            overrides: Optional dict whose keys replace the corresponding
                entries in `DEFAULTS`. Keys not present in `overrides` keep
                their default values.
        """
        self._data: dict = {**DEFAULTS, **(overrides or {})}

    def __getattr__(self, name: str):
        # __getattr__ is only called when normal attribute lookup fails,
        # so self._data is always already set by __init__.
        try:
            return self._data[name]
        except KeyError as exc:
            raise AttributeError(
                f"'Config' object has no attribute {name!r}"
            ) from exc

    def get(self, key: str, default: object = None) -> object:
        """Return the config value for `key`, or `default` if absent.

        Unlike attribute access (`config.provider`), this method does not
        raise when the key is missing — it returns the supplied `default`.

        Args:
            key: Configuration key to look up.
            default: Value to return when `key` is not present.

        Returns:
            The config value, or `default` when the key is missing.
        """
        return self._data.get(key, default)

    def to_dict(self) -> dict:
        """Return a shallow copy of the internal config dict.

        Returns:
            A new dict containing every current config key/value. Mutating
            the returned dict does not affect the `Config` instance.
        """
        return dict(self._data)

    def __repr__(self) -> str:
        return f"Config({self._data!r})"
