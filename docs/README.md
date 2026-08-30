# 골프 조인 뷰어 문서

골팡 · 티업엔조이 · 골프몬 조인 목록을 **DB 없이** 실시간으로 불러와 한 화면에 보여 주는 프로젝트입니다.

## 빠른 시작

```bash
cd /Users/ethan/Desktop/study/golf
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8765
```

브라우저: http://127.0.0.1:8765

지도(골프장 위치)는 **네이버 지역 검색 API**를 사용합니다. 프로젝트 루트에 `.env` 파일을 만들고 아래 값을 넣어 주세요. (`.env.example` 참고)

```bash
NAVER_CLIENT_ID=your_client_id
NAVER_CLIENT_SECRET=your_client_secret
```

네이버 Developers에서 **검색 > 지역** API 사용 설정이 필요합니다.

서버를 띄운 터미널에 **3사 fetch 진행 로그**가 출력됩니다. 캐시 히트 시에는 fetch 없이 `cache` 로그만 보입니다.

```text
12:34:01 [golf.fetch.cache] golfpang 캐시 miss → fetch 시작
12:34:01 [golf.fetch.golfpang] 7일 수집 시작 (2026-07-10 ~ 2026-07-16, 일 전체페이지 최대 100, 정렬=green_fee)
12:34:02 [golf.fetch.golfpang] 2026-07-10 p1/14 +98건 (누적 98)
...
12:34:08 [golf.fetch.golfpang] 수집 완료 1200건 (6.2s)
12:34:08 [golf.fetch.cache] golfpang fetch 완료 (1200건, TTL 600s)
```

## 문서 목록

| 문서 | 내용 |
|------|------|
| [architecture.md](./architecture.md) | 전체 구조, 캐시, 병합, API 서버 |
| [data-model.md](./data-model.md) | `JoinListing` 필드, UI 필터, 지역 통일 |
| [golfpang.md](./golfpang.md) | 골팡 API·HTML 파싱 |
| [teeupnjoy.md](./teeupnjoy.md) | 티업엔조이 REST API (`join-public/list`) + ARE 지역 매핑 |
| [golfmon.md](./golfmon.md) | 골프몬 REST API |

## 프로젝트 구조

```
golf/
├── main.py              # FastAPI 서버, /api/joins
├── models.py            # JoinListing 공통 모델
├── regions.py           # 지역명 통일 (티업엔조이 기준)
├── filters.py           # 날짜·시간·지역·구분·골프장 필터
├── merge.py             # 3사 라운드로빈 병합·정렬·페이지
├── cache.py             # 출처별 7일치 메모리 캐시 (10분 TTL, stale-while-revalidate)
├── fetch_log.py         # 터미널 fetch 로그 설정
├── geocode.py           # 골프장 지오코딩 (네이버 지역 검색 + fallback)
├── golfpang/fetcher.py
├── teeupnjoy/fetcher.py
├── golfmon/fetcher.py
├── golfmon/research/    # 골프몬 역분석 노트·JS 번들
├── static/
│   ├── index.html       # 웹 UI
│   └── favicon.svg      # 파비콘
└── .env.example         # 네이버 API 키 예시
```

## 주요 기능 (현재)

- **출처**: 전체 / 골팡 / 티업엔조이 / 골프몬
- **조회 기간**: 오늘부터 7일 (서버 fetch 고정)
- **UI 필터**
  - 날짜(7일 칩), 티타임(전체·새벽·오전·오후·야간)
  - **지역·캐디**: 말풍선 팝오버에서 **복수 체크** 후「선택」으로 적용
  - 골프장명(콤보박스), 모집 구분(칩)
- **지도**: 행 클릭 시 **해당 행 아래**에 골프장 위치 펼침 (Leaflet + `/api/geocode`)
- **캐시**: 첫 로드 후 10분간 재사용. 만료/새로고침 시 이전 데이터를 보여 주며 백그라운드 갱신 (`refresh=true`)
- **동시 fetch 방지**: 캐시 miss 시 출처별 fetch 1회만 실행, 나머지 요청은 대기
- **골프몬 429 대응**: rate limit 재시도 + 실패 시 `source=all` 은 나머지 출처만 표시
- **터미널 로그**: 출처별 fetch 진행·건수·소요 시간 (`fetch_log.py`)
- **정렬**: 컬럼 헤더 클릭, 전체 보기 시 날짜·티타임 기준 라운드로빈 병합

## API 요약

| 엔드포인트 | 설명 |
|-----------|------|
| `GET /api/joins` | 조인 목록 — [architecture.md](./architecture.md#api-apijoins) |
| `GET /api/geocode` | 골프장 좌표 (`golf_course`, `region`) |
| `GET /api/health` | 서버 상태·캐시 TTL |

## 관련 리소스

- 골프몬 역분석 상세: [../golfmon/research/README.md](../golfmon/research/README.md)
- 골프몬 엔드포인트 JSON: [../golfmon/research/endpoints.json](../golfmon/research/endpoints.json)
