from __future__ import annotations

import os
import re
import threading
import time
from typing import Any

import httpx

from fetch_log import get_logger

_log = get_logger("geocode")

REGION_CENTERS: dict[str, tuple[float, float]] = {
    "경기북부": (37.75, 127.05),
    "경기남부": (37.25, 127.05),
    "강원권": (37.75, 128.20),
    "충청권": (36.65, 127.25),
    "경상권": (35.85, 128.60),
    "전라권": (35.15, 126.85),
    "제주권": (33.40, 126.55),
}

DEFAULT_CENTER = (37.5665, 126.9780)
NAVER_LOCAL_URL = "https://openapi.naver.com/v1/search/local.json"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "golf-join-viewer/1.0 (local dev)"
_last_request_at = 0.0
_rate_lock = threading.Lock()
_naver_warned = False


class GeocodeCache:
    def __init__(self) -> None:
        self._entries: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def get(self, golf_course: str, region: str) -> dict[str, Any] | None:
        key = _cache_key(golf_course, region)
        with self._lock:
            return self._entries.get(key)

    def set(self, golf_course: str, region: str, result: dict[str, Any]) -> None:
        key = _cache_key(golf_course, region)
        with self._lock:
            self._entries[key] = result


geocode_cache = GeocodeCache()


def _cache_key(golf_course: str, region: str) -> str:
    return f"{golf_course.strip().casefold()}|{region.strip().casefold()}"


def _naver_credentials() -> tuple[str, str]:
    return (
        os.environ.get("NAVER_CLIENT_ID", "").strip(),
        os.environ.get("NAVER_CLIENT_SECRET", "").strip(),
    )


def _normalize_course_name(value: str) -> str:
    text = re.sub(r"\s+", "", value.casefold())
    return re.sub(r"(cc|gc|골프장|countryclub|golfclub)$", "", text)


def _strip_html(value: str) -> str:
    return re.sub(r"<[^>]+>", "", value or "").strip()


def _score_naver_item(item: dict[str, Any], course: str, region: str) -> int:
    title = _normalize_course_name(_strip_html(str(item.get("title") or "")))
    target = _normalize_course_name(course)
    score = 0

    if title and target:
        if title == target:
            score += 100
        elif target in title or title in target:
            score += 70

    category = str(item.get("category") or "")
    if "골프" in category:
        score += 25

    address = str(item.get("roadAddress") or item.get("address") or "")
    region_hint = region.replace("권", "")
    if region_hint and region_hint in address:
        score += 10

    return score


def _lookup_naver(query: str, *, course: str, region: str) -> tuple[float, float, str] | None:
    client_id, client_secret = _naver_credentials()
    global _naver_warned
    if not client_id or not client_secret:
        if not _naver_warned:
            _log.warning(
                "NAVER_CLIENT_ID/NAVER_CLIENT_SECRET 미설정 — 네이버 지역 검색을 사용할 수 없습니다."
            )
            _naver_warned = True
        return None

    try:
        response = httpx.get(
            NAVER_LOCAL_URL,
            params={"query": query, "display": 5, "sort": "random"},
            headers={
                "X-NCP-APIGW-API-KEY-ID": client_id,
                "X-NCP-APIGW-API-KEY": client_secret,
            },
            timeout=10.0,
        )
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        _log.warning("naver lookup failed (%s): %s", query, exc)
        return None

    items = payload.get("items") or []
    if not items:
        return None

    best = max(items, key=lambda item: _score_naver_item(item, course, region))
    if _score_naver_item(best, course, region) < 40:
        return None

    try:
        lng = int(best["mapx"]) / 10_000_000
        lat = int(best["mapy"]) / 10_000_000
    except (KeyError, TypeError, ValueError):
        return None

    title = _strip_html(str(best.get("title") or course))
    address = str(best.get("roadAddress") or best.get("address") or "").strip()
    label = f"{title} · {address}" if address else title
    return lat, lng, label


def _throttle_nominatim() -> None:
    global _last_request_at
    with _rate_lock:
        elapsed = time.time() - _last_request_at
        if elapsed < 1.1:
            time.sleep(1.1 - elapsed)
        _last_request_at = time.time()


def _lookup_nominatim(query: str) -> tuple[float, float, str] | None:
    _throttle_nominatim()
    params = {
        "q": query,
        "format": "json",
        "limit": 1,
        "countrycodes": "kr",
    }
    try:
        response = httpx.get(
            NOMINATIM_URL,
            params=params,
            headers={"User-Agent": USER_AGENT},
            timeout=10.0,
        )
        response.raise_for_status()
        results = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        _log.warning("nominatim lookup failed (%s): %s", query, exc)
        return None

    if not results:
        return None

    item = results[0]
    try:
        lat = float(item["lat"])
        lng = float(item["lon"])
    except (KeyError, TypeError, ValueError):
        return None

    label = str(item.get("display_name") or query).strip()
    return lat, lng, label


def _region_fallback(region: str) -> tuple[float, float]:
    return REGION_CENTERS.get(region.strip(), DEFAULT_CENTER)


def _build_result(
    *,
    course: str,
    region_name: str,
    lat: float,
    lng: float,
    label: str,
    precision: str,
    provider: str,
) -> dict[str, Any]:
    return {
        "golf_course": course,
        "region": region_name,
        "latitude": lat,
        "longitude": lng,
        "label": label,
        "precision": precision,
        "provider": provider,
    }


def geocode_golf_course(golf_course: str, region: str = "") -> dict[str, Any]:
    course = golf_course.strip()
    region_name = region.strip()
    if not course:
        lat, lng = _region_fallback(region_name)
        return _build_result(
            course=course,
            region_name=region_name,
            lat=lat,
            lng=lng,
            label=region_name or "대한민국",
            precision="region",
            provider="fallback",
        )

    cached = geocode_cache.get(course, region_name)
    if cached is not None:
        return cached

    naver_queries = [
        f"{course} 골프장",
        course,
        f"{course} {region_name}".strip(),
    ]
    for query in naver_queries:
        found = _lookup_naver(query, course=course, region=region_name)
        if found is None:
            continue
        lat, lng, label = found
        result = _build_result(
            course=course,
            region_name=region_name,
            lat=lat,
            lng=lng,
            label=label,
            precision="exact",
            provider="naver",
        )
        geocode_cache.set(course, region_name, result)
        _log.info("naver geocode hit: %s (%s) -> %.5f, %.5f", course, region_name, lat, lng)
        return result

    nominatim_queries = [
        f"{course} 골프장 {region_name} 대한민국".strip(),
        f"{course} golf course {region_name} Korea".strip(),
        f"{course} 골프장 대한민국",
    ]
    for query in nominatim_queries:
        if not query:
            continue
        found = _lookup_nominatim(query)
        if found is None:
            continue
        lat, lng, label = found
        result = _build_result(
            course=course,
            region_name=region_name,
            lat=lat,
            lng=lng,
            label=label,
            precision="exact",
            provider="nominatim",
        )
        geocode_cache.set(course, region_name, result)
        _log.info("nominatim geocode hit: %s (%s) -> %.5f, %.5f", course, region_name, lat, lng)
        return result

    lat, lng = _region_fallback(region_name)
    result = _build_result(
        course=course,
        region_name=region_name,
        lat=lat,
        lng=lng,
        label=f"{course} ({region_name or '지역 미상'})",
        precision="region",
        provider="fallback",
    )
    geocode_cache.set(course, region_name, result)
    _log.info("geocode fallback: %s (%s) -> region center", course, region_name)
    return result
