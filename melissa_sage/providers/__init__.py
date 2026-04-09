"""Provider abstractions and factory for melissa-sage.

This package defines BaseProvider, ProviderError, and the factory that resolves
provider names to concrete classes using dotted-path lazy imports, so SDKs for
unused providers are never imported.
"""

from __future__ import annotations

import importlib
from abc import ABC, abstractmethod


class ProviderError(Exception):
    """Raised when a provider call fails.

    Attributes:
        provider: short name of the provider (e.g. "anthropic")
        original_error: the underlying exception, if any
        retryable: True for transient failures (429, 5xx), False for permanent
            failures (401, 400). Consumed by the retry decorator.
    """

    def __init__(
        self,
        message: str,
        provider: str = "",
        original_error: Exception | None = None,
        retryable: bool = False,
    ) -> None:
        self.provider = provider
        self.original_error = original_error
        self.retryable = retryable
        super().__init__(f"[{provider}] {message}")


class BaseProvider(ABC):
    """Abstract base class for all LLM providers.

    Implementations must provide the full sync/async × single/streaming matrix:
        complete()    acomplete()    stream()    astream()

    complete() and acomplete() return a dict: {"text": str, "usage": dict}
    stream() and astream() yield: {"type": "text"/"done", ...}
    """

    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
        api_base: str | None = None,
    ) -> None:
        self.model = model
        self.api_key = api_key
        self.api_base = api_base

    @abstractmethod
    def complete(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 1024,
    ) -> dict:
        """Single-response sync completion.

        Returns:
            {"text": str, "usage": {"input_tokens": int, "output_tokens": int}}
        """

    @abstractmethod
    async def acomplete(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 1024,
    ) -> dict:
        """Async version of complete(). Same return contract."""

    @abstractmethod
    def stream(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 1024,
    ):
        """Sync generator that yields partial chunks.

        Yields:
            {"type": "text", "content": str}  # during streaming
            {"type": "done", "usage": {...}}  # final item
        """

    @abstractmethod
    async def astream(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 1024,
    ):
        """Async generator with the same yield contract as stream()."""

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} model={self.model!r}>"


PROVIDER_MAP: dict[str, str] = {
    "anthropic": "melissa_sage.providers.anthropic.AnthropicProvider",
    "openai": "melissa_sage.providers.openai_provider.OpenAIProvider",
    "openrouter": "melissa_sage.providers.openrouter.OpenRouterProvider",
    "custom": "melissa_sage.providers.custom.CustomProvider",
}


def get_provider(name: str = "anthropic", **kwargs) -> BaseProvider:
    """Instantiate a provider by name via dotted-path import.

    SDKs for unused providers are never imported thanks to the dotted-path
    lookup combined with lazy imports inside each provider.
    """
    if name not in PROVIDER_MAP:
        known = sorted(PROVIDER_MAP.keys())
        raise ValueError(
            f"Unknown provider {name!r}. Known providers: {known}"
        )
    dotted = PROVIDER_MAP[name]
    module_path, class_name = dotted.rsplit(".", 1)
    module = importlib.import_module(module_path)
    cls = getattr(module, class_name)
    return cls(**kwargs)


def register_provider(name: str, dotted_path: str) -> None:
    """Register a third-party provider for get_provider lookup."""
    PROVIDER_MAP[name] = dotted_path


__all__ = [
    "BaseProvider",
    "ProviderError",
    "PROVIDER_MAP",
    "get_provider",
    "register_provider",
]
