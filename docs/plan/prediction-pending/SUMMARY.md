# 예측 시간 초과 표시 + 앱 지연 조회

## 뭘 하나
경로 검색에서 시간이 모자라 버스 도착 예측을 못 붙인 칸을 "차 없음" 대신 새 상태 `PREDICTION_PENDING`(정류장·순번 포함)으로 내려준다. 앱은 그 칸만 `/api/transfer/predict` 로 다시 물어 채운다.

## 왜
예측 호출 24%가 검색 예산(1.5초) 잔여 부족으로 끊기고, 그 칸이 "오는 차 없음"으로 잘못 보인다. ml-serve 는 정상.

## 핵심 결정
- 새 상태값 `PREDICTION_PENDING` (사용자 결정. 기존 LIMITED 재사용 기각 — 의미 섞임)
- 앱 지연 조회까지 한 번에 (사용자 결정. 앱 수정이 어차피 필요)
- 재조회는 기존 단건 API 재사용, seq 추가 전달. 동시 4개·화면 경로만
- 위치 조회·ML 단계의 예산 부족만 대상. 도착 조회 단계는 미결
- 서버 먼저 배포: 옛 앱은 "대기 정보 없음"으로 보임(지금보다 나음)

## 건드는 곳
TransferArrival, TransferArrivalEnricher, 메트릭 / 앱 transit-api.ts, use-pending-transfer-arrivals.ts(신규), route-results-screen.tsx, bus-arrival-message.ts

## 리스크
- 재조회만큼 서울 버스 API 호출 증가(캐시 15초로 대부분 적중 예상)
- 다음 구간 대기 계산은 채운 값 기준으로 다시 하지 않음

## 검증법
서버 enricher 테스트(시간 초과→PENDING, 진짜 차 없음→NO_VEHICLE 유지), 앱 tsc·jest. 운영 합성 검색 응답에서 PENDING+정류장·순번 확인, 잘못된 NO_VEHICLE 0.
