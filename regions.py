from __future__ import annotations

UNIFIED_REGIONS: tuple[str, ...] = (
    "경기북부",
    "경기남부",
    "강원권",
    "충청권",
    "경상권",
    "전라권",
    "제주권",
)

GOLFPANG_TO_UNIFIED: dict[str, str] = {
    "한강이남": "경기남부",
    "강북/경춘": "경기북부",
    "충청": "충청권",
    "원주/영동": "강원권",
    "영남": "경상권",
    "호남": "전라권",
    "제주": "제주권",
}

GOLFMON_TO_UNIFIED: dict[str, str] = {
    "경기북부": "경기북부",
    "경기남부": "경기남부",
    "경기동부": "강원권",
    "인천경인": "경기남부",
    "충청": "충청권",
    "강원": "강원권",
    "전라": "전라권",
    "경상": "경상권",
    "제주": "제주권",
}

REGION_SORT_ORDER: dict[str, int] = {
    name: index for index, name in enumerate(UNIFIED_REGIONS)
}


def normalize_region(source: str, raw: str) -> str:
    value = (raw or "").strip()
    if not value:
        return ""

    if source == "golfpang":
        return GOLFPANG_TO_UNIFIED.get(value, value)
    if source == "golfmon":
        return GOLFMON_TO_UNIFIED.get(value, value)
    if value in UNIFIED_REGIONS:
        return value
    return value
