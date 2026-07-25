from __future__ import annotations

import threading
import time
from typing import Any, Callable

from fetch_log import get_logger

DEFAULT_TTL_SEC = 600
_log = get_logger("cache")


class WeekCache:
    def __init__(self, ttl_sec: int = DEFAULT_TTL_SEC) -> None:
        self._ttl_sec = ttl_sec
        self._entries: dict[str, dict[str, Any]] = {}
        self._refreshing: set[str] = set()
        self._lock = threading.Lock()

    def get(self, key: str) -> tuple[dict[str, Any] | None, bool]:
        """캐시 데이터와 신선 여부(is_fresh)를 반환. TTL이 지나도 데이터는 유지."""
        with self._lock:
            entry = self._entries.get(key)
            if not entry:
                return None, False
            is_fresh = time.time() - entry["fetched_at"] <= self._ttl_sec
            return entry["data"], is_fresh

    def set(self, key: str, data: dict[str, Any]) -> None:
        with self._lock:
            self._entries[key] = {
                "fetched_at": time.time(),
                "data": data,
            }

    def is_refreshing(self, key: str) -> bool:
        with self._lock:
            return key in self._refreshing

    def _start_background_refresh(
        self,
        key: str,
        fetch_fn: Callable[[], dict[str, Any]],
    ) -> bool:
        with self._lock:
            if key in self._refreshing:
                return False
            self._refreshing.add(key)

        def worker() -> None:
            try:
                _log.info("%s 백그라운드 fetch 시작", key)
                data = fetch_fn()
                count = data.get("total_count", len(data.get("items", [])))
                self.set(key, data)
                _log.info("%s 백그라운드 fetch 완료 (%d건, TTL %ds)", key, count, self._ttl_sec)
            except Exception as exc:  # noqa: BLE001 — 백그라운드 실패 시 기존 캐시 유지
                _log.warning("%s 백그라운드 fetch 실패: %s", key, exc)
            finally:
                with self._lock:
                    self._refreshing.discard(key)

        threading.Thread(target=worker, name=f"cache-refresh-{key}", daemon=True).start()
        return True

    def get_or_fetch(
        self,
        key: str,
        fetch_fn: Callable[[], dict[str, Any]],
        *,
        refresh: bool = False,
    ) -> tuple[dict[str, Any], bool, bool]:
        """(data, from_cache, refreshing) 반환.

        - 신선한 캐시: 즉시 반환
        - TTL 만료/refresh 요청 + 기존 캐시 있음: 기존 데이터 반환 + 백그라운드 갱신
        - 캐시 없음(첫 로드): 동기 fetch (기다림)
        """
        cached, is_fresh = self.get(key)

        if cached is not None and not refresh and is_fresh:
            refreshing = self.is_refreshing(key)
            count = cached.get("total_count", len(cached.get("items", [])))
            if refreshing:
                _log.info("%s 캐시 히트 (%d건, 백그라운드 갱신 중)", key, count)
            else:
                _log.info("%s 캐시 히트 (%d건)", key, count)
            return cached, True, refreshing

        if cached is not None and (refresh or not is_fresh):
            reason = "refresh" if refresh else "stale"
            started = self._start_background_refresh(key, fetch_fn)
            count = cached.get("total_count", len(cached.get("items", [])))
            _log.info(
                "%s 캐시 %s → 이전 데이터 반환 (%d건)%s",
                key,
                reason,
                count,
                ", 백그라운드 fetch 시작" if started else ", 이미 갱신 중",
            )
            return cached, True, True

        reason = "refresh" if refresh else "miss"
        _log.info("%s 캐시 %s → 동기 fetch 시작 (기존 캐시 없음)", key, reason)
        data = fetch_fn()
        count = data.get("total_count", len(data.get("items", [])))
        self.set(key, data)
        _log.info("%s fetch 완료 (%d건, TTL %ds)", key, count, self._ttl_sec)
        return data, False, False

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._refreshing.clear()
