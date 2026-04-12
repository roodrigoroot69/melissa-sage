"""In-process memory cache backend for melissa-sage.

MemoryCache stores entries in a dict with TTL tracked via time.time().
Used in tests and simple dev setups. Not suitable for multi-process deployments.
"""

from __future__ import annotations

import time

from .base import BaseCache


class MemoryCache(BaseCache):
    """Dict-backed cache with TTL support.

    Stores entries in an in-process dict as `(data, expires_at)` tuples.
    Expired entries are evicted lazily on read. Not suitable for
    multi-process deployments — use `RedisCache` for production.

    Example:
        >>> cache = MemoryCache(prefix="app", default_ttl=60)
        >>> cache.set_context("tenant_1", "salarios", {"count": 42})
        >>> cache.get_context("tenant_1", "salarios")
        {'count': 42}
    """

    def __init__(self, prefix: str = "msa", default_ttl: int = 3600) -> None:
        """Initialize an empty in-memory cache.

        Args:
            prefix: String prefix prepended to every cache key.
            default_ttl: Default time-to-live in seconds for entries set
                without an explicit `ttl`.
        """
        super().__init__(prefix=prefix, default_ttl=default_ttl)
        self._store: dict[str, tuple[dict, float]] = {}

    def get(self, key: str) -> dict | None:
        """Return the cached dict for `key`, or `None` if absent or expired.

        Expired entries are evicted from the internal store as a side effect
        of this call.

        Args:
            key: Full cache key (as produced by `make_key`).

        Returns:
            The cached dict, or `None`.
        """
        entry = self._store.get(key)
        if entry is None:
            return None
        data, expires_at = entry
        if time.time() >= expires_at:
            # Lazy eviction of expired entries.
            self._store.pop(key, None)
            return None
        return data

    def set(self, key: str, data: dict, ttl: int | None = None) -> None:
        """Store `data` under `key`.

        Args:
            key: Full cache key.
            data: Dict to store.
            ttl: Time-to-live in seconds. When `None`, `self.default_ttl`
                is used.
        """
        expires_at = time.time() + (ttl if ttl is not None else self.default_ttl)
        self._store[key] = (data, expires_at)

    def delete(self, key: str) -> None:
        """Delete the entry for `key`.

        Args:
            key: Full cache key. No-op if the key is not present.
        """
        self._store.pop(key, None)
