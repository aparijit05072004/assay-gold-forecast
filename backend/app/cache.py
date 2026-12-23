"""Cache + rate-limit backend: Redis when available, in-process otherwise."""
from __future__ import annotations

import json
import logging
import threading
import time
from collections import OrderedDict, deque
from typing import Any

from .config import get_settings

log = logging.getLogger("assay.cache")


class _MemoryBackend:
    MAX_ENTRIES = 256       # least recently used entries go first
    MAX_CLIENTS = 10_000    # rate-limit keys kept before idle ones are swept

    def __init__(self) -> None:
        self._data: OrderedDict[str, tuple[float, str]] = OrderedDict()
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> str | None:
        with self._lock:
            item = self._data.get(key)
            if not item:
                return None
            exp, val = item
            if exp and exp < time.time():
                self._data.pop(key, None)
                return None
            self._data.move_to_end(key)
            return val

    def set(self, key: str, value: str, ttl: int | None) -> None:
        with self._lock:
            self._data[key] = (time.time() + ttl if ttl else 0, value)
            self._data.move_to_end(key)
            while len(self._data) > self.MAX_ENTRIES:
                self._data.popitem(last=False)

    def delete_prefix(self, prefix: str) -> int:
        with self._lock:
            keys = [k for k in self._data if k.startswith(prefix)]
            for k in keys:
                self._data.pop(k, None)
            return len(keys)

    def sliding_window(self, key: str, limit: int, window: int) -> bool:
        now = time.time()
        with self._lock:
            if len(self._hits) > self.MAX_CLIENTS:
                self._hits = {k: q for k, q in self._hits.items() if q and q[-1] > now - 3600}
            q = self._hits.setdefault(key, deque())
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True


class _RedisBackend:
    def __init__(self, url: str) -> None:
        import redis  # type: ignore

        self.r = redis.Redis.from_url(url, decode_responses=True, socket_timeout=2)
        self.r.ping()

    def get(self, key: str) -> str | None:
        return self.r.get(key)

    def set(self, key: str, value: str, ttl: int | None) -> None:
        self.r.set(key, value, ex=ttl)

    def delete_prefix(self, prefix: str) -> int:
        keys = list(self.r.scan_iter(f"{prefix}*"))
        return self.r.delete(*keys) if keys else 0

    def sliding_window(self, key: str, limit: int, window: int) -> bool:
        now = time.time()
        k = f"rl:{key}"
        pipe = self.r.pipeline()
        pipe.zremrangebyscore(k, 0, now - window)
        pipe.zcard(k)
        pipe.zadd(k, {str(now): now})
        pipe.expire(k, window)
        _, count, *_ = pipe.execute()
        return count < limit


class Cache:
    def __init__(self) -> None:
        url = get_settings().redis_url
        self.kind = "memory"
        self.backend: Any = _MemoryBackend()
        if url:
            try:
                self.backend = _RedisBackend(url)
                self.kind = "redis"
            except Exception as exc:  # noqa: BLE001
                log.warning("Redis unavailable (%s); using in-process cache", exc)

    def get_json(self, key: str) -> Any | None:
        raw = self.backend.get(key)
        return json.loads(raw) if raw else None

    def set_json(self, key: str, value: Any, ttl: int | None = None) -> None:
        self.backend.set(key, json.dumps(value, default=str), ttl)

    def invalidate(self, prefix: str) -> int:
        return self.backend.delete_prefix(prefix)

    def allow(self, key: str, limit: int, window: int) -> bool:
        return self.backend.sliding_window(key, limit, window)


cache = Cache()
