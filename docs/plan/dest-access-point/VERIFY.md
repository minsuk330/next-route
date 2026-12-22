# dest-access-point VERIFY

## verify-spec 1차 (2026-12-21, Opus 검증자, 기준 커밋 7b3425e4)

codex: 실행 못 함. Codex 기본 모델이 이 ChatGPT 계정에서 지원 안 됨(400 model_not_found). PLAN 검증 없음.

### 지적
| # | 등급 | 근거 | 위치 | 내용 | 처리 |
|---|---|---|---|---|---|
| 1 | major | 경로 따라감 | OtpRoutingAdapter.java:140-154, RoutingResult.java:14-24 | 어댑터 역 스냅(Endpoints.usesStation)이 RoutingResult 에 안 실려 서비스가 "역 위치로 보낸 질의"를 알 수 없음. 역 장소 주소가 오면 역 건물 주출입구로 다시 그림 | 고침: RoutingResult.destinationStationSnapped 추가 + endCategory 지하철, 기차역 SKIPPED, 테스트 |
| 2 | major | 경로 따라감 | RouteSearchService.java:240-245, SearchPointSnapService.java:162,172-187 | 교체 뒤 recordVerification 이 끝점 E 를 스냅 점과 비교해 mismatch 거짓 증가(point-snap 켜면) | 고침: apply 가 anyReplaced 반환, recordVerification(skipDestination) |
| 3 | major | 경로 따라감 | RoutingLeg.java, OtpPlanConnectionMapper.java:152-153 | 같은 A 결과 공유 시 OTP 절대 시각 복사로 boardAt, alightAt 틀림. when 미정 | 고침: boardAt 원래 값, alightAt = boardAt + 도보 시간, when = 가장 이른 boardAt, 기준 7 에 테스트 |
| 4 | minor | 경로 따라감 | RouteSearchController.java:1,:50 | 컨트롤러 경로 틀림, 레코드 통째 바인딩이라 고칠 것 없음. 8인자 생성자 유지 여부 불명 | 고침 |
| 5 | minor | 실행함 | 로컬 juso.entrance | 지하여부 값 3 이 52행, boolean 변환 규칙 없음 | 고침: ug = (원값='1') |
| 6 | minor | 실행함 | 로컬 juso.entrance | 세종 27,943행 sgg_nm 빈 값 → 시군구 포함 검사로 전부 실패 | 고침: 빈 sgg_nm 통과, 파서, IT 예시 |
| 7 | minor | 실행함 | places2.json, place-search-api.ts:33 | 뒤에 말 붙은 주소, '주소 정보 없음' 이 기준 3 에 없음 | 고침 |
| 그 밖 | - | - | 기준 11, 12 | 11 반복 수, 비교 대상 없음. 12 앱 전 공허, SKIPPED 정의 없음 | 고침: 11 끔/켬 5회 p95 차, 12 앱 전, 13 앱 후 분리, SKIPPED 정의 |

### 가정 표 중 확인됨이 아닌 줄
| 가정 | 판정 | 근거 |
|---|---|---|
| OTP 도보만 약 10ms | 확인 못 함 | 운영 접근 금지 |
| 운영 디스크 11G | 확인 못 함 | ssh 금지 |
| juso_entrance 1.5G 이하 | 틀림 | 플랜 스키마 로컬 적재 911MB + 인덱스 812MB = 1,723MB → PLAN 가정 고침, 재적재 최대 약 7G 와 df 8G 미만 중단 추가 |
| statement_timeout 헬퍼 재사용 | 확인됨(단서) | :141 private → 헬퍼로 뽑는다고 고침 |
| 재탐색 근거 주석 위치 | 확인됨(위치 틀림) | :212-213, RemainingRouteSearchService.java:173-196 으로 고침 |

### 확인 못 함
- 정류장 id 출발 도보만 질의(directOnly + stopLocation): 운영 접근 없음
- 카카오 출처 장소 주소 형식: 표본 전부 네이버
- 여정 도착 판정이 끝 좌표와 경로선 끝 중 무엇을 쓰는지 → PLAN 작업 순서 0 으로 넣음
- 재탐색은 원래 좌표 → PLAN 적용하지 않는 경우와 SUMMARY 리스크에 넣음

verify-spec: FAIL

기각 0.

## verify-spec 2차 (같은 검증자, 고친 곳만)

1차 지적 1~7, 기준 11/12, 크기 가정 전부 닫힘. 새 지적:
| # | 등급 | 근거 | 위치 | 내용 | 처리 |
|---|---|---|---|---|---|
| 8 | major | 경로 따라감 | RoutingResult.java:39-42, RouteSearchService.java:228 | withItineraries 가 9인자로 다시 만들어 destinationStationSnapped 가 false 로 사라짐. 결과는 매퍼가 만듦 | 고침: 보조 생성자, withItineraries 전달, 어댑터가 매핑 뒤 덧씌움, RouteSearchService 거치는 테스트 |
| 9 | minor | 줄만 가리킴 | PLAN 4장, 5장 작업 6 | 4장 배선이 옛 모양, 작업 6 "컨트롤러 필드" 불일치 | 고침 |
| 10 | minor | 실행함 | 기준 3 광주 예시 | 주소DB 시도는 전남광주통합특별시뿐, "광주" 접두 불일치 → 조회 실패 | 고침: 시도 옛 이름 표, IT 예시 |

확인 못 함: 여정 도착 판정이 무엇을 쓰는지(작업 0).

verify-spec: PASS
