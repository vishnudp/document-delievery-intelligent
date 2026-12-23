"""Two-tier cache.

* MemoryTTLCache: per-process LRU with TTL.
* TieredCache: memory in front of a SQLite file, so entries survive restarts and `--reload` (default).
* RedisCache: shared across API workers and processes when REDIS_URL is set.

What is cached (and what is not):
* Validated LLM outputs, keyed on model + prompt id/version + rendered prompt hash. Invalid outputs are never cached.
* Read-only tool calls (Jira/Confluence/Git reads), keyed on tool name + arguments, with a short TTL.
  Pinned baselines (stage 7 onward) store their own snapshot, so the cache is a speed-up, never the source of truth.
"""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import threading
import time
from abc import ABC, abstractmethod
from collections import OrderedDict
from pathlib import Path
from typing import Any

log = logging.getLogger("docgen.cache")


def make_key(namespace: str, **parts: Any) -> str:
    payload = json.dumps(parts, sort_keys=True, default=str, ensure_ascii=False)
    return f"{namespace}:{hashlib.sha256(payload.encode()).hexdigest()}"


class CacheBackend(ABC):
    @abstractmethod
    def get(self, key: str) -> Any | None: ...

    @abstractmethod
    def set(self, key: str, value: Any, ttl: int | None = None) -> None: ...

    @abstractmethod
    def delete_prefix(self, prefix: str) -> int: ...


class MemoryTTLCache(CacheBackend):
    def __init__(self, maxsize: int = 2048, default_ttl: int = 3600):
        self._data: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self._maxsize = maxsize
        self._ttl = default_ttl
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> Any | None:
        with self._lock:
            item = self._data.get(key)
            if item is None or item[0] < time.monotonic():
                self._data.pop(key, None)
                self.misses += 1
                return None
            self._data.move_to_end(key)
            self.hits += 1
            return item[1]

    def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        with self._lock:
            self._data[key] = (time.monotonic() + (ttl or self._ttl), value)
            self._data.move_to_end(key)
            while len(self._data) > self._maxsize:
                self._data.popitem(last=False)

    def delete_prefix(self, prefix: str) -> int:
        with self._lock:
            keys = [k for k in self._data if k.startswith(prefix)]
            for k in keys:
                del self._data[k]
            return len(keys)


class RedisCache(CacheBackend):
    def __init__(self, url: str, default_ttl: int = 3600):
        import redis  # optional dependency at runtime

        self._r = redis.Redis.from_url(url)
        self._ttl = default_ttl

    def get(self, key: str) -> Any | None:
        raw = self._r.get(key)
        return None if raw is None else json.loads(raw)

    def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        self._r.set(key, json.dumps(value, default=str), ex=ttl or self._ttl)

    def delete_prefix(self, prefix: str) -> int:
        n = 0
        for k in self._r.scan_iter(f"{prefix}*"):
            self._r.delete(k)
            n += 1
        return n


class SqliteCache(CacheBackend):
    """Persistent entries in one SQLite file, separate from the application database. Wall-clock expiry."""

    def __init__(self, path: str | Path, default_ttl: int = 3600, max_rows: int = 20_000):
        self._ttl = default_ttl
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(path), check_same_thread=False, timeout=10, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.execute("CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value TEXT NOT NULL, expires REAL NOT NULL)")
        self._db.execute("DELETE FROM cache WHERE expires < ?", (time.time(),))
        self._db.execute("DELETE FROM cache WHERE key IN (SELECT key FROM cache ORDER BY expires DESC LIMIT -1 OFFSET ?)",
                         (max_rows,))

    def get_with_ttl(self, key: str) -> tuple[Any, float] | None:
        with self._lock:
            row = self._db.execute("SELECT value, expires FROM cache WHERE key = ?", (key,)).fetchone()
        left = row[1] - time.time() if row else 0
        return (json.loads(row[0]), left) if left > 0 else None

    def get(self, key: str) -> Any | None:
        hit = self.get_with_ttl(key)
        return hit[0] if hit else None

    def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        raw = json.dumps(value, default=str, ensure_ascii=False)
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO cache VALUES (?, ?, ?)", (key, raw, time.time() + (ttl or self._ttl)))

    def delete_prefix(self, prefix: str) -> int:
        with self._lock:
            return self._db.execute("DELETE FROM cache WHERE substr(key, 1, ?) = ?", (len(prefix), prefix)).rowcount


class TieredCache(CacheBackend):
    """Memory first, then disk. A disk problem never fails a step: the entry is simply not cached."""

    MIN_PERSIST_TTL = 60  # shorter-lived entries (mock tools) are not worth a disk write

    def __init__(self, memory: MemoryTTLCache, disk: SqliteCache):
        self.memory, self.disk = memory, disk

    def get(self, key: str) -> Any | None:
        hit = self.memory.get(key)
        if hit is not None:
            return hit
        try:
            found = self.disk.get_with_ttl(key)
        except (sqlite3.Error, ValueError) as e:
            log.warning("cache read failed: %s", e)
            return None
        if found is None:
            return None
        self.memory.set(key, found[0], max(1, int(found[1])))
        return found[0]

    def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        self.memory.set(key, value, ttl)
        if ttl is None or ttl >= self.MIN_PERSIST_TTL:
            try:
                self.disk.set(key, value, ttl)
            except sqlite3.Error as e:
                log.warning("cache write failed: %s", e)

    def delete_prefix(self, prefix: str) -> int:
        n = self.memory.delete_prefix(prefix)
        try:
            return max(n, self.disk.delete_prefix(prefix))
        except sqlite3.Error as e:
            log.warning("cache delete failed: %s", e)
            return n


class ScopedCache(CacheBackend):
    """A part of the cache that only one organisation reads and writes."""

    def __init__(self, inner: CacheBackend, prefix: str):
        self.inner, self.prefix = inner, prefix

    def get(self, key: str) -> Any | None:
        return self.inner.get(self.prefix + key)

    def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        self.inner.set(self.prefix + key, value, ttl)

    def delete_prefix(self, prefix: str) -> int:
        return self.inner.delete_prefix(self.prefix + prefix)


def build_cache(redis_url: str | None, default_ttl: int, path: str | None = None) -> CacheBackend:
    if redis_url:
        return RedisCache(redis_url, default_ttl)
    memory = MemoryTTLCache(default_ttl=default_ttl)
    if not path:
        return memory
    try:
        return TieredCache(memory, SqliteCache(path, default_ttl))
    except sqlite3.Error as e:
        log.warning("cache file %s cannot be used (%s); caching in memory only", path, e)
        return memory
