# #686 남은 노선 (tago-partial-routes)

티어 M(빌드 도구 1파일 + 설정 + 테스트, diff 모양 분명). 마이그레이션 없음, 운영 jar 변경 없음. 운영 반영은 다음 그래프 재빌드.

## 목표
#686 의 남은 20노선 중 원인이 분명한 17노선을 TAGO 노선대로 고친다.
- ① 일부만 있음 13: 옛 운행이 TAGO 목록의 일부만 덮음 → 2l 에 `full` 모드를 둬 TAGO 목록 전체로 늘린다. 시각 = 옛 첫 출발 유지 + 늘린 거리 / 옛 속도(synthesize_by_speed)
- ② 공유 정류장이 옮겨짐: 경주 710, 711 의 윗마을(KUB352028126) TAGO 좌표가 피드에서 160m 옮겨졌는데 다른 노선도 써서 옛 좌표 유지 → 새 선에서 153m. 2l 에 `move-stops.tsv` 를 둬 목록의 공유 정류장을 TAGO 좌표로 옮긴다. 옮긴 좌표가 목록 밖 운행의 모양에서 150m 넘으면 옮기지 않는다(가드)
- ④ 다른 길 3(서산 590, 울주05 두 갈래): 옛 정류장이 새 선 한 점에 몰려 갱신 실패 → 2m replace 로 옮긴다(TAGO 정류장 목록 + TAGO 첫차, 하루 1회)

예: 서산 533(SSB289000261). 지금 = TAGO 42 정류장 중 옛 7 정류장(10:30, 18:05 두 운행)만. 바뀐 뒤 = 두 운행이 같은 첫 출발로 TAGO 42 정류장 전체를 달림.

## 범위 밖 (근거)
- 충주 240 건국대학교(후문.시외방향): TAGO 의 모든 노선(33)이 새 좌표(553m 옮김)를 쓰는데 목록 밖 32노선의 옛 모양이 새 좌표에서 367~559m. 옮기면 32노선이 깨짐 → 가드가 막음. 33노선 같이 갱신은 별건
- 제천 830 구곡3리: TAGO 좌표가 pfaedle 선에서 167m(선이 마을 정류장을 안 지남). 경유점은 GPS 확인이 필요해 별건

## 설계
### ① full 모드
- routes.tsv 6번째 열(reason)이 `full` 인 노선 = FULL_ROUTES (load_tago_routes 가 shape_only 처럼 읽음, configure 에 전역 추가)
- run(): FULL_ROUTES 노선의 운행은 span = (0, len(g.stations)-1, "full"). spanLength 검사 건너뜀(늘리는 게 목적). 시각은 synthesize_by_speed(옛 첫 출발, 옛 모양 길이/옛 주행 시간). 순환 여부와 상관없이 by speed
- 그 뒤 stopOffLine, 얼림 반복 검사는 그대로. 보고서 spanHow["full"]
- 옛 운행이 TAGO 첫 정류장이 아닌 곳에서 출발했어도 첫 출발 시각을 TAGO 첫 정류장에 준다(13노선 중 다수가 TAGO 첫차와 같은 시각, 노트 12-15 확정)
### ② move-stops.tsv
- tago-refresh/move-stops.tsv: `stop_id(TAGO, 접두어 없음)\treason`. build_otp_graph.sh 가 routes.tsv 처럼 TAGO_SRC 로 복사
- run(): 읽어서 각 정류장의 TAGO 좌표(목록 stations.tsv 첫 등장)를 목록 밖 운행이 쓰는 모든 옛 모양과 잰다. 최대 거리 ≤ OFF_LINE_M 이면 move_ok. 아니면 rep["moveStops"][sid] = {"moved": false, "maxShapeM": d}
- pinned = other_stops - move_ok. 지금 other_stops 를 공유 판단에 쓰는 네 곳(extend_terminal_stubs 인자, stopOffLine final_xy, 얼림 초기값 두 곳)을 pinned 로. 정류장 옮기는 곳의 SHARED_STOP_MOVE_M 상한도 move_ok 는 건너뜀
- 얼림 반복은 그대로: 목록 안에서 옛 운행으로 남은 운행이 그 정류장을 쓰면 얼려지고, 그로 인해 선 밖이 된 새 운행은 되돌려진다
### ④ 2m replace
- tago-new-routes/routes.tsv 에 3행(replace, "#686 other path"), info.tsv 에 3행(12-15 수집, scratchpad badp90/info16.tsv), stations.tsv 에 3노선 행(12-15 10:00 cron stations-all.tsv)
- 코드 변경 없음. 2l 목록에서는 빌드의 awk 가 자동으로 뺌

## 작업 순서
- [x] 1. 브랜치 feat/tago-partial-routes (fresh origin/main)
- [x] 2. 테스트 먼저(test_tago_refresh.py): FullModeTest (a 옛 2 정류장 → TAGO 5 정류장 전체, 첫 출발 유지, 시각 단조, b full 아닌 노선은 지금과 같음), MoveStopsTest (c 목록 밖 모양에 가까우면 옮기고 운행 rewritten, d 멀면 안 옮기고 보고서 moved false, 운행 unchanged)
- [x] 3. apply_gbis_routes.py 구현, build_otp_graph.sh 복사 한 줄. python3 -m unittest runner.test_tago_refresh
- [x] 4. 설정: tago-refresh/routes.tsv 13행 reason → full, move-stops.tsv(KUB352028126), tago-new-routes 3파일 3노선
- [x] 5. discover 전체 테스트
- [x] 6. 리허설(--report-only, 운영 입력 + --tago-refresh + --tago-new-routes)
- [x] 7. 대조: 2l 보고서, 다른 노선 모양 차이, detect 재실행
- [x] 8. 구현 노트, PR

## 가정
1. load_tago_routes 는 6번째 열로 shape_only 를 고른다: apply_gbis_routes.py load_tago_routes
2. synthesize_by_speed 는 옛 첫 출발을 유지하고 옛 모양 길이/옛 주행 시간 속도로 새 measure 에 시각을 준다: synthesize_by_speed docstring
3. 정류장 공유 판단은 other_stops(목록 밖 운행이 쓰는 정류장): run() stop_times 읽는 곳
4. 2m 은 replace 노선을 2l 목록에서 빼고(build_otp_graph.sh awk), 첫차=막차면 1운행(add_tago_routes.departures)
5. KUB352028126 의 TAGO 좌표는 목록 밖 2노선(KUB352000102, 000261) 옛 모양에서 97m: 실측 scratchpad badp90/probe4.py
6. ① 13노선 첫 출발이 TAGO 첫차와 같은 노선: SSB133, 534, 641, 582, SCB19, CAB651(노트 12-15)

## 합격 기준
1. python3 -m unittest runner.test_tago_refresh 통과, 새 테스트 4개 포함. discover 실패는 SubwayTable 2 뿐
2. 리허설 2l 보고서: ① 13노선 각각 coveredStations = listStations(또는 stopOffLine 으로 되돌려진 운행 수를 보고), spanHow full 수 보고
3. 리허설 2l 보고서 moveStops: KUB352028126 moved true, KUB710, 711 unchanged 0
4. 리허설 2m 보고서: SSB289000546, USB196000272, USB196000273 추가(또는 skip 이유 보고)
5. 정류장 선 거리 검사 2l, 2m over 0, 게이트 degraded 0
6. 운영 피드 대비 모양이나 정류장이 바뀐 운행이 ①②④ 노선과 #690 6노선, 윗마을을 쓰는 2노선(모양 그대로, 정류장 좌표만 97m 안) 밖에서 0
7. 리허설 피드로 detect: ①②④ 17노선 중 flagged 수 보고(목표 0)
8. 배포 안 함

## 배포
다음 그래프 재빌드 때 적용. 롤백 = 이전 그래프 디렉터리.
