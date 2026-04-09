"""Retry decorator for provider calls, powered by tenacity.

Retries only ProviderError instances with retryable=True, using exponential
backoff. Streams are deliberately NOT decorated because partial streams
cannot be resumed.
"""

from __future__ import annotations

from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from . import ProviderError


def _is_retryable(exception: BaseException) -> bool:
    """True only for ProviderError instances flagged retryable."""
    return isinstance(exception, ProviderError) and exception.retryable


def with_retries(
    max_attempts: int = 3,
    min_wait: float = 1,
    max_wait: float = 30,
):
    """Decorator that retries a provider call with exponential backoff.

    Only retries ProviderError(retryable=True). Everything else propagates
    immediately. After max_attempts, the last error is re-raised.

    Args:
        max_attempts: total number of attempts including the first (default 3).
        min_wait: floor for backoff wait time in seconds (default 1).
        max_wait: cap for backoff wait time in seconds (default 30).
    """
    return retry(
        retry=retry_if_exception(_is_retryable),
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(multiplier=1, min=min_wait, max=max_wait),
        reraise=True,
    )
