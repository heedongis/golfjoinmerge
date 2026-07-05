# 골프몬 API 역분석 노트

## 결론

앱만 있는 줄 알았지만, **웹앱 `https://golfmon.net` 이 같은 API를 씁니다.**

- API 베이스: `https://golfmon.net/api`
- 프론트: Vue + Vite SPA (`/assets/index-*.js`)
- 인증: `POST /member/login_auth` → `Bearer {accessToken}`

APK 디컴파일 없이도 **웹 JS 번들 분석만으로** 엔드포인트를 많이 찾을 수 있습니다.

## 조인 목록 핵심 API

| 엔드포인트 | 용도 |
|-----------|------|
| `POST /booking/transfer_join_location` | 지역별 조인 목록 |
| `POST /booking/get_transfer_join_list_by_golf` | 골프장별 조인 목록 |
| `POST /search/booking` | 부킹/조인 통합 검색 |
| `POST /booking/search_transfer_join_date` | 날짜별 조인 검색 |

상세 파라미터는 `endpoints.json` 참고.

## 인증 방식 (JS에서 확인)

```text
Authorization: Bearer {accessToken}
appType: M | W
accessToken → sessionStorage / localStorage
```

401 응답 코드 예: `E009`(만료), `E023`(권한 없음)

## 다음 단계: 트래픽 캡처 (추천)

1. **mitmproxy** 또는 Charles 설치
2. 폰/에뮬레이터에 프록시 인증서 설치
3. 골프몬 앱 실행 → **조인 탭** 열기
4. `golfmon.net` / `api.golfmon.net` 요청 캡처
5. `transfer_join_location` 요청의 **실제 JSON body/response** 저장

SSL pinning이 있으면:
- Frida + objection 으로 pinning 우회 (루팅/에뮬 필요)
- 또는 **golfmon.net 웹**을 브라우저에서 열어 같은 API 호출 캡처 (더 쉬움)

## 정적 분석 (이미 수행)

```bash
cd golfmon/research
curl -sL https://golfmon.net/assets/index-DPOrioVV.js -o index.js
python3 extract_endpoints.py
```

## 법적 주의

- 본인 계정으로 **개인 사용 목적** 조회는 상대적으로 안전
- 대량 수집·재판매·타인 계정 사용은 이용약관 위반 가능
- 상용 연동은 `info@golfmon.kr` 제휴 문의 권장

## 뷰어 연동 시 필요한 것

1. 로그인 토큰 발급 (`/member/login_auth`)
2. 조인 목록 API 호출 (`/booking/transfer_join_location` 등)
3. 응답 JSON → 기존 `JoinListing` 모델로 매핑

토큰 없이 공개 조회가 되는지는 **실제 요청 1회**로 확인 필요합니다.
