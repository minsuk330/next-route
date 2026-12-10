# 예측 시간 초과 표시 + 앱 지연 조회 (prediction-pending)

티어 M. 서버 PR 1개(next-route) + 앱 PR 1개(nextroute-mobile). 사용자 결정 2026-12-08: 새 상태값(나) + 앱 지연 조회(B).

## 배경 (실측 2026-12-08)
- 7일 `/predict` 467건 중 111건(24%) 실패. 실패 호출 평균 0.26s·최대 1.04s 에 끊김 — ml-serve 3s 제한이 아니라 **남은 검색 예산**이 HTTP timeout 으로 쓰임(`TransferArrivalEnricher.java:429` → `MlArrivalPredictorAdapter.java:83`).
- 환승 도착 단계 예산 `transfer-arrival.deadline-ms`=1500(운영 env 덮어쓰기 없음). 도착·위치 조회 뒤 ML 이 마지막이라 잔여만 받음. 성공 /predict 평균 0.37s.
- ML 결과가 없으면 lane 이 `NO_VEHICLE`("오는 차 없음")로 나감(`TransferArrivalEnricher.java:566, 597`) → **틀린 표시**. 위치 조회를 예산 부족으로 건너뛴 경우(`callPos` 188행 → error → positions 빈 목록 → 566행)도 같음.
- ml-serve 자체: 재시작 0, CPU 0.2%, 오류 로그 0.

## 가정
- A1. 옛 앱은 모르는 status 를 받아도 깨지지 않는다: `transferWaitRows`(bus-arrival-message.ts) 는 waitSeconds null 이면 status 무관 "대기 정보 없음", `route-eta.ts isUsableBoardingWait` 는 AVAILABLE/APPROXIMATE 만 사용. 런타임 스키마 검증 없음.
- A2. 서버에서 `TransferArrival.Status` 를 exhaustive switch 로 쓰는 곳은 컴파일러가 잡는다. 의미 분기는 `TransferPredictionInterpreter:89`(LIMITED) 뿐이고 새 값과 무관.
- A3. `GET /api/transfer/predict`(SingleTransferPredictor) 는 같은 (stopId=enricher 의 ctx.stopId, routeId, seq=lc.targetSeq, userArrivalAt) 로 같은 답을 낸다: 실시간 → 위치 → ML, 예산 2500ms. 도착·위치는 Redis 15s 캐시라 검색 직후 재조회는 대부분 캐시 적중.
- A4. 앱의 `fetchTransferPrediction` 은 seq 없이 부른다. seq 를 넘기면 `existsByRouteIdAndStopIdAndSeq` 로 검증 후 그대로 쓴다.

## 서버 (next-route)
1. `TransferArrival.Status` 에 `PREDICTION_PENDING` 추가. 주석: "요청 예산이 끝나 이 lane 의 답을 못 채움. stopId·seq 로 /api/transfer/predict 를 다시 부르면 된다."
2. `TransferArrival` 에 nullable `String stopId`, `Integer seq` 추가(맨 끝, additive). PENDING 일 때만 채우고 나머지는 null. 생성자 호출부(`new TransferArrival(` main 3곳 + 테스트) 갱신 — noResult/buildAvailable 헬퍼 경유.
3. `TransferArrivalEnricher` — 예산 부족을 진짜 실패와 구분:
   - 3d 위치 조회: `callPos` 가 `remainingMs <= 0` 이면 deadline 표식(BusQueryResult 에 새 outcome 대신 `Set<String> deadlineCutRoutes` 에 routeId 기록), 위치 호출이 timeout 으로 실패해도 기록.
   - 3e ML: `remainingMs <= 0` 로 건너뜀 또는 예외(`MlPredictionException` timeout 포함 전부) → `mlCut = true`.
   - 3f `pickMlResult`: (positions 비었고 routeId ∈ deadlineCutRoutes) 또는 (mlCut 이고 유효 차량 ≥1) → `PREDICTION_PENDING`(source NONE, stopId=ctx.stopId, seq=lc.targetSeq). 그 외는 지금처럼 NO_VEHICLE.
   - 도착 조회(3b) 예산 부족은 범위 밖(지금 상태 유지) — 미결에 기록.
4. 로그: ML timeout 경고는 유지하되 메시지에 `remainingMs` 를 넣음. 메트릭 `transfer_arrival_pending_total`(Counter, tag stage=pos|ml) 추가 — 얼마나 자주 넘기는지 보고 예산 조정 판단.
5. 테스트(`TransferArrivalEnricherTest` 계열):
   - ML 예외 → 유효 차량 있는 lane = PENDING + stopId·seq 채움.
   - ML 정상, 차량 없음 → NO_VEHICLE 유지(회귀).
   - 위치 조회 예산 부족 → PENDING.
   - 위치 정상 빈 목록 → NO_VEHICLE 유지.
   - JSON 직렬화: 새 필드 stopId·seq 가 응답에 나가고 PENDING 아닐 땐 null.
6. 검증: `./gradlew compileJava test --tests '*TransferArrival*' --tests '*SingleTransferPredictor*' --tests '*TransferPredict*'`.

## 앱 (nextroute-mobile)
7. `transit-api.ts`: status union 에 `'PREDICTION_PENDING'`, transferArrivals 에 `stopId?: string | null; seq?: number | null`. `fetchTransferPrediction` 에 선택 `seq` 인자.
8. 새 훅 `use-pending-transfer-arrivals.ts`: 검색 응답에서 PENDING lane(stopId 있음) 을 모아 `fetchTransferPrediction` 병렬(동시 최대 4, 화면에 있는 경로만, react-query key = ['transfer-prediction', stopId, routeId, seq, userArrivalAt], staleTime 30s). 결과를 `TransferArrival` 모양으로 바꿔 해당 lane 을 덮은 응답을 돌려줌(source/status/predictedArrivalAt/waitSeconds/vehicleId/modelVersion). 실패·비성공 응답은 PENDING 그대로 → "대기 정보 없음".
   - userArrivalAt 이 지금+40분 넘으면 부르지 않음(서버 400, `max-future-minutes`).
9. `route-results-screen.tsx`(및 결과 카드) 가 훅 결과를 써서 `getPrimaryBoardingWait`·`transferWaitRows` 가 채워진 값으로 다시 계산. PENDING 동안 라벨 "예측 불러오는 중"(`transferWaitRows` 에서 status 분기).
10. 테스트: 훅 merge 단위 테스트(PENDING→AVAILABLE 덮음, 실패 시 유지, 40분 초과 미호출), `transferWaitRows` PENDING 라벨.
11. 검증: `npx tsc --noEmit && npx jest src/features/transit`.

## 배포 순서
- 서버 먼저(옛 앱은 A1 로 안전, "대기 정보 없음" 표시 — 지금의 틀린 "차 없음"보다 나음). 앱은 OTA 없음 → 다음 빌드에 포함.
- 배포 후: 컨테이너 로그·메트릭 `transfer_arrival_pending_total` 확인, 합성 검색 응답에 PENDING + stopId 확인.

## 리스크
- 재조회가 서울 버스 API 호출을 늘림(캐시 미적중 시 lane 당 도착·위치 1회). 동시 4·화면 경로 한정으로 묶음.
- 다음 구간 대기(`onwardWaits`, basisLaneIndex)는 PENDING lane 기준으로 다시 계산하지 않음 — 앱이 채운 값과 다음 구간 기준이 어긋날 수 있음(미결).

## 합격 기준
- 서버 테스트 5개 통과, 기존 enricher 테스트 회귀 없음.
- 앱 tsc + jest 통과.
- 운영: ML timeout 로그가 난 검색의 응답에 해당 lane status=PREDICTION_PENDING, stopId·seq 채워짐(로그·합성 응답으로 확인). NO_VEHICLE 로 잘못 나가는 경우 0.

## 미결
- 도착 조회(3b) 예산 부족도 PENDING 으로 할지.
- 예산 1.5s 조정은 pending 메트릭 1주 본 뒤 판단.
