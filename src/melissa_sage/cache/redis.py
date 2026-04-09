"""Redis cache backend for melissa-sage.

Lazy `import redis` so the dependency is optional. Serializes dicts with
`json.dumps(default=str, ensure_ascii=False)` and uses `setex` for TTL.
"""

from __future__ import annotations

import json

from .base import BaseCache


class RedisCache(BaseCache):
    """Cache backend backed by a Redis server.

    The `redis` package is imported lazily inside the `client` property so
    `melissa-sage` without the `[redis]` extra does not require the package.
    """

    def __init__(
        self,
        url: str = "redis://localhost:6379/1",
        prefix: str = "msa",
        default_ttl: int = 3600,
    ) -> None:
        super().__init__(prefix=prefix, default_ttl=default_ttl)
        self._url = url
        self._client = None

    @property
    def client(self):
        if self._client is None:
            try:
                import redis  # type: ignore[import]
            except ImportError as exc:
                raise ImportError(
                    "Redis cache requires the `redis` package. "
                    "Install it with: pip install redis"
                ) from exc
            self._client = redis.from_url(self._url, decode_responses=True)
        return self._client

    def get(self, key: str) -> dict | None:
        raw = self.client.get(key)
        if raw is None:
            return None
        return json.loads(raw)

    def set(self, key: str, data: dict, ttl: int | None = None) -> None:
        serialized = json.dumps(data, default=str, ensure_ascii=False)
        effective_ttl = ttl if ttl is not None else self.default_ttl
        if effective_ttl and effective_ttl > 0:
            self.client.setex(key, effective_ttl, serialized)
        else:
            self.client.set(key, serialized)

    def delete(self, key: str) -> None:
        self.client.delete(key)
