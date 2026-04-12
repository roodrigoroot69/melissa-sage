"""Base cache interface for melissa-sage.

Defines BaseCache, an ABC with sync get/set/delete and convenience methods
that compose (context_key, section_id) into a full cache key.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class BaseCache(ABC):
    """Abstract base class for all cache backends.

    The cache key format is `"{prefix}:{context_key}:{section_id}"`.

    `context_key` is intentionally neutral — the library user decides whether
    it represents a tenant, user, session, page, or a composite.

    Subclasses must implement `get`, `set`, and `delete`. The convenience
    methods `get_context`, `set_context`, and `delete_context` are provided
    by this base class and delegate to the abstract trio via `make_key`.

    Attributes:
        prefix: String prefix prepended to every cache key.
        default_ttl: Default time-to-live (seconds) for cached entries.
    """

    def __init__(self, prefix: str = "msa", default_ttl: int = 3600) -> None:
        """Initialize the cache with a prefix and default TTL.

        Args:
            prefix: String prefix prepended to every cache key. Defaults
                to `"msa"` (short for `melissa-sage`).
            default_ttl: Default time-to-live in seconds, used by `set()`
                when no explicit `ttl` is supplied. Defaults to 3600 (1h).
        """
        self.prefix = prefix
        self.default_ttl = default_ttl

    def make_key(self, context_key: str, section_id: str) -> str:
        """Compose a full cache key from the prefix, context_key, and section_id.

        Args:
            context_key: User-chosen scope (tenant, user, session, etc.).
            section_id: Section identifier.

        Returns:
            A string of the form `"{prefix}:{context_key}:{section_id}"`.
        """
        return f"{self.prefix}:{context_key}:{section_id}"

    @abstractmethod
    def get(self, key: str) -> dict | None:
        """Return the stored dict for `key`, or `None` if absent or expired.

        Args:
            key: Full cache key (as produced by `make_key`).

        Returns:
            The cached dict, or `None` if the key is not present or has
            expired.
        """

    @abstractmethod
    def set(self, key: str, data: dict, ttl: int | None = None) -> None:
        """Store `data` under `key`.

        Args:
            key: Full cache key (as produced by `make_key`).
            data: Dict to store.
            ttl: Time-to-live in seconds. When `None`, `default_ttl` is used.
        """

    @abstractmethod
    def delete(self, key: str) -> None:
        """Delete the entry for `key`.

        Args:
            key: Full cache key (as produced by `make_key`). No-op if the
                key is not present.
        """

    # ----- Convenience methods built on top of the abstract trio -------------

    def get_context(self, context_key: str, section_id: str) -> dict | None:
        """Read cached data for a `(context_key, section_id)` pair.

        Args:
            context_key: User-chosen scope key.
            section_id: Section identifier.

        Returns:
            The cached dict, or `None` if absent or expired.
        """
        return self.get(self.make_key(context_key, section_id))

    def set_context(
        self,
        context_key: str,
        section_id: str,
        data: dict,
        ttl: int | None = None,
    ) -> None:
        """Store data under a `(context_key, section_id)` pair.

        Args:
            context_key: User-chosen scope key.
            section_id: Section identifier.
            data: Dict to cache.
            ttl: Time-to-live in seconds. When `None`, `default_ttl` is used.
        """
        self.set(self.make_key(context_key, section_id), data, ttl)

    def delete_context(self, context_key: str, section_id: str) -> None:
        """Delete cached data for a `(context_key, section_id)` pair.

        Args:
            context_key: User-chosen scope key.
            section_id: Section identifier.
        """
        self.delete(self.make_key(context_key, section_id))
