"""OpenRouter provider for melissa-sage.

OpenRouter exposes an OpenAI-compatible API at https://openrouter.ai/api/v1
so we inherit from OpenAIProvider and only override class vars and __init__
to set the base URL and OpenRouter-specific headers.

Default model is `anthropic/claude-sonnet-4` — a deterministic choice so new
installations get reproducible costs and responses. `openrouter/auto` (which
lets OpenRouter pick a model server-side) is available as an opt-in model
override; it is NOT the default.
"""

from __future__ import annotations

import os

from .openai_provider import OpenAIProvider


class OpenRouterProvider(OpenAIProvider):
    """Provider that routes requests through OpenRouter.

    Inherits everything from `OpenAIProvider` (sync + async + streaming)
    and only overrides the class variables and the `__init__` hook to
    set the OpenRouter base URL and the recommended referrer / title
    headers.

    Default model is `anthropic/claude-sonnet-4` — a **deterministic**
    choice so new installations get reproducible costs and responses.
    `openrouter/auto` (which lets OpenRouter pick a model server-side)
    is available as an opt-in model override; it is NOT the default.

    Reads `OPENROUTER_API_KEY` from the environment when `api_key` is
    not supplied. Reads `OPENROUTER_REFERRER` and `OPENROUTER_APP_TITLE`
    from the environment to populate the headers OpenRouter uses to
    attribute traffic.

    Example:
        ```python
        from melissa_sage.providers.openrouter import OpenRouterProvider

        provider = OpenRouterProvider(
            model="openai/gpt-4o",
            api_key="sk-or-...",
        )
        ```
    """

    default_model: str = "anthropic/claude-sonnet-4"
    """Default model — deterministic so tests are reproducible."""

    env_key_name: str = "OPENROUTER_API_KEY"
    """Environment variable read for the API key."""

    provider_name: str = "openrouter"
    """Short provider name used in `ProviderError` messages."""

    def __init__(self, **kwargs: object) -> None:
        """Initialize the OpenRouter provider.

        Args:
            **kwargs: Forwarded to `OpenAIProvider.__init__`. `api_base`
                defaults to `https://openrouter.ai/api/v1` if not
                supplied. Extra headers for OpenRouter attribution
                (`HTTP-Referer`, `X-Title`) are populated from the
                `OPENROUTER_REFERRER` and `OPENROUTER_APP_TITLE` env vars.
        """
        super().__init__(**kwargs)
        self.api_base = self.api_base or "https://openrouter.ai/api/v1"
        self.extra_headers = {
            "HTTP-Referer": os.environ.get("OPENROUTER_REFERRER", ""),
            "X-Title": os.environ.get("OPENROUTER_APP_TITLE", "MelissaSage"),
        }
