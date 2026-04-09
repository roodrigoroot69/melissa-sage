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
    default_model: str = "anthropic/claude-sonnet-4"
    env_key_name: str = "OPENROUTER_API_KEY"
    provider_name: str = "openrouter"

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.api_base = self.api_base or "https://openrouter.ai/api/v1"
        self.extra_headers = {
            "HTTP-Referer": os.environ.get("OPENROUTER_REFERRER", ""),
            "X-Title": os.environ.get("OPENROUTER_APP_TITLE", "MelissaSage"),
        }
