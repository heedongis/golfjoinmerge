# 티업엔조이 API 연동

구현 파일: [`teeupnjoy/fetcher.py`](../teeupnjoy/fetcher.py)

사이트: https://www.teeupnjoy.com

## 개요

조인 목록은 **JSON API** 1개 + **지역 매핑용 HTML** 1개를 사용합니다.

로그인 **불필요** (공개 조인 검색).

## 호출 순서 (`fetch_week`)

```
1. GET  /hp/join/reslist.do                         ← 세션
2. POST /hp/join/webMainList.do                     ← clubId → 지역 HTML
3. POST /hp/join/hpJoinTeeTimeSearchClub.do         ← 조인 JSON (7일)
   └─ (페이지 있으면) 일별 pageIndex=2..N 반복
```

## 1. 세션

```http
GET https://www.teeupnjoy.com/hp/join/reslist.do
User-Agent: Mozilla/5.0 ...
```

## 2. 지역 매핑 (clubId → region)

조인 JSON에는 지역 필드가 **없습니다**.  
[webMain.do](https://www.teeupnjoy.com/hp/webMain.do) 와 동일한 HTML을 가져와 파싱합니다.

```http
POST https://www.teeupnjoy.com/hp/join/webMainList.do
Referer: https://www.teeupnjoy.com/hp/webMain.do
X-Requested-With: XMLHttpRequest
Content-Type: application/x-www-form-urlencoded; charset=UTF-8

(body 비어 있거나 dateFirst 등 — 빈 body로도 동작)
```

HTML 구조:

- `.perArea` — 지역 섹션 (예: `경기북부 21개`)
- `[data-club-id="294"]` — 골프장 ID

### webMain 지역 코드 (참고)

| depthCategory | 표시명 |
|---------------|--------|
| ARE10 | 경기북부 |
| ARE20 | 경기남부 |
| ARE30 | 강원권 |
| ARE40 | 충청권 |
| ARE50 | 경상권 |
| ARE60 | 전라권 |
| ARE70 | 제주권 |

## 3. 조인 목록 JSON

```http
POST https://www.teeupnjoy.com/hp/join/hpJoinTeeTimeSearchClub.do
Referer: https://www.teeupnjoy.com/hp/join/reslist.do
X-Requested-With: XMLHttpRequest
Content-Type: application/x-www-form-urlencoded; charset=UTF-8
```

### 요청 body

| 필드 | 설명 | 예시 |
|------|------|------|
| `trgetTcYn` | 고정 | `Y` |
| `bookingDay` | 시작일 | `20260705` (`YYYYMMDD`) |
| `bookingEndDay` | 종료일 | `20260711` |
| `clubId` | 골프장 | `all` (전체) |
| `joinType` | 유형 | `join` (조인만) |
| `pageIndex` | 페이지 (선택) | `2` |

### 응답

```json
{
  "success": true,
  "resultList": {
    "20260706": [ { "joinSeq": 258734, "clubId": 332, "prName": "서원힐스", ... } ],
    "20260707": [ ... ]
  },
  "resultListPagination": {
    "20260706": { "totalPageCount": 3 }
  }
}
```

`resultList` 가 dict이면 **날짜별 배열**, list이면 flat 배열.

## JSON → JoinListing 매핑

| JSON 필드 | JoinListing |
|-----------|-------------|
| `joinSeq` | `id` |
| `clubId` + club_regions | `region` |
| `bookingDay` | `booking_date`, `booking_date_sort` |
| `bookingTime` (`0534`) | `tee_time` (`05:34`) |
| `prName` | `golf_course` |
| `bookingCourse` | `course` (웨스트, 비전 등) |
| `bookDiscount` | `green_fee` |
| `rcritCd` / `rcritCdNm` | `join_type` |
| `joinInfo` | `recruits`, `nickname` (파이프 구분) |

원문 URL:

```
https://www.teeupnjoy.com/hp/join/reslist.do?clubId={clubId}&bookingDay={bookingDay}
```

### joinInfo 파이프 형식 (요약)

```
모집인원|그린피|슬롯M,F,X,...|닉네임들|...
```

## 페이지네이션

1. `bookingDay`~`bookingEndDay` 범위로 1차 요청
2. `resultListPagination` 에서 일별 `totalPageCount` 확인
3. 2페이지 이상이면 **해당 일자만** `bookingDay=bookingEndDay=그날`, `pageIndex=2..N` 추가 요청

## Python 사용 예

```python
from teeupnjoy.fetcher import TeeupnjoyClient

client = TeeupnjoyClient()
data = client.fetch_week(days=7)
print(len(data["items"]))
for item in data["items"][:3]:
    print(item["region"], item["golf_course"], item["tee_time"])
client.close()
```

## 주의사항

- `clubId=all` + `joinType=join` 조합 필수 (조인만)
- webMainList 파싱 실패 시 `region` 빈값 — 골프장 ~127개 매핑 유지 필요
- `includes` 는 API에 식사 정보 없음 → 빈 문자열
