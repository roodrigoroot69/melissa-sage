"""Anthropic provider for melissa-sage.

Uses the `anthropic` SDK lazily — the package is only imported when the provider
is actually used. Sync and async methods use `Anthropic` and `AsyncAnthropic`
respectively. Streaming uses the SDK's context-manager-based stream API.
"""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator, Iterator

from . import BaseProvider, ProviderError
from .retry import with_retries

logger = logging.getLogger("melissa_sage")


def _import_anthropic():
    try:
        import anthropic  # type: ignore[import]
    except ImportError as exc:
        raise ProviderError(
            "The `anthropic` package is not installed. "
            "Install it with: pip install anthropic",
            provider="anthropic",
            original_error=exc,
            retryable=False,
        ) from exc
    return anthropic


def _classify_anthropic_error(exc: Exception) -> bool:
    """Return True if the error is retryable (429 or 5xx)."""
    status = getattr(exc, "status_code", None)
    if status is None:
        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", None) if response else None
    if status is None:
        return False
    return status == 429 or 500 <= status < 600


def _extract_text_from_response(response) -> str:
    parts = []
    for block in getattr(response, "content", []) or []:
        if getattr(block, "type", None) == "text":
            parts.append(getattr(block, "text", ""))
    return "".join(parts)


def _extract_usage(response) -> dict:
    usage_obj = getattr(response, "usage", None)
    if usage_obj is None:
        return {"input_tokens": 0, "output_tokens": 0}
    return {
        "input_tokens": getattr(usage_obj, "input_tokens", 0),
        "output_tokens": getattr(usage_obj, "output_tokens", 0),
    }


class AnthropicProvider(BaseProvider):
    """Provider backed by the Anthropic Claude API.

    Uses the official `anthropic` SDK lazily — the package is only
    imported when a method is actually called. If `anthropic` is not
    installed, the first call raises `ProviderError` with a
    `pip install anthropic` hint.

    Reads `ANTHROPIC_API_KEY` from the environment when `api_key` is not
    supplied. Defaults `model` to `"claude-sonnet-4-20250514"`.

    Example:
        ```python
        from melissa_sage.providers.anthropic import AnthropicProvider

        provider = AnthropicProvider(api_key="sk-ant-...")
        result = provider.complete("You are helpful.", [
            {"role": "user", "content": "Hi"},
        ])
        print(result["text"])
        ```
    """

    def __init__(self, **kwargs: object) -> None:
        """Initialize the Anthropic provider.

        Args:
            **kwargs: Forwarded to `BaseProvider.__init__`. `api_key` and
                `model` both fall back to sensible defaults
                (`ANTHROPIC_API_KEY` env var and `claude-sonnet-4-20250514`)
                when not supplied.
        """
        super().__init__(**kwargs)
        self.api_key = self.api_key or os.environ.get("ANTHROPIC_API_KEY")
        self.model = self.model or "claude-sonnet-4-20250514"

    @with_retries()
    def complete(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 1024,
    ) -> dict:
        """Send a completion request to the Anthropic API.

        Decorated with `@with_retries()`, so transient failures (429, 5xx)
        are retried with exponential backoff up to 3 times.

        Args:
            system_prompt: System prompt string.
            messages: List of `{"role", "content"}` dicts.
            max_tokens: Maximum tokens to generate.

        Returns:
            `{"text": str, "usage": {"input_tokens": int, "output_tokens": int}}`.

        Raises:
            ProviderError: When the SDK is missing, or the API returns an
                error. `retryable=True` for 429/5xx, `False` otherwise.
        """
        anthropic = _import_anthropic()
        client = anthropic.Anthropic(api_key=self.api_key)
        try:
            response = client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=system_prompt,
                messages=messages,
            )
        except anthropic.APIError as exc:
            retryable = _classify_anthropic_error(exc)
            raise ProviderError(
                str(exc),
                provider="anthropic",
                original_error=exc,
                retryable=retryable,
            ) from exc
        return {
            "text": _extract_text_from_response(response),
            "usage": _extract_usage(response),
        }

    @with_retries()
    async def acomplete(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 1024,
    ) -> dict:
        """Async version of `complete()`, using `AsyncAnthropic`.

        Decorated with `@with_retries()` — same retry semantics as
        `complete()`.

        Args:
            system_prompt: System prompt string.
            messages: List of `{"role", "content"}` dicts.
            max_tokens: Maximum tokens to generate.

        Returns:
            `{"text": str, "usage": {...}}`.

        Raises:
            ProviderError: When the SDK is missing or the API errors.
        """
        anthropic = _import_anthropic()
        client = anthropic.AsyncAnthropic(api_key=self.api_key)
        try:
            response = await client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=system_prompt,
                messages=messages,
            )
        except anthropic.APIError as exc:
            retryable = _classify_anthropic_error(exc)
            raise ProviderError(
                str(exc),
                provider="anthropic",
                original_error=exc,
                retryable=retryable,
            ) from exc
        return {
            "text": _extract_text_from_response(response),
            "usage": _extract_usage(response),
        }

    def stream(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 1024,
    ) -> Iterator[dict]:
        """Yield partial completion chunks from the Anthropic API.

        Not decorated with retries — a partial stream cannot be resumed.

        Args:
            system_prompt: System prompt string.
            messages: List of `{"role", "content"}` dicts.
            max_tokens: Maximum tokens to generate.

        Yields:
            dict: Each chunk is either `{"type": "text", "content": str}`
                for a text delta or `{"type": "done", "usage": dict}` for
                the final usage summary.

        Raises:
            ProviderError: When the stream cannot be established.
        """
        anthropic = _import_anthropic()
        client = anthropic.Anthropic(api_key=self.api_key)
        try:
            with client.messages.stream(
                model=self.model,
                max_tokens=max_tokens,
                system=system_prompt,
                messages=messages,
            ) as stream:
                for text in stream.text_stream:
                    yield {"type": "text", "content": text}
                final = stream.get_final_message()
                yield {"type": "done", "usage": _extract_usage(final)}
        except anthropic.APIError as exc:
            retryable = _classify_anthropic_error(exc)
            raise ProviderError(
                str(exc),
                provider="anthropic",
                original_error=exc,
                retryable=retryable,
            ) from exc

    async def astream(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 1024,
    ) -> AsyncIterator[dict]:
        """Async generator version of `stream()`, using `AsyncAnthropic`.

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
        anthropic = _import_anthropic()
        client = anthropic.AsyncAnthropic(api_key=self.api_key)
        try:
            async with client.messages.stream(
                model=self.model,
                max_tokens=max_tokens,
                system=system_prompt,
                messages=messages,
            ) as stream:
                async for text in stream.text_stream:
                    yield {"type": "text", "content": text}
                final = await stream.get_final_message()
                yield {"type": "done", "usage": _extract_usage(final)}
        except anthropic.APIError as exc:
            retryable = _classify_anthropic_error(exc)
            raise ProviderError(
                str(exc),
                provider="anthropic",
                original_error=exc,
                retryable=retryable,
            ) from exc
