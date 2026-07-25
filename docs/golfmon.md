# 골프몬 API 연동

구현 파일: [`golfmon/fetcher.py`](../golfmon/fetcher.py)

역분석 노트: [`golfmon/research/README.md`](../golfmon/research/README.md)

사이트: https://golfmon.net

## 개요

골프몬은 **REST JSON API** (`https://golfmon.net/api`) 를 사용합니다.

- 조인 목록: `POST /booking/transfer_join_location`
- **로그인 토큰 없이** 공개 조회 가능 (브라우저와 동일 헤더 필요)
- `location_fk=0` (전체) 은 **빈 목록** → 9개 지역 FK를 각각 조회 후 병합

## 호출 순서 (`fetch_week`)

```
1. GET  https://golfmon.net/booking/join     ← 쿠키·Referer
2. for each date in [오늘 .. +6일]:
     for each location_fk in 1..9:
       POST /api/booking/transfer_join_location  (page 1..N, last까지)
3. 중복 슬롯 제거 (_dedupe_same_tee_slots)
4. JoinListing 변환 + regions.normalize_region()
```

7일 × 9지역 × (일·지역별 전체 페이지) 요청 → 첫 로드 **수십 초** 걸릴 수 있음 (10분 캐시).

## 필수 HTTP 헤더

```http
User-Agent: Mozilla/5.0 ...
Accept: application/json, text/plain, */*
Content-Type: application/json
Origin: https://golfmon.net
Referer: https://golfmon.net/booking/join
appType: W
Sec-Fetch-Dest: empty
Sec-Fetch-Mode: cors
Sec-Fetch-Site: same-origin
```

401/403 시 세션 리셋 + 재시도 (최대 4회, 백오프).

선택: `Authorization: Bearer {token}` — `GOLFMON_TOKEN` 환경변수 (현재 공개 조회에 불필요).

## API: transfer_join_location

```http
POST https://golfmon.net/api/booking/transfer_join_location
Content-Type: application/json
```

### 요청 body (실제 사용값)

```json
{
  "transferJoinTypeID": 2,
  "dates": "2026-07-06",
  "location_fk": 1,
  "latitude": 37.5665,
  "longitude": 126.9780,
  "teeOff": "",
  "greenFee": 1,
  "sort": "priceAsc",
  "page": 1,
  "teeOffBuckets": [],
  "joinPeopleFilters": [],
  "caddyTypes": [],
  "priceRangeTypes": [],
  "specialOptions": []
}
```

| 필드 | 설명 |
|------|------|
| `transferJoinTypeID` | `2` = 조인 |
| `dates` | **`"YYYY-MM-DD"` 문자열** (배열 아님) |
| `location_fk` | 지역 FK (1~9, 0=빈 결과) |
| `greenFee` | `1` = 가격 낮은순 |
| `sort` | `priceAsc` = 가격 낮은순 |
| `page` | 페이지 (1부터) |

### 지역 FK (`REGION_FKS`)

| FK | 원본명 | 통일 지역 |
|----|--------|-----------|
| 1 | 경기북부 | 경기북부 |
| 2 | 경기남부 | 경기남부 |
| 3 | 충청 | 충청권 |
| 4 | 강원 | 강원권 |
| 5 | 전라 | 전라권 |
| 6 | 경상 | 경상권 |
| 7 | 제주 | 제주권 |
| 8 | 경기동부 | 강원권 |
| 9 | 인천경인 | 경기남부 |

### 응답

```json
{
  "status": 200,
  "data": {
    "content": [ { "id": 123, "ccName": "OOCC", "date": "...", "option": "선입금,식사포함", ... } ],
    "pagination": { "page": 1, "last": false }
  }
}
```

`pagination.last == true` 이면 다음 페이지 없음.

## JSON → JoinListing 매핑

| JSON | JoinListing | 비고 |
|------|-------------|------|
| `id` / `transferJoinID` | `id` | |
| `_region_name` (fetcher 부여) | `region` | `normalize_region("golfmon", …)` |
| `originalDate` / `dates` / `date` | 날짜·티타임 | `_parse_item_datetime` |
| `ccName` | `golf_course` | |
| `option`, `cart`, `isInclude` | `includes` | 식사·카트 (선입금 제외) |
| `option`, `isPP` | `payment_terms` | 선입금 |
| `greenFee` / `won` | `green_fee` | |
| `caddy` | `caddy` | 0~3 라벨 |
| `target` | `join_type` | |
| `managerName` | `nickname` | |

원문 URL:

```
https://golfmon.net/booking/view?id={id}&location={location_fk}&type=2
```

### option 필드 분리

```
"선입금,식사포함"  →  includes: "식사포함"  /  payment_terms: "선입금"
```

## 중복 제거

동일 `booking_date_sort + tee_time + golf_course + green_fee` 는 1건만 유지  
(~5,700건 → ~3,300건).

## 터미널 로그

`fetch_log.get_logger("golfmon")` — 날짜·지역·페이지별 진행이 출력됩니다.

```text
[golf.fetch.golfmon] 7일 수집 시작 (2026-07-10 ~ 2026-07-16, 9지역×일 전체페이지, 가격낮은순)
[golf.fetch.golfmon] 2026-07-10 경기남부 p1 +52건 (누적 52)
[golf.fetch.golfmon] 동일 티슬롯 중복 제거 5700 → 3300건
[golf.fetch.golfmon] 수집 완료 3300건 (18.5s)
```

## Python 사용 예

```python
from golfmon.fetcher import GolfmonClient

client = GolfmonClient()
data = client.fetch_week(days=7)
print(len(data["items"]), data.get("warnings"))
client.close()
```

## WAF / 속도

- 요청 간 `0.12s` 지연
- 403 시 세션 초기화 + 지수 백오프 재시도
- `WeekCache` 10분 TTL로 UI 필터 반복 시 재호출 방지

## 추가 엔드포인트

[`golfmon/research/endpoints.json`](../golfmon/research/endpoints.json) 참고:

- `/booking/get_transfer_join_list_by_golf` — 골프장별
- `/booking/search_transfer_join_date` — 날짜 검색
- `/search/booking` — 통합 검색

현재 뷰어는 `transfer_join_location` 만 사용합니다.

## 법적·운영 주의

- 개인·학습 목적 소량 조회 위주
- 상용·대량 크롤링은 이용약관 위반 가능
- 상세: [research/README.md](../golfmon/research/README.md)
