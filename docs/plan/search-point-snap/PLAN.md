# 검색 좌표 보정 (search-point-snap) — 실행 플랜

티어 L(DB 스키마 신설, 검색 흐름에 새 단계, 운영 데이터 적재). 근거 조사: 2026-12-08~10 대화, 메모리 project-otp-kakao-parity.md "2026-12-08", "2026-12-10" 절.

## 1. 문제

경로 검색 요청 좌표(출발, 도착)를 OTP 가 검색 시점에 "가장 가까운 길 하나"에 붙인다. 그 길이 사람이 걸어 나갈 수 없는 길이면 그 길을 따라 돌아 걷는다.

운영 API 실측(2026-12-08, 장소 50 OD `tools/route-compare/ods_div.tsv`, 합성 헤더 `X-Nextroute-Synthetic: 1`):

| 사례 | 끝점 | 도보 | 직선 | 점의 위치 | OTP 가 붙인 길 | 묶음 |
|---|---|---|---|---|---|---|
| 김포공항>강남역 | 출발 | 1,383m | 368m | 국내선청사 건물 안 | 관계자 전용 service (OSM way 228951510) | B |
| 인천공항1터미널>서울시청 | 출발 | 600m | 200m | 1터미널 건물 안 | service tunnel layer -1 | B |
| 평택역>서울역 | 도착 | 546m | 10m | 서울역 `public_transport=station` 구역 "서울" 안 | footway bridge layer 1 | C(역) |
| 에버랜드>강남역 | 출발 | 3,039m | 1,178m | 테마파크 한가운데 | 공원 안 pedestrian | 범위 밖(시설 출입구) |

1번 꼭지(그래프 빌드 때 붙이는 역 출구, 정류장, PR #616~#624, 빌드 패치 0002)와 같은 원인이 검색 시점 좌표에 남아 있는 것이다. 빌드 패치는 검색 시점에 안 먹는다(검색 시점 OTP 는 OSM 태그를 못 본다).

## 2. 해법 요약

OTP 에 보내기 전에 우리 앱이 좌표를 바로잡는다(OTP 이미지는 원본 그대로).

- **B(길 종류):** 우리 DB(PostGIS)에 엔진 그래프와 같은 OSM 의 길을 넣어 두고, 요청 좌표에서 가장 가까운 길이 "피할 길"이면 100m 안의 "좋은 길" 위 점으로 옮겨 OTP 에 보낸다. 옮길 점은 "그 점에서 가장 가까운 길이 바로 그 좋은 길"인 점만 고른다(평면에서 겹친 고가, 지하 길에 OTP 가 다시 붙는 것 방지).
- **C(역만):** 이름 없는 도착 좌표가 OSM 역 구역 폴리곤(`public_transport=station` 또는 `railway=station`) 안이면, 이름을 구역 이름으로 채워 기존 역 스냅(`OtpStationResolver.snap`)을 태워 가상 역(VSA)에 도착하게 한다. C 가 성립하면 B 는 건너뛴다. 이름이 있는 끝점, 출발점은 바꾸지 않는다(4.5).
- 화면에 보이는 출발, 도착 좌표와 이름은 바꾸지 않는다(WalkCoordResolver 에는 원래 요청 좌표를 그대로 준다).

### 프로토타입 결과(로컬 st-pg + 운영 API, 코드 변경 없음, 2026-12-10)

규칙 V1(아래 4.2) 적용, 50 OD 100 끝점 중 14곳이 옮겨짐:
- 인천T1 75→70분(카카오 70), 출발 도보 600→180m
- 김포 66→57분(카카오 49), 출발 도보 1,383→678m. 남은 차이는 도착 쪽(신논현에서 걷기 vs 신분당선 한 정거장) 경로 후보 문제로 범위 밖
- 대전역 58→53, 부산역 56→54, 나머지 0~1분, 나빠진 곳 0 (옮긴 거리 30~87m 걷기 시간은 미포함)
- 평택>서울역: V1 그대로, 다리 전부 피함(V2)도 546→477m 뿐 → C 로 다룸
- 질의 1회 실행 111ms(로컬, 김포 좌표, EXPLAIN ANALYZE). 최적화 필요(합격 기준 5)

## 3. 범위

포함: `RouteSearchService` 의 OTP 검색(`runOtpSearch`)을 타는 모든 호출부. 경로 검색 GET /api/route/search 와 알림 소요시간 추정(RouteSearchTravelTimeEstimator.java:46-50 → `searchRouteUseCase.search/searchWithoutRealtime`, api 의 RouteArrivalAlertService 와 worker 의 RouteAlertCheckScheduler 양쪽)이 같은 보정을 받는다. 그래서 플래그는 api, worker 양쪽 env 에 같은 값으로 넣는다(4.7).
제외: RoutingQuery 를 RouteSearchService 밖에서 따로 만드는 곳(여정 재탐색 등), 일반 시설 출입구(에버랜드형), 김포 도착 쪽 경로 후보 문제, 옮긴 거리만큼 소요시간 보정(사용자 결정 2026-12-12: 안 더함).

## 4. 설계

### 4.1 데이터 (Flyway V81)

`src/main/resources/db/migration/V81__create_search_point_snap_osm.sql` (최신이 V80__journey_session_search_session_id.sql):

```sql
-- 검색 좌표 보정용 OSM 길과 역 구역. 엔진 그래프와 같은 OSM 파일에서 도구로 적재한다(앱은 읽기만).
CREATE TABLE osm_walk_way (
  osm_id    bigint PRIMARY KEY,
  highway   text NOT NULL,
  service   text, access text, foot text, bridge text, tunnel text,
  layer     text, covered text, indoor text,
  geom      geometry(LineString, 4326) NOT NULL
);
CREATE INDEX osm_walk_way_gix ON osm_walk_way USING gist (geom);

CREATE TABLE osm_station_area (
  osm_type  char(1) NOT NULL,          -- w | r
  osm_id    bigint  NOT NULL,
  name      text,
  tags      text NOT NULL,             -- public_transport, railway, building 원문 요약
  geom      geometry(MultiPolygon, 4326) NOT NULL,
  PRIMARY KEY (osm_type, osm_id)
);
CREATE INDEX osm_station_area_gix ON osm_station_area USING gist (geom);

CREATE TABLE osm_snap_source (          -- 어떤 OSM 으로 적재했는지 한 행
  id         smallint PRIMARY KEY DEFAULT 1 CHECK (id = 1),
  pbf_name   text NOT NULL,
  pbf_sha256 text NOT NULL,
  loaded_at  timestamptz NOT NULL
);
```

- 테이블은 비어서 배포된다. 비어 있으면 보정은 아무것도 안 한다(결과 = 플래그 끔과 같음).
- IT 는 flyway 를 끄고 마이그레이션 파일을 직접 쓴다(implementation_note.md:39-40). 기존 IT 15개(AbstractJourneyOutboxPostgresIT.java:25-26 등)는 `postgres:17`(PostGIS 없음)이라 V81 을 넣으면 "type geometry does not exist" 로 깨진다. **V81 은 기존 IT 목록에 넣지 않는다.** PostGIS IT(`PostgisSearchPointSnapAdapterIT`, postgis 이미지)에서만 쓴다.

### 4.2 "피할 길" 규칙 (V1, 프로토타입 검증본)

SQL 술어(NULL 이 나오면 안 된다: covered 등 빈 값 때문에 술어가 NULL 이 되어 김포가 후보 없음으로 나왔던 함정, 전부 coalesce):

```sql
-- good = 걸어 나갈 수 있는 길
coalesce(NOT (
     coalesce(access,'') IN ('private','no')
  OR coalesce(foot,'') = 'no'
  OR (highway = 'service' AND (tunnel IS NOT NULL OR bridge IS NOT NULL
                               OR coalesce(layer,'0') <> '0' OR coalesce(covered,'') = 'yes'))
  OR highway IN ('busway','corridor','steps')
  OR (highway = 'cycleway' AND coalesce(foot,'') NOT IN ('yes','designated'))
), false)
```

- 보행로(footway 등)는 다리 위라도 good. 평택 사례가 다리 규칙 때문이 아님을 확인함(V2 도 해결 못 함).
- 적재 대상: highway 가 있는 모든 way 에서 motorway, motorway_link, construction, proposed, abandoned, raceway, bus_guideway, platform 제외. track 은 포함한다(사용자 결정 2026-12-12).

### 4.3 보정 알고리즘 (끝점 하나)

1. 플래그 `routing.point-snap.enabled` 꺼짐 또는 osm_snap_source 행 없음 → 그대로.
2. (C) `station-area-enabled` 켜짐, 도착점, 요청 이름 null/공백, 좌표가 osm_station_area 폴리곤 안(구역 이름이 null/공백인 폴리곤은 제외, 여러 개면 이름 있는 가장 작은 폴리곤) → 구역 이름 반환(4.5). 끝. 구역 이름이 역 모양이 아니어서 어댑터 스냅이 실패하는 경우는 B 없이 원래 좌표가 되므로, 적재 스크립트가 이름 없는 역 구역은 넣지 않고 `route.search.point_snap{result=STATION_AREA}` 대비 실제 VSA 도착 비율은 4.6 verify 지표(STATION_AREA 끝점도 끝 구간 도보 distance 로 판정)로 본다.
3. (B) 좌표에서 KNN 으로 가장 가까운 way(geometry 거리로 먼저 `ST_DWithin(geom, p, 0.0015)` 거름: geography 캐스팅 ST_DWithin 은 GiST 를 안 탄다). 없거나 good → 그대로.
4. 가장 가까운 way 가 피할 길 → 반경 `search-radius-meters`(100) 안의 good way 를 거리순 최대 10개, 각 way 의 최근접점 cp 에서 다시 KNN 1개를 구해 그 way 자신인 첫 cp 를 고른다. 없으면 그대로.
5. 보정 호출 전체(커넥션 대기 + 질의)에 `timeout-ms`(150) 상한. `setQueryTimeout`/`statement_timeout` 은 실행 시간만 자르고 Hikari 커넥션 대기(기본 30s, application.yaml:43 은 pool size 만 설정)는 못 자르므로, 서비스가 보정 호출을 전용 작은 executor(스레드 2~4, 큐 상한, 꽉 차면 즉시 거절 = TIMEOUT)에 넣고 `Future.get(timeoutMs)` 로 기다린다. 넘으면 cancel 후 그대로(fail-open). 질의 쪽에도 `SET LOCAL statement_timeout` 을 같이 둬 DB 에서 질의가 남지 않게 한다.

프로토타입 SQL(검증본, 로컬 st-pg): 대화 기록과 동일 구조 — cand(good, 100m, LIMIT 10) → checked(cp 의 최근접 way = 자기) → ORDER BY d LIMIT 1.

### 4.4 검색 흐름 배선

- `RouteSearchService.java:200-207`: `new RoutingQuery(startX, startY, startName, endX, endY, endName, …)` 생성 직전에 보정 결과로 좌표(B) 또는 이름(C)을 바꾼다. 추가 검색, 되찾기 검색은 이 query 에서 파생되므로(:216-219) 자동으로 따라간다.
- `RouteSearchService.java:233-236` `walkCoordResolver.fillWalkEndpoints(..., request 좌표/이름)` 에는 **원래 요청 값**을 그대로 준다(화면 좌표, 이름 불변).
- OTP 검색 경로에는 이미 동기 DB 호출이 있다(`legacyRouteResponseMapper.toLegacy` RouteSearchService.java:234 → LegacyRouteResponseMapper.java:342 `resolveBus` → OtpSeoulIdentityResolver.java:92 `existsByStopId`, :172 `findNearby`). 새 호출은 OTP 호출 **앞**에 끼므로 지연이 그대로 검색 시간에 더해진다. 그래서 4.3-5 의 기한과 fail-open 필수. 새 커넥션 첫 질의 114ms, 데운 세션 p95 2ms(검증자 실측) — 풀 커넥션 재사용 전제.

### 4.5 C(역) 이름 연결

- `OtpStationResolver.snap(lat, lon, placeName)`(:107-123) 은 ① 플래그 ② 이름이 `STATION_PLACE` 정규식(:74-76) ③ 같은 이름 역 승강장이 150m 안 일 때 VSA/승강장 역으로 붙인다. 노선이 붙은 이름("잠실역 8호선")은 그 노선 승강장별 역만 본다(:118-120). 이름이 없으면 일부러 안 붙인다(:43-44, GPS 가 승강장에 비용 0 으로 서는 것 방지).
- 이름 변환은 필요 없다. 정규식은 "서울", "서울역" 둘 다 key "서울"로 만든다(검증자 실행). OSM 구역 이름을 그대로 넘긴다.
- 운영 API 실측(2026-12-10, 평택역(36.99070,127.08530) → 서울역(37.55470,126.97070), 09:00+09:00):
  - endName=서울역 → 1위 54분, 마지막 도보 0m(VSA 로 붙음)
  - endName 없음 → 1위 65분, 마지막 도보 546m(이름 없어 안 붙음)
  - endName="서울역 1호선" → 65분, 546m(정규식은 통과, key=서울 line=1호선. 1호선 승강장별 역이 150m 밖이라 안 붙음)
  - 12-08 측정의 546m 는 이름 없이 보낸 결과다.
- **C 적용 조건(전부 만족): ① 도착점 ② 요청 도착 이름이 null 또는 공백 ③ 좌표가 역 구역 폴리곤 안.** 이름이 있으면(역 모양이든, 노선이 붙었든, 시설 이름이든) 바꾸지 않는다. 노선 지정을 지우면 resolver 가 막아 둔 "모든 노선 승강장 비용 0" 문제(:37)가 생기기 때문이다. 출발점은 적용하지 않는다(사용자 결정 2026-12-12, :43-44 결정 유지).
- 범위 밖으로 남는 것: 역 구역 안의 이름 있는 시설("서울역 1호선"처럼 노선 승강장이 멀거나, 역 안 상점 이름). 다음 작업(시설 출입구)에서 다룬다.
- **C 성공 판정은 서비스가 하지 않는다.** 서비스(application)는 조건을 만족하면 도착 이름만 구역 이름으로 바꾸고 B 를 건너뛴다(결과 STATION_AREA). 실제 역 스냅 여부는 기존 어댑터(OtpRoutingAdapter:110-116)가 정한다. 어댑터 스냅이 실패하면(역 목록 비동기 적재 전 OtpStationResolver.java:115-117, 150m 안 승강장 없음) 원래 좌표로 coordinate 검색 = 지금 동작. application → infrastructure 의존을 새로 만들지 않는다.
- 바뀐 이름은 OTP 어댑터의 역 스냅에만 쓰인다(OtpRoutingAdapter.java:142, :144). 화면 이름은 원래 값.
- 출발, 도착이 같은 역이면 기존처럼 좌표로 보낸다(OtpRoutingAdapter:146-150).

### 4.6 사후 확인 지표(재검색 안 함)

결과가 MOVED 인 끝점만 본다. 1위 경로의 그 끝 구간이 도보(trafficType 3)이고 distance > 0 일 때만 판정한다(B 로 옮겼어도 이름이 역 모양이면 어댑터가 stopLocation 으로 보내 첫 구간이 도보가 아니거나 0m 다 → `route.search.point_snap.verify{result=skipped}`). 판정 대상의 첫 도보 polyline 첫 점(출발) / 마지막 도보 끝 점(도착)과 옮긴 점의 거리가 `verify-tolerance-meters`(15) 넘으면 mismatch, 아니면 match 카운터를 올린다. 다시 묻지 않는다(검색 2배 느려짐). polyline 은 OTP 가 실제로 붙인 점이다(LegacyRouteResponseMapper.java:382-390).

### 4.7 플래그와 배포 순서

- `routing.point-snap.enabled`, `station-area-enabled` 는 compose.prod.yaml 의 공통 앵커(`x-prod-app-environment`)에 넣어 api, worker, worker2 가 같은 값을 갖게 한다(알림 추정이 api 와 worker 에서 달라지지 않게). 기본 false.
- 테이블은 V81 이 앱 기동 때 만든다(Flyway 자동). 적재 스크립트는 테이블을 만들지 않고 TRUNCATE + INSERT 만 한다. 테이블이 없으면 스크립트는 "V81 먼저 배포" 메시지로 실패한다.
- 순서: V81 포함 이미지 배포(플래그 끔) → `flyway_schema_history` 에 81 확인 → 적재 → 플래그 끈 채 measure_ods.py 기준선 → B 켬 → measure_ods.py → C 켬 → measure_ods.py.
- 롤백: 플래그 끔(force-recreate). 데이터, 테이블은 남겨도 무해.

## 5. 변경 파일

신규
- `src/main/resources/db/migration/V81__create_search_point_snap_osm.sql` (4.1)
- `src/main/java/watoo/grd/nextroute/application/route/config/SearchPointSnapProperties.java`
  - `@Component @ConfigurationProperties(prefix = "routing.point-snap")`, 패턴은 OtpRoutingProperties.java:12-62
  - `boolean enabled = false; boolean stationAreaEnabled = false; int searchRadiusMeters = 100; int timeoutMs = 150; int verifyToleranceMeters = 15;`
- `src/main/java/watoo/grd/nextroute/application/route/port/out/SearchPointSnapPort.java`
  ```java
  public interface SearchPointSnapPort {
      boolean ready();                                        // osm_snap_source 행 존재(캐시 5분)
      Optional<String> stationAreaNameAt(double lat, double lon, Duration timeout);
      Optional<SnappedPoint> snapToWalkable(double lat, double lon, int radiusMeters, Duration timeout);
      record SnappedPoint(double lat, double lon, long osmWayId, String highway, double movedMeters) {}
  }
  ```
- `src/main/java/watoo/grd/nextroute/infrastructure/adapter/out/persistence/route/PostgisSearchPointSnapAdapter.java` (JdbcTemplate, 질의별 `setQueryTimeout` 또는 트랜잭션 안 `SET LOCAL statement_timeout`)
- `src/main/java/watoo/grd/nextroute/application/route/service/SearchPointSnapService.java`
  ```java
  public SnapDecision snap(Endpoint end, double lat, double lon, @Nullable String name);
  public record SnapDecision(double lat, double lon, @Nullable String name, Result result, double movedMeters) {}
  public enum Result { DISABLED, NOT_READY, KEPT_GOOD, MOVED, STATION_AREA, NO_CANDIDATE, TIMEOUT, ERROR }
  ```
- 지표(RouteSearchMetrics.java:21-40 패턴, 좌표는 tag 금지): `route.search.point_snap` counter{end=origin|destination, result}, `route.search.point_snap.latency` timer, `route.search.point_snap.verify` counter{end, result=match|mismatch|skipped}
- `tools/search-point-snap/load_osm_snap_data.sh <pbf> <psql-url>`: osmium tags-filter → export geojsonseq(`--format-option=print_record_separator=false`) → 임시 테이블 COPY(`FORMAT csv, QUOTE e'\\x01', DELIMITER e'\\x02'`) → 한 트랜잭션에서 TRUNCATE + INSERT … ST_GeomFromGeoJSON + osm_snap_source upsert(sha256). 역 구역은 `osmium tags-filter nwr/public_transport=station nwr/railway=station` + 폴리곤만.
- `tools/search-point-snap/extract_fixture.sh`: IT 픽스처 4곳(김포, 인천T1, 서울역, 에버랜드) 반경 400m 길과 역 구역을 geojsonseq 로 뽑아 `src/test/resources/pointsnap/` 에 저장
- `tools/search-point-snap/ods_div.tsv`: 측정 OD 50개(로컬 untracked `tools/route-compare/ods_div.tsv` 를 복사해 커밋)
- `tools/search-point-snap/measure_ods.py`: ods_div.tsv 50 OD 를 운영 API 에 합성 헤더로 묻고 첫, 마지막 도보와 총시간을 표로(2026-12-08 측정과 같은 판정: 도보 > 직선×2+150m). **startName, endName 은 보내지 않는다**(12-08 측정과 같은 조건, 역 모양 이름이면 기존 역 스냅이 먼저 먹어 C 효과가 안 보임). departureAt 은 offset 포함 ISO-8601.
- `tools/search-point-snap/bench_snap_query.sh <psql-url>`: ods_div 100 끝점 보정 질의를 **한 세션에서 첫 질의로 데운 뒤** `\timing` 으로 재서 p50, p95, max 출력(합격 기준 6)
- 테스트: `SearchPointSnapServiceTest`(단위), `PostgisSearchPointSnapAdapterIT`(postgis/postgis:17-3.5, JdbcRegionalSubwayTimetableStoreIT.java:24-38 패턴), `RouteSearchServicePointSnapTest`(배선)

수정
- `RouteSearchService.java` (:200-207 직전 보정, :233-236 원래 값 유지 확인, 1위 경로 mismatch 지표)
- `application.yaml` `routing.point-snap.*` `${ROUTING_POINT_SNAP_ENABLED:false}` 등
- `RouteSearchService` 생성자 의존 추가에 따른 테스트 4개: RouteSearchServiceTest, RouteSearchDeadlineIT, RouteSearchServiceOtpWiringTest, RouteSearchRealtimeDeadlineIT
- `compose.prod.yaml` `x-prod-app-environment` 앵커 env(플래그 2개, 기본 false)

## 6. 작업 순서

- [ ] **S0 사전 확인** (PR 없음, 결과는 implementation_note.md `### 확정`)
  - [ ] VPS 디스크 여유 `df -h` 와 postgres 볼륨 크기 (사용자 실행: `! ssh vps 'df -h; docker system df -v | head -40'`) — 적재 약 0.5GB 감당 여부
  - [ ] 전국 역 구역 폴리곤 수, OTP 철도 역 중 폴리곤이 있는 비율
  - [ ] 운영 그래프 OSM = `south-korea-260929-nojeju-osmfix.osm.pbf`(281.5MB, 2026-10-22) 재확인(graph-build-avoid25.log:235)과 osm-patches.osc 반영 여부
- [ ] **PR-1** `feat/search-point-snap-data` (fresh main): V81, load_osm_snap_data.sh, extract_fixture.sh, 픽스처, 적재 스크립트 셸 테스트(작은 pbf 로 행 수, 술어 NULL 0)
  - 검증: `./gradlew compileJava`, 로컬 st-pg 에 전국 적재 후 행 수와 `pg_total_relation_size`
- [ ] **PR-2** `feat/search-point-snap-walkable` (PR-1 머지 뒤): Properties, Port, Adapter, Service(B), RouteSearchService 배선, 지표, 테스트
  - 검증: `./gradlew test --tests '*PointSnap*'`, `./gradlew test` 전체
- [ ] **PR-3** `feat/search-point-snap-station` (PR-2 머지 뒤): C(역 구역 → 역 이름 스냅), 테스트
  - 검증: `./gradlew test --tests '*PointSnap*' --tests '*OtpStationResolver*'`
- [ ] **배포**(사용자 실행, 새벽, 진행 여정 확인, 순서는 4.7): V81 포함 앱 배포(플래그 끔) → flyway 81 확인 → 적재 → measure_ods.py 기준선 → `ROUTING_POINT_SNAP_ENABLED=true`(api, worker 둘 다) → measure_ods.py → `ROUTING_POINT_SNAP_STATION_AREA_ENABLED=true` → measure_ods.py. 노트 `### 배포` 에 V81, 컨테이너 env 실효값(api, worker), 첫 로그
- [ ] SUMMARY.md 끝에 `## 결과`

## 가정

1. 요청 좌표는 `RouteSearchService.java:200-207` 에서 `RoutingQuery` 로 바뀌고 X=lon, Y=lat — 조사 보고(RoutingQuery.java:18-24)
2. 추가 검색, 되찾기 검색은 같은 query 에서 파생 — RouteSearchService.java:216-219
3. 화면 도보 끝점 좌표, 이름은 `walkCoordResolver.fillWalkEndpoints` 가 요청 값으로 채움 — RouteSearchService.java:233-236
4. OTP 위치 입력은 역이면 stopLocationId, 아니면 coordinate — OtpRoutingAdapter.java:140-161
5. 역 스냅 조건(플래그 기본 true, 150m, 이름 정규식) — OtpStationResolver.java:74-76, :107-123, OtpRoutingProperties.java:60-62
6. ~~현재 OTP 검색 경로 안에 동기 DB 호출 없음~~ 틀림(verify-spec). 이미 있음: RouteSearchService.java:234 → LegacyRouteResponseMapper.java:342 → OtpSeoulIdentityResolver.java:92, :172. 새 호출은 OTP 앞이라 지연이 더해짐(4.4)
7. 검색 예산 deadline 4500ms(application.yaml:149), otpMs 8000 — RouteSearchDeadlineProperties.java:33,48
8. Flyway 최신 V80, 다음 V81 — src/main/resources/db/migration
9. PostGIS IT 패턴 — JdbcRegionalSubwayTimetableStoreIT.java:24-38
10. 운영 postgres 는 postgis/postgis:17-3.5, mem_limit 없음 — compose.yaml services.postgres
11. 운영 그래프 OSM = osmfix pbf — graph-build-avoid25.log:235(로컬 untracked 로그)
12. 전국 적재 크기 1,737,842 way, 533MB(테이블 456 + GiST 72), track 281,337 way(geometry 70MB) — 로컬 st-pg 실측 2026-12-10
13. 서울역 좌표(37.5547, 126.9707)는 `public_transport=station` name=서울 폴리곤 안 — osmium 실측 2026-12-10
14. VPS 디스크 여유 20G(58G 중 39G 사용, 67%) — 사용자 `ssh vps df -h` 2026-12-12. 적재 약 0.5GB(track 포함) 감당
15. "서울", "서울역" 모두 STATION_PLACE key "서울" — OtpStationResolver.java:74-76 정규식 실행(verify-spec). 운영 VSA `VSA_P_RS_TAGO_NAT010000` "서울"이 서울역 좌표 10m — 로컬 GTFS zip stops.txt
17. 알림 소요시간 추정도 같은 runOtpSearch 를 탄다 — RouteSearchTravelTimeEstimator.java:46-50, RouteSearchService.java:86-93→135→200
18. 노선 없는 역 이름("서울역")이면 지금도 VSA 로 붙고, 이름이 없으면 안 붙는다(OtpStationResolver.java:43-44). 노선이 붙은 이름은 그 노선 승강장별 역만 봐서 150m 밖이면 안 붙는다(:118-120) — 운영 API 실측 2026-12-10(4.5), 정규식 실행(verify-spec)
19. 기존 IT 15개는 postgres:17(PostGIS 없음) — AbstractJourneyOutboxPostgresIT.java:25-26
16. 검색 시점 OTP 가 옮긴 점을 그 길에 붙인다(겹침 검사 통과 점) — 프로토타입 14곳 결과로 간접 확인, mismatch 지표로 운영 확인

## 합격 기준

1. `./gradlew test --tests '*PointSnap*'` 통과, `./gradlew test` 전체에서 새 실패 0(기존 실패는 "기존 무관" 표시)
2. `PostgisSearchPointSnapAdapterIT`: 김포 좌표(37.55870, 126.80290) → osm way 856228578 위 점, (37.5583228, 126.8037178)에서 5m 안
3. 같은 IT: 인천T1 출발 좌표 → osm way 379901069 위 점
4. 같은 IT: 에버랜드 출발 좌표 → KEPT_GOOD(이동 없음)
5. 같은 IT: covered, layer 등이 전부 NULL 인 service way 가 good 으로 판정(술어 NULL 회귀)
6. 로컬 st-pg 전국 데이터에서 `bench_snap_query.sh`(한 세션, 데운 뒤) ods_div 100 끝점 보정 질의 p95 ≤ 50ms
7. `SearchPointSnapServiceTest`: 플래그 끔 → DISABLED, 원래 좌표; 어댑터가 timeout 넘김(질의 지연) → TIMEOUT, 원래 좌표; 어댑터가 커넥션 대기로 막힘(블로킹 stub) → 150ms+여유 안에 TIMEOUT 반환; executor 포화 → 즉시 TIMEOUT; 예외 → ERROR, 원래 좌표
8. `RouteSearchServicePointSnapTest`: MOVED 일 때 RoutingQuery 좌표는 옮긴 점, fillWalkEndpoints 에는 원래 요청 좌표가 감
9. C: 서울역 좌표 도착, 요청 이름 null + 역 구역 픽스처 → 서비스 결과 STATION_AREA, RoutingQuery endName="서울", 좌표는 원래 값; 어댑터 테스트에서 그 query 의 destination 이 stopLocation(VSA id). 같은 좌표에 도착 이름 "서울역 1호선", "잠실역 8호선"(잠실 구역 픽스처) → 이름 그대로(C 미적용). 이름 없는 출발 좌표가 서울역 구역 안 → 이름 그대로 null(C 미적용, 출발점 플래그 끔)
10. 배포 후 measure_ods.py(이름 없이, 플래그 켬): 인천T1>서울시청 총 ≤ 71분, 김포 출발 도보 ≤ 800m, 평택>서울역 도착 도보 ≤ 100m, 같은 날 플래그 끔 기준선 대비 2분 넘게 나빠진 OD 0
11. 배포 후 Prometheus 에 `route_search_point_snap_total` 이 result 별로 보이고, `route_search_point_snap_verify_total` 에서 mismatch / (match + mismatch) ≤ 10% (첫 24시간, skipped 제외)
13. api 와 worker 컨테이너 env 에서 두 플래그 값이 같음(`docker exec … env | grep ROUTING_POINT_SNAP`)
12. 데이터 비어 있을 때(osm_snap_source 없음) 검색 결과가 플래그 끔과 같음(단위 테스트)
