# VERIFY — search-point-snap

## 1차 verify-spec (2026-12-10, Opus 검증자, 기준 origin/main 86f8bc90)

판정: verify-spec: FAIL (blocker 0, major 7, minor 4, 틀린 가정 2)

### 지적과 처리

| # | 등급 | 지적 | 처리 |
|---|---|---|---|
| 1 | major | 알림 소요시간 추정(RouteSearchTravelTimeEstimator.java:46-50)도 같은 runOtpSearch 를 타고 api, worker 양쪽에서 불림. 범위 3절이 틀렸고 플래그를 api 에만 넣으면 결과가 갈림 | 반영: 3절 범위 수정, 4.7 플래그를 x-prod-app-environment 공통 앵커로, 합격 기준 13 |
| 2 | major | 기존 IT 15개는 postgres:17(PostGIS 없음). V81 을 목록에 넣으면 전부 깨짐 | 반영: 4.1 "기존 IT 목록에 넣지 않음", 5절 수정 목록에서 삭제, 가정 19 |
| 3 | major | 이름 변환 불필요("서울", "서울역" 같은 key). 이름이 "서울역"이면 지금도 VSA 에 붙음 → C 효과가 보장 안 됨 | 반영: 운영 API 실측으로 원인 확정(이름 있으면 0m 54분, 없으면 546m 65분). 4.5 를 "이름이 역 모양이 아닐 때 효과"로, S0 변환 항목 삭제, measure_ods.py 는 이름 없이, 합격 기준 9 픽스처는 이름 null |
| 4 | major | 서비스가 C 성공을 알려면 infrastructure 의존이 필요, resolver 는 비동기 적재라 첫 호출 empty | 반영: 서비스는 이름만 바꾸고 B 생략, 스냅 성공 판정은 기존 어댑터(실패 시 지금 동작). "C 실패 → B" 삭제 |
| 5 | major | B 로 옮겨도 이름이 역 모양이면 stopLocation 출발 → mismatch 오염 | 반영: 4.6 끝 구간이 도보이고 distance>0 일 때만 판정, 나머지는 skipped. 지표 verify{result}, 합격 기준 11 분모 수정 |
| 6 | major | statement_timeout 은 커넥션 대기를 못 자름. 새 커넥션 첫 질의 114ms | 반영: 4.3-5 전용 executor + Future.get(timeout), 포화 시 즉시 TIMEOUT. 합격 기준 7 에 커넥션 대기, 포화 케이스 |
| 7 | major | 배포 순서가 적재 먼저인데 테이블은 V81 이 기동 때 만듦 | 반영: 4.7, 6절 순서를 V81 앱 → flyway 81 확인 → 적재 → 기준선 → 플래그 |
| 8 | minor | 플래그 끔 기준선 측정 단계 없음 | 반영: 4.7, 6절 배포에 기준선 |
| 9 | minor | 측정 스크립트 파일 목록에 없음, 세션 방식에 따라 p95 뒤집힘 | 반영: bench_snap_query.sh 추가, "한 세션, 데운 뒤" 명시 |
| 10 | minor | 가정 6 틀림: OTP 경로에 이미 동기 DB 호출 있음 | 반영: 가정 6 취소선, 4.4 문장과 SUMMARY 리스크 수정 |
| 11 | minor | 생성자 변경으로 테스트 4개 깨짐, ods_div.tsv 가 git 밖 | 반영: 5절 수정 목록에 테스트 4개, ods_div.tsv 를 tools/search-point-snap 에 커밋 |

### 가정 표 중 확인됨 아닌 줄
- 6 틀림 (지적 10)
- 14 VPS 디스크: 확인 못 함(ssh 금지) → S0 사용자 실행 유지
- 16 OTP 가 옮긴 점을 그 길에 붙임: 확인 못 함(운영 접근 금지) → verify 지표로 운영 확인 유지
- 15 확인됨(질문 자체가 불필요)

### 확인 못 함
- 12-08 측정의 endName → 2026-12-10 운영 API 재측정으로 대체 확인(이름 없음 = 546m)
- 운영 그래프(pathways3) VSA 구성이 로컬 zip 과 같은지 → 운영 API 결과(이름 있으면 VSA 도착 0m)로 간접 확인
- VPS 디스크, 가정 16

### 문제없음(요약)
합격 기준 2, 3, 4 좌표를 st-pg 에서 재현. 100 끝점 중 옮겨진 곳 13(계획 14, steps 하나 후보 없음). V81 칸 = 프로토타입 테이블. 마이그레이션 디렉터리 gitignore 화이트리스트. 지표 이름 충돌 없음. 플래그 기본값, fail-open 이 SUMMARY 와 일치.

## 2차 verify-spec (같은 검증자 재판정)

판정: verify-spec: FAIL. 1~11 닫힘(3 은 부분), 새 major 1

| # | 등급 | 지적 | 처리 |
|---|---|---|---|
| 12 | major | (a) "서울역 1호선"은 정규식 통과(key=서울 line=1호선), 546m 원인은 1호선 승강장별 역이 150m 밖(OtpStationResolver.java:118-120). (b) 노선 붙은 이름을 구역 이름으로 바꾸면 노선 지정이 사라져 resolver 가 막은 "모든 노선 비용 0"(:37)이 생김. (c) 이름 없는 출발점을 역에 붙이면 :43-44 결정(GPS 승강장 비용 0 방지)을 뒤집음 | 반영: C 적용 조건을 "도착점 + 이름 null/공백 + 구역 안"으로 좁힘(4.3-2, 4.5, 2절). 출발점 적용은 SUMMARY 정해 주실 것 3(권장: 안 함). 가정 18, 4.5 이유 문장 수정. 합격 기준 9 에 "서울역 1호선", "잠실역 8호선" 그대로, 이름 없는 출발 그대로 추가 |

## 3차 verify-spec (같은 검증자 재판정)

판정: verify-spec: PASS. 12, 3 잔여 닫힘. 새 minor 1

| # | 등급 | 지적 | 처리 |
|---|---|---|---|
| 13 | minor | 구역 이름 null 또는 역 모양 아님 → 어댑터 스냅 실패인데 B 를 이미 건너뜀 | 반영: 4.3-2 에 이름 없는 폴리곤 제외, 적재 때 이름 없는 역 구역 제외, verify 지표로 STATION_AREA 실효 확인 |
