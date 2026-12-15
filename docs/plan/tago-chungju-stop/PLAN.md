# 충주 건국대 후문 정류장 (tago-chungju-stop)

티어 M(설정만, 코드 변경 없음 예상). 운영 반영은 다음 그래프 재빌드.

## 목표
충주 건국대학교(후문.시외방향) CHB272060006 을 TAGO 좌표(피드 좌표에서 553m)로 옮기고, 그 정류장을 쓰는 노선의 선을 새 위치를 지나게 다시 맞춘다. 충주 240(CHB272000786) 갱신이 이 정류장 하나 때문에 막혀 있다(새 선에서 195m).

## 배경 (실측 2026-12-15)
- TAGO 노선 34개가 이 정류장을 쓰고 모두 같은 새 좌표(36.9496572, 127.9079489). 피드에 있는 노선 32개(운행 49), 갱신 목록에 있는 건 240 하나
- 32노선의 detect 값은 대부분 farNew 1, farGone 1(15노선) 또는 2/1(9노선): 이 정류장 말고는 거의 그대로
- 목록 밖 32노선의 옛 모양이 새 좌표에서 367~559m → #691 의 move-stops 가드가 막음(probe4.py)

## 설계
- tago-refresh/routes.tsv 에 32노선 추가(reason stops, farNew, farGone 은 12-15 detect 값). stations.tsv 에 32노선 TAGO 행 추가(12-15 10:00 cron stations-all.tsv)
- 그러면 이 정류장을 쓰는 운행이 모두 목록 안 → other_stops 에서 빠짐 → 2l 이 TAGO 좌표로 옮기고 32노선 선을 pfaedle 로 다시 맞춤. 코드 변경 없음
- 2l 의 기존 가드(stopOffLine, 얼림 반복, spanLength)가 그대로 적용. 가드에 걸린 운행은 옛 운행 유지 → 그 운행이 정류장을 쓰면 정류장도 옛 좌표로 남고 240 이 다시 막힐 수 있음. 리허설 보고서로 확인

## 작업 순서
- [ ] 1. 브랜치 feat/tago-chungju-stop (fresh origin/main)
- [ ] 2. routes.tsv, stations.tsv 32노선 추가
- [ ] 3. 리허설(--report-only, 운영 입력 + --tago-refresh + --tago-new-routes)
- [ ] 4. 대조: 2l perRoute 33노선, stops moved 에 CHB272060006, 바뀐 모양이 충주 노선과 목록 노선 밖에서 없는지, detect
- [ ] 5. 다음 cron GPS 에 충주 노선이 있으면 p90 대조(없으면 보고)
- [ ] 6. 노트, PR

## 가정
1. 2l 은 목록 밖 운행이 쓰는 정류장만 옛 좌표로 얼린다(other_stops, apply_gbis_routes.py run())
2. 목록 안 운행이 모두 갱신되면 정류장은 TAGO 좌표로 옮겨진다(station_votes)
3. stations.tsv 형식 = regional_bus_route_stop 덤프(cron stations-all.tsv 와 같음)

## 합격 기준
1. 리허설 exit 0, 2l over 0, 게이트 degraded 0
2. 2l perRoute: 33노선 rewritten, CHB272000786 unchanged 0
3. 리허설 피드 stops.txt 에서 BS_TAGO_CHB272060006 좌표 = TAGO 좌표
4. 바뀐 운행이 충주 33노선 + 목록 노선(pfaedle 편차 22m 안) 밖에서 0
5. detect: CHB272000786 flagged 아님

## 결과 (2026-12-15 리허설)
- 계획과 다름: 코드 변경이 필요했음. 피드 옛 CHB272000559 가 이 정류장을 쓰는데 TAGO 559 는 다른 노선(210)이라 2m replace 로 넣음. 2l 은 2m 이 지울 노선(info.tsv 첫차 있는 replace)의 운행을 other_stops 에서 뺌(dropped-routes.tsv)
- 167, 547, 585 는 span 을 못 찾아(shapeOnlyOffLine) 정류장을 다시 얼려 reason full
- 리허설 exit 0, 2l over 0(2,298), 2m over 0(6,672), 게이트 308,756 degraded 0. 33노선 rewritten, 786 coveredStations 57/57. BS_TAGO_CHB272060006 36.948498,127.914017 → 36.949657,127.907949(TAGO)
- 배포 피드(stubpartial) 대비 바뀐 운행 3,425: 전부 목록 노선(목록 밖 0). 목록 밖 충주 노선 변화 없음. 비충주 목록 노선 변화는 pfaedle 입력 변화(함정 기록)
- 합격 기준 5(detect) 미실행

## 배포
다음 그래프 재빌드 때. 롤백 = 이전 그래프 디렉터리.
