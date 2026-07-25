# 티업엔조이 API 연동

구현 파일: [`teeupnjoy/fetcher.py`](../teeupnjoy/fetcher.py)

사이트: https://app.teeupnjoy.com  
(구 `www.teeupnjoy.com` 은 앱으로 리다이렉트)

## 개요

2026년 개편 이후 조인 목록은 **Next.js 웹앱 + REST API** 입니다.

| | URL |
|--|-----|
| 앱 | `https://app.teeupnjoy.com` |
| API | `https://api.teeupnjoy.com` |

로그인 **불필요** (공개 조인 목록).

구형 `/hp/join/*.do` 엔드포인트는 HTML SPA만 반환하므로 **사용하지 않습니다.**

## 호출 순서 (`fetch_week`)

```
1. GET  https://app.teeupnjoy.com/join
        ← 세션/쿠키
2. GET  https://api.teeupnjoy.com/common/codes/ARE
        ← categoryNm → 통일 지역 (subName)
3. GET  https://api.teeupnjoy.com/join-public/list
        ?date=YYYYMMDD&pageIndex=0&pageSize=100&statusFilter=recruiting
        ← 오늘부터 7일, 일별 **모집중** 조인만
   └─ hasMore 이면 pageIndex=1..N 반복 (일당 최대 20페이지)
```

공통 헤더:

```http
Accept: application/json
accept-version: 1.0.0
Origin: https://app.teeupnjoy.com
Referer: https://app.teeupnjoy.com/join
```

## 1. 세션

```http
GET https://app.teeupnjoy.com/join
User-Agent: Mozilla/5.0 ...
```

## 2. 지역 매핑 (`categoryNm` → 통일 지역)

조인 응답의 `categoryNm`(예: `파주권(북서)`)은 ARE 코드의 `codeName` 과 같고,  
`subName` 이 통일 지역(예: `경기북부`)입니다.

```http
GET https://api.teeupnjoy.com/common/codes/ARE
```

응답 예:

```json
{
  "success": true,
  "codes": [
    {
      "code": "ARE12",
      "codeName": "파주권(북서)",
      "subName": "경기북부",
      "useYn": "Y"
    }
  ]
}
```

### `codeName` → `subName` (통일 7지역)

| 통일 지역 | categoryNm (codeName) |
|-----------|------------------------|
| 경기북부 | 가평권(동부), 파주권(북서), 포천권(북부) |
| 경기남부 | 용인권(남부), 여주권(동부), 인천권(서부) |
| 강원권 | 춘천권(북서), 원주권(중부), 강릉권(동부) |
| 충청권 | 태안권(서부), 대전권(중부), 충주권(동부) |
| 경상권 | 대구권(북서), 경주권(동부), 부산권(남부) |
| 전라권 | 전주권(북서), 광주권(서남), 순천권(동부) |
| 제주권 | 서귀포시, 제주시 |

## 3. 조인 목록 JSON

```http
GET https://api.teeupnjoy.com/join-public/list
```

`app.teeupnjoy.com/api/proxy/...` 프록시도 동일 API를 중계합니다. fetcher는 API 도메인을 직접 호출합니다.

### 쿼리 파라미터

| 필드 | 설명 | 예시 |
|------|------|------|
| `pageIndex` | 0부터 | `0` |
| `pageSize` | 페이지 크기 | `100` |
| `date` | 부킹일 (`YYYYMMDD`) | `20260726` |
| `statusFilter` | 모집 상태 | **`recruiting`** (모집중만, 모집마감 제외) |
| `searchKeyword` | (선택) 검색어 | |

뷰어는 `date` + `statusFilter=recruiting` 으로 **하루씩·모집중만** 조회합니다.  
`sttusCd=20`(모집중)만 오고, `30`(모집마감)은 API에서 제외됩니다.

### 응답

```json
{
  "success": true,
  "items": [
    {
      "joinSeq": 265430,
      "bSeq": 790535,
      "clubId": 239,
      "clubName": "베스트밸리(P9)",
      "categoryNm": "파주권(북서)",
      "bookingDay": "20260725",
      "bookingTime": "1554",
      "bookingCourse": "9홀X2회",
      "holeName": "18홀",
      "greenfee": 120000,
      "cartFee": "0",
      "rcritCd": "10",
      "hostMemName": "T**임",
      "remainingSlots": 0,
      "sttusCdNm": "모집마감"
    }
  ],
  "totalCount": 280,
  "hasMore": false,
  "pageIndex": 0,
  "pageSize": 100,
  "statusCounts": {
    "all": 280,
    "recruiting": 90,
    "completed": 190
  }
}
```

## JSON → JoinListing 매핑

| JSON | JoinListing | 비고 |
|------|-------------|------|
| `joinSeq` | `id` | |
| `categoryNm` → ARE `subName` | `region` | `normalize_region("teeupnjoy", …)` |
| `bookingDay` | `booking_date` / `_sort` | `YYYYMMDD` → 표시·정렬 |
| `bookingTime` | `tee_time` | `1554` → `15:54` |
| `clubName` | `golf_course` | |
| `bookingCourse` | `course` | |
| `holeName` | `holes` | 없으면 `bookingCourse`에서 추정 |
| `greenfee` / `totalFee` | `green_fee` | |
| `cartFee == 0` | `includes` | `카트포함` |
| `rcritCd` | `join_type` | 아래 표 |
| `hostMemName` | `nickname` | |
| `remainingSlots` | `recruits` | 없으면 `reserveInwon - okUserCount` |

### `rcritCd` → 모집 구분

| 코드 | 라벨 |
|------|------|
| `10` | 남녀무관 |
| `20` / `30` / `50` | 부부커플 |
| `60` | 남성요청 |
| `70` | 여성요청 |

### 원문 URL

```
https://app.teeupnjoy.com/join/apply?joinSeq={joinSeq}&bSeq={bSeq}
```

## 터미널 로그

`fetch_log.get_logger("teeupnjoy")` — 서버 실행 터미널에 출력:

```text
[golf.fetch.teeupnjoy] 7일 수집 시작 (2026-07-25 ~ 2026-07-31)
[golf.fetch.teeupnjoy] 지역 코드 40개 로드
[golf.fetch.teeupnjoy] 20260725 p0 +300건 (일누적 300, total=300)
[golf.fetch.teeupnjoy] 20260726 p0 +280건 (일누적 280, total=280)
[golf.fetch.teeupnjoy] 수집 완료 1118건 (5.2s)
```

## Python 사용 예

```python
from teeupnjoy.fetcher import TeeupnjoyClient

client = TeeupnjoyClient()
data = client.fetch_week(days=7)
print(len(data["items"]), data["date_from"], data["date_to"])
for item in data["items"][:3]:
    print(item["region"], item["golf_course"], item["tee_time"], item["green_fee"])
client.close()
```

## 주의사항

- 구형 `/hp/join/hpJoinTeeTimeSearchClub.do`, `webMainList.do`, `reslist.do` 는 HTML만 반환 → **사용 금지**
- **모집마감(`sttusCd=30`)은 `statusFilter=recruiting` 으로 수집 단계에서 제외**
- ARE 코드 로드 실패 시 `categoryNm` 원문이 `region` 에 남을 수 있음
- `source=all` 에서 티업엔조이만 실패하면 `teeupnjoy_error` 와 함께 골팡·골프몬만 반환
