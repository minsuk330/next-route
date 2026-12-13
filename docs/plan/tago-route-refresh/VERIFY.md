# VERIFY — tago-route-refresh

## verify-spec 1차 (2026-12-14, 검증자 Opus, 기준 origin/main 0a2f2417)

### 지적 (원문 요약 없이 옮김)
1 | major | 실행함 | apply_gbis_routes.py:442-490 (choose_span) | "기존 choose_span 은 연장된 노선의 새 끝을 못 담는다" 틀림. 부산 GPS 정답 4노선(122, 124, 161, 사상구6)은 옛 운행이 왕복이고 첫/끝 id 가 TAGO 목록 처음/끝에 있어 지금 함수로 전체 목록 선택: BSB5200122000 span (0,80,'id'), 124 (0,108), 161 (0,115), 사상구6 (0,125). 첨단2 는 첫 운행 9정류장 구간 운행 span None. 왕복은 끝 = 기점이라 synthesize_times 가 첫 출발, 끝 도착, 공유 정류장 시각을 다 살림. 결정 A 이유("끝 도착 모름")는 비왕복 연장에만 해당 | 고칠 방향: 가정 수정, synthesize_by_speed 는 비왕복이고 새 끝 ≠ 옛 끝인 운행에만, 사용자 재확인, 왕복/비왕복 수 집계
2 | major | 실행함 | PLAN 시각 | 속도 정의가 초/미터(역수), 옛 시간에 이미 정차 10초 포함인데 또 더함(부산 122 첫 운행 124정류장 중 120곳 정차 10초, 05:00:00~09:43:55, shape_dist 82,630m, 정차 약 7% 이중) | 속도 = 옛 선 길이 / (시간 - 정차 합), 식을 테스트에 고정
3 | major | 경로를 끝까지 따라감 | apply_gbis_routes.py:24, :81, :666 | "다른 노선 바이트 그대로" 틀림. 공유 정류장도 100m 이하면 TAGO 좌표로 이동. 부산 4노선 정류장 458 중 340 을 다른 노선도 씀. 합격 기준 2 가 stops.txt 를 안 봄 | tago 에서 공유 정류장 이동 0, 또는 목표 문장 수정 + 기준 2 에 stops 추가. REFRESH_NAMES 결정
4 | minor | 실행함 | 합격 기준 1 | main 에서 이미 runner 테스트 2개 실패(206 tests, failures=2, test_apply_route_colors.SubwayTable) | 기존 무관 라벨
5 | minor | 경로를 끝까지 따라감 | build_otp_graph.sh:152-153, :159, :218-220 | --from-zip 단계 옵션 조건에 --tago-refresh 없음, 출력 접미사 없으면 refusing to package | 6단계에 추가. "2k 앞" 은 --from-zip 실행에선 의미 없음
6 | minor | 줄만 가리킴 | PLAN 실패, 롤백 / reference-vps-deploy | 교체는 compose 5곳 + override 1곳 + api, worker, worker2 재기동, coverage-index 는 api 가 읽음(GeometryQuality.java:9). 롤백이 graph.obj, OTP_IMAGE 만 말함 | 롤백 절차 보강
7 | minor | 실행함 | apply_gbis_routes.py:515 | tago ROUTE_RE 그룹 1개 → m.group(2) IndexError 재현 | 빈 두 번째 그룹 또는 m.groups()

### 가정 표 중 확인됨 아닌 줄
- provider 별 configure, 다른 노선 바이트 그대로 | 틀림(일부) | 공유 정류장 100m 이하 이동(:666)
- choose_span 은 연장을 못 담음 | 틀림 | 왕복 4노선 전체 목록 선택
- 응답 필드 | 확인됨(필드 이름) | RegionalBusRouteSourceAdapter.java:194-205. 모든 도시 updowncd 채움은 확인 못 함
- 운영 jar, OSM, 옵션 재현 | 확인 못 함 | OTP_JAR_SHA256, 운영 zip sha(로컬 df71761f…c5469) 운영 대조, 경고 기준선 없음

### 확인 못 함
- 합격 기준 4: GPS 자료가 세션 scratchpad 에만 있음, 보존 위치 필요
- 합격 기준 6: 운영 빌드 경고 기준선 없음
- 합격 기준 3: 일부 운행만 shapeOnly 이면 "정확히 같음" 깨질 수 있음, 노선 단위 정의 필요
- TAGO 일일 한도, 운영 접근 항목: 금지 범위

verify-spec: FAIL

### codex
codex:rescue 호출 실패: 기본 모델(gpt-6.2-sol)이 ChatGPT 계정 Codex 에서 지원 안 됨(400 model_not_found). 검증 안 됨.

### 처리
1 | 고침(사용자 결정 12-14: 왕복은 기존 synthesize_times, 비왕복만 속도) — 집계(운영 zip, 171노선): 운행 2,416 중 왕복 1,471, 비왕복 945. 노선 단위 전부 왕복 72, 전부 비왕복 89, 섞임 10
2 | 고침 — 속도 = 옛 선 길이 / (시간 - 정차 합), 시각 식 명시, 테스트 고정
3 | 고침 — tago 는 공유 정류장 이동 0, REFRESH_NAMES False, 목표 문장과 합격 기준 2 에 stops 포함
4 | 고침 — 합격 기준 1 에 기존 무관 2개 명시
5 | 고침 — 6단계 설명에 152-153 조건, -tagofix 접미사, --from-zip 위치 설명
6 | 고침 — 롤백 절차 보강
7 | 고침 — ROUTE_RE 그룹 2개
확인 못 함 — GPS 자료 보존(작업 1단계), 기준선 빌드(8a 단계), 기준 3 노선 단위로 고침

## verify-spec 2차 (같은 검증자 재개)
지적 1, 2, 4, 5, 6, 7 닫힘, 3 부분, 확인 못 함 3개 닫힘.
8 | major | 실행함 | apply_gbis_routes.py:666 | SHARED_STOP_MOVE_M = 0 이어도 move == 0 인 공유 정류장은 f"{lat:.6f}" 로 다시 써져 바이트 바뀜(TAGO 전 노선 rows 764000 same coord 37931 same coord but string changes 9975) | 공유 정류장 건너뛰기 + 테스트
A | minor | ROUTE_RE 백슬래시 두 개
B | minor | 속도 분모 ≤ 0 미정의
C | minor | :159 는 접미사 위치 아님, 161-217 블록 끝
D | minor | 8 빌드도 --calendar-end 같게
E | minor | ## 배경 시각 문장 옛 결정
확인 못 함: 171노선 운행 집계 재계산(목록 TSV 없음)
verify-spec: FAIL

### 처리 (2차)
8 고침 — tago 는 other_stops 건너뜀, 테스트 추가
A~E 고침
확인 못 함 — 집계는 scratchpad tago/detect/loopcount.py(pos.json farNew>=10, TSB/CNB/MYB 제외) 로 산출, 구현 2단계 TSV 생성 후 다시 셈

## verify-spec 3차 (같은 검증자 재개)
3, 8, A~E 닫힘. 집계 loopcount.py 재실행 일치(171, 2,416 = 왕복 1,471 + 비왕복 945, 노선 72/89/10).
참고: loopcount.py 거리 근사가 _to_m 과 달라 300m 언저리 분류 몇 개 다를 수 있음 → 구현 보고서 실제 분류 수를 노트에. jar, OSM 재현 가정은 8a 에서 드러남.
verify-spec: PASS

## verify-code 1차 (HEAD 5a1a58e7, Opus 검증자)

### 지적
1 | major | 실행함 | apply_gbis_routes.py:610-611 | 왕복 운행은 choose_span 이 옛 첫/끝 id 사이만 골라, TAGO 목록이 양 끝 밖으로 늘어난 노선은 연장 구간을 소리 없이 잃음. PLAN:25 loopPartial 보고 미구현. 재현 probe_kub.py: `n 44 old 34 is_loop True oldFirstIdx 5 oldLastIdx 38 / span (5, 38, 'id')`. 다시 감지 시 남는 KUB 10개가 전부 covered = list - 10 꼴 | 목록 전체를 고르고 시각은 속도식, 적어도 loopPartial 보고
2 | major | 실행함 | apply_gbis_routes.py:843-858, check_stop_shape_distance.py:34, build_otp_graph.sh:435 | 목록 노선만 쓰는 정류장은 other_stops 밖이라, 그대로 둔 운행(shapeOnlyOffLine, stopOffLine, noGbis, unknownStop)의 정류장이 TAGO 좌표로 이동, 옛 shape 에서 150m 넘게 떨어져 OTP 가 선을 버림. 검사 도구는 tago_ shape 만 봐서 못 잡음. 재현: `T2 stop->old2 shape residual m [0, 199, 0] / check exit 0`. 실데이터에선 새로 넘은 운행 0건 | 그대로 둔 목록 운행의 정류장 고정 + 검사가 목록 노선의 모든 운행을 보게
3 | minor | 실행함 | apply_gbis_routes.py:816, :874-876 | 이미 tagofix 된 feed 에 다시 적용하면 같은 이름 shape 에 옛 행이 남고 새 행이 덧붙어 shape_pt_sequence 중복 | shape id 에 내용 해시

### 합격 기준 표 (DONE 아닌 줄)
3 | PARTIAL | 다시 감지 54개 중 27개는 전부 rewritten. 18개는 목록 덮은 비율 0.57~0.93(지적 1 때문)
5 | PARTIAL | 노트 "기준 5"는 check_stop_shape_distance 결과. coverage-index degraded 0, missing 0 이지만 노트 기록, 커밋 없음
6 | MISSING | graph.obj 없음, 8a 기준선 빌드 기록 없음
7 | MISSING | 로컬 OTP 확인 기록 없음
8 | MISSING | 교체 뒤 항목
참고: 기준 1 은 220 tests, failures=2(SubwayTable, 기존 무관). 노트 217 과 다름

### 경계 표 MISSING
왕복 시각 유지, make_tago_lines.feed_patterns, shapeOnlyOffLine 가드, check --fail-over 빌드 중단, configure("tago") 목록 없음 ValueError, TAGO_REFRESH/TAGO_OSM 기본값(셸), detect 군 단위 제외

### 계획과 다른 것
정류장 원천 DB 덤프(노트 기록), GPS 수집, 비교, watch 스크립트 추가(계획은 정기 감지 범위 밖), 가드 2개와 검사 도구 추가, 옵션 --tago-refresh DIR 하나, 목록 경로 config/otp-national/tago-refresh/routes.tsv, GPS 자료 저장소 사본 없음

### 확인 못 함
tagofix zip 이 HEAD 코드로 만들어졌는지(보고서 01:35, 커밋 01:40:49, zip 01:41), 그래프 빌드 경고와 운영 확인, tago_route_watch.sh(VPS 필요)

verify-code: FAIL 5a1a58e71ed51462c3ceaaf9caef40d945d078f9

### 처리 (1차)
1 고침 — choose_span_tago: 왕복인데 고른 구간이 목록 전체가 아니고 TAGO 목록 자체가 닫힌 고리(첫/끝 LOOP_M 이내)면 전체 목록을 "loopExtended" 로 고르고 시각은 속도식. 노선별 loopExtended 수 보고. probe_kub.py → `span (0, 43, 'loopExtended')`. 테스트 test_round_trip_whose_loop_grew_runs_the_whole_loop
2 고침 — tago 는 다시 쓰기 결정 뒤 "그대로 둔 목록 운행이 쓰는 정류장"까지 frozen 으로 고정. 고정 때문에 새 선에서 150m 넘게 떨어지는 다시 쓴 운행은 되돌림(stopOffLineFrozen), 안정될 때까지 반복. 정류장 좌표 표(station_votes)는 최종 다시 쓴 운행에서만 모음. check_stop_shape_distance 에 --routes(목록 노선의 모든 운행), --baseline(입력 feed 에서 이미 넘던 운행 제외) 추가, 빌드 2l 이 둘 다 씀. repro_moved_stop_same_route.py → `residual [0, 0, 0]`. 테스트 test_stop_of_a_kept_trip_is_frozen..., CheckStopShapeTest
3 고침 — tago shape id 에 선 좌표 sha1 8자리. 같은 id 가 feed 에 이미 있으면 새 행을 쓰지 않고 그 shape 를 재사용(사용자 수 보정). 테스트 test_rerun_on_refreshed_feed_does_not_duplicate_shape_rows
경계 MISSING 보강 — shapeOnlyOffLine, configure ValueError, detect 군 단위 제외(flag 함수로 분리), feed_patterns, --fail-over 종료 코드 테스트 추가. 왕복 시각 유지는 기존 TagoEndToEnd 의 loop 경로가 synthesize_times 를 탐. 셸 기본값은 테스트 없음(기각: 셸, bash -n 과 빌드 로그로 확인)
계획과 다른 것 — GPS 자료 사본 data/tago-gps-20261213/(pos.jsonl.gz, routes.json, gps-compare.json) 추가. 나머지는 노트에 기록된 의도된 변경
확인 못 함(zip 과 HEAD 불일치) — 수정 커밋으로 빌드를 처음부터 다시 돌림(2l 포함)

## verify-code 2차 (같은 검증자 재개, HEAD 25fd3938)
1차 지적 1, 2, 3 닫힘. 경계 MISSING 닫힘(셸 기본값 기각 수용). GPS 사본 닫힘.
새로 깨지는 입력 없음: 운영 입력에 HEAD 처음부터 실행 → rewritten 2,025, stopOffLineFrozen 0, moved 145, check over 0(기준선 제외 100). loopExtended 208 운행/19 노선, 옛 운행이 고리 절반만 덮던 64 운행의 새 정류장은 옛 정류장에서 전부 100m 밖(DJB30300127 47/47, DJB30300053 14/14, YSB8003007000 16/16) → 실제 연장으로 보임, GPS 정답 없음
지적: minor 1 | 경로를 끝까지 따라감 | apply_gbis_routes.py 정류장 고정 반복문 | 되돌린 운행의 rr stopsAdded, stopsDropped, listStations 재계산 안 함(보고서만, 실데이터 0건)
합격 기준: 3 PARTIAL(flagged 54 → 39, 12개는 전부 rewritten, 덮은 비율 0.17~0.67, 일부만 있는 비왕복), 5 PARTIAL(빌드 gate 결과 대기), 6, 7, 8 MISSING(빌드 중, 교체 뒤)
확인 못 함: 빌드 산출물, loopExtended 노선 실제 경로(GPS 없음)

verify-code: FAIL 25fd3938bd2d5240c0890e38c3cdfe06768d6774

### 처리 (2차)
minor 고침(d925451b) — 고정 반복 뒤 남은 다시 쓴 운행으로 stopsAdded, stopsDropped 재계산. 보고서 칸만 바뀌고 GTFS 출력 같음
기준 3 PARTIAL 기각 — 남은 12개는 GTFS 에 노선 일부만 있는 비왕복 운행(사용자 결정: 늘리지 않음, 보고만)
기준 5~8 — 빌드와 교체 뒤 아래에 증거 덧붙임

## verify-code 3차 (같은 검증자 재개, HEAD bbce84dc)
지적: minor 1 | 실행함 | apply_gbis_routes.py synthesize_by_speed | 두 정류장이 새 선 같은 지점에 투영되면 뒤 도착 = 앞 출발, 0초 구간 166개(입력 0). DJB30300053 84, DJB30300150 38, USB195000231 24, GHB82 12, GJB9142 4. 빌드 HopZeroTime 0→24 와 같은 현상, 운행은 유지 | 연속 정류장 최소 시간 강제
합격 기준: 1 DONE, 2 DONE(이번 빌드 zip 바이트 동일 재확인), 3 PARTIAL(일부만 있는 노선 12개, 2차와 같음), 4 DONE, 5 DONE(SHAPE_OK=326103 degraded=0 missing=0, 2l over 0), 6 DONE(노선 25,546 같음, ShapeGeometryTooFar 476→476, 운행 단위 경고 증가는 목록 노선에서만), 7 PARTIAL(GTFS 수준 122 운행 17개 81정류장 확인, 로컬 OTP 조회는 보고 출력에 기댐), 8 DONE(보고 기준)
확인 못 함: 머지 커밋 92edb04b(fetch 안 함), 운영 수치(보고 출력 그대로)

verify-code: PASS bbce84dc6a133ad74de49ec49311abd2a50bd5d3

### 처리 (3차)
minor 고침(fix/tago-zero-hop) — tago 시각에 min_hop: 각 도착을 앞 출발 + 1초 이상으로, 뒤 정류장은 필요한 만큼만 밀림. 운영 입력에 다시 적용 → 0초 구간 166 → 0. 운영 그래프(…-tagofix)에는 아직 166곳 남음(OTP 운행 유지), 다음 재빌드 때 반영
기준 3 PARTIAL 기각 — 사용자 결정(일부만 있는 노선은 늘리지 않음)
기준 7 PARTIAL — 로컬 OTP(포트 18191) 조회 출력: 1:BR_TAGO_BSB5200122000 패턴 1개 81정류장, 장신대역→덕포마을 122 직행 34분. 운영 OTP 같은 결과
