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
    a base install of `melissa-sage` without the `[redis]` extra does not
    require the package. If you try to actually use a `RedisCache`
    without `redis` installed, the first access raises a clear
    `ImportError`.

    Data is serialized with `json.dumps(default=str, ensure_ascii=False)`
    so non-ASCII characters survive a round trip, and `datetime` /
    `Decimal` values are stringified transparently.

    Attributes:
        prefix: String prefix prepended to every cache key.
        default_ttl: Default time-to-live in seconds for new entries.

    Example:
        >>> cache = RedisCache(url="redis://localhost:6379/1", prefix="app")
        >>> cache.set_context("tenant_1", "salarios", {"count": 42})
        >>> cache.get_context("tenant_1", "salarios")
        {'count': 42}
    """

    def __init__(
        self,
        url: str = "redis://localhost:6379/1",
        prefix: str = "msa",
        default_ttl: int = 3600,
    ) -> None:
        """Initialize a RedisCache without connecting yet.

        The actual Redis connection is deferred until the first `get`,
        `set`, or `delete` call via the `client` property.

        Args:
            url: Redis connection URL. Defaults to
                `"redis://localhost:6379/1"`.
            prefix: String prefix prepended to every cache key.
            default_ttl: Default time-to-live in seconds.
        """
        super().__init__(prefix=prefix, default_ttl=default_ttl)
        self._url = url
        self._client = None

    @property
    def client(self) -> object:
        """Lazily-initialized Redis client.

        The first access imports the `redis` package and creates a client
        via `redis.from_url(decode_responses=True)`. Subsequent accesses
        return the cached client.

        Returns:
            A `redis.Redis` client instance (with `decode_responses=True`).

        Raises:
            ImportError: When the `redis` package is not installed. The
                error message contains a `pip install` hint.
        """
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
        """Fetch a dict from Redis.

        Args:
            key: Full cache key (as produced by `make_key`).

        Returns:
            The cached dict, or `None` if the key is not present.
        """
        raw = self.client.get(key)
        if raw is None:
            return None
        return json.loads(raw)

    def set(self, key: str, data: dict, ttl: int | None = None) -> None:
        """Store a dict in Redis.

        Args:
            key: Full cache key.
            data: Dict to store. Serialized with
                `json.dumps(default=str, ensure_ascii=False)`.
            ttl: Time-to-live in seconds. When positive, uses `SETEX`.
                When `None`, `self.default_ttl` is used.
        """
        serialized = json.dumps(data, default=str, ensure_ascii=False)
        effective_ttl = ttl if ttl is not None else self.default_ttl
        if effective_ttl and effective_ttl > 0:
            self.client.setex(key, effective_ttl, serialized)
        else:
            self.client.set(key, serialized)

    def delete(self, key: str) -> None:
        """Delete a key from Redis.

        Args:
            key: Full cache key. No-op if the key is not present.
        """
        self.client.delete(key)
