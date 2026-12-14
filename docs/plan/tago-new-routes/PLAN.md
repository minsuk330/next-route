# TAGO 노선을 새 노선으로 그래프에 넣기 (광주 개편 #685 + 다른 노선이 된 13개 #686 ③)

티어 L: 그래프에 노선 수백 개를 새로 만들고(시각 합성), 옛 노선을 뺀다. 새 입력(TAGO 노선 정보 캐시), 새 빌드 단계, 시각 규칙과 요일 처리에 설계 대안 여지. 운영 서버 코드는 바꾸지 않는 것이 목표(실시간 id 규칙이 이미 맞음, 아래 가정).

## 배경 (2026-12-14 조사)
- 광주(KJB): 그래프에 2025-03 노선 118개(`BR_TAGO_KJB121` 충효188 등, agency A1, service B1, 운행 4,979). 지금 TAGO(운영 DB regional_bus_route_stop) 367노선, 정류장 4,402.
  - 노선 id 가 같은 것 7개(6개는 이름도 같음: 마을720 등). 나머지는 개편으로 새 id.
  - 옛 노선이 쓰는 정류장 2,894 중 2,830 은 지금도 같은 id 로 TAGO 에 있음. 새로 생기는 정류장 약 1,570.
  - #682 방식(옛 운행을 TAGO 정류장으로 다시 쓰기)은 짝이 없어서 불가.
- #686 ③ 13노선: 갱신 목록에 있지만 옛 정류장이 새 선에서 0.4~13km 떨어져 안전 장치가 옛 운행을 그대로 둠(같은 id 에 다른 경로). 노선: ADB354300023, CHB272000133, CWB379002220, CWB379002240, JUB305200174, KYB328000018, SSB289000646, USB193000061, USB194000106, USB194000107, USB196000323, USB196000447, USB196000448 (tago-refresh-report perRoute 의 shapeOnlyOffLineMaxM 380~13,195).
- 시간표: TAGO getRouteInfoIem 이 첫차, 막차, 배차 간격을 준다(광주 10-1 KJB105: startvehicletime 0600, endvehicletime 2200, intervaltime 90). 운영 DB 에는 이 값이 없다.
- 선례: `add_seoul_routes.py`(빌드 단계 2j)가 같은 일을 서울에 한다: 첫차부터 막차까지 배차마다 왕복 1운행, 정류장 시각 = 공식 선 위 거리 / 고정 속도, 10초 정차, timepoint 0, service B1.

## 하는 일
1. TAGO 노선 정보(첫차, 막차, 배차, 가능하면 주말 배차)를 노선마다 한 번 받아 캐시 파일로 커밋한다(VPS, 순차 호출).
2. 새 빌드 단계 2m(`add_tago_routes.py`): 목록의 노선을 새로 넣는다.
   - replace 모드 노선과 `--replace-prefix KJB` 로 지정한 도시의 옛 노선(route, trips, stop_times, 안 쓰이는 shapes)을 지운다.
   - 노선: `BR_TAGO_<routeid>`, 이름 = TAGO routeno, agency, 색 등은 같은 도시 기존 노선에서 복사(없으면 A1).
   - 정류장: `BS_TAGO_<nodeid>`. 피드에 있으면 그대로(좌표 유지), 없으면 TAGO 좌표로 추가.
   - 선: make_tago_lines.py(pfaedle, TAGO 정류장 순서, 왕복 한 운행). 피드에 이미 있는 정류장은 pfaedle 입력에도 피드 좌표를 쓴다(그 좌표를 유지하므로 선이 그 좌표를 지나야 함. TAGO 와 피드 좌표가 150m 넘게 다른 정류장이 2l 목록 7,163개 중 19개, 최대 554m). make_tago_lines prepare 에 `--feed-coords ZIP` 옵션으로 넣는다. GPS 경유점(waypoints.tsv)도 같은 방식으로 쓸 수 있다.
   - 정류장-선 거리 150m 넘는 정류장이 있는 노선은 넣지 않고 `stopFarFromLine` 으로 보고서에 남긴다(새 노선은 남겨 둘 옛 운행이 없어서, 빌드 전체를 멈추는 대신 그 노선만 뺀다). 거리는 check_stop_shape_distance.py 의 같은 함수(monotone_measures)로 잰다. stopFarFromLine + noLine 이 목록의 10% 를 넘으면 exit 1. noInfo, badHeadway 는 이 10% 에 넣지 않고 보고만 한다(TAGO 정보 품질 문제라 작업 1 에서 따로 판단: 광주 noInfo 가 30% 를 넘으면 작업 1 에서 멈추고 사용자에게 보고).
   - stations.tsv 의 waypoint 행(c[4] == "t")은 정류장, stop_times 에서 뺀다(make_tago_lines.read_stations 와 같은 규칙. 안 빼면 선과 정류장이 어긋남).
   - 운행: 첫차부터 막차까지 배차마다 왕복 1운행(`BR_TAGO_<routeid>_Ord###`), service B1. 정류장 시각 = 선 위 거리 / 도시 속도, 정차 10초, 첫 정류장 외 timepoint 0.
   - 도시 속도: 입력 피드에서 같은 도시 기존 버스 운행의 "선 길이 / (운행 시간 - 10초 x (정류장 수 - 1))" 중앙값. 정차 10초를 새 운행에 다시 더하므로, 옛 운행 시간에 들어 있는 정차 몫을 빼야 총 운행 시간이 옛 속도와 같아진다(검증자 실측: 광주 그대로 쓰면 약 12%, 전주 약 28% 길어짐). replace 노선(③)은 그 노선의 옛 운행으로 먼저 계산하고, 없으면 도시 값. 최종 속도는 12~30km/h 로 자르고 자른 노선, 도시를 보고서에 표시(검증자 실측 도시 중앙값: 전주 47.7, 경산 37.0, 울산 35.9, 안동 35.1km/h, 시외 성격 노선이 섞여 높음). 광주와 ③ 도시들은 단계 2d 보정 대상이 아니라(bus-runtime-coefficients.json regions = SEB, GGB, 3100_, ICB, BSB, DGB, DJB) 보정 안 된 KTDB 시각 기반이다(광주 4,979운행 중앙값 20.9km/h, 검증자 실측). 보고서에 도시별 속도와 출처 운행 수를 남긴다. 도시에 기존 운행이 10개 미만이면 16km/h(add_seoul_routes 기본값). 속도는 옛 노선을 지우기 전에 계산한다(아래 순서).
   - 처리 순서 고정: 1) 도시 속도 계산(옛 운행 포함) 2) 옛 노선 삭제 3) 새 노선 추가 4) trip_id, route_id 중복 검사(겹치면 exit 1). 옛 광주 운행 id 가 이미 `BR_TAGO_KJB100_Ord001` 모양이라 id 가 같은 7노선에서 겹칠 수 있다.
   - 요일: TAGO 에 주말 배차(intervalsattime 또는 intervalsuntime)가 있으면 평일 운행 = M_WD, 토요일 = M_SA(intervalsattime, 없으면 intervaltime), 일요일과 휴일 = M_HO(intervalsuntime, 없으면 토요일 값). 둘 다 없으면 B1 하나. 이름에 "출근", "퇴근", "평일" 이 들어간 노선은 M_WD 만. (B1 과 M_* 를 같은 노선에 섞지 않는다: 주말에 겹쳐 나옴)
   - 색: 4단계(apply_route_colors.py)가 SEB 아닌 버스 색을 기본값으로 덮으므로 따로 복사하지 않는다.
3. 확인(빌드 안): 정류장-선 거리 검사(check_stop_shape_distance --fail-over)를 새 노선에도 적용하되 `--baseline` 없이 돌린다(새 운행 id 가 옛 운행 id 와 같은 노선이 있어 baseline 이 문제를 가릴 수 있음, check_stop_shape_distance.py:83). add_tago_routes 가 먼저 150m 넘는 노선을 빼므로 통과해야 정상. 배차 정보가 없거나 이상한 노선(배차 0, 막차<첫차 보정 후 30시간 초과, 운행 400개 초과)은 빼고 보고서에 남긴다.
4. 확인(빌드 뒤, H3 셀): 새 노선 일부의 GPS 를 2시간 수집(collect_tago_gps.py, 순차)해 compare_tago_gps.py --cells 로 이탈과 p90 을 본다. 이탈은 waypoints 로 다음 빌드에서 고친다(교체를 막지는 않음, 아래 정해 주실 것).

## 결정됨 (2026-12-14 사용자, 권장안)
- (작업 1 뒤 추가) 광주 범위 = 시내 노선. TAGO KJB 367 중 화순 172, 담양 60, 나주 8 은 군 노선(옛 그래프에도 없음). 배차 정보가 없으면 countyNoInfo 로 보고만. noInfo 30% 멈춤 조건은 군 노선을 뺀 광주 노선에만 적용(시내 127 중 125 쓸 만함)
- (작업 1 뒤 추가) 배차 간격 없이 첫차, 막차만 있는 노선 = 첫차, 막차 두 운행(같으면 한 운행). 나주 6, ③ 4(전주 559, 경산 7, 서산 581, 충주 210)
- (작업 1 뒤 추가) replace 노선이 noInfo 등으로 추가되지 못하면 옛 운행을 지우지 않는다(안동 212)
- 요일: 위 2의 요일 규칙(주말 값 있음 = M_WD, M_SA, M_HO / 없음 = B1 / 이름에 "출근", "퇴근", "평일" = M_WD 만).
- H3 확인(작업 4, 합격 12)은 보고만, 교체 조건 아님. 이탈은 다음 빌드에서 경유점으로 고친다.

## 파일 (경로 기준: tools/transit-routing-benchmark/)
### 새 `runner/collect_tago_route_info.py`
- 입력: route_id, city_code TSV. TAGO getRouteInfoIem 를 순차 호출(호출 사이 0.2초, 실패 2회 재시도), 키는 env TAGO_BUS_API(출력 금지).
- 출력 TSV: route_id, city_code, routeno, routetp, startnodenm, endnodenm, startvehicletime, endvehicletime, intervaltime, intervalsattime, intervalsuntime, fetched_at. 응답에 없는 칸은 빈칸.
### 새 `config/otp-national/tago-new-routes/`
- `routes.tsv`: route_id, city_code, mode(replace|add), reason. 광주 367(add, 도시 단위 교체는 --replace-prefix), #686 ③ 13(replace).
- `stations.tsv`: regional_bus_route_stop 덤프(tago_route_watch.sh 와 같은 열).
- `info.tsv`: collect_tago_route_info.py 결과.
- `replace-prefix.txt`: KJB (도시 단위로 옛 노선 전부 지움).
### 새 `runner/add_tago_routes.py`
- add_seoul_routes.py 구조를 따른다(departures, 시각 합성, 보고서). 공통 함수는 그쪽에서 import 하거나 작은 공용 모듈로 뺀다(구현자 선택, 동작 변경 금지).
- 선은 `--lines DIR`(make_tago_lines.py collect 결과 `<route_id>.line.json`).
- 보고서: 노선별 추가 여부, 운행 수, service, 빠진 이유(noInfo, badHeadway, noLine, tooFewStations, stopFarFromLine), 지운 옛 노선 수, 추가 정류장 수, 도시 속도와 출처 운행 수.
### `runner/build_otp_graph.sh`
- `--tago-new-routes DIR` 옵션, 단계 2m(2l 뒤, 2k 앞). make_tago_lines prepare(TAGO 정류장, 선택 waypoints) → pfaedle(2l 과 같은 이미지, OSM) → collect → add_tago_routes.py → check_stop_shape_distance(새 노선 목록, --fail-over).
- 2l 의 갱신 목록(171)과 2m 목록이 겹치면(#686 ③ 13개, 광주 KJB208 이 2l 목록에도 있음) 2m 이 이긴다: 2l 에 넘기기 전에 2m replace 노선과 replace-prefix 도시(KJB) 줄을 2l routes.tsv, waypoints.tsv 임시 사본에서 뺀다.
- `--tago-new-routes` 가 있으면 SHAPED_ZIP 에 `-tagonew` 접미사. 출력 이름이 이미 있는 파일과 같으면 거부(지금 2l 의 `-tagofix` 는 --from-zip 리허설에서 운영 피드 `…-pathways-tagofix.gtfs.zip` 과 이름이 같아 덮어쓸 수 있음, build_otp_graph.sh:238, :501). 같은 거부를 2l 출력에도 넣는다.
- `--from-zip` 허용 조건과 메시지(build_otp_graph.sh:159~160)에 TAGO_NEW_ROUTES 추가.
### `runner/test_tago_refresh.py` (또는 새 test_add_tago_routes.py)
- 시각 합성(첫차, 막차, 자정 넘김, 배차 0 거름, 400 초과 거름), 합성 운행 총 시간 = 옛 운행 속도 기준(정차 몫 빼고 계산, 오차 5% 안), 속도 12~30km/h 자르기와 보고, replace 노선은 자기 옛 운행 속도 우선, waypoint 행 제외, 도시 속도 계산(삭제 전 옛 운행 포함), replace-prefix 로 옛 노선과 그 운행 삭제(다른 도시 노선은 그대로), 기존 정류장 좌표 유지, 새 정류장 추가, 2l 과 겹침 처리(③, KJB), 요일 service 배정(주말 값 있음 = M_WD/M_SA/M_HO, 없음 = B1, "출근" = M_WD 만), stopFarFromLine 제외, trip_id 중복 시 실패, --feed-coords 로 pfaedle 입력 좌표가 피드 좌표.

## 작업 순서
- [x] 1. collect_tago_route_info.py + 테스트(파싱). VPS 에서 380노선 수집(순차, 약 2~3분), info.tsv 커밋. 수집 전 진행 중 TAGO 작업(cron 화 10:00) 없는지 확인. 주말 배차 칸이 실제로 오는 비율, 빈 노선 비율을 노트에 적는다
- [x] 2. config/otp-national/tago-new-routes 목록, stations.tsv
- [x] 3. add_tago_routes.py + 테스트
- [x] 4. build_otp_graph.sh 2m + 2l 겹침 처리
- [x] 5. 로컬 리허설 두 번: (a) --tago-refresh 만(2l 만 적용한 비교 기준 피드) (b) --tago-refresh + --tago-new-routes. 입력은 운영 직전 피드(…-seoulbus-pathways.gtfs.zip)를 `…-pathways-rehearsal.gtfs.zip` 으로 복사해 --from-zip 에 넘긴다(그대로 넘기면 (a) 출력이 운영 피드 `…-pathways-tagofix.gtfs.zip` 과 이름이 같아 새 거부 장치에 막힘). 보고서와 합격 3~7 확인
- [x] 6. 로컬 OTP 로 광주 길찾기 몇 개(합격 8)
- [ ] 7. PR, 머지
- [ ] 8. 새벽 재빌드와 교체(사용자 실행, 진행 여정 0), cron FEED 경로 교체
- [ ] 9. 교체 뒤 운영 확인(합격 9~11), GPS 2시간 수집 후 H3 확인(합격 12)

## 가정
- 그래프의 광주 노선 id 는 `BR_TAGO_KJB…`, 정류장 `BS_TAGO_KJB…`: 운영 피드 routes.txt, stop_times 확인 (확인). 지금 TAGO 광주 정류장 4,402개도 전부 KJB 접두사(운영 DB 덤프 2026-12-14, 실시간 조회는 정류장과 노선 접두사가 같아야 함 OtpSeoulIdentityResolver.java:119)
- 실시간 조회는 BR_TAGO_, BS_TAGO_ 를 떼어 TAGO id 로 쓰고 도시 코드는 regional_bus_route_stop 에서 찾는다: `OtpSeoulIdentityResolver` resolveTagoBus, `TagoCityCodeLookup` (#684 때 확인)
- 옛 노선을 지워도 서버 DB 에 그래프 노선 id 를 외래키로 잡는 표는 없다: 미확인 → 작업 1 전에 journey, schedule 관련 표에서 route id 문자열 저장 여부 확인(저장돼 있어도 표시용이면 무해)
- TAGO getRouteInfoIem 은 노선마다 startvehicletime, endvehicletime, intervaltime 을 준다: 광주 1개만 확인. 비어 있는 노선 비율 미확인 → 작업 1 결과로 판단
- add_seoul_routes.py 의 시각 합성(왕복 1운행, 거리/속도, 10초 정차)이 OTP 에서 문제없이 돈다: 단계 2j 운영 중 (확인)
- 단계 2d(버스 구간 시간 보정)는 2m 앞이라 새 노선에 적용되지 않는다: `build_otp_graph.sh` 단계 순서 (확인). 또 광주와 ③ 도시들은 2d 대상 지역이 아니어서 기존 운행도 보정 안 된 KTDB 시각이다(bus-runtime-coefficients.json, 검증자 확인). 도시 속도는 이 KTDB 시각 기반이다(광주 20.9km/h)
- make_tago_lines.py 는 TAGO 정류장 순서로 왕복 한 운행 선을 만든다: `make_tago_lines.py` prepare (확인)
- 그래프 달력 창 = 20260729~20270115, service B1 매일, M_WD, M_SA, M_HO, M_SH 존재: 운영 피드 calendar.txt (확인)

## 합격 기준
1. 테스트 전부 통과(h3 있는 python 과 없는 python 둘 다).
2. info.tsv: 380 노선 중 첫차, 막차, 배차가 다 있는 노선 수와 빠진 노선 목록이 노트 `### 검증` 에 있다.
3. 리허설 빌드 보고서: 광주 옛 노선 118 지움, 광주 추가 수 + 이유별 빠진 수(noInfo, badHeadway, noLine, tooFewStations, stopFarFromLine) = 367, ③ 도 같은 식으로 = 13. stopFarFromLine + noLine 은 10% 이하. 도시별 속도, 출처 운행 수, 12~30km/h 로 자른 노선 목록이 보고서에 있다.
4. 리허설 피드에서 `BR_TAGO_KJB` 노선의 정류장 id 가 전부 `BS_TAGO_KJB` 이고 stops.txt 에 있다(스크립트로 확인).
5. check_stop_shape_distance --fail-over 통과(새 노선 over 0).
6. #686 ③ 13노선: 리허설 피드에서 옛 운행이 없고 새 운행이 있다(추가 못 한 노선은 옛 운행 유지, 결정됨 3). 2l 보고서에 이 13개가 나오지 않는다.
7. 광주가 아닌 도시의 노선, 운행 수는 작업 5(a) 피드와 같다(③ 13개 빼고).
8. 로컬 OTP: 광주 길찾기 3쌍(광주송정역 35.1374,126.7909 → 전남대 정문 35.1765,126.9122 / 유스퀘어 35.1601,126.8794 → 첨단공영차고지 부근 35.2200,126.8480 / 광주시청 35.1601,126.8514 → 충장로 35.1472,126.9177, 출발 2027-01-06(수, 공휴일 아님, 달력 창 안) 08:00)에서 `BR_TAGO_KJB` 노선 id 를 가진 구간의 번호가 모두 새 TAGO 번호 목록(info.tsv routeno)에 있고 옛 노선 전용 번호(예: 충효188)가 없다. 그런 구간이 3쌍 합쳐 1개 이상 있다(시외, 주변 시군 노선은 판정에서 뺀다).
9. 교체 뒤 운영 API `GET /api/route/search`(RouteSearchController.java:47, VPS localhost:8080)로 합격 8 의 3쌍(출발 시각은 교체 다음 평일 08:00)을 조회하면 `BR_TAGO_KJB` 구간 번호가 새 번호다(합성 헤더 X-Nextroute-Synthetic: 1).
10. 교체 뒤 광주 정류장 실시간 도착 `/api/arrivals/bus/<stop>/<route>` 가 값을 준다(1개 이상).
11. 교체 뒤 10분 `docker logs --since 10m <api|worker|worker2> 2>&1 | grep -c " ERROR "` 가 교체 전 10분 값보다 늘지 않는다(교체 전 값을 먼저 적어 둔다).
12. 교체 뒤 GPS 2시간 수집 → compare --cells: 광주 새 노선 측정분의 p90 중앙값과 이탈 노선 수를 노트에 남긴다(교체 조건 아님).

## 배포
- 운영 jar, compose 변경 없음(가정 3이 확인되면). 그래프 재빌드 + 교체(사용자, 새벽, 진행 여정 0).
- 재빌드: `TAGO_CELLS_PY=~/.local/share/nextroute-h3-venv/bin/python runner/build_otp_graph.sh --from-zip data/input/national-nojeju-202503-shaped-gbis-busrt-entrances-addtrips-subwayfix-calend20261222-xfer-calend20270115-daytypes-seoulbus-pathways.gtfs.zip --tago-refresh config/otp-national/tago-refresh --tago-new-routes config/otp-national/tago-new-routes --graph-version <날짜>-…-tagonew` (그 밖의 옵션은 직전 운영 빌드와 같게, 구현 노트 `### 배포` 12-14 그래프 교체 항목 참고). 예상 피드 이름 `…-pathways-tagofix-tagonew.gtfs.zip`(실제 재빌드는 입력을 복사하지 않으므로 2l 출력 이름 거부 장치와 충돌하는지 작업 4 에서 확인: 2m 이 있으면 최종 이름만 검사).
- 교체 뒤 cron FEED 경로를 새 그래프 디렉터리의 national.gtfs.zip 으로 바꾼다(crontab 백업 먼저).
- 롤백: 이전 그래프 디렉터리(…-avoid25-tagofix)로 OTP_IMAGE, 그래프 경로를 되돌려 OTP 재생성(reference-vps-deploy 절차, observability override + OTP_IMAGE 명시), cron FEED 경로도 되돌림. 서버 재배포 없음.
