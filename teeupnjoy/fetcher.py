from __future__ import annotations

import re
import time
from datetime import datetime, timedelta
from typing import Any

import httpx

from fetch_log import get_logger
from models import JoinListing
from regions import normalize_region

_log = get_logger("teeupnjoy")

APP_URL = "https://app.teeupnjoy.com"
API_URL = "https://api.teeupnjoy.com"
JOIN_LIST_PATH = "/join-public/list"
REGION_CODES_PATH = "/common/codes/ARE"
JOIN_PAGE_URL = f"{APP_URL}/join"
DETAIL_URL = f"{APP_URL}/join/apply"

DEFAULT_DAYS = 7
PAGE_SIZE = 100
MAX_PAGES_PER_DAY = 20
# 모집중만 (모집마감/완료 제외). API: statusFilter=recruiting → sttusCd=20
STATUS_FILTER_RECRUITING = "recruiting"

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

WEEKDAYS = ("월", "화", "수", "목", "금", "토", "일")

JOIN_TYPE_LABELS = {
    "10": "남녀무관",
    "20": "부부커플",
    "30": "부부커플",
    "50": "부부커플",
    "60": "남성요청",
    "70": "여성요청",
}


def _compact_date(value: datetime) -> str:
    return value.strftime("%Y%m%d")


def _parse_compact_date(value: str) -> datetime:
    return datetime.strptime(value, "%Y%m%d")


def _format_booking_date(value: str) -> tuple[str, str]:
    date = _parse_compact_date(value)
    booking_date = f"{date.month:02d}월{date.day:02d}일 ({WEEKDAYS[date.weekday()]})"
    return booking_date, date.strftime("%Y-%m-%d")


def _format_tee_time(value: str) -> str:
    digits = re.sub(r"[^\d]", "", value)
    if len(digits) < 3:
        return value
    digits = digits.zfill(4)
    return f"{digits[:2]}:{digits[2:]}"


def _parse_green_fee(value: Any) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(value)
    digits = re.sub(r"[^\d]", "", str(value))
    return int(digits) if digits else None


def _parse_join_type(rcrit_cd: str, rcrit_cd_nm: str = "") -> str:
    if rcrit_cd in JOIN_TYPE_LABELS:
        return JOIN_TYPE_LABELS[rcrit_cd]
    if "남성" in rcrit_cd_nm:
        return "남성요청"
    if "여성" in rcrit_cd_nm:
        return "여성요청"
    if "부부" in rcrit_cd_nm:
        return "부부커플"
    return "남녀무관"


def _parse_recruits(item: dict[str, Any]) -> str:
    remaining = item.get("remainingSlots")
    if remaining is not None and str(remaining).strip() != "":
        try:
            value = int(remaining)
            return f"{value}명" if value > 0 else ""
        except (TypeError, ValueError):
            pass

    reserve = item.get("reserveInwon")
    ok_count = item.get("okUserCount")
    try:
        if reserve is not None and ok_count is not None:
            open_slots = int(reserve) - int(ok_count)
            if open_slots > 0:
                return f"{open_slots}명"
    except (TypeError, ValueError):
        pass
    return ""


def _parse_holes(item: dict[str, Any]) -> str:
    hole_name = str(item.get("holeName") or "").strip()
    if hole_name:
        return hole_name if hole_name.endswith("홀") else f"{hole_name}홀"
    course = str(item.get("bookingCourse") or "")
    match = re.search(r"(\d+)\s*홀", course)
    if match:
        return f"{match.group(1)}홀"
    return "18홀"


def _parse_includes(item: dict[str, Any]) -> str:
    labels: list[str] = []
    cart_fee = _parse_green_fee(item.get("cartFee"))
    if cart_fee == 0:
        labels.append("카트포함")
    return ", ".join(labels)


def _item_key(item: dict[str, Any]) -> str:
    return "|".join(
        [
            str(item.get("joinSeq", "")),
            str(item.get("bSeq", "")),
            str(item.get("clubId", "")),
            str(item.get("bookingDay", "")),
            str(item.get("bookingTime", "")),
        ]
    )


def _item_to_listing(
    item: dict[str, Any],
    category_regions: dict[str, str] | None = None,
) -> JoinListing:
    booking_day = str(item.get("bookingDay", ""))
    booking_date, booking_date_sort = _format_booking_date(booking_day)
    club_id = str(item.get("clubId", ""))
    join_seq = str(item.get("joinSeq", item.get("bSeq", "")))
    b_seq = str(item.get("bSeq", "") or "")
    category = str(item.get("categoryNm") or "").strip()
    region = normalize_region(
        "teeupnjoy",
        (category_regions or {}).get(category, category),
    )
    green_fee = _parse_green_fee(item.get("greenfee"))
    if green_fee is None:
        green_fee = _parse_green_fee(item.get("totalFee"))

    source_url = DETAIL_URL
    if join_seq:
        source_url = f"{DETAIL_URL}?joinSeq={join_seq}"
        if b_seq and b_seq != "0":
            source_url += f"&bSeq={b_seq}"

    return JoinListing(
        id=join_seq,
        source="teeupnjoy",
        region=region,
        booking_date=booking_date,
        booking_date_sort=booking_date_sort,
        tee_time=_format_tee_time(str(item.get("bookingTime", ""))),
        includes=_parse_includes(item),
        golf_course=str(item.get("clubName") or item.get("prName") or "").strip(),
        course=str(item.get("bookingCourse") or "").strip(),
        holes=_parse_holes(item),
        green_fee=green_fee,
        payment_terms="",
        nickname=str(item.get("hostMemName") or "").strip(),
        caddy="-",
        join_type=_parse_join_type(str(item.get("rcritCd", "")), str(item.get("rcritCdNm") or "")),
        recruits=_parse_recruits(item),
        views=0,
        source_url=source_url,
    )


def _date_window(rd_date: str = "", days: int = DEFAULT_DAYS) -> tuple[datetime, datetime]:
    if rd_date:
        start = datetime.strptime(rd_date, "%Y-%m-%d")
        return start, start

    start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=max(days - 1, 0))
    return start, end


def _compact_dates(start: datetime, end: datetime) -> list[str]:
    dates: list[str] = []
    current = start
    while current <= end:
        dates.append(_compact_date(current))
        current += timedelta(days=1)
    return dates


class TeeupnjoyClient:
    def __init__(self) -> None:
        self._client = httpx.Client(
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json, text/plain, */*",
                "Content-Type": "application/json",
                "accept-version": "1.0.0",
                "Origin": APP_URL,
                "Referer": JOIN_PAGE_URL,
            },
            timeout=60.0,
            follow_redirects=True,
        )
        self._session_ready = False

    def close(self) -> None:
        self._client.close()

    def _ensure_session(self) -> None:
        if self._session_ready:
            return
        self._client.get(JOIN_PAGE_URL)
        self._session_ready = True

    def _parse_json_response(self, response: httpx.Response) -> dict[str, Any]:
        text = response.text.strip()
        if not text.startswith("{"):
            raise ValueError("티업엔조이 응답 형식 오류")

        data = response.json()
        if not data.get("success"):
            message = data.get("message") or data.get("redirect") or "티업엔조이 조회 실패"
            raise ValueError(str(message))
        return data

    def _load_category_regions(self) -> dict[str, str]:
        response = self._client.get(f"{API_URL}{REGION_CODES_PATH}")
        response.raise_for_status()
        data = self._parse_json_response(response)
        mapping: dict[str, str] = {}
        for code in data.get("codes") or []:
            if not isinstance(code, dict):
                continue
            name = str(code.get("codeName") or "").strip()
            region = str(code.get("subName") or "").strip()
            if name and region:
                mapping[name] = region
        _log.info("지역 코드 %d개 로드", len(mapping))
        return mapping

    def _list_page(self, *, date: str, page_index: int) -> dict[str, Any]:
        response = self._client.get(
            f"{API_URL}{JOIN_LIST_PATH}",
            params={
                "pageIndex": page_index,
                "pageSize": PAGE_SIZE,
                "date": date,
                "statusFilter": STATUS_FILTER_RECRUITING,
            },
        )
        response.raise_for_status()
        return self._parse_json_response(response)

    def _fetch_range(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        started = time.perf_counter()
        date_from = start.strftime("%Y-%m-%d")
        date_to = end.strftime("%Y-%m-%d")
        _log.info("7일 수집 시작 (%s ~ %s)", date_from, date_to)

        collected: dict[str, dict[str, Any]] = {}
        for day in _compact_dates(start, end):
            page = 0
            day_new = 0
            while page < MAX_PAGES_PER_DAY:
                data = self._list_page(date=day, page_index=page)
                items = data.get("items") or []
                if not isinstance(items, list):
                    break

                before = len(collected)
                for item in items:
                    if isinstance(item, dict) and item.get("joinSeq"):
                        collected[_item_key(item)] = item
                added = len(collected) - before
                day_new += added
                total = data.get("totalCount")
                has_more = bool(data.get("hasMore"))
                _log.info(
                    "%s p%d +%d건 (일누적 %d%s)",
                    day,
                    page,
                    added,
                    day_new,
                    f", total={total}" if total is not None else "",
                )
                if not has_more or not items:
                    break
                page += 1

        elapsed = time.perf_counter() - started
        _log.info("수집 완료 %d건 (%.1fs)", len(collected), elapsed)
        return list(collected.values())

    def fetch_week(self, *, days: int = DEFAULT_DAYS) -> dict[str, Any]:
        self._ensure_session()
        start, end = _date_window(rd_date="", days=days)

        category_regions = self._load_category_regions()
        raw_items = self._fetch_range(start, end)
        listings = [_item_to_listing(item, category_regions) for item in raw_items]
        listings.sort(key=lambda item: (item.booking_date_sort, item.tee_time, item.golf_course))

        return {
            "items": [item.to_dict() for item in listings],
            "page": 1,
            "total_pages": 1,
            "total_count": len(listings),
            "fetched_count": len(listings),
            "date_from": start.strftime("%Y-%m-%d"),
            "date_to": end.strftime("%Y-%m-%d"),
        }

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
