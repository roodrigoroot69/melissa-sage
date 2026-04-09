"""melissa-sage: AI contextual assistant with few-shot learning and context injection."""

__version__ = "0.1.1"


class ConfigError(Exception):
    """Raised when a melissa-sage config file is missing required keys or malformed.

    Distinct from `ProviderError` (which wraps LLM call failures), `ConfigError`
    signals a problem with the user-supplied config before any LLM request is
    attempted.
    """


from .melissa import Melissa  # noqa: E402  (import after ConfigError so melissa.py can use it)
from .registry import melissa_registry  # noqa: E402

__all__ = ["Melissa", "melissa_registry", "ConfigError", "__version__"]
