from __future__ import annotations

from collections import defaultdict
from typing import Any

from regions import REGION_SORT_ORDER

SORT_KEYS = {
    "region": ("region", False),
    "date": ("booking_date_sort", False),
    "tee_time": ("tee_time", False),
    "golf_course": ("golf_course", False),
    "course": ("course", False),
    "holes": ("holes", False),
    "green_fee": ("green_fee", True),
    "join_type": ("join_type", False),
    "source": ("source", False),
}

JOIN_TYPE_ORDER = {
    "남녀무관": 0,
    "남성요청": 1,
    "여성요청": 2,
    "부부커플": 3,
}

SOURCE_ORDER = {
    "golfpang": 0,
    "teeupnjoy": 1,
    "golfmon": 2,
}

MERGE_SOURCES = ("golfpang", "teeupnjoy", "golfmon")


def sort_items(items: list[dict[str, Any]], sort: str, descending: bool = False) -> list[dict[str, Any]]:
    key_name, numeric = SORT_KEYS.get(sort, SORT_KEYS["date"])
    reverse = descending

    def sort_key(item: dict[str, Any]) -> tuple[Any, ...]:
        if key_name == "join_type":
            return (JOIN_TYPE_ORDER.get(item.get("join_type", ""), 99), item.get("join_type", ""))
        if key_name == "source":
            return (SOURCE_ORDER.get(item.get("source", ""), 99), item.get("source", ""))
        if key_name == "region":
            region = item.get("region", "")
            return (REGION_SORT_ORDER.get(region, 99), region)
        if numeric:
            return (item.get(key_name) is None, item.get(key_name) or -1)
        if key_name == "booking_date_sort":
            return (item.get("booking_date_sort", ""), item.get("tee_time", ""))
        return (item.get(key_name, ""),)

    return sorted(items, key=sort_key, reverse=reverse)


def merge_by_date_and_time(responses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_date: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(
        lambda: {source: [] for source in MERGE_SOURCES}
    )
    for response in responses:
        source = response.get("source", "")
        for item in response.get("items", []):
            bucket = by_date[item.get("booking_date_sort", "")]
            if source in bucket:
                bucket[source].append(item)
            else:
                bucket.setdefault("other", []).append(item)

    merged: list[dict[str, Any]] = []
    for date in sorted(by_date.keys()):
        day = by_date[date]
        source_items = {
            source: sorted(day.get(source, []), key=lambda item: item.get("tee_time", ""))
            for source in MERGE_SOURCES
        }
        other_items = day.get("other", [])
        indices = {source: 0 for source in MERGE_SOURCES}

        while any(indices[source] < len(source_items[source]) for source in MERGE_SOURCES):
            for source in MERGE_SOURCES:
                idx = indices[source]
                if idx < len(source_items[source]):
                    merged.append(source_items[source][idx])
                    indices[source] += 1

        merged.extend(other_items)
    return merged


def paginate_items(items: list[dict[str, Any]], page: int, page_size: int) -> dict[str, Any]:
    total_count = len(items)
    total_pages = max(1, (total_count + page_size - 1) // page_size)
    current_page = min(max(page, 1), total_pages)
    start = (current_page - 1) * page_size
    end = start + page_size

    return {
        "items": items[start:end],
        "page": current_page,
        "total_pages": total_pages,
        "total_count": total_count,
        "fetched_count": min(page_size, max(0, total_count - start)),
    }


def merge_responses(
    *responses: dict[str, Any],
    sort: str = "date",
    sort_dir: str = "asc",
    page: int = 1,
    page_size: int = 100,
) -> dict[str, Any]:
    descending = sort_dir == "desc"
    if sort in {"date", "tee_time"}:
        merged = merge_by_date_and_time(list(responses))
        if sort == "tee_time":
            merged = sort_items(merged, "tee_time", descending=descending)
        elif descending:
            merged.reverse()
    else:
        merged = []
        for response in responses:
            merged.extend(response.get("items", []))
        merged = sort_items(merged, sort, descending=descending)

    result = paginate_items(merged, page, page_size)
    result["sources"] = {
        response.get("source", "unknown"): response.get("total_count", len(response.get("items", [])))
        for response in responses
        if "source" in response
    }
    return result
