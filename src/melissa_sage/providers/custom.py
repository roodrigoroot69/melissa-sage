"""Custom provider for self-hosted OpenAI-compatible inference servers.

Targets Ollama, vLLM, LM Studio, and anything else that speaks the
`/v1/chat/completions` protocol. Defaults point at a local Ollama instance.
"""

from __future__ import annotations

from .openai_provider import OpenAIProvider


class CustomProvider(OpenAIProvider):
    default_model: str = "llama3.2"
    env_key_name: str = "CUSTOM_LLM_API_KEY"
    provider_name: str = "custom"

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.api_base = self.api_base or "http://localhost:11434/v1"
        # Many self-hosted servers don't require authentication.
        self.api_key = self.api_key or "not-needed"
