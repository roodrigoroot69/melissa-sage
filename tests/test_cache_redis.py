"""Tests for melissa_sage.cache.redis — uses a mocked redis client."""

from __future__ import annotations

import json
import sys
from unittest.mock import patch

import pytest

from melissa_sage.cache import create_cache
from melissa_sage.cache.redis import RedisCache


class FakeRedis:
    """Tiny dict-backed fake redis client (no TTL, no real expiration)."""

    def __init__(self):
        self.store: dict = {}

    def get(self, key):
        return self.store.get(key)

    def set(self, key, value):
        self.store[key] = value

    def setex(self, key, ttl, value):
        self.store[key] = value  # TTL not simulated

    def delete(self, key):
        self.store.pop(key, None)


@pytest.fixture
def fake_redis_module(monkeypatch):
    """Provide a fake `redis` module whose from_url returns a FakeRedis."""
    fake_client = FakeRedis()

    class FakeRedisModule:
        @staticmethod
        def from_url(url, decode_responses=True):
            return fake_client

    monkeypatch.setitem(sys.modules, "redis", FakeRedisModule)
    return fake_client


def test_redis_set_and_get(fake_redis_module):
    cache = RedisCache(url="redis://fake/0")
    cache.set("k1", {"x": 1})
    assert cache.get("k1") == {"x": 1}


def test_redis_get_missing_returns_none(fake_redis_module):
    cache = RedisCache(url="redis://fake/0")
    assert cache.get("never-set") is None


def test_redis_delete_removes_entry(fake_redis_module):
    cache = RedisCache(url="redis://fake/0")
    cache.set("k1", {"x": 1})
    cache.delete("k1")
    assert cache.get("k1") is None


def test_redis_serializes_as_json(fake_redis_module):
    cache = RedisCache(url="redis://fake/0")
    cache.set("k1", {"ñame": "Sofía", "v": 1})
    raw = fake_redis_module.store["k1"]
    # ensure_ascii=False means ñ and í survive.
    assert "Sofía" in raw
    assert json.loads(raw) == {"ñame": "Sofía", "v": 1}


def test_redis_setex_used_when_ttl_is_positive(fake_redis_module, monkeypatch):
    cache = RedisCache(url="redis://fake/0", default_ttl=60)
    # Spy on setex vs set.
    original_set = fake_redis_module.set
    original_setex = fake_redis_module.setex
    set_calls = []
    setex_calls = []

    def spy_set(key, value):
        set_calls.append((key, value))
        return original_set(key, value)

    def spy_setex(key, ttl, value):
        setex_calls.append((key, ttl, value))
        return original_setex(key, ttl, value)

    monkeypatch.setattr(fake_redis_module, "set", spy_set)
    monkeypatch.setattr(fake_redis_module, "setex", spy_setex)

    cache.set("k1", {"x": 1}, ttl=30)
    assert len(setex_calls) == 1
    assert setex_calls[0][1] == 30
    assert len(set_calls) == 0


def test_redis_missing_package_raises_import_error(monkeypatch):
    monkeypatch.delitem(sys.modules, "redis", raising=False)
    real_import = __import__

    def fake_import(name, *args, **kwargs):
        if name == "redis":
            raise ImportError("No module named 'redis'")
        return real_import(name, *args, **kwargs)

    with patch("builtins.__import__", side_effect=fake_import):
        cache = RedisCache(url="redis://fake/0")
        with pytest.raises(ImportError) as excinfo:
            _ = cache.client
        assert "pip install redis" in str(excinfo.value)


def test_create_cache_redis_via_factory(fake_redis_module):
    cache = create_cache("redis", url="redis://fake/0", prefix="msa", ttl=60)
    assert isinstance(cache, RedisCache)
    cache.set("k1", {"x": 1})
    assert cache.get("k1") == {"x": 1}


def test_redis_context_shortcuts(fake_redis_module):
    cache = RedisCache(url="redis://fake/0", prefix="msa")
    cache.set_context("t1", "salarios", {"employees": []})
    assert cache.get_context("t1", "salarios") == {"employees": []}
    # The underlying key should be the composed one.
    assert "msa:t1:salarios" in fake_redis_module.store
