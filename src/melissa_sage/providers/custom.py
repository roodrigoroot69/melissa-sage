"""Custom provider for self-hosted OpenAI-compatible inference servers.

Targets Ollama, vLLM, LM Studio, and anything else that speaks the
`/v1/chat/completions` protocol. Defaults point at a local Ollama instance.
"""

from __future__ import annotations

from .openai_provider import OpenAIProvider


class CustomProvider(OpenAIProvider):
    """Provider for self-hosted OpenAI-compatible inference servers.

    Targets Ollama, vLLM, LM Studio, Text Generation Inference (TGI),
    and anything else that speaks the `/v1/chat/completions` wire
    protocol. Inherits everything from `OpenAIProvider` and overrides
    only the defaults so a local Ollama instance works out of the box.

    Defaults:

    - `default_model = "llama3.2"`
    - `api_base = "http://localhost:11434/v1"` (Ollama)
    - `api_key = "not-needed"` (most self-hosted servers don't check)

    Point `api_base` at a different URL to target vLLM, LM Studio, or
    any other backend.

    Example:
        ```python
        from melissa_sage.providers.custom import CustomProvider

        provider = CustomProvider(
            model="llama3.1:70b",
            api_base="http://my-vllm-host:8000/v1",
        )
        ```
    """

    default_model: str = "llama3.2"
    """Default model — Ollama's `llama3.2`."""

    env_key_name: str = "CUSTOM_LLM_API_KEY"
    """Environment variable read for the API key, if the server requires one."""

    provider_name: str = "custom"
    """Short provider name used in `ProviderError` messages."""

    def __init__(self, **kwargs: object) -> None:
        """Initialize the Custom provider with Ollama defaults.

        Args:
            **kwargs: Forwarded to `OpenAIProvider.__init__`. `api_base`
                defaults to `http://localhost:11434/v1` (Ollama), and
                `api_key` defaults to `"not-needed"` for servers that
                don't require authentication.
        """
        super().__init__(**kwargs)
        self.api_base = self.api_base or "http://localhost:11434/v1"
        # Many self-hosted servers don't require authentication.
        self.api_key = self.api_key or "not-needed"
