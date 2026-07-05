from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Any

import httpx
from bs4 import BeautifulSoup

from models import JoinListing

BASE_URL = "https://www.teeupnjoy.com"
MAIN_URL = f"{BASE_URL}/hp/webMain.do"
RESLIST_URL = f"{BASE_URL}/hp/join/reslist.do"
SEARCH_URL = f"{BASE_URL}/hp/join/hpJoinTeeTimeSearchClub.do"
WEB_MAIN_LIST_URL = f"{BASE_URL}/hp/join/webMainList.do"

DEFAULT_DAYS = 7

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

WEEKDAYS = ("월", "화", "수", "목", "금", "토", "일")

RCRIT_FILTER = {
    "0": {"10"},
    "1": {"50"},
    "2": {"60"},
    "3": {"70"},
}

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


def _parse_green_fee(value: str | None) -> int | None:
    if not value:
        return None
    digits = re.sub(r"[^\d]", "", value)
    return int(digits) if digits else None


def _parse_join_type(rcrit_cd: str, rcrit_cd_nm: str) -> str:
    if rcrit_cd in JOIN_TYPE_LABELS:
        return JOIN_TYPE_LABELS[rcrit_cd]
    if "남성" in rcrit_cd_nm:
        return "남성요청"
    if "여성" in rcrit_cd_nm:
        return "여성요청"
    if "부부" in rcrit_cd_nm:
        return "부부커플"
    return "남녀무관"


def _parse_recruits(join_info: str | None) -> str:
    if not join_info:
        return ""
    parts = join_info.split("|")
    if len(parts) < 3:
        return ""
    slots = [slot.strip() for slot in parts[2].split(",") if slot.strip()]
    open_slots = sum(1 for slot in slots if slot.upper() == "X")
    if open_slots:
        return f"{open_slots}명"
    joined = parts[0].strip()
    return f"{joined}명" if joined.isdigit() else ""


def _parse_nickname(join_info: str | None) -> str:
    if not join_info:
        return ""
    parts = join_info.split("|")
    if len(parts) < 4 or not parts[3]:
        return ""
    names = [name.strip() for name in parts[3].split(",") if name.strip()]
    return names[0] if names else ""


def _item_key(item: dict[str, Any]) -> str:
    return "|".join(
        [
            str(item.get("joinSeq", "")),
            str(item.get("bookingSeq", "")),
            str(item.get("clubId", "")),
            str(item.get("bookingDay", "")),
            str(item.get("bookingTime", "")),
        ]
    )


def _item_to_listing(item: dict[str, Any], club_regions: dict[str, str] | None = None) -> JoinListing:
    booking_day = str(item.get("bookingDay", ""))
    booking_date, booking_date_sort = _format_booking_date(booking_day)
    join_info = item.get("joinInfo")
    rcrit_cd = str(item.get("rcritCd", ""))
    club_id = str(item.get("clubId", ""))
    join_seq = str(item.get("joinSeq", item.get("bookingSeq", "")))
    region = (club_regions or {}).get(club_id, "")

    return JoinListing(
        id=join_seq,
        source="teeupnjoy",
        region=region,
        booking_date=booking_date,
        booking_date_sort=booking_date_sort,
        tee_time=_format_tee_time(str(item.get("bookingTime", ""))),
        includes="",
        golf_course=item.get("prName", "") or "",
        course=item.get("bookingCourse", "") or "",
        holes="18홀",
        green_fee=_parse_green_fee(item.get("bookDiscount")),
        payment_terms="",
        nickname=_parse_nickname(join_info),
        caddy="-",
        join_type=_parse_join_type(rcrit_cd, item.get("rcritCdNm", "") or ""),
        recruits=_parse_recruits(join_info),
        views=0,
        source_url=f"{RESLIST_URL}?clubId={club_id}&bookingDay={booking_day}",
    )


def _flatten_result_list(result_list: Any) -> list[dict[str, Any]]:
    if isinstance(result_list, list):
        return result_list
    if isinstance(result_list, dict):
        items: list[dict[str, Any]] = []
        for day_items in result_list.values():
            items.extend(day_items)
        return items
    return []


def _date_window(rd_date: str = "", days: int = DEFAULT_DAYS) -> tuple[datetime, datetime]:
    if rd_date:
        start = datetime.strptime(rd_date, "%Y-%m-%d")
        return start, start

    start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=max(days - 1, 0))
    return start, end


class TeeupnjoyClient:
    def __init__(self) -> None:
        self._client = httpx.Client(
            headers={"User-Agent": USER_AGENT},
            timeout=60.0,
            follow_redirects=True,
        )

    def close(self) -> None:
        self._client.close()

    def _ensure_session(self) -> None:
        self._client.get(RESLIST_URL)

    def _load_club_regions(self) -> dict[str, str]:
        response = self._client.post(
            WEB_MAIN_LIST_URL,
            data="",
            headers={
                "Referer": MAIN_URL,
                "X-Requested-With": "XMLHttpRequest",
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            },
        )
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")
        club_regions: dict[str, str] = {}
        for section in soup.select(".perArea"):
            title_el = section.select_one(".tit")
            if not title_el:
                continue
            region = re.sub(r"\s*\d+개\s*$", "", title_el.get_text(strip=True)).strip()
            if not region:
                continue
            for element in section.select("[data-club-id]"):
                club_id = element.get("data-club-id")
                if club_id:
                    club_regions[str(club_id)] = region
        return club_regions

    def _parse_json_response(self, response: httpx.Response) -> dict[str, Any]:
        text = response.text.strip()
        if not text.startswith("{"):
            raise ValueError("티업엔조이 응답 형식 오류")

        data = json.loads(text)
        if not data.get("success"):
            message = data.get("message") or data.get("redirect") or "티업엔조이 조회 실패"
            raise ValueError(str(message))
        return data

    def _search(
        self,
        *,
        booking_day: str,
        booking_end_day: str,
        page_index: int | None = None,
    ) -> dict[str, Any]:
        payload = {
            "trgetTcYn": "Y",
            "bookingDay": booking_day,
            "bookingEndDay": booking_end_day,
            "clubId": "all",
            "joinType": "join",
        }
        if page_index is not None:
            payload["pageIndex"] = str(page_index)

        response = self._client.post(
            SEARCH_URL,
            data=payload,
            headers={
                "Referer": RESLIST_URL,
                "X-Requested-With": "XMLHttpRequest",
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            },
        )
        response.raise_for_status()
        return self._parse_json_response(response)

    def _fetch_range(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        first = self._search(
            booking_day=_compact_date(start),
            booking_end_day=_compact_date(end),
        )

        collected: dict[str, dict[str, Any]] = {}
        for item in _flatten_result_list(first.get("resultList")):
            if item.get("joinSeq"):
                collected[_item_key(item)] = item

        pagination = first.get("resultListPagination", {})
        for day, page_info in pagination.items():
            total_pages = int(page_info.get("totalPageCount", 1) or 1)
            for page in range(2, total_pages + 1):
                page_data = self._search(
                    booking_day=day,
                    booking_end_day=day,
                    page_index=page,
                )
                for item in _flatten_result_list(page_data.get("resultList")):
                    if item.get("joinSeq"):
                        collected[_item_key(item)] = item

        return list(collected.values())

    def fetch_week(self, *, days: int = DEFAULT_DAYS) -> dict[str, Any]:
        self._ensure_session()
        start, end = _date_window(rd_date="", days=days)

        club_regions = self._load_club_regions()
        raw_items = self._fetch_range(start, end)
        listings = [_item_to_listing(item, club_regions) for item in raw_items]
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
