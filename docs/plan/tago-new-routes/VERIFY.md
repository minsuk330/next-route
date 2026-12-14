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

## verify-code 1차 (Opus, dcbcd190)
1 | minor | 실행함 | runner/add_tago_routes.py:72-82, :291, :320 | routes.tsv 중복 노선이면 route, trip 행이 두 번 나가고 exit 0 | probe_dup.py → rows 2, clashes [] | read_list 에서 중복이면 멈춤
2 | minor | 실행함 | runner/add_tago_routes.py:99-109 | 막차가 배차 격자에 안 맞으면 막차가 빠짐(울산 1115 22:50 → 22:20 이 마지막) | probe → 22:20:00 | 막차 출발 덧붙임
3 | minor | 줄만 | runner/collect_tago_route_info.py:47 | 3자리만 0 채움, 40(00:40) 같은 값은 noInfo | - | zfill(4)
- 합격 2 PARTIAL(노트 확정에만 있음), 8 MISSING(기록 없음), 9~12 MISSING(배포 뒤)
- 경계 MISSING: feed has no service, 쉘 거부, 2l 목록 걸러내기(awk), info.tsv 파싱, TAGO_NEW_ROUTES 기본값
- 확인 못 함: 리허설 (a) 피드(디스크에 없음, 운영 tagofix 로 대체 비교), gtfs-out 이 HEAD 코드인지(빌드 23:31, 커밋 23:34)

verify-code: FAIL dcbcd1902aba4dd82f1ef2075834deb831bbda22

### 처리 (1차)
- 1, 2, 3: 고침(0b84523a) + 테스트(test_route_listed_twice_fails, test_last_bus_kept_off_grid, CollectInfoTest)
- 합격 2: 노트 ### 검증 에 옮겨 적음. 합격 8: 로컬 OTP 실행 결과를 노트 ### 검증 에 적음(23:58 빌드, KJB 구간 22개 전부 새 번호)
- 합격 9~12: 교체 뒤 운영 확인 항목이라 PR 전 범위 밖(작업 8, 9)
- 경계 feed has no service: 테스트 추가(test_missing_service_fails). info.tsv 파싱: CollectInfoTest
- 경계 쉘 거부, 2l 걸러내기, 기본값: 기각. 쉘 단위 테스트 틀이 없고 리허설 (a), (b) 실행으로 확인함(2l 172 → 158, 플래그 없을 때 (a) 는 2m 없이 끝남)
- gtfs-out 코드 시점: 23:31~23:34 사이 바뀐 것은 노트와 PLAN 뿐(git diff 로 확인 가능), 0b84523a 코드로 2m 재실행 결과는 노트에 있음

## verify-code 2차 (같은 검증자, dcbcd190..a5ef8a5d)
- 1, 2, 3 닫힘. 합격 2, 8 DONE(노트 근거). 9~12 는 교체 뒤 운영 항목(작업 8, 9)이라 PR 전 범위 밖으로 판단
- 쉘 거부, 2l 걸러내기, 기본값 기각 수용
- 참고(범위 밖): cell('startvehicletime','0') → 0000(00:00). 지금 info.tsv 에 이 값 없음

verify-code: PASS a5ef8a5dff3b496dd704cc6fe72dbe5443347117
