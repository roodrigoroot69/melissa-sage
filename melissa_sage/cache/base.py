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
    """

    def __init__(self, prefix: str = "msa", default_ttl: int = 3600) -> None:
        self.prefix = prefix
        self.default_ttl = default_ttl

    def make_key(self, context_key: str, section_id: str) -> str:
        """Compose a full cache key from the prefix, context_key, and section_id."""
        return f"{self.prefix}:{context_key}:{section_id}"

    @abstractmethod
    def get(self, key: str) -> dict | None:
        """Return the stored dict for `key`, or None if absent or expired."""

    @abstractmethod
    def set(self, key: str, data: dict, ttl: int | None = None) -> None:
        """Store `data` under `key`. Use default_ttl when ttl is None."""

    @abstractmethod
    def delete(self, key: str) -> None:
        """Delete the entry for `key`. No-op if absent."""

    # ----- Convenience methods built on top of the abstract trio -------------

    def get_context(self, context_key: str, section_id: str) -> dict | None:
        return self.get(self.make_key(context_key, section_id))

    def set_context(
        self,
        context_key: str,
        section_id: str,
        data: dict,
        ttl: int | None = None,
    ) -> None:
        self.set(self.make_key(context_key, section_id), data, ttl)

    def delete_context(self, context_key: str, section_id: str) -> None:
        self.delete(self.make_key(context_key, section_id))
