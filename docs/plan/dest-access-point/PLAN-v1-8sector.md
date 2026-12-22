# 도착 쪽 도보 다시 고르기 (dest-access-point) PLAN

티어 L(설계 대안 논쟁 여지: 출입구 규칙, 경계 점 규칙, 사후 재선택). 마이그레이션 없음.

## 1. 문제와 실측

OTP 는 도착 좌표를 "가장 가까운 길 하나"에 붙인다. 학교, 아파트, 공원처럼 큰 부지 안 좌표(건물 가운데)는 가장 가까운 길이 정문 쪽이 아니라 뒷골목일 때가 많아, 부지를 돌아 들어간다.

- 사용자 사례 개봉역 → 경인중학교: 운영 OTP 도보 1,034m, 네이버 665m, 직선 568m. 정문 좌표로 주면 766m. walk.safetyFactor 0 으로도 1,077m(안전 가중치 원인 아님)
- 표본 93 OD(역 16곳, 학교, 아파트, 병원, 공원, 직선 350~1,100m, 운영 OTP 도보만, 2026-12-14):
  - 도보/직선 p50 1.39, p90 1.72
  - 도착 후보 16점(장소 + 8방향 60/120m) 중 최선을 고르면 p50 1.24, p90 1.42, 줄어든 거리 합 9.7km, 100m 넘게 준 OD 30
  - 같은 방식으로 후보를 "도착점 150m 안 걸을 수 있는 길의 가장 가까운 점, 8방위 구역마다 1개"로 잡으면(이 PLAN 방식) p50 1.29, p90 1.51, 9.7km 중 7.0km, 100m 넘게 준 OD 19. 개봉 → 경인중 795m
  - 기각한 규칙 실측: OSM 부지 경계에서 출발지와 직선으로 가장 가까운 점 → 61 OD 중 나아짐 14, 100m 넘게 나빠짐 5(경인중 1,176m). OSM 출입구(entrance, barrier=gate)는 부지 61곳 중 5곳에만 있음
- 자료: scratchpad walk-detour/(walk-sample2.jsonl, eval2-out.json, 스크립트). 구현 노트 2026-12-14 "도보 우회 원인 조사"

## 2. 방식

검색이 끝난 뒤(노출할 일정이 정해진 뒤), 각 일정의 **마지막 도보 구간**만 다시 고른다.

1. 도착 좌표 P 주변 후보 C(최대 8개)를 DB 에서 한 번 구한다: `osm_walk_way` 중 GOOD(기존 술어 재사용) 길, P 에서 150m 안, 길마다 가장 가까운 점, P 기준 방위 8구역마다 가장 가까운 1개
2. 마지막 도보 구간의 시작점 A(하차 정류장 또는 출발점, 걷기만 일정이면 출발점)마다, A → c 를 OTP 도보만(`directOnly`, `direct:[WALK]`)으로 c 개수만큼 병렬로 묻는다. 같은 A 는 한 번만
3. 점수 = 도보 거리(A → c) + 직선(c → P). 원래 구간 거리 d0 와 비교해 최선이 `max(minGainMeters, d0 x minGainRatio)` 이상 짧으면 마지막 도보 구간을 바꾼다
4. 바꾼 구간: 경로선과 걷기 안내 = OTP 가 준 A → c, 거리 = 도보 + 직선, 시간 = OTP 도보 시간 + 직선 / 도보 속도. 일정의 도착 시각, walkSeconds 를 그만큼 고친다. 경로선을 c → P 직선으로 잇지 않는다(LegGeometry 계약: 직선 연결 금지)
5. 실패(기한 초과, OTP 오류, 후보 없음, 데이터 없음)면 원래 구간 그대로(fail-open)

출발 쪽(역 출구)은 이번 범위 밖(다음 작업).

### 적용하지 않는 경우
- 도착이 역 스냅된 경우(어댑터가 역 위치로 보낸 질의, 또는 point-snap STATION_AREA) — 도보 끝이 승강장
- 마지막 구간이 도보가 아니거나 거리 < `minLegMeters`(기본 150m)
- 도착 좌표에서 150m 안 GOOD 길이 없음

## 3. 변경 파일

| 파일 | 변경 |
|---|---|
| `application/route/port/out/SearchPointSnapPort.java` | `List<AccessPoint> accessCandidates(double lat, double lon, int radiusMeters, int sectors, Duration timeout)` 추가. `record AccessPoint(double lat, double lon, long wayId, double meters)` |
| `infrastructure/adapter/out/persistence/route/PostgisSearchPointSnapAdapter.java` | 위 메서드. GOOD 술어 재사용, `DISTINCT ON (osm_id)` 최근접 점 → 자바에서 방위 구역별 최소 1개. 기존 `withTimeout` 사용 |
| `application/route/routing/WalkLegPort.java`(신규) | `Optional<RoutingLeg> walk(Place from, double toLat, double toLon, RoutingDeadline deadline)`. Place = 정류장 gtfsId 또는 좌표 |
| `infrastructure/adapter/out/api/otp/OtpRoutingAdapter.java` 또는 `OtpWalkLegAdapter.java`(신규) | 도보만 질의(새 graphql 파일 `otp/walkLeg.graphql`: legs{mode distance duration from to steps legGeometry}), 응답의 첫 일정 첫 구간을 `OtpPlanConnectionMapper` 의 구간 변환으로 매핑. sendOnce 와 같은 시간 초과 분류 |
| `application/route/service/DestinationAccessService.java`(신규) | 2장 1~5. 전용 작은 풀(SearchPointSnapService 와 같은 모양), 전체 기한, 지표 |
| `application/route/config/DestinationAccessProperties.java`(신규) | `routing.dest-access.*`: enabled=false, radius-meters=150, sectors=8, min-leg-meters=150, min-gain-meters=60, min-gain-ratio=0.10, timeout-ms=300, pool-size=8, queue-capacity=64 |
| `application/route/service/RouteSearchService.java` | `runOtpSearch` 에서 `selectCandidates(...)` 뒤, `toLegacy` 앞에 `destinationAccess.apply(result, request, snap, deadline)` 한 줄(RouteSearchService.java:241) |
| `src/main/resources/application.yaml` | `routing.dest-access` 블록(env 앵커) |
| `compose.prod.yaml` | `ROUTING_DEST_ACCESS_ENABLED: "false"` (api, worker 공통 앵커 옆, compose.prod.yaml:25 근처) |
| 테스트 | 아래 6장 |

## 4. 작업 순서

- [ ] 1. 포트 + PostGIS 후보 질의 + IT(Testcontainers, V81 실제 마이그레이션, 픽스처 길 몇 개로 8구역 선택, GOOD 아닌 길 제외, 150m 밖 제외)
- [ ] 2. WalkLegPort + OTP 어댑터 + 매퍼 단위 테스트(픽스처 JSON: OTP 도보 응답 1개, 오류 응답, 빈 일정)
- [ ] 3. DestinationAccessService + 단위 테스트(가짜 포트: 바꿈, 안 바꿈(이득 부족), 역 스냅 제외, 짧은 구간 제외, 기한 초과, 같은 A 한 번만 묻기, 시간과 거리 고침)
- [ ] 4. RouteSearchService 배선 + 플래그 끈 상태 회귀 테스트(기존 RouteSearchService 테스트 그대로 통과)
- [ ] 5. 지표: `route.search.dest_access{result=REPLACED|KEPT|NO_CANDIDATE|SKIPPED|TIMEOUT|ERROR}`, `route.search.dest_access.gain_meters`(분포), `route.search.dest_access.latency`
- [ ] 6. 로컬: `./gradlew compileJava test --tests '*DestinationAccess*' --tests '*PostgisSearchPointSnap*' --tests '*RouteSearchService*'`
- [ ] 7. 운영 전 측정: 93 OD 표본 재실행(앱 경로가 아니라 같은 규칙의 파이썬 재현으로 이미 7.0km 확인) + 대중교통 일정 5개(개봉역 → 경인중 포함, 버스 하차 후 도보) 운영 이미지 로컬 기동 대조

## 5. 배포

- 코드 배포(플래그 꺼짐) → 운영 env 켬(api, worker 둘 다) → force-recreate → 컨테이너 env 로 실효값, 첫 로그와 지표 확인
- 롤백: 플래그 끔
- 데이터: 기존 V81 `osm_walk_way` 그대로 사용(적재 없음)

## 가정

| 가정 | 근거 |
|---|---|
| 검색 결과는 OTP 일정(RoutingResult)으로 selectCandidates 뒤 toLegacy 로 바뀐다 | RouteSearchService.java:241, :569 |
| 운영 `osm_walk_way` 에 전국 길이 있다(1,737,842행) | 운영 DB pg_stat_user_tables 2026-12-14 |
| GOOD 술어(관계자 전용, 계단, 지하 service 등 제외)는 PostgisSearchPointSnapAdapter.GOOD 에 있다 | PostgisSearchPointSnapAdapter.java:30 근처 |
| OTP 도보만 질의는 planConnection `modes:{directOnly:true, direct:[WALK]}` 로 된다, 한 번 약 10ms | 2026-12-14 운영 OTP 직접 실행(93 OD x 약 7 후보 8.4초) |
| planConnection 구간 응답에 steps, legGeometry, from/to 가 있다 | otp/planConnection.graphql:43, :62, :63 |
| 구간 경로선은 직선으로 잇지 않는다 | LegGeometry.java javadoc "직선 연결 금지" |
| 알림 소요시간 추정도 runOtpSearch 를 탄다 | RouteSearchService.java:202 주석 |
| 재탐색(RemainingRouteSearchService)은 runOtpSearch 를 타지 않는다 | RouteSearchService.java:220 주석 ("재탐색은 묻지 않는다"), 미확인: 재탐색 경로 직접 확인 필요 |
| 검색 스냅샷은 toLegacy 결과를 저장한다 → 바꾼 구간이 여정 단계까지 간다 | RouteSearchController.search 의 snapshotRecorder.attach, 미확인: 여정 단계가 도보 polyline 끝점을 도착점으로 쓰는지 |

## 합격 기준

1. 플래그 꺼짐(기본)에서 `./gradlew test --tests '*RouteSearchService*'` 기존 테스트 전부 통과, DestinationAccessService 호출 0(단위 테스트로 확인)
2. 단위 테스트: 원래 d0=1,034, 후보 최선 도보 640 + 직선 34 → 바뀐 구간 거리 674, 도보 시간 = OTP 시간 + 34/도보속도, 일정 도착 시각과 walkSeconds 가 같은 차이만큼 줄어든다
3. 단위 테스트: 이득 59m(<60) 또는 9%(<10%) 면 그대로. 역 스냅 도착이면 후보 질의 0회. 마지막 구간 140m 면 그대로
4. 단위 테스트: 일정 10개가 같은 하차 정류장 2곳을 쓰면 OTP 도보 질의 수 = 2 x 후보 수
5. 단위 테스트: 기한 300ms 를 넘기면 원래 결과와 같은 객체(구간 동일), 지표 TIMEOUT 1
6. IT: 픽스처 길로 8구역 후보, GOOD 아닌 길(steps, access=private) 제외, 150m 밖 제외
7. 바꾼 구간 경로선의 마지막 점은 후보 c 이고 P 가 아니다(직선 덧붙이지 않음)
8. 운영 이미지 로컬 기동(운영 OTP 터널): 개봉역 → 경인중학교 도보만 검색 도보 거리 ≤ 850m(지금 1,034m)
9. 같은 환경 대중교통 5 OD 에서 총 소요가 늘어난 일정 0, 응답 지연 증가 p95 ≤ 150ms(지표 latency)
10. 배포 후: 컨테이너 env 에 ROUTING_DEST_ACCESS_ENABLED=true(api, worker), 첫 1시간 지표 ERROR 0, TIMEOUT 비율 < 5%
