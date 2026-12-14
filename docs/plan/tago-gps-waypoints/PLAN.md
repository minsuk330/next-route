# TAGO 노선 선을 버스 GPS 로 검사하고 고치기 (H3 셀 비교 + 가짜 경유 정류장)

티어 M: 운영 서버 코드 변경 없음. `tools/transit-routing-benchmark/runner/` 스크립트와 그래프 재빌드 단계 2l 만 바뀐다. 방법(A: 가짜 경유 정류장)은 사용자가 골랐다(2026-12-14). 마이그레이션 없음.

## 배경 (2026-12-14 시험, 구현 노트 `### 검증 (H3 셀 차집합 시험` 두 항목)
- TAGO 는 노선 선을 주지 않는다. 지금은 TAGO 정류장 순서로 pfaedle 을 돌려 선을 만든다(`make_tago_lines.py`).
- 정류장 사이가 길면 pfaedle 이 최단 길을 고른다. 부산 122(BSB5200122000): 중곡(BSB517700000, 35.1643 128.9128)과 에코델타e편한세상,푸르지오(BSB518380000, 35.1460 128.9143) 사이 약 2km. 12-13 GPS 는 4대, 양방향 전부 서쪽 길(경도 128.909), 새 선은 동쪽 길(128.913).
- 지금 감시(`compare_tago_gps.py`)는 노선당 p90 하나라서 노선 대부분이 맞으면 이런 국소 이탈이 묻힌다(122 교체 후 p90 정상).
- 시험 스크립트(버리는 것): scratchpad h3spike/spike6.py. 같은 기준으로 12-13 GPS(83노선)를 다시 돌리면 창원 제외 68노선에서
  - 교체 전 피드(…-pathways): 122, 124, 161, 사상구6(BSB5291506000), 첨단2(DJB30300150). 12-13 에 실제로 갱신한 5노선과 같다
  - 교체 후 피드(…-tagofix, 운영): 122 하나(8셀)
  - 창원(CWB) 15노선 중 10노선은 두 피드 모두 이탈 = GPS 품질 문제
- 1차 시험에서 1분 간격 점을 거리 제한 없이 직선으로 이었더니 굽은 길에서 산을 질러가는 가짜 이탈이 났다(부산 2000, 청주 109, 833, 503). 250m 제한으로 사라졌다.

## 하는 일
1. 검사: 버스가 실제로 다닌 H3 셀에서 노선 선 주변 셀을 빼 이탈 구간을 찾는다(감시 단계).
2. 고치기: 이탈 구간의 실제 GPS 점 몇 개를 가짜 정류장으로 만들어 pfaedle 입력 임시 GTFS 에만 끼운다. 선이 나오면 가짜 정류장은 버린다(정류장, 시간표는 그대로 = 기존 shape_only 모드).
3. 확인: 재빌드 때 같은 GPS 로 다시 셀 비교. 고친 노선에 이탈이 남거나 p90 이 나빠지면 빌드를 멈춘다.

## 셀 판정 규칙 (시험 2차와 같은 값, 상수로 둔다)
| 상수 | 값 | 뜻 |
|---|---|---|
| H3_RES | 10 | 셀 변 약 66m |
| MAX_GAP_M | 250 | 같은 차량 연속 점이 이 거리 이하일 때만 10m 간격으로 이어 셀을 채운다 |
| MAX_DT_S | 150 | 연속 점 시간 차 이 값 이하일 때만 잇는다 |
| PASS_BUCKET_S | 1800 | 셀마다 "지나감" = 서로 다른 (차량, 30분 칸) |
| MIN_PASS | 2 | 지나감 2회 이상인 셀만 "버스가 다닌 셀" |
| LINE_RING | 1 | 노선 선이 지나는 셀 + 이웃 1칸 = 선 주변 |
| LINK_RING | 3 | 이탈 셀끼리 3칸(약 200m) 안이면 같은 구간 |
| MIN_SEG_CELLS | 5 | 이 수 이상인 구간만 이탈 |
| FAR_M | 800 | 구현 중 추가: 노선 선에서 이보다 먼 이탈은 "먼 이탈"(보고만, 경유점 없음, 빌드 확인에서도 제외). 12-13 창원 3노선이 선에서 3.5~4.4km 떨어진 한 지점에 2~6대씩 모임(차고지 추정). 경유점으로 쓰면 4km 우회 선이 된다 |
- 노선 선 셀: 선 위를 10m 간격으로 찍어 셀로 바꾼다(spike6 `line_cells`).
- 종점 대기 거름: 기존 `load_gps` 의 terminus(양 끝 1정류장), stationary(10m 이내) 거름을 셀 판정에도 그대로 쓴다.
- 도시 GPS 품질: 운영 피드 기준 측정 노선 3개 이상이고 그중 절반 이상이 이탈이면 그 도시를 `lowGps` 로 표시하고 경유점을 만들지 않는다(12-13 창원 10/15).

## 경유점 고르기
- 이탈 구간 안의 실제 GPS 점만 쓴다(이어서 채운 점은 쓰지 않는다).
- 점마다 TAGO 가 준 `node`(마지막으로 지난 정류장 id)와 `ord` 가 있다(12-13 pos.jsonl 확인). (node, ord) 로 묶는다 = 어느 정류장 다음에 끼울지.
- 묶음마다 셀별 대표 점 1개(셀 중심에 가장 가까운 실제 점)를 고르고, 그 정류장을 떠난 뒤 경과 시간 중앙값 순으로 줄 세운 뒤 처음, 가운데, 끝 최대 3개를 서로 200m 이상 떨어지게 고른다.
- 대표 점 셀은 MIN_PASS 를 만족해야 한다(한 대만 지나간 점은 쓰지 않는다).

## 파일별 변경 (경로 기준: tools/transit-routing-benchmark/runner/)
### 새 파일 `gps_cells.py` (h3 사용, 나머지 스크립트는 지금처럼 표준 라이브러리만)
```python
H3_RES = 10; MAX_GAP_M = 250; MAX_DT_S = 150; PASS_BUCKET_S = 1800
MIN_PASS = 2; LINE_RING = 1; LINK_RING = 3; MIN_SEG_CELLS = 5

def trajectory_cells(points: list[dict]) -> dict[str, set[tuple[str, int]]]
    # points: load_gps 가 거르고 남긴 한 노선의 점(t, v, lat, lon, ord, node). 셀 → {(차량, t//PASS_BUCKET_S)}
def line_cells(lines: list[list[tuple[float, float]]]) -> set[str]
def off_segments(traj: dict, line: set[str]) -> list[set[str]]   # MIN_SEG_CELLS 이상만, 큰 것부터
def pick_waypoints(seg: set[str], points: list[dict], traj: dict) -> list[dict]
    # [{"after_stop": node, "after_ord": ord, "k": 1.., "lat":, "lon":, "passes": n}]
def city_quality(dev_routes: dict[str, int], routes_by_city: dict[str, list[str]]) -> set[str]  # lowGps 도시
```
### `compare_tago_gps.py` (main :126, load_gps :83)
- `--cells` 를 주면 `gps_cells` 를 import 하고 보고서에 `deviations` 를 더한다: `{tag: {rid: [{"cells": n, "approxM": n*66, "afterStops": [...], "polygon": [[[lat,lon],...]...]}]}}`, `lowGpsCities`.
- `--deviations-geojson PATH`: 첫 번째 `--feed` 기준 이탈 셀 다각형(지도 확인용).
- `--waypoints-out PATH` + `--waypoint-feed TAG`: 그 피드 기준 이탈 노선의 경유점 TSV. 열: route_id, after_stop, after_ord, k, lat, lon, passes. lowGps 도시는 뺀다.
- `--cells` 없이 부르면 출력이 지금과 같아야 한다(기존 키, 값 그대로).
- load_gps 가 지금은 좌표만 돌려준다. 셀 판정에는 t, v, ord, node 가 필요하므로 원본 행도 함께 돌려주는 내부 함수로 나누고, 기존 반환형은 유지한다.
### `make_tago_lines.py` (prepare :81)
- `prepare --waypoints PATH`(선택): 노선 정류장 목록에서 `after_stop` 다음에 `WP_<route>_<after_ord>_<k>` 정류장을 k 순서로 끼운다. 같은 정류장이 순환 노선에서 두 번 나오면 목록 위치(0부터)가 `after_ord - 1` 에 가장 가까운 쪽을 쓴다. 정류장을 못 찾은 행은 보고서 `waypointMissing` 에 세고 버린다.
- 경유점은 임시 GTFS 의 stops.txt, stop_times.txt 에만 들어간다. `collect` 는 바꾸지 않는다(선만 꺼낸다).
- 보고서(JSON 출력)에 `waypointRoutes`, `waypointsInserted`, `waypointMissing` 추가.
### `tago_route_watch.sh`
- 파이썬: `$HERE/venv/bin/python` 이 있으면 그것, 없으면 3단계에서 "h3 venv 없음" 으로 멈춘다(조용히 셀 판정을 건너뛰지 않는다).
- 3/3 단계를 `compare_tago_gps.py --feed deployed="$FEED" --gps "$D/pos.jsonl" --cells --deviations-geojson "$D/deviations.geojson" --waypoints-out "$D/waypoints.tsv" --waypoint-feed deployed` 로 바꾼다.
- 4단계 추가: `waypoints.tsv` 의 노선 중 `routes.tsv` 에 없는 노선을 shape_only 행으로 덧붙이고, 그 노선의 정류장 행을 `stations.tsv` 에 덧붙인다(기존 awk 와 같은 방식). 덧붙인 노선 수를 출력한다.
- GPS 수집 대상은 지금처럼 정류장이 바뀐 노선 + 대조군 30개다. 대조군에서 이탈이 나오면 그 노선도 위 4단계로 고칠 목록에 들어간다(122 는 정류장이 안 바뀌어 대조군으로만 걸린다).
### `build_otp_graph.sh` 단계 2l (:422~439)
- `$TAGO_REFRESH/waypoints.tsv` 가 있으면 `make_tago_lines.py prepare` 에 `--waypoints` 를 넘긴다.
- apply 와 check_stop_shape_distance 다음에, waypoints.tsv 와 `$TAGO_REFRESH/pos.jsonl` 이 둘 다 있으면 `compare_tago_gps.py --feed old="$step_in" --feed new="$BUILD/tago.gtfs.zip" --gps pos.jsonl --cells --report "$DEPLOY_DIR/tago-gps-cells.json"` 를 돌리고, 경유점 노선마다 new 의 이탈 구간 0개, new p90 ≤ old p90 + 5m 가 아니면 노선 목록을 찍고 exit 1(작은 판정 스크립트 `check_waypoint_fix.py` 또는 compare 의 `--require-fixed` 옵션, 구현자 선택).
- 빌드 기계 파이썬에 h3 가 없으면 이 확인 단계에서 멈춘다(waypoints.tsv 가 없으면 h3 불필요).
### `test_tago_refresh.py` (GpsTest :373, LinesTest :397 옆)
- GpsCellsTest
  - 굽은 길 1분 간격(점 사이 400m) 궤적 = 이탈 0 (산 질러가기 가짜 방지)
  - 평행한 다른 길 1.3km 를 차량 2대가 지남 = 구간 1개, 한 대만 = 0
  - 노선 선 위 궤적 = 0
  - city_quality: 도시 노선 4개 중 3개 이탈 = lowGps, 4개 중 1개 = 아님
  - pick_waypoints: 최대 3개, 서로 200m 이상, after_stop 이 점의 node
- LinesTest 에 waypoint 삽입: 순서, 순환 노선 반복 정류장에서 after_ord 로 위치 고르기, 못 찾은 행 집계, --waypoints 없을 때 산출물이 지금과 같음
- compare: --cells 없을 때 보고서 키가 지금과 같음
### VPS
- `/root/apps/nextroute/tools/tago-watch/` 에 새 `gps_cells.py`, 바뀐 스크립트 복사. 같은 곳에 `python3 -m venv venv && venv/bin/pip install h3==4.5.1`. cron 줄은 그대로.

## 작업 순서
- [ ] 1. gps_cells.py + GpsCellsTest (spike6 로직 이식, 상수 고정)
- [ ] 2. compare_tago_gps.py --cells, --deviations-geojson, --waypoints-out + 테스트. 합격 2, 3 확인
- [ ] 3. make_tago_lines.py --waypoints + 테스트
- [ ] 4. 122 로 pfaedle 로컬 실행(아래 합격 4). 실패하면 멈추고 보고(경유점 고르기 규칙 재검토)
- [ ] 5. build_otp_graph.sh 2l 연결 + 확인 단계
- [ ] 6. tago_route_watch.sh 3, 4단계
- [ ] 7. 전체 테스트, PR, 머지
- [ ] 8. VPS 복사와 venv, 수동 1회 실행(2시간 GPS)으로 deviations, waypoints 생성 확인
- [ ] 9. 오늘 밤 #685, #686 재빌드 refresh 디렉터리에 waypoints.tsv, pos.jsonl 포함(그래프 교체는 사용자 실행, 새벽, 진행 여정 0)

## 새 라이브러리
- h3(Python, 4.5.1): 육각 셀 변환, 이웃(grid_disk), 경계. 직접 구현하면 육각 좌표계와 이웃 계산을 새로 짜고 검증해야 해서 비용이 크다. 감시와 확인 단계에만 쓰고 운영 서버(Java)는 쓰지 않는다. 구현 노트에 한 줄 남긴다.

## 가정
- 정류장은 그대로 두고 선만 바꾸는 shape_only 모드가 있다: `apply_gbis_routes.py:88`, `:529~537`, `:768`; `make_tago_lines.py:72` (확인)
- pfaedle 입력은 make_tago_lines prepare 가 쓰는 임시 GTFS 이고, collect 는 shapes 만 꺼낸다: `make_tago_lines.py:81~125` (확인)
- pfaedle 은 stop_times 의 모든 정류장을 지나도록 선을 맞춘다. 가짜 정류장이 도로에서 수십 m 떨어져도 가까운 도로에 붙는다: 미확인 → 작업 4 에서 확인
- TAGO GPS 행에 node, ord 가 있다: 12-13 pos.jsonl `{"t":…, "rid":"BSB5200122000", "v":…, "lat":…, "lon":…, "ord":8, "node":"BSB205770503"}` (확인)
- node 는 feed 정류장 id 에서 `BS_TAGO_` 를 뗀 값과 같다: feed stops.txt `BS_TAGO_BSB517700000 중곡` (확인, 122 한 노선만)
- 감시 스크립트는 VPS 에서 cron(화 10:00)으로 돈다: `crontab` 줄, 구현 노트 `### 배포` watch cron (확인)
- VPS 파이썬 3.10.12, h3 없음, venv 가능 (2026-12-14 ssh 확인)
- 그래프 재빌드는 `build_otp_graph.sh --tago-refresh DIR` 이고 DIR 에 routes.tsv, stations.tsv 가 필요하다: `build_otp_graph.sh:224~229` (확인)
- 12-13 GPS 와 교체 전 피드는 로컬에 있다: `data/tago-gps-20261213/pos.jsonl.gz`, `data/input/…-seoulbus-pathways.gtfs.zip`, `…-pathways-tagofix.gtfs.zip` (확인)

## 합격 기준
1. `cd tools/transit-routing-benchmark/runner && <h3 있는 python> -m unittest test_tago_refresh` 전부 통과. GpsCellsTest 5개 이상 포함.
2. 12-13 GPS 재생: `compare_tago_gps.py --feed old=<…-pathways> --feed new=<…-tagofix> --gps pos.jsonl --cells --report r.json` 에서 창원 제외 이탈 노선(먼 이탈 포함)이 old = {BSB5200122000, BSB5200124000, BSB5200161000, BSB5291506000, DJB30300150}, new = {BSB5200122000}. new 에서 경유점 대상(먼 이탈 아님)은 122 하나. (구현 중 수정: 기존 정차, 종점 거름을 같이 쓰면 창원 이탈은 15노선 중 3개라 lowGps 는 걸리지 않는다. 그 3개는 FAR_M 으로 먼 이탈 처리)
3. 같은 실행에 `--waypoints-out w.tsv --waypoint-feed new`: w.tsv 에 BSB5200122000 행이 2개 이상, after_stop 이 BSB517700000 또는 BSB518380000. 창원 노선 행 0(먼 이탈이라).
4. 122 를 shape_only + w.tsv 로 prepare → pfaedle(빌드 스크립트와 같은 이미지, OSM) → collect 한 선을 넣은 피드로 2번을 다시 돌리면 122 이탈 0, p90 이 교체 후 피드의 122 p90 + 5m 이하. 선이 서쪽 길(경도 128.909 부근, 위도 35.150~35.158)을 지난다.
5. --waypoints 없이 prepare 한 임시 GTFS 는 지금 코드 산출물과 파일 단위로 같다(테스트로 확인).
6. --cells 없이 compare 를 부르면 보고서 키가 지금과 같다(테스트로 확인).
7. build_otp_graph.sh 2l 확인 단계: 경유점 노선 중 하나라도 이탈이 남으면 exit 1 과 노선 id 출력(테스트용 작은 피드나 dry-run 으로 1회 확인, 방법은 노트 `### 검증` 에 적는다).
8. VPS 수동 실행 1회: 출력 디렉터리에 deviations.geojson, waypoints.tsv 가 생기고 venv 없이 돌리면 3단계에서 멈춘다.
9. 재빌드 후(오늘 밤 또는 다음 재빌드) 다음 주 cron 결과에서 122 이탈 0.

## 배포
- 운영 서버 jar, compose 변경 없음. VPS tools 복사, venv. 그래프는 다음 재빌드에 실린다(교체는 사용자 실행).
