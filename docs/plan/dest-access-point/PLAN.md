# 도착지를 건물 주출입구로 (dest-access-point) PLAN v2

티어 L: 새 테이블(V82)과 검색 요청 필드 추가, 앱 PR 따로 필요. v1(8방향 후보 길 점)은 PLAN-v1-8sector.md 로 보관, 이 문서가 대체한다.

## 1. 문제와 실측

OTP 는 도착 좌표를 가장 가까운 길에 붙인다. 학교, 아파트, 공원처럼 큰 부지 가운데 좌표는 가장 가까운 길이 뒷골목이라 부지를 돌아 들어간다. 사례: 개봉역 → 경인중학교 운영 OTP 도보 1,034m, 네이버 665m. 주출입구 좌표로 주면 764m, 카카오(정문까지) 739m.

원천 데이터: 도로명주소 위치정보요약DB(juso.go.kr, 2026-11 전체분, 6,427,851행). 도로명주소마다 주출입구 좌표 1개(EPSG:5179). 후문은 없다.

실측(2026-12-21, 구현 노트 같은 날짜 절, 자료 scratchpad juso-match/):

| | 표본 1(역 20, 360곳) | 표본 2(다른 역 20, 360곳) |
|---|---|---|
| 도로명주소 매칭 | 335 (93%) | 333 (92.5%) |
| 역 → 장소 도보 쌍(직선 300~1,500m) | 235 | 225 |
| 주출입구로 100m 넘게 짧아짐 / 길어짐 | 55 / 23 | 51 / 23 |
| 길어진 쌍 중 카카오도 100m 넘게 길어짐 | 8 (판정 20) | 4 (판정 16) |

길어진 쌍은 대부분 아파트 단지(주소가 단지 정문 하나)와 주소를 이웃 단지에서 빌린 공원이었다. 그래서 규칙 ②:

- **분류에 아파트, 주거, 공원이 있으면 지금 좌표와 주출입구 중 도보가 짧은 쪽, 나머지는 주출입구**

| 규칙 ② | 표본 1(라벨로 판정) | 표본 2(category 로 판정, 홀드아웃) |
|---|---|---|
| 나쁜 쌍 막음 | 7/8 (놓침 부흥초) | 4/4 |
| 좋은 쌍 잘못 막음 | 1/12 (+85m) | 3/12 (카카오 차이 0~+45m) |
| 짧아진 쌍 잃음 | 0/55 | 0/51 |

기각: 규칙 ①(이름 불일치 + 건물군이면 유지) 표본 1 에서 3/8 막고 짧아진 쌍 4 잃음. v1 8방향 후보(93 OD 에서 7.0km 줄임, 경인중 795m)는 질의 수가 많고 원천이 OSM 길뿐이라 대체.

## 확정 결정 (사용자, 2026-12-21)

1. 검색 요청에 endAddress, endCategory 를 새로 받고 앱이 보낸다
2. 알림 소요시간 추정(저장된 일정)은 이번 범위에서 뺀다. 주소 저장은 다음 작업
3. 운영 DB 에 전국 전체분(약 640만 행)을 적재한다. 적재는 사용자가 실행

## 2. 방식

검색이 끝난 뒤(selectCandidates 뒤, toLegacy 앞) 각 일정의 **마지막 도보 구간**만 바꾼다. 검색 전에 도착 좌표를 바꾸지 않는다(아파트, 공원은 비교가 필요해 어차피 사후 단계가 있고, 방식을 하나로 둔다).

1. 요청에 `endAddress`(도로명주소 문자열)가 없거나 파싱 실패 → 아무것도 안 함(SKIPPED_NO_ADDRESS)
2. 주소 파싱(시도 옛 이름은 표로 바꿈: 광주, 광주광역시, 전남, 전라남도 → 전남광주통합특별시. 그 밖 줄임 서울, 경기 등은 접두 일치로 충분. VERIFY #10): 도로명 토큰(로, 길, 대로, 거리로 끝남), 선택 "지하", 본번[-부번]. 시도, 시군구 토큰은 일치 검사용
3. DB 조회 `juso_entrance` (road_nm, ug, bon, bu) 일치 + 시군구 이름 포함 + 시도 접두 일치. 여러 행이면 요청 좌표와 가장 가까운 1개. 요청 좌표에서 `maxEntranceMeters`(기본 400m) 넘게 떨어지면 버림(NO_ENTRANCE). 15m 안이면 바꿀 일 없음(NEAR)
4. 마지막 도보 구간의 시작점 A(하차 정류장 또는 출발점)마다 A → 주출입구 E 를 OTP 도보만(`directOnly`, `direct:[WALK]`)으로 한 번 묻는다. 같은 A 는 한 번만, A 들은 병렬
5. 판정:
   - `endCategory` 가 `/아파트|주거|공원/` 에 맞으면: E 쪽 도보 거리 < 원래 구간 거리 일 때만 바꿈(KEPT_SHORTER 아니면 REPLACED)
   - 아니면: 성공한 E 쪽 도보로 항상 바꿈(REPLACED)
6. 바꾼 구간: 경로선, 걷기 안내, 거리, 시간 = OTP 가 준 A → E 그대로. 일정 도착 시각, walkSeconds, 총 소요를 차이만큼 고친다. 경로선 끝에 원래 좌표로 가는 직선을 덧붙이지 않는다(LegGeometry 계약)
7. 실패(기한 초과, OTP 오류, DB 오류)면 원래 구간 그대로(fail-open)

### 시각, 검증 지표, 끝 좌표 (VERIFY #2 #3)
- 도보 질의 `when` = 같은 A 를 쓰는 일정 중 가장 이른 원래 마지막 구간 boardAt(도보 시간은 시각과 무관). 결과 하나를 여러 일정이 같이 써도 일정마다 boardAt 은 원래 값, alightAt = boardAt + OTP 도보 시간(OTP 의 절대 시각을 복사하지 않는다)
- `apply` 는 `Applied(RoutingResult result, boolean anyReplaced)` 를 돌려준다. anyReplaced 면 `pointSnap.recordVerification` 의 도착 쪽 검사를 건너뛴다(끝점이 E 라 mismatch 가 거짓으로 오르기 때문, RouteSearchService.java:240-245, SearchPointSnapService.java:172-187). 시그니처에 `boolean skipDestination` 추가
- WalkCoordResolver.fillWalkEndpoints 가 마지막 도보 구간 끝 좌표를 요청 좌표로 덮는다(WalkCoordResolver.java:81, :177). 화면 도착 이름, 좌표는 원래 장소 그대로 두고 경로선만 E 에서 끝난다. 여정 도착 판정이 무엇을 쓰는지는 작업 순서 0 에서 확인

### 적용하지 않는 경우
- 플래그 꺼짐(기본)
- 도착이 역 스냅된 경우(point-snap STATION_AREA, 또는 어댑터가 역 위치로 보낸 질의). 어댑터의 역 스냅 판단(OtpRoutingAdapter.java:140-154 `Endpoints.usesStation`)은 지금 밖으로 안 나오므로 `RoutingResult` 에 `boolean destinationStationSnapped` 를 싣는다(VERIFY #1)
- `endCategory` 가 `/지하철|전철|기차역|철도역/` 에 맞는 경우(역 건물 주출입구로 그리지 않는다)
- 마지막 구간이 도보가 아니거나 `minLegMeters`(기본 100m) 미만
- 재탐색(RemainingRouteSearchService)은 원래 좌표로 다시 찾는다. 출발 땐 정문, 재탐색 뒤엔 뒷길이 될 수 있다. 이번 범위 밖, 다음 작업
- 알림 소요시간 추정(RouteSearchTravelTimeEstimator)은 endAddress 를 안 넘기므로 이번엔 그대로(SKIPPED_NO_ADDRESS). 저장된 일정에 주소를 싣는 건 다음 작업

## 3. 데이터

### V82 `juso_entrance` (src/main/resources/db/migration/V82__create_juso_entrance.sql)
```sql
CREATE TABLE juso_entrance (
  road_code  varchar(12) NOT NULL,   -- 도로명코드
  ug         boolean     NOT NULL,   -- 지하 여부
  bon        integer     NOT NULL,
  bu         integer     NOT NULL,
  bjd        varchar(10) NOT NULL,   -- 법정동코드(PK 일부: 같은 도로명코드+번호가 법정동별로 9건 겹침)
  sido       varchar(20) NOT NULL,
  sgg_nm     varchar(40),
  road_nm    varchar(80) NOT NULL,
  bld_nm     varchar(200),
  grp        boolean     NOT NULL,   -- 건물군
  geom       geometry(Point, 4326) NOT NULL,
  PRIMARY KEY (road_code, ug, bon, bu, bjd)
);
CREATE INDEX juso_entrance_name ON juso_entrance (road_nm, bon, bu);
CREATE TABLE juso_entrance_source (id smallint PRIMARY KEY DEFAULT 1, file_name text, base_month varchar(6), row_count bigint, loaded_at timestamptz);
```
좌표 없는 행(전국 14,595)은 넣지 않는다. 지하여부 원값 0 6,426,047, 1 1,752, 3 52 → `ug = (원값 = '1')`(VERIFY #5). 세종 27,943행은 sgg_nm 이 비어 있다 → 조회 때 빈 sgg_nm 은 시군구 검사를 통과(VERIFY #6). 플랜 스키마 그대로 로컬 실측 본체 911MB + 인덱스 812MB = 1,723MB. GiST 는 두지 않는다(주소로만 찾는다).

### 적재 도구 tools/dest-access/load_juso_entrance.sh
- 입력: 전체분 디렉터리(16개 txt) 또는 변동분 파일. CP949, CRLF, `|` 구분 18열
- `iconv -f CP949 -t UTF-8 | tr -d '\r'` → UNLOGGED 스테이징에 COPY(`format csv, delimiter '|', quote E'\x01'`) → 한 트랜잭션에서 ST_Transform(5179→4326) INSERT
- 스테이징은 필요한 열만 남긴 UNLOGGED 테이블, 트랜잭션 뒤 DROP
- 전체분: TRUNCATE + INSERT. 커밋 전까지 옛 파일, 새 테이블, 스테이징, WAL 이 함께 있어 최대 약 7G 를 쓴다. 시작 전 df 여유 8G 미만이면 스크립트가 멈춘다(운영 여유는 2026-12-21 11G). 변동분: 이동사유 31 생성 INSERT, 34 변동 UPSERT, 63 삭제 DELETE
- osm snap 적재 도구(tools/search-point-snap/load_osm_snap_data.sh)와 같은 모양: `PSQL` 환경 변수, V82 없으면 실패, 마지막에 juso_entrance_source upsert
- 운영 적재는 사용자가 실행(스크립트 머리 주석에 명령 예시)

## 4. 변경 파일

| 파일 | 변경 |
|---|---|
| `application/route/dto/RouteSearchRequest.java` | 선택 필드 `String endAddress, String endCategory` 끝에 추가. 기존 6, 7인자 생성자와 지금의 8인자 생성자를 보조 생성자로 남김(null) |
| `infrastructure/adapter/in/api/route/search/RouteSearchController.java` | 고칠 것 없음(`@Valid RouteSearchRequest` 로 통째 바인딩, :50). RouteSearchControllerBindingTest 에 새 파라미터 바인딩 테스트 추가 |
| `application/route/port/out/EntranceLookupPort.java`(신규) | `Optional<Entrance> find(RoadAddress addr, double nearLat, double nearLon, Duration timeout)`. `record Entrance(double lat, double lon, String bldNm, boolean group)` |
| `application/route/service/RoadAddressParser.java`(신규) | `Optional<RoadAddress> parse(String)`. `record RoadAddress(String sido, String sgg, String roadNm, boolean underground, int bon, int bu)` |
| `infrastructure/adapter/out/persistence/route/PostgisEntranceLookupAdapter.java`(신규) | 3장 테이블 조회. PostgisSearchPointSnapAdapter.java:141 의 private withTimeout 을 같은 패키지 작은 헬퍼(`StatementTimeouts`)로 뽑아 두 어댑터가 쓴다 |
| `application/route/routing/RoutingResult.java` | `boolean destinationStationSnapped` 추가(VERIFY #8): ① 기존 9인자 보조 생성자 유지(false), ② `withItineraries`(RoutingResult.java:39-42)가 이 필드를 넘김, ③ `withDestinationStationSnapped(boolean)` 추가. 결과는 OtpPlanConnectionMapper 가 만들므로 OtpRoutingAdapter 가 매핑 뒤 Endpoints.usesStation 도착 쪽으로 덧씌움 |
| `application/route/service/SearchPointSnapService.java` | `recordVerification(snap, mapped, boolean skipDestination)` |
| `application/route/routing/WalkLegPort.java`(신규) | `Optional<RoutingLeg> walk(double fromLat, double fromLon, @Nullable String fromStopId, double toLat, double toLon, RoutingDeadline deadline)` |
| `infrastructure/adapter/out/api/otp/OtpWalkLegAdapter.java`(신규) + `resources/otp/walkLeg.graphql` | 도보만 planConnection. 응답 첫 일정 첫 구간을 OtpPlanConnectionMapper 의 구간 변환으로 매핑. 시간 초과 분류는 OtpRoutingAdapter.sendOnce 와 같게 |
| `application/route/service/DestinationAccessService.java`(신규) | 2장 1~7. 전용 작은 풀(SearchPointSnapService 와 같은 모양), 전체 기한, 지표 |
| `application/route/config/DestinationAccessProperties.java`(신규) | `routing.dest-access.*`: enabled=false, max-entrance-meters=400, near-meters=15, min-leg-meters=100, category-compare-pattern="아파트\|주거\|공원", timeout-ms=300, pool-size=8, queue-capacity=64 |
| `application/route/service/RouteSearchService.java` | runOtpSearch(RouteSearchService.java:240-245): `Applied a = destinationAccess.apply(selectCandidates(...), request, snap, deadline)` → `toLegacy(a.result())` → `pointSnap.recordVerification(snap, mapped, a.anyReplaced())` |
| `src/main/resources/application.yaml` | `routing.dest-access` 블록(routing: 아래, point-snap 옆 application.yaml:95) |
| `compose.prod.yaml` | `ROUTING_DEST_ACCESS_ENABLED: "false"` (compose.prod.yaml:25 옆 공통 앵커) |
| V82 마이그레이션, tools/dest-access/load_juso_entrance.sh, 테스트 픽스처 | 3장 |
| 앱(nextroute-mobile, 별도 PR) | `fetchRouteSearch` 의 destination 에 address, category 를 받아 endAddress, endCategory 로 보냄(src/features/transit/transit-api.ts:262~283). Place 에는 이미 address(roadAddress 우선), category 가 있다(place-search-api.ts:31~40). 지도 길게 누름, 현재 위치 같은 장소 아닌 도착은 안 보냄 |

## 5. 작업 순서

- [ ] 0. 여정 도착 판정이 마지막 구간 끝 좌표와 경로선 끝점 중 무엇을 쓰는지 따라가 노트에 적는다. 경로선 끝을 쓰면 판정 반경에 E 와 원래 좌표 둘 다 넣는 단계를 5 에 추가
- [ ] 1. V82 + 적재 도구 + 로컬 적재(st-pg 새 DB, 전체분) → `select count(*) from juso_entrance` 6,413,256 근처
- [ ] 2. RoadAddressParser + 단위 테스트(아래 합격 기준 3) — 1 과 무관, 병렬 가능
- [ ] 3. EntranceLookupPort + PostgisEntranceLookupAdapter + IT(Testcontainers, V82 실제 마이그레이션, 픽스처 행) — 1 뒤
- [ ] 4. WalkLegPort + OtpWalkLegAdapter + 매퍼 단위 테스트(픽스처 JSON: 도보 응답 1, 오류, 빈 일정)
- [ ] 5. DestinationAccessService + 단위 테스트(가짜 포트) — 2, 3, 4 뒤
- [ ] 6. RouteSearchRequest 필드 + 컨트롤러 바인딩 테스트 + RouteSearchService 배선 + 플래그 끈 회귀 — 5 뒤
- [ ] 7. 지표: `route.search.dest_access{result=REPLACED|KEPT_SHORTER|NEAR|NO_ENTRANCE|SKIPPED_NO_ADDRESS|SKIPPED|TIMEOUT|ERROR}`(SKIPPED = 적용하지 않는 경우: 역 스냅, 역 분류, 비도보, 짧은 구간), `route.search.dest_access.delta_meters`(바꾼 구간 거리 차 분포), `route.search.dest_access.latency`
- [ ] 8. 로컬: `./gradlew compileJava test --tests '*DestinationAccess*' --tests '*RoadAddressParser*' --tests '*EntranceLookup*' --tests '*OtpWalkLeg*' --tests '*RouteSearchService*'`
- [ ] 9. 운영 이미지 로컬 기동 + 운영 OTP 터널(localhost:18080) + 로컬 juso DB 로 대조(합격 기준 8, 9)
- [ ] 10. 앱 PR(4장 마지막 줄)

## 6. 배포

1. 코드 배포(플래그 꺼짐, V82 는 Flyway 가 기동 때 적용)
2. 사용자가 운영 DB 에 전체분 적재(tools/dest-access/load_juso_entrance.sh). 디스크 여유 11G(2026-12-21 df), 적재 전후 df 기록
3. 운영 env `ROUTING_DEST_ACCESS_ENABLED=true`(api, worker) → force-recreate → 컨테이너 env 로 실효값, 첫 로그와 지표 확인
4. 앱 배포 뒤부터 endAddress 가 실림. 그 전엔 지표가 SKIPPED_NO_ADDRESS 만 쌓이는 게 정상
5. 매달 변동분 적재(사용자 실행). 롤백: 플래그 끔

## 가정

| 가정 | 근거 |
|---|---|
| 검색 결과는 selectCandidates 뒤 toLegacy 로 바뀐다 | RouteSearchService.java:241 (origin/main 22372a74 이후, 2026-12-21 git show) |
| 검색 요청에는 도착 좌표와 이름만 있고 주소, 분류가 없다 | RouteSearchRequest.java (origin/main) |
| 앱 Place 에 address(roadAddress 우선), category 가 있다 | nextroute-mobile src/features/transit/place-search-api.ts:31~40 |
| 앱은 검색 요청에 endName, endX, endY 만 보낸다 | nextroute-mobile src/features/transit/transit-api.ts:274~281 |
| 알림 추정은 6인자 생성자로 요청을 만든다(주소 없음) | RouteSearchTravelTimeEstimator.java:46 |
| 위치정보요약DB 전체분은 CP949, CRLF, `|` 18열, 좌표 EPSG:5179, PK 에 법정동코드 포함 | 2026-12-21 로컬 적재(구현 노트 확정 절) |
| 운영 마지막 마이그레이션은 V81 | git ls-tree origin/main db/migration |
| PostgisSearchPointSnapAdapter 에 statement_timeout 헬퍼가 있다 | PostgisSearchPointSnapAdapter.java:18 javadoc |
| OTP 도보만 질의는 planConnection directOnly 로 되고 한 번 약 10ms | 2026-12-14, 2026-12-21 운영 OTP 직접 실행(460 OD) |
| 구간 경로선은 직선으로 잇지 않는다 | LegGeometry.java javadoc |
| 운영 디스크 여유 11G | 2026-12-21 ssh vps df -h / |
| juso_entrance 크기 약 1.7G | 검증자가 플랜 스키마로 로컬 적재해 잼: 911MB + 인덱스 812MB = 1,723MB(VERIFY 가정 표) |
| 어댑터 역 스냅 판단은 RoutingResult 에 없다 | OtpRoutingAdapter.java:140-154, RoutingResult.java:14-24 |
| 마지막 도보 끝 좌표는 요청 좌표로 덮인다 | WalkCoordResolver.java:81, :177 |
| 여정 도착 판정이 끝 좌표와 경로선 중 무엇을 쓰는지 | 미확인: 작업 순서 0 |
| 앱에서 address 가 도로명주소가 아닐 수 있다(지번만 있는 장소) | place-search-api.ts:33 fallback. 지번이면 파서가 실패해 SKIPPED_NO_ADDRESS |
| 재탐색(RemainingRouteSearchService)은 runOtpSearch 를 타지 않는다 | RemainingRouteSearchService.java:173-196 이 포트를 직접 부름, RouteSearchService.java:212-213 주석 |

## 합격 기준

1. 플래그 꺼짐에서 `./gradlew test --tests '*RouteSearchService*'` 기존 테스트 전부 통과, DestinationAccessService 의 포트 호출 0(단위 테스트)
2. `./gradlew test --tests '*DestinationAccess*' --tests '*RoadAddressParser*' --tests '*EntranceLookup*' --tests '*OtpWalkLeg*'` 통과
3. 파서 단위 테스트: "서울특별시 구로구 경인로 301" → (서울특별시, 구로구, 경인로, false, 301, 0), "부산 해운대구 해운대로 지하 626" → ug true, "경기 성남시 분당구 야탑로 81-2" → bon 81 bu 2, 지번 "구로동 123-4" → empty, "서울 마포구 양화로 165 상진빌딩 13층" → 양화로 165, "광주 서구 금부로 97 1층 (금호동)" → 시도 전남광주통합특별시, 금부로 97, "주소 정보 없음" → empty, "세종특별자치시 한누리대로 2130" → sgg 빈 값으로 성공
4. 서비스 단위 테스트(학교): 원래 구간 1,034m, E 쪽 도보 764m → 바뀐 구간 764m, 일정 도착 시각과 walkSeconds 가 OTP 도보 시간 차만큼 줄어듦, 경로선 마지막 점 = E
5. 서비스 단위 테스트(학교, 길어짐): 원래 469m, E 쪽 514m → 바꿈(REPLACED, delta +45)
6. 서비스 단위 테스트(아파트, 공원): endCategory "주택>아파트", 원래 701m, E 쪽 1,155m → 그대로(KEPT_SHORTER). 원래 1,000m, E 쪽 800m → 바꿈
7. 서비스 단위 테스트: endAddress 없음 → DB, OTP 호출 0. 역 스냅 도착 → 호출 0. 마지막 구간 90m → 그대로. 주출입구 450m 떨어짐 → NO_ENTRANCE. 기한 300ms 초과 → 원래 결과와 같은 구간, 지표 TIMEOUT 1. 일정 10개가 하차 정류장 2곳 → OTP 도보 질의 2회. 같은 A 를 쓰는 일정 2개의 원래 boardAt 이 다르면(08:10, 08:25) 바뀐 구간의 boardAt 이 각자 유지되고 alightAt = boardAt + OTP 도보 시간. endCategory "교통,수송>지하철,전철" → 호출 0. RoutingResult.destinationStationSnapped=true → 호출 0. RouteSearchService 를 거치는 테스트: 가짜 OTP 포트가 snapped=true 결과를 주고 보충 검색(withItineraries)을 거쳐도 DestinationAccess 포트 호출 0. REPLACED 가 있으면 recordVerification 이 skipDestination=true 로 불림
8. IT: 세종(sgg_nm 빈 값) 픽스처 주소가 시군구 없이 맞음. "광주 서구 금부로 97" 이 전남광주통합특별시 픽스처 행에 맞음. V82 픽스처로 (경인로, 301) 조회 → 37.497587, 126.853919 ±1e-5. 같은 도로명+번호가 법정동 2개에 있으면 요청 좌표와 가까운 행
9. 운영 이미지 로컬 기동(운영 OTP 터널, 로컬 juso DB, 플래그 켬): `/api/route/search?...&endName=경인중학교&endAddress=서울특별시 구로구 경인로 301&endCategory=교육,학문>중학교` 개봉역 출발 도보만 일정 도보 거리 ≤ 800m(지금 1,034m)
10. 같은 환경에서 노원역 → 원터근린공원(endCategory "여행,명소>근린공원") 도보 거리가 플래그 끈 값과 같음(지금 701m, 주출입구 1,155m)
11. 같은 환경 대중교통 5 OD 를 플래그 끔, 켬 각각 OD 마다 5회(데우기 1회 뒤) 호출, 켬의 응답 시간 p95 - 끔의 p95 ≤ 100ms
12. 배포 후(앱 전): 컨테이너 env ROUTING_DEST_ACCESS_ENABLED=true(api, worker), `select count(*) from juso_entrance` > 6,000,000, 첫 1시간 지표 ERROR 0
13. 앱 배포 후: 첫 1일 지표 REPLACED > 0, TIMEOUT 비율 < 5%, ERROR 0
