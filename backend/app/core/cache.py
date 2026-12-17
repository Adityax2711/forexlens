"""JSON cache with Redis as the primary backend and an in-process TTL fallback.

The fallback keeps local development and tests working without Redis. Redis
errors never break a request: they are logged and the in-process cache is used.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any

from app.core.config import get_settings

log = logging.getLogger(__name__)


class Cache:
    def __init__(self, redis_url: str | None):
        self._mem: dict[str, tuple[float, str]] = {}
        self._lock = threading.Lock()
        self._redis = None
        if redis_url:
            try:
                import redis

                client = redis.Redis.from_url(redis_url, socket_connect_timeout=1, socket_timeout=1)
                client.ping()
                self._redis = client
                log.info("Redis cache connected")
            except Exception as exc:  # noqa: BLE001
                log.warning("Redis unavailable (%s); using in-memory cache", exc)

    @property
    def backend(self) -> str:
        return "redis" if self._redis else "memory"

    def get(self, key: str) -> Any | None:
        if self._redis:
            try:
                raw = self._redis.get(key)
                return json.loads(raw) if raw else None
            except Exception as exc:  # noqa: BLE001
                log.warning("Redis get failed: %s", exc)
        with self._lock:
            item = self._mem.get(key)
            if not item:
                return None
            expires, raw = item
            if expires < time.monotonic():
                self._mem.pop(key, None)
                return None
            return json.loads(raw)

    def set(self, key: str, value: Any, ttl: int) -> None:
        raw = json.dumps(value, default=str)
        if self._redis:
            try:
                self._redis.setex(key, ttl, raw)
                return
            except Exception as exc:  # noqa: BLE001
                log.warning("Redis set failed: %s", exc)
        with self._lock:
            self._mem[key] = (time.monotonic() + ttl, raw)

    def incr_window(self, key: str, window_seconds: int) -> int:
        """Fixed-window counter used by the rate limiter. Returns the new count."""
        if self._redis:
            try:
                pipe = self._redis.pipeline()
                pipe.incr(key)
                pipe.expire(key, window_seconds, nx=True)
                return int(pipe.execute()[0])
            except Exception as exc:  # noqa: BLE001
                log.warning("Redis incr failed: %s", exc)
        now = time.monotonic()
        with self._lock:
            expires, raw = self._mem.get(key, (0.0, "0"))
            if expires < now:
                expires, raw = now + window_seconds, "0"
            count = int(raw) + 1
            self._mem[key] = (expires, str(count))
            return count

    def clear(self) -> None:
        with self._lock:
            self._mem.clear()


_cache: Cache | None = None


def get_cache() -> Cache:
    global _cache
    if _cache is None:
        _cache = Cache(get_settings().redis_url)
    return _cache


def reset_cache() -> None:
    global _cache
    _cache = None
