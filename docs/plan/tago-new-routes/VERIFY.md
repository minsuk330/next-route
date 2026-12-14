# VERIFY: tago-new-routes

## verify-spec 1차 (2026-12-14, Opus 서브에이전트, 트리 d6281025 + 미커밋 PLAN)

### 지적과 처리
1 | major | 실행함 | bus-runtime-coefficients.json regions | 도시 속도 출처가 "2d 보정 반영" 이라고 했지만 광주, ③ 도시는 2d 대상 아님(광주 KTDB 중앙값 20.9km/h) → 고침: 가정 6, 배경, SUMMARY 문구 수정, 보고서에 속도 출처 기록
2 | major | 경로 따라감 | build_otp_graph.sh:238, :501, :159 | --from-zip 리허설 출력 이름이 운영 피드(-tagofix)와 같아 덮어씀, 2m 접미사 없음, --from-zip 조건에 빠짐 → 고침: -tagonew 접미사, 기존 이름 거부(2l 에도), --from-zip 조건 추가
3 | major | 실행함 | make_tago_lines.py:23-43, check_stop_shape_distance.py | 기존 정류장은 피드 좌표 유지인데 선은 TAGO 좌표로 맞춤, 150m 넘는 차이 19개로 빌드 전체 실패 위험 → 고침: --feed-coords 로 pfaedle 입력도 피드 좌표, 남는 150m 초과 노선은 stopFarFromLine 으로 제외(10% 넘으면 exit 1), 테스트 추가
4 | major | 실행함 | calendar.txt | 주말 배차 노선의 평일 service 미정, B1 그대로면 주말 겹침 → 고침: M_WD/M_SA/M_HO 규칙 명시, B1 과 섞지 않음, 테스트
5 | minor | 실행함 | tago-refresh/routes.tsv:95 KJB208 | 광주 노선이 2l 목록에도 있음 → 고침: replace-prefix 도시 줄도 2l 임시 사본에서 뺌
6 | minor | 실행함 | trips.txt | 옛 KJB 운행 id 와 새 id 모양 같음 → 고침: 처리 순서(속도→삭제→추가→중복 검사) 명시
7 | minor | 경로 따라감 | apply_route_colors.py:47-50 | 색 복사가 4단계에 덮임 → 고침: 문장 수정
8 | minor | 줄만 | 합격 7, 8 | 비교 기준 피드 단계 없음, 좌표 미정 → 고침: 작업 5(a) 2l 만 리허설 추가, 합격 8 좌표 3쌍 명시

### 확인 못 함
- 광주 정류장 좌표 차이: KJB 덤프 없음 → 작업 1 뒤 리허설 보고서(stopFarFromLine)로 확인
- 광주 노선의 다른 접두사 정류장: 2026-12-14 운영 DB 덤프로 확인, 4,402개 전부 KJB (해소)
- getRouteInfoIem 주말 칸, 빈 노선 비율: 작업 1 에서 확인

verify-spec: FAIL

## verify-spec 2차 (같은 검증자, 고친 PLAN 대조)
- 1차 1~8, 가정 6: 전부 닫음
- 새 지적 1 | minor | 작업 5(a) 출력 이름이 운영 피드와 같아 새 거부 장치에 막힘 → 고침: 입력을 …-pathways-rehearsal.gtfs.zip 으로 복사해 사용
- 새 지적 2 | minor | 합격 8 "모두" 가 시외, 주변 시군 노선까지 걸림 → 고침: BR_TAGO_KJB 구간만 판정, 1개 이상 조건
- 새 지적 3 | minor | PLAN 정해 주실 것 절과 SUMMARY 롤백 줄이 본문과 안 맞음 → 고침: "결정됨" 절로 바꾸고 단어 통일, SUMMARY 롤백 줄 수정
- 확인 못 함: 광주 정류장 전부 KJB(운영 DB 덤프 근거, 검증자는 운영 접근 금지). 덤프는 2026-12-14 메인 세션에서 실행, 4,402개 전부 KJB

verify-spec: PASS

## codex (L 티어 2차 검토)
- 실행 안 됨: codex-companion task 400 "The 'gpt-6.2-sol' model is not supported when using Codex with a ChatGPT account"(model_not_in_accessible_catalog). 기본 모델 설정 문제. 판정 없음. 설정 고친 뒤 재실행 필요

## verify-spec 2차 검토자 (Codex 대신 새 Opus, 2026-12-14)
1 | major | 실행함 | add_seoul_routes.py:119 | 정차 이중 계산(도시 속도에 정차 포함 + 10초 추가, 광주 +12%, 전주 +28%) → 고침: 속도 = 선 길이 / (시간 - 10초 x (정류장 - 1)), 총 시간 테스트
2 | major | 실행함 | 도시 속도 | 전주 47.7, 경산 37.0, 울산 35.9, 안동 35.1km/h 비현실 → 고침: 12~30km/h 자르기 + 보고, replace 노선은 자기 옛 운행 우선
3 | minor | 줄만 | check_stop_shape_distance.py:83 | 2m 검사에 --baseline 주면 같은 id 옛 운행이 문제를 가림 → 고침: --baseline 없이, 필터는 같은 함수 사용
4 | minor | 줄만 | make_tago_lines read_stations | waypoint 행 제외 규칙 없음 → 고침: 명시 + 테스트
5 | minor | 줄만 | 합격 3, 10% 규칙 | 추가 수 등식이 빠짐 하나에 깨짐, 10% 범위 불명 → 고침: 추가 + 이유별 빠짐 = 367, 10% = stopFarFromLine + noLine, noInfo 30% 넘으면 작업 1 에서 멈춤
6 | minor | 줄만 | 합격 8, 9, 11 | 날짜, API, 로그 패턴 없음 → 고침: 2027-01-06 08:00, GET /api/route/search, docker logs grep " ERROR " 교체 전후 비교
7 | minor | 줄만 | 배포 | 입력, 출력 이름, 롤백 없음 → 고침: 명령, 예상 이름, cron, 롤백 절차 추가
- 가정: 틀린 것 없음. 확인 못 함 = 광주 정류장 전부 KJB(운영 DB, 메인 세션 확인), TAGO 빈 정보 비율(작업 1)

verify-spec: PASS
