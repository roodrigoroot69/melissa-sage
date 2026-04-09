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


class Config:
    """Dict-backed configuration with defaults and attribute access.

    Usage:
        config = Config()                            # all defaults
        config = Config({"provider": "openai"})      # override defaults
        config.provider                              # "openai"
        config.get("missing", "fallback")            # "fallback"
    """

    def __init__(self, overrides: dict | None = None) -> None:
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

    def get(self, key: str, default=None):
        return self._data.get(key, default)

    def to_dict(self) -> dict:
        return dict(self._data)

    def __repr__(self) -> str:
        return f"Config({self._data!r})"
