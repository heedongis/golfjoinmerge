from __future__ import annotations

import time
from typing import Any, Callable

from fetch_log import get_logger

DEFAULT_TTL_SEC = 600
_log = get_logger("cache")


class WeekCache:
    def __init__(self, ttl_sec: int = DEFAULT_TTL_SEC) -> None:
        self._ttl_sec = ttl_sec
        self._entries: dict[str, dict[str, Any]] = {}

    def get(self, key: str) -> dict[str, Any] | None:
        entry = self._entries.get(key)
        if not entry:
            return None
        if time.time() - entry["fetched_at"] > self._ttl_sec:
            del self._entries[key]
            return None
        return entry["data"]

    def set(self, key: str, data: dict[str, Any]) -> None:
        self._entries[key] = {
            "fetched_at": time.time(),
            "data": data,
        }

    def get_or_fetch(
        self,
        key: str,
        fetch_fn: Callable[[], dict[str, Any]],
        *,
        refresh: bool = False,
    ) -> tuple[dict[str, Any], bool]:
        if not refresh:
            cached = self.get(key)
            if cached is not None:
                count = cached.get("total_count", len(cached.get("items", [])))
                _log.info("%s 캐시 히트 (%d건)", key, count)
                return cached, True

        reason = "refresh" if refresh else "miss"
        _log.info("%s 캐시 %s → fetch 시작", key, reason)
        data = fetch_fn()
        count = data.get("total_count", len(data.get("items", [])))
        self.set(key, data)
        _log.info("%s fetch 완료 (%d건, TTL %ds)", key, count, self._ttl_sec)
        return data, False

    def clear(self) -> None:
        self._entries.clear()
