"""In-process memory cache backend for melissa-sage.

MemoryCache stores entries in a dict with TTL tracked via time.time().
Used in tests and simple dev setups. Not suitable for multi-process deployments.
"""

from __future__ import annotations

import time

from .base import BaseCache


class MemoryCache(BaseCache):
    """Dict-backed cache with TTL support."""

    def __init__(self, prefix: str = "msa", default_ttl: int = 3600) -> None:
        super().__init__(prefix=prefix, default_ttl=default_ttl)
        self._store: dict[str, tuple[dict, float]] = {}

    def get(self, key: str) -> dict | None:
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
        expires_at = time.time() + (ttl if ttl is not None else self.default_ttl)
        self._store[key] = (data, expires_at)

    def delete(self, key: str) -> None:
        self._store.pop(key, None)
