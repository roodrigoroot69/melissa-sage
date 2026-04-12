"""OpenAI (and OpenAI-compatible) provider for melissa-sage.

This is the concrete base for OpenAIProvider, OpenRouterProvider, and
CustomProvider — all of which use the `/v1/chat/completions` API format.
Subclasses override the class vars (`default_model`, `env_key_name`, etc.)
and the `__init__` hook to set provider-specific headers and base URLs.
"""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator, Iterator

from . import BaseProvider, ProviderError
from .retry import with_retries

logger = logging.getLogger("melissa_sage")


def _import_openai():
    try:
        import openai  # type: ignore[import]
        from openai import APIError, AsyncOpenAI, OpenAI  # type: ignore[import]
    except ImportError as exc:
        raise ProviderError(
            "The `openai` package is not installed. "
            "Install it with: pip install openai",
            provider="openai",
            original_error=exc,
            retryable=False,
        ) from exc
    return openai, OpenAI, AsyncOpenAI, APIError


def _classify_openai_error(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    if status is None:
        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", None) if response else None
    if status is None:
        return False
    return status == 429 or 500 <= status < 600


def _extract_usage(response) -> dict:
    usage = getattr(response, "usage", None)
    if usage is None:
        return {"input_tokens": 0, "output_tokens": 0}
    return {
        "input_tokens": getattr(usage, "prompt_tokens", 0) or 0,
        "output_tokens": getattr(usage, "completion_tokens", 0) or 0,
    }


class OpenAIProvider(BaseProvider):
    """Concrete provider for the OpenAI chat completions API.

    Serves as the DRY base for `OpenRouterProvider` and `CustomProvider`
    because all three use the same `/v1/chat/completions` wire format.
    Subclasses override only the class variables (`default_model`,
    `env_key_name`, `provider_name`, `extra_headers`) and — if needed —
    the `__init__` hook to set provider-specific base URLs or headers.

    Attributes:
        default_model: Model identifier used when no `model` is supplied.
        env_key_name: Name of the environment variable that holds the
            API key.
        provider_name: Short name used in `ProviderError` messages.
        extra_headers: Extra HTTP headers forwarded on every request, or
            `None`.
    """

    default_model: str = "gpt-4o"
    """Default model identifier for direct OpenAI calls."""

    env_key_name: str = "OPENAI_API_KEY"
    """Environment variable read for the API key when none is supplied."""

    provider_name: str = "openai"
    """Short provider name used in `ProviderError` messages."""

    extra_headers: dict | None = None
    """Extra HTTP headers sent on every request (subclass override)."""

    def __init__(self, **kwargs: object) -> None:
        """Initialize the OpenAI provider.

        Args:
            **kwargs: Forwarded to `BaseProvider.__init__`. `api_key`
                and `model` fall back to `env_key_name` (read from env)
                and `default_model` respectively when not supplied.
        """
        super().__init__(**kwargs)
        self.api_key = self.api_key or os.environ.get(self.env_key_name)
        self.model = self.model or self.default_model

    # ------------------------------------------------------------------ helpers

    def _client_kwargs(self) -> dict:
        kw = {"api_key": self.api_key}
        if self.api_base:
            kw["base_url"] = self.api_base
        return kw

    def _request_extra(self) -> dict:
        extra = {}
        if self.extra_headers:
            extra["extra_headers"] = self.extra_headers
        return extra

    def _prepare_messages(
        self, system_prompt: str, messages: list[dict]
    ) -> list[dict]:
        return [{"role": "system", "content": system_prompt}] + messages

    # ------------------------------------------------------------------ complete

    @with_retries()
    def complete(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 1024,
    ) -> dict:
        """Send a completion request to the OpenAI chat API.

        The `system_prompt` is prepended as the first message with
        `role="system"`. Decorated with `@with_retries()`.

        Args:
            system_prompt: System prompt string.
            messages: List of `{"role", "content"}` dicts.
            max_tokens: Maximum tokens to generate.

        Returns:
            `{"text": str, "usage": {"input_tokens": int, "output_tokens": int}}`.
            If the server omits the `usage` block, both token counts
            default to 0.

        Raises:
            ProviderError: When the SDK is missing or the API errors.
        """
        _, OpenAI, _, APIError = _import_openai()
        client = OpenAI(**self._client_kwargs())
        full_messages = self._prepare_messages(system_prompt, messages)
        try:
            response = client.chat.completions.create(
                model=self.model,
                messages=full_messages,
                max_tokens=max_tokens,
                **self._request_extra(),
            )
        except APIError as exc:
            raise ProviderError(
                str(exc),
                provider=self.provider_name,
                original_error=exc,
                retryable=_classify_openai_error(exc),
            ) from exc
        text = response.choices[0].message.content or ""
        return {"text": text, "usage": _extract_usage(response)}

    @with_retries()
    async def acomplete(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 1024,
    ) -> dict:
        """Async version of `complete()`, using `AsyncOpenAI`.

        Args:
            system_prompt: System prompt string.
            messages: List of `{"role", "content"}` dicts.
            max_tokens: Maximum tokens to generate.

        Returns:
            `{"text": str, "usage": {...}}`.

        Raises:
            ProviderError: When the SDK is missing or the API errors.
        """
        _, _, AsyncOpenAI, APIError = _import_openai()
        client = AsyncOpenAI(**self._client_kwargs())
        full_messages = self._prepare_messages(system_prompt, messages)
        try:
            response = await client.chat.completions.create(
                model=self.model,
                messages=full_messages,
                max_tokens=max_tokens,
                **self._request_extra(),
            )
        except APIError as exc:
            raise ProviderError(
                str(exc),
                provider=self.provider_name,
                original_error=exc,
                retryable=_classify_openai_error(exc),
            ) from exc
        text = response.choices[0].message.content or ""
        return {"text": text, "usage": _extract_usage(response)}

    # ------------------------------------------------------------------- stream

    def stream(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 1024,
    ) -> Iterator[dict]:
        """Yield partial completion chunks from the OpenAI chat API.

        Not decorated with retries — a partial stream cannot be resumed.

        Args:
            system_prompt: System prompt string.
            messages: List of `{"role", "content"}` dicts.
            max_tokens: Maximum tokens to generate.

        Yields:
            dict: Each chunk is either `{"type": "text", "content": str}`
                for a delta token or `{"type": "done", "usage": dict}` for
                the final usage summary. OpenAI does not always include
                usage in streaming responses, so `input_tokens` and
                `output_tokens` default to 0 when absent.

        Raises:
            ProviderError: When the stream cannot be established.
        """
        _, OpenAI, _, APIError = _import_openai()
        client = OpenAI(**self._client_kwargs())
        full_messages = self._prepare_messages(system_prompt, messages)
        try:
            stream = client.chat.completions.create(
                model=self.model,
                messages=full_messages,
                max_tokens=max_tokens,
                stream=True,
                **self._request_extra(),
            )
        except APIError as exc:
            raise ProviderError(
                str(exc),
                provider=self.provider_name,
                original_error=exc,
                retryable=_classify_openai_error(exc),
            ) from exc
        for chunk in stream:
            try:
                delta = chunk.choices[0].delta
                content = getattr(delta, "content", None)
            except (IndexError, AttributeError):
                content = None
            if content:
                yield {"type": "text", "content": content}
        # OpenAI doesn't always include usage on streaming responses.
        yield {"type": "done", "usage": {"input_tokens": 0, "output_tokens": 0}}

    async def astream(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 1024,
    ) -> AsyncIterator[dict]:
        """Async generator version of `stream()`, using `AsyncOpenAI`.

        Args:
            system_prompt: System prompt string.
            messages: List of `{"role", "content"}` dicts.
            max_tokens: Maximum tokens to generate.

        Yields:
            dict: Same shape as `stream()` — text deltas followed by a
                final `done` item with `usage`.

        Raises:
            ProviderError: When the stream cannot be established.
        """
        _, _, AsyncOpenAI, APIError = _import_openai()
        client = AsyncOpenAI(**self._client_kwargs())
        full_messages = self._prepare_messages(system_prompt, messages)
        try:
            stream = await client.chat.completions.create(
                model=self.model,
                messages=full_messages,
                max_tokens=max_tokens,
                stream=True,
                **self._request_extra(),
            )
        except APIError as exc:
            raise ProviderError(
                str(exc),
                provider=self.provider_name,
                original_error=exc,
                retryable=_classify_openai_error(exc),
            ) from exc
        async for chunk in stream:
            try:
                delta = chunk.choices[0].delta
                content = getattr(delta, "content", None)
            except (IndexError, AttributeError):
                content = None
            if content:
                yield {"type": "text", "content": content}
        yield {"type": "done", "usage": {"input_tokens": 0, "output_tokens": 0}}
