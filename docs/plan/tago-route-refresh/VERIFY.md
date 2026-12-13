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
