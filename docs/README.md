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

## 문서 목록

| 문서 | 내용 |
|------|------|
| [architecture.md](./architecture.md) | 전체 구조, 캐시, 병합, API 서버 |
| [data-model.md](./data-model.md) | `JoinListing` 필드, UI 필터, 지역 통일 |
| [golfpang.md](./golfpang.md) | 골팡 API·HTML 파싱 |
| [teeupnjoy.md](./teeupnjoy.md) | 티업엔조이 JSON API + 지역 매핑 |
| [golfmon.md](./golfmon.md) | 골프몬 REST API |

## 프로젝트 구조

```
golf/
├── main.py              # FastAPI 서버, /api/joins
├── models.py            # JoinListing 공통 모델
├── regions.py           # 지역명 통일 (티업엔조이 기준)
├── filters.py           # 날짜·시간·지역·구분·골프장 필터
├── merge.py             # 3사 라운드로빈 병합·정렬·페이지
├── cache.py             # 출처별 7일치 메모리 캐시 (5분 TTL)
├── golfpang/fetcher.py
├── teeupnjoy/fetcher.py
├── golfmon/fetcher.py
├── golfmon/research/    # 골프몬 역분석 노트·JS 번들
└── static/index.html    # 웹 UI
```

## 주요 기능 (현재)

- **출처**: 전체 / 골팡 / 티업엔조이 / 골프몬
- **조회 기간**: 오늘부터 7일 (서버 fetch 고정)
- **UI 필터**: 날짜(7일 칩), 티타임(전체·새벽·오전·오후·야간), 지역(7개 통일), 캐디(골팡), 골프장명, 모집 구분(칩)
- **캐시**: 첫 로드 후 5분간 재사용 (`refresh=true`로 갱신)
- **정렬**: 컬럼 헤더 클릭, 전체 보기 시 날짜·티타임 기준 라운드로빈 병합

## API 요약

`GET /api/joins` — [architecture.md](./architecture.md#api-joins) 참고

`GET /api/health` — 서버 상태·캐시 TTL

## 관련 리소스

- 골프몬 역분석 상세: [../golfmon/research/README.md](../golfmon/research/README.md)
- 골프몬 엔드포인트 JSON: [../golfmon/research/endpoints.json](../golfmon/research/endpoints.json)
