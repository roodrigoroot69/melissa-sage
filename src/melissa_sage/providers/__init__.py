"""Provider abstractions and factory for melissa-sage.

This package defines BaseProvider, ProviderError, and the factory that resolves
provider names to concrete classes using dotted-path lazy imports, so SDKs for
unused providers are never imported.
"""

from __future__ import annotations

import importlib
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Iterator


class ProviderError(Exception):
    """Raised when a provider call fails.

    Distinguishes transient failures (429 rate-limit, 5xx server errors)
    from permanent ones (401 auth, 400 bad request) via the `retryable`
    flag, which is consumed by the `with_retries` decorator.

    Attributes:
        provider: Short name of the provider (e.g. `"anthropic"`).
        original_error: The underlying exception, if any.
        retryable: `True` for transient failures, `False` for permanent ones.
    """

    def __init__(
        self,
        message: str,
        provider: str = "",
        original_error: Exception | None = None,
        retryable: bool = False,
    ) -> None:
        """Build a `ProviderError`.

        Args:
            message: Human-readable error message. Formatted as
                `"[{provider}] {message}"` in the exception's `str`.
            provider: Short name of the provider (e.g. `"anthropic"`).
            original_error: The underlying SDK exception, if any.
            retryable: `True` for transient failures (429, 5xx). `False`
                for permanent failures (401, 400). The `with_retries`
                decorator only retries errors with `retryable=True`.
        """
        self.provider = provider
        self.original_error = original_error
        self.retryable = retryable
        super().__init__(f"[{provider}] {message}")


class BaseProvider(ABC):
    """Abstract base class for all LLM providers.

    Implementations must provide the full sync/async × single/streaming
    matrix:

    |          | sync         | async          |
    |----------|--------------|----------------|
    | single   | `complete()` | `acomplete()`  |
    | stream   | `stream()`   | `astream()`    |

    `complete()` and `acomplete()` return a dict with the shape
    `{"text": str, "usage": {"input_tokens": int, "output_tokens": int}}`.

    `stream()` and `astream()` yield dicts of shape
    `{"type": "text", "content": str}` during streaming, followed by a
    single final `{"type": "done", "usage": {...}}` item.

    Attributes:
        model: Provider model identifier.
        api_key: API key, or `None` if the provider reads from env.
        api_base: Override for the provider's base URL, or `None`.
    """

    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
        api_base: str | None = None,
    ) -> None:
        """Initialize the provider.

        Args:
            model: Model identifier. When `None`, the provider's
                `default_model` class variable is used.
            api_key: API key for the provider. When `None`, the provider
                reads it from its documented environment variable.
            api_base: Override for the provider's base URL. Leave `None`
                to use the default.
        """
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
        """Send a single-response completion request synchronously.

        Args:
            system_prompt: System prompt string.
            messages: List of `{"role": str, "content": str}` dicts.
            max_tokens: Maximum tokens to generate.

        Returns:
            A dict of the form
            `{"text": str, "usage": {"input_tokens": int, "output_tokens": int}}`.

        Raises:
            ProviderError: When the provider call fails after retries. The
                `retryable` attribute indicates whether the last error was
                transient.
        """

    @abstractmethod
    async def acomplete(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 1024,
    ) -> dict:
        """Async version of `complete()`.

        Same arguments and return shape as `complete()`.

        Args:
            system_prompt: System prompt string.
            messages: List of `{"role": str, "content": str}` dicts.
            max_tokens: Maximum tokens to generate.

        Returns:
            A dict `{"text": str, "usage": {...}}`.

        Raises:
            ProviderError: When the provider call fails after retries.
        """

    @abstractmethod
    def stream(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 1024,
    ) -> Iterator[dict]:
        """Yield partial completion chunks synchronously.

        Args:
            system_prompt: System prompt string.
            messages: List of `{"role": str, "content": str}` dicts.
            max_tokens: Maximum tokens to generate.

        Yields:
            dict: Each chunk is either `{"type": "text", "content": str}`
                for text deltas during streaming, or exactly one final
                `{"type": "done", "usage": dict}` item.

        Raises:
            ProviderError: When the stream cannot be established.
                Streams are not retried after a partial failure.
        """

    @abstractmethod
    async def astream(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 1024,
    ) -> AsyncIterator[dict]:
        """Async generator version of `stream()`.

        Same arguments and yield shape as `stream()`.

        Args:
            system_prompt: System prompt string.
            messages: List of `{"role": str, "content": str}` dicts.
            max_tokens: Maximum tokens to generate.

        Yields:
            dict: Same shape as `stream()` — text deltas followed by a
                single `done` item with `usage`.

        Raises:
            ProviderError: When the stream cannot be established.
        """

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} model={self.model!r}>"


PROVIDER_MAP: dict[str, str] = {
    "anthropic": "melissa_sage.providers.anthropic.AnthropicProvider",
    "openai": "melissa_sage.providers.openai_provider.OpenAIProvider",
    "openrouter": "melissa_sage.providers.openrouter.OpenRouterProvider",
    "custom": "melissa_sage.providers.custom.CustomProvider",
}
"""Mapping of provider names to dotted paths of concrete classes.

Used by `get_provider()` to instantiate a provider by name via
`importlib.import_module`. Keeping the values as dotted paths (rather
than imported classes) preserves lazy loading — an unused provider's
SDK is never imported.
"""


def get_provider(name: str = "anthropic", **kwargs: object) -> BaseProvider:
    """Instantiate a provider by name via dotted-path import.

    Args:
        name: One of the keys in `PROVIDER_MAP` (e.g. `"anthropic"`,
            `"openai"`, `"openrouter"`, `"custom"`, or any name added
            via `register_provider`).
        **kwargs: Forwarded to the provider's `__init__`. Typical keys
            are `model`, `api_key`, and `api_base`.

    Returns:
        An instance of the concrete provider class.

    Raises:
        ValueError: When `name` is not in `PROVIDER_MAP`. The error
            message lists the currently registered provider names.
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
    """Register a third-party provider for `get_provider()` lookup.

    Args:
        name: The name to register the provider under. Passing this name
            to `get_provider()` will import and instantiate the class at
            `dotted_path`.
        dotted_path: A dotted import path to a `BaseProvider` subclass
            (e.g. `"my_pkg.providers.MyProvider"`).
    """
    PROVIDER_MAP[name] = dotted_path


__all__ = [
    "BaseProvider",
    "ProviderError",
    "PROVIDER_MAP",
    "get_provider",
    "register_provider",
]
