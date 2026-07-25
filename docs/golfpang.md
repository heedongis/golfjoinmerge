# 골팡 API 연동

구현 파일: [`golfpang/fetcher.py`](../golfpang/fetcher.py)

사이트: https://www.golfpang.com

## 개요

골팡 조인 목록은 **AJAX + HTML 테이블** 방식입니다. JSON API가 아니라 `join_tblList.do` 응답 HTML을 BeautifulSoup으로 파싱합니다.

로그인 **불필요**.

## 호출 순서

```
1. GET  /web/round/join_list.do          ← 세션 쿠키
2. POST /web/round/join_tblList.do       ← 목록 HTML (100건/페이지)
```

## 1. 세션 확보

```http
GET https://www.golfpang.com/web/round/join_list.do
User-Agent: Mozilla/5.0 ...
```

`_ensure_session()` 에서 1회 호출 후 쿠키 유지.

## 2. 목록 조회

```http
POST https://www.golfpang.com/web/round/join_tblList.do
Content-Type: application/x-www-form-urlencoded
X-Requested-With: XMLHttpRequest
Referer: https://www.golfpang.com/web/round/join_list.do
```

### 요청 body

| 필드 | 설명 | 예시 |
|------|------|------|
| `pageNum` | 페이지 | `1` |
| `bkOrder` | 정렬 키 | `rd_date_desc` |
| `rd_date` | 부킹일 | `2026-07-06` (빈값=전체) |
| `ampm` | 시간대 | `am` / `pm` / `nt` |
| `sector` | 지역 코드 | `5` 한강이남, `1` 강북/경춘, `4` 충청, `8` 원주/영동, `16` 영호남/제주 |
| `jitype1` | 모집 구분 | `0`~`3` |
| `cust_nick` | 닉네임 | |
| `clubname` | 골프장명 | |
| `cdOrder` | 캐디 | `0` 일반, `1` 운전, `2` 노캐디, `3` 인턴 |

### 정렬 키 (`SORT_KEYS`)

| sort | bkOrder |
|------|---------|
| region | sector_desc |
| date | rd_date_desc |
| tee_time | rd_time_desc |
| golf_course | clubname_desc |
| holes | holenum_desc |
| green_fee | rd_fee_desc |

## HTML 파싱

선택자: `tbody tr[id^='tr_']`

| td 인덱스 | 필드 |
|-----------|------|
| 0 | 지역 → `normalize_region("golfpang", …)` |
| 1 | 부킹일 |
| 2 | 티타임 |
| 3 | 포함 (`img[alt]`) |
| 4 | 골프장 |
| 5 | 홀 |
| 7 | 그린피 |
| 8 | 닉네임 |
| 9 | 캐디 |
| 10 | 구분·모집 |
| 11 | 조회 |

원문 URL:

```
https://www.golfpang.com/web/round/join_list.do?rd_date={booking_date_sort}
```

골팡 개별 조인 글은 공개 GET 상세 URL이 없고, 목록 안에서 `join_addcon.do` POST/AJAX로 펼쳐집니다.

## 7일치 수집 (`fetch_week`)

```python
golfpang_client.fetch_week(days=7)
```

- 오늘 0시 기준 `days` 일만큼 `rd_date=YYYY-MM-DD` 로 반복
- 일별 **전체 페이지** fetch (`total_pages`까지, 안전 상한 100)
- **그린피 저가 우선** (`bkOrder=rd_fee_desc`)
- `id:date:tee_time` 키로 중복 제거

뷰어 기본: **7일 전체 ≈ 수천~1만 건** (시기에 따라 다름)

## 터미널 로그

`fetch_log.get_logger("golfpang")` — 서버 실행 터미널에 출력:

```text
[golf.fetch.golfpang] 7일 수집 시작 (2026-07-10 ~ 2026-07-16, 일 전체페이지 최대 100, 정렬=green_fee)
[golf.fetch.golfpang] 2026-07-10 p1/14 +98건 (누적 98)
[golf.fetch.golfpang] 수집 완료 7600건 (13.0s)
```

## Python 사용 예

```python
from golfpang.fetcher import GolfpangClient

client = GolfpangClient()
client._ensure_session()

# 단일 페이지
result = client.fetch_joins(page=1, sort="date", rd_date="2026-07-06")

# 7일치 전체
week = client.fetch_week(days=7)
print(len(week["items"]), week["date_from"], week["date_to"])

client.close()
```

## 주의사항

- HTML 구조 변경 시 `parse_join_table()` 수정 필요
- `sector` 필터는 골팡 API 전용; 통합 UI의 `region` 필터는 fetch 후 `regions.py` 변환값으로 적용
- 전체 페이지 수집 시 요청이 많아질 수 있음 → 10분 캐시로 반복 호출 완화
- 필요 시 `max_pages_per_day` 로 상한 지정 가능
