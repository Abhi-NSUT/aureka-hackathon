"""Layer 1 (application side): token-bucket rate limiting per client key. In production the
edge (AWS WAF / API Gateway) enforces limits too; this keeps a single instance safe on its own.

RateLimiter counts inside one process. SqliteRateLimiter keeps the buckets in the shared database,
so the limit holds across all server processes (with 4 workers a client still gets the configured
limit, not 4 times it)."""

from __future__ import annotations

import hashlib
import threading
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..db import DB


class RateLimiter:
    def __init__(self, per_minute: int, burst: int | None = None):
        self.rate = per_minute / 60.0
        self.capacity = float(burst or max(5, per_minute // 3))
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> tuple[bool, float]:
        """Returns (allowed, seconds until next token)."""
        now = time.monotonic()
        with self._lock:
            tokens, last = self._buckets.get(key, (self.capacity, now))
            tokens = min(self.capacity, tokens + (now - last) * self.rate)
            if tokens >= 1:
                self._buckets[key] = (tokens - 1, now)
                return True, 0.0
            self._buckets[key] = (tokens, now)
            return False, (1 - tokens) / self.rate


class SqliteRateLimiter:
    """The same token bucket, stored in SQLite. Each check is one atomic UPSERT: refill by the
    time since the last request, take a token if one is there, return what is left. Keys (which
    contain the client IP) are stored hashed; full buckets are deleted, since a missing row means
    a full bucket."""

    def __init__(self, db: "DB", per_minute: int, burst: int | None = None):
        self.db = db
        self.rate = per_minute / 60.0
        self.capacity = float(burst or max(5, per_minute // 3))
        self._last_purge = 0.0

    def allow(self, key: str) -> tuple[bool, float]:
        now = time.time()
        k = hashlib.sha256(("saathi-rl:" + key).encode()).hexdigest()
        if now - self._last_purge > 60:
            self._last_purge = now
            # idle long enough to be full again: same as no row
            self.db.execute("DELETE FROM rate_buckets WHERE updated_at < ?", (now - self.capacity / self.rate,))
        p = {"k": k, "now": now, "cap": self.capacity, "rate": self.rate}
        row = self.db.one(
            "INSERT INTO rate_buckets(key, tokens, updated_at) VALUES(:k, :cap - 1, :now) "
            "ON CONFLICT(key) DO UPDATE SET "
            "  tokens = min(:cap, tokens + max(0, :now - updated_at) * :rate) - 1, updated_at = :now "
            "  WHERE min(:cap, tokens + max(0, :now - updated_at) * :rate) >= 1 "
            "RETURNING tokens", p)
        if row is not None:
            return True, 0.0
        left = self.db.one("SELECT min(:cap, tokens + max(0, :now - updated_at) * :rate) AS t FROM rate_buckets "
                           "WHERE key = :k", p)
        tokens = left["t"] if left else self.capacity
        return False, max(0.0, (1 - tokens) / self.rate)
