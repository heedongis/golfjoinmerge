from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class JoinListing:
    id: str
    source: str
    region: str
    booking_date: str
    booking_date_sort: str
    tee_time: str
    includes: str
    golf_course: str
    course: str
    holes: str
    green_fee: int | None
    payment_terms: str
    nickname: str
    caddy: str
    join_type: str
    recruits: str
    views: int
    source_url: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
