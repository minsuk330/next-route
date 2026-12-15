# 종점 이어 붙이기 (tago-terminal-stub)

티어 M. 파일 2개(runner/apply_gbis_routes.py, runner/test_tago_refresh.py), 마이그레이션 없음, 운영 jar 변경 없음.

## 목표
TAGO 갱신(빌드 단계 2l)에서 종점 정류장 하나만 새 선에서 150m 넘게 떨어져 운행 전체가 옛 상태로 남는 경우를 살린다. 선 끝 너머에 있는 종점까지 선을 직선으로 이어 붙여(stub) 종점이 선 위에 오게 한다.

예: 울산 715(USB195000184). 지금은 종점 명촌차고지(USB999000148, 35.55245, 129.36080)가 pfaedle 선 끝(35.55175, 129.35890)에서 185m → 운행 24개 전부 unchanged(stopOffLine 186m), 옛 정류장과 옛 선 유지, 2026-12-15 GPS p90 300m. 바뀐 뒤: 선 끝에 차고지 좌표 한 점을 붙인 선으로 24개 운행이 rewritten, 차고지 정류장 잔차 0m.

## 배경 (실측, 2026-12-15)
- 남은 badP90 6노선: USB195000184(715), USB195000191(722), USB195000216(743), USB195000250(1715), USB196000435(523), CWB379001560(156). 6노선 다 12-14 갱신 목록에 있었고 운행 전부 unchanged stopOffLine(최대 185~186m). tago-refresh-report.json perRoute
- 울산 5: 종점 명촌차고지가 선 끝에서 185m. 차고지 안이 pfaedle 도로망에 없음. TAGO 좌표와 피드 좌표 차이 0m
- 창원 156: 종점 행암입구(CWB379002477 첫 정류장, CWB379002478 끝 정류장)는 다른 노선도 쓰는 정류장이라 피드 옛 좌표를 유지(other_stops). 옛 좌표가 TAGO 좌표에서 228m, 184m 떨어져 있고 새 선에서 111m, 185m. TAGO 좌표는 선에서 4m, 6m
- 같은 종점의 USB195000231(772)은 rewritten(선이 차고지에서 170m 지나감). 이번 변경 대상 아님
- 조사 스크립트: scratchpad badp90/probe.py, probe2.py (구현 노트 12-15 13:14 함정)

## 설계
### 어디서
`run()` 의 노선 캐시 채우는 곳(apply_gbis_routes.py:746~748) 바로 뒤, tago 모드(SKIP_SHARED_STOPS)일 때만 `g = extend_terminal_stubs(g, eff_first, eff_last)` 를 한 번 부른다. 노선 단위라 같은 노선의 모든 운행, 그 뒤의 stopOffLine 검사(:841~853), 얼림 반복 검사(:880~900), 모양 자르기(:857 g.line.cut)가 늘린 선을 그대로 쓴다.

### 실효 좌표
종점의 실효 좌표 = 피드에 그 정류장이 있고 other_stops 에 들면 stop_xy(옛 좌표, 갱신 뒤에도 그대로 남는 값), 아니면 TAGO 좌표(_to_m(y, x)). stopOffLine 검사(:845~847)와 같은 규칙.

### 조건 (끝마다 따로)
첫 정류장은 선 시작, 끝 정류장은 선 끝에 대해:
1. 실효 좌표의 원래 선 잔차가 OFF_LINE_M(150m) 초과. 150m 이하는 지금도 통과하므로 건드리지 않는다(다른 노선 모양 불변)
2. 잔차가 STUB_MAX_M(300m) 이하
3. 원래 선 위 가장 가까운 점이 해당 끝에서 STUB_END_M(30m) 안. 곧 종점이 선 끝 너머에 있을 때만. 선 중간 옆에 떨어진 종점은 안 붙인다(그건 선이 틀린 것)
잔차와 발 위치는 Line.candidates 대신 모든 선분에 _project 해서 가장 가까운 점(전역 최근접)으로 잰다.

### 늘리기
- 새 latlon = [첫 실효 좌표(조건 맞을 때)] + 원래 latlon + [끝 실효 좌표(조건 맞을 때)]. 실효 좌표를 lat/lon 으로 되돌릴 수 있게 stop 행의 lat, lon 을 같이 들고 다닌다(stop_xy 는 미터 좌표뿐이라 stops_rows 에서 lat/lon 사전을 하나 더 만든다)
- Line 을 다시 만들고 station_meas, station_resid 를 다시 잰다. 측정 좌표는 TAGO 좌표, 단 늘린 끝의 종점은 실효 좌표로(그래야 종점 measure 가 stub 끝에 와서 cut 이 stub 을 포함한다). first_may_be_line_start=True 유지
- 보고서: rep["terminalStubs"] = {route_id: {"first": 잔차m 또는 없음, "last": 잔차m 또는 없음}}, rep["terminalStubSkipped"] = Counter(tooFar, notAtEnd)

### 하지 않는 것
- 선 중간 정류장, 300m 넘는 종점: 지금처럼 unchanged
- 공유 정류장 좌표를 TAGO 좌표로 옮기기(창원 156 은 옛 좌표로 이어진다. 별건)
- 2m(add_tago_routes.py)의 stopFarFromLine: 그대로
- 얼림 반복 중에 새로 얼려진 종점: 그때는 stub 을 다시 만들지 않고 지금처럼 되돌린다(stopOffLineFrozen). 보고서 수로 드러남

## 작업 순서
- [x] 1. 브랜치 feat/tago-terminal-stub (fresh origin/main). 플랜 파일 커밋 포함
- [x] 2. test_tago_refresh.py 에 TerminalStubTest 먼저(실패 확인). _feed, _src, _run, _read 도우미(:218~250) 재사용. 경우:
  a. 끝 종점이 선 끝 너머 185m → 운행 rewritten, shapes 마지막 점 = 종점 좌표, 종점 shape_dist_traveled = 모양 길이, 보고서 terminalStubs 에 노선
  b. 첫 종점이 선 시작 앞 185m → 같은 방식(선 앞에 붙음)
  c. 중간 정류장 185m 밖 → unchanged stopOffLine(지금과 같음)
  d. 종점 185m 지만 가장 가까운 점이 선 중간 → unchanged, terminalStubSkipped notAtEnd 1
  e. 종점 350m → unchanged, terminalStubSkipped tooFar 1
  f. 종점이 다른 노선도 쓰는 정류장(옛 좌표가 TAGO 좌표와 다름) → stub 끝 = 옛 좌표, stops.txt 의 그 정류장 행 바이트 그대로
  g. 종점 잔차 150m 이하 → 선, 모양 행이 지금과 바이트 같음
- [x] 3. apply_gbis_routes.py: STUB_MAX_M = 300.0, STUB_END_M = 30.0, extend_terminal_stubs(g, eff_first, eff_last) -> Gbis, run() 연결, 보고서 키. 검증: python3 -m unittest runner.test_tago_refresh (cwd TB), 기존 테스트 포함 통과
- [x] 4. 전체 runner 테스트: python3 -m unittest discover -s runner -p 'test_*.py' (기존 실패 SubwayTable 2 는 기존 무관)
- [x] 5. 리허설: 운영 입력(…-seoulbus-pathways.gtfs.zip, df71761f) + --tago-refresh config/otp-national/tago-refresh + --tago-new-routes … --report-only, 출력 이름은 새로(-stubrehearsal). 2l 보고서에서 6노선 rewritten, 2l stop-shape over 0, terminalStubs 목록 확인
- [x] 6. GPS 대조: 리허설 피드 vs 운영 피드로 compare_tago_gps.py (오늘 GPS /srv/nextroute/tago-watch/20261215-1000/pos.jsonl 를 내려받아 로컬에서). 6노선 p90
- [x] 7. 구현 노트 검증, PR

## 가정
1. stopOffLine 검사는 공유 정류장을 옛 좌표로 잰다: apply_gbis_routes.py:841~853 (final_xy 에 other_stops 면 stop_xy)
2. 모양은 노선 선 g.line 을 station_meas 로 잘라 만든다: :857 g.line.cut(meas[0], meas[-1]), meas = g.station_meas[a:b+1] (:785)
3. 노선 선은 노선마다 한 번 읽어 캐시: :746~748 gbis_cache[route9] = LOADER(...)
4. other_stops 는 목록 밖 운행이 쓰는 정류장: :703~709
5. load_tago 의 station_meas 는 TAGO 좌표와 first_may_be_line_start=True: :520~523
6. 6노선 unchanged 원인은 종점 하나: 실측 probe2.py (울산 5 는 명촌차고지 185m 만 150m 초과, 창원은 행암입구 끝 185m 만 초과, 첫 111m)
7. OTP 는 선에서 150m 넘는 정류장이 있으면 모양을 버린다: 상수 주석 :68. 빌드의 check_stop_shape_distance --fail-over 가 같은 기준
8. 창원 156 은 순환(첫, 끝 정류장 id 다름, 좌표 차 LOOP_M 300m 안인지 미확인). 순환이어도 끝마다 따로 판단하므로 설계 영향 없음

## 합격 기준
1. python3 -m unittest runner.test_tago_refresh 통과, TerminalStubTest a~g 7개 포함
2. discover 실패는 SubwayTable 2 뿐
3. 리허설 2l 보고서 perRoute 에서 6노선 각각 rewritten ≥ 1, unchanged 의 stopOffLine 이 6노선에서 0
4. 리허설 2l 보고서 terminalStubs 에 6노선 포함, 그 밖 노선 수를 보고(PR 에 목록)
5. 리허설 tago-stop-shape-check.json over 0
6. terminalStubs 에 없는 노선의 2l 운행, 모양 행이 stub 전 리허설(같은 입력, main)과 같다: trips.txt 의 shape_id 와 shapes.txt 행 비교 차이 0
7. GPS 대조(오늘 GPS): 6노선 중 울산 5 노선 p90 ≤ 100m. 창원 156 은 p90 보고(옛 좌표로 이어져 기대 낮음)
8. 배포는 하지 않는다. 다음 그래프 재빌드(#686 남은 노선과 함께)에 실린다

## 배포
- 운영 jar, compose 변경 없음. 다음 재빌드 때 --tago-refresh 로 자동 적용. 재빌드와 교체는 사용자 결정(새벽, 진행 여정 0)
- 롤백: 이전 그래프 디렉터리(…-tagofix-tagonew)
