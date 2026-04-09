"""melissa-sage: AI contextual assistant with few-shot learning and context injection."""

__version__ = "0.1.0"

from .melissa import Melissa
from .registry import melissa_registry

__all__ = ["Melissa", "melissa_registry", "__version__"]
