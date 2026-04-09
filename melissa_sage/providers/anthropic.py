"""Anthropic provider for melissa-sage.

Uses the `anthropic` SDK lazily — the package is only imported when the provider
is actually used. Sync and async methods use `Anthropic` and `AsyncAnthropic`
respectively. Streaming uses the SDK's context-manager-based stream API.
"""

from __future__ import annotations

import logging
import os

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
    """Provider backed by the Anthropic Claude API."""

    def __init__(self, **kwargs) -> None:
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
    ):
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
    ):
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
