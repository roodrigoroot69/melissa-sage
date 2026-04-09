"""Cache backends for melissa-sage.

Provides a pluggable cache interface (BaseCache), a MemoryCache backend for
dev/tests, and a factory for instantiating backends by name.
"""

from __future__ import annotations

from .base import BaseCache
from .memory import MemoryCache
from .redis import RedisCache

BACKEND_MAP: dict[str, type[BaseCache]] = {
    "memory": MemoryCache,
    "redis": RedisCache,
}


def create_cache(backend: str = "memory", **kwargs) -> BaseCache:
    """Instantiate a cache backend by name.

    Args:
        backend: one of the keys in BACKEND_MAP (e.g. "memory", "redis")
        **kwargs: forwarded to the backend constructor

    Raises:
        ValueError: when the backend name is unknown
    """
    if backend not in BACKEND_MAP:
        known = sorted(BACKEND_MAP.keys())
        raise ValueError(
            f"Unknown cache backend {backend!r}. Known backends: {known}"
        )
    cls = BACKEND_MAP[backend]
    # Filter kwargs to those accepted by the backend, ignoring unknown url for memory etc.
    return cls(**_filter_kwargs_for_backend(cls, kwargs))


def register_cache_backend(name: str, cls: type[BaseCache]) -> None:
    """Register a third-party cache backend so create_cache can find it."""
    BACKEND_MAP[name] = cls


def _filter_kwargs_for_backend(cls: type[BaseCache], kwargs: dict) -> dict:
    """Drop kwargs whose key is None or unsupported, keeping the constructor lenient.

    The factory is called with a union of config keys (url, prefix, ttl, ...).
    Backends that don't take `url` (like MemoryCache) would otherwise fail.
    """
    # Remap the config-style keys to the backend-style keys used in __init__.
    remapped = {}
    if kwargs.get("url") is not None:
        remapped["url"] = kwargs["url"]
    if kwargs.get("prefix") is not None:
        remapped["prefix"] = kwargs["prefix"]
    if kwargs.get("ttl") is not None:
        remapped["default_ttl"] = kwargs["ttl"]

    # Pass through any other kwargs that look explicit (not our mapped set).
    for k, v in kwargs.items():
        if k in ("url", "prefix", "ttl"):
            continue
        remapped[k] = v

    # Only keep kwargs the backend actually accepts.
    import inspect

    sig = inspect.signature(cls.__init__)
    params = set(sig.parameters.keys()) - {"self"}
    return {k: v for k, v in remapped.items() if k in params}


__all__ = [
    "BaseCache",
    "MemoryCache",
    "RedisCache",
    "create_cache",
    "register_cache_backend",
    "BACKEND_MAP",
]
