"""Tests for melissa_sage.cache."""

from __future__ import annotations

import time

import pytest

from melissa_sage.cache import (
    BACKEND_MAP,
    BaseCache,
    MemoryCache,
    create_cache,
    register_cache_backend,
)


def test_memory_cache_set_get_roundtrip():
    cache = MemoryCache()
    cache.set("k1", {"x": 1})
    assert cache.get("k1") == {"x": 1}


def test_memory_cache_get_missing_returns_none():
    cache = MemoryCache()
    assert cache.get("never-set") is None


def test_memory_cache_delete_removes_entry():
    cache = MemoryCache()
    cache.set("k1", {"x": 1})
    cache.delete("k1")
    assert cache.get("k1") is None


def test_memory_cache_delete_missing_is_noop():
    cache = MemoryCache()
    cache.delete("never-set")  # must not raise


def test_memory_cache_respects_ttl_expiration():
    cache = MemoryCache()
    cache.set("k1", {"x": 1}, ttl=1)
    assert cache.get("k1") == {"x": 1}
    time.sleep(1.1)
    assert cache.get("k1") is None


def test_memory_cache_default_ttl_applies_when_none():
    cache = MemoryCache(default_ttl=60)
    cache.set("k1", {"x": 1})  # ttl=None -> default_ttl=60
    assert cache.get("k1") == {"x": 1}


def test_make_key_format():
    cache = MemoryCache(prefix="msa")
    assert cache.make_key("tenant_42", "salarios") == "msa:tenant_42:salarios"


def test_context_shortcuts():
    cache = MemoryCache()
    cache.set_context("tenant_42", "salarios", {"employees": []})
    assert cache.get_context("tenant_42", "salarios") == {"employees": []}
    cache.delete_context("tenant_42", "salarios")
    assert cache.get_context("tenant_42", "salarios") is None


def test_create_cache_memory_returns_memory_instance():
    cache = create_cache("memory")
    assert isinstance(cache, MemoryCache)


def test_create_cache_memory_passes_prefix_and_ttl():
    cache = create_cache("memory", prefix="foo", ttl=120)
    assert cache.prefix == "foo"
    assert cache.default_ttl == 120


def test_create_cache_invalid_backend_raises_valueerror():
    with pytest.raises(ValueError) as excinfo:
        create_cache("bogus-backend-name")
    assert "memory" in str(excinfo.value)


def test_register_cache_backend_adds_custom_class():
    class InMemoryFake(BaseCache):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.store = {}

        def get(self, key):
            return self.store.get(key)

        def set(self, key, data, ttl=None):
            self.store[key] = data

        def delete(self, key):
            self.store.pop(key, None)

    try:
        register_cache_backend("fake", InMemoryFake)
        cache = create_cache("fake")
        assert isinstance(cache, InMemoryFake)
        cache.set("k", {"v": 1})
        assert cache.get("k") == {"v": 1}
    finally:
        BACKEND_MAP.pop("fake", None)


def test_base_cache_cannot_be_instantiated_directly():
    with pytest.raises(TypeError):
        BaseCache()  # type: ignore[abstract]
