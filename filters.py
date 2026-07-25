from __future__ import annotations

import re
from typing import Any

JOIN_TYPE_BY_CODE = {
    "0": {"남녀무관", "무관"},
    "1": {"부부커플", "부부"},
    "2": {"남성요청", "남성"},
    "3": {"여성요청", "여성"},
}

_TIME_PATTERN = re.compile(r"(\d{1,2}):(\d{2})")


def _parse_time_minutes(value: str) -> int | None:
    match = _TIME_PATTERN.search((value or "").strip())
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        return None
    return hour * 60 + minute


def filter_listing_items(
    items: list[dict[str, Any]],
    *,
    rd_date: str = "",
    time_from: str = "",
    time_to: str = "",
    region: str = "",
    jitype: str = "",
    clubname: str = "",
) -> list[dict[str, Any]]:
    filtered = items

    if region:
        filtered = [item for item in filtered if item.get("region") == region]

    if rd_date:
        filtered = [
            item for item in filtered if item.get("booking_date_sort") == rd_date
        ]

    if time_from or time_to:
        start = _parse_time_minutes(time_from) if time_from else 0
        end = _parse_time_minutes(time_to) if time_to else (23 * 60 + 59)
        if start is None:
            start = 0
        if end is None:
            end = 23 * 60 + 59
        if start > end:
            start, end = end, start
        filtered = [
            item
            for item in filtered
            if (minutes := _parse_time_minutes(item.get("tee_time", ""))) is not None
            and start <= minutes <= end
        ]

    if clubname:
        keyword = clubname.strip().casefold()
        filtered = [
            item
            for item in filtered
            if keyword in (item.get("golf_course") or "").casefold()
        ]

    if jitype:
        allowed = JOIN_TYPE_BY_CODE.get(jitype)
        if allowed:
            filtered = [
                item
                for item in filtered
                if any(token in (item.get("join_type") or "") for token in allowed)
            ]

    return filtered


def unique_golf_courses(items: list[dict[str, Any]]) -> list[str]:
    names = {
        str(item.get("golf_course") or "").strip()
        for item in items
    }
    return sorted((name for name in names if name), key=lambda value: value.casefold())
