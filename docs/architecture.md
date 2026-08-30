# 아키텍처

## 데이터 흐름

```
┌─────────────┐  ┌─────────────┐  ┌─────────────┐
│  Golfpang   │  │ Teeupnjoy   │  │  Golfmon    │
│  fetcher    │  │  fetcher    │  │  fetcher    │
└──────┬──────┘  └──────┬──────┘  └──────┬──────┘
       │                │                │
       └────────────────┼────────────────┘
                        ▼
              JoinListing (dict)
                        │
         ┌──────────────┼──────────────┐
         ▼              ▼              ▼
    WeekCache      filters.py     regions.py
    (10분 TTL)     (클라이언트      (지역 통일)
                    필터)
                        │
                        ▼
                   merge.py
              (병합·정렬·페이지)
                        │
                        ▼
              static/index.html
```

## 서버 (`main.py`)

FastAPI 앱 하나가 정적 UI와 JSON API를 제공합니다.

### 캐시 (`cache.py`)

| 키 | 내용 |
|----|------|
| `golfpang` | 7일치, **일별 전체 페이지**, 그린피 저가순 |
| `teeupnjoy` | 7일치 전체 조인 (모집중만) |
| `golfmon` | 7일 × 9지역 × **전체 페이지**, 가격 낮은순 |

- TTL: **600초 (10분)**
- `refresh=true` 또는 TTL 만료 시: **이전 캐시를 바로 반환**하고 백그라운드에서 갱신 (stale-while-revalidate)
- 캐시가 전혀 없을 때만 동기 fetch로 대기
- **동시 fetch 중복 방지**: 캐시 miss 시 같은 출처에 대해 fetch 1회만 실행, 다른 요청은 완료까지 대기
- 응답 `refreshing=true` 이면 UI가 주기적으로 재조회로 갱신 완료를 반영
- 골프몬 첫 로드는 요청 수가 많아 **수십 초~수 분** 걸릴 수 있음 (10분 캐시 + 백그라운드 갱신)
- 티업엔조이/골프몬 실패 시 `source=all` 은 나머지 출처만 반환 (`teeupnjoy_error` / `golfmon_error`)

### 골프몬 rate limit (429)

- `golfmon/fetcher.py` 에서 429 응답 시 **지수 backoff 재시도**
- 재시도 실패 시 `allow_empty=true` 경로에서는 빈 목록 + `golfmon_error` 로 처리 (500 방지)

### 티업엔조이 개편 (2026)

구형 `/hp/join/*.do` 는 Next.js HTML만 반환합니다.  
현재는 `https://api.teeupnjoy.com/join-public/list` 를 사용합니다. 상세는 [teeupnjoy.md](./teeupnjoy.md).

### 터미널 로그 (`fetch_log.py`)

`uvicorn`을 실행한 터미널(stderr)에 수집 진행이 출력됩니다.

| 로거 | 출력 예 |
|------|---------|
| `golf.fetch.cache` | 캐시 hit/miss, fetch 완료 건수 |
| `golf.fetch.golfpang` | 날짜·페이지별 +N건, 수집 완료 |
| `golf.fetch.teeupnjoy` | 지역 코드 로드·일별 페이지, 수집 완료 |
| `golf.fetch.golfmon` | 날짜·지역·페이지별 +N건, 중복 제거, 수집 완료 |

캐시 히트 시 fetcher 로그는 생략되고 `캐시 히트`만 표시됩니다. `refresh=true` 또는 TTL 만료 후에는 다시 fetch 로그가 나옵니다.

### 골팡 라이브 fetch

캐시 대신 골팡에 **직접** 요청하는 경우:

- (레거시) `ampm`, `cust_nick` 파라미터가 있을 때

그 외 필터(날짜·시간·지역·캐디·골프장·구분)는 캐시된 7일 데이터에 **서버 측 필터**로 적용합니다.

### 지오코딩 (`geocode.py`)

골프장 API 응답에는 좌표가 없어, UI 지도용으로 별도 조회합니다.

1. **네이버 지역 검색 API** (`NAVER_CLIENT_ID` / `NAVER_CLIENT_SECRET` — `.env`)
2. OpenStreetMap Nominatim (fallback)
3. 통일 지역 중심 좌표 (최종 fallback)

`GET /api/geocode?golf_course=...&region=...` → `{ latitude, longitude, precision, provider }`  
결과는 메모리 캐시에 저장됩니다.

## API `/api/joins`

### 쿼리 파라미터

| 파라미터 | 설명 |
|----------|------|
| `site` / `source` | `all`, `golfpang`, `teeupnjoy`, `golfmon` |
| `page` | 페이지 (100건/페이지) |
| `sort` | `date`, `tee_time`, `region`, `golf_course`, `green_fee`, `join_type`, `source` 등 |
| `refresh` | `true`면 캐시 갱신 |
| `rd_date` | `YYYY-MM-DD` — 해당 하루만 |
| `time_from`, `time_to` | `HH:MM` — 티타임 범위 |
| `region` | 통일 지역명, **쉼표 구분 복수** (예: `경기북부,경기남부`) |
| `jitype` | `0` 남녀무관, `1` 부부, `2` 남성, `3` 여성 |
| `clubname` | 골프장명 부분 일치 |
| `cady_chk` | 캐디 코드 **쉼표 구분 복수** (`0` 일반, `1` 운전, `2` 노캐디, `3` 인턴) |

### `GET /api/geocode`

| 파라미터 | 설명 |
|----------|------|
| `golf_course` | 골프장명 (필수) |
| `region` | 통일 지역명 (선택, 검색 정확도 보조) |

응답: `latitude`, `longitude`, `precision` (`exact` / `region`), `provider` (`naver` / `nominatim` / `fallback`)

### 응답 필드 (주요)

```json
{
  "items": [ /* JoinListing[] */ ],
  "page": 1,
  "total_pages": 42,
  "total_count": 4200,
  "fetched_count": 100,
  "date_from": "2026-07-05",
  "date_to": "2026-07-11",
  "from_cache": true,
  "requested_source": "all",
  "sources": { "golfpang": 1200, "teeupnjoy": 180, "golfmon": 3300 }
}
```

## 병합 (`merge.py`)

`source=all` 이고 `sort`가 `date` 또는 `tee_time`일 때:

1. `booking_date_sort` 로 날짜별 그룹
2. 같은 날짜 안에서 **골팡 → 티업엔조이 → 골프몬** 순으로 라운드로빈 interleave
3. 각 출처 내부는 `tee_time` 오름차순

그 외 정렬 키는 전체 목록을 합친 뒤 `sort_items()` 한 번 적용합니다.

## UI (`static/index.html`)

- **날짜**: 오늘~+6일 칩 (전체 7일 / 하루 선택)
- **티타임**: 칩 — 전체, 새벽(05:00~06:59), 오전, 오후, 야간
- **지역·캐디**: 버튼 클릭 → 말풍선 팝오버 → 체크박스 복수 선택 →「선택」적용 (미선택 = 전체)
- **골프장**: API `golf_courses` 로 채운 콤보박스
- **모집 구분**: 하단 칩 (전체 / 남녀무관 / 남성 / 여성 / 부부)
- **지도**: 테이블 행 클릭 시 해당 행 **바로 아래**에 Leaflet 지도 펼침, 네이버 지도 링크 제공
- **출처·지역**: 출처는 텍스트, 지역은 색 배지
- **파비콘**: `static/favicon.svg` (골프공)

표시 컬럼: 출처, 지역, 부킹일, 티타임, 포함, 골프장, 홀, 그린피, 캐디, 구분, 링크

## 환경 변수

| 변수 | 용도 |
|------|------|
| `NAVER_CLIENT_ID` | 네이버 지역 검색 API (지도 좌표) |
| `NAVER_CLIENT_SECRET` | 네이버 API 시크릿 |

`.env.example` 참고. 미설정 시 Nominatim → 지역 중심 fallback 순으로 동작합니다.

## 의존성

```
fastapi
uvicorn
httpx
beautifulsoup4
```
