# TAGO 지역 노선 변경 반영 (tago-route-refresh) — PLAN

티어 L: GTFS 파이프라인에 새 단계 + 새 입력(TAGO 캐시, pfaedle 선) + 그래프 재빌드·교체. 설계 대안(구간 고르기, 시각 계산) 논쟁 여지 있음.

## 배경 (실측, implementation_note.md 2026-12-13~14 항목)
- 운영 그래프 GTFS 는 2025-03 KTDB 기반. 사용자 원칙: GTFS 는 과거 데이터라 정답이 아님.
- TAGO 차량 GPS 83노선(12-13 21:16~00:17) 비교에서 부산 122, 161, 124, 사상구6, 대전 첨단2 는 실제 버스가 우리 선과 다른 길로 다님.
- 운영 DB regional_bus_route_stop(TAGO, 12-01 적재)과 GTFS 정류장 위치 비교: "지금 TAGO 정류장 중 우리 노선 어느 정류장과도 100m 넘게 먼 것(farNew) ≥ 10" 이면 변경. GPS 정답 5개 전부 걸림, GPS 잘 맞는 59개 0개 걸림. 전국 14,348 중 1,359 걸림, 군 단위(TSB, CNB, MYB) 1,188 제외하면 도시 171.
- 사용자 결정(12-14): 범위 = 도시 171(군 단위 제외), 시각 = 왕복 운행은 기존 시각 유지, 비왕복은 첫 출발 + 새 거리 / 기존 평균 속도, 반영 = 정기 재빌드와 따로 먼저.

## 목표
도시 171 노선의 정류장 순서와 선을 지금 TAGO 기준으로 바꾼 그래프를 만들어 운영에 올린다. 목록 밖 노선의 trips, stop_times, shapes, 그리고 목록 밖 노선이 쓰는 stops 행은 바이트 단위로 그대로(verify-spec 지적 3).

## 설계
기존 `runner/apply_gbis_routes.py` (경기 GBIS, 서울 공식 노선으로 정류장 순서와 선을 바꾸고 운행 시각을 살리는 도구, `--provider gbis|seoul`)에 `--provider tago` 를 더한다. 새로 필요한 건 셋:

1. **TAGO 캐시**: `runner/fetch_tago_routes.py` — 목록 TSV 의 노선마다 TAGO `BusRouteInfoInqireService/getRouteAcctoThrghSttnList` 를 받아 `<cache>/<routeId>.stations.json` 저장. 순차 호출, 호출 사이 1초 이상(12-13 실측: 동시 호출 4~5개에 HTTP 429, 운영과 같은 키 TAGO_BUS_API). 키는 env 에서 읽고 파일, 로그에 남기지 않음.
2. **TAGO 선**: TAGO 는 노선 폴리라인을 안 준다. `runner/make_tago_lines.py` — 캐시의 정류장 순서로 노선당 운행 1개(전체 왕복)짜리 임시 GTFS 를 만들고 pfaedle(이미지 digest 고정값, OSM `south-korea-260929-nojeju-osmfix.osm.pbf`, 설정은 이미지 기본값) 로 맞춘 선을 `<cache>/<routeId>.line.json` 으로 저장. 12-13 실험에서 같은 방식(노선 2개, 83개)이 운영 선을 재현함(78/82 동일).
3. **tago provider**: `configure("tago")` 에 ROUTE_RE=`^BR_TAGO_(<접두사>\w+)$`(목록에 있는 id 만), STOP_PREFIX=`BS_TAGO_`, SHAPE_TAG=`tago`, LOADER=`load_tago`. 정류장 id 규칙 `BS_TAGO_<nodeid>` 를 지켜 실시간 조회(TagoCityCodes, 도착 API)가 계속 맞게 한다. 새 정류장은 TAGO 좌표, 이름으로 stops.txt 에 추가.
   - 정규식은 그룹 2개를 가져야 한다: `apply_gbis_routes.py:515` 가 `(m.group(1), m.group(2))` 를 쓴다. tago ROUTE_RE 는 `^BR_TAGO_(<접두사>\w+?)(_[UD])?$` 꼴(verify-spec 지적 7).
   - 기존 정류장 이동: tago 에서는 목록 밖 노선이 쓰는 정류장(other_stops)을 비교 전에 건너뛴다(`if sid in other_stops: continue`, `:666` 앞). 임계값 0 으로는 안 됨: move == 0 이어도 `f"{lat:.6f}"` 로 다시 써서 `35.17519` → `35.175190` 처럼 바이트가 바뀜(TAGO 전 노선 9,975행, verify-spec 지적 8). 테스트: 공유 정류장, 같은 좌표, 다른 자릿수 → 행 바이트 그대로. 목록 노선만 쓰는 정류장은 기존 규칙대로 TAGO 좌표로. REFRESH_NAMES = False(지적 3).

### 구간 고르기 (tago 전용)
기존 `choose_span` 은 옛 운행의 첫/끝 정류장으로 구간을 잡는다. 왕복 운행은 첫/끝 id 가 TAGO 목록 처음/끝에 있어 이미 전체 목록을 고른다(부산 122, 124, 161, 사상구6 실행 확인, verify-spec 지적 1). 비왕복 연장 운행은 새 끝을 못 담는다. tago 는:
- 옛 운행이 왕복(첫≈끝, LOOP_M 300m) → 기존 `choose_span` 그대로(결과가 전체 목록이 아니면 보고서 loopPartial 로 기록).
- 비왕복이면 TAGO 상하행(`updowncd`, 회차점) 중 옛 정류장과 더 많이 겹치는 쪽의 전체.
- 단, 옛 운행이 고른 쪽 정류장 수의 50% 미만이면(구간 운행으로 봄) 기존 `choose_span` 그대로.
- 기존 SPAN_LENGTH_RATIO(2.5) 검사는 tago 에서도 유지 → 걸리면 정류장 유지, 선만 교체(shapeOnly) + 보고서에 기록. 사용자 결정(12-14): 우리 GTFS 에 노선 일부만 있는 경우(울주05 5 vs 52 등)는 이 shapeOnly 로 처리, 정류장 확장은 안 함

### 시각 (사용자 결정 A, 12-14 보정)
- **왕복 운행**: 기존 `synthesize_times` 그대로. 끝 정류장 = 기점이라 옛 끝 도착을 쓸 수 있고, 첫 출발, 끝 도착, 옛 정류장과 겹치는 곳의 시각을 살리고 그 사이만 거리 보간. 거절(None) → 정류장 유지 + 선만 교체, timeRejected. 사용자 결정(12-14): 왕복은 기존 시각 유지.
- **비왕복 운행**: 새 끝의 도착 시각을 모르므로 `synthesize_by_speed`:
  - 첫 정류장 출발 = 옛 운행 첫 출발.
  - 속도 v [m/s] = 옛 운행 선 길이(shape_dist, m) / (끝 도착 - 첫 출발 - 옛 운행의 정차 합). 정차 합 = 각 정류장 (출발 - 도착) 합(KTDB 는 대부분 10초, 부산 122 첫 운행 124정류장 중 120곳). 정차를 빼지 않으면 새 시각에 정차가 두 번 들어간다(verify-spec 지적 2). 기존 시각은 이미 버스 탑승시간 보정(busrt 적용본)이 들어간 값이라 보정을 다시 하지 않는다.
  - 새 정류장 k 의 도착 = 첫 출발 + (새 선 거리_k - 새 선 거리_0) / v + 10초 x (k - 1) (k ≥ 1), 출발 = 도착 + 10초(끝 정류장은 도착 = 출발). 이 식을 테스트에 고정한다.
  - 분모(끝 도착 - 첫 출발 - 정차 합) ≤ 0, 속도가 MAX_SPEED_MS(25m/s) 초과, 옛 선 길이 0 → 그 운행은 정류장 유지 + 선만 교체, 보고서 timeRejected.
  - timepoint: 첫 정류장 1, 나머지 0(add_seoul_routes.py 와 같은 표시). 왕복 운행은 기존 synthesize_times 의 표시 규칙 그대로.
- 171노선 운행 2,416 중 왕복 1,471, 비왕복 945(노선: 전부 왕복 72, 전부 비왕복 89, 섞임 10). 둘 다 테스트(왕복 = 첫/끝/겹친 시각 유지, 비왕복 = 속도 식)

### 파이프라인 위치
`build_otp_graph.sh` 에 `--tago-refresh <routes.tsv>` + `--tago-cache <dir>` 추가. 단계 2l: 2j(서울 신설) 뒤, 2k(pathways) 앞(처음부터 빌드할 때의 순서). 이번 빌드는 운영 그래프와 같은 zip(`--from-zip …-seoulbus-pathways.gtfs.zip`, 2k 가 이미 들어간 파일)에 2l 만 얹는다. calendar 는 그대로(20270115).
- `build_otp_graph.sh:152-153` 의 "--from-zip 은 다른 단계 옵션이 하나는 있어야 함" 조건에 TAGO_REFRESH 추가, 출력 이름 접미사 `-tagofix` 를 161-217행 블록(접미사 붙이는 곳) 끝, 218행 가드 앞에 추가(없으면 `:218-220` 에서 refusing to package 로 멈춤)(verify-spec 지적 5).

### 노선 목록
`config/otp-national/tago-route-refresh.tsv`: route_id, city_code, name, farNew, farGone, 근거(gps|stops). 만드는 도구 `runner/detect_tago_route_changes.py`(입력: TAGO 정류장 TSV + GTFS zip, 규칙 farNew ≥ 10, 군 단위 접두사 제외) — 정기 감지의 바탕이지만 정기 실행은 이 플랜 범위 밖.

## 작업 순서
- [ ] 1. 스크래치 clone, 브랜치 `feat/tago-route-refresh`(git branch X origin/main 후 switch). GPS 정답 자료를 세션 scratchpad 에서 `tools/transit-routing-benchmark/data/tago-gps-20261213/` 로 복사(pos.jsonl 90,762행, 83노선 목록, cmp.py, 필터 설명). 지금 위치: scratchpad `tago/pf83/`, VPS `/tmp/tago-col2/` — 재부팅 시 사라짐
- [ ] 2. `runner/detect_tago_route_changes.py` + 테스트(작은 픽스처: farNew 계산, 군 단위 제외). 운영 DB 덤프(`regional_bus_route_stop` provider=TAGO, 탭 구분, waypoint 제외)로 목록 생성 → tsv 커밋. 171 ± 차이는 노트에 이유
- [ ] 3. `runner/fetch_tago_routes.py` + 테스트(응답 파싱, 1건/빈 items/오류 코드). 목록으로 캐시 받기(VPS 에서 실행, 키는 env)
- [ ] 4. `runner/make_tago_lines.py` + 테스트(임시 GTFS 생성 부분). pfaedle 실행해 line.json 생성
- [ ] 5. `apply_gbis_routes.py` tago provider: load_tago, 구간 고르기, synthesize_by_speed, 보고서 항목. `test_apply_gbis_routes.py` 에 tago 케이스(연장 노선 끝까지 담김, 구간 운행은 기존 규칙, 속도 시각, 목록 밖 노선 바이트 동일)
- [ ] 6. build_otp_graph.sh 단계 2l + 옵션
- [ ] 7. 로컬 GTFS 빌드(--report-only 까지) → 합격 기준 1~5 확인
- [ ] 8a. 기준선: 같은 입력 zip 으로 2l 없이 그래프 빌드 1회(`--from-zip` 에 기존 단계 옵션 하나 필요하면 calendar-end 20270115 그대로), 경고 종류별 수 기록
- [ ] 8. 그래프 빌드(8a 와 같은 `--calendar-end 20270115` 를 줘서 두 빌드 차이가 2l 하나만 남게)(운영 jar `otp-h-only-9dbfb229-entrance-relink-avoid25.jar`, 운영과 같은 OTP_OSM, 패치 0001/0002 포함) → 합격 기준 6~7
- [ ] 9. verify-code(L: codex 1부 병행) → PR → 머지(사용자 승인)
- [ ] 10. 그래프 교체: 새벽 + 진행 여정 0 확인 후 **사용자가 실행**(분류기가 막음, reference-vps-deploy 절차). 교체 뒤 합격 기준 8

## 가정
- `apply_gbis_routes.py` 는 provider 별 configure 로 id 규칙, 로더를 바꾸고 나머지 노선은 바이트 그대로 복사한다 — origin/main docstring "Everything outside the Gyeonggi trips is copied byte for byte", configure() 확인
- `synthesize_times` 는 첫 출발, 끝 도착 고정 + 공유 정류장 시각 유지 + 거리 보간 — origin/main 함수 본문 확인
- ~~`choose_span` 은 옛 운행 첫/끝 정류장 기준 → 연장 구간을 못 담음~~ 틀림(verify-spec 지적 1): 왕복 운행은 첫/끝 id 가 TAGO 목록 처음/끝에 있어 이미 전체 목록을 고름(부산 122, 124, 161, 사상구6 실행 확인). 못 담는 건 비왕복 운행. 171노선 운행 2,416 중 왕복 1,471, 비왕복 945(노선: 전부 왕복 72, 전부 비왕복 89, 섞임 10)
- GTFS TAGO 정류장 id = `BS_TAGO_<TAGO nodeid>` — 12-13 비교에서 부산 사상구6 겹침 111/115 등으로 확인
- 운영 그래프 입력 zip 은 이미 버스 탑승시간 보정 적용본 — 파일 이름 `…-busrt-…`, 노트 4339행 빌드 명령
- TAGO getRouteAcctoThrghSttnList 응답에 gpslati, gpslong, nodeord, updowncd 있음 — 12-13 호출 응답(nodeid, nodenm, nodeord) 확인, updowncd 와 좌표 필드명은 미확인(DB 표 lat/lon, up_down 은 이 API 에서 적재했다고 project-regional-bus-route-catalog 메모)
- pfaedle 은 TAGO 정류장 순서 1운행 GTFS 로 선을 만든다 — 12-13 pf, pf83 실험 확인
- 운영 OTP jar, OSM, 빌드 옵션은 11-18 pathways3-avoid25 빌드와 같게 재현 가능 — 미확인(빌드 명령 노트에서 찾아 PLAN 7단계 전에 적기)

## 합격 기준
1. `python3 -m unittest discover -s runner -p 'test_*.py'` 에서 실패는 기존 무관 2개(`test_apply_route_colors.SubwayTable` 지하철 공식 색, origin/main 0a2f2417 에서 이미 실패: 206 tests, failures=2)뿐, 새 테스트 포함. 명령과 결과를 노트 ### 검증 에 커밋 해시와 함께
2. 새 GTFS 에서 목록 밖 노선의 trips, stop_times, shapes 행, 그리고 목록 밖 노선이 쓰는 stop_id 의 stops 행이 입력 zip 과 바이트 동일(스크립트로 비교, 차이 0)
3. 목록 노선에 detect 스크립트를 다시 돌려 farNew ≥ 10 인 노선 집합 ⊆ 보고서에서 "운행 하나라도 shapeOnly 또는 미적용" 인 노선 집합(노선 단위). 보고서에 노선마다 rewritten, shapeOnly, unchanged 운행 수를 적는다
4. GPS 정답 5노선(12-13 수집 pos.jsonl, 정차, 종점 제외 같은 필터)에서 새 선까지 p90 ≤ 30m (지금 운영 114~300m)
5. compute_shape_quality 게이트 통과(기존 thresholds), 실패 노선 수가 입력 대비 늘지 않음
6. OTP 그래프 빌드 exit 0, 8a 기준선 대비 노선 수 같음, 경고 수(HopSpeedSlow 등) 증가는 목록 노선 안에서만(빌드 로그 경고 줄의 route id 로 집계)
7. 로컬 OTP 로 부산 122 route(id).patterns.stops 수 = TAGO 목록(왕복 81, waypoint 제외) 이고, 부산 122 를 지나는 OD 1개 이상 경로 검색 성공
8. 교체 뒤 운영 OTP 에서 7 과 같은 확인 + api 첫 로그 ERROR 0 + 합성 호출기 실패 0(1시간)

## 실패, 롤백
- 단계 2l 이 노선 하나를 못 바꾸면 그 노선은 원래 그대로 + 보고서(빌드는 계속). 전체 실패는 빌드 중단.
- 그래프 교체 롤백: compose 5곳(graphVersion env, coverage-index 마운트 3곳, graph 마운트)과 observability override 1곳을 이전 값으로 원복 → otp 재생성(OTP_IMAGE 명시) → api, worker, worker2 force-recreate(api 는 coverage-index 를 읽음, `GeometryQuality.java:9`) → worker2 이미지 태그 확인. 교체 전 이전 그래프 디렉터리와 compose 사본 백업 확인(verify-spec 지적 6).

## 범위 밖
정기 감지 작업, 군 단위(TSB, CNB, MYB, 걸림 1,188), 경기, 서울, 제주(그래프에 없음), OTP 실시간(GTFS-RT), 운행 횟수, 첫차, 막차 변경.
- 노선 번호(id) 변경 짝짓기: 인천(ICB 339 중 325 가 지금 TAGO 에 같은 id 없음) 포함. 사용자 결정(12-14): 171 먼저, 다음 작업
- 폐선(GTFS 에만 있는 id 1,987)과 신설(TAGO 에만 있는 id 5,068) 반영

## 부산 2000 (사용자 결정 12-14: 선만 다시 맞춤)
- 목록 TSV 에 근거=shape_only 로 넣는다. tago provider 는 이 근거의 노선은 정류장, 시각을 건드리지 않고 make_tago_lines 로 만든 선으로 shape 만 교체(apply_gbis_routes 의 기존 shapeOnly 경로).
- 합격 기준 4 에 부산 2000 을 더한다(12-13 GPS, p90 ≤ 30m, 지금 운영 300m).
