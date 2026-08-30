from __future__ import annotations

import os
import re
import time
from datetime import datetime, timedelta
from typing import Any

import httpx

from fetch_log import get_logger
from models import JoinListing
from regions import normalize_region

_log = get_logger("golfmon")

BASE_URL = "https://golfmon.net"
API_URL = f"{BASE_URL}/api"
JOIN_LIST_URL = f"{BASE_URL}/booking/join"
JOIN_LIST_REFERER = f"{JOIN_LIST_URL}"
DETAIL_URL = f"{BASE_URL}/booking/view"

DEFAULT_DAYS = 7
DEFAULT_LATITUDE = 37.5665
DEFAULT_LONGITUDE = 126.9780
TRANSFER_JOIN_TYPE_JOIN = 2
FETCH_SORT_PRICE_ASC = "priceAsc"
FETCH_GREEN_FEE_PRICE_ASC = 1
MAX_PAGES_PER_REGION_PER_DAY = 100
REQUEST_DELAY_SEC = 0.12
MAX_RETRIES = 4
RETRY_BACKOFF_SEC = 0.8

# 골프몬은 location_fk=0(전체)이면 빈 목록이므로 지역별로 조회 후 합칩니다.
REGION_FKS: dict[int, str] = {
    1: "경기북부",
    2: "경기남부",
    3: "충청",
    4: "강원",
    5: "전라",
    6: "경상",
    7: "제주",
    8: "경기동부",
    9: "인천경인",
}

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

WEEKDAYS = ("월", "화", "수", "목", "금", "토", "일")

CADDY_LABELS = {
    0: "캐디",
    1: "노캐디",
    2: "운전캐디",
    3: "교육생캐디",
}

def _compact_dates(start: datetime, end: datetime) -> list[str]:
    dates: list[str] = []
    current = start
    while current <= end:
        dates.append(current.strftime("%Y-%m-%d"))
        current += timedelta(days=1)
    return dates


def _parse_green_fee(value: Any) -> int | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or "문의" in text:
        return None
    digits = re.sub(r"[^\d]", "", text)
    return int(digits) if digits else None


def _format_booking_date(year: int, month: int, day: int) -> tuple[str, str]:
    date = datetime(year, month, day)
    booking_date = f"{month:02d}월{day:02d}일 ({WEEKDAYS[date.weekday()]})"
    return booking_date, date.strftime("%Y-%m-%d")


def _parse_item_datetime(item: dict[str, Any]) -> tuple[str, str, str]:
    for key in ("originalDate", "dates"):
        raw = str(item.get(key) or "").strip()
        if not raw:
            continue
        iso_match = re.match(r"(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}:\d{2}))?", raw)
        if iso_match:
            year, month, day, tee_time = iso_match.groups()
            booking_date, booking_date_sort = _format_booking_date(int(year), int(month), int(day))
            return booking_date, booking_date_sort, tee_time or ""

    raw_date = str(item.get("date") or "").strip()
    raw_time = str(item.get("time") or "").strip()

    slash_match = re.match(r"(\d{2})/(\d{2})\([^)]+\)\s*(\d{1,2}:\d{2})?", raw_date)
    if slash_match:
        month, day, tee_time = slash_match.groups()
        year = datetime.now().year
        booking_date, booking_date_sort = _format_booking_date(year, int(month), int(day))
        return booking_date, booking_date_sort, tee_time or raw_time

    iso_match = re.search(r"(\d{4})-(\d{2})-(\d{2})", raw_date)
    if iso_match:
        year, month, day = map(int, iso_match.groups())
        booking_date, booking_date_sort = _format_booking_date(year, month, day)
        tee_time = raw_time
        if not tee_time:
            time_match = re.search(r"(\d{1,2}:\d{2})", raw_date)
            tee_time = time_match.group(1) if time_match else ""
        return booking_date, booking_date_sort, tee_time

    korean_match = re.search(r"(\d{2})월(\d{2})일\s*\(([월화수목금토일])\)", raw_date)
    if korean_match:
        month, day = map(int, korean_match.groups()[:2])
        year = datetime.now().year
        booking_date, booking_date_sort = _format_booking_date(year, month, day)
        tee_time = raw_time
        if not tee_time:
            time_match = re.search(r"(\d{1,2}:\d{2})", raw_date)
            tee_time = time_match.group(1) if time_match else ""
        return booking_date, booking_date_sort, tee_time

    time_match = re.search(r"(\d{1,2}:\d{2})", raw_date)
    tee_time = raw_time or (time_match.group(1) if time_match else "")
    return raw_date, raw_date, tee_time


def _parse_option_parts(item: dict[str, Any]) -> list[str]:
    option = item.get("option")
    if isinstance(option, list):
        return [str(value).strip() for value in option if str(value).strip()]
    if option:
        return [part.strip() for part in str(option).split(",") if part.strip()]
    return []


def _parse_includes(item: dict[str, Any]) -> str:
    labels: list[str] = []
    for part in _parse_option_parts(item):
        if "선입" in part:
            continue
        if any(token in part for token in ("식사", "간식", "카트", "포함")):
            labels.append(part)

    if int(item.get("cart") or 0) == 1 and "카트포함" not in labels:
        labels.append("카트포함")
    if int(item.get("isInclude") or item.get("is_include") or 0) == 1 and "식사포함" not in labels:
        labels.append("식사포함")
    return ", ".join(dict.fromkeys(labels))


def _parse_payment_terms(item: dict[str, Any]) -> str:
    labels: list[str] = []
    for part in _parse_option_parts(item):
        if "선입" in part:
            labels.append(part if part.endswith("금") else "선입금")

    if int(item.get("isPP") or item.get("is_pp") or 0) == 1 and "선입금" not in labels:
        labels.append("선입금")
    return ", ".join(dict.fromkeys(labels))


def _parse_caddy(item: dict[str, Any]) -> str:
    raw = item.get("caddy")
    if raw is None or raw == "":
        return "-"
    try:
        return CADDY_LABELS.get(int(raw), str(raw))
    except (TypeError, ValueError):
        return str(raw)


def _parse_join_type(item: dict[str, Any]) -> str:
    target = str(item.get("target") or "").strip()
    if target:
        if "부부" in target or "커플" in target:
            return "부부커플"
        if "남성" in target:
            return "남성요청"
        if "여성" in target:
            return "여성요청"
        if "무관" in target:
            return "남녀무관"
        return target

    join_type_str = int(item.get("joinTypeStr") or 0)
    if join_type_str == 2:
        return "부부커플"
    return "남녀무관"


def _parse_recruits(item: dict[str, Any]) -> str:
    counts = item.get("counts")
    if counts is None or counts == "":
        return ""
    try:
        value = int(counts)
    except (TypeError, ValueError):
        return str(counts)
    return f"{value}명" if value > 0 else ""


def _parse_views(item: dict[str, Any]) -> int:
    for key in ("w_counts", "wCounts", "viewCount", "views"):
        raw = item.get(key)
        if raw is None or raw == "":
            continue
        try:
            return int(raw)
        except (TypeError, ValueError):
            continue
    return 0


def _parse_holes(item: dict[str, Any]) -> str:
    hole = item.get("hole")
    if hole is None or hole == "":
        return "18홀"
    text = str(hole).strip()
    return text if text.endswith("홀") else f"{text}홀"


def _item_key(item: dict[str, Any]) -> str:
    return "|".join(
        [
            str(item.get("id") or item.get("transferJoinID") or ""),
            str(item.get("golfFk") or item.get("golf_fk") or ""),
            str(item.get("date") or ""),
            str(item.get("time") or ""),
            str(item.get("ccName") or item.get("golfName") or ""),
        ]
    )


def _source_url(join_id: str, item: dict[str, Any]) -> str:
    location_fk = str(
        item.get("_location_fk") or item.get("location_fk") or item.get("locationFk") or ""
    ).strip()
    location_param = f"&location={location_fk}" if location_fk else ""
    return f"{DETAIL_URL}?id={join_id}{location_param}&type={TRANSFER_JOIN_TYPE_JOIN}"


def _item_to_listing(item: dict[str, Any], region: str = "") -> JoinListing:
    booking_date, booking_date_sort, tee_time = _parse_item_datetime(item)
    join_id = str(item.get("id") or item.get("transferJoinID") or _item_key(item))
    green_fee = _parse_green_fee(item.get("greenFee"))
    if green_fee is None:
        green_fee = _parse_green_fee(item.get("won"))
    region_name = normalize_region(
        "golfmon",
        region or str(item.get("locationName") or item.get("region") or "").strip(),
    )

    return JoinListing(
        id=join_id,
        source="golfmon",
        region=region_name,
        booking_date=booking_date,
        booking_date_sort=booking_date_sort,
        tee_time=tee_time,
        includes=_parse_includes(item),
        golf_course=str(item.get("ccName") or item.get("golfName") or "").strip(),
        course="",
        holes=_parse_holes(item),
        green_fee=green_fee,
        payment_terms=_parse_payment_terms(item),
        nickname=str(item.get("managerName") or item.get("nickName") or "").strip(),
        caddy=_parse_caddy(item),
        join_type=_parse_join_type(item),
        recruits=_parse_recruits(item),
        views=_parse_views(item),
        source_url=_source_url(join_id, item),
    )


def _normalize_tee_time(value: str) -> str:
    match = re.match(r"(\d{1,2}):(\d{2})", value.strip())
    if not match:
        return value.strip()
    return f"{int(match.group(1)):02d}:{match.group(2)}"


def _same_tee_slot_key(item: dict[str, Any]) -> tuple[str, str, str, int | None]:
    _, booking_date_sort, tee_time = _parse_item_datetime(item)
    golf_course = str(item.get("ccName") or item.get("golfName") or "").strip().casefold()
    green_fee = _parse_green_fee(item.get("greenFee"))
    if green_fee is None:
        green_fee = _parse_green_fee(item.get("won"))
    return booking_date_sort, _normalize_tee_time(tee_time), golf_course, green_fee


def _dedupe_same_tee_slots(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unique: dict[tuple[str, str, str, int | None], dict[str, Any]] = {}
    for item in items:
        key = _same_tee_slot_key(item)
        if key not in unique:
            unique[key] = item
    return list(unique.values())


class GolfmonClient:
    def __init__(self, token: str | None = None) -> None:
        self._token = token if token is not None else os.environ.get("GOLFMON_TOKEN", "").strip()
        self._session_ready = False
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
            "Content-Type": "application/json",
            "Origin": BASE_URL,
            "Referer": JOIN_LIST_REFERER,
            "appType": "W",
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-origin",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"

        self._client = httpx.Client(
            headers=headers,
            timeout=60.0,
            follow_redirects=True,
        )

    def close(self) -> None:
        self._client.close()

    def _reset_session(self) -> None:
        self._session_ready = False
        self._client.cookies.clear()

    def _ensure_session(self) -> None:
        if self._session_ready:
            return
        self._client.get(JOIN_LIST_URL)
        time.sleep(REQUEST_DELAY_SEC)
        self._session_ready = True

    def _parse_response(self, response: httpx.Response) -> dict[str, Any]:
        if response.status_code == 403:
            raise ValueError("골프몬 API 접근이 차단되었습니다(403).")
        if response.status_code == 401:
            raise ValueError("골프몬 API 인증 오류(401)입니다.")
        if response.status_code == 429:
            raise ValueError("골프몬 API 요청 한도 초과(429).")
        response.raise_for_status()

        text = response.text.strip()
        if not text:
            raise ValueError("골프몬 응답이 비어 있습니다.")

        try:
            payload = response.json()
        except ValueError as exc:
            raise ValueError("골프몬 응답 형식 오류") from exc

        status = payload.get("status")
        if status not in (200, "200"):
            message = payload.get("message") or payload.get("reason") or "골프몬 조회 실패"
            raise ValueError(str(message))
        return payload

    def _transfer_join_location(
        self,
        *,
        dates: str,
        page: int,
        location_fk: int,
        sort: str = FETCH_SORT_PRICE_ASC,
        green_fee: int | str = FETCH_GREEN_FEE_PRICE_ASC,
    ) -> dict[str, Any]:
        body = {
            "transferJoinTypeID": TRANSFER_JOIN_TYPE_JOIN,
            "dates": dates,
            "location_fk": location_fk,
            "latitude": DEFAULT_LATITUDE,
            "longitude": DEFAULT_LONGITUDE,
            "teeOff": "",
            "greenFee": green_fee,
            "sort": sort,
            "page": page,
            "teeOffBuckets": [],
            "joinPeopleFilters": [],
            "caddyTypes": [],
            "priceRangeTypes": [],
            "specialOptions": [],
        }

        last_error: ValueError | None = None
        for attempt in range(MAX_RETRIES):
            try:
                self._ensure_session()
                response = self._client.post(
                    f"{API_URL}/booking/transfer_join_location",
                    json=body,
                )
                payload = self._parse_response(response)
                time.sleep(REQUEST_DELAY_SEC)
                return payload.get("data") or {}
            except ValueError as exc:
                last_error = exc
                msg = str(exc)
                if "429" in msg and attempt < MAX_RETRIES - 1:
                    wait = RETRY_BACKOFF_SEC * (2 ** attempt)
                    _log.warning("429 rate limit, %.1fs 후 재시도 (%d/%d)", wait, attempt + 1, MAX_RETRIES)
                    time.sleep(wait)
                    continue
                if "403" not in msg or attempt >= MAX_RETRIES - 1:
                    raise
                self._reset_session()
                time.sleep(RETRY_BACKOFF_SEC * (attempt + 1))

        if last_error:
            raise last_error
        return {}

    def _fetch_pages_for_region_date(
        self,
        *,
        location_fk: int,
        date: str,
        max_pages: int,
    ) -> list[dict[str, Any]]:
        collected: dict[str, dict[str, Any]] = {}
        page = 1
        pages_fetched = 0

        while pages_fetched < max_pages:
            try:
                data = self._transfer_join_location(
                    dates=date,
                    page=page,
                    location_fk=location_fk,
                )
            except ValueError:
                if collected:
                    break
                raise

            content = data.get("content") or []
            if not isinstance(content, list):
                break

            before = len(collected)
            for item in content:
                if isinstance(item, dict):
                    collected[_item_key(item)] = item

            pages_fetched += 1
            pagination = data.get("pagination") or {}
            last = pagination.get("last", True)
            region_name = REGION_FKS.get(location_fk, str(location_fk))
            _log.info(
                "%s %s p%d +%d건 (누적 %d)%s",
                date,
                region_name,
                page,
                len(collected) - before,
                len(collected),
                "" if not last else " [last]",
            )
            if last:
                break

            next_page = int(pagination.get("page") or page) + 1
            if next_page <= page:
                break
            page = next_page

        return list(collected.values())

    def _fetch_date_range(
        self,
        dates: list[str],
        *,
        max_pages_per_region_per_day: int,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        collected: dict[str, dict[str, Any]] = {}
        errors: list[str] = []

        for date in dates:
            for location_fk, region_name in REGION_FKS.items():
                try:
                    items = self._fetch_pages_for_region_date(
                        location_fk=location_fk,
                        date=date,
                        max_pages=max_pages_per_region_per_day,
                    )
                except ValueError as exc:
                    errors.append(f"{date}/{region_name}: {exc}")
                    continue

                for item in items:
                    item_key = _item_key(item)
                    if item_key not in collected:
                        item["_region_name"] = region_name
                        item["_location_fk"] = location_fk
                        collected[item_key] = item

        return list(collected.values()), errors

    def fetch_week(
        self,
        *,
        days: int = DEFAULT_DAYS,
    ) -> dict[str, Any]:
        self._reset_session()
        start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=max(days - 1, 0))

        date_list = _compact_dates(start, end)
        max_pages = MAX_PAGES_PER_REGION_PER_DAY
        started = time.perf_counter()
        _log.info(
            "7일 수집 시작 (%s ~ %s, %d지역×일 전체페이지, 가격낮은순)",
            start.strftime("%Y-%m-%d"),
            end.strftime("%Y-%m-%d"),
            len(REGION_FKS),
        )
        raw_items, errors = self._fetch_date_range(
            date_list,
            max_pages_per_region_per_day=max_pages,
        )

        if not raw_items and errors:
            raise ValueError(
                "골프몬 API 조회에 실패했습니다. 잠시 후 다시 시도해 주세요. "
                f"({errors[0]})"
            )

        raw_count = len(raw_items)
        raw_items = _dedupe_same_tee_slots(raw_items)
        if raw_count != len(raw_items):
            _log.info("동일 티슬롯 중복 제거 %d → %d건", raw_count, len(raw_items))
        if errors:
            for warning in errors[:3]:
                _log.warning("조회 경고: %s", warning)

        listings = [
            _item_to_listing(item, region=str(item.get("_region_name") or ""))
            for item in raw_items
        ]
        listings.sort(key=lambda item: (item.booking_date_sort, item.tee_time, item.golf_course))

        elapsed = time.perf_counter() - started
        _log.info("수집 완료 %d건 (%.1fs)", len(listings), elapsed)

        result = {
            "items": [item.to_dict() for item in listings],
            "page": 1,
            "total_pages": 1,
            "total_count": len(listings),
            "fetched_count": len(listings),
            "date_from": start.strftime("%Y-%m-%d"),
            "date_to": end.strftime("%Y-%m-%d"),
        }
        if errors:
            result["warnings"] = errors[:3]
        return result

    def fetch_joins(
        self,
        *,
        rd_date: str = "",
        days: int = DEFAULT_DAYS,
        jitype: str = "",
        clubname: str = "",
    ) -> dict[str, Any]:
        from filters import filter_listing_items

        data = self.fetch_week(days=days)
        items = filter_listing_items(
            data["items"],
            rd_date=rd_date,
            jitype=jitype,
            clubname=clubname,
        )
        result = {
            **data,
            "items": items,
            "total_count": len(items),
            "fetched_count": len(items),
        }
        if rd_date:
            result["date_from"] = rd_date
            result["date_to"] = rd_date
        return result
