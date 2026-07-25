from __future__ import annotations

import re
import time
from datetime import datetime, timedelta
from typing import Any

import httpx
from bs4 import BeautifulSoup

from fetch_log import get_logger
from models import JoinListing
from regions import normalize_region

_log = get_logger("golfpang")

BASE_URL = "https://www.golfpang.com"
JOIN_LIST_URL = f"{BASE_URL}/web/round/join_list.do"
JOIN_TABLE_URL = f"{BASE_URL}/web/round/join_tblList.do"

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

SORT_KEYS = {
    "region": "sector_desc",
    "date": "rd_date_desc",
    "tee_time": "rd_time_desc",
    "golf_course": "clubname_desc",
    "holes": "holenum_desc",
    # 골팡 API naming: rd_fee_desc = 저가 우선, rd_fee_asc = 고가 우선
    "green_fee": "rd_fee_desc",
}

DEFAULT_FETCH_SORT = "green_fee"
# 일별 전체 페이지 수집. 안전 상한만 둠 (실제로는 total_pages 에서 조기 종료)
DEFAULT_MAX_PAGES_PER_DAY = 100


def _parse_date(raw: str) -> tuple[str, str]:
    match = re.search(r"(\d{2})월(\d{2})일", raw)
    if not match:
        return raw, raw
    month, day = match.groups()
    year = datetime.now().year
    sort_key = f"{year}-{month}-{day}"
    return raw, sort_key


def _parse_green_fee(cell) -> int | None:
    price = cell.select_one("span.price")
    if not price:
        return None
    digits = re.sub(r"[^\d]", "", price.get_text())
    return int(digits) if digits else None


def _parse_includes(cell) -> str:
    labels: list[str] = []
    for img in cell.select("img"):
        alt = (img.get("alt") or "").strip()
        if alt:
            labels.append(alt)
    return ", ".join(labels)


def _parse_join_type(cell) -> tuple[str, str]:
    text = cell.get_text("\n", strip=True)
    parts = [part.strip() for part in text.split("\n") if part.strip()]
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], parts[1]


def _parse_total_count(soup: BeautifulSoup) -> int | None:
    strong = soup.select_one(".num_product strong")
    if not strong:
        return None
    digits = re.sub(r"[^\d]", "", strong.get_text())
    return int(digits) if digits else None


def _parse_total_pages(soup: BeautifulSoup) -> int:
    pages = [
        int(match.group(1))
        for anchor in soup.select(".paging a[onclick]")
        for match in [re.search(r"goPage\((\d+)\)", anchor.get("onclick", ""))]
        if match
    ]
    return max(pages) if pages else 1


def parse_join_table(html: str) -> tuple[list[JoinListing], int | None, int]:
    soup = BeautifulSoup(html, "html.parser")
    listings: list[JoinListing] = []

    for row in soup.select("tbody tr[id^='tr_']"):
        row_id = row.get("id", "").replace("tr_", "")
        cells = row.find_all("td")
        if len(cells) < 12:
            continue

        booking_date, booking_date_sort = _parse_date(cells[1].get_text(strip=True))
        join_type, recruits = _parse_join_type(cells[10])
        views_text = re.sub(r"[^\d]", "", cells[11].get_text())
        green_fee = _parse_green_fee(cells[7])

        listings.append(
            JoinListing(
                id=row_id,
                source="golfpang",
                region=normalize_region("golfpang", cells[0].get_text(strip=True)),
                booking_date=booking_date,
                booking_date_sort=booking_date_sort,
                tee_time=cells[2].get_text(strip=True),
                includes=_parse_includes(cells[3]),
                golf_course=cells[4].get_text(strip=True),
                course="",
                holes=cells[5].get_text(strip=True),
                green_fee=green_fee,
                payment_terms="",
                nickname=cells[8].get_text(" ", strip=True),
                caddy=cells[9].get_text(strip=True),
                join_type=join_type,
                recruits=recruits,
                views=int(views_text) if views_text else 0,
                source_url=f"{JOIN_LIST_URL}?rd_date={booking_date_sort}",
            )
        )

    return listings, _parse_total_count(soup), _parse_total_pages(soup)


class GolfpangClient:
    def __init__(self) -> None:
        self._client = httpx.Client(
            headers={"User-Agent": USER_AGENT},
            timeout=30.0,
            follow_redirects=True,
        )

    def close(self) -> None:
        self._client.close()

    def _ensure_session(self) -> None:
        self._client.get(JOIN_LIST_URL)

    def fetch_joins(
        self,
        *,
        page: int = 1,
        sort: str = "date",
        rd_date: str = "",
        ampm: str = "",
        sector: str = "",
        clubname: str = "",
        jitype: str = "",
        cust_nick: str = "",
        cady_chk: str = "",
    ) -> dict[str, Any]:
        self._ensure_session()

        payload = {
            "pageNum": str(page),
            "bkOrder": SORT_KEYS.get(sort, SORT_KEYS["date"]),
            "rd_date": rd_date,
            "ampm": ampm,
            "sector": sector,
            "idx": "",
            "notima": "",
            "jitype1": jitype,
            "cust_nick": cust_nick,
            "clubname": clubname,
            "sector2": "",
            "cdOrder": cady_chk,
        }

        response = self._client.post(
            JOIN_TABLE_URL,
            data=payload,
            headers={
                "X-Requested-With": "XMLHttpRequest",
                "Referer": JOIN_LIST_URL,
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        response.raise_for_status()

        listings, total_count, total_pages = parse_join_table(response.text)
        return {
            "items": [item.to_dict() for item in listings],
            "page": page,
            "total_pages": total_pages,
            "total_count": total_count,
            "fetched_count": len(listings),
        }

    def fetch_week(
        self,
        *,
        days: int = 7,
        max_pages_per_day: int = DEFAULT_MAX_PAGES_PER_DAY,
        sort: str = DEFAULT_FETCH_SORT,
        rd_date: str = "",
        ampm: str = "",
        sector: str = "",
        clubname: str = "",
        jitype: str = "",
        cust_nick: str = "",
        cady_chk: str = "",
    ) -> dict[str, Any]:
        if rd_date:
            start = datetime.strptime(rd_date, "%Y-%m-%d")
            day_list = [start]
        else:
            start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
            day_list = [start + timedelta(days=offset) for offset in range(days)]

        items: list[dict[str, Any]] = []
        seen: set[str] = set()
        started = time.perf_counter()
        date_from = day_list[0].strftime("%Y-%m-%d")
        date_to = day_list[-1].strftime("%Y-%m-%d")
        _log.info(
            "7일 수집 시작 (%s ~ %s, 일 전체페이지 최대 %d, 정렬=%s)",
            date_from,
            date_to,
            max_pages_per_day,
            sort,
        )

        for day in day_list:
            day_str = day.strftime("%Y-%m-%d")
            for page in range(1, max_pages_per_day + 1):
                response = self.fetch_joins(
                    page=page,
                    sort=sort,
                    rd_date=day_str,
                    ampm=ampm,
                    sector=sector,
                    clubname=clubname,
                    jitype=jitype,
                    cust_nick=cust_nick,
                    cady_chk=cady_chk,
                )
                page_new = 0
                for item in response["items"]:
                    key = f"{item['id']}:{item['booking_date_sort']}:{item['tee_time']}"
                    if key in seen:
                        continue
                    seen.add(key)
                    items.append(item)
                    page_new += 1
                total_pages = response.get("total_pages", 1)
                _log.info(
                    "%s p%d/%d +%d건 (누적 %d)",
                    day_str,
                    page,
                    total_pages,
                    page_new,
                    len(items),
                )
                if page >= total_pages:
                    break

        elapsed = time.perf_counter() - started
        _log.info("수집 완료 %d건 (%.1fs)", len(items), elapsed)
        items.sort(key=lambda item: (item["booking_date_sort"], item["tee_time"], item["golf_course"]))
        return {
            "items": items,
            "page": 1,
            "total_pages": 1,
            "total_count": len(items),
            "fetched_count": len(items),
            "date_from": day_list[0].strftime("%Y-%m-%d"),
            "date_to": day_list[-1].strftime("%Y-%m-%d"),
        }
