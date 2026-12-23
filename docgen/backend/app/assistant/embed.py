"""Meaning by embeddings: a local Ollama embedding model (nomic-embed-text), never an online one.

Used by the assistant in two places:

* routing: the question is compared with each capability (title, description, example questions), next to the TF-IDF
  comparison of app/assistant/router.py. Embeddings only add: a capability that TF-IDF already finds keeps its score.
* knowledge search: passages of documents, decisions and meeting notes are ranked by meaning as well as by their words.

Vectors are cached by model and text: in memory (bounded) and on disk (SQLite, `embeddings.db` next to CACHE_PATH, or
ASSISTANT_EMBED_STORE), so a capability or a passage is embedded once, also across restarts. Publishing a project's documents
embeds its passages straight away (app/assistant/knowledge.py, warm), so the first question after publishing does not wait. When
Ollama does not answer, a breaker opens for a while and everything falls back to TF-IDF alone; the answers stay the same kind, only less tolerant
of other wording. Setting assistant.embeddings switches it off; ASSISTANT_EMBED_URL / ASSISTANT_EMBED_MODEL choose the model.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import os
import sqlite3
import threading
import time
from array import array
from collections import OrderedDict

import httpx

log = logging.getLogger("docgen.assistant.embed")

MAX_CACHE = 50_000
BATCH = 64
OPEN_FOR_S = 120          # after a failure, TF-IDF alone for this long


class Store:
    """Vectors on disk: key (sha256 of model and text) → float32. Small and local; safe to delete (vectors are made again)."""

    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with self._conn() as db:
            db.execute("CREATE TABLE IF NOT EXISTS vectors (key TEXT PRIMARY KEY, v BLOB NOT NULL, at REAL NOT NULL)")

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=5)

    def get(self, keys: list[str]) -> dict[str, list[float]]:
        out: dict[str, list[float]] = {}
        try:
            with self._lock, self._conn() as db:
                for i in range(0, len(keys), 500):
                    part = keys[i:i + 500]
                    for k, blob in db.execute(f"SELECT key, v FROM vectors WHERE key IN ({','.join('?' * len(part))})", part):
                        out[k] = array("f", blob).tolist()
        except sqlite3.Error as e:      # a broken or locked file: the model is asked again
            log.info("embedding store not readable: %s", e)
        return out

    def put(self, items: dict[str, list[float]]) -> None:
        try:
            with self._lock, self._conn() as db:
                now = time.time()
                db.executemany("INSERT OR REPLACE INTO vectors (key, v, at) VALUES (?, ?, ?)", [(k, array("f", v).tobytes(), now) for k, v in items.items()])
        except sqlite3.Error as e:
            log.info("embedding store not writable: %s", e)

    def count(self) -> int:
        try:
            with self._lock, self._conn() as db:
                return db.execute("SELECT count(*) FROM vectors").fetchone()[0]
        except sqlite3.Error:
            return 0


class Embedder:
    def __init__(self, url: str, model: str, transport: httpx.AsyncBaseTransport | None = None, timeout: float = 20, store: str | None = None):
        self.url, self.model, self.transport, self.timeout = url.rstrip("/"), model, transport, timeout
        self.store = Store(store) if store else None
        self._cache: OrderedDict[str, list[float]] = OrderedDict()
        self._open_until = 0.0
        self.last_error: str | None = None
        self.calls = 0
        self._lock = asyncio.Lock()

    @property
    def available(self) -> bool:
        return time.monotonic() >= self._open_until

    def _key(self, text: str) -> str:
        return hashlib.sha256(f"{self.model}\0{text}".encode()).hexdigest()

    def cached(self, text: str) -> list[float] | None:
        return self._cache.get(self._key(text))

    async def vectors(self, texts: list[str], prefix: str = "") -> list[list[float]] | None:
        """One unit vector per text, or None when the model is not there (the caller falls back to TF-IDF)."""
        if not texts:
            return []
        full = [f"{prefix}{t[:2000]}" for t in texts]
        missing = list(dict.fromkeys(t for t in full if self._key(t) not in self._cache))
        if missing and self.store is not None:          # from disk: made before, perhaps before a restart
            found = self.store.get([self._key(t) for t in missing])
            for t in missing:
                if (v := found.get(self._key(t))) is not None:
                    self._remember(self._key(t), v)
            missing = [t for t in missing if self._key(t) not in self._cache]
        if missing:
            if not self.available:
                return None
            try:
                async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                    for i in range(0, len(missing), BATCH):
                        part = missing[i:i + BATCH]
                        r = await client.post(f"{self.url}/api/embed", json={"model": self.model, "input": part, "keep_alive": "30m"})
                        r.raise_for_status()
                        got = r.json().get("embeddings") or []
                        if len(got) != len(part):
                            raise ValueError("the model gave a different number of vectors")
                        self.calls += 1
                        made = {}
                        for t, v in zip(part, got):
                            n = math.sqrt(sum(x * x for x in v)) or 1.0
                            made[self._key(t)] = [x / n for x in v]
                            self._remember(self._key(t), made[self._key(t)])
                        if self.store is not None:
                            self.store.put(made)
                self.last_error = None
            except Exception as e:      # no Ollama, no model, too slow: TF-IDF alone for a while
                self._open_until = time.monotonic() + OPEN_FOR_S
                self.last_error = f"{type(e).__name__}: {e}"[:300]
                log.info("embeddings unavailable, TF-IDF only for %ss: %s", OPEN_FOR_S, self.last_error)
                return None
        out = []
        for t in full:
            v = self._cache.get(self._key(t))
            if v is None:
                return None
            self._cache.move_to_end(self._key(t))
            out.append(v)
        return out

    def _remember(self, key: str, v: list[float]) -> None:
        self._cache[key] = v
        if len(self._cache) > MAX_CACHE:
            self._cache.popitem(last=False)

    def state(self) -> dict:
        return {"model": self.model, "url": self.url, "available": self.available, "cached": len(self._cache), "calls": self.calls, "last_error": self.last_error,
                "stored": self.store.count() if self.store else None, "store": self.store.path if self.store else None}


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def scaled(cos: float) -> float:
    """nomic-embed-text puts a question near 0.3-0.5 of capabilities it is not about (even "the weather in Paris" reaches 0.5) and
    0.55-0.75 of the one it is about: only the part above 0.5 counts."""
    return max(0.0, min(1.0, (cos - 0.5) / 0.25))


_embedders: dict[tuple[str, str], Embedder] = {}


def embedder(settings=None) -> Embedder:
    url = getattr(settings, "assistant_embed_url", None) or os.environ.get("ASSISTANT_EMBED_URL") or os.environ.get("OLLAMA_BASE_URL") or "http://localhost:11434"
    model = getattr(settings, "assistant_embed_model", None) or os.environ.get("ASSISTANT_EMBED_MODEL") or "nomic-embed-text"
    store = getattr(settings, "assistant_embed_store", None) or os.environ.get("ASSISTANT_EMBED_STORE")
    if store is None and getattr(settings, "cache_path", None):
        store = os.path.join(os.path.dirname(os.path.abspath(settings.cache_path)), "embeddings.db")
    key = (url, model, store or "")
    if key not in _embedders:
        _embedders[key] = Embedder(url, model, store=store or None)
    return _embedders[key]


def capability_text(cap) -> str:
    return " ".join([cap.title, cap.description or "", *cap.examples[:12]])


async def route_scores(e: Embedder, caps: list, question: str) -> dict[str, float]:
    """Cosine of the question with each capability (raw, -1..1), or {} when the model is not there."""
    if not caps or not question.strip():
        return {}
    cv = await e.vectors([capability_text(c) for c in caps], prefix="search_document: ")
    if cv is None:
        return {}
    qv = await e.vectors([question], prefix="search_query: ")
    if not qv:
        return {}
    return {c.key: cosine(qv[0], v) for c, v in zip(caps, cv)}
