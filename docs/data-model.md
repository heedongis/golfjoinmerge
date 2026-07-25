# 데이터 모델 · 필터 · 지역

## JoinListing

모든 출처가 `models.JoinListing` 으로 정규화됩니다.

| 필드 | 설명 |
|------|------|
| `id` | 출처별 고유 ID |
| `source` | `golfpang` / `teeupnjoy` / `golfmon` |
| `region` | **통일 지역명** (아래 표) |
| `booking_date` | 표시용 (`07월06일 (월)`) |
| `booking_date_sort` | 정렬용 (`YYYY-MM-DD`) |
| `tee_time` | `HH:MM` |
| `includes` | 식사·간식·카트 등 포함 옵션 |
| `golf_course` | 골프장명 |
| `course` | 코스명 (티업엔조이 `bookingCourse` → 웨스트 등) |
| `holes` | 홀 수 |
| `green_fee` | 그린피 (원, 정수) |
| `payment_terms` | 결제 조건 (골프몬 `선입금` 등) |
| `nickname` | 모집자 닉네임 |
| `caddy` | 캐디 구분 |
| `join_type` | 남녀무관 / 남성요청 / 여성요청 / 부부커플 |
| `recruits` | 모집 인원 표시 |
| `views` | 조회수 |
| `source_url` | 원문 링크 |

### 필드 의미 (출처별)

| 개념 | 골팡 | 티업엔조이 | 골프몬 |
|------|------|-----------|--------|
| 포함 | `<img alt>` 아이콘 | `cartFee==0` → 카트포함 | `식사포함`, `카트포함` (`option`에서 분리) |
| 코스 | — | `bookingCourse` | — |
| 결제 | — | — | `선입금` (`option`, `isPP`) |
| 지역 | HTML 1열 | `categoryNm` → ARE `subName` | 조회 지역 FK |

## 통일 지역 (티업엔조이 기준)

`regions.py` 에서 변환합니다.

**기준 7지역:** 경기북부, 경기남부, 강원권, 충청권, 경상권, 전라권, 제주권

### 골팡 → 통일

| 골팡 | 통일 |
|------|------|
| 한강이남 | 경기남부 |
| 강북/경춘 | 경기북부 |
| 충청 | 충청권 |
| 원주/영동 | 강원권 |
| 영남 | 경상권 |
| 호남 | 전라권 |
| 제주 | 제주권 |

### 골프몬 → 통일

| 골프몬 (조회 FK) | 통일 |
|-----------------|------|
| 경기북부 | 경기북부 |
| 경기남부 | 경기남부 |
| 경기동부 | 강원권 |
| 인천경인 | 경기남부 |
| 충청 | 충청권 |
| 강원 | 강원권 |
| 전라 | 전라권 |
| 경상 | 경상권 |
| 제주 | 제주권 |

### 티업엔조이

`GET /common/codes/ARE` 의 `codeName`(=`categoryNm`) → `subName`(통일 지역) 매핑.  
이미 통일 이름(경기북부, 강원권 등)과 동일합니다. 상세는 [teeupnjoy.md](./teeupnjoy.md).

## 서버 필터 (`filters.py`)

캐시/ fetch 후 `filter_listing_items()` 적용:

| 필터 | 파라미터 | 동작 |
|------|----------|------|
| 지역 | `region` | `item.region` 완전 일치 |
| 날짜 | `rd_date` | `booking_date_sort` 일치 |
| 티타임 | `time_from`, `time_to` | `tee_time` 분 단위 범위 |
| 골프장 | `clubname` | `golf_course` 콤보 선택(완전 일치에 가까운 부분 일치) · 옵션은 `golf_courses` |
| 구분 | `jitype` | 코드 → 라벨 집합 매칭 |

### UI 티타임 프리셋

| 칩 | time_from | time_to |
|----|-----------|---------|
| 새벽 | 05:00 | 06:59 |
| 오전 | 07:00 | 11:59 |
| 오후 | 12:00 | 16:59 |
| 야간 | 17:00 | 23:59 |

## 모집 구분 코드 (`jitype`)

| UI 값 | 의미 |
|-------|------|
| `0` | 남녀무관 |
| `1` | 부부커플 |
| `2` | 남성요청 |
| `3` | 여성요청 |
