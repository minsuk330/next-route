# 구현 노트

구현 중 발견한 사항을 append-only 로 누적하는 실측 로그. 규칙은 `CLAUDE.md` 의 "구현 노트" 절 참고.

- PLAN.md = 무엇을 할지(승인 산출물) / 이 파일 = 실제로 뭐가 튀어나왔는지(실측)
- 틀린 항목은 삭제하지 말고 `~~취소~~ 이유` 로 덮어쓴다
- 컨텍스트 압축 직후 첫 행동으로 이 파일을 읽는다

## 템플릿

```markdown
## YYYY-MM-DD <작업 slug>
### 확정
- 코드만 봐선 안 나오는 결정·계약
### 함정
- <증상> ← <원인> / <가드>
### 좌표
- path/To/File.java:123 — 무엇의 진입점인지
### 미결
- 결정 안 된 것 + 왜 미뤘는지
### 배포
- 마이그레이션 번호 / 플래그 기본값 / 설정 키
### 검증
- 실제로 돌린 명령과 결과
```

---

## 2026-08-13 journey-reroute-accept (Phase 6 ⑤ PR-1·PR-2)

### 확정
- **합성 순서 뒤집기가 옳았다**(codex 지적). 시험이 추가 결함 하나를 더 잡음: 교체 시작점이 원본
  구간 **한가운데**(RIDE 단계)면 짝 대기 단계만 앞에 남아 종류는 같은 채 다른 노선을 가리킨다 →
  `snapshot-unmappable` 로 거절. 가드: `cut == subPathIndexOf(fromLegIndex - 1)`
- `journey_event.eventId` 는 **UUID 타입**이라 문자열 결정론 키를 못 쓴다 →
  `UUID.nameUUIDFromBytes("reroute-accept:{proposalId}:{candidateId}")`
- **마이그레이션은 .gitignore 화이트리스트**에 넣어야 커밋된다(`!src/.../V43__*.sql`). 안 넣으면
  조용히 untracked 로 남아 CI·다른 개발자 환경에서 컬럼이 없다
- Testcontainers IT(`AbstractJourneyOutboxPostgresIT` 계열)는 **flyway 를 끄고 `@Sql` 로 마이그레이션을
  나열**한다. 새 마이그레이션은 그 목록 3곳(StoreIT·ExpiryIT·SchemaIT)에도 넣어야 한다

### 함정
- `journey_notification` 에는 `available_at` 칸이 없다(`scheduled_at`·`expires_at`·`logical_checkpoint_key`·
  `delivery_key` 가 필수) — IT 픽스처 작성 시 주의
- 새 포트를 컨트롤러에 주입하면 기존 `@WebMvcTest` 가 빈 부족으로 전부 깨진다 → `@MockBean` 추가

### 좌표
- application/journey/service/JourneyRevisionComposer.java:75 — 합성→재컴파일→앞 구간 검사
- application/journey/service/RerouteAcceptTxService.java:90 — 세션 잠금→조건부 update→재확인→반영
- domain/journey/entity/JourneyLeg.java:copyToRevision — 진행도·증거·시각 복제(빌더로는 불가)

### 배포
- **V43 수동 배치 대상**. `journey.reroute.enabled` 계속 false

### 검증
- `./gradlew test --tests '*Reroute*' --tests '*Journey*'` 통과(composer 6 + acceptIT 9 포함)

## 2026-08-13 journey-subway-station-chain (M7 PR-1)

### 확정
- 지하철 역 체인은 **새 데이터 소스가 필요 없다.** ODsay `passStopList` 가 이미
  `SubPathResult.stations` 로 들어와 route snapshot 에 얼려져 있다. geometry 서비스가
  안 내려주고 있었을 뿐이다
- **`StopGeometry.stopId` 를 지하철에서는 비운다.** ODsay `StationResult.stationID` 와
  서울 실시간 `statnId` 는 다른 ID 공간이다. 값을 실으면 언젠가 둘을 비교하는 코드가 생기고
  그때는 아무것도 일치하지 않는다. 실시간 쪽 대조는 **역 이름**으로 한다
- `StopGeometry` 를 지하철·버스 공용으로 쓴다. 앱이 하는 일이 같다 —
  순서대로 늘어놓고, 남은 개수를 세고, 마지막이 내릴 곳인지 본다
- **revision 처리는 손댈 게 없었다.** `snapshotOf(journey, revision):359` 가 이미
  `journey_revision.route_snapshot` 을 먼저 보고 세션은 1번 개정본 폴백일 때만 쓴다.
  PLAN 이 걱정한 "세션 것을 직접 읽는" 경로는 애초에 없다. 다만 지하철 체인이 그 경로를
  타는지는 회귀 시험으로 고정했다(`subwayStationsFollowTheCurrentRevision`)

### 좌표
- application/journey/service/JourneyNavigationGeometryService.java:107 — RIDE_SUBWAY 분기
- application/journey/service/JourneyNavigationGeometryService.java:189 — subwayStations() 본체
- application/journey/dto/JourneyNavigationGeometry.java — StopGeometry 계약(지하철 stopId=null)

### 배포
- 마이그레이션 없음, 설정 변경 없음, 플래그 없음
- **응답에 필드가 늘어난다**(지하철 leg 의 `stops`). 기존 앱은 모르는 필드를 무시하므로 안전

### 검증
- `./gradlew test --tests '*JourneyNavigationGeometryServiceTest'` → XML 확인 24건, 실패 0
  (기존 19건 + 신규 5건)
- `./gradlew build` 전체 통과 → 1,634건, 실패 0, 오류 0
## 2026-08-13 m7-subway-train-binding PR-2a (realtimePosition 연결)

### 확정
- position API 키는 **arrival 과 분리**한다(`seoul.api.subway-position-key`, env `SEOUL_SUBWAY_POSITION`).
  PLAN §5 는 "같은 key 라 예산 공유"라고 썼으나 전제가 틀렸다 — 키가 다르다.
  ~~예산 공유~~ 사용자 확인: **서울 지하철 API 는 호출수 무제한**이라 예산 자체가 논점이 아니다
- 위 사실의 파급: PLAN §5 의 "전 노선 폴링 불가 → 감시 집합이 PR-2 의 전제" 논거가 **약해진다**.
  감시 집합은 이제 *필수*가 아니라 *낭비 절감*이다(CPU·Redis 쓰기량). PR-2b 착수 전 재검토 대상
- **ODsay `wayCode` 와 서울 `updnLine` 은 값 규칙이 다르다.** 기존
  `SubwayRealtimeArrivalReader.toDirection` 은 ODsay wayCode 용이라 **재사용 금지**.
  서울 updnLine 은 공식 명세상 `0=상행/내선`, `1=하행/외선` 이고, 기존 코드의
  `wayCode == 1 ? 상행 : 하행` 과 **부호가 반대**다. 별도 정규화기로 분리한다
- 응답 봉투는 arrival 과 같은 모양이다 — `errorMessage.code == "INFO-000"` 이 성공,
  목록 키만 `realtimeArrivalList` → `realtimePositionList` 로 다르다
- 포트가 `List` 가 아니라 **envelope**(`SubwayPositionFetchResult`)를 돌려준다.
  빈 목록만으로는 "정상인데 열차가 없음"과 "호출 실패"를 가를 수 없고, PR-2b 의
  COMPLETE/PARTIAL/FAILED 판정이 그것에 걸려 있다

### 함정
- 서울 API 응답의 `recptnDt` 는 "최종수신시간"이지 사건 발생 시각이 아니다 ← 공식 명세 /
  가드: 시각을 점이 아니라 구간으로 다루고 하한을 과거로 넓힌다(PLAN §PR-2 시각 모델)
- `lastRecptnDt`(날짜)와 `recptnDt`(시간)가 **별도 필드**로 온다. 실응답에서 `recptnDt` 가
  full datetime 인지 시각만인지 확인 전까지 파싱을 단정하지 않는다

### 미결 (실호출 1회로 해소되는 것들)
- `updnLine` 실제 값 공간 (`0/1` 명세 vs 실응답)
- `recptnDt` 포맷과 실제 지연 분포 → `sourceLagBudget`
- `trainSttus=3` 의 `statnId` 가 전역인지 다음 역인지
- `realtimePosition` 미지원 노선 목록
- 로컬 `env/api.env` 는 값이 비어 있어 **실측은 VPS 또는 키 주입 필요**

### 좌표
- infrastructure/adapter/out/api/subway/dto/SubwayApiResponse.java:27 — 성공 판정 규칙(INFO-000)
- infrastructure/adapter/out/api/subway/SeoulSubwayApiAdapter.java:326 — 재시도/차단 호출 패턴
- application/subway/service/SubwayRealtimeArrivalReader.java:145 — ODsay wayCode 용 방향 변환(재사용 금지)

### 확정 (구현하며 굳은 것)
- **위치 API 결과는 캐시하지 않는다.** `CachedSubwayApiAdapter` 는 "같은 역을 여럿이 동시에
  묻는다"를 합치려고 있는데, 위치는 수집기 하나가 노선마다 한 번 부르는 경로라 합칠 중복이 없다.
  오히려 캐시를 끼우면 수집 주기보다 오래된 위치를 새 관측으로 착각해 없던 전이를 만든다
- **위치 호출은 실패해도 예외를 던지지 않고 값(`FAILED`)으로 돌려준다.** 도착정보
  (`callArrivalApi`)는 재시도 끝에 예외를 던지는데, 위치는 노선마다 부르므로 한 노선의 실패가
  예외로 번지면 그 tick 의 나머지 노선까지 통째로 못 받는다
- `PARTIAL` 1차 판정은 `errorMessage.total != rows.size()`. rowCount 중앙값 비교는 PR-2b 로 미룸
- 차단기 키는 `seoul-subway-position:{lineId}` — 노선별. 공통 키면 한 노선 오류가 전 노선을
  하루 막는다(`ApiCallBlocker` 는 하루 단위 차단)
- `SubwayTrainStatus`/`SubwayExpressType` 는 모르는 값을 예외가 아니라 `UNKNOWN` 으로 받는다.
  외부 API 가 코드를 늘리는 순간 수집이 죽으면 안 된다

### 좌표
- application/subway/service/SubwayDirectionNormalizer.java — updnLine → 도착정보 표기. **여기 한 곳만 고친다**
- application/subway/service/SubwayLineIdMapper.java:toLineName — line_id → 호선명(위치 API 경로용)
- application/subway/dto/SubwayPositionFetchResult.java — COMPLETE/PARTIAL/FAILED 봉투
- infrastructure/adapter/out/api/subway/SeoulSubwayApiAdapter.java:getRealtimePosition — 호출 본체
- infrastructure/adapter/out/api/subway/SeoulSubwayApiAdapter.java:callPositionApi — 재시도(예외 대신 null)

### 검증
- `./gradlew compileJava` 통과
- `./gradlew test --tests '*SubwayLineIdMapperTest' --tests '*SubwayDirectionNormalizerTest' --tests '*SubwayPositionDtoTest'` 통과
- `./gradlew build -x test` 통과

### 실측 (2026-08-13 18:55~18:58, 로컬 실호출)
2호선 10초 간격 7회 + 6개 노선 1회씩.

**노선 지원 — 전부 됨**

| 호선명 | code | rows | subwayId | 급행(directAt=1) |
|---|---|---:|---|---:|
| 1호선 | INFO-000 | 95 | 1001 | 19 (20%) |
| 2호선 | INFO-000 | 56 | 1002 | 0 |
| 9호선 | INFO-000 | 45 | 1009 | 18 (40%) |
| 수인분당선 | INFO-000 | 48 | 1075 | 6 |
| 신분당선 | INFO-000 | 19 | 1077 | 0 |
| 우이신설선 | INFO-000 | 17 | 1092 | 0 |
| GTX-A | INFO-000 | 14 | 1032 | 0 |

- `subwayId` 가 **내부 line_id 와 동일**하다. `toLineName` 왕복이 실제로 성립
- `errorMessage.total` == `realtimePositionList.size()` 였다(56/56, 95/95 …). PARTIAL 1차 판정 근거로 쓸 수 있다
- 응답에 `beginRow/endRow/curPage/pageRow/rowNum/totalCount/selectedCount` 가 섞여 오지만 전부 무시해도 된다

**`updnLine` = `0`/`1` 확정 + 뜻 검증**
- 2호선 60초 사이 실제 역 이동으로 방향을 판정했다. `updnLine=0` 인 열차들이
  신당→상왕십리, 사당→낙성대, 구로디지털단지→대림, 영등포구청→당산, 이대→아현 로 움직였다.
  전부 **내선순환** 진행 방향이다. `updnLine=1` 은 그 반대(충정로→아현, 대림→구로디지털단지, 을지로4가→을지로3가)
- 즉 `0=상행/내선`, `1=하행/외선`. **`SubwayDirectionNormalizer` 매핑이 맞다**(추정이 아니라 실측으로 확인됨)

**열차 identity**
- `(subwayId, updnLine, trainNo)` 중복 **0건**. `trainNo` 단독도 2호선 안에서는 유일했다
- 다만 노선 간 중복은 이 표본으로 반증되지 않는다 — identity 에 노선·방향·운행일을 유지한다

**지선이 같은 lineId 로 온다**
- 2호선 종착역: 성수종착 50, 성수지선 2, 신설동 2, 까치산 1, 신도림지선 1, 신도림 1, 성수 1
- 성수지선·신정지선이 `subwayId=1002` 로 섞여 온다. **`statnTnm` 으로 갈라야 한다**

**상태 전이 실관측 (60초, 공통 56대)**
- `1→2` 14, `2→1` 16, `0→1` 6, **`0→2` 2**, `1→0` 2
- **`0→2` 가 실제로 있다** — ENTERING 다음 ARRIVED 없이 바로 DEPARTED. 도착을 못 보고 지나칠 수 있다.
  설계가 `ENTERING` 도 선행 근거로 인정한 것이 맞았다
- `1→0` 2건은 **둘 다 역 이동을 동반**했다(건대입구→성수, 선릉→삼성). 같은 역에서의 상태 역행이 아니다
- 60초 동안 사라진 열차 0, 새로 등장 2

### 함정 (실측으로 드러남 — 설계 무게중심이 바뀐다)
- **원천 갱신이 초 단위가 아니다.** 열차별 `recptnDt` 증가폭 p50 **56초**, p90 84초, max 103초.
  60초 동안 열차별 갱신 횟수 분포 = {0회:4, 1회:32, 2회:18, 3회:2}
- **`recptnDt` 자체가 현재보다 뒤처져 있다.** now − recptnDt = min 56s / p50 91s / p90 118s / max 153s
- 배치가 통째로 갱신되지 않고 **롤링**이다(10초 tick 마다 31→0→0→27→0→17대 변경)
- 결과: **관측 시간 해상도 ≈ 60~90초.**
  러시아워 배차 2분(120초)과 같은 자릿수라, 관문 `e1 + S < e2 - S` 는 `120 > 2×(60~90)` 이 되어
  **거의 항상 실패**한다 → t0 단독 고정은 러시아워에 사실상 불가능.
  **L4(다음 역 정차 후행 확정)가 보조가 아니라 주력이다**
- 파생: **1~2초 폴링은 완전한 낭비.** 원천이 60~90초마다 바뀌는데 그보다 빨리 물어봐야 같은 값이다.
  10~15초면 충분하고, 그러면 20노선 전량 폴링도 1.3 req/s 수준이라
  **감시 집합(`subway:watch`)의 존재 이유가 거의 사라진다** → PR-2b 대폭 단순화 가능

### 미결 (해소됨)
- ~~`updnLine` 실제 값 공간~~ → `0`/`1` 확정, 뜻까지 실측 검증
- ~~`recptnDt` 포맷~~ → `"yyyy-MM-dd HH:mm:ss"` full datetime. `lastRecptnDt` 는 `"yyyyMMdd"` 날짜만
- ~~`realtimePosition` 미지원 노선~~ → 시험한 7개 노선 전부 지원
- `trainSttus=3`(전역출발) 은 이번 표본(2호선 60초)에 **한 건도 없었다**. 판단 보류 — 여전히 보조 근거로만

## 2026-08-13 m7-subway-train-binding PR-2b (수집기 + 전이 로그)

### 확정
- **`subway_segment.departStationId`/`arriveStationId` 에는 ID 가 아니라 역 *이름*이 들어 있다.**
  엔티티 javadoc 은 "출발역 ID" 라고 적혀 있지만 거짓이다 — `SubwayStaticDataService:148` 이
  `info.departStationName()` 을 넣는다. `SubwaySegmentLookup` 도 이름으로 조회한다.
  그래서 인접 판정도 **이름**으로 한다(위치 API 가 `statnNm` 을 주므로 성립)
- **인접 판정을 `SubwaySegmentLookup` 에 얹지 않고 `SubwayStationAdjacency` 를 새로 팠다.**
  저쪽은 `travelTime == null` 인 구간을 **통째로 버린다**. 인접 판정이 그걸 물려받으면
  소요시간이 없는 구간의 이동이 전부 "순간이동"으로 보여 출발 확정이 막힌다
- **인접 판정은 방향을 가리지 않는다.** 전이 추적기는 전역이라 여정 맥락이 없다.
  여기서 할 수 있는 것은 "맞닿아 있는가"까지고, "우리 진행 방향의 다음 역인가"는 PR-4 몫이다.
  이 단계의 목적은 **순간이동(회차·차량기지·역행) 차단**이다
- **정적 데이터가 없으면 `isAdjacent` 는 항상 false** → 출발 확정이 아예 안 나온다.
  모르는 것을 인접이라 답하면 순간이동을 출발로 읽으므로 이쪽이 안전하다
- **Redis 색인을 둘로 나눴다.** PLAN 은 `trainlog` 하나였지만 질의 축이 둘이다 —
  출발은 **역** 기준(`subway:dep:{date}:{line}:{dir}:{station}`), 도착은 **열차** 기준
  (`subway:arr:{date}:{line}:{dir}:{trainNo}`). 하나로 두면 한쪽이 전수 조회가 된다
- 직전 위치(`subway:pos:{date}:{line}` HASH)는 JSON 이 아니라 구분자 문자열이다.
  노선당 수십 대 × 회차마다 전량 재기록이라 파싱 비용이 수집 주기에 그대로 얹힌다
- **쓰는 쪽이 수집기 하나**(노선 순차)라는 전제로 "읽고 지우고 쓴다"에 잠금을 두지 않았다.
  쓰는 곳이 늘면 이 전제가 깨진다 — Lua 로 묶어야 한다. 클래스 javadoc 에 명시
- 출발 구간 상한이 두 갈래다. 직전이 이미 `DEPARTED` 였으면 `before.receivedAt` 까지로 좁히고,
  놓쳤으면 `now.receivedAt` 까지 넓힌다. 그 넓이가 그대로 불확실성이 된다

### 함정
- `record` 컴포넌트 `quality`(String)에 같은 이름의 enum 반환 접근자를 얹으면 컴파일 에러
  (`no suitable method found for valueOf`) ← 컴포넌트 접근자와 시그니처 충돌 /
  가드: `qualityEnum()` 으로 이름을 달리한다
- **`BUILD SUCCESSFUL` 만으로 시험이 돌았다고 믿으면 안 된다.** 필터가 아무것도 안 잡아도
  성공으로 끝난다 / 가드: `build/test-results/test/*.xml` 의 `tests` 개수를 확인

### 좌표
- application/subway/service/SubwayTrainTransitionTracker.java — 전이 판정 본체
- application/subway/service/SubwayStationAdjacency.java — 순간이동 차단(이름 기준)
- application/subway/service/ServiceDateResolver.java — 04:00 경계(기존 규칙을 한 곳으로)
- application/subway/service/RealtimeSubwayPositionCollector.java — @Profile("worker"), 노선 순차
- infrastructure/adapter/out/cache/subway/RedisSubwayTrainLogAdapter.java — 색인 2개 + TTL
- application/subway/config/SubwayPositionProperties.java — enabled/interval/lines/lag/ttl

### 배포
- 마이그레이션 없음. 설정 키만 추가(`realtime.subway.position.*`), **기본값 전부 off**
- 켤 때 `lines` 를 명시해야 한다 — 비어 있으면 수집기가 아무것도 하지 않는다

### 검증
- `./gradlew compileJava` 통과
- `./gradlew test --tests '*SubwayTrainTransitionTrackerTest' --tests '*ServiceDateResolverTest'`
  → XML 확인: TransitionTracker 16건, ServiceDateResolver 2건, 실패 0
- `./gradlew test --tests '*Subway*' --tests '*ServiceDate*'` → 총 125건, 실패 0, 오류 0
- `./gradlew build -x test` 통과

## 2026-08-13 journey-subway-boarding-evidence (M7 PR-3)

### 확정
- 마이그레이션 번호 **V44/V45** 확정 (V43 은 `add_reroute_proposal_accepted_candidate` 로 이미 사용 중).
  PLAN 이 예측한 번호와 일치
- **고정은 `RIDE_SUBWAY` leg 이 소유한다.** 노선 후보(`journey_leg_route_option`)는 `WAIT_*` 가
  소유하므로 축을 나눈다. 앱이 대기 단계 번호로 보내도 서버가 짝 RIDE 로 옮겨 적고,
  응답에 `legIndex` 를 돌려줘 앱이 다음 요청을 제대로 보내게 한다
- **정차 관측이 먼저 와도 binding 을 연다.** 이동 시작을 놓쳤다고 그 뒤를 통째로 버리면 판정
  기회가 사라진다. 단 그때는 `boardedDetectedAt`·`source` 를 비운다 — 정차만으로 지어내지 않는다
- **기기 시각이 범위 밖이어도 관측을 버리지 않는다.** `detail.clockSuspect=true` 로 표시만 한다.
  버리면 시계가 틀어진 기기는 영영 안내를 못 받고 그 사실을 아무도 모른다
- **`ABANDONED` 단계에는 새 관측을 얹지 않는다.** 사용자가 "안 탔다"고 한 뒤 늦게 온 관측이
  그 결정을 뒤집으면 안 된다
- `USER_RESET` 감사행에 **거부한 열차 identity 를 남긴다**. 이게 없으면 판정기(PR-4)가 같은
  관측을 다시 읽어 방금 거부한 열차를 그대로 고른다
- reset 은 행을 지우지 않고 `PENDING` + `version++` + `resetGeneration++` + 순번 비우기.
  지우면 version 이 0 으로 돌아가 늦게 온 CAS 가 되살아난다

### 함정
- `record` 컴포넌트와 같은 이름의 메서드를 얹으면 컴파일 에러 ← PR-2b 에서 이미 겪음 /
  가드: DTO 검증 메서드는 `isXxx()`·`hasXxx()` 로 이름을 달리한다
- 감사행 unique 에서 `event_type` 을 빼면 `MOVEMENT_START` 와 `STATION_STOP_EPISODE` 의
  1번이 충돌해 한쪽이 조용히 사라진다 ← 둘 다 `kind='EVIDENCE'` /
  가드: IT `movementAndEpisodeShareTheSameSequenceSpace`

### 좌표
- resources/db/migration/V44__create_subway_leg_binding.sql — 고정 상태(1:1, 삭제 안 함)
- resources/db/migration/V45__create_subway_binding_event.sql — 관측·판단 로그 + 후보 원본
- domain/journey/entity/SubwayLegBinding.java — resetByUser()/abandon()/advance*Seq()
- application/journey/service/SubwayBoardingEvidenceService.java — 수신·보정 본체
- application/journey/service/SubwayBoardingEvidenceService.java:rideLegOf — WAIT→RIDE 정규화
- infrastructure/adapter/in/api/journey/JourneySubwayBindingController.java — 3개 엔드포인트

### 배포
- **V44·V45 는 VPS 수동배치 필요** (V18+ untracked convention). 누락 시 프로덕션 깨짐
- 신규 설정 `journey.subway.binding.*`, 기본 off. 지금은 `enabled` 를 아무도 안 읽는다 —
  판정기(PR-4)가 붙을 때 쓴다
- **이 PR 만으로는 상태가 영원히 PENDING** 이다. 판정기가 없어서다. 의도한 기본 상태

### 검증
- `./gradlew test --tests '*SubwayBoardingEvidenceServiceTest'` → XML 확인 17건, 실패 0
- `./gradlew test --tests '*SubwayBindingSchemaIT'` → 12건, 실패 0 (마이그레이션 실제 적용 확인)
- `./gradlew build` 전체 → 1,689건, 실패 0, 오류 0

## 2026-08-14 journey-subway-matcher (M7 PR-4a)

### 확정
- **잠금 대기 상한을 JPA 힌트로 못 건다.** PostgreSQL 에 `FOR UPDATE WAIT n` 이 없어 Hibernate 가
  `jakarta.persistence.lock.timeout` 의 임의 값을 그냥 `for update` 로 떨어뜨린다(0=NOWAIT,
  -2=SKIP LOCKED 만 문장이 된다). 플랜 §2-6b 의 `spring.jpa.properties...lock.timeout: 1000` 은
  **있으나 마나**여서 채택하지 않았다 → 대신 `SubwayBindingLockGuard` 가 트랜잭션 안에서
  `SET LOCAL lock_timeout` 을 직접 건다(`journey.subway.binding.lock-timeout`, 기본 1s)
- **CAS 에서 `confidence` 를 쓰지 않는다.** 플랜 SQL 에는 있었지만 그 값은 "기기가 준 값을 그대로
  옮긴다"가 계약이라 판정기가 덮으면 근거별 오판율을 못 잰다. 상태·열차 identity·version 만 쓴다
- **CAS 를 둘로 나눴다** — `casBind`(열차 identity 포함)와 `casAbandon`(상태만). 하나로 두면
  접을 때 `train_*` 4칸을 어떻게 할지 정해야 하는데, "identity 는 남긴다"(§3-1)와 DB 의
  all-or-none check 를 동시에 만족시키려면 결국 갈라야 한다
- **matcher 입력이 `TrainDeparture` 가 아니라 `SubwayBindingCandidate`** 다. 조회창이 04:00 을
  걸치면 두 영업일을 합쳐 부르는데, 어느 줄이 어느 운행일에서 왔는지는 조회한 쪽만 안다.
  matcher 안에서 다시 유도하면 자정 근처에서 열차 identity 가 하루씩 어긋난다
- 잠금 대기 초과 응답은 **409 `SUBWAY_BINDING_BUSY`** (5xx 아님). `JourneyControllerAdvice` 가
  `PessimisticLockingFailureException` 을 받는다
- 후보 복구는 `binding_version == 현재 version` + `reset_generation` 일치 감사행만 읽는다.
  거부 열차(`USER_RESET`)는 **세대를 가리지 않고** 전부 모은다 — 거부는 누적되는 사실이다

### 함정
- `@Modifying` 질의는 트랜잭션 없이 부르면 `No EntityManager with actual transaction available`
  ← `sweepStale()` 이 `@Transactional` 없이 청소 질의를 불렀다 / 가드: `sweepStale` 에
  `@Transactional`, IT 는 `TransactionTemplate` 으로 감싼다
- Java 17 이라 `List.getFirst()`·`Math.clamp` 없다 ← 둘 다 Java 21 / 가드: `get(0)`·`min/max`
- `IS NOT DISTINCT FROM :param` 은 파라미터 타입 추론이 안 될 수 있다 / 가드: `cast(:x as integer)`
- **잠금을 빼면 시험이 실제로 빨간불이 된다(확인함).** `findForUpdate` → `findByJourneyLegId` 로
  되돌리면 `SubwayBindingConcurrencyIT` 의 "판정이 먼저 커밋되면…"이
  `expected: "PROVISIONAL" but was: "PENDING"` 로 깨진다. 되돌린 뒤 원복함

### 좌표
- application/journey/service/SubwayTrainMatcher.java — 관문·L4 판정(순수 계산기)
- application/journey/service/SubwayBindingMatchService.java — 재료 모으기(트랜잭션 밖) + 감사행 복구
- application/journey/service/SubwayBindingMatchTxService.java — 세션 FOR SHARE → 행 잠금 → CAS → 감사행
- application/journey/service/SubwayBindingLockGuard.java — `SET LOCAL lock_timeout`
- application/journey/service/JourneySubwayStationChainReader.java — 개정본 snapshot 의 계획 역 체인
- domain/journey/repository/SubwayLegBindingRepository.java — findMatchable/findForMatch(SKIP LOCKED)/findForUpdate/casBind/casAbandon/abandonStaleWithoutMovement
- infrastructure/adapter/in/scheduler/journey/SubwayBindingMatchScheduler.java — worker 전용, 60 tick 마다 청소

### 미결
- 관문 숫자 전부 잠정값(실기기 관측 전). 지표 `journey.subway.binding.decisions{reason}` 로 조인다
- 급행·종착역 배제는 MVP 에서 뺐다(플랜 §7). 급행 탑승은 "확인 중"에 머문다
- `findMatchable` 이 `ORDER BY updated_at` 인데 그 정렬을 타는 인덱스가 없다. 미완료 고정은
  진행 중 여정 수에 비례해 작아서 지금은 문제없다 — 늘면 부분 인덱스에 `updated_at` 을 붙인다

### 배포
- **마이그레이션 없음.** V44·V45 가 필요한 칸을 전부 들고 있다
- 신규 설정 `journey.subway.binding.*` 전량 추가, **`enabled` 기본 false 유지**.
  켜려면 PR-2 수집기(`realtime.subway.position.enabled` + `lines`)도 함께 켜야 한다 —
  로그가 없으면 후보가 0 이라 아무 일도 안 일어난다
- 스케줄러는 `worker` 프로필 + `enabled=true` 일 때만 뜬다

### 검증
- `./gradlew test --tests '*SubwayTrainMatcherTest'` → XML 확인 28건, 실패 0
- `./gradlew test --tests '*SubwayBindingMatchServiceTest'` → 8건 / `*TxServiceTest` → 8건, 실패 0
- `./gradlew test --tests '*SubwayBindingMatchIT'` → 13건, `*SubwayBindingConcurrencyIT` → 3건, 실패 0
- `./gradlew test --tests '*SubwayDirectionNormalizerTest'` → 9건, `*SubwayRealtimeArrivalReaderTest` → 2건
- `./gradlew test --tests '*SubwayBoardingEvidenceServiceTest'` → 20건(기존 17 + 잠금 계약 3), 실패 0
- `./gradlew build` 전체 → **1,768건, 실패 0, 오류 0**

## 2026-08-14 journey-subway-binding-lifecycle (M7 PR-4b)

### 확정
- **정리를 기능 스위치에 묶지 않는다.** `journey.subway.binding.enabled` 를 끈 뒤에도 켜져 있던
  동안 만들어진 행은 남는다. 정리까지 스위치를 보면 그 행들이 영영 미완료로 남고 아무도 모른다.
  접는 질의는 대상이 없으면 0행이라 꺼진 상태의 비용은 문장 하나다
- **수명주기 질의에 `clearAutomatically` 를 켜지 않았다.** 부르는 자리가 종료·재탐색 트랜잭션
  한가운데라, 영속성 컨텍스트를 비우면 부르는 쪽이 들고 있던 세션·단계 엔티티가 떨어져 나가
  그 뒤의 변경(`bumpRouteRevision` 등)이 조용히 사라진다. 기존 `cancelPendingByJourneyId` 도
  같은 이유로 `clearAutomatically = false` 다 — 관례를 따랐다
- **접는 것은 단일 UPDATE 문장이라 행 잠금을 따로 잡지 않는다.** PR-4a 의 "이 행을 고치는 모든
  경로가 잠금 조회" 규칙은 *읽고 고치는* 경로(더티체킹)에 대한 것이다. 문장 하나는 읽기·쓰기
  사이가 없어 그 병이 없다
- **계승 → 접기 순서가 계약이다.** 뒤집으면 이어받을 원본이 이미 `ABANDONED` 라 아무것도 안
  옮겨진다. 접기는 `route_revision = oldRevision` 으로 좁혀 방금 만든 새 행을 죽이지 않는다
- **계승 판정을 노선 후보 저장 뒤에 부른다.** 방향(`wayCode`) 비교가 새 단계의 선택 후보 행을
  읽기 때문이다. `saveRouteOptions` 앞에 두면 새 단계의 방향이 항상 null 이라 계승이 전멸한다
- **계승 조건은 타입·`routeId`·`startStopId`·`endStopId`·`wayCode` 전부 일치 + 전부 non-null.**
  모르는 것을 같다고 답하면 결과가 엉뚱한 역 하차 안내다. 빠뜨렸을 때 안전한 쪽이 "고정 없음"
- **새 행은 `version = 0` 이지만 `reset_generation`·관측 순번은 그대로 가져온다.** 플랜은
  version 만 적었는데, 세대를 0 으로 되돌리면 함께 재발행한 근거 감사행(세대 1)을 판정기가
  하나도 못 읽어 확정 경로가 통째로 죽는다
- **`USER_RESET` 감사행도 새 단계로 옮긴다**(플랜 §3-3 이 명시하지 않은 추가). 거부는 누적되는
  사실이라 세대를 가리지 않는데, 감사행은 *단계 번호*로 조회된다 — 안 옮기면 재탐색 한 번으로
  거부 이력이 사라지고 방금 거부한 열차를 다시 고른다
- 재발행하는 감사행의 `binding_version` 은 전부 **0** 으로 다시 적는다(새 행 기준). 옛 값을
  그대로 옮기면 후보 복구의 "현재 version 과 일치하는 판단만 읽는다" 규칙에 걸려 옮기자마자 무효
- **접기에는 감사행을 남기지 않는다**(플랜 §3-1 대로). 사유는 지표
  `journey.subway.binding.lifecycle{event=abandoned,reason}` 로만 갈린다 — 행마다 감사행을
  적으려면 벌크 UPDATE 를 건별 읽기로 되돌려야 하고, 종료 경로가 그만큼 길어진다
- 만료 배치는 `IN (:journeyIds)` 한 문장이다. 여정마다 부르면 배치 하나가 200 왕복이 된다

### 함정
- 저장소 인터페이스에 메서드를 더하면 `SubwayBoardingEvidenceServiceTest` 의 손수 만든 대역
  (`FakeBindingRepository implements SubwayLegBindingRepository`)이 **컴파일 에러**로 깨진다 ←
  4개 추가하며 겪음 / 가드: 새 메서드는 그 대역에도 `UnsupportedOperationException` 로 추가
- 계승 IT 에서 `start_stop_id` 는 정적 데이터가 없으면 **null** 이다(`JourneyTransitIdEnricher`
  가 `resolveStation` 실패 시 null). 그대로 두면 non-null 조건에 걸려 계승이 안 일어나 시험이
  거짓 음성이 된다 / 가드: IT 가 여정 시작 뒤 그 두 칸을 직접 채운다
- 계승 부정 케이스는 **접두 구간으로는 만들 수 없다** — 교체 지점 앞 단계는 `copyToRevision`
  복제라 정의상 항상 동일하다. 그래서 부정 시험은 교체 지점을 지하철 단계 자체로 내려
  (`RemainingPathApply(0, …)`) 새 단계가 버스가 되게 만든다

### 좌표
- application/journey/service/SubwayBindingLifecycleService.java — 접기 3종 + 계승 + 근거 재발행
- application/journey/dto/SubwayBindingAbandonReason.java — 지표 tag 어휘(4값)
- domain/journey/entity/SubwayLegBinding.java:inheritTo — 새 단계용 행 복제(version 0, 세대 보존)
- domain/journey/repository/SubwayLegBindingRepository.java — abandonOpenByJourney/…In/…AndRevision/findBoundOfRevision
- application/journey/service/JourneyCommandService.java — ① 종료 전이
- application/journey/service/JourneyLeaseExpiryService.java — ② 만료 배치(생성자 인자 추가)
- application/journey/service/JourneyStartTxService.java — ③ 여정 갈아타기
- application/journey/service/RerouteAcceptTxService.java — ④ 계승 후 옛 개정본 접기

### 미결
- 계승 뒤 **새 단계에서 L4 확정이 실제로 나는지**는 IT 로 안 봤다. Redis 열차 로그까지 세워야
  해서다. 대신 확정에 필요한 재료가 새 단계에 다 있는지를 고정했다 — 근거 감사행 4종 재발행 +
  `binding_version = 0` + 새 행이 `findMatchable` 에 잡힘
- 계승 동일성 판정의 **음성 분기 중 `routeId`·`wayCode`·역 불일치**는 시험으로 못 눌렀다(위 함정).
  타입 불일치와 `PENDING` 만 실측으로 막았다
- `ring` 삭제는 넣지 않았다(플랜대로). PR-5 가 자기 정리를 같이 가져간다

### 배포
- **마이그레이션 없음.** V44·V45 가 필요한 칸을 전부 들고 있다
- 신규 설정 없음. `journey.subway.binding.enabled` 기본 false 유지 — 수명주기는 스위치와 무관하게 돈다
- 새 지표 `journey.subway.binding.lifecycle{event=abandoned|inherited, reason}`

### 검증
- `./gradlew test --tests '*SubwayBindingLifecycleIT'` → XML 확인 5건, 실패 0
- `./gradlew test --tests '*SubwayBindingRerouteInheritanceIT'` → 4건, 실패 0
- `./gradlew test --tests '*Journey*' --tests '*Reroute*' --tests '*Subway*'` → 761건, 실패 0
- `./gradlew build` 전체 → **1,777건, 실패 0, 오류 0** (PR-4a 1,768 + 신규 9)

## 2026-08-15 m7-pr5-subway-ring 실호출 접지 (서울 실시간 도착 API)

VPS 컨테이너 키로 실호출. 표본 107행(12개 역: 강남·신도림·잠실·동대문·건대입구·서울역·
홍대입구·왕십리·사당·교대·성수·합정), 위치 API 는 2·4·7호선.

### 확정
- **도착 API `btrainNo` 와 위치 API `trainNo` 는 같은 번호 공간이다.** 4개 표본(2·4·7호선)
  교집합 **16/16**, 도착에만 있는 번호 0건. binding 은 위치 API 로 고정하고 ring 은 도착 API 로
  ETA 를 얻는데, 이 축이 어긋났으면 전 구간 STALE 이 될 뻔했다
- **`arvlMsg3` 는 그 열차의 현재 역 이름이다.** "강남 도착"→`강남`, "[3]번째 전역 (청계산입구)"
  →`청계산입구`, "6분 50초 후"→`사당`. **도착 API 하나로 열차 현재 위치까지 얻는다**
- **`barvlDt`(남은 초)는 표본의 절반이 0 이고, 0 의 뜻이 `arvlCd` 에 따라 정반대다**
  - `arvlCd=0`(진입)·`1`(도착) + 0 → **다 왔다**(이벤트)
  - `arvlCd=99`(운행중) + 0 → **미산출**(아직 멀다. 문구가 `[N]번째 전역`)
- `arvlCd` × 문구 실측 (n=107)

  | arvlCd | 뜻 | n | 초 있음 | 문구 |
  |---|---|---|---|---|
  | 99 | 운행중 | 73 | 51 (70%) | `M분 S초 후`(초 있음) / `[N]번째 전역`(초 없음) |
  | 1 | 도착 | 17 | 1 | `X 도착` |
  | 5 | 전역 도착 | 6 | 6 | `전역 도착` (중앙값 120초) |
  | 2 | 출발 | 4 | 0 | `X 출발` |
  | 3 | 전역 출발 | 4 | 3 | `전역 출발` (150초) |
  | 4 | 전역 진입 | 3 | 2 | `전역 진입` (120초) |

- **`[N]번째 전역` 의 N 은 2 이상만 나온다**(실측 2,3,4,5,6,7,9,11,21,32). N=1 자리는
  `arvlCd=3/4/5`(전역 출발·진입·도착)가 차지한다 → **남은 정거장이 이산 스케일로 완결된다**
  (`N번째 전역` N≥2 → 전역 3/4/5 = 1 → 진입·도착 0/1 = 0)
- 방향은 이미 정규화돼 있다. 도착 API `updnLine` = `상행/하행/내선/외선`, 위치 API = `0/1`
  이고 위치 수집기가 저장 시점에 arrival 공간으로 바꿔 넣는다 → `binding.train_direction` 과
  `SubwayRealtimeArrivalReader.select()` 의 필터가 같은 공간

### 함정
- **`SubwayRealtimeArrivalReader.select()` 를 링에 그대로 쓰면 안 된다.** `adjustedSeconds >= 0`
  필터가 있어 `barvlDt=0` 인 **진입·도착 열차를 버린다** → 링이 1.00 을 영영 못 찍는다 /
  가드: 링 조회는 그 필터를 타지 않는 별도 경로
- **`newArrivalSeconds <= 0` 을 "곧 도착"으로 읽으면 안 된다.** PLAN 개정 3(codex 리뷰 반영)이
  그렇게 적었는데 실측이 뒤집었다 — `arvlCd=99` 의 0 은 "3정거장 전"이다. 그대로 두면 멀리 있는
  열차를 90%로 표시한다 / 가드: `arvlCd` 로 먼저 가른 뒤에만 초를 본다
- `arvlMsg2` 파싱은 문자열이라 표기 변경에 깨진다. **1차 판정은 코드값 `arvlCd`**, N 추출은
  보조로만

### 좌표
- infrastructure/adapter/out/api/subway/SeoulSubwayApiAdapter.java:200 — 위치 `item.getTrainNo()`
- infrastructure/adapter/out/api/subway/SeoulSubwayApiAdapter.java:320 — 도착 `item.getBtrainNo()`
- application/subway/service/SubwayRealtimeArrivalReader.java:100-116 — `select()` 필터(그대로 쓰면 안 됨)
- application/subway/service/SubwayRealtimeArrivalReader.java:159 — `adjustedSeconds` (raw - elapsed)

### 미결
- ETA(초)가 나오는 비율 70%(운행중 기준). 나머지는 `[N]번째 전역` 이라 **구간 초반에는 초가 없다**.
  링을 이산 앵커(`arvlCd`)로 채울지 freeze 로 둘지는 제품 결정

### 추가 실측 (2026-08-15) — 두 원천 교차 검증과 커버리지

**위치 API 와 도착 API 는 같은 것을 가리킨다.** 같은 시각에 긁어 같은 `trainNo` 의 현재 역을
대조(2·4·7호선, 교집합 106대): **일치 99 / 불일치 7 (6.6%)**. 불일치는 전부 인접 역이고 전부
`recptnDt` 가 음수 lag(도착 데이터가 4~51초 더 오래됨) — **의미 차이가 아니라 갱신 시차**다.

| 위치 `trainSttus` | 현재 역 일치율 |
|---|---|
| `1` 도착 | 63/64 (98%) |
| `2` 출발 | 29/29 (100%) |
| `0` 진입 | **7/13 (54%)** ← 불일치가 전부 여기 |

**그러나 도착 API 는 전 열차를 커버하지 않는다.** 위치 API 열차 177대 기준(2·4·5·7·9호선):

| 노선 | 위치 열차 | 도착에 없음 | 인접행 있음 | 먼 역만 | 인접행 중 초 있음 |
|---|---|---|---|---|---|
| 2호선 | 39 | 1 | 38 | 0 | 46/46 |
| 4호선 | 46 | 1 | 44 | 1 | **28/84 (33%)** |
| 7호선 | 30 | 1 | 29 | 0 | 44/44 |
| 5호선 | 35 | 2 | 33 | 0 | 50/59 |
| 9호선 | 27 | 1 | 18 | **8 (30%)** | 25/25 |
| 합 | 177 | **6 (3%)** | **162 (91%)** | 9 (5%) | 193/258 (74%) |

역당 행 수는 **4행이 최빈**(417개 역) = 방향별 2대. 우리 열차가 그 역 기준 상위 2대에 못 들면
목록에서 사라진다. 노선 편차가 크다 — 9호선 30%가 먼 역에서만(급행 추정), 4호선 초 확보율
33%(코레일 직결 구간 추정).

### 확정 (위 실측에서 나온 설계 결론)
- **두 원천을 역할로 나눈다. 위치 API 를 판정에서 완전히 내리면 안 된다.**
  도착 API 만 남은 초를 주지만 3%+5% 는 값이 없고, 위치 API 는 초를 못 주지만 전 열차를 준다

  | 신호 | 주 원천 | 폴백 |
  |---|---|---|
  | 남은 초(0→0.90 보간) | 도착 `barvlDt` | 없음 → freeze + `STALE` |
  | 진입 0.95 / 도착 1.00 | 도착 `arvlCd=0/1` | 위치 `trainSttus=0/1` |
  | 구간 전환(0% 리셋) | 도착 `arvlCd=1` | **위치 `statnNm` 변화** ← 커버리지 안전망 |
  | 열차 identity | 위치(binding 이 이미 씀) | — |

  이 배치면 도착 API 에 안 잡히는 열차도 **구간은 잃지 않는다**. 링이 0% + `STALE` 로 멈추되
  역이 바뀌면 다음 구간으로 정상 진행한다. 도착 하나에만 매달리면 그 여정은 내내 링이 죽는다
- `arvlMsg3`(열차의 절대 현재 역)는 **판정에 쓰지 않는다.** 우리가 쓰는 값은 전부 조회역 기준
  (`arvlCd`·`barvlDt`·`arvlMsg2`)이라 위치 API 와 좌표계를 맞출 필요 자체가 없다
- **도착 ALL 응답은 한 시점 스냅샷이 아니다** — `recptnDt` 가 210종(역마다 수집 시각이 다르다).
  `observedAt` 은 응답 전체가 아니라 **그 행의 `recptnDt`** 를 쓴다(`adjustedSeconds` 가 이미 그렇게 한다)
- 폴링 주기를 **도착·위치 둘 다 15초**로 통일한다. 현재 도착은 10초
  (`application.yaml:303` `realtime.subway.poll-interval-ms`), 위치는 15초. 통일하면 arrival 일일
  호출이 8640 → 5760 회로 줄어 공유 quota 에 여유가 생긴다

## 2026-08-15 m7-pr5a-subway-ring (진행 링 + 스냅샷 확장)

### 확정
- **구간 전환 표시를 따로 두지 않았다. `segmentProgress == 1.00` 자체가 표시다.** PLAN 의
  `SubwayRingState` 에 없던 칸을 더할 뻔했는데, 이동 중 상한 0.90 / 진입 0.95 는 실제 도착
  사건 없이는 만들어지지 않으므로 1.00 이면 도착을 본 것이다 → 다음 tick 이 그 값을 보고
  구간을 넘긴다(`SubwayRingState.arrivedAtNextStation()`)
- **`arvlCd=2`(조회역 출발)도 구간 전환이다.** PLAN 표에는 없던 경우다. 우리는 언제나 바로
  다음 역만 조회하므로 "그 역을 출발했다" = 이미 지났다는 뜻이라 target 을 +1 한다
- **남은 초를 값으로 들고 다니지 않고 `recptnDt + barvlDt` 절대 시각으로 바꿔 저장한다.**
  `adjustedSeconds`(raw - elapsed)를 안 쓰는 이유 두 가지 — ①`ALL` 응답은 행마다 `recptnDt`
  가 달라 "지금부터 N초"가 아니라 "그때부터 N초"다 ②앱이 앵커로 보간하므로 어차피 절대
  시각이 필요하다. 결과로 `select()` 의 `adjustedSeconds>=0` 필터 문제를 우회하는 것이
  아니라 **그 경로 자체를 안 탄다**(`SubwayRingSignalReader` 가 스냅샷을 직접 읽는다)
- **역 이름 해석은 `SubwayRingStationResolver` 한 곳에서 한 번만.** 그 뒤의 판정은 전부
  `statnId`. 노선별 `Map<정규화이름, statnId>` 를 메모리에 캐시하되 **빈 표는 캐시하지 않는다**
  — 정적 데이터 적재 전에 캐시하면 그 노선이 재시작 전까지 영영 해석되지 않는다
- **스냅샷 조립은 "지금 화면이 지하철일 때만" 고정 한 건을 더 읽는다.** 단계마다 읽으면 정확히
  N+1. `WAIT_SUBWAY` 면 짝 `RIDE` 를 메모리에서 찾아 붙여 질의를 더 만들지 않는다
- **링 정리는 `abandonOpen`/`abandonOpenOfRevision` 세 자리에 `afterCommit` 으로 얹었다.**
  재탐색은 계승 뒤에 `abandonOpenOfRevision` 이 불리므로 그 경로도 함께 덮인다
- PLAN §6 의 `journey.subway.ring.keys` 지표는 **안 넣었다**. 키 수를 세려면 `SCAN` 이 필요한데
  그건 이 PR 이 금지한 것이다. TTL 회귀는 `RedisSubwayRingAdapterIT` 의 `getExpire` 단언으로
  잡는다

### 함정
- **`DestinationNormalizer` 는 끝 "역"을 한 번만 뗀다.** 시험 픽스처에서 마스터 이름을
  `중간역역` 으로 두면 `중간역` 이 되고 계획 이름 `중간역` 은 `중간` 이 되어 안 맞는다 /
  가드: 표기 흔들림은 괄호 접미사(`중간역(2호선)`)로 시험한다
- **시험 환경에서 `journey_leg.route_id` 는 `2호선` → `1002` 로 해석돼 채워진다**
  (`JourneyTransitIdEnricher` + `SubwayLineIdMapper.resolveOdsay`). 처음엔 null 일 거라
  의심했는데 아니었다 — 링 IT 는 그 값을 읽어 `subway_station` 을 심는다
- `JourneySnapshot` 에 필드를 더하면 `withEta()` 가 조용히 떨어뜨린다. `of()` 시그니처는
  건드리지 않고 `withSubwayGuidance()` 를 따로 뒀다 — `of()` 를 고치면 시험 6개가 깨진다
- `SubwayLegBindingRepository` 에 메서드를 더하면 `SubwayBoardingEvidenceServiceTest` 의
  손수 만든 `FakeBindingRepository` 가 컴파일 실패한다(추상 메서드 미구현)

### 좌표
- application/journey/service/SubwayRingCalculator.java:105 — `next()` 본체(코드→초 순서)
- application/journey/service/SubwayRingCalculator.java:88 — `targetStationSequence()`
  (갱신기가 조회할 역을 여기서만 정한다)
- application/journey/service/SubwayRingSignalReader.java:85 — 도착 스냅샷 직접 조회
- application/journey/service/JourneySubwayGuidanceComposer.java:57 — 스냅샷 조립 진입점
- infrastructure/adapter/out/cache/journey/RedisSubwayRingAdapter.java:44 — 저장 Lua(값+TTL+색인)
- domain/journey/repository/SubwayLegBindingRepository.java:57 — `findRingTargets` (CONFIRMED 만)

### 미결
- `freshnessWindow` 120초는 잠정값. 실기기 관측 전에는 근거 없음
- UI 역행 금지가 앱에 실제로 걸려 있는지 미확인. 서버는 앵커 단조까지만 보장한다
- PR-5b(V46 토큰·V47 outbox·FCM 발송)는 모바일 토큰 등록 확인 후 착수

### 배포
- **마이그레이션 없음**(PR-5a). 최신은 여전히 V45
- 신규 설정 `journey.subway.ring.*` — `enabled` 기본 false
- **기존 설정 변경 1건**: `realtime.subway.poll-interval-ms` 10000 → **15000**
  (위치 수집기와 주기 통일. 도착 API 일일 호출 8640 → 5760)
- 켜는 순서: `realtime.subway.enabled` + `realtime.subway.position.*` →
  `journey.subway.binding.enabled` → `journey.subway.ring.enabled`

### 검증
- `./gradlew test --tests '*SubwayRingCalculatorTest'` → **21 tests, 0 failures**
  (XML 5개 합산: 본체 11 + Nested 2/3/2/3)
- `./gradlew test --tests '*RedisSubwayRingAdapterIT'` → **6 tests, 0 failures** (Testcontainers Redis)
- `./gradlew test --tests '*SubwayRingIT'` → **11 tests, 0 failures**
- `./gradlew test --tests '*JourneySubwayGuidanceIT'` → **9 tests, 0 failures**
- `./gradlew test --tests '*Journey*' --tests '*Subway*'` → 98 classes / **720 tests, 0 failures**
- `./gradlew build` → 263 classes / **1824 tests, 0 failures**

---

## 지하철 도착정보 — 미산출 열차 표기 (feat/subway-arrival-prev-station)

### 확정
- **`barvlDt`(남은 초) 0 은 "0초 남음"이 아니라 미산출이다.** 뜻이 `arvlCd` 에 따라 갈린다 —
  진입·도착(0/1)이면 사건, 전역류(3/4/5)·운행중(99)이면 "거리로만 답했다". 어느 쪽이든
  더할 시각이 없다. `SubwayRealtimeArrivalReader.adjustedSeconds()` 는 이제 `raw <= 0` 에
  **null**(모름)을 준다. 0 을 흘리면 경과시간을 뺀 음수가 되어 지나간 열차로 둔갑한다
- **지나간 열차의 근거는 초가 아니라 `arvlCd=2`(조회역 출발)다.** 초는 *진짜 예정 시각이
  있었는데*(raw>0) 그마저 넘겼을 때만 부차적 근거
- **거리(`stationsAway`)는 서버가 확정해 내려 준다.** `arvlMsg2` 파싱을 클라이언트에 맡기지
  않는다 — 원천이 문구 표현을 한 번 바꾸면 모든 화면이 동시에 깨진다
- 응답 계약에 `stationsAway` 추가: 조회역 진입·도착=0, 전역류=1, 운행중은 `[N]번째 전역`
  파싱, 그 밖(출발·미상)=null. **`arrivalSeconds` 가 null 이어도 열차를 감추면 안 된다**
- 코드가 답할 수 있는 자리에서는 문구를 보지 않는다(코드 우선). 문구는 `ENROUTE` 에서만 읽음
- ~~segment 로 미산출 열차의 ETA 를 추정~~ 이번 범위에서 제외. 사용자 결정=표기만.
  필요 부품 4개가 빔(아래 미결)

### 함정
- **미산출 열차가 목록에서 통째로 사라짐** ← `select()` 의 `adjustedSeconds >= 0` 필터가
  `0 - 경과초 = 음수` 를 "지나갔다"로 읽음. 실측 표본의 **절반**이 `barvlDt=0` 이라 피해가 큼.
  가드 = `SubwayRealtimeArrivalReaderTest.keepsTrainWhoseEtaIsNotComputed`
- **필터를 초 기준으로 그냥 풀면 지나간 열차까지 통과하는 반대 회귀.** `arvlCd=2` 명시 판정이
  같이 들어가야 함. 가드 = `dropsTrainThatAlreadyDepartedQueriedStation`
- 여정 예측 경로(`WaitSubwayArrivalPredictor`·`SubwayBoardingTimeEstimator`)는 `hasSeconds()`
  로 거르므로 **동작 불변**. 예전엔 목록에서 빠졌고 지금은 목록에 있으나 초가 null 이라 무시됨
- `SubwayRingSignalReader` 클래스 주석이 옛 필터(`adjustedSeconds >= 0`)를 설명하고 있었음 →
  `arvlCd=2` 기준으로 갱신. 그 판단("select() 를 안 쓴다")은 그대로 유효
- 테스트에서 `given(...)` 인자 안에서 mock 을 또 스터빙하면 `UnfinishedStubbingException`.
  변수로 먼저 빼야 함 (`SubwayArrivalQueryServiceTest.givenStation`)

### 좌표
- application/subway/service/SubwayRealtimeArrivalReader.java:104 — `hasPassed` 필터
- application/subway/service/SubwayRealtimeArrivalReader.java:150 — `hasPassed` 본체
- application/subway/service/SubwayRealtimeArrivalReader.java:172 — `adjustedSeconds`, `raw<=0 → null`
- application/subway/service/SubwayStationsAway.java:41 — `resolve(code, arvlMsg2)` (신규)
- application/arrival/dto/SubwayArrivalResponse.java:28 — `stationsAway` 필드
- application/arrival/service/SubwayArrivalQueryService.java:80 — 응답 조립부

### 미결
- segment 기반 ETA 추정에 빠진 부품 4개:
  ① `arvlMsg3`(열차 현재 위치 역명)이 `SubwayRealtimeTrain` 까지 안 옴(`toTrain` 둘 다 누락)
  ② N홉 누적 합산기 없음(`SubwaySegmentLookup` 은 인접 1칸만)
  ③ 정차시간(dwell) 데이터 없음 — 역당 20~30초 과소추정
  ④ `travelTime == null` 구간을 `SubwaySegmentLookup.reload()` 가 버림 → 그 구간 끼면 합산 불가
- `SubwayRealtimeQueryService.adjustArrivalSeconds()`(별도 엔드포인트)는 여전히 0 으로 clamp.
  같은 함정을 안고 있으나 이번 범위 밖

### 배포
- **마이그레이션 없음.** 최신은 여전히 V45
- 설정 변경 없음
- **클라이언트 영향**: `arrivalSeconds: null` 인 열차가 목록에 새로 나타난다. 앱이 초 없는
  열차를 안 그리면 화면이 그대로다 — `stationsAway`/`currentMessage` 표기 대응 필요

### 검증
- `./gradlew compileJava` → 성공
- `./gradlew test --tests '*SubwayRealtimeArrivalReaderTest*' --tests '*SubwayStationsAwayTest*'
  --tests '*SubwayArrivalQueryServiceTest*'` → **18 tests, 0 failures**
- `./gradlew test --tests '*Test'` → 1467 tests, **1 failed (기존 무관)**
  - 실패 = `SubwayDataServiceTest.flow_test` — `Schema-validation: missing column [deleted_at]
    in table [subway_ring_push_outbox]`. 작업트리에 딸려 있던 **PR-5b 미커밋 엔티티**
    (`SubwayRingPushOutbox`, untracked)의 마이그레이션 미작성 탓. 이 브랜치와 무관
  - 같은 원인으로 `@SpringBootTest` 계열 IT 79개가 컨텍스트 기동 실패(전량 동일 스택)

## 2026-08-15 m7-pr5b-subway-live-activity (Live Activity 토큰 + push outbox + 발송)

### 확정
- **`ApnsConfig.payload["aps"]` 는 `Aps` 객체가 아니라 그 안의 Map 이 펴져서 들어간다.** SDK 가
  빌드 시점에 `aps.getFields()` 를 꺼내 넣는다. 시험에서 `Aps.fields` 를 찾으려다 실패해서 알았다
  — payload 계약 시험은 `payload.get("aps")` 를 **바로 Map 으로** 캐스팅한다
- **`aps_timestamp` 를 칼럼으로 들고 `GREATEST(지금, 직전+1)` 로 채번한다.** PLAN 은 "sequence 와
  같은 원천에서 파생"만 요구했다. 실제 시각에 붙여야 APNs 가 다른 알림과 견줄 수 있는데 같은
  초에 두 건이 나가면 값이 같아져 순서가 사라진다 → 직전보다 반드시 1 크게 만들어 **단조성과
  실시간성을 함께** 지킨다. 채번은 INSERT ... SELECT 한 문장 안에서 한다
- **`ON CONFLICT DO NOTHING` 이 경합의 정답이다.** 워커 둘이 같은 여정을 동시에 계산하면 순번
  unique 나 대기 unique 에 걸리는데, 그것은 "누가 더 새 걸 넣었다"는 뜻이라 예외가 아니다.
  던지면 그 tick 전체가 죽는다
- **종료 outbox 는 부르는 쪽 트랜잭션에 올라탄다**(`REQUIRES_NEW` 아님). 링 삭제를 `afterCommit`
  으로 미룬 것과 방향이 다른 이유 — 링은 Redis 라 롤백이 안 되지만 이건 같은 DB 행이라 함께
  커밋되거나 함께 되돌아갈 수 있다. `afterCommit` 도 아니다: 커밋과 콜백 사이에 죽으면 그
  종료는 영영 안 만들어진다(outbox 를 쓰는 목적이 그 창을 없애는 것)
- **종료 프레임은 마지막으로 보낸 payload 를 그대로 쓰고 `updatedAt` 만 새로 찍는다.** 진행률을
  1.0 으로 채우지 않는다 — 종료는 하차로만 오는 것이 아니라 lease 만료·갈아타기로도 온다
- **보낸 적 없는 여정에는 종료 행을 만들지 않는다.** 지울 화면이 없다
- **재탐색(`abandonOpenOfRevision`)에서는 종료를 보내지 않는다.** Activity 는 여정 단위라 이어진다
- signature 는 **뭉갠 값**으로 만든다(도착 예정 30초 버킷 + 진행률 0.05 눈금). 정확한 시각을
  넣으면 재앵커마다 바뀌어 결국 15초마다 push 한다. 중요 이벤트(다음 역·국면·신선도)는 안 뭉갠다
- 토큰은 **journey 단위**. leg/binding 축을 더하면 계승마다 재등록이 필요해 push 가 끊긴다.
  낡은 payload 는 outbox 의 `binding_version` + 발송 직전 대조가 막는다

### 함정
- **`LiveActivityPushPort` 를 relay 에 필수 의존으로 넣으면 push 를 끈 기본 설정에서 부팅이
  죽는다.** 어댑터가 `push.enabled AND sender=fcm` 일 때만 뜨기 때문 / 가드: relay 는
  `ObjectProvider` 로 받고 `push.enabled` 를 먼저 본다. 켜 놓고 창구가 없는 조합은
  `SubwayRingPushWiringValidator` 가 부팅에서 읽을 수 있는 문장으로 막는다
  (시험 `SubwayLiveActivityTokenIT` 가 이 사고를 잡아 줬다)
- **`BaseEntity` 를 상속하면 `deleted_at` 칼럼이 없으면 스키마 검증에서 부팅이 죽는다.**
  V47 에 안 넣었다가 걸렸다 / 가드: 쓰지 않아도 칼럼은 둔다(V40 과 같은 관례)
- **Jackson 은 `BigDecimal("0.4500")` 을 `0.45` 로 직렬화한다.** payload 시험에서 자릿수를
  그대로 기대하면 깨진다
- 링 tick 에서 relay 를 부르지 않는다 — 외부 왕복이 링 계산을 밀어낸다. 스케줄러가 따로다
- `SubwayLegBindingRepository` 에 메서드를 더하면 `SubwayBoardingEvidenceServiceTest` 의
  손수 만든 Fake 가 또 컴파일 실패한다(PR-5a 에 이어 두 번째)

### 좌표
- application/journey/service/SubwayRingPushDecider.java:56 — 보낼지 판정 + signature
- application/journey/service/SubwayRingPushEnqueueService.java:69 — 링 변화 → 대기열
- application/journey/service/SubwayRingPushRelayTxService.java:76 — **발송 직전 재확인**(이 PR 최대 난소)
- domain/journey/repository/SubwayRingPushOutboxRepository.java:97 — 채번 INSERT(순번+timestamp)
- domain/journey/repository/SubwayRingPushOutboxRepository.java:186 — 실패 원자 판정(CASE 3갈래)
- infrastructure/adapter/out/notification/FcmLiveActivityPushAdapter.java:96 — Message 조립(계약 전부)

### 미결
- 앱이 `props.updatedAt` 과 `aps.timestamp` 중 무엇으로 순서를 가리는지 미확인
- 앱이 재탐색 뒤에도 같은 Activity 를 유지하는지 미확인(유지 전제로 만들었다)
- `push.ttl` 2분·`maxAttempts` 3 은 잠정값

### 배포
- **V46·V47 VPS 수동배치 필수**(V44·V45 와 같은 untracked 관례). 파일 전문은 PR 본문에 붙였다
- 신규 설정 `journey.subway.ring.push.*` — `enabled` 기본 false
- **켜는 순서**: `journey.notification.sender=fcm`(+ 자격증명 마운트) → `journey.subway.ring.enabled`
  → **모바일 토큰 등록 확인** → `journey.subway.ring.push.enabled`
- push 를 켰는데 sender 가 noop 이면 **부팅이 막힌다**(의도된 fail-fast)
- 신규 의존성 없음 — `ApnsConfig.setLiveActivityToken` 이 firebase-admin 9.10 에 실재(javap 확인)

### 검증
- `./gradlew test --tests '*SubwayRingPushPayloadFactoryTest'` → **6 tests, 0 failures**
- `./gradlew test --tests '*SubwayRingPushDeciderTest'` → **12 tests, 0 failures**
- `./gradlew test --tests '*FcmLiveActivityPushAdapterTest'` → **11 tests, 0 failures**
- `./gradlew test --tests '*SubwayRingPushIT'` → **20 tests, 0 failures**
- `./gradlew test --tests '*SubwayLiveActivityTokenIT'` → **9 tests, 0 failures**
- `./gradlew build` → 272 classes / **1900 tests, 0 failures**

#### 정정 (같은 날)
- 위 `### 검증` 의 `./gradlew build` 수치 ~~272 classes / 1900 tests~~ 는 **다른 브랜치 위에서
  잰 값이다**. 작업 중 이 작업 트리가 다른 세션에 의해 `feat/subway-arrival-prev-station`
  (PR #155)로 바뀌어 있었고, 커밋이 그 위에 얹혔다. fresh main 기준으로 옮겨 다시 재니
  **271 classes / 1885 tests, 0 failures**(차이는 PR #155 이 더한 시험)
- 함정으로 남길 것: **한 작업 트리를 두 세션이 공유하면 `git checkout -b` 뒤에도 브랜치가
  바뀌어 있을 수 있다.** 커밋 직후 `git log --oneline -2` 로 부모를 확인한다 / 가드: PR 생성이
  "No commits between main and <branch>" 로 실패하면 이 상황부터 의심한다

### 리뷰 반영 (sonnet, PR #156)
- **blocker 실재했다.** `resolveFailure` 가 `DataIntegrityViolationException` 을 잡고 **같은
  트랜잭션에서** `markSkipped` 를 다시 쓰려 했다. PostgreSQL 은 문장 하나가 실패하면 트랜잭션을
  통째로 abort 하고 이후 모든 문장을 25P02 로 거절한다 — savepoint 없이는 복구 쓰기가 불가능하다.
  실제로는 그 두 번째 문장이 또 던져서 배치 루프까지 예외가 올라가고, 지표는 정상 결말을
  `failed/exception` 으로 기록하고 있었다 / 가드: 충돌을 **그대로 던지고**(트랜잭션 롤백)
  트랜잭션 <b>밖</b>인 `SubwayRingPushRelayService.resolve()` 가 새 트랜잭션으로 `SKIPPED` 처리.
  정리 자체의 실패도 그 건만 죽도록 삼킨다
- **N+1 실재.** relay 가 토큰마다 `pushTokenRepository.findById` → 배치 100 × 기기 수만큼 단건
  조회가 2초마다 돌았다 / 가드: `findAllById` 로 행마다 한 번
- **lease 만료 배치에 여정 수만큼 왕복을 얹고 있었다.** 바로 옆 주석이 "외부 호출이나 다른 계산을
  끼우면 만료 하나가 커넥션 풀을 마르게 한다"고 경고하는 자리였다 / 가드: 종료 enqueue 를
  **배치 2문장**으로 바꿈(`skipOpenUpdatesByJourneyIn` + `enqueueTerminalByJourneyIn`).
  `DISTINCT ON (journey_id)` + window `max()` 로 여정별 마지막 행과 채번을 한 번에 집는다
- 그 결과 **자바 쪽 종료 프레임 조립을 지웠다**(`terminalContentState`). 같은 변환이 두 벌이면
  한쪽만 고쳐지는 순간부터 종료와 진행이 다른 모양으로 나간다. 쓰이지 않게 된
  `decider.terminal()` 과 `findFirstByJourneyIdOrderBySequenceDesc` 도 함께 제거
- **PG jsonb 는 수치 표기를 원본 그대로 보존한다**(`0.4500`). 자바 경로는 재직렬화하며 `0.45` 로
  정규화했었다 — SQL 경로가 오히려 더 충실하다. 대신 키 순서가 안 지켜지므로 payload 단언은
  문자열 `contains` 가 아니라 **파싱해서 값으로** 해야 한다
- 리뷰가 "통과"로 확인한 것: 순번·timestamp 단조 / 발송 직전 재확인(최신성+세대) / 종료 접점
  구분(재탐색 제외) / payload 두 겹·단위 분리 / 토큰 비노출 + 조건부 deactivate / 부팅 안전성

### 검증 (리뷰 반영 후)
- `./gradlew test --tests '*SubwayRingPushIT'` → **22 tests, 0 failures**
- `./gradlew build` → 271 classes / **1885 tests, 0 failures**

### 리뷰 nit 도 닫음 (앞선 "이번 결함 아님" 판단을 뒤집는다)
- ~~payload factory 가 하위 계약을 그대로 신뢰하는 것은 PR-5a 의존이라 이번 결함이 아니다~~
  → **넘길 게 아니었다.** `props` 에 null 이 하나라도 들어가면 앱 디코딩이 통째로 실패하고
  **조용히 무시**된다(실패 응답도 안 온다). 이 PR 이 내내 막으려는 실패가 정확히 그 모양인데,
  거기에만 방어가 없었다
- 가드: `SubwayRingPushEnqueueService.isRenderable()` 이 넣기 전에 non-optional 값을 확인한다.
  비면 `incomplete_ring` 으로 세고 **순번을 태우지 않는다**
- **`estimatedNextStationAt` 은 일부러 안 본다** — 없는 것이 정상이고(신호 상실) 그때 앱은
  보간을 멈추기로 돼 있다. 이걸 필수로 넣으면 STALE 구간의 화면이 통째로 안 나간다

### 검증 (nit 반영 후)
- `./gradlew test --tests '*SubwayRingPushIT'` → **24 tests, 0 failures**
- `./gradlew build` → 271 classes / **1887 tests, 0 failures**
## ml/ ↔ nextroute-ml 동기화 (2026-08-17, 브랜치 chore/ml-sync-target-encoding)

### 확정
- `ml/` 은 **서브모듈 아님, ignore 아님**. 메인 repo 가 일반 파일로 추적. `cd ml && git pull` 은 메인 repo 를 당기는 것이라 **하면 안 됨**
- 리모트 이름은 `ml-origin` (https://github.com/minsuk330/nextroute-ml.git). `ml-remote` 아님
- `ml-origin/main` 은 같은 파일들이 **루트**에 있는 subtree split repo. prefix 없이 merge 하면 프로젝트 루트에 `train.py`, `serve/` 가 쏟아진다
- 동기화 방법 = `git merge -X subtree=ml ml-origin/main`. `git subtree pull` 은 unrelated history 라 실패
- 이번 병합 커밋(45cba74) 이후 `ml-origin/main` 이 조상이 되었으므로 **다음부터는 `git subtree pull --prefix=ml ml-origin main` 이 정상 동작**해야 함

### 함정
- unrelated history → 공통 조상이 없어서 공유 파일 8개가 전부 **add/add 충돌**로 뜬다
  (README.md, gate.py, ops/deploy_model.sh, ops/train_local.sh, serve/app.py, serve/test_app.py, split.py, train.py)
- 이번엔 `git diff HEAD:ml 9a0505a` 가 **빈 출력** = 로컬 ml/ 트리가 ml-origin base 와 바이트 동일임을 확인한 뒤
  전부 theirs 채택 → 로컬 손실 0. **다음번엔 이 사전 확인 없이 theirs 채택 금지**

### 좌표
- 병합 결과 27파일 +60582/-86. 로컬에만 있고 upstream 에 없는 ml 파일은 0개(단방향)
- 신규: `ml/feature_engineering.py` `ml/train_advanced.py` `ml/train_compare.py` `ml/test_train.py`
  `ml/test_feature_engineering.py` `ml/check_api_eta_leakage.py` `ml/docs/api-eta-leakage.md` `ml/.gitignore`
- 모델 아티팩트 포함(사용자 승인): `ml/models/lgbm_2026-06-12_to_2026-08-06_corrected_20260816T060405Z/`
  — parquet 인코딩 테이블 약 5.7MB + `model.txt` 38155줄. **바이너리가 메인 repo 에 영구 적재됨**
- 업스트림 작업 내용 = target-encoding routing, MAE 117.19s (taehyoni7413/nextroute-ml 에서 merge)

### 검증
- `git diff <staged-tree>:ml ml-origin/main` → **빈 출력** (병합 후 ml/ 이 upstream 과 동일)
- `git diff --cached HEAD -- . ':(exclude)ml'` → **빈 출력** (ml/ 밖 변경 0)
- `git ls-files ml | grep -E '\.env$|credentials|\.pem$|token'` → 없음 (비밀값 유입 없음)
- 파이썬 테스트는 미실행 (ml 은 Gradle 밖, 이번 작업은 동기화 한정)

### 배포 영향 점검 (push 전, 2026-08-17)

**결론: 이 머지 자체로 프로덕션 예측 동작은 안 바뀐다. 단, main 머지 시 GHCR ml 이미지가 자동 재빌드된다.**

- **모델은 안 바뀐다.** repo 에 커밋된 `ml/models/lgbm_..._corrected_...` 는 배포물이 아님.
  VPS serve 는 `ML_MODEL_PATH=/data/model/current` → `/srv/nextroute/ml-data/experiments/lgbm_2026-06-12_to_2026-06-29_label_20260630T174810Z` 심볼릭 링크.
  바꾸려면 `ops/deploy_model.sh` 로 rsync + 심볼릭 스왑 해야 함
- **CI 자동 트리거**: `.github/workflows/ml-image.yml` 이 `paths: ml/**` → main 머지 순간
  `ghcr.io/minsuk330/nextroute-ml:latest` 재빌드/푸시됨
- **:latest 태그를 batch·serve 두 서비스가 공유**한다 (compose.yaml:110 nextroute-ml, :131 nextroute-ml-serve
  `${ML_SERVE_IMAGE:-...:latest}`, VPS .env 에 `ML_SERVE_IMAGE` 없음).
  VPS cron `10 5 * * * docker compose pull nextroute-ml` 이 매일 로컬 :latest 를 갱신 →
  **serve 컨테이너는 그 순간엔 안 바뀌지만, 이후 아무 recreate 에서나 새 serve 코드로 올라간다**
- `deploy_model.sh` 는 `--with-image` 없으면 pull 을 안 하고 `up -d --force-recreate` 만 함 →
  이미 cron 이 당겨둔 로컬 :latest 를 쓰게 된다. 즉 다음 모델 배포 때 serve 코드도 같이 올라감

**호환성 — 실측으로 확인함(추정 아님)**
- 현행 프로덕션 모델(28 feature / 30 route / manifest 에 router·te 필드 없음)을 **새 이미지에서 로드 성공**,
  `router=False te=False`, predict 스모크에서 AVAILABLE + UNSUPPORTED_ROUTE 그대로
- Java 가 보내는 feature 27개 + route_id == serve `RAW_FEATURE_NAMES` 27개와 **집합 일치**,
  새 모델 `feature_list_b`(27) ⊆ Java 전송 필드. 누락 없음
- predict 응답에 `"model":"a"|"b"` 필드가 새로 붙지만 `MlPredictResponseDto` 에
  `@JsonIgnoreProperties(ignoreUnknown = true)` 있어 안전.
  `/metadata` 새 필드(`router_enabled`, `feature_list_b`, `target_encoding_enabled`)는
  `MlMetadataResponseDto` 에 ignoreUnknown 이 없지만, 이미 `categorical_feature`/`model_route_count` 를
  안 받고도 돌고 있음 = Spring 기본 FAIL_ON_UNKNOWN_PROPERTIES=false 로 이미 검증된 상태
- serve 가 새로 import 하는 `polars`(base dep), `feature_engineering`→`split`→`dotenv`, numpy(lightgbm 전이)
  전부 serve extra 로 설치됨. pyproject/uv.lock **변경 없음**
- 배치 cron 이 쓰는 `archive.py` / `validate.py` / `retention.py` / `build_dataset.py` 는 **이번 diff 에 없음**

**주의(미결/후속)**
- **router(model B) 는 현재 구조에서 절대 안 탄다.** Java 가 predict 호출 전에
  `PredictionSupportService.support()` 로 미지원 route 를 먼저 걸러낸다
  (SingleTransferPredictor:125, TransferArrivalEnricher:383/410) → unseen route 는 요청 자체가 안 감.
  router 모델을 배포해도 이득 보려면 Java 게이팅 또는 `/metadata` 의 지원 목록 계약을 먼저 손봐야 함
- **새 모델은 절대 MAE 가 더 나쁘다**: 현행 배포 모델 overall MAE **88.34s**(30 route, test 777,777행)
  vs 신규 **117.19s**(146 route, test 7,000,000행). 커버리지가 30→146 route 로 넓어진 대가.
  `gate.py` docstring 예시가 `--abs-mae 95` → `123` 으로 바뀐 것도 이 뜻 —
  배포하려면 `ML_ABS_MAE` 상한을 올려야 통과한다. **배포 전 별도 판단 필요**
- `ml/models/` 23MB 가 `COPY . .` 로 이미지에 그대로 들어간다(`.dockerignore` 에 `models/` 없음).
  빌드된 이미지 1.3GB. 모델 아티팩트를 계속 git 에 둘 거면 `.dockerignore` 에 추가 고려

### 검증 (ml 동기화)
- `.venv/bin/python -m pytest serve/test_app.py test_feature_engineering.py test_train.py -q` → **31 passed**
- `docker build -t nextroute-ml:mergecheck ml/` → **exit 0** (1.3GB)
- 새 이미지 + 신규 모델 로드 → `error=None loaded=True router=True te=True routes=146 featA=53 featB=27`
- 새 이미지 + **현행 프로덕션 모델**(vps 에서 rsync) 로드 → `error=None router=False te=False routes=30 featA=28`
- 위 조합 predict 스모크 → `AVAILABLE(model=a)` + `UNSUPPORTED_ROUTE` 정상
- Java 컴파일/테스트 미실행 — 이번 diff 에 java 변경 0건 (`git diff --cached HEAD -- . ':(exclude)ml'` 빈 출력)

---

## FCM 발송 배선 — 프로덕션 첫 활성화 시도 (2026-08-18)

### 함정
- **`sender=fcm` 을 켜자 worker 부팅이 죽었다** ← `FirebaseAdminMessagingClient` 의 생성자가 **둘**인데
  `@Autowired` 표시가 없었다. Spring 은 후보가 여럿이면 표시를 찾고, 없으면 인자 없는 생성자로
  폴백한다 → `NoSuchMethodException: <init>()` → `BeanInstantiationException: No default constructor
  found` → `fcmNotificationSender` → `journeyNotificationRelayService` 순으로 컨텍스트 refresh 취소.
  시험용 생성자의 `MessageDispatcher` 가 빈이 아니라는 사실로 나머지를 골라 주지 않는다.
  가드: `@Autowired` 명시 + `FirebaseAdminMessagingClientWiringTest`(컨텍스트에서 빈이 실제로 만들어지는지)
- **단위시험이 이 경로를 영원히 못 밟는다.** 시험은 `new` 로 이음매 생성자를 직접 부른다.
  `FirebaseConfigTest` 도 "자격증명 없음 → 부팅 실패"만 보고 **"자격증명 있음 → 정상 부팅"** 은 안 봤다.
  `sender=noop` 이라 빈이 아예 안 떠서 여태 안 드러났고, **첫 실행이 프로덕션이었다**
- **`FcmLiveActivityPushAdapter`(PR #156, 미머지)도 동일 패턴** — public(FirebaseMessaging,…) +
  package-private(MessageDispatcher,…). 머지 후 push 를 켜면 같은 방식으로 죽고, 게다가
  `SubwayRingPushWiringValidator` 의 친절한 안내문이 뜨기 **전에** 빈 생성이 먼저 터진다.
  그 브랜치에서 같은 수정 필요
- **compose 의 `<<:` merge 는 `env_file`·`volumes` 를 병합하지 않고 대체한다.** worker 에 fcm.env 만
  추가하려면 앵커(`x-app-service`)의 목록을 **전부 다시 써야** 한다. 안 그러면 db/api/toss/auth/oauth
  env 와 logs·toss.p12 마운트가 통째로 사라진다
- **이번 실패에서 자격증명 유효성은 검증되지 않았다.** 로그에 `FirebaseApp`·`FCM 초기화 완료` 0건 —
  어댑터 빈 생성이 먼저 터져 `FirebaseConfig` 가 실행되지 않았다. 마운트 경로 오타가 남아 있어도 미탐지

### 좌표
- `infrastructure/adapter/out/notification/FirebaseAdminMessagingClient.java:54` (@Autowired 추가 지점)
- `common/config/FirebaseConfig.java:41` (자격증명 읽기, 실패 시 부팅 차단)
- VPS `/root/apps/nextroute/compose.yaml` worker 블록 / `env/fcm.env` / `/srv/nextroute/firebase-service-account.json`

### 배포
- VPS 에 배치 완료: `/srv/nextroute/firebase-service-account.json`(400 root, project `nextroute-4b01b`),
  `env/fcm.env`(600, `JOURNEY_NOTIFICATION_SENDER=fcm` + `FIREBASE_CREDENTIALS_PATH`)
- compose worker 패치는 **롤백해 둔 상태**. 시도본은 `compose.yaml.fcm-attempt.20260818`,
  직전 정상본 백업은 `compose.yaml.bak.20260818-1828`. 이 픽스가 배포된 이미지에 들어간 뒤에 재적용
- `JOURNEY_NOTIFICATION_RELAY_ENABLED` 는 미설정(기본 false) — sender 만 fcm 이어도 실제 발송은 안 나감
- iOS 전달에는 Firebase 콘솔에 APNs 인증키(.p8 + Key ID + Team ID) 등록이 별도로 필요(미확인)

### 검증
- `./gradlew test --tests '*FirebaseAdminMessagingClient*' --tests '*FirebaseConfigTest'` → 7 tests, 0 failures
- **가드가 실제로 잡는지 확인**: `@Autowired` 를 제거하고 재실행 → `sender 가 fcm 이면 창구 빈이
  만들어진다` 만 FAILED (2 tests, 1 failed). 복원 후 재통과
- `./gradlew build` → **265 classes / 1841 tests, 0 failures**
- 프로덕션: 롤백 후 worker `Up (healthy)`, `Started NextrouteApplication in 16.324 seconds`

---

## 2026-08-19 지하철 도착 조회 — 역 탐색 반경 단계 확대 (S)

브랜치 `fix/subway-arrival-station-radius-expand`.

### 확정
- `SubwayArrivalQueryService.resolveStation` 의 반경은 **고정 50m → 50m 시작, 50m 단위 확대,
  300m 한계**. 후보가 나오는 첫 반경에서 멈춘다.
- **50m 에서 잡히면 이 변경 전과 완전히 동일**하게 동작한다. 넓힌 반경은 50m 가 침묵할 때만 쓰인다.
  회귀 위험을 여기로 몰아 넣은 것이 설계 의도다.
- 선택 규칙(`selectStation`)은 **건드리지 않았다**. 확대는 "어떤 후보를 볼 것인가"만 바꾸고
  "후보 중 무엇을 고를 것인가"는 그대로다.
- 상수는 `INITIAL_RADIUS=50.0` / `RADIUS_STEP=50.0` / `MAX_RADIUS=300.0`, 테스트가 읽을 수 있게
  package-private. 후보 수 `CANDIDATE_LIMIT=5` 는 기존 값 유지.
- 반복 호출 대신 300m 단발 조회로 줄이자고 제안했으나 **사용자가 단계 확대를 선택**. 근거:
  좁은 반경 우선이 코드에 드러나는 편이 낫다. `NearbyTransitService.searchWithExpanding` 과
  같은 패턴이라 결도 맞는다.

### 함정
- **50m 로는 안 잡히는데 300m 로는 잡히는 역이 실재한다**(사용자 실측). 원인은 역 좌표와
  경로/GPS 좌표의 기준 차이(역사 중심 vs 승강장·출구). 반경을 고정으로 두면 사용자는 눈앞의
  역을 두고 "도착정보 없음"을 본다.
- `findNearby` SQL 에 `WHERE geom IS NOT NULL` 이 있다. `geom` 이 비어 있는 역은 **반경을
  아무리 넓혀도 안 나온다**. 이번 건의 주원인은 반경이라고 확인됐지만, 여전히 0 이 나오는
  자리가 있으면 `SELECT count(*) FROM subway_station WHERE geom IS NULL` 부터 보고
  `SubwayStationRepository.backfillGeom()` 을 쓴다.
- **미해결 위험 — 넓힌 반경에서의 노선 폴백.** `selectStation` 은 `lineId` 가 후보 중 어디에도
  없으면 `nearby.get(0)`(최근접, 노선 무관)로 떨어진다. 50m 일 때는 사실상 "같은 환승역의 다른
  호선"이라 손해가 작았지만, 300m 까지 넓히면 **다른 역**이 걸릴 수 있다. 그때 응답에는 역
  이름이 없어(`SubwayArrivalResponse` 에 `stationName` 없음) 사용자가 틀린 줄 모른다.
  → 후속: 응답에 `stationName`/`distanceMeters` 를 싣거나, 확대 경로에서는 노선 미일치 시
  빈 값으로 떨어뜨린다. 이번 범위에서 제외(사용자가 반경만으로 범위 확정).
- `JourneyTransitIdEnricher.resolveSubwayStation` 은 뒤에 `lineId.equals` + 이름
  `KNOWN_MATCH` 이중 검증이 있어 위 위험이 없다. 확대는 그쪽에 순이득.

### 좌표
- `application/arrival/service/SubwayArrivalQueryService.java:21` (반경 상수 3개)
- `application/arrival/service/SubwayArrivalQueryService.java:65` (확대 루프)
- `application/arrival/service/SubwayArrivalQueryService.java:80` (`selectStation`, 미변경)
- `domain/subway/repository/SubwayStationRepository.java:35` (`findNearby`, `geom IS NOT NULL`)
- `application/journey/service/JourneyTransitIdEnricher.java:123` (검증 있는 caller)

### 배포
- 마이그레이션 없음. VPS 수동배치 **불필요**.

### 검증
- `./gradlew test --tests '*SubwayArrivalQueryServiceTest*'` → **7 tests, 0 failures**
  (기존 3 + 신규 4). 기존 스텁이 `findNearbyStations(lat, lon, 50, 5)` 정확 인자 매칭인데
  루프 첫 반경이 그대로 50.0/5 라 **수정 없이 통과** — 무회귀의 실측 증거다.
- `./gradlew test --tests '*SubwayArrival*' --tests '*JourneyTransitIdEnricher*'
  --tests '*SubwayStationsAway*' --tests '*SubwayRealtimeArrivalReader*'`
  → **40 tests, 0 failures, 0 errors**
- 신규 계약 4개: ①50m 0 → 150m 에서 잡힘 ②50m 히트 시 100m 조회 안 함(`never()`)
  ③300m 까지 0 → 빈 값, 350m 조회 안 함 ④확대 반경에서도 요청 호선 선택 유지

---

## 2026-08-19 지도 버스정류장 스냅샷 API (`feat/map-bus-stop-snapshot`, PLAN=docs/plan/map-bus-stop-snapshot)

### 확정
- 지도 마커용 계약을 `nearby` 와 **분리**했다. 신규 `GET /api/map/bus-stops/snapshot` 이 서울 전체
  정류장을 한 번에 주고, 클라는 앱 시작 1회 받아 로컬에 둔다. 팬/줌에는 요청이 없다.
- `version = "<활성 정류장 수>-<max(updated_at) epoch초>"`. ETag 도 같은 값.
  `If-None-Match` 일치 → 304, **본문 생성·정류장 조회 없음**. 이게 기능의 존재 이유다.
- 프로브 쿼리와 본문 쿼리의 WHERE 절은 **같아야 한다** (`deleted_at IS NULL AND latitude IS NOT NULL
  AND longitude IS NOT NULL`). 다르면 버전은 안 바뀌는데 본문만 바뀌는 상태가 생긴다. IT 로 고정.
- 응답은 JSON **array-of-arrays** + `columns` 동봉. 키 반복 제거 + 표준 파서 사용.
  CSV 는 정류장명 이스케이프 규칙을 모바일이 구현해야 해서 기각.
- 좌표는 소수 5자리 절삭(≈1.1m). 행 순서는 `stop_id ASC` **고정** — 같은 데이터면 바이트가 같아야
  ETag 가 안정적이다.
- 캐시는 **직렬화된 바이트**로 들고 있는다(DTO 아님). 요청마다 1.3만 행 재직렬화가 최대 낭비.
  재빌드는 `synchronized` single-flight + 락 안 double-check.
- 버전 프로브는 60초 memoize. 304 가 요청마다 DB 를 때리지 않게 하는 것이 목적.
- Redis 기각(정적 페이로드, api 컨테이너 1개, 힙 1MB 미만). MVT 기각(네이버 SDK 미지원).
  `ShallowEtagHeaderFilter` 기각(매 요청 본문 전체 생성 + MD5 — 목적과 정반대).
- 워밍업은 `@Profile("!worker")`. worker 는 이 엔드포인트를 서비스하지 않으므로 힙만 먹는다.

### 함정
- **서버 PR 만으로는 끊김이 안 없어진다.** 원인 5개 중 ①20개 상한 ②줌 무관 반경 ③밀도 의존 확대루프
  ⑤응답 순서 뒤집힘만 죽는다. **④"응답마다 마커 전체 교체"는 클라만 고칠 수 있다.**
  거기에 12,986 마커 동시 렌더 = 프레임 사망이라 줌 게이팅/클러스터가 성능상 필수.
  → 클라 4항목을 `docs/plan/map-bus-stop-snapshot/HANDOFF.md` 로 인계. **판정은 실기기 프레임에서만 난다.**
- 프로브 시점과 본문 생성 시점 사이에 행이 들어오면 본문이 버전보다 **새로울** 수 있다. 이 방향은
  다음 프로브에서 재빌드로 수렴하므로 안전. 반대로 프로브를 본문 생성 **뒤로** 옮기면 낡은 본문이
  영구히 굳는다 — 옮기지 말 것.
- Mockito: `given(...)` **인자 안에서** helper 가 다시 stubbing 하면 `UnfinishedStubbingException`.
  projection fake 는 mock 대신 record 로 만들어야 한다 (`BusStopSnapshotServiceTest` 의 `StopRow`).
- `updated_at` 은 `timestamp without time zone`. Java 시각 객체로 꺼내면 존 해석이 끼어들고 드라이버
  매핑도 흔들린다 → `extract(epoch FROM max(updated_at))::bigint` 로 **SQL 에서** 변환. `long` 매핑 IT 확인됨.
- 페이로드 크기 첫 추정(753 kB)은 **틀렸다** — JSON 문법 오버헤드를 뺀 수치였다. 실측 raw 939,929 B.
- gzip 을 `application.yaml` 전역으로 켰다. 2KB 넘는 **모든** JSON 응답이 압축된다(경로검색 포함).
  의도된 side effect지만 리뷰에서 의식할 항목.
- 작업 시작 시 `application.yaml` 에 **다른 세션의 미커밋 변경**(`JOURNEY_SUBWAY_RING_PUSH_ENABLED`
  기본값 true→false)이 있었다. 보존하고 내 커밋에서 제외했다(백업:
  scratchpad `foreign-ring-push-flag.patch`). 이 PR 에 그 플래그 변경은 없다.
- 스냅샷 필터는 좌표 컬럼 기준, 기존 `findNearby` 는 `geom IS NOT NULL` 기준으로 **계약이 다르다**.
  현재 프로덕션은 결과가 같다(12986행 전부 geom·좌표 있음, 소프트삭제 0건).
- IT 스키마에서 `geom` 컬럼을 뺐다(postgis 없는 `postgres:17` 사용). `findNearby` 를 이 IT 에
  추가하려면 postgis 이미지로 바꿔야 한다.

### 좌표
- `infrastructure/adapter/in/api/map/MapBusStopController.java` (신규, ETag/304 직접 처리)
- `application/map/service/BusStopSnapshotService.java` (신규, 프로브 memoize + 바이트 캐시)
- `application/map/service/BusStopSnapshotWarmup.java` (신규, `@Profile("!worker")`)
- `application/map/port/in/GetBusStopSnapshotUseCase.java`, `application/map/dto/BusStopSnapshotPayload.java`
- `domain/bus/repository/BusStopRepository.java:59` (`findAllForSnapshot`), `:75` (`probeSnapshotVersion`)
- `domain/bus/repository/BusStopSnapshotProjection.java`, `BusStopSnapshotVersionProjection.java` (신규)
- `domain/bus/service/BusDataService.java:213` (스냅샷 위임 2개)
- `src/main/resources/application.yaml:50` (`server.compression`)
- 문제 원인 쪽: `application/nearby/service/NearbyTransitService.java:27-30`(상수), `:119`(확대 루프)

### 배포
- **마이그레이션 없음. VPS 수동배치 불필요.** api 컨테이너 재배포만.
- 배포 후 확인: `curl -H 'Accept-Encoding: gzip' -D- -o/dev/null https://<host>/api/map/bus-stops/snapshot`
  → `ETag` 존재 + gzip `Content-Length` 약 233 kB, 같은 ETag 재요청이 304.

### 검증
- `./gradlew compileJava` → 성공
- `./gradlew test --tests '*BusStopSnapshotServiceTest*' --tests '*MapBusStopControllerTest*'`
  → **14 tests, 0 failures** (서비스 9: 버전 포맷/빈 표/좌표 절삭/열 순서/arsId null 유지/캐시 재사용
  /프로브 memoize/버전 변경 재빌드/좌표 null 스킵, 컨트롤러 5: 200 본문·헤더/304 시 `snapshot()`
  `never()`/weak ETag 304/stale 200/ETag 는 본문 버전 추종)
- `./gradlew test --tests '*BusStopSnapshotQueryIT*'` → **3 tests, 0 failures**
  (소프트삭제·좌표null 제외 + `stop_id` 정렬 / 프로브 count·epoch 매핑 / 빈 표 0-0)
- 실데이터 페이로드 실측(프로덕션 12,986행에서 동일 형태 JSON 생성): raw **939,929 B**,
  gzip -6 **238,846 B (233 kB)**. PLAN 기준 400 kB 이하 통과.
- 미검증(코드로 판정 불가): 실기기 지도 조작 체감. 클라 4항목 구현 후 프레임으로 판정해야 한다.

#### 추가 (2026-08-19, 사용자 요청)
- `Cache-Control` max-age **1시간 → 1주일**(`maxAge(7, TimeUnit.DAYS)`, 604800s). 정류장 표는 며칠~몇 주
  단위로나 변해서 1시간 재검증은 얻는 것 없이 왕복만 만든다.
  대가: 공유 캐시(프록시/CDN)는 이 기간 재검증하지 않으므로 변경 시 최대 1주일 낡은 응답 가능.
  앱은 이 헤더를 따르지 않고(자기 로컬 저장소 + 시작마다 If-None-Match) 영향 없음.
- 검증: `./gradlew test --tests '*MapBusStopControllerTest*'` → 5 tests, 0 failures
  (헤더 단정 `max-age=604800, must-revalidate, public` 로 갱신)

## PR1 — Bus 데이터 접근 deepen (domain/bus/service 재편, refactor/bus-data-access-deepen)

### 확정
- `BusDataService`(37 public 메서드, caller 10개) 삭제. 진짜 동작 있는 4개만 남기고 재편:
  `BusCatalogWriter`(upsertRoutes/upsertStops/replaceRouteStops), `BusArrivalCandidateStore`(saveAllArrivalCandidates,
  lifecycle_id 멱등 insert), `BusArrivalLabelStore`(label 6종 + flushAndClear, EntityManager 배치 경계).
- 순수 위임 21개(1~2줄)는 모듈로 옮기지 않고 caller 가 `BusRouteRepository`/`BusStopRepository`/`BusRouteStopRepository`
  /`BusPositionRawRepository` 를 직접 주입받게 전환. 새 port/out 만들지 않음 — Spring Data repository interface 가
  이미 seam(adapter 하나뿐인 port/out 이 45개 중 36개라 가설적 seam 이 이미 넘치는 상태였음).
- 죽은 메서드 11개(`saveRoute`, `saveAllRoutes`, `saveStop`, `saveAllStops`, `saveAllRouteStops`, `saveAllArrivals`,
  `existsRouteByRouteId`, `existsStopByStopId`, `existsRouteStop`, `findLatestArrivalsByStopId`,
  `countLabelEventsByServiceDate`) repo-wide grep 0 hit 재확인 후 삭제.
- projection 타입 5개 domain 으로 하향: `BusRouteStopMatchData`/`BusPositionLabelRow`/`BusArrivalCandidateLabelRow`
  → `domain/bus/repository`(JPQL constructor expression 대상이라 repository 소속), `BusRoutePolylineData`/
  `BusRoutePolylineSnapshot` → `domain/bus/service`(`BusRoutePolylineDataService` 전용, repository 아님).
  domain→application 역참조 6건 중 5건(bus) 제거, 1건(`OdsayRoutePolylineDataService`→route.dto)은 route 소관이라
  이번 PR 범위 밖으로 의도적으로 남김.

### 함정
- `application.bus.dto` 패키지 안에서 `BusRoutePolylineData`/`BusRouteStopMatchData` 를 같은 패키지 암묵 참조로
  쓰던 파일이 3개 있었음(`BusRouteSegmentPolylineData`, `BusRouteSegmentPolylineRange`, `BusRouteSegmentPolylineSection`
  — `List<BusRoutePolylineData.Point>` 필드). 이동 후 import 누락으로 컴파일 실패 ← 최초 grep(`import ...dto.X`)이
  같은 패키지라 import 문 없는 참조를 못 잡았음. 패키지 이동 시 "이 타입을 참조하는 파일" 은 import 문 grep 만으로
  불충분, `grep -n '<TypeName>'` 로 FQCN 없는 same-package 참조도 같이 훑어야 함.
- `@Query` JPQL 문자열 리터럴 안의 `new watoo.grd.nextroute.application.bus.dto.X(...)` constructor expression 은
  import 문이 아니라 문자열이라 IDE/grep import 검색에 안 걸림. `BusRouteStopRepository`/`BusPositionRawRepository`/
  `BusArrivalCandidateRawRepository` 3곳에서 FQCN 문자열을 직접 sed 치환해야 했음.
- `NearbyTransitService.findSupportedStopIds` 를 caller 로 인라인하면서 `stopIds.isEmpty()||routeIds.isEmpty()` 가드가
  caller 코드로 옮겨감. 기존 테스트 2개(`getNearbyBusStops_mapsProjectionToResult`,
  `_stopsExpandingWhenResultsFound`)가 `predictionSupportService.supportedRouteIds()` 를 빈 Set 으로 스텁해서
  가드가 리포지토리 호출 자체를 막음 → `UnnecessaryStubbingException`(Mockito strict stubs). 가드 인라인은 caller
  쪽 스텁을 "레포 호출 없음" 전제로 다시 봐야 한다는 뜻 — 단순 리네임이 아니라 제어흐름 이동임을 놓치기 쉬움.

### 좌표
- 신규: `domain/bus/service/{BusCatalogWriter,BusArrivalCandidateStore,BusArrivalLabelStore}.java`
- 이동: `domain/bus/repository/{BusRouteStopMatchData,BusPositionLabelRow,BusArrivalCandidateLabelRow}.java`,
  `domain/bus/service/{BusRoutePolylineData,BusRoutePolylineSnapshot}.java`
- 삭제: `domain/bus/service/BusDataService.java`
- caller 10개 전환: `application/notification/service/BusAlertService.java`,
  `application/bus/service/{BusRouteSegmentPolylineBuildService,BusArrivalLabelGenerationService,BusPositionService,
  BusStaticDataService,BusArrivalService}.java`, `application/nearby/service/NearbyTransitService.java`,
  `application/map/service/BusStopSnapshotService.java`, `application/arrival/service/BusArrivalQueryService.java`,
  `application/stopselection/service/StopSelectionService.java`

### 배포
- 마이그레이션 없음. 스키마 변경 없이 코드 재배선만. VPS 수동배치 불필요, 통상 배포로 충분.

### 검증
- `./gradlew compileJava compileTestJava` → 성공 (경고만: 기존 `@MockBean` deprecation, 이번 PR 무관)
- `./gradlew test --tests "*Bus*"` → 231 tests, 8 failed. 실패 4개 클래스 전부
  `journeyNotificationProperties`("relay 켜면서 sender 를 noop 으로 두면 안 된다") 빈 검증 실패로 귀결 —
  `main` 브랜치 기준선에서 동일 필터로 재현(19 tests, 19 failed) 확인 완료, **기존 무관**.
  bus 리팩터가 만든 실패는 0건 (`GetNearbyBusStopsUseCaseTest` 2건은 위 가드 인라인 때문에 스텁 제거로 수정 완료).
- `grep -rn "BusDataService" src` → 0 hit
- `grep -rn "^import watoo.grd.nextroute.application" src/main/java/.../domain/bus` → 0 hit

## PR2 — Subway 데이터 접근 deepen (domain/subway/service 재편, refactor/subway-data-access-deepen)

### 확정
- `SubwayDataService`(41 public 메서드, caller 8개) 삭제, PR1(bus)과 동일 원칙 적용 — 사용자 지시로 "PR1과 동일(직접주입)" 확정.
- 실측: 41개 중 33개가 본문 1줄 순수 위임. 죽은 메서드 14개(repo-wide 0 hit 확인 후 삭제):
  `countDelayTruthByServiceDate`, `countSegments`, `existsByStationId`, `findByLineIdAndTagoStationId`,
  `findByStationId`, `findByStationIdAndLineId`, `findByStationNameLikeAndLineName`, `findDelayTruthByServiceDate`,
  `findLatestArrivalsByStationId`, `findStationsByLine`, `findStationsByLineIdIn`, `findTimetableCoverage`,
  `saveAllArrivals`, `saveAllStations`(3줄 real logic 있었지만 dead라 원칙대로 삭제 — depth 있어도 안 쓰이면 안 남김).
- 새 domain 모듈 3개, PR1의 "caller 가 repo 3개+ 이상 묶어써야 하면 모듈로, 아니면 caller 가 repository 직접 주입" 판단을
  그대로 적용:
  - `SubwayArrivalRawIngestStore` — `insertArrivalRawIgnoreDuplicates`(22줄, code1 카운트 집계 real logic) 단독.
  - `SubwayDelayTruthStore` — `MlSubwayDelayTruthRepository`(delete+save) + `EntityManager`(flush) 2콜라보레이터.
    caller=`SubwayDelayTruthGenerationService` 전용.
  - `SubwayMatchIssueStore` — `SubwayArrivalEventMatchIssueRepository`(delete+save+find×2) + `EntityManager`.
    caller 2개(`TimetableMatchingService` 전체 사용, `SubwayInferredArrivalCompletionService` 는 find 만 사용) —
    2 caller 공유라 모듈로 남길 근거가 bus 보다 강함("두 caller 가 진짜 seam 을 정당화").
  - 순수 위임(캐시 없는 1~2줄)은 caller 가 `SubwayStationRepository`/`SubwaySegmentRepository`/
    `SubwayTimetableRepository`/`SubwayArrivalEventRepository`/`SubwayArrivalRawRepository` 직접 주입 —
    caller당 최대 4 repo(EntityManager 없음)까지는 직접주입, EntityManager 결합되면 모듈로 격상(PR1과 동일 경계).
- projection 없음(bus 와 달리 subway 는 애초에 domain→application 역참조가 없었음 — subway 쪽 project 타입은
  처음부터 domain 패키지에 있었음). 그래서 이번 PR 은 타입 이동 작업이 없음.
- `findPrevDepartureCandidatesInRangeNarrowed` 의 `stationIds.isEmpty()` 가드는 caller
  (`SubwayInferredArrivalCompletionService`)로 인라인 — PR1의 `findSupportedStopIds` 처리와 동일 패턴.
- `updateCoordinates`(findById+ifPresent 엔티티 메서드 호출)는 caller(`SubwayCoordinateEnrichService`)로 직접
  인라인 — 2줄짜리 load-mutate 는 깊이 없음.

### 함정
- `domain/subway/service/SubwayDataServiceTest.java` 는 `@SpringBootTest` 로 컨텍스트만 띄우고 `assertEquals` 없이
  `System.out.println` 만 하는 스모크 테스트였음. `SubwayDataService` 삭제 대상이라 검증 없이 삭제 — 남길 이유 없음
  (테스트가 검증하는 게 없어서 "이 로직을 어디로 옮길지" 판단 자체가 불필요).
- 8개 mock 기반 테스트 전환 중 `verify(...)` 가 멀티라인(메서드명이 다음 줄에 있는 형태)일 때 sed 한 줄 패턴이
  못 잡음 — `SubwayInferredArrivalCompletionServiceTest`(2곳), `SubwayArrivalQueryServiceTest`(2곳)에서 컴파일
  에러로 드러난 뒤 수동 수정. PR1 에서도 동일 함정이 있었는데 이번에도 반복됨 — sed 로 caller 치환할 때
  `verify(x, never())\n.method(...)` 형태의 개행 분리 호출은 grep -n 으로 컴파일 에러 나기 전엔 못 잡는다는 걸
  다시 확인.
- `TimetableMatchingService`, `SubwayInferredArrivalCompletionService` 둘 다 `findMappableStations()` 를 쓰는데
  실체가 `subwayStationRepository.findByTagoStationIdIsNotNull()` 이었음 — 메서드명이 원본 리포지토리 메서드명과
  달라서 grep 만으론 안 보이고 body 를 직접 읽어야 확인됨(PR1 의 `saveAllArrivalCandidates` 류 이름 불일치와 같은 패턴).

### 좌표
- 신규: `domain/subway/service/{SubwayArrivalRawIngestStore,SubwayDelayTruthStore,SubwayMatchIssueStore}.java`
- 삭제: `domain/subway/service/SubwayDataService.java`, `src/test/.../domain/subway/service/SubwayDataServiceTest.java`
- caller 8개 전환: `application/subway/service/{SubwayInferredArrivalCompletionService,SubwayDelayTruthGenerationService,
  SubwayArrivalEventDerivationService,SubwayArrivalRawRecorder,SubwayStaticDataService,SubwayCoordinateEnrichService,
  SubwayStationAdjacency,SubwaySegmentLookup,TimetableMatchingService}.java`,
  `application/nearby/service/NearbyTransitService.java`(subway 부분만),
  `application/arrival/service/SubwayArrivalQueryService.java`

### 배포
- 마이그레이션 없음. 스키마 변경 없이 코드 재배선만. VPS 수동배치 불필요.

### 검증
- `./gradlew compileJava compileTestJava` → 성공
- `./gradlew test --tests "watoo.grd.nextroute.application.subway.service.*" --tests
  "watoo.grd.nextroute.application.nearby.port.in.GetNearbyBusStopsUseCaseTest" --tests
  "watoo.grd.nextroute.application.arrival.service.SubwayArrivalQueryServiceTest"` → 성공(exit 0), 관련 unit
  테스트 전부 통과.
- `./gradlew test --tests "*Subway*" --tests "*NearbyBusStops*"` → 365 tests, 108 failed. 실패 전부
  `journey/*IT` 컨텍스트 로드 실패로, root cause 는 `journeyNotificationProperties`("relay 켜면서 sender 를 noop
  으로 두면 안 된다") — PR1 조사에서 이미 main 기준선 재현 확인된 **기존 무관** 실패와 동일 시그니처.
  실패 클래스 8개 표본 확인 결과 이번에 옮긴 도메인 클래스(`SubwayStationRepository` 등) 참조 0건 — 완전 무관.
- `grep -rn "SubwayDataService" src` → 0 hit
- `grep -rn "^import watoo.grd.nextroute.\(application\|infrastructure\)" domain/` → route/polyline 1건만
  (이번 PR 범위 밖, 의도적으로 남김), subway 관련 0건.

## account-withdrawal (2026-08-27)

### 확정
- 삭제 경계: 하이브리드(발송/로그인수단 물리삭제, journey기록 소프트삭제). 근거 docs/plan/account-withdrawal/ADR-deletion-boundary.md, 용어 CONTEXT.md
- 마이그레이션 0: users.deleted_at 은 V1 baseline 기존재, 삭제대상 22테이블 전부 deleted_at 보유
- END(Live Activity 종료 푸시) 미포함: 릴레이가 토큰 살아있어야 발송하는데 탈퇴가 그 토큰 지움 → 양립불가. 위젯은 앱이 로컬로 그리다 만료
- PR 분할: PR1=인증가드(브랜치 feat/account-withdrawal-auth-guard), PR2=탈퇴본체

### 함정
- .gitignore 가 docs/* 무시, docs/plan/ · docs/mobile/ 만 화이트리스트 → docs/adr/ 커밋 안 됨. ADR 을 docs/plan/account-withdrawal/ADR-deletion-boundary.md 로 이동함
- TokenGenerationIT(및 모든 @SpringBootTest) 로컬 컨텍스트 로드 실패 ← JourneyNotificationProperties:197: relay.enabled 기본 true + sender 기본 noop 조합 거부. 기존 무관(clean main 도 동일 실패). 가드=@TestPropertySource 에 journey.notification.relay.enabled=false 추가

### 좌표
- 인증 세대검증: JwtAuthFilter.isStillValid → TokenGenerationPort → UserTokenGenerationAdapter (deleted_at 인지로 교체)
- SessionService.requireUser: findById → findByIdAndDeletedAtIsNull (reissue 우회 차단)
- SubwayRingPushRelayService.java:145 "보낸 뒤에만 지운다" — END 와 탈퇴 양립불가 근거

### 검증
- PR1: ./gradlew compileJava compileTestJava = OK
- PR1: SessionServiceTest (단위) = 통과
- PR1: TokenGenerationIT 12 tests 통과 (신규 탈퇴가드 2개 포함: access/refresh 세대맞아도 deleted_at 이면 401)

### 미결
- Apple /auth/revoke: authorization code 교환 경로 신설 필요, 앱심사 제출 전 필수, 별건 PR
- 토스 unlink 콜백 계정 미삭제 비대칭(현재 토큰만 폐기)
- codex 플랜 리뷰 반영 완료(2026-08-27): 누락 favorite_route·route_search_log 물리삭제 추가, journey_notification(V40)·subway_leg_binding(V44) 삭제금지→손대지않음, users 벌크update(detach 함정), 스키마테스트 SQL(referential_constraints+순환가드+public필터)

## account-withdrawal PR2 (2026-08-27, 이어서)

### 확정
- #165(PR1 가드) main 병합 완료(2af36fe). PR2 브랜치 feat/account-withdrawal = fresh main 기준
- **CI 에 Java 테스트 워크플로 없음**(.github/workflows=ml-image.yml 뿐). → 경계 IT 는 로컬 전용 게이트. untracked V44~V47 마이그레이션 CI 미반영 무관. IT 는 Flyway full migrate(flyway.enabled=true, classpath:db/migration)로 구성
- .gitignore 마이그레이션 화이트리스트 V43 까지만. V44~V47 은 gitignore 처리(untracked, 디스크엔 존재)
- FK 그래프 실측 2단(users→직접자식→alert/journey손자). WITH RECURSIVE 불필요, 명시적 2단 쿼리로 완전성 검사

### 좌표 (엔티티 FK 필드)
- 물리 userId(Long) 필드: AuthIdentity.userId, UserPushToken.userId, SubwayLiveActivityToken.userId
- 물리 user(User) 관계(→ .user.id): RouteArrivalAlert, BusArrivalAlert, RouteAlertSchedule, FavoriteRoute
- 물리 alert(관계, → .alert.id): RouteArrivalAlertNotification, BusAlertNotification
- 물리 journeyId: SubwayRingPushOutbox.journeyId (→ journeyId in (select JourneySession.id where userId))
- RouteSearchLog: 필드명 userId 인데 타입 User(user_id nullable) → l.userId.id
- RouteSearchHistory: 기존 deleteByUser_Id(Long) 재사용. TossUserToken: 기존 deleteByUserKey(Long)
- 소프트 userId 직접: JourneySession.userId, JourneyTelemetryEvent.userId, RerouteProposal.userId(+journeyId)
- 소프트 journeyId: JourneyLeg, TransferConnection, JourneyEvent, JourneyRevision, SubwayBindingEvent(+journeyLegId)
- 소프트 journeyLegId: JourneyLegRouteOption (→ 2단 서브쿼리 journeyLegId in (select JourneyLeg.id where journeyId in (...)))
- BaseEntity.deletedAt=LocalDateTime, markDeleted(). User.bumpTokenGeneration(), tossUserKey
- 컨트롤러 패턴: MeController @RequestMapping("/api/me") @AuthenticationPrincipal Long userId + @ExceptionHandler(SessionException). Withdraw 는 신규 @RequestMapping("/api/auth/me") DELETE 204

### 함정 (PR2 구현 실측)
- 경계 IT 스키마: **Flyway full migrate 불가**. V1__baseline 은 pg_dump 스냅샷이라 선형 replay 안 됨(prod 는 baseline-on-migrate+baseline-version:1 로 V1 미실행). 증거: myuser 롤 없음→geography 타입 없음(postgis)→spatial_ref_sys 중복→subway_station_source_id_seq 미생성→V3 가 V1 미포함 subway_arrival_raw 참조. V19~V32 가 V1 버스테이블 FK 참조라 V1 스킵도 불가
- **해결: ddl-auto=create-drop 로 엔티티에서 스키마 생성**(flyway off, plain postgres:17). 엔티티에 JTS/geometry 필드 없음(geom 은 DB전용 네이티브)라 가능. 컬럼 정합성은 기능별 스키마 IT 가 이미 커버, 경계 IT 는 서비스 행위 계약 담당
- 좌표컬럼: `startX`→`startx` (CamelCaseToUnderscores 가 끝자리 단일 대문자에 underscore 안 붙임). route_arrival_alert/route_alert_schedule/route_search_history/route_search_log 전부 startx/starty/endx/endy (엔티티 기준). `sequence` 는 SQL 예약어→따옴표
- enum 전부 @Enumerated(STRING)=varchar+check. checkpoint 는 JourneyCheckpoint(TRANSFER_RISK_AT_RISK 등), 'CP' 같은 임의값 check 위반
- **clearAutomatically 함정 재현**: 파생 delete(deleteByUser_Id, deleteByUserKey)는 영속성 컨텍스트 remove 에 의존 → 뒤이은 bulk @Modifying(clearAutomatically=true, flushAutomatically=false)가 flush 전 컨텍스트 비워 삭제 유실. route_search_history 가 안 지워져서 발견. **전 삭제를 bulk @Modifying 으로 통일**(즉시 DML)로 해결. toss 도 동일 위험이라 deleteAllByUserKey bulk 추가
- **보안 갭 발견**: SecurityConfig 가 DELETE /api/auth/me 미보호 → permitAll 로 떨어짐(익명 탈퇴 가능). `.requestMatchers(HttpMethod.DELETE,"/api/auth/me").authenticated()` 추가

### 검증
- compileJava/compileTestJava = OK
- WithdrawalDeletionBoundaryIT 7개 + WithdrawControllerTest 2개 = 통과(BUILD SUCCESSFUL). 버킷3종/users최종/JPA재조회/멱등/타사용자격리/FK그래프완전성/401·204 커버

## 2026-08-27 apple-revoke (PR-A 로그인 code 교환+저장)

### 확정
- **V48 는 untracked(VPS 수동배치)**. .gitignore 화이트리스트 확인: `!...V43__*` 까지만 등록,
  V44~V47 전부 untracked. 관례는 V18+ 미커밋. → V48 도 커밋 안 함(git add 강제 금지)
- **owner to 절 생략**. 마이그레이션 66개 중 owner 절은 V47 1개뿐 → V46 스타일(references users(id),
  created/updated not null) 따름
- **토큰 교환은 login() @Transactional 안에서**. 외부 HTTP 가 tx 안이지만 실사용자 0·저빈도라 수용.
  교환 실패 = 로그경고 후 로그인 성공 유지(로그인 막지 않음). code 누락(APPLE) = 400
- SecretCipher 키 = env `APP_SECRET_ENC_KEY`(Base64 32B), 생성자 주입. 단위테스트는 env 대신
  생성자로 키 직접 주입. tossRestClient 처럼 미설정이면 로그경고+실호출만 실패(부팅은 됨)
- 새 Apple config 필드(clientId/teamId/keyId/privateKeyPath/tokenBaseUrl)는 validate() 하드체크
  안 넣음 — .p8 없이도 부팅돼야 함(tossRestClient keystore 선례)

### 좌표
- application/auth/service/OAuthLoginService.java:login — APPLE 검증 성공 후 교환·저장 훅
- infrastructure/adapter/out/auth/AppleTokenExchanger.java — POST /auth/token
- common/security/SecretCipher.java — AES-GCM
- infrastructure/adapter/out/auth/AppleClientSecretJwtBuilder.java — ES256 client_secret

### 배포
- **V48__create_apple_user_token.sql = VPS 수동배치 필수**(untracked, CI 미반영)
- 신규 시크릿: .p8 볼륨 마운트 + env(OAUTH_APPLE_CLIENT_ID/TEAM_ID/KEY_ID/PRIVATE_KEY_PATH,
  APP_SECRET_ENC_KEY) → compose.yaml. 모바일이 authorizationCode 동반 전송 필요(HANDOFF)

### 검증 (PR-A 2026-08-27)
- `./gradlew compileJava compileTestJava` 성공
- `./gradlew test --tests '*SecretCipher*' '*AppleClientSecret*' '*AppleTokenExchang*'
  '*OAuthLoginServiceTest' '*AppleIdentityVerifier*' '*KakaoIdentityVerifier*'` BUILD SUCCESSFUL
- SecretCipher: round-trip/IV상이/변조거부/키길이/미설정부팅 5, ClientSecret ES256 서명·클레임,
  Exchanger MockWebServer 성공·refresh없음·HTTP에러 3, LoginService 애플 code필수·암호저장·카카오제외·
  교환실패도로그인성공 4

### 함정 (PR-A)
- SecretCipher 생성자 2개(String @Value / byte[] test) → @Autowired 로 DI 생성자 명시(메모리
  fcm-live-activity 함정 재현 방지). 빈 키는 부팅 통과·use 시 예외(tossRestClient 선례)
- OAuthCredential 레코드에 authorizationCode 5번째 필드 추가 → 기존 호출부 4곳(verifier 테스트)
  전부 null 인자 보강 필요

## 2026-08-27 apple-revoke (PR-B 탈퇴 시 revoke)

### 확정
- **revoke = 삭제 tx 밖·앞, best-effort**. WithdrawController 가 revokeIfApple(userId) 먼저 →
  withdrawUseCase.withdraw(userId). WithdrawService 내부 무수정(단일 tx·외부호출0 계약 유지)
- **순서 이유**: 삭제 tx 가 apple_user_token 을 지우기 전에 그 토큰을 읽어야 함. 그래서 앞에서 호출
- AppleRevokePort(out) + AppleTokenRevoker 어댑터 = AppleTokenExchanger 패턴 복제(appleRestClient
  @Qualifier + clientSecretBuilder.build()). POST /auth/revoke, 본문없는 200 = 성공
  (.toBodilessEntity()). client_id/client_secret/token/token_type_hint=refresh_token
- AppleRevocationOnWithdrawal(application.service): findByUserId → decrypt → revoke, 모든 예외 삼킴
  (탈퇴 막지 않음). 토큰 없으면(애플 아님) 조용히 넘어감
- WithdrawService 물리삭제에 appleUserTokenRepository.deleteAllByUserId 추가(로그인 수단 그룹,
  authIdentity 다음). deleteAllByUserId 는 PR-A 가 이미 벌크 DML 로 넣어둠(clearAutomatically)

### 좌표
- application/auth/port/out/AppleRevokePort.java — revoke 포트
- infrastructure/adapter/out/auth/AppleTokenRevoker.java — POST /auth/revoke
- application/auth/service/AppleRevocationOnWithdrawal.java — tx밖 조율, 예외 삼킴
- infrastructure/adapter/in/api/auth/WithdrawController.java:withdraw — revokeIfApple 앞·withdraw 뒤

### 함정 (PR-B)
- WithdrawController 에 의존성 추가 → WithdrawControllerTest 에 @MockBean AppleRevocationOnWithdrawal
  누락 시 컨텍스트 로드 실패. InOrder 로 revoke→withdraw 순서 고정
- WithdrawalDeletionBoundaryIT: PHYSICAL + userRowCount switch(user_id 그룹) + seedAll + setUp
  cleanup 4곳 전부 apple_user_token 반영해야 everyChildTableIsAccountedFor(users 자식) 통과

### 배포 (PR-B)
- 신규 마이그레이션 없음(V48 은 PR-A). 코드만. 새 env·시크릿 없음
- 모바일 HANDOFF 는 PR-A 와 동일(authorizationCode 동반). PR-A/PR-B 동시 릴리스

### 검증 (PR-B 2026-08-27)
- `./gradlew compileJava compileTestJava` 성공(기존 @MockBean deprecation 경고만)
- `./gradlew test --tests '*AppleTokenRevoker*' '*AppleRevocationOnWithdrawal*'
  '*WithdrawControllerTest' '*WithdrawalDeletionBoundaryIT'` BUILD SUCCESSFUL
- Revoker MockWebServer 성공(form 검증)·HTTP에러전파 2, Revocation 토큰있음호출·토큰없음무동작·
  실패삼킴 3, Controller revoke→withdraw 순서·401 2, BoundaryIT 7(apple_user_token 물리0 포함)

## recent-place-flatten (2026-08-28)
### 확정
- GET /api/route/my/searches 응답: 출/도착 쌍(row) → 좌표 dedup 최근 장소 리스트. 항목 {id,lat,lng,name,searchedAt}
- 좌표 매핑 lat=Y(startY/endY), lng=X(startX/endX). DB는 X=경도,Y=위도
- dedup 대표 = putIfAbsent + 포트의 (searched_at DESC, id DESC) 사전정렬 활용 → 명시적 max 불필요
- 삭제경로 무변경: 대표 id=실제 row id라 기존 deleteByIdAndUser 그대로. Q11=A 반쪽삭제(같은좌표 다른행 남으면 재등장) 감수
- 마이그레이션 없음(앱단 평탄화), 포트/repository/엔티티/저장경로 무변경
### 함정
- 엔티티 id 는 BaseEntity 소속 → subclass @Builder 로 못 넣음. 테스트는 ReflectionTestUtils.setField(h,"id",..)
- 계약 breaking(flat 필드 폐기) → 모바일 동시배포 필요
### 좌표
- 평탄화 로직 RouteSearchHistoryService.java:getAll (putIfAbsentPlace)
### 검증
- ./gradlew compileJava compileTestJava → OK (경고=기존 @MockBean deprecation, 무관)
- ./gradlew test --tests *RouteSearchHistoryServiceTest(7) --tests *RouteSearchHistoryControllerTest(5) → 12 pass, 0 fail
- 계약 테스트: 평탄화·좌표매핑/dedup대표/tie-break/빈리스트 각 1개

## place-search-merge (feat/place-search-merge) — 2026-09-07

### 확정
- 서버 통합 장소검색: 네이버(주, 전부 상단) + 카카오(dedup 보강). 승인된 플랜.
- 네이버 = NAVER API HUB(ntruss), env NAVER_CLIENT_ID/NAVER_SECRET. 카카오 = dapi.kakao.com KakaoAK(KAKAO_REST_API_KEY).
- dedup: 정규화 이름 일치 AND 좌표 ≤50m → 카카오건 버림(source 병합 안 함).
- 네이버 실패=카카오 단독+degraded, 카카오 실패=네이버+degraded, 둘 다 실패=503. outcome full/partial.
- limit: @Max(5)→@Max(15) 기본15. 네이버 display=min(limit,5), 카카오 size=min(limit,15).
- 기존 KakaoApiPort.searchSubwayStation(SW8, SubwayCoordinateEnrichService 전용)은 손대지 않음. 신규 KakaoLocalSearchPort 별도.

### 좌표
- 기존 네이버: application/place/**, adapter/out/api/naver/**, adapter/in/api/place/PlaceSearchController (전부 untracked, Sep4)
- PlaceSearchResult.Item{key,name,address,roadAddress,lat,lng,category,sources[]} + Meta{outcome,degraded[]} 이미 멀티프로바이더 설계
- RestClient @Primary bean = common/config/ApiClientConfig (SimpleClientHttpRequestFactory, 3s/5s)

### 배포
- 마이그레이션 없음. VPS env NAVER_API_HUB 키 이미 세팅 가정(api.env 확인함).

### 검증 (place-search-merge)
- `./gradlew compileJava compileTestJava` 통과
- `./gradlew test --tests *PlaceDeduplicatorTest *PlaceSearchServiceTest *KakaoLocalSearchAdapterTest *NaverApiHubLocalSearchAdapterTest` → BUILD SUCCESSFUL
- 계약 테스트: dedup(이름+50m 경계/원거리/타상호), 조합(네이버선두+카카오dedup), 네이버실패=카카오폴백+degraded, 카카오실패=네이버+degraded, 둘실패=503, limit provider별 클램프(5/15)
### 함정
- KakaoLocalSearchAdapter URL 하드코딩→MockWebServer 라우팅 불가. base-url @Value 주입식(kakao.api.local-base-url, 기본 dapi.kakao.com)으로 고쳐 네이버 어댑터 테스트 패턴 미러
- application.yaml 에 무관 변경(transfer-arrival cache-ttl 15→30) 섞여 있어 naver 블록 hunk 만 git apply --cached

## national-otp-p2 매칭 실증 (2026-09-08, VPS 실 DB + OTP fixture 대조)
목적: P2-D 매핑 "구조가 실제로 성립하나" 검증. 실 DB(vps postgres myuser/mydatabase, 읽기전용) + OTP planConnection fixture(src/test/resources/otp/, tools/transit-routing-benchmark/results/otp-seoul-p1/).

### 확정 (실측)
- **버스 매핑 = 결정적 prefix strip. 퍼지 불필요.**
  - OTP stop `1:BS_TAGO_SEB<9digit>` → `SEB` 떼면 bus_stop.stop_id (1:1). fixture 9/9 존재, stop_name 정상(광화문역·롯데백화점·고속터미널 등).
  - OTP route `1:BR_TAGO_SEB<9digit>` → bus_route.route_id (1:1). fixture 5/5, route_name==OTP shortName(143/150/501/641/643).
  - bus_stop.stop_id 전부 9자리(12986행), bus_route.route_id 전부 9자리(728). 포맷 안정.
- **지하철 매핑 = 좌표+라인 확정. id 도 decode 됨.**
  - OTP subway feed=`ACC1`, stop `1:RS_ACC1_S-1-<line2><seq2>`, route `1:RR_ACC1_S-1-04-1D`(shortName=서울4호선).
  - ~~OTP `S-1-0427`→statn_id `1004000427`(숙대입구)… 공식 statn_id=`100`+lineNo+`00`+tail~~ **취소: id decode 는 4호선 2샘플만 우연 일치. 일반화 불가(아래 정정 참조)**.
  - **1차 키는 좌표**: OTP stop lat/lon vs subway_station.geom 거리 = 2.9m / 2.0m(사실상 동일). line 은 route(서울4호선)로 disambiguate(동명역 동대문역사문화공원=1002/1004 등 존재).

### 함정
- **지하철 OTP feed(ACC1, `S-1-04` 스킴) ≠ DB subway_station.tago_station_id(MTR 스킴, 예 MTRS14427)**. tago 매핑은 딴 소스(TAGO 실시간). OTP↔statn_id 는 별도 decode, MTR 재사용 금지.
- bus_stop 첫자리 `1`(11241 서울)·`2`(1745 경기권) 2군. OTP prefix `SEB`=서울 기준 확인됨. 경기권 정류장의 OTP prefix(GB/IB?) 는 미확인 — 매핑 생성 배치에서 prefix universe 확인 필요(V49 feed_id/agency_id 로 흡수).
- 지하철 statn_id decode 공식은 4호선 2샘플만 실증. 타 노선(2·9호선 등) 회차/지선(1D 방향코드) 일반화는 미검증 — 좌표를 1차키로 두면 안전.

### 검증 함의 (P2-D 재평가)
- V49 의 REVIEW/퍼지검증 파이프라인은 **수도권 기준 과설계**. 버스=prefix규칙, 지하철=좌표(≤3m)+라인 → 규칙 생성기로 VERIFIED 대량 발급 가능. V49 표(immutable/versioned artifact)는 유지하되 "생성기"는 예상보다 단순.
- 미검증 잔여: repo IT(Testcontainers, NULLS NOT DISTINCT 실증), 경기권 버스 prefix, 지하철 타노선 decode 일반화, resolver 배선 end-to-end.

### 좌표 (검증 스크립트)
- probe SQL: /Users/wa/.claude/jobs/d6757bfd/tmp/probe{,2,3}.sql (일회성). fixture id 추출: ids.txt.

### 정정 (2026-09-08, 지하철 id decode 반증)
- **지하철 id-only 매핑 = 불가능/위험. 좌표가 유일 신뢰키.** 추가 노선 실증으로 앞의 decode 공식 반증됨:
  - `S-1-1806`=부평(1호선) — decode `1018001806` DB 없음. 실제 부평 statn_id=`1001000152`.
  - `S-1-0150`=서울역(OTP "서울(지하)") — decode `1001000150`=**송내**(틀린 역). 실제 서울역 line1=`1001000133`.
  - `S-1-04..`(4호선)만 우연히 맞았음.
- 원인: OTP stop id `S-1-<BB><SS>` 의 `BB`(예 18)=라인 아님, **지선 코드**(부평=경인선). route(`S-1-01`=1호선)가 라인, stop 의 BB 는 별개. DB statn_id 중간2자리(00/07/08/80=지선분기)와 대응규칙 없음. seq 도 지선별 재사용.
- line_id==statn_id[1:4] 는 100% 성립(DB 일관). 동명역 다수(서울=1001/1004/1032/1063/1065). → **매핑키 = OTP 좌표(≤3m) + route 라인**. id 는 후보축소 보조로만(신뢰 금지).
- 버스는 반대: id(prefix strip)가 완벽, 좌표 불필요.

### 결정 (2026-09-08): 매핑 = 방법 B 실시간 규칙 resolver (생성기·V49 표 미사용)
- 검증결과 매칭이 결정적이라 versioned 표(P2-D V49)는 서울 기준 과설계. **표 없이 요청시 규칙으로 즉석 해석**하는 resolver 로 간다.
- 규칙: 버스=`BS_TAGO_SEB<9d>`→stop_id / `BR_TAGO_SEB<9d>`→route_id (prefix strip+존재검증). 지하철=route shortName `(\d)호선`→line_id `100`+N (1~9만) + StopOccurrence 좌표 최근접 subway_station(≤50m).
- **스코프 하드제약: 서울 버스 + 지하철 1~9호선만.** 경기(`BS_TAGO_GGB`)·인천(`BS_TAGO_ICB`)·기타 노선(경의중앙 1063/신분당 1075 등)·RS_TAGO/SS_ACC2 = 미지원→STATIC. 추후 확장 시 동일규칙 여부 **미검증**(prefix·좌표계·라인코드 다를 수 있음).
- P2-D #181(V49 표+JPA adapter+생성기)은 이 결정으로 **미사용/보류**. port 인터페이스(TransitIdentityMappingPort)는 재사용 가능하나 좌표입력 안 맞음 → 신규 resolver 계약 별도.

### 구현 (2026-09-08): OtpSeoulIdentityResolver (방법 B 코어)
- 신규 `application/route/mapping/`: SeoulTransitIdentity(sealed)/SeoulBusIdentity(stopId,routeId,routeName)/SeoulSubwayIdentity(stationId,lineId,distanceMeters)/OtpSeoulIdentityResolver.
- resolveBus: 정규식 `^\d+:BS_TAGO_SEB(\d{9})$`/`^\d+:BR_TAGO_SEB(\d{9})$` strip → busStopRepo.existsByStopId + busRouteRepo.existsByRouteId 둘 다 true 여야. routeName=OTP shortName.
- resolveSubway: shortName `(\d)호선`(1~9)→lineId `100`+N, subwayRepo.findNearby(lat,lon,50m,8) 거리오름차순에서 라인일치 첫 후보. (findNearby·NearbySubwayStationProjection 기존재).
- resolve(leg,stop) mode 분기(BUS/SUBWAY·RAIL/else). 스코프밖·미존재=empty→호출자 STATIC.
- 배선 없음(standalone). 프로덕션(ODSAY) 무변경. 소비자=후속(P2-D resolver 연계/P2-E 실시간 대체).
### 함정 (resolver)
- 테스트 projection 은 mockito 중첩 스터빙(when 안 when) 터짐 → 익명 구현체로 대체.
- findNearby 시그니처 (lat, lng, radiusMeters, lim) 순서 주의(lng=경도).
### 검증 (resolver, 2026-09-08)
- ./gradlew test --tests *OtpSeoulIdentityResolverTest → BUILD SUCCESSFUL, 7/7.
- 계약: 버스 정상매핑 / stop DB미존재 empty(phantom방지) / GGB·ICB 스코프밖 empty / 지하철 라인+좌표 최근접 / 호선1~9밖 empty / 반경내 라인후보없음 empty / WALK dispatch empty.

### 검증 (resolver Sonnet 리뷰 반영, 2026-09-08)
- Minor: seoulLineId `(\d)호선` 미앵커 → 두자리 "11호선" 뒷자리 오매치 위험. `(?<!\d)([1-9])호선` 로 앵커.
- Minor: resolve() dispatch 가 WALK 만 테스트됨 → BUS/SUBWAY dispatch 테스트 추가.
- 리뷰서 solid 확인: SEB 정규식 앵커·phantom 방지·좌표우선 disambiguation. 총 11/11.

## national-otp-p2 P2-E ETA composer (2026-09-08, branch feat/otp-p2-eta-timeline)
### 확정
- 신규 `application/route/timeline/`: RouteTimelineComposer + ConnectionFeasibilityEvaluator + ComposedTimeline/TimelineSegment(SegmentType WAIT/RIDE/WALK)/Feasibility(FEASIBLE/MISSED/CANCELLED/NO_CATCHABLE)/RealtimeLegTiming/RealtimeLegTimingLookup(주입 FI).
- 하나의 시간축: cursor=reqDep 시작, WALK=cursor+소요, 대중교통 leg 마다 userReadyAt=cursor, WAIT=boardAt-userReadyAt, RIDE=board..alight, cursor=alight. effective total=최종도착-요청출발(분 Math.round 마지막), 초기대기 포함. static/effective 도착 둘 다 보존.
- 실시간 대체: leg.enrichment.coverage==REALTIME_CAPABLE + lookup present + plannedBoard horizon 내(maxFutureMinutes*60) + observedAt fresh(staleAfterSeconds) + realtimeDeparture!=null 일 때만. arrival 도 실시간값 보존(도착지연 캐스케이드). cancelled→CANCELLED(정적 fallback 금지). stale/horizon밖→정적.
- **buffer 적용범위(근사 정책, PLAN 4 신뢰도 명시)**: 첫 탑승=정류장 대기중이라 buffer 미적용(출발<준비면 MISSED). 환승편=실시간/드리프트로 시각 바뀐 경우만 evaluate(userReadyAt, effBoard, buffer). 순수 정적 환승=OTP 계획 신뢰(buffer 재적용 안 함=중복 금지). drifted=rtApplied AND effAlight≠plannedAlight.
- buffer/stale=TransferArrivalProperties(boardingBufferSeconds=60, realtimeStaleAfterSeconds=90) 신규필드, horizon=TransferPredictProperties.maxFutureMinutes 재사용.
- standalone(배선 없음). 프로덕션 ODSAY 무변경. reReadyAt/reFromLegIndex 는 재검색 앵커만(실제 재검색·재귀상한=P2-F).
### 함정
- 첫 탑승에 buffer 적용하면 오탈락(대기중인데 MISSED). 첫 탑승/환승 구분 필수. 실시간 조기출발 MISSED 는 환승에서만 의미.
- 도착지연 전파는 realtimeArrivalAt 로(출발만 쓰면 캐스케이드 못 잡음). RealtimeLegTiming 에 depart+arrive 둘 다.
- 자정넘김=Instant 절대시각이라 특수처리 불필요(25시 테스트 통과).
### 검증 (P2-E, 2026-09-08)
- ./gradlew test --tests *RouteTimelineComposerTest *ConnectionFeasibilityEvaluatorTest → BUILD SUCCESSFUL, 14/14.
- composer 9: 정적WAIT/RIDE분리+total(buffer중복없음)/0초대기/버스·지하철·버스체인/실시간도착지연캐스케이드MISSED/stale fallback/cancelled/환승실시간조기출발MISSED/자정25시/horizon밖정적. evaluator 5: feasible/buffer내MISSED/지나감MISSED/cancelled/경계포함.
- 미커버(후속): TMAP 도보증가(도보=OTP정적, P2-E밖), 재검색상한(P2-F), 실제 enrich 배선.

### 검증 (P2-E Sonnet 리뷰 반영, 2026-09-08)
- Critical: transit leg boardAt null(ODsay shape) 가드 없어 cursor null→NPE/조용한0. → plannedBoard==null 이면 NO_CATCHABLE 후보제외(fail-loud). 테스트 transitLegWithoutAbsoluteTime.
- Major: MODEL_CAPABLE 게이트 누락(PLAN "실시간 도착/ML" 라 스코프) → isEnrichmentCapable 로 REALTIME_CAPABLE+MODEL_CAPABLE 포함. 테스트 modelCapableApplied(source=MODEL).
- Major: realtimeArrival<departure 모순 → cursor 역행. → 그 leg 정적 fallback(log warn). 테스트 realtimeArrivalBeforeDepartureFallsBackToStatic.
- Minor: RealtimeLegTimingLookup javadoc 에 boardingStop null 가능 명시. buffer/drift/cascade 산술은 리뷰서 정상 확인.
- 결과: RouteTimelineComposerTest 12 + Evaluator 5 = 17/17.

## national-otp-p2 배선 PR1: OTP leg coverage (2026-09-08, branch feat/otp-p2-leg-coverage)
### 확정
- 신규 OtpLegCoverageResolver(application/route/mapping): RoutingResult 의 대중교통 leg 마다 OtpSeoulIdentityResolver.resolve → coverage 확정(present=REALTIME_CAPABLE, else STATIC_SCHEDULE). walk/미지원 불변(NONE). resolver 는 boardingStop null 방어됨(그대로 전달 가능).
- 배선점: OtpRoutingAdapter.search — mapper.map 성공(RoutingResult)일 때만 applyCoverage, RoutingFailure 는 그대로. 모든 OTP 결과 일관 처리(1지점). OTP 는 selector 뒤라 프로덕션 ODSAY 무변경.
- 신규 copy 메서드: RoutingLeg.withEnrichment / RoutingItinerary.withLegs / RoutingResult.withItineraries — record 16필드 수동 재생성 유실 위험(codex 지적) 회피용.
### 함정
- OtpRoutingAdapter 생성자 5→6인자(coverageResolver 주입) → 기존 어댑터 테스트 2개 생성자 수정. Mockito 는 Optional 반환에 기본 empty → mock(OtpSeoulIdentityResolver) 만으로 coverage=STATIC 유지(기존 assertion 무영향).
### 검증 (배선 PR1)
- ./gradlew test --tests *OtpLegCoverageResolverTest → 4/4(매핑됨 REALTIME_CAPABLE/미매핑 STATIC/walk 불변·resolver 미호출/shape 보존). 회귀 *Routing* *Otp* *RouteResponseMapper* *RouteSearchServiceTest* *timeline* 그린.
### 미결(다음 배선)
- PR2 timing lookup(resolved id→기존 실시간 도착 조회→RealtimeLegTimingLookup 구현), PR3 composer 호출(OTP 표시 ETA), PR4 P2-F reroute(MISSED→routeOptions/남은검색+policy 복원).

## national-otp-p2 배선 PR2: 버스 실시간 timing lookup (2026-09-08, branch feat/otp-p2-realtime-timing)
### 확정
- OtpBusRealtimeTimingLookup implements RealtimeLegTimingLookup(#183): 버스 leg → resolve(SeoulBusIdentity) → resolveSeq 단일 → SearchTimeBusQueryPort.getArrInfoByStop → RealtimeArrivalCalculator.earliest(승차 stop 도착=출발) → RealtimeLegTiming. 재사용: 기존 SearchTimeBusQueryPort/RealtimeArrivalCalculator/BusTimeParser/TransferStopResolver.
- 근사(PLAN step4): 하차 예측 없음→arrival=null(정적 ride). trip-exact 매칭 없이 (stop,route,seq) 계획시각 이후 최초도착. 버스 취소신호 없음→cancelled=false. 조회 실패/차단/버스없음/seq다중→empty(정적).
- 지하철 identity→empty(후속 PR2b). 게이트=route.transfer-arrival.enabled(기존 공유, 기본 false). standalone(composer 호출은 PR3). 프로덕션 무변경.
### 검증 (배선 PR2)
- OtpBusRealtimeTimingLookupTest 7/7: 정상(출발=승차도착·arrival null·REALTIME·observedAt)/미매핑empty/지하철empty/seq다중empty/BLOCKED empty/버스없음empty/disabled empty. fixture=BusArrivalInfoFixtures.arrivalWithSectionTime.
### 미결(다음 배선)
- PR2b 지하철 timing(SubwayArrival 예측 재사용). PR3 composer 호출(coverage 게이트+lookup 주입→표시 ETA). PR4 P2-F reroute.

## national-otp-p2 배선 PR3: composer 호출 (2026-09-08, branch feat/otp-p2-timeline-wiring)
### 확정
- RouteTimelineService.reorderByEffectiveTotal(RoutingResult, departureAt): 각 itinerary 를 RouteTimelineComposer 로 합성(주입된 RealtimeLegTimingLookup=버스 lookup, coverage 게이트) → 보강 total 로 정렬(FEASIBLE 우선·오름차순·안정, 불가 뒤로). result.withItineraries 로 재구성. 응답 매핑은 불변.
- 배선점: RouteSearchService.runOtpSearch — port 결과(RoutingResult, coverage 배선됨)를 reorderByEffectiveTotal 후 legacyMapper.toLegacy. OTP 경로만(selector 뒤) → 프로덕션 ODSAY 무변경. enabled 기본 false 라 실시간 미적용=정적정렬(OTP 시간순과 사실상 동일 → OtpWiring 회귀 무영향).
### 함정
- RouteSearchService @RequiredArgsConstructor 필드 추가 → 생성자 인자 4개 테스트 전부 수정(마지막 위치). ODSAY 테스트는 timeline service 미사용이나 컴파일 위해 주입.
- RealtimeLegTimingLookup impl 현재 1개(버스)라 인터페이스 주입 무모호. PR2b 지하철 추가 시 @Primary/@Qualifier 또는 List 주입 필요(주의).
### 검증 (배선 PR3)
- RouteTimelineServiceTest 3(보강total 정렬/불가 뒤로/0~1개 noop) + RouteSearchServiceTest 8(ODSAY 회귀) + OtpWiringTest(정렬 무영향) + timeline/otp/routing 그린.
### 미결(다음 배선)
- PR2b 지하철 timing(+lookup 다중 impl 조합). PR4 P2-F reroute(MISSED→routeOptions/남은검색+policy). v2 응답에 ComposedTimeline(feasibility/segments) 노출은 별도.

### 검증 (배선 #184~#186 Sonnet 리뷰 반영, 2026-09-08)
- 리뷰 Critical 0, mergeable. 반영:
  - **M3 전용 킬스위치**: OtpRoutingProperties.realtimeEnabled(routing.otp.realtime-enabled, 기본 false). OtpBusRealtimeTimingLookup 게이트 = transfer-arrival.enabled AND otp.realtime-enabled. transfer-arrival.enabled 는 배포 yaml 에서 true(ODSAY 공유)라, OTP 라우팅 켜도 실시간은 이 플래그 전엔 off. 테스트 otpRealtimeDisabledIndependently.
  - **m6 예외가드**: RouteTimelineService.reorderByEffectiveTotal try/catch(RuntimeException)→정적(원래) 순서 degrade(DB/외부콜 예외가 검색 전체 500 만드는 것 방지).
  - **테스트 보강**: realtimeChangesOrder(coverage→lookup 적용 end-to-end 정렬 뒤집힘), stableOnTie(동률 안정), emptyStopsNoNpe(coverage resolver stops 빈 leg).
- **후속(문서화, OTP off 라 비긴급)**:
  - **M1(최중요, OTP 켜기 전 필수)**: RouteTimelineService→composer→timingFor 에 공유 decaying budget(RoutingDeadline) 없음 → N×L 순차 버스콜 각 full 1500ms, 상한·metrics 없음. 완전 해결=composer.compose/RealtimeLegTimingLookup.timingFor 시그니처에 budget 추가 + TransferArrivalEnricher 식 AtomicInteger 예산 + stage() 계측. 별도 PR(P7 OTP 활성 전).
  - **M2**: OtpLegCoverageResolver 가 OtpRoutingAdapter 에서 모든 OTP-port 호출(RemainingRouteSearchService 재탐색 포함)에 적용됨. 재탐색은 현재 timing 미소비(runOtpSearch 만) → coverage DB비용 낭비. P2-F 재탐색이 소비 예정(전방투자)이나, 아니면 소비처로 이동 검토.
  - **m4 이중 resolve**: coverage + lookup 이 identityResolver.resolve 중복(레그당 2x 인덱스조회). M1 대비 작음, defer. PR2b 시 coverage 결과를 leg/ctx 에 캐시해 lookup 재조회 제거 검토.
  - **m5 lookup 다중 impl**: RealtimeLegTimingLookup 현재 1개(버스). PR2b 지하철 추가 시 @Autowired 모호(NoUniqueBean) → mode 키 dispatch/@Primary/List 조합 필요.

## national-otp-p2 M1: 실시간 배선 예산 상한 (2026-09-09, branch feat/otp-p2-realtime-budget)
### 확정
- RouteTimelineService.reorderByEffectiveTotal 에 budgetMillis 추가 + Clock 주입. wall-clock realtimeDeadline=now+budget. 주입 lookup 을 예산게이트로 감싸(소진 후 timingFor→empty) composer 에 전달 → N×L 순차 외부콜이 검색 deadline 넘기지 않게(누적 ≈ budget + 진행중 1콜 상한). budget<=0 이면 실시간 전면 skip(정적).
- 배선: RouteSearchService.runOtpSearch 가 deadline.remainingMillis(clock) 을 예산으로 전달 + metrics.recordStage(BUS_REALTIME) 로 계측(가시성).
### 함정
- RouteTimelineService 생성자 +Clock → RouteSearchService 4개 테스트 생성자 갱신. reorder 시그니처 +budgetMillis → 호출부/테스트 갱신.
### 검증 (M1)
- RouteTimelineServiceTest 6(실시간→정렬뒤집힘/budget0 skip 정적우선/동률안정/불가뒤로/0~1 noop) + RouteSearchServiceTest 8(ODSAY) + OtpWiringTest 그린.
### 미결 (M1 잔여)
- **per-call timeout decay 미구현**: 각 버스콜은 여전히 props.getDeadlineMs(1.5s) full timeout. 진행중 1콜은 최대 1.5s. 완전 해결 = RealtimeLegTimingLookup.timingFor + RouteTimelineComposer.compose 에 잔여예산 인자 추가(composer 12테스트 ripple) → P7 OTP 활성 전 별도 PR. 현재 wall-clock 게이트로 누적은 상한됨.

## national-otp 설계 correction: #1 검색 정적화 + 서울 id 채우기 (2026-09-09, 사용자 지시)
### 확정 (코드만 봐선 안 나오는 계약)
- **원칙 재확정([[feedback-server-static-search-front-realtime]])**: #1 초기검색 응답 = 정적 ODsay 드롭인만. 실시간·재정렬·라벨·coverage노출 서버 금지. 실시간은 프론트가 **별도 API** 로 호출. 검색응답이 할 일 = 프론트가 실시간 호출하게 **서울 provider id 채우기**.
- **버스 실시간 = id 기반**: `GET /api/arrivals/bus/{stopId}/{routeId}` (BusArrivalController). stopId=bus_stop.stop_id, routeId=bus_route.route_id. → legacy 응답에 채워야: `SubPathResult.startLocalStationID`←resolver.stopId (PR3규칙 startLocalStationID→stop_id), `LaneResult.busLocalBlID`←resolver.routeId (busLocalBlID→route_id), `endLocalStationID`←하차정류장 resolve.
- **지하철 실시간 = 좌표 기반**: `GET /api/arrivals/subway?lat&lon&line_id(optional)` (SubwayArrivalController→SubwayArrivalQueryService.resolveStation). 서버가 `findNearby` 50→300m + lineId 필터로 역 확정 = resolver.resolveSubway 와 동일 로직. → **지하철 leg 은 legacy 에 station_id 채울 필요 없음**. 매퍼가 이미 넣는 좌표(startX/Y, StationResult x/y)로 프론트가 호출. startId(Integer) vs station_id(String) 타입불일치 문제는 **폐기**(애초 불필요).
- **correction 3파트**: ① runOtpSearch 에서 reorderByEffectiveTotal 호출+BUS_REALTIME 계측 제거 → toLegacy(outcome) 직행(엔진 빠른순 유지, 강등/숨김 금지). ② LegacyRouteResponseMapper 에 OtpSeoulIdentityResolver 주입해 버스 id 채우기(지하철 skip). ③ OtpRoutingAdapter 의 applyCoverage 제거(#1 미사용) — resolver/OtpLegCoverageResolver/RouteTimelineService/composer/timing/budget 은 **폐기 아님**, #2(주행중 재탐색 P2-F)용으로 main 보존.
- **#187(M1 예산상한) = 먼저 머지 후** 그 위에서 correction(사용자 Q1). reorder 를 #1 에서 걷어내도 RouteTimelineService/budget 은 #2 용으로 살아있음.
### 미결
- ② 하차정류장 resolve: resolveBus 를 last stop sourceStopId 로 재호출(같은 routeGtfsId/routeName). endLocalStationID 만, endArsID 는 원천 ARS 없음 → null 유지.
- coverage 를 #2 어디서 소비할지는 P2-F(PR4) 구현 시 확정(현재는 adapter 에서 제거만).

### 검증 (correction, 2026-09-09)
- 편집: ③ OtpRoutingAdapter(coverageResolver 필드/생성자/applyCoverage 제거, import 정리) ① RouteSearchService.runOtpSearch(reorder+BUS_REALTIME 제거→toLegacy 직행, RouteTimelineService 필드 제거) ② LegacyRouteResponseMapper(OtpSeoulIdentityResolver 주입, 버스 leg 만 startLocalStationID/endLocalStationID + LaneResult.busLocalBlID 채움; 지하철 skip).
- 계약 실증: 기존 프론트 지하철 실시간 = 좌표 기반(/api/arrivals/subway?lat&lon, SubwayArrivalQueryService.resolveStation=findNearby+lineId 필터). 버스 = id 기반(/api/arrivals/bus/{stopId}/{routeId}). → 지하철 id 매핑 불필요 확정.
- `./gradlew compileJava compileTestJava` 그린. 생성자 시그니처 변경 파급(테스트 6파일): RouteSearchServiceTest/OtpWiringTest/RouteSearchDeadlineIT/RouteSearchRealtimeDeadlineIT(RouteTimelineService 인자 제거+mapper resolver), RemainingRouteSearchServiceTest/OtpTest(mapper resolver), OtpRoutingAdapterHttpTest/BudgetTest(coverageResolver 인자 제거).
- `./gradlew test` (11클래스) = **48 tests, 0 fail/error**. RouteResponseMapperTest 4(신규 busSeoulIdFilled/busUnmappedKeepsDisplay 포함), RouteSearchServiceTest 8(ODSAY 회귀), OtpWiringTest 2, OtpSeoulIdentityResolverTest 10, OtpLegCoverageResolverTest 5(클래스 존치 확인), Otp/Remaining/Deadline 나머지.
### 함정 (correction)
- SubPathResult 위치인자 31개 — lanes(4번째)·startLocalStationID(25)·endLocalStationID(26)만 채우고 나머지 null 유지. ArsID/startId 는 원천부재로 계속 null.
- LegacyRouteResponseMapper 는 Lombok 미사용 → 수동 생성자 추가. 무인자 생성자 호출 6곳(1곳은 FQN `...service.LegacyRouteResponseMapper()` 라 단순 grep 누락) 전부 mock resolver 주입.
- OtpLegCoverageResolver/RouteTimelineService/composer/timing/budget = main 존치(빈 유지), #2 P2-F 소비지점 배선만 남음.

## national-otp P2-F PR-2: route-option 후보 출처 추상화 (2026-09-10, branch feat/otp-p2f-route-option-source)
### 확정
- RerouteRouteOptionSource 포트 도입 + SourceOutcome(OK/UNAVAILABLE/TIMEOUT/ERROR — 정상0vs장애, codex B7). optionsFor(JourneyLeg, RoutingDeadline).
- StoredRouteOptionSource(@Component): 현행 findByJourneyLegIdInAndDeletedAtIsNull + optionIndex 정렬을 그대로 이관. 저장 조회는 장애상태 없음→항상 OK.
- RouteOptionCandidateProvider: routeOptionRepository 필드 제거→routeOptionSource. collect()가 source.optionsFor(waitLeg, RoutingDeadline.of(clock, routeOption.evaluationBudgetMs)) 호출, non-OK면 metrics.recordCandidateFiltered("source-<status>")+빈손. baseline/alternatives/dedup/budget 로직 무변경.
### 함정
- **무행위변경 성립 조건**: StoredSource 가 항상 OK 라 non-OK 분기 미발동 → 기존 20 테스트 그린 유지. 테스트 provider 생성자는 routeOptionRepository 대신 new StoredRouteOptionSource(mockRepo) 래핑(기존 stub findByJourneyLegIdIn 그대로 동작).
- PR-4 에서 OtpPatternRouteOptionSource 추가 시 RerouteRouteOptionSource 빈 2개 → DI 모호. @Primary/selector 로 가름(PR-4). PR-2 는 단일 빈.
### 검증 (PR-2)
- StoredRouteOptionSourceTest 2(optionIndex 정렬/빈=OK) + RouteOptionCandidateProviderTest 20 무회귀 + RerouteAcceptIT 9(컨텍스트 부팅, 새 빈+재배선). 마이그레이션 없음.
## national-otp P2-F PR-3: 동적 route-option 수락 계약 (2026-09-10, branch feat/otp-p2f-dynamic-route-option-accept)
### 확정 (코드만 봐선 안 나오는 계약)
- **문제(codex B1)**: RerouteAcceptTxService.saveRouteOptions 가 저장 journey_leg_route_option 을 optionIndex 로 선택, 불일치=첫 후보 fallback → OTP 동적 후보(저장 미존재) 수락 시 엉뚱 노선 선택.
- **해법**: RerouteCandidateApply.RouteOptionApply 를 self-sufficient snapshot 으로 확장(RemainingPathApply 가 full path 담는 선례와 동일). routeOptionIndex 음수(DYNAMIC=-1)=동적 후보 판별. saveRouteOptions: 저장 후보=optionIndex 경로(무회귀), 동적 후보=(routeId,directionKey) 매칭 후 없으면 스냅샷으로 새 행 insert→select.
- **하위호환 장치**: 4-arg 편의 생성자(snapshot null) 유지 → 기존 ~14 호출부·옛 저장 JSON 무변경. 기존 applies 전부 routeOptionIndex≥0 → 현행 경로 그대로.
### 함정
- **lane_index >= 0 CHECK(V35:97)**: 동적 후보 laneIndex 는 대응 lane 없음. -1 sentinel 이 CHECK 위반 → laneIndex null 로 두고 insert 시 nextIndex(=option_index, ≥0, 원래 lane 범위 밖이라 클라 stale graphic 안붙음)로 채움.
- **isDynamic() Jackson 오직렬화**: boolean isDynamic() 가 "dynamic" 프로퍼티로 직렬화→역직렬화 UnrecognizedPropertyException. @JsonIgnore 필수.
### 좌표
- src/.../dto/RerouteCandidateApply.java (RouteOptionApply 10-arg + 4-arg 편의 ctor + DYNAMIC + isDynamic@JsonIgnore)
- src/.../service/RerouteAcceptTxService.java (saveRouteOptions routeOption 분기 + chooseRouteOption + selectByIndex)
### 검증 (PR-3)
- 신규 IT RerouteAcceptIT.acceptsDynamicRouteOptionByInsertingNewRow: 저장에 없는 BL-DYNAMIC 동적 후보 수락 → 새 journey_leg_route_option 행 insert + selectedRouteOptionId 가 BL-DYNAMIC 가리킴(첫후보 fallback 아님).
- ./gradlew test 79 tests 0 fail: RerouteAcceptIT 10(동적 포함) + Contract 9 + StoreIT 13 + ExpiryIT 4 + ProposalServiceTest 12 + RouteOptionCandidateProviderTest 20 + RevisionComposerTest 7 + SubwayBindingRerouteInheritanceIT. 무회귀 확인.
### 미결
- toCandidate 는 아직 snapshot 안 채움(4-arg, routeOptionIndex≥0) — PR-4 OTP source 가 동적 apply(DYNAMIC+snapshot) 생성. PR-3 은 수락측 계약+테스트만.
## national-otp P2-F PR-1: StopPatternPort + OTP 어댑터 (2026-09-10, branch feat/otp-p2f-stop-pattern-port)
### 확정
- OTP `stop(id).patterns` 조회 배관. 도메인 StopPattern(routeGtfsId, routeShortName, directionId, stopGtfsIds 운행순서보존) + StopPatternResult(OK/TIMEOUT/ERROR — 정상0 vs 장애 구분, codex B7). Port StopPatternPort.patternsThroughStop(stopGtfsId, RoutingDeadline)=예외 안던짐.
- 어댑터 OtpStopPatternAdapter 는 OtpRoutingAdapter 패턴 미러(RestClient.Builder 주입 clone+per-call readTimeout=deadline 남은예산, GRAPHQL_PATH 동일, sendOnce/OtpCallException, ClassPathResource loadQuery). 파싱은 OtpStopPatternMapper(@Component 순수). graphql=resources/otp/stopPatterns.graphql(stable 필드만).
- directionId 는 KTDB direction_id 부재로 전 노선 -1 → 매퍼는 원천값 그대로, 방향판정은 소비처(PR4)가 stops 순서로.
- **미배선**: 소비 없음(회귀0). PR-4 가 RerouteRouteOptionSource 로 소비.
### 좌표
- src/main/java/.../application/route/routing/{StopPattern,StopPatternResult,StopPatternPort}.java
- src/main/java/.../infrastructure/adapter/out/api/otp/{OtpStopPatternAdapter,OtpStopPatternMapper}.java
- src/main/resources/otp/stopPatterns.graphql, src/test/resources/otp/stopPatterns-success.json
### 검증 (PR-1)
- OtpStopPatternMapperTest 3(route/stops 순서보존/directionId -1 원천/모르는 stop 빈목록) + OtpStopPatternAdapterHttpTest 5(200 OK 파싱/stop null=OK 빈목록=정상0/GraphQL errors=ERROR/5xx=ERROR/예산0=TIMEOUT). 8 그린. 기존 OTP 어댑터·체인 무회귀. 마이그레이션 없음.
## national-otp P2-F PR4a: reroute policy 값 재산정 (2026-09-09, branch feat/otp-p2f-reroute-policy)
### 확정 (사용자 결정)
- REVIEW 값 4개 재산정(cost 근거 제거, OTP 무료 전제): remaining-path.max-paths 2→4, search-budget-ms 2000→3000, route-option.max-evaluations 3→10(사실상 전부, 0/무제한은 @PostConstruct 가 막음), trigger.cooldown PT2M→PT1M. KEEP: min-eta-gain 300, max-external 12, horizon 40.
- **플래그는 안 건드림**: 마스터 enabled·trigger.enabled(shadow) 그대로. shadow OFF(실제 제안 ON)는 4b·4c(대안 OTP pattern·composer 재평가) 완성 후 배포결정. 지금 켜면 반쪽 부품으로 제안 나감.
- **⚠ OTP 전제 리스크**: 값 확대 근거=OTP 내부호출 무료. OTP 아직 OFF(기본)라 provider=ODSAY 면 재탐색이 여전히 유료 ODsay. max-paths 2→4=재탐색당 호출 2배. 재탐색=사용자요청+shadow 라 저사용, OTP 전환 예정이라 수용. policy-inventory/yaml/javadoc 에 "OTP 전제" 명시.
### 함정
- 기본값 변경이 기존 테스트 2곳 깨뜨림: RemainingPathCandidateProviderTest.trimsToMaxPaths(옛 default 2 가정 → setMaxPaths(2) 명시로 기본값 독립화), RedisRerouteCooldownAdapterTest(default cooldown ofMinutes(2)→(1) 5곳, 단 ttlComesFromProperties 는 명시 45s 라 유지).
- shadow 세만틱 헷갈림: trigger.enabled=true 가 "shadow(로그만)". 실제 제안=마스터 enabled. yaml enabled 기본 ${...:true} 지만 shadow 가 실질 게이트.
### 검증 (PR4a)
- ./gradlew compileJava compileTestJava 그린. 신규 JourneyReroutePropertiesTest 4(값4개/플래그 불변/KEEP/validate) + RemainingPathCandidateProviderTest 13 + RedisRerouteCooldownAdapterTest 8 + RouteOption 20 + RerouteTrigger/Window 등 전부 그린.
### 미결 (P2-F 다음)
- PR4b: route-option 대안을 저장값 아닌 OTP pattern 에서 생성(미결정). PR4c: 대안 우열을 RouteTimelineComposer 재평가로(브리지 지점 미결정). shadow OFF 는 4b·4c 후.

## national-otp P2-F PR-4: OtpPatternRouteOptionSource (2026-09-10, branch feat/otp-p2f-otp-pattern-source)
### 확정 (코드만 봐선 안 나오는 계약)
- **B6 해법 = 사용자 방향 확정(2026-09-10)**: PR-1 topology 쿼리(`stop.patterns`) 대신 `stop.stoptimesForPatterns(omitNonPickups:true, omitCanceled:true)` 로 교체. OTP 가 애초에 **승차가능(pickupType)·미취소·운행중(timeRange 내 출발편 존재=service 활성)** pattern 만 grouped-by-pattern 으로 내려줌 → 우리가 pickup/dropoff/service 검증 로직 복제 불필요, codex B6 자동해결. StoptimesInPattern.pattern = 기존 Pattern(route/directionId/stops) 이라 **StopPattern DTO·Port·Result 무변경**, graphql 쿼리 body + mapper JSON path(`data.stop.stoptimesForPatterns[].pattern`) + fixture + mapperTest 만 변경.
  - 스키마 실측(schema.graphqls:2348): `stoptimesForPatterns(numberOfDepartures=5, omitCanceled=true, omitNonPickups=false, startTime=0, timeRange=86400): [StoptimesInPattern]`. StoptimesInPattern{pattern:Pattern, stoptimes:[Stoptime]}. Stoptime.pickupType/dropoffType:PickupDropoffType(2483/2470). Pattern.stops:[Stop!]/route:Route!/directionId(1024). → omit 플래그로 boarding 측 필터를 OTP 에 위임.
  - **잔여(문서화)**: 하차정류장 dropoff 금지는 boarding stop stoptimes 로 못 봄(그 stop 것만 옴) — 서울 버스에 극히 드묾, topology 로 정차만 확인. "모름>틀림" 위배 아님(승차측이 요점).
- **union 유지(codex B3, 순수대체 금지)**: baseline(지금 타는 노선)은 저장 selected option 에서만 나옴(provider.evaluateBaseline 이 options 에서 getId==selectedRouteOptionId 로 찾음) → OTP-only 면 baseline 소실. + resolver 9자리만 매핑(`_D/_U` suffix 실패 다수) → OTP-only 후보 감소. → **게이트 on = Stored ∪ OTP, off = Stored(PR-2 무변경)**. OTP non-OK(off/timeout/error)=Stored 폴백.
- **union dedup 키 = (routeId, boardingSeq)** (codex B5/B8): OTP 후보 중 (routeId,boardingSeq)가 저장에 이미 있으면 제외(baseline·중복 재출력 방지). directionKey 는 directionId=-1 이라 dedup 키로 못 씀.
- **OTP 후보 = transient JourneyLegRouteOption**(SourceOutcome.options 타입이 이거라): builder journeyLegId=waitLeg.id, **optionIndex=DYNAMIC(-1)** (동적 판별 마커), routeId/sourceRouteId/routeName/directionKey(routeId+"|-1")/boardingSeq/alightingSeq, wayCode=null, laneIndex=0(미사용, DB 미저장). getId()=null.
- **provider 2곳 손봄(회귀 가드)**: ① `evaluateBaseline`/`alternatives` 의 `option.getId().equals(selectedRouteOptionId)` → transient id=null NPE → `java.util.Objects.equals` 로 null-safe(OTP 후보는 baseline 아님=false 정상). ② `toCandidate`: optionIndex<0 → **동적 RouteOptionApply**(DYNAMIC + snapshot: sourceRouteId/routeName/wayCode/boardingSeq/alightingSeq/laneIndex=null) 생성 → PR-3 수락계약이 새 행 insert. optionIndex≥0(저장) → 기존 4-arg.
- **DI 구조**: RerouteRouteOptionSource 빈 3개. StoredRouteOptionSource(@Component 기존) + OtpPatternRouteOptionSource(@Component, StopPatternPort+OtpSeoulIdentityResolver+TransferStopResolver) + **UnionRouteOptionSource(@Primary @Component, gate=routeOption.otpPatternEnabled)**. provider 는 여전히 단일 RerouteRouteOptionSource 주입 → @Primary 로 Union 받음(구조 무변경, 기존 테스트는 stored 직접 주입이라 무회귀).
- **전용 게이트(codex B10)**: `journey.reroute.route-option.otp-pattern-enabled`(기본 false). RoutingProviderSelector(경로검색 provider) 재사용 금지 — 의미 다름.
- **boardingSeq = 서울 DB 단건규칙 재사용**: TransferStopResolver.resolveSeq(routeId, seoulStopId).isSingle() 이면 seq, 아니면 후보 제외(JourneyTransitIdEnricher.uniqueSeq 와 동일 규칙, codex B4). seoul routeId·stopId 는 OtpSeoulIdentityResolver.resolveBus(sourceStartStopId, pattern.routeGtfsId, shortName) 한 방에(존재검증 포함).
- **방향 = pattern.stops 정차순서**(direction_id 부재): boarding gtfsId(sourceStartStopId) index < alighting gtfsId(sourceEndStopId) index. boarding stop 이 pattern 에 2회 이상=순환/지선 occurrence 불확정 → 제외(codex B5). alighting 은 boarding 뒤 아무 index 하나라도 있으면 OK.
- **실제 제안 ON 금지(codex B2) 계속**: PR-4 는 후보집합 확장까지. ETA 노선별 실주행 미반영(공통 plannedDurationSec)은 PR4c(composer 재평가) 몫. shadow OFF 는 PR4c 후.
### 미결
- boardingSeq 3단매핑 커버리지(OTP route↔서울 route_id↔bus_route_stop seq) 실측 미측(OTP off).
- N+1: pattern 마다 resolveBus+resolveSeq. route dedup 먼저로 완화, 진짜 bulk(routeIds×stopId) 미구현 — OTP off 라 프로덕션 0.
### 검증 (PR-4)
- 편집: stopPatterns.graphql(patterns→stoptimesForPatterns+omitNonPickups/omitCanceled), OtpStopPatternMapper(JSON path data.stop.stoptimesForPatterns[].pattern), fixture 재작성. 신규 OtpPatternRouteOptionSource/UnionRouteOptionSource(@Primary). JourneyRerouteProperties.RouteOption.otpPatternEnabled(기본 false). RouteOptionCandidateProvider(Objects.equals null-safe 2곳 + applyFor 동적/저장 분기).
- 계약 실증(스키마): schema.graphqls:2348 stoptimesForPatterns(omitNonPickups/omitCanceled) → StoptimesInPattern{pattern}. omitNonPickups:true=승차가능 pattern 만, omitCanceled+timeRange=운행중만 → B6 를 OTP 가 처리(우리 검증 로직 없음). StopPattern DTO 무변경.
- `./gradlew compileJava compileTestJava` 그린(warnings=기존 MockBean deprecation).
- 신규/회귀 테스트 전부 그린: OtpPatternRouteOptionSourceTest 9(방향/순환제외/미매핑/비단건seq/dedup/timeout/error/blank) + UnionRouteOptionSourceTest 4(게이트off·on union·dedup(routeId,boardingSeq)·otp非OK 폴백) + RouteOptionCandidateProviderTest 21(20 회귀 + 동적 apply 신규) + OtpStopPatternMapperTest 3 + OtpStopPatternAdapterHttpTest 5 + StoredRouteOptionSourceTest 2. 마이그레이션 없음.
- DI: RerouteRouteOptionSource 빈 3개(Stored/Otp/Union@Primary) — RerouteAcceptIT 컨텍스트 부팅 그린(NoUniqueBean 없음). provider 는 @Primary Union 주입.
- 넓은 회귀(`*Reroute* *RouteOption* *Otp* *JourneyReroutePropertiesTest`) BUILD SUCCESSFUL, 실패 xml 0. JourneyReroutePropertiesTest 는 신규 필드(기본 false)에 무영향.

## national-otp P2-F PR4c: route-option 노선별 실주행 ETA (설계 확정 2026-09-10, 구현 대기)
### 확정 (설계 결정, 사용자 승인)
- **문제(B2 진범)**: RouteOptionEtaCalculator 가 목적지 ETA = 예측승차 + Σ(하차이후 leg plannedDurationSec). 후보 RIDE leg 소요를 **원래 선택 노선 값**으로 씀 → 다른 버스(급행/완행) 실주행 차이 소실.
- **결정적 관찰**: 하차이후 leg 은 baseline·모든 후보 동일 → 개선폭 뺄셈에서 상쇄. 후보마다 다른 건 **board→alight 소요 하나뿐**.
- **A안 확정(경량, composer 안 씀)**: EtaCalculator 의 RIDE leg(waitLeg+1) 소요만 **노선별 OTP 실값**으로 교체, 나머지 합산 그대로. B안(composer 통짜 재평가) 기각 — 하차이후 leg 절대시각 위조 필요(composer 는 진짜 OTP itinerary 전제) + "이후 대기 모름" 문제 재발 + 실시간 주행보정 효과 미미(predict 가 이미 승차시각 실시간).
- **데이터 출처 = OTP 확정**: `Trip.stoptimes[].scheduledArrival/scheduledDeparture`(초, serviceDay 기준) → `alight.scheduledArrival − board.scheduledDeparture` = 노선별 board→alight 소요. serviceDay 무관 delta. 스키마 실측(schema.graphqls:2470 Stoptime, Trip.stoptimes:88). pattern 별 소요는 trip 간 거의 일정 → 대표 trip 하나.
- **같은 하차 보장**: PR-4 필터(pattern.stops 승차 idx<하차 idx)로 후보는 그 하차 정류장 실제 정차 확정 → board·alight 둘 다 pattern 위 → delta 산출 가능.
- **⚠ 공정성 계약("합산 규칙 한 벌")**: baseline 도 후보도 같은 방식으로 rideSec 조회해야. baseline=plannedDurationSec / 후보=OTP 면 비교가 데이터출처 차이가 됨. → **baseline·후보 전부 OTP rideSec**. 조회 실패 시 폴백=plannedDurationSec + 실주행 미반영 표시(실제 제안 게이트).
- **모듈**: 새 포트 `RouteRideDurationPort`(routeGtfsId, boardGtfsId, alightGtfsId, deadline → Optional<Integer> sec) + OTP 어댑터(stop.stoptimesForPatterns→pattern 매칭→trip.stoptimes delta, 또는 전용 쿼리). EtaCalculator.compute +rideSecOverride(null=기존, 하위호환→④ 무변경). provider.evaluate 가 baseline+후보에 rideSec 주입, deadline(evaluationBudgetMs) 안. 실제 제안 ON 게이트(rideSec 반영시만).
### 미결 (구현 중)
- OTP 쿼리 형태: 기존 stoptimesForPatterns 확장(trip{stoptimes}) vs 전용 trip 쿼리. 후보가 pattern/trip id 안 들고 옴 → (boardGtfsId, routeGtfsId)로 재조회.
- rideSec 캐시(graphVersion 키) — OTP off 라 후순위.
- #193(PR-4) 머지 의존성: 코드상 독립(stored 후보에도 적용) but 실제 제안 ON 은 PR-4+PR4c 둘 다 필요. PR4c 는 fresh main 독립 브랜치.
### 검증 (예정)
- OTP rideSec 어댑터(JSON→sec delta, 미매칭 empty), EtaCalculator rideSecOverride(교체/null 하위호환), provider baseline+후보 동일 조회·폴백. RouteOptionCandidateProviderTest 무회귀.

## national-otp P2-F PR4c-1: RouteRideDurationPort + OTP 어댑터 (구현, 브랜치 feat/otp-p2f-route-ride-duration)
### 확정
- **단일쿼리 채택**(plan 의 2단 alias batch 대신): main 은 stopPatterns.graphql=stop.patterns.stops 뿐(stoptimesForPatterns 전환은 PR-4 #193 브랜치, main 미머지). PR4c 전용 쿼리 routeRideDuration.graphql = `stop(id).stoptimesForPatterns(numberOfDepartures:1){pattern{route{gtfsId}} stoptimes{trip{gtfsId stoptimes{stop{gtfsId} scheduledArrival scheduledDeparture}}}}`. board 정류장 한 번 조회로 pattern별 대표 출발편의 **trip 전체 stoptimes** 를 함께 받아 board dep→alight arr delta. `pattern.trips`(limit 없음) 확장 안 함 — numberOfDepartures 로 유계.
- Port=단일노선(plan 시그니처 그대로). 대안 후보 N개는 provider(PR4c-3)가 N회 호출(baseline1+대안), 공유 deadline 안. batch alias 는 최적화 옵션이었을 뿐 계약 아님.
- 방향 판정: trip.stoptimes 순서로 board 를 먼저 만난 뒤 alight 를 만나야 OK. 반대(하행 pattern)면 그 pattern skip→다음 매칭 pattern. 어떤 매칭도 board<alight 유효 delta 없으면 NOT_FOUND.
- RideDurationResult(OK/NOT_FOUND/TIMEOUT/ERROR) — StopPatternResult 철학. NOT_FOUND=정상 미매칭(이 노선이 이 구간 안 감), TIMEOUT/ERROR=장애. 공정성 게이트가 이 구분으로 승격 가름.
### 좌표
- application/route/routing/RouteRideDurationPort.java, RideDurationResult.java — 계약
- infrastructure/adapter/out/api/otp/OtpRouteRideDurationAdapter.java — OtpStopPatternAdapter 미러(RestClient clone+readTimeout=deadline, GRAPHQL_PATH, sendOnce/OtpCallException)
- infrastructure/adapter/out/api/otp/OtpRouteRideDurationMapper.java — 순수, delta 계산
- resources/otp/routeRideDuration.graphql, test/resources/otp/routeRideDuration-success.json
### 검증
- `./gradlew compileJava compileTestJava` OK(경고만, 기존). `--tests OtpRouteRideDuration*` = mapper 5 + adapter HTTP 5 = 10 그린(failures 0). 미배선(회귀0).

## national-otp P2-F PR4c-2: RouteOptionEtaCalculator override 오버로드 (구현)
### 확정
- 4-arg `compute(legs, waitLeg, boardingAt, rideSecOverride)` 추가. 기존 3-arg=null 위임(하위호환). draft 경로 compute(List<JourneyLegDraft>,...)=override null,-1(④ 무변경).
- override 대상 = `waitLeg.legIndex+1` 자리 **정확히 하나**, 반드시 RIDE_BUS. computeFrom 에 (rideSecOverride, rideLegIndex) 전달, 합산 규칙 한 벌 유지 — 그 자리만 분기.
- **후보 폐기 조건 2개**(빈 결과): ①rideLegIndex 자리가 RIDE_BUS 아님(WALK/TRANSFER_WALK 오대체 방지) ②override 지정했는데 그 자리가 아예 없음(overrideApplied=false). 둘 다 "승격 대상 아님".
- RIDE_BUS override 는 walking 합 불변(RIDE_BUS≠WALK/TRANSFER_WALK).
### 좌표
- application/journey/service/RouteOptionEtaCalculator.java:compute(4-arg)/computeFrom(rideSecOverride,rideLegIndex)
### 검증
- `--tests RouteOptionEtaCalculatorTest` = 10 그린(기존 6 무회귀 + override 4: 교체/null 하위호환/RIDE_BUS 아님 폐기/자리 없음 폐기).

## national-otp P2-F PR4c-3: provider 재배선 (구현 중)
### 함정
- **alight 정류장은 waitLeg 가 아니라 RIDE leg(waitLeg.legIndex+1) 의 sourceEndStopId 다.** JourneyCompiler:200-232 확인 — WAIT leg 은 sourceStartStopId=sourceEndStopId=승차정류장(둘 다 board). RIDE leg 이 sourceStartStopId=board, sourceEndStopId=alight. 플랜 SUMMARY 의 "waitLeg.getSourceEndStopId()(alight)" 는 오류. rideSec 조회 alight 는 rideLeg.getSourceEndStopId() 사용. ③ 전제(같은 board+alight)라 baseline·모든 후보 동일 alight.
### 확정 (사용자 결정)
- **easy path 채택**: baseline·후보 둘 다 option.getSourceRouteId() 를 OTP routeGtfsId 로 조회. main 은 busLocalBlID(seoul)라 OTP 미매칭→NOT_FOUND→shadow. 무거운 stopPatterns 재조회+resolveBus 되찾기는 PR-4 머지 후 별건(지금 구현하면 OTP off·PR-4 미머지라 죽은 코드). 프로덕션 journey.reroute.enabled=false(VPS compose 확인) 라 영향 0.

### 확정 (구현)
- **공정성 게이트 위치**: collect() 대안 루프에서 gain 임계 통과 후 `baseline.rideDurationOk() && evaluation.rideDurationOk()` 아니면 filtered("ride-duration-incomparable")+continue(shadow). gain 계산·지표는 종전대로(위에서 이미 계산).
- **예산 공유**: evaluate() 진입 시 RoutingDeadline.of(clock, budgetMs) 하나 생성 → predict 는 deadline.remainingMillis, rideSec 조회도 같은 deadline(predict 뒤 남은 만큼). 이중소비 없음. 진입 시점엔 clock 미tick 이라 predict budget 인자는 종전과 동일 → budget 테스트 무회귀.
- **override cancel 성질**: baseline·후보가 같은 rideSec(테스트 상수)면 승차 leg 소요 대체가 개선폭 뺄셈에서 상쇄 → 기존 gain 단정(540/660 등) 유지. 그래서 기존 20 provider 테스트 + IT 는 rideDurationPort=OK 스텁만 추가하면 무회귀.
- **가드**: option.sourceRouteId / waitLeg.sourceStartStopId / rideLeg(waitLeg+1).sourceEndStopId 중 하나라도 blank 면 OTP 호출 없이 NOT_FOUND. main stored 후보는 sourceRouteId=seoul 이라 실제론 미매칭→shadow(설계대로).
### 함정
- **JourneyRerouteMetrics.KNOWN_FILTER_REASONS 화이트리스트**: 새 사유 "ride-duration-incomparable" 안 넣으면 조용히 "unknown" 으로 접혀 지표가 안 뜬다(테스트 incomp=0 으로 30분 헤맴). 사유 추가 필수.
- IT RerouteRouteOptionIT: givenResolvedBoarding 이 baseline option 에 source_route_id 를 안 넣어 baseline 이 항상 shadow → 제안 0. baseline source_route_id + wait/ride leg source stop id 채우고 @MockBean RouteRideDurationPort=OK 추가해야 함.
### 검증
- `--tests RouteOptionCandidateProviderTest` = 22 그린(20 무회귀 + 게이트 승격막힘/shadow폴백 2). RouteOptionEtaCalculatorTest 10. Otp*RideDuration* 10. RerouteRouteOptionIT 5(부팅=DI 단일 RouteRideDurationPort 빈 OK). 광역 `*Reroute* *RouteOption* *RemainingPath* *Otp* *RideDuration*` NO FAILURES.

## OTP 수도권 shadow 배포 (L, docs/plan/otp-vps-shadow-deploy) — 착수 전 환경 실측 (2026-09-15)
### 확정 (§6 미결 해소)
- **OTP fork 상태 == PLAN §1 정확 일치**: branch codex/otp-phase0-3 @ baseline 02c0b4b. 미커밋 = 프로덕션4(H TripPatternForDates + F DestinationArrivalPaths/PathConfig/McRangeRaptorConfig) + 테스트3(TripPatternForDateTest/RaptorRoutingRequestTransitDataCreatorTest/TripPatternForDatesTest) + untracked test/performance/seoul-metro/. B/C/E2 오염 없음.
- **Java 25 확정**: OTP fork pom `<release>25</release>`. 런타임 base = eclipse-temurin:25-jre (docker manifest inspect = 존재, amd64 O). 로컬엔 25-jdk·maven-3.9-eclipse-temurin-25 있음(빌드용), 25-jre 는 PR-1 에서 pull+digest 고정. temurin jre=Ubuntu 계열이라 curl 없음 → Dockerfile apt 설치 유지.
- **port 127.0.0.1:18080 = FREE** (VPS compose+env grep 0건). 충돌 없음.
- **OTP env 부재 확인 = clean shadow**: VPS compose/env 어디에도 ROUTING_OTP/OTP/18080 0건. api/worker 는 ROUTING_OTP_BASE_URL 없음 → 전환 시 재생성 필수(PLAN 함정대로). reroute flag 도 compose/env 부재 → journey.reroute.enabled 코드 기본값(OTP off 라 영향 0).
- **soak wrapper 위치 = OTP fork test/performance/seoul-metro/**: 형제 스크립트(compare_graphql.py/collect_process_memory.py/summarize_run.py) 존재, run_isolated.py 도 있으나 PLAN대로 재사용 금지(2nd JVM). wrapper 는 형제 import 하는 fork 코드 → PR-0 harness 커밋에 포함이 자연스러움.
- **이미지 배치**: JAR 빌드=fork(PR-0), Dockerfile+GHCR push=nextroute repo(PR-1). otp-config(feature flags)=이미지 굽기(codex), 런타임 graph.obj 만 file-mount.
### 함정 (환경 실측)
- **VPS 메모리 실측**: total 7901M, available 5195M(free 698 + buff/cache 4941 회수가능). 현 RSS 합 ≈ api675+worker631+pg2127+obs470(6컨테이너)+ml36+redis9 ≈ 3.95G. +OTP peak~2.0G = ~5.95G(PLAN "actual 5.9G" 일치). obs 스택 실측 470M = PLAN 예산 0.5G 안. **디스크 22G free**.
- **⚠ 호스트 swap 843M 이미 사용중**(PLAN 은 clean 가정). OTP 자체는 memswap_limit=3000m 로 swap 0 이라 OTP OOM 무관, 단 호스트 전반 압력 존재 → soak 중 `free -m` swap 증가 모니터 중요도 ↑.
- **app 실제 JVM = -Xmx768m / mem_limit 1200m**(PLAN §3 좌표의 -Xmx768m 확인). worst-case 합산 PLAN 계산 유효.
- `/srv/nextroute/otp` 디렉터리 부재 → runbook 에 mkdir -p /srv/nextroute/otp/<graphVersion> 선행 명시 필요.
### 미결 (여전히 착수 후 확정)
- eclipse-temurin:25-jre 정확 digest 고정 = PR-1 에서.
- OTP adapter in-flight semaphore = 배포 범위 밖, runbook 선행조건.

## OTP shadow 배포 — 세션 분리 확정 (2026-09-15, 사용자 조율)
### 확정 (실행 구조)
- **3 세션** (git 의존 아님, 값 핸드오프 순서 강제):
  - **S1** = PR-0. OTP fork(codex/otp-phase0-3). H+F 4+테3+seoul-metro harness+soak-wrapper 한 커밋 → 깨끗 재빌드 → JAR. 하드경계(다른 repo).
  - **S2** = PR-1(Dockerfile.otp+GHCR push, nextroute 브랜치) + P2(그 이미지로 graph 재빌드, 로컬 op). 묶은 이유=graph 를 그 이미지로 빌드해야 serialization identity 일치. graph 는 커밋 안 함(대용량).
  - **S3** = PR-3(compose otp 서비스+app env+OtpRoutingProperties.graphVersion bump) + PR-4(runbook+release-manifest). 둘 다 nextroute·둘 다 S2 값 소비. 브랜치 2개(파일 안 겹침).
- **graphVersion bump = PR-3 에 접음**(compose 가 graphVersion 경로 참조 → 응집). 별 PR 안 만듦.
- **핸드오프 파일**: docs/plan/otp-vps-shadow-deploy/handoffs/S{n}-out.md 로 고정(세션간 컨텍스트 미인계 대비 재현성).
  - S1→S2: JAR 경로+JAR SHA-256+fork commit SHA+revision+id 276.
  - S2→S3: GHCR image digest+temurin base digest+graph.obj SHA-256/크기+graphVersion+service window(2026-11-07).
  - S3: 전부 → manifest 대조.
- feedback-per-task-pr: nextroute PR(1·3·4) 서로 다른 파일 → 각자 fresh main 독립 브랜치, 스택 0.

## OTP shadow S1(PR-0) 구현 로그 (2026-09-15)
### 확정
- fork 커밋 = **8dbad55** (부모 02c0b4b baseline). 프로덕션4(H TripPatternForDates + F DestinationArrivalPaths/PathConfig/McRangeRaptorConfig)+테스트3+seoul-metro harness+신규 soak_compose.py+test_soak_compose.py 한 커밋. .gitignore(__pycache__) 추가.
- H 실체: TripPatternForDates 가 pattern×date 별 nStops*nTrips arr/dep int 배열 물질화 → TripTimes[]+per-trip offset lazy lookup.
- F 실체: DestinationArrivalPaths.qualify() allocation-free MutableDummyPath 프리필터, scalarOnlyComparator 플래그 게이트(호출부 true). ⚠정확성 민감=P4_FORMAL_PENDING, README correctness fingerprint 재현 필요.
- soak_compose.py = compose otp(이미 뜬 컨테이너) 대상 soak. run_isolated 와 대비(신규 JVM 안 띄움). load 종료후 collector SIGTERM graceful shutdown, deploy identity(image digest/cgroup Memory·MemorySwap/JAR·graph SHA) 기록. 순수헬퍼(deploy_identity/collector_covered/measured_end) 단위테스트 7.
### 함정
- **OTP 빌드가 Spotless(prettier) 단계에서 죽는다** ← maven:3.9-eclipse-temurin-25 이미지에 node/npm 없음. 증상="Can't automatically determine npm executable", validate 단계라 전체 블록. **가드: `-Dplugin.spotless.skip=true`** (pom 이 `<skip>${plugin.spotless.skip}</skip>` 로 파라미터화 — `-Dspotless.skip` 은 무효, 30분 헤맴). 포맷 체크라 바이트코드/JAR identity 무관(소스 이미 커밋). CI 는 node 있어 무관.
- **⚠ stale JAR 함정**: 첫 빌드 실패했는데 `mvn ... | tail` 파이프가 exit 0 으로 보고 → otp-shaded/target/ 의 **Sep-11 dirty JAR(SHA 54bbdbcf..db7f, git.dirty=true, commit=02c0b4b)** 를 확정본으로 오인할 뻔. PLAN 이 경고한 그 JAR. **가드: 빌드 후 otp-project-info.properties 의 git.commit.id==8dbad55 && git.dirty=false 확인 후에만 JAR SHA 채택.** clean package 로 stale 제거.
### 미결
- 재빌드(8dbad55, clean, spotless skip) 진행중 → JAR SHA-256 + git.dirty=false 확인 후 handoffs/S1-out.md 확정. id 276 은 소스=276 확인됨.
### 검증 (S1)
- clean 재빌드 JAR = SHA-256 `dcd08dedf7060bca3f89a14bd645bf972eda4998cc3acd8e5bab17a02ce45284`, git.dirty=false, commit 8dbad55, id 276. (dirty 54bb 와 다름 = 진짜 재현본.)
- 빌드: `docker run maven:3.9-eclipse-temurin-25 mvn clean package -pl otp-shaded -am -DskipTests -Dplugin.spotless.skip=true` 성공.
- 커밋된 H+F 테스트3 = 18 그린(TripPatternForDateTest 7 / TripPatternForDatesTest 7 / RaptorRoutingRequestTransitDataCreatorTest 4, failures 0). 이 3개 모두 application 모듈=H 커버.
- soak_compose 순수헬퍼 테스트 7 그린, 기존 harness 40 그린.
- ⚠ **전체 8,225 스위트 미실행**(비용). F(raptor path qualify) 회귀 = raptor 모듈 전체 테스트로 커버중. F 정확성 최종 게이트 = P4 correctness fingerprint(4 OD, PENDING, 전환 전).
### 배포
- handoffs/S1-out.md 확정. S2 입력 = JAR경로+SHA dcd08ded+commit 8dbad55+id276+빌드명령.
- **PR**: minsuk330/OpenTripPlanner#1 (https://github.com/minsuk330/OpenTripPlanner/pull/1), base dev-2.x, isCrossRepository=false (upstream 아님). 브랜치 원격 push 완료.

## OTP shadow S2(PR-1 이미지 + P2 graph) 구현 로그 (2026-09-15)
### 확정
- **Dockerfile.otp = nextroute PR #195** (base main, feat/otp-shadow-image). FROM temurin 25-jre amd64 digest 고정, curl apt, otp.jar+otp-config.json COPY, exec-form entrypoint, OCI label(revision/jar-sha/ser-id/base). 빌드컨텍스트(jar+config)=fork 산출물이라 커밋 제외.
- **GHCR image**: `ghcr.io/minsuk330/nextroute-otp:20260915-8dbad55` digest `sha256:77c240387c804135700bb466fb61ee7c1b0d969998a6bd2420f58099416eaa5a` (amd64 단일). base amd64 `sha256:65655f70..`, manifest-list `sha256:15090d15..`.
- **graph.obj**: SHA `4e098383e95566805f88a5de77e1cff9fe5838ef970cfa12345236d97e7ed72c`, 229,616,986 bytes, header 0000276(ser id 일치→load OK). \|V\|808,616 \|Patterns\|3,936 \|Stops\|43,783. 입력 SHA=기존 manifest 동일(gtfs 0cb23b0d/osm 0be8f32b). 로컬 원본=tools/transit-routing-benchmark/data/otp-seoul/graph-otp276-4e098383.obj(커밋금지). S3 scp 원본.
- OTP transitService 창 = [2026-09-14, 2026-11-16) (빌드일 -P1D~P2M) → 만료 2026-11-15. graphVersion 제안 seoul-bbox-202503-cal20260707_20261108-otp276-g4e098383 (S3 확정).
### 함정
- **🔴 PLAN healthcheck 쿼리 `{feeds}` 가 2.10 에서 죽는다** ← 2.9 는 feeds=scalar list 였으나 2.10 은 `[Feed]` object → subselection 필수. 증상 `Validation error (SubselectionRequired@[feeds])`. **가드: S3 PR-3 healthcheck 를 `{feeds{feedId}}` 로 정정**(data.feeds feedId 존재 + errors 없음). 안 고치면 컨테이너 영원히 unhealthy. S2-out.md 에 수정 compose 스니펫 있음.
- **GHCR 로컬 push 최초 = 403** ← docker cred 에 write:packages 없음(gh CLI 토큰도 없음). 가드: `docker login ghcr.io -u minsuk330` + classic PAT(write:packages) 필요. CI(GITHUB_TOKEN)만 써와서 로컬 첫 push 라 발생.
- otp-config 이미지 굽기 검증: serve 때 graph.obj **파일만** file-mount → 베이크된 /var/opentripplanner/otp-config.json 유지 확인(dir mount 시 가려짐). graph build 때는 stage dir 통째 mount 라 build-config+otp-config 다 stage 에 둠(필수).
### 검증 (S2)
- buildx --push 성공, 원격 digest 77c24038 확인, label 4값 정확.
- graph 재빌드(PR-1 이미지 --build --save) 3m26s, header 0000276.
- readiness smoke(graph.obj file-mount, -Xmx1900m): `{feeds{feedId}}`={"data":{"feeds":[{"feedId":"1"}]}}(errors 없음), planConnection 서울시청→강남 실경로(버스143/640,472/144). post-load RSS≈1.693GiB(로컬 참고, 3000m soak=S3).
### 배포
- handoffs/S2-out.md 확정. S3 입력 = image digest+base digest+graph SHA/크기/ser276+service window(2026-11-15)+graphVersion+**healthcheck 정정**.
- **PR**: minsuk330/next-route#195 (https://github.com/minsuk330/next-route/pull/195), base main.

## OTP shadow S3(PR-3 compose+env+graphVersion / PR-4 runbook+manifest) 구현 로그 (2026-09-15)
### 확정
- **PR-3 = nextroute #196** (feat/otp-shadow-compose, base main). compose.yaml otp 서비스 신설 + app-environment 앵커에 ROUTING_OTP_BASE_URL=http://otp:8080 + 토글2개(otp-enabled=false/default=ODSAY, api·worker 양쪽 상속). OtpRoutingProperties graphVersion→seoul-bbox-202503-cal20260707_20261108-otp276-g4e098383, schemaVersion→otp-2.10.0-planConnection-v1.
- **PR-4 = untracked 산출물**(GitHub PR 아님): docs/plan/otp-vps-shadow-deploy/deployment-runbook.md + release-manifest.json. tools/·docs/plan/ 이 untracked 관례라 manifest·runbook 도 로컬 파일. 2.9 benchmark manifest(tools/.../data/otp-seoul/release-manifest.json)는 **손 안 댐**(live prod graph 기록 보존) — shadow manifest 는 plan 디렉터리에 새로 씀.
### 함정
- **compose $ 보간**: healthcheck 쉘의 `$R`/`$(...)` 는 compose 가 변수 보간 → `$$R`/`$$(...)` 로 이스케이프 필수. `docker compose config` 로 렌더 확인.
- **bind mount create_host_path**: graph.obj 소스 없이 `up -d otp` 하면 Docker 가 **빈 디렉터리 graph.obj** 생성. runbook: scp+SHA검증 → 그 다음 up. 순서 강제.
- **adapter planConnection 쿼리는 2.10 에서 안 깨짐**(feeds 와 달리): src/main/resources/otp/planConnection.graphql 를 컨테이너에 실투입 → edges 정상 반환. 전환 시 이 쿼리는 재작성 불필요(feeds healthcheck 만 정정 대상). 첫 curl 시도 EOF 에러는 쉘 이스케이프 문제였고 python POST 로 정상 확인.
- schemaVersion/graphVersion 은 단순 버전태그 string(캐시키·메타). 신규 로직 없어 계약 테스트 불필요, 검증=compose config+compileJava.
### 검증 (S3)
- `docker compose config` 유효(exit 0). otp 블록: mem_limit/memswap 3145728000=3000m, ports 127.0.0.1:18080, graph.obj bind, healthcheck `{feeds{feedId}}`. ROUTING_OTP_* env 가 api·worker 양쪽 렌더 확인.
- `./gradlew compileJava` BUILD SUCCESSFUL.
- release-manifest.json JSON valid. config SHA build=16bfbf50/otp=342b442d 기록.
### 배포
- **VPS 수동**: OTP_IMAGE=digest .env, mkdir /srv/nextroute/otp/<graphVersion>, scp graph.obj+SHA검증, `docker compose up -d otp`만(api/worker 재생성 금지). 상세=deployment-runbook.md.
- **PR**: #196. shadow 세션 정리 — S1=PR-0 fork(OpenTripPlanner#1) / S2=PR-1 Dockerfile+image(#195) / S3=PR-3 compose(#196)+PR-4 untracked(runbook+manifest). 코드 전부 끝.

## OTP shadow VPS 배포 실행 (2026-09-15, 사용자 "VPS 배포까지 자율" 승인)
### 확정
- **#195·#196 main 머지**(ea4596c). **VPS 배포 라이브**: otp 컨테이너 healthy, feeds+planConnection(버스472/140) 실경로 응답.
### 🔴 함정 (하마터면 프로덕션 파손)
- **VPS compose.yaml 은 git repo 아님 + repo main 과 드리프트**. VPS 에만 있는 미커밋 프로덕션 설정: app `-Xmx768m`/`mem_limit 1200m`, Apple `.p8` 마운트, `JOURNEY_NOTIFICATION_RELAY_ENABLED=false`(api 부팅 가드). **repo compose scp 로 덮으면 앱 OOM+apple revoke+worker relay 가드 파손.** 가드: VPS 사본에 otp 블록+env 3줄만 **외과적 additive 삽입**(diff 로 removal 0 확인) 후 scp. 원본은 compose.yaml.bak-20260915 백업.
- bind mount 순서: graph.obj scp+SHA검증(4e098383) → 그 다음 `up -d otp`. dir /srv/nextroute/otp/<graphVersion> 선mkdir.
### 검증 (배포)
- `docker compose up -d otp` = **otp 만 생성**(api/worker created 2026-09-07 그대로, 8일 uptime healthy = 재생성 0).
- otp healthy 22s(x86 native). `{feeds{feedId}}`=feeds OK. RSS 1.464GiB/2.93GiB(50%, 한도밑). available 4637→3466M, swap 845→874M(+30M, 무압력).
- **rollback 드릴**: `docker compose stop otp` → api/worker healthy 유지 → `up -d otp` 재기동 healthy. 앱 무영향 확인.
- manifest ↔ 실 image digest 77c24038 / graph SHA 4e098383 / id 276 대조 일치.
### soak (짧은 c1/c2/c4, VPS 실측 2026-09-15)
- harness = OTP fork test/performance/seoul-metro/{soak_compose,compare_graphql,collect_process_memory,summarize_run}.py 를 VPS /root/otp-soak 로 scp. VPS python3.10, docker exec PID1 RSS + host port 18080 부하. corpus 4 OD(cityhall-gangnam/cheonggye-sadang/bupyeong-seoul/bupyeong-gangnam).
- **결과(req40/warmup10)**: c1 peakRss 1566M/contPeak 1612M, c2 1568/1614, **c4 1723/1771M**. 전 run memErr 0, coverage before+after true, 샘플갭 없음. **최대 1771M ≪ cgroup memory.max 3145728000(3000m), 59%**. -Xmx1900m heap 근처도 안 감. host swap 869→870M 평탄, available >3.5G = 이웃 무영향.
- status=INCOMPLETE 는 **정상**(--gc-log 안 줌 → gcLogMissing, 메모리 soak 유효. soak_compose.py:170 주석 확인).
- latency(c1 measured): p50 1161/p95 1406/p99 1653/max 2246ms — elaborate planConnection(다필드) 응답, 오류 0.
- **함정(무해)**: collect_process_memory 가 mac용 `sysctl vm.swapusage` 프로브 → Linux 에서 "cannot stat" 경고. RSS 는 docker exec 로 수집돼 무관. output-dir 는 exist_ok=False → run 별 fresh 경로 필수.
### 미결 (선택)
- **30분 지속 soak(c4)** 미실행 — 짧은 run 은 누수 징후 0(delta +27M/163s)이나 장시간 누적 확인은 별도. 전환 전 권장.
- OTP_IMAGE 는 VPS .env 에 digest 고정 기록됨.
## 2026-09-15 journey-reroute-nextstop PR-0 (스파이크 — 절단표현 + 진행판정)

산출 = 문서(이 항목) + fixture `src/test/resources/otp/planconnection-stopcall-times.json`. 코드·마이그레이션·플래그 없음. 결론: **두 축 다 실현 가능. 단 legacy 경계 우회(Q1) + copyToRevision trim 변형(Q2)이 전제.**

### 확정 (Q1 — board→X 소요 + 지도선 슬라이스, 투영 없음)
- 현재 `planConnection.graphql:42` 는 `stopCalls.stopLocation{gtfsId,name,lat,lon}` 만 받고 **시각을 안 받는다**. `legGeometry.points`(:49)는 이미 받음. 진짜 결핍 = **stopCall 시각뿐**(PLAN 리뷰가 맞음). PR-A 가 `schedule{time{arrival departure}}` + `realTime{arrival{time delay} departure{time delay}}` 를 추가.
- board→X 소요 = `X.stopCall.time − board.stopCall.time` = **순수 뺄셈, 투영 0**. fixture 실측: 143번 롯데백화점(occ0 08:12:28)→용산구청(occ5 08:22:50) = **622s**, board→고속터미널(occ8) = 936s = `leg.duration` 일치.
- 절단 지도선 board→X = `stopCalls[board..X]` **좌표 이어그림, 투영 0**(fixture 6좌표). polyline 디코드·투영·오차·폴백 전부 불필요(PLAN 확정과 일치).
- **유실 경계 = `LegacyRouteResponseMapper.toSubPath`(:114)**: polyline=null(:153 3번째 인자), `sectionTime`=분단위 반올림(:121 — 초·정류장별 시각 소멸), `StationResult`(:164 `toStations`)=`(occurrenceIndex, sourceStopId, name, lon, lat)` **시각 필드 없음**. 즉 `RoutingLeg.geometry.points`+`boardAt/alightAt`+`StopOccurrence` 좌표가 원천엔 있으나 PathResult 변환이 **전부 버린다**.
- `RemainingRouteSearchService.loadOtp`(:155)가 검색 직후 즉시 `toLegacy` 를 탄다 → **PR-A 는 mapper 확장이 아니라 legacy 우회가 깨끗**: RIDE 재탐색 경로만 `RoutingResult`/`RoutingLeg`(+stopCall 시각) 를 직접 소비(중립 `StopCall` 모델). SubPathResult 34필드 확장/StationResult 시각추가는 검색(#1) 정적 계약까지 흔들어 회귀면 큼([[feedback-server-static-search-front-realtime]]).
- `StopOccurrence`(record) 시각 필드 없음. `sourceStopSequence`·`tripPattern` 자리는 있으나 mapper 가 null 로 채움(`OtpPlanConnectionMapper:175,:189`). PR-A 중립 StopCall = StopOccurrence + `schedule/realTime` 시각 + `(trip, sourceStopSequence, occurrenceIndex)` 식별.

### 확정 (Q2 — 진행중 RIDE 하차점 교체 + progress 보존)
- `JourneyLeg.copyToRevision`(:179)이 progress 전 필드 承계: `lastProgressId·progressGeometrySegmentIndex·progressFraction·progressLegFraction·progressObservedAt·progressSectionId·remaining{DistanceMeters,DurationSeconds,Stops}·predictedEndAt·evidenceSource/ObservedAt`. `selectedRouteOptionId` 만 비움(유령 FK 방지).
- **절단은 꼬리 자르기**(X 가 현재위치보다 앞, 옛 하차점보다 뒤) → `progressGeometrySegmentIndex`·물리위치·`lastProgressId` 안 흔들림. **"몇 분 남음"이 뒤로 안 튄다**(꼬리 truncation 은 현재위치 이전 인덱스 불변).
- 진행 가드 = `applyProgressIfNewer`(`JourneyLegRepository:52`) WHERE `progressObservedAt is null or progressObservedAt < :observedAt` = **시각 단조, id 아님**. `lastProgressId` 는 DUPLICATE 판정 전용(`JourneyProgressService:145`).
- "재생 id" 방어 이중: ① 새 revision 발행 → 옛 revision 태그 progress 는 `JourneyProgressService:62`(`command.routeRevision() != journey.getRouteRevision()` → STALE_ROUTE_REVISION)에서 **leg 도달 전 선차단** → 클라 강제 재조회 ② 같은 revision 내 늦게 온 관측은 observedAt 단조가 막음.

### 함정
- **copyToRevision 만으로는 절단 RIDE 가 틀린다**: `endStopId/endName`=옛 하차점, `plannedDurationSec`=옛 leg 전체, `remaining{Stops,Duration,Distance}`·`progressLegFraction`=옛(먼) 하차점 기준(분모). X 로 절단하면 이 값들이 **옛 값 그대로** → "몇 분 남음"이 X 아닌 옛 하차점까지. **PR-4 필요 = `copyToRevisionTruncated(newRev, X식별, board→X초)` 변형** or copy 후 조정: `endStopId/Name→X`, `plannedDurationSec→board→X`, `remaining*·legFraction→X 기준 재계산`. **보존**: `progressGeometrySegmentIndex·lastProgressId·progressObservedAt·progressFraction`(구간내 비율).
- **⑤ `rebuild` 경계가 PR-4 에 안 맞는다**(`RerouteAcceptTxService:229`): 규칙 = `legIndex<fromLegIndex` → copyToRevision(진행보존) / `>=fromLegIndex` → 새 JourneyLeg(PENDING, 진행 없음). ⑤ 절단점=**미래 WAIT**라 새로 만들어도 진행 없음이 정상. PR-4 절단점=**현재 RIDE(진행중)** → 그 규칙대로 새로 만들면 진행 전멸 = GPS 엔진 리셋. 현재 RIDE 는 **copy+trim = 제3케이스**(순수 copy 도 순수 rebuild 도 아님). PR-C composer 가 절단 leg 를 이 케이스로 방출하고 rebuild 가 `legIndex==currentLegIndex && 절단` 특수분기.
- `clearProgressAndPrediction`(`JourneyLeg:220`)은 **꼬리(Y) 전용**. 절단 RIDE 에 쓰면 진행 소멸 — 쓰지 말 것.
- 절단 RIDE 의 짝 WAIT(`pairedLegIndex`, `JourneyLegDraft`)은 프리픽스(복제)라 불변. 갈아탈 Y = 새 WAIT+RIDE 꼬리, pairing 은 꼬리에서 새로 맺음.

### 좌표
- src/main/resources/otp/planConnection.graphql:42 — stopCalls(시각 미쿼리, PR-A 확장점)
- infrastructure/adapter/out/api/otp/OtpPlanConnectionMapper.java:166 toStops — StopOccurrence 시각·seq null(:175 stopCall / :189 from·to)
- application/route/service/LegacyRouteResponseMapper.java:114 toSubPath — polyline null(:153)·sectionTime 분단위(:121)·시각 유실 경계(PR-A 우회 대상)
- application/route/routing/StopOccurrence.java — record, 시각 필드 없음(중립 StopCall 신설 근거)
- application/journey/service/RemainingRouteSearchService.java:144 loadOtp — clock.instant() 고정 + :155 즉시 toLegacy
- domain/journey/entity/JourneyLeg.java:179 copyToRevision — progress 承계(절단엔 trim 변형 필요) / :220 clearProgressAndPrediction(꼬리 전용, 절단 금지)
- domain/journey/repository/JourneyLegRepository.java:52 applyProgressIfNewer — observedAt 단조 가드(id 아님)
- application/journey/service/JourneyProgressService.java:62 — routeRevision 불일치 선차단(재생 id 방어①)
- application/journey/service/RerouteAcceptTxService.java:229 rebuild — ⑤ 선례(PR-4 확장 대상, 경계규칙 부적합)
- src/test/resources/otp/planconnection-stopcall-times.json — PR-A 시각 fixture(PR-0 산출, board→X 622s·지도선 6좌표 실측)

### 미결
- PR-A **legacy 우회 vs DTO 확장** 최종 택 = PR-A 착수 시 확정(우회 권장, 위 근거). **national OTP 마이그(P2-B/P2-G) 담당과 조율 필수**(PLAN 명시 — 병렬 중복 위험).
- 절단 RIDE progress 의 앱 GPS 엔진 정합: `progressGeometrySegmentIndex` 가 절단 geometry 기준으로 재기준 필요한지(앱이 slice 된 지도선을 다시 받으므로 segmentIndex 의미가 바뀔 수 있음). 앱 계약 확인 = PR-4.

### 배포
- PR-0 = 문서+fixture. 마이그레이션·코드·플래그·설정 **없음**.

### 검증
- 코드 리딩 스파이크(변경 0). fixture JSON 파싱 유효 + worked example 실측(python): board→X(용산구청)=622s(순수 뺄셈), board→full=936s=leg.duration 일치, 지도선 slice=6좌표, realTime shape(occ0·occ1 delay=0/60) 확인. fixture 소비 테스트는 PR-A 가 작성.

## 2026-09-15 otp-provider-switchover PR-1 (OTP 동시성 gate)

### 확정
- **interface 에 role 파라미터 추가**: PLAN §4 는 `tryAcquire(RoutingDeadline)` 였으나 codex 가 요구한 "메트릭 역할(api/worker) 태그"를 지키려면 어댑터가 호출자 역할을 알아야 한다 → `tryAcquire(RoutingDeadline, String role)`. 단일 글로벌 semaphore 는 그대로(역할 분할 아님). role 은 저카디널리티 고정값("api"/"worker").
- **메트릭 3종을 어댑터가 발행**: `otp.sem.acquire{role,result=success|saturated|redis_error}` 카운터 + `otp.sem.wait{role,result}` 타이머. PLAN 이 따로 적은 `otp.sem.redis_error` 는 acquire{result=redis_error} 로 흡수(별 이름 안 만듦, 카디널리티 절약).
- **startup validation = 별도 @PostConstruct 빈**(`OtpConcurrencyConfigValidator`). properties 안에 넣지 않은 이유: `leaseMs ≥ max(api odsayMs, worker searchBudgetMs) + margin` 은 3개 properties 를 교차 참조 → @ConfigurationProperties 자체 검증으로는 부족. 현값 api 2000/worker 3000/margin 2000 → 요구 최소 5000, 기본 lease 8000 통과.
- **worker 예산 출처 = `JourneyRerouteProperties.getRemainingPath().getSearchBudgetMs()`**(=3000). api = `RouteSearchDeadlineProperties.getOdsayMs()`(=2000).
- **deadline 1개 공유가 계약**: api(runSearch)·worker(load) 둘 다 deadline 을 한 번 만들어 gate 대기 + OTP 호출에 같은 인스턴스 주입. worker 는 기존 loadOtp 가 자체 생성하던 것을 제거하고 loadOtpGated 에서 만들어 넘김. 테스트가 `isSameAs` 로 동일 인스턴스 고정.
- **포화 응답**: api = `OdSayApiException.timeout("OTP semaphore saturated")`(handleOtpSaturated, 기존 504 계약 재사용, ODSAY 폴백 없음). worker = 빈 목록 + `metrics.recordRemainingSearch("otp-saturated")`(재탐색 실패 계약, OTP-only).
- **fail-closed**: Redis 예외 = empty(포화와 동일). mem_limit≠동시성상한이라 fail-open 금지.
- **best-effort 상한**: 공용 allkeys-lru Redis 에 ZSET(`otp:sem:permits`), 축출 가능 → 코드/주석에 "강한 전역 상한 아님, 하드 상한=OTP mem_limit" 명시(사용자 리스크 감수 결정).

### 함정
- `redisTemplate.execute(script, keys, args...)` 는 varargs → Mockito 스텁 매처 개수를 실제 호출 인자 수(keys 1 + args 3)에 맞춰야 매칭됨. fail-closed 테스트에서 `any(),any(List),any(),any(),any()` 5개로 맞춤.
- Lua now 는 **Redis TIME**(`redis.call('TIME')`)로 계산 — app Clock 아님(api/worker skew 회피). ZREMRANGEBYSCORE + ZCARD + ZADD 를 한 EVAL 로 원자화.
- acquire 실패(정원 초과)시 Lua 가 ZADD 안 함 → 실패 토큰 잔류 없음(재시도마다 새 UUID 여도 leak 없음).
- **JourneyTransferAssessmentIT 실패는 기존 무관**: origin/main(ea4596c) 클린 베이스라인(내 변경 stash 후)에서도 동일 실패(1/1). 정적 데이터(busLocalBlID 미해석) 의존, PR-1 무관. 재조사 방지.

### 좌표
- application/route/routing/OtpConcurrencyGate.java — Port(+OtpPermit record)
- infrastructure/adapter/out/cache/route/RedisOtpConcurrencyGateAdapter.java — Lua EVAL semaphore
- application/route/config/OtpConcurrencyProperties.java — permits(4)/leaseMs(8000)/retryIntervalMs(20)/safetyMarginMs(2000)
- application/route/config/OtpConcurrencyConfigValidator.java — @PostConstruct lease≥예산+margin 강제
- application/route/service/RouteSearchService.java:100 runSearch OTP 분기(gate 대기→runOtpSearch(deadline)) / handleOtpSaturated
- application/journey/service/RemainingRouteSearchService.java loadOtpGated → loadOtp(deadline)

### 배포
- **마이그레이션 없음**. 신규 설정 `routing.otp.concurrency.*`(전부 기본값, yaml 미기재 = 코드 기본 사용).
- **PR-1 머지 후 앱 재배포 시점엔 gate dormant**: otp-enabled=false(기본) → runSearch/load 의 OTP 분기 미진입 = gate 미호출. 회귀 0.
- 전환(별도 결정): compose api/worker 에 `ROUTING_OTP_BASE_URL=http://otp:8080` + `ROUTING_PROVIDER_DEFAULT_PROVIDER=OTP` + `ROUTING_PROVIDER_OTP_ENABLED=true` 3값 + 재생성. 롤백=3값 되돌림.

### 검증
- `./gradlew compileJava` / `compileTestJava` 통과.
- 신규 단위 27: RouteSearchServiceTest 11(+OTP gate 3), RouteSearchServiceOtpWiringTest 2, RemainingRouteSearchServiceTest 8(+OTP gate 2), RemainingRouteSearchServiceOtpTest 2, RedisOtpConcurrencyGateAdapterTest 4(fail-closed/interrupt/expired/release-null). 실패 0.
- 신규 IT 5: RedisOtpConcurrencyGateAdapterIT(정원N/반납재획득/lease만료회수/idempotent/동시반납). 실 Redis(testcontainers). 실패 0. → @SpringBootTest 기동으로 OtpConcurrencyConfigValidator @PostConstruct 도 통과 확인.
- 전체 `./gradlew test` = 2091 tests, 1 failed(JourneyTransferAssessmentIT=기존 무관, 위 함정), 3 skipped.

## 2026-09-15 otp-provider-switchover 전환 시도 → 롤백 (예산 블로커 발견)

### 확정 (전환 블로커 = PR-1 무관, OTP 호출 예산 부족)
- **실 트래픽 OTP 전환 시 검색 100% 502**. 원인 = OTP planConnection 왕복이 api mandatory-stage 예산 `route.search.odsay-ms=2000ms` 초과 → RestClient readTimeout(=남은예산) 발화 = "Request cancelled" I/O error → handleOtpFailure ENGINE_ERROR → 502.
- **실측(2026-09-15 VPS)**:
  - otp:18080 직접 planConnection(강남역→서울역, warm) = **1.6s**(3회, edges 정상, routingErrors 빈). 
  - api 경유 검색 = **매번 502 at t=2.01s**(5/5). readTimeout 2000ms 정확히 발화. 차이 ~0.4s = api 측 RestClient 연결+요청직렬화+대용량 응답 역직렬화(legs/geometry/stopCalls) 오버헤드.
- **gate(PR-1) 정상 무관**: permit N=4 즉시 획득(대기 0), validator 통과. 502 는 permit 획득 후 OTP 호출 자체가 timeout. semaphore 는 제 일 함.
- **ODSAY 는 200**(롤백 후 t=2.3~3.7s): ODSAY 도 느리지만 mandatory ODSAY 단계는 odsayMs 안에 들고 나머지는 enricher 라 degrade. OTP 는 OTP 호출 자체가 mandatory 단계라 초과=하드 502.

### 함정
- 전환 = `ROUTING_PROVIDER_OTP_ENABLED:"true"` + `DEFAULT_PROVIDER:OTP` compose 외과삽입(diff 2줄만, removal 0 확인) + `docker compose --env-file .env up -d --no-deps --force-recreate api worker`. 정상 반영·기동됨(env printenv/validator 로그 확인). **문제는 배선이 아니라 예산.**
- 롤백 = 백업 compose 복원(compose.yaml.bak-20260915-toggle) + 재생성. 즉시 ODSAY 200 복구.

### 미결 (전환 재개 전 해결 필요 = 새 PR)
- **OTP 호출 예산 상향**: 현 `runOtpSearch`/`loadOtp` 는 `ctx.budgetMillis(odsayMs=2000)` 재사용. OTP 왕복 ~2.0s+ 이라 부족. 선택지: ① OTP 전용 예산 property(`route.search.otp-ms`, 예 3000~3500) 신설 + deadlineMs(현 3000) 동반 상향 ② odsayMs 자체 상향(ODSAY 롤백 경로 tail 도 영향, 단 ODSAY 는 60ms라 무해). deadlineMs 가 상한이라 같이 올려야. **tail-cutting 설계(RESULTS.md 근거) 재검토 대상 — 사용자 결정 필요.**
- 재확인 필요: 복잡 경로(다환승)의 planConnection latency 분포. 1.6s 는 단순 경로 warm 값 — p90/p99 로 예산 정해야.

### 배포 (현재 상태)
- **전환 롤백 완료 = dormant 유지**. api/worker = nextroute:20260915-223926-eb50084(PR-1 gate 코드 포함, dormant), OTP_ENABLED=false/DEFAULT_PROVIDER=ODSAY. ODSAY 라이브 정상.
- VPS 백업: compose.yaml.bak-20260915-toggle(전환 전=dormant, 현재 이걸로 복원됨), compose.yaml.bak-20260915-otptoggle-attempted(전환 시도 상태 보존).

## 2026-09-16 national-otp P2-C → 재탐색 캐시 제거 (접기)

### 확정
- **P2-C(시간의존 캐시+graph pinning) 를 "구현"이 아니라 "제거"로 종결.** 근거: 캐시의 유일 소비자 = 재탐색(RemainingRouteSearchService)인데, 재탐색은 계약상 실시간(feedback-server-static-search-front-realtime: "실시간 판정은 주행 재탐색에서만"). 구조를 TTL 10분 공유하면 이미 떠난 편·바뀐 상황을 굳은 값으로 돌려줘 재탐색 목적과 충돌. P2-C의 ②envelope(떠난편 거르기)는 그 충돌 땜빵이었고, 계약과 안 맞는 캐시는 땜빵보다 제거가 맞다(사용자 결정).
- **SingleFlight 도 재탐색에서 제거**(클래스는 bus/subway/검색이 써서 존치). 캐시 없으니 stampede 억제 대상도 사라지고, 재탐색 키는 거의 안 겹쳐 사실상 죽은코드. OTP 과부하 backpressure = 캐시/SingleFlight 아니라 OtpConcurrencyGate(permit N).
- **RoutingCacheContext 삭제**: 캐시 전용 래퍼였음. provider 선택(OTP/ODSAY 분기)만 남겨 RemainingRouteSearchService.search() 안에 인라인(providerSelector.select(false) 1회).
- **동작 변경 0 (dormant)**: reroute enabled=false(기본) + OTP dormant. 캐시는 원래 죽은코드였음 → 프로덕션 회귀 없음.
- metrics 계약 유지: 성공="called", 빈답/실패="failed", "otp-saturated"/"otp-failed-*" 그대로. 제거된 것=캐시 전용 "cache-hit"/"single-flight-join".

### 함정
- yaml `journey.reroute.remaining-path.cache-ttl: PT10M` 은 field 삭제해도 @ConfigurationProperties 가 unknown 무시라 부팅은 안 깨지지만 dead config → 같이 제거. validator 의 cache-ttl 양수검사도 제거(안 지우면 getter 없어 컴파일 깨짐).
- RemainingRouteSearchService 생성자 시그니처 변경(cache, OtpRoutingProperties 2개 param 제거) → 테스트 3곳(Test/OtpTest/IT) 전부 생성자·MockBean 수정 필요. otpRoutingProperties 는 캐시 graphVersion 용도뿐이라 같이 제거됨.
- IT unresolvedStop 테스트: "미해석 정류장 skip" 은 캐시키 섞임이 아니라 상위(candidate provider) 가드라 캐시 제거 후에도 유효. verify(cache,never) 줄만 제거.

### 좌표
- 삭제: application/journey/port/out/RemainingRouteCachePort.java, infrastructure/adapter/out/cache/journey/RedisRemainingRouteCacheAdapter.java, application/route/routing/RoutingCacheContext.java (+ 테스트 RoutingCacheContextTest, RedisRemainingRouteCacheAdapterTest)
- 수정: application/journey/service/RemainingRouteSearchService.java (캐시·SingleFlight·cacheContext 제거), application/journey/config/JourneyRerouteProperties.java (cacheTtl field+validation 제거), resources/application.yaml:504 (cache-ttl 제거), 테스트 RemainingRouteSearchServiceTest/OtpTest, RerouteRemainingPathIT

### 미결
- P2-C 원문의 "graph 인스턴스 pinning + 응답버전 검증"(#5)은 캐시와 함께 소멸했지만, 별개 리스크로 남음: RoutingResult.graphVersion = config 하드코딩(OtpRoutingProperties), 라이브 OTP graph 검증 0. 캐시 없으니 "오염" 리스크는 사라졌으나, 응답 메타(graphVersion)가 거짓일 여지는 여전 → 전환 전 별건 판단.
- P2 남은 갭: D(ID매핑 #181 열림·보류), F(route-option #193 열림), H 예산(#198 열림). C 는 이 커밋으로 "제거 결론" 종결.

### 검증
- `./gradlew compileJava compileTestJava` 통과(EXIT 0, 경고=기존 MockBean deprecation만).
- 단위: RemainingRouteSearchServiceTest(5), RemainingRouteSearchServiceOtpTest(2), JourneyRerouteProperties* green.
- IT: RerouteRemainingPathIT green(풀 Spring context 부팅 성공 = 빈 배선 정상, RemainingRouteCachePort @Component 삭제 후에도 컨텍스트 OK).
- 잔존참조 grep: RemainingRouteCachePort/RoutingCacheContext/RedisRemainingRouteCacheAdapter 0(다른 cache-ttl-seconds 는 ML/bus/subway 무관).

## 2026-09-16 national-otp P2-D → #181 close (과확장 폐기, resolver 로 완료)

### 확정
- **P2-D = 방법B resolver(OtpSeoulIdentityResolver, main 라이브, #182 머지)로 완료 처리. #181(versioned 매핑 표) close.**
- #181 = 필요 이상 확장 사례: 실제 필요 = "OTP id→서울 id" 결정적 strip(`BS_TAGO_SEB<9자리>`→stop_id, `BR_TAGO_SEB<9자리>`→route_id) 하나인데, 이를 버전표+VERIFIED/REVIEW 상태기계+JPA영속화+V49 마이그+스키마IT 로 부풀림.
- **폐기 근거**: ① TransitIdentityMappingPort 소비자 0(배선·데이터 없음, grep 빈결과) ② 규칙이 결정적이라 모호매핑 중재(VERIFIED/REVIEW)·버전표·영속화 전부 미사용 ③ 실 id 해석은 이미 resolver 가 4곳(LegacyRouteResponseMapper 검색id채움/OtpLegCoverageResolver/OtpBusRealtimeTimingLookup/self)에서 라이브 ④ 머지 시 죽은코드+V49 VPS 수동배치 리스크만.
- P2-C 캐시 접기와 동일 패턴(과설계 fold). reopen 가능하게 close(삭제 아님).

### 미결
- P2-D 잔여 리스크(표와 무관, 별개): RoutingResult.graphVersion=config 하드코딩, 라이브 OTP graph 검증 0. 전환 전 판단.
- resolver 스코프 하드제약 = 서울 버스+지하철1~9. 경기(GGB)/인천(ICB)/기타노선=empty(STATIC). 수도권 확장 시 재실측 필요(표가 아니라 resolver 규칙 확장으로).
- P2 남은 = F(#193 열림), H예산(#198 머지됨). C·D 종결.

### 검증
- 코드변경 0(PR close 만). main resolver 는 기존 테스트가 커버(#182 7 계약테스트).

## 2026-09-16 national-otp P2-F PR-4 (#193) 머지 — 드리프트 검증 후

### 확정
- **#193(OtpPatternRouteOptionSource + UnionRouteOptionSource) main 머지(7baebc9).** 2026-09-10 생성 후 main 8커밋 전진(#195~199) → 드리프트 검증하고 머지.
- merge-tree = CONFLICT 0(JourneyRerouteProperties 는 otpPatternEnabled 를 RouteOption 에 추가 = 내 P2-C cacheTtl 제거(RemainingPath)와 다른 위치라 auto-merge). #193 은 캐시 파일 무관 → PR #199(P2-C 제거)와 독립, 순서제약 없음.
- 게이트 `journey.reroute.route-option.otp-pattern-enabled` 기본 false → 머지해도 동작변경 0(dormant). 실제 제안 ON 은 PR4c(노선별 실주행 ETA) 후.

### 함정
- 광역 IT 슬라이스(`*Reroute* *RouteOption*`) 28 실패 → **전부 Docker 데몬 off**(testcontainers Postgres 못 뜸, `localhost:5432 refused`, Flyway 단계서 컨텍스트 로드 실패=앱 빈 생성 전). #193 무관(마이그레이션·DB변경 0). Docker 켜고 재실행 → BUILD SUCCESSFUL. **IT 대량 실패 시 `docker ps` 부터 확인**(재조사 방지).

### 검증
- merged(main+#193) `compileJava compileTestJava` clean.
- 유닛 green: OtpPatternRouteOptionSourceTest 9 + UnionRouteOptionSourceTest 4 + RouteOptionCandidateProviderTest 21 + JourneyRerouteProperties* + OtpStopPatternMapper.
- Docker 재가동 후 `*Reroute* *RouteOption*` IT 슬라이스 **BUILD SUCCESSFUL**(RerouteAcceptIT/RerouteRouteOptionIT/RerouteRemainingPathIT 등 = 드리프트 회귀 0).
- 경계 리뷰: 게이트 off=저장값(PR-2 무변경), OTP실패=저장 폴백, dedup=(routeId,boardingSeq) baseline 제외, 방향=정차순서 count==1, 매핑/순번≠1 제외, DYNAMIC transient. codex B3/B4/B5/B6/B8/B10 부합.

### 미결 (P2-F 남음)
- **PR4c**(노선별 실주행 ETA, RouteRideDurationPort) = 설계확정(위 2026-09-10 블록), 구현대기. 실제 제안 ON 은 이거 후.
- P2 전체: A/B/C(제거)/D(#181 close)/E/F(#193) 종결. 남은=PR4c + H(전환 재토글, #198 머지됨).

## 2026-09-16 national-otp P2-F PR4c (#200) 머지 — P2 코드 완결

### 확정
- **PR4c(RouteRideDurationPort + 노선별 실주행 ETA + 공정성 게이트) main 머지(#200, c9dbc6e).** 사전빌드 브랜치 feat/otp-p2f-route-ride-duration(3커밋, 2026-09-10) 를 현 main 에 통합.
- **이로써 national-otp P2 코드 완결**: A/B/E(기존) + C(제거 #199) + D(#181 close, resolver) + F(#193 + PR4c). G/H = 증분 스트림이 커버(별도 코드 없음). 남은 것 = 배포(전환 재토글, #198 머지됨) + P3~P8(지도/모바일/배포, 미착수·나중).

### 함정 (드리프트)
- PR4c 브랜치는 #193 머지 전 빌드 → main 12커밋 전진(#193·#195~199) 후 병합 시 **코드 auto-merge clean, 유일 드리프트 = 테스트 생성자**. #193 이 추가한 RouteOptionCandidateProviderTest.dynamicCandidateCarriesSnapshotApply 의 `new RouteOptionCandidateProvider(...)` 호출이 PR4c 신규 인자 rideDurationPort 누락(git 텍스트충돌로 못 잡음, 컴파일 에러로만 드러남). 별도 커밋(#200 의 10ed6fc)으로 rideDurationPort mock 주입. **교훈: 두 브랜치가 같은 생성자를 늘리면 auto-merge 후 반드시 compile 검증**(merge-tree clean ≠ compile clean).
- 병합 검증 = verify 브랜치(main+PR4c+픽스)에서 compile+유닛+IT green 확인 후 그 브랜치로 PR #200.

### 검증
- merged compile clean. 유닛: OtpRouteRideDuration Mapper/AdapterHttp, RouteOptionEtaCalculator(override/하위호환), RouteOptionCandidateProvider(공정성/승격/shadow/RIDE_BUS 폐기) green.
- IT `*Reroute* *RouteOption*` BUILD SUCCESSFUL(Docker up).

### 미결
- 실제 제안 ON(shadow OFF) = 배포 결정(otp-pattern-enabled + enabled + comparable 게이트, 현 dormant).
- baseline OTP 되찾기 커버리지·rideSec 캐시 = OTP on 후 실측(프로덕션 0 지금).
- 전환 재토글(#198) + P3(지도 형상)가 다음 큰 축.

## 2026-09-16 national-otp P3 착수 — OSM 형상 방향 확정(pfaedle) + 스파이크

### 확정 (설계 결정, 사용자 승인)
- **P3 형상 주경로 = pfaedle**(안3), NOT OSM route relation(안1, 죽음). 근거는 스파이크 2건:
  - **안1(OSM route relation) 스파이크 = 실패**: 서울 버스 13노선 표본 중 11개는 OSM에 route_master 자체가 없음(`candidates=[]`), 있는 502·152도 platform 매칭 33~59%·gap 수km. 한국 버스노선 OSM relation 매핑이 성김. 알고리즘 개선으로 못 고침(데이터 부재).
  - **안3(pfaedle) 스파이크 = 성공**: pfaedle(OSM 도로망 map-matching)로 5노선 shape 생성 → VPS 기존 line(bus_route_segment_polyline)과 **평균 4~6m 일치**(p90 ~10m). 커버리지 100%.
- **조사 근거**: 시중 앱 = ①메이저(네이버/카카오/티맵)=자체 실측 노선경로 ②중소=ODsay loadLane(실측) ③OSS=OSM도로+OSRM/Dijkstra map-matching. pfaedle = ③의 GTFS 특화 표준(ad-freiburg, 2018 SIGSPATIAL). KTDB GTFS엔 shapes.txt 없음→OTP가 정류장 직선 그림(intent 금지)→pfaedle이 shapes.txt 생성→OTP native 소비.
- **하이브리드 curation**: pfaedle 전노선 base + VPS 기존 line 교차검증. 일치(~5m)=고신뢰 / VPS REVIEW·깨짐=pfaedle 채택(273 사례: VPS 111구간중 107 REVIEW=96% 깨짐, pfaedle이 full 노선 메움) / 국소 Hausdorff 스파이크(143=198m·152=117m·502=369m)=플래그→degenerate 버리기 or REVIEW. **불일치 자동 "정답판정"은 불가**(oracle 없음)—명백히 깨진 쪽만 자동, 애매하면 REVIEW/degraded(가짜 형상 금지, intent 준수).

### 함정 (재현 도구)
- **pfaedle Docker ENTRYPOINT=`pfaedle`**: `docker run img pfaedle -x ...` 처럼 `pfaedle` 단어 또 넣으면 그게 feed명으로 잡혀 "Multiple feeds only allowed in filter mode" 에러. → `docker run ghcr.io/ad-freiburg/pfaedle:latest -D -x sk.osm.pbf gtfs-sub`(명령어 없이 인자만).
- 이미지 amd64(arm64 에뮬), OSM 273M 파싱 ~47s, 804 trip 매칭 OK. `-m bus`로 MOT 한정 가능(tram/coach 0매칭 로그는 무해).
- VPS DB: user=myuser db=mydatabase(postgres 롤 아님). 폴리라인 테이블=bus_route_segment_polyline(route_id+from/to_seq+geom LineString4326+polyline jsonb+quality_status OK/REVIEW). 서울 route_id=SEB strip 9자리(100100022=143). 지하철=odsay_route_polyline, subway_segment.
- **기존 VPS line도 26% REVIEW**(577구간중 150). 사용자 지적("ODsay도 깨진 게 많다") 실측 확인 — 그래서 pfaedle base가 더 나음.

### 미결 (본구현 스코프에서 확정)
- 표본=서울 간선 5개만. 지선·지하철(rail MOT)·경기 경계 미측 → 파이프 구축 중 전량 실행으로 확인.
- 방향/variant: VPS line ↔ pfaedle shape 방향 정합(현 스파이크는 최근접 1개 비교).
- OTP legGeometry 소비 배선: #188이 OTP 검색 geometry 제거(applyCoverage) — pfaedle shape가 graph에 들어가도 앱까지 어떻게 전달할지(OTP native vs 별도 폴리라인 API) P3-B에서 결정.
- graph 재빌드=P1 파이프(prepare_gtfs→**pfaedle 스텝 삽입**→zip→build)로 새 graphVersion. VPS 배포.

### 도구 좌표 (스크래치패드, 재현용)
- venv: osmvenv(osmium 4.3.1, shapely 2.1.2). pfaedle: ghcr.io/ad-freiburg/pfaedle:latest.
- GTFS subset 스크립트=gtfs_subset.py(route_id set→참조폐쇄). 비교기=compare.py(shapes.txt vs VPS geojson, 미터투영 point-to-line 거리+Hausdorff).

## 2026-09-17 national-otp P3 PR-A1 — 형상 파이프 + 게이트 (전량 실행)

### 확정 (실측 결정)
- **pfaedle 전량 실행 성공**: seoul-bbox-202503 정규화피드(146670 버스trip) → `-m bus -x south-korea-260903.osm.pbf` → 146670 trip 전부 shape 매칭(0 미shape). shape 3536개(패턴 dedup). 소요 ~2분(arm64 에뮬), 출력 gtfs-out(shapes.txt 81M, stop_times 840M).
- **pfaedle 이미지 digest 고정**: `ghcr.io/ad-freiburg/pfaedle@sha256:af4fdc647699ea1ffe5150fd1f9d264c465c2876710ea749e8cb284f13abd20d`(2026-09-17 pull). build_seoul_graph.sh 에 하드핀.
- **품질 게이트 지표 4축(전량 분포)**: residual_p90(p50=19.6 p99=49.2 max=126.2) / residual_max(p50=41.9 p99=161.8 max=196.7) / anchor_err(p50=22.6 p99=137 max=193.8) / detour_ratio(p50=1.1 p99=1.4 max=3.4). **핵심: 파국적 broken 형상 없음**(worst p90 126m). VPS line(96% REVIEW)과 정반대 — pfaedle base 균질하게 양호. 게이트 = thin tail 만 fallback.
- **지표 독립적**: worst-residual/worst-anchor/worst-detour trip 전부 다름. anchor>100(4483) 중 residual>50 은 94개뿐 → anchor 이상치 = 종점 setback(회차지/차고지, 정류장이 도로에서 194m 뒤)로 대체로 benign. detour<1.0 = 0건(불가능 형상 없음).
- **임계 tradeoff(전량 flag count)**: loose{p90>70,max>190,anchor>170,detour>3.0}=1.01% degraded / moderate{50,170,130,2.0}=3.04% / strict{40,140,100,1.6}=11.45%. 미shape 0이라 degradedTripIds = DEGRADED 만.

### 함정 (지표 설계)
- **monotonicity(전방 단조) 게이트는 폐기**. ①nearest-point along 은 out-and-back/루프(한국버스 대다수 기점→회차→기점)에서 복귀leg 정류장이 병행 outbound 세그먼트에 snap → 가짜 backtrack 수십km(초안 backtrack_max p50=23km, max=161km 전부 거짓). ②greedy 전방제약 snap 은 초반 1개 오snap 이 이후 전부 오염(전방제약판 residual p50 4.8km로 폭발, 90% 거짓 degraded). → **residual(무제약 nearest)=참 적합도**, 역주행/오종점은 anchor_err 가, degenerate 는 detour 가 잡음. 자기근접 형상의 낮은 residual 은 진짜 정상. compute_shape_quality.py distance() 주석에 근거.
- 게이트 = **stdlib 전용**(numpy/shapely 미사용, 미터 등거투영 LAT0=37.55 단일). venv 의존 0 → 릴리즈 파이프 재현 pin 불필요. compare_pfaedle_vps.py(telemetry, oracle 아님)만 shapely+numpy 필요.

### 좌표
- 신규: runner/build_seoul_graph.sh(오케스트레이터, --report-only 로 게이트까지만) / runner/compute_shape_quality.py(게이트, stdlib) / runner/compare_pfaedle_vps.py(VPS 대조 telemetry).
- 산출: data/otp-seoul/shape-build/gtfs-out(shaped feed) / .../coverage-metrics.csv(trip별). coverage-index.json 은 임계 확정 후 생성(--thresholds --graph-version).

### 미결 (사용자 결정 대기)
- **게이트 임계값 = 사용자 선택**(loose 추천: 1% degraded, 99% SHAPE_OK, 안전측 fallback=현행 직선). 확정 후 coverage-index.json 생성 → PR-B1(앱 마킹).
- 지하철/철도(Stage2)=STREET_FALLBACK 유지. coveredModes=["bus"].
- coverage-index trip_id = raw GTFS trip_id(BR_TAGO_..._Ord001). 앱 leg.trip.gtfsId 는 feedId prefix 붙음("feed:trip") → PR-B1 에서 strip 필요(확인).

### 검증
- pfaedle exit0, 146670/146670 매칭. `python3 -m py_compile` 3스크립트 OK, `bash -n build_seoul_graph.sh` OK. 게이트 전량 실행 46s(무제약)/재실행 확인.

## 2026-09-17 national-otp P3 PR-B1 — 앱 형상 마킹 (src/main)

### 확정 (계약)
- **SHAPE_OK 판정은 오직 coverage-index 로만**. OtpPlanConnectionMapper.toGeometry: `transit && shapesEnabled && ShapeCoverageIndex.isShapeOk(activeGraphVersion, modeToken, tripId)` → `GeometrySource.GTFS_SHAPE` + `GeometryQuality.SHAPE_OK` + points(version=graphVersion). 아니면 STREET_FALLBACK. OTP 가 shape 없어도 직선 points 주므로 points 존재로 판단 금지(계약).
- **ShapeCoverageIndex = degraded 만 담음**(게이트 미통과 ∪ 미shape). 통과 trip 은 목록에 없음 → graphVersion 일치 + mode 커버 + trip 미degraded 면 기본 SHAPE_OK. 낡거나 어긋난 인덱스 = isShapeOk 항상 false = **under-claim(전량 fallback), 오마킹 0**.
- **graphVersion 게이트**: index.graphVersion == 설정 graphVersion(OtpVersions 로 흘러온 값) 정확일치. 불일치=전량 fallback. 현재 앱 기본 graphVersion=`...-otp276-g4e098383`(배포된 shadow) ≠ 형상 그래프 `...-shaped-gad62d423c307` → 형상 그래프 배포 전엔 자동 fallback.
- **shapesEnabled 기본 false**(OtpRoutingProperties). off 면 인덱스 무관 STREET_FALLBACK = 현행 프로덕션 동작. dormant 회귀 0.
- **modeToken**: RoutingMode BUS→"bus"/SUBWAY→"subway"/RAIL→"rail"/else null. coveredModes=["bus"] 라 지하철/철도 자동 fallback(Stage1).
- **tripId feed prefix strip**: OTP leg.trip.gtfsId="1:BR_TAGO_..._Ord001", coverage-index=raw "BR_TAGO_..._Ord001". ShapeCoverageIndex.stripFeed 가 ':' 앞 제거.
- **네비 차단 로직**: anyTransitFallback = 대중교통 leg 중 quality 가 OSM_RELATION_OK/SHAPE_OK 아닌 것 존재 → "GEOMETRY_STREET_FALLBACK". SHAPE_OK 도 정상으로 인정(isAcceptableGeometry).
- **legacy 무변경**: LegacyRouteResponseMapper 손 안 댐(polyline=null 유지). 형상은 v2 경로만.

### 함정
- **3-생성자 @Autowired**: OtpPlanConnectionMapper 에 (ShapeCoverageIndex,OtpRoutingProperties)@Autowired + (ShapeCoverageIndex,boolean) + no-arg. Spring 은 @Autowired 것만 씀. no-arg=기존 5개 테스트(shapes off 기본) 무변경 보존용. [[project-fcm-live-activity-rollout]] 2생성자 함정 회피(정확히 1개만 @Autowired).
- **ShapeCoverageIndexConfig 부재 폴백**: coverage-index.json 없으면(기본 classpath:otp/coverage-index.json 미배치) disabled() → 부팅 안 깨짐. VPS 는 그래프와 함께 파일 배치 + coverageIndexPath=file:... 설정.

### 좌표
- 신규: application/route/routing/ShapeCoverageIndex.java(+isShapeOk/stripFeed), application/route/config/ShapeCoverageIndexConfig.java(@Bean 로더). enum: GeometrySource.GTFS_SHAPE, GeometryQuality.SHAPE_OK. OtpRoutingProperties.shapesEnabled/coverageIndexPath.
- OtpPlanConnectionMapper: 생성자 3개 + toGeometry(+mode,tripId,graphVersion) + toItinerary/toLeg 에 graphVersion 스레드 + isAcceptableGeometry/modeToken.

### 검증
- `./gradlew compileJava compileTestJava` OK. 계약테스트 OtpPlanConnectionMapperShapeTest 6그린(①covered=SHAPE_OK ②degraded=fallback+네비차단 ②b 전부SHAPE_OK=미차단 ③graphVersion mismatch=전량fallback ④지하철=fallback ⑤flag off=fallback). OtpShapeWiringTest 1(DB없이 빈 배선+부재폴백). otp 패키지 전량 무회귀(Error3/기존Mapper2/RideDuration/StopPattern/Adapter). RouteResponseMapperTest 5.
- **기존 무관**: NextrouteApplicationTests(@SpringBootTest) = localhost:5432 refused(Flyway, 로컬 DB 없음). 내 변경 전부터 그럼. 빈 배선은 OtpShapeWiringTest 로 DB없이 증명.

## 2026-09-17 national-otp P3 PR-B2 — 배포 원자성

### 확정 (계약)
- **ShapeMarkingStatus 로 "조용한 fallback" 을 명시화**: 기동 시 ShapeCoverageIndex.markingStatus(shapesEnabled, configGraphVersion) → DISABLED/NO_INDEX/GRAPH_VERSION_MISMATCH/ACTIVE. ACTIVE 만 SHAPE_OK 발행 가능. isShapeOk 의 graphVersion·활성 규칙을 배포 관점으로 요약(중복 아님, 로그/검증 전용).
- **ShapeCoverageIndexConfig 기동 로그**: ACTIVE=INFO(gv+modes+degraded), DISABLED=INFO, NO_INDEX/GRAPH_VERSION_MISMATCH=**WARN**(잘못된 배포 조합 즉시 감지). 런타임 fallback 은 B1 이 이미 함 — B2 는 그걸 시끄럽게.
- **releaseBundle bundleHash**(release-manifest.json): identity 5종 = graphVersion + otp.imageDigest + gtfsShapedSha256 + coverageIndexSha256 + graph.sha256 → sha256. 부분 스왑(그래프만 바꾸고 인덱스 안 바꿈) 차단.
- **verify_release_bundle.py**(stdlib): 실제 파일(graph/shaped-gtfs/coverage-index) 재해시 vs manifest + bundleHash 재계산 대조. 불일치=exit1. `--write`=빌드직후 bundleHash 기록. 파일 sha=실측, 이미지digest·graphVersion=manifest 문자열 pin.
- **스코프 밖(PLAN 명시)**: 라이브 graph 실검증(앱↔OTP 실제 그래프 질의)=P2-C 미결 별건. B2 는 manifest/config graphVersion 매칭까지만.

### 좌표
- 신규: application/route/routing/ShapeMarkingStatus.java(+isActive), ShapeCoverageIndex.markingStatus(). config/ShapeCoverageIndexConfig 리팩터(load 분리 + logMarkingStatus). runner/verify_release_bundle.py. release-manifest.json releaseBundle + otp.imageDigest. build_seoul_graph.sh step5 안내.

### 배포 (shadow, dormant 유지)
- VPS shadow swap 순서: ①번들 5개(graph.obj + coverage-index.json + shaped-gtfs + OTP 이미지 digest + app graphVersion 설정) **원자 교체** ②`verify_release_bundle.py` PASS 확인 ③app 재기동 — **shapesEnabled=false 유지**(형상 노출 0), 기동 로그 "형상 마킹 OFF" 확인 ④나중 활성화 시 shapesEnabled=true + graphVersion 을 shaped-gad62d423c307 로 갱신 → 로그 "형상 마킹 ACTIVE" 확인. 불일치면 WARN + 전량 fallback(안전).
- coverage-index.json 은 그래프와 같은 위치 배포 + `routing.otp.coverage-index-path=file:...` 설정. 기본 classpath 는 앱 jar 에 없어 NO_INDEX.

### 검증
- `compileJava compileTestJava` OK. ShapeMarkingStatusTest 4그린(DISABLED/NO_INDEX/MISMATCH/ACTIVE + isActive). OtpShapeWiringTest 1, OtpPlanConnectionMapper*Test 무회귀. verify_release_bundle: 정상 PASS(bundleHash=15957c81), 변조(graph sha 조작) → exit1 로 file sha + bundleHash 둘 다 불일치 감지 확인. `bash -n build_seoul_graph.sh` OK.

## 2026-09-17 national-otp 전환 재시도(#198 반영 후) → 재롤백. 블로커=otp-ms 3500 도 부족

### 확정
- **①재배포(dormant) 성공**: main f473beb(P2 완결+#198예산+P3 A1/B1/B2 전부 포함) → 로컬 bootJar → scp → VPS `DEPLOY_REVISION=f473beb ./deploy.sh all`. api+worker healthy. 기동로그 "형상 마킹 OFF"+"gate 설정 검증 통과 permits=4 leaseMs=8000" 확인. 토글 여전히 off라 이 단계는 회귀 0.
- **②토글(OTP_ENABLED=true+DEFAULT_PROVIDER=OTP) → 즉시 재롤백**. compose.yaml 외과 삽입(diff 2줄만) + api/worker 재생성 → 기동 정상. 그러나 **실검색 전부 502, 시청→강남(~10km) 3회 반복 전부 t=3.516~3.519s 로 완전히 균일**(otpMs=3500 예산 벽에 정확히 부딪힘 → "Request cancelled" 그대로 재현). #198 은 예산을 2000→3500 으로 올렸을 뿐, **이 노선 자체가 3.5s 도 넘긴다** — 예산을 올려도 못 따라가는 케이스가 있다는 뜻.
- **OTP 엔진 직접 호출(18080, planConnection 최소필드 start/end만) 동일좌표 = 2.62s(HTTP 200)**. 앱이 쓰는 실제 쿼리(전체 itinerary/legs/fare/geometry)는 이보다 더 무거울 수밖에 없어 3.5s 초과가 이상하지 않음. **9/16 벤치마크(p99=1.91/max=2.04s, otp:18080 직접, 경로5종×12)가 실제 프로덕션 쿼리 무게·이 노선 거리대를 대표 못 함** — 벤치마크 쿼리와 앱 실쿼리(필드수·응답크기) 간극이 근본 원인 후보.
- **즉시 롤백 완료**: compose.yaml.bak-20260917-otptoggle(dormant, 토글 시도 전) 로 복원 + api/worker 재생성. ODSAY 200 확인(3.33s, 정상). 토글 시도 상태는 compose.yaml.bak-20260917-otptoggle-attempted 로 별도 보존.

### 함정
- **예산을 올리는 접근 자체가 근본 해법이 아닐 수 있음**: 이번처럼 딱 예산치 부근에서 균일하게 잘리는 패턴(3.516~3.519s, 편차 3ms 이내)은 "가끔 느림"이 아니라 "이 쿼리는 구조적으로 이 정도 걸린다"는 신호. 무작정 otpMs 를 더 올리면(예: 5000) 이 노선은 통과하겠지만 사용자 체감 지연·타 노선 동시성(gate permit 점유시간) 이 같이 늘어남 — 트레이드오프 재계산 필요.
- **벤치마크 쿼리 ≠ 앱 실쿼리**: 9/16 실측이 어떤 GraphQL 필드셋으로 쟀는지 재검증 필요. 앱 쿼리(`OtpRoutingAdapter` 가 로드하는 .graphql 파일, `first=5`) 기준으로 노선거리별(단거리/중거리/장거리) 재벤치마크 없이 예산만 올린 게 이번 재현 실패의 직접 원인.

### 좌표
- 재현 요청: `curl "http://127.0.0.1:8080/api/route/search?startX=126.9779&startY=37.5665&endX=127.0276&endY=37.4979"` (시청→강남). otp 직접: `POST :18080/otp/routers/default/index/graphql`.
- otpMs 설정: `RouteSearchDeadlineProperties.otpMs`(기본 3500), 앱 쿼리 파일=`OtpRoutingAdapter` loadQuery() 참조 리소스.

### 미결
- **전환 전 재조사 필요**: 앱 실쿼리 필드셋으로 노선거리별(단/중/장거리 각 수개) 재벤치마크 → 실제 p99/max 재산정. 그 다음 otpMs 재조정(또는 쿼리 자체 경량화 — first 축소·불필요 필드 제거) 검토.
- VPS 상태: dormant 로 복귀됨(otp-enabled=false/default=ODSAY), 배포된 이미지는 f473beb(예산fix+P3 전부 포함, 안전하게 유지). 다음 전환 시도는 재배포 불필요 — 재벤치마크+otpMs 조정(코드 or 설정)만 하면 됨.

### 검증
- 롤백 후 실검색 curl 200(3.33s) 확인. api/worker healthy(20260917-162147-f473beb 로 그대로 유지, 이번 롤백은 compose 토글만 되돌림 — 이미지 재배포 아님).

## 2026-09-17 national-otp 전환 진짜 원인 발견+수정: JdkClientHttpRequestFactory POST body 전송 버그 (OTP 무죄)

### 확정 (근본원인 — 격리 재현으로 확정)
- **"otpMs 예산 부족"은 오진이었다. 진짜 원인 = `OtpRoutingAdapter` 가 쓰던 `JdkClientHttpRequestFactory`(JDK HttpClient 기반) 가 POST request body 를 못 보내고 멈추는 버그.** OTP 는 완전히 무죄.
- **격리 3종 테스트로 OTP/게이트/네트워크 전부 결백 증명**(otp:18080 고정 시청→강남 좌표, 앱과 동일 실쿼리 그대로):
  1. VPS host → otp:18080 직접(otp 방금 재생성한 콜드 상태 포함): 0.99~1.48s, 3회 반복 안정.
  2. 임시 컨테이너(`nextroute_default` 네트워크) → `otp:8080` 내부DNS 직접(앱과 완전 동일 경로): 0.99~1.35s.
  3. 필드 ablation(stopCalls/legGeometry/steps/fareProducts 다 제거해도): FULL 1.12s vs BARE(최소필드) 1.20s — 거의 차이 없음. "실쿼리가 무겁다" 가설 기각.
  4. Prometheus `otp_sem_acquire_total{role,result}`: 실패 3회 전부 `result=success`(즉시 획득), worker 동시호출 0건 — 게이트/동시성 무죄.
- **스모킹건 = 토글+캡처 동시진행 프로브**(`/tmp/otp_toggle_probe.sh`, 토글→api/worker 재생성→otp/api 로그+`docker stats` 0.3s 간격 캡처→curl 3회→즉시 롤백, 한 스크립트로 원자실행):
  - otp 컨테이너 로그: 3번의 실패 각각과 정확히 시각이 맞아떨어지는 `EOFException`(OTPExceptionMapper) — 스택트레이스가 `UTF8StreamJsonParser._loadMore`→`InputStreamWrapper.read`→...→`ServerInputBuffer.blockingRead`. **OTP 가 응답을 만들다가 실패한 게 아니라 REQUEST BODY 를 읽다가(blockingRead) 커넥션이 끊겨서 실패**.
  - `docker stats` 캡처: 실패 3건 내내 **otp 컨테이너 CPU = 0.13~2.11%(사실상 유휴)**. OTP 는 그 3.5초 동안 라우팅 계산을 전혀 안 했다 — 그냥 소켓에서 body 를 기다리며 블록되어 있었다.
  - 즉: 클라이언트(api)가 request body 를 다 못 보낸 채 자기 read timeout(otpMs=3500) 에 걸려 커넥션을 끊었고, OTP 는 그 순간 body read 도중 EOF 를 맞았다.
- **JdkClientHttpRequest 바이트코드 확인**(spring-web 6.2.16, javap): body 전송에 `HttpRequest.BodyPublishers.fromPublisher(Flow.Publisher[, long])` 사용 — 단순 buffered send 가 아니라 **Reactive Streams(Flow.Publisher) 기반 비동기 write 경로**. 이 경로에서 write 콜백이 제때 안 일어나면 body 가 소켓에 flush 안 되고 멈출 수 있음(정확한 트리거는 미확정이나, 증상과 정확히 부합).
- **왜 ODSAY 는 오랫동안 멀쩡했나**: `OdSayApiAdapter` 도 같은 `JdkClientHttpRequestFactory` 패턴을 쓰지만 **GET**(`client.get()`, body 없음) — 이 버그의 코드경로(request body 전송)를 아예 안 탄다. `OtpRoutingAdapter` 만 POST+body 라 유일하게 이 hot-path 에서 걸림. appleRestClient/tossRestClient 도 JdkClientHttpRequestFactory+POST 지만 저빈도(로그인/토큰 교환)라 안 걸렸거나 눈에 안 띔 — 재조사 대상 아님(스코프 밖).
- **수정**: `OtpRoutingAdapter` 의 `JdkClientHttpRequestFactory`+공유 `java.net.http.HttpClient` 필드를 제거하고, 다른 모든 어댑터(OdSay 제외 대부분)와 같은 **`SimpleClientHttpRequestFactory`(HttpURLConnection 기반, 동기 blocking)** 로 교체. connectTimeoutMs/budgetMs 그대로 매 호출 새 factory 에 설정(기존 패턴 유지).
- **수정 후 재검증(동일 프로브 스크립트로 토글→3회 호출→즉시롤백)**: **3/3 전부 HTTP 200**, t=1.968s(콜드 첫 호출)/1.339s/1.236s. 이전엔 3/3 502 at ~3.5s 였던 게 완전히 뒤집힘. **otpMs=3500 을 전혀 안 건드리고 해결** — 예산 문제가 아니었다는 최종 증거.

### 함정
- **"예산을 올리면 되겠지" 접근이 근본적으로 잘못된 방향이었다**: 9/15(2000→) #198(→3500) 두 번의 "예산 늘리기" 시도가 전부 이 버그를 못 잡았던 이유 — 애초에 시간이 오래 걸린 게 아니라 **아예 응답을 못 받는 상태**였기 때문. 심볼릭한 실패모드(같은 값 근처에서 균일하게 반복 실패)를 보면 "느려서 예산초과"와 "멈춰서 타임아웃"을 구분해야 한다 — 전자는 반복시 개선/변동 있고, 후자는 완전히 균일하다(3.516/3.517/3.519 — 오차 3ms 이내였던 게 결정적 단서였음).
- **격리 재현(python/curl 직접호출)이 "정상"으로 나온다고 앱 경유도 정상이라 단정하면 안 된다** — 클라이언트 구현체 자체(JDK HttpClient vs 다른 HTTP 클라이언트)가 다르면 완전히 다른 버그를 탈 수 있다. 이번 건 OTP·네트워크·게이트를 다 격리해서 무죄 증명한 뒤에도 실제 원인은 못 찾고, **실패 순간을 otp 서버측 로그+컨테이너 CPU 로 동시에 잡아야만** 드러났다(클라이언트 쪽 에러 메시지 "Request cancelled" 만으로는 절대 못 찾음).
- Micrometer `http_client_requests_seconds_max{client_name="otp",...}` 가 실제 클라이언트측 경과시간(3.437~3.502s)을 정확히 기록하고 있었다 — 이 프로젝트에 이미 있는 관측 스택(observability-prometheus-1, `nextroute_default`+`observability_default` 양쪽 네트워크에 물려있어 임시 컨테이너로 내부 조회 가능)이 이런 진단에 그대로 유용했다.

### 좌표
- 수정 파일(1개, S 티어): `src/main/java/watoo/grd/nextroute/infrastructure/adapter/out/api/otp/OtpRoutingAdapter.java` — import `JdkClientHttpRequestFactory`→`SimpleClientHttpRequestFactory`, 필드 `httpClient` 제거, 생성자에서 HttpClient 빌드 제거, `sendOnce()` 의 factory 생성부만 교체.
- 재현/검증 스크립트(VPS, 임시): `/tmp/otp_toggle_probe.sh`(토글+캡처+테스트+롤백 원자화) — 다음 세션도 재사용 가능. `/tmp/otp_bench.py`(OTP 직접 격리 벤치, 노선거리별+필드ablation), `/tmp/otp_internal_bench.py`(도커내부망 격리 벤치). 로컬 스크래치패드에도 원본 있음.
- Prometheus 조회 패턴: `docker run --rm --network nextroute_default curlimages/curl -s "http://observability-prometheus-1:9090/api/v1/query_range?query=..."` — 호스트에 프로메테우스 포트가 안 열려있어(9090 미노출) 이 방식으로만 조회 가능.

### 미결
- appleRestClient/tossRestClient 도 같은 `JdkClientHttpRequestFactory`+POST 조합이라 이론상 같은 버그에 노출될 수 있음(저빈도라 안 걸렸을 뿐). **이번 스코프에서는 안 건드림** — 재발하면 동일 패턴(SimpleClientHttpRequestFactory 로 교체) 적용.
- `JdkClientHttpRequest` 의 정확히 어떤 조건에서 body publisher flush 가 멈추는지(Flow.Subscriber request() 신호 지연? 스레드풀 고갈?)까지는 안 팠음 — 재현·수정만 확정, Spring/JDK 레벨 근본기전은 불명.
- 수정 후 VPS 는 다시 dormant(otp-enabled=false/default=ODSAY) 로 롤백된 상태. 배포 이미지=nextroute:20260917-170550-simpleclient. **실제 전환(토글 유지)은 아직 안 함** — 사용자 결정 대기.

### 검증
- `compileJava compileTestJava` OK. `./gradlew test --tests "*Otp*"` green(OtpRoutingAdapterHttpTest 3+OtpRoutingAdapterBudgetTest 등, MockWebServer 기반이라 factory 교체와 무관하게 그대로 통과).
- VPS 실측(수정 전 vs 후, 동일 프로브 스크립트·동일 좌표·동일 조건): **수정 전 3/3 502 (t=3.516~3.519s, otp EOFException+CPU 0%) → 수정 후 3/3 200 (t=1.968/1.339/1.236s)**. otpMs=3500 무변경.

## 2026-09-17 P4 Track B PR-1 — 검색 응답 polyline 배선(버스·도보)

### 확정 (계약)
- **polyline 채움 규칙**: 대중교통은 `leg.geometry().quality() == SHAPE_OK` 일 때만, 도보는 `RoutingMode.WALK` 면 quality 무관 항상(OTP 가 OSM 실경로를 street 출처로만 표기하므로 게이트 대상이 아님). 그 외(STREET_FALLBACK/MISSING/REVIEW)는 null. 디코드 결과 2점 미만도 null(선은 2점부터 의미).
- **EncodedPolyline(신규)**: OTP `legGeometry.points`(위도·경도 순 인코딩) → `List<CoordPoint>`(x=lon,y=lat, 기존 ODSAY 계약과 동일 축 순서 유지). fail-closed: try/catch 로 varint 파싱 예외 흡수 + 디코드 후 `|lat|>90 || |lng|>180` 범위 체크로 조용한 오염(garbage 좌표)도 차단 — 둘 다 빈 리스트.
- `SubPathResult` 생성자는 31개 위치 인자 record — polyline 은 12~17번째(trainType/payment/startId/way/wayCode/polyline) 묶음의 **마지막 자리**. distance(3번째) 근처 null 과 헷갈리지 않게 자리를 세어서 확인함(플랜이 미리 경고한 함정).

### 함정
- **B4 측정 하니스 1차 버그**: before/after 를 각각 다른 `OtpPlanConnectionMapper`(shapesEnabled false/true) 로 만들었지만 **같은(수정된) `LegacyRouteResponseMapper` 인스턴스**를 둘 다에 통과시켜서, walk leg polyline(내 변경상 shapesEnabled 무관 항상 채움)이 "before" 쪽에도 섞여 들어가 point당 바이트가 왜곡됨(같은 itinerary인데 case별 B/point 가 3.7~17.9 로 들쭉날쭉). **고침**: after 결과 하나만 실제로 매핑하고, JSON 트리에서 `polyline` 필드만 지워 "before"를 파생 — 그랬더니 B/point 가 25.9~28.0 로 수렴(일관성으로 버그 확인).
- 이 레포는 저트래픽(포트폴리오 프로젝트) — Redis 용량가드 계산 시 이 특성을 반영해야 한다(대량 트래픽 가정하면 과잉설계).

### 좌표
- 신규: `application/route/routing/EncodedPolyline.java`.
- 변경: `application/route/service/LegacyRouteResponseMapper.java` — `toPolyline(RoutingLeg)` 헬퍼 추가 + `toSubPath()` 배선(17번째 인자) + 클래스 javadoc 의 "polyline 항상 null" 문구 갱신(더 이상 사실 아님).
- 테스트(신규): `routing/EncodedPolylineTest.java`(5: 실fixture 디코드+50m내/null·빈문자열/중간절단/범위밖/1점), `service/LegacyRouteResponseMapperTest.java`(5: SHAPE_OK 채움/STREET_FALLBACK null/지하철 null/도보 항상 채움/1점미만 null).
- B4 측정 하니스는 임시 파일(`PolylineSizeScratch.java` + 리포트)로 실행 후 삭제 — 커밋 안 함(계약 테스트 아님, 결과만 이 섹션에 보존).

### 검증
- `./gradlew compileJava compileTestJava` OK.
- `./gradlew test --tests "*Otp*" --tests "*LegacyRouteResponse*"` → **87 tests, 0 failure, 0 error, 0 skipped**.
- 기존 `RouteResponseMapperTest`(5) 무회귀: `bus.polyline()).isNull()`(toLegacy 테스트, shapesEnabled=false 컨텍스트라 SHAPE_OK 자체가 안 뜸) 그대로 통과 — ODSAY/기존 계약 영향 0.
- **B4 응답 바이트 실측**(fixture=otp/planconnection-success.json·stopcall-times.json, shapesEnabled=true+버스전량SHAPE_OK 근사로 "after" 재현, JSON 트리에서 polyline 만 제거해 "before" 파생):
  - 버스단독(WALK,BUS,BUS,WALK/환승1, 84pts) : 6554B → 8788B (**+2234B**)
  - 지하철포함(WALK,BUS,WALK,SUBWAY,WALK/환승1, subway 12pt 는 Stage1 미커버라 제외한 69pts) : 4891B → 6824B (**+1933B**)
  - 버스단독무환승(단일 BUS, 16pts) : 2122B → 2537B (**+415B**)
  - success.json 전체 응답(itinerary 3개 합산) : 17107B → 24218B (**+7111B**, 전부 일관되게 **~26~28B/point** — 플랜이 경고한 "인코딩 문자열 길이로 추정 금지"와 별개로 실측 point-JSON 단가 확보).
- **Redis 용량가드 실측(VPS, 2026-09-17 23시경, 읽기전용 조회)**:
  - `redis-cli INFO memory`: used_memory=9.09MB / maxmemory=128MB(7.1%), `--scan`으로 키 분포 확인 → 전부(3663+58+21) `bus:arrival:*`/`bus:search:pos:*` 실시간 캐시고 **`route:snapshot:*` 키는 현재 0개**(최근 10분 검색 없음, 이 앱 자체가 저트래픽).
  - Prometheus(`observability-prometheus-1:9090`, `http_server_requests_seconds_count{uri="/api/route/search"}`): 48시간 SUCCESS 총합≈84건(~42/day), `max_over_time(rate(...[5m])[48h:5m])` 피크≈0.035 req/s(≈2.1/min).
  - **계산**: TTL 600s 기준 피크 시 동시 상주 스냅샷 수 ≈ 0.035×600 ≈ **21개**. 응답당(first=5 근사) 증가량 ≈ 7111B×(5/3) ≈ **11.6KB**. 예상 추가 상주량 ≈ 21×11.6KB ≈ **0.24MB** — 가드 기준 32MB 의 **0.8%**.
  - **판정: 가드 미충족 → 플랜 §B4 규칙대로 대응(스냅샷 제외/Douglas-Peucker 단순화/TTL 단축) 아무것도 안 함.** 트래픽이 수십 배 이상 커지면 재측정 필요(경고성 기록, 지금 조치 아님).

### 미결
- (플랜 §7 미결 그대로 유지: geometryQuality 노출 여부/네비 API 형상 이원화/degraded 1477건 — 이번 PR 스코프 아님)

### 배포 (2026-09-17 23:22~23:24, VPS 실적용)
- PR #205 머지(main e079237d) → 로컬 `./gradlew bootJar` → `scp build/libs/nextroute-0.0.1-SNAPSHOT.jar vps:/root/apps/nextroute/app.jar`(144,057,888B, 양쪽 사이즈 일치 확인) → `ssh vps 'DEPLOY_REVISION=e079237d ./deploy.sh all'`.
- `deploy.sh all` 이 이미지 `nextroute:20260917-232259-e079237d` 빌드 후 api+worker 둘 다 `--force-recreate` → 둘 다 `healthy`(스크립트 자체 내장 헬스체크, 실패시 자동 이전 이미지 롤백 — 이번엔 불필요).
- 마이그레이션 파일 없음(이번 PR 은 Java 클래스+테스트+문서뿐) → V__ 수동배치 대상 아님.

### 검증 (배포 후 VPS 실측)
- 기동 로그: `형상 마킹 ACTIVE: graphVersion=...shaped-gb75848ddb4ee coveredModes=[bus] degraded=1477` 유지(그래프/커버리지 무변경 확인).
- 실검색(`GET /api/route/search?...시청→강남`, 127.0.0.1:8080) HTTP 200, 1.20s, **paths=5**.
- **폴리라인 non-null 실측**(모든 path 의 모든 leg): trafficType=2(버스) pts=[169,37,66,35,18], trafficType=3(도보) pts=[26,6,26,10,31,10] — **전부 non-null, 정류장 수보다 훨씬 큼**(플랜 §6 완료판정 조건 충족). trafficType=1(지하철) leg 은 이 OD 에 없어 이번 실측엔 미포함(Track A 전까지는 나와도 null 이 맞음).
- Redis: 배포+실검색 전후 `used_memory` 9.09MB→8.85MB(사실상 무변화, bus:arrival TTL 자연변동 수준). `route:snapshot:*` 키 1개 생성 확인(내 테스트 검색 1건, TTL 600s 로 자연만료 예정) — B4 예측과 정합.
- **P4 Track B(PR-1) 완료.** 다음은 Track A(지하철 pfaedle Stage2, PR-2) — A1 임계값은 플랜에 사용자 확인 게이트가 명시돼 있어 별도 착수 필요.

## 2026-09-17 P4 Track A — A0(모드 일반화) + A1(지하철 매칭 품질 측정)

### 확정 (계약)
- **A0 스코프 경계**: `compute_shape_quality.py` 의 로딩/필터링(route_type→mode)과 분포 리포트는 완전히 일반화(`--modes bus,subway,rail` 지원, rail 도 매핑은 넣어둠 — 실제로 쓰는 건 사용자 결정). 반면 `--thresholds`/coverage-index 작성 경로는 **여전히 flat 단일 threshold dict** — mode 별 임계 구조(`{"bus":{...},"subway":{...}}`)는 A2 몫으로 명시적으로 미룸. 그 경계를 코드로 강제: `--thresholds` 와 다중 mode(`len(modes)>1`) 를 같이 주면 `parser.error`(플랜 §A1 "버스 임계 재사용 금지"를 실수로 어길 수 없게).
- **GTFS route_type 매핑 실측 확정**(routes.txt 전수): `3=bus`(2676개 노선), `1=subway`(59개), `2=rail`(2개, memory 의 "rail_2: 2" 와 일치), `4=ferry`(1개, 스코프 밖). `MODE_ROUTE_TYPES={"bus":"3","subway":"1","rail":"2"}`.
- **coverage-index counts 일반화 규칙**: `{mode}Trips` 를 요청된 mode 마다 하나씩(예: modes=["bus"] → `busTrips` 키 그대로, 기존 산출물과 동일). shapeOk/degraded/missing/unjudged 는 여전히 집계 총합(mode 분리는 A2 에서 필요해지면 추가) — 지금 A1 실행은 `--thresholds` 자체를 안 써서 이 경로가 실행되지도 않았음.
- **pfaedle 는 기존 shape 를 안 건드린다(실측 확인)**: `-m subway` 로만 재실행해도 같은 입력 feed 의 버스 shape 결과가 **완전히 동일하게 재현됨**(residual_p90 분포가 이전 실행과 숫자 하나까지 일치) — 즉 mode 별로 여러 번 나눠 돌려도 서로 덮어쓰지 않는다.

### 함정
- **pfaedle 자체 로그의 소요시간이 버그성 오버플로**: "Matched 8186 trips in 836461584.00 ms"(≈9.68일) 이라고 찍히지만 실제로는 로그 타임스탬프 기준 ~1초. pfaedle 내부 타이머 버그로 보임 — 이 숫자로 성능 판단하면 안 됨.
- **anchor_err 가설이 숫자로 확인됨**: 버스 임계(anchor_err≤170)를 지하철에 그대로 쓰면 anchor_err 단독으로 390/8186(4.8%) 이 걸리는데, 임계를 170→200 으로만 풀어도 anchor_err 원인이 0건이 됨(나머지 residual_p90 411건은 그대로) — "지하철역 좌표=역사중심, 실제 선로는 옆을 지나간다"는 플랜의 가설이 실측으로 확인됨(역사중심 vs 승강장 차이는 [[project-subway-station-radius]] 에서도 이미 문제였던 축).

### 좌표
- 변경: `runner/compute_shape_quality.py`(`MODE_ROUTE_TYPES`/`_load_trip_modes`/mode 별 리포트 루프/`--modes` 옵션), `runner/build_seoul_graph.sh`(`--mots`=pfaedle `-m` 그대로 전달, `--modes`=gate 스코프, 둘 다 기본값 `bus` 라 무옵션 재실행은 완전히 예전과 동일).
- 산출물: `docs/plan/otp-p4-polyline-delivery/handoffs/STAGE2-DISTRIBUTION.md`(분포표+임계 재사용 위험 실측+제안 임계값, 최종 확정은 사용자 결정 대기).
- 로컬 스크래치(gitignore 대상, 커밋 안 됨): `data/otp-seoul/shape-build/gtfs-out`(bus+subway shapes 둘 다 포함하게 됨, 154856 trips), `coverage-metrics.csv`(mode 컬럼 추가).

### 검증
- `python3 -m py_compile runner/compute_shape_quality.py` OK, `bash -n runner/build_seoul_graph.sh` OK.
- **A0 회귀-0 실측**: 기존 P3 Stage1 shaped feed(`data/otp-seoul/shape-build/gtfs-out`, 13:19 산출물)에 `--modes bus --thresholds config/otp-seoul/shape-gate-thresholds.json`(기존 그대로) 실행 → 출력 JSON 을 저장된 `coverage-index.json` 과 비교: **파싱 후 구조적으로 완전히 동일**(`a == b` True). 바이트 diff 는 트레일링 개행 1곳뿐(내 변경과 무관 — 이전 graphVersion 수동 편집 때 생긴 기존 흔적, 파일 재작성 전에도 있었음).
- **A1 매칭 실행**: `./runner/build_seoul_graph.sh --report-only --mots subway --modes bus,subway` → 지하철 8,186 trip 전량 매칭(누락 0, unjudged 0). 버스 쪽 숫자는 기존과 완전히 동일하게 재현(교차검증).
- **버스 임계 재사용 위험 정량화**(coverage-metrics.csv 별도 분석): 버스 임계 그대로 → 지하철 degraded 9.13%(747/8186). anchor_err 만 170→200 완화 → 5.02%(411/8186), anchor_err 원인 완전 소멸. 지하철 자체 p99 근처로 맞춘 제안 임계(`residual_p90≤130, anchor_err≤175, detour≤3.5`) → 0.68%(56/8186), 버스의 1.01% 와 비슷한 수준.

### 미결
- rail(2개 노선) 은 이번 A1 스코프에 안 넣음(`--mots subway` 만 실행) — 노선 수가 너무 적어 별도 분포 실측+판단 필요.

## 2026-09-18 P4 Track A2 — 지하철 임계 확정 + 그래프 재빌드 + VPS 배포(형상 ACTIVE, coveredModes=[bus,subway])

### 확정 (계약)
- **지하철 임계값 확정(사용자 승인)**: `residual_p90≤130, residual_max≤175, anchor_err≤175, detour_ratio∈[0,3.5]` — STAGE2-DISTRIBUTION.md 제안값 그대로. `config/otp-seoul/shape-gate-thresholds.json` 을 `{"bus": {...}, "subway": {...}}` mode-keyed 구조로 확장(버스 값은 완전히 보존).
- **compute_shape_quality.py mode-keyed threshold 적용**: `--thresholds` 가 mode 이름을 키로 가진 dict 면 요청한 `--modes` 전부가 자기 키를 가져야 함(하나라도 없으면 즉시 에러 — 다른 mode 임계가 새어들지 않음). 레거시 flat dict 는 단일 mode 에서만 허용(기존 A0 가드 유지, 이제는 "flat dict + 다중 mode" 조합만 막고 "mode-keyed + 다중 mode" 는 정상 허용).
- **coverage-index.json 최종**: `coveredModes=["bus","subway"]`, `counts={busTrips:146670, subwayTrips:8186, shapeOk:153323, degraded:1533, missing:0, unjudged:0}`(1533=1477버스+56지하철, 정확히 일치). `graphVersion` 을 그래프 sha 접두 기반으로 재명명(`...otp276-shaped-g13d196cb4979`).

### 함정
- **compose.seoul-otp.yml 의 `otp-build` 기본 `-Xmx11g` 가 그대로 있어서 재빌드가 GTFS `stop_times.txt` 읽는 도중 조용히 죽었다**(에러 로그 없이 로그만 뚝 끊김 — Bash 타임아웃이 아니라 OOM 킬로 보임). Docker Desktop VM 이 7.75GB 뿐인데 11g 를 요청하니 애초에 못 들어간다. 지난 P3 배포 때는 `docker compose run -e JAVA_TOOL_OPTIONS="-Xmx5g..."` CLI 플래그로 그 자리에서만 우회했을 뿐 파일엔 반영을 안 해서, 스크립트만 보고 재실행하면 똑같이 또 죽는 함정이 남아있었다. **고침**: compose 파일의 커밋된 기본값 자체를 `-Xmx5g` 로 바꿔서 다음부터는 아무 플래그 없이도 안전.
- 증상 재인식 포인트: 실패해도 Java/OTP 쪽 스택트레이스나 "Killed" 문구가 전혀 안 남고 로그가 그냥 특정 줄에서 멈춘다 — "에러 메시지가 없다" 자체가 OOM 킬의 신호일 수 있다(디스크/네트워크 에러라면 보통 예외가 찍힌다).
- pfaedle `-m subway` 를 이미 bus-shaped 인 입력 feed 에 또 돌려도 bus shape 는 그대로 보존된다(A1 에서 이미 확인, A2 전체 빌드에서도 버스 지표가 다시 한 번 완전히 동일하게 재현되어 재확인됨).

### 좌표
- 변경: `config/otp-seoul/shape-gate-thresholds.json`(mode-keyed 재구조화), `runner/compute_shape_quality.py`(mode-keyed threshold 로딩+적용, `--thresholds` 도움말 갱신), `compose.seoul-otp.yml`(`otp-build` Xmx11g→5g + 이유 주석), `data/otp-seoul/{coverage-index.json,release-manifest.json}`(Stage2 값으로 갱신, release-manifest 는 verify_release_bundle.py --write 로 bundleHash 재계산).
- 그래프 산출물(git 미추적, 로컬+VPS 만): `data/otp-seoul/graph.obj`(236,193,367B, sha256=13d196cb...), `data/input/seoul-bbox-202503.gtfs.zip`(bus+subway shape 포함, sha256=db280f9f...).

### 배포 (2026-09-18 00:04~00:06, VPS 실적용)
- 순서: ①로컬에서 배포본 이미지(`nextroute-otp:h-only-20260917`, ser.ver.id 276)로 그래프 재빌드 + 로컬 부팅으로 "Graph loaded" 선확인(P3 와 동일 절차) ②`/srv/nextroute/otp/<newGraphVersion>/` 새 디렉터리에 graph.obj+coverage-index.json scp, 양쪽 sha256 대조 ③`compose.yaml.bak-20260918-p4stage2` 백업 후 4곳(env 1 / coverage-index 마운트 2 / graph.obj 마운트 1) 전부 새 graphVersion 문자열로 외과 패치(`sed` 전역치환, 치환 전 개수=4 로 다른 곳에 안 섞였는지 먼저 확인) ④`docker compose config -q` PASS ⑤`up -d otp` → healthy(다운타임 19초, P3 의 21초와 비슷) ⑥`up -d api worker` → healthy.
- 앱 이미지는 손대지 않음(코드 변경 0, OTP 그래프/설정만 교체).

### 검증
- 로컬: `python3 -m py_compile compute_shape_quality.py` OK. A0 회귀 재확인(bus 만 요청 시 counts/degradedTripIds 불변, mode-keyed 파일로 바꼈어도 동일) + mode-keyed 다중 mode 실행이 정상 동작.
- 로컬 그래프 로드 증명: `nextroute-otp:h-only-20260917` 로 `--load --serve` → "Graph loaded. \|V\|=808,576 \|E\|=2,068,133" 정상(빌드 로그 자체도 ser.ver.id 276 확인) → 컨테이너 정지+삭제로 정리.
- `verify_release_bundle.py`: `--write` 로 bundleHash 기록 후 재검증 `RELEASE BUNDLE OK`.
- **VPS 기동 로그**: api/worker 둘 다 `형상 마킹 ACTIVE: graphVersion=...shaped-g13d196cb4979 coveredModes=[subway, bus] degraded=1533`.
- **실검색 지하철 polyline 실측**(숙대입구→사당4호선, 과거 fixture 와 동일 좌표): **trafficType=1(지하철) polyline_pts=84** — non-null, 정류장 수(6개)보다 훨씬 큼(플랜 §6 완료판정 조건 충족, Stage2 까지 완료). 버스(223/193pts)·도보 leg 도 여전히 정상.
- Redis `used_memory`: 배포 전후 7.72~9.09MB 범위(무의미한 변동, B4 가드와 무관한 수준 유지).
- **P4 Track A(A0+A1+A2) 완료 — 지하철 polyline 실서비스 라이브.** 플랜 §7 잔여 미결(geometryQuality 노출/네비 API 형상 이원화/버스 degraded 1477건/rail 2노선)은 전부 별건.

## 2026-09-18 journey-reroute-nextstop PR-A (OTP 정류장별 모델) — 진행중

### 확정
- **PR-0 는 이미 끝나 있었음**(2026-09-15, 문서+fixture, 코드 0). memory "새 세션 PR-0 대기"는 그 시점 기준 stale — implementation_note 재확인으로 바로잡음. 오늘은 PR-A 착수.
- **"OTP 전환 담당과 조율" 블로커 = 해소**: open PR 목록에 planConnection.graphql/JourneyCompiler 건드리는 것 없음(#59 outbox 만, 무관). `docs/plan/national-otp-map-migration/`(P2-B/P2-G 원본 phase 문서, 2026-09-07 작성)는 이미 실제로는 다른 번호체계(#182~209)로 진행되어 handoffs/PHASE-2.md 자체가 없음 — 그 문서의 "완료 판정"이 아니라 **실제 코드 재확인**(현재도 stopCalls 시각 미쿼리)으로 중복 없음 검증.
- **StopCall GraphQL 스키마 실측 확인**(`tools/transit-routing-benchmark/otp-native/app/resources/org/opentripplanner/apis/gtfs/schema.graphqls`, 이 저장소에 포함된 OTP 2.9.0(포크 베이스) 스키마): PLAN 의 쿼리 문구(`schedule{time{...on ArrivalDepartureTime{arrival departure}}}` + `realTime{arrival{time delay} departure{time delay}}`)가 **스키마와 정확히 일치**. `StopCall{realTime:CallRealTime, schedule:CallSchedule, stopLocation:CallStopLocation!}`, `CallRealTime{arrival/departure: EstimatedTime}`, `EstimatedTime{delay:Duration!, time:OffsetDateTime!}`, `CallSchedule.time: CallScheduledTime`(union `ArrivalDepartureTime|TimeWindow`).
- **StopCall 에는 GTFS stop_sequence 필드가 없다**. `stopPosition`/`stopPositionInPattern` 은 전혀 다른(legacy) `Stoptime` 타입 소속(pattern.stopTimes 계열), `Leg.stopCalls[]` 의 `StopCall` 타입엔 realTime/schedule/stopLocation 3필드뿐. → PLAN "확정 결정"의 식별 튜플 `(trip/pattern, sourceStopSequence, occurrenceIndex)` 중 **sourceStopSequence 는 planConnection 경로로 못 채움**(쿼리 자체가 불가능). `StopOccurrence.sourceStopSequence`/`tripPattern` 필드는 계속 null 유지(기존과 동일, 정직하게 비워둠 — 억지로 딴 값 채우지 않음). 실질 식별자 = leg 의 `trip.gtfsId`(이미 leg 레벨에서 쿼림) + `occurrenceIndex`(콜-로컬, 루프 재방문도 배열 위치라 유일).
- **`Leg.stopCalls[]` 는 board/alight 양끝을 포함한다**(중간정차만이 아님) — 실측 fixture 2건(PR-0 스파이크 + 기존 `planconnection-success.json`, 후자는 테스트 주석상 실제 캡처 응답) 전부 `stopCalls[0]==leg.from`, `stopCalls[last]==leg.to` (gtfsId/좌표/이름 완전 일치). 스키마의 deprecated `intermediatePlaces`/`intermediateStops`("Use leg.stopCalls instead") 주석만 보면 "중간만"처럼 읽히지만, **실측 캡처 데이터가 우선** — 이 배포(포크)에서 stopCalls 는 양끝 포함 전량.

### 함정
- **PR-0 fixture(`planconnection-stopcall-times.json`)의 `realTime.arrival.delay` 값이 틀렸다**: `60`(순수 정수)로 써뒀지만 실제 스키마 `Duration` 스칼라는 `java.time.Duration.parse()` 포맷(ISO-8601, 예 `"PT1M"`/`"PT60S"`) 문자열. `.asInt()` 아니라 `Duration.parse(text).getSeconds()` 로 파싱해야 함. 이 fixture 는 PR-0 산출물이라 지금 고치는 중(PR-A 테스트가 소비하기로 되어 있었으므로).
- **`OtpPlanConnectionMapper.toStops()` 의 `addPlace(from)`/`addPlace(to)` 가 `stopCalls[0]`/`stopCalls[last]` 와 중복**: 기존 코드는 `[addPlace(from), ...stopCalls(전체, from/to 포함)..., addPlace(to)]` 순서로 쌓아서 occurrenceIndex 0 과 1 이 물리적으로 같은 정류장(그리고 끝에서도 같은 일)이 됨. 기존 테스트는 `isNotEmpty()`만 확인해서 안 걸림(주석 `// from + stopCalls + to` 로 의도적 기술한 흔적은 있음). **시각을 addPlace 쪽엔 못 채운다**(from/to place 노드엔 schedule/realTime 없음, leg 레벨 start/end 뿐) → 이대로 두면 `stops().get(0)`(=board) 이 timing null 인 채 남아 board→X 뺄셈이 깨짐. PR-A 에서 고침: stopCalls 가 비지 않으면 addPlace 생략(stopCalls 를 그대로 신뢰), 비어있을 때만(방어적) 기존 addPlace 폴백 유지.

### 좌표
- src/main/java/.../infrastructure/adapter/out/api/otp/OtpPlanConnectionMapper.java:192 toStops, :209 addPlace, :279 instant() 헬퍼(재사용 대상)
- src/main/java/.../application/route/routing/StopOccurrence.java — 7필드, 시각 없음(추가 대상)
- src/test/java/.../OtpPlanConnectionMapperTest.java:58 — 기존 `from + stopCalls + to` 주석(중복 인지 흔적, 이번에 정정)
- src/test/resources/otp/planconnection-success.json — 실캡처 fixture, stopCalls 양끝포함 실측 근거
- tools/transit-routing-benchmark/otp-native/app/resources/org/opentripplanner/apis/gtfs/schema.graphqls:2424(StopCall) :193(ArrivalDepartureTime) :564(EstimatedTime) :91(union CallScheduledTime) — 이 저장소에 포함된 스키마 원본, 쿼리 문구 검증 근거

- **`RoutingLeg.stops()` 자체 javadoc 이 이미 "승·하차 포함"이라 적혀 있었음**(RoutingLeg.java:17) — addPlace 중복은 이 기존 계약과도 어긋나 있었던 것. 이번 수정이 문서화된 의도에 더 맞음.

### 확정 (추가 — 절단 연산 설계)
- **`TruncatedRide`(신규, `application/route/routing/TruncatedRide.java`) 는 `JourneyLegDraft`/`JourneyCompiler` 를 거치지 않는다** — PLAN 원문은 "JourneyCompiler 절단 leg 컴파일"이라 썼지만, 실제로 안 맞는다:
  - `JourneyLegDraft` 에는 geometry/polyline 필드 자체가 없다(startX/Y·endX/Y 양끝 좌표만) → "지도선 슬라이스"를 얹을 자리가 없음.
  - PR-0 함정 기록이 이미 확정: 진행중 RIDE 절단의 실제 메커니즘은 **entity 레벨 `JourneyLeg.copyToRevision` + trim 변형**(PR-4 몫)이지, Draft 를 새로 컴파일하는 게 아니다("copyToRevision 만으로는 틀린다... PR-4 필요 = copyToRevisionTruncated 변형"). Draft 컴파일 경로(`emitTransit`)는 늘 `PENDING` 새 leg 를 만드는데, 절단 RIDE 는 **이미 진행중인 leg 라 PENDING 이 아니고 progress 도 보존해야** 해서 Draft 컴파일 모델 자체가 안 맞는다.
  - 그래서 PR-A 의 "절단 연산"은 **PathResult/JourneyLegDraft 를 전혀 안 거치는 순수 함수**로 뒀다: `TruncatedRide.truncateAt(RoutingLeg, int alightOccurrenceIndex)` → `{boardAt, alightAt, rideDurationSeconds, stops(board..X)}`. PR-4 가 이 결과값을 가지고 `copyToRevisionTruncated` 류 변형에 필요한 값(endStopId/Name→X, plannedDurationSec→rideDurationSeconds, remaining*·legFraction 재계산 입력)을 채운다. **지도선은 `stops()` 좌표 자체**(별도 polyline 타입 안 만듦 — 이미 각 StopOccurrence 가 lon/lat 보유, 중복 방지).
  - X 지정은 **occurrenceIndex 로만**(sourceStopId 단독 금지 — 루프 재방문 모호). leg.stops() 안에 없으면/board 자신이면 `IllegalArgumentException`(호출자가 이미 같은 leg.stops() 에서 뽑은 값을 주는 내부 API 계약 위반이라 방어적 null 대신 즉시 실패).
  - 시각 = `bestDeparture(board)`/`bestArrival(alight)` = 실시간 우선, 없으면 시간표, **둘 다 없으면 0 으로 지어내지 않고 `rideDurationSeconds=null`**(mapper 의 "부재값 안 지어냄" 관례와 통일 — PLAN PR-1 의 "실시간·ML 둘 다 없음 → 후보 제외" 처리가 이 null 을 그대로 신호로 쓸 수 있음).
  - **버스/지하철 모드 제한을 이 함수 안에서 강제하지 않음**("초기 스코프=버스만"은 PLAN 이 호출자/정책 레이어 몫으로 둔 것으로 해석 — 이 함수는 주어진 leg 를 그대로 자를 뿐, 모드 정책은 PR-2/PR-4 후보 선별 단계 책임).

### 좌표 (추가)
- src/main/java/.../application/route/routing/TruncatedRide.java — 신규, board→X 절단 순수 함수
- src/main/java/.../application/journey/dto/JourneyLegDraft.java — geometry 필드 없음 확인(위 확정 근거)
- src/main/java/.../application/journey/service/JourneyCompiler.java:45 compile / :186 emitTransit — 절단 경로가 왜 이걸 안 타는지의 대조군으로 확인만, 변경 없음(기존 검색 컴파일 경로 그대로 보존)
- src/main/java/.../application/route/routing/RoutingLeg.java:17 — stops javadoc "승·하차 포함" 기존 계약 재확인

### 미결
- "버전드 스냅샷 리더(P2-G revision 바인딩)"(PLAN PR-A 3번째 불릿) — journey snapshot 에 아직 아무것도 안 씀(PR-A 는 검색/매퍼/절단연산 레이어까지만) → 지금 만들 대상 없음. PR-C/PR-4 가 실제로 truncated leg 를 revision 에 얹을 때 필요해짐. 캐리포워드.
- `TruncatedRide` 를 실제로 소비하는 코드(PR-C composer, PR-4 copyToRevisionTruncated)는 아직 없음 — 이번 PR 은 기반만, 배선은 후속 PR.
- `StopOccurrence.tripPattern`/`sourceStopSequence` 는 OTP StopCall 스키마 한계로 이 경로에선 영구히 null(위 확정 참고) — 나중에 누가 이 필드 채우려 하면 이 노트부터 볼 것.

### 배포
- **마이그레이션 없음**(DB 스키마 변경 0). GraphQL 쿼리 파일 + Java 코드만 — 평소 앱 재배포(빌드+배치)로 충분, VPS 수동 마이그레이션 절차 불필요.
- 신규 쿼리 필드(`stopCalls.schedule`/`stopCalls.realTime`)는 기존 배포된 VPS OTP 서버(shadow, [[project-otp-shadow-deploy]])의 GTFS GraphQL API 스키마에 이미 존재하는 필드만 사용(schema.graphqls 실측 확인) — OTP 쪽 재배포 불필요, 앱만 새 쿼리를 보내면 됨.

### 검증
- `./gradlew test --tests OtpPlanConnectionMapperTest` GREEN(3/3, mapsSuccess 기존 회귀 없음 + 신규 mapsStopCallTiming RED→GREEN 확인).
- `./gradlew test --tests TruncatedRideTest` GREEN(6/6, RED 먼저 확인: TruncatedRide 클래스 없음 컴파일에러 → 구현 후 통과).
- 관련 패키지 통합 재실행(route.routing/*, route.service.LegacyRouteResponseMapperTest, route.mapping/*, route.timeline/*, RouteSearchServiceOtpWiringTest, RemainingRouteSearchServiceOtpTest, JourneyCompilerTest, JourneyNavigationGeometryServiceTest, odsay/*) 전부 GREEN, 회귀 없음.
- `./gradlew compileJava compileTestJava` 전체 저장소 컴파일 성공(StopOccurrence 생성자 호출부 13곳 — 프로덕션 2곳 갱신, 나머지 11곳은 하위호환 7-arg 생성자로 무변경 컴파일 확인).
- `./gradlew test`(route/journey 패키지 대상 광범위 실행) 시 221개 실패 — **전부 기존 무관**: `ApplicationContext failure threshold exceeded` ← 최초 원인은 `PSQLException: Connection refused`(Flyway/Testcontainers, 이 샌드박스에 Docker/Postgres 없음). 내 변경은 Spring 컨텍스트/DB 전혀 안 건드림(순수 GraphQL 쿼리+record+매퍼+신규 pure 클래스). XML 리포트로 원인 교차검증 완료, 재조사 불필요.

### 확정 (추가 — legacy 경계 유실 처리 범위 결정, PR-A 완료 판정)
- 새 세션에서 PLAN "리뷰가 확정한 사실"(`LegacyRouteResponseMapper:152` 유실 + `RemainingRouteSearchService.loadOtp` 가 즉시 그 lossy 변환을 탐)과 SUMMARY "건드는 곳"(LegacyRouteResponseMapper 명시)을 재확인 — 지난 세션이 이 경계 자체는 안 건드렸음을 확인, 범위 판단 필요했음.
- **결론 = 지금 안 고침, PR-1/PR-C 착수 시점으로 이연**(버전드 스냅샷 리더를 이연한 것과 동일 이유). 실측: `RemainingRouteSearchService.loadOtp`(:120)는 `RoutingResult`를 받아 즉시 `legacyRouteResponseMapper.toLegacy(...).paths()`로 접어 `List<PathResult>`만 반환·나머지(RoutingResult/RoutingLeg/StopOccurrence)는 버림. 이 반환 타입은 현재 ④(`RemainingPathCandidateProvider`)가 그대로 소비 중이라 지금 넓히면 "④ 무회귀" 계약을 먼저 건드리게 됨. 반대로 PR-1(WAIT 체인)·PR-2(origin별 fresh search)가 정류장별 시각을 정확히 어떤 모양으로 필요로 할지 아직 안 정해져 있어, 지금 시그니처를 넓히면 추측 설계가 되어 나중에 다시 고칠 위험이 더 크다. 원재료(StopCall 시각)는 이미 `OtpPlanConnectionMapper`→`RoutingLeg.stops()`까지 닿아있으므로, 경계를 어떻게 넓힐지는 실제 소비자(PR-1/PR-C)가 자기 필요 모양대로 정하는 게 낫다.
- **PR-A 완료 판정**: PLAN 체크리스트 4개 중 graphql 쿼리·mapper 시각채움·절단연산(TruncatedRide) 3개 완료. "legacy 경계+버전드 스냅샷 리더"는 의도적 이연(둘 다 이유 동일=아직 소비자 없음) — PR-1/PR-C 착수 시 이 절과 위 미결절 먼저 볼 것. 남은 산출물은 fresh 브랜치로 분리해 PR 오픈.

### 검증 (추가, 새 세션 재확인)
- `./gradlew compileJava compileTestJava` 재실행 OK(무출력).
- `./gradlew test --tests "*OtpPlanConnectionMapper*" --tests "*TruncatedRide*"` 재실행 GREEN(무출력=성공, `-q`).

## 2026-09-18 journey-reroute-nextstop PR-A 정정 — OTP 는 실시간을 모른다(죽은 필드 제거)

### 확정 (앞 절 정정)
- **위 PR-A 절의 `realTime` 관련 서술 전부 ~~취소~~**: "stopCalls 의 schedule + realTime 을 받아 StopOccurrence 시각을 채운다" 는 **틀렸다**. 배포된 OTP 에는 실시간 피드가 없어서 `realTime` 은 언제나 빈 값이다. 근거(실측):
  - `build-config.json` 의 `transitFeeds` = static GTFS(`seoul-bbox-202503.gtfs.zip`) 하나뿐, GTFS-RT 항목 없음.
  - **`router-config.json` 자체가 저장소·VPS 어디에도 없다** — OTP 에서 실시간 updater 를 다는 파일이 바로 그것이다.
  - VPS `/srv/nextroute/otp/<graphVersion>/` 에는 `graph.obj` + `coverage-index.json` 뿐.
  - 사용자도 "지금 실시간 안 물려있는 걸로 안다" 로 확인.
- **역할 분리 확정**: **OTP = 정적 시간표·경로·구간 소요** / **서버 = 실시간**(버스 도착·위치 캐시 [[project-bus-realtime-cache]], 지하철 도착 API). 둘을 합치는 계산은 서버가 한다. 재탐색은 "그 정류장에 내가 도착할 시각"(서버 실시간)으로 OTP 를 부르는 구조이지, OTP 에게 "언제 도착하냐"를 묻는 구조가 아니다.
- **제거한 것**: 쿼리의 `stopCalls.realTime{...}`(내가 PR-A 에서 추가한 것) + leg 단위 `start/end.estimated{time}`·`realtimeState`(**기존부터 있었으나 어떤 Java 코드도 안 읽고 있었음** — grep 으로 확인, 매퍼는 `start.scheduledTime`/`end.scheduledTime` 만 읽고 Enrichment 는 `staticOnly(STATIC_SCHEDULE)` 하드코딩). `StopOccurrence.realtimeArrival/realtimeDeparture` 필드도 삭제 — 영원히 null 인 칸을 모델에 두면 다음 사람이 "실시간이 있나 보다" 로 읽는다.
- **`TruncatedRide` 의미 변경**: `boardAt`/`alightAt`/`rideDurationSeconds` 는 이제 **시간표 값**이다. 실시간 보정은 부르는 쪽(서버 캐시) 몫. 근거 = 지연은 운행 전체를 미루지 정류장 사이 소요를 바꾸지 않으므로, "구간 소요는 시간표, 기준 시각은 실시간" 분리가 안전하다.
- **원점 후보 규칙 변경(사용자 결정)**: 버스 실시간이 안 잡히는 정류장은 **시간표로 폴백하지 않고 후보에서 제외**한다(PLAN PR-2 해당 줄도 정정). 시간표 기반 제안은 지연 중인 실제 차와 어긋나는데, 사용자는 그 제안을 믿고 내리기 때문.

### 함정
- **fixture 가 실전에 없는 데이터를 만들어 테스트를 초록불로 만들고 있었다**: `planconnection-stopcall-times.json` 에 `realTime` 9건 + `realtimeState:"UPDATED"` + `estimated` 2건이 손으로 지어 넣어져 있었고, `TruncatedRideTest.prefersRealtimeOverScheduled` 가 그 위에서 "실시간 우선" 을 통과시키고 있었다. **피드가 없으니 프로덕션에서 절대 실행될 수 없는 경로**였다. fixture 를 지어낼 때는 "이 값이 실제 배포에서 나올 수 있는 값인가" 를 먼저 확인할 것.
- 스키마에 필드가 존재하는 것과 그 필드에 값이 오는 것은 다르다. PR-A 때 `schema.graphqls` 로 `realTime` 필드 존재를 확인한 것은 맞았지만, **그것은 "파싱된다"는 증거이지 "값이 온다"는 증거가 아니었다**. 외부 시스템 필드를 새로 받을 때는 스키마 확인 + **실제 응답 1건 확인**을 둘 다 해야 한다.

### 좌표
- 변경: `src/main/resources/otp/planConnection.graphql`(realTime·estimated·realtimeState 제거), `application/route/routing/StopOccurrence.java`(realtime 2필드 제거 + 역할분리 javadoc), `application/route/routing/TruncatedRide.java`(시간표 기반으로 명시, bestDeparture/bestArrival 제거), `infrastructure/.../otp/OtpPlanConnectionMapper.java`(realTime 파싱 제거)
- 테스트: `TruncatedRideTest`(realtime 우선 테스트 → 시간표 전용 테스트로 교체), `OtpPlanConnectionMapperTest`(realtime 단언 제거), fixture `planconnection-stopcall-times.json`(realTime/estimated/realtimeState 전부 제거)
- 문서: `docs/plan/journey-reroute-nextstop/PLAN.md`(리뷰 확정사실·PR-A·PR-2 세 곳 정정)

### 검증
- `./gradlew compileJava compileTestJava` OK(에러 0, 경고는 기존 `@MockBean` deprecation).
- `TruncatedRideTest` **6/6**, `OtpPlanConnectionMapperTest` **3/3**, `LegacyRouteResponseMapperTest` **34/34** green.
- **기존 무관 실패 1건 — `RouteResponseMapperTest.subwayNoIdCoordsKept`**: `subway.lanes()` 가 null 이길 기대하는데 `[LaneResult[name=서울4호선, ..., routeDisplayColor=#009BCE]]` 가 온다. **내 변경을 stash 하고 clean HEAD 에서 돌려도 동일하게 1건 실패** — 원인은 PR #210(routeDisplayColor)이 지하철 leg 에 lane 을 만들기 시작한 것이고, 그 PR 이 `*LegacyRouteResponseMapper*`·`*RouteSearchService*` 만 돌려서 이 클래스(`RouteResponseMapperTest`, 이름이 비슷하지만 다른 클래스)를 놓쳤다. **별건 PR 로 고칠 것**(이 PR 에 섞지 않음).

## 2026-09-18 OTP legacy routeDisplayColor — 지하철·서울 버스 고정표

### 확정
- legacy `LaneResult`에 nullable `routeDisplayColor`를 추가했다. OTP `SUBWAY`/`RAIL` leg는 `sourceRouteName`(GTFS `route.shortName`)으로 23개 도시철도 고정표를 조회해 lane 하나에 표시색을 넣는다. 표 밖 노선은 기존처럼 `lanes=null`을 유지한다.
- OTP 서울 버스는 기존 `OtpSeoulIdentityResolver`가 검증한 `busLocalBlID`를 그대로 `BusRouteRepository.findByRouteId`에 넘기고, DB `routeType` 2(마을)·3(간선)·4(지선)·5(순환)·6(광역)을 고정색으로 변환한다. 그 외 유형 및 서울 ID 미해석은 `routeDisplayColor=null`이다.
- ODSAY는 제거 예정이라 색상 해석 대상에서 제외했다. 레코드 생성자 호환을 위해 adapter에는 신규 인자로 `null`만 전달한다.

### 검증
- `./gradlew compileJava compileTestJava` → **BUILD SUCCESSFUL**.
- `./gradlew test --tests '*LegacyRouteResponseMapper*' --tests '*RouteSearchService*'` → **BUILD SUCCESSFUL**.
- `LegacyRouteResponseMapperTest`에서 실제 OTP 형식의 GTFS route/stop ID로 23개 지하철 `route.shortName` 전부와 서울 버스 5개 `routeType` 전부가 예상 hex로 연결됨을 검증했다. routeType 7(인천)은 `null` 유지도 검증했다.

## 2026-09-18 journey-reroute-nextstop PR-B stage1(확장) — RerouteOrigin + nullable origin 컬럼

### 확정
- PR-B 전체 영향범위 실측: `transferIndex`/`transfer_index` 참조 61파일(프로덕션 30+테스트 31). PLAN 의 "34파일" 추정치보다 실제가 큼 — stage3(이중 읽기/쓰기)에서 이 규모를 그대로 마주치게 될 것. **stage1(확장)은 이 중 단 하나도 안 건드림**(순수 추가라 회귀 0, 아래 검증의 근거).
- `RerouteOrigin{legIndex, tripId, sourceStopSequence, occurrenceIndex, stopGtfsId, kind}` 신설(`application/journey/dto`). stop 식별은 PR-A 가 이미 정한 관례 그대로 재사용 — tripId+occurrenceIndex 가 실질 키, sourceStopSequence 는 OTP `StopCall` 스키마 한계로 이 경로에선 보통 null(`StopOccurrence` 의 같은 경고 참고, journey-reroute-nextstop PR-A 절).
- `RerouteOriginEnvelope{version, origin}` 은 기존 `RerouteCandidateEnvelope` 패턴을 그대로 복제 — 버전 discriminator 는 별도 DB 컬럼이 아니라 **JSON 봉투 안에** 둔다(이미 `candidates` 컬럼이 이 방식으로 잘 작동 중이라 새 패턴을 안 만들고 기존 것을 재사용).
- `reroute_proposal.origin`(nullable jsonb) 컬럼을 V50 으로 추가. `transfer_index` 는 그대로 NOT NULL + 기존 부분 unique 유지 — PLAN 이 미리 경고한 대로 JPA 필드가 primitive `int` 라 지금 nullable 로 못 바꾼다(컷오버=stage5 몫).
- `RerouteProposal` 엔티티: `origin` nullable `JsonNode` 필드 + `@Builder` 생성자에 신규 파라미터로 추가. Lombok `@Builder` 는 이름 있는 세터 체인이라 기존 호출부(`RerouteProposalTxService.store()`)가 `.origin(...)` 을 안 부르면 자동 null — 하위호환 확인(컴파일+테스트로 증명, 아래).
- 신규 DTO 3개(RerouteOrigin/Kind/Envelope)는 아직 소비자가 없다(stage3 dual-write 가 처음 씀) — 전용 유닛테스트는 **의도적으로 안 만듦**: 이 저장소는 자매 타입 `RerouteCandidateEnvelope` 도 전용 유닛테스트가 없고 실제 쓰는 코드(TxService)의 IT 로만 간접 검증하는 관례라, 새 테스트 패턴을 만들지 않고 그대로 따름(쓰이기 시작하는 stage3 에서 자연히 커버됨).

### 함정
- **이 저장소에 앱 테스트를 돌리는 CI 가 아예 없다**(`.github/workflows/` 에 `ml-image.yml` 하나뿐, ML 도커 이미지 빌드용이고 `ml/**` 경로 변경에만 반응 — `./gradlew test` 를 부르는 워크플로 자체가 없음). "V18+ untracked convention 이라 CI 로 안 나감"(CLAUDE.md)의 실제 의미는 "CI 가 통과/실패로 알려주지 않는다"가 아니라 **"검증이 전적으로 로컬 개발자 실행에 의존한다"** — 그래서 VPS 수동배치 누락이 어떤 자동 게이트로도 안 걸린다.
- **마이그레이션 gitignore 가 V43 에서 끊긴다**: `.gitignore` 의 `db/migration/*` 기본무시+allowlist 가 V8~V43 까지만 있고 V44~V49 는 **전부 실제로 git 미추적**(`git ls-files` 로 실측 확인 — CLAUDE.md 표현은 "V18+" 이지만 실제 경계는 V43/V44 사이). 내 V50 은 이 경계 그대로 따름(allowlist 에 추가 안 함) — 일관성 유지.

### 좌표
- 신규: `application/journey/dto/{RerouteOrigin,RerouteOriginKind,RerouteOriginEnvelope}.java`
- 변경: `domain/journey/entity/RerouteProposal.java`(origin 필드+builder 파라미터), `test/.../domain/journey/JourneyRerouteProposalSchemaIT.java`(`@Sql` 체인에 V50 추가 — V42/V43 과 같은 파일이 대상이라 V43 추가 때와 동일 전례)
- 마이그레이션(파일시스템에만 존재, git 미추적 — 아래 배포 참고): `src/main/resources/db/migration/V50__add_reroute_proposal_origin.sql`

### 배포
- **V50 VPS 수동배치 필요**(V18+/V44+ untracked convention, 위 함정 참고). PR 머지와 VPS 배치는 분리된 두 단계 — 머지만 하고 VPS 에 파일을 안 올리면 다음 배포에서 Flyway 가 이 버전을 못 찾거나(다른 인스턴스는 이미 스키마가 있는데 마이그레이션 이력만 없는 상태) 체크섬 불일치로 깨진다.

### 검증
- `./gradlew compileJava compileTestJava` OK(무출력).
- `./gradlew test --tests "*RerouteProposalServiceTest"` → **12/12 green**(순수 mock 기반, DB 불필요 — 기존 서비스 계약 무회귀 확인).
- `JourneyRerouteProposalSchemaIT`(V50 추가한 @Sql 체인 포함)는 이 샌드박스에 Postgres/Docker 가 없어 로컬 실행 불가(PR-A 세션에서도 동일 확인된 환경 제약, 기존 무관) — V50 SQL 자체는 V42/43 과 같은 문법(`ALTER TABLE ADD COLUMN`+`COMMENT`, 제약·인덱스 없음)이라 위험은 낮으나, **실제 실행 확인은 로컬 Postgres 있는 다음 세션/개발자 몫**(위 함정대로 이 저장소엔 이를 대신해 줄 CI 가 없다).

## 2026-09-18 PR-B stage1 모델 정정 — RerouteOrigin 을 서울 좌표계로 (OTP 좌표계 아님)

### 확정 (stage1 정정)
- **~~`RerouteOrigin{legIndex, tripId, sourceStopSequence, occurrenceIndex, stopGtfsId, kind}`~~ 취소** → **`RerouteOrigin{legIndex, stopId, routeId, seq, kind}`**(서울 id). 이유 = 원점은 *진행 중인 여정*의 한 지점이고 그 세계는 전부 서울 id 로 도는데, OTP 좌표계를 씌우면 조회할 때마다 번역이 필요한 데다 그 번역이 **반만 된다**. 실측 근거 3개:
  1. **실시간 캐시 키가 서울 좌표계**: `BusRealtimeCacheReadPort.getArrivals(String stopId, String routeId, int seq)`. "실시간 없으면 후보 제외"가 확정 규칙이므로 **모든 원점은 이 키로 조회 가능해야 한다**.
  2. **`JourneyLeg` 에 `tripId` 가 없다**(routeId·vehicleId·startStopId·sourceStartStopId 는 있음). 내가 required 로 박았던 필드를 여정 데이터로 채울 출처가 아예 없었다.
  3. **여정은 정류장 목록을 저장하지 않는다** — `JourneyNavigationGeometryService` 가 `busRouteStopRepository.findStopsByRouteId(routeId)` 로 **서울 DB 에서** 읽고 `seq` 로 정렬한다. 즉 "앞으로 지날 정류장"의 canonical 출처가 OTP 가 아니라 서울 DB 다. 데이터가 서울에서 태어나는데 OTP 주소를 씌웠다가 되돌리는 왕복이 애초에 불필요했다.
- **번역이 반만 되는 지점(실측)**: `OtpSeoulIdentityResolver.resolveBus(stopGtfsId, routeGtfsId, routeName)` → `SeoulBusIdentity{stopId, routeId, routeName}` — **seq 가 없다**. 그리고 OTP `occurrenceIndex` 를 서울 seq 로 간주하는 것은 `StopOccurrence` javadoc 이 명시적으로 금지한다(서울 API 순번/sectionId 로 간주 금지).
- **세계가 둘이라는 것을 계약으로 못박음**: **OTP 좌표계(`gtfsId + occurrenceIndex`) = 검색 결과 안에서만**(PR-A `StopOccurrence`/`TruncatedRide` — 거긴 지금도 맞다) / **서울 좌표계(`stopId + routeId + seq`) = 여정·실시간·원점**. 루프 재방문 구분은 서울 `seq` 가 이미 한다(캐시 키가 stopId 와 seq 를 같이 받는 이유가 그것).
- **`isRealtimeAddressable()`(routeId·seq 둘 다 있음) = 제안 후보 자격**. 못 푸는 원점(지하철·서울 DB 미매핑)은 여기서 자연히 걸러진다 — 시간표 폴백 없음(사용자 결정). `routeId`/`seq` 는 그래서 nullable, `stopId`/`kind` 는 required.

### 함정
- **record 에 `isX()` 를 넣으면 Jackson 이 속성으로 오해해 origin jsonb 왕복이 깨진다.** 이 저장소가 `RerouteCandidateEnvelope` 에 이미 같은 주석으로 경고해 둔 함정이라 `@JsonIgnore` 를 붙였다. origin 컬럼에 들어가는 타입에 파생 메서드를 더할 때 매번 확인할 것.
- 더 큰 교훈: **모델의 주소 체계는 "그 값을 실제로 조회할 인프라의 키"에서 거꾸로 정해야 한다.** stage1 에서는 PLAN 의 식별 튜플을 그대로 따랐는데, 그 튜플은 OTP 검색 결과용으로 정해진 것이었고 원점의 소비자(실시간 캐시·여정 leg·버스 DB)를 확인하지 않았다.

### 좌표
- 변경: `application/journey/dto/RerouteOrigin.java`(필드 전면 교체 + 두 좌표계 경계 javadoc + `isRealtimeAddressable`)
- 영향 없음: `RerouteOriginKind`/`RerouteOriginEnvelope`/V50/엔티티 — **아직 아무도 origin 을 읽거나 쓰지 않아서**(stage3 가 첫 소비자) 모델 교체 비용이 사실상 0이었다. 미소비 상태에서 계약을 뒤집을 수 있는 게 expand 단계를 먼저 둔 실질 이득.
- PLAN 정정(확정 결정 "stop 식별" 의 적용 범위를 OTP 검색 결과로 축소)은 **PR-A 브랜치 몫** — PLAN.md 가 아직 #211 에만 있고 main 에 없다.

## 2026-09-18 PR-B stage3 (1/2) — 이중 쓰기/읽기 배선

### 확정
- **`RerouteOriginResolver` 신설**: `(journeyId, routeRevision, transferIndex)` → `Optional<RerouteOrigin>`. 경로 = `transfer_connection.toLegIndex` → 그 **탑승 leg 의 승차 정류장**(`JourneyLeg.startStopId`) → `bus_route_stop` 에서 seq. **못 풀면 예외가 아니라 빈 결과** — 그 제안은 옛 주소만 들고 저장되고 읽는 쪽이 폴백한다. 여기서 실패를 올리면 원점을 못 푸는 여정에서 재탐색 자체가 죽는다.
- **애매하면 seq 를 비운다**: `findByRouteIdAndStopId` 가 2건 이상이면(순환노선 재방문) 어느 순번인지 단정할 수 없으므로 null. seq 가 없으면 `isRealtimeAddressable()` false → 그 원점은 실시간 후보가 못 되고, 이것이 "애매하면 제안하지 않는다"는 확정 규칙과 같은 결론이다. **가짜 seq 를 고르지 않는다.**
- **이중 쓰기**: `RerouteProposalTxService.store()` 가 origin(있으면)과 `transfer_index`(항상) 를 함께 남긴다.
- **이중 읽기**: `toView()` 가 origin 봉투를 읽되 **모르는 version 이면 없는 것으로 친다**(후보 봉투와 같은 가드 — 계약이 바뀐 행을 새 뜻으로 읽으면 엉뚱한 정류장을 가리킨다). `RerouteProposalView.origin` 은 nullable 이고 **전환 기간에 null 인 것이 정상**이다.

### 함정
- **`JourneyLeg.routeId` 는 `selectRouteOption()` 으로만 채워진다**(빌더에 없음). 즉 노선이 아직 확정되지 않은 leg 는 routeId 가 null 이고, 그러면 seq 도 못 풀어 실시간 주소가 안 된다. 지하철 leg 도 같은 이유로 자연히 걸러진다 — 초기 스코프가 버스만인 것과 맞물려 **추가 모드 가드를 둘 필요가 없었다**.

### 좌표
- 신규: `application/journey/service/RerouteOriginResolver.java`
- 변경: `RerouteProposalTxService`(resolver 주입 + 이중쓰기 + `readOrigin()` + 뷰 배선), `dto/RerouteProposalView.java`(nullable `origin` 컴포넌트 추가 — 호출부 4곳 전부 명시적으로 갱신, 하위호환 생성자는 두지 않음: 4곳뿐이라 숨은 기본값보다 명시가 낫다)

### 검증
- `RerouteOriginResolverTest` **5/5**(정상 해석 / 순환노선 seq 비움 / 노선없음 / 환승행 없음 / stopId 없음).
- `RerouteProposalOriginReadTest` **3/3**(origin 왕복 / 옛 행 null 폴백 / 모르는 version 무시).
- 무회귀: `RerouteProposalServiceTest` 12/12, `JourneyRerouteProposalControllerTest` green.

### 미결 (stage3 2/2)
- `supersedeActive`·`stillCurrent`·조회·cooldown 키·트리거·수락을 canonical origin 키로 옮기는 부분은 아직. 지금은 전부 `transfer_index` 기준 그대로다(무회귀 유지).

## 2026-09-19 PR-B stage4 + stage3/stage5 재배치

### 확정 (PLAN 순서 변경 — 중요)
- **"supersede·stillCurrent·조회·cooldown 키·트리거·수락을 canonical origin 키로 이동"(PLAN stage3 3번째 불릿)을 stage5(컷오버)로 옮긴다.** 빼먹은 게 아니라 **지금 하면 반드시 깨지기 때문**이다.
  - 이유 = **"자리를 정의하는 것"(부분 unique 인덱스)과 "자리를 비우는 것"(`supersedeActive`)은 짝**이고, 지금 둘 다 `(journey_id, transfer_index)` 로 정확히 일치해 있다. 목표 상태는 **여정당 1개**(stage5)라 키가 다르다.
  - 지금 supersede 만 **여정 기준**으로 바꾸면 → insert 는 되지만 **아직 살아있어야 할 다른 환승의 제안까지 조기에 죽는다**(현재 스키마 IT `differentTransfersCoexist` 가 고정한 동작을 코드가 먼저 깸).
  - 지금 supersede 만 **origin 기준**으로 바꾸면 → origin 이 null 인 행(전환 기간의 정상 상태)을 못 밀어내는데 DB unique 는 여전히 transfer_index 라 **새 insert 가 unique 위반으로 튕긴다**. V42 주석이 경고한 "살아있는 제안이 하나도 없는 채로 사용자를 기다린다" 의 사촌.
  - stage5 는 순서 자체가 ①충돌 ACTIVE 정리 ②여정당 unique 생성 ③origin-only 배포 ④TTL+sweep ⑤옛 인덱스/컬럼 제거 라서 **②와 ③이 같은 배포에 들어간다** — 인덱스와 supersede 가 어긋나는 창이 없다.
  - 🔴 **이 오류가 특히 안 잡히는 조건**: 재탐색은 flag off 라 프로덕션에 티가 안 나고, 이 경로는 Postgres IT 로만 검증되는데 이 저장소엔 CI 가 없다. "일단 옮기고 stage5 에서 맞추자" 가 최악인 이유.
- **`request(...int)` 호환 shim 도 지금은 안 만든다**: origin 으로 부르는 진입점이 아직 없어 shim 할 대상이 없다(PR-2/PR-4 가 생길 때 함께).
- **stage4 완료**: `RemainingPathApply` 에 nullable `origin` 추가. **새 하위타입을 만들지 않고 record 에 칸을 덧붙이는 방식** — `RouteOptionApply` 가 동적후보 스냅샷 필드를 덧붙일 때 쓴 선례 그대로다(`@JsonSubTypes` 이름 `REMAINING_PATH` 유지). 이유: origin 은 "다른 종류의 후보"가 아니라 같은 종류의 추가 정보라 `kind` 축을 늘릴 일이 아니다. 옛 저장 JSON 은 칸이 없어 null 로 읽히고 그것이 정확히 옛 동작(leg 경계 교체)이다.
- `fromLegIndex` 로는 **중간 하차를 표현할 수 없다**는 것이 stage4 의 존재 이유: leg 를 통째로 버리는 게 아니라 중간에서 자르기 때문. 수락 경로가 어디서 자를지 알려면 후보가 그 지점을 들고 있어야 한다.

### 좌표
- 변경: `application/journey/dto/RerouteCandidateApply.java`(`RemainingPathApply` 에 `origin` + 하위호환 2-arg 생성자)
- 신규 테스트: `dto/RemainingPathApplyOriginTest.java`

### 검증
- 재탐색 유닛 스위트 전량 **63 tests / 0 failures**: RerouteOriginResolverTest 5, RerouteProposalOriginReadTest 3, RemainingPathApplyOriginTest 4, 재탐색 제안 요청 12, 재탐색 방아쇠 계측 8, 남은 구간 재검색 후보 13, 재탐색 적격성 판정 13, 재탐색 제안 API 5.
- **기존 무관**: `RerouteAcceptIT` 등 Postgres IT 는 `PSQLException: Connection to localhost:5432 refused` 로 컨텍스트 로드 실패(이 샌드박스에 DB 없음, PR-A 세션에서 확인된 것과 동일 원인). XML 로 원인 교차검증함.

### 미결 (PR-B 이후)
- stage5(컷오버) = 여정당 unique 신규 + 키 이동 + 옛 인덱스/컬럼 제거 + V번호 신규. **별도 배포 단위**라 PR-B 에 넣지 않는다.
- `origin` 을 실제로 채우는 것은 PR-2(원점 창)·PR-4(수락) 몫. 지금은 TRANSFER_WAIT 만 이중 쓰기로 채워진다.

## 2026-09-19 journey-reroute-nextstop PR-C — composer 중간 절단 합성

### 확정
- **절단의 두 입력(자를 자리·소요)은 composer 가 만들지 않는다. 부르는 쪽이 준다** — 신규 `JourneyRevisionComposer.RideTruncation{alightStationIndex, rideSeconds}`. 근거 2개(실측):
  1. **자를 자리를 composer 안에서 못 맞힌다**: 스냅샷 정류장 목록의 id 는 검색이 준 것(`LegacyRouteResponseMapper.toStations` :197-203 → `StationResult.stationID = StopOccurrence.sourceStopId()` = **OTP gtfsId**)이고, `RerouteOrigin.stopId` 는 **서울 id** 다. 여기서 둘을 맞히려 들면 PR-B stage1 정정이 경고한 "번역이 반만 되는" 자리를 하나 더 만든다. 서울 id 가 들어 있는 칸은 `startLocalStationID`/`endLocalStationID` 뿐이고 그건 양끝이라 중간 정류장엔 없다.
  2. **board→X 소요를 composer 재료로 만들 수 없다**: PR-A `TruncatedRide` 는 **검색 결과 `RoutingLeg`**(stopCall 시각 보유) 전용인데, 절단 대상은 *진행 중인 여정의 스냅샷*(`PathResult`/`SubPathResult`)이라 정류장별 시각이 애초에 없다(`SubPathResult.sectionTime` = 구간 전체, 분 단위). 게다가 하차점 근거는 **실시간만**(PLAN 확정, 시간표 폴백 금지)이라 스냅샷에서 뽑을 수 있는 값이 아니다. → **PR-C 는 `TruncatedRide` 를 쓰지 않는다**(PLAN 원문 "truncated board→X(PR-A)" 는 *개념*이 같을 뿐 그 클래스를 재사용한다는 뜻이 될 수 없다).
- **절단은 오염 가드의 예외지 해제가 아니다**: `truncation == null` 이면 기존 "구간 한가운데 거절"(snapshot-unmappable) 그대로. `truncation != null` 이면 오히려 조건이 더 좁다 — ①`origin != null` ②`kind == RIDE_INTERIOR` ③`origin.legIndex == fromLegIndex` ④실제로 구간 한가운데(=그 subPath 의 주행 leg)여야 통과. 하나라도 어긋나면 `truncation-unexpected`. 가드가 막던 사고(짝 대기 단계만 남아 다른 노선을 가리킴)는 **앞 절반을 남겨 두는 방식**으로 막는다 — 대기 단계가 여전히 타고 있는 그 노선을 가리킨다(테스트로 고정).
- **버스만 자른다**(`trafficType==2`, 아니면 `truncation-unmappable`): 하차 정류장의 서울 id 가 `endLocalStationID`(버스 칸)에 들어가므로 지하철 구간에 쓰면 주소 체계가 섞인다. PR-A `TruncatedRide` 가 모드 정책을 호출자에 위임한 것과 달리 **여기서는 강제한다** — 그 함수는 순수 계산이지만 여기는 *저장될 스냅샷의 칸*에 값을 쓰기 때문.
- **지어내지 않는 값**: 잘린 구간의 `distance`·`payment`·`endArsID`·`endID`·`endExit*` 는 **비운다**. 원래 값을 그대로 남기면 "그만큼 더 간다"는 뜻이 된다. `lanes`·`transferArrivals`·`start*` 는 승차 쪽이라 그대로 보존.
- **지도선 = 남은 정류장 좌표를 이은 선**(투영 없음, PLAN 확정 그대로). 좌표가 빠진 정류장이 하나라도 있거나 2점 미만이면 null(가짜 선 금지 — `LegacyRouteResponseMapper.toPolyline` 과 같은 규칙).
- **새 reason 어휘 `REMAINING_PATH_MID_RIDE_ACCEPTED`**(`journey_revision.reason` varchar(50), check 제약 없음 — 실측). 중간 하차는 "앞 절반을 계속 타고 간다"라 leg 경계 교체와 운영상 구별돼야 한다.
- **`Composed.truncatedLegIndex`(nullable) 신설**: 잘린 주행 단계는 **새로 만드는 단계도 그대로 복제하는 단계도 아닌 제3의 경우**(PR-0 함정 기록과 같은 결론)라, 저장 쪽(PR-4)이 알아보려면 번호가 필요하다. 기존 5-arg 생성자는 하위호환으로 남김(truncatedLegIndex=null).

### 함정
- **잘린 구간의 소요는 스냅샷에서 초 단위로 복원되지 않는다**: `SubPathResult.sectionTime` 이 분 단위라 `Math.round(rideSeconds/60)` 로 접힌다(`JourneyCompiler` 가 다시 ×60 → 최대 ±30초 오차). 지금은 `plannedDurationSec` 이 이 반올림 값이다. **PR-4 는 entity 에 `RideTruncation.rideSeconds()` 를 직접 써야 한다**(draft 값을 그대로 쓰면 30초가 조용히 틀어진다).
- **정류장 목록이 없는 옛 스냅샷은 중간 하차가 불가능**(`truncation-unmappable`) — PLAN 리스크 "전환 전 시작 여정은 정류장별 데이터 없어 중간하차 불가"가 코드에서 이 형태로 나타난다. ODSAY 스냅샷도 `stations` 가 비면 같은 결과.
- 🔴 **기존 무관 but main 이 이미 깨져 있다**: `RerouteProposalStoreIT`/`RerouteProposalExpiryIT` 가 `initializationError` — `No qualifying bean of type ...RerouteOriginResolver`. PR-B stage3(#213)이 `RerouteProposalTxService` 생성자에 resolver 를 추가했는데 두 `@DataJpaTest` 의 `@Import({...})` 목록에 안 넣어서다. **내 변경 전(stash 후) clean main 에서도 같은 실패 재현 확인.** 프로덕션은 무관(`@Component` 라 컴포넌트 스캔이 잡음) — 테스트 배선만. 별건 PR 로 `@Import` 에 `RerouteOriginResolver.class` 추가 필요.

### 좌표
- 변경: `application/journey/service/JourneyRevisionComposer.java`(4-arg `compose` + `truncationRejection`/`truncate`/`spliceTruncated`/`stopLine`, `Composed.truncatedLegIndex`, `Reason.REMAINING_PATH_MID_RIDE_ACCEPTED`, 신규 `RideTruncation`)
- 변경: `test/.../JourneyRevisionComposerTest.java`(중간 절단 8케이스 추가), `test/.../SubPathFixture.java`(`payment` 세터 — 절단이 요금을 비우는지 검증하려면 원본에 값이 있어야 함)
- 소비자 없음(무회귀): `RerouteAcceptTxService:116` 은 3-arg 그대로 → 지금 프로덕션 동작 변화 0. 배선은 PR-4.

### 배포
- **마이그레이션 없음**. 코드만. 단 `journey_revision.reason` 에 새 값이 들어가므로 운영 대시보드/쿼리가 reason 을 열거하고 있으면 `REMAINING_PATH_MID_RIDE_ACCEPTED` 추가 필요(제약은 없어서 DB 는 안 깨진다).

### 검증
- `./gradlew test --tests "*JourneyRevisionComposerTest*"` → **16/16 green**(기존 7 + 신규 9).
- **뮤테이션 확인**(테스트가 실제로 무는지): `truncate` 의 소요·거리를 원본 그대로 두도록 일부러 바꾸니 `truncatesRideAtMidStop`·`truncatedSnapshotRecompilesToSameLegs` 2건 FAILED → 되돌림.
- `./gradlew test --tests "watoo.grd.nextroute.application.journey.service.*" --tests "watoo.grd.nextroute.application.route.*"` → **907 tests / 0 failures**(XML 집계).
- 기존 무관 2건: 위 함정의 `RerouteProposalStoreIT`/`RerouteProposalExpiryIT`(clean main 에서도 동일 실패, stash 로 교차검증). `RerouteAcceptIT` 등 Postgres IT 는 이 샌드박스에 DB 가 없어 여전히 실행 불가 — PLAN 의 "⑤ 무회귀(RerouteAcceptIT)"는 **로컬 Postgres 있는 세션에서 확인 필요**(단, accept 경로는 3-arg 호출 그대로라 코드상 변화 없음).

### 미결
- PR-4 가 채울 것: `alightStationIndex` 해석(서울 origin → 스냅샷 정류장 위치), `rideSeconds` 실시간 산출, `truncatedLegIndex` 특수분기(copy+trim, progress 보존), 초 단위 `plannedDurationSec`.
- `RerouteAcceptTxService.saveRouteOptions` 는 `legIndex < fromLegIndex` 로 복제/신규를 가른다 — 잘린 주행 단계는 `== fromLegIndex` 라 신규 쪽으로 떨어진다. 주행 단계는 노선 후보를 안 가져서(후보는 대기 단계 소유) 지금은 무해하지만 PR-4 가 확인할 것.

## 2026-09-19 PR-C 후속 — PR-B stage3 가 깨뜨린 두 IT 복구 (같은 PR, 별도 커밋)

### 확정
- `RerouteProposalStoreIT`·`RerouteProposalExpiryIT` 가 `@DataJpaTest` 라 **컴포넌트 스캔이 없다** — `@Import` 에 적힌 빈만 산다. PR-B stage3 가 `RerouteProposalTxService` 생성자에 `RerouteOriginResolver` 를 추가했는데 두 `@Import` 목록을 안 늘려 `initializationError`(No qualifying bean). 프로덕션은 `@Component` 스캔이라 무관.
- **빈만 넣으면 그다음에 또 깨진다**: 두 IT 의 `@Sql` 체인이 V43 에서 끝나는데 `RerouteProposal` 엔티티는 이제 `origin` 컬럼을 매핑한다 → **V50 도 같이 넣어야** 한다(`JourneyRerouteProposalSchemaIT` 는 stage1 에서 이미 넣어둔 것과 같은 조치). 한 증상을 고치면 바로 다음 증상이 나오는 짝이라 **둘을 한 커밋으로** 처리.

### 함정 (앞선 기록 정정)
- **~~"이 샌드박스엔 Postgres/Docker 가 없어 Postgres IT 로컬 실행 불가"~~ 취소(2026-09-19 실측)**: 지금은 붙는다. 같은 명령이 실제로 초록불로 돌았다(아래 검증 — Store 13, Expiry 4, Accept 10, Schema 5). PR-A/PR-B 세션의 "기존 무관: Connection refused" 라벨은 **그 시점의 환경 상태**였을 뿐이고, 그 라벨을 관례로 굳혀 Postgres IT 를 안 돌리면 이번 같은 배선 파손이 계속 안 잡힌다. **매 세션 한 번은 실제로 돌려 확인할 것.**

### 좌표
- 변경: `test/.../application/journey/RerouteProposalStoreIT.java`(`@Import` 에 `RerouteOriginResolver` + `@Sql` 에 V50), `test/.../application/journey/RerouteProposalExpiryIT.java`(동일)

### 검증
- `./gradlew test --tests "*RerouteProposalStoreIT*" --tests "*RerouteProposalExpiryIT*"` → **13/13, 4/4 green**(수정 전 둘 다 initializationError).
- `./gradlew test --tests "*RerouteAcceptIT*" --tests "*JourneyRerouteProposalSchemaIT*"` → **10/10, 5/5 green** — PLAN PR-C 의 "⑤ 무회귀(RerouteAcceptIT)" 를 실제 Postgres 로 충족(이연 아님).
## 2026-09-19 journey-reroute-nextstop PR-1 — overlay 체인 + 표준 rank()

### 확정
- **체인을 `RemainingPathEtaComposer` 안에 두지 않고 신규 `BoardingChainEtaCalculator` 로 뺐다.** 이유 = PLAN 이 요구한 "baseline 도 같은 체인"을 지키려면 **저장된 여정(`JourneyLeg`)과 방금 검색한 후보(`JourneyLegDraft`)가 같은 계산을 타야** 하는데, composer 는 초안만 안다. 계산기는 중립 `Step{legIndex, type, plannedDurationSec, BoardingQuery}` 만 받고, 두 호출자가 각자 자기 모양을 옮긴다(`RouteOptionEtaCalculator` 가 엔티티/초안을 `Segment` 로 접는 기존 선례와 같은 방식).
- **R1("이후 대기 0") 폐기 범위 = ④ 경로만**. `RouteOptionEtaCalculator` 는 그대로 둔다 — ③(`RouteOptionCandidateProvider`)이 아직 쓰고 있고 PR-5 에서 통째로 사라진다. 지금 건드리면 폐기 예정 코드의 회귀를 떠안는다.
- **실패 사유를 첫 대기와 그 뒤로 가른다**: 첫 대기 미해석 = `no-prediction`(옛 이름 유지), 두 번째 이후 = **`boarding-unresolved`**(신규 등재). 한 이름으로 묶으면 "체인을 켜서 제외가 얼마나 늘었는지"를 지표에서 못 읽는다.
- **신뢰도 = 체인에서 가장 나쁜 고리**(`Result.quality`). 예전 `hasFurtherTransfer` 기반 낮춤은 폐기 — "뒤에 대기가 남아 있다"가 더 이상 근거가 아니다(이제 그 대기도 예측한다). 대신 두 번째 차가 ML 추정이면 목적지 시각도 그만큼만 믿는다.
- **`walkingSec` 의미 확장**: 예전에는 *승차 이후* 도보만 셌는데, 체인은 **경로 전체**(정류장까지 가는 접근 도보 포함)를 센다. 근거 = 그 값이 화면에도 나가고 `rank()` 의 3순위 키이기도 한데, 접근 도보를 빼면 "멀리 걸어가서 타는 후보"가 실제보다 편해 보인다. 기존 테스트의 240 → 420 변경이 이 결정의 흔적.
- **표준 `RerouteRanking`**(정적 유틸): `ORDER = 목적지 ETA ↑ → 환승수 ↑ → 도보 ↑ → 여유 ↓`. **개선폭(gain)으로 정렬하지 않는 이유** = gain 은 기준선이 있을 때만 존재하는 값이라, 기준선을 못 잰 요청(지금 차를 못 타는 사람 = 가장 재탐색이 필요한 사람)에서는 정렬 규칙이 사라져 자리마다 다른 순서가 나온다. 기준선이 고정된 요청 안에서는 "ETA 이른 순 = gain 큰 순"이라 옛 정렬과 결과가 같고 **동점 처리만 달라진다**. PR-2 의 "정류장당 시간표 rank 상위 1개"는 같은 비교기의 `Scheduled` 변형을 쓴다.
- **경로 간 overlay 병렬**(신규 `rerouteOverlayExecutor`, size 4/queue 8): 후보 하나가 이제 대기 수만큼 예측을 부르므로 순차로 돌리면 예산이 앞의 한둘에서 소진돼 **검색이 준 순서가 곧 당선 순서**가 된다. 체인 *안*은 앞 승차가 다음 앵커라 순차일 수밖에 없다. 풀 포화(`RejectedExecutionException`)면 **부르는 스레드에서 실행** — 후보를 잃느니 느린 편이 낫고 예산 가드가 전체 대기를 여전히 막는다.
- **예산 처리 변경**: 예전에는 "예산 끝 → 남은 후보는 시작도 안 함"이었는데, 병렬에서는 이미 나간 호출의 결과를 버리는 셈이라 **기다리기만 멈춘다**(끝난 것은 쓰고, 안 끝난 것만 `budget-exhausted`). 체인은 대기마다 `min(perCall, 남은 시간)` 으로 호출한다(`Budget{chainBudgetMs, perCallBudgetMs}`).

### 함정
- **기준선이 이제 예측을 여러 번 부른다**: 남은 환승 수만큼. 기준선은 예전처럼 후보 예산 밖이지만(없으면 개선폭 자체를 못 잼), 총 상한을 `remaining-path.evaluationBudgetMs` 로 걸어 뒀다. **요청 하나의 최악 대기 = 검색 + 기준선 체인 + 후보 체인(병렬)** 으로 늘었다 — 라이브에서 p95 를 볼 것.
- **기준선이 더 늦어져 개선폭이 커 보인다(정상)**: 옛 기준선은 이후 대기를 0으로 접어 **낙관적**이었다. 체인이 그 대기를 살리면 기준선 ETA 가 뒤로 밀리고 후보의 gain 이 늘어난다. 테스트 `baselineOverlaysEveryRemainingWait` 가 이 값을 1620초로 고정해 둠 — "gain 이 갑자기 커졌다"는 관측은 버그가 아니라 이 변경이다. 반대로 후보 쪽도 같은 규칙이라 구조가 다른 후보끼리는 이제 공정하다.
- 🔴 **기존 무관**: `JourneyTransferAssessmentIT.assessmentIsPersisted` 가 `Expecting actual not to be null` 로 실패한다. **clean main(stash 후)에서도 동일 재현** — 내 변경과 무관. 별건으로 조사 필요(재탐색과 무관한 환승 판정 저장 경로).

### 좌표
- 신규: `application/journey/service/BoardingChainEtaCalculator.java`, `application/journey/service/RerouteRanking.java`, `application/journey/config/RerouteOverlayExecutorConfig.java`
- 변경: `RemainingPathEtaComposer`(체인 사용, `walkSecondsBefore`·estimator 조회 삭제, `Attempt.eta` 타입 교체), `RemainingPathCandidateProvider`(기준선 체인 + `storedSteps` + 병렬 overlay + `RerouteRanking` 정렬 + `Scored implements Ranked`), `JourneyRerouteMetrics`(`boarding-unresolved` 등재)
- 무변경(의도): `RouteOptionEtaCalculator`(③ 전용, PR-5 에서 제거)

### 배포
- **마이그레이션 없음**. 새 설정 키 `journey.reroute.overlay-pool.{size,queue}`(기본 4/8) — 미설정이면 기본값이라 배포 파일 수정 불필요.
- 재탐색은 여전히 flag off 라 프로덕션 영향 0. 켤 때 `boarding-unresolved` 비율을 먼저 볼 것(체인 때문에 제외가 늘 수 있다 — PLAN 리스크 "overlay A 제외율 폭주").

### 검증
- `BoardingChainEtaCalculatorTest` **9/9**(체인 앵커·2번째 미해석 제외·첫 대기 no-prediction·unboardable·worst quality·missing-duration·예산 0·앞 구간 건너뜀·걷기 전용).
- `RerouteRankingTest` **6/6**(ETA 우선·환승수·도보·여유 동점·시간표 변형·빈 목록).
- `RemainingPathEtaComposerTest` **15/15**(신규 2: 두 대기 모두 질의·두 번째 미해석 제외), `RemainingPathCandidateProviderTest` **15/15**(신규 2: 기준선 체인 앵커·rank 동점 정렬).
- **뮤테이션 확인**: 두 번째 대기부터 앵커를 안 밀도록(옛 R1) 바꾸니 3개 FAILED(체인·composer·provider 각 층에서 하나씩) → 되돌림.
- 전체 `application.journey.*` + `application.route.*` → **1266 tests, 1 failed** = 위 함정의 `JourneyTransferAssessmentIT`(clean main 동일 실패, 기존 무관). 나머지 전부 green. `NextrouteApplicationTests`(전체 컨텍스트 로드) green — 신규 executor 빈 배선 확인.
## 2026-09-19 journey-reroute-nextstop PR-B stage5 1/2 — 여정당 unique + 키 이동

### 확정
- **stage5 를 두 PR 로 쪼갰다**(PLAN 은 한 덩이로 적혀 있었음). 1/2 = **V51 여정당 unique + 키 이동**(옛 인덱스·컬럼 유지), 2/2 = TTL·sweep 여유 뒤 **옛 인덱스/컬럼 제거**. 이유 = PLAN 자체가 "③origin-only 배포 → ④TTL+sweep 여유 → ⑤옛 것 제거"로 **배포를 두 번** 요구한다. 한 PR 에 넣으면 그 사이의 대기 창을 코드로 표현할 수 없다.
- **옛 `uq_reroute_proposal_active(journey_id, transfer_index)` 를 1/2 에서 안 지운다.** 새 인덱스가 **더 좁으므로**(여정당 1 ⊂ 환승당 1) 공존해도 새 삽입을 막지 않고, 롤백하면 옛 코드가 그대로 돈다. 이 순서 덕에 "인덱스만 좁히거나 코드만 좁혀서 깨지는" PLAN 의 경고 상황이 안 생긴다.
- **자리를 비우는 규칙과 자리를 정의하는 인덱스는 같은 배포다**: `supersedeActive(journeyId, transferIndex, …)` → `supersedeActive(journeyId, …)` 와 V51 unique 가 한 PR. 이것이 PLAN 이 stage3 에서 키 이동을 여기로 미룬 이유 그대로다.
- **cooldown 키에서 transferIndex 를 뺐다**(`journey:reroute:cooldown:{scope}:{journeyId}:{revision}`). 살아 있는 제안이 여정당 하나면 잠금도 여정 단위여야 한다 — 아니면 연타 한 번이 자리를 계속 갈아치운다. **마이그레이션 불필요**: 옛 키는 TTL(기본 1분)로 저절로 사라진다. `Scope`(TRIGGER/REQUEST) 분리는 그대로 유지(D6).
- **`stillCurrent` 의 "지나갔는가" 기준을 원점의 `legIndex` 로 옮겼다.** 원점을 못 푼 여정만 옛 환승 행으로 폴백한다(전환 기간 정상 상태, 2/2 에서 폴백도 제거). 지금은 `RerouteOriginResolver` 가 transfer_connection 을 거쳐 origin 을 만들므로 **둘의 값이 항상 같다** — 실제로 갈리는 것은 대응하는 환승 행이 아예 없는 **RIDE_INTERIOR 원점**(PR-2·PR-4)이다. 그래서 지금 바꿔 두지 않으면 그때 이 확인이 통째로 막는다.
- **수락 경로는 키 이동 대상이 아니었다**(PLAN 목록에는 있었음): `acceptIfActive(id, …)` 가 이미 proposalId 기준이고, `RerouteAcceptTxService` 의 transferIndex 참조는 전부 **transfer_connection**(다른 표) 쪽이다. 조회도 `findActive(journeyId)` 로 이미 여정 단위였다 — 실제로 옮길 것은 supersede·cooldown·stillCurrent 셋.
- **죽은 쿼리 제거**: `findByJourneyIdAndTransferIndexAndStatusAndDeletedAtIsNull` 은 프로덕션에서 아무도 안 불렀다(선언만 남아 있었음).

### 함정
- **sweep IT 가 같은 여정에 ACTIVE 를 여러 건 심고 있었다** → 여정당 unique 에 걸려 실패. 여정을 나눠 심자 이번엔 `uq_journey_active_per_user`(사용자당 ACTIVE 여정 1개)에 걸렸다 — **사용자까지 새로 만들어야** 한다. 배치 sweep 은 여정을 가리지 않으므로 이 수정이 테스트 의도를 바꾸지 않는다.
- **StoreIT `@BeforeEach` 가 `journey_leg` 를 안 비웠다**: 원점 해석이 그 표를 읽게 되면서(이 PR 에서 처음 journey_leg 행을 넣는 테스트가 생김) `delete from journey_session` 이 FK 위반으로 터진다. 지우는 순서에 journey_leg 를 추가.
- **IT 에는 `bus_route_stop` 표가 없다**(`journey-it-schema.sql` 은 `users` 만 만든다). 원점 해석이 거기까지 가면 IT 가 깨지는데, `seqOf` 가 `routeId == null` 에서 먼저 끊어 안 간다 — 그래서 테스트용 leg 는 **노선 미선택** 상태로 넣는다. 이 우연에 기대고 있다는 것을 알아 둘 것.
- **이 PR 은 #214(PR-C)의 IT 복구 커밋을 cherry-pick 해 담았다**(`@Import` 에 `RerouteOriginResolver` + `@Sql` 에 V50). 그것 없이는 `RerouteProposalStoreIT`/`ExpiryIT` 가 컨텍스트 로드 단계에서 죽어 stage5 를 **검증할 방법이 없다**. #214 가 먼저 머지되면 같은 내용이라 충돌 없이 흡수된다.

### 좌표
- 신규 마이그레이션: `db/migration/V51__reroute_proposal_journey_active_unique.sql`(정리 UPDATE + 부분 unique). **git 미추적**(V44+ convention)
- 변경: `RerouteProposalRepository`(supersedeActive 여정 단위, 죽은 쿼리 삭제), `RerouteProposalTxService`(origin 먼저 해석 → stillCurrent(context, origin)), `RerouteCooldownPort`·`RedisRerouteCooldownAdapter`(키에서 transferIndex 제거), `WindowCooldownEligibilityPolicy`·`RerouteTriggerEvaluator`(호출부)
- 테스트: `JourneyRerouteProposalSchemaIT`(환승당→여정당 계약 뒤집기 + 인덱스 목록 + V51), `RerouteProposalStoreIT`(여정 단위 supersede·원점 기준 지나감 확인 + V51 + journey_leg 정리), `RerouteProposalExpiryIT`(sweep fixture 여정·사용자 분리 + V51), `RedisRerouteCooldownAdapterTest`(키 문자열), 그 밖 cooldown 호출부 4곳

### 배포
- **V51 VPS 수동배치 필요**(V44+ untracked convention). 🔴 **선행 조건: 아직 VPS 는 V49 다** — V50(origin 컬럼)이 안 올라가 있다. prod `ddl-auto: validate` 라 V50 없이 현재 main 을 올리면 부팅이 실패한다. **배포 순서 = V50 · V51 을 담은 jar 를 이 작업트리에서 `./gradlew bootJar` → 한 번에 적용**(둘 다 이 트리에만 있는 파일).
- 인덱스 생성은 `CREATE UNIQUE INDEX`(CONCURRENTLY 아님) — reroute_proposal 은 재탐색 flag off 라 사실상 빈 표이므로 잠금 시간이 무시할 수준이다. 표가 커진 뒤에 돌릴 계획이면 CONCURRENTLY 로 바꿔야 한다.
- 2/2(옛 인덱스·컬럼 제거)는 이 배포가 라이브에서 TTL(5분)+sweep 을 넘긴 뒤 별도 PR·별도 배포.

### 검증
- `JourneyRerouteProposalSchemaIT` **6/6**(계약 뒤집기 포함), `RerouteProposalStoreIT` **15/15**(신규 2), `RerouteProposalExpiryIT` **4/4**.
- **뮤테이션 2건**: ①supersede 를 `transfer_index = 99` 로 좁히자 StoreIT 2건 FAILED(자리를 못 비워 unique 위반) ②cooldown 키에 `:0` 을 되돌려 붙이자 adapter 테스트 4건 FAILED. 되돌림.
- `application.journey.*` + `adapter.out.cache.*` → **1026 tests, 1 failed** = `JourneyTransferAssessmentIT`(clean main 동일 실패, 기존 무관 — PR-1 절 참고).

## 2026-09-19 PR-B stage5 2/2 — 옛 주소(transfer_index) 제거

### 확정
- **V52 = 주소 없는 ACTIVE 접기 → 옛 부분 unique 삭제 → 컬럼 삭제** 순. 1단계를 먼저 하는 이유: 컬럼이 사라지면 origin 이 null 인 ACTIVE 행은 "어디에 대한 제안인지"를 영영 못 말한다(사유 `cutover-no-origin` 으로 접는다, 지우지는 않는다 — 늦은 수락을 404/409 로 갈라야 해서).
- **저장 시 origin 필수**(`RerouteProposalTxService.store`): 못 풀면 `metrics.recordRejected("origin-unresolved")` + 빈 결과. 주소 없는 제안을 만들지 않는 것이 이 단계의 실질 계약이다. 지표 사유 신규 등재.
- **`stillCurrent` 의 옛 환승 폴백 제거** — 이제 origin 이 non-null 이라 분기가 아예 없다.
- **응답 DTO 계약 변경**: `ProposalBody.transferIndex` → `origin`(RerouteOrigin 그대로 내보냄. legIndex·stopId·routeId·seq·kind). 🔴 **모바일 계약 변경**이지만 재탐색은 flag off 라 라이브 영향 0.
- **`RerouteContext.transferIndex` 와 요청 DTO(`CreateRerouteProposalRequest.transferIndex`)는 남겼다.** PLAN 2/2 항목에는 "걷는다"고 적혀 있었지만 실제로 보니 **그 값은 저장 키가 아니라 입력**이다 — ③·④ 공급자와 `RerouteOriginResolver` 가 전부 그것으로 transfer_connection 행을 찾는다. 서버가 스스로 원점을 고르는 것은 PR-2(원점 창)의 일이라, 여기서 걷으면 대체물 없이 부수는 셈.

### 함정
- **테스트가 이 컬럼을 8개 파일에서 손으로 넣고 있었다**(reroute_proposal raw insert): RerouteAcceptIT·SubwayBindingRerouteInheritanceIT·JourneyNotificationCancelOnEndIT·WithdrawalDeletionBoundaryIT·SchemaIT·StoreIT·ExpiryIT. 컬럼 목록만 지우면 `INSERT has more expressions than target columns` 로 죽는다 — **VALUES 의 리터럴 0 도 함께** 지워야 한다.
- **store() 가 origin 을 요구하자 ExpiryIT·StoreIT 의 대부분이 죽었다**: 두 IT 는 transfer_connection 만 심고 journey_leg 는 안 심었는데, 원점 해석이 그 leg 에서 정류장을 읽는다. 각 setUp 에 **탑승 leg(노선 미선택)** 을 추가. 노선을 채우면 `seqOf` 가 `bus_route_stop` 을 읽는데 IT 스키마에 그 표가 없다(stage5 1/2 절의 같은 함정).
- 🔴 **Flyway 체크섬 불일치로 IT 가 통째로 죽는다**: V52 를 한 번 돌린 뒤 파일을 고치자 `Migration checksum mismatch for migration version 52` 로 컨텍스트 로드가 실패했다. **로컬 개발 DB(`nextroute-postgres-1`)에 실제로 적용돼 있기 때문** — 이 저장소의 Postgres IT 는 그 DB 를 쓴다. 복구 = `update flyway_schema_history set checksum = <새 값> where version='52'`(flyway repair 와 같은 일). **마이그레이션 파일은 한 번 돌린 뒤 고치지 말 것.**
- **V52 의 `COMMENT` 를 두 줄 문자열로 나눠 쓰면 Postgres 가 거절한다**(인접 리터럴 연결 불가). 한 줄로 쓴다.

### 좌표
- 신규: `db/migration/V52__drop_reroute_proposal_transfer_index.sql`(git 미추적)
- 변경: `RerouteProposal`(필드·빌더 파라미터 삭제), `RerouteProposalView`(컴포넌트 삭제), `RerouteProposalResponse`(`transferIndex`→`origin`), `RerouteProposalTxService`(origin 필수 + 폴백 삭제), `JourneyRerouteMetrics`(`origin-unresolved`)
- 테스트: 위 8개 IT + `RerouteProposalOriginReadTest`·`RerouteProposalServiceTest`·`JourneyRerouteProposalControllerTest`(뷰 생성자)

### 배포
- **V52 VPS 수동배치**. 🔴 **1/2(V51)가 라이브에서 TTL(5분)+sweep 을 넘긴 뒤에 올린다** — 그 전에 올리면 아직 origin 이 없는 ACTIVE 행이 `cutover-no-origin` 으로 접히며 사용자가 보던 제안이 사라진다. VPS 가 V49 인 지금은 V50·V51·V52 가 한 번에 적용되므로 **빈 표에 도는 것과 같아 안전**하지만, 그 뒤 전략을 바꿔 단계 배포를 한다면 이 순서를 지킬 것.
- 🔴 **모바일**: 제안 응답의 `transferIndex` 가 `origin` 으로 바뀐다. 재탐색 flag off 라 지금은 무영향이지만 켜기 전에 전달 필요.

### 검증
- `JourneyRerouteProposalSchemaIT` **6/6**(여정당 하나 / 접히면 자리 비움 / **transfer_index 컬럼 없음+origin 있음** / 옛 인덱스 없음 / check 제약 / kind·status).
- `RerouteProposalStoreIT` **16/16**(신규 `원점을 못 풀면 저장하지 않는다`), `RerouteProposalExpiryIT` **4/4**, `RerouteAcceptIT` **10/10**.
- **뮤테이션**: origin 이 없을 때 가짜 원점으로 저장하게 바꾸자 신규 테스트 FAILED → 되돌림.
- `application.journey.*` + `application.auth.*` + `adapter.in.api.journey.*` → **1075 tests, 1 failed** = `JourneyTransferAssessmentIT`(clean main 동일, 기존 무관).

### 검증 (추가 — 통합 커버리지 구멍 메움, 사용자 질문 계기)

- **구멍 실측**: 이 저장소의 재탐색 통합 테스트는 *슬라이스·컴포넌트* 위주고 **여정 관통 시나리오가 없다**. 특히 두 곳이 비어 있었다.
  1. **API 주소 계약 미검증**: `JourneyRerouteProposalControllerTest` 가 `candidates[*]` 만 단언해 `transferIndex`→`origin` 교체를 아무 테스트도 안 잡았다(필드를 지웠는데 초록불).
  2. **여정당 1개가 흐름에서 미검증**: `RerouteRemainingPathIT` 의 계획 경로는 **환승 1개**라, 앞 제안이 뒤 제안에 자리를 내주는 장면 자체가 나오지 않았다.
- **메운 것 (A)**: 컨트롤러 테스트에 `$.proposal.origin.{legIndex,stopId,kind}` 단언 + `transferIndex`·`realtimeAddressable` **부재** 단언. 뮤테이션(origin 을 null 로 내보냄) → FAILED 확인.
- **메운 것 (B2)**: `RerouteRemainingPathIT` 에 **버스3·환승2 여정**을 시작하는 케이스 추가 — 환승 0 제안 → 환승 1 제안 요청 시 ①ACTIVE 는 1건 ②앞 행이 `replaced` ③origin 의 legIndex 가 바뀜. 뮤테이션(supersede 를 `1=0` 으로 무력화) → FAILED 확인.
- **IT 함정**: 한 사용자에 ACTIVE 여정은 하나라, 두 번째 여정을 시작하려면 앞 여정을 먼저 접어야 한다. 상태 어휘는 `ACTIVE|COMPLETED|CANCELED|EXPIRED` — `ENDED` 는 check 제약 위반이다(`journey_session_status_check`).
- 재실행: `application.journey.*` + 컨트롤러 → **968 tests, 1 failed**(기존 무관 `JourneyTransferAssessmentIT`).

### 미결 (통합 커버리지)
- **제안→수락 관통 IT 없음**: 제안 생성(실 provider)과 수락(`RerouteAcceptIT`, 제안을 손으로 심음)이 각자 논다. 둘을 잇는 시나리오는 별건.

## 2026-09-19 머지 정리 — PR-C·PR-1·stage5 전부 main

### 배포
- 머지 완료: **#214(PR-C) → #215(PR-1) → #216(stage5 1/2) → #219(stage5 2/2, 아래 함정)**. main = `a7dcbe6b`. 합쳐진 main 에서 컴파일 + 재탐색 전량 테스트 green 확인.
- **VPS 는 아직 V49**. 배포 시 V50·V51·V52 가 한 번에 적용된다(그 표는 flag off 라 사실상 비어 있어 순서 위험 없음). 세 파일 모두 git 미추적이라 **이 작업트리에서 `./gradlew bootJar`** 해야 jar 에 실린다.
- 🔴 **모바일 전달**: 제안 응답의 `transferIndex` → `origin`(legIndex·stopId·routeId·seq·kind).

### 함정
- 🔴 **`git add -A` 한 번이 추적 대상 아닌 3,066개 파일을 main 에 올렸다**(`.artifacts/` 의 16MB tar.gz 포함, 다른 작업의 계획 문서·도구 스크립트). 머지 충돌을 풀며 쓴 한 줄이었다. 되돌림 = #218(인덱스에서만 제거, 작업 트리 파일은 보존) + `.gitignore` 에 `.artifacts/`·`.tmp/` 추가. **커밋 이력의 blob 은 남아 저장소 용량은 안 줄었다** — 지우려면 filter-repo + force push 라 공유 브랜치 판단이 필요해 하지 않았다. **충돌 해결 때도 `git add <path>` 로 파일을 지목할 것**([[feedback-staged-contamination]] 이 경고하던 사고의 변종).
- **base 브랜치를 지우면 그 위에 쌓은 PR 이 닫힌다**: #216 을 `--delete-branch` 로 머지하자 base 가 사라진 #217(stage5 2/2)이 **CLOSED** 되고 재오픈도 거부됐다(`Could not open the pull request`). 같은 브랜치로 #219 를 새로 열어 머지. **스택 PR 은 아래 PR 을 머지하기 전에 위 PR 의 base 를 main 으로 먼저 바꿀 것**(닫힌 뒤에는 base 변경도 막힌다).
- **append-only 노트는 머지마다 충돌한다**(양쪽이 파일 끝에 덧붙이므로). 해결은 언제나 "양쪽 다 살리기" — 이번에 2회.

### 미결
- **개발 DB 를 쓰는 `@SpringBootTest` IT 가 브랜치 간 스키마 오염에 노출된다**: stage5 마이그레이션이 로컬 개발 DB 에 적용된 뒤, 옛 엔티티를 가진 브랜치(PR-1 등)에서 `Schema-validation: missing column [transfer_index]` 로 컨텍스트가 통째로 죽었다. 이 때문에 PR-1 의 여정 관통 테스트(B1)를 **작성했다가 폐기**(실행 증거를 못 만듦). Testcontainers 로 이관(같은 저장소의 `AbstractJourneyOutboxPostgresIT` 가 선례)하거나 전용 테스트 DB 로 가르는 것이 근본 해법 — **별건**.
- **여정 관통 테스트 재시도**: 이제 main 에 체인(PR-1)과 새 스키마(stage5)가 함께 있으므로 B1 을 main 기준으로 다시 쓰면 그냥 돈다(버스3·환승2 여정에서 후보의 두 번째 승차까지 물어보는지).

## 2026-09-19 VPS 배포 — V50·V51·V52 라이브

### 배포
- **완료. VPS 스키마 v49 → v52, api·worker 둘 다 healthy.** 이미지 `nextroute:20260919-142058-9a73dd4b`(이전 = `20260918-145151-manual`, `.env` 의 `PREVIOUS_*` 에 보존 → `./deploy.sh rollback-api|rollback-worker` 로 되돌릴 수 있다).
- 절차(실측): ①이 작업트리에서 `./gradlew bootJar` ②`unzip -l` 로 **V50·V51·V52 가 jar 안에 있는지 확인**(총 52개) ③VPS `app.jar` 를 `app.jar.bak-20260919` 로 백업 ④scp 로 교체 ⑤`DEPLOY_REVISION=9a73dd4b ./deploy.sh all`.
- **마이그레이션은 jar 안에 실려 간다**(`BOOT-INF/classes/db/migration/`). VPS 에 .sql 을 따로 올리는 절차가 아니다 — "V18+ 수동배치"의 실제 의미는 **"그 파일을 가진 트리에서 빌드해야 한다"**. 다른 클론에서 빌드하면 파일이 없어 조용히 빠진다.
- Flyway 로그 실측: `Current version 49` → `Migrating to 50 → 51 → 52` → `Successfully applied 3 migrations, now at version v52`. 배포 후 api·worker 에러 로그 **0건**.
- 스키마 확인: `reroute_proposal` 에 `origin` 만 있고 **`transfer_index` 없음**, 인덱스 = `uq_reroute_proposal_journey_active`(옛 `uq_reroute_proposal_active` 사라짐) + `ix_reroute_proposal_journey`/`ix_reroute_proposal_expiry`/pkey.
- `deploy.sh all` 은 build → api·worker 재생성 → **health gate(각 180s)** → 실패 시 이전 이미지로 자동 복구. 이번엔 둘 다 healthy 로 통과.

### 함정
- **VPS 에서 psql 을 ssh 한 줄로 부르면 따옴표가 세 겹**(로컬 zsh → ssh → docker exec sh -lc → psql)이라 `'reroute_proposal'` 같은 리터럴이 식별자로 해석돼 `column "reroute_proposal" does not exist` 가 난다. **SQL 을 파일로 써서 `scp` + `docker cp` 후 `psql -f`** 로 부르는 편이 확실하다.

### 검증
- `flyway_schema_history` 상위 4행 = 52·51·50·49 전부 `success=true`.
- `docker ps`: `nextroute-api-1`·`nextroute-worker-1` 둘 다 `(healthy)`.
- 재탐색은 여전히 flag off — 이 배포로 사용자에게 보이는 변화는 없다(스키마·코드만 준비된 상태).

## 2026-09-19 journey-reroute-nextstop PR-2 — 원점 창 + 정류장 축 목록

### 확정
- **PLAN 의 "계획 하차점 fresh search 안 함"을 좁게 읽었다**: 다시 검색하지 않는 것은 **기준선**(저장된 계획을 overlay 해서 잰다)이고, 계획 하차 **정류장 자체는 원점으로 남긴다**. 근거 = 그 자리를 빼면 ④(환승 정류장 발 재검색)와 ③(같은 정류장 다른 노선)이 **둘 다** 사라지는데, ③은 폐기가 아니라 이 작업이 **흡수**하기로 한 기능이다. 스펙(2026-09-11) 의 창 정의도 "…~ 원래 계획 하차 정류장까지"라 정류장을 포함한다.
- **계획 하차 always 는 resolver 가 아니라 공급자가 든다.** `UpcomingStopWindowResolver` 는 **중간 정류장만** 돌려준다 — 그 자리는 이미 환승 대기 원점(`waitLeg.startStopId` + `userReadyAt`)으로 공급자에 있고, 두 곳에서 만들면 같은 정류장이 목록에 두 번 나온다.
- **내 위치 = 앱이 보낸 `remainingStops`**(`journey_leg.remaining_stops`, 관측 180초 이내). 하차 순번에서 그만큼 뺀 값이 지금 지난 정류장이다. 그 값이 없거나 낡으면 **창을 아예 열지 않는다**(= 계획 하차점 하나로 도는 옛 동작). 지나간 정류장을 앞으로 올 정류장으로 착각하면 제안대로 못 내린다.
- **내 차 고르기 = 도착 정보의 `sectionOrder`**. 서버는 사용자가 탄 차량을 모른다(버스엔 지하철 같은 열차 바인딩이 없다). 그래서 정류장마다 오는 한두 대 중 `sectionOrder ∈ {currentSeq, currentSeq+1}` 인 차를 내 차로 본다. 한 번 잡으면 그 뒤 정류장부터는 **같은 `vehicleId` 만** 받는다(구간 순번은 밀리지만 차량 번호는 안 밀린다).
  - **비대칭은 의도**: 내 **앞**의 차를 잘못 잡으면 도착이 이르게 나와 자리가 버려지거나 조금 이른 시각을 말할 뿐이다. 내 **뒤**의 차를 잡으면 도착이 늦게 나와 "아직 여유 있다"가 되고 사용자가 내릴 곳을 지나친다. 그래서 `currentSeq` 미만은 절대 안 받는다.
- **도착 시각 = `dataTimestamp` + `sectionTime`**(`RealtimeArrivalCalculator`·`SingleTransferPredictor` 와 같은 규칙). `predictTime`(exps) 이 아니다 — 이 저장소는 `sectionTime1/2`(traTime)를 도착 소요로 쓰기로 이미 정해져 있다.
- **정류장당 후보 하나**. overlay 전에 **시간표 소요**로 줄을 세워(`RerouteRanking.Scheduled`) 그 자리의 최선 하나만 예측을 태운다. 화면의 축이 하차 정류장이라 어차피 한 줄만 나가고, overlay 는 대기 수만큼 예측을 부른다.
- **응답은 중첩하지 않는다.** 정류장당 후보가 하나뿐이라 후보마다 `display.alight{stopId,name,alightAt,planned}` 를 달고 앱이 그것으로 구역을 나눈다. 그룹 자료구조를 만들면 껍데기만 한 겹 는다.
- **제안 자체의 origin(저장 키)은 그대로 TRANSFER_WAIT** 이다(`RerouteProposalTxService` 가 `context.transferIndex` 로 푸는 값). 한 제안이 **여러 자리의 후보**를 담으므로 제안 단위 origin 은 "어느 환승을 구하려는 제안인가"로 남고, "어디서 내리는가"는 **후보의** `apply.origin` 이 든다. stage5 의 여정당 unique·stillCurrent 는 그대로 맞는다.
- **`apply.origin` 은 중간 하차 후보에만 실린다.** 계획 하차점 후보는 null 이고 그것이 그대로 옛 뜻(leg 경계부터 교체)이라 composer·수락 경로가 안 바뀐다. 중간 후보의 `fromLegIndex` 는 **주행 중인 leg** 이고 `origin.legIndex` 와 같다 — PR-C 가드(`origin.legIndex() == apply.fromLegIndex()`)가 요구하는 값이다.
- **원점끼리 검색을 병렬로 돌린다**(`rerouteOverlayExecutor` 재사용, size 4). 자리 하나가 검색 한 번(최대 3s)이라 순차로 돌리면 여섯 자리에서 분 단위가 된다. 풀 포화면 부르는 스레드에서 실행(자리를 잃느니 느린 편이 낫다).
- **지금 타고 있는 노선도 `same-as-current` 로 거른다.** 예전에는 갈아타려던 노선만 봤는데, 중간에 내려 **같은 버스를 다시 타는** 후보가 생길 수 있다.

### 함정
- **④의 후보 수 계약이 바뀐다**: 예전에는 한 정류장에서 최대 `max-paths`(4) 개가 후보로 나왔는데, 이제 **정류장당 1개**다. 창이 안 열리는 상황(위치 모름·실시간 없음·지하철 주행)에서는 후보가 **하나**만 나온다. 기존 테스트 3개가 이 전제를 못박고 있어 함께 고쳤다(`trimsToMaxPaths`·`withoutBaselineOnlyEarliestSurvives`·`ordersByTheStandardRanking`).
- **`max-paths` 의 뜻이 옮겨갔다**: "평가(overlay)할 경로 수"가 아니라 "**쪼개서 줄 세울** 경로 수"다. 유료 overlay 는 그중 하나에만 나간다.
- **원점 여섯 자리 = OTP 검색 여섯 번**(병렬). `OtpConcurrencyGate` 는 검색과 합산이라 재탐색 한 건이 사용자 검색 슬롯을 밀어낼 수 있다. 포화면 그 자리만 빈손이 되고 제안은 계속 나가지만, **라이브에서 gate 포화율을 보고 `max-origins` 를 조일 것**(미결).
- **`remainingStops` 는 앱이 보낸 값이다**(서버가 재판정하지 않는 계약, `JourneyProgressCommand`). 앱이 그 값을 안 보내면 이 기능 전체가 조용히 옛 동작으로 떨어진다 — 지표 `journey.reroute.origin.window{outcome=no-progress}` 가 그것을 말한다.
- **ODSAY provider 에서는 미래 출발이 먹지 않는다**(API 에 출발 시각 칸 없음). 중간 정류장 후보의 시각 근거가 약해지므로, 이 기능을 켜는 것은 provider=OTP 전제다.

### 좌표
- 신규: `application/journey/dto/RerouteOriginStop.java`, `application/journey/service/UpcomingStopWindowResolver.java`
- 변경: `RemainingRouteSearchService`(`search(..., departAt)` 오버로드 + OTP 질의 출발시각), `RemainingPathCandidateProvider`(원점 목록·자리별 검색 병렬·시간표 상위 1·miss-risk·`apply.origin`·`display.alight`), `RerouteCandidateDisplay`(`AlightStop` 추가 + 옛 생성자 유지), `JourneyRerouteProperties`(`NextStop` 블록 + validate), `JourneyRerouteMetrics`(`journey.reroute.origin.window` + 사유 `miss-risk`)
- 테스트: `UpcomingStopWindowResolverTest`(신규 10), `RemainingPathCandidateProviderTest`(15→20), `RemainingRouteSearchServiceTest`(5→7)

### 배포
- **마이그레이션 없음.** 새 설정 키는 전부 기본값이 있어 배포 파일 수정 불필요.
- 재탐색은 여전히 flag off → 프로덕션 영향 0. 켤 때 볼 지표 = `journey.reroute.origin.window{outcome}`(특히 `no-realtime`·`no-progress` 비율 = 이 기능의 커버리지)와 `candidate.filtered{reason=miss-risk}`.

### 검증
- `UpcomingStopWindowResolverTest` **10/10**(창·리드타임·계획하차 제외·실시간 없음 제외·뒤차 거부·낡은 관측·`remainingStops` 없음·지하철·PENDING·상한·off).
- `RemainingPathCandidateProviderTest` **20/20**(신규 5: 중간 정류장 원점+도달시각 검색·계획 하차점 옛 모양·miss-risk·주행 노선 거르기·정류장당 overlay 1).
- `RemainingRouteSearchServiceTest` **7/7**(신규 2: departAt 전달·지난 출발은 현재로).
- **뮤테이션 2건**: ①내 차 고르기를 `sectionOrder <= currentSeq+1` 로 넓히자 뒤차 테스트 FAILED ②시간표 상위 1 대신 검색 순서 첫 번째를 고르자 overlay 테스트 FAILED. 둘 다 되돌림.
- 전체 `application.journey.*` → **1007 tests, 1 failed** = `JourneyTransferAssessmentIT`(clean main 동일 실패, 기존 무관). `application.route.*` + `adapter.in.api.journey.*` 전부 green.
- **Postgres IT 실제 실행**: `RerouteAcceptIT` 10·`RerouteProposalStoreIT` 16·`RerouteProposalExpiryIT` 4·`JourneyRerouteProposalSchemaIT` 5 → 전부 green(저장 JSON 에 새 칸이 늘어도 왕복이 깨지지 않는지 확인).

### 미결
- **원점 수 ↔ OTP gate**: `max-origins=6` 이 라이브에서 검색 슬롯을 얼마나 먹는지 미실측. 포화율 보고 조정.
- **차량 식별**: `sectionOrder` 매칭은 근사다. `getBusPosByRtid` 로 노선 전체 위치를 한 번 받아 내 차를 먼저 확정하는 편이 정확하지만 호출이 하나 더 는다 — 커버리지 지표를 보고 판단.
- **PR-3(알림)이 붙기 전까지 이 목록은 pull 로만 보인다.** 트리거·validate·응답 3갈래는 다음 PR.

## 2026-09-19 journey-reroute-nextstop PR-3 — 알림 계약(서버가 먼저 알린다)

### 확정
- **계약이 뒤집혔다**: "제안은 사용자 요청만"(D1) → **"알림은 서버가 먼저, 경로 변경은 사용자 선택만. 자동 적용 없음."** `RerouteTriggerEvaluator` 의 "협력자가 없으니 실수로 켜질 수도 없다"는 구조적 보장은 **의도적으로 해제**했고, 대신 스위치 `journey.reroute.alert.enabled`(기본 꺼짐)가 그 자리를 맡는다.
- **발행은 방아쇠가 아니라 신규 `RerouteAlertPublisher` 가 한다.** 방아쇠의 일은 "찾아볼 만한가"까지고, "깨울 만한가"(문턱·리드타임·상한·채널)는 다른 판단이다. 한 클래스에 두면 shadow 측정 코드와 사용자를 깨우는 코드가 같은 자리에서 자란다.
- **판단 순서가 계약**: 스위치 → 여정 상태(종료·무응답 상한) → cooldown → 후보 생성 → 개선폭 문턱 → 리드타임 → 채널. **cooldown 이 후보 생성 앞**인 이유 = 어차피 안 보낼 알림 때문에 OTP·실시간·ML 을 부를 이유가 없다. **채널 0이면 저장도 안 한다** — 아무도 못 볼 제안이 여정당 하나뿐인 자리를 5분 막는다.
- **알림 TTL(5분)과 요청 TTL(2분)을 가른다**(`alert.snapshot-ttl`). 누른 사람은 화면을 보고 있지만 알림은 주머니 속 진동에서 시작한다.
- **cooldown 을 scope 별로 가른다**(`Scope.ALERT`, 5분). 방아쇠·요청 잠금은 **외부 호출**을 아끼고 알림 잠금은 **사용자의 주머니**를 아낀다 — 한 값이면 관측 주기를 조이는 일이 알림 피로를 바꾼다.
- **무응답은 Redis 가 아니라 표다**(`journey_session.reroute_ignored_count`). "여정당 2회" 상한은 TTL 로 사라지면 뜻을 잃는다. 세는 자리 셋 = 명시적 무시 · lazy 만료 · **배치 sweep(본류 — 앱을 안 열면 lazy 전이가 한 번도 안 온다)**.
- **`reroute_proposal.alerted` 를 둔 이유**: 사용자가 직접 요청한 제안에는 무응답이라는 개념이 없다(그 화면은 이미 보고 있었다). 이 칸이 없으면 버튼을 누른 사용자가 스스로 알림 상한을 깎는다. 표시는 **저장 시점이 아니라 알림 행이 실제로 생긴 뒤**(채널 0건이면 안 찍는다).
- **sweep 을 두 문장으로 갈랐다**(`lockDueBatch` → `expireByIds`). 한 문장으로 접으면 어느 여정이 몇 건이었는지 되돌려 받을 수 없다. `FOR UPDATE SKIP LOCKED` 로 잡은 채 같은 트랜잭션에서 접으므로 두 문장의 집합은 같다.
- **거절과 무시는 다른 상태다**(`REJECTED` / `DISMISSED`, V54 의 CHECK). `SUPERSEDED` 로 뭉치면 "새 제안이 밀어냈다"와 "사용자가 싫다고 했다"가 구별되지 않는데, 둘은 다음 알림 여부에 정반대로 작용한다.
- **멱등은 한 문장이 만든다**(`closeIfActive` 는 ACTIVE 일 때만 0/1행). 재전송이면 여정 상태를 **건드리지 않는다** — 무시를 두 번 세면 재전송 한 번이 상한을 통째로 먹는다. 응답은 그래도 200 + `closed:false`.
- **응답에 여정 알림 상태를 함께 싣는다**(`rerouteTerminated`·`rerouteAlertOptIn`). 규칙(수락 1회·거절+미체크 종료·무시 상한)을 앱이 다시 계산하면 두 벌이 되고, 어긋나는 날 사용자에게 거짓말을 한다.
- **수락도 알림을 끝낸다**(`RerouteAcceptTxService` 에서 `terminateReroute()`). 고른 길로 막 바꿨는데 또 바꾸라고 알리면 남은 이득보다 피로가 크다 — 스펙의 "1회 한정".
- **마이그레이션을 표마다 갈랐다**(V53 journey_session / V54 reroute_proposal). 한 파일로 두면 journey 표만 만드는 @Sql 체인(알림·텔레메트리 IT 9곳)이 `ALTER TABLE reroute_proposal` 에서 통째로 막힌다.
- **PLAN 의 "전멸 시 1회 재계산"은 넣지 않았다.** 조회 경로에 재검색을 넣으면 화면 열기가 OTP 호출이 되고, 그 자리에서 transferIndex 를 되찾으려면 원점을 역추적하는 코드가 하나 더 생긴다. 다시 찾기는 다음 방아쇠나 사용자의 "다시 찾아줘"가 한다(미결).

### 함정
- 🔴 **V53 을 한 번 돌린 뒤 쪼갰다 — 로컬 개발 DB 를 손으로 되돌려야 했다.** 알림 IT 들이 먼저 실패하는 바람에 쪼개기로 결정했는데, 그때 이미 Flyway 가 V53 을 dev DB(`nextroute-postgres-1`)에 적용한 뒤였다. 복구 = `delete from flyway_schema_history where version='53'` + 그 파일이 만든 컬럼·제약을 손으로 되돌리기(그래야 다음 부팅이 V53·V54 를 새로 적용한다). **"마이그레이션은 한 번 돌린 뒤 고치지 말 것"이 이번에도 맞았다** — 파일을 쪼갤지는 IT 를 돌리기 **전에** 정했어야 했다.
- **엔티티에 컬럼을 더하면 그 표를 만드는 @Sql 체인이 전부 깨진다**: `journey_session` 에 3칸을 더하자 알림·텔레메트리·스키마 IT 112건이 `column "reroute_alert_opt_in" ... does not exist` 로 죽었다. 재탐색과 무관한 체인들이라 "@Sql 3곳"이라는 기존 메모가 이번엔 틀렸다 — **journey 체인 9곳 + reroute 체인 3곳 = 12곳**.
- **`JourneyCheckpoint` 값을 늘리면 두 곳이 컴파일·테스트로 잡는다**: `FcmMessageFactory` 의 switch 3개(messageKey·title·body)와 "어휘가 셋"을 못박은 `JourneyTargetApproachEnqueueIT`. 후자는 개수가 아니라 **"서버가 보낼 수 없는 종류를 만들지 않는다"**(N1 하차·N3 정류장 접근)를 지키는 시험이라, 넷째를 더하며 의도를 주석으로 남겼다.
- **`FcmMessageFactoryTest` 가 messageKey 접두어를 `journey.transfer.` 로 못박고 있었다** — 재탐색 알림(`journey.reroute.suggested`)이 생기며 공통 접두어(`journey.`)로 넓혔다.
- **알림의 `scopeId` 를 0 으로 두면 안 된다**: 논리 키가 `journeyId:rev:JOURNEY:0:REROUTE_SUGGESTED` 라 같은 여정의 **두 번째 제안이 ON CONFLICT 에 삼켜진다**. proposalId 를 넣어 제안마다 다른 키가 되게 했다.
- ⚠ **`int scopeId` 에 proposalId(bigint)를 캐스팅해 넣는다.** 제안 번호가 21억을 넘으면 키가 겹친다 — 지금 규모에선 안 오지만 `journey_notification.scope_id` 의 타입을 넓히는 것이 근본 해법(미결).

### 좌표
- 신규 마이그레이션: `V53__add_reroute_alert_state.sql`(journey_session 3칸), `V54__add_reroute_proposal_alerted.sql`(alerted + status CHECK). **git 미추적**(V18+ convention)
- 신규: `application/journey/service/RerouteAlertPublisher.java`, `RerouteAlertTxService.java`, `application/journey/dto/RerouteDecision.java`, `infrastructure/adapter/in/api/journey/dto/{RejectRerouteProposalRequest,RerouteProposalDecisionResponse}.java`
- 변경: `JourneySession`(3필드+`terminateReroute`·`optInRerouteAlert`·`recordRerouteIgnored`·`isRerouteAlertAllowed`), `RerouteProposal`(`alerted`+`reject`·`dismiss`), `RerouteProposalStatus`(+REJECTED·DISMISSED), `JourneyCheckpoint`(+REROUTE_SUGGESTED), `RerouteProposalRepository`(`lockDueBatch`·`expireByIds`·`countUnansweredDue`·`closeIfActive`·`markAlerted`), `JourneySessionRepository`(`bumpRerouteIgnored`), `RerouteProposalTxService`(무응답 집계·`close`·`expireValidatedOut`), `RerouteProposalService`(`collect`/`store` 분리·`validate`·`decide`), `RerouteProposalExpiryService`(2문장 sweep + 무응답), `RerouteTriggerEvaluator`(발행 연결), `RerouteAcceptTxService`(수락=알림 종료), `JourneyNotificationEnqueuer`(`enqueueRerouteSuggested`), `FcmMessageFactory`(문구 3), `RedisRerouteCooldownAdapter`(scope 별 TTL), `RerouteCooldownPort`(+ALERT), `JourneyRerouteProperties`(`Alert` 블록+validate), `JourneyRerouteMetrics`(`journey.reroute.alert`), 컨트롤러(+reject·dismiss)
- 테스트: `RerouteAlertPublisherTest`(신규 11), `RerouteProposalServiceTest`(12→17), `RerouteProposalStoreIT`(16→23), `RerouteProposalExpiryIT`(4→6), `JourneyRerouteProposalSchemaIT`(5→7), `JourneyRerouteProposalControllerTest`(6→9), `RerouteAcceptIT`(수락=종료 단언 추가), @Sql 체인 12곳

### 배포
- 🔴 **V53·V54 VPS 수동배치 필요**(V18+ untracked convention). VPS 는 현재 **v52** — 이 트리에서 `./gradlew bootJar` 해야 jar 안에 두 파일이 실린다.
- prod 는 `ddl-auto: validate` 이고 `JourneySession` 이 새 3칸을, `RerouteProposal` 이 `alerted` 를 매핑한다 → **V53·V54 없이 올리면 앱이 안 뜬다**.
- 새 설정 키 `journey.reroute.alert.*` 는 전부 기본값이 있고 **`enabled=false`** 라 compose 수정 불필요. 재탐색 자체도 여전히 flag off → 프로덕션 동작 변화 0.
- 켤 때 순서: `journey.reroute.enabled` → `alert.enabled`. 볼 지표 = `journey.reroute.alert{outcome}`(`published` 대비 `below-threshold`·`no-lead-time`·`no-channel`·`cooldown` 비율), `unanswered`·`rejected`·`dismissed`·`opt-in`.

### 검증
- `RerouteAlertPublisherTest` **11/11**(발행·스위치 off·종료 여정·상한·opt-in 이 상한 무시·cooldown 이 검색 전 차단·문턱·리드타임·채널 0·중복·예외 삼킴).
- `RerouteProposalServiceTest` **17/17**(신규 5: 지나간 하차점 제거·전멸 시 제안 접기·옛 후보 통과·꺼져도 거절 접수·소유권).
- `RerouteProposalStoreIT` **23/23**(신규 7: 거절·opt-in·무시·멱등·여정 불일치·무응답 집계·요청 제안은 무응답 아님), `RerouteProposalExpiryIT` **6/6**(신규 2: sweep 무응답), `JourneyRerouteProposalSchemaIT` **7/7**(신규 2: 상태 어휘·알림 칸), `JourneyRerouteProposalControllerTest` **9/9**(신규 3).
- **뮤테이션 2건**: ①`isRerouteAlertAllowed` 를 항상 true 로 → publisher 상한 테스트 FAILED ②`close` 의 "이미 닫힘" 분기 삭제 → StoreIT 멱등 FAILED. 둘 다 되돌림.
- 전체 `application.journey.*` + `infrastructure.*` + `domain.journey.*` → **1493 tests, 1 failed** = `JourneyTransferAssessmentIT`(clean main 동일 실패, **기존 무관**). `application.route.*` + `NextrouteApplicationTests`(전체 컨텍스트 로드 — 신규 빈 배선 확인) green.

### 미결
- **전멸 시 재계산**(PLAN 항목): 조회 경로가 OTP 를 부르게 되는 비용과 원점 역추적 코드 때문에 뺐다. 필요해지면 PR-4 이후 별건.
- **`scope_id` 가 int** 라 proposalId 캐스팅이 들어간다(위 함정). 표 타입 확장은 별건.
- **알림 문구**: "더 빠른 길이 있어요 / 앱에서 새 경로를 확인하세요."로 고정. 발송을 켜기 **전**에 바꿔야 한다(켠 뒤 변경은 사용자 눈에 보인다).

## 2026-09-20 journey-reroute-nextstop PR-4 — 진행중 RIDE 절단 수락

### 확정
- **잘린 주행 단계는 복제도 신규도 아닌 제3의 경우**라는 PR-C 의 결론이 저장 쪽에서 `JourneyLeg.copyToRevisionTruncated(newRev, Truncation)` 로 굳었다. `rebuild` 는 `legIndex < fromLegIndex`(복제) / `>= fromLegIndex`(신규) 두 갈래였는데, 잘린 주행은 번호가 `== fromLegIndex` 라 그대로 두면 **신규 쪽으로 떨어져 진행도가 전멸**한다(= 앱 GPS 엔진 리셋). `Composed.truncatedLegIndex` 가 그 분기의 열쇠다.
- **자를 자리는 서울 노선 순번의 차이로 찾는다**(`origin.seq - boardSeq`). 스냅샷 정류장 id 는 검색 id(OTP gtfsId/ODsay), 원점은 서울 id 라 직접 못 맞댄다(PR-C "번역이 반만 된다"). 대신 **이름 대조**를 `RideTruncation.expectedStopName` 으로 함께 넘겨 합성 단계가 확인한다 — 두 정류장 목록이 어긋나면 그 자리엔 다른 정류장이 있고, 그대로 자르면 **엉뚱한 곳에서 내리라는 안내**가 된다. 대조는 공백만 무시(`"정류장 E"=="정류장E"`); 더 느슨하게 맞추면 옆 정류장까지 접힌다.
- **재확인은 fail closed(하차) / fail open(승차)** — 기존 비대칭(PLAN 2026-09-18 사용자 결정)을 수락 경로에서도 그대로 지킨다. 하차점 실시간이 없거나 막혔으면 **거절**(`no-realtime`·`arrival-blocked`), 갈아탈 첫 차 추정이 없거나 예측기가 터지면 **통과**(`boarding-unknown`). 근거: 못 내리는 것은 되돌릴 수 없고, 못 타는 것은 더 기다리면 된다.
- **수락 전용 리드타임 `next-stop.accept-min-lead-sec=30`**(제안 리드타임 90 과 별도). 제안은 "읽고 판단하고 움직일" 시간을 재지만 수락은 이미 누른 뒤라 남은 것은 문 앞으로 가는 시간뿐이다. 같은 값이면 **알림 보고 바로 누른 수락이 거절된다**.
- **전용 오류 코드 `REROUTE_ALIGHT_UNAVAILABLE`(409)**. `REROUTE_PROPOSAL_STALE` 과 가른 이유 = 앱이 할 일이 다르다. 이쪽은 제안이 낡은 게 아니라 **버스가 그 사이 더 간 것**이라 목록을 새로 받아 남은 자리를 보여 주면 된다. 여정은 트랜잭션째 되돌아가므로 제안도 ACTIVE 로 남고 다시 누를 수 있다(IT 로 고정).
- **`plannedDurationSec` 은 초 단위 실측**(`RideTruncation.rideSeconds`, 승차 `activatedAt` → 실시간 하차 시각). PR-C 함정 그대로 — draft 값을 쓰면 스냅샷의 분 단위를 되돌린 값이라 최대 ±30초가 조용히 틀어진다. IT 는 **분으로 접으면 960 이 되는 930초**를 일부러 골라 이 차이를 뮤테이션으로 가른다.
- **보존/재계산 경계**: 보존 = `progressGeometrySegmentIndex`·`progressFraction`·`progressSectionId`·`progressObservedAt`·`lastProgressId`·`activatedAt`·`state`(버스 geometry segment 는 정류장 사이 구간이라 **앞부분이 그대로 남는다** — 절단은 뒤를 잘라내는 것뿐이라 번호가 유효). 재계산 = `endStopId`/`endName`(초안에서), `plannedDurationSec`·`predictedEndAt`·`remainingStops`·`remainingDurationSeconds`(재확인 실측에서), `progressLegFraction`(정류장 수 비율로 다시). **비움** = `remainingDistanceMeters`(잘린 구간의 남은 거리는 알 수 없다 — 지어내지 않는다).
- **`BusRideLocator` 로 위치·내 차 판정을 한 자리에 모았다**(PR-2 `UpcomingStopWindowResolver` 에서 추출). 제안할 때와 수락할 때 규칙이 갈리면 **제안은 탈 수 있다고 하고 수락은 못 탄다고 하는** 어긋남이 생긴다. 내 차 비대칭(`sectionOrder ∈ {current, current+1}`, 뒤차 금지)도 여기 한 벌만 남는다.
- **지표 신설 `journey.reroute.accept.midride{outcome}`**: `applied` · `alight-passed` · `no-realtime` · `arrival-blocked` · `below-lead-time` · `not-riding` · `no-progress` · `stale-progress` · `ambiguous-stop` · `position-out-of-range` · `no-boarding-time` · `boarding-missed` · `boarding-unknown` + 합성 거절(PR-C 어휘). **사용자가 이미 고른 수락을 서버가 되돌리는 자리**라 사유별로 갈라야 손댈 곳이 보인다(`alight-passed` 많으면 리드타임, `no-realtime` 많으면 커버리지 — 정반대).

### 함정
- **재확인이 트랜잭션 안에서 외부 호출을 한다**: `journey_session` 행을 잠근 채 도착 조회(≤1.5s) + 승차 추정(≤1.5s)이 나간다. 최악 3초 동안 그 여정의 단계 전이가 막힌다. 순서를 바꿔 tx 밖에서 재확인하면 "확인한 뒤 커밋 전에 버스가 지나가는" 창이 생겨 PLAN 이 요구한 **반영 직전** 확인이 아니게 된다. 라이브에서 수락 p95 를 볼 것(미결).
- **`RerouteAcceptTxService` 의 `saveRouteOptions` 는 잘린 주행 단계를 안 건드린다**(PR-C 미결의 답): 주행 단계 draft 는 `routeOptions` 가 비어 있고(`JourneyCompiler.emitTransit`), 선택 후보는 **짝 대기 단계**(`fromLegIndex-1`, 복제 쪽)가 `select()` 로 함께 채운다. 순서도 맞다 — newLegs 는 legIndex 오름차순이라 대기가 먼저다.
- **`origin.routeId != ride.routeId` 면 거절한다**(`not-riding`). 순번은 노선 안에서만 뜻이 있어, 다른 노선의 seq 로 자를 자리를 계산하면 조용히 엉뚱한 정류장이 나온다.
- **Mockito 기본값이 NPE 로 새는 자리**: IT 에서 `SearchTimeBusQueryPort` 를 `@MockBean` 으로 두고 특정 인자만 stub 하면 나머지는 null 을 돌려준다 → `result.isOk()` NPE. `anyString()...` 로 **기본 `blocked()` 를 먼저 깔고** 특정 인자를 덮었다(그 자체가 "실시간 없으면 승차 추정은 fail open" 을 시험한다).
- **`BusQueryResult` 가 record 라 `@MockBean` 만으로는 아무 값도 안 나온다** — 위와 같은 이유로 PR-2 테스트와 같은 stub 형태를 그대로 썼다.

### 좌표
- 신규: `application/journey/service/BusRideLocator.java`(PR-2 에서 추출), `application/journey/service/RideTruncationResolver.java`
- 변경: `RerouteAcceptTxService`(`resolveTruncation`/`requireStillBoardable`/`estimateBoarding`/`truncated` + 4-arg compose 호출 + `applyRevision`·`rebuild` 시그니처), `JourneyLeg`(`copyToRevisionTruncated` + `Truncation` record), `JourneyRevisionComposer`(`RideTruncation.expectedStopName` + `nameMismatch` 대조), `UpcomingStopWindowResolver`(locator 위임, private 판정 3개 제거), `JourneyRerouteProperties`(`next-stop.accept-min-lead-sec` + validate), `JourneyRerouteMetrics`(`accept.midride`), `JourneyErrorCode`(`REROUTE_ALIGHT_UNAVAILABLE`)
- 테스트: `RideTruncationResolverTest`(신규 11), `JourneyRevisionComposerTest`(16→18: 이름 불일치·띄어쓰기), `RerouteAcceptIT`(10→12: 중간 하차 수락·지나간 정류장 롤백 + `givenProposalOf` 공통화), `UpcomingStopWindowResolverTest`(생성자 locator)

### 배포
- **마이그레이션 없음.** 새 설정 키 `journey.reroute.next-stop.accept-min-lead-sec` 는 기본값이 있어 compose 수정 불필요.
- 재탐색은 여전히 flag off(`journey.reroute.enabled=false`) → 프로덕션 동작 변화 0. 켤 때 볼 지표 = `journey.reroute.accept.midride{outcome}` 의 `applied` 대비 `alight-passed`·`no-realtime` 비율.
- **모바일 전달물**: ①`REROUTE_ALIGHT_UNAVAILABLE`(409) 를 받으면 **목록 새로고침**(제안은 아직 살아 있다) ②PLAN 의 "확인 화면(서버 요약)"은 클라 몫 — 서버는 후보의 `display.alight{stopId,name,alightAt}` 로 이미 재료를 준다.

### 검증
- `RideTruncationResolverTest` **11/11**(자리·소요·지나감 2종·실시간 없음/막힘·리드타임·수락 리드타임이 제안보다 짧음·낡은 관측·버스 아님 3종·다른 노선·승차시각 없음·진행 없음).
- `JourneyRevisionComposerTest` **18/18**, `RerouteAcceptIT` **12/12**(실제 Postgres).
- **뮤테이션 3건**: ①`copyToRevisionTruncated` → `copyToRevision` 으로 바꾸니 IT 가 `end_stop_id` 를 `ST-F`(옛 하차점)로 잡아 FAILED ②`alightSeq <= currentSeq` 가드를 지우니 `누르는 사이 지나간 정류장은 거절한다` FAILED ③`rideSeconds` 대신 draft 의 `plannedDurationSec` 을 쓰니 900 vs [920,940] FAILED. 셋 다 되돌림.
- `application.journey.*` + `application.route.*` → **1327 tests, 1 failed** = `JourneyTransferAssessmentIT`(PR-1·PR-2·PR-3 세션에서 clean main 재현 확인, **기존 무관**).
- `NextrouteApplicationTests`(전체 컨텍스트 로드 — 신규 빈 2개 배선) + `domain.journey.*` + `adapter.in.api.journey.*` + `architecture.*` → **111 tests, 0 failed**.

### 미결
- **tx 안 외부 호출 지연**(위 함정). 수락 p95 관측 후 예산 조정.
- **PLAN PR-4 의 "확인 화면"** 은 서버 산출물이 아니라 클라 UX — 모바일 HANDOFF 로 넘어간다.
- 다음 = **PR-5(③ `RouteOptionCandidateProvider` 제거)**. PR-2~4 가 전부 들어왔으므로 착수 조건 충족.
## 2026-09-20 journey-reroute-nextstop PR-5 — ③(노선 후보) 폐기

### 확정
- **지운 것 = ③의 생산 경로 전부**: `RouteOptionCandidateProvider`(494줄)·`RouteOptionEtaCalculator`(155)·출처 4종(`RerouteRouteOptionSource`/`StoredRouteOptionSource`/`UnionRouteOptionSource`/`OtpPatternRouteOptionSource`)·테스트 5개·`RerouteRouteOptionIT`·설정 블록 `journey.reroute.route-option.*`(클래스+yaml+validate 3개)·`RouteOptionApply` 하위타입·수락/합성의 ROUTE_OPTION 분기.
- **`RerouteProposalKind.ROUTE_OPTION` 은 남긴다(PLAN "정리" 의 정정).** 이 enum 은 DB 컬럼을 **읽는** 어휘고 V42 의 check 제약은 아직 그 값을 받는다 — 지우면 그 값으로 저장된 옛 행을 읽는 순간 `IllegalArgumentException` 이다. 어휘를 좁히려면 이력 행을 지우거나 고쳐 써야 하는데 그건 기록을 바꾸는 일이라 하지 않았다. **만드는 쪽을 없애면 어휘는 자연히 죽는다**(javadoc 에 "폐기됨, 새로 만들지 않는다" 명시).
- **옛 ROUTE_OPTION 행의 후보는 "모르는 봉투"로 거절된다**(`RouteOptionApply` 가 사라져 Jackson 이 `InvalidTypeIdException`). 이게 맞는 결말이다 — 사라진 뜻으로 여정을 바꾸느니 거절이 낫고, 제안은 TTL(2~5분)로 사라진다. 계약 테스트로 고정(`retiredRouteOptionTypeIsRejected`).
- **`Composed.keepsStructure()` 도 함께 사라졌다.** "구조가 안 바뀌는 수락"은 ③ 전용 개념이었고(legs 가 비는 유일한 경우), 남기면 언제나 false 인 분기가 저장 경로 세 곳(`copyAll`·`saveRouteOptions`·`saveTransfers`)에 남는다.
- **선택 노선은 이제 언제나 그 단계의 첫 후보다**(`firstOption`). `chooseRouteOption`(저장 후보 optionIndex / 동적 후보 새 행 insert)은 통째로 사라졌다 — 사용자가 고르는 것은 **경로 전체**이지 노선 하나가 아니다.
- **사다리(`RerouteCandidateProvider`)는 남긴다.** 칸이 하나뿐이라도 `priority` 는 **요금 순서**를 뜻하고, 값싼 칸이 생기면 그 앞자리에 들어가야 한다. 순서 계약 테스트는 폐기된 `ROUTE_OPTION` 을 **대역**으로 쓴다(그 뜻을 주석으로 못박음 — 서로 다른 enum 값 두 개가 필요해서다).
- **OTP 포트 2개는 지우지 않았다**(`StopPatternPort`·`RouteRideDurationPort` + 어댑터·매퍼·테스트). 소비자가 ③뿐이라 지금은 **부르는 곳이 없다**. 근거 = ①`stopPatterns` 는 national-otp 후속(baseline 의 OTP 노선 id 되찾기)이 재사용 대상으로 지목한 질의고 ②그쪽은 다른 작업 축이라 PR-5 가 임의로 걷을 자리가 아니다. javadoc 에 "지금은 부르는 곳이 없다"를 명시했다(미결).

### 함정
- 🔴 **`WithdrawalDeletionBoundaryIT` 가 main 에서 이미 7/7 깨져 있었다**(clean main stash 교차검증). 원인 = PR-3(#223)이 `JourneySession` 에 3칸·`RerouteProposal` 에 `alerted` 를 더했는데, 이 IT 의 스키마는 마이그레이션이 아니라 **ddl-auto** 가 만든다 — Hibernate 는 원시타입 필드를 **기본값 없는 not null** 로 내므로 V53 의 `default false` 가 오지 않는다. raw insert 가 `null value in column "reroute_alert_opt_in"` 로 죽는다. **이 PR 에서 고쳤다**(insert 에 4칸 추가). PR-3 세션이 `application.auth.*` 를 안 돌려 못 잡은 건이다 — **엔티티에 칸을 더하면 @Sql 체인뿐 아니라 ddl-auto IT 의 raw insert 도 본다.**
- `RerouteAcceptTxService.requireStillApplicable` 이 쓰던 `fromLegIndexOf(apply)`(타입 분기)가 사라지고 **`RerouteCandidateApply.fromLegIndex()`** 가 인터페이스 계약이 됐다. 하위타입이 하나뿐이라 분기가 무의미해졌기 때문이지만, 종류가 다시 늘면 이 메서드가 그 계약을 강제한다.
- 지표 `ride-duration-incomparable`(③ 공정성 게이트, PR4c)은 **생산자가 사라져** KNOWN_FILTER_REASONS 에서 뺐다. 목록에 남겨 두면 "0 인 계량기"가 대시보드에 영원히 남는다.

### 좌표
- 삭제(12): `service/{RouteOptionCandidateProvider,RouteOptionEtaCalculator,RerouteRouteOptionSource,StoredRouteOptionSource,UnionRouteOptionSource,OtpPatternRouteOptionSource}.java`, `test/.../service/{RouteOptionCandidateProviderTest,RouteOptionEtaCalculatorTest,StoredRouteOptionSourceTest,UnionRouteOptionSourceTest,OtpPatternRouteOptionSourceTest}.java`, `test/.../journey/RerouteRouteOptionIT.java`
- 변경(주요): `RerouteAcceptTxService`(ROUTE_OPTION 분기 3곳+`chooseRouteOption`·`copyAll`·`selectByIndex`→`firstOption`), `JourneyRevisionComposer`(compose 분기·`Reason.ROUTE_OPTION_ACCEPTED`·`keepsStructure`), `RerouteCandidateApply`(하위타입 제거 + `fromLegIndex()` 계약), `JourneyRerouteProperties`(RouteOption 블록+validate), `application.yaml`(route-option 블록), `RerouteProposalKind`(폐기 주석), `RerouteCandidateProvider`(사다리 주석), `JourneyRerouteMetrics`, ③을 현재형으로 말하던 javadoc 10여 곳
- 테스트: `RerouteCandidateContractTest`(ROUTE_OPTION 왕복 → **거절** 테스트로 교체), `RerouteProposalServiceTest`(대역 주석), `JourneyRevisionComposerTest`(16→14), `RerouteAcceptIT`(10→9, 동적 노선 수락 삭제), `RerouteProposalStoreIT`·`RerouteProposalExpiryIT`·`JourneyRerouteProposalSchemaIT`·`JourneyNotificationCancelOnEndIT` 픽스처 kind 교체, `JourneyReroutePropertiesTest`, **`WithdrawalDeletionBoundaryIT`(기존 파손 수리)**

### 배포
- **마이그레이션 없음.** 설정 키 `journey.reroute.route-option.*` 은 코드에서 사라졌다 — compose/VPS env 에 그 키를 넣어 둔 곳이 있으면 **무시된다**(Spring 은 모르는 키를 조용히 버린다). VPS compose 에는 없음(확인 필요 항목 아님).
- 재탐색은 여전히 flag off → 프로덕션 동작 변화 0. 사라진 계량기 = `journey.reroute.candidate.filtered{reason=ride-duration-incomparable}`.

### 검증
- `application.journey.*` + `application.route.*` + `domain.journey.*` → **1305 tests, 1 failed** = `JourneyTransferAssessmentIT`(clean main 동일, **기존 무관**).
- `NextrouteApplicationTests`(전체 컨텍스트 로드 — 빈 6개가 사라져도 배선이 성립하는지) + `infrastructure.*` + `architecture.*` + `application.auth.*` → **478 tests, 0 failed**(수리 전 7 fail).
- 사다리 무회귀: `RerouteProposalServiceTest` 17/17(순서·폴스루·빈손).
- 계약: `RerouteCandidateContractTest` 9/9(폐기 봉투 거절 신규 1).

### 미결
- **부르는 곳 없는 OTP 포트 2개**(`StopPatternPort`·`RouteRideDurationPort` + 어댑터·매퍼). national-otp 후속이 `stopPatterns` 를 쓰기로 되어 있어 남겼다. 그 작업이 접히면 함께 지울 것.
- `reroute_proposal.kind` 의 DB 어휘는 그대로(ROUTE_OPTION 허용). 좁히려면 이력 행 처리 정책이 먼저다.

## 2026-09-20 nextstop PR-4·PR-5 머지 + 리베이스

### 배포
- **#225(PR-4) → #226(PR-5) 순서로 main 머지 완료.** main = `233abf2b`. nextstop 8 PR(A·B·C·1~5) **전부 머지 — 코드 끝**.
- PR-5 는 fresh main 기준이라 #225 머지 뒤 **리베이스**했다(force-with-lease). 충돌 3곳, 전부 예상대로:
  1. `RerouteAcceptTxService.applyRevision` — PR-4 가 `rebuild(..., truncation, now)` 를 넣은 자리에 PR-5 가 `keepsStructure` 삼항을 지웠다. 해결 = **삼항 없이 truncation 넘기는 한 줄**.
  2. `RerouteAcceptIT` — PR-5 가 지운 `givenRouteOptionProposal` 자리. 해결 = PR-5 쪽(삭제). 딸린 `selectedRouteIdAt` 도 소비자가 사라져 함께 제거.
  3. `implementation_note.md` — 둘 다 끝에 절을 붙였다. append-only 라 **둘 다 남긴다**(PR-4 절 → PR-5 절).
- 🔴 **force-push 직후 GitHub 은 `CONFLICTING | DIRTY` 를 답한다** — mergeability 재계산 전의 값이다. 몇 초 뒤 다시 물으면 `MERGEABLE | CLEAN`. 그 값을 보고 손대면 멀쩡한 브랜치를 다시 만지게 된다.
- ⚠ **main 직접 커밋은 훅이 막는다**(CLAUDE.md 티어 규칙). 그리고 훅은 명령 **전체**를 거절하므로 `checkout -b && commit` 을 한 줄로 묶으면 브랜치 생성까지 안 돈다 — 브랜치를 먼저 따로 만들 것.

### 검증 (합본 main 기준)
- `application.journey.*` + `application.route.*` + `domain.journey.*` → **1320 tests, 1 failed** = `JourneyTransferAssessmentIT`(**기존 무관**, clean main 동일).
- 전체 컨텍스트 로드 + `infrastructure.*` + `architecture.*` + `application.auth.*` → **478 tests, 0 failed**.
- `RerouteAcceptIT` **11/11** — PR-4 의 중간 하차 2건과 PR-5 의 ③ 삭제가 한 파일에서 함께 성립함을 확인(리베이스가 맞았다는 증거).
- 머지된 main 재컴파일(main+test) 통과.

### 미결 (배포 전 남은 것)
- 🔴 **V53·V54 VPS 수동배치**(VPS=v52, prod `ddl-auto: validate` → 없으면 앱이 안 뜬다). 이 트리에서 `./gradlew bootJar` 해야 jar 안에 실린다.
- **모바일 HANDOFF**: ①`transferIndex` → `origin` 응답 계약 ②`REROUTE_ALIGHT_UNAVAILABLE`(409) = 목록 새로고침 ③중간 하차 확인 화면(서버는 `display.alight` 로 재료 제공).
- 켜는 순서: `journey.reroute.enabled` → `alert.enabled`.

## 2026-09-20 ③ 잔여 OTP 포트 2개 삭제 (PR-5 후속, C안)

### 확정
- **`StopPatternPort`·`RouteRideDurationPort` 계열을 전부 지웠다**(-1,082줄, 17파일). PR-5 가 ③을 지우면서 둘 다 **호출부 0** 이 됐다.
  - stopPattern: `StopPattern`·`StopPatternPort`·`StopPatternResult`·`OtpStopPatternAdapter`·`OtpStopPatternMapper`·`stopPatterns.graphql` + 테스트 2·fixture 1
  - rideDuration: `RideDurationResult`·`RouteRideDurationPort`·`OtpRouteRideDurationAdapter`·`OtpRouteRideDurationMapper`·`routeRideDuration.graphql` + 테스트 2·fixture 1
- **~~PR-5 의 "`stopPatterns` 는 national-otp 후속이 쓰기로 한 질의라 남긴다"~~ 취소(2026-09-20 실측)**: 그 "후속"이 가리키던 것은 **PR4c SUMMARY 안의 "baseline OTP id 되찾기(board 정류장 재조회+resolveBus)"** 이고, 그 작업의 목적은 **③의 shadow OFF**(OTP 후보를 실제 제안으로 승격)였다. ③이 폐기된 순간 그 후속도 함께 죽는다. 근거 = `stopPatterns` 를 언급하는 플랜 문서가 ③ 전용 둘(`otp-p2f-route-option-pattern`·`otp-p2f-route-option-eta`)뿐이고, **national-otp 지도 마이그레이션 플랜(PHASE-0~8)에는 한 번도 안 나온다**(grep 실측).
- **두 포트는 애초에 ③ 전용으로 태어났다**: PR-4(#193)가 후보 *집합*을 넓히려고 stopPattern 을, PR4c(#194)가 그 후보의 *우열 ETA* 를 정확히 하려고 rideDuration 을 만들었다. PR4c 는 "③ 실제 제안 ON" 의 마지막 조각이었고 nextstop A′ 결정으로 파킹(#194 닫힘)됐다.
- 되살릴 필요가 생기면 **브랜치·이력에 그대로 있다**(#193 / `feat/otp-p2f-route-ride-duration`).

### 함정
- 참조 검사에서 `rideDuration` 문자열이 **관계없는 곳에 많이 걸린다**(`RoutingLeg.rideDurationSeconds`·`TruncatedRide`·`JourneyRevisionComposer.RideTruncation.rideSeconds` 등, nextstop 자체 필드). 파일명 grep 만 보고 지우면 멀쩡한 코드를 건드린다 — **타입명(`StopPatternPort`·`RouteRideDurationPort`·`OtpStopPattern*`·`OtpRouteRideDuration*`)으로 좁혀서** 확인했고 외부 참조는 **0건**이었다.

### 좌표
- 삭제(17): `application/route/routing/{StopPattern,StopPatternPort,StopPatternResult,RideDurationResult,RouteRideDurationPort}.java`, `infrastructure/adapter/out/api/otp/{OtpStopPatternAdapter,OtpStopPatternMapper,OtpRouteRideDurationAdapter,OtpRouteRideDurationMapper}.java`, `main/resources/otp/{stopPatterns,routeRideDuration}.graphql`, 테스트 4 + `test/resources/otp/{stopPatterns-success,routeRideDuration-success}.json`
- 변경: 없음(호출부가 없어 손댈 자리가 없다).

### 배포
- **마이그레이션 없음. 설정·env 변화 없음.** 지운 GraphQL 은 앱이 시작할 때 읽는 파일 목록에 있지 않았다(각 어댑터가 자기 파일만 읽었고 그 어댑터도 함께 사라졌다).
- OTP 서버 쪽은 무관하다 — 우리가 **안 보내는 질의가 둘 늘었을** 뿐이다.

### 검증
- 컴파일(main+test) 통과. 타입 참조 grep **0건**.
- 전체 컨텍스트 로드 + `infrastructure.*` + `application.route.*` + `architecture.*` → **679 tests, 0 failed**(빈 2개가 사라져도 배선 성립).
- `application.journey.*` + `domain.journey.*` → **1040 tests, 1 failed** = `JourneyTransferAssessmentIT`(**기존 무관**).

## 2026-09-20 national-otp P7 PR-1 — provider 코드 기본값을 OTP 로

### 확정 (계약)
- `RoutingProviderProperties` 기본값 `defaultProvider=OTP`, `otpEnabled=true`. **이전까지 프로덕션 전환은 VPS compose env 주입에만 있었다** — env 가 빠지면 코드가 조용히 ODSAY 로 되돌아가는 상태였다. 코드가 전환 사실을 적게 만드는 것이 이 PR 의 전부.
- `application.yaml` 에 `routing.provider.*` 블록 신설(`${ROUTING_PROVIDER_DEFAULT_PROVIDER:OTP}` / `${ROUTING_PROVIDER_OTP_ENABLED:true}`). 기존 VPS env 이름과 같은 키라 **배포 쪽 변경 0**(env 가 그대로 이긴다).
- `routing.otp.*`(base-url/graph-version/coverage-index-path/shapes-enabled)는 yaml 로 안 끌어온다. 그래프 버전 같은 값이 코드와 compose 두 곳에 갈리면 어느 쪽이 산 값인지 알 수 없어진다.
- `otp-enabled` 의 뜻을 문서로 못박음: 전환 스위치가 아니라 **승인 게이트**(P2-B). false 면 default 가 OTP 라도 ODSAY 로 내려간다. `RoutingProviderSelector` 로직은 한 줄도 안 바꿨다.
- ODSAY 는 **롤백 통로로 보존**(사용자 결정). env 로 `default-provider=ODSAY` 만 주면 즉시 복귀.

### 함정
- **기본값을 뒤집으면 "ODSAY 를 암묵 가정하던" Spring IT 가 조용히 OTP 분기로 샌다.** `RerouteRemainingPathIT` 2케이스가 이렇게 깨졌는데, 증상이 "제안이 안 만들어진다"(Optional empty)라 provider 와 무관한 재탐색 로직 버그처럼 보인다. 이 IT 는 `OdSayApiPort` 를 MockBean 으로 세우는데 OTP 분기는 그 Mock 을 아예 안 타니 후보가 통째로 비는 것. 고침 = `@TestPropertySource` 에 `routing.provider.default-provider=ODSAY` 명시.
- 같은 이유로 단위테스트의 `new RoutingProviderProperties()` 도 전부 위험하다 — 기본값 의존을 없애고 ODSAY 를 명시하는 `odsayProps()` 헬퍼로 바꿨다. 기본값이 또 바뀌어도 테스트 뜻이 안 흔들린다.
- `OdSayApiPort` 를 MockBean 으로 쓰는 IT 3개 중 나머지 2개(`RerouteAcceptIT`, `SubwayBindingRerouteInheritanceIT`)는 provider 분기를 안 타서 무사했다. MockBean 존재 자체가 위험 신호는 아니고, **재검색/검색을 실제로 호출하는지**가 기준.

### 좌표
- `src/main/java/watoo/grd/nextroute/application/route/config/RoutingProviderProperties.java:19,22` (기본값 2개)
- `src/main/resources/application.yaml:58~66` (routing.provider 블록 신설, odsay 블록 바로 위)
- `src/test/java/watoo/grd/nextroute/application/journey/RerouteRemainingPathIT.java:64~72` (provider 고정)
- 신규 `src/test/java/watoo/grd/nextroute/application/route/config/RoutingProviderPropertiesTest.java` (기본값 계약 가드)

### 검증
- `./gradlew test` (전체): **2205 tests, 1 failed, 3 skipped**.
- 유일한 실패 = `JourneyTransferAssessmentIT.assessmentIsPersisted` — **기존 무관**. 이 PR 변경분을 stash 한 상태에서 같은 테스트를 돌려 baseline 에서도 동일 실패(`5 tests completed, 1 failed`)임을 확인했다.
- 대상 테스트 green: `RoutingProviderPropertiesTest`, `RoutingProviderSelectorTest`, `RouteSearchServiceTest`, `RemainingRouteSearchService*Test`, `RouteSearch*DeadlineIT`, `RerouteRemainingPathIT`, `RerouteAcceptIT`, `SubwayBindingRerouteInheritanceIT`.

### 배포
- 마이그레이션 없음. VPS 조치 없음 — compose 의 `ROUTING_PROVIDER_*` 가 이미 같은 값이라 재배포해도 동작 변화 0. 이 PR 이후에는 그 env 를 지워도 OTP 로 남는다(원하는 상태).

## 2026-09-20 national-otp P7 PR-2 — ODsay 폴리라인 스택 제거

### 확정 (계약)
- **지우는 건 폴리라인 스택뿐. ODSAY 라우팅 분기는 롤백 통로로 그대로 둔다**(사용자 결정). `OdsayRoutingAdapter`·`OdSayApiAdapter.searchPath`·`RoutingProvider.ODSAY`·`walkOnlyFallback(-98)`·TMAP 도보·환승 도착보강 전부 보존.
- 스택은 **닫힌 고리**였다: 검색 seed(`RoutePolylineEnricher.requestCollection`) → `odsay_route_polyline_collection_job` → worker 스케줄러(60s) → `loadLane`(ODsay 유료) → `odsay_route_polyline` 캐시 → 다시 enricher 가 읽음. **진입점이 ODSAY 검색 분기 하나뿐**이라 OTP 전환 뒤 신규 유입이 0 이었고, 프로덕션 실측도 seed 0행·PENDING job 0행이었다.
- `SearchComponent.POLYLINE` 상수 제거 = **응답 meta 계약 변화**. 검색 응답의 `meta.degraded` 목록에 `polyline` 이 다시는 안 나온다(OTP 전환 뒤로 이미 안 나오던 값). 클라는 목록을 소비만 하므로 깨지는 쪽은 없다.
- `OdSayApiPort.loadLane` 제거로 포트가 `searchPath` 단일 메서드가 됐다. `OdSayApiAdapter` 의 `RestTemplate` 의존도 같이 사라짐 — **RestTemplate 은 loadLane 전용이었다**(searchPath 는 요청별 read timeout 때문에 RestClient 를 호출마다 만든다). RestTemplate 빈 자체는 kakao/subway 어댑터가 쓰므로 유지.
- `LaneGraphicResult` 는 **남긴다** — `PathResult.laneGraphics` 가 legacy 응답 계약이고 `LegacyRouteResponseMapper` 가 채운다(항상 빈 목록). `OdSayLane` 도 검색 응답 `OdSaySubPath` 가 공유하므로 남긴다. 지운 DTO 는 lane 전용 4개(`OdSayLaneGraphic`/`OdSayLoadLaneResponse`/`OdSayLoadLaneResult`/`OdSayBoundary`)뿐.
- 버스 형상 계열(`BusRoutePolyline*`, PostGIS·서울 API 축)은 **ODsay 와 무관** — 이름만 비슷하다. 손대지 않음.

### 함정
- `git rm` 이 `OdsayRoutePolylineDataService.java` 에서 막혔다 — 이전 세션이 붙여둔 미커밋 `@Deprecated`+미사용 import 때문. 이 PR 이 파일을 통째로 지우므로 `-f` 로 **삭제에 흡수**했다(별도 커밋 불필요).
- 삭제 후 컴파일 에러가 **테스트 쪽에서만** 12개 났다. main 은 한 번에 통과 — 죽은 코드를 살아 있게 보이게 하던 건 전부 테스트였다는 뜻. 익명 `OdSayApiPort` 구현이 3곳(`RouteSearchServiceOtpWiringTest`, `RemainingRouteSearchServiceOtpTest`, `OdsayRoutingAdapterTest`)에 있어 포트 메서드를 지우면 "does not override" 로 터진다.
- `RuntimeRoleProfileTest.WORKER_COMPONENTS` 가 worker 프로필 빈 목록을 하드코딩하고 있다 — 스케줄러를 지우면 여기도 같이 지워야 한다(컴파일로 잡히긴 한다).

### 좌표
- 삭제 26파일: `application/route/service/{RoutePolylineEnricher,OdsayRoutePolylineLoadService,OdsayRoutePolylineCollectionService,OdsayRoutePolylineSlicer,OdsayMapObjParser}`, `application/route/dto/{OdsayMapObjFragment,OdsayRoutePolylineData,OdsayRoutePolylinePoint}`, `domain/route/polyline/**`(entity 4·repository 3·service 1), `infrastructure/adapter/in/api/admin/OdsayRoutePolylineAdminController`, `infrastructure/adapter/in/scheduler/OdsayRoutePolylineCollectionScheduler`, odsay lane DTO 4, 테스트 4.
- 수정: `OdSayApiPort.java`(loadLane 제거), `OdSayApiAdapter.java`(lane 블록 88줄 + RestTemplate 필드), `RouteSearchService.java`(폴리라인 단계·필드), `SearchComponent.java`(POLYLINE 상수).
- 회귀 가드: `RouteSearchServiceTest.TC_ODSAY_롤백_경로는_폴리라인_없이_도보_환승_보강만_거친다`.

### 검증
- `./gradlew test` (전체): **2161 tests, 1 failed, 2 skipped**. 실패 = `JourneyTransferAssessmentIT.assessmentIsPersisted` — **기존 무관**(PR-1 에서 baseline 확인한 그 실패).
- 테스트 총수가 2205 → 2161 로 준 것은 폴리라인 전용 테스트 4클래스(44케이스)를 지웠기 때문.
- 남은 참조 0 확인: `rg 'OdsayRoutePolyline|RoutePolylineEnricher|OdsayMapObj|loadLane|LaneGraphic'` → V55 주석 외 히트 없음.

### 배포
- **V55 VPS 수동배치 필요** (`V55__drop_odsay_route_polyline.sql`). V18+ untracked convention 이라 CI 로 안 나간다 — 누락 시 테이블만 남고 기능 영향은 없지만, 배치 전까지 정리가 안 끝난 상태다.
- ⚠ 선행 미배포분: **V53·V54 가 아직 VPS 에 없다**(journey-reroute-nextstop). V55 를 올리기 전에 번호 순서를 확인할 것.
- 프로덕션 영향 없음: 드롭 대상 3테이블은 polyline 27행 / seed 0행 / job 27행(PENDING 0)뿐이고, 읽는 코드가 이 PR 로 사라졌다.

## 2026-09-20 OTP 지하철 방향(wayCode) 복원 + 모바일 인계 문서

### 확정
- **OTP 전환 후 모바일이 지하철 실시간을 못 부르던 원인**: 검색 응답의 지하철 칸 중 `startID`/`endID`·`wayCode`·`lanes[].subwayCode` 가 전부 null 이다(`LegacyRouteResponseMapper` 가 "지하철은 좌표 기반이라 id 를 안 채운다"로 의도한 동작). 그런데 `/api/arrivals/subway` 는 **원래 좌표 기반**(`lat`·`lon` 필수, `line_id`·`wayCode` 선택)이라 **좌표만으로 부를 수 있다** — 진짜로 잃은 것은 **방향뿐**이었다.
- **방향은 feed 가 준다. 우리가 안 읽고 있었을 뿐**: KTDB 는 `direction_id` 를 안 주지만(전 노선 -1) `route.longName` 에 방향을 적는다. **VPS OTP 실측**으로 확인 — `서울2호선(본선)<내선>`, `신림선<상행>`. `missing.add(DIRECTION)` 의 "feed 에 방향/headsign 없음" 주석이 틀렸던 것이고, 이제 **읽어 낸 leg 에는 DIRECTION 을 안 붙인다**.
- **표기가 두 가지다(전수 조사로 발견)**: 꺾쇠로 덧붙이는 도시철도 59개 + **이름 자리에 방향만 있는 RAIL 2개**(`[일반]교외서울의정부` 의 longName = `상행`). 처음 구현한 꺾쇠 전용 파서는 후자를 통째로 놓쳤다 — **"전 노선으로 돌려 보라"는 지시가 아니었으면 안 잡혔다.**
- **순환선 판별은 노선 id 가 아니라 라벨이 한다**(`SubwayDirectionNormalizer.toWayCode`): 내·외선으로 말하면 그 자체가 순환선이다. id 로 가르면 `인천2호선` 이 2호선(1002)으로 둔갑해 상·하행이 내·외선 값 공간으로 나간다.
- **값 공간은 ODsay 그대로 유지**(1=상행/2=하행, 순환 0=내선/1=외선). 앱 코드가 안 바뀌고, `외선`(1)과 `상행`(1)이 겹치는 것은 읽는 쪽이 노선을 알아 `fromWayCode` 로 정확히 되돌린다(왕복 테스트로 고정).
- **덤으로 여정 쪽도 살아난다**: `JourneyCompiler.routeOptions` 가 `sub.wayCode()` 를 `JourneyRouteOptionDraft.wayCode` 로 옮기고, 그 값이 없으면 지하철 승차 예측이 `no-direction` 으로 죽는다. 이제 채워진다.
- `RoutingLeg` 에 `sourceRouteDirection`(원문 라벨) 신설. **16-arg 하위호환 생성자**를 함께 둬서 23곳 생성부를 안 건드렸다(`RideTruncation`·`Composed` 선례와 같은 방식).

### 함정
- 🔴 **fixture 가 현실과 달랐다**: `planconnection-subway.json` 의 `shortName`=`1호선`·`longName`=`-` 는 실제 feed(`서울1호선`, `서울1호선(의정부-서동탄)<상행>`)와 다르다. 그 상태로 테스트를 짜면 **색상 매핑도 방향 파싱도 통과하지 못할 값**으로 초록불을 본다. 실측값으로 갱신했다.
- **`SubwayLineColors` 에 없는 노선은 `lanes` 가 통째로 null 이다**(legacy 경계가 색이 있을 때만 만든다). 도시철도 23종은 전부 있지만 **RAIL(교외선)은 없다** → 그 구간은 앱에 노선명이 안 나간다. 문서에 적어 뒀다(미결).
- **dev DB `subway_station` 에는 2호선이 없다**(645행, prod 는 696행에 1002 51행). 로컬에서 2호선 실시간이 빈손이어도 프로덕션 문제가 아니다.

### 좌표
- 변경: `SubwayDirectionNormalizer`(`toWayCode`·`labelFrom` 신설), `RoutingLeg`(`sourceRouteDirection` + 하위호환 생성자), `OtpPlanConnectionMapper`(longName→라벨, DIRECTION 조건부), `LegacyRouteResponseMapper`(지하철 `wayCode` 채움)
- 신규 테스트: `GtfsRailDirectionCoverageTest`(4) + fixture `otp/gtfs-rail-routes.json`(**VPS OTP 실측 61 노선**)
- 변경 테스트: `SubwayDirectionNormalizerTest`(9→13), `OtpPlanConnectionMapperTest`(3→5), `LegacyRouteResponseMapperTest`(+7), fixture `planconnection-subway.json` 실측값 갱신
- 문서: `docs/plan/national-otp-map-migration/handoffs/SUBWAY-REALTIME.md`(모바일 인계)

### 배포
- **마이그레이션·설정 없음.** 검색 응답에 지하철 `wayCode` 가 다시 채워지는 것이 유일한 변화다(없던 칸이 생기는 것이라 옛 앱도 안 깨진다).

### 검증
- `GtfsRailDirectionCoverageTest` **4/4** — feed 전 노선(61)에 대해 ①방향 해석 ②wayCode 변환 ③노선별 왕복 ④도시철도 표시색. 방향 없는 노선은 `DIRECTIONLESS` 화이트리스트(서울6호선)로만 허용.
- **뮤테이션 2건**: ①`labelFrom` 을 꺾쇠 전용으로 되돌리니 커버리지 테스트가 **RAIL 2개를 정확히 지목**하며 FAILED ②legacy 경계에서 `wayCode = null` 로 두니 `LegacyRouteResponseMapperTest` 4건 FAILED. 둘 다 되돌림.
- 전체: `application.route.*` + `application.subway.*` + `infrastructure.*` + `application.journey.*` + `architecture.*` + 컨텍스트 로드 → **1791 tests, 1 failed** = `JourneyTransferAssessmentIT`(**기존 무관**, clean main 동일).

### 미결
- 교외선(RAIL)은 표시색이 없어 `lanes` 가 비어 나간다. 색을 넣을지, legacy 경계가 색 없이도 `lanes` 를 만들지는 별건.
- 버스 `longName` 에도 방향이 있는지 미확인(2,676 노선). 버스는 원천에도 `wayCode` 가 없어 지금 쓸 데가 없다.
## 2026-09-20 nextstop 모바일 HANDOFF 작성

### 확정
- `docs/plan/journey-reroute-nextstop/HANDOFF.md` 신설. 8 PR 에 흩어져 있던 "모바일 전달물"을 한 장으로 모았다 — 그전까지는 PR 본문과 이 노트에만 있어서 **모바일에 그대로 건넬 문서가 없었다**.
- 담은 것 8절: ①깨지는 변경(`transferIndex`→`origin`, 요청 DTO 는 그대로) ②후보 모양(`display.alight` 축, 정류장당 1개, `walkingSec` 의미 확장) ③거절/무시 엔드포인트(멱등, 응답 3필드) ④수락 오류표(신규 `REROUTE_ALIGHT_UNAVAILABLE` vs 기존 STALE 의 차이 = "버스가 더 갔다" vs "제안이 낡았다") ⑤push data 페이로드 실물(`scopeId=proposalId`, deepLink) ⑥**`remainingStops` 의존**(안 보내면 기능 절반이 조용히 죽는다) ⑦확인 화면 재료 ⑧켜는 순서.
- **필드·경로는 코드에서 직접 뽑았다**(추측 금지): `RerouteProposalResponse.ProposalBody`·`RerouteCandidateSummary`·`RerouteCandidateDisplay.AlightStop`·`RejectRerouteProposalRequest`·`RerouteProposalDecisionResponse`·컨트롤러 4개 경로·`FcmMessageFactory.data()`·`JourneyNotificationEnqueuer.enqueueRerouteSuggested`. 진행 보고 경로는 `PUT /api/journeys/{journeyId}/progress`(`JourneyController:177`) 로 확인.
- **앱 배포가 플래그 ON 보다 먼저**라고 문서에 못박았다 — `origin` 을 못 읽는 옛 앱이 남아 있는 동안 켜면 제안 화면이 깨진다.

### 좌표
- 신규: `docs/plan/journey-reroute-nextstop/HANDOFF.md`

## 2026-09-20 VPS 배포 — V53·V54·V55 + 재탐색 알림 ON

### 배포
- **완료. 스키마 v52 → v55, api·worker 둘 다 healthy, 에러 로그 0.** 이미지 `nextroute:20260920-162800-6570fa29`(이전 = `20260919-142058-9a73dd4b`). 백업 = `app.jar.bak-20260920` · `compose.yaml.bak-20260920`.
- 적용된 마이그레이션: **V53**(journey_session 알림 3칸) · **V54**(reroute_proposal.alerted + status CHECK) · **V55**(odsay_route_polyline 제거, P7 PR-2).
- compose 변경 = `x-app-environment` 앵커에 **`JOURNEY_REROUTE_ALERT_ENABLED: "true"`** 한 줄. api·worker 가 함께 상속한다. 편집은 **VPS 인플레이스**(compose 는 git 이 아니고 로컬 repo 와 drift 가 있다 — 덮으면 프로덕션이 깨진다).
- 기동 확인: `형상 마킹 ACTIVE`(coveredModes=[subway,bus], degraded=1533) · `FCM 초기화 완료` · `JourneyNotificationRelayLoop started` · `Started NextrouteApplication` ×2.

### 확정 (실측으로 뒤집힌 전제)
- 🔴 **"재탐색은 flag off 라 프로덕션 영향 0" 은 틀렸다.** `journey.reroute.enabled` 의 yaml 기본값이 **2026-08-25 커밋 `8961bed1`("feat: add test notification api")에서 `false` → `true`** 로 바뀌었고 VPS 에 override env 가 없다. 즉 그 뒤의 모든 배포에서 **재탐색 기능은 켜져 있었다**. 지금까지 아무 일도 안 일어난 이유는 플래그가 아니라 **앱이 그 엔드포인트를 안 불렀기 때문**이다(`reroute_proposal` 0행).
  - 이 문장을 노트·PR 여러 곳에 "영향 0" 근거로 반복해 적었다 — **근거가 코드 기본값(false)이었고 yaml(true)을 안 봤다.** 앞으로 플래그 실효값은 **yaml → 그리고 컨테이너 env** 순으로 확인할 것.
- 🔴 **발송 경로는 이미 살아 있었다.** `JOURNEY_NOTIFICATION_RELAY_ENABLED=false` 는 compose 의 **api 블록에만** 있고, relay 는 **worker 프로필 전용**이라 worker 는 yaml 기본값(true)으로 돌고 있었다. worker 는 `SENDER=fcm` + 인증서 마운트 상태. 그래서 **이번에 켠 `alert.enabled` 하나로 실제 푸시가 나간다**.
- 프로덕션 규모(배포 시점): users 84 · journeys 73 · **active 0** · **user_push_token 1** · reroute_proposal 0. 도달 범위가 작아 알림을 켜는 위험이 낮았다.
- 지하철 실시간 노선 표(`subway_station`)는 prod 696행(1002 51행 포함), **dev 645행(2호선 없음)** — 로컬에서 2호선이 빈손인 것은 프로덕션 문제가 아니다.

### 함정
- **144MB jar 의 scp 가 에이전트 권한에서 막힌다.** 사용자가 터미널에서 직접 올린 뒤 이어서 진행했다. 배포 절차를 자동화할 때 이 단계가 사람 손을 탄다는 것을 전제로 둘 것.
- `deploy.sh all` 은 build → api·worker 재생성 → **health gate(각 180s)** → 실패 시 이전 이미지 자동 복구. 이번엔 둘 다 통과.

### 검증
- `flyway_schema_history` 상위 4행 = 55·54·53·52 전부 `success=true`.
- `docker ps` = api·worker 모두 `(healthy)`, 새 이미지 태그 확인.
- 배포 후 로그 `ERROR|Exception` = api **0건**, worker **0건**.
- worker env 반영 확인: `JOURNEY_REROUTE_ALERT_ENABLED=true`, `JOURNEY_NOTIFICATION_SENDER=fcm`.

### 미결
- **이제 앱 차례다.** 서버는 제안을 만들고 push 도 보내지만, 앱이 `origin` 계약(`transferIndex` 삭제)과 409 `REROUTE_ALIGHT_UNAVAILABLE`, `remainingStops` 전송을 처리해야 기능이 사용자에게 닿는다 — `docs/plan/journey-reroute-nextstop/HANDOFF.md`.
- **켠 뒤 볼 지표**: `journey.reroute.alert{outcome}`(`published` 대비 `no-channel`·`below-threshold`·`cooldown`), `journey.reroute.origin.window{outcome}`(`no-progress` 비율 = 앱이 `remainingStops` 를 보내는지), `journey.reroute.accept.midride{outcome}`.
- **알림 문구**는 `"더 빠른 길이 있어요 / 앱에서 새 경로를 확인하세요."` 로 라이브가 됐다. 이제 바꾸면 사용자 눈에 보인다.
- api 블록의 `JOURNEY_NOTIFICATION_RELAY_ENABLED=false` 는 남겨 뒀다(relay 가 worker 전용이라 무해). 정리는 별건.

## 2026-09-20 지하철 실시간 전 노선 커버리지 — 조사 실측 (백로그 등록, 착수 전)

### 확정
- **목표(사용자)**: 최종적으로 **수도권 모든 지하철 노선에 실시간 정보 제공**. 지금은 조사만 끝냈고 착수 전. 백로그 = `docs/plan/subway-realtime-full-coverage/BACKLOG.md`.
- 현행 소스 = 서울시 `realtimeStationArrival` 하나. 실제로 **19개 노선**이 들어온다(1001~1009, 1032 GTX-A, 1063 경의중앙, 1065 공항철도, 1067 경춘, 1075 수인분당, 1077 신분당, 1081 경강, 1092 우이신설, 1093 서해, 1094 신림). "1~9호선만"이 아니다.
- 실시간 미커버 = **노선 5개 98역**: 인천1(30)·인천2(27)·김포골드(10)·의정부경전철(16)·용인에버라인(15). 공통점은 서울시가 데이터를 받아오지 않는 운영사.
- 19개 노선 안에서 도착정보가 한 번도 안 온 역 = 5개(1호선 광명·서동탄, 경의중앙 운천·임진강, 경춘 광운대).
- 외부 API 조사 결론: **운영기관을 가로지르는 공식 실시간 오픈API는 없다.** 코레일 열차운행정보=과거 데이터(1일 전~3개월), 인천광역시 도착정보=버스 전용, 인천교통공사=실시간 *로그* 파일만, KRIC 오픈API 60종=정적(시간표/혼잡도/공기질), ODsay=실시간 없음. 단 **KRIC 철도통합정보시스템(station.kric.go.kr)은 수도권+지방 4대도시 실시간을 화면으로 이미 통합**해 뿌린다 — 데이터는 있는데 API가 없다.

### 함정
- **서울시 API 문서(`data.seoul.go.kr` OA-12764)의 "서울시 이외의 역구간은 미제공"은 실제와 다르다.** 수집 데이터에 신창·천안·춘천·문산·광교·연천·소요산 도착정보가 전부 쌓여 있다. 문서 문구를 근거로 "서울 밖은 안 된다"고 판단하면 오진한다 — 실측(`subway_arrival_raw`)이 먼저다.
- **실시간 갭보다 검색 갭이 더 크다(별개 축).** P1 bbox 필터(west 126.5/east 127.4)의 "경계 밖 정류장을 지나는 trip 전체 제외" 규칙 때문에 OTP graph 에서 노선 끝이 잘렸다: **공항철도 14→8역(인천공항1·2터미널·운서·영종·청라 없음 — 즉 지금 길찾기로 인천공항을 못 간다)**, 경강선 12→**0**(여주가 bbox 밖이라 노선 통째), 1호선 102→79(천안·신창), 경춘 25→14(춘천), 경의중앙 57→47(문산 이북). 외부 API 없이 bbox 조정+graph 재빌드로 고칠 수 있는 영역.

### 좌표
- 현행 수집: `SeoulSubwayApiAdapter:123`(`/realtimeStationArrival/ALL`), `:159`(`/realtimePosition` — 이쪽은 호선명 필요, `SubwayLineIdMapper.toLineName`).
- 라벨 재료(이미 있음): `OtpLegCoverageResolver` 의 `REALTIME_CAPABLE`/`STATIC_SCHEDULE`.
- 재현 쿼리·GraphQL 명령은 BACKLOG.md §8.

### 미결
- 착수 순서 제안 = ①검색 갭(bbox/graph) ②시간표 기반 정적 라벨로 미커버 노선 메우기 ③KRIC 스크래핑 스파이크 또는 운영기관 제휴. **사용자 결정 대기.**
- bbox 를 넓히면 graph 크기·heap·빌드시간이 는다(P1 capacity-report 기준 재산정 필요). 인천공항만 필요하면 west 126.5→126.4 정도의 최소 확장으로 될지 먼저 측정할 것.

## 2026-09-20 탑승 대기가 프론트에 안 내려가는 건 — 조사 + 승차추정 miss 사유 계측 (S)

### 확정 (조사 결과, 실측)
- **예측 모델 배선은 정상이다.** 프로덕션에서 여정 74 가 실제로 쓴 값으로 `/api/transfer/predict` 직접 호출: 앵커 +3분 → `source=REALTIME status=AVAILABLE waitSeconds=235`, 앵커 **+15분 → `source=MODEL status=AVAILABLE waitSeconds=270 modelVersion=lgbm_2026-06-12_to_2026-08-06_corrected_20260816T060405Z`**. 이 호출로 ml-serve `/predict` 카운터(role=api)가 올라가는 것까지 확인. 스펙도 맞다 — 모델 `route_categories` 146개에 `100100053`·`100100061` 포함, `ML_PREDICTOR_ENABLED=true`.
- **끊긴 자리는 여정 평가기다.** ml-serve `/predict` 는 **worker role 24시간 0건**. 평가기가 낸 예측 3건 전부 `journey_transfer_prediction_total{source="none"}`. 평가기 자체는 돈다(`claimed=3`, `duration{outcome=evaluated}=3`, `provider_slot{result=acquired}=3`, `failures=0`).
- **그래서 프론트에 null 이 간다.** `evaluator.enabled=true` 면 조회 경로는 계산하지 않고 저장된 값만 읽는다(`JourneySnapshotEtaComposer:132` → `StoredJourneyEvaluationReader.boardingArrival`). 저장이 비면 `CurrentLegArrival.unknown()` → `eta.currentLeg` 전부 null. DB 실측: `journey_leg.predicted_end_at` 이 WAIT_BUS 89행 중 3행(마지막 2026-09-08), WAIT_SUBWAY 0행.
- 여정 74 의 `transfer_connection`: `status=UNKNOWN source=NONE next_bus_arrival_at=NULL`, `user_ready_at=08:18:01Z`, `calculated_at=08:02:31Z` → 앵커까지 930초라 20분 창 안, 즉 `REALTIME_THEN_MODEL` 모드였는데도 모델 호출이 없었다.

### 함정
- **`source=none` 하나로는 원인을 못 가린다.** `TransferArrival.Status`(LIMITED / NO_VEHICLE / BLOCKED / STOP_MAPPING_FAILED / UNSUPPORTED_ROUTE …)가 메트릭 라벨에도, `transfer_connection` 컬럼에도, 로그에도 안 남아 있었다. 막혀서 못 물어본 것·물어봤는데 탈 차가 없던 것·애초에 정류장이 안 풀려 안 물어본 것은 **고칠 곳이 서로 다른데** 관측상 전부 같은 값이었다. 이번 PR 이 그 구멍을 메운다.
- 같은 입력을 지금 부르면 성공한다 — 즉 코드가 틀린 게 아니라 **평가기 조건에서만** 실패한다. 남은 후보 둘: ①평가기 예산 `predictDeadlineMs=1500`(검색 2500 보다 짧다), 워커가 16:28 재시작 후 17:02 첫 여정이라 콜드 경로였을 수 있음(지금 재보면 콜드 0.25s/웜 0.012s) ②그 순간 `NO_VEHICLE`.

### 좌표
- 신규 메트릭 `journey.transfer.boarding-miss{mode,reason}` — `JourneyEvaluationMetrics.recordBoardingMiss`.
- `BusBoardingTimeEstimator` — 예측 결과에 시각이 없으면 `reason=<status 소문자>` 로 세고 stopId/routeId/seq/status/source 를 INFO 한 줄. 물어보기 전 종료는 `no_anchor`·`no_scope`.
- `SubwayBoardingTimeEstimator` — `no_anchor`·`no_scope`·`no_way_code`·`no_arrival_rows`(조회가 비어 옴)·`no_boardable_train`(조회는 됐는데 앵커 이후 열차 없음).
- 읽는 법(PromQL): `sum by (mode,reason) (increase(journey_transfer_boarding_miss_total[1h]))`.

### 검증
- `./gradlew test`: **2181 tests, 1 failed, 2 skipped**. 실패 = `JourneyTransferAssessmentIT.assessmentIsPersisted` — **기존 무관**(P7 PR-1 때 baseline 확인한 그 실패).
- 대상: `BoardingTimeEstimatorTest`(버스 4사유 + 성공 시 0 + 지하철 3사유), `TransferTargetArrivalPredictorTest` 40건 green.

### 미결
- 위 기존 실패 IT 는 사실 같은 계열이다: 평가기가 켜져 있으면 조회 경로가 계산을 안 하는데, 그 IT 는 조회가 계산하던 시절 계약을 검사한다. 이번 스코프 밖 — 고치려면 IT 가 `journey.navigation.evaluator.enabled=false` 를 명시하거나 계약 자체를 다시 정해야 한다.
- 원인 확정은 **다음 여정 1건**이면 난다. 배포 후 `journey_transfer_boarding_miss_total` 의 reason 을 보고 ①예산이면 `predictDeadlineMs` 상향 ②`no_vehicle` 이면 정상(그 시각 그 노선에 차가 없던 것) ③`no_scope`/`stop_mapping_failed` 면 id 해석 문제로 간다.

## 2026-09-20 VPS 배포 — P7(#230·#231) + 승차추정 miss 계측(#235) 라이브

### 배포
- **완료. 이미지 `nextroute:20260920-173303-27cab2bf`**(이전 = `20260920-162800-6570fa29`, `.env` `PREVIOUS_*` 에 보존 → `./deploy.sh rollback-api|rollback-worker`). api·worker 둘 다 healthy, 기동 후 ERROR 로그 0건.
- 절차: 이 트리에서 `./gradlew bootJar` → jar 검사(마이그레이션 56개, V53·V54·V55 포함, 폴리라인 스택 클래스 0개, `journey.transfer.boarding-miss` 문자열 존재) → VPS `app.jar` 백업(`app.jar.bak-20260920-pre-p7metric`) → scp(md5 대조 b46dc650…) → `DEPLOY_REVISION=27cab2bf ./deploy.sh all`.
- **마이그레이션은 이번 배포에서 돌 것이 없었다.** VPS 는 이미 v55 였다 — 16:27 에 다른 세션이 올린 jar 이 (공유 작업트리에 있던) V53·V54·V55 를 함께 싣고 갔기 때문. 즉 **한동안 "테이블은 지워졌는데 코드는 그 테이블을 읽던" 상태**였다. 실해는 없었다(provider=OTP 라 폴리라인 경로를 안 타고, 수집 스케줄러 오류 로그도 0건). 이번 배포로 코드가 따라잡았다.
- 스모크: 검색 시청→강남 `HTTP 200 t=1.59s`, `meta.outcome=full degraded=[]`. OTP provider 정상.

### 함정 (이번 배포에서 실측으로 잡힌 것)
- **재시작 직후 첫 예측은 예산에 걸린다.** 배포 직후 같은 환승예측을 4번 연속 호출: 1회차 `status=LIMITED`(모델 호출 전 예산 소진) → 이후 `MODEL AVAILABLE` `t=0.187s → 0.024s → 0.036s`. 콜드 1회만 비싸고 그 다음부터 싸다.
- 이것이 [[2026-09-20 탑승 대기]] 조사에서 남겨둔 후보 ①(평가기 예산 `predictDeadlineMs=1500`)을 강하게 지지한다. 여정 74 는 **워커 16:28 재시작 → 17:02 첫 여정**이었고, 그 첫 평가가 콜드였다. 검색 예산(2500ms)에서도 콜드 1회차가 잘렸으니 1500ms 는 더 잘 잘린다.
- **확정은 아니다** — 다음 여정에서 `journey_transfer_boarding_miss_total{reason="limited"}` 가 실제로 오르는지 봐야 한다. 오르면 예산 상향 또는 워밍업(기동 후 1회 사전 호출)으로 간다.

### 검증
- `docker ps`: api·worker `(healthy)`, 이미지 `20260920-173303-27cab2bf`.
- `flyway_schema_history` 상위 = 55·54·53 전부 success(이번 배포에서 신규 적용 0건).
- 신규 메트릭은 아직 시계열 없음 — Micrometer 카운터는 첫 증가 때 등록된다. 여정 1건 지나야 보인다.

## 2026-09-20 계약 되돌림 — 검색 응답이 버스 도착예측을 직접 싣는다

### 확정 (계약 변경)
- **2026-09-09 의 "검색은 정적 드롭인, 실시간·예측은 프론트가 별도 API" 계약을 사용자가 취소했다.** ODsay 시절처럼 **서버가 예측을 응답에 한 번에 실어 내린다.** 이전 계약 문서(`docs/plan/otp-search-static-seoul-id/`)는 이력으로만 남는다.
- `RouteSearchService.runOtpSearch` 가 매핑 후 **ODSAY 분기와 같은 `TransferArrivalEnricher`** 를 탄다. 새로 만들지 않았다 — 두 분기가 다른 코드로 예측하면 같은 버스에 다른 값이 나온다.
- **`withRealtime` 플래그는 지킨다.** `search()`(공개 길찾기)만 보강하고 `searchWithoutRealtime()`(알림 STATIC, `RouteSearchTravelTimeEstimator:49`)은 그대로 정적이다.
- **버스 전용**(`trafficType==2`). 지하철 도착예측 모델은 없다 — 없는 값을 지어내지 않는다.
- **순서는 그대로.** enricher 는 값만 채운다. 취소된 것은 "예측을 싣지 마라"까지이고, **"서버가 경로를 골라 주지 마라"(재정렬·강등·MISSED 숨김 금지)는 그대로 유효**하다.
- **전체 검색 예산 3000 → 4500ms**(`route.search.deadline-ms`, `RouteSearchDeadlineProperties.deadlineMs`). 근거: OTP 호출 실측 0.9~2.0s + 보강 상한 1500ms. 3000 이면 보강이 상시로 잘려 `transferArrivals` 가 빈 채 `meta.degraded=[bus_realtime]` 만 남는다 — 값을 실으라는 계약을 못 지킨다.
- **모바일 직접호출 HANDOFF 는 폐기**(사용자 결정). `docs/plan/transfer-predict-mobile/HANDOFF.md` 삭제 — 통로가 둘이면 모바일이 어느 쪽을 따를지 갈린다. **`/api/transfer/predict` 엔드포인트 자체는 남긴다** — 여정 평가기·재탐색이 같은 `PredictTransferUseCase` 를 쓰므로 지우면 그쪽이 죽는다.

### 함정
- **enricher 를 mock 으로만 세워 둔 테스트가 조용히 깨진다.** OTP 경로가 보강 단계를 타기 시작하면 `mock(TransferArrivalEnricher.class)` 이 null 을 돌려주고, 그 null 이 `withMeta()` 에서 NPE 로 터진다(`RouteSearchServiceTest.TC_OTP선택_permit있으면...`). 고침 = 보강기를 **받은 결과를 그대로 돌려주도록** stub. 이 함정은 "보강 단계를 하나 더 붙일 때마다" 되풀이된다.
- enricher 가 요구하는 입력은 OTP 매핑이 **이미** 채우고 있었다(`SubPathResult.startLocalStationID`, `LaneResult.busLocalBlID`/`busNo` — `TransferArrivalEnricher:308,318`). 그래서 배선은 한 줄이었지 새 해석 코드가 필요하지 않았다. 9/9 에 id 를 채워 둔 작업이 그대로 재료가 됐다.

### 좌표
- `src/main/java/watoo/grd/nextroute/application/route/service/RouteSearchService.java` — `runSearch` 가 `withRealtime`·`searchStartedAt` 를 `runOtpSearch` 로 넘기고, 매핑 뒤 `stage(ctx, SearchComponent.BUS_REALTIME, ...)` 추가. javadoc 의 "실시간 보강은 타지 않는다" 문구 정정.
- `src/main/resources/application.yaml` `route.search.deadline-ms` + `RouteSearchDeadlineProperties.deadlineMs` = 4500.
- 계약 테스트: `RouteSearchServiceOtpWiringTest`(실시간 켬 → 보강 호출 / 끔 → 미호출 / 보강 빈손이어도 200·순서 유지), `RouteSearchDeadlinePropertiesTest`(예산이 OTP+보강을 담는지).

### 검증
- `./gradlew test`: **2185 tests, 1 failed, 2 skipped**. 실패 = `JourneyTransferAssessmentIT.assessmentIsPersisted` — **기존 무관**(PR #230 에서 baseline 확인).

### 배포
- 마이그레이션 없음. 배포 후 실측 3종 필요: ①잠실역 8호선→청계천 `paths[2]` 303번 구간의 `transferArrivals` non-null ②검색 지연 before(0.88s)/after ③`meta.degraded` 에 `bus_realtime` 이 상시로 오르는지(오르면 예산 재조정) + 검색 1건당 `ws.bus.go.kr` 호출 수가 상한(12) 안인지.

## 2026-09-20 VPS 배포 — 검색 응답 도착예측 라이브 (#238)

### 배포
- **완료. 이미지 `nextroute:20260920-180917-bf756257`**(이전 `20260920-173303-27cab2bf` 은 `.env` `PREVIOUS_*` → `./deploy.sh rollback-api|rollback-worker`). api·worker healthy, 기동 후 ERROR 로그 0건. 마이그레이션 없음.
- 절차: `./gradlew bootJar` → jar 안 `deadline-ms: ${ROUTE_SEARCH_DEADLINE_MS:4500}` 확인 → `app.jar.bak-20260920-pre-transfer-arrival` 백업 → scp(md5 b31dc518…) → `DEPLOY_REVISION=bf756257 ./deploy.sh all`.

### 검증 (잠실역 8호선 → 청계천, 프로덕션 실측)
- **`transferArrivals` 가 채워진다.** 환승 2번 경로에서 두 구간이 서로 다른 근거로 답했다:
  - 303번(6분 뒤 승차) → `source=REALTIME status=AVAILABLE waitSeconds=123 vehicleId=107017143`
  - 271번(32분 뒤 승차) → `source=MODEL status=AVAILABLE waitSeconds=124 modelVersion=lgbm_2026-06-12_to_2026-08-06_corrected_20260816T060405Z`
  - **실시간이 못 보는 먼 환승을 모델이 받는다**는 설계가 응답에서 그대로 보인다.
- **지연**: 배포 전 0.76/0.87/0.91s → 배포 후 10회 연속 **0.88~1.16s (중앙값 ~0.95s)**. 보강이 붙었는데도 +0.1s 안팎.
  - 단 배포 직후 표본에 **3.54s 1회**가 섞였다(콜드). 이후 10회는 전부 1.2s 이내.
- `meta.degraded` = 10회 모두 **빈 배열**. 예산 4500ms 상향이 유효했다(3000 이었으면 콜드 표본이 잘렸다).
- 검색 1건당 외부 호출: 10분간 `ws.bus.go.kr{role=api}` **8.3회** — 같은 OD 반복이라 15초 캐시·dedupe 가 대부분 흡수했다. 상한(12/검색) 근처도 안 간다.

### 함정
- **"보강 상한 1500ms = 지연 +1.5초"가 아니다.** 상한은 cap 이고 실제 비용은 버스 도착 API 평균 63ms + ML 100ms + wave 병렬(동시 8)이다. 실측 증가분은 ~0.1s. 예산을 정할 때 cap 을 비용으로 읽으면 과하게 잡게 된다.

## OTP 재탐색 IT (branch test/otp-reroute-it, 2026-09-27)

### 확정
- IT 2개로 나눔: `RerouteRemainingPathOtpLiveIT`(실 OTP, 행복 경로 1개) + `RerouteRemainingPathOtpIT`(MockWebServer, 출발시각·500·GraphQL errors·gate 포화). 실 서버로는 요청 body 를 꺼낼 수 없고 죽일 수도 없어서다
- 계획 하차점 원점의 OTP `when` = `transfer_connection.user_ready_at` (RemainingPathCandidateProvider#origins). ODSAY 에는 출발시각 칸이 없어 이 계약은 OTP IT 로만 검증 가능

### 함정
- `@MockBean OtpRoutingAdapter` 불가 ← `RoutingProviderSelector` 생성자가 부팅 때 `port.provider()` 호출, mock 은 null → `EnumMap.put(null)` NPE 로 컨텍스트 사망 / 가드: OTP 는 MockWebServer 로 대체
- `@MockBean OtpConcurrencyGate` 기본 반환 = `Optional.empty()` = **포화** ← Mockito 가 Optional 을 비워 준다 / 가드: setUp 에서 permit stub 필수
- 롯데백화점→고속터미널은 graph 가 **143번만** 줌(3 itinerary 전부, trip 만 다름). 계획 경로의 갈아탈 노선을 143 으로 두면 same-as-current 필터로 후보 전멸 / 가드: 계획 노선은 가짜 721
- OTP id 가 서울 id 로 안 풀려도 에러 없음 ← `OtpSeoulIdentityResolver` 가 bus_stop/bus_route 존재검증 실패 시 empty → 후보 조용히 "예측 없음" / 가드: live IT 단언을 "예측이 서울 routeId 로 불렸다"까지 내림
- live IT 시드 id(101000041·121000020·100100022)는 graph `g4e098383` 실측값. graph 재빌드 시 깨질 수 있음(의도된 감지)

### 좌표
- 원점 departAt: `RemainingPathCandidateProvider.java` origins() — 계획 하차점 = userReadyAt
- OTP 요청 body `when`: `OtpRoutingAdapter.java` requestBody() — Asia/Seoul OffsetDateTime
- 서울 id 해석: `OtpSeoulIdentityResolver.java` resolveBus()

### 검증
- `./gradlew compileTestJava` exit=0 (경고=@MockBean deprecation, 기존 무관)
- 기준선: `RerouteRemainingPathIT` 4/4 실패 — `Connection to localhost:5432 refused` (로컬 Postgres 미기동, 기존 무관·환경)
- `./gradlew test --tests RerouteRemainingPathIT --tests RerouteRemainingPathOtpIT` → 4/4 + 4/4 통과 (로컬 Postgres 기동 후. 앞의 5432 거부는 해소)
- 뮤테이션: `RemainingRouteSearchService.loadOtp` 의 departureAt 을 `now` 로 고정 → 출발시각 테스트 실패(`[지금이 아니다] -0.129804S`), 나머지 3개 통과. 원복 확인(git diff 없음)
- `RerouteRemainingPathOtpLiveIT` 터널 없이 실행 → skipped=1 (@EnabledIf 정상)

### 함정 (추가)
- `localhost:18080` 은 로컬 OTP 가 아니라 **VPS 운영 OTP 로 가는 SSH 터널**이다 ← VPS `nextroute-otp-1` 이 `127.0.0.1:18080` 에만 바인딩. 터널이 닫히면 live IT 는 조용히 skip / 가드: 돌릴 때 `ssh -N -L 18080:127.0.0.1:18080 vps` 로 명시적으로 연다. live IT 는 **운영 OTP 에 읽기 질의**를 보낸다는 점을 알고 돌릴 것
- 실호출(터널 경유 VPS 운영 OTP): `RerouteRemainingPathOtpLiveIT` 1/1 통과, 1.46s. 운영 OTP 에 경로 질의 1건
- 뮤테이션: `OtpSeoulIdentityResolver.resolveBus` 가 empty 반환 → live IT 실패 `Wanted but not invoked ... "100100022" ... zero interactions` (노린 "조용한 예측 누락" 그대로). 원복 확인
- ~~시드를 빼면 live IT 가 실패한다~~ 취소: 로컬 DB 에 실 정적표가 있다(bus_stop 12,981 / bus_route 729, 143번·두 정류장 포함). 시드는 `on conflict do nothing` 이라 이 DB 에선 아무것도 안 넣고, 빈 DB(CI 등)에서만 효과가 있다

### 함정 (추가 2)
- live IT 가 터널이 열려 있어도 skip ← `@EnabledIf` 가드의 JDK HttpClient 가 기본으로 h2c 업그레이드를 붙이고, OTP 가 그 POST 를 받다가 멈춤(curl `--http2` 도 status=000 타임아웃) / 가드: `HttpClient.Version.HTTP_1_1` 고정. 2026-09-17 `JdkClientHttpRequestFactory` POST 멈춤(PR #204)과 같은 계열일 가능성 — 미검증

## 지하철 위치 수집기 "16/16 노선 실패" (branch fix/subway-position-no-trains, 2026-09-29)

### 확정
- 원인은 호출 한도가 아니다. 서울 위치 API 는 **"데이터 없음"(INFO-200)을 errorMessage 없이 최상위 봉투**로 준다: `{"status":500,"code":"INFO-200","message":"해당하는 데이터가 없습니다.",...}`. 코드는 `errorMessage.code` 만 읽어 `code=null` → `isSuccess=false` → `ApiCallBlocker` 가 그 노선을 **자정까지** 차단했다
- 열차 없는 노선은 매일 생긴다: 막차 뒤(00:0x~00:5x)와 첫차 전(수집 시작 04:30). 그래서 매일 전 노선이 05시 전후로 막혀 수집기가 하루 종일 죽어 있었다. 9/28·9/29 VPS 로그로 같은 패턴 확인(9/29: 00:35~00:53 5개, 04:30:03 10개, 05:11 1092)
- 운영 키 자체는 정상: 2026-09-29 VPS 에서 worker 키로 2호선 호출 → `INFO-000`, 47편성
- 수정: INFO-200 = `SubwayPositionFetchResult.noTrains()`(COMPLETE, 0행, 차단 없음). 추적기는 "안 보임"을 출발로 읽지 않으므로 빈 COMPLETE 는 사건 0건으로 끝난다. 최상위 code/message 도 읽어서 한도 초과(ERROR-337)가 로그에 코드째 남는다
- 로그: 차단 중이라 안 부른 노선(`isBlocked()`)은 수집기 요약의 "실패"로 세지 않는다. 차단은 걸릴 때 `[ApiBlocker] BLOCKED` 로 한 번 남는다. 9/29 하루 3,230줄이던 `16/16 노선 실패` 가 사라진다

### 함정
- 9/21 의 "한도 초과"와 이번 증상이 로그상 똑같이 `code=null` 로 보였다 ← 두 응답 모두 최상위 봉투라서 / 가드: `SubwayPositionResponse.code()` 가 최상위도 읽음 + 테스트 `topLevelErrorCodeIsRead`
- 도착정보 응답(`SubwayApiResponse.isSuccess`)도 같은 errorMessage 전용 판정이다. 도착 쪽은 차단을 걸지 않아 피해가 없어 이번 범위에서 뺐다(미결)

### 좌표
- 판정: `SubwayPositionResponse.java` code()/isNoData()
- 분기: `SeoulSubwayApiAdapter.java` getRealtimePosition() — isNoData 가 isSuccess 보다 먼저
- 요약 로그: `RealtimeSubwayPositionCollector.java` collect()

### 미결
- 진짜 오류(5xx 등 일시 장애)도 여전히 자정까지 차단된다. 한 번의 일시 오류로 그 노선 하루가 죽는 정책은 그대로다 — 별건 판단 필요
- `SubwayApiResponse`(도착정보) 최상위 봉투 미처리

### 배포
- worker 코드 변경. VPS 배포 필요(마이그레이션 없음). 배포 전까지 매일 05시 전후로 전 노선 차단이 되풀이된다

### 검증
- RED 확인: 어댑터 테스트 3개 실패(`expected COMPLETE but was FAILED`, 두 번째 호출 `BLOCKED`, `expected "ERROR-337" but was null`), 수집기 테스트 2개 실패(차단 노선을 실패로 셈, `2/2`)
- GREEN: `SeoulSubwayApiAdapterPositionTest` 5/5, `RealtimeSubwayPositionCollectorTest` 3/3
- 지하철 단위 스위트 177개 통과. 같은 실행의 IT 82개 실패는 기존 무관(환경): 로컬 Postgres `Connection refused` + Docker 미기동 `Could not find a valid Docker environment`. 모두 컨텍스트/컨테이너 기동 단계 실패, 단언 실패 0

## 재탐색 후보 경로 조회 + 하차 좌표 (#259, branch feat/reroute-candidate-route, 2026-10-06)

### 확정
- 탑승 구간은 `ride` 칸 분리(b). path 앞 합성(a)은 path 가 수락 원천과 달라져 기각(사용자 결정)
- `rideSec` 대신 `alightAt` — GET 은 제안 생성 뒤 불려 초 단위 값은 이미 낡음(사용자 승인 계약)
- `path` 는 저장된 `RemainingPathApply.path` 를 가공 없이 반환. 타입이 검색 `paths[]` 원소와 같은 `PathResult` 라 모양이 자동으로 같다
- 후보 읽기·stale 판정을 `RerouteCandidateReader` 로 추출해 수락·조회가 공유. 조회만 status≠ACTIVE·여정 비활성을 추가로 STALE 처리(수락은 status 를 CAS 로 본다)
- 조회는 validate-on-read(지나간 하차점) 안 함 — 목록이 맡고 수락은 `REROUTE_ALIGHT_UNAVAILABLE` 로 막음
- 좌표 출처 = `Origin.waypoints().origin()`(검색 출발점과 같은 값). 계획 하차점=대기 leg 시작, 중간 하차=`RerouteOriginStop.x/y`
- 선택항목3(능동 제안 테스트 완화) 서버 변경 없음, 앱 개발 빌드가 요청 진입점 유지

### 함정
- ride 의 routeName 을 대기 leg 에서만 찾으면 안 됨 ← 주행 leg 에도 `selectedRouteOptionId` 가 들어간다(`RerouteAcceptTxService.select`) / 주행 leg 값 그대로 사용
- 클론에서 IT 가 `password authentication failed for user "${POSTGRES_USER}"` 로 전멸 ← `env/` 는 `.example` 이 추적되는 실제 디렉터리라 `ln -s .../env env` 가 안 먹음 / 무시 대상 파일(`env/db.env` 등)을 개별 링크

### 좌표
- 조회: `RerouteCandidateRouteQueryService.java` get()/ride()/stopsUntil()
- 공용: `RerouteCandidateReader.java` read()/isStale()
- 좌표 주입: `RemainingPathCandidateProvider.java` toCandidate()
- API: `JourneyRerouteProposalController.java` candidateRoute()

### 배포
- 마이그레이션 없음. api·worker 재빌드만
- 저장 JSON(`reroute_proposal.candidates`)에 `alight.x/y` 추가 — 커스텀 Jackson 설정 없음(Spring Boot 기본 FAIL_ON_UNKNOWN_PROPERTIES=false)이라 배포 중 옛 이미지가 새 행 읽어도 무시
- 모바일 인계: `docs/plan/reroute-candidate-route/HANDOFF.md`

### 검증
- `./gradlew compileJava compileTestJava` 통과
- 단위: `RerouteCandidateRouteQueryServiceTest` 15/15, `RerouteCandidateContractTest` 11/11(신규 2), `RemainingPathCandidateProviderTest` 21/21, `JourneyRerouteProposalControllerTest` 13/13(신규 4)
- IT(로컬 postgis 컨테이너): `RerouteAcceptIT` 14/14(신규 3: 같은 원천·ride·STALE)
- 회귀: journey 패키지 전체 1156개 중 실패 1 = `JourneyTransferAssessmentIT` "환승이 있는 여정을 조회하면 판정이 저장되고…" — **기존 무관**(변경 stash 한 main 상태에서도 동일 실패)

## 2026-10-07 경기 버스 형상·정류장 GBIS 전면 교체 (L, docs/plan/gyeonggi-gbis-routes)

### 확정
- 운영 전국 그래프 형상(shaped zip sha 62a8fb2d) vs GBIS `getBusRouteLineListv2` 887노선: 50m 내 ≥95% 3% / ≥85% 62% / ≥60% 27% / <60% 7%. 서울 bbox(9/17) 형상과 등급 884/887 동일 → 전국 그래프도 같은 pfaedle 결과.
- 정류장 표본 138노선: 순서 완전 동일 8%, 집합 Jaccard 중앙 0.92, <0.5 16%.
- **GBIS 정류장 목록은 통과 지점을 함께 준다 — 이름이 `…(경유)` 로 끝나고 mobileNo 공백**(G7426·M6410·G1690 확인: IC·JC·대교 북단 등). 이것만 제외하면 실제 정차. 서울 쪽 정류장(신사역(중) 등)은 mobileNo 공백이어도 정차 → mobileNo 로 거르면 안 됨.
- GBIS stationId 9자리 = 우리 stop_id `BS_TAGO_GGB<9>` (서울·인천 정류장도 같은 규칙으로 들어있음) → id 교체 없이 실시간 그대로.
- 일부 노선은 형상은 있는데 정류장 목록이 resultCode 4(결과 없음), 예 M7111(229000102) → 형상만 교체, 정류장 유지.
- 운영 OTP 는 `compose.yaml` + override `/root/apps/observability/otp/compose.otp-national.yaml`(graph 마운트·GC 로그) 두 파일로 뜬다 → 배포 시 둘 다 graphVersion 경로 교체(9/30 절차, docs/plan/national-otp-shapes/PLAN.md Phase 6).

### 함정
- 왕복 선 투영 후보를 "인접 선분 묶음" 으로 고르면 회차점 근처에서 갈 때·올 때가 한 묶음으로 합쳐져 귀로 정류장이 출발 쪽에 붙는다 ← 회차점에서 두 통과가 연속 선분 / 가드: 후보를 measure 50m 창 안 최근접으로 고름(test_return_leg_stations_project_on_return_leg).
- id 가 안 맞을 때 좌표 300m 폴백이 "반경 안 아무 정류장" 을 고르면 구간이 짧게 잘림 ← 점수에 거리 없음 / 가드: 점수 = (공통 정류장 수, -끝점 거리합, -길이차) (test_coordinate_fallback_prefers_nearest_station_over_any_within_radius).
- 이전 비교에서 `_U/_D` 접미사 노선을 `rid[-9:]` 로 잘라 누락 → 정규식 `(\d{9})(_[UD])?$` 로 9자리 추출.

### 좌표
- tools/transit-routing-benchmark/runner/fetch_gbis_routes.py — 캐시 수집(resultCode 0/4 는 재호출 안 함, flock)
- tools/transit-routing-benchmark/runner/apply_gbis_routes.py — `choose_span`(trip→GBIS 구간), `monotone_measures`(DP 단조 투영), `synthesize_times`(LCS 앵커+거리 보간), `run`(zip 재작성)
- tools/transit-routing-benchmark/runner/build_otp_graph.sh — `--from-shaped-zip`, `--gbis DIR`(step 2b), 출력 `*-shaped-gbis.gtfs.zip`(원본 zip 보존)

### 검증
- `python3 -m unittest runner/test_apply_gbis_routes.py` → Ran 10 tests OK.
- 부분 캐시(1,594노선) 시험 실행: 3m14s, peak 7.0GB. rewritten 48,913 / shapeOnly 1,877 / 구간 실패 56. 정류장-형상 잔차 p50 8.8 / p90 17.2 / p99 25.1m. 최대 12.8km 는 shapeOnly(옛 정류장이 개편된 GBIS 선에서 멂) — GBIS 정류장 쪽 200m 초과 0건.

### 함정 (전량 실행 후 추가)
- **비교 도구 버그로 초기 수치가 과장됐다(정정)**: 스크래치 compare.py 의 격자 최근접 탐색이 링을 넓힐 때 가운데 칸 최솟값을 버려 거리를 키웠다. 고친 뒤 기존 pfaedle 형상 vs GBIS(887노선): 50m 내 ≥95% **67%** / ≥85% 18% / ≥60% 9% / <60% 6% (처음 보고 3/62/27/7 은 틀림). 교체 후 형상: ≥95% 96%.
- 순환 노선을 GTFS 와 GBIS 가 다른 정류장에서 시작하면 첫·끝 id 가 GBIS 의 이웃 두 정류장에 맞아 구간이 정류장 2개짜리가 된다(216000110, 649m) ← 끝점 id 만으로 구간 선택 / 가드: 구간이 공통 정류장 절반도 못 덮고 trip 이 왕복이면 GBIS 전체 순환(`loopRotated`, 264 trip).
- 왕복 판정을 trip 이 쓰는 shape 로 하면 짧은 회차 trip(정류장 3개)이 54정류장 순환 전체로 늘어난다 ← 같은 왕복 shape 를 공유 / 가드: trip 자신의 첫·끝 정류장 300m 이내만 왕복 + 새 구간 길이가 옛 shape_dist 의 1/2.5~2.5배(+1km) 밖이면 정류장 유지·형상만 교체(85 trip).
- 순환에서 같은 정류장이 두 번 나오면 공통 정류장 수를 중복으로 세어 구간이 옛 trip 끝을 넘어간다 → 넘어간 정류장이 전부 마지막 시각으로 뭉침(끝 4정류장 동일 시각 478 trip) / 가드: 공통 수는 서로 다른 id 만 + 옛 첫·끝 정류장이 새 목록 중간에 맞으면 고정점에서 제외.
- 시각 고정점을 id 만으로 잡으면 다른 통과(왕복의 반대편)에 맞은 정류장이 75초에 14km 를 가게 만든다(경기 hop >108km/h 38,115·0초 6,269) / 가드: 고정점은 앞 고정점에서 오는 속도·끝까지 가는 속도 모두 ≤25m/s, trip 전체 평균 >25m/s 면 형상만 교체. 결과 >108km/h 271(옛 피드 6,426), 0초 0.

### 검증 (전량, 최종 코드)
- `python3 -m unittest runner/test_apply_gbis_routes.py` → Ran 16 tests OK.
- GBIS 수집: 3,045노선 line 3,045 ok / stations 2,725 ok, 320 resultCode 4(정류장 없음 → 형상만 교체), error 0. 호출 약 5,050.
- apply: 87,235 경기 trip → 정류장+형상 교체 84,091 / 형상만 3,077 / 무변경 67(투영 구간 0). 정류장 추가 1,008, 좌표 이동 1,093. 정류장-형상 잔차 p50 8.5 / p90 16.6 / p99 24.4 / max 139m. 형상만 교체 중 옛 정류장이 150m 넘게 떨어진 노선 44개(GBIS 정류장 목록 없음 — OTP 가 ShapeGeometryTooFar 로 직선 처리).
- 경기 외: stop_times 1,302만 행·shapes 1,741만 행 해시 동일, routes/agency/calendar/transfers 바이트 동일. 시각 역행 0. validate_gtfs.py error_count 0.

### 배포
- 마이그레이션 없음, 앱 이미지 재빌드 없음(형상 설정은 compose env).
- ✅ VPS `/srv/nextroute/otp/national-nojeju-202503-cal20260729_20261130-otp278-shaped-gbis-g71dca926c27c/` 에 graph.obj(sha 4b55ecb1…, 912,570,783 B)·coverage-index.json(sha 638411c6…) 배치, 양쪽 sha 일치 확인(2026-10-07 05:36).
- ~~⏳ compose 치환·재생성은 에이전트 권한에서 막혀 사용자 실행 대기~~ 사용자 권한 허용 후 2026-10-07 12:56 실행. 치환 대상: `compose.yaml` 4곳 + `/root/apps/observability/otp/compose.otp-national.yaml` 1곳(옛 graphVersion `...-shaped-g035004114e7b`). OTP 는 두 파일로, api·worker 는 compose.yaml 만으로 재생성(.env 이미지 = 현재 실행 이미지 확인함).
- 로컬 그래프 빌드가 머신 메모리 경합(다른 작업·시뮬레이터)으로 스왑 → 1h24m(평소 11분). 빌드 전 메모리 확인.
---

## 2026-10-07 regional-bus-route-catalog (#267) — 경기·TAGO 노선 정류장 표 + TAGO 노선 단위 도시코드

플랜 = `docs/plan/regional-bus-route-catalog/{PLAN,SUMMARY}.md`. 브랜치 `feat/tago-route-city-mapping`(fresh main 493af781, 스크래치 clone 에서 작업).

### 확정
- TAGO `getRouteNoList?cityCode=` 를 `routeNo` 없이 부르면 도시 노선 전체. 138개 도시 → 21,393노선, **도시 간 중복 0** → routeId → cityCode 는 함수. 양양군 0건.
- **경기 노선도 TAGO 목록에 `GGB` 로 있다(2,158, 31개 시)** → 노선 목록을 OTP 에서 가져올 필요 없음. 경기 정류장은 경기 API 로(경기 실시간과 같은 순번 체계). 표의 경기 `route_id` 는 접두사 뗀 9자리.
- 폐선 정리 기준 = "이번 노선 목록에 없는가". ~~"loaded_at < 실행 시작"~~ 취소 — 0건·실패 노선의 옛 값까지 지워진다(플랜 초안의 실패율 1% 조건도 함께 폐기). 목록은 한 번이라도 실패하면 실행 전체를 멈추므로 정리는 온전한 목록일 때만 돈다.
- 도시코드 조회 = 노선 표 → 없으면 `TagoCityCodes`(접두사) 폴백. 표가 비어도(V56 미배치 포함) 지금과 같은 동작. `TagoCityCodes` 는 안정화 뒤 별건 삭제.
- 정류장만 보는 자리(`BusRealtimeStopIds`, 노선 모름)는 "그 접두사의 실시간을 물을 수 있나"만 본다 = 표 접두사 ∪ 접두사 표. 실제 호출은 노선으로 도시를 찾는다.
- 원천 어댑터는 `ApiCallBlocker` 를 건드리지 않는다 — 노선정보 서비스의 미등록·한도 초과가 도착 조회를 막으면 안 된다.

### 함정
- TAGO 노선 id 가 숫자만이 아니다: `BSB5201002F00`(영문) 등 OTP 에도 9개. `BusArrivalQueryService.TAGO_ID`(`[\d-]`)·`OtpSeoulIdentityResolver.TAGO_BUS_ROUTE` 가 이걸 조용히 버려 부산 9개 노선 실시간이 빠지고 있었다 ← 정규식 `[\dA-Z-]` 로 넓힘(서울·경기 id 는 숫자뿐이라 안 겹침). 정류장 id 는 실측상 숫자뿐이라 그대로.
- 기존 접두사 표의 `ADB`(2도시)·`YDB`(3도시)·`DJB`(대전/계룡)·`WJB`(원주/횡성)는 다도시 — 두 번째 도시 노선은 틀린 cityCode 로 호출돼 빈 결과였을 가능성(미검증, 배포 후 실호출 확인 항목).
- 처음 보는 접두사 `CCB`·`ISB` — 접두사 표에도 미확정 목록에도 없었다.
- `BusRealtimeStopIds` 를 static 유틸에서 빈으로 바꿈 → 유일 호출자 `JourneyNavigationGeometryService` 생성자 인자 +1(시험 1곳 갱신).
- `OtpSeoulIdentityResolver` 생성자 인자 +1 → 시험 3곳(`OtpSeoulIdentityResolverTest`, `LegacyRouteResponseMapperTest`, `RouteResponseMapperTest`) 갱신. 시험용 대역 `testsupport/InMemoryRegionalBusRouteStopStore.prefixTableOnlyLookup()`.

### 좌표
- 적재: `application/regionalbus/service/RegionalBusCatalogLoadService.java`
- 원천: `infrastructure/adapter/out/api/regionalbus/RegionalBusRouteSourceAdapter.java`
- 저장: `infrastructure/adapter/out/persistence/regionalbus/JdbcRegionalBusRouteStopStore.java`
- 조회: `application/route/mapping/TagoCityCodeLookup.java`
- 스케줄러: `infrastructure/adapter/in/scheduler/RegionalBusCatalogScheduler.java`(worker, `REGIONAL_BUS_CATALOG_ENABLED`, 매월 1일 03:30 KST)

### 미결
- TAGO 경유 가상점 판별(`waypoint` null). #264 TAGO `arrprevstationcnt` 실측 후.
- 적재 소요 실측(예상: 약 2.15만 호출, 호출당 약 0.94초 직렬 → 병렬 3 이면 약 2시간).

### 배포
- **V56 VPS 수동배치 필요**(V18+ untracked convention). 운영은 v55.
- 순서: V56 → 이미지(api·worker) → worker env `REGIONAL_BUS_CATALOG_ENABLED=true` → 부팅 시 표가 비어 있어 1회 적재(별도 스레드) → 완료 로그 `[RegionalBusCatalog] routes=… loaded=…`.
- api 는 적재를 안 하므로 6시간 주기 갱신으로 반영(즉시 원하면 api 재시작). worker 는 적재 직후 갱신.
- 확인: TSB 정류장 도착 실호출, ADB·YDB 두 번째 도시 노선 실호출, 부산 `BSB5201002F00` 실호출.

### 검증
- 대상 시험: `RegionalBusCatalogLoadServiceTest` 7/7, `RegionalBusRouteSourceAdapterTest` 9/9, `JdbcRegionalBusRouteStopStoreIT` 5/5(Testcontainers postgres:17, 실제 V56 실행), `TagoCityCodeLookupTest` 6/6, `BusArrivalQueryServiceTest` 17/17(신규 2), `OtpSeoulIdentityResolverTest` 19/19(신규 2), `JourneyNavigationGeometryServiceTest`·`LegacyRouteResponseMapperTest`·`RouteResponseMapperTest` 통과
- 전체 `./gradlew build`: 2,305건 중 실패 11 — **전부 기존 무관**. 같은 4개 클래스(`JourneyEvalReadPathIT`·`JourneyEvaluationIT`·`JourneyTransferAssessmentIT`·`BusAlertWakeupBurstIT`)를 main(493af781)에서 같은 환경으로 돌려도 똑같이 11건 실패.
- 실행 환경(함정): 스크래치 clone 에는 gitignore 대상 `env/*.env` 가 없어 컨텍스트 IT 가 DB 접속에서 전부 죽는다(259건). 공유 로컬 DB·Redis 를 건드리지 않으려고 일회용 컨테이너를 띄웠다 — postgis/postgis:17-3.5(55432) 에 로컬 개발 DB 의 `--schema-only` + `flyway_schema_history` 만 복원(빈 DB 에 V1 부터 재생 불가), redis:7(56379), 기본값 없는 env(`GONG_API`·`KAKAO_REST_API_KEY`·`SEOUL_*`)는 더미. `env/*.env` 를 통째로 source 하면 `fcm.env` 가 FCM 을 켜 `/secrets/...` 자격증명 부재로 부팅이 죽는다 — DB·Redis 변수만 넣을 것.
## 재탐색 주기 보드 PR-1 — 보드 저장 모델 + 병합 규칙 (#264, branch feat/reroute-periodic-board, 2026-10-07)

### 확정
- 보드 = 개정본당 ACTIVE `reroute_proposal` 한 행을 제자리 갱신. 봉투 v2 `{version:2, slots}`, 사건 기반 경로는 v1 쓰기 그대로(`slots` 는 NON_NULL 로 빠져 v1 행 모양 불변)
- 읽기는 판 분기: `isReadable()`(v1|v2) + `visibleCandidates()`(v1 전체 / v2 VISIBLE 슬롯). v2 를 "현재 판"으로 올리면 플래그 off 에서도 v1 행이 전부 "없음"이 된다(리뷰 B4)
- 보드 저장 시 `base_command_version` 을 현재 값으로 다시 찍는다 — 안 하면 구간 전이 한 번 뒤 수락이 영구 409(리뷰 B2, IT 로 고정)
- 저장 순서 세션 FOR UPDATE → 제안(수락과 같음). `stillCurrent` = ACTIVE·commandVersion·revision·currentLegIndex 일치
- 병합 규칙: 문턱 120/180/+60·대기, 같은 지문=숫자 갱신+id 유지, 다른 지문=+60 이상만 교체(아니면 기존 그대로), 숨김 즉시, 재표시 +30, 60초 미만·passed 제거, 언급 없는 자리=유지
- 근거(realtimeOnly) 집계는 PR-3. 그 전엔 부르는 쪽이 false → 180초(보수)
- 보드 설정은 `journey.reroute.board.*` 전용 키. 기존 키 값 불변(리뷰 M12)

### 함정
- `@Sql` 로 마이그레이션을 직접 나열하는 IT 3개(`RerouteProposalStoreIT`·`RerouteProposalExpiryIT`·`JourneyRerouteProposalSchemaIT`)는 새 마이그레이션을 수동 추가해야 한다 ← 엔티티에 칼럼 매핑 추가 시 `column ... does not exist`
- `WithdrawalDeletionBoundaryIT` 는 ddl-auto 스키마라 원시타입 칼럼이 default 없는 not null ← raw insert 에 `board_version` 손으로 채움(V53 관례). PR-2 에서 journey_session 칼럼을 엔티티에 매핑하면 같은 처리 필요
- 로컬 DB 마이그레이션 순서: V57 이 #268 의 V56 보다 먼저 로컬에 적용되면 나중에 V56 이 out-of-order 로 막힌다 ← IT 실행 동안만 #268 의 V56 파일을 작업트리에 untracked 로 둠(커밋 제외). 로컬 DB 는 이제 V56(#268 내용)·V57 적용 상태
- #268 의 provider 코드는 `GG`/`TAGO` (PLAN 의 GYEONGGI 아님) — PR-4 에서 맞출 것

### 좌표
- 병합: `RerouteBoardMerger.merge`
- 저장: `RerouteBoardService.write` / `RerouteProposalRepository.insertBoard`(ON CONFLICT 부분 unique)·`updateBoard`(board_version CAS)·`findStatusById`
- 판 분기: `RerouteCandidateEnvelope.visibleCandidates`, `RerouteCandidateReader.read`, `RerouteProposalTxService.toView`

### 배포
- **V57 VPS 배치 필요(jar 포함 확인). 순서 #268(V56) → 이 PR(V57).** #268 보다 먼저 머지·배포 금지
- 플래그 `JOURNEY_REROUTE_BOARD_ENABLED` 기본 false. PR-1 은 호출부가 없어 동작 변화 없음

### 검증
- `./gradlew compileJava compileTestJava` 통과
- `RerouteBoardMergerTest` 23/23, `RerouteCandidateContractTest` +3(v1 모양 불변·v1 읽힘·v2 VISIBLE 만)
- `RerouteAcceptIT` 20/20(+6: 제자리 갱신·전이 후 수락 200·stale 버림·v1 대체·숨김 자리 선택 불가·수락 후 늦은 갱신 버림)
- 전체 `./gradlew test`: 2306 중 실패 2 = `JourneyTransferAssessmentIT`·`BusAlertWakeupBurstIT` — **기존 무관**(clean main 493af781 클론에서 동일 실패 확인)

## 재탐색 주기 보드 PR-2 — 갱신 스케줄러 + 시점 신호 (#264, branch feat/reroute-board-refresh, 2026-10-07)

### 확정
- **V58 추가(PLAN 에 없던 것)**: `journey_session.reroute_refresh_claimed_until`. V57 의 `reroute_refresh_at` 하나로는 "선점 lease"와 "다음 예정"을 가를 수 없다(둘 다 미래 시각). 선점 중 신호가 예정을 당기면 다른 워커가 같은 여정을 다시 선점해 검색을 두 번 돈다 → 선점은 claimed_until 로만, 선점 중 신호는 `reroute_refresh_dirty` 로만
- 마무리 CAS: `claimed_until = :lease` 일 때만, dirty 면 now+30s 아니면 now+60s. 갱신이 터져도 finally 로 마무리
- 신호 자리: 진행 보고(remainingStops 감소, 첫 보고는 시드), 구간 전이(`JourneyCommandService`, 상태기계 아님), 여정 시작(+60s, 이미 있으면 유지), 수락(accepted_at + 즉시), 고정 열차 역 통과(`SubwayRingState.advancedFrom`), 위험 하락(보드 모드 방아쇠 → `requestUrgent` 최소간격 우회, alertPublisher 호출 안 함)
- 보드 모드 사용자 요청: 적격성 통과 후 v1 제안 대신 보드 동기 갱신 + findActive
- 후보 원천은 임시로 기존 공급자(다음 환승 기준). 근거 false(180s), 대기 증가 0. 문턱 미만 숨김·환승 없음·걷기/대기 기점은 PR-3
- 지하철 진행 보고에도 남은 역 수를 받는다(결정 3-가) — 서버는 원래 막지 않았고 문서 계약만 바꿈
- 전용 실행기 `rerouteBoardRefreshExecutor`(permits 3, queue=batch), 평가기 슬롯 비공유. 스케줄러·실행기 모두 worker + 보드 플래그 조건부 빈

### 함정
- native `CASE`/`LEAST` 안의 파라미터가 타입 없이 text 로 추론 → `column ... is of type timestamp with time zone but expression is of type text` ← 모든 파라미터에 `CAST(... AS timestamptz|boolean|integer)`
- 신호가 트랜잭션 밖(방아쇠 평가기·링 갱신)에서 불리면 `@Modifying` 이 "No EntityManager with actual transaction" ← 신호 메서드 `@Transactional(REQUIRED)`. REQUIRES_NEW 금지: 수락·명령은 이미 세션 행을 잠근 트랜잭션이라 같은 행을 새 트랜잭션으로 쓰면 자기 잠금에 걸린다
- 신호는 예외를 삼키므로(사용자 경로 보호) 쿼리 오류가 조용히 묻힌다 — 이번 두 함정도 IT 단언이 아니었으면 몰랐다. 신호 SQL 은 IT 로만 검증 가능

### 좌표
- 선점·마무리·신호 SQL: `JourneySessionRepository.claimRerouteRefreshBatch / finishRerouteRefresh / requestRerouteRefresh / scheduleRerouteRefreshIfAbsent / markRerouteAccepted`
- `RerouteRefreshSignal`, `RerouteBoardRefreshClaimService`, `RerouteBoardRefreshService`, `RerouteBoardRefreshScheduler`, `RerouteBoardRefreshPoolConfig`, `RerouteRouteFingerprint`

### 배포
- **V58 VPS 배치 필요(jar 포함 확인). 순서 V57 → V58.** 보드 플래그 off 라 동작 변화 없음(신호 no-op, 스케줄러 빈 없음)

### 검증
- 단위: `SubwayRingStateAdvanceTest` 3/3, `RerouteBoardRefreshSchedulerTest` 2/2, `RerouteTriggerEvaluatorTest` 9/9(+1), `RerouteProposalServiceTest` 18/18(+1)
- IT: `RerouteAcceptIT` 27/27(+7: 플래그 off 무쓰기, 최소간격·우회, 선점 중 dirty·재선점 불가, 마무리 lease CAS, 시작 +60s, 정류장 감소 신호, 갱신 1회가 v2 보드 행 남김)
- 전체 `./gradlew test` 2351 중 실패 2 = `JourneyTransferAssessmentIT`·`BusAlertWakeupBurstIT` — 기존 무관(PR-1 에서 clean main 동일 확인)

## 재탐색 주기 보드 PR-6 — API 계약 + HANDOFF (#264, branch feat/reroute-board-api, 2026-10-07)

### 확정
- 보드 모드 `/active` 는 **DB 에 쓰지 않는다**: resolveStale·expireValidatedOut 생략. 응답에서만 거름(개정본 불일치·만료=없음, 도착 60초 미만 자리 제외). 빈 보드도 `candidates: []` 로 내보냄(접지 않음)
- 응답 신규 칸 `boardVersion`·`refreshedAt`(ProposalBody), `originType`(후보) — 전부 `@JsonInclude(NON_NULL)` 이라 사건 기반 응답 모양 불변(테스트 고정)
- originType 매핑: TRANSFER_WAIT→PLANNED_ALIGHT, RIDE_INTERIOR→RIDE_STOP, 그 외 enum 이름(PR-3 의 CURRENT_POSITION·WAITING_STOP)
- ETag = 내보낸 본문 JSON 의 SHA-256 앞 16바이트. board_version 이 아니라 본문 해시인 이유: 읽는 시각에 자리가 빠지므로 버전이 같아도 내용이 바뀐다(리뷰 M2). 보드일 때만, `If-None-Match` 같으면 304
- `RerouteProposalView` 에 `Board(version, refreshedAt, originKinds)` 추가, 옛 9인자 생성자 유지

### 함정
- `findActiveBoard` 에서 `journey.getId()` 로 조회하면 단위 테스트 픽스처(id 없는 엔티티)에서 빈 결과 ← 요청의 `journeyId` 를 그대로 사용

### 좌표
- `RerouteProposalService.findActiveBoard`, `RerouteProposalTxService.boardOf`, `RerouteCandidateSummary.from(list, kinds)`/`originType`, `JourneyRerouteProposalController.active`(ETag)
- 모바일 인계: `docs/plan/reroute-periodic-board/HANDOFF.md`

### 배포
- 마이그레이션 없음. 플래그 off 면 응답 바이트 동일

### 검증
- `RerouteProposalServiceTest` 21/21(+3: 보드 조회 무쓰기·60초 거름, 빈 보드 유지, 만료·개정본 불일치=없음)
- `JourneyRerouteProposalControllerTest` 16/16(+3: 보드 칸·ETag, 304, v1 모양 불변)
- `RerouteAcceptIT` 28/28(+1: 보드 모드 조회가 보이는 후보·originKind 를 주고 행을 바꾸지 않음)
- 전체 2358 중 실패 2 = 기존 무관 2건(동일)

## 재탐색 주기 보드 PR-3 — 기점 확장 + 근거 집계 (#264, branch feat/reroute-board-origins, 2026-10-07)

### 확정
- 보드 진입점 `RemainingPathCandidateProvider.evaluateBoard` — 기점을 **지금 단계**에서 연다: 걷기=보간 현재 위치(`HERE`, `CURRENT_POSITION`), 대기=그 정류장(`WAITING_STOP`), 버스 탑승=중간 정류장(보드 여유 60초 오버로드) + 다음 환승 있으면 계획 하차점, 지하철 탑승=계획 하차점만. 환승 없으면 계획 하차점 없음. 기존 `findCandidates`(사건 기반)는 그대로
- 자리 3분류: 평가함(후보|대안없음) / 평가 못 함(검색 빈손·예측 실패·예산·기준선 실패 → 넘기지 않음 = 말풍선 유지) / 제공함(`offered`). 병합기는 `offered` 에 없는 단계형 자리(RIDE_INTERIOR 제외)를 지운다
- 검색 빈손은 "평가 못 함"(OTP 장애가 말풍선을 지우지 않게), 경로는 왔는데 전부 지금과 같은 노선이면 "평가함·대안 없음"(숨김)
- 기준선 일반화: 대기 중이면 그 대기부터 now, 그 밖은 현재 단계 끝(예측→앱 보고→계획) 다음부터. 대기 수는 "현재 단계 이후 전체 대기 수" vs 후보(걷기만=0, 그 외 waitsAfterFirst+1) → extraWaits. 기존 more-transfers 거름은 사건 기반 경로에만 남음
- 근거: `BoardingChainEtaCalculator.Result.modelBased`(체인 중 하나라도 REALTIME_ARRIVAL 아님). realtimeOnly = !기준선.modelBased && !후보.modelBased. 옛 8인자 생성자는 modelBased=true(보수)
- 걷기 위치: `CurrentPositionEstimator` — geometry(`GetJourneyNavigationGeometryUseCase`) 의 (segmentIndex, progressFraction) 를 거리 기준 보간. progressLegFraction 미사용. 180초 낡음=모름, 보고 전·활성 180초 내=시작점
- `RerouteOrigin` 에 x·y 추가(옛 5인자 생성자 유지), stopId 필수는 CURRENT_POSITION 만 면제. `RerouteOriginKind` += CURRENT_POSITION·WAITING_STOP(평행 enum 없음)
- **PLAN 변경**: 도보 자르기 생략(단계 경계 교체로 충분, 걸은 진행 이력만 손실), `candidate-min-gain-seconds` 키 생략(병합기 문턱이 대신)

### 함정
- 롤백한 옛 jar 는 새 enum(CURRENT_POSITION·WAITING_STOP) 을 저장 행에서 만나면 그 후보/보드를 못 읽는다(Jackson enum 실패 → 후보 없음/404). 플래그 off 면 보드 행이 없어 무관

### 좌표
- `RemainingPathCandidateProvider.evaluateBoard / boardOrigins / plannedAlight / measureBoardBaseline / currentLegEnd`
- `CurrentPositionEstimator`, `UpcomingStopWindowResolver.resolveRideInterior(…, leadTimeSec)`, `RerouteBoardMerger.noLongerOffered`, `RerouteBoardRefreshService`(evaluateBoard 사용)

### 배포
- 마이그레이션 없음. 플래그 off 면 동작 변화 없음(보드 진입점은 갱신기만 부름)

### 검증
- `RemainingPathCandidateProviderTest` 26/26(+5: 대기 기점·이득·근거, 걷기 기점 HERE·적용 원점, 환승 없는 탑승=중간 정류장만·검색 빈손 미평가, 같은 경로뿐=대안 없음, ML 섞임=realtimeOnly false)
- `CurrentPositionEstimatorTest` 4/4, `BoardingChainEtaCalculatorTest` 10/10(+1 근거 집계), `RerouteBoardMergerTest`+`RerouteCandidateContractTest` 43(+6: offered 규칙 3, 원점 주소 3)
- `RerouteAcceptIT` 29/29(+1: 걷기 현재 위치 후보가 도보 단계부터 교체 수락)
- 전체 2375 중 실패 2 = 기존 무관 2건(동일)

## 재탐색 주기 보드 PR-5 — push 재정의 (#264, branch feat/reroute-board-push, 2026-10-07)

### 확정
- push 판단은 보드 갱신 직후 `RerouteBoardPushService.considerPush`. 정책 `RerouteBoardPushPolicy`(순수): 보이는 자리 중 이득 ≥300(alert.minimum-gain-seconds) & 하차형은 도착 ≥120초 → 최대 이득 1개. 다음 환승 AT_RISK·MISSED 면 "위험+대안"(시작·수락 3분 차단 무시), 아니면 3분 조용함 + 새로움(자리·지문 다르거나 이득 +120) 필요
- 순서: 정책 → 직전 push 무응답이면 무시+1(answerPush CAS 로 한 번만) → 무시 상한 → cooldown ALERT 5분 → 채널 → [push_seq CAS + outbox(키 `…:REROUTE_SUGGESTED:p{seq}`) + 대기 중 TRANSFER_RISK CANCELED(`superseded-by-reroute`)] → relay 깨움
- 환승 위험 알림 합치기(안 A): 보드+알림 켜짐이면 `TransferRiskNotifier` 가 scheduled_at = now+20s(`board.risk-merge-delay-seconds`)로 넣고 만료도 그 기준. 재탐색 push 가 나가면 취소. PROCESSING 은 못 거둠(둘 다 나감, 수용)
- 수락: 보드 모드면 terminateReroute 안 함(accepted_at 은 PR-2 신호가 기록). 거절·무시: 보드 행(`board_version>0`)은 닫지 않고 answerPush + (거절=terminate|opt-in, 무시=ignored+1), 응답 closed=false. 사건 기반 행은 기존대로
- 경로 조회는 push 응답(REQUIRES_NEW `RerouteBoardPushAnswerService`, 읽기 전용 트랜잭션 밖). `/active` 폴링은 응답 아님
- 문구: `FcmMessageFactory` 가 payload(stopName·routeName·etaGainSec·originType)로 "X에서 내려 Y 타면 n분 빨라요" / "Y(으)로 가면 n분 빨라요". 재료 없으면 기존 확정 문구. 노선명은 legSummaries[0] "… 승차" 에서 추출(화면 값에 노선 칸 없음)
- 보드 행은 alerted=false 로 두어 기존 만료 무응답 집계(countUnansweredDue)에 섞이지 않게 함

### 함정
- 같은 빈 안 `@Transactional` 메서드 호출은 프록시를 안 지나 트랜잭션이 없다 ← 쓰기를 `RerouteBoardPushTxService` 로 분리
- `JourneySession` 에 reroute_accepted_at 을 매핑하면 마이그레이션을 손으로 나열하는 IT 9개(V53 에서 멈춤, reroute_proposal 없음)가 전부 깨진다 ← 엔티티 매핑 대신 네이티브 `findRerouteAcceptedAt`
- 슬라이스 IT(`AbstractJourneyNotificationIT`)는 `TransferRiskNotifier` 를 @Import 하므로 새 의존성(JourneyRerouteProperties)도 @Import 필요
- `RerouteProposal.pushSeq`(원시 int) 매핑 → ddl-auto IT(`WithdrawalDeletionBoundaryIT`) raw insert 에 push_seq 추가

### 좌표
- `RerouteBoardPushPolicy`, `RerouteBoardPushService`, `RerouteBoardPushTxService`, `RerouteBoardPushAnswerService`
- `JourneyNotificationEnqueuer.enqueueBoardPush / enqueueTransferRisk(…, delay)`, `JourneyNotificationRepository.cancelPendingByCheckpoints`, `RerouteProposalRepository.recordPush / answerPush`
- `RerouteProposalTxService.closeBoardPush`, `RerouteAcceptTxService`(board 모드 terminate 생략), `FcmMessageFactory.rerouteAction`

### 배포
- 마이그레이션 없음(V57 칼럼 사용). 플래그 off 면 동작 동일(위험 알림 지연·push 모두 보드+알림 켜짐 조건)
- **운영 on 체크리스트(사용자 결정)**: V57·V58 배치 확인 → `UPDATE journey_session SET reroute_refresh_at = now() WHERE status='ACTIVE'` 백필 → `JOURNEY_REROUTE_BOARD_ENABLED=true`(api·worker) → 시뮬레이션 1건 board_version 증가·push 확인

### 검증
- `RerouteBoardPushPolicyTest` (경계값 300/120/3분/+120, 위험 우회, 최대 이득), `FcmMessageFactoryTest` +1(행동 문구 2종·폴백)
- `RerouteAcceptIT` 34/34(+5: 같은 보드 push 2회=2행·push_seq 2, 위험 알림 취소, 무응답 1회만 집계, 보드 무시 시 ACTIVE 유지, 보드 모드 수락 비종료·accepted_at)
- 전체 2391 중 실패 2 = 기존 무관 2건(동일)

## 재탐색 주기 보드 PR-4 — 경기·TAGO 중간 하차 기점 (#264, branch feat/reroute-board-regional, 2026-10-07)

### 확정
- #268 표(`regional_bus_route_stop`)를 읽기만 한다: `RegionalBusRouteStopStore.findRouteStops(provider, routeId)` 추가(순번 오름차순, 가상점 표시 포함)
- `RegionalRideLocator`: 노선 = 주행 단계가 고른 노선 후보의 `sourceRouteId`(GBIS·TAGO id), GG 표에 없으면 TAGO. 정류장 조인 = 구간 `sourceStartStopId`·`sourceEndStopId`(승차 이후 첫 일치). 지금 위치 = 하차에서 앱 남은 정류장 수만큼 **가상점을 빼고** 거슬러 오름
- `RegionalArrivalLookup`: 내 차 = "몇 정류장 전"이 [기대-1, 기대] 인 차(더 먼 = 내 뒤 차 거절). 경기 predictMin×60, TAGO arrSeconds. 재탐색 전용 일일 버킷(`reroute-gg-arrival`·`reroute-tago-arrival`, 기본 5000) 소진 시 그 회차 지역 기점 중단. 15초 메모리 캐시
- 창: 서울 id 없는 탑승 + **보드 켜짐**일 때만 지역 스캔(사건 기반 경로는 그대로). 원점 `RerouteOrigin.provider`=GG|TAGO, stopId/routeId/seq 는 API 공간
- 수락 자르기: `origin.isRegional()` 이면 지역 재확인. 자를 위치 = 승차 이후 **실제 정류장 수**(가상점 제외 = GTFS 순번 공간). 어긋나면 합성 단계 이름 대조가 막는다(409)
- "같은 버스 다시 타기" 거름에 원천 노선 id 추가(`isSameAsCurrent` 가 firstOption.sourceRouteId 도 비교, 보드 currentRouteIds 에 원천 id)

### 미결
- 서울 도착 조회의 재탐색/검색 할당량 분리(어댑터 내부 차감 문맥) — 이번 범위 밖
- 경기·TAGO 중간 하차 후보의 후보 경로 조회 `ride.stopCount` 는 null(서울 위치기만 계산)

### 좌표
- `RegionalRideLocator`, `RegionalArrivalLookup`, `UpcomingStopWindowResolver.scanRegional`, `RideTruncationResolver.resolveRegional`
- `JdbcRegionalBusRouteStopStore.findRouteStops`, `BusApiQuotaPort.tryAcquire(bucket, limit)`, `RerouteOrigin.provider/isRegional`

### 배포
- 마이그레이션 없음(#268 의 V56 표를 읽음). 보드 플래그 off 면 동작 동일. 표가 비어 있으면(적재 전) 지역 기점은 `route-unknown` 으로 안 열림

### 검증
- `RegionalRideLocatorTest` 3/3, `RegionalArrivalLookupTest` 4/4, `UpcomingStopWindowResolverTest` 12/12(+2), `RideTruncationResolverTest` 13/13(+2), `JdbcRegionalBusRouteStopStoreIT` 6/6(+1)
- 전체 2403 중 실패 2 = 기존 무관 2건(동일)

## regional-catalog-io-retry (2026-10-07, S)
### 함정
- 운영 첫 적재 `routes=0 … aborted=true elapsed=45s` ← TAGO getRouteNoList `Read timed out` 을 `RegionalBusRouteSourceAdapter.call()` 이 `failed`(재시도 불가)로 분류. 목록 단계는 한 도시라도 실패하면 전체 중단(부분 목록으로 prune 하면 안 되므로 의도). / 가드: `ResourceAccessException`(I/O·timeout) → `retryable`, `withRetry` 3회 백오프로 넘김
### 확정
- 목록 단계 전부-아니면-중단은 유지. 재시도 소진 시 중단 = 다음 회차(월 1회 또는 load-on-empty 재기동)에 다시
### 검증
- `./gradlew test --tests '*RegionalBusRouteSourceAdapterTest' --tests '*RegionalBusCatalogLoad*'` → 10/0, 7/0 (신규 `ioErrorIsRetryable` 포함)
### 배포
- 마이그레이션 없음. worker 재배포 시 표가 비어 있으면 load-on-empty 로 재적재

## standalone-track PR-1 — journey kind + TRACK 재탐색 제외 (2026-10-07, L 의 1/5, #265)
### 확정
- `journey_session.kind` NOT NULL DEFAULT 'NAVIGATION' + CHECK(NAVIGATION|TRACK). 엔티티 `updatable=false`(시작 때 정해지고 안 바뀜). 빌더 기본값은 생성자에서 `null → NAVIGATION`
- `JourneyStartTxService.start` 는 7인자(kind) 오버로드 추가, 기존 6인자는 NAVIGATION 위임 — 기존 호출부(`JourneyStartService`)·mock 시험 무변경. TRACK 이면 `scheduleInitial` 미호출
- 보드 SQL 4개(`claimRerouteRefreshBatch`·`requestRerouteRefresh`·`scheduleRerouteRefreshIfAbsent`·`markRerouteAccepted`)에 `kind = 'NAVIGATION'`. `RerouteBoardRefreshService.refresh` 첫머리에 kind 필터(사용자 요청 제안이 선점 없이 직접 부르는 길 방어)
- 사용자 요청 제안 409 는 새 코드 없이 기존 "no-transfer" 판정으로 나온다(TRACK = 1구간 = 환승 행 0). 고정 시험은 기존 `WindowCooldownEligibilityPolicyTest.missingTransferIsRejected`·`testUserStillNeedsAnUpcomingTransfer`(테스트 계정도 no-transfer 거절) — kind 를 보지 않으므로 TRACK 전용 시험을 따로 두지 않음
- `JourneySnapshot.kind` 는 `status` 바로 뒤. `of(...)` 3번째 인자
### 함정
- 엔티티에 칼럼을 매핑하면 **마이그레이션을 손으로 나열하는 `@Sql` IT 12개**가 전부 V59 를 요구한다(insert 가 kind 를 쓰므로). `V35__create_journey.sql` 을 나열하는 IT 전부에 V59 추가함 — V60 이후 journey_session 칼럼을 또 매핑하면 같은 작업 필요(`grep -rl V35__create_journey src/test`)
### 좌표
- `JourneySessionRepository` 보드 섹션(`claimRerouteRefreshBatch` 등), `JourneyStartTxService.start(…, JourneyKind)`, `RerouteBoardRefreshService.refresh`, `JourneyQueryService.snapshotOf`
- 시험: `JourneyKindRerouteExclusionIT`(6), `JourneySnapshotKindTest`(3), `JourneyStartTxServiceKindTest`(2), `RerouteBoardRefreshServiceKindTest`(1)
### 배포
- **V59 VPS 수동배치 필요** — 운영 `ddl-auto: validate` 라 칼럼 매핑 앱 배포 **전에** 적용. 동작 변화 없음(기존 여정 전부 NAVIGATION)
- 함정 추가: `WithdrawalDeletionBoundaryIT` 는 **ddl-auto=create-drop** 스키마라 V59 의 DEFAULT 가 안 온다 → 손으로 쓰는 `insert into journey_session` 에 `kind` 를 넣어야 함(7건 실패로 발견, 수정 후 7/7)
### 검증
- 일회용 postgis(`st-pg` :55432, 로컬 dev DB `--schema-only` + `flyway_schema_history`(V58) 복원) + redis(`st-redis` :56379), env 는 db/api/auth/oauth/toss 만 export(fcm 제외)
- `./gradlew test --tests '*JourneySnapshotKindTest' --tests '*RerouteBoardRefreshServiceKindTest' --tests '*JourneyStartTxServiceKindTest' --tests '*JourneyKindRerouteExclusionIT' --tests '*JourneySchemaIT' --tests '*RerouteProposalStoreIT'` → 3/2/1/6/19/23 전부 통과
- 변이 확인: 선점 SQL 의 `kind` 조건 제거 시 `JourneyKindRerouteExclusionIT` 1건 실패(시험이 조건을 잡음) → 원복
- 전체 `./gradlew test --continue`: 2416 중 실패 17 = Withdrawal 7(내 것, 위 수정 후 7/7) + **기존 무관 10**(`JourneyEvaluationIT` 7·`JourneyEvalReadPathIT` 2·`JourneyTransferAssessmentIT` 1 — 변경 stash 한 main 에서도 같은 10건 실패 확인)
## #277 역 ID 지하철 도착 API (2026-10-07, feat/subway-station-arrivals)

### 확정
- `GET /api/subway/stations/{stationId}/arrivals`. 소스 = `SubwayRealtimeArrivalReader.arrivals(lineId, stationId, null)`(캐시, 키 소비 0). 방향 순서 = direction 한국어 Collator, null 맨 뒤.
- 빈 direction 의 label 도 행선지 우선(앱 `groupTrainsByDirection` 과 같음), 행선지도 없으면 "방향 정보 없음". PLAN 초안의 "빈 방향 → 무조건 방향 정보 없음"은 규칙 3 과 충돌해 앱 동작 쪽으로 정정.
- label 충돌 시 direction 원문으로 바꾸는 건 direction 이 null 이 아닌 방향만(null 방향은 원문이 없다).
- 운영 statn_id 중복 0건(696행 19노선) → `findByStationId` 단건 조회 안전.

### 좌표
- `SubwayStationArrivalQueryService.group` / `SubwayStationController` / `SubwayErrorCode.SUBWAY_STATION_NOT_FOUND`

### 검증
- `./gradlew test --tests '*SubwayStationArrival*' --tests '*SubwayStationController*' --tests '*SubwayArrivalQueryServiceTest'` → 9/0, 3/0, 7/0 (BUILD 성공). 전체 테스트는 미실행.

### 배포
- 마이그레이션 없음. api 이미지 교체. 플래그 없음.
## #283 남은 역 목록 PR-1: OTP 지하철 패턴 포트·커버리지 (2026-10-07, feat/subway-stations-ahead-pr1)

### 확정
- 포트=원천만(`SubwayRoutePatternPort`), 선택·반전·분할=순수 `SubwayRoutePatternAssembler`, 캐시 24h+낡은 값=`SubwayLinePatternService`. PLAN 초안(어댑터가 다 함)에서 바꿈 — 커버리지 테스트가 운영 코드를 그대로 돌리게.
- OTP 방향 라벨이 실시간과 반대인 노선 4: KJ-2(경의중앙 서울역), 02-2(2호선 성수지선, 내↔외), 09-*(9호선), AP-1(공항철도). 신정지선(02-3)은 같음.
- 6호선(06-00, 방향 없음): 응암 첫 등장까지(포함)=상행, 응암부터=하행. 응암 없는 패턴은 버림.
- 매칭: 같은 노선·같은 이름이면 ≤5km, 다르면 최근접 ≤150m. 리뷰안 500m 는 도봉(1.1km)·인천공항2터미널(~3km)에서 깨짐.
- 실시간 행선지 대조는 OTP 이름·DB 이름 둘 다로(개명 당고개→불암산, 응암↔응암순환(상선)). 비율 5% 미만 행선지는 잡음.

### 함정
- 반대 방향 역 목록 ← OTP 라벨을 그대로 믿음 / 가드=`SubwayPatternCoverageTest.realtimeDestinationsLieAheadInTheirDirection`(9호선 반전 빼면 실패 확인함)
- 틀린 역 연결(도봉→도봉산) ← 좌표 우선 매칭 + OTP 좌표 뒤바뀜 / 가드=이름 우선 + `nearestFallbackNeverPicksAnotherStation`(개명 목록 고정)
- 인천2호선→1002 ← 숫자 추출 매퍼 / 가드=shortName 명시표
- 패턴 응답 노선당 최대 1.4MB·1~2.5s(trip 마다 stoptimes, GraphQL 로 trip 수 제한 불가) → 24h 캐시
- 리뷰가 "경강선 route 0개"라 했지만 이번 채집엔 있음(fixture 61→91 route 로 갱신된 feed)

### 좌표
- `application/subway/service/SubwayRoutePatternAssembler` / `SubwayPatternStationMatcher` / `SubwayLinePatternService`
- `infrastructure/adapter/out/api/otp/OtpSubwayRoutePatternAdapter`
- fixture `src/test/resources/otp/subway-patterns/` (routes-with-patterns 2.5MB, subway-stations 696행, realtime-destinations 103조합)

### 미결
- 경춘선 상행 용산 직결 행선지(OTP 패턴에 용산 없음) → 그 열차는 상봉·청량리까지만
- 4호선 진접 연장 3역 역 마스터 누락 → stationId null 로 나감(정적 일배치 off 영향)

### 검증
- `./gradlew test --tests '*SubwayPattern*' --tests '*SubwayRoutePatternAssembler*' --tests '*OtpSubwayRoutePatternAdapter*' --tests '*SubwayLinePatternService*' --tests '*GtfsRailDirectionCoverageTest'` → 5/0, 5/0, 7/0, 3/0, 5/0, 3/0. 전체 테스트 미실행(스크래치 clone 은 DB env 없음).
- 운영 OTP 에 어댑터 질의문(variables 포함) 그대로 POST → errors 없음.

### 배포
- 마이그레이션 없음. API 노출 없음(빈 등록만) — 배포해도 동작 변화 0.

## #283 남은 역 목록 PR-2: 계산기·API (2026-10-07, feat/subway-stations-ahead-api)

### 확정
- `GET /api/subway/stations/{stationId}/stations-ahead?direction&destination`. 응답 = lineId·boardStationId·boardStationName·direction·destinationApplied·endReason(TERMINAL|BRANCH|LOOP)·branches·stations.
- 오류: 404 NOT_FOUND / 400 DIRECTION_INVALID(값 공간 밖 or 그 노선에 그 방향 없음) / 422 STATION_NOT_ON_ROUTE / 503 ROUTE_UNAVAILABLE(낡은 캐시도 없을 때만).
- LOOP 는 **승차역 재등장으로 끊긴 꼬리**일 때만. 2호선이라도 지선(신도림→까치산)은 TERMINAL.
- branches[].destinationName = 갈래 대표 꼬리의 끝 역. 다시 보내면 그 갈래가 나온다(2호선 본선 갈래는 "대림" 같은 역 이름이 오지만 본선 선택으로 정상 동작 — 테스트 `branchDestinationRoundTrips`).
- 환승 = 같은 정규화 이름 + ≤300m + 다른 lineId. 역 마스터 696행 통째 메모리(`SubwayLineStationIndex`).

### 함정
- 신정지선 4역이 LOOP 로 나옴 ← 순환 노선 여부만 보고 LOOP 판정 / 가드=Tail.lapped + `destinationPicksBranchOrMainLine`
- 테스트 UnfinishedStubbingException ← given(...) 인자 안에서 mock 생성(기존 주석에 있던 함정) / 리스트 먼저 만들기
- 모바일 `AlightRequest` 엔 표시 라벨("잠실 방면")만 있다 → 원문 direction 필드 추가 필요(HANDOFF 🔴)

### 좌표
- `application/subway/service/StationsAheadCalculator` / `SubwayStationsAheadService` / `SubwayLineStationIndex`
- `application/arrival/dto/SubwayStationsAheadResponse`, `SubwayStationController#getStationsAhead`
- 시나리오 테스트 = 운영 fixture(`SubwayPatternFixtures`)

### 검증
- `./gradlew test --tests 'watoo.grd.nextroute.application.subway.*' --tests 'watoo.grd.nextroute.application.arrival.*' --tests 'watoo.grd.nextroute.infrastructure.adapter.in.api.subway.*' --tests 'watoo.grd.nextroute.infrastructure.adapter.out.api.otp.*'` → 268 / 실패 0.
- 새 테스트: StationsAheadCalculatorTest 17(강남 LOOP 42역, 성수로 안 자름, 신도림/강동/구로/가좌 분기점 빈 목록+갈래, 까치산→지선, 마천 TERMINAL, 의정부 급행 무시→구로, 9호선, 6호선, 공항철도), SubwayStationsAheadServiceTest 6, SubwayLineStationIndexTest 2, 컨트롤러 +3.
- 전체 테스트 미실행(스크래치 clone DB env 없음).

### 배포
- 마이그레이션 없음. api 이미지 교체. 첫 호출 때 노선 패턴을 OTP 에서 받는다(노선당 1~2.5s, 이후 24h 캐시).
## #276 지하철 도착 조회 line_id 엄격화 (2026-10-07, fix/subway-arrival-line-strict)

### 확정
- `resolveStation(lat, lon, lineId)`: lineId 있으면 **그 노선 역만** 찾는다(`findNearbyOnLine`, SQL 에 `line_id = :lineId`). 50m→300m 단계 확대 유지, 끝까지 없으면 empty. 다른 노선 대체 없음. lineId 없으면 최근접 그대로.
- 노선 조건을 SQL 에 넣은 이유=구현 단순. LIMIT 5 밀림은 운영 실측 0건(300m 안 6행 이상 역 없음) — 위험 근거 아님.

### 함정
- 다른 노선 열차 반환 ← 첫 후보 반경에서 멈춤 + `selectStation` 의 `orElse(nearby.get(0))` + `size()>=2` 조건(후보 1개면 노선 확인 생략). 강남 2호선 승강장 좌표: 50m 안=2호선(0m)만, 신분당선 1077000687 은 146m.

### 좌표
- `SubwayArrivalQueryService.resolveStation` / `SubwayStationRepository.findNearbyOnLine`
- 호출자: `/api/arrivals/subway`, `JourneyTransitIdEnricher.resolveSubwayStation`(후단에서 lineId 재필터 → 영향 없음)

### 검증
- `./gradlew test --tests '*SubwayArrivalQueryServiceTest' --tests '*JourneyTransitIdEnricherTest'` → 10/0, 3/0. 옛 service 로 돌리면 7 실패(가드 유효).
- 운영 DB SELECT(읽기 전용): 1077 필터 반경 50·100 없음, 150 에서 강남 1077 146m 잡힘.

### 배포
- 마이그레이션 없음. 이미지 교체만.

## 2026-10-07 운영 반영: 재탐색 보드 ON + 노선 정류장 표 첫 적재
### 배포
- 13:05 보드 ON: VPS compose `x-app-environment` 앵커에 `JOURNEY_REROUTE_BOARD_ENABLED: "true"`(api·worker 만 렌더). 백업 `compose.yaml.bak-20261007-130424-pre-board`. 끄기 = 그 줄 삭제 + api·worker 재생성
- 13:13 #281 배포: 이미지 `nextroute:20261007-131332-ab819324`, jar md5 99f8281f, 이전 jar `app.jar.bak-20261007-pre-catalog-retry`. 마이그레이션 없음
### 검증
- 첫 적재 완료 14:26: `routes=21402 loaded=21358 empty=11 failed=33 pruned=0 aborted=false elapsed=4348s`(72분, 플랜 추정 2시간보다 빠름). 표 TAGO 19,191노선 954,241행 + GG 2,167노선 148,716행
- worker `TagoCityCodeLookup refreshed routes=19191 prefixes=49`
### 함정
- failed 33 = 저장 실패 17(전부 청양군 cityCode 34350 `CNB2960…`) + 원천 실패 16(debug 로그라 원인 미기록). 청양은 **TAGO 원천이 깨져 있다**: CNB296000146 82정류장 중 23개 nodeord 가 두 정류장에 겹치고 nodeid 가 노선 id 모양(CNB296000029). `uq_regional_bus_route_stop(provider, route_id, seq)` 가 그 노선만 거절 → 의도대로. 겹친 순번은 실시간 매칭이 원래 불가능하므로 고치지 않음
- 원천 실패는 `log.debug` 라 운영에서 원인이 안 보인다. 다음에 원인이 필요하면 WARN 으로 올릴 것
- api 의 `TagoCityCodeLookup` 은 부팅 후 6시간 주기라 첫 적재 직후엔 여전히 `routes=0`(접두사 표 폴백). api 재시작 또는 19:14 자동 갱신 후 노선 단위 도시코드 적용
- 낮 시간 적재: 도착 조회와 키 동시세션 30을 공유. 이번 회차엔 ERROR 0

## standalone-track PR-2 — 노선 패턴 조회 + TRACK 시작 (2026-10-07, L 의 2/5, #265)
### 확정
- API(전부 `/api/journeys/track/**` = 기존 `/api/journeys/**` 인증 규칙 상속, SecurityConfig 무변경): `GET stops/near?lat&lon&mode`, `GET stops/{gtfsStopId}/patterns`, `GET routes/{routeGtfsId}/stops?from&pattern`, `POST /api/journeys/track?replace`. **replace 는 PLAN 의 본문이 아니라 쿼리 파라미터** — 일반 시작(`POST /api/journeys?replace`)과 같은 관례
- 플래그 `journey.track.enabled`(env `JOURNEY_TRACK_ENABLED`, 기본 false) 하나가 조회·시작 전부를 404 로 막는다
- 방향 = 정류장 패턴을 **가지**로 줄인 것(`TrackPatternSelector`): 승차 첫 등장 다음 ~ 승차 재등장 직전(순환) 또는 패턴 끝 = "한 바퀴". 같은 노선에서 남은 구간이 다른 가지의 앞부분이면 제거(단축·회차), 같으면 trip 많은 쪽. 라벨 = headsign → (순환 지하철) longName 라벨(내선·외선) → "{종점} 방면"
- 시작 패턴 선택: 코드 힌트가 유효하면 그것, 아니면 승차 뒤 한 바퀴 안에 하차가 있는 패턴 중 구간 최단 → trip 많은 순. **순환선은 승차 "앞" 역도 한 바퀴 안이면 갈 수 있다**(정상)
- 소요 = 오늘(없으면 어제) `tripsForDate` 중 첫 출발이 지금 이전인 가장 늦은 trip(없으면 가장 이른 것)의 `stoptimesForDate` 로 승차 출발~하차 도착. 정차 시각이 패턴과 개수·id 가 안 맞거나 ≤0 이면 422 `TRACK_SCHEDULE_UNAVAILABLE`(근사 안 함)
- 구간 → `RoutingLeg`(`TrackLegFactory`, `OtpPlanConnectionMapper.toLeg` 와 같은 칸) → `LegacyRouteResponseMapper.toSubPath`(public 으로 열었다) → 1구간 `PathResult`(payment -1, `lastEndStation`=하차) → compile → enrich → `startTx(…, TRACK)`
- 형상: patternGeometry 를 정류장마다 "앞 정류장 자리 이후 600점 안 최근접"으로 잘라 재인코딩(SHAPE_OK). 못 자르면 MISSING(앱 직선 폴백)
- OTP permit 은 `TrackPatternSource.withPermit` 가 요청 하나에 하나(마감 = `route.search.otp-ms`, role api). 포화·호출 실패 = 503 `TRACK_PATTERN_UNAVAILABLE`
- 캐시: 정류장 패턴·패턴 상세만 프로세스 메모리 10분, 키 = graphVersion|id. 낡은 코드(null)는 캐시 안 함. trip·정차 시각은 캐시 안 함
- 동시 시작 409 번역은 `JourneyStartConflictTranslator` 로 추출(일반·추적 공용). `JourneyStartService` 의 `JourneyQueryService` 의존이 이것으로 바뀜
- 새 오류 코드: `TRACK_STOPS_INVALID`(422), `TRACK_SCHEDULE_UNAVAILABLE`(422), `TRACK_PATTERN_UNAVAILABLE`(503)
- 지표 `track.start{mode,result}` — result = started/conflict/compile-failed/rejected/오류코드
- 프레임워크 신규 없음(캐시는 ConcurrentHashMap — caffeine 미도입, 키 수·TTL 단순해 직접 구현이 싸다)
### 함정
- 실측(운영 OTP, 2026-10-07): 지하철역은 부모 station 없는 일반 stop(`1:RS_ACC1_S-1-0222`) → `stop(id){patterns}` 로 충분. 2호선 강남 패턴 **49개**, 패턴 하나가 여러 바퀴(같은 역 최대 12회), 패턴당 trip 1~5. `PatternsAtStop`(trips{gtfsId} 포함) 2호선 강남 약 370KB·0.5~2.6초
- headsign 은 버스·지하철 전부 null, directionId -1. 서울 버스 패턴은 왕복 한 줄(기점→회차→기점)이라 "{종점} 방면" 의 종점 = 기점(차고지) 이름이 나온다(예: 640 강남역9번출구 → "신월동우성상가 방면")
- `pattern(id)`·`stop(id)`·`trip(id)` 없는 id 는 오류가 아니라 `data.x = null`
- `tripsForDate(serviceDate:)`·`stoptimesForDate(serviceDate:)` 는 "2026-10-07" 형식 문자열로 동작
- `TrackJourneyStartServiceTest` 첫 판에서 "승차 앞 역 = 거꾸로 = 422" 를 기대했는데 2호선은 순환이라 닿는 게 맞았다 — 시험을 "노선에 없는 역"으로 고침. 비순환 역순 422 는 `TrackPatternSelectorTest.reversedOrder`
### 검증(라이브 프로브, 운영 OTP 터널, 커밋 안 함)
- 강남(2호선) 49패턴 → 방향 2개(내선·외선, 각 남은 42역). 강남역9번출구 버스 10패턴 → 8노선. 경기 GGB206000036 → 3노선(마을버스 `BR_3100_` 포함)
- 강남→삼성: 외선 3구간 330초, 내선 40구간 5160초(둘 다 SHAPE_OK, 오늘 trip 5개)
### 좌표
- `TrackPatternSelector`(가지·선택), `TrackLegFactory`(구간·형상), `TrackPatternSource`(permit·캐시), `TrackSelectionQueryService`, `TrackJourneyStartService`, `JourneyTrackController`, `OtpTransitPatternAdapter` + `otp/trackPatterns.graphql`(operationName 으로 5개 쿼리)
- 픽스처 `src/test/resources/otp/track/`(2호선 내선 ::10 — 강남 31·74 번째 두 번)
### 미결
- 하차 후보에서 dropoff NONE 정차(통과역)를 빼지 않는다 — 정류장 패턴 쿼리에 pickup/dropoff 가 없다(#286 은 stoptimes 로 거른다). 필요하면 PR-5 전후로
- M 버스 빨강 덮어쓰기(`LegacyRouteResponseMapper.displayColor`)는 방향 목록 색에 미적용(시작 후 lanes 색엔 적용됨)
- #286 이 고치는 "OTP 방향 라벨 반대 노선 4개(KJ-2·02-2·09-*·AP-1)"는 같은 `labelFrom` 을 타므로 그 수정이 들어오면 TRACK 도 같이 고쳐진다
### 배포
- 마이그레이션 없음. 플래그 off 면 동작 동일(404). 켤 때 api 에 `JOURNEY_TRACK_ENABLED=true`
### 검증
- 신규 시험: `OtpTransitPatternAdapterTest` 7, `TrackPatternSelectorTest` 10, `TrackLegFactoryTest` 7, `TrackLegChainTest` 4(2호선 wayCode 0·서울/경기/TAGO 버스 id), `TrackJourneyStartServiceTest` 10, `TrackSelectionQueryServiceTest` 5, `JourneyTrackControllerTest` 5(익명 401 4경로 포함), `TrackJourneyStartIT` 1(일회용 postgis — 시작 → active 1구간·kind=TRACK·보드 예약 없음) — 전부 통과
- 전체 `./gradlew test --continue`: 2465 중 실패 11 = **기존 무관 10**(JourneyEvaluationIT 7·JourneyEvalReadPathIT 2·JourneyTransferAssessmentIT 1, PR-1 때와 동일) + `JourneyNotificationSchemaIT` 1(전체 실행 중 testcontainers `TransactionException`, 단독 재실행 통과 = **간헐, 이 PR 무관** — 손댄 파일 없음)

## #292 순환 본선 갈래 이름 (2026-10-07, fix/subway-loop-branch-name, S)

### 확정
- `branches[]` 에 `kind`(LOOP|TERMINAL) 추가. 한 바퀴 도는 꼬리(lapped)의 갈래는 `destinationName="순환"`(`StationsAheadCalculator.LOOP_DESTINATION`) — 이전엔 한 바퀴 끝 역(신도림 내선이면 "대림")이라 앱 "대림 방면"이 반대 방향으로 읽혔다.
- `destination=순환` 은 순환 노선에서 본선 선택으로 읽는다(명시 분기). 갈래 값 왕복 테스트 유지.
- 같은 모양: 신도림 내선(순환/까치산), 성수 내선(순환/신설동).

### 검증
- `./gradlew test --tests '*StationsAhead*' --tests '*SubwayStationController*'` → 계산기 19/0(+2), 서비스 6/0, 컨트롤러 6/0.

### 배포
- 마이그레이션 없음. 응답 필드 추가(`kind`) — 하위 호환.
## #291 지하철 도착·남은 역 지연 대비 (2026-10-07, perf/subway-ahead-latency, M)

### 확정
- 신고 지연(신분당선 도착 27s, stations-ahead 40s+)은 **서버 밖**: 그 시간대 Prometheus `http_server_requests_seconds_max` 두 API 최대 0.5s, VPS CPU ~6%, nginx 에 499 없음(닿기 전 막힘), 같은 시각 SSH timeout, 외부 측정 첫 요청 `tcp=1.14s`(SYN 재전송). 지금 외부 0.19~0.34s.
- 그래도 구조 보강: 패턴 적재 전체 예산 5초(남은 예산을 호출별 read timeout 으로), 부팅 워밍업(별도 데몬 스레드, `!worker`), 역 연결 결과 캐시(원본 목록 동일 객체일 때만).
- 도착 API(#277)는 Redis snapshot 만 읽는다(내부 22ms) — 변경 없음.

### 함정
- 0 이하 read timeout 을 넘기면 HTTP 클라이언트가 무한 대기로 읽는다 → 예산 소진 시 호출 자체를 안 함
- Java 17 이라 가상 스레드 없음 → 데몬 Thread
- 워밍업을 ApplicationReadyEvent 스레드에서 돌리면 준비 완료가 늦어져 deploy.sh healthcheck(180s) 위협

### 검증
- subway·arrival·api.subway·otp 패키지 285 / 실패 0. 신규: 예산 전달·소진·낡은 값 3, 워밍업 3, 연결 캐시 1.

### 배포
- 마이그레이션 없음. api 이미지 교체. 배포 후 `지하철 패턴 워밍업 완료 keys=38` 로그 + api 힙 증가분 확인.
## standalone-track PR-3 — 지하철 열차 후보·선택 (2026-10-07, L 의 3/5, #265)
### 확정
- API(기존 `JourneySubwayBindingController`, `/api/journeys/{id}/subway/…`): `GET train-candidates` → `[{trainNo, destination, express, trainType, arrivalSeconds, observedAt}]`, `POST train-selection {trainNo, routeRevision}` → `SubwayBindingView`. 플래그 `journey.subway.selection.enabled`(env `JOURNEY_SUBWAY_SELECTION_ENABLED`, 기본 false, 꺼지면 404). **일반 여정에도 적용**
- "대기 단계" = 세션 `currentLegIndex` 단계가 WAIT_SUBWAY 이고 다음이 RIDE_SUBWAY. 아니면 409 `NOT_WAITING_FOR_SUBWAY`
- 후보 = `WaitSubwayArrivalPredictor` 와 같은 원천(역별 실시간 `arrivalsByStation(routeId, startStopId, startName, wayCode)`) 앞 2대. 방향(`wayCode`, 대기 단계 선택 노선 후보) 모르면 빈 목록
- 선택 검증은 후보 2대가 아니라 **지금 도착 목록 전체**에서 trainNo 를 찾는다(앞차가 들어와 순위가 밀린 열차를 거절하지 않게). 없으면 422 `TRAIN_NOT_IN_CANDIDATES`. routeRevision 다르면 409 `STALE_ROUTE_REVISION`
- 고정: 식별 4칸 = trainNo · `ServiceDateResolver.resolve(now)` · 대기 단계 routeId(lineId) · `SubwayDirectionNormalizer.fromWayCode(lineId, wayCode)`(매처와 같은 값 공간). 없으면 `SubwayLegBinding.selected`(CONFIRMED·USER_SELECTED), 있으면 잠금(`findForUpdate`) 뒤 `selectByUser`(확정도 덮음, 이동 순번 유지, version++). 감사 `USER_SELECTED`(DECISION, chosen_* 4칸) 먼저
- 링 게이트: `findRingTargets` 에 `(source IS DISTINCT FROM 'USER_SELECTED' OR last_movement_seq IS NOT NULL)`, 조합기(`JourneySubwayGuidanceComposer`)도 `isSelectedBeforeMovement` 면 pending 모양(상태 CONFIRMED, 진행 값 비움)
- 이동 관측: 기존 `submit` 이 이미 이동 순번을 올린다 — USER_SELECTED 면 `boardedDetectedAt` 만 추가로 채움. 상태 그대로, 매처(`findMatchable` = PENDING/PROVISIONAL)는 안 봄
- sweep(`abandonStaleWithoutMovement`)에 `NOT EXISTS (journey_leg.state = 'PENDING')` — 타기 전 리셋 행을 6분 뒤 접지 않음 → 이후 이동 관측으로 M7 복귀
- `inheritTo`: USER_SELECTED 는 출처 유지, 그 밖은 INHERITED_ON_REROUTE(기존). 감사 이벤트 타입은 그대로 INHERITED_ON_REROUTE
- 지표 `subway.selection{result}` = selected/not-in-candidates/not-waiting/stale/busy
- 동시에 이동 관측이 행을 먼저 만들면(uk_subway_leg_binding_leg) 409 `SUBWAY_BINDING_BUSY`(재시도하면 그 행 위에 얹힘)
### 함정
- **`NOT (b.source = 'USER_SELECTED' AND …)` 는 source 가 null 인 행(정차 관측이 먼저 연 행)을 링에서 떨어뜨린다**(NULL 3값 논리). `IS DISTINCT FROM` 으로 씀 — `SubwayTrainSelectionIT.nullSourceStaysInRing` 이 고정
- `SubwayBindingView` 는 "열차번호를 담지 않는다"가 원칙이지만 후보 응답은 선택 키라 trainNo 를 싣는다(별도 DTO `SubwayTrainCandidate`)
- record 칸 이름 `wait` 은 `Object.wait()` 와 충돌해 컴파일 실패 → `waitLeg`
- 일회용 DB 는 역 표가 비어 보강이 대기 단계 `start_stop_id` 를 못 채운다 — IT 에서 jdbc 로 채움
### 좌표
- `SubwayTrainSelectionService`(+Tx), `SubwayLegBinding.selected/selectByUser/markBoardedDetected/isSelectedBeforeMovement/inheritTo`, `SubwayLegBindingRepository.findRingTargets/abandonStaleWithoutMovement`, `SubwayBoardingEvidenceService.advanceSequence`, `JourneySubwayGuidanceComposer.compose`
### 미결
- 계승은 엔티티 단위 시험(`SubwayLegBindingSelectionTest.inheritKeepsUserSelected`)으로 고정 — 재탐색 수락 전체 IT 는 없음(수락 경로는 `inheritTo` 만 부른다)
### 배포
- **V60 VPS 수동배치 필요**(source·event_type CHECK 확장). 제약만 넓히므로 앱 배포 전·후 아무 때나 되지만, 플래그를 켜기 전엔 반드시 적용
- 함정 추가: 기존 `SubwayBindingMatchIT.sweepAbandonsPendingWithoutMovement` 가 막 시작한 여정(타는 단계 PENDING)의 행을 접는 것을 기대했다 → 새 규칙과 충돌. 최근 결정 기준으로 옛 시험을 고침(타는 단계 ACTIVE 로 둔 뒤 접힘 확인)
### 검증
- 신규: `SubwayTrainSelectionIT` 6(일회용 postgis — 선택 4칸·감사, 이동 전 링 제외/이동 후 포함, 매처 제외, 리셋 후 sweep 생존→M7 복귀, 타는 중이면 접힘, null source 링 유지), `SubwayLegBindingSelectionTest` 4, `SubwayTrainSelectionServiceTest` 8, `JourneySubwaySelectionControllerTest` 4 — 전부 통과
- 변이 확인: 링 게이트·sweep NOT EXISTS 를 빼면 `SubwayTrainSelectionIT` 2건 실패 → 원복
- 전체 `./gradlew test --continue`: 2555 중 실패 12 = 기존 무관 10(JourneyEvaluationIT 7·JourneyEvalReadPathIT 2·JourneyTransferAssessmentIT 1) + `JourneyNotificationSchemaIT` 간헐 1(단독 20/20) + `SubwayBindingMatchIT` 1(위 함정, 수정 후 13/13)

## ~~standalone-track PR-4 — 버스 위치 + 승차 시각 대조 (2026-10-07, L 의 4/5, #265)~~ 취소: 아래 "PR-4 revert" 참고
### 확정 (PLAN 과 다르게 간 것 포함)
- **대상 목록은 DB 가 소유**(PLAN 의 Redis 집합·AFTER_COMMIT 이벤트 대신): worker tick 이 `kind=TRACK`·ACTIVE 여정 중 (a) 현재 단계 WAIT_BUS 또는 (b) RIDE_BUS 이고 `vehicle_matched_at IS NULL` 을 읽는다. 시작·전이·종료마다 집합을 고칠 필요가 없고 빠뜨릴 길이 없다. 명령 트랜잭션·재전송 경로를 건드리지 않는다(PLAN 의 "apply 안에서 부르지 않는다"를 구조로 만족). 일반 여정은 대상 아님
- **판정 종료 표시 = `vehicle_matched_at`**: 고정이면 차량 칼럼 3개 + 시각, 못 찾음·포기·애매·사용자 해제면 차량 없이 시각만. 차 있으면 다시 판정 안 함 → 중복 tick·재전송 방어가 SQL 조건(`WHERE vehicle_matched_at IS NULL`)
- 차량 칼럼 4개(`vehicle_id` 포함)는 엔티티에서 `updatable = false` — 엔티티 저장(@DynamicUpdate 없음)이 worker 쓰기를 덮지 못한다. 쓰기는 `assignVehicle`/`finishVehicleUnmatched`/`resetVehicle` 부분 UPDATE 뿐. 복제(`copyTo`)에는 실림
- V61 에 PLAN 외 `journey_leg_vehicle_identity_check`(id·종류·출처 함께) 추가 — 운영 `vehicle_id` 비-null 0/972 행 확인 후
- 승차 시각 t0 = `journey_event` 에서 그 탑승 단계로 넘어간 APPLIED `CLIENT_LEG_TRANSITION_DETECTED` 의 `client_occurred_at`(서버 수신과 120초 넘게 벌어지면 `server_received_at`), 없으면 `activatedAt`
- 대조 시점 = t0 + 창 60 + 근접 간격 15 (창 안 늦게 떠난 두 번째 차를 본 뒤 고른다). 0대면 +30초 뒤 포기, 예산 소진이면 바로 포기
- 관찰: 기다리는 동안 노선 위치 60초, 승차 2정거장 안 접근 차 있으면 15초, 탄 뒤 대조 대기 중 15초. 노선 단위로 여정끼리 공유. 출발 = 직전 관측에서 안 지났고(앞 3정거장 안) 지금 지남(`Vehicle.isPast`: 순번 초과 또는 같은 순번에서 떠남 — 서울 stopFlag 0, 경기 stateCd 2, TAGO 상태 없음). 처음 본 차는 사건 아님
- 승차 순번: 서울 = 노선 후보 `boardingSeq`(+ `routeId`), 경기·TAGO = #267 표에서 승차 정류장(`sourceStartStopId`) 첫 등장 `seq`. TAGO 도시코드 = `TagoCityCodeLookup.cityCodeOfRoute`
- 예산: `BusApiQuotaPort.tryAcquire("track-bus-pos-{seoul|gyeonggi|tago}", journey.track.bus.position-budget.*)`(기본 2000/3000/20000). 서울은 이에 더해 기존 검색용 위치 경로(검색 몫 quota·차단기·캐시)를 그대로 탄다
- 위치 캐시(PR-5 용): 관찰이 받은 성공 관측을 Redis `track:bus:pos:{provider}:{routeId}` TTL 2분에 쓴다(`BusVehiclePositionCachePort`)
- 해제 API `POST /api/journeys/{id}/bus/vehicle/reset` → 204(지금 단계가 RIDE_BUS 아니면 409 `NOT_RIDING_BUS`). 다시 찾지 않음
- 스케줄러 `TrackBusVehicleWatchScheduler` = worker 프로필 + `journey.track.bus.enabled`(env `JOURNEY_TRACK_BUS_ENABLED`, 기본 false)
- 지표 `bus.position{provider,result}`(ok/limited/blocked/error/budget), `bus.match{provider,result}`(matched/ambiguous/none/budget/user-reset)
- 신규 의존성 없음
### 함정
- 실측(2026-10-07): 경기 `getBusLocationListv2` → `msgBody.busLocationList[]`(vehId·plateNo·stationSeq·stateCd, 숫자형). TAGO `getRouteAcctoBusLcList` → `items.item[]`(vehicleno·nodeord·nodeid·gpslati/long), 상태 칸 없음. 픽스처 `src/test/resources/bus/position/`
- 관찰 상태(직전 관측·출발 사건)는 worker 메모리 — worker 재시작 시 그 사이 탑승은 차량 없이 추적(수용)
- `TrackBusVehicleWatchServiceTest` 첫 판은 조회 3번을 기대했으나 탄 뒤 대조 대기 중에도 15초마다 본다(5번) — 의도대로
- `Snapshot.isOk()` 가 JSON 에 `ok` 로 실려 역직렬화를 깨지 않게 `@JsonIgnore`
- `journey_leg` 에 칼럼을 매핑했으므로 V59 를 나열하는 `@Sql` IT 13개에 V61 추가(PR-1 함정과 같은 작업)
### 좌표
- `TrackBusVehicleWatchService`(tick·collectTargets·poll·decide·boardedAt), `BusVehicleMatcher`, `BusDepartureDetector`, `BusPositionPort`+`BusPositionAdapter`+`RegionalBusLocationClient`, `RedisBusVehiclePositionCache`, `JourneyLegRepository.assignVehicle/finishVehicleUnmatched/resetVehicle`, `JourneyEventRepository.findAppliedTransitionInto`, `TrackBusVehicleResetService`, `JourneyBusVehicleController`
### 미결
- 자동 해제(고정 차량이 지나갔는데 사용자 이동 없음)는 후속(PLAN 대로)
- 서울 위치 조회는 검색 몫 quota(5000)도 함께 깎는다 — TRACK 사용량이 늘면 분리 검토
### 배포
- **V61 VPS 수동배치 필요** — `ddl-auto: validate` 라 앱 배포 **전에**. 켤 때 worker 에 `JOURNEY_TRACK_BUS_ENABLED=true`(api 에는 무의미 — worker 프로필 전용)
### 검증
- 신규: `BusVehicleMatcherTest` 5, `BusDepartureDetectorTest` 5, `RegionalBusLocationClientTest` 5(경기·TAGO 실측 픽스처 + 서울 매핑), `TrackBusVehicleWatchServiceTest` 8(관찰→고정, 유휴 60초, 애매, 0대 포기, 예산 포기, 판정 끝난 단계 제외, 기기 시계 의심, 서울 순번), `JourneyLegVehicleIT` 5(엔티티 저장이 차량 칼럼을 안 지움·판정 종료 고정·해제·제약), `RedisBusVehiclePositionCacheTest` 2, `JourneyBusVehicleControllerTest` 1 — 전부 통과
- 변이 확인: `vehicleId` 의 `updatable = false` 를 빼면 `JourneyLegVehicleIT.entitySaveKeepsVehicle` 실패 → 원복
- 전체 `./gradlew test --continue`: 2595 중 실패 12 = 기존 무관 10 + `RerouteRemainingPathOtpIT.otpGraphQlErrorIsEmptyWithoutOdsayFallback` 1(**변경 stash 한 main 에서도 실패** — 기존 무관, PR-3 실행 땐 통과했으니 시각 의존 간헐로 보임) + `JourneyLegVehicleIT` 1(전체 실행 중 testcontainers `TransactionException`, 단독 5/5 — `JourneyNotificationSchemaIT` 와 같은 간헐)

## #299 역 도착 응답 departed (2026-10-07, feat/subway-departed-trains, M)

### 확정
- 원천 = 위치 수집기(M7) 출발 사건 `SubwayTrainLogPort.findDepartures`(Redis `subway:dep:{date}:{line}:{dir}:{station}` ZSET, TTL 15m). 이슈의 "새 버퍼 필요" 전제는 틀림. 탑승 판정과 같은 조회 → trainNo 가 #293 과 맞음.
- 창 10분·최대 3대·trainNo 중복 제거(최신 사건). departedAt = event.estimate()(구간 가운데, KST offset). 행선지 = terminalId→statn_nm(요청 안 Map 캐시). trainType NORMAL/EXPRESS/SPECIAL → 일반/급행/특급. currentStationName = lastSeen 이 사건 from 이후일 때만.
- 방향 = 곧 오는 열차 ∪ 떠난 열차. label 은 곧 오는 열차 없으면 떠난 열차 행선지.
- 로그 조회 예외 → departed 빈 목록 + warn, trains 영향 없음.
- 서비스일 경계 04:00 — now 와 now−10m 의 서비스일이 다르면 둘 다 조회.

### 함정
- 운영 Redis 에 출발 사건이 있는 노선 = 1001~1009·1032·1065·1077·1092(2026-10-07 실측). 설정엔 1063·1067·1075 도 있지만 사건 0 → 위치 원천이 안 줌. 1081·1093·1094 는 설정에도 없음.

### 검증
- subway·arrival·api.subway·otp 패키지 292 / 실패 0. 신규 5(최근 순 3대·창, 행선지·종류·위치, 로그 실패, 서비스일 경계, trainType) + 컨트롤러 JSON.

### 배포
- 마이그레이션 없음. api 이미지 교체.

## standalone-track PR-4 revert — 단독 버스 차량 시각 대조 걷어냄 (2026-10-07, #265 결정 5차)
### 확정
- **#265 결정 5차(2026-10-07 13:47 KST): 단독 버스 추적은 차량을 특정하지 않는다.** 이유 = ①시각 대조는 "출발과 거의 동시에 탑승을 누른다"가 전제인데 실제로는 타고 한참 뒤 앱을 연다 → 엉뚱한 차 고정 ②같은 노선이면 어느 차든 진행이 같고 알릴 것은 "어디서 내리나"뿐 ③탑승 중 위치는 앱 GPS 를 노선 선에 투영(네이티브 버스 엔진 M5/M6)
- PLAN v2(PR #285)가 같은 분(13:47)에 올라와 결정 5차를 반영하지 못했고, PR-4(#296)는 그 PLAN 대로 구현·머지·배포(플래그 off)됐다 → 이 PR 로 코드 전부 revert(관찰·대조·위치 어댑터·Redis 위치 캐시·해제 API·`JourneyLeg` 차량 칼럼 매핑·설정)
- **V61 파일은 남긴다** — 운영이 이미 v61(2026-10-07 16:11 배포)이라 파일을 지우면 Flyway validate 가 "적용됐는데 로컬에 없음"으로 기동을 막는다. 칼럼 3개(`vehicle_id_type`·`vehicle_source`·`vehicle_matched_at`)는 nullable 이고 엔티티가 매핑하지 않아 아무도 안 쓴다. 정리가 필요하면 V62 drop 으로 따로
- 운영 영향 없음: 플래그 `JOURNEY_TRACK_BUS_ENABLED` 는 설정된 적 없다(관찰 스케줄러가 한 번도 뜨지 않음, `journey_leg.vehicle_id` 비-null 0)
### 함정
- 구현 전에 PLAN 만 보고 issue 최신 댓글(결정)을 다시 확인하지 않았다 — **PLAN 과 issue 결정이 같은 시각에 올라오면 issue 결정이 우선**인지 착수 전에 대조할 것
### 배포
- 마이그레이션 변화 없음(V61 유지). 다음 앱 배포에 실려 가면 끝
## standalone-track HANDOFF + 앱 설계 대조 (2026-10-07, #265)
### 확정
- PR-5 의 `busGuidance` 는 **넣지 않는다**(결정 5차: 단독 버스는 차량을 특정하지 않고 앱 엔진이 진행을 낸다. 남는 값 = 대기 예측 초·앱 `remainingStops` 뿐인데 둘 다 앱이 이미 가진다). 브랜치 `feat/standalone-track-pr5-bus-guidance` 의 wip 커밋 af2671a8 은 참고용으로만 남김(미푸시)
- HANDOFF(`docs/plan/standalone-track/HANDOFF.md`)는 결정 5차 기준. 버스 차량·해제·버스 안내 절 삭제
- nextroute-mobile `docs/plan/home-ride-tracking/DESIGN.md` 와 대조한 어긋남 5개를 HANDOFF §5 에 적음: ①버스 시작 id 공간(앱 = 서울 routeId·stopId·seq, 서버 = OTP GTFS) ②지하철 시작 id 공간(앱 = 서울 stationId·lineId, #283 stations-ahead) ③열차 선택 시점(앱 = 시작할 때, 서버 PR-3 = 시작한 여정의 대기 단계 안) ④후보(앱 = 방금 떠난 3대+곧 오는 2대, 서버 = 곧 오는 2대) ⑤탑승 후 시작(앱 `[탔어요]`, 서버 = 대기 단계부터)
### 좌표
- 떠난 열차 원천 후보 = `SubwayTrainLogPort.findDepartures`(M7 열차 로그). 지하철 서울 id ↔ GTFS = #283 `SubwayPatternStationMatcher`. 서울 버스 ↔ GTFS = `OtpSeoulIdentityResolver` 규칙의 역(`1:BR_TAGO_SEB{9}`·`1:BS_TAGO_SEB{9}`, 공항버스 `_U/_D` 접미사 주의)
### 미결
- 위 5개를 맞추는 서버 PR(시작 입력 확장 + 시작 시 열차 확정 + 떠난 열차 후보 + 탑승 후 시작) — 범위가 PLAN 밖이라 티어 판단 필요
- PR-2 조회 3개 API 는 앱이 기존 API 를 쓰면 정리 대상
- ~~HANDOFF §5 의 "맞추는 방향(서버)" 열(시작이 앱 id 수용 = B안)~~ 취소: 같은 시각 올라온 issue #298·#299 를 못 보고 썼다. 사용자 결정(2026-10-07) = **#298 A안**(앱이 쓰는 응답에 GTFS id 싣기). §5 를 이슈 기준으로 고치고, "시작 직후 곧 오는 열차 trainNo 로 바로 선택 가능 / 떠난 열차는 422(#299 에서 같이)"를 답으로 적음
## gtfs-id-exposure — 역·정류장 응답에 GTFS id (2026-10-07, M, #298 A안)
### 확정
- 시작 API(#290) 계약은 그대로. 앱이 쓰는 응답에 칸만 추가: `NearbyBusStopResult.gtfsStopId`, `StopRouteResult.routeGtfsId`, `RouteStopsResult.routeGtfsId`·`RouteStop.gtfsStopId`, `NearbySubwayStationResult.gtfsStopId`, `SubwayStationsAheadResponse.boardGtfsStopId`·`Station.gtfsStopId`·`Station.routeGtfsId`
- 버스 = 규칙(`OtpGtfsIds`: 9자리 숫자 → `1:BS_TAGO_SEB{id}`·`1:BR_TAGO_SEB{id}`, 아니면 null). 공항버스 `_U/_D` 는 `TrackPatternSelector.routeMatches` 가 흡수(방향은 승차 뒤 하차 순서가 가름)
- 지하철 = #283 대응 재사용: OTP 패턴 쿼리에 `gtfsId` 추가 → `RailPattern.Stop.gtfsId` → `StationsAheadCalculator.Stop.gtfsStopId`. `Station.routeGtfsId` = 대표 꼬리(`representative`) 패턴의 노선 — 남은 역 목록은 한 대표 패턴의 공통 앞부분이라 목록 안 역은 모두 같은 노선이다
- 근처 지하철역 = `SubwayGtfsStopIndex`(캐시만: `SubwayLinePatternService.cachedPatterns`, OTP 호출 0). 기동 워밍업 전엔 null
- 서울만(이 API 들은 서울 데이터). 경기·지방은 정류장이 앱 흐름에 들어올 때 같은 방식으로
- 생성자 호환: `RailPattern.Stop`·`StationsAheadCalculator.Stop`·`Ahead` 는 옛 생성자를 남겼다(시험·픽스처 무변경)
- PLAN 의 "HANDOFF 갱신"은 HANDOFF 가 아직 main 에 없어(#297 미머지) **#297 브랜치에서** 한다
### 검증
- 라이브(운영 OTP 터널, 읽기만, 커밋 안 함): 2호선 내선 패턴 25개, 정차 130/130 에 gtfsId. 강남(`1:RS_ACC1_S-1-0222`) → 4역 뒤 gtfsId 로 `TrackPatternSelector.select` = `…02-1I::13`. 서울 버스 규칙 id 4개 전부 `stop(id)` 존재(패턴 3~11), 640 노선 `1:BR_TAGO_SEB100100093` 이 그 정류장 패턴에 있음
- 신규·갱신 시험: `OtpGtfsIdsTest` 2, `StopSelectionServiceTest.carriesGtfsIds`, `GetNearbyBusStopsUseCaseTest.nearbySubwayCarriesGtfsStopId`, `SubwayGtfsStopIndexTest` 2, `SubwayStationsAheadServiceTest`(board·역 gtfs id·routeGtfsId), `OtpSubwayRoutePatternAdapterTest`(gtfsId 있음/없음), `SubwayStationControllerTest`(JSON 경로), `TrackPatternSelectorTest.airportBusSuffix`
### 배포
- 마이그레이션 없음. 응답 칸 추가만(기존 앱 무영향)
- 전체 `./gradlew test --continue`: 2602 중 실패 12 = 기존 무관 10 + `RerouteRemainingPathOtpIT` 1(main 에서도) + `JourneyLegVehicleIT` 1(#296 의 IT, revert #300 미머지라 아직 main 에 있음 — 전체 실행 간헐, 단독 통과). 이 PR 새 실패 0

## 지하철 열차 선택 — 방금 떠난 열차도 받기 (2026-10-07, S, #299 후속)
### 확정
- #301 은 역 도착 응답에 `departed` 만 더했고 `train-selection`(#293)은 실시간 도착 목록만 검증해 떠난 열차가 422 였다. 선택 검증에 "같은 역(대기 단계 `startStopId`)·방향(`fromWayCode`)을 10분 안에 떠난 열차"를 더함 — 원천 = `SubwayTrainLogPort.findDepartures`(#301 과 같은 조회·같은 10분 창). 운행일 = 그 출발 사건이 나온 운행일(04:00 경계에서 지금 운행일과 다를 수 있다)
- 출발 로그 실패 = 422(앱이 목록을 다시 받는다). 지표 `subway.selection{result=selected-departed}`
### 검증
- `SubwayTrainSelectionServiceTest` 10/10(신규 2: 떠난 열차 → 전날 운행일로 확정 / 어디에도 없음·로그 실패 422), `SubwayTrainSelectionIT` 6/6, `JourneySubwaySelectionControllerTest` 4/4, `SubwayStationArrivalQueryServiceTest` 14/14
### 배포
- 마이그레이션 없음. api 교체

## 지하철 열차 고르면 바로 링 (2026-10-07, M, #304)
### 확정
- 링 대상 질의(`findRingTargets`)에서 `USER_SELECTED + last_movement_seq IS NULL` 제외 조건 삭제. 안내 조립(`JourneySubwayGuidanceComposer`)의 `isSelectedBeforeMovement()` → pending 분기 삭제(링이 아직 없을 때 pending 은 그대로)
- **상류 열차 = 이슈 제안안**: 이동 관측 전 사용자 선택이면 링을 **승차역(순번 0)부터** 센다(`SubwayRingContext.startSequence`, 갱신기가 `isSelectedBeforeMovement()` 로 정함). 승차역 구간은 진행률·보간 상한(`progressTarget`) **0 고정**, 도착 예정 시각은 싣는다. `remainingStations` = 탈 정거장 수(승차역 제외 = `alightingSequence`). 새 phase 없음(`RIDE_SUBWAY` 그대로) — 앱 레이아웃 추가 불필요
- 승차역 도착(arvlCd=1 / 위치 ARRIVED)·출발 → 바로 다음 역 구간 0. 승차역에서 1.00 을 찍지 않는다(`anchored` 에서 넘김)
- 방금 떠난 열차: 승차역 도착 목록에 없으면 위치 폴백이 승차역 뒤 역을 가리켜 그 역으로 바로 건너뛴다(기존 `fromPosition` 규칙)
- 직전 링이 있으면 시작점은 안 쓴다 — 이동 관측이 나중에 와도 링은 이어진다. Redis 유실 뒤 이동 관측이 있으면 예전대로 1 부터
- **첫 링 = 다음 tick(5초)**. api 에서 링을 직접 돌리지 않음: 링·push 플래그가 worker 전용 env 라 api 에선 push 가 안 나가고, api 가 먼저 링을 저장하면 worker 의 `enqueueIfChanged(previous, state)` 가 "변화 없음"으로 첫 push 를 놓친다. 배치 상한 100 > 진행 중 여정 수라 새 행은 다음 tick 에 잡힌다
- `SubwayRingPushRelayTxService` 는 `isBound()` 만 본다 — 수정 불필요 확인
### 함정
- 갱신기 `processOne` 에 `target < 1 → return` 가드가 있어 승차역(0) 링이 저장되지 않았다 ← 계산기 단위 시험은 통과, `SubwayRingIT` 신규 케이스가 잡음 / 가드 = `target < 0`(체인 못 씀만 거름)
- 계산기의 `Math.max(target, 1)` 두 곳(`targetSequence`·`anchored`)도 0 을 1 로 올려 버린다 — 0 허용으로 바꿈
### 좌표
- `SubwayRingCalculator`(`BOARDING_SEQUENCE`·`capOf`·`remainingOf`), `SubwayRingUpdateService.processOne`, `SubwayRingContext`(5인자 생성자 = 시작 1, 기존 호출 무변경)
### 검증
- `SubwayRingCalculatorTest`(신규 Nested 6), `JourneySubwayGuidanceComposerTest`(신규 2), `SubwayRingIT` 14/14(신규 1: 선택 직후 첫 링 = 승차역·남은 2·진행 0·ETA 있음), `SubwayTrainSelectionIT` 6/6(선택 즉시 링 대상으로 기대 뒤집음), `SubwayRideScenarioIT` 9/9, `SubwayBoardingEvidenceServiceTest`·`SubwayRingPush*Test` 통과
- 일회용 DB(r304-pg, 개발 DB schema-only V58 + flyway 이력 → V59·V60 자동) + redis + 더미 env 5개(GONG_API·KAKAO_REST_API_KEY·SEOUL_BUS_USAGE·SEOUL_SUBWAY_MASTER·SEOUL_SUBWAY_ROUTE)
### 배포
- 마이그레이션 없음. api(조립)·worker(링 대상·계산) 둘 다 교체
- 전체 `./gradlew test --continue`: 2587 중 실패 12 = 기존 무관 11(`JourneyEvalReadPathIT` 2·`JourneyEvaluationIT` 7·`JourneyTransferAssessmentIT` 1·`RerouteRemainingPathOtpIT` 1) + `JourneyNotificationSchemaIT` 1(전체 실행 중 "Unable to rollback against JDBC Connection", 단독 20/20 통과 = 간헐·기존 무관). 이 PR 새 실패 0

## 지하철 링 버전 + 전역 진행률 되감김 (2026-10-07, M, #307·#306)
### 확정
- #306 조사: 서버 링은 뒤로 가지 않았다 — `subway_ring_push_outbox`(토큰 없어 SKIPPED여도 계산된 화면 그대로 남음) journey 158 프레임 = 방배→사당→낙성대(20:53:13~20:55:59)→서울대입구→봉천. 앱의 20:54:18 `사당` 은 옛 스냅샷이 늦게 덮은 것으로 추정. 원인 증거·결론은 이슈 댓글
- `guidanceVersion` = 링 화면 마지막 변경 시각(epoch millis). 카운터 기각(링 키가 고정 세대마다 바뀌어 0 으로 돌아감). 변경 판정 = `SubwayRingPushDecider.decide().isPresent()`(push 와 같은 기준). 같은 millis 는 +1. Redis 옛 값(칸 없음)=0 → 다음 tick 에 부여
- 스냅샷 최상위 `guidanceVersion` 은 레코드 칸이 아니라 `@JsonProperty` 파생 메서드(`subwayGuidance.version`) — `withEta` 재생성에서 떨어질 위험 없음, 기존 생성자 무변경
- `afterGuidanceVersion` 은 기존 두 값과 같은 `<=`. 셋 다 null 이면 200. 링 없으면 0
- ETA 는 버전에 안 넣음(조회 시점 계산값). 첫 링을 선택 응답에 싣는 안도 안 함(#304: api 가 먼저 만들면 첫 push 유실)
- 진행률 버그: `fromArrival` 의 `PREV_DEPARTED/ENTERING/ARRIVED` 가 같은 구간에서 반복될 때마다 0 재앵커 → 앱 링 15~30초마다 0 으로 되감김(journey 158 outbox: 낙성대 구간 4프레임 연속 0.0000, base 만 이동). 같은 구간이면 `reanchored`, 초 없으면 `freeze`, 첫 관측만 0
### 함정
- 앱 보간 공식 확인(`nextroute-mobile src/features/live-activity/navigation-live-activity.tsx:126-137`): base 시점 진행률 → ETA 시점 progressTarget 직선. 그래서 서버가 base 진행률을 0 으로 다시 주면 그대로 되감긴다
### 좌표
- `SubwayRingCalculator.fromPreviousStation`, `SubwayRingUpdateService.guidanceVersionOf`, `SubwayRingState.withGuidanceVersion`, `JourneySnapshot.guidanceVersion()`, `JourneyController.unchanged`
### 검증
- 회귀 시험 3건(`SubwayRingCalculatorTest$RepeatedPreviousStation`)은 수정 전 코드에서 실패·수정 후 통과 확인
- `SubwayRing*`·`JourneyControllerTest`·`JourneySubwayGuidance*`·`JourneySnapshot*`·`SubwayRideScenarioIT`·`SubwayTrainSelectionIT` 180/180, `RedisSubwayRingAdapterIT` 7/7(버전 왕복 + 칸 없는 옛 값 = 0)
### 배포
- 마이그레이션 없음. worker(버전 저장·계산기) → api(스냅샷·파라미터) 순
- 전체 `./gradlew test --continue`: 2596 중 실패 12 = 기존 무관(JourneyEvalReadPathIT 2·JourneyEvaluationIT 7·JourneyTransferAssessmentIT 1·RerouteRemainingPathOtpIT 1·간헐 JourneyNotificationSchemaIT 1) — #304 때와 같은 구성, 새 실패 0

## #313 track 응답에 실시간 조회 id (2026-10-07, feat/track-realtime-ids, M)

### 확정
- Stop += distanceMeters·arrivalStopId·arsId·arrivalStationId·lineId·lineName, Direction += arrivalRouteId. 못 풀면 null.
- 버스: `OtpSeoulIdentityResolver.busStopArrivalId/busRouteArrivalId`(신규 공개, 기존 메서드 동작 불변) — SEB=DB 존재 확인, GGB=9자리, 그 밖 TAGO 접두사 포함(`ICB121000541`). 버스 도착 API 가 id 모양으로 원천 선택.
- 지하철: StopsNear 에 `routes{shortName}` 추가(운영 확인: 강남(2호선)→[서울2호선×2], 방향별 route 라 중복 → 중복 제거). shortName→lineId = `SubwayRoutePatternAssembler.lineIdOf`(명시표), 역 = `SubwayPatternStationMatcher`. 호선마다 한 줄.
- `TransitPatternPort.stopsNear` 반환 = `List<NearStop(stop, distanceMeters, routeShortNames)>`.

### 함정
- 같은 물리 정류장이 SEB·GGB·ICB 로 여러 번 온다(fixture stops-near-gangnam) — 기존 동작, 이번엔 안 합침
- 스크래치 clone 에서 journey 패키지 IT 248 실패 = DB 인증(`${POSTGRES_USER}`) 컨텍스트 로드 실패, 기존 무관

### 검증
- 단위: journey·route·subway·api.journey·otp 패키지 1430 / 실패 0(IT 제외). 신규 TrackRealtimeIdResolverTest 6, TrackSelectionQueryServiceTest +2, OtpTransitPatternAdapterTest stopsNear(routes·distance), JourneyTrackControllerTest JSON.

### 배포
- 마이그레이션 없음. api 이미지. 플래그 JOURNEY_TRACK_ENABLED 는 off 그대로(켜는 건 별도 결정).
## 단독 추적 하차 선택 노선 선 API (2026-10-07, M, #312)
### 확정
- `GET /api/journeys/track/routes/{routeGtfsId}/shape?from&to?&pattern?` → `{points:[{x,y}], quality: SHAPE_OK|STOP_LINE}`. 대안(alightStops 에 형상 싣기)은 안 함 — 기존 응답 계약을 안 건드림
- slice 는 `TrackLegFactory.geometry` 그대로 재사용 → 시작 후 안내 선과 같은 점열(테스트로 고정)
- 패턴 고르기: `to` 있으면 시작과 같은 `TrackPatternSelector.select`(가장 짧은 구간 패턴), 없으면 하차 후보 조회와 같은 `branchFor` + 한 바퀴 끝(= alightStops 마지막 정류장)
- 형상 못 자르면 승차~하차 정류장 직선 + `STOP_LINE`. `LegGeometry` 의 "가짜 직선 금지"는 안내 진행 판정용 규칙이고, 이 API 는 품질을 명시하므로 이슈 요구대로 직선을 준다
- 상세 정류장 수 ≠ 정류장 패턴 정류장 수면 `TRACK_PATTERN_UNAVAILABLE`(시작과 같은 거절, 그래프 섞임 방지)
### 좌표
- `TrackSelectionQueryService.shape`/`shapeOf`, `TrackViews.Shape`·`ShapeQuality`, `JourneyTrackController.shape`
### 검증
- `TrackSelectionQueryServiceTest` 9/9(신규 4: 한 바퀴 끝·to slice·STOP_LINE·422/패턴 불일치), `JourneyTrackControllerTest` 6/6(신규 1 + 인증 1줄), `TrackLegFactoryTest` 7/7, `TrackJourneyStartServiceTest` 10/10
- journey 패키지 단위 테스트 전부 통과. `*IT` 253 실패 = 스크래치 clone 에 DB 자격증명 없음(`password authentication failed for user "${POSTGRES_USER}"`) — 환경, 이 변경 무관(DB 미접촉)
### 배포
- 마이그레이션 없음. api 만 교체. 플래그 `journey.track.enabled` 그대로(꺼지면 404)
## 지하철 링 ETA = 앞 열차 실측 구간시간 (2026-10-07, M, 해결안 3)
### 확정
- **원칙 변경(사용자 결정)**: "정적 값·중위값으로 채우지 않는다" → "오늘 실제로 지나간 열차의 실측은 쓴다". 시간표·정적 소요시간은 여전히 안 씀
- 근거 실측(Redis `realtime:subway:snapshot` 15초 표본, 22:38~23:40 전 노선 63만 행, "실제 도착" = 같은 원천의 첫 도착(1, 없으면 0) 관측): 전역 출발(3) 뒤 도착까지 API `barvlDt` 치우침 +54초·오차 55초·30초 초과 80% vs 최근 앞 열차 3대 중앙값 치우침 0·오차 15초·24%, 커버리지 82%. 노선별 1호선 85→13, 2호선 48→8, 4호선 70→15, 9호선 62→9, 5·7호선 38→21초, 공항·GTX-A 57~70초(약함). 신분당·공항·GTX-A 는 API 초 자체가 없음
- 기각한 해결안 1·2("처음 본 시각 + 초"): 12분 2호선 표본에서 전체 오차 38→43초로 악화 — 전역 정차(5) 중엔 ETA 가 밀리는 게 맞고, 2역 이상 전(99)은 오히려 나빠짐. Codex 리뷰(여정별 기록 기각·위치 원천 섞기 위험·ETA 보존·유효기간 전달·ETA 경과 규칙) 반영
- 수집기(worker)가 열차 단위로 기록: 그 역 행 `arvlCd=3` 처음 본 `recptnDt` = 출발, `1`·`0` = 도착 → 소요시간 표본(0<d≤900초) 최신 3개. Redis `subway:seg:dep:*`(hash, 30분) / `subway:seg:dur:*`(list, 3시간), 각 Lua 원자
- 링: `3` + 표본 → 예정 = 출발 처음 본 시각 + 중앙값, 앵커 기준 = 출발 시각, 같은 예정이면 링 유지(push·버전 안 흔들림), 예정 경과 → 0.90 hold(ETA null, NORMAL), 유효기간 = 예정 + 120초. 표본 없음 → API 초 안 쓰고 기존 STALE 폴백. `4·5` → 진행 hold(ETA null, 상한 = 지금 값, NORMAL). `99`·`0/1/2` 그대로
- 위치 API 역할 불변(도착 행 없을 때 구간 전환 폴백)
### 함정
- hash 마지막 필드를 HDEL 하면 키가 사라져 TTL -2 — 시험은 도착 전에 TTL 확인
- 기존 시험 "전역 진입·도착에도 진행이 오른다"는 새 규칙(정차 중 hold)과 반대라 교체
- hash TTL 은 키 전체라 다른 열차가 연장 → 도착 놓친 열차의 옛 출발 기록이 남는다 → 15분 넘은 값은 새 출발이 덮고, 900초 초과 소요시간은 버림
### 좌표
- `SubwaySegmentTimePort`·`RedisSubwaySegmentTimeAdapter`·`SubwaySegmentTimeRecorder`(신규), `RealtimeSubwayCollector.collect`, `SubwayRingSignalReader.measured`, `SubwayRingCalculator.fromPreviousStation/fromMeasured/hold`, `SubwayRingObservation.measured`
### 검증
- `SubwayRingCalculatorTest` 37(신규 `MeasuredSegment` 6 + 정차 hold), `SubwayRingSignalReaderTest` 4, `SubwaySegmentTimeRecorderTest` 2, `RedisSubwaySegmentTimeAdapterIT` 4, `SubwayRingIT`(실측 예정 케이스), Subway* 전체 549/549
### 배포
- 마이그레이션 없음. worker 만(수집기·링). 표본은 배포 후 앞 열차가 지나가며 쌓인다(처음 수 분 STALE 폴백 많음). 끄기 = `realtime.subway.segment-time.enabled=false`(기록 중단 → 표본 만료 후 STALE 폴백)
- 전체 `./gradlew test --continue`: 2613 중 실패 12 = 기존 무관(JourneyEvalReadPathIT 2·JourneyEvaluationIT 7·JourneyTransferAssessmentIT 1·RerouteRemainingPathOtpIT 1·간헐 JourneyNotificationSchemaIT 1), 새 실패 0
- 🔴 배포 직후 함정(2026-10-08 00:14): 첫 표본이 전부 15초 ← 재시작 첫 회차에 이미 출발해 있던 열차가 "처음 본 출발"로 잡힘(수집 주기만큼). 매일 05:30 수집 재개 때도 같음 / 가드 = 출발은 직전 회차 코드가 4·5·99 일 때만(전이를 봤을 때만) 기록, 직전 상태는 기록기 메모리(worker 단일). 잘못 쌓인 `subway:seg:*` 는 재배포 직후 삭제
---

## 2026-10-07 regional-ride-gtfs-stop-count — 경기·TAGO 탑승 위치를 앱의 계획 정류장 목록으로 센다 (S, #264 PR-4 후속)

### 확정
- 앱의 남은 정류장 수는 **검색 스냅샷의 GTFS 정류장 목록**(`SubPathResult.stations`, 지오메트리 `snapshotBusStops` 와 같은 원천)으로 센다. 서버도 같은 목록에서 거슬러 올라가 지금 정류장 id 를 찾고, 그 id 를 #267 표에서 찾는다(`JourneyPlannedBusStopReader` → `RegionalRideLocator.walkBackOnPlanned`).
- 계획 목록의 첫·끝이 표의 승차·하차 정류장과 같을 때만 쓴다. 못 읽거나 안 맞으면 예전 규칙(표에서 `waypoint=true` 만 빼고 세기)으로 물러난다 — 회귀 없음.
- 기점(`UpcomingStopWindowResolver.scanRegional`)은 앱 목록에 있는 정류장만 연다(`Position.isAlightable`). 앱이 모르는 정류장은 수락 때 자를 위치가 없다.
- 수락 자르기(`RideTruncationResolver.resolveRegional`)는 목표·현재가 앱 목록에 없으면 `stop-unjoined`.

### 함정
- TAGO 에는 가상점 표시가 없는데 **GTFS 에 없는 실제 정류장**이 있다(대전 1001 둔곡교차로 — 도착 정보가 나오는 진짜 정류장, 2026-10-07 실측). 예전 규칙은 이 칸을 한 정거장으로 세어, 그 칸이 현재~하차 사이에 있으면 위치가 하차 쪽으로 밀렸다. 표본(#264 2026-10-06 댓글) TAGO 패턴 13개 중 7개에 1~3개.
- 이 칸이 승차~현재 사이에 있으면 예전 규칙도 맞는다(거슬러 오르는 구간 밖). 시험 픽스처는 현재~하차 사이에 둬야 결함이 재현된다.

### 좌표
- `application/journey/service/JourneyPlannedBusStopReader.java`(신규), `RegionalRideLocator.java`(`plannedStops`·`walkBackOnPlanned`·`Position.planned/isAlightable/plannedIndexOf`), `UpcomingStopWindowResolver.java:195`, `RideTruncationResolver.java:154`

### 검증
- `RegionalRideLocatorTest` 7/7(신규 4), `RideTruncationResolverTest` 14/14(신규 1), `UpcomingStopWindowResolverTest` 12/12, `JourneyPlannedBusStopReaderTest` 3/3(신규)
- 전체 `./gradlew build`(일회용 postgis·redis): 2,411건 중 실패 10 — 전부 기존 무관 클래스(`JourneyEvalReadPathIT`·`JourneyEvaluationIT`·`JourneyTransferAssessmentIT`, #268 때 main 에서 동일 실패 확인)
## 2026-10-07 경기 GBIS 그래프 운영 적용 (#275 후속)

### 배포
- ✅ compose.yaml 4곳 + compose.otp-national.yaml 1곳 graphVersion 치환(diff 로 OTP 5줄만 바뀐 것 확인) → otp 재생성 12:56:56→12:57:53 healthy(새 graph.obj 마운트 확인, RSS 3.76GiB/4.39GiB) → api·worker 재생성. 백업 `*.bak-20261007-gbis`. 마이그레이션 없음.
- 동시 배포: 12:59 다른 세션이 api·worker 를 `nextroute:20261007-125927-21371b27`(#275 머지 커밋 포함) 로 재배포 + `REGIONAL_BUS_CATALOG_ENABLED`. 그 세션의 compose 백업(12:53:08)이 이미 내 치환을 담고 있어 덮어쓰기 없음 — 최종 compose 에 둘 다 존재.
- `형상 마킹 ACTIVE` 기동 로그 문구는 현재 main 에 없음 → 확인은 컨테이너 env(`ROUTING_OTP_GRAPH_VERSION`)·`/otp/coverage-index.json` graphVersion 일치 + 실검색으로 대체.
- 롤백: 백업 두 파일 복원 → otp(두 파일로) → api·worker 재생성. 이전 그래프 디렉터리 `...-shaped-g035004114e7b/` 보존.

### 검증
- 운영 OTP(터널): 88·G7426·900·M6410 등 경기 버스 leg 16개 legGeometry GBIS 선 30m 내 100%, 최대 1m. otp·api ERROR 0(10분).
- 앱 `/api/route/search`(운정→신논현, 200, 1.15s): G7426·마을 077 subPath polyline GBIS 선 30m 내 100%, 최대 1m.

## 2026-10-09 subway-arrivals-board PR-1 (#317 열차 위치)

플랜 `docs/plan/subway-arrivals-board/PLAN.md` §3. 브랜치 feat/subway-arrivals-train-position (스크래치 clone).

### 확정
- 위치 API `trainSttus=3`(전역출발) = 그 행 `statnId` 역의 **바로 전역**을 떠나 statnId 로 가는 중(사용자 확정). 역 도착 응답은 (prev(X), DEPARTED) 로 그린다. M7 트래커·링은 여전히 이 값을 근거로 안 쓴다(별건)
- 열차번호 정규화 불필요 — 도착 btrainNo ↔ 위치 trainNo 16/16(2026-08-15 항목). 플랜의 "실측 선행" 단계 삭제
- 위치 신선도 = `SubwayPositionProperties.freshnessWindow`(5분) 재사용. 180초는 `receivedAt` 이 "원천 시각이 바뀐 마지막 시각"이라 장시간 정차 열차를 놓친다
- 반대 방향 제거 조건 = 반대 방향 관측이 신선 **그리고** (이 방향 관측 없음 또는 더 오래됨)
- 플랜 편차: `SubwayResolvedPatternCache` 를 따로 빼지 않았다. `SubwayLineOrder` 가 `SubwayStationsAheadService.resolvedPatterns`(같은 패키지)를 직접 써서 캐시를 공유한다 — 추출하면 stations-ahead 테스트 생성자까지 바뀌는데 얻는 게 없다

### 함정
- 급행 건너뜀 판정 첫 구현이 틀렸다: "X 쪽으로 가다 다른 후보를 먼저 만나면 탈락"을 candidate 가 **없는** 패턴(급행)에도 적용 → 완행 직전 역까지 탈락해 늘 모름 ← 가드: candidate 가 그 패턴에 실제로 나올 때만 판정(`SubwayLineOrderTest.expressSkipDoesNotMakeItAmbiguous`)
- 스크래치 clone 에서 `@SpringBootTest` IT 는 DB 가 필요하다 → 새 Redis IT 는 컨텍스트 없이 어댑터만 testcontainers Redis 에 붙였다(`RedisSubwayTrainLogAdapterLastSeenAllIT`)

### 좌표
- 위치 해석 `application/arrival/service/SubwayTrainPositionResolver.java`
- 노선 순서 `application/subway/service/SubwayLineOrder.java` (cachedPatterns 만, 미스 시 단일 스레드 백그라운드 적재 1회)
- 일괄 조회 `SubwayTrainLogPort.lastSeenAll`(기본 구현=한 대씩) / Redis HMGET 오버라이드
- 스냅샷 필드 `SubwayRealtimeTrain.prevStationId`(statnFid)·`currentStationName`(arvlMsg3) — `RealtimeSubwayCollector.toTrain`, `SubwayRealtimeArrivalReader.toTrain`

### 배포
- api + worker(스냅샷 필드는 worker 수집기가 채움). 순서 무관 — 스냅샷 JSON 은 NON_NULL·필드 추가만. 마이그레이션 없음

### 검증
- `./gradlew compileJava` 통과
- 집중: `./gradlew test --tests '*SubwayLineOrderTest' --tests '*SubwayTrainPositionResolverTest' --tests '*SubwayStationArrivalQueryServiceTest' --tests '*SubwayStationsAheadServiceTest' --tests '*SubwayStationControllerTest' --tests '*SubwayRealtimeArrivalReaderTest' --tests '*RedisSubwayTrainLogAdapterLastSeenAllIT'` → 52/0
- 전체 단위: `./gradlew test --tests '*Test'` → **2124/0**. 컨텍스트 IT(`*IT`)는 스크래치 clone 에 DB 가 없어 미실행(기존 무관)
- 실호출은 배포 후(2호선 강남·수원 하행·수인분당 1역) — 미실행

## 2026-10-09 subway-arrivals-board PR-2 (#317 노선도 역 목록 + #318 초 단위)

플랜 `docs/plan/subway-arrivals-board/PLAN.md` §4 (플랜 파일은 PR-1 #322 에 있음). 브랜치 feat/subway-arrivals-line-strip.

### 확정
- **GTFS 계획 시각은 초 단위다**(분 반올림 아님) — 운영 fixture 실측: 9호선 정차 25초, 신논현→사평 115초, 5호선 강동 정차 40초. 플랜 §8-2 "거짓 정밀도" 우려 해소
- 오는 쪽 역(behind) = 같은 방향 패턴에서 승차역 **앞** 머리를 가까운 역부터 뒤집어 남은 역과 같은 규칙(부분수열 → 소수 패턴 → 공통 접두)으로 자른다. 끝 사유 FULL/ORIGIN/BRANCH/UNKNOWN
- 도착 응답 경로는 `cachedPatterns` 만 — 비면 `SubwayLinePatternService.loadLater`(단일 스레드·키당 1회) 후 빈 노선도
- 플랜 편차: `LineStrip` 에 `aheadKeys`·`nextOf` 를 넣지 않았다. PR-3 는 PR-1 의 `SubwayLineOrder.nextOf` 로 충분하다
- 플랜 편차: PR-2 는 PR-1 에 의존하지 않게 만들었다(독립 브랜치, 스택 금지). PR-1 `SubwayLineOrder` 의 자체 지연 적재기와 `loadLater` 가 겹친다 → PR-3 에서 `loadLater` 하나로 합친다

### 좌표
- 계산 `StationsAheadCalculator.behind`/`heads`/`seconds`, `Ahead` 에 초 3개
- 서비스 `SubwayStationsAheadService.strip`(implements `GetSubwayLineStripUseCase`)
- 응답 `SubwayStationArrivalsResponse.Direction` 4필드 + `StripStation`/`BehindEnd`/`LineStrip`, `SubwayStationsAheadResponse.Station` 초 3개

### 검증
- 운영 fixture 프로브(삭제함): 강남 내선 종합운동장·삼성·선릉·역삼(FULL, 450/330/180/60초), 수원 하행 당정·의왕·성균관대·화서(급행 패턴에도 FULL), 가산디지털단지 상행 금천구청·독산(BRANCH), 김포공항 9호선 상행 개화(ORIGIN), 방화 하행 없음(ORIGIN)
- 전체 단위 `./gradlew test --tests '*Test'` → **2120/0**. 컨텍스트 IT 미실행(스크래치 clone DB 없음, 기존 무관)

### 배포
- api 만. 마이그레이션 없음

## 2026-10-09 subway-arrivals-board PR-3 (#317 열차별 구간 앵커 + 지난 열차 제거)

플랜 §5. 브랜치 feat/subway-arrivals-train-segment = PR-1(#322) + PR-2(#323) merge 위 커밋. **draft — #322·#323 머지 후 main 위로 rebase**(스택 금지 규칙상 그 전엔 머지하지 않는다).

### 확정
- 구간은 출발한 열차(status=DEPARTED)에만. to = `SubwayLineOrder.nextOf(from)`
- departedAt = #316 구간 실측의 "전역 출발 첫 관측"(`SubwaySegmentTimePort.departedAt`, 키 = 도착하는 역) → 없으면 **POSITION 원천일 때만** 위치 API 상태가 바뀐 시각. ARRIVAL 확인 시각은 상태가 그대로여도 갱신돼 출발 시각이 아니다 → 구간 없음
- expectedAt = departedAt + 최근 3대 실측 중앙값(MEASURED) → 없으면 + GTFS 계획 초(SCHEDULED, `SubwayLineOrder.runSeconds` = 두 역이 붙은 최다 trip 패턴). 링 원칙(오늘 실측 우선, 정적 값은 표본 없을 때만·출처 표시)과 같다
- 지난 열차 = (위치 API 가 조회역 출발 & 도착 행보다 최신) 또는 (현재 역 ∈ 하류 3역 & ∉ 상류 4역·조회역). 판정 예외는 "안 지났다"
- PR-2 노트의 "loadLater 하나로 합친다" 수행: `SubwayLineOrder` 의 자체 적재 스레드를 지우고 `SubwayLinePatternService.loadLater` 위임

### 좌표
- `application/arrival/service/SubwayTrainSegmentResolver.java`
- `SubwayLineOrder.runSeconds`
- `SubwayStationArrivalsResponse.Train.segment` / `Segment` / `SegmentSource`, `SubwayTrainPositionResolver.Placed.segment`

### 검증
- 집중: SegmentResolver 9, LineOrder 7, 도착 서비스 21(+2: 앵커·위치 출발 제거), 컨트롤러 6(segment JSON), PositionResolver 8
- 전체 단위 `./gradlew test --tests '*Test'` (PR-1+PR-2+PR-3 합본) → **2150/0**. 컨텍스트 IT 미실행(스크래치 clone DB 없음, 기존 무관)

## 2026-10-09 subway-arrivals-board PR-4 (#317 떠난 열차 대체 + 선택 허용)

플랜 `docs/plan/subway-arrivals-board/PLAN.md` §6 (플랜 파일은 PR-1 #322). 브랜치 feat/subway-arrivals-departed-fallback.

### 확정
- **사용자 결정: 화면에 보인 떠난 열차는 원천과 무관하게 전부 고를 수 있어야 한다.** 그래서 출발 조회 창구를 `SubwayDepartureLookup` 하나로 모았다 — 역 도착 응답 `departed()` 와 열차 선택 `departedServiceDate` 가 둘 다 이것만 쓴다. 같은 열차가 두 원천에 있으면 POSITION
- M7 자동 판정(`SubwayBindingMatchService`)은 이 창구를 쓰지 않는다 — 품질이 다른 후보를 자동 판정에 섞지 않는다. 도착 API 기록은 별도 키 `subway:adep:*`
- 도착 API 출발 = 직전 회차 출발 전 → 이번 출발(2) 이면 그 행 recptnDt, 직전 진입·도착(0·1) → 이번에 행이 사라짐이면 (직전 관측 + 이번 수집)/2. 재시작 첫 회차 무기록, 대상 노선 행 수가 직전 절반 미만이면 회차 건너뜀
- 대상 노선 기본 `1063,1067,1075,1081,1093,1094`(위치 출발 사건 없는 노선, #299 실측). 끄기 env `REALTIME_SUBWAY_ARRIVAL_DEPARTURE_ENABLED=false`
- 플랜 편차: `SubwaySegmentTimeRecorder.previousCodes` 와 맵을 공유하지 않고 기록기가 대상 노선 행만 따로 든다(6개 노선이라 작다, 두 기록기의 키·보관 값이 다르다)
- 플랜 편차: PR-1 에 의존하지 않게 만들었다. ARRIVAL 출처 떠난 열차의 `currentStationName` 은 기존 위치 로그 조회(그 노선들엔 위치 API 가 없어 null). PR-1 의 스냅샷 `arvlMsg3` 로 채우는 건 PR-3 이후

### 좌표
- 기록기 `application/subway/service/SubwayArrivalDepartureRecorder.java` ← `RealtimeSubwayCollector`(구간 실측 기록 옆, 같은 try/catch 격리)
- 포트 `SubwayArrivalDepartureLogPort` / Redis `RedisSubwayArrivalDepartureLogAdapter`(ZSet, TTL 30분)
- 창구 `application/subway/service/SubwayDepartureLookup.java`
- 계약 `SubwayStationArrivalsResponse.Departed.source`(POSITION|ARRIVAL)

### 검증
- 집중: 기록기 5, Redis IT 1(컨텍스트 없이 testcontainers), 도착 서비스 +2(대체·원천 우선), 선택 서비스 +1(**ARRIVAL 출처 선택 → bind, 전엔 422**)
- 전체 단위 `./gradlew test --tests '*Test'` → **2114/0**. 컨텍스트 IT 미실행(스크래치 clone DB 없음, 기존 무관)

### 배포
- api + worker(기록기는 worker 수집기). 마이그레이션 없음. worker 배포 전에는 대체 기록이 없어 응답이 지금과 같다

## 2026-10-09 단독 추적 근처 정류장 직선거리화 (S, fix/track-stops-near-bbox)

### 함정
- 근처 정류장이 0개·일부만 옴 ← OTP `stopsByRadius` 의 distance 는 직선이 아니라 **도보 탐색 거리**. 좌표가 보행망에 못 붙으면(사당역 사거리 원점) 300m 안 0개, 100m 옮기면 16개. `stopsByBbox` 는 같은 곳 23개 / 가드: 사각형 조회 + 어댑터 직선거리 필터·정렬·limit
- `stopsByRadius` 결과는 거리순이 아님(강남·서울역·주엽 실측 sorted=False) → `first` 로 자르면 가까운 정류장이 잘릴 수 있었다

### 미결
- 🔴 정류장 고르면 노선 일부만 나옴 ← 같은 실제 정류장이 피드별 stop 으로 쪼개짐(신분당선강남역 SEB 20노선 / GGB 35 / ICB 1). 수도권 SEB·GGB·ICB 는 뒤 숫자 같고 거리 p50 22m·p99 127m(3,983묶음). 지방은 뒤 숫자 겹쳐도 딴 정류장(ADB/TSB 354000001 수십 km) → 숫자만으로 묶으면 안 됨. 별건 M

### 검증
- `./gradlew test --tests '*OtpTransitPatternAdapterTest' --tests '*TrackSelection*'` → 어댑터 9/0, 선택 조회 11/0

## 지하철 링 — 이미 구간을 지난 열차를 하차역 도착으로 마무리 (2026-10-09, S, #311)
### 확정
- #311 원인 = "곧 오는 열차" 일반 문제 아님. journey 166(강남→방배 3정거장)이 고른 8484 는 22:43 강남 출발 → **22:49:09 하차역 방배 진입** → 22:51:21 사당, 선택은 22:51:59. "방금 떠난 열차" 10분 창(#303)으로 선택 통과, 링은 승차역~하차역 체인 안에서만 열차를 찾아 끝까지 못 찾음(STALE·observedAt null). 같은 시각 167·169 는 정상(NORMAL 32/37·15/18). 근거 = 2026-10-07 전 노선 도착 스냅샷 표본 + push outbox
- **사용자 결정: 떠난 열차는 계속 고를 수 있어야 한다 — 선택을 422 로 막지 않는다**(처음 낸 422 `TRAIN_PASSED_ALIGHTING` 안은 ~~취소~~)
- 대신 링: 위치가 체인 밖일 때 위치 로그 역별 도착 이력(최근 30분)에 체인 역 도착이 있고 그 도착이 지금 관측보다 이르면 "구간을 지났다"(`Source.PASSED`) → 하차역 도착(1.00, SUBWAY_ALIGHT, **NORMAL**)으로 마무리. 이력 없으면(아직 승차역 전) 판단 안 함. PASSED 는 신선도 검사 제외(위치 recptnDt 지연 최대 150초 > 창 120초)
- "아직 못 찾음" vs "관측 끊김" 구분은 새 enum 없이 기존 `observedAt == null` — Live Activity props 는 앱 엄격 디코딩이라 enum 추가는 구버전 앱을 깰 수 있다
### 좌표
- `SubwayRingSignalReader.passedChain`, `SubwayRingObservation.passed/Source.PASSED`, `SubwayRingCalculator` switch·`isStale`
### 검증
- `SubwayRingCalculatorTest`(신규: 승차역 시작이어도 PASSED → 하차역 1.00 NORMAL·이후 유지·낡은 관측이어도), `SubwayRingSignalReaderTest`(신규 2: 이력 있음 → PASSED / 이력 없음 → null). 관련 73/73
- 전체 2638 중 실패 12 = 기존 무관 동일 구성, 새 실패 0
### 배포
- 마이그레이션 없음. worker 만(링)
## 2026-10-10 정류장 노선 전체 표기 + 근처 목록 합치기 (M, feat/track-stop-sibling-routes)

### 확정
- 같은 정류장 판정: 수도권 3피드(SEB/GGB/ICB) 의 같은 뒤 숫자 + 대표에서 300m 이내. 지방 피드는 대상 아님(ADB/TSB 354000001 은 수십 km 떨어진 딴 정류장). 실측 수도권 3,983묶음 p50 22m·p99 127m, 1건(104000010) 1,346m → 300m 상한
- 사용자 결정(2026-10-10): 근처 목록도 한 줄로 합친다, 대표 SEB → GGB → ICB(지도 스냅샷=서울 DB·서울 도착 API 와 같은 정류장·이름. 경기엔 옛 이름 있음: 당고개역/불암산역). 지도 전국 교체는 #326
- 계약: `TrackViews.Direction` + `boardStopGtfsId`, `arrivalStopId`(그 노선 기준 도착 조회 id). 경기 노선은 경기 stop id 로 물어야 도착이 나온다
- 하위 호환: alight/shape/start 의 `from` 이 그 노선을 안 지나면 `TrackPatternSource.boardingStop` 이 형제 stop 으로 바꾼다
- 근처 합치기는 근처 결과 안에서만(OTP 추가 호출 없음). 노선 합치기는 `StopsByIds` 1회 + 형제 patternsAtStop(캐시 10분)

### 함정
- OTP `stops(ids:)` 는 없는 id 를 배열 안 null 로 준다 → 파서가 건너뜀
- 정류장이 종점인 패턴은 그 정류장에서 못 탄다 → 신분당선강남역 노선 이름 56 중 `5100예약` 이 빠져 55. 정상
- 같은 노선·방향 중복 제거는 형제 사이에서만. 한 정류장 안의 가지끼리는 지우지 않는다(기존 동작 유지)

### 좌표
- `application/journey/service/TrackStopSiblings.java` 규칙
- `TrackPatternSource.siblings/boardingStop`, `TrackSelectionQueryService.siblingGroups/directions`
- 인계 `docs/plan/track-stop-sibling-routes/HANDOFF.md`

### 미결
- #321(근처 직선거리)과 같은 파일(어댑터·graphql·어댑터 테스트)을 건드린다 → 먼저 머지된 쪽 위로 rebase

### 배포
- api 만 교체. 마이그레이션·플래그 없음

### 검증
- `./gradlew test --tests '*Track*' --tests '*OtpTransitPatternAdapterTest'` (일회용 st-pg:55432·st-redis:56379 + 기본값 없는 env 더미) → Track* 단위 전부 0 실패(선택 조회 19/0, 시작 11/0, 형제 4/0, 컨트롤러 6/0, 어댑터 9/0), TrackJourneyStartIT 1/0

## 2026-10-10 지도 정류장 전국 타일 (#326, L, feat/map-bus-stop-tiles)

### 확정
- 사용자 결정: 로딩 적은 쪽 = 0.1° 타일, 마커 키 gtfsStopId, 인증은 범위 밖(로그인 제거 진행 중). v1 `/snapshot` 유지
- 실측: 버스 stop 210,029 → 합치기 후 205,947. 0.1° 타일 1,158개(gzip p50 1.5kB, 최대 31kB). 전국 한 파일은 gzip 2.8MB
- Opus 리뷰(수정 후 승인) 반영: graphVersion 감지 대신 1분 점검(없으면 / 24시간 지나면 빌드), 게이트 acquire 2초 1회(role `map-build`) + 호출 새 10초 마감, 이상치 가드(<150,000 또는 이전의 80% 미만 → 게시 안 함), manifest no-cache + 타일 `?v=` immutable, 반올림 후 key, arsId 는 `OtpGtfsIds.seoulBusStop` 정방향으로 맵
- 숫자는 `BigDecimal`(정수에서 생성, 뒤 0 제거, 지수 표기 방지)로 직렬화한다. JDK Double.toString 변화로 해시가 통째로 바뀌는 것을 막는다

### 함정
- `OtpConcurrencyGate.tryAcquire` 는 즉시 반환이 아니라 deadline 까지 대기한다(Redis 구현 :73-104) → 재시도 루프를 얹으면 몇 분씩 늘어진다
- graphVersion 은 env 정적값 → 런타임 변경 감지 코드는 영원히 안 돈다
- key 를 `/0.1` 로 계산하면 경계 300여 칸이 틀린다 → 서버·클라 모두 `*10` 후 floor
- 공용 스케줄러 풀은 3 → 수십 초 빌드는 전용 스레드에서

### 좌표
- `application/map/service/BusStopTiles.java`(규칙), `NationalBusStopTileService.java`(빌드·점검), `dto/BusStopTileSnapshot.java`
- `MapBusStopController` v2 두 엔드포인트, 인계 `docs/plan/map-bus-stop-tiles/HANDOFF.md`

### 미결
- 지방 피드끼리 같은 위치 중복(TSB 시외 vs 시내, 15m 안 6,956쌍)은 이번 범위 밖이라 마커가 겹친다. 후속 이슈

### 배포
- api 만 교체한다. 마이그레이션·플래그 없음. 부팅 후 `[MapTiles] 버스정류장 타일 빌드` 로그와 힙을 확인한다

### 검증
- 일회용 st-pg/st-redis + 더미 env 로 `./gradlew test --tests '*TrackJourneyStartIT' --tests '*Track*' --tests '*MapBusStop*' --tests '*BusStopTile*' --tests '*BusStopSnapshot*'` → 17 스위트 전부 0 실패
  - BusStopTilesTest 6/0, NationalBusStopTileServiceTest 7/0, MapBusStopControllerTest 10/0, TrackJourneyStartIT 1/0
- `OtpTransitPatternAdapterTest` 12/0

## 2026-10-10 지도 스냅샷·타일 gzip 미적용 수정 (S, fix/map-snapshot-weak-etag)

### 함정
- `server.compression` 이 켜져 있어도 v1 스냅샷·v2 타일이 gzip 되지 않았다(운영 `Content-Length: 872091`, 서울 타일 57,984). 원인은 Tomcat 이 **강한 ETag** 가 붙은 응답을 압축하지 않기 때문이다
  - #160 HANDOFF 의 "gzip 233kB" 는 운영에서 한 번도 일어나지 않았다
  - nginx 도 `gzip_types` 가 주석이라 json 을 압축하지 않는다
- 가드: `MapBusStopController.quote` 가 약한 ETag `W/"..."` 를 낸다. `matches` 는 W/ 를 벗겨 비교하므로 기존 클라(강한 형식으로 보냄)도 304 를 받는다
- ~~Opus 리뷰 14번 "Tomcat 은 압축 시 강한 ETag 를 W/ 로 바꾼다"~~ 틀림: Tomcat 은 바꾸지 않고 압축을 건너뛴다

### 검증
- `MapBusStopControllerTest` 10/0. 배포 후 운영에서 `Content-Encoding: gzip` 을 확인한다(아래 배포 기록)

## 2026-10-10 배포 기록 — #321·#327·#330·#331 (api)

### 배포
- 00:58 KST `3044abed`(#321·#327) → 01:15 `cb4ba30b`(#330) → 01:20 `7c336de8`(#331). 최종 api 이미지 `nextroute:20261010-012003-7c336de8`, 이전 `20261010-011539-cb4ba30b`(`./deploy.sh rollback-api`)
- jar 백업: `app.jar.bak-20261010-pre-stop-siblings`, `-pre-map-tiles`, `-pre-weak-etag`. worker 는 바꾸지 않음(`927af672`). 마이그레이션 없음(jar 안 61개 동일)

### 검증
- 타일 빌드 로그 `tiles=1158 stops=205947 ms≈9.4s` 2회, 두 번째도 같은 version `899817f2ea7c`(해시 안정). ERROR 0
- 운영 응답(gzip): 스냅샷 v1 872kB → 233kB, manifest 30kB → 12.7kB, 타일 `374_1270` 58kB → 13kB. 304: W/·강한 형식·v1 구 클라 모두 304. 없는 key 404, 형식 오류 400
- `374_1270` 타일에 신분당선강남역은 `1:BS_TAGO_SEB121000009` 한 점(ARS 포함)
- api 힙 최대 282MB / 805MB(빌드 2회 포함 25분)

## 2026-10-10 로그인 제거 → 기기 익명 계정 (L, feat/device-anonymous-auth)
플랜=docs/plan/device-anonymous-auth/PLAN.md (Opus 5.5 리뷰 12건 반영), 모바일 인계=HANDOFF.md

### 확정
- 독립 앱 로그인 제거(사용자 결정 2026-10-09), 앱인토스는 토스 로그인 유지. 신원 입구만 `POST /api/auth/device` 로 추가하고 users·JWT·user_id 테이블·컨트롤러는 그대로.
- V17 에서 `users.device_id` 를 지우고 토스 키로 통일했던 결정의 **반전**. 이번엔 users 칼럼이 아니라 V33 다중 신원 구조에 `auth_identity.provider='DEVICE'` 로 넣는다 — 기존 애플 계정에 기기를 붙일 수 있고, 탈퇴(신원 물리삭제)·세대 번호 무효화가 그대로 먹는다.
- `provider_subject = hex(sha256(비밀값))`. 256비트 난수라 salt 불필요. 원문은 저장·로그·예외 메시지 어디에도 없다(테스트로 고정).
- 무효 Bearer 는 필터가 익명으로 떨어뜨린다 → 새 가입 경로. 의도된 동작(HANDOFF 에 "reissue 일시 실패 시 익명 호출 금지" 명시).
- 연결(Bearer + 처음 보는 해시)은 **APPLE/KAKAO 신원이 있는 계정만, DEVICE 3대까지**. 토스 전용·기기 전용 계정은 403. 이유: 훔친 access(1h)로 공격자 비밀값을 영구히 붙이는 경로라서(로그아웃은 DEVICE 를 안 지운다). 구버전 이행용 한시 통로 — 애플·카카오 로그인 삭제 때 같이 삭제.
- 3대 상한은 count 후 insert 라 동시 연결 두 건이 살짝 넘길 수 있다 — 한시 통로의 남용 상한이라 감수.
- 가입 한도: 새 user 생성 분기만, `X-Real-IP`(nginx 가 `$remote_addr` 로 덮음, 앱 포트 127.0.0.1) → 없으면 getRemoteAddr, **XFF 무시**. IPv6 는 /64. 기본 60/h(이통사 CGNAT). **fail-open**(버스 쿼터는 유료라 fail-closed 지만 여기서 막으면 Redis 장애 동안 신규 설치자 전원이 앱을 못 씀) + ERROR 로그 + `auth.device.signup.limit{result=limited|redis_error}` 카운터.
- `/api/me` 의 `identities` 에서 DEVICE 제외(구버전 앱 엄격 enum 디코딩·기기별 중복 노출 방지). SessionService.me 에서 거른다.
- 응답의 `provider` 는 연결 경로에서도 `DEVICE`.
- 범위 밖: 여정 생성 남용 상한(계정 하나로도 무제한 → 가입 한도로는 못 막음, 별건), 애플·카카오 코드 삭제.

### 함정
- 가입 경합 재조회를 같은 트랜잭션에서 하면 안 된다: 유니크 위반 순간 트랜잭션이 rollback-only 가 되어 재조회에 성공해도 커밋에서 터진다 ← 리포지토리 `saveAndFlush` 가 바깥 트랜잭션에 참여한 채 예외를 던짐 / 가드: `DeviceLoginService` 는 메서드에 `@Transactional` 을 안 걸고 본 작업·재조회를 각각 `TransactionTemplate` 으로 연다.
- 플랜 초안의 V56 은 낡은 작업트리(V55 에서 멈춘 브랜치)를 보고 쓴 번호였다 ← main 은 V61 / 가드: 마이그레이션 번호는 `git ls-tree origin/main src/main/resources/db/migration/` 로 확인.
- `WithdrawalDeletionBoundaryIT` 로그의 `drop table ... cascade` 는 Testcontainers 의 create-drop 이라 로컬 DB 와 무관(놀라지 말 것).

### 좌표
- 서비스 분기: `application/auth/service/DeviceLoginService.java` (enterAnonymously / enterWithAccount / requireLinkable / resolveRace)
- 한도: `infrastructure/adapter/out/cache/auth/RedisDeviceSignupLimitAdapter.java` (`ipKey` 는 콜론 있는 값만 InetAddress 파싱 — DNS 조회 회피)
- 입구: `infrastructure/adapter/in/api/auth/DeviceAuthController.java`, 설정 `application.yaml` `auth.device.signup-limit-per-hour`
- 스키마: `db/migration/V62__add_device_auth_identity.sql`

### 미결
- (추정·미검증) 기존 `OAuthLoginService.login` 은 `@Transactional` 안에서 `signUp` 의 유니크 위반을 잡고 `resolveRace`(REQUIRES_NEW)로 재조회한다. 바깥 트랜잭션은 이미 rollback-only 라 커밋 시 `UnexpectedRollbackException` 이 날 가능성 — 애플 로그인 더블탭 경합에서만 드러남. 이 PR 범위 밖, 애플·카카오 코드 삭제 예정이라 우선순위 낮음.
- 이슈 #320(track 익명 401): 앱 사용자 전원이 토큰을 갖게 되므로 "로그인 필요 유지"로 종결 제안.

### 배포
- **V62 VPS 수동배치 필요**(V18+ convention). 빠뜨리면 기기 가입이 CHECK 제약에 막혀 500.
- env `AUTH_DEVICE_SIGNUP_LIMIT_PER_HOUR` 선택(기본 60). 다른 env 변경 없음.
- api 만 교체로 충분(worker 무관 경로). 배포 후 VPS 에서 curl `/api/auth/device` 발급 → `/api/me` 200 확인.

### 검증
- 환경: 스크래치 clone + 일회용 postgis(`da-pg`, 로컬 개발 DB schema-only + flyway 이력 V58 복원) + redis(`da-redis`). V59~V62 가 Flyway 로 실제 적용됨(`flyway_schema_history` 62 success=t).
- `./gradlew compileJava` OK.
- `./gradlew test --tests '*DeviceLoginServiceTest' --tests '*RedisDeviceSignupLimitAdapterTest' --tests '*DeviceAuthControllerTest' --tests '*SessionServiceTest' --tests '*OAuthLoginServiceTest'` → 56/56 통과(Device 서비스 15, 한도 7, 컨트롤러 6, Session 13, OAuth 15).
- `./gradlew test --tests '*AuthIdentityConstraintIT' --tests '*DeviceLoginIT' --tests '*TokenGenerationIT' --tests '*WithdrawalDeletionBoundaryIT'` → 35/35 통과(제약 13, DeviceLoginIT 3, 세대 12, 탈퇴 경계 7).
- 전체 `./gradlew test --continue` → 2729 중 13 실패, 전부 이번 변경과 무관:
  - 기존 무관(메모리 기록과 동일): JourneyEvalReadPathIT · JourneyEvaluationIT · JourneyTransferAssessmentIT · BusAlertWakeupBurstIT
  - 기존 무관(main `origin/main` 1cfac30a 에서 단독 재실행해도 동일 실패): RerouteRemainingPathOtpIT 1건(OTP 요청 2회 vs 기대 1회)
  - 전체 실행에서만 나는 간헐: JourneyNotificationSchemaIT(`Unable to rollback against JDBC Connection`) — 이 브랜치에서 단독 실행 20/20 통과
## 2026-10-10 단독 추적 하차 후보에서 하차 금지 정류장 제외 (#265 잔여, fix/track-alight-skip-no-dropoff)

### 확정
- 고칠 대상은 "통과역"(승하차 둘 다 NONE)이 아니라 **하차 금지(drop_off NONE)** 다. 전국 GTFS(national-nojeju-202503) 실측: NONE/NONE 53행(44 trip, 시외 ACC3 뿐), 첫 정차가 아닌 하차 금지 33,485행·11,021 trip(TAGO 22,746·시외 ACC3 10,339·ACC5 230·PORT 144)
- 운영 OTP 실측(2026-10-10): 부산 공항리무진 `1:BR_TAGO_BSB5202029000_D::01` 앞 17곳 SCHEDULED/NONE(하차 금지), 국제선·국내선 NONE/SCHEDULED(승차 금지) → 픽스처 `otp/track/trip-stoptimes-bus-airport.json`
- OTP 패턴(StopPattern)은 정류장별 pickup/dropoff 까지 같은 trip 만 묶는다 → trip 하나의 정차 시각이 패턴 전체 답. `TrackPatternSource.stopAccess` 가 패턴 단위 캐시(그래프 버전 키, 10분). 첫 조회만 OTP +2회(TripsForDate·TripStopTimes)
- 계약: 하차 후보 `index` 는 그대로(빈 번호 생김 = "몇 정거장 뒤" 의미 유지). 승차 금지 정류장에서 하차 후보 조회·시작 = 422 `TRACK_STOPS_INVALID`. 승하차 가능 여부를 모르면(오늘·어제 운행 없음, 개수 불일치) 거르지 않는다 — 시작이 시간표 없음으로 막음

### 미결
- 방향(노선) 목록에는 승차 금지 정류장 노선이 아직 뜬다(정류장 패턴마다 trip 조회가 필요해 비용 큼). 누르면 하차 후보가 422. 필요하면 별건
- 노선 선(shape) `to` 없을 때 끝 = 한 바퀴 끝(하차 가능한 마지막이 아님). 영향 작아 그대로

### 배포
- api 만. 마이그레이션·플래그 없음

### 검증
- `./gradlew test --tests '*OtpTransitPatternAdapterTest' --tests '*TrackSelectionQueryServiceTest' --tests '*TrackJourneyStartServiceTest' --tests '*TrackLegFactoryTest' --tests '*TrackLegChainTest' --tests '*TrackPatternSelectorTest'` → 12/22/12/7/4/11, 실패 0
- 서비스 수정만 되돌리고 같은 시험 → 34 중 4 실패(새 시험 4건이 버그를 잡음 확인)
## 2026-10-10 경기·지방 단독 추적 끝까지 지원 (#333, fix/track-regional-support, PR 하나 — 사용자 결정)

### 확정
- 선택·시작은 이미 전국 GTFS. 깨지던 곳은 시작 뒤 서울 전용 부품이었다(조사 에이전트 표 → 핵심 2건 코드로 직접 확인)
- 지하철 노선 id: `SubwayLineIdMapper.resolveOdsay` 가 이름 속 숫자만 뽑아 OTP `부산1호선`·`대구3호선`·`광주1호선`·`대전1호선`·`인천1/2호선`, 철도 `[일반]1경부서울부산`·`[고속]1호남…` 을 서울 1001~1003 으로 바꿨다(운영 OTP 노선명 99개 실측). 규칙 = NAMED_LINES → `SubwayRoutePatternAssembler.LINE_IDS` → `(서울|수도권)?N호선` 만 숫자. 이름이 있는데 모르면 empty(원천 id 숫자 폴백도 안 함). 신림선 1094·우이신설경전철 1092 복구. **일반 길찾기 여정에도 적용**
- 지하철 탑승 확인 게이트 = 서울 노선 id 유무만(`JourneyLeg.hasSubwayRealtimeLine`). 승차역 id 는 보지 않는다 — 서울 노선이어도 역 이름 매칭이 애매하면 비고, 그때도 사용자 열차 선택으로 링이 돈다(처음엔 역 id 까지 요구했다가 `JourneySubwayGuidanceIT` 5·`SubwayBindingConcurrencyIT` 2 실패로 발견)
- 계약: `SubwayBindingView.realtimeSupported`(신규, 기본 true). false 면 판정 행을 만들지 않고 status 는 의미 없는 PENDING. 지하철 안내(subwayGuidance)는 null
- 버스 번호 폴백: 승차 정류장이 서울 밖 GTFS(`\d+:BS_` 이면서 `TAGO_SEB` 아님)면 번호로 서울 노선을 찾지 않는다(enricher 에서 routeName=null 로 넘김). ODsay 숫자 id·모르는 모양은 기존대로
- 대기 ETA: 서울 routeId 가 없고 원천 노선 id 가 GBIS(`^2\d{8}$`)·TAGO(`^[A-Z]{3}…`) 모양일 때만 `RegionalArrivalLookup.nextArrival`(가장 이른 도착). 경기=APPROXIMATE(분 단위), TAGO=GOOD. 할당량·캐시는 재탐색과 공유(`reroute-gg-arrival`/`reroute-tago-arrival`)
- 선택 화면: TAGO 노선 도착 id 는 도시코드를 알 때만. 근처 묶음 대표(서울)가 서울 DB 에 없으면 형제의 도착 id

### 함정
- 대기 ETA 지역 판정을 "routeId 없음 + sourceRouteId 있음"으로 넓게 잡으면 서울 DB 에 없는 서울 노선·ODsay 내부 id 까지 GBIS 로 묻는다 / 가드: id 모양으로만 판정
- `RerouteRemainingPathOtpIT.otpGraphQlErrorIsEmptyWithoutOdsayFallback` 은 **main 에서도 클래스 실행 시 실패**(2026-10-10 2회 연속, 단독 실행은 통과). 처음 한 번 main 에서 통과해 이 PR 회귀로 오인 → 커밋별 bisect 로 기존 무관 확인

### 미결
- `TransferArrivalEnricher`·`RouteSearchTravelTimeEstimator` 의 번호 폴백(검색 경로)은 그대로. 지방 정류장은 서울 stopId 가 비어 순번 조회까지 안 가 영향 없음
- 방향 목록의 TAGO 노선·정류장 접두사 불일치(정류장 BSB·노선 다른 접두사)면 도착 API 가 빈 결과 — id 는 그대로 나간다
- 지방 지하철 실시간 원천 없음(#245)

### 배포
- api·worker 둘 다(대기 ETA=평가기 worker, 탑승 확인·선택=api). 마이그레이션·플래그 없음

### 검증
- 일회용 st-pg(:55432, V61→V62 flyway 적용)·st-redis(:56379) + api/auth/oauth/toss env(fcm 제외) → `./gradlew test --continue` 전체 2780 중 실패 13 = 기존 무관 11(JourneyEvaluationIT 7·JourneyEvalReadPathIT 2·JourneyTransferAssessmentIT 1·RerouteRemainingPathOtpIT 1 — main 에서 같은 실패 확인) + JourneyNotificationSchemaIT 1(간헐, 단독 20/20) + RerouteRemainingPathOtpLiveIT 1(main 에서도 실패, 실 그래프 필요)
- 변경 관련: SubwayLineIdMapperTest 8/0, SubwayBoardingEvidenceServiceTest 21/0, JourneySubwayGuidanceComposerTest 3/0, JourneyTransitIdEnricherTest 6/0, WaitLegArrivalPredictorTest 16/0, RegionalArrivalLookupTest 6/0, OtpSeoulIdentityResolverTest 20/0, TrackRealtimeIdResolverTest 6/0, TrackSelectionQueryServiceTest 20/0, SubwayBinding*IT 37/0, JourneySubwayGuidanceIT 9/0, SubwayRideScenarioIT 9/0, SubwayTrainSelectionIT 6/0, SubwayRingIT 16/0



## 2026-10-10 guidance-stop-info PR-1 (#266 정류장 번호·방면 + 컬럼)

플랜 `docs/plan/guidance-stop-info/PLAN.md` §3 + §9(Opus 리뷰 반영). 브랜치 feat/guidance-stop-info.

### 확정
- OTP 전환 뒤 `SubPathResult.startArsID/startExitNo` 는 늘 null(OtpPlanConnectionMapper 미채움, LegacyRouteResponseMapper:165 "가짜값 금지"). OTP GTFS stop `code` 도 서울·경기·부산 전부 null(운영 OTP 실측) → 번호·출구는 OTP 밖 원천
- 저장 시점 = 여정 생성 1회. 방면은 Compiler `emitTransit` 이 draft 에 직접(호출 3곳 start·revision·track 무수정), 서울 정류장 번호는 `JourneyGuidanceInfoEnricher`(TransitIdEnricher 다음, 3곳에서 호출)
- 재탐색 수락 경로: 새 단계 = `RerouteAcceptTxService` builder, 앞 구간 = `JourneyLeg.copyToRevision`(안내 값 복사), 자르기 = `copyToRevisionTruncated` 가 `Truncation.guidance`(새 draft) 의 **하차 쪽만** 덮음. 옛 8인자 Truncation 은 하차 쪽을 비운다(옛 하차점 값 금지)
- 서울 번호는 TransitIdEnricher 가 bus_stop 존재를 확인한 내부 ID(`startStopId/endStopId`)로 `findByStopIdIn` — 접두사 규칙 재구현 안 함. 운영 bus_stop 12,986 중 ars 12,851(99%)
- 방면 = 정차 목록 두 번째 역 `displayName`. 목록이 2점(OTP stopCalls 폴백·1정거장)이면 null
- `fast_alight` 는 코드베이스 패턴대로 `String` + `jsonb` + `@ColumnTransformer(write="?::jsonb")`. 응답 해석 실패는 null(여정 조회 보호)
- 지오메트리 `StopGeometry.stopNo`: 서울 노선표 경로(`findStopsByRouteId` projection 에 `bs.arsId`)만. 검색 결과 경로는 id 혼재라 null

### 함정
- 위치 인자 record 확장 → 옛 arity 보조 생성자(`JourneyLegDraft`·`JourneyLegView`·`StopGeometry`)로 호출부 파급 차단. `RouteStopProjection` 에 메서드 추가 → 테스트 익명 구현 4곳에 `getArsId()` 추가

### 검증
- 신규: JourneyGuidanceInfoEnricherTest 4, JourneyLegGuidanceCopyTest 3(복제·자르기·옛 Truncation), JourneyCompilerTest DirectionName 3, JourneyQueryServiceFastAlightTest 2, JourneyControllerTest·GeometryControllerTest JSON 이름·null
- 전체 단위 `./gradlew test --tests '*Test'` → **2240/0**. 컨텍스트 IT 미실행(스크래치 clone DB 없음, 기존 무관). `RerouteAcceptTxService` 는 단위 테스트 파일이 없어 builder 한 줄은 IT(`RerouteAcceptIT`) 몫 — 미실행

### 배포
- **V63 VPS 수동배치 필요**(`V63__journey_leg_guidance_info.sql`, journey_leg 컬럼 6개 추가, 전부 nullable). api·worker. 진행 중 여정은 null, 새 여정부터

## 2026-10-10 guidance-stop-info PR-2 (#266 경기·지방 정류장 번호)

플랜 `docs/plan/guidance-stop-info/PLAN.md` §4 + §9. 브랜치 feat/guidance-regional-stop-no (PR-1 #337 머지 후 fresh main).

### 확정
- 원천 실측(2026-10-10): GBIS `getBusRouteStationListv2` `mobileNo` 145 중 134 채움(앞 공백 있음), TAGO `getRouteAcctoThrghSttnList` `nodeno` 25개 도시 표본 중 22 채움(충남 34310·34340, 영동 37350 없음)
- 저장 = `regional_bus_route_stop.stop_no`(V64). 파서는 `text()`(trim, 빈 값 null) — TAGO `nodeno` 는 JSON 숫자라 `asText` 로 문자열화
- 조회 = 출발 원천 ID → 정류장 표 ID 정규화(`JourneyGuidanceInfoEnricher.regionalStopId`): `…BS_TAGO_` 접두 제거 → `SEB`=서울이라 null, `GGB`=떼고 GBIS stationId, 나머지=TAGO nodeid 그대로. 서울(bus_stop) 값이 있으면 그게 우선
- 같은 정류장이 노선마다 여러 행 — 번호가 엇갈리면 null(지어내지 않음)
- 적재: worker 부팅 시 "표는 있는데 stop_no 가 하나도 없으면" 1회 재적재(`needsStopNumbers`). V64 배포 직후 자동으로 돈다(`collector.regional-bus-catalog.load-on-empty` 가 켜져 있을 때)

### 미결
- TAGO 군 단위(`TSB…`) 7자리 `nodeno`(예 `3370262`)가 표지판 번호인지 미확인 — 지금은 그대로 싣는다
- TAGO 번호가 원래 앞자리 0 을 가진 도시면 JSON 숫자에서 사라졌을 수 있다(원천이 숫자로 줘서 복원 불가)

### 검증
- 신규: JourneyGuidanceInfoEnricherTest +2(경기 두 ID 모양·TAGO, 엇갈림 null·서울 원천 제외), RegionalBusRouteSourceAdapterTest +1(mobileNo trim·nodeno 숫자·없음), JdbcRegionalBusRouteStopStoreIT +1(저장·조회·엇갈림·hasStopNumbers, testcontainers postgres 로 V56+V64 실행)
- 전체 단위 + 저장소 IT: **2270/0**

### 배포
- **V64 VPS 수동배치 필요**(`V64__regional_bus_route_stop_stop_no.sql`). worker 재시작 시 정류장 표 1회 재적재(약 2만 노선, 키 한도 주의 — #281 실측 적재 ~1시간) → 그 뒤 api
## 2026-10-10 9호선·공항철도 역 도착 열차 0대 (S, fix/subway-arrivals-reversed-lines)

### 함정
- 증상: `/api/subway/stations/{id}/arrivals` 9호선 0/38역, 공항철도 6/14역에서 trains 가 비어 옴(수집 스냅샷엔 9호선 142대 정상). ← 위치 API `updnLine` 의 0/1 이 두 노선만 도착 API 와 반대다. 같은 열차가 도착 `하행 → 개화`, 위치 hash `상행|9111` 로 남는다 → `SubwayTrainPositionResolver.place` 가 "반대 방향으로 더 최근에 본 열차"(reversed)로 보고 전부 뺀다
- 실측(운영 스냅샷 vs `subway:pos:<date>:<line>` hash, 열차번호 대조): 1009 반대 26/26, 1065 반대 24/24, 나머지 15개 노선은 일치(2호선 반대 2건은 회차 중)
- 가드: `SubwayDirectionNormalizer.INVERTED_UPDN_LINES = {1009, 1065}` 로 뒤집는다. 호출처는 위치 어댑터 한 곳이다
- 배포 직후에는 그날 hash 에 옛 표기 필드가 남는다. 신선도 창(5분)이 지나면 무시되므로 따로 지우지 않는다

### 미결
- 신분당(1077) 12대가 위치 hash 에 양방향으로 다 있다("both"). 도착 커버는 16/16 이라 영향은 없지만 원인은 미조사
- 2호선 성수지선 4역, 1092 신설동·북한산우이는 별건

### 검증
- `./gradlew test --tests '*Subway*'` (st-pg/st-redis + 더미 env) → 568/0. `SubwayDirectionNormalizerTest.invertedLines` 추가


## 2026-10-10 guidance-stop-info PR-3 (#266 지하철 출구)

플랜 §5 + §9. 브랜치 feat/guidance-subway-exit (PR-2 #338 머지 후 main).

### 확정
- 원천 = OSM `railway=subway_entrance` + `ref`. 로컬 `south-korea-260929-nojeju.osm.pbf` 에서 `tools/subway-entrances/build_entrances.sh` 로 `src/main/resources/subway/entrances.csv` 생성(ref 있는 4,462개, 이름표 4,054). 역 마스터 696 중 692역이 350m 안 출구 보유
- OTP 그래프 출입구 기능 미사용 — 운영 포크는 `step.feature{Entrance}` 지원하나 실측 도보 단계에 안 나옴(정류장이 최근접 도로로 붙어 출입구 노드 미경유 추정)
- 선택 = 역 반경 350m 안 출입구 중 목표(하차: 다음 걷기 끝 / 승차: 앞 걷기 시작)에 최근접. 이름표에 역 이름(displayName) 든 출구가 있으면 그것만(큰 환승역 타 역 출구 혼입 방지)
- 단계 종류 규칙: 하차 출구는 다음이 걷기이고 그 다음이 WAIT_SUBWAY 가 아닐 때만, 승차 출구는 앞이 걷기이고 그 앞이 RIDE_SUBWAY 가 아닐 때만. 같은 정류장 환승(걷기 없음)·끝이 역이면 null
- 플랜 편차: 목표점을 "걷기 polyline 100~150m 지점"(리뷰 🟡7b)으로 하지 않고 걷기 끝/시작 좌표 — draft 에 도보 polyline 이 없다. 오차 가능성은 HANDOFF 에 적음
- 출입구 목록은 첫 사용 시 1회 적재(메모리 4천여 행), 적재 실패 시 출구 없이 진행

### 검증
- 신규: SubwayEntranceIndexTest 4(최근접·이름표 우선·반경·동봉 CSV 강남 10번), JourneyGuidanceInfoEnricherTest +2(승·하차 출구, 환승·끝 역 null)
- 전체 단위 `./gradlew test --tests '*Test'` → **2269/0**

### 배포
- 리소스만(api·worker). 마이그레이션 없음. OSM 출처 표기 앱 요청(HANDOFF)

## 2026-10-10 guidance-stop-info PR-4 (#266 빠른 하차)

플랜 §6 + §9. 브랜치 feat/guidance-fast-alight (PR-3 #340 머지 후 main).

### 확정
- 원천 = 서울교통공사_빠른하차정보 `B553766/inout/getFstExit`(data.go.kr 15143840, 사용자 활용신청 완료, 기존 data.go.kr 키). 전체 2,358행·crtrYmd 20241231·1~8호선 276역. `stinNm` 필터 무시됨 → 통째 받아 `tools/subway-fast-alight/fetch_fast_alight.py` 로 `src/main/resources/subway/fast-alight.csv`(중복 제거 2,111행, `NA-NA` 제거, `"3-2,3-3 사이"` → `3-2~3-3`)
- 방향 = **하차 직전 역이 아닌 `drtnInfo`**(리뷰 🟡5, `nextOf` 의존 제거). 한 방향뿐(종착)은 그것, 직전 역을 모르거나 남은 방향이 둘(갈래역)이면 없음. 2호선도 원천은 상행/하행이라 이 규칙이 필수
- 하차 직전 역 이름은 Compiler 가 draft(`alightPrevName`, 저장 안 함)에 담는다 — 정차 목록 [n-2]. 호선 = 짝 대기 단계 후보의 내부 line_id(1001~1008)
- 이름 정규화 = `SubwayPatternStationMatcher.displayName`(괄호·끝 "역" 제거: `서울역`→`서울`)
- 성수지선(용답 방향)은 원천에 없음 → null(실측 성수 행의 방향 = 뚝섬·건대입구)

### 검증
- 신규: SubwayFastAlightIndexTest 5(방향 선택·종착·모름/갈래/호선 밖·동봉 CSV·line_id), JourneyGuidanceInfoEnricherTest +1(대기 후보 line_id·방향·JSON 왕복), JourneyCompilerTest +1(alightPrevName)
- 전체 단위 → **2277/0**

### 배포
- 리소스만(api·worker). 마이그레이션 없음

## 2026-10-10 배포 기록 — #339 9호선·공항철도 방향 반전 (worker 핫픽스)

### 배포
- 16:13 KST worker 만 교체: `nextroute:20261010-161341-927af672-hotfix-subwaydir` = 운영 worker 리비전 `927af672` + #339 수정 2파일(cherry-pick, main 아님). 이전 `20261010-005035-927af672`(`./deploy.sh rollback-worker`)
- api 는 그대로 `26fc4554`(다른 세션 배포). `app.jar` 는 worker 빌드에 잠깐 쓰고 api jar 로 되돌렸다(백업 `app.jar.bak-20261010-api-26fc4554`)
- main 의 #329·#336·#337·#338(V63·V64)은 이 배포에 포함하지 않았다(사용자 결정). 다음 main 배포에는 #339 가 자연히 들어간다
- DB 에 V62 가 이미 있지만 worker jar 는 V61 까지다 → Flyway 11 기본 `ignoreMigrationPatterns=*:future` 로 부팅 정상(ERROR 0)

### 검증
- 배포 5.5분 뒤 역 도착: 9호선 0/38 → 38/38, 공항철도 6/14 → 14/14, 대조 5호선 56/56
- 마곡나루 상행 = '중앙보훈병원 방면', 하행 = '김포공항 방면'(전에는 상행 '개화 방면'으로 뒤집혀 있었다)
## 2026-10-10 지하철 링 Live Activity push 에 stale-date (#309, feat/ring-push-stale-date, S)

### 확정
- `aps.stale-date`(epoch 초) = 봉투 `props.progressValidUntil`(밀리초) ÷ 1000 내림. `update` 에만, 값이 없으면 키를 뺀다
- 대기열 행(`subway_ring_push_outbox.payload`)이 이미 화면 전체를 들고 있어 DB 칸·포트 시그니처를 늘리지 않았다. 꺼내는 규칙은 봉투 모양을 소유한 `SubwayRingPushPayloadFactory.staleDateSeconds`(정적), 어댑터가 부른다
- 종료 프레임은 SQL 이 만들지만 `end` 라 해당 없음

### 배포
- worker 만(발송=worker relay). 마이그레이션·플래그 없음

### 검증
- `FcmLiveActivityPushAdapterTest` 14/0(신규 3: update 초 단위·값 없으면 키 없음·end 없음), `SubwayRingPushPayloadFactoryTest` 5/0(신규 1: 봉투 왕복)
## 2026-10-10 지하철 링 하차역 도착 예정 estimatedAlightingAt (#310, feat/ring-estimated-alighting, M)

### 확정
- 사용자 결정(2026-10-10): 남은 구간은 **시간표만**. `estimatedAlightingAt` = 다음 역 도착 예정 + GTFS 계획 초(다음 역 도착 → 하차역 도착, 사이 정차 포함). 지연은 다음 역 예정에만 반영된다. 다음 역 = 하차역이면 그 예정 그대로. 다음 역 예정이 없거나(멈춘 링) 계획을 모르면 null
- 계획 초 = `SubwayLineOrder.arrivalGapSeconds`(#317 과 같은 OTP 패턴 캐시, OTP 를 부르지 않음 — 캐시 없으면 뒤에서 적재하고 이번엔 null). 두 역을 이 순서로 지나는 패턴 중 trip 최다(완행). 순환 패턴은 출발역을 다시 만나면 끊는다
- 계산 자리 = `SubwayRingUpdateService`(계산기는 순수 함수라 노선·방향을 모름). 방향·노선은 고정 열차(`TrainIdentity`)의 것
- 사용자 결정: push `stale-date` = min(progressValidUntil, 하차 예정 − 60초)(앱 규칙과 같음)
- 계약: push props `estimatedAlightingAt`(epoch 밀리초, 없으면 null), 스냅샷 `subwayGuidance.estimatedAlightingAt`(Instant). push 지문에 하차 예정 30초 눈금 추가 → 바뀌면 ANCHOR push·링 버전 상승
- `SubwayRingState`·`SubwayGuidance` 레코드 끝에 칸 추가 + 옛 모양 생성자 유지. Redis 옛 값은 null 로 읽힌다(`RedisSubwayRingAdapterIT` 7/0)

### 함정
- `RerouteProposalStoreIT` 23·`JourneySchemaIT` 1·`RerouteProposalExpiryIT` 1 실패는 **main 에서도 난다** — #337 의 V63(`journey_leg.direction_name` 등)이 `@Sql` 로 표를 만드는 IT 스크립트에 반영 안 됨. 이 PR 무관(기존 무관), 별건으로 고칠 것

### 배포
- worker(링 갱신·push) + api(스냅샷 subwayGuidance). 마이그레이션·플래그 없음

### 검증
- 단위: SubwayLineOrderTest 9/0(신규 2), SubwayRingPushDeciderTest 13/0(신규 1), SubwayRingPushPayloadFactoryTest 6/0(신규 1), FcmLiveActivityPushAdapterTest 14/0, SubwayRingCalculatorTest 38/0, JourneyControllerTest 36/0
- 일회용 st-pg/st-redis 전체: 2824 중 실패 38 = 기존 무관 13(이전 기록과 동일 구성) + V63 IT 스크립트 25(main 에서 같은 실패 확인). 링 IT: SubwayRingIT 16/0, SubwayRingPushIT 25/0, RedisSubwayRingAdapterIT 7/0, SubwayRideScenarioIT 9/0, JourneySubwayGuidanceIT 9/0
## 2026-10-10 링 push stale-date 를 앱 규칙에 맞춤 (#309·#310 후속, fix/ring-stale-date-match-app, S)

### 확정
- ~~#310 의 stale-date = min(progressValidUntil, 하차 − 60초)~~ 취소: 앱(`nextroute-mobile` `JourneyGuidanceLiveActivity.swift` redrawAt)과 달랐다. 새 규칙 = 후보 {다음 역 도착 예정, progressValidUntil, 하차 − 60초} 중 **보내는 시각 이후**인 것의 최솟값, 링 `quality=STALE` 이면 없음
- 사용자 영향(어긋났을 때): ① 다음 역 예정이 빠지면 늦는 열차에서 링이 100%("도착")까지 찼다가 다음 push 에 되돌아감 ② 지난 시각을 주면 하차 직전 push 가 받자마자 낡은 화면 ③ STALE 은 영향 작음(통일)
- "보내는 시각" = 어댑터 `System.currentTimeMillis()`(발송 시점). `message(..., nowMillis)` 오버로드로 시험 고정
- 앱은 이미 props `estimatedAlightingAt`(optional)·자체 staleDate 를 구현해 둠 → 앱 변경 없음. 스냅샷 `subwayGuidance.estimatedAlightingAt` 은 앱 모델에 칸이 없어 아직 안 읽음(선택)

### 검증
- SubwayRingPushPayloadFactoryTest 10/0(StaleDate 5: 다음 역 먼저·지난 후보 건너뜀·하차 1분 전·지난 하차 1분 전·STALE), FcmLiveActivityPushAdapterTest 14/0, SubwayRingPushIT 25/0, SubwayRingIT 16/0, SubwayRideScenarioIT 9/0 (일회용 st-pg/st-redis)
## 2026-10-10 @Sql IT 스크립트에 V63 추가 (fix/it-sql-v63-columns, S)

### 함정
- 마이그레이션을 나열해 표를 만드는 `@Sql` IT 14곳(V35~V59 목록)에 #337 의 V63(`journey_leg` 안내 칸 6개)이 빠져 엔티티 INSERT/SELECT 가 `column "direction_name" does not exist` 로 죽었다(RerouteProposalStoreIT 23·JourneySchemaIT 1·RerouteProposalExpiryIT 1) / 가드: 엔티티에 칸을 더하는 마이그레이션은 `grep -rl "V35__" src/test/java` 목록에도 한 줄 추가. V60·V61·V62 는 그 IT 들이 쓰는 엔티티 칸이 아니라 넣지 않았다

### 검증
- 일회용 st-pg/st-redis 전체 2833 중 실패 13 = 기존 무관 그대로(JourneyEvaluationIT 7·JourneyEvalReadPathIT 2·JourneyTransferAssessmentIT 1·RerouteRemainingPathOtpIT 1·RerouteRemainingPathOtpLiveIT 1·JourneyNotificationSchemaIT 간헐 1). V63 관련 25건 → 0

## 2026-10-10 코레일 구간 인접 판정 — 노선 순서(역 ID) 폴백 (fix/subway-adjacency-korail-sections, S)

### 확정
- `SubwayStationAdjacency` 이름 표(subway_segment)는 **서울교통공사 구간 276역뿐**. 1호선 경부·경인·경원, 3호선 일산선, 4호선 과천·안산선은 늘 "인접 아님" → 위치 출발 사건 0. 10-10 Redis `subway:dep:*` 실측: 1001=124~133(서울역~청량리)만, 1003=319~352, 1004=409~434. 수원 `departed[]` 항상 빔, 같은 원인으로 M7 판정·떠난 열차 선택도 그 구간 불가
- 폴백: 이름 표에 없으면 `SubwayLineOrder.nextOf/prevOf`(GTFS 패턴, 역 ID, 그 열차 방향)로 바로 앞뒤인지 본다. 답이 하나일 때만 답하므로 분기역(구로·병점)은 여전히 false — 순간이동을 출발로 읽지 않는 원칙 유지
- 코레일 구간 위치 원천은 출발(2) 상태를 거의 안 준다(10-10 실측 korail ARRIVED 448 / ENTERING 11 / DEPARTED 0) → 출발 사건은 movedStation(역 바뀜) 경로로만 생긴다
- worker 에서 패턴 캐시가 비면 첫 호출은 false + loadLater(OTP 1회 적재). 이후부터 판정

### 좌표
- SubwayStationAdjacency.isAdjacentInOrder / SubwayTrainTransitionTracker.isSameTrainTrack·movedStation

### 함정
- 스크래치 clone 컨텍스트 IT: env 더미는 api.env 키만. oauth.env 더미 → `oauth.kakao.app-id` Long 바인딩 실패, toss.env 더미 → mTLS keystore 파일 없음으로 부팅 사망. DB/Redis 는 로컬 st-pg(55432)·st-redis(56379)

### 검증
- 단위: `--tests '*SubwayStationAdjacencyTest' --tests '*SubwayTrainTransitionTrackerTest'` → 24/0
- 컨텍스트 IT(st-pg/st-redis): `SubwayRideScenarioIT`·`NextrouteApplicationTests`·`SubwayRingIT` → 26/0
## 2026-10-10 #317 이 역 전에 종착하는 열차 제외 (fix/subway-arrivals-terminates-before, S)

### 확정
- 수원 `병점행 · 진위` 의 정체 = 반대 방향이 아니라 **같은 방향인데 조회역 상류(병점)에서 종착**. 도착 API 가 수원 목록에 싣는다(10-10 17시 7회 연속 실측). PR-1 의 방향 필터로는 못 잡는다
- 판정: 조회역에서 상류로 걸으며 **열차 현재 역을 만나기 전에** 종착역 이름이 나오면 제외. 위치가 경계인 이유 = 순환선(2호선 강남 내선 성수행은 성수를 지나 한 바퀴 오는 열차 — 위치까지만 걸으면 성수를 안 만남)
- 위치·종착 이름 모름, 이름 불일치, 판정 예외 → 남긴다(잘못 빼는 쪽이 더 나쁨). 상류 최대 20역, 갈래 합류점에서 prevOf 가 empty 라 거기서 멈춤(병점 상류는 세마/서동탄 갈래라 병점까지만)

### 좌표
- SubwayTrainSegmentResolver.terminatesBefore / SubwayStationArrivalQueryService.getArrivals 필터

### 검증
- `./gradlew test --tests '*SubwayTrainSegmentResolverTest' --tests '*SubwayStationArrivalQueryServiceTest'` → 34/0 (terminatesBeforeBoard, dropsTrainTerminatingBeforeStation)
## 2026-10-10 #317 구간 앵커 도착 예정 = GTFS 계획 초로 통일 (fix/subway-segment-scheduled-only, S)

### 확정
- 사용자 결정: `segment.expectedAt` 은 실측 말고 **계획 시간으로 통일**. `source` 는 늘 `SCHEDULED`, enum `MEASURED` 는 계약 호환용으로만 남김
- 링 ETA(SubwayRingSignalReader)의 실측 사용은 그대로 — 이번 변경은 역 도착 응답 `segment` 만

### 함정
- MEASURED 16~25초(이대→아현 16s, 역삼→강남 21s, 계획 90s) ← SubwaySegmentTimeRecorder 가 arvlCd 3→0(진입)을 도착으로 잼, 진입 신호가 역 닿기 한참 전에 옴 / 가드: SubwayTrainSegmentResolverTest.scheduledEvenWithMeasuredSamples
- 실측 출처: 2026-10-10 17:09~17:18 운행 시간대 10역 6회 폴링, #317 코멘트

### 검증
- `./gradlew test --tests '*SubwayTrainSegmentResolverTest' --tests '*SubwayStationArrivalQueryServiceTest' --tests '*SubwayStationControllerTest'` → 37/0
- 전체 `./gradlew test`(3 브랜치 합본, st-pg/st-redis) → 2838 중 실패 12. 기존 무관(main 동일): JourneyEvaluationIT 7·JourneyEvalReadPathIT 2·JourneyTransferAssessmentIT 1·RerouteRemainingPathOtpIT 1. JourneyNotificationSchemaIT 1 = 'Unable to rollback against JDBC Connection' 플래키, 단독 재실행 20/0

## 2026-10-10 #317 후속 3건 배포 (#350·#351·#352, main b802d2e6)

### 배포
- 18:16 KST. worker 먼저 → api. 마이그레이션 없음(jar 안 64개, 기존 VPS jar 와 목록 동일)
- worker `nextroute:20261010-181556-b802d2e6`, api `nextroute:20261010-181637-b802d2e6`
- 이전: 둘 다 `…-922953a4`(api `20261010-170022`, worker `20261010-165940`) → `./deploy.sh rollback-api|rollback-worker`
- jar 백업 `app.jar.bak-20261010-pre-317-followup`, 새 jar sha256 `bcbddf409df520c6…` 로컬·VPS 일치
- 절차: 스크래치 clone(main b802d2e6) `./gradlew bootJar` → jar 안 `isAdjacentInOrder`·`terminatesBefore` 확인 → 백업 → scp → `DEPLOY_REVISION=b802d2e6 ./deploy.sh worker` → `./deploy.sh api`. `docker inspect` 로 두 컨테이너 새 태그 확인
- 배포 전 확인: 운영 리비전 922953a4 가 b802d2e6 의 조상(사이 커밋 = 이번 3건 + 문서·테스트뿐)

### 검증
- 배포 후 30분 ERROR 0(api·worker)
- segment: 8역 응답 전부 `SCHEDULED`, 60~150s(이대→아현 16s → 60s, 강남→교대 90s)
- 코레일 출발 기록: 배포 6분 만에 `subway:dep:2026-10-10:1001:*:1001080*` 키 29개(배포 전 0)
- 수원 `departed[]`: 18:23 상행 `0474 광운대행 @화서 source=POSITION`(배포 전 늘 빔)

### 미결
- 수원 상행 병점행 제외 실사례 미확인(18:17~18:21 남쪽발 병점행 없음). 확인: `curl -s https://api.refit-100.site/api/subway/stations/1001080155/arrivals | jq '.directions[] | select(.direction=="상행") | .trains[] | select(.destinationName=="병점")'` 가 비면 OK

## 2026-10-10 배포 기록 — #328 기기 익명 계정 (api)

### 배포
- 15:29 KST api 교체 `26fc4554` → 이미지 `nextroute:20261010-152947-26fc4554`, 이전 `20261010-012003-7c336de8`(`./deploy.sh rollback-api`). worker 는 바꾸지 않음(`927af672`)
- jar 백업 `app.jar.bak-20261010-pre-device-auth`. 배포 전 `auth_identity` 덤프 `/root/backups/auth_identity-20261010-pre-v62.sql`(TOSS 93·APPLE 1·KAKAO 1)
- V62 는 jar 안에 포함(마이그레이션 62개) → api 부팅 시 Flyway 가 적용(`Successfully applied 1 migration ... now at version v62`, 0.024s). 별도 수동 SQL 없음
- 롤백 시 주의: 이전 이미지는 V62 를 모른다 — Flyway 기본값(`*:future` 무시)이라 부팅은 되고, CHECK 에 DEVICE 가 남아 있어도 구 코드 동작엔 영향 없음

### 검증
- 운영 DB: `auth_identity_provider_check` 에 DEVICE, `uq_auth_identity_single_app_provider`·`uq_auth_identity_user_provider` 조건에 DEVICE 제외 확인
- 공개 도메인 실호출: `/api/auth/device` 발급(provider=DEVICE) → `/api/me` `identities=[]`·이름/이메일 null → `/api/route/fav` 200 → 같은 비밀값 재진입 같은 userId → `/api/auth/reissue` 200 → 형식 위반 400 `INVALID_DEVICE_SECRET` → `DELETE /api/auth/me` 204 → 옛 토큰 401
- 시험 계정(userId 96)은 탈퇴로 정리됨(auth_identity 0행, users.deleted_at 채움). 배포 후 api ERROR 0
- 남은 것: 앱 출시(`docs/plan/device-anonymous-auth/APP-API-CHANGES.md`)

## 2026-10-10 #357 push 프레임 링 되감김 — 서버 화면 단조 (fix/ring-push-monotonic)

### 확정
- 역 순번은 원래 단조였다(`targetSequence` 가 직전 상태에서만 전진, 낮은 역 관측 무시). 되감김은 **같은 구간 안 진행률**뿐
- 원인: `segmentProgress` 는 `progressBaseAt` 시점 값이고 앱은 NORMAL+예정 있을 때 상한까지 보간한다. `freeze`·`hold`·위치 폴백 freeze 가 **저장 base** 로 멈추고, `reanchored` 는 `observedAt`(원천 지연) 기준이라 지금 화면보다 낮아진다. 앱 가드(`JourneyGuidanceLiveActivity.swift` shownSubwayProgress)는 push 프레임에 안 걸린다
- 수정: `SubwayRingCalculator.next()` 마지막 `notBehindScreen` — 같은 고정 세대(validPrevious)·같은 nextStationSequence 에서 새 상태의 now 화면값 < 직전 now 화면값이면 `withAnchor(직전 화면값, now)`(상한 ≥ 값). 식은 앱 `shownSubwayProgress` 와 동일(`SubwayRingState.shownProgressAt`, 소수 4자리 내림)
- 의도된 계약 변경: "멈추면 마지막 저장 base" → "멈추면 지금 화면 값". STALE 링은 보간이 없어 base=화면이라 한 번 올린 뒤 그대로(push 지문도 안정)
### 함정
- 기존 테스트 6개가 저장 base 로 멈추는 동작(= 되감김)을 고정하고 있었다 → 기대값을 화면값으로 수정(enrouteWithoutSecondsFreezes·noObservationFreezes·staleObservationFreezes·frozenProgressNeverGrows·dwellHoldsInPlace·freezesWithoutSeconds·positionBeforeNextStationFreezes)
- 스크래치 IT DB: 일회용 `rp-pg`(:55434)·`rp-redis`(:56381). pg_isready 는 init 중에도 통과 → "ready to accept connections" 2회 뜬 뒤 복원해야 init 스크립트와 안 겹친다
### 미결
- Redis 링 유실(TTL 30분) 시 직전 상태 없이 승차 구간부터 재시작 — 별건
### 검증
- `./gradlew test --tests '*SubwayRing*' --tests '*SubwayGuidance*' --tests '*JourneySubwayGuidance*' --tests '*SubwayRideScenario*'` → 163/163 (신규 NeverBehindScreen 4)
- 전체 `./gradlew test --continue` → 2877 중 12 실패, 전부 기존 무관(JourneyEvaluationIT 7·JourneyEvalReadPathIT 2·JourneyTransferAssessmentIT 1·RerouteRemainingPathOtpIT 1·JourneyNotificationSchemaIT 1 flaky)
### 배포
- 마이그레이션 없음. worker 만 교체(링 갱신기). api 는 스냅샷이 Redis 값을 읽으므로 변경 불필요

## 2026-10-10 지하철 탑승 증거·자동 판정기 제거 (chore/remove-subway-boarding-evidence, 앱 nextroute-mobile#15)

### 확정
- 앱 origin/main 호출 0 확인: `boarding-evidence`·`binding/reset`·`not-boarded`. 앱이 쓰는 건 `train-selection`·`train-candidates`·`trackability` 뿐
- 판정기는 `last_movement_seq IS NOT NULL` 행만 봐서 evidence 0건이면 입력 0 — 죽은 코드였다
- DB 무변경: 컬럼·enum(`MOTION_*`·`PROVISIONAL`)·`subway_binding_event` 행 유지. 링·계승은 기존 PROVISIONAL 행을 계속 다룬다
- 설정 `journey.subway.binding` 은 `lock-timeout`·`algorithm-version` 만 남김. VPS env `JOURNEY_SUBWAY_BINDING_ENABLED=true` 는 무해한 잔여(읽는 곳 없음)
### 함정
- 조사 에이전트가 "컨트롤러 = evidence 3개 엔드포인트"라고 보고했지만 같은 컨트롤러에 선택 API 3개가 더 있었다 → 통째 삭제했다가 복원. 삭제 전 파일의 매핑 전부를 직접 볼 것
- 엔티티 메서드를 정규식/javadoc 경계로 자르다 `inheritTo` 까지 날아갔다(컴파일이 잡음) → 정확한 시작·끝 문자열로 잘라야 한다
### 좌표
- infrastructure/adapter/in/api/journey/JourneySubwayBindingController.java — 선택 API 3개만 남음
- application/journey/service/SubwayBindingLifecycleService.java inherit() — 근거 재발행 제거
### 검증
- `./gradlew test --tests '*Subway*' --tests '*JourneySubwayGuidance*'` → 546/546 (SubwayRideScenarioIT 4·ConcurrencyIT 1·TrainSelectionIT 9·RerouteInheritanceIT 4 실제 실행 확인)
- 전체 `./gradlew test --continue` → 2790 중 12 실패, 전부 기존 무관(JourneyEvaluationIT 7·JourneyEvalReadPathIT 2·JourneyTransferAssessmentIT 1·RerouteRemainingPathOtpIT 1·JourneyNotificationSchemaIT 1 flaky)
- `git grep 'boarding-evidence|SubwayBindingMatch|SubwayTrainMatcher|SubwayBoardingEvidence|SubwayBindingUseCase|findMatchable'` → 0
### 배포
- 마이그레이션 없음. api(엔드포인트 제거)+worker(판정 스케줄러 제거) 교체. 순서 무관

## 2026-10-10 지하철 링 TYPICAL PR-1 — 예정 출처·단계·근거 시각 계약 (feat/ring-eta-source-contract)

### 확정
- 플랜 = `docs/plan/subway-ring-typical-progress/PLAN.md` v2(Opus 리뷰 REVIEW.md 반영). 이 PR 은 **화면 동작 불변**, 칸·지문만
- `SubwayRingState` +5칸: `etaSource`·`alightingEtaSource`(외부), `stage`·`sourceObservedAt`·`sourceSeenAt`(내부). 옛 22인자 생성자 유지, with… 전부 통과(시험 고정)
- `sourceSeenAt` = 갱신기가 결정: 관측 원천 시각이 직전 링 `sourceObservedAt` 과 같으면 직전 `sourceSeenAt` 이어쓰기, 다르면 now. `collectedAt` 은 매 수집마다 새로 찍혀(`RealtimeSubwayCollector:100`) 이 용도로 못 씀(리뷰 R1)
- 계산기 출처: `reanchored`→LIVE, `fromMeasured`→MEASURED, 예정 null 이면 출처 null(`stamped` 가 정규화). 단계: 정차 hold DWELL, 진입 APPROACH, 도착 ARRIVED(승차역 도착은 다음 구간 RUN — `arrivedAt` 가드), LATE, 그 외 RUN, freeze 는 직전 단계 유지
- 하차 예정 출처: 다음 역이 하차역이면 etaSource, 아니면 TYPICAL(남은 구간 GTFS), 하차 예정 null 이면 null
- Context `typical` = 목표 구간만 `SubwayLineOrder.segmentTimes`(정차=같은 패턴 직전 역 도착→출발, 0 이하 null; 운행=출발→도착). 계산기는 아직 안 읽음
- 설정 5개(typical-factor 1.2·default-dwell 30s·stale-after 60s·stale-source-max-age 240s·late-grace 30s) 추가만, 미사용
- 지문에 etaSource·alightingEtaSource 추가 → **배포 직후 진행 중 링마다 ANCHOR push 1건·guidanceVersion 1회 상승(일회성, 허용 — 리뷰 Y4)**
### 함정
- `anchored()` 는 승차역(0) 진행률 1 이면 `advanced()` 로 다음 구간을 만든다 → 호출부가 ARRIVED 를 덮어쓰면 새 구간에 ARRIVED 가 붙어 PR-3 의 단계 역행 금지가 그 구간을 막는다. `arrivedAt(target, …)` 로 순번이 같을 때만 붙임
### 검증
- `./gradlew test --tests '*SubwayRing*' --tests '*SubwayGuidance*' --tests '*JourneySubwayGuidance*' --tests '*SubwayRideScenario*' --tests '*SubwayLineOrder*'` 통과(신규: SubwayRingStateSourceTest 3·Calculator SourceAndStage 5·RedisSubwayRingAdapterIT +2·SubwayLineOrderTest +2·SubwayRingIT +1·Decider +1·Payload +1)
- 전체 `./gradlew test --continue` → 2805 중 12 실패, 전부 기존 무관(JourneyEvaluationIT 7·JourneyEvalReadPathIT 2·JourneyTransferAssessmentIT 1·RerouteRemainingPathOtpIT 1·JourneyNotificationSchemaIT 1)
### 배포
- 마이그레이션 없음. api(스냅샷 칸)+worker(링·push) 교체. 롤백 안전: 새 칸은 옛 코드가 무시(Boot 기본 매퍼), 새 enum 은 배포 후 값 추가 금지

## 2026-10-10 지하철 링 TYPICAL PR-2 — 구간 전환 TYPICAL 직선·서버 시계 STALE·LATE 유예 (feat/ring-typical-segment)

### 확정
- 정상 구간 전환(도착 다음 출발 2·위치 DEPARTED/LEFT_PREVIOUS·승차역 도착)은 STALE 대신 TYPICAL 직선: 앵커 = 서버가 그 사건을 처음 본 시각(`seenAt`), 예정 = 운행(출발) 또는 정차+운행(역 도착) × 1.2. 전형 시간 모르면 기존(0 STALE)
- 표본 없는 전역 출발(3) = TYPICAL 운행 직선. 같은 구간 같은 직선이면 `keep`(refreshed, 예정·앵커 불변 → push 안 흔들림)
- MEASURED 앵커 = 서버가 전역 출발을 처음 본 시각(`seenAt`), 예정 = 그때 + 실측 중앙값. `seenAt` 없으면(옛 경로·시험) 종전 원천 기준. 같은 구간 MEASURED/LATE 진행 중이면 keep
- LATE = 예정 + `late-grace`(30s) 경과(서버 시각을 아는 관측만, 옛 경로는 예정 그대로)
- STALE: 도착 관측은 **`presentAt`(스냅샷 수집 시각) 기준 60s** 또는 원천 시각 240s 초과. 위치 관측은 종전(원천 시각 + freshness 120s) — 위치는 전이 로그라 달리는 동안 갱신이 없어 서버 시계로 재면 운행 중 STALE 이 된다
- 새 근거 없는 신선한 관측(초 없는 99·모름·위치 아직 전역·다른 역 행)은 STALE 대신 `keep` — 그리던 직선 유지, 예정+유예 지나면 LATE, 멈춘 STALE 링이면 NORMAL 로
- 위치 ARRIVED/ENTERING 은 NORMAL(사실)
- Context `typical` 은 순번 → 시간 함수(갱신기가 tick 안에서 memo). 구간 전환 때 다음 구간 값이 필요해서
### 함정
- `collectedAt` 은 행이 굳어도 매 수집 갱신 → STALE 에는 원천 240s 이중 가드가 필수(리뷰 R1)
- 재생 하네스에서 OTP 패턴 적재가 호출당 5초 예산(코드 상수)에 걸려 실패(SSH 터널 경유) → 재생은 `REPLAY_TYPICAL` env 로 GTFS 구간 시간을 SpyBean 주입. 값은 운영 OTP GraphQL 1회(서울2호선 본선 외선 trip 최다 패턴): 서초>교대 30/60, 교대>강남 60/90, 강남>역삼 30/60, 역삼>선릉 30/90
### 검증
- 링 관련 테스트 통과 + 신규 `SubwayRingCalculatorTest$TypicalSegment` 8(전환 TYPICAL·위치 폴백·승차역 정차+운행·같은 행 10 tick 불변·TYPICAL LATE 유예·MEASURED 서버 앵커(journey 202)·서버 시계 STALE 3방향·전형 모름 종전)
- 기존 시험 3건 계약 변경 반영(초 없는 99·위치 아직 전역·초 없는 전역 출발 반복 → keep NORMAL), IT 2건(MEASURED 앵커 = sourceSeenAt, 위치 도착 NORMAL)
- 전체 `./gradlew test --continue` → 2813 중 12 실패, 전부 기존 무관
- 재생(2호선 7399 외선 서초→선릉, 2026-10-10 22:57~23:06 KST 녹화): 기존 STALE 120초·LATE 30초·전역 정차 멈춤 240초 → PR-2 STALE 0·LATE 0·전역 정차 멈춤 240초(PR-3 대상)
### 배포
- 마이그레이션 없음. worker(링)+api(스냅샷) 교체

## 2026-10-10 지하철 링 TYPICAL PR-3 — 전역 정차를 같은 구간 직선에 (feat/ring-dwell-run-line)

### 확정
- 전역 진입·도착(4/5): `hold` 대신 정차 직선 — base(같은 구간 화면|0) → 정차 지점 `상한 × 정차/(정차+운행)`, 예정 = 정차 시작 + 정차 × 배수, TYPICAL·DWELL·`PREV_STATION_STOPPED`+역명. 정시면 운행 직선과 기울기 동일(꺾임 없음, 시험 고정)
- 같은 4/5 반복 → 정차 시작 재앵커 금지(refreshed). 정차 예정 경과 → 정차 지점에서 멈춤(사유 유지, eta null)
- 정차 시작 = 직전 링이 바로 그 역 도착이면 그 도착을 처음 본 시각(리뷰 Y5), 아니면 이 관측을 처음 본 시각
- 구간 단계 역행 금지(리뷰 R4): 같은 구간에서 RUN 이후 단계면 늦게 온 4/5 는 keep
- 역 도착으로 넘어간 새 구간(`advanced` 비출발)도 정차 직선부터
- 하차 예정: 정차 직선(DWELL·TYPICAL)이면 다음 역 도착 = 정차 끝 + 운행 × 배수 후 기존식(리뷰 R3)
- 원칙 Javadoc 갱신: 계산기 "모르면 멈춘다" → "느리게라도 움직이되 TYPICAL 로 밝힌다", HoldReason·Quality·Guidance·State
- PLAN 정정: v2 의 정차+운행 "한 직선" → 비례 정차 지점 직선(정차 초과 시 상한까지 차는 문제, 실녹화 교대 87초 vs GTFS 60초)
### 검증
- 신규 `SubwayRingCalculatorTest$DwellLine` 5(첫 정차 직선·반복/초과·정시 기울기 동일·R4·정차 시작=직전 도착) + PR-2 승차역 시험 계약 갱신
- 링 관련 전부 통과. 전체 2819 중 13 실패: 기존 무관 12 + `RerouteRemainingPathOtpLiveIT` 1(localhost:18080 OTP 가 열려 있을 때만 켜지는 실 OTP 시험 — 재생용 SSH 터널 때문에 켜짐, 환경 의존)
- 재생(7399 외선 서초→선릉): 전역 정차 멈춤 240초 → 정차 초과분 정지 94초, push 15건(역당 ≈3.8), STALE·LATE 0
### 배포
- 마이그레이션 없음. worker+api

## 2026-10-10 지하철 링 TYPICAL PR-4 — 하차 예정 항상 (feat/ring-alighting-always)

### 확정
- 하차 예정 계산을 `SubwayRingAlightingEstimator` 로 분리(갱신기 위임, 단위 시험 가능)
- 다음 역 예정이 없어도 채운다: 늦음·진입·도착 → 다음 역 = 지금, 정차(예정 없음) → 지금 + 운행×배수, 운행 중 멈춤 → 지금 + 운행×배수×남은 몫. 이후 GTFS 도착 간격×배수. 출처 TYPICAL
- 다음 역 예정이 있으면 종전식(정차 직선이면 운행×배수 추가), 출처는 다음 역이 하차역이고 예정을 그대로 썼을 때만 그 출처
- "지금" 기준 추정은 직전 TYPICAL 하차 예정과 60초 안이면 직전 값 유지 — 안 그러면 시간이 흐르며 30초 눈금마다 push(재생에서 15→19건 → 보정 후 16건)
- 오프라인 보호 연장은 TYPICAL 하차 예정으로도 민다(상한 cap 유지) — Javadoc 명시
- GTFS 를 모르면 null(지어내지 않음)
### 검증
- 신규 `SubwayRingAlightingEstimatorTest` 6(실시간 다음 역+계획 간격 TYPICAL, 다음 역=하차역 출처 유지, 예정 없음 채움 3종, 정차 직선 운행 추가, GTFS 모름 null, 지금 기준 추정 고정)
- 전체 2825 중 13 실패: 기존 무관 12 + `RerouteRemainingPathOtpLiveIT`(터널 의존)
- 재생(7399): 하차 예정 481/481초 채움, push 16건
### 배포
- 마이그레이션 없음. worker(링)+api

## 2026-10-10 지하철 링 재생 하네스·실녹화 회귀 (test/ring-replay-harness)

### 확정
- `SubwayRingReplayIT`: 녹화한 서울 도착(ALL)·위치 원본 → 운영 어댑터(RestTemplate 만 가짜) → 수집기 행 변환·구간 실측·출발 기록 → 도착 스냅샷 / 위치 추적기 → 링 갱신(5초)·push relay. 시계만 녹화 시각으로 1초씩. 매 초 앱 식(`shownSubwayProgress`)으로 화면 값을 CSV(`build/replay/…`)
- 환경 변수 없으면 저장소 조각 `src/test/resources/replay/line2-7399-seocho-seolleung`(2호선 외선 7399 서초→선릉, 2026-10-10 22:50~23:06 KST, 6개 역 행만·필드 축소, ~800KB)으로 돌고 회귀 단언: STALE 없음·같은 구간 되감김 없음·하차 예정 항상·역당 push ≤ 6. `REPLAY_DIR` 를 주면 그 녹화로 CSV 만
- GTFS 구간 시간은 `REPLAY_TYPICAL`(SpyBean `SubwayLineOrder.segmentTimes`·`arrivalGapSeconds`) — 시험 환경은 OTP 패턴 적재(호출당 5초 예산)를 못 한다. 값 출처: 운영 OTP GraphQL(서울2호선 본선 외선 trip 최다 패턴)
- 도구: `tools/subway-replay/record.py`(15초 녹화, 1·2호선 도착 행 필터), `pick.py`(지난 역 많은 열차), `render.py`(CSV → HTML 비교 그래프)
### 함정
- `RealtimeSubwayCollector` 는 worker 프로필 전용 빈 — 하네스가 같은 부품으로 직접 만들고 `toTrain` 만 리플렉션 호출
- Gradle 은 env 를 test 입력으로 안 봐서 재실행에 `--rerun` 필요
- 위치 응답을 걸러 넣을 때 `errorMessage.total` 도 행 수로 맞춰야 COMPLETE 로 본다(아니면 추적기가 통째로 버림)
### 검증
- 조각 모드 `./gradlew test --tests '*SubwayRingReplayIT'` 1/1 통과(main 1010d7ee = PR-1~4 반영)
- 전체 녹화 비교(7399): 기존 bb1aba23 STALE 120초·LATE 30초·도착 전 정지 240초+ → PR-4 STALE 0·LATE 0·정지 94초(정차 초과분)·하차 예정 100%·push 16

## 2026-10-11 배포 기록 — 지하철 링 TYPICAL (#360·#363·#364·#365·#366)

### 배포
- 00:09 worker → 00:10 api, main `f88481fc`. 이미지 worker `nextroute:20261011-000947-f88481fc`, api `nextroute:20261011-001023-f88481fc`. 이전 `…-bb1aba23`(`./deploy.sh rollback-worker`·`rollback-api`)
- jar sha256 `5c6cc801ebc9ad18…` 로컬·VPS 일치(2MB 조각 69개 업로드). 백업 `app.jar.bak-20261011-pre-ring-typical`
- 마이그레이션 없음(운영 V64 그대로). 설정 추가분(typical-factor 등)은 yaml 기본값 — compose 변경 없음
### 검증
- `docker inspect` 로 두 컨테이너 새 태그 확인, 기동 16초, 배포 후 ERROR 0(api·worker)
- 자정 무렵이라 진행 중 지하철 여정 없음 — 실여정 확인은 다음 탑승
### 앱 인계
- `docs/plan/subway-ring-typical-progress/HANDOFF.md` 갱신: 앱 main `e9d140a` 는 etaSource TYPICAL 시각 숨김·정차/늦음 문구·STALE 문구가 이미 맞다. 남은 것 = `alightingEtaSource` 디코드·완곡 표기, holdReason 을 "멈춤"으로 해석하는 코드 점검

## 2026-10-11 지하철 도착 행 신선도 필터 (fix/subway-arrivals-drop-stale-rows)

### 확정
- 증상: 여정 210(신분당선 열차 18, 00:23 선택) 링이 승차역 0·STALE 에서 안 움직임. 원인 = 그 열차는 00:09 종착(신사)으로 운행 끝 — 원천이 막차 뒤에도 노선 마지막 행(00:06 "강남 도착")을 계속 내보냈고, 후보 목록이 그것을 "곧 도착"으로 보여 줬다. 링은 원천 240초 초과라 STALE 로 정상 판정
- `SubwayRealtimeArrivalReader` 가 `recptnDt` 240초(`MAX_ROW_AGE`, 링 stale-source-max-age 와 같음) 넘은 행을 `select`(후보·역 도착 노선도·노선별 도착·탑승 시각 추정)와 `justDepartedTrainNos` 에서 버린다. 시각 없거나 못 읽으면 남김
- 기존 `hasPassed` 는 출발(2)·남은 초 음수만 걸러, 남은 초 0 인 도착(1)·진입(0) 행은 몇 분 지나도 남았다
### 검증
- `SubwayRealtimeArrivalReaderTest` 12/12(신규 3: 막차 뒤 19분 전 도착 행 제거, 200초 지연 행 유지, 막 떠난 열차 낡은 행 제거)
- 전체 2828 중 12 실패, 전부 기존 무관
### 배포
- 마이그레이션 없음. api(후보·노선도) + worker

## 2026-10-14 평가기 선점 순서: 급한 환승 먼저 (feat/journey-evaluator-urgent-first)

### 확정
- 선점 정렬 = `(evaluation_urgent OR next_evaluation_at <= now − starvationGuard) 먼저, 그다음 next_evaluation_at`. 스위치 `claim-order`(URGENT_FIRST 기본, DUE_TIME = 롤백)
- 급함 = `JourneyEvaluationIntervalPolicy.Decision.urgent()`(AT_RISK·NEAR — 간격을 최소로 줄인 바로 그 판단) + `scheduleEvaluationAt`(시작·단계 전이·경로 교체 수락)이 true 로 심음. 평가가 끝날 때마다 `finishEvaluation` 이 다시 정한다
- 기다림 상한 60초. `maxInterval + guard < staleAfter` 부팅 검증(기존 `max < staleAfter` 검사 **뒤**에 둬야 그 검사의 메시지가 유지된다)
- EDF 기각: 과부하에서 이미 마감을 넘긴 비급 여정들이 가장 이른 마감이 돼 급한 여정이 다시 밀린다
- BLOCKED(공급자 막힘)는 urgent 가 아니다(간격 정책 그대로) — 막힌 동안 급한 줄을 차지하지 않는다

### 함정
- 엔티티에 컬럼을 추가하면 `@Sql` 로 마이그레이션 목록을 직접 실행해 표를 만드는 IT 13개가 전부 "column does not exist" ← 목록에 V66 누락 / 가드: `grep -rln "db/migration/V35__create_journey.sql" src/test/java` 로 찾아 V66 추가
- 일회용 DB 에 부하 하네스 여정이 남아 있으면(실행을 중간에 끊음) `JourneyDueEvaluatorIT.expiredLeaseIsReclaimed` 가 배치 200 을 남은 행에 빼앗겨 실패 / 가드: 실행 전 lr2 의 journey_* 비우기
- `JourneyNotificationSchemaIT` 인덱스 시험 1건이 묶음 실행에서 "Unable to rollback against JDBC Connection", 단독 실행 20/20 → 공유 컨테이너 묶음 실행의 일시 오류(이 변경 무관)

### 검증
- 묶음: JourneyDueEvaluatorIT 11/11(신규 4: 급함 먼저·DUE_TIME 롤백·밀린 여정 같은 줄·단계 전이 급함), JourneyEvaluationIT 14/21(신규 2 통과, 실패 7 은 기존 무관: route_id null → 예측 미호출), JourneyNotification*IT 전부 통과, JourneyEvaluatorPropertiesTest 12/12(신규 2), JourneyDueEvaluatorSchedulerTest 6/6, JourneyEvaluationIntervalPolicyTest 18/18, 스키마·재탐색·텔레메트리 IT 통과(JourneyNotificationSchemaIT 는 단독 20/20)

### 배포
- **V66 VPS 수동배치 필요**(`V66__journey_session_evaluation_urgent.sql`, V18+ untracked convention). 누락 시 엔티티가 없는 컬럼을 매핑해 api·worker 부팅 실패
- 롤백: env `JOURNEY_EVALUATOR_CLAIM_ORDER=DUE_TIME` + api·worker 재생성(컬럼은 DEFAULT false 라 남겨도 무해)

### 확정 (2026-10-14 측정 뒤 추가)
- **순서만으로는 효과 0**: 200·300·400 에서 급한 여정 판단 나이 p95 그대로(300: 54.7 → 54.0초). 원인 = 스케줄러가 처리량(초당 약 4명)과 무관하게 tick 마다 최대 200건을 선점해 만기 집합이 통째로 작업 큐에 들어가고, 큐의 FIFO 가 실제 순서를 정함
- 배치를 8로 줄이면 순서는 먹히지만(104 → 88초) 묶음 완료를 기다리느라 처리량 8.6 → 5.0회/s
- → URGENT_FIRST 모드에서 **빈자리만큼만 선점하고 기다리지 않음**(`JourneyDueEvaluatorScheduler.refill`: 워커×2 − 실행 중 − 큐). DUE_TIME 은 예전 경로 그대로
- ~~밀린 여정을 급한 줄과 같은 줄에 두면 … 급한 여정이 다시 밀림~~ 추정이었고 측정으로 확인되지 않음: 두 줄 vs 세 줄 p95 300건 52.9 → 52.3초, 400건 79.9 → 79.7초(차이 없음). 세 줄(급함 → 상한 넘긴 밀림 → 나머지)은 설계상 위험(같은 줄에서 더 오래 기다린 비급 여정이 급한 여정을 앞설 수 있음)을 막는 변경으로 유지. 400건 개선은 우선순위 선점과 빈자리 보충을 **함께** 적용한 결과이며 둘을 따로 뗀 측정은 없다(빈자리 보충은 URGENT_FIRST 모드에서만 켜짐)
- 기다림 상한은 이제 "굶지 않게"만 보장한다. 급한 여정 수요가 처리량을 넘는 동안에는 비급 여정이 상한 뒤에도 기다릴 수 있다(측정: 400건에서도 낡음 300초 초과 0)

### 검증 (측정, 로컬 임시 브랜치 = main + 이 기능 + #409, 푸시 안 함)
- 조건: 지연 500ms, 워커·몫 4/4, 정류장 전부 다름, 임박 20%(타는 120초, 모델 300초 → 위험) / 나머지 80%(타는 1,800초, 모델 2,400초 → 여유·약 123초 간격), 창 120초. 지표 = 응답이 위험(AT_RISK·MISSED)인 경우의 판단 경과
| 여정 | p50 DUE_TIME → URGENT_FIRST | p95 | 모름 | 호출/s |
|---|---|---|---|---|
| 200 | — | 31.3 → 30.6초 | 3.3 → 3.3% | 6.8(미포화) |
| 250 | — | 41.9 → 42.6초 | 7.7 → 6.8% | 7.8(미포화) |
| 300 | 16.8 → 13.3초 | 54.0 → 52.3초 | 12.0 → 11.3% | 8.4 → 8.3 |
| 400 | 51.7 → 28.8초 | 117.9 → 79.7초 | 36.7 → 21.9% | 8.6 → 8.4 |
- 처리량 손실 없음, 비급 여정 p95 약 128초(낡음 초과 0)
- 기준(p95 ≤ 20초) 미달 이유: 300건부터 급한 여정 수요만으로 처리량 초과(60명 × 1/12초 ≈ 5명/s > 8.4 ÷ 2 ≈ 4.2명/s). 순서로는 못 막고 처리량을 늘려야 한다
- 원자료: `docs/portfolio/data/b-evaluator/urgent-first-*.tsv`(로컬)

### 미결
- 200건(미포화)에서도 위험 응답 판단 경과 p95 31초 — 순서와 무관한 꼬리. 측정 잔여 효과(환승 시점 경계)인지 실제 지연(첫 평가·유예)인지 미확인
- 단위 테스트: JourneyDueEvaluatorSchedulerTest 8/8(빈자리만큼 선점·빈자리 없으면 선점 안 함), JourneyDueEvaluatorIT 11/11(세 줄 순서)

## #415-3 이벤트 기반 재평가 — 계획·PR-0 (2026-10-14, docs/event-driven-reevaluation-plan)

### 확정
- 계획 = `docs/plan/event-driven-reevaluation/{PLAN,SUMMARY,COST-MODEL}.md`. Opus 검토 반영(codex 대체): 새 칼럼 SQL 전용 + `@DynamicUpdate`, 선점 시 dirty 해제, 트리거 id 순서 잠금 CTE, 완료 `LEAST(nextAt, now+gap)`, 앱 시계 하나 + `clock.skew`, 지문은 리더 메모리, 지하철 역별 캐시는 DEL, 트리거는 `evaluation_urgent` 불간섭, PR-A → A1·A2 분할
- PR-0 실측: 서울 버스 route-all `mkTm` 갱신 중앙값 9초(p90 20초), 관측 지연 중앙값 8~10초. 목표 부하 2,000에서 하루 100만~200만 회 필요(운영 실사용 8.3만/일) → 한도 상향 필요, 노선 감시 상한 약 520만/일
- #410 머지(7465baf2) 전 main 합본 전체 테스트에서 `WithdrawalDeletionBoundaryIT` 7건 신규 실패 발견 → #410 브랜치에 수정 커밋(de19023c) 후 머지

### 함정
- `WithdrawalDeletionBoundaryIT` 는 ddl-auto 로 스키마를 만들어, 엔티티에 원시 boolean 을 매핑하면 기본값 없는 NOT NULL 칼럼이 생기고 직접 insert 가 깨진다 ← 가드: 새 매핑 칼럼은 그 IT insert 에 추가(또는 매핑하지 않음 — #415-3 은 SQL 전용)
- 운영 여정 175건(대부분 시험)은 노선 공유율 추정에 못 씀 → 서울 승차 데이터 `CardBusTimeNew`(별도 키 SEOUL_BUS_USAGE)로 대체. 필드명이 시간대마다 `HR_n_GET_ON_NOPE`/`TNOPE` 로 섞여 접두사로 읽어야 함

### 미결
- 공급자 한도 상향 신청(사용자 몫), 신청 근거 숫자 = 사용자 수와 무관한 상한 약 520만/일
## #415-3 PR-A1 재평가 트리거 핵심 (2026-10-14, feat/reeval-trigger-core)

### 확정
- V67: `journey_session.evaluation_claimed_until`·`evaluation_dirty`(NOT NULL default false)·`last_evaluated_at` + 부분 인덱스 `idx_journey_session_active_nav`. **엔티티 미매핑(SQL 전용)** + `JourneySession` `@DynamicUpdate`
- 선점: `evaluation_claimed_until = lease`, `evaluation_dirty = false`(죽은 워커 표시 물려받기 방지)
- 완료: dirty 면 `LEAST(:next, :now + dirtyGap)`, dirty·claimed 해제, `last_evaluated_at = :now`. dirtyGap = 이번 평가의 등급(`JourneyEvaluationIntervalPolicy.tierOf`) 최소 간격
- 트리거 `JourneySessionRepository.requestReevaluation`: CTE `ORDER BY id FOR UPDATE`(교착 방지) → 처리 중이면 dirty 만, 아니면 `LEAST(next, GREATEST(now, last + minGap))`. RETURNING (id, claimed)
- `ReevaluationTrigger`(포트) + `JdbcReevaluationTrigger`: 가장 급한 등급으로 중복 제거 → 급한 등급부터 상한 500 → 포화(30초 넘게 밀린 여정 200+)면 주의·여유 미룸 → 등급마다 한 트랜잭션. 미룬 여정은 `TriggerResult.deferred` 로 돌려줌(A2 가 지문 갱신 안 하고 재전송)
- 등급 = 간격 정책과 같은 기준(위험·5분 이내 긴급 / 15분 이내 주의 / 그 밖 여유). `tierOf` 를 `decide` 와 따로 둔 이유: BACKOFF 가 근거를 덮어 원래 급한 정도가 사라짐
- 트리거는 `evaluation_urgent` 불간섭(#410 단일 근거 유지)
- 시계 = 앱 `:now` 하나(DB now() 기각, Clock.fixed IT 다수) + `journey.clock.skew` gauge(분 1회 `select now()`)
- 설정 `journey.navigation.reeval.*` 기본 enabled=false·shadow=true → 이 PR 은 동작 변화 0(완료 SQL 의 dirty 분기는 dirty 가 항상 false 라 기존과 같음)

### 함정
- yaml 블록을 처음에 `journey.reroute` 아래에 넣었다(정규식으로 "다음 4칸 키"를 찾다 navigation 밖으로 나감) ← 가드: `ReevaluationDefaultsTest` 가 실제 yaml 바인딩·기본값 확인
- "지나온 환승" = `toLegIndex < currentLegIndex`(`isUpcoming` 은 `>=`). 시험 입력을 CURRENT_LEG 로 줘서 한 번 틀림
- `GREATEST`·`LEAST` 는 NULL 을 무시한다(Postgres) → `last_evaluated_at` NULL 이어도 `now` 로 당겨짐(시험으로 확인)

### 좌표
- `domain/journey/repository/JourneySessionRepository.java` claimDueBatch·finishEvaluation·requestReevaluation·countOverdueSince
- `application/journey/reeval/*`, `application/journey/observability/{JourneyReevalMetrics,ClockSkewMonitor}.java`
- `JourneyEvaluationService.nextEvaluation`(Schedule.dirtyGapSeconds), `JourneyEvaluationScheduleWriter.finish`

### 배포
- V67 Flyway 자동(tracked). 플래그 전부 off → 동작 변화 없음. 켜는 건 PR-A2(지하철 변화 감지) 이후

### 검증
- `JourneyReevaluationTriggerIT` 17/0 (앞당김·뒤로 안 밀기·NULL 처리 중 표시·dirty→완료·정책 더 이른 시각 존중·선점 dirty 해제·livelock 5회·선점 트랜잭션 중 트리거 대기→dirty·반대 순서 동시 교착 없음 20회·엔티티 저장이 트리거 칸 안 되돌림·끝난/삭제/TRACK 불변·urgent 불간섭·그림자·상한·포화 차단·중복 등급·단계 전이는 여전히 CAS 깸), `JourneyDueEvaluatorIT` 11/0, `JourneyNotificationLostClaimIT` 2/0, `JourneyEvaluationIntervalPolicyTest`(+tierOf 4)·`ClockSkewMonitorTest` 2·`ReevaluationDefaultsTest` 2 통과
- 변형 시험 4건 모두 검출: `@DynamicUpdate` 제거→엔티티 저장 시험 실패 / 트리거가 처리 중 무시→livelock·dirty·래치·LEAST 4건 실패 / 선점이 dirty 유지→1건 / 완료 LEAST→GREATEST→2건. 전부 원복
- Opus 코드 리뷰(High 0) 반영: ①트리거 트랜잭션 `REQUIRES_NEW` + `TransactionException` 도 잡음(호출자 트랜잭션 합류 시 등급 분리 깨짐·rollback-only 폭발) ②`last_evaluated_at`·dirty 기준 = 저장 직전 시각(계산 전 시각이면 외부 호출이 느린 여정일수록 최소 간격 무효) ③provider 차단 시 등급 RELAXED(×4 백오프를 dirty 가 무르지 않게) ④트리거 CTE `next_evaluation_at IS NOT NULL`(LEAST(NULL,x)=x 로 예정 생성 방지) ⑤상한 초과 시 섞어서 고름(작은 id 편향 → 큰 id 굶음) ⑥포화 집계는 TRACK 포함이 의도(평가기가 둘 다 선점)
- 🔴 불변식: 선점은 `next_evaluation_at` 과 `evaluation_claimed_until` 을 **같은 값**으로 적는다. 그래서 "처리 중 아님(claimed_until ≤ now)"이면 증서도 지난 값이고 `LEAST(지난 증서, …)` 가 증서를 보존한다. 처음 쓴 만료 시험이 둘을 다르게(표시만 과거) 만들어 CAS 가 깨지는 걸로 나왔는데, 실제로 생길 수 없는 상태였다 — 시험을 불변식대로 고침. 이 불변식을 깨는 변경(선점이 둘 중 하나만 적기)은 금지
- 추가 시험: 만료 증서 보존 + 늦은 워커 저장 / 버려진 완료 뒤 남은 처리 중 표시는 dirty 만 → 다음 선점이 지움 / 등급별 DB 실패 격리(단위) / provider 차단 시 RELAXED(단위). `JourneyReevaluationTriggerIT` 19/0, `JdbcReevaluationTriggerTest` 1/0
- 리뷰 반영 전 전체 `./gradlew cleanTest test --continue` → 2981 중 12 실패, 전부 기존 무관
- 리뷰 반영 후 전체 `./gradlew cleanTest test --continue` → 2985 중 12 실패, 전부 **기존 무관**(같은 구성)
## #415-1 환승 위험 파이프라인 단계별 계측 (2026-10-14, feat/journey-pipeline-stage-metrics)

### 확정
- 새 지표 (전부 SLO 경계 구간만, 백분위 구간 통째 켜기 안 함 — tag 조합 × 약 70개 시계열 방지)
  - `journey.evaluation.claim.duration` 선점 쿼리 1회 (10ms~2.5s)
  - `journey.evaluation.tick.duration{claimed=none|some}` tick 한 바퀴. 빈 tick 섞으면 분포가 선점 쿼리로 뭉개져서 가름
  - `journey.evaluation.start-lag` = 선점 전 `next_evaluation_at`(dueAt) → worker 시작. **감지 SLO 에 그대로 더해지는 몫**(다음 tick 대기 + 선점 순서 밀림 + 큐 대기 전부 포함). 경계 1·5·10·30·60·120·180초
  - `journey.evaluation.queue-wait` = 실행기 submit → 시작. start-lag − queue-wait = 선점 쪽 몫
  - `journey.evaluation.judgment{changed=true|false}` EVALUATED 만. false 비율 = 바뀐 것 없이 돈 평가 → 이벤트 기반 재평가(#415-3) 전후 비교 기준선
  - `journey.notification.delivery-lag{channel}` 적재(created_at) → 발송 성공. 재시도 건도 첫 적재부터
  - `subway.realtime.collect.duration{collector=arrival|position, scope=all|full|active}` 수집 한 바퀴
  - 설정: `management.metrics.distribution.slo` 로 `http.server.requests`(50ms~5s)·`hikaricp.connections.acquire`(1ms~1s) 구간
- 기존 `journey.evaluation.duration` 에도 구간 추가(100ms~10s)
- 실행기 큐 길이·활성 스레드는 **새로 안 만듦**: Boot 가 이미 `executor_queued_tasks{name="journeyEvaluatorExecutor"}`·`executor_active_threads` 를 운영에서 내보내는 중(2026-10-14 VPS Prometheus 조회로 확인)
- CPU·메모리 = Boot 기본 `process_cpu_usage`·`jvm_memory_used_bytes` 그대로
- 이벤트·분배 수는 **3번으로 미룸**: 측정 대상 구조가 아직 없음. 지금은 judgment changed 비율이 그 기준선
- 버스 수집기(BusArrival/PositionScheduler cron)는 계측 안 함: 평가기 경로가 아님(ML 수집). 평가기의 버스 조회 지연은 #415-2 `http.client.requests` 몫

### 함정
- `JourneyNotification.created_at` 은 `timestamp`(시간대 없음), 값은 `LocalDateTime.now(clock)`(KST clock, `JourneyNotificationEnqueuer`). `sent_at` 은 timestamptz. DB 에서 `sent_at - created_at` 하면 세션 시간대에 따라 9시간 어긋남 ← 가드: 앱에서 `createdAt.atZone(clock.getZone())` 로 되돌려 같은 clock 의 now 와 뺌. IT 가 UTC 변환 변형을 잡음(확인함)
- start-lag: 선점 만료로 다시 잡힌 여정은 dueAt = 직전 leaseUntil 이라 워커 사망 지연이 lease 만큼 덜 잡힘(Javadoc 명시)
- YAML `slo` 키는 대괄호 없어도 스칼라 Map 바인딩으로 같은 키가 됨(변형 시험에서 통과) — 테스트는 "키 누락"을 잡는 것

### 좌표
- `JourneyDueEvaluatorScheduler.tick/submit/evaluateOne` 계측 지점
- `JourneyEvaluationService.Report` 에 `changed` 추가(4번째 필드)
- `JourneyNotificationOutboxStateService.markSent` delivery-lag
- `RealtimeSubwayCollector.collect` finally / `RealtimeSubwayPositionCollector.collect` 끝

### 미결
- #410(급함 우선 선점, 오픈)과 `JourneyDueEvaluatorScheduler`·claim 경로 겹침. 나중 머지 쪽이 맞춤
- PromQL 예: `histogram_quantile(0.95, sum by (le) (rate(journey_evaluation_start_lag_seconds_bucket[5m])))`, SLO 안 비율 `rate(..._bucket{le="30.0"}[5m]) / rate(..._count[5m])`

### 배포
- 마이그레이션 없음. worker(평가기·relay·수집기) + api(http·hikari 구간) 재배포

### 검증
- `./gradlew test --tests '*JourneyDueEvaluatorSchedulerTest' --tests '*RealtimeSubwayPositionCollectorTest' --tests '*JourneyNotificationRelayIT' --tests '*MetricsDistributionConfigTest'` → 11/0 · 7/0 · 14/0 · 2/0 (신규: 스케줄러 5, 수집기 1, relay 1, 설정 2)
- 변형 시험: delivery-lag 시간대를 UTC 로 바꾸면 relay IT 실패 / yaml `http.server.requests` 줄 삭제 시 설정 테스트 실패 — 둘 다 원복
- 전체 `./gradlew cleanTest test --continue`(st-pg:55432·st-redis:56379 + db/api/auth/oauth/toss env) → 2955 중 12 실패, 전부 **기존 무관**(JourneyEvaluationIT 7·JourneyEvalReadPathIT 2·JourneyTransferAssessmentIT 1·RerouteRemainingPathOtpIT 1·JourneyNotificationSchemaIT 간헐 1 — 이전 기록과 같은 구성)
- env 없이 돌리면 293건 컨텍스트 로드 실패(`password authentication failed for user "${POSTGRES_USER}"`) — 환경 문제, 코드 무관
- (2026-10-14 main 반영) #410 이 `tick()` 을 급함 우선 모드에서 `refill()`(빈자리만 선점, 안 기다림)로 바꿔 계측을 refill 에도 넣음: 선점 쿼리 시간, tick = 선점+넘겨주기, 빈자리 없어 선점 안 한 tick 은 `claimed=none`. DUE_TIME(롤백 경로)은 기존 배치 대기 tick 그대로
## #415-2 외부 API 호출 지표 보강 (2026-10-14, feat/http-client-metrics-uri)

### 확정
- `uri=none` 원인: 공공데이터 어댑터 12개가 `URI.create(...)` 완성 URI 를 넘김(키가 이미 인코딩돼 있어 템플릿으로 바꾸면 이중 인코딩 → "미등록"). 운영 none = ws.bus.go.kr·apis.data.go.kr·swopenAPI.seoul.go.kr (2026-10-14 Prometheus)
- 해결 = 어댑터는 그대로 두고 `ExternalApiObservationConvention`(ClientRequestObservationConvention @Component, Boot 가 RestTemplate·RestClient 둘 다에 자동 적용). 주소 틀 없을 때만 경로 조각을 가림: 남김 = `[A-Za-z][A-Za-z._-]*[0-9]{0,2}`(≤64자, 20자+ 16진 제외), 나머지(키·숫자·인코딩 한글) `{}`
- span `http.url` 도 같은 규칙 + **쿼리 전부 버림**: 기본값이 `serviceKey` 를 Tempo 로 보내고 있었음(카카오 검색어 같은 사용자 입력도 쿼리)
- 🔴 **평가기·검색이 기다리는 호출은 지표에 아예 없었다**: `SearchTimeBusAdapter.doCallWithin`(서울 버스 실시간, 요청별 기한)·`MlArrivalPredictorAdapter.callApiWithin`(ML 기한 호출)은 JDK HttpClient 직결이라 Observation 미적용. 이슈 배경의 "서울 버스 72.8ms"는 RestTemplate 경로(수집·캐시 쪽) 수치라 평가기 경로 대표값이 아닐 수 있음 → `JdkHttpClientMetrics.send` 로 같은 이름 `http.client.requests`·같은 tag 열쇠 7개(client.name·method·uri·status·outcome·exception·error)로 기록. 기한 초과 = status IO_ERROR + exception HttpTimeoutException
- 구간: `http.client.requests` 50ms~5s, 1500ms 포함(평가기·검색 버스 실시간 기한)
- ML `/predict` 는 운영 30일 기록에 있음 — 현재 프로세스 기동 뒤 호출이 없었을 뿐(계측 누락 아님). 단 기한 호출 경로는 위 이유로 누락이었음
- ODsay 어댑터의 JDK 직결은 제외(기능 미사용)

### 함정
- Prometheus 는 같은 이름 지표의 tag 열쇠가 다르면 한쪽을 버림 ← 가드: 운영 series 에서 열쇠 집합 확인 + Prometheus 레지스트리 scrape 공존 테스트(`error` tag 빼는 변형에서 실패 확인)
- yaml `slo:` 아래 줄을 지우면 빈 맵이라 컨텍스트 자체가 안 뜸(변형 시험 때 배선 테스트 3개 전부 실패한 이유)
- #416 과 yaml `management:` 블록이 같은 자리에 추가됨 → 나중 머지 쪽에서 한 블록으로 합칠 것(중복 최상위 키는 YAML 오류)

### 좌표
- `common/config/ExternalApiObservationConvention.java`, `common/config/JdkHttpClientMetrics.java`
- `SearchTimeBusAdapter.doCallWithin`, `MlArrivalPredictorAdapter.callApiWithin`

### 배포
- 마이그레이션 없음. api + worker 재배포. 배포 후 확인: `count by(client_name,uri)(http_client_requests_seconds_count)` 에 none 사라짐 + `uri="/api/rest/arrive/getArrInfoByRoute",status="IO_ERROR"` 등 기한 경로 출현

### 검증
- `./gradlew test --tests '*ExternalApiObservationConventionTest' --tests '*SearchTimeBusAdapterTest' --tests '*MlArrivalPredictorAdapterTest' --tests '*RouteSearchRealtimeDeadlineIT'` → 15/0 · 5/0 · 9/0 · 1/0 (신규: 경로 가리기 11, 배선 RestTemplate·RestClient·틀 우선 3, Prometheus 공존 1, 기한 초과 지표 단언 1)
- 변형 시험: uri() 무력화 → 배선 2 실패 / http.url 에 쿼리 복원 → 1 실패 / JDK 기록 `error` tag 제거 → Prometheus 공존 실패 / yaml client 줄 삭제 → 배선 실패. 전부 원복
- 전체 `./gradlew cleanTest test --continue`(st-pg·st-redis + env) → 2961 중 12 실패, 전부 **기존 무관**(#415-1 기록과 같은 구성)
- (main 반영) #416 과 같은 자리에 넣은 `management.metrics.distribution.slo` 블록을 한 블록으로 합침(http.server·hikari·http.client 세 줄)
## 2026-10-12 평가기 늦은 결과 경합 시험 (test/journey-evaluator-late-result)

### 확정
- `JourneyLateResultIT`: 워커 A 를 외부 호출(가짜 예측기) 안에 래치로 세워 두고, 그 사이 실제 경로를 돌린 뒤 A 를 푼다. 경우 3개(다른 워커 재선점 / 단계 전이 / 여정 취소) 모두 A=`LOST_CLAIM`, A 를 풀기 전후 DB 흔적(판정·계산 시각·평가 번호·다음 평가 시각·대기 단계 예측·알림 행) 동일. 대조군: 아무도 안 끼면 A 의 결과는 MISSED + 위험 알림으로 남는다(그래야 "반영 0건"이 의미 있다)
- 60초 lease 만료는 `MutableClock` 을 61초 넘겨 만든다. 시작 시각은 마이크로초로 자른다 — 선점 시각을 `=` 로 비교하는데 Postgres 는 마이크로초까지만 담는다
- 두 저장 조건이 경우를 나눠 맡는다: 선점 시각 비교 줄을 지운 변형에서 재선점·단계 전이 2개가 깨지고(EVALUATED), 여정 취소는 `status = 'ACTIVE'` 가 따로 막아 통과

### 함정
- A 가 예측기에 닿지 않음 ← `journey_leg_route_option.route_id` 가 비면 `BusBoardingTimeEstimator` 가 "노선 미해석"으로 조회를 건너뜀(노선표 데이터 없는 DB) / 가드: 시험이 route_id 를 직접 채움
- `JourneyEvaluationIT` 7/19 실패가 **같은 원인**(route_id null → 예측 없음 → UNKNOWN). 이 브랜치는 main 코드 무변경 → 기존 무관. 별건으로 그 시험의 `resolveStopIdentity` 에 route_id 를 채우면 풀릴 것으로 보임(미확인)
- 스크래치 clone 일회용 DB: V1 baseline 재실행 불가(`spatial_ref_sys already exists` / 시퀀스 순서). 로컬 시험 DB(V64) 스키마 덤프 + flyway 이력으로 채움. 필요 env 더미: GONG_API·KAKAO_REST_API_KEY·SEOUL_BUS_USAGE·SEOUL_SUBWAY_MASTER·SEOUL_SUBWAY_ROUTE

### 검증
- `./gradlew test --tests '*JourneyLateResultIT' --tests '*JourneyDueEvaluatorIT' --tests '*JourneyNotificationLostClaimIT' --tests '*JourneyEvaluationIT'`
  - JourneyLateResultIT 4/4, JourneyDueEvaluatorIT 7/7, JourneyNotificationLostClaimIT 2/2
  - JourneyEvaluationIT 12/19 — 실패 7 기존 무관(위 함정)
- 변형 확인: `finishEvaluation` 의 `AND next_evaluation_at = :claimedLeaseUntil` 삭제 시 2/4 실패(재선점·단계 전이, `expected LOST_CLAIM but was EVALUATED`). 원복 후 4/4

### 배포
- 시험만 추가. 마이그레이션·운영 코드 변경 없음

### 확정 (2026-10-13 추가: 대조군을 시험으로 고정)
- 같은 순서를 "선점 시각 대조 없는 저장"으로 돌리는 대조군 3개를 `JourneyLateResultIT` 에 추가. 재선점: A=EVALUATED, B 의 최신 '여유'가 A 의 옛 '놓침'으로 덮이고 위험 알림이 쌓임. 단계 전이: 옛 단계 기준 MISSED·알림 저장. 여정 종료: 상태 조건이 따로 막아 LOST_CLAIM. → bullet 의 "확인 제거 시 3건 중 2건" 이 다시 돌릴 수 있는 근거가 됨
- 대조군 장치 = `@SpyBean JourneyEvaluationScheduleWriter` 로 저장 직전 `next_evaluation_at` 을 그 워커의 선점 값으로 되돌린 뒤 실제 `finish` 호출(대조 조건을 늘 참으로 = 그 줄 삭제와 동치). ACTIVE 행만 되돌림

### 함정
- JPA 저장소 `@SpyBean` 에서 `callRealMethod` 불가("Cannot call abstract real method") ← 인터페이스 프록시. `getSpiedInstance()` 도 null / 가드: 구체 클래스(`JourneyEvaluationScheduleWriter`)를 가로챔

### 검증
- `./gradlew test --tests '*JourneyLateResultIT' --tests '*JourneyDueEvaluatorIT' --tests '*JourneyNotificationLostClaimIT'` → 7/7, 7/7, 2/2
- (main 반영) #410·#420 이 `JourneyEvaluationScheduleWriter.finish` 인자를 7개로 늘려 스파이 스텁 매처를 맞춤
## 2026-10-12 조회 없이 판정 갱신 시험 (test/journey-evaluator-refresh-without-query)

### 확정
- `JourneyRefreshWithoutQueryIT`: 조회 API 를 한 번도 부르지 않고 평가 주기(선점 → 평가)만 돈다. 다음 주기는 DB 를 과거로 돌리지 않고 평가기가 심은 `next_evaluation_at` 까지 `MutableClock` 을 넘겨 만든다(스케줄러 빈은 worker 프로필 전용이라 시험 컨텍스트에 없음)
- 갱신 증거 = `transfer_connection.calculated_at` 증가. 값이 같으면 `evaluation_version` 은 그대로임을 함께 단언 — 번호를 증거로 삼으면 정상 갱신을 실패로 본다
- 두 번째 시험: 조회 없는 사이 갈아탈 버스가 앞당겨지면 COMFORTABLE → MISSED + 위험 알림 행

### 검증
- `./gradlew test --tests '*JourneyRefreshWithoutQueryIT'` 2/2
- 변형 확인: `JourneyEvaluationScheduleWriter.finish` 에서 `if (outcome.changed())` 일 때만 판정 저장 → 첫 시험 실패(calculated_at 그대로). 이 실수가 들어가면 값이 안 바뀌는 여정은 조회 경로의 낡음 기준(5분)에 걸려 UNKNOWN 이 된다. 원복 후 2/2

### 배포
- 시험만 추가. 마이그레이션·운영 코드 변경 없음
## 2026-10-13 조회 부하 하네스 (test/journey-query-latency-harness)

### 확정
- `JourneyQueryLoadIT`(env `JOURNEY_QUERY_LOAD=true`): 앱처럼 여정마다 스레드 하나로 10초 closed-loop 조회, 컨트롤러 경로(`JourneyQueryUseCase.get` + `JourneySnapshotEtaComposer.compose`) 그대로. off/on 은 `JourneyEvaluatorProperties.enabled` 를 실행 중에 뒤집는다. Redis 는 실행마다 새 컨테이너. 결과는 `JQL_OUT` TSV 로 쌓는다
- 평가기 처리량은 **워커 수와 평가기 호출 몫(permits)의 작은 쪽 ÷ 외부 지연**: 지연 500ms·1,000건에서 4/4 = 8.4회/s·모름 85%, 워커4/몫8 = 8.5회/s·84%, 워커8/몫4 = 8.4회/s·71%, 8/8 = 15.4회/s·29%. 한쪽만 늘리면 호출 처리량은 안 오른다(둘 다 기본 4)

### 함정
- env 만 바꿔 다시 돌리면 Gradle 이 test 를 UP-TO-DATE 로 건너뜀 / 가드: `cleanTest test`
- 시험 공통 Hikari 5 는 조회 스레드끼리 커넥션을 다퉈 off/on 을 똑같이 누른다 / 가드: 이 IT 만 10(운영 기본)
- off 응답엔 계산 시각이 원래 없어, 지금 집계는 off 의 모름을 "첫 평가 전"으로 센다(실제 원인은 외부 실패·기한 초과). 해석 시 on 에만 원인 분류를 쓴다
- 지연 2,000ms 는 예측 기한(1.5초) 초과라 on/off 모두 판정을 못 낸다 → 설계 평가에서 제외

### 검증
- 행렬 12회(지연 50/500/2,000 × off/on × 정류장 100 공유/전부 다름, 여정 1,000·조회 200·창 120s): 오류 0. 결과 TSV 는 로컬 기록(포폴 문서에 표로 옮김)

### 검증 (2026-10-13 용량 경계, 지연 500ms·워커/몫 4/4·정류장 전부 다름·임박 20%·창 120초, 2회 반복)
| 여정 | 판단 경과 p95(임박) | 모름(첫 평가 전) | 외부 호출/s |
|---|---|---|---|
| 50 | 18.5 / 17.0초 | 0 / 0% | 7.2 / 6.6 |
| 100 | 38.8 / 38.7초 | 1.6 / 1.8% | 8.6 / 8.6 |
| 200 | 116 / 116초 | 13.4 / 14.7% | 8.6 / 8.6 |
| 300 | 128 / 126초 | 41.1 / 42.2% | 8.6 / 8.6 |
- 기준(임박 p95 ≤ 20초, 낡음 모름 0) 통과 = 50, 미달 = 100 → 경계 50~100. 계산 예측(8회/s ÷ 2회/명 × 가중 간격 ≈ 85명)과 일치. 100 부터 외부 호출이 8.6회/s 로 포화
- 낡음(300초)으로 생긴 모름은 300 에서도 0 — 미달 원인은 전부 "첫 평가 전"(적체로 첫 평가가 늦음)

### 미결
- 임박 여정 판단 경과가 전체와 거의 같다: (a) 픽스처 응답(실시간 60초·ML 300초)이 대부분을 위험으로 만들어 전원이 10초 간격일 수 있음, (b) 선점이 `ORDER BY next_evaluation_at` 뿐이라 포화 시 임박 여정도 같은 줄에서 기다림. 둘 중 무엇인지 미확인

### 확정 (2026-10-14 미확인 2건 정리)
- **임박/비임박 판단 경과가 같던 이유 = 픽스처가 전원을 위험으로 만듦.** 50건 실행 끝 시점: 임박 10건 전부 AT_RISK, 비임박 40건 전부 MISSED, 다음 계산 간격 p50 13초(10초 + 흩뜨리기) 양쪽 동일. 즉 용량 실험은 "전 여정이 10초마다 재계산되는 최악 조건". 예측을 이 조건으로 다시 하면 4명/s × 약 13초 ≈ 52건 → 50 통과·100 미달과 더 잘 맞는다. 임박 우선 선점 여부는 이 실험으로 판단 불가(미결 유지)
- **정류장 공유·50ms on p99 244ms 는 첫 실행의 튐.** 같은 조건 재실행: off p99 234ms / on 51ms(최대 159ms). 첫 실행 최대 1,522ms
- 하네스에 진단 출력 추가: 끝 시점 임박/비임박별 다음 계산 간격·상태 분포, p99 이상 응답의 10초 구간 분포

## 2026-10-14 감지 지연 측정 (JourneyDetectionLatencyIT, 이슈 #415)

### 확정
- 데이터 변경 시각(t0)을 우리가 정할 수 있게 가짜 공급자를 바꿔 감지 지연 = 첫 위험 판정 완료 − t0. 조각 a 다음 평가 대기 / b 줄+계산 / c 캐시로 한 번 더 놓침
- 서울 실측 지연(버스 73ms, ML 14ms), 여정 300: 간격 34초 → p95 30.9초, 간격 124초 → p95 114.5~115.9초. a 가 95% 이상, b 1~2초, c 0. 이론(p50≈T/2, p95≈0.95T)과 일치

### 함정
- 모든 여정을 한 순간에 바꾸면 픽스처 여정들의 평가 위상(같은 시각 시작·같은 간격)과 t0 위치가 결과를 정함(같은 부류가 워밍업 60초면 p95 87초, 240초면 38초) / 가드: 여정마다 바뀌는 시각을 창(180초) 안에 흩뜨림
- 가짜 모델 응답이 "지금부터 N초"라 평가마다 값이 바뀌어 간격 백오프(최대 180초)가 안 걸림 → 실제 최악은 측정보다 김

### 검증
- `JOURNEY_DETECTION_LATENCY=true JDL_JOURNEYS=300 JDL_WARMUP_SEC=240 JDL_OBSERVE_SEC=420 JDL_FLIP_WINDOW_SEC=180 JDL_RIDES=600,1080,2400 ./gradlew cleanTest test --tests '*JourneyDetectionLatencyIT'` → 바뀐 60/60 감지, 위험 알림 적재 60
- (main 반영) #416 이 스케줄러 생성자에 Clock 을 더해 `JourneyQueryLoadIT`·`JourneyDetectionLatencyIT` 생성 호출을 맞춤. 작은 규모 스모크(여정 20, 관찰 60초) 통과

## #415-3 PR-A2 지하철 변화 → 재평가 (2026-10-14, feat/reeval-subway-feed)

### 확정
- `InterestIndex`: `JourneySessionRepository.findInterestRows`(진행 중 NAVIGATION 여정의 남은 WAIT_BUS·WAIT_SUBWAY 구간, 남은 환승 최소 준비 시각·위험 여부) 를 20초마다 게으르게 재구성 → 키→여정, 키→구간 역 이름. 등급은 조회 때 시각으로 다시 계산(간격 정책과 같은 `<=` 경계)
- 키: 지하철 `(l.route_id, l.start_stop_id, fromWayCode(route, way_code))` — 평가기가 고르는 단위와 같음(Opus 확인: 라인=subwayId, 역=statnId 같은 ID 체계, 방향은 원천 updnLine 라벨 그대로 비교라 9호선·공항철도 반전도 일치). 버스 `(start_stop_id, o.route_id, o.boarding_seq)`
- `SubwayChangeFeed`(수집기 스냅숏 저장 직후): 지문 = (노선,역,방향)별 떠나지 않은 앞 두 열차의 (열차번호, 도착코드, 현재역). 남은 초는 제외(0=미산출 잡음, #155). 비교 → 지켜보는 키만 → **구간 역 이름 + 원천 역 이름 캐시 DEL** → 트리거 → 미룬 여정 있는 키는 기준선 유지(재전송)
- `InMemoryChangeDetector`: 첫 관측은 기준선만, 그 뒤엔 새로 나타난 키도 변화(사라졌던 역에 다음 열차) — 리더 메모리(Redis 기준선은 리더 둘일 때 깜빡여 기각)
- `RedisLeaderLease`: 획득·갱신 Lua 하나(오류 한 번에 리더 공백 방지), 전용 스레드 TTL/3 갱신, 로컬 마감 = 시도 시작 + TTL×2/3, **worker 프로필에서만 경쟁**(api 가 키 잡아 수집 멈추는 사고 방지), 꺼지면 늘 리더. 플래그 하나 `journey.navigation.reeval.leader-lease.enabled` 를 수집기·감지가 같이 따름
- 설정: `journey.navigation.reeval.subway-trigger=false`(enabled 와 둘 다 켜야), `interest-rebuild-seconds=20`

### 함정
- 시험 DB 는 정류장·노선 해석 표가 비어 `start_stop_id`·`route_id` 가 원천 칸(`source_*`)에만 남는다 → 관심 SQL IT 는 해석된 상태를 SQL 로 흉내냄. 운영에서 해석 실패한 구간은 평가기도 모름이라 지켜볼 키가 없는 게 맞음
- 역 이름이 원천(statnNm)과 구간(start_name)에서 다를 수 있음("서울" vs "서울역") → 둘 다 지움
- 수집 스레드에서 색인 재구성(DB 1회/20초)을 함 — 스케줄러 풀이 따로라 수용, 느려지면 별도 @Scheduled 로

### 좌표
- `application/journey/reeval/{InterestKey,InterestIndex,ChangeDetector,InMemoryChangeDetector,SubwayChangeFeed}.java`, `common/lock/{LeaderLease,RedisLeaderLease}.java`
- `RealtimeSubwayCollector.collect`(리더 확인·피드 호출), `SubwayStationArrivalCachePort.evict`

### 배포
- 마이그레이션 없음. 플래그 전부 off → 동작 변화 없음. 켜는 순서: `JOURNEY_REEVAL_ENABLED=true`(그림자 유지) + `JOURNEY_REEVAL_SUBWAY_TRIGGER=true` → `journey.reeval.events/compared{source=subway}`·`journey.reeval.shadow` 확인 → `JOURNEY_REEVAL_SHADOW=false`. worker 2대 전에 `JOURNEY_REEVAL_LEADER_LEASE=true`

### 검증
- 단위: `InMemoryChangeDetectorTest` 5, `SubwayChangeFeedTest` 12, `InterestIndexTest` 7, IT: `RedisLeaderLeaseIT` 5(st-redis), `JourneyInterestQueryIT` 4 — 전부 통과
- 변형 2건 검출: 캐시 삭제를 트리거 뒤로 → 순서 시험 실패 / 기준선 유지 무시 → 재전송 시험 2건 실패. 원복
- Opus 코드 리뷰 High 0, Medium 3(역 이름 불일치 삭제·다시 나타난 키·리더 플래그/프로필)·Low(Lua 단일화·지하철 route 칸·재생 IT 스텁) 반영
- 전체 `./gradlew cleanTest test --continue` → 3053 중 12 실패, 전부 **기존 무관**(같은 구성)

## #415-3 PR-B 버스 노선 감시자 (2026-10-14, feat/reeval-bus-route-watcher)

### 확정
- `BusRouteWatcher`(worker, 1초 tick, 리더만): `InterestIndex.busKeysByRoute`(순번 없는 키 제외 — 평가기도 안 물음)로 노선 묶음 → 노선 등급 = 구독 키 중 가장 급한 것 → 주기 긴급 10초(공급자 갱신 실측 하한)·주의 15초·여유 60초 → 급한 노선·구독 많은 노선 순, tick 당 10노선·5초 상한
- 조회 = `SearchTimeBusQueryPort.getArrInfoByRouteAll`(신규): 공유 차단기는 따르고 **검색 몫·검색 동시 슬롯은 안 씀**, 재시도 없이 1.5초. 처음엔 `BusApiPort`(재시도 3회·30초·실패를 빈 목록으로)를 썼다가 Opus 리뷰로 교체 — 공용 스케줄러 스레드를 노선당 최대 ~96초 붙잡고, 일시 장애를 "서울 노선 아님"으로 오판해 60분 감시가 꺼졌다
- 전용 일일 몫 `reeval-watcher-arrival`(`BusApiQuotaPort.tryAcquire`, fail-closed), 기본 0 → 한도 상향 전엔 한 번도 안 부름. BLOCKED/LIMITED → 이번 tick 중단 + `journey.reeval.bus.degraded=1`
- 연달아 3번 비거나 실패한 노선만 60분 쉼(경기·지방 노선은 서울 API 가 결과 없음) → `journey.reeval.bus.empty-routes`
- 지문 `BusMark`(첫 차량, 첫 차량 구간 순번, 상태 곧도착·출발대기·운행종료·운행중, 둘째 차량). 도착 예정 초 제외(실측: 정류장별 초 포함 지문은 중앙값 10초마다 바뀜) → 버스가 한 정류장 다가올 때만 이벤트. 노선별 감지기(다른 노선 키를 "사라짐"으로 보지 않게)
- 응답을 정류장·순번별 도착 캐시에 채움(그림자 모드 제외) — 키 체계는 평가기 읽기와 같음(Opus 확인: start_stop_id = 서울 stId, boarding_seq = getStaionByRoute.seq = route-all staOrd, 수집기 primeRealtimeCache 와 같은 방식)

### 함정
- 🔴 한도 규칙: 감시자 몫 + 수집기 몫 + 검색 몫 ≤ 공급자 키 일일 한도. 몫은 따로 세도 공급자 키와 code 7 차단기는 공유 → 넘기면 수집·검색까지 자정까지 정지. yaml·클래스 주석에 명시
- 노선당 캐시 SET ~100개(정류장 수). 목표 부하면 초당 수천 SET — 파이프라이닝은 측정 뒤(수집기와 같은 숙제)

### 배포
- 마이그레이션 없음. 플래그 off + 몫 0 → 동작 변화 없음. 켜기: 공급자 한도 상향 → `JOURNEY_REEVAL_BUS_WATCHER=true` + `JOURNEY_REEVAL_BUS_WATCHER_DAILY_LIMIT=<한도 규칙 안>` (enabled·그림자 단계는 A2 와 같음)

### 검증
- `BusRouteWatcherTest` 14(이동 시 트리거·초만 바뀜 무이벤트·주기·여유 60초·긴급 우선·몫 소진 degraded·차단 중단·3연속 빈 노선만 쉼·오류 1회는 안 쉼·캐시 채움·그림자 무쓰기·재전송·리더 교체 재기준·꺼짐/비리더), `InterestIndexTest`(+노선 묶음·순번 없는 키 제외), `SearchTimeBusAdapterTest`(+차단 시 무호출·검색 몫 안 씀·기한 안 종료) 통과
- 변형: 지문에서 구간 순번 제거 → 이동 트리거·재전송 시험 실패. 원복
- Opus 코드 리뷰 High 0(키 체계 일치 확인), Medium 4(오류/빈 응답 구분·스레드 점유·공유 차단기 한도 규칙·순번 없는 키) 반영
- 전체 `./gradlew cleanTest test --continue` → 3070 중 12 실패, 전부 **기존 무관**

## #415-3 PR-C 감지 지연 측정 — 폴링 vs 이벤트 (2026-10-14, test/reeval-detection-latency)

### 확정
- 하네스 `JourneyDetectionLatencyIT` 에 이벤트 모드(`JDL_EVENT=true`): 여정마다 데이터가 바뀌는 순간(흩뜨린 t0)에 `ReevaluationTrigger` 호출 = 감시자가 변화를 **처음 본** 순간(SLO 출발점). 관측 지연(버스 중앙값 8~10초)은 포함 안 됨
- `JDL_EVENT_FRESH`(기본 true): 트리거 직전에 그 정류장·노선의 도착·위치 캐시를 비움 = 운영 감시자 순서(PR-A2 역 캐시 DEL, PR-B 받은 값으로 캐시 덮기). false = "새 데이터 없이 깨우기" 대조군
- 조건(#409 와 같음): 여정 300, 바뀌는 여정 60(5개 중 1), 타는 시간 600/1080/2400초, 워밍업 240초, 변화 창 180초, 관찰 420초, 버스 73ms·ML 14ms(운영 7일 평균), 풀 4·provider permits 4, 로컬

### 측정 (로컬, 위 조건)
| 조건 | 전체 p50/p95 | 600초 p50/p95 | 1080초 p50/p95 | 2400초 p50/p95 | 첫 평가 놓침 |
|---|---|---|---|---|---|
| 폴링만 | 31.7 / 123.7 | 17.0 / 35.3 | 70.1 / 124.9 | 50.6 / 123.7 | 0 |
| 이벤트, 캐시 안 비움(대조군) | 2.5 / 139.7 | 15.7 / 54.1 | 1.9 / 140.9 | 1.8 / 29.0 | 15 |

### 함정
- 🔴 **새 데이터 없이 깨우면 p95 가 오히려 나빠진다**: 깨어난 평가가 낡은 캐시(버스 도착·위치 15초)를 읽고 "변화 없음" → 무변화 백오프로 간격이 늘어 진짜 감지가 최대 140초 늦어짐(600초 부류 9건·1080초 6건). 다음 평가 대기(a)는 0 에 가까워졌지만 "c. 한 번 더 놓침" p95 가 48~139초로 튐. → 트리거 전에 캐시를 비우거나 새 값으로 덮는 순서(PR-A2·B 에 넣은 것)가 계약임을 수치로 확인
| 이벤트, 트리거 전 캐시 비움 | 2.4 / 138.3 | 13.9 / 50.2 | 1.2 / 142.0 | 1.9 / 26.6 | 14 |
- 🔴 캐시를 비워도 그대로 → 원인은 버스 캐시가 아니라 **하네스가 모델 출력만 바꾸고 입력(위치)은 그대로 둔 것**: ML 예측 캐시(30초)는 입력 특징 해시로 묶이고 시간 특징은 분 단위라, 같은 1분 안에 깨운 평가는 바뀌기 전 예측을 받았다. 실제 모델은 입력의 함수라 운영에선 버스가 움직여 입력이 바뀐다 → 하네스가 바뀌는 순간부터 그 노선 위치(구간 진행 거리)를 바꾸게 고침. 위 세 줄은 이 수정 전 값(폴링도 같은 가짜 입력)이라 비교 근거로 쓰지 않는다 — 수정 후 폴링·이벤트 둘 다 다시 잼

### 측정 (입력 수정 후, 같은 조건 — 비교 근거는 이 표)
| 조건 | 전체 p50/p95 | 600초 p50/p95 | 1080초 p50/p95 | 2400초 p50/p95 | 첫 평가 놓침 | 외부 호출 버스/ML |
|---|---|---|---|---|---|---|
| 폴링만 | 31.4 / 113.5 | 20.2 / 36.1 | 72.7 / 112.5 | 47.0 / 126.1 | 0 | 6048 / 3116 |
| 이벤트(캐시 먼저 비움) | **1.1 / 22.2** | 1.1 / 22.2 | 0.9 / 8.0 | 1.1 / 21.3 | 0 | 6080 / 3105 |
- 감지 지연 p95 113.5 → 22.2초(약 1/5), p50 31.4 → 1.1초. 다음 평가 대기(a) p50 19~66초 → 0초. 공급자 호출 수 그대로(같은 비용, 감시자 호출은 하네스 밖)
- SLO(서버 구간, 처음 본 시각부터): 이 조건의 등급은 주의(타는 600초 → 바뀔 때 남은 3~6분)·여유(1080·2400초) → 주의 30초·여유 2분 충족. 긴급(5분 이내) 부류는 이 조건에 없음
- 남은 꼬리: 600초 부류 b(줄+계산) p95 22초 — 바뀌는 여정이 몰릴 때 줄 서기. 2400초 a p95 15초 — 직전 평가 직후 이벤트라 여유 최소 간격(30초)에 막힌 것(설계대로 상한)
| 이벤트, 캐시 안 비움(대조군) | 1.6 / 59.2 | 3.5 / 43.7 | 0.9 / 147.1 | 1.5 / 44.4 | 7 | 6041 / 3115 |
- 대조군: 깨우기만 하고 캐시를 안 비우면 p95 59.2초(2.7배), 첫 평가 놓침 7건·최악 148초 — 낡은 위치 캐시(15초)로 계산해 "그대로" → 무변화 백오프. **"새 데이터 확보 → 트리거" 순서(PR-A2 역 캐시 DEL, PR-B 캐시 덮기)가 효과의 절반 이상**

### 검증
- `JOURNEY_DETECTION_LATENCY=true JDL_EVENT=<false|true> JDL_EVENT_FRESH=<true|false> JDL_JOURNEYS=300 JDL_WARMUP_SEC=240 JDL_OBSERVE_SEC=420 JDL_FLIP_WINDOW_SEC=180 JDL_RIDES=600,1080,2400 ./gradlew cleanTest test --tests '*JourneyDetectionLatencyIT'` (st-pg·st-redis·env) 각 1회, 위 표. 바뀐 여정 60/60 감지, 위험 알림 적재 60

## #415-4·5·6 부하 사다리·병목 지도·완료 보충 (2026-10-14, feat/evaluator-refill-on-completion)

### 확정
- 부하 사다리 도구 `load/ladder/`(README 참고): 가짜 공급자(실제 서울 버스 응답 템플릿, 운영 평균 지연 로그정규) + `LadderSeedIT`(여정 N 심기/지우기) + JWT 서명 + k6(riders: 여정당 VU 10초 조회·100초 뒤 전이 1회 / reads: 주변 정류장 RPS) + 앱 Prometheus 두 시점 차분 요약(워밍업 180초 제외)
- 앱 한 JVM(dev,worker), relay 끔(FCM 없어 가드가 부팅 막음 — ⑤ 알림 발송 지연은 운영 지표로), 지하철·링 끔, 만료 끔
- 사다리에선 가짜 데이터가 안 바뀌어 이벤트가 없다 → 이벤트 on/off 비교는 PR-C(#423) 몫, 사다리는 규모별 포화 단계만 본다
- 🔴 **2,000건에서 먼저 깨진 단계 = 평가기 선점 박자**: 처리 초당 8건(필요 약 66/s), 예정→시작 p50·p95 > 180초. 워커 4·평가 1건 p50 80ms 라 워커는 초당 ~50건 가능, 실행기 큐 0 → #410 빈자리 선점이 tick(1초)마다 워커×2=8건까지만 잡아 **상한이 워커가 아니라 tick 박자**. 나머지는 여유(선점 쿼리 p95 41ms, 커넥션 대기 p95 4.8ms, 여정 조회 앱 p95 48ms, 평가 1건 p95 239ms)
- 적용(6번) = **완료 보충**: 평가가 끝나 빈자리가 워커 수 이상이면 tick 을 기다리지 않고 바로 선점(묶어서, 동시 선점은 AtomicBoolean 으로 하나만). 상한이 워커 수 ÷ 평가 시간으로 돌아감. `journey.evaluation.refill{trigger=tick|completion}`

### 함정
- 사다리가 심은 여정을 안 지우면 같은 st-pg 를 쓰는 `JourneyDueEvaluatorIT` 선점 시험 6건이 남의 여정을 잡아 실패 → run_ladder 끝에 지우기 추가
- 완료 보충이 생기자 "항상 4건 돌려주는" 스텁 시험이 끝없이 돌았다(만기 일이 계속 있으면 계속 처리 — 의도). 스텁을 두 번째부터 빈 목록으로
- 요약 파서가 라벨 값 안의 `{journeyId}` 를 라벨 끝으로 읽어 조회 지표가 n/a → 따옴표 안 중괄호 허용 정규식
- 가짜 도착 응답이 매 호출 무작위 차량이라 판정이 거의 매번 "바뀜"(3405/3406) — 사다리의 판정 바뀜 비율은 의미 없음(감지 지연 하네스 몫)
- 🔴 **완료 보충 첫 측정(2,000건)은 무효**: 평가 7,109건 중 6,956건이 `provider_blocked` — 버스 검색 몫(하루 5,000, Redis 일 카운터)을 앞 회차가 다 써 LIMITED → 평가가 공급자를 못 부르고 바로 끝나 처리량이 거짓으로 빨랐다(예정→시작 p95 0.95초). 동시에 가짜 ML 이 JDK HttpClient 의 chunked 본문(h2c 업그레이드 시도)을 못 읽어 결과 0건 → 모델 응답 전부 실패
  - 이 자체가 병목 지도 한 칸: **운영 설정 그대로면 2,000건에서 가장 먼저 막히는 건 서버가 아니라 공급자 호출 몫**(COST-MODEL 결론과 같음)
  - 가드: run_ladder 가 시작 전 `bus:quota:*` 카운터를 지우고 몫을 풀어 둠(서버 단계 포화 순서용), 가짜 ML chunked 본문 읽기
- 되돌리는 스위치 `journey.navigation.evaluator.refill-on-completion`(기본 true) — 사다리에서 같은 jar 로 끔/켬 비교
- 사다리 결과(가짜 도착이 매 호출 무작위인 상태 — 판정이 늘 "바뀜"이라 평가·조회 부하가 부풀려진 조건):
  - 2,000·보충 끔: 평가 3,405(8/s), 예정→시작 p95 >180s / 2,000·보충 켬: 43,060(~102/s, 12.6배), p95 29.1s, 선점 쿼리 p95 44→9.6ms, 커넥션 대기 p95 8.1→0.96ms, 조회 p95 48ms 그대로
  - 6,000·보충 켬: **DB 커넥션 대기 p95 453ms**, 조회 앱 p95 799ms(k6 7.6초), 선점 쿼리 p95 201ms, 평가 1건 p95 885ms, 처리 7,889로 오히려 감소 → 조회 초당 ~600 이 풀(10)을 차지해 평가기 선점·저장까지 줄 섬
  - 판정 늘 "바뀜" → 평가 번호가 계속 올라 조회 대부분이 200(전체 조립 + ETA) — 운영과 다른 부하. 가짜가 정류장마다 같은 응답을 주게 고치고 6,000 재측정(조회 경로를 고치기 전에 측정부터 바로잡음)
- 6,000·보충 켬·**고정 응답 가짜**(정류장마다 같은 차량): 조회 204 323,676 / 200 14,725(94% 가 "바뀐 것 없음")인데도 **커넥션 대기 p95 363ms, 조회 앱 p95 435ms(k6 3.0초)**, 선점 쿼리 p95 98ms, 예정→시작 >180s → 6,000 의 첫 위반 = **⑥ 조회 경로 DB**: 204 하나에도 여정·단계·후보 3쿼리 × 초당 ~580 이 풀 10 을 차지
- 판정은 고정 응답에서도 늘 "바뀜" — 실시간 도착 초가 공급자 생성 시각 기준이라 절대 예정 시각이 매번 조금씩 움직이고 `hasChanged` 가 그 값을 그대로 비교. 운영에서도 버스 여정 평가 번호가 자주 오를 수 있다(별건 관찰: 앱 204 비율을 낮춤)
- 적용(6번 둘째) = **버전 사전 확인**: 조건부 조회면 `JourneySessionRepository.findVersions`(여정 행 + 지금 단계 종류, 소유자 조건 포함) 한 번으로 가르고 같으면 204. 지하철 단계에서 링 번호를 물으면 두 번호로 못 가르니 전체 경로(링까지 읽음). 사전 확인이 비면 전체 경로가 판단(없는 여정 404 도 거기서). 스위치 `journey.query.version-precheck`(기본 true)
- 시험: `JourneyControllerTest` +3(같으면 전체 조립 안 함·바뀌면 200·지하철+링 번호면 전체 경로), `JourneyInterestQueryIT` +1(버전 쿼리, 남의 여정 비어 있음)
- 6,000 같은 jar 사전 확인 끔/켬(조건 B): 커넥션 대기 p50 47→0.9ms·p95 463→331ms, 조회 앱 p50 153→41ms·p95 804→435ms, 처리 평가 6,501→11,539, 선점 쿼리 p95 227→82ms. **꼬리와 평가기 포화는 남음**. 앞서 따로 잰 같은 조건(사전 확인 코드 없음)이 363ms·11,490 으로 "켬"에 가까워 로컬 실행 간 편차가 큼 → 효과는 중앙값 개선까지만 주장
- 남은 요청당 DB = 인증 토큰 세대 조회(`UserTokenGenerationAdapter`, 요청마다) + 버전 조회. open-in-view 는 이미 false. 로컬 Docker Postgres 한계와 겹쳐 더 못 가름 → 운영 동일 사양 서버 몫. 다음 후보 토큰 세대 캐시는 탈퇴·로그아웃 반영 지연이라는 대가가 있어 **결정 필요**(구현 안 함)
- 병목 지도 = `load/ladder/BOTTLENECK-MAP.md`

### 배포
- 마이그레이션 없음. 새 기본값: `journey.navigation.evaluator.refill-on-completion=true`(평가기 동작 변화 — 끝날 때 바로 선점, 되돌리기 = false), `journey.query.version-precheck=true`(조회 경로 변화, 되돌리기 = false). api(사전 확인)+worker(완료 보충)
- 🔴 사다리 지우기가 조용히 건너뛰어졌다: `run_ladder.sh` 의 지우기는 `./gradlew test --tests '*LadderSeedIT'` 였는데 Gradle 은 환경 변수를 입력으로 안 봐 test 태스크를 up-to-date 로 건너뜀 → 여정 12,000 건이 st-pg 에 남아 전체 테스트가 23분·실패 62건(선점·평가 IT 가 남의 여정을 잡음). 가드: 지우기도 `cleanTest` 붙임, DB 정리 후 재실행
- ~~위 사다리 수치(2,000 보충 끔/켬, 6,000 사전 확인 끔/켬)~~ **무효** — 지우기가 건너뛰어져 회차마다 앞 회차 여정이 쌓인 채 측정됨(측정 끝에 st-pg 여정 12,000). 평가기가 칸 이름보다 많은 여정을 처리했다. 깨끗한 DB 에서 네 칸 재측정(아래)
- 깨끗한 DB 전체 `./gradlew cleanTest test --continue` → 3077 중 12 실패, 전부 **기존 무관**
- **재측정(깨끗한 DB, 칸마다 남은 여정 0 확인)** — 병목 지도 표의 근거:
  - 2,000 보충 끔→켬: 처리 평가 3,400→36,666(10.8배), 예정→시작 p50/p95 >180s→11.2s/28.1s, 선점 쿼리 p95 47.5→9.8ms
  - 6,000 사전 확인 끔→켬: 커넥션 대기 p95 391→195ms(p50 4.5→0.7), 조회 앱 p50 59→35ms·p95 460→353ms, 처리 평가 10,412→14,745(+42%), 선점 쿼리 p95 101→45ms. 평가기 포화는 남음(예정→시작 p95 177s). k6 쪽 p95 는 3.07→3.84초로 늘어 클라이언트 꼬리는 잡음 큼 → 서버 지표로 판단

## #415 후속 — 노선 단위 조회의 데이터량 제약 (2026-10-15)

### 함정
- 🔴 **비용 모델(COST-MODEL.md)이 호출 수만 셌다.** 실측(143번, 정류장 113곳): 노선 단위 `getArrInfoByRouteAll` **259KB** vs 정류장 단위 `getArrInfoByRoute` **2.4KB**(약 108배), 둘 다 gzip 미지원. 노선 감시 상한(하루 약 520만 회)을 바이트로 바꾸면 하루 약 1TB → VPS 수신 상한 월 2TB 를 크게 넘는다. 노선 단위는 "호출(한도)을 바이트로 바꾸는 거래"다
- 판단 규칙: 노선에서 지켜보는 정류장 수가 적으면 정류장 단위가 바이트에서 유리, 많을 때만 노선 단위가 호출에서 이득. PR-B(#422) 감시자는 잠든 채라 운영 영향 없음 — **켜기 전에 일일 바이트 예산 + 노선별로 정류장 단위/노선 단위 선택**을 넣어야 함

## #415 후속 — 판정 변화 허용 폭 (2026-10-15, fix/journey-judgment-change-threshold)

### 확정
- 문제: 실시간 도착 초가 공급자 생성 시각 기준이라 버스가 그대로여도 절대 예정 시각이 매번 몇 초씩 움직임 → `TransferRiskAssessment.sameAs` 가 그대로 비교해 거의 모든 평가가 "바뀜"(사다리 43,044/43,060) → 무변화 백오프 안 걸림·평가 번호 계속 올라 앱이 늘 200·공급자 호출 증가
- `AssessmentChangeRule`: 시각·여유는 허용 폭(기본 30초) 미만이면 같음, 상태·출처·값 유무 변화는 즉시 바뀜. 설정 `journey.navigation.evaluator.change-tolerance-seconds`(0 = 정확히 같을 때만, 되돌리는 스위치)
- 🔴 폭 안이면 **저장값은 직전 시각 그대로, 계산 시각만 갱신**(`stabilize`). 기준을 매번 옮기면 5초씩 밀리는 값이 영영 "바뀜"이 안 되고 앱 값과 몇 분씩 벌어짐 → 기준을 "마지막으로 번호를 올린 값"에 고정. 계산 시각은 낡음 판정(stale-after)용이라 계속 새로
- 알림·간격 정책은 이번 계산값(batch), 저장·버전은 안정화 값(toStore). 상태가 같을 때만 안정화되므로 위험 알림 판단은 영향 없음

### 검증
- `AssessmentChangeRuleTest` 6(29/30초 경계·상태/출처 즉시·null 변화·5초씩 밀림이 6번째에 한 번 잡힘·저장값 유지+계산 시각 갱신·폭 0 정확 비교) 통과. `JourneyRefreshWithoutQueryIT`·`JourneyLateResultIT` 통과
- 전체 `cleanTest test`: 3,083 중 실패 12 = 기존 무관 목록 그대로(여정 평가 7·환승 판정 저장 1·조회 경로 2·OTP 계약 1·JourneyNotificationSchemaIT 1)
- 사다리 2,000(보충·사전 확인 켬, 7분, 칸마다 남은 여정 0 확인) 허용 폭 0 → 30초:
  - 판정 그대로 **22 → 14,942건**(평가의 0.07% → 45%), 실패 18 → 9
  - DB 커넥션 사용 횟수 548,145 → 494,874(-10%) — 그대로면 판정 행을 다시 안 씀
  - 처리 평가 수는 33,016 → 33,538 로 그대로. 이 칸은 평가기가 포화(예정→시작 p50 약 18초)라 간격이 늘어난 여정이 비운 자리를 밀린 여정이 바로 채움 → **줄어든 수요는 처리량이 아니라 대기열 길이로 나타남**. 포화가 아닌 부하에서 평가 횟수 감소로 보일 것
  - 앱 조회 p95 98 → 150ms(k6 p95 353 → 150ms, 서로 반대 방향) — 한 노트북 잡음 범위, 판단 근거로 안 씀

## #428 PR-1a — 악화 알림 피로 정책 전송 계층 (2026-10-15, feat/alert-fatigue-transport)

### 확정
- 토큰 능력은 플랜의 `text[]` 대신 불리언 `user_push_token.quiet_update_supported`(V68, 기본 false) 하나. API 는 `capabilities:["quietChannel"]` 목록으로 받아 계약은 확장 가능하게 두고 저장은 단순하게. 목록 생략(null) = 기존 값 유지, 빈 목록 = false
- 정책 대상 = 위험(AT_RISK·MISSED)·재탐색(REROUTE_SUGGESTED). 접근 알림은 켜도 메시지 그대로
- 갱신 열쇠(정책 on) = `j{journeyId}r{revision}A`, Android `tag` 도 같은 값(collapse key 는 미전달분만 합치고, 화면의 알림은 tag 가 덮음)
- QUIET: iOS `aps.interruption-level=passive`(Aps.putCustomData), Android `channel_id=journey_quiet`. ALERTING: tag 만
- payload 에 `delivery` 표시가 없거나 null payload → ALERTING(울리는 쪽으로 실패)
- 채널 능력 없는 Android + QUIET → `NotificationSkippedException` → relay `markSkipped` → `CANCELED quiet-skipped-android`(실패 아님, 재시도 없음)
- 플래그 `journey.notification.fatigue.enabled` 기본 false. 끄면 PushMessage 새 필드 전부 null·열쇠 그대로 → SDK Message 에 tag·채널·interruption-level 없음(테스트로 고정)
- 플랜과 다름: payload null 지표(`delivery_unknown`)는 넣지 않음 — PR-1b 에서 판정이 항상 표시를 쓰므로 null 은 직렬화 실패뿐, 기존 로그로 충분

### 함정
- 푸시 토큰 IT 들은 Flyway 를 끄고 `@Sql` 로 **실제 마이그레이션 파일**을 실행한다 → 새 마이그레이션은 `V39` 를 쓰는 모든 IT 의 `@Sql` 목록에 추가해야 함(11곳). 안 하면 "column quiet_update_supported does not exist"
- `@Sql(scripts = "a", "b")` 는 문법 오류 — 배열 `{...}` 필요

### 좌표
- `infrastructure/adapter/out/notification/FcmMessageFactory.java` `underFatiguePolicy`·`delivery`·`routeAlertCollapseKey`
- `FirebaseAdminMessagingClient.SdkDispatcher.toMessage`(package-private, 테스트가 Gson 으로 JSON 비교)·`androidNotification`·`aps`
- `FcmNotificationSender.send` 조용한 갱신 건너뛰기, `JourneyNotificationOutboxStateService.markSkipped`

### 배포
- V68 tracked·Flyway 자동. 플래그 꺼진 채 배포 → 동작 변화 없음
- 🔴 `WithdrawalDeletionBoundaryIT` 는 스키마를 ddl-auto(create-drop)로 만든다 → 원시타입 칸은 기본값 없는 not null 로 생겨, 새 칸을 모르는 원시 INSERT 가 깨짐(7건) → 엔티티에 `@ColumnDefault("false")` 로 V68 기본값을 맞춤

### 검증
- 관련: `AlertFatigueTransportTest`(10)·`FcmMessageFactoryTest`·`FcmNotificationSenderTest`·`FirebaseAdminMessagingClient*`·`JourneyNotificationRelayIT`(+건너뛰기 1)·`JourneyNotificationFcmRelayIT`·`UserPushTokenSchemaIT`(+능력 1)·`PushTokenServiceTest`·`PushTokenControllerTest`(+능력 1) = 93 통과, `WithdrawalDeletionBoundaryIT` 통과
- 전체 `cleanTest test`: 3,096 중 실패 19 → `@ColumnDefault` 수정으로 Withdrawal 7 해소, 남은 12 = 기존 무관(여정 평가 7·환승 판정 저장 1·조회 경로 2·OTP 계약 1·JourneyNotificationSchemaIT 1)
## #428 PR-1b — 울릴 권리 판정·합치기 창 (날짜 2026-10-15)

### 확정
- 울릴 권리 = `journey_session.alert_claim_revision/alert_claim_key`(V69, 엔티티 미매핑). 따기 `tryClaimAlert`(`IS DISTINCT FROM :rev`) / 물려받기 `inheritAlertClaim`(이번 트랜잭션이 취소한 키 → 새 키) / 돌려받기 `releaseAlertClaim`. 판정은 `RouteAlertBudget.decide` 한 곳, 채널 루프 밖에서 한 번(키 = 채널 뺀 논리 키)
- 순서는 세 경로 모두 **대체(취소) → 판정 → 삽입**. 취소는 `UPDATE … RETURNING logical_checkpoint_key` 로 "이 문장이 실제로 PENDING→CANCELED 로 옮긴 행"만 물려받기 후보로 씀(relay 가 같은 순간 PROCESSING 으로 집어 간 행은 빠짐)
- 잠금 순서 journey_session → reroute_proposal → journey_notification: 평가기는 `finishEvaluation` 이 이미 잠금, 보드·재탐색은 `lockForAlert`(FOR UPDATE)를 맨 앞에. relay 돌려받기는 **알림 행 상태를 바꾸기 전에** 여정 UPDATE 를 먼저 부름(반대 순서 방지), 이 행 자신은 `exceptNotificationId` 로 뺌
- 물려받기·돌려받기에 계획보다 한 겹 더: 같은 논리 키의 **다른 채널 행**이 PROCESSING/SENT 면 물려받지 않고, PENDING/PROCESSING/SENT 가 남아 있으면 돌려받지 않음(한 채널만 실패해도 사용자는 울림을 받음)
- 평가 한 번에 여러 환승 악화 → 회복 먼저 처리(권리 반납이 같은 평가의 악화에 쓰이게) → 악화는 심한 순·같으면 앞 환승 순으로 처리해 가장 심한 하나가 권리를 땀
- QUIET 위험 알림: 보류 없음, 접근 알림 취소 안 함. 권리 키가 `REROUTE_SUGGESTED`(키에서 `JourneyNotificationKeys.checkpointOf` 로 읽음)면 행을 안 만들고 마커만 씀(`quiet-dominated`)
- 합치기 창(울림 위험만): 보류 = 15×N + 2초(N=2 는 보드 모드의 놓침만). **상한(다음 차 − 지금 − 30초)은 빠듯에만** — 놓침의 `nextBusArrivalAt` 은 이미 놓친 차(대개 과거)라 걸면 놓침은 늘 즉시가 됨. 켜져 있으면 보드 `risk-merge-delay-seconds` 는 안 씀
- 보드 push(켜짐)는 위험 알림 취소를 삽입 **앞**으로 옮김(정책 이전은 삽입 뒤·생성됐을 때만). 삽입 0행은 여정 종료·경로 변경뿐이라 그때 취소된 위험 알림도 relay 가 버릴 행
- 끔(`fatigue.enabled=false`) = 옛 메서드 그대로 호출, 권리 칸·payload `delivery`·보류 모두 없음(IT `disabledLeavesNoTrace`)
- 지표: `journey.notification.enqueued.delivery{checkpoint,delivery}`(기존 `enqueued` 에 tag 추가 대신 이름 분리 — tag 집합 다른 같은 이름은 Prometheus 등록이 깨짐), `journey.notification.alert.claim{outcome=won|inherited|quiet|quiet-dominated|released}`
- `Fatigue` 설정 클래스는 PR-1a(#430)와 같은 모양으로 넣고 보류 3칸을 더함 → 머지 때 사소한 충돌 예상. 발송 종류는 이 브랜치에 `AlertDelivery` enum(1a 의 `PushMessage.Delivery` 와 값 이름 같음)

### 함정
- 같은 DB 를 쓰는 형제 브랜치(1a)가 V68 을 적용해 둔 상태라 이 브랜치의 Flyway 부팅 테스트가 `Detected applied migration not resolved locally: 68` 로 전부 죽음 ← V68 파일 없음 / 가드: 검증 때 `SPRING_FLYWAY_IGNORE_MIGRATION_PATTERNS='*:missing'` 로 돌림(코드 문제 아님, 1a 머지 뒤엔 사라짐)
- `insert journey_notification` 를 손으로 넣을 때 `command_version >= 1` CHECK 에 걸림 ← V40 제약 / 가드: 시험 seed 는 1
- 기존 함정 고정: 회복 뒤 같은 상태로 재악화하면 같은 발송 키라 ON CONFLICT 로 행이 안 생김 → 권리를 땄다면 반납(`recoveryReleasesClaimAndDuplicateReleasesAgain`)
- payload 직렬화 실패(null)면 `delivery` 가 빠져 1a 는 ALERTING 으로 봄 — QUIET 였어도 울릴 수 있음(드묾, 수용)

### 좌표
- `src/main/resources/db/migration/V69__journey_session_alert_claim.sql`
- `application/journey/service/RouteAlertBudget.java` — decide/claimHeldByReroute/release/holdFor
- `application/journey/service/TransferRiskNotifier.java` — `notifyWorsenedWithBudget`/`handleWithBudget`/`recoverWithBudget`
- `application/journey/service/RerouteBoardPushTxService.java#publishWithBudget`, `RerouteAlertTxService.java#alertWithBudget`
- `application/journey/service/JourneyNotificationOutboxStateService.java#releaseAlertClaim`(cancel·markDead·expired-before-retry·markFailed 앞)
- `domain/journey/repository/JourneySessionRepository.java` 끝(권리 SQL 5개), `JourneyNotificationRepository.java` 끝(취소 RETURNING 2개)
- `application/journey/service/JourneyNotificationEnqueuer.java` — `delivery` 받는 오버로드 3개, `EnqueueResult`
- 시험: `src/test/.../notification/JourneyAlertBudgetIT.java`

### 미결
- "대안 계산이 끝났는데 후보 없음 → 놓침 보류를 수집 1번 지점으로 당김"은 넣지 않음(보드 갱신 결과를 위험 행에 되먹이는 배선 필요). 지금은 보드 모드 놓침이 항상 32초
- 보류 중 대체(빠듯→놓침)되면 새 행 보류가 처음부터 다시 잼(누적 최대 17+32초). 첫 울림 시각 상한을 둘지 결정 필요
- 지표 `journey.notification.hold{outcome=merged|released|canceled}`(PLAN)·감사 쿼리(경로 버전당 SENT ALERTING ≥ 2)는 안 넣음
- 1a 머지 시 `JourneyNotificationOutboxStateService`·`JourneyNotificationProperties`·`application.yaml`·`AbstractJourneyNotificationIT` 충돌 정리, 1a 의 `quiet-skipped-android` 취소도 `cancel()` 을 지나면 권리 반납 대상(QUIET 행이라 실제로는 no-op)

### 배포
- V69 tracked·Flyway 자동(수동 배치 불필요). 플래그 기본 꺼짐이라 배포만으로 동작 변화 없음

### 검증
- `./gradlew compileJava compileTestJava` 통과
- `runsome.sh --tests '*JourneyAlertBudgetIT'` → 25/25 통과(@RepeatedTest(5) 동시 실행 포함)
- 관련 묶음 `SPRING_FLYWAY_IGNORE_MIGRATION_PATTERNS='*:missing' runsome.sh --tests '*NextrouteApplicationTests' --tests 'watoo.grd.nextroute.application.journey.notification.*' --tests '*TransferRiskNotifierTest' --tests '*RerouteAlertPublisherTest' --tests '*RerouteAcceptIT' --tests '*JourneyNotificationSchemaIT' --tests '*RerouteBoard*'` → 218 중 실패 0
- 전체 `SPRING_FLYWAY_IGNORE_MIGRATION_PATTERNS='*:missing' runfull.sh`(cleanTest test --continue) → 3,108 중 실패 12, 건너뜀 5 = 기존 무관 목록 그대로(여정 평가 7·환승 판정 저장 1·조회 경로 2·OTP 계약 1·JourneyNotificationSchemaIT 1)

## #428 PR-1b 후속 — 1a 머지 반영·보류 상한 (2026-10-15)
### 확정
- PR-1a(#430) 머지 뒤 충돌 정리: 1b 의 `AlertDelivery` 를 1a 의 `PushMessage.Delivery` 로 합침(값 이름 같음)
- 보류 상한(사용자 결정 2026-10-15): 보류 중 울림이 더 나쁜 알림으로 대체되면 새 보류는 **첫 판정의 발송 예정 시각**을 넘지 않는다(`findEarliestPendingScheduledEpoch` 를 대체 전에 조회 → `RouteAlertBudget.holdFor(…, heldUntilEpoch)`). 안 하면 빠듯 17초 → 보드 놓침 32초로 첫 울림이 최대 약 49초
### 검증
- `JourneyAlertBudgetIT`(+`replacementKeepsFirstHoldDeadline`)·`AlertFatigueTransportTest`·`TransferRiskNotifierTest`·notification 패키지·`RerouteBoard*`·`NextrouteApplicationTests` 통과
- 전체 `cleanTest test`(1a 머지 뒤, 플래그 우회 없이): 3,122 중 실패 12 = 기존 무관 목록 그대로

## #428 PR-2 — 할 일 문구 (2026-10-15)

### 확정
- 노선 이름 출처 = 판정의 `toLegIndex` 단계(대기 단계)의 **고른 후보**(`journey_leg.selected_route_option_id` → `journey_leg_route_option.route_name`). 도착 예측기(`Bus/SubwayTransferTargetArrivalPredictor`)도 같은 후보로 도착 시각을 재므로 "노선"과 "N분"이 같은 차를 가리킨다. 고른 후보가 없으면 **후보가 하나일 때만** 그 이름, 여럿이면 생략(아무거나 고르면 다른 차의 시각이 됨). 읽기는 `TransferTargetRouteNames`, 정책 켜짐 경로(`handleWithBudget`)에서 채널 루프 밖 1회
- 위험 payload 에 `routeName`(있을 때만) 추가 — 정책 켜짐에서만. 끄면 payload 바이트 그대로(IT `disabledOmitsRouteName`)
- 보드 push(켜짐) payload 에 `replacedRisk`=`AT_RISK`|`MISSED` — 이번 push 가 취소한 위험 키 중 가장 심한 것(`JourneyNotificationKeys.checkpointOf`). 값은 체크포인트가 아니라 상태 이름(위험 payload `status` 와 같은 말). 취소 없으면 원본 맵 그대로. 재탐색 알림(`RerouteAlertTxService.alertWithBudget`)은 위험 행을 취소하지 않아 해당 없음
- 문구는 **발송 시점**(`FcmMessageFactory.from` 의 `now`)에 계산. 정책 켜짐 + 접근 알림 아님일 때만 `fatigueTitle`/`fatigueBody`, 끄면 옛 `title`/`body` 그대로
  - 빠듯: 제목 그대로 "환승 시간이 빠듯해요", 본문 "{노선}{이/가} N분 뒤 와요 — 서두르면 탈 수 있어요"(≤30초·지남 → "곧 와요", 그 위 `max(1, round(sec/60))`). 노선·도착 시각(파싱 실패 포함) 없으면 기존 본문
  - 놓침: 본문 "{노선}{을/를} 놓쳤어요 — 눌러서 다음 차와 다른 길을 확인하세요". 시각은 안 씀(`nextBusArrivalAt` = 놓친 차). 노선 없으면 기존 본문
  - 보드 push: `replacedRisk` 있으면 제목 "환승을 놓쳤어요"/"환승 시간이 빠듯해요", 본문은 기존 `rerouteAction`. 없으면 "더 빠른 길이 있어요"
- 조사 = `KoreanParticles`: 마지막으로 읽히는 글자(끝 기호·공백 건너뜀) 받침. 숫자 0·1·3·6·7·8 받침, 2·4·5·9 없음 / 영문 L·M·N·R 만 받침 / 읽을 글자 없으면 "이(가)" 병기
- 플랜과 다름: 놓침(대안 없음) "다음 {노선}은 {HH:mm}" → 다음 차 시각을 모르므로 시각 없는 할 일 문구(호출자 지시). push `data` 는 식별자만 유지(시험 `dataStaysIdentifiersOnly`)

### 함정
- `TransferRiskNotifier` 생성자 인자 추가 → 손으로 만드는 `TransferRiskNotifierTest`·`@Import` 목록(`AbstractJourneyNotificationIT`)에 `TransferTargetRouteNames` 추가 필요. 빠뜨리면 알림 IT 전부 컨텍스트 실패
- IT 에 `journey_leg` 를 넣으면 부모 `prepareJourney` 의 `delete from journey_session` 이 FK 에 걸림 ← 단계가 후보를, 후보가 단계를 가리키는 순환 참조 / 가드: `@AfterEach` 에서 `selected_route_option_id = null` → 후보 → 단계 순 삭제
- 조사 시험값 "경의중앙 " 은 '앙' 받침이라 "이" — 받침 없는 예시는 "오이도"

### 좌표
- `application/journey/service/TransferTargetRouteNames.java`(신규)
- `JourneyNotificationEnqueuer.enqueueTransferRisk(…, delivery, routeName)` 오버로드·`writePayload`
- `TransferRiskNotifier.handleWithBudget` routeName 조회
- `RerouteBoardPushTxService.withReplacedRisk`·`publishWithBudget`
- `infrastructure/adapter/out/notification/FcmMessageFactory.java` `fatigueTitle`·`fatigueBody`·`untilArrival`, `KoreanParticles.java`(신규)
- 시험: `AlertFatigueCopyTest`(신규), `RerouteBoardReplacedRiskTest`(신규), `JourneyAlertBudgetIT`(+6)

### 배포
- 마이그레이션 없음. 플래그 꺼진 채 배포 → 문구·payload 변화 없음

### 검증
- `./gradlew compileJava compileTestJava` 통과
- `runsome.sh … --tests '*NextrouteApplicationTests' --tests '*AlertFatigueCopyTest' --tests '*AlertFatigueTransportTest' --tests '*FcmMessageFactoryTest' --tests '*RerouteBoardReplacedRiskTest' --tests '*TransferRiskNotifierTest' --tests 'watoo.grd.nextroute.application.journey.notification.*' --tests '*RerouteBoard*' --tests '*FcmNotificationSenderTest'` → 251 중 실패 0(AlertFatigueCopyTest 54, JourneyAlertBudgetIT 32, RerouteBoardReplacedRiskTest 2)
- 전체 `runfull.sh`(cleanTest test --continue) → 3,184 중 실패 12, 건너뜀 5 = 기존 무관 목록 그대로(여정 평가 7·환승 판정 저장 1·조회 경로 2·OTP 계약 1·JourneyNotificationSchemaIT 1)

## #427 지하철 이벤트 사다리 (2026-10-15, feat/subway-event-ladder)

### 확정
- 가짜 발송처 `LoadTestNotificationSender`: `@Profile("loadtest")` + `journey.notification.sender=loadtest` 둘 다여야 뜸, `prod` 프로필과 같이면 부팅 거부. 프로필 없이 sender 만 loadtest 면 발송처 빈이 0 이라 부팅 실패(조용한 무발송보다 나음). FCM 처럼 최근 토큰 조회 + `FcmMessageFactory` 조립, 왕복만 로그정규 평균 60ms. 지표 `loadtest.push.received{checkpoint,delivery}`·`duplicate.id`·`duplicate.business`(여정·버전·종류·환승·평가 번호·울림)·`alerting.per_revision_over1`(위험·재탐색 ALERTING 만)
- 원천: `SUBWAY_SOURCE=real`(기본) = fake_providers.py 가 서울 실시간 도착 API 프록시(ALL 은 매번 실제 왕복, 역별은 아래 버그 그대로 ALL 을 5초 캐시로 + 실측 지연만큼 sleep), `model` = 가상 열차(subway_model.py). 변화 기록은 앱 `SubwayChangeFeed` 와 같은 지문 규칙, real 의 원천 시각 = 새 지문 두 행의 최대 recptnDt
- 심기: real 은 심기 직전 실제 ALL 에서 열차 있는 키(약 1,350, `real_keys.py`, 방향 = toWayCode 규칙·2호선 내선 0/외선 1). 지우기 표시는 역이 아니라 `journey_session.destination_summary = {"ladder":"LOAD-ST"}`. 등급 비율은 주기 부류 A 5%(5분)·B 15%(15분)·C 80%(40분) + 표본기의 10초 주기 되돌림(준비 시각 도달 시 타는 단계 시작을 now) → 준비 시각 기준 20/30/50 유지(단위 시험)
- 감지 지연 = 공급자 변화 기록(처음 본 시각) × 표본기(1초마다 last_evaluated_at 3초 창) × 심은 키 → 처음 본 뒤 첫 판정 저장. 등급은 처음 본 직전 평가가 남긴 준비 시각·상태로 InterestIndex 규칙 재계산
- 결론(BOTTLENECK-MAP-SUBWAY.md): 2,000·6,000 둘 다 첫 벽 = ④ 평가 1건 0.4~0.8초(역별 조회가 ALL 2MB), 6,000 은 ② 관심 색인 재구성 6.4초 동반. 알림 불변식(버전당 울림 >1, 중복) 0

### 함정
- 🔴 **운영 버그 후보: 역별 지하철 조회가 전 노선 ALL 을 받는다** ← `SeoulSubwayApiAdapter.getRealtimeArrivalByStation` 이 역 이름을 인코딩 없이 `URI.create` 에 넣고, RestTemplate(Apache HttpClient 5)이 한글을 요청 줄에서 `?` 로 보냄(`/0/1000/??`) → 서울 API 가 ALL(total 2997)로 답함(실측). 앱은 역 id 로 걸러 값은 맞아 기능 시험으론 안 보임. 비용: 1회 0.3~0.7초·2MB vs 인코딩 시 30~60ms·5~17KB. 위치 API 는 이미 `URLEncoder` 를 씀 / 가드: 처방(인코딩 + 시험)은 별건(이 작업에서 구현 안 함)
- 🔴 `findInterestRows` 의 환승 부분조회가 `deleted_at IS NULL` 을 안 걸어 부분 유니크 인덱스를 못 탐 → 여정마다 환승 표 전체 seq scan(O(N²)). 6,000: 6,362ms/회(DB 52%), 수집 주기 안에서 돌아 수집 1회 p50 5초. EXPLAIN 에 조건 추가 시 4,662 → 84ms / 처방 별건
- 미룬 여정의 키는 기준선을 안 바꿔 다음 스냅숏에 다시 "바뀜" → 포화 중 이벤트÷조회 0.98~0.995(진짜 비율은 200 회차 0.30). 되먹임
- 평가 건수 가중 등급 분포는 긴급이 부풀려짐(80%). 비교는 변화 시점 여정 등급으로(가상 2,000: 25/26/46%)
- 가짜 역별 응답이 처음엔 전부 빔 ← 위 `?` 버그(로캘 아님, JDK HttpClient·HttpURLConnection 은 정상). 가상 모델은 이름 끝 숫자로 역을 되찾음
- 심은 안내 lease 3분이면 relay 가 `lease-expired` 로 취소 → 3시간
- 표본기 첫판(LIKE+EXISTS)이 DB 34% → id 범위로. 그 회차(가상 r1) 버림
- k6 전이를 켜면 모두 긴급 → `MOVE=false`
- st-pg 에 `pg_stat_statements` 적재: `ALTER SYSTEM SET shared_preload_libraries` + `docker restart st-pg`(볼륨이라 데이터 유지) + `create extension`
- what-if(인코딩 고친 jar 로 다음 벽 재기)는 자동 모드 권한에서 거부돼 못 돌림

### 좌표
- `infrastructure/adapter/out/notification/LoadTestNotificationSender.java`, `JourneyNotificationProperties.KNOWN_SENDERS`
- `load/ladder/{run_subway_ladder.sh, subway_model.py, real_keys.py, subway_sampler.py, subway_detection.py, BOTTLENECK-MAP-SUBWAY.md}`, `fake_providers.py#subway_real`, `run_ladder.sh`(MODE=subway 분기)
- 시험: `LoadTestNotificationSenderTest`(배선 6·집계 4), `SubwayLadderFixtureTest`(6), `SubwayLadderFixtureIT`(1), 시드 `SubwayLadderSeedIT`(env 게이트)
- 운영 버그 좌표: `SeoulSubwayApiAdapter.java` `getRealtimeArrivalByStation`, `JourneySessionRepository.findInterestRows`

### 검증
- `runsome.sh --tests '*LoadTestNotificationSenderTest' --tests '*SubwayLadderFixtureTest' --tests '*SubwayLadderFixtureIT'` → 10+6+1 통과, `JourneyRelaySenderGuardTest` 2 통과
- 사다리(`MODE=subway SUBWAY_SOURCE=real runladder-env.sh N on 10m 20`): 2,000·6,000 각 1회, 칸 끝 `leftover active_journeys=0 ladder_journeys=0 loadtest_tokens=0`. 참고 200(4분) 1회, 가상 모델 2,000 r2(r1 버림)
- 전체 `runfull.sh`(cleanTest test --continue, 사다리와 동시 실행 안 함, 시작 전 진행 중 여정 0): 3,202 중 실패 12, 건너뜀 6 = 기존 무관 목록 그대로(여정 평가 7·환승 판정 저장 1·조회 경로 2·OTP 계약 1·JourneyNotificationSchemaIT 1)
## #427 처방 1 — 지하철 역별 도착 조회 역 이름 인코딩 (2026-10-15, fix/subway-station-name-encoding)
### 확정
- `SeoulSubwayApiAdapter.getRealtimeArrivalByStation` 이 역 이름을 날것으로 URI 에 넣었다 → Apache HttpClient 5 가 한글을 요청 줄에서 `?` 로 바꿔 `/0/1000/` 로 끝나고 서울 API 가 ALL(약 3,000행·2MB)로 답함. 역 id 로 다시 걸러 값은 맞아 기능 시험으로 안 잡힘. 같은 클래스 위치 API 는 이미 인코딩하고 있었음
- `UriUtils.encodePathSegment(…, UTF_8)` 로 인코딩(공백도 %20). 실측(사다리 하네스): 인코딩 30~60ms·5~17KB vs 0.3~0.7초·2MB
- 운영 영향: 평가기 지하철 대기 판정마다 2MB 수신 → 평가 지연 + 수신 데이터량(월 2TB 상한)
### 검증
- `SeoulSubwayApiAdapterStationArrivalTest`(나가는 주소 = 퍼센트 인코딩) + `SeoulSubwayApiAdapter*`·`CachedSubwayApiAdapterTest`·`SubwayRealtimeArrivalReaderTest` 통과
## #427 처방 2 — 관심 색인 쿼리 부분 인덱스 (2026-10-15, fix/interest-index-transfer-filter)
### 확정
- `findInterestRows` 의 환승 부분조회 두 개에 `t.deleted_at IS NULL`, 단계 조인에 `l.deleted_at IS NULL` 추가. 없으면 부분 유니크 인덱스를 못 타 여정마다 환승 표 전체를 훑음(O(N²)) — 사다리 6,000 재구성 1회 6.4초·DB 시간 52%, EXPLAIN 4,662→84ms
### 검증
- `JourneyInterestQueryIT`(+지운 환승 무시)·`InterestIndexTest`·`JourneyReevaluationTriggerIT` 통과

## #427 처방 뒤 재측정 (2026-10-15 18시대)
### 검증
- `MODE=subway RUN_TAG=fix1 runladder-env.sh {2000,6000} on 10m 20`(main 4c5a8f91 jar), 두 칸 모두 남은 진행 중 여정·표시 여정·토큰 0
- 2,000: 평가 1건 p50 772→63ms, 처리 5.0→59.4/s, 긴급·주의·여유 SLO 53.6/0/0% → 99.9/83.2/61.1%. 다음 벽 = 분배 상한 500/주기(overflow 29,217)
- 6,000: 처리 7.7→49.8/s(워커 4 × 70ms ≈ 57/s 상한), 예정→시작 p95 180s 그대로, DB 1위 선점 34.9%. 다음 벽 = 평가 워커 수
- 상세 = load/ladder/BOTTLENECK-MAP-SUBWAY.md "처방 뒤 재측정"

## #427 마무리 — 처방 머지 뒤 전체 테스트 (2026-10-15)
### 검증
- main `12c6d13c`(#434·#435·#436 포함) 전체 `cleanTest test --continue`: 3,204 중 실패 12, 건너뜀 6
- 실패 12 = 기존 무관, 이번 작업 전부터 같은 구성: 여정 평가 7·환승 판정 저장 1·조회 경로가 저장된 평가 결과를 읽는다 2·남은 구간 재검색 제안 — OTP 계약 1·JourneyNotificationSchemaIT 1. 근거 = 이번 세션 작업 전 커밋 b6290a4e 의 노트에 같은 구성 기록(3,053·3,070·3,077 중 12, 원인 = 시험 고정값 route_id null → 예측 없음 → UNKNOWN 등)
- ~~옛 커밋에서 다시 돌려 확인~~ 불가: 공유 테스트 DB 에 V68·V69 가 이미 적용돼 옛 코드로 돌리면 스키마 차이로 실패가 31건으로 늘어 비교가 안 됨(별건 함정)

## 오래 실패하던 여정 시험 12건 정리 (2026-10-15)
결론: 12건 전부 **시험 쪽 원인**(고정값·격리). 운영 코드 변경 0. 단언은 하나도 약하게 하지 않았다.

### 확정
- 이 노트의 "기존 무관" 라벨(여러 곳)은 **원인은 맞혔으나 '운영 무관'이라는 증명은 없었다** — 아래가 그 증명. 앞으로 이 12건을 "기존 무관"으로 다시 적지 말 것(이제 0건)

### 함정
- **JourneyEvaluationIT 7 · JourneyEvalReadPathIT 2** (`UNKNOWN not to be equal to UNKNOWN`, 접근 알림 0건, MODEL 대신 NONE, 대기 단계 예측 null, 평가 번호 안 오름, backoff 없음) ← `journey_leg_route_option.route_id` null. 여정 시작 시 `JourneyTransitIdEnricher.resolveBusOption` → `TransferStopResolver.resolveRoute`(bus_route 카탈로그: id → 없으면 번호 폴백)가 채우는데 **시험 DB 의 bus_route 는 0행**(st-pg 일회용, 정적 일배치 OFF). route_id 없으면 `BusBoardingTimeEstimator.hasScope`·`WaitBusArrivalPredictor.hasBusScope` 가 "노선 미해석"으로 예측기를 부르지 않음 → 판정이 늘 UNKNOWN. 즉 **노선 721 이 카탈로그에 있던 개발 DB 에서만 통과하던 숨은 데이터 의존**(시험은 f1828219, 해석기는 그 전 0ad31dcc 부터 있었음 — 운영 동작 변경이 아님)
  - 증명: st-pg 에 `bus_route('100100999','721')`·`('100100998','370')` 두 행을 임시로 넣자 시험 코드 무변경으로 10건 중 9건 통과(남은 1 = 아래 환승 판정 저장). 확인 후 행 삭제
  - 고침(시험): `resolveStopIdentity()` 가 정류장·순번에 더해 `route_id`(옵션 + 선택된 단계)도 채움 — 89618853
- **JourneyTransferAssessmentIT 1** (`storedSource()` null) ← 이 시험은 "조회가 판정을 계산·저장한다"를 보는데, 그것은 **평가기 꺼짐 경로**에서만 일어난다(`JourneySnapshotEtaComposer.assess`; 켜지면 조회는 저장값만 읽음 = 9f2e3f72 의 의도된 설계). yaml 기본값 `JOURNEY_EVALUATOR_ENABLED` 가 8961bed1(2026-08-25)에 false→true 로 바뀌어 시험이 읽기 경로를 탔다. 꺼진 경로는 롤백 스위치로 남아 있으므로 계약은 유효
  - 고침(시험): `journey.navigation.evaluator.enabled=false` 명시 — 89618853. 켜진 경로는 `JourneyEvalReadPathIT`(true 명시)가 맡음
- **RerouteRemainingPathOtpIT 1** (OTP POST 1회 기대, 2회) ← 두 번째 요청은 재검색이 아니라 `{ routes(transportModes:[SUBWAY]) ... }` = 부팅 직후 별도 스레드의 `SubwayLinePatternWarmup`(eb2e432a)이 같은 mock OTP 에 노선 목록을 물은 것. 도착 시점이 정해지지 않은 경합이고, 오류 응답이면 워밍업이 목록을 캐시 못 해 노선마다 다시 물어 GraphQL 오류 케이스에서 주로 겹쳤다. #390(dbddc57f) 추가 검색은 재탐색에 안 붙음(커밋 본문 "Reroute is unchanged") — 가설 기각
  - 고침(시험): dispatcher 가 `planConnection(` 이 든 요청만 세고, 나머지는 빈 목록 `{"data":{"routes":[]}}` 으로 답함 — b8b3f6ee
- **JourneyNotificationSchemaIT 1** (전체 실행에서만, `Unable to rollback against JDBC Connection` ← `Connection is closed`) ← 직전 로그 `HikariPool marked as broken because of SQLSTATE(0A000)` + `cached plan must not change result type`. 공유 컨테이너 클래스들이 `journey-reset.sql` 로 표를 지우고 **클래스마다 다른 마이그레이션 묶음**으로 다시 만들어 `journey_session` 열 구성이 다름. 같은 설정 클래스는 컨텍스트(=Hikari 풀) 공유, pgjdbc 는 5회째부터 서버 이름 계획으로 굳힘, Hibernate insert 는 생성 키 때문에 `RETURNING *` → 열이 바뀐 표에 옛 계획 재사용 시 0A000 → Hikari 가 치명으로 보고 연결 닫음 → 롤백 실패. 재현 순서 = `JourneyKindRerouteExclusionIT` 바로 뒤의 첫 시험(setUp `saveAndFlush`, :91). 단독은 풀이 새것이라 늘 통과
  - 고침(시험): `AbstractJourneyOutboxPostgresIT` 의 datasource URL 에 `prepareThreshold=0` — 94d66344. 운영은 실행 중 표를 다시 만들지 않아 해당 없음
  - ⚠ Gradle 은 직전 실패 클래스를 먼저 돌린다 → 고친 뒤 같은 묶음 재실행은 순서가 바뀌어 거짓 통과. `--rerun-tasks` 로 한 번 더 돌려 Kind→Schema 순서에서 통과 확인함

### 좌표
- `src/test/java/watoo/grd/nextroute/application/journey/JourneyEvaluationIT.java#resolveStopIdentity`, `JourneyEvalReadPathIT.java#resolveStopIdentity`
- `src/test/java/watoo/grd/nextroute/application/journey/JourneyTransferAssessmentIT.java`(@TestPropertySource)
- `src/test/java/watoo/grd/nextroute/application/journey/RerouteRemainingPathOtpIT.java#respondWith`
- `src/test/java/watoo/grd/nextroute/testsupport/AbstractJourneyOutboxPostgresIT.java#jdbcUrlWithoutServerPreparedStatements`

### 검증
- 수정 전 `runsome.sh --tests '*JourneyEvaluationIT' '*JourneyTransferAssessmentIT' '*JourneyEvalReadPathIT' '*RerouteRemainingPathOtpIT' '*JourneyNotificationSchemaIT'` → 51 중 11 실패(Schema 는 단독이라 통과)
- 수정 후 같은 세 평가 클래스 → JourneyEvaluationIT 21/0 · JourneyTransferAssessmentIT 1/0 · JourneyEvalReadPathIT 5/0. `RerouteRemainingPathOtpIT` 4/0
- 공유 컨테이너 11클래스 묶음: 수정 전 109 중 1 실패(Schema 첫 시험, 위 로그) → 수정 후 `--rerun-tasks` 109/0(Kind→Schema 순서 확인)
- 전체 `runfull.sh`(`cleanTest test --continue`, st-pg:55432·st-redis:56379) → **3,204 중 실패 0, 건너뜀 6**, BUILD SUCCESSFUL 4m50s

## #427 처방 2차-1 — 재평가 깨우기 상한을 평가기 처리량으로 (2026-10-15, fix/reeval-wake-capacity)

### 확정
- 상한 = `clamp(인스턴스 전체 최근 처리량 × wake-horizon 15초 × wake-headroom 1.5, wake-cap-min 500, wake-cap-max 5000)`. `wake-cap-mode=FIXED` 면 예전 `max-journeys-per-request`(500) 고정(되돌리는 스위치, env `JOURNEY_REEVAL_WAKE_CAP_MODE`)
- 처리량 원천 = DB `countEvaluatedSince(now-10s)` ÷ 10 (진행 중 행 중 `last_evaluated_at` 이 창 안). 모든 worker 인스턴스의 평가가 같은 칼럼을 쓰므로 리더 한 대가 무리 전체를 본다. Redis 카운터는 평가마다 쓰기 + 실패 경로가 늘어 안 씀. 5초 캐시(리더 메모리, 잃어도 DB 에서 다시 셈)
- 배수 1.5(>1) 이유: 재는 값은 "한 만큼"이라 1 이하면 낮은 처리량 → 낮은 상한 → 낮은 처리량 하강 되먹임. 넘치는 쪽은 기존 shed(30초 넘게 밀린 여정 200+ 면 주의·여유 미룸)가 막음
- 바닥 500 = 예전 고정값 → 콜드 스타트·DB 실패 시 예전 동작. 등급 순서(긴급부터)·shed·미룬 키 기준선 유지(이벤트 안 잃음) 그대로
- 지표: 게이지 `journey.reeval.wake.cap`·`journey.reeval.wake.rate`, 분포 `journey.reeval.wake.cap.chosen`. summarize.py 에 "깨우기 상한 평균" 줄

### 함정
- 처리량은 **하한**: 창 안에서 두 번 평가된 여정은 한 번으로 셈(여정당 마지막 시각만 남음) ← 창을 최소 간격(10초) 근처로. 실측 6,000: 잰 157.7/s vs 실제 163.5/s
- 버스 감시자는 tick(1초)마다 부를 수 있는데 상한은 지하철 수집 주기(15초) 기준 하나 ← 감시자는 지금 꺼짐(일일 몫 0). 켤 때 호출자별 시야(또는 리더 메모리 시간창 예산) 필요 — 미결
- `JourneyReevaluationTriggerIT.overflowIsDeferredUrgentFirst` 는 고정 상한 1 로 넘침을 보던 시험 → FIXED 모드로 고정(계산 상한 계약은 `ReevaluationWakeCapTest`)

### 좌표
- `application/journey/reeval/ReevaluationWakeCap.java`(compute·current), `JdbcReevaluationTrigger.request` (`room = wakeCap.current()`)
- `JourneySessionRepository.countEvaluatedSince`, `ReevaluationProperties` wake-*, `application.yaml` reeval.wake-*

### 미결
- 버스 감시자 켤 때 상한 시야(위 함정)

### 검증
- `./gradlew test --tests '*reeval*' '*Reevaluation*' '*Interest*' '*DetectionLatency*'` → 82 중 실패 0(건너뜀 1). 새 계약: `ReevaluationWakeCapTest` 9건(처리량→상한·바닥/천장·콜드 스타트/모름·DB 원천+캐시·DB 실패·FIXED·트리거 500 초과·긴급 먼저·shed 유지) + `JourneyReevaluationTriggerIT.countsJourneysEvaluatedInWindow`
- 사다리 단독(P1 만, 지하철 실제 원천 2,000, `RUN_TAG=p1`): 깨운 주기당 540(상한 평균 1,401), overflow 29,217 → 269, SLO 긴급/주의/여유 99.9/83.2/61.1 → 98.9/98.1/100%, 처리 59.4 → 65.3/s, 예정→시작 p95 13.2 → 26.2s, 남은 여정 0
- 전체 `runfull.sh`(`cleanTest test --continue`, st-pg:55432) → **3,214 중 실패 0, 건너뜀 6**(main 3,204 + 새 10), BUILD SUCCESSFUL 5m14s
- 합본 사다리(`measure/after-p1-p2`, P1+P2) 결과는 `load/ladder/BOTTLENECK-MAP-SUBWAY.md` "처방 2차" 절(docs/subway-ladder-prescription-2 브랜치)
## #427 처방 2차-2 — 평가 워커 16 · 공급자 슬롯 나누기 · 연결 풀 (2026-10-15, fix/evaluator-workers)

### 확정
- 워커 `pool-size` 4 → 16(env `JOURNEY_EVALUATOR_POOL_SIZE`). 플랫폼 스레드 — 동시성은 슬롯(최대 16)이 묶어 가상 스레드 이득이 없고, Java 21 `synchronized` pinning 위험만 는다
- 공급자 슬롯을 **여정 단위로** 둘로: 버스 단계(WAIT_BUS·RIDE_BUS)가 있는 여정 = 기존 `journeyEvaluatorProviderLimiter`(`provider-permits` 4, 예전 실효값 유지 — 버스 일일 한도·검색 공용 permit 8 보호), 그 밖 = 새 `journeyEvaluatorSubwayProviderLimiter`(`subway-provider-permits` 16, 지하철 실시간은 한도 없음). 어댑터가 검색과 공용이라 "평가기 호출인지"를 어댑터에서 못 가려 여정 단위로 고름. 지난 단계도 세는 보수적 판정(`JourneyLegRepository.existsLegOfTypes`, 컨텍스트 로더의 같은 읽기 트랜잭션)
- 슬롯을 못 잡으면 선점을 풀어 `now + slot-retry-seconds(2)` 로 되돌림(`releaseClaimForRetry`, `next_evaluation_at = :claimedLeaseUntil` 소유권 확인 + `evaluation_claimed_until = NULL`). 예전엔 lease 60초 만료까지 방치 — 워커(16) > 버스 슬롯(4) 이 되면 버스 여정이 몰릴 때마다 60초씩 밀린다
- 공용 RestTemplate 연결 풀: HttpClient 5 기본 호스트당 5·전체 25 → 32·64(`external-api.rest-template.*`). 그대로면 워커 16 이 같은 호스트(서울 지하철)에서 5 에 줄을 서는 **숨은 상한**. 공급자별 동시성은 Semaphore 가 묶으므로 풀은 넉넉하기만 하면 됨
- Hikari `maximum-pool-size` 10(기본) → 20(env `DB_POOL_MAX_SIZE`). 운영 Postgres max_connections 100, 사용 26(2026-10-15 VPS 실측) → api·worker 각 20 ≈ 46. 인스턴스 4대 넘게 늘리면 (대수×20) > 100 → 낮추거나 풀러
- 지표 `journey.evaluation.provider-slot` 에 `gate=bus|subway` 태그

### 함정
- 🔴 워커만 16 으로 올리고 DB 풀 10 이면(사다리 6,000 P2 단독 회차) 커넥션 대기 p95 40 → **373ms**, 조회(앱) p95 101 → 484ms, k6 p95 4.3s. DB 실행 시간은 여유(pgss 합 ≈ 0.4 코어) — 줄은 풀에서 섰다 ← 가드: 풀 20 커밋(64b86714) + yaml 계약 시험
- 시험 설정 `src/test/resources/application.properties` 가 `hikari.maximum-pool-size=5` 로 덮는다 ← 풀 계약 시험은 운영 yaml 을 `YamlPropertySourceLoader` 로 직접 읽음
- 같은 작업 트리에서 전체 시험이 도는 중에 브랜치를 바꾸면 소스가 바뀐다 ← 시험 중 checkout 금지(P1 전체 시험 재실행함)

### 좌표
- `JourneyEvaluationService.computeWithProviderSlot`·`releaseForRetry`, `JourneyEvaluationScheduleWriter.releaseForRetry`, `JourneySessionRepository.releaseClaimForRetry`
- `JourneyEvaluationContextLoader`(usesBusProvider), `JourneyEvaluatorProviderLimiterConfig`(두 Semaphore), `ApiClientConfig.pooledRestTemplate`, `JourneyEvaluatorProperties`(poolSize·subwayProviderPermits·slotRetrySeconds)

### 미결
- 운영 VPS 4코어 — 워커 16 의 CPU 몫은 운영 동일 사양에서 따로 재야 함(노트북 11코어 측정)
- 혼합(버스+지하철) 부하에서 버스 슬롯 거절·재시도 빈도는 미측정(지하철 사다리라 gate=bus 0건)

### 검증
- `./gradlew test --tests '*JourneyEvaluationIT' '*JourneyEvaluatorPropertiesTest' '*RestTemplatePoolTest' '*JourneyDueEvaluatorIT' '*RerouteTriggerEvaluatorTest'` → 61 중 실패 0. 새 계약: 슬롯 못 잡으면 선점 해제·0~5초 뒤 재선점·claimed_until NULL / 버스 여정은 지하철 슬롯이 다 차도 평가됨 / 버스 단계 판정 / 기본값·yaml 바인딩(16·4·16·2) / 0 이면 부팅 거부 / 풀 20 / RestTemplate 호스트당 16 동시(5 초과), 대조 5 에서 막힘
- 사다리 단독(P2 만, 풀 10 상태, 6,000, `RUN_TAG=p2`): 처리 49.8 → 115.6/s, 예정→시작 p95 180 → 103s, SLO 긴급/주의/여유 56.6/0/0 → 81.5/16.6/51.4%, DB 커넥션 대기 p95 40 → 373ms(위 함정), gate=subway acquired 59,066·rejected 0, 남은 여정 0
- 전체 `runfull.sh`(`cleanTest test --continue`, st-pg:55432) → **3,213 중 실패 0, 건너뜀 6**(main 3,204 + 새 9), BUILD SUCCESSFUL 4m57s
- 합본 사다리(P1+P2, 풀 20) 6,000: 처리 163.5/s, SLO 89.8/46.7/99.0%, 커넥션 대기 p95 246ms — `BOTTLENECK-MAP-SUBWAY.md` "처방 2차" 절

## #427 3차 처방 — 토큰 세대 캐시 (2026-10-15, feat/token-generation-cache)
### 확정
- 요청마다 `users.token_generation` 을 읽던 인증 필터 조회를 Redis 에 캐시(`auth:tokengen:{userId}`, 값 = 세대 번호 또는 `none`(탈퇴·없음), 수명 60초 — 사용자 결정)
- 세대가 바뀌는 두 곳(로그아웃 `SessionService.logout`, 탈퇴 `WithdrawService.withdraw`)이 `TokenGenerationChangedEvent` 를 내고, 캐시는 **커밋 뒤**(`@TransactionalEventListener AFTER_COMMIT`) DB 새 값으로 **덮어쓴다**. 읽는 쪽은 **비어 있을 때만 채운다(SET NX)** → 옛 값을 읽어 둔 요청이 덮어쓴 새 값을 지우지 못함. 덮어쓰기 실패(Redis 장애) 때만 최대 60초 옛 토큰이 통할 수 있음(ERROR 로그·지표 `refresh-error`)
- Redis 장애 = DB 로 내려감(인증 실패로 번지지 않음). `auth.token-generation-cache.ttl-seconds=0` 이면 끔
- 토큰 세대 자체는 V34 부터 있던 보안 장치(로그아웃·탈퇴를 JWT 에 즉시 반영). 이번 것은 그 조회 비용만 줄이는 성능 처방
### 함정
- 탈퇴 시험이 SQL 로 `deleted_at` 만 찍으면 캐시가 이미 채워진 뒤라 옛 값이 남는다 → 시험 도우미가 서비스처럼 커밋 뒤 알림을 내도록 바꿈(실제 코드에는 알림 없는 세대 변경 경로가 없다)
- `SessionServiceTest` 는 `@InjectMocks` 라 발행기 mock 이 없으면 NPE
### 검증
- `CachedTokenGenerationAdapterTest` 7(적중 시 DB 미호출·없음 캐시·채우기는 SET NX·변경은 덮어쓰기·Redis 장애 폴백·이상값 무시·수명 0 끔), `TokenGenerationIT`(+3: 캐시 사용·캐시 있어도 로그아웃 즉시 거부·롤백된 로그아웃은 캐시 불변), `SessionServiceTest`(+발행 확인)
- 전체 `cleanTest test --continue`: 3,233 → 수정 뒤 재실행 BUILD SUCCESSFUL(실패 0)

## #427 3차 처방 측정 — 토큰 세대 캐시 (2026-10-15)
### 검증
- `MODE=subway RUN_TAG=tok runladder-env.sh 6000 on 10m 20`(main 132b831f), 남은 여정·토큰 0
- 세대 조회 DB 상위에서 사라짐(적중 82%), `BEGIN READ ONLY` 721,764 → 487,986. 끝단(처리 163.5→138.2/s, 커넥션 대기 p95 246→353ms, SLO 89.8/46.7/99.0→87.3/40.5/94.4%)은 개선 없음 — 한 회차·노트북 CPU 경합(수집 1회 p50 3.5s)과 못 가름
### 미결
- 다음 측정은 운영 모양(api·worker 분리 JVM, 운영 동일 사양). 노트북 사다리로는 더 못 가름

## #427 운영 모양 측정 — api·worker 분리 JVM 사다리 (2026-10-15, test/ladder-split-jvm)
### 확정
- `SPLIT=1`(지하철 사다리만): 같은 bootJar 두 JVM. api = `dev,api` 8080(k6 대상, worker 프로필 없음 → `!worker` 빈인 지도 타일·워밍업이 뜸, 발송처 설정 없음 = noop), worker = `dev,worker,loadtest` 8081(+ relay·loadtest 발송처 = 운영 `fcm.env` 자리). 운영 compose 의 `prod,api`/`prod,worker` 와 같은 나눔. 각 풀 20(기본값)·힙 `-Xmx1g`(한 JVM 2g 를 반씩)
- 공통 인자는 배열 `COMMON`, worker 전용은 `WORKER_ONLY`. 기본(한 JVM) 모드의 인자 집합은 그대로(순서만 바뀜)
- 지표 파일: api = 예전 이름, worker = `-worker` 꼬리. `summarize.py` 는 `SPLIT=1` 이면 이름+태그 같은 줄을 더하고 JVM 별 절을 찍는다. 한 JVM 요약 출력은 기존 tok 회차 파일로 재생성해 diff 0 확인(그 뒤 CPU 절만 추가)
- CPU: 측정 창 평균 사용 코어 = `process_cpu_time_ns_total` 차이 ÷ `process_uptime_seconds` 차이. `cpu-<label>.tsv` = 15초마다 JVM 별 process/system_cpu_usage + `docker stats` Postgres
### 함정
- 예전 요약의 `process_cpu_usage 0.0` 은 늘 0 이었다 ← 워밍업 끝 스냅숏이 그 게이지의 첫 호출이라 0, `system_cpu_usage` 는 아예 없음. 이전 회차들의 CPU 는 cpu_time 카운터로 다시 계산(p12 1.48·tok 1.35 코어)
- `hikaricp_connections_usage` 는 구간(버킷)이 없어 p95 가 n/a → 평균(합÷횟수)과 "쥔 시간 합 ÷ 창 = 평균 동시 점유" 로 본다
- zsh 에서 맞는 파일이 없는 glob(`app-*split*.log`)은 명령 전체를 에러로 끝낸다 ← 대기 스크립트는 bash 로
- 분리하면 DB 동시 접속 상한이 20 → 40. 노트북 Postgres(2.6코어)는 동시 실행이 늘자 평균 실행 시간이 1.5~2배(선점 9.7 → 14.5ms) — "풀만 키우면 된다" 는 틀림
### 좌표
- `load/ladder/run_subway_ladder.sh`(COMMON·WORKER_ONLY·JVMS·promsnap·CPU 표본), `load/ladder/summarize.py`(diff·JVMS 합치기·JVM 별 절·CPU 절), `load/ladder/run_ladder.sh`(버스 + SPLIT=1 거절)
### 미결
- 운영 4코어·7GB(OTP·ML·관측 동거)에서 같은 칸 — 노트북 6,000 이 앱 1.3 + Postgres 2.6 코어라 운영은 CPU 가 먼저일 가능성
- api 조회 한 건의 커넥션 점유(평균 16.7ms, DB 실행은 그 일부) 줄이기
### 검증
- `./gradlew -q bootJar` 뒤 `SPLIT=1 MODE=subway RUN_TAG=split runladder-env.sh 6000 on 10m 20`: 처리 144.3/s, SLO 88.3/24.9/80.0%, 예정→시작 p95 92s, 커넥션 대기 p95 api 481ms(풀 20/20·대기 164) / worker 0.95ms, 조회 앱 p95 705ms·k6 5.89s, 앱 코어 api 0.74 + worker 0.58, system_cpu 평균 0.94, Postgres 2.56코어, 알림 불변식 0(울림 469), 남은 여정·표시 여정·토큰 0
- 같은 방식 2,000: 처리 72.3/s, SLO 100/100/100%, 커넥션 대기 p95 1.0/0.97ms, 조회 앱 49ms·k6 62ms, 불변식 0, 남은 0
- Java 코드 변경 없음 → 전체 시험 생략

## #427 처방 4차 — 여정 버전 캐시 (2026-10-16, perf/journey-version-cache)
### 확정
- 조건부 조회(`GET /api/journeys/{id}?after…Version`)의 버전 확인(#424 사전 확인)을 Redis 에 캐시. 키 `journey:ver:{journeyId}`, 값 `소유자:명령:평가:지금단계종류:변경시각ms` (모르는 칸 `-`), 읽는 쪽이 본 없음 = `none`, 쓰는 쪽이 본 지워짐 = `gone`. 수명 30초(사용자 결정) = 안전망만. `journey.query.version-cache.ttl-seconds`(env `JOURNEY_QUERY_VERSION_CACHE_TTL_SECONDS`) 0 이면 끔 → 예전 DB 사전 확인
- 캐시 칸이 담는 것 = 사전 확인이 읽는 칸 전부: `command_version`·`evaluation_version`·(`route_revision`+`current_leg_index` 로 고른) 지금 단계 `type`·`user_id`·`deleted_at`. `status` 는 사전 확인이 안 본다(끝난 여정도 버전이 같으면 204 — 예전과 같다) → 상태만 바꾸는 쓰기(만료 배치·갈아타기 취소)는 사건을 안 낸다
- 소유자는 쿼리에서 거르지 않고(`findVersionsById`, 기존 `findVersions(id,userId)` 대체) `JourneyQueryService.versions` 가 비교 → 남의 여정은 "없음" → 컨트롤러 전체 경로가 예전처럼 404. `versions()` 의 `@Transactional(readOnly)` 제거 — 있으면 캐시 적중에도 트랜잭션 시작에서 커넥션을 빌린다
- 읽기: GET → 적중이면 그 값으로 204/통과, 빗나가면 DB 사전 확인 후 **SET NX**(덮지 않음). 쓰기: 값을 바꾸는 트랜잭션이 `JourneyVersionChangedEvent(ids)` 를 내고 `CachedJourneyVersionAdapter.onChanged`(`AFTER_COMMIT`, `fallbackExecution=true`)가 DB 새 값을 다시 읽어 덮는다. 덮기는 Lua — 지금 칸의 명령·평가 번호 중 하나라도 더 크면 버림(늦게 도착한 옛 덮기), `gone` 은 덮지 않음(지운 여정은 되살아나지 않는다). 읽는 쪽 `none` 은 덮음(아직 안 만든 번호일 수 있어 시작이 덮어야 함)
- Redis 장애 = DB 로 내려감(조회 실패 안 함). 지표 `journey.version.cache{result=hit|miss|error|refreshed|refresh-error}`
- 판단 재료(SSE·long-poll 결정용, 사용자 추가 요청): `journey.query.conditional{result=not_modified|modified|first}`, `journey.query.delivery.lag{leg=WAIT|RIDE|WALK|NONE}` = 200 응답 시각 − 마지막 버전 변경 커밋 시각(덮기가 적은 `changedAt`). 잴 조건: 앱 번호가 응답 번호보다 낮고(명령 또는 평가), 캐시 번호 = 응답 번호(같은 변경), 변경 시각을 앎. **마지막 변경 기준이라 하한**(앱이 버전 여럿을 건너뛰었으면 앞 변경의 지연은 더 길다). 빗나감으로 DB 에서 채운 칸은 시각 모름 → 재지 않음
### 함정
- 엔티티 변경(dirty checking)은 저장소 쿼리 훑기로 못 잡는다 → 번호·단계 변경 메서드(`bumpCommandVersion`·`bumpRouteRevision`·`moveToLeg`) 부르는 자리를 손으로 전수(아래 좌표). 저장소 `@Query` 쪽은 가드 시험(`JourneyVersionWriterGuardTest`)이 SET 절을 칸 이름으로 훑어 목록 밖 쓰기를 잡는다
- SET NX 만으로는 "덮기 둘의 엇갈림"(먼저 DB 를 읽은 덮기가 나중에 SET) 을 못 막는다 → 번호 단조성(명령·평가는 오르기만, 개정본·단계 변경은 늘 명령 번호와 함께)을 기대 Lua 비교로 막음
- `JourneyStartTxServiceKindTest` 의 가짜 저장소는 id 를 안 매겨 `of(null)` NPE → `of(Long)` 이 null 이면 빈 사건
- 컨트롤러 지표는 `ObjectProvider<JourneyQueryMetrics>` — 웹 슬라이스 시험(@WebMvcTest 7개)에 빈이 없어도 뜨게
### 좌표 (쓰기 전수 — 사건을 내는 자리 6, 사건이 필요 없는 쓰기 확인 목록)
- 사건 냄: `JourneyCommandService.java:174`(단계 전이 `moveToLeg` :141 + 명령 번호 :168, 종료 포함) · `RerouteAcceptTxService.java:344`(개정본 :331·명령 :332, 새 개정본 단계) · `JourneyProgressService.java:80`(`bumpEvaluationVersion` `JourneySessionRepository.java:92`, 1행일 때만) · `JourneyEvaluationScheduleWriter.java:79`(`finishEvaluation` `JourneySessionRepository.java:299`, 소유권 확인 + 판정 바뀜일 때만) · `JourneyStartTxService.java:124`(새 여정·단계) · `WithdrawService.java:136/155`(`softDeleteByUserId` 세션 `JourneySessionRepository.java:537`·단계 `JourneyLegRepository.java:86`, 지우기 전에 `findLiveIdsByUserId` 로 번호 확보)
- 사건 불필요(사전 확인 칸 안 건드림, 확인함): `claimExpiredBatch`(:180, status 만) · 갈아타기 `existing.end`(`JourneyStartTxService.java:145`, status 만) · `claimDueBatch`·`releaseClaimForRetry`·`requestReevaluation`(:378, 재평가 트리거 — 예정·dirty 만) · `requestRerouteRefresh`(:625)·`finishRerouteRefresh`·`claimRerouteRefreshBatch`·`scheduleRerouteRefreshIfAbsent`·`markRerouteAccepted` · `extendLeaseIfStale`(:127, guidance lease) · `extendSubwayProtection`(:671) · `bumpRerouteIgnored` · 울릴 권리 3종 · `applyProgressIfNewer`(단계 진행 칸, 평가 번호는 위 :92 가 올림) · M7 열차 선택(`SubwayTrainSelectionTxService`, 고정 표만 — 링 버전은 사전 확인이 지하철 단계면 가르지 않음) · 텔레메트리(별도 표)
- 단계 `type` 은 생성자에서만 정함(`JourneyLeg.java:179`), 단계 `deleted_at` 쓰기는 탈퇴뿐, 세션 `markDeleted` 호출 없음
- 코드: `infrastructure/adapter/out/cache/journey/CachedJourneyVersionAdapter.java`, `infrastructure/adapter/out/persistence/journey/JourneyVersionPersistenceAdapter.java`, `application/journey/port/out/JourneyVersionPort.java`, `application/journey/event/JourneyVersionChangedEvent.java`, `application/journey/observability/JourneyQueryMetrics.java`, `JourneyController.detail`
### 배포
- 마이그레이션 없음. api·worker 둘 다 교체(worker 가 평가 완료 덮기를 낸다 — api 만 바꾸면 평가 변경이 최대 30초 늦게 보임). env 추가 없음(기본 30초)
### 검증
- 관련: `JourneyVersionCacheIT` 15(시작 덮기·캐시 적중 증거(DB 만 바꿔도 204)·SET NX·빗나감 채우기·명령 전이·완료(끝난 여정 새 번호 204 유지)·진행 보고·평가 완료(바뀜 200 / 그대로 204)·탈퇴 gone+404·남의 여정 404·롤백 불변·옛 덮기 버림·gone 불변·지연 기록·시각 모름이면 미기록), `RerouteAcceptIT`(+1 수락 뒤 옛 번호 200) 35, `CachedJourneyVersionAdapterTest` 10(적중·없음/지워짐·NX·깨진 값·Redis 장애·채우기 실패·수명 0 끔·지워짐 덮기·덮기 실패 삼킴·왕복), `JourneyQueryMetricsTest` 4, `JourneyVersionWriterGuardTest` 1, `JourneyInterestQueryIT`(소유자 포함·지운 여정 빈 값) — 전부 통과
- 전체 `runfull.sh`(cleanTest test --continue): BUILD SUCCESSFUL, 3,264 시험 · 실패 0 · 건너뜀 6
- 사다리 `SPLIT=1 MODE=subway RUN_TAG=vercache runladder-env.sh 6000 on 10m 20`(bootJar = efc00810): 처리 144.3 → 200.2/s(설정 상한), SLO 88.3/24.9/80.0 → 99.2/100/100%, api 커넥션 대기 p95 481 → 115ms, 조회 p95 앱 705 → 163ms · k6 5.89 → 0.86s, system_cpu 0.94 → 0.83, Postgres 2.56 → 2.18코어, 사전확인 DB 19.6 → 8.2%, 204 비율 96.9%, 캐시 적중 68.8%, 전달 지연 p50 5.0 / p95 9.6s, 알림 불변식 0, 남은 여정·토큰 0
### 미결
- 캐시 빗나감 31% 는 수명 30초가 만든다(앱 10초 폴링). 수명 연장은 낡은 204 상한을 늘리므로 사용자 결정
- 평가기 200건/초는 설정 상한 — 올릴지와 그 다음 DB(선점 19.2%) 처방

## BusAlertWakeupBurstIT 새벽 실패 (2026-10-16)
### 함정
- `BusAlertWakeupBurstIT` 가 01~05시(KST)에 돌리면 발송 0건으로 실패(outbox 200행 PENDING 그대로, toss 호출 0) ← `BusAlertRelayLoop.isActiveHours()` 가 운영 기본 창 `notification.bus-arrival.active-hours` 05:00~01:00 밖이면 wake 신호를 받아도 drain 하지 않는다. 테스트가 창을 고정하지 않아 낮에만 통과 / 가드: IT 의 `@DynamicPropertySource` 에 start=end=00:00(항상 활성). 테스트 config 의 `@Bean BusArrivalAlertProperties` 에 넣으면 안 먹는다 — relay 루프는 바인딩된 설정 bean 을 읽는다(02:08 실측).
### 검증
- 02:08 KST 단독 실행 `--tests '*BusAlertWakeupBurstIT'` 통과(allSent 880ms, p95 823ms). 수정 전 02:04·02:06 같은 명령 실패.
## #446 실험 1 — 처음부터 끝까지 알림 지표 (2026-10-16, feat/notification-e2e-metric)
### 확정
- `journey.notification.e2e{tier,checkpoint,delivery,source}` = FCM 접수(`markSent`) − 처음 본 시각. 보류는 `journey.notification.hold{checkpoint,delivery}`(적재 때 payload `holdMs`) 로 따로. 위험 알림(빠듯·놓침)만 잰다 — 접근·재탐색·보드 push 는 `journey.notification.e2e.unmeasured{checkpoint}`
- 처음 본 시각 출처 = **변화 피드**: 수집기가 전 노선 응답을 받은 순간(`RealtimeSubwayCollector` 의 `receivedAt`) → `SubwayChangeFeed.onSnapshot(trains, observedAt)` → `ReevaluationTrigger.request(byTier, observedAt)` → `JdbcReevaluationTrigger` 가 **깨울 여정 + 미룰 여정 모두**에 Redis `journey:seen:{id}` = `ms:등급` 을 SET NX(수명 600초). 등급 = 그 순간 색인 등급(감지 SLO 등급과 같은 것)
- 소비 = 평가 시작(`JourneyEvaluationService.evaluate`, 계산 전) GETDEL. 계산 중 들어온 관측은 다음 평가 몫. 공급자 슬롯을 못 잡아 평가를 못 하면 되돌림(Lua, 더 이른 쪽이 남음)
- 표시가 없으면(간격 폴링이 먼저·Redis 빔) source=`evaluation`, 처음 본 시각 = 평가 시작(**하한**), 등급 = 평가 직전 판정으로 `JourneyEvaluationIntervalPolicy.tierOf`(방금 나온 위험으로 매기면 위험 알림은 늘 긴급)
- payload 칸 `firstSeenAt`·`seenTier`·`seenSource`·`holdMs` — 서버 안에서만 씀(FCM data 는 식별자만, `FcmMessageFactory` 불변)
- "빠짐없이" 지표 `journey.notification.lost{checkpoint,delivery,reason}`: reason = `expired`(발송 직전 만료) · `expired-before-retry` · `dead` · `failed:<코드>`. 대체·회복·여정 종료·경로/명령 변경·lease 만료·조용한 갱신 건너뜀은 정상이라 안 셈. SLO 는 울림(ALERTING·none) 위험·재탐색만
- "낡지 않게" `journey.notification.sent.after-expiry{checkpoint}`: 접수 시각 > expires_at. 재확인(loadTask) 뒤 공급자 왕복이 길면 생김
- 스위치 `journey.notification.e2e.enabled`(env `JOURNEY_NOTIFICATION_E2E_ENABLED`, 기본 true) — 끄면 Redis 를 안 부르고 payload 는 하한(evaluation)만
### 함정
- 보류를 발송 때 `scheduled_at − created_at` 으로 되읽으면 틀림 ← 일시 실패 재시도가 `scheduled_at` 을 백오프 시각으로 미룸 / 가드: 적재 때 payload `holdMs`
- `ReevaluationTrigger` 를 mock 한 시험은 새 2-인자 `request` 의 default 를 안 탄다(mock 은 null) → `SubwayChangeFeedTest` 를 2-인자로 바꿈
- 미룬 여정의 표시를 안 남기면 다음 수집 때 처음 본 시각이 늦게 찍혀 e2e 가 짧게 재진다 → 미뤄도 SET NX
### 좌표
- `application/journey/dto/DetectionStamp.java`, `port/out/DetectionStampPort.java`, `infrastructure/adapter/out/cache/journey/RedisDetectionStampAdapter.java`
- `JdbcReevaluationTrigger.request(map, observedAt)`, `SubwayChangeFeed.onSnapshot(trains, observedAt)`, `RealtimeSubwayCollector.collect`(receivedAt)
- `JourneyEvaluationService.evaluate`(consume/restore)·`tierBefore`, `NotificationContext.detection`, `TransferRiskNotifier`(두 경로), `JourneyNotificationEnqueuer`(8-인자 오버로드, `FIRST_SEEN_AT` 등 상수)
- `JourneyNotificationOutboxStateService.markSent`·`recordEndToEnd`·`recordLost`, `JourneyNotificationMetrics`(E2E·HOLD·LOST·SENT_AFTER_EXPIRY)
### 미결
- 접근(N2)·재탐색·보드 push 는 처음 본 시각이 없다(시간·검색이 낳는 알림) — 필요하면 출처 정의부터
- 버스 감시자(`BusRouteWatcher`)는 1-인자 요청 → 버스 깨우기는 source=evaluation(하한)
### 배포
- 마이그레이션 없음. worker 교체(수집기·평가기·relay 가 worker). 켜짐 기본 — Redis 쓰기는 수집 1회당 파이프라인 1번, 평가 1회당 GETDEL 1번
### 검증
- `runsome.sh --tests '*JourneyNotificationSloMetricsTest' '*DetectionStampTriggerTest' '*JourneyNotificationDetectionPayloadTest' '*RedisDetectionStampAdapterIT' '*JourneyEvaluationIT' '*SubwayChangeFeedTest' '*TransferRiskNotifierTest'` → 7+2+2+6+27+12+12 통과
- 전체 `runfull.sh`(cleanTest test --continue): BUILD SUCCESSFUL 4m34s, **3,284 시험 · 실패 0 · 건너뜀 6**
## #446 실험 2~4 — 알림 폭주·발송 장애·프로세스 장애 (2026-10-16, test/notification-fault-harness + 결과 docs/notification-slo)
### 확정
- 하네스(`test/notification-fault-harness`): 프록시 `/storm/start`(폭주 노선을 60초 간격 가짜 열차로 — ALL 은 키당 2대, 역별은 45분치), 가짜 발송처 장애 주입(`loadtest.push.latency-min/max-ms`·`errors=코드:비율`·`outage.*`·`outage.control-file`, 실패 모양·영구 코드표는 `FcmNotificationSender` 와 같음), 접수 기록 파일(`loadtest.push.log-path`, 줄마다 열고 닫아 kill -9 에도 남음), 러너 `STORM_*`·`PUSH_ARGS`·`OUTAGE_*`·`CHAOS=kill-worker|redis-down`, 5초 대기열 표본, `notification_slo.py`
- SLO 목표값(문서에서 정함): 제때 = 감지 SLO + 보류 17초(긴급 32·주의 47·여유 137초)
- 결과 요약(`load/ladder/NOTIFICATION-SLO.md`): ① 폭주만 = 모든 SLO 충족(feed p95 22.3/25.9/36.2초, 중복·잃음·만료 뒤 0). 먼저 깨진 것 = ③a 느린 FCM 2~5초에서 relay 처리량(워커 4 ÷ 왕복 ≈ 1.1건/초, relay 몫 p95 270초, 362건 미발송)
### 함정
- 🔴 지하철 판정은 준비 시각 뒤 첫 열차를 골라 실제 열차 "지연"으로는 빠듯·놓침이 안 생긴다 ← 폭주는 배차를 60초로 좁혀 만든다(여유 < 60초 < 빠듯 120초)
- 🔴 relay 배치 200 × 왕복 3.5초 ÷ 워커 4 ≈ 175~190초 = 회수 기준(PROCESSING 3분)에 붙음 — 왕복이 더 길면 워커 큐에 있는 행을 회수해 다시 잡는다(③a, 중복은 0 이었지만 경계)
- 🔴 회수 기준 3분 = 빠듯 만료 바닥 180초 → worker kill -9 뒤 고착 행이 회수 전에 만료(④a 1건 잃음)
- 🔴 kill -9 가 FCM 접수와 `markSent` 사이에 끼면 실제 중복(④b 행 36999, 접수 1792081942.126 → 회수 뒤 1792082119.798 재발송) — 최소 한 번 계약의 몫
- 고정 백오프 60초 × 최대 3회 → 전면 장애 허용 한계 ≈ 120초(③c' 150초 장애에 걸린 행 36/79 DEAD), 60초 장애는 60초 뒤 일제 재시도(427건/10초)
- Redis 가 안 보이는 worker: outbox·relay·울릴 권리는 DB 라 그대로(90초에 497건 발송), 수집기가 스냅숏 Redis 저장에서 실패해 변화 피드까지 못 감 → 이벤트 감지 꺼짐(주의 감지 p95 112초)
- worker 재기동 칸은 worker 지표가 0 부터 → `summarize.py` worker 차분 틀림(평가 건수 음수). SLO 는 DB·접수 기록으로
- 막차 뒤(01:40) 실행한 ③c' 는 실제 열차가 적어 폭주가 79건 — 비율은 쓰지 말 것
- 하네스 첫판 버그: 가짜 발송처 제어 파일 읽기 시각 초기값 `Long.MIN_VALUE` → `now - MIN_VALUE` 가 넘쳐 영영 안 읽음(시험이 잡음, 0 으로)
### 좌표
- `load/ladder/{fake_providers.py#storm_rows, run_subway_ladder.sh(start_worker·ev·QUEUE·CHAOS), notification_slo.py, README.md "알림 SLO 실험", NOTIFICATION-SLO.md}`
- `LoadTestNotificationSender.Faults`·`currentOutage`·`appendLog`
- 회수·만료 좌표: `JourneyNotificationProperties.claimTimeoutMinutes`(3)·`minTtlSeconds`(180)·`backoffSeconds`(60)·`maxAttempts`(3)·`Relay.batchSize`(200)·`workers`(4), `JourneyNotificationRelayService.drainParallel`
### 미결
- 구조 후보(근거 순): FCM 동시성·일괄 + 전역 속도 제한 > claim 단위·회수 기준(heartbeat, 회수 < 만료 바닥) > 긴급 우선 레인 > 지수 백오프+지터(만료 안 재시도) > 회수 뒤 재발송 울림 억제 > 변화 피드를 Redis 스냅숏 저장과 분리. 인스턴스 간 relay 깨우기·역압·relay 통합은 이번 근거 없음(#418 에서)
- 놓침·조용한 갱신·재탐색 알림 경로는 지하철 사다리로 여전히 미검증
### 검증
- `./gradlew -q bootJar`(measure/notification-slo = 두 브랜치 합본) 뒤 `run446.sh`: `SPLIT=1 MODE=subway STORM_LINES=1001,1002,1075,1005 STORM_AT_S=120 STORM_SECONDS=240 RUN_TAG=<칸> runladder-env.sh 2000 on 10m 20` × {storm, slow(`PUSH_ARGS=--loadtest.push.latency-min-ms=2000 --loadtest.push.latency-max-ms=5000`), err20(`--loadtest.push.errors=UNAVAILABLE:0.1,INTERNAL:0.05,QUOTA_EXCEEDED:0.05`), outage(`OUTAGE_SECONDS=60`), kill(`CHAOS=kill-worker`), redis(`CHAOS=redis-down`)} + outage150 — 7칸 모두 `leftover active_journeys=0 ladder_journeys=0 loadtest_tokens=0`, 끝난 뒤 남은 java·프록시 프로세스 0
- 칸별 수치: storm 적재 692·잃음 0 / slow 접수 361·미발송 362 / err20 DEAD 2(재시도 1:555 2:118 3:18) / outage 재시도 600·잃음 0·비우기 27초 / outage150 DEAD 36 / kill 고착 110·expired 1·relay p95 182초 / redis 중복 1·Redis 없는 90초에 발송 497
- 스모크 `SPLIT=1 … RUN_TAG=smoke446 WARMUP_S=60 STORM_AT_S=30 STORM_SECONDS=90 CHAOS=kill-worker … 200 on 4m 5` → 적재 78, 중복 0, 남은 0
- 하네스 시험: `runsome.sh --tests '*LoadTestNotificationSenderTest' --tests '*JourneyRelaySenderGuardTest'` 통과(장애 주입 4건 추가)
- 전체 시험: `feat/notification-e2e-metric` 단독 `runfull.sh` → 3,284 · 실패 0 · 건너뜀 6(00:20). 합본 `measure/notification-slo`(01:53) → 3,288 · 실패 1 · 건너뜀 6, 실패 = `BusAlertWakeupBurstIT`(버스 알림 outbox, 이번 변경 무관) — **main 63a64a1e 에서도 01:57 에 같은 실패 → 기존 무관**(00:20 전체 시험에선 통과, 시각 의존 추정)
## #451 PR-1 relay 내구성 — PULL 워커 + heartbeat + 증서 조건부 기록 (2026-10-16, feat/relay-pull-fencing)
### 확정
- 플래그 `journey.notification.relay.mode=BATCH|PULL`(env `JOURNEY_NOTIFICATION_RELAY_MODE`, 기본 BATCH). BATCH 는 claim SQL 의 대상·순서(`scheduled_at <= :now ORDER BY scheduled_at`)·배치 200·풀 4 그대로. 바뀐 것은 안전 장치뿐: 증서·heartbeat·회수 위치·시도 상한
- 증서 = claim RETURNING 의 올린 뒤 `attempt_count`(`ClaimedNotification(id, token)`). 상태 변경은 전부 네이티브 `UPDATE … WHERE id AND status='PROCESSING' AND attempt_count=:token`(`markSentIfClaimed`·`finishIfClaimed`·`releaseToPendingIfClaimed`). `@Version` 안 씀(엔티티에 없음, dirty check 가 attempt_count 를 옛 값으로 덮는다 — 플랜 Opus 1)
- 0행 → `StaleClaimException(op)` 를 **트랜잭션 안에서** 던짐 → 먼저 한 `releaseAlertClaim`(여정 행 잠금) 롤백. 잠금 순서 여정 → 알림 유지. relay 가 잡아 `journey.notification.stale-write{op}` 셈. op = load·sent·transient·permanent·skipped·cancel
- loadTask 도 증서 비교: 불일치면 아무것도 안 하고 빈 값 + stale-write{op=load}. 그 안의 취소(만료·여정 끝·경로·lease·명령·환승)는 조건부 UPDATE, 0행이면 던짐
- 지표(#448 e2e·lost·after-expiry·released)는 바꾸기 **전에** 읽은 엔티티로 재고, 조건부 UPDATE 가 1행일 때만 센다(늦은 기록이 반납 지표를 부풀리지 않게 `released` 도 뒤로 옮김)
- heartbeat: 전용 스레드(`journey-relay-heartbeat`, 두 모드 공통)가 `heartbeat-interval-ms`(10초)마다 한 트랜잭션에서 ① 진행 중 (id, 증서) 쌍의 `processing_started_at = now()`(unnest 두 배열, 문자열 `{..}` → `cast as bigint[]/int[]`) ② 회수. 회수는 relayOnce 에서 빠졌다
- 회수 문: 이 인스턴스의 **직전** heartbeat 성공(주기 시작 nanoTime)이 claimTimeout/3 안일 때만. 부팅 뒤 첫 주기는 닫힘 → 회수는 둘째 주기(≈20초)부터
- 시각: `processing_started_at`·heartbeat·회수 기준 = DB `now()`. **claim 대상 고르기(`scheduled_at <= :now`)와 회수 뒤 `scheduled_at` 은 앱 시계 유지** — 적재가 `scheduled_at` 을 앱 시계로 찍으므로 섞으면 시험 고정 시계(2026-08-06)와 DB 시계가 어긋나 "아직 안 된 행" 판정이 깨진다(플랜 Opus 5 의 "claim 시각" 을 processing_started_at 으로 좁혀 읽음)
- 회수 = `requeue_count + 1`, `last_requeued_at = now()`. 시도 상한 = `attempt_count − requeue_count ≥ max-attempts`(`OutboxStateService.sendAttempts`). 회수가 무한 반복돼도 만료(최대 30분)가 끝낸다
- `claim-timeout-seconds`(env `JOURNEY_NOTIFICATION_CLAIM_TIMEOUT_SECONDS`, yaml 기본 180) 신규, 있으면 이김. 코드 기본은 null → 옛 `claim-timeout-minutes`(3) 사용
- 부팅 검증 추가: heartbeat × **4** ≤ claimTimeout(플랜은 × 3 — 정확히 × 3 이면 주기 지연 몇 ms 로 회수 문이 영영 닫혀 고착 행이 안 풀린다, 안전 쪽으로 한 칸 여유) · FCM HTTP 수명 × 2 < claimTimeout · HTTP 수명 < 백오프 · connect/read > 0 · pull-workers/claim-size/heartbeat > 0
- `claimTimeout + 백오프 < minTtl` 은 **PULL 에서만** 실패로 막음. BATCH 기본값(180 + 60 > 180)이 이미 어기므로 전 모드에 걸면 기본값으로 부팅이 죽는다(플랜과 다름, 안전 쪽 = 기본 동작 보존). PULL 은 claim-timeout-seconds=45 를 같이 줘야 뜬다
- FCM(firebase-admin **9.10.0** 실측, javap): `FirebaseOptions.Builder.setConnectTimeout/setReadTimeout/setWriteTimeout` 있음 → connect 2000·read 4000ms 지정(write 는 SDK 기본 그대로). 메시징 재시도 = `ApiClientUtils.DEFAULT_RETRY_CONFIG`(maxRetries 4, 503 만, maxInterval 60s, IOException 재시도 없음) — **공개 API 로 못 끈다**(`RetryConfig` 는 internal, `FirebaseMessagingClientImpl` 이 고정값 사용). 그래서 끄지 않고 상한을 수명 계산에 넣음: `httpMaxLifetime = connect + read × (1 + 4)` = 22초(× 2 = 44 < 45 PULL 권장값도 통과)
- 시한 초과·인터럽트 때 `future.cancel(true)`. `RetryUnsuccessfulResponseHandler.handleResponse` 가 InterruptedException 이면 false(재시도 중단), 기본 전송 `ApacheHttp2Transport` 의 `ApacheHttp2Request.execute` 도 future 대기 중 인터럽트면 "Request Interrupted" IOException → 취소가 실제로 요청을 끊는다(바이트코드 확인, 실 FCM 으로는 미검증)
- FCM 전송 계층: 9.10 기본 = `ApacheHttp2Transport`(HTTP/2 async, 풀 200/라우트 100, 동시 스트림 100). 동시 32 는 연결 하나에 다중화로 충분 — 전송 교체 불필요(측정은 PR-4)
- PULL: 워커 32·claim 2. 깨우기는 하나만(`JourneyRelayWaker.wakeNext`, 세대 카운터 + Condition.signal), k건 꽉 찬 claim 을 한 워커가 다음을 깨움. 세대는 claim **전**에 읽고 빈 claim 뒤 그대로일 때만 잠. 예외 뒤 1초. 기존 `wake()` 는 BATCH 세마포어 + 세대 둘 다 올림
- 종료 순서(PULL): running=false → wakeAll → 워커 join(최대 claimTimeout/2) → 남으면 인터럽트 → heartbeat 중단. BATCH 는 옛 순서(루프 인터럽트·5초 join) 뒤 heartbeat 중단
- Hikari 경고: PULL 시작 때 `pull-workers > hikari.maximum-pool-size − journey.navigation.evaluator.pool-size − 2` 면 WARN(실패 아님). 기본값(20 − 16 − 2 = 2 < 32)이면 늘 뜸 — 측정 뒤 판단
- 새 지표: `journey.notification.relay.inflight`(gauge) · `relay.claim.size`(summary) · `stale-write{op}` · `reclaimed` · `heartbeat.duration`
- 발송 결과 기록을 한 번만 하도록 relay `send` 정리: 예전엔 `markSent` 가 예외면 `catch Throwable` 이 일시 실패를 또 기록했다. 이제 markSent 실패는 process 로 올라가 로그만, 행은 heartbeat 대상에서 빠져 회수 기준 뒤 재발송(최소 한 번)
### 함정
- 회수 기준을 앱 시계로 넘기던 옛 시험(`processing_started_at = NOW − claimTimeout`)은 DB now() 기준에서도 우연히 통과(고정 시계가 과거) — 새 시험은 `now() - make_interval(...)` 로 DB 시계에 맞춤
- `CountingNotificationSender.send` 가 `synchronized` 라 한 건을 막으면 다른 워커 발송도 막혔다 → 시나리오를 잠금 밖으로(PULL 시험)
- 엔티티를 고치지 않으므로 같은 트랜잭션에서 엔티티 상태를 다시 읽는 코드가 있으면 옛 값이 보인다 — 지금은 없음(지표만 읽음)
- `releaseAlertClaim` 지표 `released` 를 알림 행 변경 성공 뒤로 옮김 — 롤백된 반납이 세지면 "울림 2번" 조사가 헛돈다
- FirebaseOptions 시한은 FirebaseApp 공유라 링 push(`FcmLiveActivityPushAdapter`)에도 적용된다. 그쪽 `sendAsync().get` 은 이번에 안 고침(범위 밖)
### 좌표
- `application/journey/dto/ClaimedNotification.java`, `exception/StaleClaimException.java`
- `application/journey/service/JourneyNotificationLeaseKeeper.java`(hold/release/beat, 회수 문)
- `JourneyNotificationOutboxStateService`: `heartbeatAndReclaim`·`reclaim`·`claimBatch`·`loadTask(claim)`·`mark*(claim)`·`cancel(n, token, reason, lost)`·`sendAttempts`
- `JourneyNotificationRepository`: `ClaimRow`·`claimBatchForProcessing`(RETURNING id, attempt_count AS token)·`heartbeat`·`reclaimStale(secs, now, auditNow)`·`*IfClaimed`
- `JourneyNotificationRelayService.pullOnce`·`process`·`send`, `JourneyRelayWaker.wakeNext/wakeAll/generation/awaitChange`
- `infrastructure/.../JourneyNotificationRelayLoop`(PULL 워커·heartbeat 스케줄·종료 순서·Hikari 경고)
- `JourneyNotificationProperties`: `RelayMode`·`claimTimeoutSeconds`·`Relay.{mode,pullWorkers,pullClaimSize,heartbeatIntervalMs}`·`Fcm.{connectTimeoutMs,readTimeoutMs,SDK_MAX_RETRIES,httpMaxLifetime}`·`validateRelay`
- `common/config/FirebaseConfig`(시한), `FirebaseAdminMessagingClient.SdkDispatcher(Function<Message, ApiFuture<String>>)`(cancel)
### 미결
- PR-4 측정 전까지 기본 BATCH·180초. PULL 켤 때는 `JOURNEY_NOTIFICATION_RELAY_MODE=PULL` + `JOURNEY_NOTIFICATION_CLAIM_TIMEOUT_SECONDS=45` 같이(아니면 부팅 실패)
- 회수 지연이 sweep(1초)마다 → heartbeat 주기(10초)마다로 늘었다(고착 행 회수가 최대 10초 늦음). 회수 문 때문에 재기동 뒤 첫 회수는 ≥ 둘째 주기
- 회수돼 다시 나가는 행의 소리 없는 대체(onlyAlertOnce·같은 tag)는 별건(플랜 9)
- 링 push FCM 경로의 future 취소, write-timeout 지정은 별건
- 회수를 heartbeat 스레드로만 하므로 relay 루프가 안 뜨는 프로세스(api)는 회수도 안 한다 — 지금도 relay 는 worker 전용이라 같음
### 배포
- 마이그레이션 없음. worker 교체만. 기본값이면 동작 차이 = heartbeat 스레드 추가·회수 주기 10초·증서 조건부 기록·시도 상한 계산(회수 몫 제외)·FCM 시한(연결 2초/읽기 4초) 지정
### 검증
- `runsome.sh --tests '*JourneyNotification*' '*JourneyAlertBudgetIT' '*FirebaseAdminMessaging*' '*JourneyRelay*' '*AlertFatigueTransportTest' '*LoadTestNotificationSender*'` → BUILD SUCCESSFUL, 185 시험 실패 0
- 새 계약 시험: 회수 뒤 옛 증서 markSent 0행·새 증서 성공(`JourneyNotificationRelayIT.staleSentAfterReclaimIsDropped`), 두 트랜잭션 경합 → 늦은 실패 기록 StaleClaim·권리 그대로(`JourneyAlertBudgetIT.racingStaleWriteRollsBackClaimRelease`, pg_stat_activity 로 잠금 대기 확인), 늦은 기록 → 권리 그대로(`staleWriteKeepsAlertClaim`), heartbeat 중엔 회수 안 됨·멈추면 회수(`heartbeatKeepsRowAliveUntilItStops`), 회수 문(`reclaimGateClosesAfterLongGap`), 시도 상한 회수 몫 제외(`attemptsCapExcludesRequeues`), PULL 막힌 발송 1건에도 나머지 SENT(`pullWorkersAreIndependent`), 부팅 검증 조합 7개(`JourneyNotificationPropertiesTest`), FCM 시한 → future 취소(`FirebaseAdminMessagingClientTest.timeoutCancelsSdkFuture`)
- 전체 `runfull.sh`(cleanTest test --continue): BUILD SUCCESSFUL 4m25s, **3,303 시험 · 실패 0 · 건너뜀 6**

## #451 PR-2 relay 우선순위 — V70 priority + claim 순서 플래그 (2026-10-16, feat/relay-priority)
### 확정
- 칼럼 `journey_notification.priority smallint not null default 2`(V70). 적재 때 한 번 찍고 바꾸지 않는다. **엔티티에 매핑하지 않음**(SQL 전용, V67·V69 선례) — 엔티티 저장이 옛 값을 되쓸 길을 아예 없앰. 엔티티로 넣는 옛 경로(테스트 builder)는 기본값 2 로 떨어짐
- 매핑 한 곳 = `domain/journey/entity/NotificationPriority`(enum URGENT 0·SOON 1·RELAXED 2). 1차 기준은 체크포인트(플랜 Opus 6): `TRANSFER_RISK_MISSED`·`TRANSFER_RISK_AT_RISK` → 0, `TRANSFER_TARGET_APPROACHING`(N2) → 1, `REROUTE_SUGGESTED`(재탐색 제안·보드 push 둘 다) → 2, 관리자 시험 `ADMIN_TEST` → 2(어떤 체크포인트로 시험해도). `seenTier` 안 씀
- `of(checkpoint)` 는 enum 전부를 다루는 switch 식 — 체크포인트를 더하면 컴파일이 깨져 표를 고치게 된다
- 적재 호출부 전수(repository `enqueue` 는 SQL 하나): `JourneyNotificationEnqueuer` 4곳(위험·접근·재탐색·보드) + `AdminJourneyNotificationTestService` 1곳. `enqueue` 에 `short priority` 인자를 **필수로** 더해 빠진 호출부는 컴파일이 안 된다. 하차(LEG 범위) 알림은 적재 호출부가 없다(scope 값만 스키마에 있음) — 생기면 `of(checkpoint)` 를 거친다
- 플래그 `journey.notification.relay.claim-order: SCHEDULED|PRIORITY_FIRST`(env `JOURNEY_NOTIFICATION_RELAY_CLAIM_ORDER`, 기본 SCHEDULED) + `aging-seconds`(env `JOURNEY_NOTIFICATION_RELAY_AGING_SECONDS`, 기본 60). 부팅 검증: claim-order null·aging ≤ 0 이면 실패
- 고르는 곳 = `JourneyNotificationOutboxStateService.claimBatch` 하나. BATCH(`relayOnce`)·PULL(`pullOnce`) 둘 다 `claim(size)` → 이 메서드라 두 모드에 같이 적용됨. SCHEDULED 는 옛 `claimBatchForProcessing` SQL **글자 그대로**(손 안 댐)
- PRIORITY_FIRST SQL(`claimBatchForProcessingPriorityFirst`): 대상(`PENDING AND scheduled_at <= :now AND deleted_at IS NULL`)·`FOR UPDATE SKIP LOCKED`·증서 RETURNING(`attempt_count AS token`)·`processing_started_at = now()` 는 옛 것과 같고 `ORDER BY CASE WHEN created_at <= :agedBefore THEN 0 ELSE priority END, scheduled_at` 만 다름
- aging 기준 = `created_at`(플랜 Opus 6). `created_at` 은 감사 칼럼 `timestamp(6)`·앱 시계(`auditNow`)라 `agedBefore = LocalDateTime.now(clock) − aging-seconds` 도 앱 시계. DB now() 를 쓰면 시험 고정 시계와 어긋남(PR-1 의 scheduled_at 과 같은 이유)
- 인덱스: `idx_journey_notification_claim_priority (priority, scheduled_at) WHERE status='PENDING' AND deleted_at IS NULL` 추가. 옛 `idx_journey_notification_claim (scheduled_at)` 은 **안 지움** — 기본 SCHEDULED 의 `ORDER BY scheduled_at` 이 쓰고, 새 인덱스는 priority 가 앞이라 그 순서를 대신 못 한다(대체 아님)
### 함정
- claim 순서 시험은 크기 1 로 반복해야 한다 — `UPDATE … FROM picked RETURNING` 의 행 순서는 ORDER BY 를 따르지 않는다
- 엔티티 builder 로 넣는 시험 행은 `commandVersion ≥ 1` 체크에 걸린다(기본 0) — V70 기본값 시험에서 밟음
- V40 을 `@Sql` 로 직접 까는 IT 13개 전부에 V70 을 V40 바로 뒤에 더함(enqueue SQL 이 priority 칼럼을 쓴다). 새 IT 가 V40 을 깔면 V70 도 같이
### 좌표
- `src/main/resources/db/migration/V70__journey_notification_priority.sql`
- `domain/journey/entity/NotificationPriority.java`
- `JourneyNotificationRepository.enqueue(..., short priority, auditNow)`·`claimBatchForProcessingPriorityFirst(now, agedBefore, batchSize, auditNow)`
- `JourneyNotificationOutboxStateService.claimBatch`(플래그 분기), `JourneyNotificationProperties.ClaimOrder`·`Relay.{claimOrder,agingSeconds}`·`validateRelay`
### 미결
- 새 부분 인덱스는 aging 이 있는 PRIORITY_FIRST 에서 **안 탄다**(아래 EXPLAIN). 쓰이는 건 aging 없는 `ORDER BY priority, scheduled_at` 일 때뿐 — PR-4 측정 뒤 aging 을 유지하면 인덱스를 지우는 별건 마이그레이션 후보(PENDING 부분 인덱스라 쓰기 비용은 작음)
- PULL(워커 32 × claim 2)에서 claim 빈도가 높아 PENDING 이 많이 쌓인 순간(폭주) claim 마다 PENDING 전부를 정렬한다: 5,000건 ≈ 3.2ms/claim. PR-4 ① 폭주 칸에서 `relay.claim.size`·DB CPU 로 확인
- 기본값 전환(PRIORITY_FIRST)은 PR-4 측정 뒤 별건
### 배포
- **V70 은 tracked·jar 포함·Flyway 자동 적용**(V65 이후 관례, 수동 배치 불필요). ALTER ADD COLUMN … DEFAULT 상수 = PG11+ 메타데이터만 바꿔 표 재작성 없음, 인덱스는 PENDING 행만이라 작음(CONCURRENTLY 아님 — 표 잠금 짧음)
- 앱이 V70 없이 뜨면 enqueue SQL 이 `priority` 칼럼 없음으로 실패한다 → api·worker 둘 다 같은 이미지로 교체(Flyway 가 먼저 돈다). 기본 SCHEDULED 면 claim 동작 차이 없음, 차이 = 적재가 priority 를 적는 것뿐
### 검증
- EXPLAIN(st-pg 임시 표, 20만 행 중 PENDING 500 / 5,000, `ANALYZE`):
  - SCHEDULED: PENDING 5,000 → `Index Scan using …scheduled_at_idx`(옛 claim 인덱스) 1.0ms. 500 → 플래너가 journey_live 인덱스 + 정렬 1.5ms
  - PRIORITY_FIRST(aging): 500 → `Index Scan using …journey_id_idx` 500행 + `Sort`(CASE, scheduled_at) 0.57ms / 5,000 → 5,000행 정렬 427kB 3.2ms. **새 인덱스 안 탐**(정렬식이 파라미터 의존 CASE)
  - aging 뺀 `ORDER BY priority, scheduled_at`: `Index Scan using …priority_scheduled_at_idx` 2행만 읽음 0.05ms
  - 판단: 플랜 Opus 8 대로 수용(aging 유지)
- 새 계약 시험: 긴급 → 곧 → 여유, 여유가 300초 일찍 예정돼도 긴급 먼저(`JourneyNotificationSchemaIT.priorityFirst_urgentBeforeRelaxed`) · aging 넘긴 여유 = 긴급과 동급, 같으면 scheduled_at(`priorityFirst_agedRelaxedTiesWithUrgent`) · SCHEDULED 는 우선순위 무시 scheduled_at 순(`scheduled_ignoresPriority`) · PRIORITY_FIRST 도 미래 행 안 집고 증서 반환(`priorityFirst_keepsTargetAndToken`) · V70 칼럼 타입·기본값·인덱스·옛 인덱스 유지(`v70_priorityColumnAndIndexes`) · enqueue 가 값 그대로 적음(`enqueue_writesPriority`) · 매핑 표(`NotificationPriorityTest`) · 적재 호출부 4곳 값 + 플래그가 SQL 고름(`JourneyNotificationPriorityWiringTest`) · 관리자 시험 MISSED 로 시험해도 2(`AdminJourneyNotificationTestServiceTest`) · 기본값·부팅 검증(`JourneyNotificationPropertiesTest`)
- 부분: `runsome.sh` SchemaIT·PriorityTest·WiringTest·PropertiesTest·AdminTest·DetectionPayloadTest → 56 시험 중 1 실패(builder commandVersion, 고침) → 재실행 BUILD SUCCESSFUL
- 전체 `runfull.sh`(cleanTest test --continue): 1회차 BUILD FAILED — `JourneyNotificationRelayIT`·`GuardIT`·`FcmRelayIT` 3개가 `initializationError`(컨텍스트 적재 중 `NoSuchBeanDefinitionException`). 세 클래스만 따로 돌리면 통과(`runsome.sh`), 전체 재실행 2회 모두 통과 → 이 변경과 무관한 컨텍스트 적재 흔들림으로 판단(**기존 무관 추정, 재현 안 됨** — 빈 이름은 결과 파일이 덮여 못 남김. 다시 나오면 XML 의 `No qualifying bean of type` 부터 볼 것)
- 최종 전체: BUILD SUCCESSFUL 4m30s, **3,319 시험 · 실패 0 · 건너뜀 6**

## #451 PR-3 재시도 정책 + 변화 피드 Redis 분리 (2026-10-16, feat/relay-retry-backoff)
### 확정
- 플래그 `journey.notification.retry-policy=FIXED|EXPONENTIAL`(env `JOURNEY_NOTIFICATION_RETRY_POLICY`, 기본 FIXED). FIXED 는 PR-3 이전과 같다: 간격 = `backoff-seconds`(60), 상한 = `max-attempts`(3), 난수 안 씀(시험이 난수 호출 시 실패로 확인)
- EXPONENTIAL(`journey.notification.retry.*`): 첫 간격 `initial-ms`(비면 아래 기본), 배수 2.0, 최대 60초, 지터 ±0.2, 실제 시도 상한 `max-attempts-cap` 8. n 번째 실제 시도 실패 뒤 간격 = min(최대, 첫 간격 × 2^(n−1)) × (1 ± 지터), 결과를 **[첫 간격, 최대] 로 자름**. 기본 수열(지터 0) 24 → 48 → 60 → 60 …
- 첫 간격 기본 = `max(5초, httpMaxLifetime + 2초)`(플랜 Opus 3). PR-1 코드 실측: `Fcm.httpMaxLifetime() = connect + read × (1 + SDK_MAX_RETRIES 4)` = 2,000 + 4,000 × 5 = **22초** → 첫 간격 기본 **24초**
- 지터를 아래로는 첫 간격에서 자르는 이유: 첫 간격 24초 × 0.8 = 19.2초 < HTTP 수명 22초 — 그대로 두면 "첫 간격 > HTTP 수명" 보장을 지터가 깨서 앞 시도가 SDK 안에 살아 있는데 재시도가 나간다. 그래서 첫 재시도는 [24, 28.8]초, 이후는 기준 ±20%(최대 60초에서 위를 자름)
- 시도 상한은 PR-1 의 `sendAttempts = attempt_count − requeue_count` 그대로(플랜 Opus 8) — 정책은 상한 수만 바꾼다(`JourneyRetryBackoff.maxAttempts()`)
- 다음 시도 시각이 만료 이상이면 기존 `expired-before-retry` 취소 경로(증서 조건부 `finishIfClaimed`, StaleClaim 시 권리 반납 롤백) 그대로. 상한 검사를 먼저 하고, 간격은 DEAD 가 아닐 때만 계산(난수 낭비·순서 혼동 방지)
- 난수: `JourneyRetryBackoff` 생성자 2개 — `@Autowired` 운영용 = `java.util.Random`(여러 relay 워커 동시 호출에 안전), 시험용 = 주입 `RandomGenerator`(시드 고정 `SplittableRandom`)
- 부팅 검증
  - 공통: `retry-policy` null 금지
  - FIXED 만: `backoff × max-attempts ≤ min-ttl`(옛 검사), `httpMaxLifetime < backoff`(PR-1), PULL 일 때 `claimTimeout + backoff < min-ttl`(PR-1)
  - EXPONENTIAL 만: 값 범위(첫 간격·최대·상한 > 0, 배수 ≥ 1, 0 ≤ 지터 < 1, 첫 간격 ≤ 최대), **첫 간격 > httpMaxLifetime**, **claimTimeout + 첫 간격 위쪽 끝(첫 간격 × 1.2, 최대에서 자름) < min-ttl** — 모드(BATCH/PULL) 무관
  - 그래서 EXPONENTIAL 은 회수 기준 180초(기본)와 같이 못 켠다(180 + 28.8 ≥ 180). `JOURNEY_NOTIFICATION_CLAIM_TIMEOUT_SECONDS` ≤ 151 과 같이 켜야 함(권장 45). 기본(FIXED) 부팅은 영향 없음
- 변화 피드 분리: `RealtimeSubwayCollector` 에서 ① 스냅숏·상태 Redis 저장(`saveSnapshot`+`saveStatus(ACTIVE)`) ② 역 id → 이름 캐시 채우기(`stationIdLookup.update`) 를 각각 try/catch → WARN 로그 + `subway.realtime.collect.store.errors{collector=arrival, op=snapshot|station-lookup}` 셈, 이후 `changeFeed.onSnapshot` 은 그대로 부름. 예전엔 저장 예외가 바깥 catch 로 가 `writeErrorSnapshot` 만 하고 변화 감지를 건너뛰었다
- "역별 캐시 채우기"는 수집기 안에 따로 없음(역별 도착 캐시 `SubwayStationArrivalCachePort` 는 수집기가 채우지 않고 변화 피드가 evict 만 하며, evict 는 이미 예외를 삼킨다). 수집기 안의 캐시 채우기 = `SubwayStationIdLookup.update`(메모리)로 읽고 감쌌다
### 함정
- `SplittableRandom` 은 final 이라 "난수를 부르면 실패" 스텁을 상속으로 못 만든다 → `RandomGenerator` 는 추상 메서드가 `nextLong` 하나라 람다 `() -> { throw … }` 로 만듦
- 스냅숏 저장이 실패한 회차엔 Redis 의 스냅숏이 이전 값(TTL 25초 안) 또는 없음 — 읽는 쪽(링·도착판)은 그대로 낡거나 비게 된다. 이번 PR 은 변화 감지(→ DB 트리거)만 살린다
### 좌표
- `application/journey/config/JourneyNotificationProperties`: `RetryPolicy`·`retryPolicy`·`Retry`·`validateRetry`·`retryInitial/retryMax/retryFirstUpperBound/retryAttemptCap`, FIXED 한정 검사 3곳
- `application/journey/service/JourneyRetryBackoff`(신규) · `JourneyNotificationOutboxStateService.markTransientFailure`
- `application/subway/service/RealtimeSubwayCollector.collect` · `SubwayRealtimeMetrics.recordCollectStoreError`
- `application.yaml` `journey.notification.retry-policy`·`retry.*`
### 미결
- 리더 잠금(`journey.navigation.reeval.leader-lease.enabled`, env `JOURNEY_REEVAL_LEADER_LEASE`)이 켜지면 Redis 장애 때 `RedisLeaderLease.isLeader()` 가 거짓 → 수집기도 변화 피드도 아무것도 안 한다(이번 분리가 무력). 운영 compose 엔 이 env 가 없어 꺼져 있음(플랜 Opus 7, 2026-10-16 확인; yaml 기본 false). **다중 인스턴스에서 켜면 Redis 장애 = 지하철 변화 감지 정지** — 그때는 평가기 간격 폴링만 남는다. 별건(리더 선출을 DB 잠금으로 옮기거나 Redis 장애 시 단일 인스턴스 폴백)
- EXPONENTIAL 은 min-ttl 180초 바닥 행(MISSED)에서 24 + 48 = 72초 뒤 셋째 시도, 다음 60초가 만료를 넘기면 취소 — 바닥 행의 실제 시도 수는 FIXED(3회, 60초 간격)와 비슷하거나 많다. 효과는 PR-4 측정(③b 20% 실패 칸)
- 재시도 간격 분포 지표는 안 넣음(발송 지연은 e2e 지표에 이미 포함). 필요하면 PR-4 에서
### 배포
- 마이그레이션 없음. worker 교체만. 기본 FIXED 라 동작 차이 = 수집기 저장 실패 시 변화 감지 계속 + 저장 실패 지표 신설(api 는 수집기가 worker 전용이라 영향 없음)
- EXPONENTIAL 켜기 = `JOURNEY_NOTIFICATION_RETRY_POLICY=EXPONENTIAL` + `JOURNEY_NOTIFICATION_CLAIM_TIMEOUT_SECONDS=45`(없으면 부팅 실패, 의도)
### 검증
- `runsome2.sh --tests '*JourneyRetryBackoffTest' '*JourneyNotificationRetryPolicyTest' '*JourneyNotificationPropertiesTest' '*RealtimeSubwayCollectorFeedDecouplingTest' '*JourneyNotificationSloMetricsTest' '*SubwayChangeFeedTest'` → BUILD SUCCESSFUL(신규 4 + 6 + 6 + 2)
- 새 계약 시험: 수열 24→48→60…·지터 범위·시드 고정 재현(`JourneyRetryBackoffTest`), FIXED 는 60초·상한 3·난수 안 씀(`fixedIsUnchanged` 두 곳), 만료 넘으면 expired-before-retry 취소·상한 8 → DEAD·회수 몫 제외·낡은 증서 StaleClaim(`JourneyNotificationRetryPolicyTest`), 부팅 조합 6개(`JourneyNotificationPropertiesTest` PR-3 절), Redis 저장 예외·역 이름 캐시 예외에도 트리거 요청 1회 + 저장 실패 지표(`RealtimeSubwayCollectorFeedDecouplingTest`)
- 1회차 전체: 실패 4 = 슬라이스 IT 4개(`@Import` 에 `JourneyRetryBackoff` 빠짐, 컨텍스트 적재 실패) → 추가해 해결. 2회차: `JourneyEvaluationDedupeIT$Bus` 1건 — 다른 클론 전체 시험이 같은 st-pg 에서 동시에 돌며 due 여정을 섞음(단독 재실행 통과, **기존 무관 = 공유 DB 동시 실행**)
- PR-2(#454) 머지 뒤 origin/main 으로 rebase(노트·PropertiesTest 끝부분 충돌 양쪽 유지, `JourneyNotificationPriorityWiringTest` 생성자에 backoff 추가)
- 최종 전체 `runfull2.sh`(cleanTest test --continue, rebase 뒤): BUILD SUCCESSFUL 4m30s, **3,337 시험 · 실패 0 · 건너뜀 6**

## #451 후속 — 재시도 클램프·회수 순서·기본값 전환 (2026-10-16, fix/relay-retry-clamp-reclaim-order)
### 확정
- 근거 = PR #456 측정(`load/ladder/NOTIFICATION-SLO.md` "처방 뒤 (#451)"). 측정에서 나온 결함 2개 + 권고 기본값을 한 PR 로
- EXPONENTIAL 마지막 재시도 클램프: 정상 다음 시각 ≥ 만료면 `만료 − FCM HTTP 최대 수명(22초)` 로 당긴다. 그 시각이 `지금 + 첫 간격(24초)` 보다 이르면 당기지 않고 기존 `expired-before-retry` 취소. 하한을 첫 간격으로 둔 이유 = 앞 시도가 SDK 안에서 아직 살아 있을 수 있음(부팅 검증 "첫 간격 > HTTP 수명"과 같은 논리). 상한을 만료 − HTTP 수명으로 둔 이유 = 마지막 시도가 끝까지 재시도해도 만료 전에 끝남. 당길 수 있으면 가장 늦은 시각을 쓴다(장애가 끝났을 확률이 가장 큼)
- FIXED 는 클램프 안 함(#451 이전 동작 보존, 롤백 경로가 바뀌면 안 됨)
- 회수(`reclaimStale`)는 `scheduled_at = LEAST(scheduled_at, :now)` — 원래 예정 시각 유지. PROCESSING 행의 scheduled_at 은 집힐 때 이미 지난 값이라 사실상 원래 값 그대로, 회수 즉시 줄 앞에서 다시 집힘. 회수 시점은 `last_requeued_at` 이 따로 남으므로 scheduled_at 덮어쓰기에 기대던 지표·코드 없음(grep 확인)
- 기본값: relay.mode PULL, claim-timeout-seconds 45, retry-policy EXPONENTIAL. claim-order 는 SCHEDULED 유지(측정상 효과 0 — 폭주 알림이 전부 priority 0). Java 필드 기본값과 yaml env 기본값 둘 다 바꿈
- PULL 커넥션 여유 로그 WARN → INFO: 측정(Hikari 20·워커 32)에서 acquire p95 < 1ms·pending 최대 0. 기본값에서 상시 WARN 이면 진짜 경고가 묻힘
### 함정
- 🔴 `@ConfigurationProperties` 클래스를 `@Bean new JourneyNotificationProperties()` 로 만든 시험도 yaml 바인딩을 받는다 → bean 안에서 setRetryPolicy(FIXED) 해도 yaml 기본(EXPONENTIAL)이 덮음. `@TestPropertySource(properties = "journey.notification.retry-policy=FIXED")` 로 고정해야 함(RelayIT·FcmRelayIT)
- 클램프 시험 숫자: 지터 0 수열 24→48→60. "정상 ≥ 만료"이면서 "만료 − 22 ≥ 24" 이려면 만료 ≥ 46. 2번째 시도(48초)로는 만료 46~48 만 해당 → 3번째 시도(60초)·만료 55초로 씀(→ 33초)
### 좌표
- `JourneyNotificationOutboxStateService.retryAt`(markTransientFailure 바로 아래), `JourneyNotificationRepository.reclaimStale`, `JourneyNotificationProperties`(mode·retryPolicy·claimTimeoutSeconds 기본값), `application.yaml` journey.notification(retry-policy·claim-timeout-seconds·relay.mode), `JourneyNotificationRelayLoop.warnIfPoolTooSmall`
### 미결
- 클램프 뒤 ③c'(150초 장애) 재측정 — 42건 잃음이 0 으로 가는지
- 느린 FCM 처리량(PULL 32 ÷ 3.5초 ≈ 9건/초)으로 긴급·주의 SLO 미달 — 다음 구조 변경 후보(비동기 발송)
- `idx_journey_notification_claim_priority` 삭제(SCHEDULED 기본이면 쓰는 쿼리 없음) — 별건 마이그레이션
- 우선순위 매핑을 체크포인트가 아니라 긴급 등급(seenTier) 기준으로 — 별건
### 배포
- 마이그레이션 없음. worker 만 relay 를 돌리지만 설정 빈은 api 도 읽으므로 api·worker 같은 이미지로
- 운영 compose 에 아래 env 가 없으면 배포 즉시 PULL·EXPONENTIAL·45초로 바뀐다. 롤백 = worker env 에 `JOURNEY_NOTIFICATION_RELAY_MODE=BATCH`, `JOURNEY_NOTIFICATION_RETRY_POLICY=FIXED`, `JOURNEY_NOTIFICATION_CLAIM_TIMEOUT_SECONDS=180` 셋을 같이(하나만 되돌리면 부팅 검증에 걸릴 수 있음: FIXED+PULL 은 회수 + 백오프 < 바닥 180 이 필요)
### 검증
- 관련 묶음(`*JourneyNotification*`·`*JourneyRetryBackoff*`·`*Fcm*`·`*Firebase*`·`*AlertFatigue*`·`*JourneyAlertBudget*`·`*TransferRiskNotifier*`·`*AdminJourneyNotification*`·`*LoadTestNotificationSender*`·`*RouteAlertDispatch*`·`*JourneyLateResultIT*`·`*BusAlertOutboxIT*`) 346개 실패 0
- 전체 `./gradlew cleanTest test --continue`(st-pg·st-redis): 3,341개 실패 0·오류 0·건너뜀 6, BUILD SUCCESSFUL 4m 27s
- 새 계약 시험: `JourneyNotificationRetryPolicyTest.exponentialClampsLastRetryBeforeExpiry`·`fixedDoesNotClamp`, `JourneyNotificationRelayIT.reclaimedRowKeepsItsPlaceInLine`, `JourneyNotificationPropertiesTest.defaultsAreMeasuredConfiguration`

### 측정 (같은 날 09:06~10:14, #457 코드 976a1880 jar, `run451.sh`, 앞 #456 칸과 같은 하네스·조건)
- 제때 p95(feed 기준 긴급/주의/여유, 목표 ≤32/≤47/≤137초), relay 몫 p95, 잃음:

| 칸 | #451 처방 전 | #456 처방 뒤(워커 32) | #457 기본값(워커 32) | #457 + 워커 128 |
|---|---|---|---|---|
| 폭주 | 24.0/24.5/39.3 | 20.7/21.6/53.6 | — | 21.4/21.3/37.9, relay 0.2 |
| 느린 FCM 2~5초 | 240/306/311 | 78/76/94 | 68/65/93, relay 51 | **30.0/32.2/44.7 ✅, relay 10.0** |
| 오류 20% | 80/83/114, DEAD 7 | 46/50/50, 잃음 0 | — | 46/50/61, 잃음 0 |
| 장애 150초 | DEAD 713 | 잃음 42 | **잃음 14** (클램프) | — |
| kill -9 + 느린 FCM | 163/303/303 | 61/106/129, relay 92 | 79/70/113, relay 63 | — |

- 한 번만(같은 업무 키 2번+)·만료 뒤 발송: 새 6칸 모두 0. 남은 행 정리 6칸 모두 0
- 워커 128 커넥션: 빠른 FCM 에서 깨어날 때 Hikari pending 순간 최대 6(폭주)·12(오류 20%), acquire 최대 0.35초 — 그러나 커넥션 대기 p95 0.96ms·평가 예정→시작 p95 4.1초·평가 등급 p95 17.3초로 워커 32 와 같음. Postgres CPU 0.64 vs 0.63 코어
- → 기본 pull-workers 128 로 올림(이 커밋)
### 함정 (측정)
- 장애 150초 잃음 14 가 남는 이유: 장애 중 적재된 바닥 수명(180초) 행은 장애가 끝날 때 `만료 − 22초 < 지금 + 24초` 라 당길 자리가 없다. 하한(첫 간격)은 두 번 울림 방지라 줄이지 않는다. 150초는 설계 허용(약 120초) 밖
- 클램프로 살린 행은 만료 직전에 나가므로 장애 150초 칸의 제때 p95 는 오히려 늘어난다(199 → 215초). 잃는 것보다 늦게라도 가는 쪽을 택함
- kill 칸 긴급 p95 는 61 → 79초로 늘었지만(n=132·145) p99·max 는 112·115 → 81·89초로 줄었다. kill 시각에 무엇이 PROCESSING 이었는지가 칸마다 달라 꼬리 모양이 바뀐다. relay 몫 p95 는 92 → 63초로 줄어 회수 순서 수정이 듣는다
- 워커 128 기본값 커밋 뒤 전체 `cleanTest test --continue`: 3,341개 실패 0·오류 0·건너뜀 6, BUILD SUCCESSFUL 4m 21s
## #451 PR-4 relay 내구성 측정 — 처방 전후 알림 SLO (2026-10-16, docs/relay-resilience-results)
### 확정
- 결과 = `load/ladder/NOTIFICATION-SLO.md` "처방 뒤 (#451)" 절. main 3736c200, 06:00~08:57 KST, BEFORE(기본값)·AFTER(PULL + PRIORITY_FIRST + EXPONENTIAL + claim 45초)를 칸마다 번갈아 같은 아침에 측정. ③a 는 PULL 만 칸 추가
- AFTER 설정은 worker 에만 인자로 줌(`PUSH_ARGS` 가 `WORKER_ONLY` 뒤에 붙는 것을 이용): `--journey.notification.relay.mode=PULL --journey.notification.relay.claim-order=PRIORITY_FIRST --journey.notification.retry-policy=EXPONENTIAL --journey.notification.claim-timeout-seconds=45`. api JVM 은 기본값(relay 안 돎)
- Hikari 풀 20(기본) 유지. PULL 시작 WARN("커넥션 여유 2 를 넘는다")은 뜨지만 acquire p95 < 1ms·pending 최대 0 — 워커가 발송 동안 커넥션을 안 쥐어서. 풀 증설 불필요
- 권고: PULL + 45초 기본 전환 / EXPONENTIAL 은 마지막 간격 클램프 수정과 함께 전환 / claim-order 는 SCHEDULED 유지 / `idx_journey_notification_claim_priority` 는 별건 마이그레이션으로 삭제 후보
### 함정
- 🔴 ④a(빠른 FCM) kill -9 는 kill 순간 PROCESSING 0 이면 아무것도 안 잰다 — BEFORE·AFTER 둘 다 그랬다(5초 표본). #446 ④a 의 110행 고착은 타이밍 운. "발송 중에 죽음"을 확실히 하려면 느린 FCM 을 같이 얹는다(④a' = `CHAOS=kill-worker` + 2~5초 지연)
- 🔴 우선순위는 체크포인트로 매겨 빠듯(AT_RISK)·놓침이 모두 0 → 폭주(전부 빠듯)에서 PRIORITY_FIRST = SCHEDULED. 긴급 등급(seenTier)을 먼저 보내는 효과는 이 매핑으로는 안 생긴다
- 🔴 EXPONENTIAL: 다음 간격이 만료를 넘으면 남은 수명이 있어도 바로 `expired-before-retry` 취소(`JourneyNotificationOutboxStateService.markTransientFailure` 의 `nextAttemptAt >= expiresAt`). ③c' 150초 장애에서 바닥 수명(197초) 행 42건이 장애 끝 뒤 32초 남기고 버려짐. 수정안 = 마지막 간격을 min(다음 간격, 만료 − 여유) 로 당기기(이번 PR 에서 구현 안 함)
- EXPONENTIAL 24 + 48 = 72초 > 60초 → 60초 장애에선 고정 60초보다 relay p95 +19초(62.7 → 81.3초). 잃음은 둘 다 0
- 회수가 `scheduled_at = :now` 로 다시 써서(`JourneyNotificationRepository.reclaimStale`) 회수 행이 대기열 맨 뒤로 감 — ④a' AFTER 회수 45.6초인데 접수 85~94초. aging 은 created_at 기준이지만 폭주 행이 전부 priority 0 이라 결국 scheduled_at 순
- 하네스 표본기(`/Users/wa/.claude/jobs/8e8c6a78/tmp/run451.sh`, 저장소 밖)는 worker 재기동 때 카운터가 0 부터 → 최대값으로 읽음
### 좌표
- `JourneyNotificationOutboxStateService.java:364-369`(만료 넘는 재시도 취소), `JourneyNotificationRepository.java:241-250`(reclaimStale 의 scheduled_at = :now)
- 칸 원본: `load/ladder/out/{slo,notifrows,queue,push,events,pgss,cpu,summary}-subway-real-n2000-{b,a}-{storm,slow,err20,outage,outage150,kill,killslow}.*`, `p-slow`(gitignore — 커밋 안 됨)
### 미결
- 위 함정 3개(마지막 간격 클램프·회수 행 줄 순서·우선순위 기준)는 별건 이슈 후보. 마지막 간격 클램프 뒤 ③c' 재측정 필요
- 느린 FCM 에서 긴급·주의 SLO 는 여전히 못 지킴(PULL 32 ÷ 3.5초 ≈ 9건/초) — 워커 수 조정 또는 비동기 발송은 별건
- Redis 장애 칸(④b)은 PR-3 변화 피드 분리 효과를 재지 않음
### 검증
- 사슬 3개: `run451.sh "b-slow:before:slow" "a-slow:after:slow"` / `b-kill a-kill b-storm a-storm b-err20 a-err20 b-outage a-outage b-outage150 a-outage150 p-slow` / `b-killslow a-killslow` (각 `SPLIT=1 MODE=subway STORM_LINES=1001,1002,1075,1005 STORM_AT_S=120 STORM_SECONDS=240 runladder-env.sh 2000 on 10m 20`)
- 15칸 모두 `leftover active_journeys=0 ladder_journeys=0 loadtest_tokens=0`, 칸마다 끝난 뒤 java·프록시 프로세스 0
- 중복(가짜 발송처 같은 행·업무 키·경로 버전당 울림 2번+)·stale-write 모든 칸 0
- 스모크(03:21, 모델 원천 200 여정 3분, AFTER 설정): 부팅 검증 통과·PULL WARN 확인, 남은 0
- 코드 변경 없음(문서·노트만) → 컴파일·시험 생략

## #458 준비 — worker N대 하네스·H1 노트북 확인 (2026-10-16)
### 확정
- worker 2대 H1(노트북, 11:22~12:09 실 API, 여정 2,000 + 폭주): 네 칸 모두 중복 0(행 번호·업무 키·인스턴스 사이)·경로 버전당 울림 2번+ 0(DB·발송처)·잃음 0·만료 뒤 발송 0·리더 2대 이상 표본 0·두 대 7초 안 같이 수집 0. 리더 kill → 다른 대 리더 10s / 다음 수집 17s / 수집 공백 21s. 결과 = `load/ladder/MULTI-WORKER.md`
- 처리량(H2)·병목(H3)은 판정 안 함 — 노트북 CPU 경합(system_cpu_usage 평균 0.7~0.8, 최대 1.0)
- 리더 잠금은 코드 기본값 **false**(`journey.navigation.reeval.leader-lease.enabled`). 끄면 모든 worker 가 "늘 리더" → 2대가 같이 수집·같이 변화 감지. 하네스는 WORKERS>1 이면 자동으로 켬(`LEADER_LEASE` 로 덮기). 운영에서 worker 를 늘릴 땐 이 플래그를 먼저 켜야 함
- 리더 찾기 = worker 별 `journey_reeval_leader` 게이지. Redis 키 값은 인스턴스마다 무작위 UUID 라 값만으로 누가 주인인지 모름 → 표본기가 키 값 앞 8자·PTTL 을 따로 적어 "키 하나·주인 하나"를 남김(앱 코드에 토큰 로그를 넣지 않으려고)
- 중복 합산 = 파일 합산(worker 별 `push-<label>-w<i>.tsv` 를 notification_slo.py 가 합침 + 같은 행 번호가 두 파일에 나오면 인스턴스 사이 중복). Redis 공유 집계를 안 한 이유: 같은 줄 형식을 그대로 쓰고 앱(src/main) 변경이 없으며, 측정 대상인 Redis 에 하네스 쓰기를 섞지 않음. VM 에선 칸 끝에 scp 로 모으면 됨
- Redis 장애 = 기존 `CHAOS=redis-down`(그 worker 만 닫힌 포트로 재기동) 유지, st-redis 재시작 안 함. H1 에선 안 돌림
- 인계 상한 ≈ TTL 10s + 갱신 주기 3.3s + 수집 고정 지연 15s ≈ 28s(kill -9 라 @PreDestroy 해제 없음)
### 함정
- 칸 끝 "java=1" 2번(w2-none, w2-killslow) ← worker 정상 종료(relay 워커 128·발송 중 행)가 3초 넘게 걸림 / 하네스가 이 칸 pid 만 최대 30초 기다렸다 -9(다른 세션 JVM 을 안 건드리게 pgrep 패턴 대신 pid). 고친 뒤 스모크2 java=0
- 재기동 worker 의 카운터가 0 부터 → summarize.py 차분 음수 / 끝 값이 시작보다 작으면 끝 값을 재기동 뒤 몫으로
- 재기동 직후 system_cpu_usage NaN → 표본 평균 nan / summarize.py 가 nan 표본을 뺌
- 리더가 어느 worker 가 될지는 부팅 순서 경쟁이라 칸마다 다름(w2 가 리더였던 칸 있음) → kill-leader 는 번호가 아니라 게이지로 대상을 찾음
- worker 로그 꼬리: 재기동 `-2` 가 worker2 와 헷갈려 `-r` 로 바꿈(`app-<label>-worker2-r.log`)
- 한 JVM 모드(SPLIT=0)도 접수 기록 이름이 `push-<label>-w1.tsv` 로 바뀜(예전 `push-<label>.tsv`)
### 좌표
- `load/ladder/run_subway_ladder.sh`: WORKERS·LEASE·wport/wname(머리), start_worker·wpid·leader_idx(3. 앱), 리더 표본기(4. 측정 시작 뒤), CHAOS 대상(kill-leader·CHAOS_TARGET), 정리(pid 대기 후 -9), 끝에 leader_check.py
- `load/ladder/leader_check.py`(신규), `notification_slo.py`(쉼표 여러 파일·인스턴스 사이 중복), `summarize.py`(-worker* glob·음수 차분·nan)
- 칸 원본: `load/ladder/out/*-subway-real-n2000-{w1-base,w2-none,w2-killleader,w2-killslow}.*`, 스모크 `*-n100-{smoke,smoke2}.*`(gitignore). 사슬 스크립트 `/Users/wa/.claude/jobs/8e8c6a78/tmp/run458.sh`(저장소 밖)
### 미결
- VM 단계: worker 호스트 목록 env + ssh 기동/kill, 접수 기록 scp 수집, DB 기계 CPU(docker stats 대신), Redis 진짜 재시작 장애
- 칸마다 1회만(이슈는 3회 번갈아). VM 에서 3회
- 느린 FCM 칸의 울림 p95 67s 는 기준선(느린 FCM·1대)이 없어 비교 안 함
### 검증
- `zsh -n load/ladder/run_subway_ladder.sh` OK, `python3 -m py_compile leader_check.py notification_slo.py summarize.py` OK
- 사슬: `run458.sh "w1-base:1:none:fast" "w2-none:2:none:fast" "w2-killleader:2:kill-leader:fast" "w2-killslow:2:kill-worker:slow"`(각 `SPLIT=1 MODE=subway LEADER_LEASE=true STORM_LINES=1001,1002,1075,1005 STORM_AT_S=120 STORM_SECONDS=240 runladder-env.sh 2000 on 10m 20`) — 4칸 모두 `leftover active_journeys=0 ladder_journeys=0 loadtest_tokens=0`, 마지막 확인 시 java·프록시 0
- 스모크: `smoke`(여정 100·4분·kill-leader) 리더 인계 8s/18s, `smoke2`(kill-worker CHAOS_TARGET=2, 정리 수정 뒤) `procs java=0 proxy=0`
- src/main 변경 없음 → 컴파일·시험 생략(하네스만)

## 커밋 직전 kill — 늦은 기록 재현 IT (2026-10-16)
### 확정
- 부하 실험의 kill -9 는 옛 발송기(A)를 죽여 "A 가 늦게 기록"하는 장면이 안 생긴다 → 실험의 "중복 0"은 증서 효과의 근거가 못 된다. 래치로 순서를 고정한 `JourneyNotificationLateWriteIT` 로 메움
- 장면: A claim(증서 1) → FCM 접수 직후 기록 전 정지 → 처리 시작 시각을 DB 시계로 회수 기준 너머로 → 회수 → B claim(증서 2) → (B 보내는 중 | B SENT 뒤) A 기록
- 증서가 막는 것 = 늦은 기록이 상태를 덮는 것(B 가 보내는 중인 행을 SENT·PENDING·FAILED 로, 울릴 권리 반납). **발송 중복은 못 막는다** — A·B 둘 다 FCM 접수(시험이 sender.count()==2 로 고정). "중복 발송 0"을 증서 효과로 말하지 말 것
- 재확인~기록 사이 경합(권리 반납 UPDATE 는 실행됐는데 알림 행 기록 0행)은 `getFatigue().isEnabled()` 호출에 한 번 끼어드는 HookedProperties 로 재현. 반납 SQL 은 자기 행을 빼고 세므로 실제로 비운다 → 롤백이 되돌리는 것까지 확인
### 검증
- 새 IT 4/4, 3회 반복 4/4
- 변형 검출(각각 의도한 시험 하나만 깨짐): M1 markSentIfClaimed 증서 조건 삭제 → 늦은 접수 기록 시험 / M2 일시 실패 재확인·SQL 증서 삭제 → 늦은 일시 실패 시험 / M3 영구 실패 기록 0행을 삼킴(롤백 없음) → 경합 롤백 시험 / M4 LeaseKeeper.release 를 증서 무관 remove → 늦은 접수 기록 시험(B 의 heartbeat 대상이 지워짐)
- 전체 `./gradlew cleanTest test --continue`: 3,345 중 실패 0(건너뜀 6), BUILD SUCCESSFUL 4m 32s. src/main 변경 없음(시험만)

## 발송 용량 하네스 (#461 PR-1, 2026-10-16)
### 확정
- 아웃박스 직접 적재(open-loop): 생성기가 벽시계 일정표로 tick(200ms)마다 모자란 만큼 INSERT, 적재 시각은 DB `clock_timestamp()` 로 돌려받아 기록(stdin 에 쓴 시각 ≠ 커밋 시각)
- 운영 적재와 맞춘 값: checkpoint TRANSFER_RISK_AT_RISK, `priority=0`(NotificationPriority.URGENT — 기본값 2 로 두면 claim 순서가 운영과 다름), created_at = `clock_timestamp() at time zone 'Asia/Seoul'`(KST 벽시계 timestamp)
- 지연 = `sent_at − (created_at AT TIME ZONE 'Asia/Seoul')` — created_at 은 timestamp(KST), sent_at 은 timestamptz 라 그냥 빼면 세션 TZ 만큼 어긋남
- 단계 지표는 행 created_at 으로 귀속(앞 단계 잔여가 다음 단계 lag 에 안 섞임). 한계점 = (a) SENT/s < 속도×0.95 이고 대기열 기울기>0, (b) 잃음>0. 32초(끝-끝 긴급 SLO, 감지+보류 포함)는 따로 표시만
- 생성기 `--stop-on-knee`(기본 켬): 단계 끝 보낼 때 된 PENDING 이 max(20, 들어온 양×5%) 넘게 늘면 `#knee` 남기고 멈춤. 단계 120초(사용자 결정: 180→120, 한계점에서 바로 중단)
- worker 인자: 평가기·재평가·지하철 수집·만료·링·재탐색 알림/보드·**피로 정책 off**(켜면 기록에 울릴 권리 잠금이 붙음), relay PULL, `pull-workers`, `DB_POOL_MAX_SIZE`
### 함정
- 생성기 첫 스모크 `uq_journey_notification_delivery` 위반 ← `cross join lateral (select gen_random_uuid())` 가 비상관이라 한 번만 평가됨 / 가드: uuid 를 행 CTE(`picked`) 칼럼으로 생성
- 가짜 발송처 접수 TSV(`loadtest.push.log-path`)는 줄마다 synchronized + 파일 열고 닫기 → 수백 건/초에서 하네스가 병목 / 가드: 기본 끔(`PUSH_LOG=1`), 중복은 `loadtest_push_duplicate_id` 지표
- `loadtest.push.duplicate.business` 는 payload 업무 키(평가 번호·울림)로 셈 → 생성기 payload 엔 없어 판정에 안 씀
- 플랜의 IT 경로 `journey/load` 는 틀림 → 실제 패키지 `application/journey/load`. `SubwayLadderFixture.SNAPSHOT` 을 package-private 로 열어 재사용
### 좌표
- `src/test/java/watoo/grd/nextroute/application/journey/load/RelayCapacitySeedIT.java`(신규, 표지 `LOAD-RELAY`, 토큰 `loadtest-relay-`)
- `load/ladder/relay_load_gen.py`·`run_relay_capacity.sh`·`relay_capacity.py`(신규), README "발송 용량 (#461)" 절
- 사슬 `/Users/wa/.claude/jobs/8e8c6a78/tmp/run461.sh`(저장소 밖, mkdir 잠금 단일 실행), env 래퍼 `runrelay-env.sh`
### 검증
- `./gradlew compileTestJava bootJar` OK, `python3 -m py_compile` 3개 OK, `zsh -n run_relay_capacity.sh` OK
- 시드 왕복: `RELAY_SEED=true RELAY_SESSIONS=50` 심기 → lease 유효·토큰 행 확인 → 실행기 시작 정리로 0
- 스모크 `smoke`(60ms, 10건/초 60초, 워밍업 없음): 적재 600 = SENT 600, 잃음 0, 중복 0, lag p50/p95/p99 0.15/0.47/0.78초, 일정 오차 p95 8ms, leftover 0
- 스모크 `smoke-knee`(2~5초, 워커 8, 1→10→20건/초 60초): 단계 2(10건/초)에서 멈춤(대기열 +459), SENT 2.2건/초 ≈ 8÷3.5초(H1 예측 2.3), 만료 잃음 16, leftover 0
- src/main 변경 없음(시험·하네스만)

## 발송 용량 측정 진행 (#461, 2026-10-16)
### 확정
- 사용자 결정: FCM 정상 가정 → 칸 B·B'(2~5초) 제외, 칸 A 만
### 검증
- A-r1(60ms, 워커 128, 풀 20, 10→800건/초 각 120초): 한계점 없음. 190,800행 전부 SENT, 잃음·중복·회수 0. 800건/초에서 lag p95 2.05초, hikari 대기 평균 9.7ms(pending 최대 63), heartbeat 평균 66ms, PG CPU 3.54코어·JVM 0.70, DB 1,069ms/s(claim 0.45ms·SENT 기록 0.36ms/회 상위). 400→800 에서 PG CPU 3배·DB 시간 2.6배 → DB 쪽이 먼저 닿을 후보
- Ax(계단 3,200건/초까지) 사슬은 r1 워밍업 직후 사용자 요청으로 중단(23:24). 시드 정리·남은 프로세스 0 확인
- Ax 사슬 재시작(23:54) → 3회 완료(00:54). 한계점 r1 1,600 · r2 1,200 · r3 1,200건/초(그 단계 SENT 1,307 · 1,105 · 1,021/s). 3회 합 1,196,400행 전부 SENT, 잃음·중복·회수 0, leftover 0. 생성기는 모든 단계에서 목표 속도 달성(도구 한계 아님)
- 병목 = Hikari 풀 20: 한계점 단계에서만 hikaricp_connections_active 평균 19.9~20.0. 같은 때 PG CPU 4.2~4.5/11코어, JVM <1코어, SQL 실행 합 1.4~1.6초/초. 건당 커넥션 보유 ≈ 20÷1,300 ≈ 15ms 중 SQL 1.4ms → 왕복·트랜잭션 안 앱 처리가 대부분
- claim(SKIP LOCKED) 평균 0.21(400/s) → 0.30(800/s) → 0.88ms(1,200/s, r3). DB 시간 몫 약 30% — 풀 늘리면 다음 후보
### 함정
- 앞선 A-r1 의 800건/초 lag p95 2.05초·PG 3.54코어 vs Ax 0.26~0.40초·2.0~2.95코어 — 같은 조건인데 편차 큼, 원인 미확인. 회차 3번 이상 돌려 범위로 보고할 것
- prom 덤프의 hikaricp_connections_usage_seconds 는 단계별 시계열에 없다(끝 덤프에만) → 단계별 보유 시간은 active 게이지 평균으로 대신 봄
### 결과 문서
- load/ladder/RELAY-CAPACITY.md

## 발송 건당 DB 왕복 줄이기 (#461 후속, 2026-10-17)
### 확정
- 발송 직전 재확인(`loadSendTask`)이 알림 + 여정 행을 JPQL left join 한 문장으로 읽는다(`JourneyNotificationRepository.findWithJourney`). 둘 다 영속 컨텍스트에 올라가 취소·권리 반납 순서는 그대로
- 접수 기록 `markSent(claim, SendTask)` 는 알림 행을 다시 읽지 않는다. 지표 값(채널·체크포인트·payload·만료·created_at)은 적재 뒤 안 바뀌어 재확인 때 읽은 값으로 잰다. 상태 판단은 여전히 증서 조건부 UPDATE
- 옛 `loadTask(claim)`·`markSent(claim)` 은 남김(시험·다른 호출자) — 새 경로에 위임
### 좌표
- JourneyNotificationOutboxStateService `loadSendTask`·`markSent(ClaimedNotification, SendTask)`, JourneyNotificationRelayService `process`·`send`, dto/SendTask
### 검증
- 건당 SQL 5문장 → 3문장(pgss 한계점 단계: 알림 select 1/건, 토큰 select 1/건, SENT UPDATE 1/건)
- 측정 OPT-r1~r3(풀 20·워커 128·60ms, Ax 와 같은 계단): 한계점 3회 모두 1,600건/초(그 단계 SENT 1,223·1,177·1,119/s). 1,200건/초는 3/3 따라잡음(Ax 1/3). 최대 처리량은 Ax(1,021~1,307/s)와 같은 범위 → 왕복 수가 주범은 아님
### 함정
- 한계점 단계 claim 은 초당 약 600회(pull-claim-size 2), 평균 0.2ms(400/s) → 1.1ms(1,600/s). 128 워커가 같은 대기열 머리를 SKIP LOCKED 로 훑는 경합이 다음 후보 → pull-claim-size 8·16 측정
- 풀 40(P40) 회차 중 노트북 정지 2번(Hikari "Thread starvation or clock leap" 3m44s·5m30s) → P40-r1·r2 오염. 측정 사슬은 `caffeinate -ims` 로 잠자기 막고, 요약 전 app 로그에서 "clock leap" 부터 확인할 것
- 측정 사슬이 `cleanTest test --tests *SeedIT` 를 같은 REPO 에서 부르면 직전 테스트 결과 XML 이 지워진다 → 테스트 결과는 바로 복사해 둘 것
- 전체 `./gradlew cleanTest test --continue`(st-pg·st-redis + env, 2026-10-17 16:43): BUILD SUCCESSFUL 6m19s, 481 클래스 3,348 테스트, 실패 0·오류 0·건너뜀 7. 새 시험 = JourneyNotificationSloMetricsTest#markSentWithTaskDoesNotReread, JourneyNotificationRelayIT#staleSendTaskAfterReclaimIsDropped

## #464 발송 장애 주입: heartbeat 회수와 fencing token 끔/켬 (2026-10-17)
### 확정
- 증서 끔 = 테스트 전용 `journey.notification.relay.loadtest-unfenced`(기본 false, sender≠loadtest 면 부팅 거부). 기록 때 지금 DB 시도 번호를 증서로 쓴다 → #451 이전("어느 시도의 기록인지 안 봄") 재현. 상태 조건(PROCESSING)은 남겨서 이전 코드(markSent 는 상태도 안 봄)보다 보수적 → 끔 칸 피해 건수는 하한
- 회수 기준 180초 칸은 코드 우회 없이 `min-ttl-seconds=600` 으로 부팅 검사(회수 기준 + 첫 재시도 < 유효시간 바닥) 통과. 적재기가 expires_at 을 직접 쓰므로 바닥 설정은 검사 말고 안 쓰인다
- heartbeat 스레드는 회수 기준과 무관하게 늘 돈다 → "180 대 45" 칸 차이로 heartbeat 의 DB 대가를 잴 수 없다. 대가는 heartbeat 타이머와 pg_stat_statements 의 heartbeat UPDATE 몫으로 직접 잰다
- 회수는 `scheduled_at = LEAST(scheduled_at, now)` 로 원래 순서를 지킨다(976a1880, 10-16). NOTIFICATION-SLO ④a' 의 "재접수 85~94초(대기열 뒤로)" 는 그 이전 값
### 함정
- 🔴 같은 st-pg 를 다른 세션의 용량 실험(run_relay_capacity.sh, 17:38~, 포트 8081, 표지 LOAD-RELAY)이 쓰는 중에 스모크를 돌려 서로의 여정을 지움(내 적재기 FK 오류, 행 24만 섞임). 그 세션의 17:38 회차는 오염 가능 ← 같은 표지·같은 DB·시작/끝 정리 / 가드: 별도 DB `nr464`(mydatabase 스키마 + flyway 이력 복사), 포트 8091·8092, mydatabase 면 실행 거부, 여정은 한 번만 심고 회차마다 알림 행만 지움, pg_stat_statements_reset 은 자기 DB 만
- pg_stat_statements_reset() 인자 없이 부르면 서버 전체를 지운다 → 같은 서버의 다른 실험 단계 통계가 사라진다
### 좌표
- 끔 스위치: JourneyNotificationOutboxStateService.writeToken, JourneyNotificationRepository.findAttemptCount, JourneyNotificationMetrics.LOADTEST_UNFENCED_LATE_WRITE
- 하네스: load/ladder/run_relay_fault.sh, relay_fault.py (스크래치 래퍼 run464-env.sh 가 env 와 POSTGRES_DB=nr464 를 준다)
### 검증
- `./gradlew test --tests '*JourneyNotificationLateWriteIT' --tests '*JourneyNotificationPropertiesTest' --tests '*JourneyNotificationRelayIT'` → 5/0, 26/0, 22/0 (늦은 기록 IT 에 끔 대조군 1개 추가: 같은 장면에서 PENDING 으로 되돌아감)
- 스모크(별도 DB): kill 10건/초 90초 → 적재 900 = SENT 900, 잃음 0, A 가 든 23건 → B 가 45.8초에 26건 회수, 재접수 p50 50.3초

#### #464 보완: 늦은 실패 기록 → 추가 발송 행 단위 추적 (2026-10-17)
- 확정: "2번 접수된 행 수" 끔/켬 비교는 지표로 못 쓴다 — fenceON-r1 105 > fenceOFF-r1 80. A 가 정지 전에 이미 보낸 행을 B 가 다시 보내도 2번이 남아 최소 한 번 보장 몫과 섞인다. 접수 순서 BB(되돌림의 모양)만 끔 10 / 켬 0
- 가드: 끔 모드 늦은 기록 통과 시 WARN 에 id·op·claim·current 를 남김(writeToken). 켬 쪽은 기존 INFO "늦은 기록 버림" 을 RelayService=INFO 로 띄워 남김. 분석=load/ladder/relay_fault_trace.py(늦은 transient 뒤 같은 id 접수 = 추가 발송)
- 함정: 돌고 있는 zsh 하네스 파일을 고치면 실행 중 회차가 깨질 수 있어, 하네스 수정·bootJar 재빌드는 본 사슬 잠금이 풀린 뒤 run464-trace.sh 가 한다
- 검증(2026-10-17 20:42): `./gradlew cleanTest test --tests "*JourneyNotificationLateWriteIT" --tests "*JourneyNotificationPropertiesTest" --tests "*JourneyNotificationRelayIT"` → 5/0, 26/0, 22/0 BUILD SUCCESSFUL. 본 측정 12회 + 보완 1쌍 결과=load/ladder/RELAY-FAULT.md
- 함정: relay_fault_trace.py 첫판은 "늦은 기록 뒤 접수"를 추가 발송으로 셌다 → 그 시점에 발송 중이던 B 의 정상 발송까지 잡힘. 행별 접수 −1 로 고침(A 시도는 실패라 접수 없음). 정규식이 통과·버림 두 줄을 같이 잡던 것도 분리

## PR-G1 OTP GTFS 지하철 보정 + 시간표 기간 연장 (2026-10-21)
### 확정
- 시간표 만료의 원인 두 겹: ① calendar.txt `B1` 20260729..20261130 = 09-29 전국 피드를 만들 때 `prepare_gtfs.py --calendar-center 20260929 --calendar-margin-days 62` 창(명령 미기록, 날짜로 역산). `select_calendar` 는 원본 기간과 교집합이라 창을 뒤로 못 민다 → `runner/extend_calendar.py`(end_date 만 늘림) ② OTP `build-config.json` `transitServiceStart/End` = `-P1D`/`P2M`(빌드일 기준). calendar 를 03-31 로 늘려도 그래프는 빌드일+2개월에서 소리 없이 끝난다 → extend_calendar 가 build-config 와 대조해 실패시킴
- 운행일 1일 = 힙 약 3.5MB: OTP 는 시작 때 운행일마다 패턴별 `TripPatternForDate` 를 만든다(`RaptorTransitDataMapper.mapTripPatterns`). 09-30 그래프(63일) 로컬 적재 히스토그램: TripPatternForDate 1,906,128개(=63×30,256) 76MB + TripTimes[] 116MB + FrequencyEntry[] 31MB
- VPS: 호스트 7.9GB 중 available 407MB, swap 1.1GB 사용, OTP 컨테이너 3.98/4.39GiB(Xmx3500m) → 힙을 못 늘린다. 그래서 창 = 기존 P2M 그대로(빌드일 10-21 → 10-20..12-21, 63일 = 09-30 운영 그래프와 같은 길이, 지금 운영 43일보다 +70MB). 03-31(163일)은 +420MB 라 기각
- 보정 연산 id 는 zip 원본 id(접두 없음). OTP 는 `1:` 피드 접두(`1:RR_ACC1_S-1-01-4D_Ord036`, 패턴 `1:RR_ACC1_S-1-01-4D::03`). 설정에 `1:` 가 있으면 실패
- 덕계 끼우기는 방향마다 따로(하행 덕정→덕계→양주, 상행 양주→덕계→덕정). 시각은 같은 노선에서 앞 역을 가장 가까운 시각에 떠나는 완행(덕계 정차)에서 가져온다: 하행 +180 도착·30 정차·뒤 +60, 상행 +270·30·+60. 설정 `expect` 로 고정해 시간표가 다르면 실패. shape_dist 는 그 trip 의 shape 에 역 좌표를 투영(pfaedle 값과 약 15m 차)
- K5851(Ord069) 은 도심 다음 팔당을 통과하는 급행이라 "자르기"만으론 안 됨 → 팔당 행을 새로 넣고 마지막 역으로(승차 불가·하차 가능). 편성 식별이 전제라 실시간 확인 전까지 `enabled: false`
### 함정
- 화전 VEX 출구 이름은 "1번 출구"·"한국공항대역 2번출구"(OSM 라벨, 오타 포함)라 접두 "화전" 이 없어 안 바뀐다 → stops 변경 9행(당고개 7 + 화전 2). PLAN 의 "stops 7행" 은 당고개만 센 값
- `--skip-match` 단독은 SHAPED_ZIP = pfaedle zip 이라 4단계가 롤백 원천을 덮어쓴다. `--from-zip` 은 입력 이름 + 접미사로만 쓴다(같은 이름이면 거부)
- K5851 실시간 대조(2026-10-21 18:53~19:50, VPS `realtime:subway:snapshot` 60초 폴링, 읽기만): 5851 = 경의중앙 하행 급행 팔당행, 서빙고·한남·응봉·중랑·망우·양원·양정 통과(Ord069 와 같은 패턴). 그러나 시각이 Ord069 보다 16~23분 이르다(용산 19:06:51 vs 19:24, 청량리 19:27 vs 19:44, 덕소 19:49 vs 20:13). KTDB 중 시각이 맞는 건 Ord067(문산 17:54 완행 팔당행, -7~+4분). 같은 때 급행 5707 용문행이 팔당 19:49 → **Ord069 자르기는 끔(`enabled: false`)**. 실제 고칠 것은 "Ord067 을 용산 동쪽 급행 패턴으로" 일 가능성 — 사람 확인 뒤 별건
### 미결
- K5851: Ord067 급행화(retemplate 와 비슷하나 서쪽은 완행, 동쪽만 급행)로 바꿀지, KTDB 시각 차(저녁 경의중앙 15~20분)를 어떻게 볼지 사용자 결정
- 화전 VEX "한국공항대역 2번출구" 는 OSM 라벨 오타. 보정 범위 밖(출구 CSV 쪽)
- 시간표 창을 03-31 까지 늘리려면 OTP 힙(+약 420MB)을 VPS 에 확보해야 함
### 검증
- `cd tools/transit-routing-benchmark && python3 -m unittest discover -s runner -p 'test_*.py'` → 95/0 (신규: test_apply_subway_corrections 22, test_extend_calendar 10)
- 운영 zip(0d491355…) 에 적용: stops 9행·trips 15행(shape_id)·stop_times 30 trip(861→951행), 추월 쌍 41 검사 0, trip 320,594 그대로. 출력에 다시 적용 → 전부 alreadyApplied, 바이트 동일(sha 2f860e09…). 경인 15편 종착 +300초(Ord076 +330)
- 풀린 zip 비교(운영 zip ↔ 새 zip): calendar 1행, stops 9행, trips 15행, stop_times 30 trip, shapes·routes·transfers·agency·attributions 동일
- 최종 빌드(설정 d419b474…, apply 37a92e85…, extend 547cf4d0…): graphVersion `national-nojeju-202503-cal20260729_20261221-otp278-shaped-gbis-alllines-busrt-subwayfix-ge58b47ba1c66`, graph.obj sha a9afeb64… 920,906,094 B, shaped zip sha b8c675f2…, coverage-index sha 1f534fdc…, bundleHash 18f9952d…(`verify_release_bundle.py` OK). OTP 15m16s, |Stops| 219,766, |Patterns| 30,246(-2: 11역 특급 패턴 둘)
- 로컬 OTP `--load -Xmx3500m`: full GC 뒤 힙 2.64GiB/3.42GiB, RSS 3.31GiB, TripPatternForDate 1,905,498(=63×30,246). serviceTimeRange 10-20..12-22 00:00
- GraphQL(운영 OTP 같은 질의 대비, 2026-10-22 08:30): §5 코퍼스 12 + 버스만 5 = 17/17 동일. 4D·4U 11역 패턴 0, 1D·1U 덕계 없는 급행 패턴 0, 불암산·한국항공대 조회됨. 대방→동인천 09:24 Ord036 09:28(운영 Ord037 09:34), 덕계→청량리 07:05 Ord024 38분(운영 45분), 12-01·12-21 지하철 경로 나옴·12-22 도보만
### 배포
- 그래프만(앱 변경 없음). 순서·명령은 PR 본문. 운행일 43→63일이라 OTP 힙 약 +70MB — 배포 뒤 `docker stats`·GC 로그 확인. **다음 만료 2026-12-21**: 12월 초 `--from-zip` 재빌드
## subway-express PR-S1 카탈로그·분류기·정차 패턴 해석기 (2026-10-21)
### 확정
- 카탈로그 12계통 `src/main/resources/subway/express-catalog.json`. stops 순서는 서비스별 `listedDirection` — 9호선만 상행(김포공항→중앙보훈병원이 도착 API 상행, 하행 행선지 = 개화·김포공항), 나머지 하행
- 1·4호선 match 는 `tools/subway-express/fetch_trainnos.py`(시간표 API 124역·상하행·평일/토/휴일) 실측: 경인 10xx·11xx·12xx 블록 깨끗(1001–1184, 1251–1265) ~~+ 14xx(1401–1416 용산↔구로 '구로 급행', 통과역이 없어 도구가 못 잡음 → 실시간·시간표 급행 표시 근거로 경인에 넣음)~~ 취소: 아래 보완 — 일반으로 결정, A 19xx − {1902,1904,1945}, B {1902,1904,1945}, 경원 16xx(1601–1615), 4호선 44xx(4401–4408). A 금천구청·의왕 13편은 PLAN 실측과 일치
- 번호 권위(`trainNoAuthoritative`) = 4호선 + 1호선 네 서비스. 분류기 규칙 ③ 과 ④ 사이에 '카탈로그 번호 권위 → EXPRESS' 단계 추가(PLAN 규칙에 없음). 근거: 4호선 급행은 위치 API directAt 0·시간표 EXPRESS_YN G, 1호선은 도착 API trainType 이 행마다 다름(운영 스냅숏 531편 중 13편 혼재 — 1932 가 종로3가 행에서 '일반', 먼 예측 행도 '일반')
- 수인분당 두 서비스는 번호(63xx)로 못 가름 → `within`(오이도~인천 완행 14역)에 현재 역(모르면 행선지)이 있으면 수인, 없으면 분당, 둘 다 모르면 답 안 함
- 해석 실패는 empty: 서비스 0/2+개, 각역 구간 못 펼침(OTP 패턴 캐시 없음), 행선지가 서지 않는 역. 열차별 예외 정차는 번호를 모르면 뺀다
- 번호 모양(실측): 시간표 `K1056`, 도착·위치 `1056`, 1호선·GTX-A 선행 0 `0660`·`0067`, 공항 `A1031` → 비교용은 K·선행 0 제거, A 유지. 저장 identity 는 원문
- 새 빈 3개는 등록만, 요청 경로에서 안 부름(동작 변경 없음)
### 함정
- `SubwayDirectionNormalizer.fromUpDownLine` 은 이미 한글 라벨인 입력도 9호선·공항철도에서 뒤집는다 ← 라벨을 위치 API 의미로 읽음 / 가드: `SubwayTrainIdentity.direction` 은 라벨 그대로, `0`/`1` 만 넘김(`SubwayTrainIdentityTest#labelIsNotInvertedForInvertedLines`). 첫 시험에서 9호선·공항 표본 5건이 반대 방향으로 나와 발견
- `Set.of(...).contains(null)` 은 NPE — lineId null 로 `fromUpDownLine` 부르면 터짐. identity 는 lineId null 이면 숫자 방향을 null 로
- 시간표 API 1호선 통과 행 = ARRIVETIME 00:00:00 + LEFTTIME 통과 시각(둘 다 0 아님). 시발역도 ARRIVETIME 0 → ORIGINSTATION 으로 가름. 4호선 급행·경부 B급행(구로·신도림·가산 등)은 통과역 시간표에 행 자체가 없음
- B급행 상행 1902·1904 노량진 = 도착 시각만(LEFTTIME 0, 종착 아님) → 도구는 '정차 불분명'으로 따로 적음
- `DestinationNormalizer` 가 끝 '행' 을 떼서 '지행' → '지'. 양쪽 같은 정규화라 매칭은 맞음 — 정규화 없이 이름을 비교하면 틀림
- fixture OTP 1호선 패턴에 덕계가 이미 있다(PLAN G1 의 '덕계 삽입'은 운영 graph 대상) — 카탈로그 부분수열 시험은 예외 없이 통과
### 미결
- B급행 상행 노량진 정차 여부(시간표 도착 시각만) — 녹화로 확인. 지금은 PLAN 대로 미정차
- ~~14xx '구로 급행'을 급행 배지로 보일지(조사 아티팩트는 일반 취급 제안) — S3 전에 결정~~ 취소: 일반으로 결정(아래 보완)
- 1063 25xx·57xx·58xx 는 도구 대상 아님(실시간 표시 일관, 번호 권위 없음)
### 좌표
- `SubwayExpressCatalog.resolve`·`pattern`·`isTrainNoAuthoritativeExpress`, `SubwayTrainKindClassifier.decide`, `SubwayLineOrder.allStopPath`, `SubwayStopPatternResolver.resolve`·`trim`, `SubwayTrainIdentity.direction`
### 검증
- `./gradlew compileJava compileTestJava` 통과(경고는 기존)
- 새 시험 `./gradlew test --tests '*SubwayExpressCatalogTest' --tests '*SubwayTrainKindClassifierTest' --tests '*SubwayTrainIdentityTest' --tests '*SubwayStopPatternResolverTest' --tests '*SubwayLineOrderTest'` → 57/0, 41/0, 61/0, 15/0, 11/0
- `./gradlew test --tests '*Test' --continue` → 394 클래스 2,908 테스트, 실패 0·오류 0·건너뜀 1
- `./gradlew test --tests '*IT' --continue`(로컬 env db·auth·api, POSTGRES_HOST/REDIS_HOST=localhost, Docker) → 94 클래스 672 테스트, 실패 0·오류 0·건너뜀 7, 8m31s. 새 빈 3개가 컨텍스트에 붙어도 부팅·기존 IT 무변화

#### subway-express PR-S1 보완: 14xx '구로 급행' = 일반 (2026-10-21)
- 확정(코디네이터 결정): 1호선 1401–1416 용산↔구로 '구로 급행'은 급행 선로만 쓰고 모든 역(용산 노량진 대방 신길 영등포 신도림 구로)에 서므로 NORMAL. 급행 배지 없음, 급행 서비스 아님. 조사 아티팩트 판단과 같음
- 확정: 카탈로그에 서비스가 아닌 최상위 `allStopTrains`(lineId + 번호 규칙)를 둔다. 경인 match 에서 14xx 를 뺐고(번호 권위도 같이 빠짐) 분류기는 ITX 다음·'급행' 앞에서 `isAllStopTrain` → NORMAL(실시간 trainType '급행'·directAt 1 무시). 서비스는 그대로 12개
- 검증: `./gradlew test --tests '*SubwayExpressCatalogTest' --tests '*SubwayTrainKindClassifierTest' --tests '*SubwayTrainIdentityTest' --tests '*SubwayStopPatternResolverTest' --tests '*SubwayLineOrderTest'` → 58/0, 42/0, 61/0, 15/0, 11/0. `./gradlew test --tests '*Test' --continue` → 394 클래스 2,910 테스트, 실패 0·오류 0·건너뜀 1. IT 는 빈 구성 변화 없어 재실행 안 함(직전 94/672/실패 0)

## subway-express PR-S3 실시간 표시 — 열차 종류·정차·추적 가능 (2026-10-21, feat/subway-express-realtime)
### 확정
- 종류는 **열차 단위**: `SubwayTrainKindClassifier.classifyTrain(lineId, 원문 trainNo, sightings)` — 근거마다 S1 단계로 판정 후 DIRECT > ITX > EXPRESS > NORMAL > UNKNOWN 중 가장 앞선 것. 근거 0개면 번호만. 근거 = 같은 snapshot 의 그 (노선, 원문 번호) 모든 역 행 trainType(`SubwayRealtimeArrivalReader.Arrival.trainTypes`) + 위치 기록(enum+원문 directAt) + 출발 기록 1건. 방향은 키에 넣지 않음(지시대로 (lineId, raw trainNo))
- 운영 스냅숏 재실측(2026-10-21 20:21, 3,067행·606편): 행마다 '일반'/'급행' 섞인 열차 13편 = 1호선 11xx·19xx 12편 + 4호선 4403. 전부 번호 권위 노선이라 S1 행 단위로도 이미 급행 — 열차 단위 규칙은 번호 권위 없는 노선(9·수인분당·경의중앙·경춘)의 같은 현상 대비. 반대(일반 열차의 '급행' 행)는 0건. fixture `src/test/resources/subway/express/realtime-mixed-train-types.json`
- 실측: trainType 은 모든 행에 있음(null 0). 급행 열차는 **지나치는 역에도 행이 있다**(4403 남태령·선바위 99, 수인분당 6313 오리·보정, ITX 2032 금곡 4) → 도착판·열차 고르기에 통과 열차가 실제로 나온다 → `stopsHere=false`/`TRAIN_SKIPS_STATION` 가 실제로 쓰인다
- `SubwayTrainKindJudge`(신규, 열차 고르기·도착판·하차역 고르기 공용): NORMAL → 추적 가능·탑승 정차 true·하차 null(일반 열차 종착 범위는 S3 범위 밖, 예전 동작) / EXPRESS → S1 resolver(현재 역 = 탑승역) → 탑승·하차 정차(종착 이후 false) → false 하나라도 있으면 SKIPS_STATION(플래그보다 먼저), 해석 실패·하차역 모름·플래그 꺼짐 → NOT_TRACKABLE / ITX·DIRECT → NOT_TRACKABLE / UNKNOWN → 일반만 다니는 노선(카탈로그 서비스 없음, 1067 제외)이면 추적 가능, 아니면 NOT_TRACKABLE
- UNKNOWN 처리는 PLAN 식(`trackable = NORMAL or ...`)보다 넓다: 2호선 등에서 원천이 trainType 을 비우면 예전처럼 고를 수 있게 함(급행이 될 수 없는 노선). PLAN 의 select 422 목록에도 UNKNOWN 이 없어서 후보 trackable 과 select 를 같은 규칙으로 맞춤
- 플래그 `subway.express.tracking.enabled`(env `SUBWAY_EXPRESS_TRACKING_ENABLED`, 기본 false). 꺼짐 = 급행은 후보 trackable=false, 고르면 422 TRAIN_NOT_TRACKABLE. 사용자 영향: 지금까지 급행을 고르면 일반처럼(지나치는 역을 정차로) 추적됐는데, 배포 후엔 급행 선택이 막힌다(구버전 앱은 일반 오류로 보임). PLAN §2 배포 순서·리스크 3 과 일치
- 하차역 = 계획 역 체인 마지막 canonicalKey(`JourneySubwayStationChainReader` + `SubwayRingStationResolver`, 링과 같은 체인). 급행으로 해석된 후보가 있을 때만 한 번 읽음(memoize)
- 후보 `express` 는 이제 `trainKind == EXPRESS`(특급 포함, 직통·14xx 제외). `kind`(UPCOMING/DEPARTED) 는 그대로
- 떠난 열차 후보: 막 떠난 열차는 snapshot 행의 destination·trainType, 출발 기록은 ARRIVAL 원천 destinationName·trainType, POSITION 원천은 destination null(종착 id 만)·trainType 은 directAt 를 옮긴 값(9 → "ITX"). `Departure.trainTypeLabel()` 로 도착판과 공용
- `directAtRaw`: `SubwayPositionInfo`·`SubwayTrainObservation`·`SubwayTrainEvent`·`Departure` 끝에 추가(옛 arity 생성자 유지). Redis 직전 위치는 7번째 칸(옛 reader 는 `length<6` 만 봐서 그대로 읽음), 출발·도착 줄은 JSON 칸 `directAtRaw`(Spring 기본 ObjectMapper 가 모르는 칸 무시). `SubwayExpressType` 값 공간 무변경
- 하차역 고르기: 열차 정차는 `SubwayStationsAheadQueryService`(신규 `GetSubwayStationsAheadUseCase` 구현)가 기존 계산 결과 위에 붙임. 열차 근거 = snapshot `trainRows` + 위치 `lastSeen`(운행일=지금) + 요청 destination. 실패하면 열차 없이 목록만
- 구간 시간 표본(`SubwaySegmentTimeRecorder`): 회차의 그 열차 모든 행으로 열차 단위 판정 → `actsAsNormal`(NORMAL 또는 일반만 다니는 노선의 UNKNOWN)만 남김. 14xx 구로 급행(모든 역 정차, NORMAL)은 남김
### 함정
- `SubwayStationsAheadService` 에 심판을 넣으면 빈 순환: judge → resolver → `SubwayLineOrder` → `SubwayStationsAheadService` ← 그래서 use case 구현을 새 `SubwayStationsAheadQueryService` 로 옮기고 기존 빈은 `GetSubwayLineStripUseCase` 만 구현
- 컨트롤러가 4인자 `getStationsAhead` 를 부르므로 3인자(default 메서드)로 stub 한 MockBean 시험은 null 을 받는다 ← 시험을 4인자 stub 으로 바꿈
- IT DB 는 역 마스터가 비어 카탈로그 서비스가 전부 꺼진다(S1 `resolveAll` 이 이름→id 실패 서비스를 끔) → 번호 권위(4호선 44xx)도 꺼져 NORMAL 로 분류된다. 운영은 역 마스터가 있어 해당 없음. 단 `SubwayLineStationIndex.all`·카탈로그 `state` 가 첫 호출 결과를 영구 캐시하므로 역 마스터가 빈 채로 첫 요청이 오면 재시작 전까지 급행 해석이 꺼진다(S1 설계, S3 는 그 위에서 '추적 불가'로 안전하게 실패. 다만 4호선 급행은 NORMAL 로 오판 가능 — 미결로 남김)
- IT 에서 급행 정차 해석이 필요한 경우 `SubwayStopPatternResolver` 만 MockBean(역 마스터 없이)
### 좌표
- `SubwayTrainKindClassifier.classifyTrain`·`onlyNormalTrains`·`actsAsNormal`, `SubwayTrainKindJudge.judge`, `SubwayRealtimeArrivalReader.trainTypesByTrain`·`justDeparted`·`trainRows`, `SubwayTrainSelectionService.rejectUntrackable`·`stops`·`alightStationId`, `SubwayStationArrivalQueryService.kindOf`, `SubwayStationsAheadQueryService.withTrain`, `RedisSubwayTrainLogAdapter.serialize/parseObservation`·`DepartureRow`·`ArrivalRow`, `SubwayDepartureLookup.Departure.trainTypeLabel`
### 미결
- ~~4호선 급행이 번호 권위에만 기대는데, 카탈로그가 꺼지면(역 마스터 적재 전 첫 요청) NORMAL 로 추적된다. S4 전에 카탈로그 상태 지표 또는 지연 재시도 검토~~ 취소: 같은 PR 보완 커밋에서 해결(아래 "PR-S3 보완")
- `subway.express.unresolved` 지표는 PLAN 대로 S4(지금은 info 로그 `추적 불가 열차` + `subway.selection{result=not-trackable|skips-station}`)
### 배포
- 마이그레이션 없음. 플래그 `SUBWAY_EXPRESS_TRACKING_ENABLED` 기본 false — compose 에 넣지 않으면 꺼진 채로 나간다(의도). S4 녹화 검증 뒤 켠다
- 배포 직후부터 급행·ITX·직통 선택이 422(TRAIN_NOT_TRACKABLE / TRAIN_SKIPS_STATION). 구버전 앱은 일반 오류로 본다
### 검증
- `./gradlew compileJava compileTestJava` 통과(경고는 기존)
- 대상 시험(분류기·심판·선택·도착판·하차역 고르기·리더·기록기·위치 어댑터·추적기·Redis 호환·컨트롤러 둘) 전부 통과: Judge 10/0, AheadQuery 7/0, Compat 4/0, Classifier 48/0, Selection 29/0, StationArrival 27/0, Reader 14/0, Recorder 5/0, Position 6/0, Tracker 22/0, SelectionController 8/0, StationController 7/0
- `./gradlew test --tests '*Test' --continue` → 397 클래스 2,958 시험, 실패 0·오류 0·건너뜀 1 (S1 직후 394/2,910)
- `./gradlew test --tests '*IT' --continue`(로컬 env db·auth·api, POSTGRES_HOST/REDIS_HOST=localhost, Docker) → 95 클래스 676 시험, 실패 0·오류 0·건너뜀 7, 3m39s. `SubwayTrainSelectionIT` 12/0(플래그 기본 false, 후보 종류·정차 칸, 422 두 종·고정 행 0)

#### subway-express PR-S3 보완: 역 마스터 적재 전 카탈로그 영구 꺼짐 해결 (2026-10-21)
- 확정: 카탈로그 `resolveAll` 은 노선 역 목록이 **비면 보류**(`State.pendingLines`, 끄지 않음·경고 한 번), 역 목록이 있는데 이름이 없으면 예전처럼 영구히 끈다. 보류가 있으면 `RETRY_INTERVAL`(30초)마다 한 호출만 잠금 안에서 다시 잇고 나머지는 지금 상태로 바로 답한다. 완성 뒤에는 volatile 읽기 하나(다시 잇지 않음). `retryAtNanos` 를 `state` 보다 먼저 써서 새 상태를 본 스레드가 새 재시도 시각도 본다
- 확정: 번호 규칙(`isTrainNoAuthoritativeExpress`·`isAllStopTrain`)과 새 `hasServices`(분류기 `onlyNormalTrains`)는 역 id 가 필요 없어 **파일 정의**를 본다 — 적재 전에도, 이름 오류로 꺼진 서비스여도 4호선 44xx 는 EXPRESS(해석 실패 → 추적 불가로 안전). 예전엔 resolved 서비스만 봐서 꺼진 서비스의 열차가 NORMAL 로 추적될 수 있었다
- 확정: `SubwayLineStationIndex` 는 빈 역 마스터를 캐시하지 않는다(카탈로그 재시도의 전제 — 안 고치면 인덱스가 빈 목록을 영구히 돌려준다). 빈 동안은 호출마다 `findAll` 이지만 빈 표라 싸다. `stationId()` 의 노선별 표도 빈 표는 남기지 않는다
- 함정: 노선 하나가 역 마스터에 끝내 없으면(카탈로그 lineId 오타 등) 30초마다 재시도가 영원히 돈다(경고는 첫 번만, 이후 debug). 비용은 노선별 빈 조회뿐
- 검증: `SubwayExpressCatalogReadinessTest` 5/0(① 빈 마스터 첫 호출 → 보류·4401 은 이미 EXPRESS → 적재 뒤 12서비스·4401 → 1004-ansan 해석 ② 이름 없는 서비스만 영구히 끔 ③ 완성 뒤 역 목록 재조회 0 ④ 재시도 간격 안 재조회 0 ⑤ 16스레드 동시 첫 호출 → 노선별 1회), `SubwayLineStationIndexTest` 3/0, 카탈로그·분류기·심판·해석기·선택·도착판·하차역·기록기 시험 통과. `./gradlew test --tests '*Test' --continue` → 2,964 시험, 실패 0·오류 0·건너뜀 1. IT 는 빈 구성 변화 없음(생성자 시그니처 동일)이라 재실행 안 함(직전 95/676/실패 0)

#### subway-express PR-S3 보완: origin/main(#490·#492) 병합 (2026-10-21)
- 충돌: `SubwayTrainCandidate`·`SubwayTrainSelectionService`·그 단위 시험·컨트롤러 시험. 해소: #492 의 `stationsAway`·`arrivalCode` 를 `kind` 바로 뒤(main 순서 그대로)에 두고 S3 칸 6개를 그 뒤에 붙임. `toCandidate` 는 거리(#489)와 열차 단위 판정을 둘 다, 떠난 열차는 거리 칸 null. 구버전 응답 fixture 에 거리만 아는 열차 한 건 추가
- #490(`REVERSED_LABEL_ROUTES`·`realtimeLabelFrom`)은 검색·단독 추적 wayCode 를 도착 API 표기로 맞춘다 — 9호선 상행 = 중앙보훈병원 방면. 카탈로그 `listedDirection`·`SubwayTrainIdentity.direction`(라벨 통과)과 같은 약속이라 S3 코드 수정 없음. 선택 서비스가 `fromWayCode` 로 얻는 방향이 9호선에서 이제 맞게 나온다. `fromUpDownLine` 은 #490 이 건드리지 않음
- 검증: 대상 시험(선택 31/0, 컨트롤러 8/0, 방향 정규화 19/0, 심판·하차역·카탈로그·준비·identity·도착판) 통과. `./gradlew test --tests '*Test' --continue` → 2,969 시험, 실패 0·오류 0·건너뜀 1. `./gradlew test --tests '*IT' --continue`(로컬 env) → 95 클래스 676 시험, 실패 0·오류 0·건너뜀 7, 4m12s

## subway-express PR-S2 경로 검색 급행 표시·급행 끄기·여정 단계(V71) (2026-10-21, feat/subway-express-route)
### 확정
- 판정 한 곳 = `RailServiceClassifier.annotate`(OtpRoutingAdapter.searchOnce, 본·추가·재탐색 검색 공통). 매퍼는 `sourceRouteLongName`·`patternCode` 만 담고 판정 안 함(trainKind null). 단독 추적만 `classify` 직접
- 규칙: 버스·도보 null → ITX(route `1:RR_ACC4_NATZ200_U/D`·이름 ITX) → 이름에 '직통' DIRECT(안전장치) → 카탈로그 서비스 없는 노선 NORMAL(2·3·5호선·공항철도·간선 철도) → **구간 기준**: 승·하차 사이 완행 경로(`allStopPathEitherDirection`)에 계획 정차열에 없는 역이 하나라도 있으면 EXPRESS, 없으면 NORMAL → 완행 경로 모르면 longName '급행' 이면 EXPRESS, 아니면 NORMAL
  - PLAN 규칙 1(노선 이름 급행 → EXPRESS)을 구간 기준으로 바꿈: OTP 가 1호선 14xx '구로 급행'(용산~구로 모든 역)을 `서울1호선(용산-동인천급행)` 7역 패턴에 넣어서(S1 발견). 9호선 급행 노선은 fixture 패턴 둘(16역·12역) 다 급행 정차만이라 이름 기준과 결과가 같고, 다른 점은 붙은 두 정차역 구간(봉은사→종합운동장)이 NORMAL 이 되는 것뿐
- 노선형 급행 route id(급행 끄기·일반 대안) = `1:RR_ACC1_S-1-09-2U/D`, `01-4U/D`(용산-동인천급행), `01-6U/D`(서울-신창급행). 운영 OTP 2026-10-21 `routes(transportModes:[RAIL,SUBWAY])` 209개 대조. ITX = `1:RR_ACC4_NATZ200_U/D`(shortName `[일반]ITX청춘(천마산.신내)`, RAIL)
- `01-4D/U` 제외는 14xx 구로 급행(일반 판정) trip 도 같이 뺀다 — OTP 필터가 노선 단위라. 급행 끄기 때 용산~구로 일반 trip 은 1호선 본선(01-1)으로 대신 나온다
- ~~방향: 분류기는 `SubwayRoutePatternAssembler.realtimeDirection`(반전표 적용)을 선호 방향으로 주되~~ 취소: 형제 PR #490 이 반전표를 `SubwayDirectionNormalizer` 로 옮겨 assembler 를 고치므로 충돌을 피하려고 assembler 를 건드리지 않음. 분류기는 방향 라벨 없이 두 방향 중 두 역을 이 순서로 지나는 쪽(`allStopPathEitherDirection`, preferred=null) — 카탈로그 노선은 전부 직선이라 답이 하나다. 검색 응답 wayCode 는 OTP 라벨 그대로(9호선은 실시간과 반대, #490 이 고침) — 이 PR 은 손대지 않음
- OTP 2.9 스키마(운영 introspection): `PlanPreferencesInput.transit: TransitPreferencesInput{filters:[TransitFilterInput!]}`, `TransitFilterInput{include,exclude:[TransitFilterSelectInput!]}`, `TransitFilterSelectInput{routes,agencies}`
### 함정
- `SubwayRoutePatternAssembler.REVERSED_ROUTES.contains(null)` → NPE(`Set.of`) ← route id 없는 구간 / 가드: `realtimeDirection` 이 id null 이면 `labelFrom` 만
- OTP 정류장 이름 키 = `SubwayPatternStationMatcher.key`(이으면 역 id, 아니면 `name:`+표시 이름) — `SubwayStationsAheadService.resolve` 가 패턴 정차에 붙이는 키와 같은 규칙이어야 계획 정차열과 완행 경로가 맞대어진다
- 급행 끄기 흐름(`RouteSearchService.runOtpSearch`): 후보 풀 = 사후 필터 **전** 값(DIRECT 만 언제나 뺌) → 추가 검색(고유 수는 `filter(pool, excludeExpress)` 뒤 값) → (급행 켬일 때만) 일반 대안 되찾기 → `applyExpressFilter`(D10). 0건 해제가 풀 값으로 돌아가야 해서 풀과 필터 결과를 나눴다
- D10 meta: 해제(다시 묻기도 일반 0건, 무경로 답 포함) = `express_filter/empty_result`, 다시 묻기 실패·시간 초과·예산 부족 = `express_filter_unverified/timeout|upstream_error`. 필터가 지켜지면 `requested(EXPRESS_FILTER)` 만(degraded 없음). 둘 다 OPTIONAL 등급이라 해제 때 outcome 이 partial/base_only 로 내려간다(meta.outcome·지표). **앱은 두 component 모두 "급행 포함 결과" 안내**
- D10 다시 묻기는 본 검색과 같은 질의(원래 수단 + 노선형 급행 제외)라 대개 같은 답이다 — 정차 패턴형 급행만 남는 경우의 확인 장치 + 실패 구분용. 0건 경로에서만 1회(+0.05~1.5s)
- 일반 대안 되찾기 짝 판정(`hasNormalPair`): 도보 뺀 구간 수·수단·노선 이름이 같고, 급행 구간 자리마다 상대가 급행이 아니면 짝. 노출 상한 안 경로 중 **노선형 급행 route** 구간이 든 것만 검사(정차 패턴형은 OTP 가 못 거르니 묻지 않음)
### 함정
- 시험 공용 fixture 의 Mockito 스텁이 엄격 스텁(MockitoExtension) 시험에서 UnnecessaryStubbing 으로 실패 ← 시험 세션 안에서 만든 mock 스텁도 추적됨 / 가드: `SubwayExpressFixtures` 스텁 전부 `lenient()`
- 여정 단계 열차 종류(V71): `JourneyLegGuidance.trainKind`(8번째 칸, 7·6인자 호환 생성자) → `JourneyLeg.trainKind`(`train_kind varchar(16)`) → `JourneyLegView.trainKind`. 원천은 개정본 스냅샷 subPath.trainKind, 단계 칸은 사본. `withEndFrom` 은 **자기 trainKind 를 유지**(자르기 = 타고 있는 그 열차). 컴파일러가 지하철 대기·탑승 두 단계에 같이 싣는다
- `RerouteRouteFingerprint`: kind 가 null·NORMAL 이 아니면 구간 끝에 `:EXPRESS` 등. 기존 해시 그대로(시험이 `sha1("slot|1:9:가양>염창")` 앞 12바이트 `7278f6c4285336a73392b142` 로 고정)
- geometry: `stops` 불변, `allStops`(지하철 타는 단계만, NON_NULL) = 급행이면 S1 완행 경로 + `trainStops`, 일반·모름·펼치기 실패면 계획 정차열 전부 true. `geometryVersion` = `{routeRevision}:{카탈로그 판}`(모르면 `-`), 바인딩 판은 S4
### 함정
- 형제 PR 충돌: #491(S3)이 같은 경로 `src/test/.../subway/service/SubwayExpressFixtures.java` 를 새로 만든다(add/add) → 이 PR 은 `SubwayExpressRouteFixtures` 로. #490 이 `SubwayRoutePatternAssembler` 반전표를 `SubwayDirectionNormalizer` 로 옮긴다 → 이 PR 은 그 파일 무변경
- V40~V70 을 `@Sql` 로 직접 까는 IT 15개(엔티티가 `train_kind` 를 매핑하므로 칼럼이 없으면 INSERT 실패) → V65 바로 뒤에 V71 추가. 새 IT 가 V65 를 깔면 V71 도 같이
- `Map.of().getOrDefault(null, …)` NPE ← id 없는(저장 전) 단계로 `toView` 시험 / 가드: 시험은 HashMap
- (정정) 위 S2 절의 두 번째·세 번째 `### 함정` 머리 아래 '급행 끄기 흐름'~'일반 대안 되찾기 짝 판정' 4줄과 '여정 단계 열차 종류'~'geometry' 3줄은 **확정** 항목이다 — 이어 붙이다 머리를 잘못 달았다. 첫 `### 함정` 의 '`REVERSED_ROUTES.contains(null)` NPE' 줄은 ~~취소~~: `realtimeDirection` 을 되돌려(형제 PR #490 충돌 회피) 더는 해당 없음
### 확정(이어서)
- 운영 OTP 실측(2026-10-21, 읽기 전용): 새 질의(`trip { gtfsId pattern { code } }`·`$preferences`) 오류 없음. 마곡나루→신논현 08:00 제외 없음 = 9호선 급행 4건만(`09-2D::01`, 9역, 일반은 지배당해 빠짐) / 노선형 급행 6 route 제외 = 일반 5건(`09-1D::01`, 21역). 두 응답을 `src/test/resources/otp/planconnection-line9-express-{only,excluded}.json` 로 넣어 매퍼+분류기+검색 흐름 시험(`RouteSearchServiceOtpWiringTest.liveLine9*`, `RailServiceClassifierTest.liveOtpResponses`)
- 선릉→수원(수인분당, 지하철만) 08:00 = 31역 완행만 — 그 창엔 정차 패턴형 급행 trip 없음
- 알림 소요시간 추정(`RouteSearchTravelTimeEstimator`)도 같은 `RouteSearchService` 를 타서 일반 대안 되찾기 1회가 붙을 수 있다(급행 기본 포함, 결과는 최소 소요라 급행이 그대로 뽑힌다). PLAN 범위 밖 항목이라 그대로 둠
### 좌표
- `application/route/routing/RailServiceClassifier`(classify·annotate·expandAllStops·expressRouteIds·catalogVersion·verifyExpressRoutesOnce), `ExpressFilterPolicy`
- `RouteSearchService.runOtpSearch`·`supplementIfShort`·`recoverNormalAlternatives`·`hasNormalPair`·`applyExpressFilter`, `RemainingRouteSearchService.loadOtp`(DIRECT 제외)
- `OtpRoutingAdapter.searchOnce`(annotate)·`requestBody`(preferences), `OtpPlanConnectionMapper.toLeg`, `planConnection.graphql`
- `SubwayStopPatternResolver.allStopPathEitherDirection`, `SubwayPatternStationMatcher.key`, `SubwayLinePatternService.cachedRoutes`
- `JourneyLegGuidance`·`JourneyLeg.trainKind`·`JourneyCompiler.emitTransit`·`JourneyLegView`·`JourneyQueryService.toView`·`RerouteRouteFingerprint`·`TrackJourneyStartService.start`
- `JourneyNavigationGeometryService.subwayAllStops`, `JourneyNavigationGeometry.versionKey`·`LegGeometry.allStops`·`StopGeometry.trainStops`
- `db/migration/V71__journey_leg_train_kind.sql`, 시험 공용 `SubwayExpressRouteFixtures`
### 미결
- 패턴 캐시가 빈 때(부팅 직후 몇 초·worker 노선별 첫 재탐색) 이름 기준 폴백 — 14xx 구로 급행이 EXPRESS 로 보일 수 있다
- 정차 패턴형 급행(수인분당·경의중앙 등) 일반 대안 보장 못 함(OTP 필터가 노선 단위)
- 재탐색 급행 끄기 전파 = S5(V73). geometry 바인딩 판 = S4
- 운영 확인 남은 것: 수인분당 급행 운행 시각대의 선릉→수원 급행·일반 쌍
### 배포
- **V71 마이그레이션 — Flyway 가 jar 에서 적용**(V65 이후 관례 tracked·jar 포함, 수동 배치 불필요). `ALTER TABLE journey_leg ADD COLUMN train_kind varchar(16)` = nullable, 메타데이터만(표 재작성 없음)
- 엔티티가 `train_kind` 를 매핑 → api·worker 둘 다 같은 이미지로 교체(Flyway 가 먼저 돈다). 롤백: 구버전은 칼럼을 매핑하지 않아 validate 통과, 새 JSON 칸(`trainKind`)은 Spring ObjectMapper 가 무시
- 플래그 없음. 새 응답 칸은 전부 optional(구버전 앱 무시). 검색 OTP 호출: 되찾기 최대 +1회·급행 끄기 0건 경로 +1회
### 검증
- `./gradlew compileJava compileTestJava` 통과(경고는 기존 MockBean 폐기 예고뿐)
- 대상 시험: `RailServiceClassifierTest` 18/0(14xx 구로 급행 NORMAL, 9호선 급행 EXPRESS·봉은사→종합운동장 NORMAL, 수인분당 SD-1D 급행 패턴 죽전→고색 EXPRESS·왕십리→선릉 NORMAL, ITX, 공항철도 NORMAL, 직통 DIRECT, 캐시 빈 때 폴백, 운영 실측 응답), `RouteSearchServiceOtpWiringTest` 29/0(제외 id 전파·사후 필터·되찾기 호출/생략·D10 `express_filter`/`express_filter_unverified`·다시 묻기 성공·진짜 무경로·DIRECT·운영 실측 2), `ItineraryRankerTest` 13/0, `OtpRoutingAdapterHttpTest`·`OtpPlanConnectionMapperTest`·`LegacyRouteResponseMapperTest`·`RouteSearchControllerBindingTest`·`RedisRouteSearchSnapshotAdapterTest`(옛 JSON) ·복사 경로(Transfer/WalkCoord/WalkSegment/RevisionComposer)·`JourneyLegGuidanceCopyTest`(모든 with*)·`JourneyCompilerTest`·`RerouteRouteFingerprintTest`·`JourneyNavigationGeometryServiceTest`·`TrackJourneyStartServiceTest`·`SubwayStopPatternResolverTest$EitherDirection` 전부 실패 0
- `./gradlew test --tests '*Test' --continue`: 402 클래스 2,970 테스트 실패 0·오류 0·건너뜀 1(리베이스 전) → origin/main(#485·#490·#492) 위로 리베이스 뒤 403 클래스 2,977 테스트 실패 0·오류 0·건너뜀 1
- `./gradlew test --tests '*IT' --continue`(로컬 env db·auth·api, POSTGRES_HOST/REDIS_HOST=localhost, Docker, 리베이스 전 1회): 95 클래스 674 테스트 실패 0·오류 0·건너뜀 7, 3m42s. 리베이스 뒤 관련분 `*Journey*IT`·`*Subway*IT`·`*RouteSearch*IT`·`*Reroute*IT` 68 클래스 564 테스트 실패 0·건너뜀 5, 3m
- V71 번호: origin/main(e1f0c3da)·열린 PR(#491 #426 #59) 모두 V70 까지 — 비어 있음(2026-10-21 푸시 직전 확인)

#### subway-express PR-S2 보완: origin/main(#491 S3) 병합 (2026-10-21)
- 충돌: `implementation_note.md` 만(S3·S2 절이 둘 다 S1 절 뒤에 붙음) → 둘 다 남김(S3 먼저). 시험 도구는 S3 `SubwayExpressFixtures` 와 이 PR `SubwayExpressRouteFixtures` 가 같은 패키지에 나란히 — 이름이 달라 충돌 없음(정리는 별건)
- 확정: S3 가 `SubwayExpressCatalog` 를 "역 마스터가 빈 노선은 보류·30초 뒤 재시도"로 바꿨다 → 보류 중엔 `services()` 에 그 노선이 없다. 분류기의 카탈로그 노선 판정을 `catalog.services()` 에서 S3 의 `hasServices(lineId)`(파일 정의)로 바꿈 — 부팅 직후 9호선 급행이 NORMAL 로 떨어지지 않게. 시험 `RailServiceClassifierTest.pendingCatalogStillKnowsExpressLines`(옛 판정이면 9호선 가양→염창이 NORMAL 이라 실패)
- `SubwayStationsAheadService.resolve` 의 패턴 키 규칙은 S3 가 바꾸지 않음 → `SubwayPatternStationMatcher.key` 그대로 맞다. application.yaml 은 S3 의 `subway.express.tracking` 만 추가(이 PR 무관)
- 검증: `./gradlew compileJava compileTestJava` 통과. `./gradlew test --tests '*Test' --continue` → 407 클래스 3,032 테스트 실패 0·오류 0·건너뜀 1. `./gradlew test --tests '*IT' --continue`(로컬 env) → 95 클래스 677 테스트 실패 0·오류 0·건너뜀 7, 4m48s. V71 은 병합 뒤에도 origin/main 에 없음(V70 까지)

## subway-express PR-S4 급행 추적 — 바인딩 종류(V72)·급행 링 체인·통과역 신호·급행 구간 시간 (2026-10-21, feat/subway-express-tracking)
### 확정
- 바인딩 종류는 domain enum `SubwayBindingTrainKind {NORMAL, EXPRESS, UNKNOWN}`(application `TrainKind` 를 엔티티로 끌어오지 않음). 선택 시 `SubwayTrainKindJudge.Judgement` → NORMAL/EXPRESS(서비스 있음)/그 밖 UNKNOWN. 일반만 다니는 노선의 UNKNOWN(원천이 trainType 비움)도 UNKNOWN 으로 적는다 — 링은 계획 체인(= 완행)이라 결과 같음
- `selectByUser(...)` 옛 시그니처(종류 없음)는 종류를 **null 로 덮는다**(앞 열차의 급행 서비스가 새 열차에 남지 않게) → 링이 다시 분류
- 배포 전 행(null) 분류는 `SubwayBoundTrainResolver` 가 링 tick 에서 한 번: 도착 스냅숏의 그 열차 모든 행 + lastSeen 위치 → `classifyTrain`. 결과를 조건부 UPDATE(`id·version 같고 train_kind IS NULL`)로 적고 **version·updated_at 은 안 건드림**(version = 링 키, 올리면 링 처음부터)
- 링 체인 주입 한 곳 `SubwayRingUpdateService.chainOf` → `SubwayRingChainBuilder.build`. 일반 열차 확장은 "계획이 완행 경로의 부분수열인데 역이 빠졌을 때만" — 계획 == 완행이면 원래 체인 객체 그대로(기존 링 시험 무변경 근거)
- ~~급행 체인을 못 만들면(패턴·완행 경로 모름, 승·하차역 미정차) **빈 체인** → 그 tick 링 안 그림~~ 취소: #482 사용자 결정(2026-10-22) — 해석 실패(패턴·완행 경로 모름)는 UNKNOWN 과 같이 **계획 체인**. 빈 체인은 승·하차역에 서지 않는 급행만. 해석 실패 급행은 선택 단계에서 이미 422 라 링에 오는 경우는 카탈로그에서 서비스가 사라졌거나 패턴 캐시가 빈 순간뿐
- 일반 열차 경로(pattern null)는 `SubwayLineOrder` 옛 4인자 메서드를 그대로 부른다(5인자 오버로드 안 탐) — 목(mock) 4인자 스텁을 쓰는 기존 시험이 그대로 돈다
- 지나치는 역 관측의 사건 시각: 위치 로그 역별 도착(`findArrivals`)의 그 역 첫 `to`, 없으면 관측 시각. 신선도(isStale)는 관측 시각(위치 수신·도착 행 recptnDt)으로, 시간 앵커는 사건 시각(`SubwayRingObservation.passedAt` = `segmentStartAt` 칸)으로 나눴다 — 사건 시각으로 신선도를 재면 지나친 뒤 다음 정차역 전까지 STALE 로 굳는다
- 같은 구간에서 직전 앵커 진행(`segmentProgress`)이 지나친 지점 이상이면 그대로 둔다(반복 관측·도착 행 recptnDt 가 tick 마다 바뀌어도 예정이 밀리지 않게). 보정은 지나치는 역마다 한 번
- 표본 오용 방지 규칙: 실측 표본(`subway:seg:dur:{line}:{dir}:{도착역}`)은 S3 이후 일반 열차만 남으므로 구간 = "완행 기준 바로 앞 역 → 도착역". 관측 구간의 출발역이 그 역(지나치는 역이 있으면 마지막 지나친 역, 없으면 체인 앞 역)이 아니면 표본을 안 쓴다. 일반 체인에서는 언제나 같아 동작 무변경
- geometry 버전 키 = `{routeRevision}:{catalogVersion}[:{바인딩 판}]`, 바인딩 판 = 지하철 고정마다 `{legIndex}.{version}{N|E|U|빈칸}` 를 `-` 로 이음(예 `1:2026-10-21:1.0E`). 고정 없는 여정은 S2 키 그대로(배포만으로 앱 캐시가 깨지지 않게). 앱은 문자열 동일성만 본다
- 라벨: `SubwayRingState.trainKind/trainLabel`(새 칸, Boot ObjectMapper 는 모르는 칸 무시 → 롤백 안전), `SubwayGuidance.trainKind/trainLabel`, push props `trainKind`·`trainLabel`. 셋 다 링 상태에서 읽어 같은 값. 급행 라벨은 서비스 label 이 아니라 D8 대로 "급행" 하나
- 급행 링은 플래그(`subway.express.tracking.enabled`)와 무관하게 돈다 — 플래그는 S3 선택 관문이라 새 EXPRESS 바인딩은 플래그 꺼짐이면 안 생긴다. EXPRESS 가 되는 길은 배포 전 행의 지연 분류뿐이고, 그 행에는 급행 체인이 예전 계획 체인보다 맞다
### 함정
- 위치 API 는 급행이 **지나치는 역에서도 진입·도착·출발(0·1·2)** 을 낸다(2026-10-21 녹화 9712: 증미 1, 신목동 1, 국회의사당 1, 흑석 1, 구반포 1). 상태 코드로 정차/통과를 가를 수 없다 ← 체인의 passingBefore 로만 가른다
- 도착 API 는 급행 행을 정차역에만 낸다. 목표 정차역 행의 "전역 진입(4)" 은 완행 기준 전역 = 마지막 지나친 역(녹화: 염창 행 4 가 9712 등촌 진입 21:47:33 직후 21:47:36). PLAN 의 4·5 → PASSING 가정이 실측과 맞다
- `SubwayStationsAheadService.resolvedPatterns` 캐시 키는 `line:direction` 이고 원천 목록 동일성(==)으로 무효화 → 급행 목록을 같은 키로 넣으면 일반·급행이 번갈아 캐시를 덮는다 ← 급행은 direction 자리에 `{dir}:express` 를 넘긴다
- 공유 로컬 DB(5432)는 V71 이고 Flyway outOfOrder 가 꺼져 있다 — V72 를 거기 적용하면 S5(V73) 브랜치 IT 가 깨진다 ← IT 는 버리는 컨테이너(postgis 17-3.5 :55432 에 pg_dump 전체 복사, redis :56379)에서만 돌렸다
- 같은 이유로 **운영 배포 순서도 V72 → V73** 이어야 한다(S5 를 먼저 배포하면 S4 의 V72 가 out-of-order 로 거부돼 기동 실패)
### 좌표
- `application/journey/service/SubwayRingChainBuilder`·`SubwayBoundTrainResolver`·`SubwayBoundStopsResolver`, `SubwayRingUpdateService.chainOf/typicalOf`
- `SubwayRingChain.Station.passingBefore`·`sequenceOfPassing`·`pattern`, `SubwayRingObservation.Source.PASSING`·`passingFraction`·`passedAt`
- `SubwayRingSignalReader.passingAhead/positionAt/passingObservation/passingFraction/passingAware/allStopPrevious`, `departedFromPosition(…, leftPassing)`, `measured(…, fromKey, chain)`
- `SubwayRingCalculator.fromPassing/passingPoint`, `fromPreviousStation`(passingFraction 분기), `fromMeasured`(하한)
- `SubwayLineOrder.segmentTimes/arrivalGapSeconds(…, ResolvedPattern)`·`exactMatch`, `SubwayLinePatternService.expressPatterns/cachedExpressPatterns/loadExpressLater/expressLoaded`, `SubwayRoutePatternAssembler.selectExpressRoutes`, `SubwayLinePatternWarmup.EXPRESS_LINE_IDS`
- `SubwayStopPatternResolver.resolveService`, `SubwayTrainKindJudge`(지표), `SubwayLegBindingRepository.classifyIfUnclassified`, `db/migration/V72__subway_binding_train_kind.sql`
- 재생: `tools/subway-replay/record.py`(KEEP_LINES)·`trim.py`, `src/test/resources/replay/line9-9712-express-gayang-goter`·`line9-9226-normal-gayang-dangsan`, `SubwayRingExpressReplayIT`
### 미결
- 1호선 경부 급행 녹화는 같은 녹화(position-1호선)에 있으나 재생 조각은 9호선만 만들었다. 경부 A·B 급행(trainNo 별 예외 정차)·경인 급행 재생은 후속
- 지나치는 역 진행 비율은 완행 구간 운행 시간 비례 — 급행은 지나치는 역에서 감속하지 않아 실제보다 조금 늦게 본다(녹화 오차에 포함)
- 하차 예정 오차는 링 기존 방식(TYPICAL ×1.2 여유)이라 늦게 치우친다(일반 9226 +111s). 급행 고유 문제는 아니다
- 플래그 켜기 조건: 이 PR 배포 뒤 운영에서 9호선·1호선 급행 실제 탑승 녹화 1회 이상 재생 통과 + `subway.express.unresolved{stage=ring}` 0
### 배포
- **V72 마이그레이션 — Flyway 가 jar 에서 적용**(V65 이후 관례, V71 과 같다). `ALTER TABLE subway_leg_binding ADD COLUMN train_kind/train_service_id/catalog_version`(nullable, 메타데이터만) + CHECK 2개(기존 행 전부 null 이라 즉시 통과). api·worker 같은 이미지로 교체
- **순서: S4(V72) 를 S5(V73) 보다 먼저 배포**. 거꾸로면 V72 가 out-of-order 로 거부된다
- 롤백: 구버전은 새 칸을 매핑하지 않음(validate 통과), Redis 링 상태의 새 칸·push props 새 키는 무시된다. CHECK 는 null 을 받으므로 구버전 INSERT/UPDATE 그대로 통과(IT 로 확인)
- 플래그 `subway.express.tracking.enabled` 기본 false 유지
- #482(급행 계획 + 일반 열차 → 급행 체인으로 다음 역·남은 역·예정 계산)를 이 PR 이 닫는다. 수정 지점은 `SubwayRingUpdateService.chainOf` → `SubwayRingChainBuilder` 하나, 플래그와 무관
- 다른 세션(#483 계산기 ENTERING/ARRIVED 앵커·`typicalOf`, #481, #480) 리베이스 대비 변경 범위: `SubwayRingCalculator` = `next`(switch 에 PASSING 한 줄)·`fromPreviousStation`(passingFraction 분기 2줄)·`fromMeasured`(하한 3줄) + 새 메서드 `fromPassing`·`passingPoint`. `SubwayRingUpdateService` = `processOne`(train·bound 계산을 체인 앞으로, `withTrain`)·`typicalOf`(pattern 있을 때만 5인자 오버로드)·`chainOf`(빌더) + 필드 2. `SubwayRingSignalReader` = `read`(fromArrival 인자)·`positionAhead`·`departedFromPosition`·`fromArrival`·`measured`·`fromPosition`·`passedChain` + 새 메서드 `passingAhead`·`positionAt`·`passingObservation`·`passingEvent`·`passingFraction`·`passingAware`·`allStopPrevious`
### 검증
- `./gradlew compileJava compileTestJava` 통과(경고는 기존)
- `./gradlew test --tests '*Test' --continue` → 414 클래스 3,088 테스트 실패 0·오류 0·건너뜀 1 (S2 병합 기준 407/3,032)
- `./gradlew test --tests '*IT' --continue` → 96 클래스 682 테스트 실패 0·오류 0·건너뜀 7 — **버리는 컨테이너**(postgis/postgis:17-3.5 :55432 에 공유 로컬 DB pg_dump 전체 복사 → Flyway V72 적용, redis:7-alpine :56379). 공유 로컬 DB(V71)는 건드리지 않음. #482 반영 뒤 관련 IT(`SubwayRideScenarioIT` 5, `SubwayRingExpressReplayIT` 2, `SubwayBindingSchemaIT` 15) 다시 통과
- 녹화 재생: 9712 급행 하차 예정 평균|e| 41s(치우침 +36s, 최대 517s, 마지막 구간 69s), 고속터미널 링 1.00 = 원천 도착 +19s, 다음 역은 정차역 6개뿐. 같은 녹화를 예전 경로(UNKNOWN 계획 체인)로 돌리면 평균|e| 468s·최대 1,060s. 일반 9226 평균|e| 111s(+111s, 기존 TYPICAL ×1.2), 당산 +15s
- 운영 OTP fixture: 9호선 급행 가양→염창 계획 210s vs 완행 운행 합 310s

## subway-express PR-S5 재탐색이 급행 끄기를 따름 (V73) (2026-10-21, feat/subway-express-reroute)
### 확정
- 흐름: `GET /api/route/search?excludeExpress` → `RouteSearchController` 가 `request.excludesExpress()` 를 `RouteSearchSnapshotRecorder.attach(userId, result, excludeExpress)` 로 → `RouteSearchSnapshotPort.save(owner, result, excludeExpress, expiresAt)` → Redis `StoredSnapshot.excludeExpress`(끝 칸, `Boolean`) → `find` 가 `StoredPath.excludeExpress`(boolean) 로 돌려줌 → `JourneyStartService` → `JourneyStartTxService.start(…, NAVIGATION, excludeExpress)` → `journey_session.exclude_express`(V73) → 재탐색 세 진입점(`RerouteProposalService.request`·`RerouteAlertPublisher`·`RerouteBoardRefreshService.refresh`)이 `journey.isExcludeExpress()` 를 `RerouteContext`/`BoardRequest` 끝 칸으로 → `RemainingPathCandidateProvider.searchOne`/`searchBoardOne` → `RemainingRouteSearchService.search(…, departAt, excludeExpress)`
- 저장하는 값 = **요청값**. 검색이 D10 으로 필터를 풀어 `meta.degraded=express_filter` 여도 true 로 남는다(사용자 선호). 재탐색에서 풀려도 세션 값은 안 바뀐다(`updatable = false`, 변경 메서드 없음)
- 재탐색 순서(`RemainingRouteSearchService.loadOtp`): `routeExclusions(excludeExpress)` 로 OTP 질의 → `filter(pool, false)`(DIRECT 언제나 제거) → `applyExpressFilter`(급행 끄기면 EXPRESS 구간 경로 제거, 그래서 0건인데 풀은 있으면 해제) → **그 다음** `rerouteLimit` 로 자르기. 자른 뒤 거르면 앞 5칸이 급행일 때 일반 경로가 상한 밖으로 밀려 빈손이 된다(시험 `excludeExpressFiltersBeforeTruncation`)
- 재탐색 D10 은 **다시 묻지 않는다**: 본 검색의 다시 묻기 = "원래 수단 + 노선형 급행 제외" 질의인데 재탐색 첫 질의가 이미 정확히 그것(추가 검색이 없음). 같은 질의로 permit·예산을 또 쓸 이유가 없다. 재탐색 응답엔 meta 가 없어 해제는 `log.info` 만
- 단독 추적(`TrackJourneyStartService`)은 검색을 거치지 않아 근거가 없음 → 7인자 `start(…, TRACK)` 그대로 false. 배포 전 여정·옛 스냅샷(칸 없음)도 false = 옛 동작
- 호환: `StoredPath`·`RerouteContext`·`BoardRequest` 는 옛 인자 생성자 유지(false). IT 30여 곳의 `new StoredPath(owner, path, expiresAt)` 무변경. `save`·`attach` 는 시그니처 교체(호출부 1곳씩, 시험 4개 갱신)
- ODSAY 재탐색은 급행을 판정하지 않아 값 무시(본 검색과 같음)
### 함정
- `WithdrawalDeletionBoundaryIT` 7건 실패 `null value in column "exclude_express"` ← 그 IT 스키마는 ddl-auto(create-drop)라 원시타입 칸에 DB 기본값이 없고 손 INSERT 가 칸을 빠뜨림 / 가드: INSERT 에 `exclude_express=false` 추가(V59 kind·V66 evaluation_urgent 와 같은 처방). 새 원시타입 칸을 엔티티에 넣으면 이 IT 의 손 INSERT 를 같이 고칠 것
- 공유 로컬 개발 DB(`nextroute-postgres-1`, V71)에 V73 을 먼저 적용하면, 같은 DB 로 IT 를 도는 S4(V72) 쪽이 Flyway 검증에서 죽는다(outOfOrder 꺼짐 — V72 가 "적용 안 됨·최신보다 낮음"). 반대로 S4 가 먼저 V72 를 깔면 이 브랜치가 "적용됐는데 파일 없음"으로 죽는다 / 가드: 이 PR 의 IT 는 일회용 `s5-pg`(postgis 17-3.5, :55433, 개발 DB `--schema-only` + `flyway_schema_history` 복원, V71)·`s5-redis`(:56380)에서 돌림. **공유 DB 는 V71 그대로 — S4 와 S5 가 둘 다 머지된 뒤 V72→V73 순서로 깔린다**
- `@Sql` 로 마이그레이션을 직접 까는 IT 15개: V73 을 V71 옆이 아니라 **V59(journey_session_kind) 바로 뒤**에 넣음 — S4 가 V72 를 V71 옆에 넣을 때 같은 줄 충돌을 피하려고
### 좌표
- `db/migration/V73__journey_session_exclude_express.sql`, `JourneySession.excludeExpress`
- `RouteSearchSnapshotPort.save/StoredPath`, `RedisRouteSearchSnapshotAdapter.StoredSnapshot`, `RouteSearchSnapshotRecorder.attach`, `RouteSearchController.search`
- `JourneyStartService.start`, `JourneyStartTxService.start`(8인자)
- `RerouteContext.excludeExpress`, `RemainingPathCandidateProvider.BoardRequest.excludeExpress`·`searchOne`·`searchBoardOne`·`collectBoard`, `RerouteProposalService.request`, `RerouteAlertPublisher`, `RerouteBoardRefreshService.refresh`
- `RemainingRouteSearchService.search(5인자)`·`loadOtp`·`applyExpressFilter`
### 미결
- 재탐색 해제(D10)를 앱에 알릴 칸이 없다 — 제안 카드에 급행이 섞여 보일 수 있다(배지로는 보임). 필요하면 별건
- 여정 중 급행 끄기를 바꾸는 API 는 없다(시작 검색 값 고정)
### 배포
- **V73 마이그레이션 — Flyway 가 jar 에서 적용**(V65 이후 관례 tracked·jar 포함, 수동 배치 불필요, V71 과 같음). `ALTER TABLE journey_session ADD COLUMN exclude_express boolean NOT NULL DEFAULT false` — PG 11+ 는 상수 기본값이라 표 재작성 없음(메타데이터만)
- 순서: S4(V72) 와 같은 배포면 V72→V73 순서로 같이 나간다. **S5 만 먼저 나가면 V72 가 나중에 들어올 때 outOfOrder 꺼짐이라 운영 Flyway 가 V72 를 거부한다** → S4 를 먼저(또는 같이) 머지·배포할 것(PLAN 배포 순서 S4 → 플래그 → S5 와 같음)
- 엔티티가 `exclude_express` 를 매핑 → api·worker 같은 이미지로 교체(Flyway 가 먼저 돈다). 롤백: 구버전은 칼럼을 매핑하지 않아 validate 통과, Redis 스냅샷의 새 칸은 구버전이 무시
- 배포 순간 Redis 에 있던 스냅샷(TTL 10분)은 칸이 없어 false — 그 사이 시작한 급행 끄기 여정은 재탐색에서 급행 포함(10분 창)
### 검증
- `./gradlew compileJava compileTestJava` 통과
- 대상 시험: `RemainingRouteSearchServiceOtpTest` 9/0(제외 route 전파·자르기 전 필터·급행뿐이면 해제·DIRECT 뿐이면 빈손), `RemainingPathCandidateProviderTest` 30/0(findCandidates·보드 둘 다 true 전파), `RerouteBoardRefreshServiceKindTest` 2/0, `JourneyStartServiceTest` 11/0, `RedisRouteSearchSnapshotAdapterTest` 13/0(옛 JSON false·왕복 true/false), `RouteSearchSnapshotRecorderTest` 8/0·`RouteSearchControllerTest` 8/0(D10 해제 결과여도 true 저장), `RouteSearchControllerBindingTest`·`RemainingRouteSearchServiceTest`·`TrackJourneyStartServiceTest`·`JourneyStartTxServiceKindTest` 통과
- 대상 IT(일회용 DB): `JourneySchemaIT` 21/0(V73 왕복·기본값·updatable=false), `JourneyStartIT`(세션 저장 true/false), `RerouteRemainingPathOtpIT` 8/0(급행 끄기 여정 → OTP `preferences.transit.filters[0].exclude[0].routes` 6개, 기본 여정은 preferences 없음, 9호선 급행뿐 응답 → 해제해 EXPRESS 경로 반환 + 세션 true 유지 + 다음 재탐색도 제외), `RerouteRemainingPathIT` 5/0
- `./gradlew test --tests '*Test' --continue` → 407 클래스 3,045 테스트 실패 0·오류 0·건너뜀 1
- `./gradlew test --tests '*IT' --continue`(env db·auth·api, POSTGRES/REDIS=localhost **일회용 :55433/:56380**, 1회, 4m14s) → 95 클래스 682 테스트 중 실패 7(`WithdrawalDeletionBoundaryIT` 전부, 위 함정 — 이 PR 원인) → 고친 뒤 그 클래스만 재실행 7/0. 나머지 실패 0·건너뜀 7
- V73 번호: origin/main(00c94f4a) V71 까지, 열린 PR 에 V72~V79 없음(2026-10-21 푸시 직전). S4 가 V72

#### subway-express PR-S5 보완: origin/main(#496 S4, V72) 병합 (2026-10-22)
- 충돌: `implementation_note.md` 만 → S4·S5 절 둘 다 남김(S4 먼저). 코드 충돌 없음
- 확정: V72 는 `subway_leg_binding`(V44) 을 바꾼다. `@Sql` 로 마이그레이션을 까는 IT 15개는 V44 를 깔지 않아 V72 를 넣으면 표가 없어 실패 → 그 목록엔 V73 만(S4 도 넣지 않았다). Flyway 로 도는 IT·운영은 V72→V73 순서
- 검증: `./gradlew compileJava compileTestJava` 통과. `./gradlew test --tests '*Test' --continue` → 414 클래스 3,101 테스트 실패 0·오류 0·건너뜀 1. `./gradlew test --tests '*IT' --continue`(일회용 `s5-pg` :55433 = 개발 DB 스키마+flyway 이력 V71 → 부팅 때 V72·V73 적용 확인, `s5-redis` :56380, 1회 6m12s) → 96 클래스 688 테스트 실패 3·건너뜀 6
  - `SubwayRingExpressReplayIT` 2(S4 신규): 급행 카탈로그가 역 마스터(`subway_station`)로 역을 잇는데 일회용 DB 는 스키마만이라 비어 9호선 서비스 보류 ← 환경. 공개 역 마스터 645행만 공유 DB 에서 읽어 넣고 그 클래스 재실행 2/0
  - `RerouteRemainingPathOtpLiveIT` 1: 로컬 OTP 가 떠 있어 `@EnabledIf(otpReachable)` 로 켜졌고, 시험의 `route.search.otp-ms=15000` 이 기본 `lease-ms`(12000) 검증기에 걸려 컨텍스트 로드 실패 ← **기존 무관**(이 PR 은 설정·그 시험 무변경, 노트 4134행의 "main 에서도 실패" 와 같은 시험). 지난 실행엔 OTP 가 없어 건너뜀
  - 일회용 컨테이너 삭제. 공유 개발 DB(:5432) 는 읽기(역 마스터 덤프)만, 쓰기 없음

## 2026-10-22 guidance-binding-version (#501)
### 확정
- `SubwayGuidance.bindingVersion` = 링 상태의 `bindingVersion` = `subway_leg_binding.version`. 노선 경로 `geometryVersion` 의 바인딩 조각(`{legIndex}.{version}{N|E|U}`)과 같은 값이다. 링은 지금 판의 키로만 읽히므로(composer 의 `ring.matches`) 따로 대조하지 않는다
- 확인 중(`pending`)이면 null. push payload 는 링에서 따로 만들므로 바뀌지 않는다
### 함정
- 배포 전 행을 링이 한 번 분류할 때는 `trainKind` 만 채우고 `version` 은 올리지 않는다(`SubwayLegBinding` 266행 부근). 앱의 노선 경로 재요청 키는 `bindingVersion` 과 `trainKind` 를 **둘 다** 넣어야 이 경우도 잡힌다
### 좌표
- src/main/java/watoo/grd/nextroute/application/journey/dto/SubwayGuidance.java — `of` 에서 옮겨 싣는다
### 검증
- `./gradlew test --tests 'watoo.grd.nextroute.application.journey.*Test' --tests 'watoo.grd.nextroute.infrastructure.adapter.in.api.journey.*Test'`: 175 클래스, 실패 0

## 2026-10-22 지하철 방향 전수 감사 (test/subway-direction-audit)
### 확정 (운영 서울 원문 realtimeStationArrival/ALL + realtimePosition 전 노선, 14:03~14:51 11회 × 운영 OTP 패턴)
- 정답 = 도착 API 행의 `updnLine` + `trainLineNm` "Y방면"(그 방향 바로 다음 역). `statnTid` 가 다음 역인 것은 18개 노선뿐 — **공항철도(1065)는 `statnFid`/`statnTid` 가 바뀌어 온다**(방면 대조 67/67, 전역출발 행 열차가 위치 API 로 `statnTid` 역에 있음 23/23)
- OTP 라벨 반전표 `REVERSED_LABEL_ROUTES`(KJ-2·02-2·09-1/2·AP-1)는 전부 필요하고 빠진 노선도 없다: 반전 뒤 패턴 연속쌍 대조 불일치 0, 반전 전 원래 라벨은 그 10개 노선에서 일치 0. 신정지선 02-3 은 반전 불필요(원래 라벨 일치). 6호선 응암 규칙(labelFor·SPLIT_ROUTES) 불일치 0
- 위치 API 반전 `INVERTED_UPDN_LINES {1009,1065}` 맞음(열차번호 대조 반대 100%), 나머지 노선 일치 — **단 2호선 성수지선 열차만 구간 반전**(1599~1612 12대 22행 전부). 신정지선은 일치
- 신분당(1077) "both": `trainNo` 가 편성 번호(2~23)라 하루 종일 같은 번호가 신사↔광교를 왕복한다 → 날짜 hash 에 양방향이 다 남는 게 정상. 순간 방향은 도착 API 와 일치
### 함정
- 성수지선 반전을 안 고치면: 운영 `/api/subway/stations/{용답·신답·용두·신설동}/arrivals` 가 열차 0대 + 방면이 뒤집힘(`내선 "성수 방면"`, 실제 내선은 신설동행) ← 위치 hash 에 `내선|1606`(실제 외선)으로 남아 resolver 가 "반대 방향으로 더 최근에 본 열차"로 빼고, 떠난 열차(subway:dep)가 반대 칸에 붙어 그 행선지가 라벨이 된다
- 성수 역 id(1002000211)는 본선과 같아 역만으로 지선 열차를 못 가린다 → 종착(`statnTid`=신설동 1002002114, `statnTnm`=성수지선)으로도 가린다. 본선 성수 종착 표기는 `성수종착`
- 기존 `realtimeDestinationsLieAheadInTheirDirection` 는 02-2 를 반전표에서 빼도 통과한다(행선지 단위라 지선이 묻힘) → 역 단위 대조 시험을 더했다
### 좌표
- SubwayDirectionNormalizer.fromPositionRow / SEONGSU_BRANCH_STATIONS — 위치 행 방향 + 성수지선 반전. 호출처는 SeoulSubwayApiAdapter.toPositionInfo 하나
- SeoulSubwayApiAdapter.SWAPPED_NEIGHBOR_LINES — 공항철도 statnFid/statnTid 맞바꿈(toArrivalInfo). 이후 DB subway_arrival_raw 의 1065 prev/next 도 진행 방향 기준으로 쌓인다(전날까지 행은 반대)
- 시험: SubwayPatternCoverageTest(everyPatternStepMatchesRealtimeNextStation·routeLabelsMatchRealtimeNextStation, fixture otp/subway-patterns/realtime-next-stations.json), SubwayPositionDirectionCoverageTest(fixture subway/direction/position-vs-arrival.json), SubwayDirectionNormalizerTest, SeoulSubwayApiAdapterPositionTest, SeoulSubwayApiAdapterStationArrivalTest
### 미결
- 1081 경강·1093 서해·1094 신림은 위치 수집 대상(`subway.position.lines`)이 아니다 — 방향과 무관, 메모만
- 청량리 1호선 상행 칸 라벨이 "청량리 방면"(여기서 끝나는 열차가 최빈) — 방향 오류는 아니고 표시 문제

## 2026-10-22 ring-latency (#509·#512)
### 확정
- `typical-factor` 1.2 → 1.0, `max-source-lag` PT30S → PT60S. 둘 다 env 로 되돌릴 수 있다(`JOURNEY_SUBWAY_RING_TYPICAL_FACTOR`, `JOURNEY_SUBWAY_RING_MAX_SOURCE_LAG`, 재빌드 없이 컨테이너 재생성). Java 기본값(1.2·30s)은 단위 시험이 기대는 값이라 두었다 — 운영 값은 yaml 이 정한다
- 링 지연 몫: 위치 API 노출 지연 ~25–32초(원천, 못 줄임), 배수 1.2 +20–34초, 앵커 클램프 0–25초, 서버 파이프라인 ~4–5초
### 함정
- `subway:arr:*` 도착 창 `[직전 recptn − 150초, 처음 도착 recptn]` 의 **중간값을 실제 도착으로 쓰면 75초 넘게 이르다**. 여정 323 "2–3분 늦음·봉은사 놓침"은 이 착시였다. 실제 도착 비교는 창 끝값(처음 도착 recptn) 기준
- `SubwayRingExpressReplayIT` 는 일회용 DB 에 `subway_station`(역 마스터)이 없으면 카탈로그가 비어 실패한다 → 개발 DB 에서 `pg_dump --data-only -t subway_station` 으로 옮기면 돈다
### 검증
- 같은 녹화 재생(운영 코드), 옛 값 → 새 값: 9호선 일반 9226 하차 예정 평균|e| 111→33초(최대 346→131, 마지막 구간 34→9), 급행 9712 41→29초(치우침 +36→−16, 최대 517→137). 도착 반영 +29.8초는 그대로(원천)
- 링 IT(`SubwayRingIT` 17, `SubwayRingPushIT` 30, `SubwayRideScenarioIT` 5, `SubwayRingReplayIT` 1, `SubwayRingExpressReplayIT` 2, `JourneySubwayGuidanceIT` 9) 실패 0, 단위 420 클래스 실패 0

## 2026-10-22 공항철도 직통이 국가철도판으로 경로에 섞임 (#495, fix/arex-national-route)
### 확정 (운영 OTP GraphQL 읽기 전용 + 운영 `/api/route/search`, 2026-10-23 10:00·18:30 출발)
- `RR_ACC4_NATE971_U/D`(`[일반]서울공-인천국`, RAIL, longName `상행`/`하행`)는 **공항철도 직통열차**다: 정차 서울역 → 인천공항1터미널 → 인천공항2터미널 3역(`RS_TAGO_NATC10000`·`NATC10580`·`NATC30058`, 본선과 다른 국가철도 역 id), 방향마다 26 trip(06:00~22:50, 약 40분 간격), 서울역→1터미널 43분·→2터미널 51.5분. 본선 AP-1 은 14역, 하행 100+54+2 trip, 서울→1터미널 60분
- D3(직통은 경로에 넣지 않는다)의 "운영 그래프에는 직통이 없다"는 틀렸다 — 본선 AP-1 trip 에는 직통이 없지만(PR-G1 `assert_absent`), 직통은 별도 노선으로 있다. 이름에 '직통'이 없어 분류기 안전장치(longName '직통')를 빠져 NORMAL 로 나갔다
- 그래서 1065 매핑·방향 반전(이슈 제안)이 아니라 **제외**가 맞다: 실시간 1065 의 직통 열차는 `SubwayTrainKindClassifier` 가 DIRECT 로 막고(선택 422), 별도 승차권이다
- 수정: `RailServiceClassifier.DIRECT_ROUTE_IDS`(route id → DIRECT, 사후 필터 `ExpressFilterPolicy` 가 언제나 뺌) + `OtpRoutingAdapter.requestBody` 가 **모든 OTP 검색**에 직통 id 를 `preferences.transit.filters[].exclude.routes` 로 더한다(요청 제외 노선과 합집합, 정렬). 서비스 계층 `RoutingQuery.excludedRouteIds` 는 그대로라 급행 끄기·되찾기·D10 판단은 바뀌지 않는다
- 그래프에 없는 route id 를 exclude 에 넣어도 OTP 2.9 는 오류 없이 무시한다(가짜 id 실측). 강남→잠실 필터 유무 지연 차이 없음(800~990ms 같은 폭)
- 전후(운영 OTP, 역 id 출발 = 앱이 이름을 보내는 경우): 서울역→인천공항1터미널 10:00 직통 43분 1위·본선 60분 2위 → 본선 60분 5건(wayCode 1, 상행 = 도착 API 인천공항행). 인천공항1터미널→서울역 18:30 직통 45분 1위 → 본선 61분(wayCode 2). 공덕→1터미널·홍대입구→김포공항·계양→서울역은 원래 직통을 안 탔다(변화 없음)
- ACC4 국가철도 65개 노선 전수: 지하철 중복은 NATE971 하나. 나머지는 간선 무궁화·ITX-새마을류, ITX-청춘(NATZ200, D4 유지), 교외선(NAT1497 대곡~의정부 10 trip), 서해선 장항 연계(NAT2912) — 실시간 노선이 원래 없는 별개 열차라 같은 문제 아님. ACC6 은 [고속] 53개. 경의중앙·경춘·수인분당 국가철도판은 없다
### 함정
- **좌표만 주는 검색(이름 없음 — 재탐색·현재 위치)**은 서울역 좌표(126.9707, 37.5547)에서 본선 `서울(공항철도)` 승강장까지 OTP 가 1,887m 를 걷게 한다(승강장 좌표 자체에서 출발하면 정상). 그래서 직통을 빼면 이 경우 서울역→인천공항1터미널은 버스(6001 75분)만 남는다(전: 직통 47분). 역 id 출발(앱이 장소 이름을 줌)은 본선이 나온다. 그래프 거리 연결 문제 — 재빌드 거리
- 본선 `인천공항2터미널`(`RS_ACC1_S-1-4215`) 좌표가 37.460949, 126.467949 로 실제(약 37.4686, 126.4337)에서 3km 넘게 떨어져 있다 → 2터미널 목적지는 본선으로 1터미널까지 + 셔틀버스가 나온다(서울역→2터미널 본선 84~92분). 직통을 빼기 전엔 직통 65분이었다
- 직통 id 는 지하철 노선 캐시(`routes(transportModes:[SUBWAY])`)에 없어 `verifyExpressRoutesOnce` 로 대조하지 못한다. 12월 그래프 재빌드 때 `routes` 로 `RR_ACC4_NATE971_U/D` 가 그대로인지 확인할 것 — id 가 바뀌면 직통이 다시 섞인다(이름 '직통' 안전장치도 안 걸린다)
- GTFS 보정(subway-corrections.json)은 더하지 않았다: 서버 제외가 그래프 유무와 무관하게 맞고, 보정 도구는 지하철(route_type 1)·trip 수 불변을 가드로 걸어 노선 삭제 op 가 없다
### 좌표
- RailServiceClassifier.DIRECT_ROUTE_IDS / directRouteIds / classify
- OtpRoutingAdapter.requestBody — 제외 노선 합집합
- 시험: RailServiceClassifierTest#arexDirectNationalRoute, OtpRoutingAdapterHttpTest#directRoutesAlwaysExcluded·liveArexDirectAnnotatedDirect·excludedRoutesSentAsTransitFilter, RouteSearchServiceOtpWiringTest#liveArexDirectRemoved. fixture otp/planconnection-arex-direct.json(운영 OTP 2026-10-23 10:00 출발, VSA 서울 → VSA 인천공항1터미널, 앞 2건)
### 검증
- 새 시험 5개(분류기 1·어댑터 3·검색 흐름 1)가 수정 전 실패, 수정 뒤 통과. `./gradlew test --tests '*Test' --continue`: 420 클래스 3,165 테스트 실패 0·오류 0·건너뜀 1
### 미결
- ~~서울역 좌표 출발 본선 승강장 거리 연결(1,887m), 본선 인천공항2터미널 좌표 오류 — 12월 재빌드 때 같이~~ → 아래 재빌드 입력 보정

## 2026-10-22 공항철도 재빌드 입력 보정 — 인천공항2터미널 점·서울역 맞이방 이음 (#495 후속, fix/arex-national-route)
### 확정
- **인천공항2터미널 = KTDB 좌표 오류**: `RS_ACC1_S-1-4215` 가 37.460949, 126.467949(공항화물청사 서쪽 들판)로 실제 역에서 3,174 m. 카카오(`subway_station` 1065006511)·OSM node 5919544839 둘 다 3.15 km 넘게 어긋남. 그래서 출구도 못 붙어 `VST_` 가 없고, pfaedle 은 1터미널→이 점을 직선으로 끝냈다(shp_1_6·199 끝, shp_1_386·387 시작)
- **서울(공항철도) = 좌표는 맞다**(카카오 17 m·OSM 14 m). 원인은 OSM 거리망: 서울역 맞이방(2층 footbridge) 서쪽 계단 → footway w331947399 가 node 11197892119 에서 끝나고 2.8 m 옆 보도 w1201492608(node 11139418710, 청파로 쪽)과 안 이어져 있다. 승강장은 서쪽 주차장 통로에 붙어서 동쪽(역사·광장)에서 오면 남쪽으로 돌아 1,888 m. OSM 원본에서도 최단 1,493 m(우리 다익스트라) — OTP 문제가 아니라 데이터 끊김
- 나머지 공항철도 12역은 카카오와 85 m 안(공덕 55·홍대입구 85·DMC 82·김포공항 41·청라 47·인천공항1터미널 27, 나머지 ≤17). 200 m 넘는 것은 2터미널 하나
- pathways 는 쓰지 않는다 — add_station_entrances.py 가 이미 기각(선로 가로지르는 지름길, 좌표 검색에서 승강장이 거리망에서 떨어짐)
### 보정
- `subway-corrections.json` op `arex-incheon-airport-t2-point`(새 op `move_stop`): 4215 → 37.468942, 126.433475(OSM node 5919544839, 카카오와 18 m). 같은 점 사본(`VST_`·`VSA_P_`)도 같이, 출구는 그대로. 그 역에서 시작·끝나는 shape 의 끝점(4개)도 옮긴다. `shape_dist_traveled` 는 그대로(OTP 가 정류장을 거리로 놓는다). `expectMoveM`(±5 m)·`expectShapeEnds` 로 가드, 재실행은 alreadyApplied
- `config/otp-national/osm-patches.osc` + `runner/apply_osm_patches.sh`: 새 footway -495001(11197892119 ↔ 11139418710). 원본 pbf 는 그대로, 새 pbf 를 `OTP_OSM` 으로 넘긴다(build_otp_graph.sh 무변경 — 7호선 브랜치와 충돌 회피). 참조 node 가 원본에 없으면 실패
### 검증
- 운영 입력 zip 에 보정 적용(읽기만) → `tools/transit-routing-benchmark/data/input/national-nojeju-202503-shaped-gbis-busrt-entrances-subwayfix.gtfs.zip` sha256 5c87ce76…6664. 입력 대비 좌표 바뀐 행은 stops 4215 1행·shapes 4행뿐. 그 밖 stops 9행·trips 15행·stop_times 30 trip 은 기존 PR-G1 op(이름 바꾸기·급행 보정), transfers·routes·calendar 등은 바이트 동일. trip 수 320,594 그대로, 앞지르기 0
- 작은 그래프(운영 jar 9dbfb229, OSM 2개 bbox + 공항철도 trip 312개만): 서울역 좌표(126.9707, 37.5547)→공덕 공항철도 도보 1,888 m(28분) → 661 m(13분). 서부 청파로 출발 316 m 그대로. 인천공항2터미널 실제 좌표 ↔ 1터미널: 경로 없음 → 도보 1 m + 공항철도 5분
### 함정
- `--from-zip` 재빌드는 출구 단계(2c)를 건너뛰어 4215 에 `VST_`/출구가 생기지 않는다 — "인천공항2터미널역" 이름 검색은 역 id 가 아니라 좌표로 간다(이제 좌표가 맞아 탈 수 있다). 출구까지 원하면 전체 빌드 때 entrances 단계를 다시 돌릴 것
- 1터미널→2터미널 shape 는 여전히 직선(약 2.9 km). 그림만 거칠고 시간표는 그대로
### 재빌드 명령(7호선 보충과 같이)
- `runner/apply_osm_patches.sh data/input/south-korea-260929-nojeju.osm.pbf config/otp-national/osm-patches.osc data/input/south-korea-260929-nojeju-osmfix.osm.pbf` 뒤 `OTP_OSM=data/input/south-korea-260929-nojeju-osmfix.osm.pbf runner/build_otp_graph.sh --profile national --from-zip … --add-trips … --subway-corrections config/otp-national/subway-corrections.json …`. 서버 8cd67f40(직통 제외)과 같이 배포

## 2026-10-22 7호선 하행 빠진 trip 채우기 (#385, fix/line7-down-trips)
### 확정
- KTDB 원본(`202503_GTFS_DataSet`)부터 `RR_ACC1_S-1-07-1D` 75편(전부 16:00 이후) vs `-1U` 204편. 우리 단계 문제 아님. 다른 수도권 RR_ACC1 44쌍은 균형
- 서울 시간표 API(`SearchSTNTimeTableByIDService`, WEEK_TAG 1, 7호선 53역 × 상·하행, 2026-10-22 받음)가 KTDB 와 **초 단위까지 같다**: 상행 204/204, 하행 75/75 짝(첫 출발·역별 시각 차 p50/p90/max 모두 0초, 정차역 목록 동일). INOUT_TAG 2 = 장암→석남 = 1D. 역 매핑은 이름이 아니라 코드: API `STATION_CD` == GTFS `RS_ACC1_S-1-{code}` (53/53, 까치울~석남 3753~3763 포함)
- API 하행 216편 − KTDB 짝 75 = **141편 추가**(05~16시). 시작 시각 분포 05:11 06:16 07:23 08:18 09:9 10:11 11~15:10 16:10 17:16 18:11 19:11 20:10 21:7 22:6 23:5 24:2 — 상행과 비슷
- 도구: `runner/seoul_timetable_trips.py fetch|build`(API → 캐시 → 데이터 파일, 짝짓기 검증 수치를 파일 `validation` 에 기록), `runner/add_missing_trips.py`(새 2g 단계), 데이터 `config/otp-national/added-trips/line7-down-weekday.json`(출처 URL `{KEY}` 자리표시, 받은 날, WEEK_TAG; 키 없음). trip id `RR_ACC1_S-1-07-1D_T{열차번호}`
- trip 은 같은 노선 기존 trip 을 틀로 쓴다: 같은 정차 목록이면 가장 가까운 출발 trip 의 trips 행(service B1·shape_id)과 seq·승하차·shape_dist 복사(123편). 1D 에 없는 패턴(온수→석남 13, 신풍·내방·청담·태릉입구·건대입구→석남 각 1)은 장암→석남 trip(`shp_1_424`)의 연속 구간을 잘라 1..n 재번호, 첫/끝 승하차는 틀 첫/끝 행, shape_dist 는 그 shape 위치 그대로(18편)
- `build_otp_graph.sh --add-trips <json>`(반복 가능): 2d 다음 2e 앞, 접미사 `-addtrips`, 리포트 `added-trips-report.json`. `--from-zip` 단독 사유로도 인정
### 함정
- KTDB 는 서비스가 `B1`(매일) 하나 = 평일 시간표를 주말에도 쓴다(상행도 평일 API 와 일치). 주말 실제 편수는 약 20% 적다(장암 85→77, 도봉산 198→159, 온수 212→162). 이번 추가도 평일 기준 — 다른 노선과 같은 정책
- 03:00 전 출발은 전날 운행일(24:xx), 자정 넘는 시각은 24:xx 로 이어 붙인다. 7호선엔 통과 행(ARRIVETIME 00:00:00) 0건
### 검증
- `python3 -m unittest discover -s runner -p 'test_*.py'` → 106/0 (신규 test_add_missing_trips 11)
- 운영 입력 zip(0d491355…)에 2g: trip 320,594→320,735, stop_times +6,158행, 패턴 안 추월 쌍 135 검사 0, 다시 적용 → 141 alreadyApplied·바이트 동일. 출력 `data/input/national-nojeju-202503-shaped-gbis-busrt-entrances-addtrips.gtfs.zip` sha b9487184…
- 독립 점검: trip id 유일, stop_times 묶음 = trips 수, 1D 216/1U 204, 시각·seq·shape_dist 증가, stop·shape 존재, 첫/끝 승하차 0/1·1/0, calendar B1
- 이어서 2e(subway-corrections) 적용 → 이전 빌드와 같은 변경(stops 9, trips 15, stop_times 30 trip), trip 수 가드 통과
- 7호선만 뽑은 작은 피드로 OTP(운영 jar 9dbfb229) `--build`: 420 trip, StopTimes 검증 이슈 0, |Patterns| 29(기존 23 + 1D 새 패턴 6)
### 미결
- 그래프 재빌드·배포 안 함. 다음 빌드: `runner/build_otp_graph.sh --profile national --from-zip data/input/national-nojeju-202503-shaped-gbis-busrt-entrances.gtfs.zip --add-trips config/otp-national/added-trips/line7-down-weekday.json --subway-corrections config/otp-national/subway-corrections.json --calendar-end <빌드일+2개월> --thresholds config/otp-national/shape-gate-thresholds.json --modes bus,subway --graph-version …-addtrips…`

## 2026-10-22 그래프 재빌드·배포 — 7호선 하행 보충 + 공항철도 보정 (#385, #495)
### 배포
- graphVersion `national-nojeju-202503-cal20260729_20261222-otp278-shaped-gbis-alllines-busrt-addtrips-subwayfix-osmfix-g9910d427f7d3`(해시 = 직전 e58b47ba1c66 + added-trips json + add_missing_trips.py + 보정 json + apply_subway_corrections.py + osm-patches.osc + osmfix pbf + extend_calendar.py + "20261222", 구분자 없이 이은 sha256 앞 12자)
- graph.obj sha `08bafaaa…1d0a` 920,975,160 B, coverage-index sha `73fc352e…fe80`(shapeOk 319,165, degraded 0), bundleHash `9f0775b9…`(`verify_release_bundle.py` OK). 빌드 20m06s(OTP 10m59s)
- |Stops| 219,766 그대로, |Patterns| 30,246 → 30,252(+6, 7호선 1D 새 패턴), |E| +34(OSM 이음)
- 운영 교체 2026-10-22 17:56(OTP 재생성 55초) → api·worker `8822e311`(#518 직통 제외) 17:57. compose 백업 `*.bak-20261022-175634-pre-addtrips`, jar 백업 `app.jar.bak-20261022-175745-pre-8822e311`. 옛 그래프 디렉터리는 남겨 둠
- 운행일 2026-10-21..12-22(63일), serviceTimeRange 끝 12-23 00:00 KST. **다음 만료 2026-12-22**
### 검증(운영)
- 노원→학동 09:00: 7호선 하행 34분 1위(전: 7호선 없음). 서울역 좌표→인천공항1터미널: 공항철도 본선 도보 661m, wayCode 1(전: 6001 버스). →인천공항2터미널(실좌표): 공항철도 직행 76분 1위. 직통(NATE971) 경로 없음
- OTP 메모리 3.82/4.395 GiB(전 3.88), ERROR 0, Full GC 0
### 재빌드 명령(다음 번)
- `runner/apply_osm_patches.sh data/input/south-korea-260929-nojeju.osm.pbf config/otp-national/osm-patches.osc data/input/south-korea-260929-nojeju-osmfix.osm.pbf` 뒤 `OTP_OSM=data/input/south-korea-260929-nojeju-osmfix.osm.pbf runner/build_otp_graph.sh --profile national --from-zip data/input/national-nojeju-202503-shaped-gbis-busrt-entrances.gtfs.zip --add-trips config/otp-national/added-trips/line7-down-weekday.json --subway-corrections config/otp-national/subway-corrections.json --calendar-end <빌드일+2개월> --thresholds config/otp-national/shape-gate-thresholds.json --modes bus,subway --graph-version …`

## 2026-10-22 급행 역 사이 침묵에 링을 멈추지 않음 (#497, fix/express-blind-segment)
### 문제
- 1호선 급행 녹화 재생(#520)에서 경부 A급행 1948 금정→영등포 링이 110초 STALE(안양→가산디지털단지 3분 + 가산·구로 뒤 각 1분 안팎). 원천이 역 사이에서 말이 없다:
  - 위치 API 는 코레일 구간에서 출발(2)을 내지 않는다(녹화 1호선 코레일 구간 행 18,355건 중 2 = 0, 서울 지하 구간은 721건). 역 도착 행이 원천 시각 그대로 다음 역 진입까지 반복된다
  - 급행이 지나치는 역에는 행이 없다(9호선과 다름). 안양 도착 행 5분 반복 → 2분 사라짐 → 가산디지털단지 진입
  - 도착 API 도 같은 원천 시각으로 멈춰 있고, 구로~용산 정차역에는 1948 행이 아예 없다 → 위치만 남아 `freshness-window`(2분)에 낡음
### 바꾼 것
- `SubwayRingCalculator.blindExpressRun`: 관측이 없거나 낡았을 때, 지나치는 역이 있는 체인(급행)이고 같은 구간 직선을 그리던 중이면 STALE 대신 직선을 예정 + `late-grace` 까지 잇는다(보간 유효기간도 예정 뒤로). 넘으면 LATE 로 상한(0.90)에서 기다리고, LATE 뒤 `stale-source-max-age`(240초)까지도 아무것도 없으면 STALE. 진입 직선(APPROACH)·이미 STALE·일반 열차는 그대로
### 검증
- 단위 3건(`SubwayRingCalculatorPassingTest`: 직선 유지, LATE → STALE, 일반 열차는 STALE)
- 녹화 재생 STALE: 1948 110초 → 0, 1171·9712·9226 0 그대로. 하차 예정 평균|e| 1948 87 → 79초, 나머지 같음. 재생 단언에 "1호선 급행 STALE 없음" 추가
- 전체 `./gradlew test` 3864건 — 실패 3건은 #518 뒤 main 의 `RerouteRemainingPathOtpIT`(별도 #521)
### 미결
- 급행 실측 구간 시간(2단계): `SubwaySegmentTimeRecorder` 는 일반 열차만 표본으로 쓴다. 1948 안양→가산디지털단지 링 직선은 약 9분, 실제 7분 7초
- GPS 보조(3단계)는 jette-app 이슈

## 2026-10-22 급행 실측 구간 시간 (#497 2단계, feat/express-segment-time)
### 문제
- 급행 링 직선·하차 예정은 OTP 급행 패턴의 GTFS 시간이다. 1948 안양→가산디지털단지 직선은 약 9분, 실제 도착 → 도착 7분 34초(2026-10-21 녹화). 일반 구간 실측(`SubwaySegmentTimeRecorder`)은 도착 API "전역 출발 → 도착"이라 급행을 일부러 뺐고, 1호선 코레일 급행은 출발을 안 알리고 도착 API 가 구로~용산에 그 열차 행을 내지 않아 그 방식으로는 못 잰다
### 바꾼 것
- `SubwayExpressSegmentTimeRecorder`(worker, 위치 추적기 `observeOne` 에서 인접 여부 전에 부름): 급행(번호·directAt 분류) 열차가 어느 역에 도착(1)하면 그 열차의 직전 도착 역 → 이 역 시간을 표본으로 남긴다. 30초~25분만. 열차별 직전 도착은 메모리(2000건 넘으면 25분 넘은 것 정리)
- Redis `subway:xseg:{line}:{dir}:{from}:{to}` list 최신 9개, TTL 7일(`RedisSubwayExpressSegmentTimeAdapter`)
- `SubwayRingUpdateService.typicalOf`: 급행 체인이면 표본 3개 이상일 때 중앙값으로 정차+운행을 맞춘다(정차 = 계획값 또는 기본 30초, 운행 = 중앙값 − 정차, 하한 30초)
- `SubwayRingAlightingEstimator`: 급행 체인이면 남은 구간도 링과 같은 구간 시간으로 더한다(한 구간이라도 모르면 GTFS 도착 간격)
### 함정
- 처음엔 도착 → 다음 역 진입으로 쟀다. 하차 예정은 구간 합이라 구간마다 진입 → 도착(20~40초, 구로 100초)이 빠져 1948 재생에서 75초 일렀다. 양 끝을 도착으로 맞췄다
- 9호선 급행은 지나치는 역에도 도착을 내 (지나치는 역, 정차역) 표본이 생긴다. 링은 이웃 정차역 쌍으로만 찾으므로 안 쓰인다
### 검증
- 단위: 기록기 3, 하차 예정 1(급행 구간 합·모르면 계획 간격), 추적기 22 그대로. Redis 계약 IT 2
- 녹화 재생: 1948 에 자신의 실측을 표본으로 넣으면 하차 예정 평균|e| 79 → 20초(치우침 +4초, 마지막 구간 59 → 34초). 표본 없는 재생 4건은 전과 같음(배선 시험 — 표본이 그 열차 자신의 값)
- 전체 `./gradlew test` 3871건, 실패 3건은 #521
### 미결
- 운영 표본이 쌓이는 속도·분포는 배포 뒤 Redis `subway:xseg:1001:*` 로 본다. 주말·출퇴근 차이를 가르지 않는다(최신 9개 중앙값)

## 2026-10-22 급행 카탈로그 열차번호 주간 점검 (#497 후속, feat/express-catalog-drift)
### 왜
- 카탈로그는 1호선·4호선 급행을 열차번호로 가른다(`trainNoAuthoritative`). 번호 → 급행 규칙은 공식 문서가 없다(코레일 급행 안내·경인 급행 보도자료·광역철도 시간표 페이지·사규 목록에 없음, 위키 자료만 대역을 적음). 카탈로그 번호는 서울 시간표 API 에서 열차별 정차·통과로 모은 결과라 시간표 개정 때 바뀔 수 있다. 일반 열차가 급행 번호대에 들어오면 급행으로 보고 정차역을 잘못 센다
- 실측 대조(2026-10-21 밤 위치 123편, 10-22 낮 도착 1호선 451·4호선 268·경의중앙 155편): 범위 안 = 급행, 범위 밖 = 일반으로 모두 맞음(1605 경원 급행이 각역 구간에서만 보인 1건 제외)
### 바꾼 것
- `fetch_trainnos.py --json` 에 `weeks`·`seenTrainNos`(노선별 시간표에 나온 번호 전부) 추가
- `check_catalog.py`: 서비스별 (1) 시간표상 급행인데 카탈로그 번호 밖 (2) 카탈로그 번호인데 그 급행 정차가 아님 (3) onlyTrains 예외 정차 차이 (4) 급행 표시인데 어느 서비스도 아님(allStopTrains 제외). 종료 0/1/2(판정 불가). 단위 7건
- `.github/workflows/express-catalog-check.yml`: 월 09:00 KST·수동·관련 PR. 다르면 라벨 `express-catalog-drift` 이슈 생성 또는 댓글, 다시 맞으면 닫음. PR 에서는 다르면 실패. 키는 repo secret `SEOUL_SUBWAY_MASTER`(VPS env 에서 바로 넘김, 출력 없음)
### 검증
- VPS 에서 `--weeks 1,2,3` 기준선: 5개 서비스 모두 일치(역 코드 누락 0, 1001 986·1004 475 번호)
- 합성 차이(카탈로그 밖 급행·번호대 침입·새 급행 표시) → 종료 1 과 항목별 본문
### 범위 밖
- 9호선·수인분당·경춘(`kind` 만)과 경의중앙(번호 범위지만 비권위)은 이 점검이 보지 않는다 — 실시간 급행 표시로 가른다

## 2026-10-26 장애 알림 Grafana → Slack (feat/grafana-slack-alerts)
### 왜
- 관측 3축(Loki·Prometheus·Tempo)은 있는데 알림 규칙 0개 — 장애는 사람이 대시보드를 열어야 보였다. FastAPI+RAG+AI 분석은 다음 단계이고 알림 경로에는 넣지 않는다(분석기가 죽어도 알림은 가야 한다)
- VPS 메모리 실측(10-26): 7.7G 중 available 1.7G, 14일 최저 255MiB(10-21), OTP 힙 실사용 3.1~3.3G / Xmx 3.5G(줄일 여지 없음). 분석기는 외부 LLM API + 컨테이너 상한 256m 전제로만 가능, 로컬 모델·벡터 DB 컨테이너 불가
### 바꾼 것
- `ops/observability/grafana/provisioning/alerting/` contact-points(Slack Incoming Webhook `$SLACK_ALERT_WEBHOOK_URL`)·policies(alertname 묶기, 반복 1h)·rules 5개(메모리 부족·컨테이너 다운·api 5xx·ERROR 로그 급증·OTP 호출 실패). 문턱값 근거는 rules.yaml 머리말과 README
### 함정
- 파일에서 규칙을 빼도 Grafana DB 에서 안 지워짐 ← file provisioning 은 upsert 만 / 가드: `deleteRules` + `POST /api/admin/provisioning/alerting/reload` (임시 규칙 제거로 확인)
- provisioning 파일의 `$VAR` 는 env 치환된다(웹훅 URL 치환·발송 성공으로 확인) → 템플릿 `$values`/`$labels` 도 먹힐 것(추론, 직접 깨뜨려 보진 않음) / 가드: `.Values`/`.Labels` 만 사용
- 실패 카운터(5xx·OTP outcome≠SUCCESS)는 프로세스 재시작 뒤 첫 실패 때 시리즈가 생긴다 → 평시 NoData(=OK 로 둠), increase() 는 새 시리즈의 첫 1건을 못 셀 수 있다(문턱 3건이라 감수)
- receivers API `lastNotifyAttempt` 는 group_wait(30s) 지나야 찍힘 — 직후에 보면 0001-01-01 이라 미발송으로 오진하기 쉽다
- env_file 바뀌면 컨테이너 재생성 필요. `--no-deps` 로 loki·prometheus·tempo 는 안 건드림(VPS compose 는 git 아님, drift 주의)
### 배포
- 2026-10-26 15:31 VPS 반영(scp alerting/ 3파일 + grafana 재생성). env `SLACK_ALERT_WEBHOOK_URL` 추가. 백업: `/root/apps/observability-backups/grafana.env.bak-20261026-pre-slack`, `grafana-provisioning-20261026-pre-alerting.tgz`. 마이그레이션 없음, 앱 영향 없음
### 검증
- provisioning 로그 오류 없음, 규칙 5개 health=ok, 템플릿 렌더 확인(메모리 1733MiB)
- 임시 규칙 `vector(42)` → Slack 발송 15:33:03 KST 209ms 오류 없음, 요약에 42 렌더 → deleteRules 로 제거, 남은 규칙 5개 확인
- Grafana 메모리 104MiB 그대로
### 미결
- VPS 자체 사망은 못 잡음(Grafana 동반 사망) → 외부 heartbeat 별건
- `SubwayArrivalEventBatchService` "Phase A failed … skipping Phase B/C/Truth" 가 10-24·25·26 04:30 매일 ERROR 1건 — 문턱(5건/5분) 아래라 안 울림, 원인 미조사

## 2026-10-26 장애 알림 AI 분석기 PR-1 수집기 (feat/alert-analyzer-collector)
### 확정
- 플랜 `docs/plan/alert-analyzer/PLAN.md`(L). 사용자 결정: 모델 Sonnet 5.5, Slack 은 알림 스레드 답글. Opus 독립 검토(블로커 3, 주요 5) 반영표는 PLAN §0.1
- 알림 경로에 AI 를 넣지 않는다: Grafana contact point 에 slack 연동과 webhook 연동을 나란히 둔다(분석기 장애 ≠ 알림 장애)
- NEW/SPIKE 는 **로거 단위 정확 집계**(LogQL metric)로만 판정. 템플릿은 `line_format "{{.message}}"` 로 메시지만 작게(창 100, 기준선 300) — 잘린 표본 개수로 판정하지 않는다. 기준선 표본이 잘렸고 못 찾았으면 `baseline_seen=None`(모름)
- 분석 대상에서 빼는 것: resolved, `DatasourceError`/`DatasourceNoData`, `app="alert-analyzer"`(자기 ERROR 루프), 시작 10분 넘은 알림(재시작으로 기억을 잃은 뒤 1시간 반복 알림 재분석 방지)
- HTTP 는 `httpx2`(anthropic 1.x 와 같은 스택, Starlette TestClient 도 `httpx` 를 deprecated 로 경고). 플랜 초안의 "httpx 대체" 안은 버림
- `mem_limit 192m`: 로컬 idle RSS 40~46MiB 실측. 운영 실측 후 조정
### 함정
- **운영 Loki 에 서울 지하철 도착 API 키가 평문** ← `SeoulSubwayApiAdapter` 가 `uri.getPath()`(=`/api/subway/{KEY}/json/…`)를 WARN 으로 찍음. 7일 표본 200줄 중 112줄이 `SEOUL_SUBWAY_ARRIVAL` 값 포함(값 비교로 확인, 출력 안 함) / 가드: 마스킹 `url_path_secret`(영문+숫자 섞인 16자+ 경로 세그먼트), fixture 는 `scripts/check_no_secrets.py` 로 VPS env 값 대조. 앱 쪽 로그 수정은 별건
- 템플릿화(숫자→#)가 마스킹보다 먼저면 키의 영문 부분이 새어 나간다(16자 규칙이 `#` 때문에 안 걸림) / 가드: 원문을 받자마자 `mask()` → 그다음 `normalize_template()`. 회귀 테스트 `test_key_in_raw_message_never_reaches_template`
- 경로 마스킹이 `realtimeStationArrival` 같은 긴 영문 엔드포인트까지 지움 ← 16자 영숫자만 봄 / 가드: 영문과 숫자가 **둘 다** 있는 세그먼트만
- `--no-access-log` 를 줘도 접근 로그가 찍힘 ← uvicorn 은 `uvicorn.access` 로거의 `hasHandlers()`(상속 포함)로 판단하는데 JSON 로깅 설정이 루트로 propagate 시킴 / 가드: `uvicorn.access` 는 handler 비우고 `propagate=False`, 테스트로 고정. 안 막으면 30초 healthcheck 가 Loki 에 쌓임
- Grafana webhook `startsAt` 은 나노초(`…20.945744196Z`) / 가드: before-validator 로 마이크로초까지 자름, 실 payload fixture 테스트
- 루트 `.gitignore` 의 `env/*.env` 는 루트 `env/` 만 막는다 → `ops/observability/env/alert-analyzer.env` 를 명시 추가
- VPS 관측 compose 는 repo main 과 다르다(Prometheus 에 `127.0.0.1:9090` 포트, OTP 콘솔용). 서비스 블록만 넣고 통째로 덮지 말 것
- `docker exec` 에 stdin 을 넘기려면 `-i` 필수(없으면 빈 본문 → 400 으로 오진)
### 좌표
- 실 payload: `alert-analyzer/fixtures/grafana_webhook_firing.json`(Grafana receivers test API → 임시 수신 컨테이너, 정리 완료). Bearer 헤더 전달 확인, `values` 는 refId 키
- 키 로깅 위치: `src/main/java/.../subway/SeoulSubwayApiAdapter.java:447,454`
### 검증
- `docker run ghcr.io/astral-sh/uv:python3.12-bookworm-slim uv run --frozen --extra dev pytest -q -W error::DeprecationWarning` → 75 passed
- 로컬 이미지 빌드 + 컨테이너 스모크: webhook 202 `{"queued":1}` → 워커 DRY_RUN 요약 로그, 소스 불통 시 `collection_errors` 기록, 접근 로그 없음, RSS 46MiB
- fixture 5건 캡처(VPS observability 네트워크 임시 컨테이너, 정리 완료) → `check_no_secrets.py` 33개 env 값 × 5파일 0건, 토큰 패턴 grep 0건
  - 규칙 실제 발화 여부: subway-api-503(10-23 19:01) 넘음 / api-5xx-deploy(10-20 12:23) 넘음 / otp-fail-deploy(10-20 12:24) 넘음 / memory-low-1021(10-21 19:49) **안 넘음**(1분) / quiet 거짓 알림
  - ~~PLAN 초안의 otp-fail-deploy 10-22 17:57~~ 틀림 — OTP 실패 폭주는 10-20 12:24 배포(api·worker·otp 동시 재시작) 때
### 미결
- contact point webhook 연동은 PR #526(알림 파일) 머지 후. #526 머지는 자동 모드 분류기가 막아 사용자 판단 대기
- 배포(GHCR 이미지 → VPS)는 이 PR 머지 후
- (추가) #526 머지(05a79c56, 사용자 지시) 후 리베이스 → contact point `slack-alerts` 에 webhook 연동(`alert-analyzer`, Bearer `$ANALYZER_WEBHOOK_TOKEN`, `disableResolveMessage: true`) 추가. 위 미결 1번 해소. 리베이스 때 이 노트 끝이 #526 노트와 append 충돌 → 두 절 모두 유지

## 2026-10-26 장애 알림 AI 분석기 PR-1 배포 기록 (PLAN §6-8 에서 옮김)
### 배포
- 2026-10-26 18:14~18:24 KST. #526 05a79c56, #527 33e2c64f 머지 → GHCR 빌드 성공 → VPS
- 백업 `/root/apps/observability-backups/observability-20261026-181414-pre-alert-analyzer.tgz`(compose·env·provisioning)
- 토큰은 VPS 에서 `openssl rand -hex 32` 로 만들어 `env/grafana.env`·`env/alert-analyzer.env` 에 넣음(출력 안 함, 해시로 일치 확인). 두 파일 600
- VPS compose 에 서비스 블록만 삽입(diff 는 추가 줄만), `docker compose config -q` 통과 → `up -d --no-deps alert-analyzer` → healthy, RSS 42~45MiB, `oom_score_adj=500`, 상한 192m
- contact-points.yaml 반영 + grafana `--no-deps --force-recreate` → provisioning 오류 없음, 연동 2개(slack, webhook `disableResolveMessage=true`)
### 검증
- (a) 분석기 켜짐: 임시 규칙 A → slack·webhook 18:20:50 둘 다 오류 없음, 분석기 DRY_RUN 요약(수집 오류 0, 0.13초)
- (b) 분석기 정지: 규칙 B → slack 18:22:06 정상, webhook 만 `lookup alert-analyzer … server misbehaving` 실패 → **분석기가 죽어도 Slack 알림은 간다**. 임시 규칙 2개 `deleteRules` 정리, 규칙 5개만 남음
### 함정
- 임시 규칙 파일 들여쓰기(rules 아래 6칸)가 틀리면 provisioning reload 500 — 기존 설정은 유지됨
### 미결
- Tempo 컨테이너 15시 179MB → 18시 700MB, 메모리 상한 없음. 호스트 available 992MB. 분석기 무관(Tempo 안 읽음), 별건

## 2026-10-26 장애 알림 AI 분석기 PR-2 분석과 Slack (feat/alert-analyzer-llm-slack)
### 확정
- 사용자 지시: API 키 없이 코드부터. LLM·Slack 은 가짜 전송(httpx2 MockTransport)으로 테스트, 실 API 평가는 키 발급 + 비용 승인 후
- `uv add "anthropic>=1"` 이 **anthropic 2.3.0** 을 잡았다(PLAN 은 1.x 가정). 설치본 시그니처로 확인: `client.beta.messages.parse(betas=[...], fallbacks="default", output_format=Model, output_config={"effort": ...})` 지원, `fallbacks` 타입 = 목록 | `"default"`, 베타 목록에 `server-side-fallback-2026-07-01` 있음. parse 는 `output_config` 에 format 을 합쳐 보내므로 effort 와 같이 써도 충돌 없음
- **dry run 이 항상 이긴다**: `ANALYZER_DRY_RUN=true` 면 `create_app(live=...)` 로 단계를 넣어도 LLM·Slack 을 부르지 않는다(테스트 `test_dry_run_wins_over_injected_live_stages`). false 는 `ANTHROPIC_API_KEY`·`SLACK_BOT_TOKEN`·`SLACK_CHANNEL_ID` 가 없으면 기동 거부(첫 알림 때가 아니라 기동 때 실패)
- `Settings` 의 비밀 필드는 `repr=False` — Settings 를 로그에 찍어도 키가 안 나온다
- 하루 상한은 LLM 이 실패해도 1건으로 센다(실패 반복이 비용 폭주로 번지지 않게). 상한 도달 안내는 그 알림 스레드에 하루 한 번
- Slack 실패는 로그만 남기고 삼킨다(알림 자체는 이미 갔다). LLM 실패는 스레드에 "AI 원인 분석 실패: 사유" — 사유 문자열은 SDK 예외 메시지가 아니라 우리가 만든 고정 문구(키·요청 본문 유출 방지)
- 평가 케이스는 yaml 대신 `eval/cases.toml`(표준 `tomllib`, 의존성 추가 없음). 교란 케이스 `subway-503-with-restart` = 실제 503 로그 + 지어낸 api 재시작(`synthetic_context = true`). 규칙 비교선은 이 케이스를 틀리게 만들어 둠
- Grafana 링크는 Explore(Loki, 알림 창, api/worker WARN|ERROR). Slack 링크 안의 `&` 도 `&amp;` 로 이스케이프
### 함정
- `messages.parse` 는 응답 text 를 받자마자 Pydantic 으로 검증한다 → 모델이 출력 도중 거절하거나 max_tokens 로 잘리면 `stop_reason` 을 보기 전에 `pydantic.ValidationError` 가 난다(SDK `lib/_parse/_response.py`). 출력 전 거절은 content 가 비어 `parsed_output=None` / 가드: ValidationError 를 따로 잡아 "응답 형식 오류", 그다음 stop_reason 확인
- **idle RSS 45 → 88MiB** ← `anthropic` SDK import(전 타입 pydantic 모델). dry run 에서도 import 됨. 분석 1회 피크 +10MiB(목업 응답 5회, `ru_maxrss` 75→85MB). 상한 192m 은 유지, 운영 실측 후 재검토
- Explore URL 형식(`schemaVersion=1&panes=…`)은 Grafana 10+ 형식으로 썼고 **실제 열어 보진 않음** → PR-3 실물 확인 때 링크 클릭 확인
- `conversations.history` 는 최신순. 같은 지문 메시지가 여러 개면(1시간 반복 알림) 가장 오래된 것=첫 알림을 스레드로 고른다. 우리 답글에 지문을 넣지 않는다(다음 검색에 걸리지 않게)
### 좌표
- LLM 호출 `alert-analyzer/analyzer/llm.py` `Analyzer.analyze`, 근거 검증 `check_evidence`, 프롬프트 `analyzer/prompts/system.md`
- Slack `analyzer/slack.py` `render`/`SlackClient.reply`, 배선 `analyzer/worker.py` `process(live=…)`, `analyzer/app.py` lifespan
- 평가 `alert-analyzer/eval/{cases.toml,run_eval.py}`
### 검증
- `docker run ghcr.io/astral-sh/uv:python3.12-bookworm-slim uv run --frozen --extra dev pytest -q -W error::DeprecationWarning` → **124 passed** (PR-1 75 + 49)
  - LLM 은 실제 `anthropic.AsyncAnthropic` + httpx2 MockTransport 로: 요청 계약(경로, `anthropic-beta: server-side-fallback-2026-07-01`, `fallbacks:"default"`, effort medium, json_schema), refusal·잘린 JSON·시간 초과·HTTP 529 → `LlmFailure`
  - Slack: 스레드 찾기 3경우(바로, 10초 뒤, 못 찾음 → 별도 메시지), `ok:false` 오류에 토큰 없음, 이스케이프, 3,000자 자르기
  - 평가 라벨의 must-cite id 가 각 fixture 에 실제로 있는지 테스트로 고정(라벨 오타 방지)
- 로컬 이미지 빌드 → dry/live(가짜 키) 둘 다 기동·healthz 200, RSS 88MiB
- `python -m eval.run_eval`(--yes 없음) → "6 cases … estimated ≤ $0.24", API 호출 없음
### 미결
- 실 API 평가: 사용자 API 키 + 비용 승인 후 `--yes`. 결과(적중·비교선·must-cite·없는 근거율·토큰·지연)를 여기 `### 검증` 에. 비교선보다 낫지 않으면 그대로 기록하고 진행 여부 결정
- 평가 정답 라벨 6건 사용자 확인(특히 memory-low = "원인 불명"이 정답, quiet = 가설 없음)
- 프롬프트는 평가 전에 동결 — 평가 결과 보고 고치면 sha 가 바뀐 것으로 기록
- (추가, 독립 리뷰 반영 2026-10-26) Opus 서브에이전트가 diff 를 따로 읽고 SDK 설치본·탐침 스크립트로 확인. 중 2건, 하 4건 → 전부 반영:
  - ~~headline 은 모델 것 그대로~~ → **근거 검증이 headline 을 건너뛰었다**: 지어낸 근거로 가설이 다 버려져도 "OTP 힙 고갈 OOM (확실)" 같은 모델 headline 이 굵게 첫 줄에 나갔다 / 가드: 가설이 다 버려지면 고정 문구 `원인 불명 — 근거로 확인된 가설 없음`, 1순위만 버려지면 남은 1순위의 cause 를 headline 으로. 모델 원문은 `model_headline` 으로 로그·평가에만
  - **history 오류가 답글을 통째로 버렸다**(권한 `groups:history` 누락·`not_in_channel`·rate limit·5xx) ← `find_thread` 의 `SlackError` 가 `post()` 전에 빠져나감 / 가드: 찾기 오류는 WARN 로그 후 "못 찾음"으로 보고 별도 메시지. 테스트 `test_history_failure_still_posts_a_standalone_message`
  - timeout 60s → 120s: Sonnet 5.5 는 사고가 항상 켜져 있고 비스트리밍은 다 끝나야 응답이 온다. SDK 는 timeout 도 재시도(최대 3회 과금 가능) → 평가 `elapsed_s` 로 재확인
  - Slack 이 HTTP 200 + JSON 아닌 본문 → `JSONDecodeError` 가 `_notify` 를 빠져나가 "analysis failed" ERROR 로 찍혔다 / 가드: `SlackError("response is not JSON")`. LLM 쪽도 마지막에 `anthropic.AnthropicError` 를 잡아 `LlmFailure`
  - history `limit` 15 → 50(내부 앱은 999 까지 허용, 페이지네이션은 안 함)
  - 비용: 거절 뒤 대체 모델로 넘어가면 앞 시도도 과금되는데 top-level `usage` 엔 마지막 시도만 있다 → `usage.iterations`(`message`/`fallback_message`) 합산, 모델별 단가표 `PRICES`. 평가 `--model` 은 단가표에 있는 모델만
  - 확인된 정상(리뷰): worker 루프는 CancelledError 외 전부 잡음, lifespan 종료 순서, dry run 우선, 비밀값 비노출, `_fit` 5,000회 퍼징에서 3,000자 초과·깨진 엔티티 0
- (추가 검증) 리뷰 반영 후 `pytest -q -W error::DeprecationWarning` → **129 passed**
- (배포 준비 2026-10-26 22:09) 사용자가 Anthropic API 키를 대화에 붙여 넣어 전달 → 무료 `GET /v1/models` 로 유효 확인(200, 14개, `claude-sonnet-5-5` 있음) → VPS `env/alert-analyzer.env` 에 `ANTHROPIC_API_KEY` 추가(stdin 으로 전달, 600 유지, sha256 앞 12자 로컬과 일치). 백업 `/root/apps/observability-backups/alert-analyzer.env.bak-20261026-220952-pre-anthropic`. 컨테이너는 재생성 안 함(DRY_RUN=true, 운영 이미지는 PR-1 이라 키를 안 읽음). 키가 대화 기록(로컬 jsonl)에 평문으로 남음 → 켜기 전 재발급 권고
- (평가 실행 2026-10-26, 사용자 승인: 비용·라벨 그대로) `uv run python -m eval.run_eval --yes --out eval/results-20261026.json`, `claude-sonnet-5-5` effort medium, 프롬프트 sha256 `99375fdd02aa`(동결)
  | 케이스 | 정답 | LLM | 규칙 비교선 | 입력/출력 토큰 | 지연 | 비용 |
  |---|---|---|---|---|---|---|
  | subway-api-503 | external_api | ✅ external_api | ✅ | 9,809 / 488 | 6.6s | $0.025 |
  | api-5xx-deploy | deploy_restart | ✅ deploy_restart | ✅ | 5,714 / 770 | 6.6s | $0.019 |
  | otp-fail-deploy | deploy_restart | ✅ deploy_restart | ✅ | 5,706 / 680 | 6.2s | $0.018 |
  | memory-low-1021 | 원인 불명 | ✅ 가설 0개 | ✅ | 3,684 / 50 | 3.0s | $0.008 |
  | quiet | 가설 없음 | ✅ 가설 0개 | ✅ | 3,755 / 48 | 1.7s | $0.008 |
  | subway-503-with-restart (합성) | external_api | ✅ external_api | ❌ deploy_restart | 9,850 / 437 | 4.0s | $0.024 |
  - 합계: LLM **6/6**, 규칙 비교선 5/6(교란 합성만 틀림), must-cite 4/4, **없는 근거 0/40**, 실패 0, 비용 **$0.10**, 최대 지연 6.6초
  - 해석: 실제 사례 5건은 단순 규칙도 다 맞힌다. LLM 이 규칙보다 나은 건 (1) 재시작과 외부 장애가 겹친 교란 케이스 (2) 원인 설명과 다음 확인 거리. 표본이 6건(합성 1)이라 일반화 근거로는 약하다 — 운영 알림이 쌓이면 다시 잰다
  - memory-low·quiet 는 모델이 가설을 비우고 headline 만 "…원인 불명" 으로 냈다 → 코드가 고정 문구로 바꿈(의도대로)
  - 지연 최대 6.6초 → timeout 120s 는 넉넉. 재시도로 인한 중복 과금 걱정은 실측상 해당 없음
  - 결과 파일 비밀값 대조: VPS env 35개 값 × 1파일 0건, 토큰 패턴 0건

## 2026-11-03 사용 통계 PR-1 일별 활성 기록 (feat/usage-stats)
### 확정
- 플랜 `docs/plan/usage-stats/PLAN.md`(M). 사용자 결정: Grafana 대시보드 + DAU 서버 기록
- `user_daily_activity`(activity_date KST, user_id) PK, 첫 요청만 `ON CONFLICT DO NOTHING`. `DailyActivityFilter` 는 JwtAuthFilter 뒤, 빈 아님(SecurityConfig 가 new). 기록기는 `@Profile("!worker")` + `usage.daily-activity.enabled`(기본 true) — 없으면 필터도 안 붙음(`ObjectProvider`)
- 요청 스레드 안 막음: 메모리 집합(KST 날짜 바뀌면 비움, 상한 5만)으로 거르고 전용 executor(1스레드·큐 1,000·AbortPolicy). 실패·거절은 WARN 후 집합에서 빼 다음 요청 때 재시도
- 탈퇴 물리 버킷에 추가(`WithdrawService`, 경계 IT PHYSICAL)
### 함정
- 운영 `route_search_log` 는 최근 14일 0행(안 쓰임), `route_search_history` 는 좌표쌍당 upsert 1행 → 검색 횟수 원천이 아님. 대시보드 검색 수는 Prometheus `/api/route/search`
- 운영 naive timestamp(created_at·searched_at)는 KST 벽시계, timestamptz(started_at·ended_at)는 UTC(journey 363: created 07:54 = started 22:54Z)
- `./gradlew test` 를 env 없이 돌리면 전체 컨텍스트 IT 389건이 `${POSTGRES_USER}` 미치환·API 키 placeholder 로 실패(기존 무관, 환경). st-pg(:55432)·st-redis(:56379) 자격 + application.yaml 의 `${UPPER}` 키를 더미로 export 하면 통과
### 검증
- 새 시험: `DailyActivityRecorderTest` 4, `DailyActivityFilterTest` 3, `UserDailyActivityRepositoryIT` 2, `WithdrawalDeletionBoundaryIT` 7 → 16/0
- V74 SQL: st-pg 임시 스키마에서 생성·중복 INSERT 0행 확인 후 ROLLBACK
- 전체 `./gradlew test`(st-pg/st-redis env) **3880/0**. 전체 컨텍스트 IT 중 인증 요청이 st-pg `user_daily_activity` 에 11행 남김(필터 → 기록기 → DB 배선 확인)
### 배포
- V74 는 Flyway 자동(jar 포함). api·worker 교체 필요(worker 는 기록기 없음, 스키마만)

## 2026-11-03 사용 통계 PR-2 Grafana 대시보드 (feat/usage-dashboard)
### 확정
- `grafana/dashboards/usage.json`(uid `nextroute-usage`, 패널 10), 데이터소스 `nextroute-pg`(grafana-postgresql-datasource, `postgres:5432`, db mydatabase, 연결 2), grafana 를 `nextroute` 네트워크에 붙임
- 계정 `grafana_ro`: 3표 SELECT(auth_identity·journey_session·user_daily_activity), `default_transaction_read_only=on`, `statement_timeout=10s`, CONNECTION LIMIT 3. 비밀번호는 파일에 없음(`-v pw` + env `GRAFANA_PG_PASSWORD`)
### 검증
- 운영 읽기 전용으로 비-DAU 쿼리 5개 실행: 2026-10-05~11-03 신규 설치 28·여정 266·여정 사용자 8·완료율 19%, 일별 버킷이 15:00Z(=KST 0시)로 묶임
- DAU 쿼리 5개는 st-pg 임시 스키마(V74 + 예시 행)에서 실행·ROLLBACK
- VPS datasources.yaml = repo main(diff 0) → 새 파일로 덮어도 drift 없음. VPS 관측 compose 는 drift 있으니 grafana 블록에 networks 3줄만 삽입
### 배포
- 운영 DB 에 `CREATE ROLE grafana_ro`(DDL) 필요 — 사용자 확인 후. 순서: 백업 → role → env → compose 3줄 → scp(datasources·usage.json) → grafana `--no-deps --force-recreate`

## 2026-11-03 사용 통계 배포 (#531·#532, 사용자 승인 "둘 다 지금 진행")
### 배포
- 21:26 api·worker `nextroute:20261103-212613-f64caa36`(main f64caa36). 직전 진행 여정 0. jar 2MB×70 조각 업로드, sha256 `1b7b7207…1e0c` 일치. 백업 `app.jar.bak-20261103-212613-pre-f64caa36`(=d7f21ded). 롤백 = 그 jar 복원 + `DEPLOY_REVISION=d7f21ded ./deploy.sh all` 또는 `./deploy.sh rollback-api`·`rollback-worker`
- V74 Flyway 자동 적용(flyway 74 success). 배포 후 5분 api·worker ERROR 0
- 21:28 Grafana: 백업 `/root/apps/observability-backups/observability-20261103-212851-pre-usage-stats.tgz`, `compose.yaml.bak-20261103-212851-pre-usage-stats`. role `grafana_ro` 생성(비밀번호는 VPS 에서 생성해 `env/grafana.env` `GRAFANA_PG_PASSWORD` 에만, 출력 안 함) → compose grafana 블록 networks 3줄(추가만) → datasources.yaml·usage.json 복사 → grafana `--no-deps --force-recreate`
- 되돌리기: tgz 복원 + grafana 재생성, `DROP OWNED BY grafana_ro; DROP ROLE grafana_ro;`
### 검증
- 데이터소스 health "Database Connection OK", 대시보드 uid `nextroute-usage` 로드, 패널 10개 쿼리 전부 오류 없음(DAU 계열 4개는 아직 0행)
- role: CONNECTION LIMIT 3, `{default_transaction_read_only=on,statement_timeout=10s}`, 권한 = 3표 SELECT 만. `SET ROLE grafana_ro` 로 `users` 조회 → permission denied
### 함정
- VPS 적용 스크립트 `set -o pipefail` + `diff | grep` → diff 가 차이 있음(1)으로 스크립트가 중간 종료. role·env·compose 삽입까지만 된 상태에서 나머지를 이어 실행. 다음엔 `diff … || true`
- Grafana `/api/ds/query` 가 오류면 wget 은 본문 없이 실패 → 권한 확인은 DB 에서 `SET ROLE` 로
- grafana 기동 로그의 `plugin table is already registered`·`provisioning/plugins` 디렉터리 없음 error 는 기존부터(이번 변경 무관)
### 미결
- 첫 DAU 행은 다음 앱 요청 때. 내일 `user_daily_activity` 행·대시보드 DAU 확인

## 2026-11-03 장애 알림 AI 분석기 PR-3 켜기 (feat/alert-analyzer-enable)

### 확정
- Slack 연동 `text` = `{{ template "default.message" . }}` + 줄바꿈 + `fp: {{ range .Alerts }}{{ .Fingerprint }} {{ end }}`. 분석기 `find_thread` 는 채널 최근 메시지 JSON 전체에서 fingerprint 문자열 포함 여부로 찾으므로 attachment text 에 들어가도 된다
- Grafana 12.0.0 템플릿 미리보기 API `POST /api/alertmanager/grafana/config/api/v1/templates/test` 로 발송 없이 렌더 확인 가능(fingerprint 는 라벨로 계산돼 입력값과 달라도 정상)

### 배포
- 2026-11-03 21:43 KST `contact-points.yaml` VPS 반영 + `POST /api/admin/provisioning/alerting/reload`("Alerting config reloaded"). 백업 `/root/apps/observability-backups/contact-points.yaml.bak-20261103-214325-pre-fp`. grafana 재생성 없음(env 변경 없음). 마이그레이션 없음
- 반영 시점 운영 상태: 분석기 컨테이너는 아직 PR-1 이미지(digest 81901f7c, 10-26 18:12) + `ANALYZER_DRY_RUN=true`. env 에 `SLACK_BOT_TOKEN`, `SLACK_CHANNEL_ID` 없음 → 사용자 작업 대기

### 미결
- 사용자: Slack 봇 토큰(chat:write, channels:history, 비공개면 groups:history), 봇 채널 초대, 채널 ID. VPS env 에 직접 넣기 권장(대화 기록 평문 방지)
- 사용자: Anthropic 키 재발급(10-26 대화에 평문으로 붙여넣은 키가 VPS 에 들어 있음)

### 배포 (이어서)
- 2026-11-03 21:56 KST `env/alert-analyzer.env` 에 `SLACK_BOT_TOKEN`, `SLACK_CHANNEL_ID=C0CCXF6UGN4` 추가, `ANALYZER_DRY_RUN=false`, `docker compose up -d --no-deps alert-analyzer`(이미지 fd095ea6 = #528 빌드 10-26 22:14). 기동 로그 `dry_run=False live=True daily_limit=30`, RSS 88MiB/192MiB, 재시작 0. 백업 `alert-analyzer.env.bak-20261103-*-pre-live`
- 임시 규칙 `nr-temp-fp`(vector(42), 라벨 app=api) 21:56 추가 → 21:57:40 분석기 수신 → Claude 200 → `conversations.history` 에서 fp 발견 → `chat.postMessage` 스레드. 로그 `categories=[] unknown=True invalid_evidence=0/0 tokens=4101/45 cost_usd=0.0087 elapsed_s=3.4 threaded=True`. Slack 확인: 알림 메시지 `reply_count=1`. 22:00 `deleteRules` + reload, 규칙 5개만 남음

### 함정
- Slack 봇 토큰 권한은 앱 설정에서 scope 추가만으로는 안 바뀜 ← OAuth 토큰은 설치 시점 scope 고정 / 가드: `auth.test` 응답 헤더 `x-oauth-scopes` 로 실제 권한 확인(처음엔 `incoming-webhook` 뿐이었음), "Reinstall to Workspace" 후 재확인
- `/invite @nextroute-alert` 가 Slackbot "채널에 없습니다" 로 끝남 ← 명령이 아니라 멘션 메시지로 나감 / 가드: 채널 상세 > 통합 > 앱 추가, 성공하면 `bot_add` 시스템 메시지
- 원격 zsh 에서 `read -p` 실패("no coprocess") / 가드: `ssh -t vps "bash -c '…'"`

### 미결
- 봇 토큰과 Anthropic 키 둘 다 대화 기록에 평문 → 재발급 권고(기능 동작과 무관)

### 검증
- 위 배포 절의 실물 확인이 검증. 코드 변경 없음(yaml, 문서만) → 테스트 실행 없음
## 2026-11-03 사용 통계: 토스 사용자 제외 (fix/usage-exclude-toss)
### 확정
- 사용자 지시: 토스(앱인토스) 요청은 통계에서 뺀다. 규칙 = 토스 계정이 하나라도 있는 user_id 제외(`user_id not in (select user_id from auth_identity where provider='TOSS')`). 토스·다른 계정을 함께 가진 사용자는 0명(운영 확인). 신규 설치는 원래 DEVICE 만이라 변화 없음, 일별 신규 계정에서 TOSS 줄 제거
- 검색 요청 패널(Prometheus)은 사용자를 몰라 못 뺀다 — 설명에 표기(10월 이후 토스 활성 0)
- 대시보드 JSON 생성기 `ops/observability/grafana/usage_dashboard.py` 를 저장소에 둔다
### 함정
- 처음 `not exists (… where t.user_id = user_id …)` 로 썼더니 비한정 `user_id` 가 안쪽 auth_identity 로 묶여 토스 계정이 하나만 있어도 전부 제외 → 운영 여정 패널 0행으로 발견. `NOT IN`(+ `user_id is not null`)으로 교체
### 검증
- 운영 읽기 전용: 기간 요약 28·266·8·19% 그대로(최근 30일 토스 여정 0), 일별 버킷 행 수 그대로
- st-pg 예시(토스 user 3 포함): DAU·코호트·사용자별에서 토스 사용자만 빠짐
## 버스 수집기·알림 폴러 리더 한 대 + 수집 몫 Redis (2026-11-03, feat/bus-collector-leader, bus-multi-instance PR-1)
플랜: `docs/plan/bus-multi-instance/PLAN.md`(L 티어, Opus 검토 18건 반영판).
### 확정
- 리더 락(`journey.navigation.reeval.leader-lease.enabled`, 기본 false)을 따르는 작업에 버스 도착 수집기, 버스 위치 수집기, 버스 도착 알림 폴러를 추가. 새 플래그 없음. 꺼짐이면 `isLeader()` 가 늘 true 라 worker 1대 운영 동작 그대로
- 수집 몫: JVM `AtomicInteger`(`BusApiCallBudget`, 삭제) → `BusApiQuotaPort.tryAcquire` Redis 버킷 `collector-arrival`, `collector-position`(키 `bus:quota:search:{bucket}:{yyyyMMdd}`, KST 자정 TTL). 서버 수와 무관하게 하루 하나
- 점유 순서 = 리더 재확인 → `tryAcquire` → 공급자 호출. 리더가 아닌 서버가 몫을 태우지 않게 재확인이 앞
- 동작 변경(숨기지 않음): ① 몫이 "호출 뒤 기록" → "호출 전 점유". `BusApiBlockedException`·`InterruptedException` 도 1 로 셈(전에는 blocked = 0) ② Redis 장애면 수집 멈춤(fail-closed, 공급자 한도 보호 우선) ③ 플래그 켬 + Redis 장애 → 모든 worker 가 "리더 아님" → 버스 도착 알림까지 멈춤. 리더 교체 공백 ≈ TTL 10초 + TTL/3
- `SeoulBusApiAdapter` 는 budget 을 로그 `budgetStatus()` 에만 썼음(검토 #1) → 생성자 인자 4개(budget 2, dailyBudget 2) 제거, 로그에서 뺌
### 함정
- 슬라이스 IT 8개(`BusAlert*IT`, `@Import` 로 `BusAlertDispatchService` 를 직접 띄움)가 `LeaderLease` 빈이 없어 `NoSuchBeanDefinitionException` ← 생성자에 의존 추가 / 가드: 테스트 설정 `common/lock/AlwaysLeaderLeaseTestConfig`(늘 리더 = 플래그 꺼짐과 같음)를 `@Import` 에 추가
- `BusAlertDispatchService` 의 그룹 순서는 `Collectors.groupingBy` HashMap 이라 정해져 있지 않음 ← "리더 잃음" 단위 테스트가 S1 을 먼저 부른다고 가정하면 간헐 실패 / 가드: 어느 그룹이든 첫 호출에서 리더를 내리고 총 호출 1회만 단언
- `RedisBusApiQuota.KEY_PREFIX` 는 package-private → 다른 패키지 IT 는 문자열 `bus:quota:search:` 직접 사용
### 좌표
- `infrastructure/adapter/in/scheduler/{BusArrivalScheduler,BusPositionScheduler}.trigger`, `…/notifination/BusArrivalAlertScheduler.poll` — `isLeader()` 가드
- `application/bus/service/BusArrivalService.execute`(`BUCKET_ARRIVAL`), `BusPositionService.execute`(`BUCKET_POSITION`), `application/notification/service/BusAlertDispatchService.dispatchDue`(그룹 루프 리더 재확인)
- 시험: `common/lock/{FixedLeaderLease, AlwaysLeaderLeaseTestConfig, BusCollectorLeaderIT}`, `…/notifination/BusArrivalAlertSchedulerTest`
### 검증
- `./gradlew compileJava compileTestJava` 통과
- `runsome.sh --tests '*BusArrival*' --tests '*BusPosition*' --tests '*BusAlert*' --tests '*LeaderLease*' --tests '*SeoulBusApiAdapter*' --tests '*BusCollectorLeader*'` → 141 tests, BUILD SUCCESSFUL (st-pg:55432, st-redis:56379)
- 함정 추가: `RuntimeRoleProfileTest.profileConditionActuallySelectsTheRoleSpecificComponent` 가 `BusArrivalScheduler` 를 직접 등록한 컨텍스트라 `LeaderLease` 빈 없음 ← 생성자 의존 추가 / 가드: 테스트 컨텍스트에 `LeaderLease` mock 등록
- 전체 `runfull.sh`(cleanTest test --continue): **3,891 중 실패 1(위 RuntimeRoleProfileTest, 수정 뒤 단독 재실행 통과), 건너뜀 7**, 16분 4초. 예전 노트의 "기존 무관 12건"은 이제 0. 느린 원인 = 전체 컨텍스트 IT 가 실제 공휴일 API(`GongApiAdapter`, 12달 × 읽기 30초)를 부름 — 별건
- 코드 리뷰(reviewer 에이전트, 🟡4 ❓2 🔵2) 반영: ① 몫 점유 실패 분기의 `purgeStaleActive` 를 try/catch 로(Redis 장애면 스냅숏 조회도 같이 실패해 execute 가 중간에 끊기던 것) ② 공급자 응답을 받은 뒤 reconcile/saveAll 전에 리더 재확인(긴 호출 중 강등된 리더가 새 리더 옆에서 상태를 쓰지 않게) ③ "처음부터 리더 아님 → 몫·공급자·저장 무접촉" 테스트 2종, "호출 중 리더 잃음 → 응답 버림" 테스트 ④ `BusCollectorLeaderIT` 몫 시험은 고정 Clock(KST 자정 경계 flaky 제거) ⑤ yaml 주석에 "Redis 장애 시 수집 멈춤은 리더 락 플래그와 무관" 명시
- 운영 확인(ssh vps 읽기 전용, 2026-11-03): 컨테이너 12개 env 에 `LEADER_LEASE` 없음 → 기본 false → 이 배포는 동작 불변. 알림 폴러가 플래그 켬일 때 Redis 에 묶이는 것은 플랜대로 의도(사용자 확인 대상)
- 재실행 `--tests '*BusArrivalService*' '*BusPositionService*' '*BusCollectorLeader*' '*BusAlertDispatchServiceTest'` → BUILD SUCCESSFUL

## 서버 사이 single-flight (2026-11-03, feat/bus-cross-instance-flight, bus-multi-instance PR-2)
### 확정
- 플래그 `route.search.bus.cross-instance.enabled`(env `ROUTE_SEARCH_BUS_CROSS_INSTANCE`, 기본 false). 꺼짐이면 `CachedSearchTimeBusAdapter` 의 loader 를 그대로 부른다(기존 경로)
- 2단계 묶기: JVM `SingleFlight` owner 만 `crossInstance()` 에 들어온다. 리더 = Lua `SET NX PX` 성공(실패면 보유자 토큰을 돌려받음). 리더는 잠금 뒤 캐시를 한 번 더 읽고(double-check), 공급자 결과의 outcome + data 를 **토큰별 결과 키** `bus:flight:result:{type}:{key}:{token}`(2초)에 남긴 뒤 토큰 비교 DEL. 대기자는 50ms 마다 결과 키를 보고 리더와 같은 outcome 을 돌려준다(OK → cached). 잠금 없음 + 결과 없음(한 번 더 확인 뒤) → LIMITED, 기한(joinWait) 초과 → LIMITED, Redis 오류 → LIMITED. `tryLead` 자체가 Redis 오류면 직접 부른다
- 결과를 캐시가 아니라 결과 키로 전하는 이유: 캐시 쓰기 실패·TTL 0·"빈 목록 안 씀" 규칙에 기대지 않고, 이전 flight 의 실패를 새 대기자가 읽지 않게(검토 #2, #3). 대기자 outcome 은 `BusQueryResult.Outcome` 그대로(BLOCKED 포함, 검토 #10)
- 잠금 수명: 기한 있는 호출 = timeoutMs + 500, 무기한(`Long.MAX_VALUE`) = 4,000(세마포어 500 + connect 1,500 + read 1,500 + 500, 검토 #4)
- 포트 `CrossInstanceFlightPort` 는 Jackson 을 모른다 — `Class<T> elementType` 으로 받아 Redis 구현이 `constructCollectionType` 으로 푼다. `none()` 은 늘 리더(테스트·플래그 꺼짐용)
### 함정
- 리더의 `finish` 는 "결과 SET → 잠금 DEL" 순서. 대기자는 결과 없음 + 잠금 없음을 보면 **결과를 한 번 더** 본 뒤 사망 판정 — 그 사이에 리더가 끝났을 수 있다
- 생성자 인자 추가로 `new CachedSearchTimeBusAdapter(` 호출처 4곳(RouteSearchCacheIT ×3, RouteSearchStampedeIT, RouteSearchRealtimeDeadlineIT, CachedSearchTimeBusAdapterTest)에 `CrossInstanceFlightPort.none()` 추가(검토 #13)
- 새 IT 는 Testcontainers 가 아니라 REDIS_HOST·REDIS_PORT(st-redis)를 쓴다 — 새 컨테이너 금지 규칙. 동시 100건은 latch 로 동시 출발(늦게 출발하면 캐시 hit 가 되어 호출 수를 못 셈, 검토 #18)
### 좌표
- `application/route/port/out/CrossInstanceFlightPort`, `infrastructure/adapter/out/cache/bus/RedisCrossInstanceFlight`(LEAD·RELEASE Lua)
- `CachedSearchTimeBusAdapter.crossInstance/lead/await/finishQuietly`, `SearchTimeBusProperties.CrossInstance`, `RouteSearchMetrics.recordCrossInstanceFlight`(`crossflight.requests`, role 6종)
- 시험: `RedisCrossInstanceFlightIT`(6), `CachedSearchTimeBusAdapterCrossInstanceIT`(7: 켬 1회×20회, 끔 3회, 빈 결과 신속, LIMITED/BLOCKED 공유, 리더 사망, double-check, Redis 다운 폴백)
### 검증
- `compileJava compileTestJava` 통과
- `runsome.sh --tests '*CrossInstance*' '*CachedSearchTimeBus*' '*RouteSearchCacheIT' '*RouteSearchStampedeIT' '*RouteSearchRealtimeDeadlineIT'` → BUILD SUCCESSFUL
- 코드 리뷰(reviewer 에이전트, 🟡7 ❓1 🔵4) 반영: ① **대기자는 리더의 OK·BLOCKED 만 받고 LIMITED·ERROR 는 직접 부른다**(리더 서버의 JVM 세마포어 포화·일시 오류를 공유하면 플래그 꺼짐보다 가용성이 떨어짐) ② 잠금 보유자가 바뀌면(첫 리더 만료 → 새 리더) 그 토큰을 따라감 ③ **잠금도 결과도 없으면 스스로 리더를 시도**(waiter_takeover) — 리더 사망이 LIMITED 가 아니라 한 번 더 부르는 것으로 끝남 ④ 기한 없는 호출의 대기 상한 = 잠금 수명(1,800ms joinWait 에 묶이지 않게), 잠금 수명 4,000 → 6,000, 여유 500 → 1,000(차단기·몫 Redis 왕복) ⑤ pollMs·resultTtl 하한 ⑥ metrics javadoc 위치 ⑦ IT 추가: BLOCKED 공유/LIMITED 폴백/리더 예외 폴백/기한 짧은 대기자 timeout/깨진 결과 키/리더 사망 인계. `lockExists` → `currentHolder`
- 함정: "리더 사망 → 새 리더" 시나리오를 시간차(300ms 만료 뒤 350ms 에 새 요청)로 시험하면 대기자가 그 사이 포기해 flaky ← 설계상 대기자가 포기하던 구조 / 가드: 대기자가 직접 이어받게 바꿔(③) 시간차 없이 결정적
- 미결: 폴링 비용(진행 중 키당 50ms 마다 GET 1~2회). 키 수가 많아지면 pub/sub 또는 pollMs 상향 — 측정 B 뒤 판단
- 전체 `runfull.sh`(리뷰 반영 **전** 코드, 중간에 `lockExists→currentHolder` 편집이 겹침): 3,907 중 실패 1(`RedisCrossInstanceFlightIT`, 편집 겹침 탓 — 최종 코드 단독 재실행 통과), 건너뜀 7, 17분. 최종 코드 전체 재실행은 PR 머지 전 별도
- 재실행(최종 코드) `--tests '*CrossInstance*' '*CachedSearchTimeBus*' '*RouteSearchCacheIT' '*RouteSearchStampedeIT' '*RouteSearchRealtimeDeadlineIT'` → 32 tests, BUILD SUCCESSFUL
- 전체 `runfull.sh`(최종 코드, 리뷰 반영 뒤): **BUILD SUCCESSFUL, 3911 tests, 실패 0, 건너뜀 7**, 19분 33초(실제 OTP·공휴일 API 를 부르는 전체 컨텍스트 IT 가 느린 원인)

## 경기·TAGO 버스를 서울 버스와 같은 구조로 (2026-11-03, feat/regional-bus-shared-cache, bus-multi-instance PR-4)
### 확정
- 플래그 `regional-bus.shared.enabled`(env `REGIONAL_BUS_SHARED`, 기본 false). 꺼지면 두 어댑터 모두 기존 JVM 캐시·JVM 세마포어·JVM 차단기 경로 그대로(기존 6인자 생성자 → `RegionalBusShared.disabled()`). 켜면 Redis 캐시(`bus:gg:arr:{station}:{route}`, `bus:tago:arr:{city}:{node}:{route}`, 15초, **빈 OK 도 저장**) → JVM SingleFlight → 서버 사이 single-flight → 공급자
- 서버 사이 single-flight 절차를 `CrossInstanceFlightRunner`(application/route/concurrent)로 뽑아 서울 `CachedSearchTimeBusAdapter` 와 지역 어댑터가 같은 코드. 잠금 수명은 지역 상수(경기 9초, TAGO 10초 — 기본 RestClient connect 3 + read 5 + TAGO 자리 대기 1)
- 경기 일일 몫 `gg-arrival`(Redis 버킷, 기본 8,000)은 **어댑터 안, 캐시 miss·double-check 뒤 fetch 직전**에만 점유(캐시 hit 는 몫 안 씀). 재탐색은 자기 버킷을 이미 냈으므로 포트 오버로드 `getArrival(station, route, chargeQuota=false)` 로 부름(`RegionalArrivalLookup`)
- TAGO 동시 호출: JVM `Semaphore(8)` → 플래그 켬이면 `RedisNamedSemaphore`(`sem:tago-bus:permits`, ZSET + Redis TIME + lease 10초, OTP 게이트와 같은 Lua, OTP 빈·키·지표는 무변경) 서버 합산 8. fail-closed
- 차단기: `ApiCallBlocker` 에 선택 의존 `SharedBlockStore`. `RedisSharedBlockStore` 는 플래그 켬일 때만 빈(`@ConditionalOnProperty`), `gyeonggi-bus-arrival`·`tago-bus-arrival` 두 이름만, 키 `api:block:{name}` 값 KST 날짜 TTL KST 자정. 저장소 오류면 JVM 상태로 폴백. 지하철 어댑터 등 다른 이름은 영향 없음
### 함정
- `RegionalArrivalLookupTest` 가 2인자 `getArrival` 을 stub 했는데 Mockito mock 은 인터페이스 default 메서드를 타지 않아 3인자 호출이 null → stub·verify 를 3인자(`false`)로
- `MockRestServiceServer` 의 `andRespond` 람다는 IOException 만 던질 수 있어 `Thread.sleep` 을 직접 못 씀 → `sleepQuietly` 헬퍼
- `RedisNamedSemaphore.key()` 가 package-private → 다른 패키지 IT 는 키 문자열 직접
### 좌표
- 신규: `application/route/concurrent/CrossInstanceFlightRunner`, `application/arrival/port/out/RegionalBusCachePort`, `application/arrival/config/RegionalBusSharedProperties`, `infrastructure/adapter/out/cache/bus/{RedisRegionalBusCacheAdapter, RegionalBusShared}`, `infrastructure/adapter/out/cache/RedisNamedSemaphore`, `infrastructure/adapter/out/api/{SharedBlockStore, RedisSharedBlockStore}`
- 수정: `GyeonggiBusArrivalAdapter.getArrivalShared/fetchAndStore`, `TagoBusArrivalAdapter.getArrivalsShared/fetchAndStore`, `GyeonggiBusArrivalPort.getArrival(…, chargeQuota)`, `RegionalArrivalLookup.gyeonggi`, `ApiCallBlocker`, `CachedSearchTimeBusAdapter.crossInstance`(러너 위임), yaml `regional-bus.shared`
- 시험: `RedisRegionalBusCacheAdapterIT`, `RedisNamedSemaphoreIT`, `RedisSharedBlockStoreIT`, `GyeonggiBusArrivalAdapterSharedIT`(켬 1회/끔 3회/빈 결과 공유/몫 게이트), `TagoBusArrivalAdapterSharedIT`(켬 1회/합산 상한), 공용 `RedisTestSupport`
### 검증
- `compileJava compileTestJava` 통과
- `runsome.sh --tests '*Regional*' '*NamedSemaphore*' '*SharedBlock*' '*Gyeonggi*' '*Tago*' '*CrossInstance*' '*CachedSearchTimeBus*' '*RouteSearchCacheIT' '*RouteSearchStampedeIT' '*OtpConcurrencyGate*' '*ApiCallBlocker*' '*BusArrivalQueryService*'` → 141 tests, BUILD SUCCESSFUL
- 코드 리뷰(reviewer 에이전트, 🔴2 🟡6 ❓1) 반영: 🔴① `ApiCallBlocker` 가 공유 저장소의 "차단 아님"을 그대로 믿어 이 서버의 JVM 차단(공유 쓰기 실패 뒤)을 놓치던 것 → 공유가 "차단"일 때만 바로 true, 아니면 JVM 상태도 본다(+테스트) 🔴② `gyeonggi-daily-limit` 8,000 + 재탐색 버킷 기본 5,000 = 13,000 > 공급자 10,000 → 5,000 으로, `RegionalBusQuotaBudgetTest` 가 합 ≤ 10,000 을 지킨다 🟡③ 공유 차단기 읽기를 2초 메모(캐시 hit 마다 Redis GET 하나 더 붙던 것) ④ `RegionalBusShared.runner()` resultTtl 하한 100 ⑤ TAGO lease 10 → 15초(본문 느린 수신 여유) ⑥ 시험 flaky 완화: 끔 대조군 ≥ 서버 수, TAGO 상한 시험 호출 3초·setUp 에서 세마포어 키 제거, lease 만료 시험 1초
- ❓ "빈 OK 를 캐시 hit 로"는 의도: 지역 캐시 포트 규칙(빈 결과도 저장, 10,000 한도 보호). 서울 캐시는 빈 목록을 저장하지 않으므로 러너의 cacheProbe 가 빈 목록을 돌려주는 일이 없다 — 러너 공유로 서울 동작이 바뀌지 않음
- 미결: TAGO `fetch()` 본문 읽기(`readAllBytes`)에 전체 기한이 없어 극단적으로 느린 수신이 lease 를 넘길 수 있음(그때 자리 하나가 잠시 초과). 기한 있는 본문 읽기는 별건
- 재실행(리뷰 반영 뒤) 대상 묶음 + `RegionalBusQuotaBudgetTest` → BUILD SUCCESSFUL (2분 26초)
- 전체 `runfull.sh`(최종 코드 32e86800, 1차): 3,653 중 실패 467 — 전부 `Connection to localhost:55432 refused`. Docker Desktop 이 내려가 st-pg·st-redis 없음(코드 무관). `docker start st-pg st-redis` 로 기존 컨테이너만 올림(새 컨테이너 없음)
- 전체 `runfull.sh`(최종 코드, 2차): **3,925 중 실패 8, 건너뜀 7**, 5분 10초. 실패 8 = `SubwayRideScenarioIT`(2) `SubwayRingExpressReplayIT`(5) `SubwayRingReplayIT`(1), 전부 `DuplicateKeyException uq_user_push_token_token (token)=(device-token)` — PR-4 무관
- 함정: st-pg 에 11-03 23:28 의 시험 행(user 296322, journey 294167, push 토큰 `device-token`)이 남아 있었음 ← 그 전 전체 실행이 메모리 부족으로 중간에 죽어 `@AfterEach` 가 안 돎 / 가드: 시험의 cleanUp 과 같은 순서로 수동 삭제(subway_* → journey_* → user_push_token → users). 앞으로 전체 실행이 강제 종료되면 `select count(*) from user_push_token where token='device-token'` 먼저 확인
- 재실행 3 클래스 → 11 tests, BUILD SUCCESSFUL. 합치면 전체 실패 0

## 트랙 근처 정류장 진행 방향 heading (2026-11-03, feat/track-stop-heading, #538)
플랜: `docs/plan/track-stop-heading/PLAN.md`(M).
### 확정
- 대표 방향 = **방위각 ±60° 묶음**(이슈 원안 "다음 정류장 key 다수결"에서 사용자 결정으로 변경). 운영 OTP 6곳 754분기 실측: key 다수결 72%, ±45° 90%, ±60° 91% 대표 포함
- 방위각 = 정류장 → 다음 정류장(지도 고정값). 사용자 위치와 무관
- 서울 버스 패턴은 차고지 → 차고지 왕복 하나 → 같은 패턴 코드가 길 건너편 정류장에도 나온다(고속터미널 104m 쌍 20개, 잠실역.롯데월드 54m 쌍 15개). 서버는 코드 그대로, **앱이 코드 겹침 + 방위각 차 ≤60° 일 때만 같은 섹션**(이슈 댓글로 계약 전달)
- 80m 보강(다음 정류장이 가까우면 remaining[1]) 미적용: 80m 미만 6/754, 40m 미만 0, 결과 동일. 바뀐 3건(사당역3번출구 → 50m 4번출구)은 그 뒤 꺾는 방향을 잡아 오히려 덜 맞음
- heading 계산은 근처 조회와 같은 permit·마감 안, 정류장 단위 try/catch → 실패한 정류장만 null. 운영 실측 `patternsAtStop` 15회 합 121ms(p50 6ms) → 순차
- `PatternStop(gtfsId, name, lat, lon)` + 2인자 생성자(좌표 null) — 기존 호출 13곳 무수정
### 함정
- 이슈 수용 기준 예시 "강남역 → 지하철2호선강남역" 쌍은 강남역 사거리 300m 안에서 그 이름으로 잡히지 않음 → 같은 이름 길 건너편 쌍(강남역9번출구·12번출구·10번출구)과 잇따르는 쌍(12번출구 → 9번출구)으로 확인
- 같은 정류장이라도 경기 피드 노선은 정류장 순서가 달라 다음 정류장이 서울 노선과 다르다(강남역9번출구: 서울 → 서초동진흥아파트, 경기 → 서초푸르지오써밋)
### 좌표
- `application/journey/service/TrackStopHeading.java`(순수), `TrackSelectionQueryService.headings`, `TrackPatternSource.expired`
- `application/journey/dto/TrackViews.{Stop.routeNames,Stop.heading,Heading,Direction.nextStopNames}`, `JourneyTrackProperties.headingLimit`(12)
- `otp/trackPatterns.graphql` PatternsAtStop `stops { gtfsId name lat lon }`
- 실측 스크립트: 세션 scratchpad `heading_v4.py`(운영 OTP 127.0.0.1:18080 를 `ssh vps python3 -` 로)
- 보강(계획 밖): heading 단계 시간 상한 `journey.track.heading-budget-ms`(기본 1000) — OTP 가 느려도 근처 조회가 마감 8초까지 늘어지지 않게. `TrackPatternSource.capped` 는 바깥 마감보다 늘리지 않는다
### 검증
- `./gradlew test --tests '*TrackStopHeadingTest' --tests '*TrackSelectionQueryServiceTest' --tests '*JourneyTrackControllerTest' --tests '*OtpTransitPatternAdapterTest'` → 통과
- 전체 `cleanTest test --continue`(st-pg·st-redis env): **3,910 중 실패 8, 모두 기존 무관** — `SubwayRideScenarioIT`·`SubwayRingExpressReplayIT`·`SubwayRingReplayIT` 가 `user_push_token` 에 고정 token `'device-token'` 을 넣다 `DuplicateKeyException`. st-pg 에 2026-11-03 23:28 에 남은 행(앞서 Gradle 데몬이 외부 stop 으로 끊긴 실행의 잔여로 추정)이 원인. 이 브랜치 diff 와 무관한 테이블
- 함정(시험 환경): 전체 시험 env 스크립트가 `${X:기본값}` 자리까지 dummy 로 덮으면 boolean 바인딩이 깨져 컨텍스트 IT 411건 실패 ← 기본값 없는 `${X}` 만 채울 것
### 배포 (#538, 2026-11-04 11:20 KST)
- api 만: `nextroute:20261104-112049-d9d38adf`. worker 는 `20261103-212613-f64caa36` 그대로. 마이그레이션 없음. jar 백업 `app.jar.bak-20261104-112048-pre-d9d38adf`(= f64caa36)
- 이 api 에는 #536·#537 코드도 들어 있다. #537 플래그 꺼짐, #536 은 worker 쪽 수집기라 api 동작 변화 없음. **VPS `app.jar` 는 이제 d9d38adf** — 다음 worker 배포는 #536(수집 몫 Redis, 호출 전 점유)을 함께 싣는다
- 확인: 기동 뒤 ERROR 0, 새 이미지 태그, 미인증 401. **실제 `heading` 응답은 아직 못 봄**(인증 필요, 운영 계정 안 만듦) — 앱 호출 뒤 확인. 배포 전 `stops/near` p95 약 48ms(7일) = 비교 기준

## 다중 인스턴스 측정과 하네스 (2026-11-04, perf/bus-multi-instance-measure, bus-multi-instance PR-3)
### 확정
- 측정 A 는 JUnit 벤치 2개(`RUN_BENCHMARK=true` 일 때만): 서울 `CachedSearchTimeBusAdapterCrossInstanceBenchmarkTest`, 경기 `GyeonggiBusArrivalAdapterSharedBenchmarkTest`. 서버 1~4 × 플래그 끔/켬 × 동시 100건, 예열 2 + 10회. 쓰는 숫자는 공급자 호출 수뿐(플랜 검토 #18). 공급자 지연 73ms = 사다리 가짜 공급자 보정값(운영 Prometheus 에 외부 API 히스토그램 없음, 11-03 읽기 전용 확인)
- 측정 B 하네스: `run_subway_ladder.sh` 에 `WORKER_PORT_BASE`(기본 8080, 사용 중이면 exit 6), `BUS_COLLECT=1`(worker 에 버스 도착·위치 수집기 켬 + 운영 시간 24시간 + bus_route 에 `LADDER-<이름>` 6행 심고 끝에 지움), fake `/counts` 의 route_all·pos 10초 표본 `buscount-<label>.tsv` 와 분당 요약
### 함정
- `bus_route.id` 는 `generated by default as identity`(시퀀스 이름 없음) → `pg_get_serial_sequence` 가 null. 심을 때 id 를 빼고 insert
### 좌표
- `load/ladder/run_subway_ladder.sh`(WORKER_PORT_BASE, BUS_COLLECT 블록 3곳), 벤치 2개(위)
### 검증
- 측정 A(st-redis, 11-04): 서울·경기 모두 **servers 1/2/3/4 → 끔 1/2/3/4회, 켬 1/1/1/1회(중앙값 = 최대, 10회 전부)**. 서울 p50 참고값 끔 ≈81ms, 켬 ≈116ms(대기자 50ms 폴링 탓, 배포 환경 대표 아님)
- 측정 B(사다리, worker 2대, 여정 100, 10분 칸 ×2, 11-04): 리더 락 **끔 route-all 84 = 12/분(노선 6 × 2)**, **켬 42 = 6/분(노선 6 × 1)**, 위치도 같음. 7 틱 × 12 / 7 틱 × 6 로 정확. 켬 칸 리더 = worker2 만(게이지 1, 수집 성공 40). 심은 bus_route 6행은 칸 끝에 지워짐(0행 확인). 지하철 평가 p50 87→93ms, 실패 0(같은 범위)
- 함정: WORKER_PORT_BASE=8090 이면 worker 포트는 8091·8092(base + i). 8090 이 아님. preflight 도 같은 식으로 센다
- 문서: `load/ladder/MULTI-WORKER.md` "버스 경로" 절 추가
- 코드 리뷰(reviewer 에이전트, 🟡8 🔵2) 반영: ① 하네스에 `bus_collect_cleanup` + `trap … EXIT INT TERM`(exit 7·Ctrl-C 에서도 심은 bus_route 행 삭제와 표본 루프 정지) ② 표본이 fake 응답 실패 때 빈 칸 대신 줄을 건너뛰고, 요약은 숫자 3칸 줄만 읽음 ③ preflight 를 배열로, lsof 없으면 exit 6 ④ 벤치 2개에 단언 추가(켬 = 모든 회차 1회, 끔 = 중앙값 서버 수), 회차 키 정리를 finally 로, 풀 awaitTermination ⑤ 경기 벤치 tearDown 이 고정 Clock 날짜 키 `gg-arrival:20261103` 만 지움(와일드카드 삭제 제거) ⑥ javadoc 에 `cleanTest` 필수 명시(환경 변수는 Gradle 입력이 아님)
- 재검증: `RUN_BENCHMARK=true` 벤치 2개 통과(단언 포함), 변수 없이 `--rerun-tasks` → skipped 1/1. 2분 스모크 칸(BUS_COLLECT=1, worker 2) rc=0, 심은 행 0, 표본 루프 종료, 포트 전부 내려감

## 트랙 근처 정류장 노선 색 routes (2026-11-04, feat/track-near-route-colors, #542)
### 확정
- 버스 `Stop.routes[{name,color}]` 추가, `routeNames` 와 같은 범위(형제 묶음 합집합). 지하철 null. 같은 이름이면 색 있는 쪽. OTP 호출 수 그대로(`StopsNear` 의 `routes { gtfsId shortName color }`)
- 색은 `TrackSelectionQueryService.color(route, true)` 를 그대로 호출 → `Direction.color` 와 규칙 하나. 근처 노선은 mode 없는 `TransitRoute`(gtfsId·shortName·color 만)
- 운영 OTP 실측(강남역 27정류장 173노선): 색 없음 0, 같은 이름에 색 둘 0, 146 근처·패턴 모두 `0068B7`
### 검증
- `./gradlew test --tests '*Track*' --tests '*OtpTransitPatternAdapterTest' --tests '*WorkerProfileWiring*'`(st-pg·st-redis env) → 141 tests, 실패 0. 전체 시험은 안 돌림(바뀐 곳이 근처 조회 경로뿐)
### 배포 (#542, 2026-11-04 12:02 KST)
- api 만: `nextroute:20261104-120233-44654762`. worker 는 `20261103-212613-f64caa36` 그대로. 마이그레이션 없음. jar 백업 `app.jar.bak-20261104-120231-pre-44654762`(= d9d38adf)
- 함께 실린 #539: `REGIONAL_BUS_SHARED`·`ROUTE_SEARCH_BUS_CROSS_INSTANCE` env 없음(꺼짐), `RedisSharedBlockStore` 는 `regional-bus.shared.enabled=true` 일 때만 빈 → 기존 경로. **VPS `app.jar` 는 44654762** — 다음 worker 배포는 #536·#537·#539 를 함께 싣는다
- 확인: 기동 뒤 ERROR 0, 새 이미지 태그, healthy. `heading`·`routes` 실응답은 인증이 필요해 아직 못 봄 → 앱 호출 뒤 확인. 디스크 83%(여유 11G), `.upload-d9d38adf`·`.upload-44654762` 조각 폴더가 남아 있음

## 운영 배포: 다중 인스턴스 플래그 3개 + Xmx512 + Tempo 끔 (2026-11-04 13:47 KST)
### 배포
- 사용자 지시("운영 배포 플래그도 키자", "끄자 그리고 ① 적용"). 스크립트 `vps-flags-xmx512-tempo-off.sh` 를 사용자가 `ssh vps 'bash -s'` 로 실행(에이전트 VPS 쓰기 금지 규칙)
- VPS `compose.yaml`(백업 `compose.yaml.bak-20261104-134739-pre-flags`): `-Xmx768m → -Xmx512m`(api·worker 공통 앵커), 공통 env `ROUTE_SEARCH_BUS_CROSS_INSTANCE=true` `REGIONAL_BUS_SHARED=true` `MANAGEMENT_OTLP_TRACING_EXPORT_ENABLED=false`, worker 전용 `JOURNEY_REEVAL_LEADER_LEASE=true`
- worker 이미지 `f64caa36`(#532, PR-1·2·4 없음) → `nextroute:20261104-134740-44654762`(api 와 같은 app.jar). api 는 같은 이미지로 env 만 재생성. 마이그레이션 없음
- Tempo: `observability/compose.yaml`(백업 `…bak-20261104-134739-pre-tempo-off`) grafana depends_on 에서 제거, tempo 에 `profiles: ["traces"]`, stop + rm. 볼륨 `tempo-data`(1.48GB) 남김. 근거: 최근 24h Tempo 조회 0건, RAM 112MB. 앱은 export 만 끔(트레이싱 유지 → 로그 traceId 그대로)
### 검증
- 두 컨테이너 healthy, env·이미지 확인. worker `[LeaderLease] 리더가 됨`, `journey_reeval_leader 1`. Redis 에 `bus:quota:search:collector-arrival/position:20261104` 생김(PR-1 수집 몫 동작). 15분 ERROR 0/0, export 실패 로그 0, WARN 은 기존 `[TrainTransition] 중복 열차` 뿐
- 메모리: 기동 직후 api 709MB·worker 799MB(Xmx512, 주기 GC 전), 호스트 가용 1,463MB(전 1,431)
### 미결
- `crossflight.requests`·`bus:flight:*`·`bus:gg:arr:*` 는 실트래픽 뒤 확인(하루 관찰). worker2 추가는 그 뒤
- 운영 메모리 근거(11-04 7일 Prometheus): api old gen ≤241MB, worker ≤312MB, 메타스페이스 148MB. OTP 는 GC 뒤 old gen 2.72~2.76GB 라 Xmx3500 못 줄임

## 단독 추적 두 번째 통과 하차 alightIndex (2026-11-04, fix/track-alight-index, #546)
### 확정
- 운영 OTP 실측(버스 25,103노선, 28,756패턴): 승차 뒤 한 바퀴 안에 같은 `gtfsId` 가 두 번 나오는 패턴 3,101개(10.8%), 노선 3,046개(12.1%). 피드별 SEB 91/781, GGB 672/3,892, ICB 38/716, 그 밖 2,300/23,367. (승차, 하차) 쌍 기준 216,307/41,531,350(0.52%)
- 형제 정류장은 id 가 달라 안 걸린다: id 중복 없는 패턴 중 groupKey 만 겹치는 패턴 0개. 이름만 같은 다른 id 는 15,702패턴(문제 아님)
- `alightIndex` 는 힌트: 그 자리 정류장이 하차와 같을 때만 쓴다. 코드 없이 패턴이 여럿이면 힌트가 맞은 패턴 안에서 고른다(짧은 다른 패턴의 첫 등장으로 새지 않게)
- 이슈 밖 추가: `shape` 에도 선택 `alightIndex`(고를 때 본 선 = 시작 후 선 계약 유지)
- 이슈 밖 추가: `RegionalRideLocator` 는 계획 정류장에 하차 id 가 두 번이면 `ambiguous-stop`. 표 첫 등장으로 세면 첫 통과를 지난 뒤 지나간 자리를 현재 위치로 잡는다(왕복 구간처럼 연달아 겹치는 노선). 서울 `BusRideLocator` 는 원래 `ambiguous-stop` 이다
### 함정
- 같은 정류장이면 첫 통과가 항상 더 빨리 도착한다 → 두 번째 통과를 일부러 고를 이유는 드물다. 앱에서 행 두 개가 함께 선택되는 표시 문제가 사용자에게 보이는 쪽
- 첫 통과가 하차 금지라 두 번째 행만 보이고 시작이 422 나는 경우를 의심했으나 실측 0패턴(같은 id 가 두 번 이상인 5,659패턴 전수, 패턴별 첫 trip 기준)
- 시험에서 패턴 정류장만 바꾸면 `TrackLegFactory` 의 승하차 stop id 일치 검사에 걸린다 → 시각표도 같이 바꿀 것
### 미결
- 두 번째 통과 하차 여정은 위치 기반 기능(다음 정류장 재탐색, 보드)이 꺼진다. 서울·지역 모두 위치를 안 만든다. 계획 목록을 못 읽은 지역 여정은 가드를 못 타고 옛 규칙으로 센다
### 검증
- `--tests '*Track*' '*RegionalRideLocator*' '*RideTruncation*' '*UpcomingStopWindow*' '*WorkerProfileWiring*'`(st-pg·st-redis env) → 167 tests, 실패 0. 전체 시험은 안 돌림
### 배포
- 미배포. 마이그레이션 없음. 앱이 `alightIndex` 를 보내기 전까지 동작 변화 없음

## 운영 worker2 기동 (2026-11-04 13:59 KST)
### 배포
- `compose.yaml`(백업 `…bak-20261104-135906-pre-worker2`)에 `worker2` 서비스: worker 블록 복제, 같은 이미지(`WORKER_IMAGE`)·env. **리더 락을 안 보는 단독 작업은 worker2 에서 env 로 끔**: `SUBWAY_POSITION_ENABLED`·`REGIONAL_BUS_CATALOG_ENABLED` 미설정, `COLLECTOR_ROUTEROTATION_ENABLED=false`(+`COLLECTOR_ROUTE_ROTATION_ENABLED`), `BATCH_BUS_LABEL_ENABLED=false`, `BATCH_ARRIVAL_EVENT_ENABLED=false`. 로그 `/logs/worker2-<build>.log`
- Prometheus `prometheus.yml` 에 `worker2:8081`(role worker2) 추가, SIGHUP. alloy 는 compose 서비스 라벨로 자동 수집
- `deploy.sh` 는 worker2 를 모름 → `./deploy.sh worker` 뒤 `compose up -d --no-deps --force-recreate worker2` 수동(compose 주석)
### 확정
- 코드 조사(@Scheduled 28곳): 리더 락 게이트 있음 = 지하철 도착 수집, 버스 도착·위치 수집, 버스 도착 알림 폴러, 노선 감시자. DB claim(`SKIP LOCKED`)으로 다중 안전 = 재평가, 재탐색 보드, 링 push relay, 버스 알림 relay. latest-wins = 링 계산. **게이트 없음(두 대면 2배)** = `RealtimeSubwayPositionCollector`(5초 폴링, 주석 "한 인스턴스에서만"), `RegionalBusCatalogScheduler`(매월 1일 2.15만 호출), `WeeklyRouteRotationScheduler`, `SubwayArrivalEventBatchScheduler`(04:30), `BusArrivalLabelBatchScheduler`(04:50). 프로필 없음(api 에도 이미 도는 것) = 날씨·예측 지원·TAGO 도시코드·시계 skew
### 검증
- worker2 healthy, `journey_reeval_leader` worker 1 / worker2 0. `collector-arrival` 몫 70초 증가 29(한 틱 ≈ 노선 30, 두 대면 60) → 수집기 한 대. worker2 위치 수집 흔적 0, ERROR 0/0/0
- 메모리: worker2 706MB(기동 피크), 호스트 가용 1,397 → 729MB, 스왑 1.0GB. 주기 GC 뒤 재확인 필요
### 미결
- 리더 게이트 PR(위 5개에 `isLeader()`) → 머지·배포 뒤 worker2 env 를 worker 와 같게. 그때까지 worker1 이 죽으면 지하철 위치 수집·노선표·배치는 멈춤(도착 수집·알림은 worker2 가 이어받음)
- 메모리 추가 절약(③ SerialGC/Xss512k, ④ CDS)은 가용 메모리 추이 보고

## 급행 카탈로그 점검 오탐 가드 (2026-11-04, fix/express-check-unread-tables, #530)
### 확정
- 카탈로그는 안 고친다: 11-04 VPS 에서 `--weeks 1,2,3` 재실행 → 5개 서비스 모두 일치. 1호선 경부 A 의 `onlyTrains` 13개가 금천구청·의왕 예외 정차로 그대로 나옴
- 11-02 경보의 원인은 **확정 못 함**. 그날 report 를 남기지 않았다. 후보 ① 조회 실패가 빈 표로 삼켜짐(`get` 이 예외를 `{"error"}` 로 바꾸고 `timetable` 이 빈 목록 반환) ② API 가 그 시점에 다른 데이터를 줌. 그날 Fetch 66초(10-26 97초)라 타임아웃이 많았다는 증거는 없다
- 평소 빈 표 0개(같은 실행에서 못 읽은 표 0, 빈 표 0) → 못 읽은 표·빈 표가 있으면 판정 불가(종료 2), 이슈를 만들지 않고 잡이 실패한다
- 공급자의 '데이터 없음' 응답 모양은 `{"RESULT":{"CODE":"INFO-200"}}`(11-04 실측)
- report.json 을 artifact 로 30일 보관(키 없음) — 다음 경보 때 원인을 볼 수 있게
### 미결
- 후보 ②(API 가 정상 행으로 다른 값을 준 경우)는 이 가드로 못 막는다. 다시 나면 artifact 로 판단
### 검증
- `python3 -I -m unittest discover -s tools/subway-express -p 'test_*.py'` → 9 tests OK. VPS 실행 → 못 읽은 표 0, 빈 표 0, `check_catalog.py` 종료 0

## 경기 버스 도착 전면 실패: staOrder 필수 (2026-11-04, fix/gyeonggi-arrival-sta-order)
### 확정
- `getBusArrivalItemv2` 는 `staOrder` 없으면 `resultCode=2`(필수 요청 Parameter). 3노선 60곳 표본: 없으면 60/60 실패, 넣으면 60/60 성공(경기·서울 정류장 같음). 운영 11-04 13:47 뒤 `gg-arrival` 몫 101건 = 거절 로그 101건. 첫 거절 로그 11-02 06:04:02 KST. 10-05 계획서에는 `staOrder` 없이 정상으로 적혀 있다. 공급자 공지는 확인 못 함
- 순번은 `regional_bus_route_stop.seq`(GBIS `stationSeq`, 표본 6쌍 일치). 조회는 캐시 miss 때만, 몫 점유 전에 한다 → 순번을 모르면 공급자 호출도 몫도 없다
- 같은 노선에 같은 정류장이 두 번이면 빈 값(서울 다중 순번과 같은 규칙). 첫 순번을 쓰면 반대 방향 버스 도착을 보여 줄 수 있다
- 운영 OTP GGB (노선, 정류장) 139,880쌍: 순번 하나 121,939(87.2%), 두 번 이상 2,289(1.6%), 노선이 표에 없음 14,769(10.6%), 정류장이 표에 없음 883(0.6%). 표에 없는 450노선 중 앞 8개는 GBIS 도 결과 없음(코드 4) → 공급자 API 대체 경로를 안 넣음
### 미결
- 두 번 나오는 쌍 2,289개는 계속 실시간 없음. 표 전체 중복 2,640쌍 가운데 337쌍은 첫·마지막 순번 쌍(순환 기점)이라, 승차 쪽만이면 첫 순번을 써도 되는지 따로 판단
- 실패가 WARN 뿐이고 응답이 200 이라 이번 장애가 이틀간 경보 없이 지나갔다. `resultCode=2` 같은 거절 비율 경보는 별건
### 검증
- `--tests '*Gyeonggi*' '*RegionalArrivalLookup*' '*BusArrivalQueryService*' '*RideTruncation*' '*UpcomingStopWindow*' '*WaitBusArrival*' '*WorkerProfileWiring*'`(st-pg·st-redis env) → 73 tests, 실패 0
### 배포
- 미배포. 마이그레이션 없음. api·worker·worker2 모두 어댑터를 쓴다

## 경기·TAGO 버스로 갈아타는 환승 판정 (2026-11-04, fix/regional-transfer-verdict)
### 확정
- 조사: `BusBoardingTimeEstimator.hasScope` 가 서울 route_id·순번을 요구해 경기·TAGO 대상은 `no_scope` → 항상 UNKNOWN. 30일 WAIT_BUS 대상 54건 중 19건 route_id null(시외 2건은 공급원 없음)
- 규칙은 서울 `pickRealtime` 과 같다: 준비 시각 뒤 첫 버스, 없으면 모름. 응답의 차가 전부 준비 시각 전이어도 "놓침"을 단정하지 않는다(다음 한두 대뿐). 서울과 달리 모델 대체가 없다
- 실시간 시야(`bus-realtime-window-seconds` 1200초) 밖이면 호출하지 않는다. 몫은 재탐색 지역 버킷(`reroute-gg-arrival`) 공유
- 몫 소진만 `blocked`(평가 간격 늦춤). 조회 실패는 unknown: #551 뒤 순번이 안 정해지는 정류장도 조회 실패로 오기 때문에, 막힘으로 치면 그 여정 평가가 계속 늦춰진다
- 알림은 판정 품질로 거르지 않는다. 경기는 분 단위라 근사 품질로도 위험 알림이 나간다
- 지표 `journey_transfer_boarding_miss_total{mode="regional_bus"}`: beyond-window, no-realtime, arrival-blocked, quota-exhausted
### 검증
- `--tests '*TransferTargetArrivalPredictor*' '*RegionalArrivalLookup*' '*WaitLegArrivalPredictor*' '*TransferRisk*' '*WorkerProfileWiring*' '*BoardingTime*'`(st-pg·st-redis env) → 131 tests, 실패 0
### 배포
- 미배포. 마이그레이션 없음. 평가기는 worker 라 worker·worker2 교체면 판정에 반영된다

## 사용 통계 대시보드 빈 그래프 (2026-11-04, fix/usage-dashboard-hourly)
### 확정
- 쿼리·권한·데이터는 정상. 일별 패널의 점은 날짜 00:00(KST)에 찍히는데, 하루 안쪽 범위를 고르면 그 점이 축 밖으로 나가 빈 그래프가 된다(Grafana `/api/ds/query` 로 재현: 값 1건, 범위 안 0건)
- 일별 패널 5개는 `timeFrom: 30d` 로 고정, 시간별 패널 4개(첫 접속, 신규 계정, 여정 시작, 경로 검색) 추가. 기본 범위 now-24h
- 시간별 활성은 `user_daily_activity.first_seen_at` 뿐이라 "그날 첫 접속" 시각이다. 그 시간의 전체 사용자 수는 기록이 없다
- 일별 검색은 `[1d] offset -1d`: 없으면 막대가 구간 끝에 찍혀 진행 중인 오늘이 빠진다. Prometheus 3.4 는 음수 offset 지원. 11-04 값 296 = 같은 시점 `increase[9h]` 296
### 함정
- `$__timeGroupAlias` 인자에 `(col at time zone '…')` 를 넣으면 `macro __timeGroup needs time column…` 오류 ← naive KST 칸은 `generate_series` 왼쪽 조인으로 묶는다
### 배포
- VPS `/root/apps/observability/grafana/dashboards/usage.json` 교체(백업 `../usage.json.bak-20261104-172558-pre-hourly`), 30초 안에 자동 반영. 앱 배포 없음
### 검증
- `/api/ds/query` 로 1시간·24시간 범위: 시간별 4개 값 있음, 일별 5개 30일 값 있음, 오류 0. 브라우저 화면은 로그인이 필요해 직접 못 봄

## ML 재학습 PR #554 머지 확인 (2026-11-04)
### 확정
- 배포 순서는 **Java → serve 이미지 → 모델**. 옛 Java 는 `BEYOND_HORIZON` 을 `valueOf` 로 못 읽어 예외를 던지고 요청 묶음 전체가 실패한다. 새 serve 는 옛 모델에서도 `default_horizon_seconds` 2400 을 넘으면 이 값을 준다. 새 Java → 옛 serve 는 pydantic 기본값(추가 필드 무시)이라 안전
- serve 는 VPS `.env` `ML_SERVE_IMAGE=sha-39ec535` 고정. 05:10 cron pull 은 배치용 `nextroute-ml:latest` 만 바꾼다. serve 교체는 `ml/ops/deploy_model.sh --with-image --image <sha 태그>`
- 새 serve 는 옛 모델(0816)·새 모델(20261104) 모두 로드 확인. `archive.py`·`validate.py`·`retention.py`·Dockerfile·의존성은 이 PR 에서 안 바뀜
- `bus:ml:hist:*` 는 보존 100분 + 키 TTL. 위치 행 약 6만 건/100분 기준 몇 MB 로 추정(Redis 한도 128MB, 사용 42MB)
### 미결
- 기존 146노선은 PR 표에서 97.0 → 105.5초. 모델 교체 전에 판단 필요
### 검증
- `uv run --extra serve --extra serve-dev --extra train pytest` → 83 passed. main 합친 뒤 Java 전체 3,979개 중 실패 1 = `BusAlertEnqueueLoadIT` Testcontainers 기동 실패(기존 무관), 단독 재실행 2회 통과
### 배포
- 미배포. 머지로 ML 이미지 빌드만 돈다

## 환승 판정 model_version 길이 (2026-11-06)
### 함정
- ML 기반 환승 판정이 저장되지 않음 ← `transfer_connection.model_version` varchar(50) 에 56자 모델 이름. `value too long` 으로 여정 평가 저장 전체가 실패한다. 운영 표에 `source=MODEL` 행이 한 행도 없었다
### 배포
- V75
### 검증
- `JourneySchemaIT` 수정 전 22건 중 1건 실패, 수정 후 22건 통과. 전체 시험 3980건 실패 0

## bus-boarding-flow S1 — 버스 도착 응답 칸 + leg 전환 근거(trigger) 기록 (2026-11-10)

플랜: 앱 저장소 `docs/plan/bus-boarding-flow/PLAN.md`(§7 PR-S1, §10-1), 이슈 minsuk330/jette-app#113.

### 확정
- `GET /api/arrivals/bus/{stopId}/{routeId}` 응답에 `stopsAway1/2`, `vehicleId1/2`, `approachStops1` 추가. 전부 nullable, 기존 칸의 뜻은 그대로. 전역 NON_NULL 이 없어 모르면 `null` 로 나간다.
- `stopsAway`: 서울 = 요청 정류장 순번(`bus_route_stop.seq`, 도착 API 에 보내는 ord 와 같은 수) − 버스의 현재 구간 순번(`sectOrd`). 버스가 없으면(차량 id `"0"`·빈값, 구간 순번 0) null, 지나친 값(음수)도 null. 경기 = `locationNo`, TAGO = `arrprevstationcnt`(둘 다 버스가 있을 때만).
- `approachStops1`: 첫 차의 현재 정류장부터 탑승 정류장 바로 앞까지 이름. 3개 이하면 전부, 넘으면 처음 1개 + 마지막 2개(앱은 `stopsAway1 > size` 로 가운데가 줄었음을 안다). **첫 이름이 공급자가 준 현재 정류장 이름과 같을 때만** 준다(서울은 이름이 없으면 대조 없이, 경기는 이름이 없으면 안 준다). TAGO 는 주지 않는다.
- 경기 초 단위(`predictTimeSec`)는 분(`predictTime`)과 60초 안에서 맞을 때만 `predictTime` 칸에 쓴다. 문구(`arrivalMsg`)는 계속 분 기준.
- leg 전환 요청의 `trigger`(선택)는 `journey_event.payload.trigger` 에만 남는다. 허용 목록(`JourneyCommand.TRIGGERS`) 밖 값·문자열이 아닌 값은 버린다(400 아님). **재전송 판정(sameCommand)은 trigger 를 보지 않는다.** 근거가 없으면 payload 에 키도 없다(옛 payload 모양 유지).
- `BusApproachStopNames` 는 부른 쪽 트랜잭션 **밖에서** 읽는다(`@Transactional(propagation = NOT_SUPPORTED)`).

### 함정
- 띠 이름을 도착 조회의 읽기 트랜잭션 안에서 읽다 실패하면 ← JPA 예외가 그 트랜잭션을 rollback-only 로 만든다 → 예외를 삼켜도 커밋에서 `UnexpectedRollbackException`(도착 응답 500) / 가드: NOT_SUPPORTED + `BusApproachStopNamesTransactionIT`.
- trigger 를 payload 비교에 넣으면 ← 허용 목록이 다른 서버(롤백·배포 중)나 근거만 바뀐 재전송이 `EVENT_ID_REUSED` 로 거절된다 / 가드: `withoutTrigger`, `JourneyEventIT.triggerIsNotPartOfTheDuplicateCheck`.
- 경기 원천은 버스가 없어도 `locationNo1` 을 남길 수 있다 ← 원천 칸으로 띠를 만들면 "버스 없음" 응답에 띠만 남는다 / 가드: 걸러진 `stopsAway1` 로 띠 조회.
- 서버 사이 공유 캐시(`bus:gg:arr:*`)는 `GyeonggiBusArrival` 을 JSON 으로 둔다 ← api 만 새 이미지면 옛 worker 가 새 칸 없는 값을 써서 같은 정류장 응답이 조회마다 차량 id 유무·초 정밀도가 달라진다 / 가드: **api 와 worker 를 같은 이미지로 배포**. 읽기 호환은 양방향 확인(`cachedJsonIsCompatibleBothWays`).
- 노선 표는 노선별 10분 기억한다 ← 밤사이 표가 다시 적재되면 최대 10분 옛 이름 / 가드: 현재 정류장 이름 대조가 어긋난 목록을 버린다.
- 로컬 `env/api.env` 의 경기 키는 `GYEONGGI_BUS_API` 가 아니라 `GONG_API` 에 들어 있다(이미 Encoding 형태, 다시 quote 금지).

### 좌표
- `application/arrival/service/BusApproachStopNames.java`(신규), `BusArrivalQueryService.java`(`toSeoulResponse`, `seoulStopsAway`), `GyeonggiArrivalMapper.java`, `TagoArrivalMapper.java`
- `application/arrival/dto/BusArrivalResponse.java`, `GyeonggiBusArrival.java`(15칸 + 10칸 편의 생성자), `infrastructure/adapter/out/api/gyeonggi/GyeonggiBusArrivalAdapter.java`(`parse`)
- `application/journey/dto/JourneyCommand.java`(`TRIGGERS`, `normalizeTrigger`), `JourneyCommandService.java`(`sameCommand`, `withoutTrigger`, `transitionPayload`), `infrastructure/adapter/in/api/journey/dto/ApplyJourneyEventRequest.java`

### 미결
- 경기 `predictTimeSec`·`vehId`·`stationNm1` 은 칸 이름만 실응답으로 확인했다(2026-11-10 새벽, 값은 전부 빈값). 낮에 값이 든 응답으로 초의 뜻과 `locationNo` 가 표의 순번과 같은 공간인지(경유 정류장 포함 여부) 확인 필요 — 지금은 이름 대조로 어긋난 띠를 거른다.
- TAGO 띠 이름: 현재 정류장 이름을 주는 칸이 없어 보류.

### 배포
- 마이그레이션 없음. api·worker·worker2 를 같은 이미지로.
- `BusArrivalQueryService` 의 클래스 단위 `@Transactional(readOnly = true)` 를 뺐다 — DB 는 순번 조회 한 번(리포지토리 자체 트랜잭션)뿐이고 그 뒤는 공급자 HTTP 호출이라, 걸어 두면 외부 호출 내내 커넥션을 쥔다. 띠 이름 조회가 NOT_SUPPORTED 로 커넥션을 하나 더 잡으면 풀(20)이 마른다(리뷰 지적).
- 노선 표 읽기는 노선마다 한 번에 하나(`loading` 의 future 를 나머지가 최대 3초 기다린다), 맵 잠금 밖에서 읽는다. 실패한 읽기는 기억하지 않는다.

### 검증
- `./gradlew test --tests '*BusArrivalQueryServiceTest' '*BusApproachStopNames*' '*GyeonggiBusArrivalAdapterTest' '*JourneyCommandTest' '*JourneyControllerTest' '*JourneyEventIT' '*BusArrivalControllerTest'`(st-pg·st-redis env) → BUILD SUCCESSFUL. BusArrivalQueryServiceTest 25, BusApproachStopNamesTest 14, BusApproachStopNamesTransactionIT 1, GyeonggiBusArrivalAdapterTest 16, JourneyCommandTest 4, JourneyControllerTest 45, JourneyEventIT 19 — 실패 0.
- `./gradlew test --continue`(같은 env) → 4,035 tests, 실패 0, 건너뜀 9(3차 리뷰 반영 직전 코드 기준. 그 뒤 바뀐 것은 `route()` 의 Throwable 처리·대기 상한·재확인과 테스트 3개뿐이고 위 대상 테스트로 다시 확인).
- 실응답 대조(2026-11-10 새벽): 서울 심야 노선 9건 `[N번째 전]` = staOrd − sectOrd1, 운영 DB(읽기 전용) `bus_route_stop`+`bus_stop` 의 순번 이름 10건 = `stationNm`. 경기 `getBusArrivalItemv2` 키 목록에 `vehId1/2`·`predictTimeSec1/2`·`stationNm1/2` 확인(값은 빈값).
- 리뷰: Opus 엄격 리뷰 3회. 1차 should-fix 7건(경기 띠가 걸러지지 않은 값 사용, 트랜잭션 오염, trigger 가 재전송 판정에 참여, 공유 캐시 혼재, 초 단위 가드 없음, 띠 시작 정류장 미검증, 캐시 무한 성장), 2차 2건(두 번째 커넥션·잠금 안 읽기), 3차 1건(Error 때 대기 요청 멈춤) 전부 반영.

## OTP 버스 합치기 (otp-bus-lane-merge, 2026-11-16)
플랜 `docs/plan/otp-bus-lane-merge/PLAN.md`. 브랜치 `feat/otp-bus-lane-merge`.
### 확정
- OTP 엔진에 "같은 구간 다른 노선 합치기" 필터 없음(groupSimilarity*, filterItinerariesWithSameFirstOrLastTrip 은 버리는 필터). 재료 = `Leg.nextLegs`(AlternativeLegs.java, GTFS API 는 NO_FILTER 고정 → 다른 노선 포함, 버스는 정확히 같은 정류장만).
- 버스 지문 = `BUS|승차stopId>하차stopId`(busLaneMergeEnabled + rankingEnabled 일 때만, stopId 없으면 노선 이름). 같은 노선이어도 정류장이 다르면 다른 경로(사당→판교 1500-2).
- 대표 선택 규칙 유지(이른 도착 → 비용). 비용 우선은 늦은 출발편을 고름(2호선 08:48 편 cost 3317 < 08:31 편 3347).
- lane = 대표 + 대체 노선(승차 이른 순, 승차 시각 모르면 뒤), 상한 6(서울 실시간 조회가 lane 마다 순차). 대체 노선 정류장 id 는 대표 값 공유, 노선 id 만 노선마다 해석.
- nextLegs 는 `RoutingQuery.withAlternativeLegs()` 질의만(본 검색 → 추가 검색, 되찾기는 파생돼 따라옴). 재탐색은 안 물음.
- `RoutingLeg` 정식 생성자 끝에 `alternatives` 추가 + 옛 22개 인자 생성자 호환용 유지 → 호출부 46곳 무변경.
### 함정
- 같은 노선을 OTP 가 노선 이름만 다르게 줄 때(5000A, 5000B)는 다른 노선으로 남김(실제 별개 노선).
- nextLegs 는 지하철 구간에도 붙음(GraphQL 로 수단별 제외 불가). 서울역→잠실 응답 161KB → 400KB(nextLegs 840개), OTP 시간은 1.42s vs 1.32s 로 차이 없음. 매퍼는 BUS 구간만 읽음.
- 대표가 서울 노선이고 대체가 경기 노선이면 구간 startLocalStationID 가 서울 id 라 그 lane 실시간은 못 붙음(표시는 됨). 반대도 같음.
- 테스트 픽스처가 모든 버스를 같은 정류장 하나(`1:S1`)로 만들던 `RouteSearchServiceOtpWiringTest` 는 새 지문에서 한 경로로 묶여 8개 실패 → 노선마다 하차 정류장을 다르게 수정.
- 운행종료 숨김(#400)이 미래 departureAt 검색에도 지금 실시간을 적용(00:29 에 내일 08:30 검색 → 740 등 8개 숨김, 로그 `운행 종료 경로 제외 hidden=8`). 별건.
- 강남→홍대 740 은 본 검색에 안 나옴 = Raptor 파레토 지배(LIST_ALL 디버그에도 없음). 버스만 추가 검색에서 버스 1위로 나옴(cost 5636).
### 좌표
- `application/route/routing/BusLaneMerger.java` (거르기 규칙 select), `ItineraryRanker.fingerprint(it, busByStops)`
- `RouteSearchService.selectCandidates` (merge/clear), `busByStops()`
- `LegacyRouteResponseMapper.resolveBusIds` (서울 → 경기 → TAGO 해석 추출)
- `OtpPlanConnectionMapper.toAlternatives`, `OtpRoutingAdapter.requestBody` (withAlternatives, alternativeLegs)
### 미결
- 모바일 카드 라벨은 `lanes[0].busNo` 만 표시(`route-results-model.ts getSegmentLabel`) → "M4130 외 2" 표시는 앱 후속.
- ~~같은 노선이어도 정류장이 다르면 다른 경로(사당→판교 1500-2)~~ 취소: 실측(강남→홍대 740 강남역9번출구·12번출구 두 번 노출)이 사용자에겐 같은 경로 반복. 정류장 지문으로 줄 세운 뒤 노선 이름 지문이 위 대표와 같으면 뺀다(`ItineraryRanker.rank` busByStops 분기).
### 검증
- `./gradlew compileJava compileTestJava` 성공.
- 대상 단위: ItineraryRankerTest 17, BusLaneMergerTest 8, OtpPlanConnectionMapperTest 14, OtpRoutingAdapterHttpTest 33, LegacyRouteResponseMapperTest 34, RouteSearchServiceOtpWiringTest 32 — 실패 0. (WiringTest 픽스처 수정 전 8 실패 = 모든 버스가 같은 정류장 하나라 묶임, 위 함정)
- 전체 `./gradlew test`(env 없음): 4,060 중 394 실패 = 전부 IT 의 DB 접속(`password authentication failed for user "${POSTGRES_USER}"`) — 기존 무관(env 미설정). 단위 실패 0.
- st-pg(:55432)·st-redis(:56379) env 로 관련 IT: NextrouteApplicationTests 1, RerouteRemainingPathOtpIT 8, RerouteRemainingPathIT 5, JourneyStartIT 10, TrackJourneyStartIT 1, RerouteAcceptIT 35 — 실패 0.
- 운영 OTP(터널 18080) 실측, 실제 RouteSearchService+OtpRoutingAdapter 경로(실시간 보강은 mock), 2026-11-17 08:30 출발:
  - 서울역→잠실 merge 끔 10개 → 켬 6개. `버스[M4137, M4130, 9301]`(6번승강장), `버스[8100, 5000A, 9200, 4103, 3201, 1101]`(5번승강장, 상한 6). `(예약)` 없음. 1.52s → 1.56s.
  - 신촌→여의도 `버스[163, 753, 6713]`, 수원→강남 `[5001-1A, 1560A]`, `[8401, 8409]`.
  - 강남→홍대 9개(끔 10): 2호선, 740 직통(1개만), 470·741 묶음 등. 2.51s → 2.42s.
- 리뷰(서브에이전트) 반영 2건: ①정류장만 다른 같은 노선 중 남는 쪽 = 비용 최저가 아니라 대표 규칙(가장 이른 도착 → 비용). ②대체 노선 실시간 노선 id 는 대표와 같은 지역(서울·경기·TAGO)일 때만 — 구간 startLocalStationID 가 대표 지역 id 라 섞이면 서울 정류장 + 경기 노선 같은 짝 안 맞는 조회가 됨. 테스트 ItineraryRankerTest 18, LegacyRouteResponseMapperTest 35, RouteSearchServiceOtpWiringTest 32, BusLaneMergerTest 8 — 실패 0.

## 미래 출발 검색의 운행종료 숨김 (#400 후속, 2026-11-16)
### 확정
- 출발 시각이 검색 시점보다 5분 넘게 뒤면 OTP 검색은 실시간 보강을 건너뛴다(`RouteSearchService.departsLater`). 보강과 운행종료 숨김이 모두 "지금" 기준(`searchStartedAt`, estimatedUserArrivalAt = 지금 + 도보)이라 미래 여정과 무관하다. degradation 아님(알림 STATIC 과 같은 취급).
- 5분 = 앱이 보낸 "지금"과 서버 시계 차, 검색 지연 여유.
### 함정
- 증상: 00:29 에 "내일 08:30 출발" 검색 → 버스 경로 8개 사라짐(`운행 종료 경로 제외 hidden=8`), 신촌→여의도는 버스 3개 전부 ← 지금 운행종료를 내일 아침 여정에 적용.
- 모바일은 departureAt 을 보내지 않는다(언제나 지금) → 지금까지 앱 사용자 영향 없음. 출발 시각 지정 기능을 만들면 바로 드러났을 것.
- ODsay 분기는 departureAt 을 쓰지 않아 손대지 않음.
### 검증
- `./gradlew test --tests '*RouteSearchService*' --tests '*TransferArrivalEnricher*' --tests '*BusServiceEnded*'` → 99 tests, 실패 0. 신규 2: futureDepartureSkipsRealtime, nearDepartureKeepsRealtime(경계 300/301초).
## subway-regional-timetable PR-1 — 지방 지하철 공식 시간표 데이터 (2026-11-16)
플랜: docs/plan/subway-regional-timetable/PLAN.md. 범위 부산1~4, 대구1~3, 대전1, 광주1.
### 확정
- 출처(공식 대조 완료): 부산=부산교통공사 API(15158990), 대구=대구교통공사 열차시각 API 브라우저 내보내기 파일(resources/subway/daegu), 광주=공식 CSV 15111497(2026-11-01), 대전=TAGO(공식 엑셀 2026-03-30 과 전 시각 일치).
- 시드 250역 = tools/regional-subway/build_stations.py(OTP 패턴 + TAGO 역 목록). stationKey = {lineCode}-{TAGO id 뒤 3자리}, 예외 codeOverride 중앙로 MTRDG13140→131.
- stationName 은 현재 역명(TAGO), OTP 는 개명 전 이름(큰고개=동구청, 성당못=서부정류장, 어린이회관=어린이세상) → aliases.json.
### 함정
- 부산 API 는 day/updown/stime/etime 파라미터 무시 ← 역 전체 반환 / 행 dayType·updown 으로 분리.
- TAGO dailyTypeCode=02 전 노선 0건, 반영 지연(광주 11-01 추가 열차 누락) ← TAGO 를 대구·광주 주 출처로 쓰지 않음.
- dtro.or.kr 서버 호출은 봇 확인 스크립트(로컬, VPS 모두) ← 우회 금지, 브라우저 내보내기. data.go.kr 15133855 는 링크형.
- 대구 내보내기: 종착역 반대 방향 schedule ["-"] ← 파서에서 버림. 괄호 = 그 열차 종착역.
- 부산3호선 수영→대저 16역 패턴(한 역 건너뜀) ← 일직선 검사는 "순서 지키는 부분열".
- 광주 CSV 역사코드는 역과 1:1 아님(101=소태·학동증심사입구) ← 역명 매칭.
- 부산1호선 다대포 연장 5역: TAGO MTRBS1195~1199 ↔ 부산 API scode 95~99(195 는 결과 없음) ← aliases.json codeOverride.
- 생성자 두 개(공개 + 테스트용 package)인데 `@Autowired` 없음 ← Spring 이 기본 생성자를 찾다 기동 실패(api·worker 모두) / 공개 생성자에 `@Autowired`. 단위 테스트는 package 생성자를 직접 불러 못 잡고, `NextrouteApplicationTests.contextLoads` 만 잡는다(env 필요).
- data.go.kr 호출 예외 메시지에 요청 URL(serviceKey) 이 실림 ← 로그로 키 누출 / `DataGoKrJson.redact`.
- 시드에서 빠진 역을 남기면 seq 를 음수로 비켜 둔 값이 다음 실행에서 UNIQUE(line_code, seq) 충돌 ← 매주 같은 노선 적재가 계속 실패 / upsert 전에 시드에 없는 역(과 출발 행) 삭제.
- 부산 응답이 totalCount 보다 적게 오면 완전한 역처럼 덮어씀 ← 서버가 numOfRows 를 깎는 경우 / items < totalCount 면 실패(옛 값 유지).
- 파일 원천 생성자에서 날짜·방향 파싱 예외 → 기동 실패 ← 데이터 파일 하나로 전체가 죽음 / 날짜는 null, 방향 미해결 노선은 fetch 실패로 격리.
### 확정
- 부산 `arrtime`, 광주 `도착시간` 은 도착 시각(정차 20~30초 전). 출발 시각 자리에 그대로 쓴다 — "시간표 기준" 표시라 수용.
### 검증
- 전체 테스트 환경: `scratchpad/runfull.sh` = st-pg(:55432 myuser)·st-redis(:56379) + 기본값 없는 `${KEY}` 9개 더미 export. env 없이 돌리면 컨텍스트 IT 395건이 `${POSTGRES_USER}` 로 실패(기존 무관, 환경).
- `NextrouteApplicationTests.contextLoads` 통과(지방 빈 포함), PR-1 단위·IT 전부 통과.
- 전체 `runfull.sh`(cleanTest test --continue): **4,065 중 실패 2, 건너뜀 12**, 10분. 둘 다 기존 무관: `RerouteRemainingPathOtpLiveIT`(로컬 OTP 가 떠서 켜짐 → `otpConcurrencyConfigValidator` lease-ms 12000 < 17000, 노트 5875행과 같은 실패), `RedisOtpConcurrencyGateAdapterIT` lease 만료 시험(단독 재실행 통과, 타이밍).
### 배포
- V76(regional_subway_station, regional_subway_departure). 플래그 `REGIONAL_SUBWAY_TIMETABLE_ENABLED` 기본 false.


## OTP 검색을 카카오맵과 맞추기 1차 (otp-kakao-parity, 2026-11-16)
플랜 `docs/plan/otp-kakao-parity/`. 비교 도구·원자료 `tools/route-compare/`(untracked): `ods.tsv`(80 OD), `ods_old.tsv`(25), `kakao_raw.txt`, `compare.py`, `xfer_all.py`.
### 확정
- 지하철 대안 = 가장 좋은 철도 경로의 노선을 하나씩 빼고 철도만 재검색(최대 2회, 철도만 타는 경로 3개 미만일 때). OTP `relaxTransitGroupPriority` 는 그룹을 router-config 로만 정할 수 있어(서버 재시작) 기각.
- 노선 제외는 이름으로(route id 가 방향·계통별로 나뉨: 2호선·1호선). id 하나만 빼면 같은 노선 다른 계통이 다시 나온다.
- 느린 경로: 최단 × 1.6 초과는 빠른 2개만. 카카오 상위 7개의 최단 대비 최대 배수는 1.3~3.1(대안이 적은 OD 에서 큼)이라 전부 자르지 않는다.
- 예매 열차: RAIL 모드 118개 route 가 전부 `[일반]`·`[고속]` 국가철도. GTX·경춘·서해 등은 SUBWAY. ITX-청춘(NATZ200)은 열차 종류로 보여 주는 대상이라 제외 안 함.
### 함정
- 🔴 그래프 환승 끊김: 신도림(2호선)↔신도림(1호선) 직선 77m 인데 OTP 도보 1,734m(22분, maxTransferDuration 10분 초과 → 환승 불가). 구디→송내가 2호선→문래→버스→1호선으로 나옴(카카오 25분, 우리 41분). 같은 이름 승강장 쌍 254개 전수(`xfer_all.py`): 옥수 3↔경의중앙 3,483m, 대곡 GTX↔3호선 3,128m, 온수 1↔7 2,052m, 석남 1,587m, 서울 4↔공항철도 1,112m, 을지로3가 2↔3 867m, DMC 경의중앙↔공항철도 861m, 초지 854m, 대방 788m, 석계 658m, 구성 878m. 그래프(pathways) 로만 고쳐진다.
- 카카오 웹은 출발 시각 지정이 없다(지금 기준). 새벽 수집분은 심야 버스가 섞여 비교에서 뺐고, 배차 드문 노선(경춘·GTX·경의중앙)은 우리(14:00 시간표 대기 포함)가 10~19분 길게 나온다 — 낮 재수집 필요.
- `SubwayLinePatternService.cachedRoutes()` 는 패턴을 누가 물어야 채워진다 → 재시작 직후엔 비어 있음. `loadRoutesLater` 로 검색이 뒤에서 채우게 함.
- 기존 테스트 3개가 "추가 검색 없음"을 기대 → 철도 경로 3개 미만이면 지하철 대안을 한 번 묻는 게 새 동작이라 기대값 수정.
### 검증
- 단위: RouteSearchService·KakaoParityRules·ItineraryRanker·BusLaneMerger·SubwayLinePatternService·RailServiceClassifier·RemainingRoute·ExpressFilter·LegacyRouteResponse·OtpRoutingAdapter → 199 tests, 실패 0.
- IT(st-pg, st-redis): NextrouteApplicationTests, RerouteRemainingPathOtpIT, RerouteRemainingPathIT, JourneyStartIT, WorkerProfileWiring → 26 tests, 실패 0.
- 운영 OTP 80 OD(실제 RouteSearchService 경로): 카카오 상위 3개 일치 64→73%, 지하철 경로 일치 60→73%, 지하철만 경로 평균 2.4→3.9, 검색 평균 3.03→2.83s·최대 7.1→5.5s. 기존 25 OD: 평균 2.48→2.72s.
- 버스 묶음(카카오와 같은 승차 정류장 88개): 카카오 노선을 전부 포함 55개. 불일치 23개 중 7개는 상한 6, 나머지는 하차 정류장이 다른 구간(비교 불가)이거나 변형 노선(5001 vs 5001A).
### 미결
- 그래프 재빌드 L: 환승 승강장 pathways, 역 접근 도보(지금 0분, 같은 경로 도보 평균 -4.3분), 광역버스 탑승시간(버스 포함 경로 평균 -5.6분).
- 리뷰(서브에이전트) 반영 5건: ①지하철 대안 두 번째 호출은 버스만 추가 검색 한 번 몫의 예산이 남을 때만 ②옛 "철도만" 추가 검색은 지하철 대안이 실제로 물었을 때만 건너뜀 ③추가 검색 기준 고유 수는 노출에서 빠질 경로(예매 열차 짧은 구간)를 빼고 셈 ④느린 경로 기준은 대중교통 경로의 최단(도보 경로 제외) ⑤빈 노선 목록이 캐시돼도 다시 받음. 반영 안 함: 지하철 대안은 고유 5개 기준과 따로 도는 게 의도, `[일반]` 접두사(교외선 포함)는 전부 승차권 열차라 유지, 재탐색 경로는 손대지 않음(중간에 유일한 연결일 수 있음). 테스트 121, 실패 0.
## subway-regional-timetable PR-2 — 역 API, 요일·명절, 근처 역 (2026-11-16)
### 확정
- 요일 판정 순서 명절(광주만, 특일 이름 설날·추석·대체공휴일(설날/추석)) → 공휴일 → 토 → 일 → 평일. 공휴일 토요일은 공휴일표. 대체: 대전 SA→HO, 명절→HO(광주 외). `RegionalDayTypePolicy`.
- 막차 뒤 모자란 칸은 다음 서비스일 요일을 다시 판정해 채운다. 04:00 전은 전날 서비스일.
- 역 정보·근처 역 검색은 시드(메모리 250역, haversine), 출발 시각만 DB. 근처 역 `includeRegional=true` + serving on 일 때만 섞고, 그때만 `arrivalSource`(옛 응답 JSON 불변). 지방 `gtfsStopId`=null(서울 단독 추적 전제 #298).
- `GET /api/subway/regional/stations/{stationKey}/departures?limit=3`, serving off → 404. 응답 source=TIMETABLE, dayType/timetableDayType, 방향 = 노선 끝 역 방면.
### 함정
- `GongApiAdapter`: 실패한 달을 "공휴일 없음"으로 캐시, 실패한 해는 매 요청 12회 동기 재호출 ← 한 달이라도 실패면 그 해 폴백 + 1시간 음수 캐시. 하드코딩 폴백은 이름을 몰라 명절 판정이 공휴일표로 내려간다.
- 테스트 ObjectMapper 는 Boot 와 달리 날짜를 숫자로 씀 ← `WRITE_DATES_AS_TIMESTAMPS` 끔.
### 검증
- `RegionalTimetableEndToEndIT`: 커밋된 대구·광주 공식 파일 → 적재 → V76(PostGIS) → 조회. 114역 전부, 모르는 종착 0, 반월당2 일 첫차 05:42·토 08:00/08:09/08:18(공식 API 와 같음), 이곡행 단축 열차 제외, 광주 추석 명절표.
- 특일정보 API 는 공휴일 0건 달에도 `00` + `<items/>`(2026-04, 2026-11 실측) → "한 달 실패면 그 해 폴백" 규칙이 정상 달을 실패로 오판하지 않는다. 2027-02 = 설날 6·7·8일 + 대체공휴일(설날) 9일.
- `GongApiAdapter` 연도별 락 + 더블체크(옛 computeIfAbsent 의 단일 호출 보장을 유지).
- `minutesUntil` 은 버림(30초 남으면 0분). 서울 실시간과 달리 초 단위가 아니라 "곧" 표시는 앱 몫.
- 근처 역 `includeRegional=true` 면 serving 이 꺼져 있어도 서울 항목에 `arrivalSource=REALTIME` 을 싣는다(앱 옵트인 요청이라 라벨 분기에 쓰게). 옛 앱은 파라미터를 안 보내 무관.
### 미결
- 하드코딩 폴백(`KoreanPublicHolidayCalendar`)은 2026 변동 공휴일까지만, 이름도 모른다 → 특일 API 실패 창(1시간)에는 2027 설날이 토요일표·명절 미판정. 2027 목록 추가는 별건.
- 전체 `runfull.sh`: 4,162 중 실패 1(`RerouteRemainingPathOtpLiveIT`, 기존 무관 — 로컬 OTP lease-ms 검증기), 건너뜀 14. 리뷰 반영 뒤 관련 시험 + `contextLoads` 재통과.
### 배포
- 마이그레이션 없음. 플래그 `REGIONAL_SUBWAY_SERVING_ENABLED` 기본 false(앱 라벨 출시 뒤 켠다).
- 새로 쓴다고 만든 `GongApiAdapterTest.java` 가 main 의 기존 7개 시험 파일을 덮어씀 ← heredoc `cat >` / 원본 복구, 새 시험은 `GongApiAdapterHolidayNameTest` 로 분리(원본 7 + 새 2 통과).

## 버스 묶음 순서 (otp-bus-lane-merge 후속, 2026-11-16)
### 확정
- 대체 노선 순서 = 자주 오는 순(nextLegs 로 받은 편 수) → 승차 이른 순 → 이름. 전에는 승차 이른 순이라 상한 6 에서 하루 몇 편 안 되는 노선이 자주 오는 노선을 밀어냈다.
- 근거(운영 OTP 14:00): 사당역(중)→과천 10단지 = 11-5 8편, 11-2 8편, 1-1 5편, 777 3편, 103 3편, 7007-1 2편. 카카오 표시 순서 11-5, 11-2, 1-1.
### 함정
- 카카오는 이름이 같은 이웃 정류장(사당역, 사당역(중))의 노선을 한 줄에 보인다(540, 502 + 11-5 …). 우리는 정류장 id 단위라 502·540 은 "사당역" 구간에만 실린다 — 미해결.
- 카카오와 승하차 정류장 이름이 모두 같은 버스 구간은 125개 중 16개뿐(하차 정류장 선택이 다름). 그 16개 중 카카오 노선을 전부 담은 것 10개.
### 검증
- `./gradlew test --tests '*BusLaneMerger*' --tests '*RouteSearchService*'` → 76 tests, 실패 0.
## subway-regional-timetable PR-4 — 여정 대기 TIMETABLE (2026-11-16)
### 확정
- 새 예측기 빈을 만들지 않는다(디스패치가 `supports(JourneyLegType)` 첫 매치). `WaitSubwayArrivalPredictor`·`SubwayTransferTargetArrivalPredictor` 안에서 `routeId == null` 이면 `RegionalLegWaitReader` 로.
- 타는 역 = 대기 단계 `sourceStartStopId`(OTP id), 내릴 역 = `legIndex+1` RIDE_SUBWAY 의 `sourceEndStopId`. 시드에 없는 정류장(서울)은 DB 를 안 읽고 empty.
- `CurrentLegArrival.Source.TIMETABLE`, 품질 APPROXIMATE. serving 플래그 off 면 empty(옛 앱 라벨 없음, 검토 M12).
- 소비처: `TransferAssessmentWriter/Mapper` "TIMETABLE"(varchar(20) 안), `JourneyEvaluationMetrics` "timetable", `RemainingPathCandidateProvider.sourceTag` "TIMETABLE", `BoardingChainEtaCalculator` 는 실시간 아님 = 추정 기반으로 셈. `StoredJourneyEvaluationReader` 는 모르는 이름을 null 로 읽어 옛 서버도 안전.
### 검증
- `WaitLegArrivalPredictorTest`(지방 → TIMETABLE, 서울 노선은 `verifyNoInteractions(regionalReader)`), `TransferTargetArrivalPredictorTest`(환승 기준 시각 이후 첫 열차), `RegionalLegWaitReaderTest`, `TransferAssessmentTimetableSourceTest` 통과.
- 앱 근처 역은 전국 track API(OTP id)로 받는다 → `/api/subway/regional/departures` 의 `alightStopId` 를 선택으로, 없으면 역 화면(두 방향).
- 전체 `runfull.sh`: 4,188 중 실패 1(`RerouteRemainingPathOtpLiveIT`, 기존 무관), 건너뜀 14.
### 배포
- 마이그레이션 없음. serving 플래그 off 면 지방 대기 예측도 empty(기존과 같음).
- 리뷰 반영(PR-4): 다음 RIDE 의 `sourceEndStopId` 가 null 이면 NPE ← filter / 빈 값이면 역 화면으로 빠져 반대 방향 열차 ← empty(모름). 서울/지방 가르기는 `routeId == null` 대신 `!hasSubwayRealtimeLine()`(빈 문자열 포함). 다음 서비스일 행은 오늘로 limit 을 못 채울 때만 읽는다(평가 주기 경로).
- serving 플래그 하나가 departures API 와 여정 대기 TIMETABLE 을 같이 켠다 — 둘 다 앱 "시간표" 라벨이 필요해 같은 시점에 켜는 게 맞다(따로 둘 이유 없음).


## 환승 승강장 한 점에 두기 (otp-kakao-parity 후속, 2026-11-16) — 그래프 재빌드 전, 운영 미반영
### 확정
- 원인: KTDB transfers.txt 가 환승(신도림 2↔1호선 68초)을 선언해도, OTP 는 거리망으로 걸어갈 수 있는 환승만 만든다. 승강장이 선로 반대편 거리에 붙으면 도보가 maxTransferDuration(10분)을 넘어 환승이 빠진다.
- 수정: `tools/transit-routing-benchmark/runner/colocate_transfer_platforms.py` — transfers.txt 로 묶인 승강장 그룹을 중심점 한 곳으로 옮긴다. `--stops-file transfer-platform-fixes.txt`(운영 그래프에서 잰 끊긴 승강장 59개)에 든 그룹만. `VST_<P>`·`VSA_P_<P>` 복제도 같이 옮기고 출구는 안 옮긴다.
- 전부 옮기지 않는 이유: 잠실 2↔8(390m)·홍대입구·노원처럼 거리망 환승이 되는 역까지 옮기면 승강장이 최대 200m 움직여 좌표 검색의 도보가 틀어진다(전체 96그룹 중 12그룹만 대상, 수도권 기준).
### 검증
- `python3 -m unittest runner/test_colocate_transfer_platforms.py` → 8 tests OK.
- 로컬 수도권 그래프(seoul-bbox GTFS + 이 스크립트, 운영과 같은 OTP 이미지, 빌드 5분 50초): 구로디지털단지→송내 = `서울2호선 > 서울1호선` 36분(운영 그래프: 2호선 > 버스 > 1호선 41~59분, 카카오 25~31분). 승강장 사이 도보: 신도림 1,734→0m, 옥수 3,483→0, 온수 2,052→0, 석남 1,587→0, 서울 4↔공항철도 1,112→0, 을지로3가 867→0, DMC 861→0, 초지 854→0, 대방 788→0, 석계 658→0, 수원 1,294→0.
- 안 고쳐진 쌍(transfers.txt 에 없음): 대곡(GTX-A)↔대곡(일반철도) 3,131m, 서울(지하·GTX-A)↔서울(경의중앙선) 약 1,035m.
### 배포
- 전국 그래프 재빌드 때 `prepare_gtfs` 산출 zip 에 이 스크립트를 한 번 태운다(add_station_entrances 앞뒤 무관). 로컬 Docker 메모리 7.75GB 로는 전국 빌드 불가(11GB 이상).

## subway-regional-timetable 운영 배포 (2026-11-16 05:2x KST)
### 배포
- worker/worker2 `nextroute:20261116-112711-2d7df272`, compose worker env `REGIONAL_SUBWAY_TIMETABLE_ENABLED: "true"`(백업 compose.yaml.bak-*-pre-regional-timetable, app.jar.bak-*-pre-regional-timetable). api 는 그대로(serving 은 앱 출시 뒤).
- 부팅 적재: stations=250 loaded=249 empty=1 unmatchedTerminal=12857 rows=190790, 119초.
### 함정
- 부산 3호선 대저행 endcode 318(대저 scode 317), 4호선 안평행 415(안평 414) ← 끝까지 가는 열차가 전부 unmatched(12,857 ≈ 3·4호선), 미남(401) 0건 / `BusanTrainTimeAdapter.ENDCODE_ALIASES`. 반여농산물시장 endcode 가 401·415 둘뿐 → 415=안평.

## 지방 지하철 trackability 500, 근처 역 노선 이름 (2026-11-16)
### 함정
- `SubwayTrainSelectionService.trackability` 의 `REALTIME_LINE_IDS.contains(null)` ← `Set.of` 는 null 에 NPE → 500(운영 여정 492, 11:46 4회) → 앱은 오류를 "추적 가능"으로 쳐 열차 고르기를 자동으로 연다 / null 이면 NO_REALTIME_LINE.
- `TrackRealtimeIdResolver.subway` 가 서울 노선 id 로 못 바꾼 노선을 이름까지 null 로 ← 앱이 "지하철" 로 채워 서면이 "지하철 · 지하철" / OTP 노선 이름 그대로 한 줄씩(lineId 는 null 유지 — 2호선 오인 방지). 앱 #121 역 시트의 `isRegionalSubwayLine(lineName)` 도 이걸로 통과.
### 미결
- 노선 색: 앱은 `lineId` 로 색을 찾는다(지방은 `gtfs:` → 기본 파랑). 서버 `routes`(이름·색 칩)는 지하철 줄에 아직 안 싣는다 — 앱 수정과 같이 별건.
### 검증
- `TrackRealtimeIdResolverTest`(지방 이름 한 줄씩, 서울+인천 섞임 순서, 이름 없음), `SubwayTrainSelectionServiceTest.trackabilityRegionalNullRouteId`, 관련 시험 + `contextLoads` 통과.

## 그래프 교체: 환승 승강장 + 요일별 시간표 (2026-11-16 12:39~12:41, 사용자 "지금 바로") 
### 배포
- 새 graphVersion `national-nojeju-202503-cal20260729_20270115-otp278-shaped-gbis-alllines-busrt-addtrips-subwayfix-osmfix-xfer-daytypes`. graph.obj sha256 c4ebaac6…bb07(922,258,199B), coverage 06a79565…bb7b6.
- 빌드(main 4b1e50cf 스크립트 + `fix/colocate-medoid`): 입력 zip `…-calend20261222.gtfs.zip` → `colocate_transfer_platforms.py --stops-file transfer-platform-fixes.txt`(18그룹 이동) → `build_otp_graph.sh --profile national --from-zip …-xfer.gtfs.zip --calendar-end 20270115 --day-types config/otp-national/day-types --holidays config/otp-national/kr-holidays.json --thresholds … --modes bus,subway`. 빌드는 Docker(로컬 Java 23 은 jar 실행 불가, class version).
- VPS `/srv/nextroute/otp/<GV>/` 업로드(2MB 440조각, sha 일치, 약 12분). 교체 스크립트 `tools/route-compare/swap_graph.sh`: 진행 여정 0 확인 → compose.yaml 5곳 + observability override 1곳 sed(백업 `*.bak-20261116-1239xx-pre-xfer-daytypes`, diff 10줄·2줄) → OTP(override 겹침, 이미지 명시) → api·worker·worker2 `--force-recreate`. OTP 중단 51초, 재시작 0, 메모리 3.80→3.86GiB/4.395GiB.
- 되돌리기: compose 백업 2개 복구 후 같은 순서(옛 그래프 `…-calext` 는 VPS 에 남김, 2027-01-09 까지 유효).
- 다음 재빌드 기한: 2027-01-15 전(창 = 빌드일 + 2개월).
### 확정
- 요일별 시간표는 지하철 route 91개 중 32개만 들어갔다(서울 3·7·8·9, 신분당, 신림, 우이신설, 김포, 부산 1·3, 대구 1·2·3, 광주 1, 부산 2 하행, 대전 1 상행). 남은 20개 노선 = 이슈 #590. 사용자 확인: 지하철은 전부 교체 대상.
- 승강장을 모을 위치 = 그룹의 medoid(가장 먼 형제가 가장 가까운 승강장). 중심점은 기각.
### 함정
- 중심점으로 모으면 디지털미디어시티(폭 267m)가 선로 부지 한가운데로 가서 엉뚱한 길에 붙는다 → 그 역 도착 경로가 8~12분 늘었다(오목교→DMC 38→47분). medoid 로 바꾸니 27분.
- medoid 도 승강장이 최대 150m 움직인다: 서울역 1호선 도착이 좌표 검색에서 +3~4분(부평→서울역 49→52). 역 이름 검색(가상 역 출발·도착)은 출구 복제가 안 움직여 영향 없음.
### 검증
- 로컬(운영과 같은 이미지, 새 그래프 18082 vs 운영 18080): 환승 = 부천→광명사거리 34→16분(1호선>7호선), 압구정→왕십리 3호선>경의중앙선 21분 신규, 검단사거리→부평구청 45→38분, 구디→송내 2호선>1호선 82→37분. 휴일 = 일요일·12-25 23:40 에 3·8·9호선 평일 막차 사라짐, 7호선 경로 바뀜, 화요일은 운영과 같음, 비대상 2호선은 그대로. 평일 회귀 = 105 OD 지하철만 검색 중 69개 완전 동일, 36개는 이동한 역을 지나는 경로.
- 운영(교체 후, API 80 OD 14:00 출발): 오류 0, 카카오 최단 ±5분 45→49/80, 상위 3개 일치 73→76%, 지하철 경로 일치 73→76%, 검색 평균 2.59→2.31s. serviceTimeRange.end 2027-01-16 00:00 KST.

## 혼합 경로: 노선을 빼고 전 수단으로 재검색 (otp-kakao-parity 2차, 2026-11-16)
### 확정
- 카카오 상위 7개 경로(80 OD, 523개) 구성 = 지하철만 299, 버스+지하철 191(37%), 버스만 33. 우리 일치율 = 지하철만 73%, 혼합 23%, 버스만 76%. 순위별 1위 94% → 5위 37%.
- 지하철 대안 검색을 "철도만"에서 "원래 수단 그대로"로 바꾼다(`railAlternativeAllModes=true`). 뺀 노선 구간을 버스로 잇는 경로가 같이 나온다. 운영 OTP 사전 계산(표시 상한 적용 전): 전체 55→69%, 상위 3개 76→80%, 지하철만 73→70%, 혼합 23→62%.
- 이 호출은 nextLegs 를 싣지 않는다(`RoutingQuery.withoutAlternativeLegs`).
- 기각: 도보 가중치 올린 재검색(walk reluctance 5·8) → 혼합 25→31% 뿐.
### 함정
- 로컬 → 운영 OTP SSH 터널은 낮에 매우 느리다(500KB 응답 3~5.5초, VPS 안에서는 0.03초). 터널을 거친 실측에서 80 OD 중 35·62개가 "OTP 응답 시간 초과"로 나왔지만 운영 검색은 정상(api 로그 시간 초과 0). 낮의 응답 시간 실측은 VPS 안에서 잴 것.
- VPS 안에서 실제 planConnection 질의로 잰 호출 시간(80 OD): 본 검색 평균 1.10s(p90 1.51), 철도만 + 노선 제외 0.25s(p90 0.52), 전 수단 + 노선 제외 1.18s(p90 1.68, 최대 4.11, 2초 초과 146건 중 4건). 검색당 추가 호출 평균 1.8회 → 검색이 1.5~2초 길어질 수 있다.
- OTP 로그 `An I/O error has occurred while writing a response message entity` = 앱이 예산(2초)에서 끊은 추가 검색에 OTP 가 뒤늦게 답을 쓰다 난 것(같은 시각 api 로그 `[OTP] 응답 시간 초과 budgetMs=2000`). 장애 아님.
- 버스 묶음: 같은 승하차 정류장 기준. 묶인 노선의 탑승시간은 대표와 75% 가 ±1분, 87% 가 ±3분, 5분 넘게 차이 11%(최대 9.3분) — 응답에는 대표 시간만 실린다.
- 카카오의 "사당역(중) 정류장 21028: 540, 502, 11-5 …" 는 카카오 자료에서 한 정류장이다. 우리 GTFS 는 502·540 을 다른 정류장(사당역)에 둔다 — 묶기 규칙이 아니라 정류장 자료 차이.
### 검증
- `./gradlew test --tests '*RouteSearchService*' --tests '*KakaoParity*' --tests '*OtpRoutingAdapter*' --tests '*BusLaneMerger*' --tests '*ItineraryRanker*'` → 136 tests, 실패 0.

## 버스 묶음: lane 별 탑승시간 (bus-lane-selection PR-1, 2026-11-16)
플랜 `docs/plan/bus-lane-selection/`. 이슈 #598, #599, 총괄 #603.
### 확정
- `LaneResult.rideSeconds`(nullable, 끝 칸) 추가. 대표 lane = 구간 탑승시간, 묶인 lane = 그 노선의 정적 탑승시간(OTP nextLegs 또는 같은 지문 후보의 시각). 모르면 null → 소비처는 구간 `sectionTime` 으로 대신한다. 사용자 승인(2026-11-16 "추가한다").
- 환승 대기: `TransferArrivalEnricher.processWave` 가 탄다고 본 lane(`prev.basisLaneIndex`, 가장 먼저 오는 노선)의 `rideSeconds` 로 다음 정류장 도착을 잰다. 전에는 구간 값(대표)이라 묶인 다른 노선이 먼저 오면 그 차만큼 어긋났다.
- 알림 소요 추정(`RouteSearchTravelTimeEstimator`)도 고른 lane 의 탑승시간을 쓴다.
- 사용자 결정: 앱은 **버스 탑승 시점**에 탄 노선을 선택하게 한다(여정 시작 때가 아니다). PR-2 는 탑승 이벤트의 노선 선택으로 설계한다.
- 묶음 허용 기준(1.3배 + 5분)은 그대로(보류, #599).
### 좌표
- `application/route/dto/LaneResult.java`, `LegacyRouteResponseMapper`(버스 분기 lane 생성), `TransferArrivalEnricher.rideSeconds(busSp, laneIndex)`, `RouteSearchTravelTimeEstimator.BusLaneChoice.rideSec`
### 함정
- 묶인 노선의 실제 차이(운영 OTP 80 OD, 묶인 노선 125개): 탑승시간 = 75% ±1분, 87% ±3분, 11% 5분 초과(최대 9.3분). 선(polyline) = 94% 가 대표와 30m 안, 4% 는 400m~1km 벗어남(8100↔M4102, 3030↔917, M5121↔M5115, 310↔602). 중간 정류장 목록이 대표와 같은 것 74%. → 탑승 노선이 정해지면 선과 정류장 목록은 그 노선 것으로 다시 받아야 한다(PR-2).
- `LaneResult` 는 검색 스냅샷에 JSON 으로 저장된다. 새 칸이 없는 옛 JSON 은 null 로 읽힌다(테스트로 고정).
### 검증
- 단위: LegacyRouteResponseMapper·TransferArrivalEnricher·RouteSearchTravelTime·RouteSearchService·JourneyCompiler·OdSay 묶음 → 실패 0(같이 걸린 JourneyHeartbeatIT 1건은 DB env 없이 돌아서 컨텍스트 실패 — 기존 무관, env 로 재실행해 통과).
- IT(st-pg, st-redis): NextrouteApplicationTests, JourneyHeartbeatIT, JourneyStartIT, RouteSearchSnapshot*, RouteSearchRealtimeDeadlineIT, RerouteAcceptIT → 75 tests, 실패 0.
- 리뷰(서브에이전트) 반영: ①대표 lane 탑승시간을 모르면 승하차 시각 차로(묶인 노선과 같은 기준) ②대표 lane 의 `rideSeconds` 는 반올림 전 초 값이라 lane 이 하나인 구간도 환승 대기·알림 추정이 분 반올림(최대 30초) 만큼 달라진다 — 의도, 주석에 명시 ③여정 단계 탑승 소요(`JourneyCompiler`, `TrackJourneyStartService`)는 탑승 노선이 정해질 때까지 구간 값 그대로(PR-2) ④테스트 추가: 버스→버스 환승에서 먼저 오는 lane 의 840초로 다음 정류장 도착 계산(`transferArrivalUsesTheRideTimeOfTheEarliestLane`), 알림 추정이 고른 lane 의 탑승시간 사용, 605초 구간. 확인된 것: `basisLaneIndex` 는 직전 버스 구간 `lanes()` 의 순번이 맞고, 스냅샷은 엄격 모드가 아니라 옛·새 JSON 양쪽 호환. 테스트 81, 실패 0.

## 버스 묶음: 서는 정류장이 같은 노선만 (2026-11-16, 사용자 결정)
### 확정
- 묶는 기준 = 승차부터 하차까지 **서는 정류장 목록이 대표와 완전히 같은 노선**. 승하차 정류장만 같은 노선은 묶지 않고 따로 보인다(`ItineraryRanker.fingerprint` 버스 지문 = 정류장 목록 전체, `BusLaneMerger.select` 가 목록 비교). 목록을 모르는 편은 묶지 않는다.
- 근거(운영 OTP, 묶인 노선 125개): 정류장 같은 92개 = 대표와 탑승시간 차 최대 2.2분, 선 이탈 최대 44m. 정류장 다른 33개 = 최대 9.3분, 1,010m(5분 초과 14개). 묶음이 있던 구간 48개 중 39개는 묶음 유지, 구간당 2.6 → 2.4개.
- 탑승시간 기준(1.3배 + 5분)은 안전장치로 남김(정류장이 같으면 걸릴 일이 거의 없다) → #599 는 사실상 해소.
- nextLegs 에 `stopCalls{stopLocation{gtfsId}}` 를 같이 묻는다.
### 함정
- OTP 응답이 커진다: 본 검색 평균 182KB → 460KB(최대 1.5MB, nextLegs 가 지하철 구간에도 붙음). OTP 시간은 평균 1.10s 로 같다(VPS 안 측정). 로컬 SSH 터널로는 훨씬 느리게 보인다.
- 카카오는 승하차만 같은 노선도 묶는 것으로 보여 묶음 구성이 카카오보다 적을 수 있다(내비 정확도를 택함).
### 검증
- `./gradlew test --tests '*ItineraryRanker*' --tests '*BusLaneMerger*' --tests '*OtpPlanConnectionMapper*' --tests '*RouteSearchService*' --tests '*LegacyRouteResponseMapper*' --tests '*OtpRoutingAdapter*' --tests '*KakaoParity*'` → 197 tests, 실패 0. 신규: onlyIdenticalStopListsMerge, busByStopsSeparatesDifferentIntermediateStops, fixture 에 stopCalls 있는 nextLegs.

## 묶인 버스마다 다음 환승 대기 (bus-lane-selection, 2026-11-16 사용자 요청)
### 확정
- `TransferArrival.onwardWaits`(nullable 목록, 추가만 하는 계약 변경): 버스 구간의 lane 마다 "그 버스를 타면 다음 버스 구간에서 lane 별로 얼마나 기다리나". 항목 `OnwardWait{laneIndex(다음 구간), routeId, userArrivalAt, predictedArrivalAt, waitSeconds}`.
- 다음 구간의 `transferArrivals` 는 지금처럼 가장 먼저 오는 lane 을 탔다고 본 값(기본). 앱은 사용자가 고른 버스의 `onwardWaits` 로 환승 대기를 보여 준다.
- 닿는 시각 = 그 lane 의 도착 예측 + 그 lane 의 `rideSeconds` + 사이 도보. 추가 API 조회 없음 — 다음 구간 lane 이 이미 받은 서울 실시간 도착(`arrMatched`)으로만 잰다.
- 같은 `transferArrivals` 목록에 lane 당 여러 줄을 넣는 안은 기각: 앱 `getBoardingWaitForLane` 이 lane 별 최소 대기를 고르므로 시나리오가 섞인다.
### 함정
- 다음 구간이 경기·TAGO lane 이거나 서울 실시간에 그 시각 이후 차가 없으면 `predictedArrivalAt`·`waitSeconds` 가 null(모름). 모델(ML) 대기는 시나리오에 쓰지 않는다.
- 붙는 조건: 앞 lane 이 AVAILABLE·ARRIVAL_TIME_APPROXIMATE 이고 다음 버스 구간이 있을 때만. 다음이 지하철이면 없다(지하철 대기는 앱이 좌표로 묻는다).
- 버스 3번 갈아타는 경로: 각 구간은 바로 앞 구간 lane 기준 한 단계만 싣는다(조합 폭발 방지).
### 검증
- 단위 149(TransferArrivalEnricher·RouteSearchTravelTime·RouteSearchService·LegacyRouteResponseMapper), 실패 0. 신규 단언: 750B 를 타면 다음 정류장 13:19:50 도착·대기 600초, 360 을 타면 13:18:50 도착·대기 660초, 마지막 버스 구간은 null.
- 리뷰(서브에이전트) 반영: ①다음 구간이 경기·TAGO lane 이면 이미 받은 `regionalResult.boardableAt(닿는 시각)` 으로 대기를 잰다(전에는 항상 null) ②`OnwardWait` 의 null 은 "모름"이다 — 도착 정보는 다음 한두 대뿐이라 닿는 시각이 그 뒤면 비운다. "차 없음"·"대기 0" 아님(주석 수정, 앱 이슈에 명시) ③테스트 추가: 탈 수 없는 lane 에는 안 붙음, 아는 두 대보다 뒤면 null, 옛 JSON(칸 없음) → null·새 JSON 왕복. 확인된 것: 스냅샷은 Spring 기본 ObjectMapper(모르는 칸 무시)라 옛·새 버전이 섞여도 읽힌다, `rebuild`·`WalkSegmentEnricher` 는 목록을 그대로 넘겨 새 칸이 안 사라진다. 경기·TAGO 경로의 시나리오 테스트는 없음(코드 경로만). 테스트 157, 실패 0.

## 탄 버스 노선 선택 (#598, bus-lane-selection PR-2, 2026-11-16)

### 확정
- `POST /api/journeys/{id}/bus/route-selection {routeOptionId, routeRevision, legIndex?}` → 200 `JourneySnapshot`. `legIndex` = **탑승**(RIDE_BUS) 구간 순번(지하철 열차 선택과 같은 규칙), 생략 시 지금 단계 기준(대기 중이면 다음 구간).
- 개정본을 새로 만들지 않는다. 대기 + 짝 탑승 단계의 `selectedRouteOptionId`·`routeId` 만 바꾼다(묶인 노선은 서는 정류장이 같다, #605).
- **`commandVersion` 불변**, `evaluationVersion` +1. 앱이 선택 직후 탑승 전이를 보내는데 명령 번호를 올리면 그 전이가 409(STALE_COMMAND_VERSION)다.
- 재탐색 수락: 복제한 앞 구간은 고른 후보를 `optionIndex` 로 이어받는다. 새 구간은 첫 후보.
- 지도 좌표 버전 키 = `{rev}:{카탈로그}[:{바인딩}][:b{단계}.{후보}…]`. 첫 후보만 고른 여정은 키 불변.
- 오류: 404 JOURNEY_NOT_FOUND / 409 JOURNEY_NOT_ACTIVE·STALE_ROUTE_REVISION / 422 BUS_ROUTE_SELECTION_NOT_ALLOWED·BUS_ROUTE_OPTION_NOT_FOUND.

### 함정
- 🔴 `journey_leg.vehicle_id` 를 엔티티로 비우면 안 된다 ← V61 CHECK 가 `vehicle_id`·`vehicle_id_type`·`vehicle_source` 를 묶고, 뒤 둘은 엔티티에 없다(단독 추적 워커의 부분 UPDATE 전용). 처음엔 선택 때 비우게 짰다가 IT 가 잡았다.
- 🔴 `JourneyLeg` 에 `@DynamicUpdate` 를 붙였다 ← 진행 보고(`applyProgressIfNewer`)는 여정 행을 잠그지 않는 bulk UPDATE 라, 엔티티 flush 가 전 칼럼을 쓰면 그 사이 들어온 진행 값(과 워커가 쓴 차량 칼럼)을 옛 값으로 덮는다. 이제 단계 저장은 바뀐 칼럼만 쓴다(전 단계 저장 경로 공통 변화).
- 재평가는 `scheduleEvaluationAt(now)` 로 건다 ← `ReevaluationTrigger` 는 평가가 돌고 있으면 dirty 표시만 해서, 그 평가가 옛 노선 예측을 방금 비운 칸에 다시 쓴다. `next_evaluation_at` 을 바꾸면 그 평가의 저장이 소유 검사에서 떨어진다.
- 탑승 단계의 `remainingStops`·진행도·근거는 비우지 않는다 ← 앱 관측이고, 비우면 `BusRideLocator` 가 "진행 없음"으로 떨어진다. 대기 단계의 `predictedEndAt`·근거는 비운다 ← 남기면 평가기의 90초 유예(#480) 동안 옛 버스 도착 시각이 보인다.
- 비고: 후보의 `routeId` 가 null 일 수 있다(다른 지역 노선이 묶였고 id 가 안 풀린 경우). 고를 수는 있고, 실시간 도착은 "모름"이 된다.

### 좌표
- `application/journey/service/BusRouteSelectionService.java`
- `infrastructure/adapter/in/api/journey/JourneyBusRouteSelectionController.java`, `dto/BusRouteSelectionRequest.java`
- `domain/journey/entity/JourneyLeg.java` `reselectRouteOption`
- `application/journey/service/RerouteAcceptTxService.java` `carriedOption`
- `application/journey/service/JourneyNavigationGeometryService.java` `busSelectionToken`

### 미결
- 앱(jette-app#127): 탑승 때 노선 고르기, 선택 뒤 좌표 다시 받기.
- 선택 직후 다음 평가(수 초)까지 환승 판정·위험 알림 문구의 노선 이름은 옛 노선 기준일 수 있다(다음 평가가 다시 쓴다).
- 감사 행(journey_event)은 안 남긴다. 로그 `[BusRouteSelection]` 한 줄.

### 배포
- 마이그레이션 없음. api·worker·worker2 같은 이미지(워커가 선택된 후보를 읽는다).

### 검증
- `./gradlew test --tests '*BusRouteSelection*' --tests '*RerouteAcceptIT*' --tests '*JourneyEvaluationIT*'` → 82 통과(st-pg, st-redis).
- 여정 전체: `--tests 'watoo.grd.nextroute.application.journey.*' --tests '…domain.journey.*' --tests '…in.api.journey.*'` → 1,999 중 실패 1, 건너뜀 6. 실패 = `RerouteRemainingPathOtpLiveIT`(기존 무관: 그 시험의 `routing.otp.concurrency.lease-ms=12000` 이 설정 검증 17000 에 걸려 컨텍스트가 안 뜬다. OTP 터널이 열려 있을 때만 도는 시험).
- 변이 확인: `carriedOption` 을 `firstOption` 으로 되돌리면 `keepsUserSelectedBusRouteOnCopiedLegs` 가 실패한다.
- 리뷰(서브에이전트) 반영: ①갱신 신호 전에 단계·여정을 직접 flush(신호가 예외를 삼켜 원인이 가려지는 것 방지) ②지워진 후보 422 시험 추가 ③`vehicleId` 주석 정정 — 지금 차량 칼럼을 쓰는 코드는 main 에 없다(위 함정의 "워커 부분 UPDATE" 는 V61 주석을 옮긴 것, ~~단독 추적 워커가 쓴다~~ 현재 쓰는 코드 없음).
- 리뷰가 남긴 미결(고치지 않음): ①탑승 중 재선택과 진행 보고가 수 ms 겹치면 교착으로 한쪽이 5xx(잠금 순서가 반대. 구간 전이도 같은 구조). 앱은 다시 보내면 된다 ②재탐색 보드가 옛 노선으로 계산한 "중간 하차" 후보를 선택 뒤에도 잠시 들고 있을 수 있다. 수락하면 `RideTruncationResolver` 가 노선 불일치로 거절한다(잘못 반영되지는 않음). 다음 보드 갱신이 바꾼다 ③선택 직전에 줄 선 위험 알림은 옛 노선 이름으로 나갈 수 있다 ④`@DynamicUpdate` 가 진행 보고를 안 덮는다는 것 자체를 고정하는 동시성 시험은 없다.

## 다음 환승 대기를 예측 모델로 채우기 (onwardWaits, 2026-11-16)

### 확정
- `onwardWaits[]` 는 실시간(다음 한두 대) → 없으면 도착 예측 모델(운행 중 차량별 예측 중 닿은 뒤 첫 차) 순으로 잰다. 대표 lane 의 환승 대기와 같은 순서.
- 새 칸 `onwardWaits[].source` = `REALTIME` | `MODEL` | null(모름). 기존 칸은 그대로.
- 모델은 서울 노선만. 경기·TAGO lane 은 실시간 밖이면 여전히 모름.

### 함정
- 운영 실측(11-16 배포 직후): 버스→버스 경로의 `waitSeconds` 가 전부 null 이었다 ← 환승 정류장에 닿는 시각(보통 15분+ 뒤)이 실시간 두 대 범위 밖. 실시간만 보던 #606 구현의 한계.
- 대표 lane 이 실시간으로 잡혀도 모델을 부르는 경우가 생겼다(`LaneCtx.modelForOnward`) ← 묶인 다른 버스는 더 늦게 닿아 실시간 밖일 수 있다. 그때만 그 노선의 위치 조회 1회 + 모델 벡터가 추가된다(대표도 실시간 밖이면 원래 부르던 호출을 재사용, 추가 0).
- 모델은 지금 운행 중인 차량만 안다. 아직 기점을 떠나지 않은 차는 없어서, 먼 미래 도착은 여전히 모름일 수 있다.

### 좌표
- `application/route/service/TransferArrivalEnricher.java` `attachOnwardWaits`, `onwardUserArrivals`, `needsModelForOnward`, `modelArrivals`
- `application/route/dto/OnwardWait.java` `source`

### 검증
- `./gradlew test --tests '*TransferArrivalEnricher*'` → 38 통과(신규 3: 모델로 채움, lane 별 실시간·모델 혼합, 모델 꺼짐이면 모름·미호출).

## OTP 그래프: 서울 버스를 공식 API 로 갱신 (#611, 2026-11-16 밤)

### 확정
- 그래프의 서울 버스(2025-03 KTDB)를 서울 버스 공식 API(`getStaionByRoute`, `getRoutePath`)의 현재 정류장·노선 선으로 덮어쓴다. 경기 `apply_gbis_routes.py` 를 그대로 쓰고 `--provider seoul` 만 더했다(운행편·시각은 유지, 정류장 순서·선·이름만 교체).
- 통과 지점 = 정류장 번호(arsId)가 없거나 이름에 `(경유)`·`(미정차)`·`(가상)`. 정류장에서 뺀다.
- 피드에 없는 서울 노선 33개는 `add_seoul_routes.py` 로 추가. **시각은 추정**(공식 선 거리 ÷ 고정 속도 16km/h, 공항버스 35km/h, 정차 10초, 첫차~막차를 배차간격으로). `timepoint=0`.
- 빌드: `OTP_OSM=…-osmfix.osm.pbf runner/build_otp_graph.sh --profile national --from-zip <운영 zip …-daytypes.gtfs.zip> --seoul-bus data/seoul-bus/raw --seoul-new-routes data/seoul-bus/routes-info.tsv --thresholds … --modes bus,subway --graph-version …-seoulbus`(2i, 2j 단계, 접미사 `-seoulbus`).

### 함정
- 🔴 그래프의 서울 노선 737행 중 74행은 id 에 `_U`·`_D` 가 붙는다(`BR_TAGO_SEB100100419_U`). 표시 없는 id 로만 조회하면 "노선 없음"으로 잘못 센다 — #611 첫 집계가 69개라고 했다가 33개로 정정한 원인.
- 공식 정류장 목록에 태그 없는 통과 지점이 있다("영종대교", "북인천IC", "공항입구JC") ← arsId 가 비어 있다. 이름 태그만 보면 공항버스가 다리에 서게 된다.
- 순환 노선의 첫 정류장이 선의 끝 쪽에만 붙으면(같은 터미널의 다른 층) 모든 정류장 위치가 선 끝으로 뭉개진다 ← 단조 배정. 첫 정류장 후보에 선 시작점을 넣어 해결(`first_may_be_line_start`, 서울만).
- 옛 정류장이 공식 선에서 150m 넘게 벗어난 운행편(N6002, 동작05-1)은 선만 바꾸면 선도 정류장도 안 맞는다 → 공식 목록 전체로 교체(`offLine`, 56편).
- 서울 표(`bus_route`)에 없는데 그래프에는 있던 5개 노선(8553출근, N6001, 관악02, 774, 노원13)도 공식 API 에는 있다 → 표가 빠뜨린 것. 수집 목록에 따로 넣었다.
- `configure("gbis")` 가 값을 되돌리지 않으면 한 프로세스에서 provider 를 바꿔 쓰는 시험이 서로 오염된다.

### 좌표
- `tools/transit-routing-benchmark/runner/fetch_seoul_routes.py`, `apply_gbis_routes.py`(`load_seoul`, `configure`), `add_seoul_routes.py`, `test_seoul_routes.py`, `build_otp_graph.sh`(2i, 2j)
- 대조·검증 도구(추적 안 함): `tools/route-compare/seoul_stops_audit.py`, `seoul_stops_judge.py`, `seoul_graph_verify.py`, `graph_ab.py`

### 검증
- 단위: `python3 -m unittest runner/test_seoul_routes.py runner/test_apply_gbis_routes.py` → 27 통과.
- 적용 리포트: 서울 운행편 62,618 중 62,230 정류장 교체(id 일치 59,944, 좌표 근접 1,553, 순환 671, offLine 56, 방향 6), 선만 교체 388(5개 노선, 정류장~선 최대 100m), 미변경 0. 정류장 추가 88, 이동 12,619, 이름 변경 1,286. 누락 노선 33개·720편·정류장 79개 추가.
- 새 그래프(로컬 18082) 전수 대조: 공식 733개 노선 중 정류장·순서 같음 719, 순서·구간만 다름 3, 일부 구간만 운행 9, 공식에 없는 정류장 남음 2(774, 서초21 = 선만 교체된 노선). 이전 그래프: 같음 522/728, 다름 130, 없음 33.
- 검색 회귀(80 OD, 11-17 08:30, 운영 그래프 대비): 오류 0, 최단 시간 ±1분 79, 단축 1(봉천→옥수 58→54분), 경로 목록 동일 73, 다름 7.
- 빌드 이슈 수(오전 그래프 → 새 그래프): ShapeGeometryTooFar 415 → 476, HopSpeedFast 2,844 → 3,030, HopZeroDistance 11,008 → 10,424.

### 미결
- 선만 교체된 5개 노선(506, 774, 은평03-1, 은평03-?, 서초21)은 옛 정류장이 남는다.
- 추가한 33개 노선의 시각은 추정이다. 실제 시간표를 구하면 교체.
- 경기·지방 노선의 공식 전수 대조는 안 했다(경기는 GBIS 로 이미 덮어씀).
- 서울 표(`bus_route_stop`)도 4개 노선(145, 273, 405, 서초09)이 공식과 다르고 5개 노선이 없다 → 정적 배치 1회 필요.

### 추가 (2026-11-16 22:00~22:55, 선 품질 확인과 운영 교체)
#### 확정
- 서울 선은 다시 맵 매칭하지 않고 공식 `getRoutePath` 를 쓴다(사용자 확인: "확인 없이 진행"). 근거 = 정류장이 안 바뀐 일반 노선 520편에서 새 선의 점 98.2% 가 옛 맵 매칭 선 30m 안(p50 4.4m, p90 10.6m), 반대 방향 98.6%.
- 공식 선의 삐침은 빌드 때 지운다(`despike`: 150도 넘게 되돌고 한쪽이 40m 미만인 꼭짓점 제거). 실데이터 1,533곳 → 0, 점 677,198 → 670,471.
#### 함정
- 공식 선은 도로 링크를 이어 붙인 것이라 링크가 만나는 곳에서 5~15m 뒤로 갔다가 다시 간다(노선당 평균 2곳). 지도에서 가시처럼 보인다 ← 사용자가 "선이 끊기지 않고 도로 밖으로 안 나가게 맵 매칭해 뒀다"고 물어서 측정하다 발견.
- 공항버스(방향 표시 노선)는 옛 맵 매칭 선이 20~40% 짧았다(6500: 공식 구간거리 합 90.1km, 새 선 90.7km, 옛 선 66.8km) ← 정류장 사이가 수십 km 라 매칭이 다른 길을 골랐다. 이 차이는 회귀가 아니라 수정이다.
- `xargs -I{} sh -c '…긴 문자열…'` 은 "command line cannot be assembled, too long" 으로 한 건도 안 돈다 → 조각 하나를 올리는 작은 스크립트를 만들고 `xargs -P 4 -n 1 script`.
#### 배포
- 새 graphVersion `national-nojeju-202503-cal20260729_20270115-otp278-shaped-gbis-alllines-busrt-addtrips-subwayfix-osmfix-xfer-daytypes-seoulbus`. graph.obj sha256 9a4e6334…dd4663(925,239,476B), coverage 19bcd1ee…2d79.
- 교체 22:51:16~22:53:12(사용자 "운영 교체도 바로 하자", 진행 여정 0 확인). OTP 중단 52초, 재시작 0, 메모리 3.80GiB/4.395GiB. api·worker·worker2 재생성(이미지 65072dff 그대로). compose 백업 `*.bak-20261116-2251xx-pre-seoulbus`, 스크립트 `tools/route-compare/swap_graph_seoulbus.sh`.
- 되돌리기: compose 백업 2개 복구 후 같은 순서(옛 그래프 `…-xfer-daytypes` 는 VPS 에 남김).
- 업로드: 2MB 442조각 4개 병렬 약 3분(순차는 30분 페이스였다).
#### 검증 (운영)
- OTP: 600번 광화문역6번출구 → 시청역8번출구 → 서울역, 새 노선 7716 조회됨, serviceEnd 2027-01-16.
- API 8개 OD: 전부 경로 반환(최단 15~62분), 버스 구간 56개 모두 선과 정류장 id 있음, 서울 실시간 도착 AVAILABLE 정상. ERROR 로그 0(api, worker, worker2, otp).
- 기존 무관: 경기 버스 도착 API(apis.data.go.kr) I/O 오류로 경기 lane 일부가 ERROR(광화문→서울대 15건). 그래프와 무관한 외부 호출 실패.
- 남음: 6411·6511 이 서울미래초등학교·거리공원 정류장에서 STOP_MAPPING_FAILED(교체 전에도 그랬는지 미확인).

## 묶인 버스 중 운행이 끝난 노선은 구간에서 뺀다 (2026-11-17)
### 확정
- 한 구간에 버스가 여러 개 묶였을 때, 서울 실시간이 "운행종료"(첫째·둘째 도착 메시지 모두, 첫차 전 예외는 `BusServiceEnded`)라고 한 노선은 `lanes[]` 와 `transferArrivals[]` 에서 뺀다(사용자 결정 2026-11-17, 앱 화면에 "143 운행종료" 칩이 보여서).
- 구간의 노선이 **전부** 끝났으면 건드리지 않는다 — 그 경로는 기존 `withoutEnded`(#400)가 통째로 뺀다.
- 실시간을 못 읽은 노선(경기·TAGO·해석 실패·차단·예산)은 근거가 없어 남긴다.
- "막차"(지금 오는 차가 마지막, 다음이 운행종료)는 탈 수 있으므로 남긴다.
### 함정
- lane 순번이 당겨지므로 세 곳을 같이 고친다: 이 구간 `transferArrivals[].laneIndex`, 다음 버스 구간의 `basisLaneIndex`, 앞 버스 구간의 `onwardWaits[].laneIndex`. 하나라도 빠지면 앱이 다른 버스의 값을 보여 준다.
- 대표 노선(lane 0)이 끝났으면 다음 노선이 lane 0 이 된다. 구간의 `sectionTime`·선·정류장은 옛 대표 값이 남지만 묶인 노선은 정류장이 같아(#605) 차이는 탑승시간 최대 2분.
- 검색 시점 기준이다. 검색 뒤에 끝나는 노선은 스냅샷에 남는다 → 앱의 실시간 도착 화면도 같은 규칙으로 걸러야 한다(jette-app#130 에 적음).
### 좌표
- `TransferArrivalEnricher.withoutEndedLanes`, `SubPathResult.withLanesAndTransferArrivals`, `TransferArrival.reindexed`
### 검증
- `./gradlew test --tests '*TransferArrivalEnricher*' --tests '*RouteSearchService*' --tests '*RouteSearchTravelTime*'` → 118 통과(신규 2 + 기존 시험 1개 확장: 끝난 노선만 빠짐, 가운데가 빠져도 세 순번 일치, 실시간 없는 노선은 남음).

## OTP 그래프: 역 출구와 환승을 통로(pathways)로 잇기 (#601, 2026-11-17 새벽)

### 확정
- 승강장마다 출구 자리에 출입구(`VEN_`, location_type=2)를 두고 출입구 ↔ 승강장 통로를 넣는다. 시간 = 직선거리 ÷ 1.0m/s + 60초(최소 90초). 카카오의 "N번 출구까지 도보"와 거의 같다(50m 2분, 116m 3분).
- `transfers.txt` 의 환승 쌍(둘 다 출구가 있는 승강장)은 승강장 ↔ 승강장 통로로 잇고 시간은 피드의 최소 환승 시간(최소 60초).
- 모든 노선 역(`VSA_`)의 승강장 복제(`VSA_P_`) ↔ 실제 승강장은 1초 통로 — 역 이름 검색은 전처럼 승강장에서 바로 출발·도착한다.
- 그래프는 **출입구를 다시 붙이는 OTP 빌드**로 만든다(`tools/transit-routing-benchmark/otp-patches/`). 운영 OTP 이미지는 그대로.
- 빌드: `OTP_JAR=data/input/otp-h-only-9dbfb229-entrance-relink.jar OTP_JAR_SHA256=71adf49d… OTP_OSM=…-osmfix.osm.pbf runner/build_otp_graph.sh --profile national --from-zip <…-seoulbus.gtfs.zip> --station-pathways --thresholds … --modes bus,subway --graph-version …-seoulbus-pathways`(2k 단계, 접미사 `-pathways`).

### 함정
- 🔴 **통로가 있는 승강장은 OTP 가 길에 직접 붙이지 않는다**(`StreetLinkerModule`: `hasPathways()` 면 건너뜀). 그래서 ①문제 역에만 통로를 넣으면(실험 1) 같은 역 환승이 "출구로 나갔다 다시 들어오기"가 된다(가산디지털단지→인덕원 25→38분) → 환승 쌍도 통로로 이어야 한다 ②역 이름 검색(`VSA_`)의 승강장 복제는 길에 붙어 있어 실제 승강장까지 출구를 돌아간다(양끝 +3분, 실험 2) → 복제 ↔ 승강장 1초 통로.
- 🔴 **OTP 는 도로 섬 정리(island pruning) 뒤 정류장만 다시 붙이고 출입구는 안 붙인다**(`IslandPruningModule` 가 `linkTransitStops` 만 다시 부름). 보행 권한을 잃은 섬에 붙어 있던 출입구는 끊긴다 → 그 역 출구가 통째로 막힘(실험 3: 구로·상록수·가좌 등 출구 66곳 "경로 없음", 구로역 1번 출구 → 신도림역까지 17분). 패치로 해결.
- 원인(운영 그래프): 승강장 정류장이 좌표에서 가장 가까운 길 한 곳에만 붙는다. 선로 반대편이면 이쪽 출구에서는 돌아간다. 역 이름 검색은 가상 역이라 멀쩡해서 그동안 안 보였다(카카오 비교도 역 이름 검색만 했다).
- 좌표가 **승강장 지점 그 자체**인 검색은 느려진다(80 OD 평균 +4.3분): 길에서 출구까지 걷고 통로로 승강장까지 다시 들어가는 시간이 든다. 실제 사용에서는 역 이름이면 가상 역으로 붙고, 그 밖의 좌표는 이 시간이 드는 것이 맞다(카카오도 출구 ↔ 승강장을 센다: 을지로3가 11번 출구 320m 6분).
- 걷기 경로가 역 안을 지나갈 수 있다(출구 → 승강장 → 다른 출구). 문제 역의 가장 먼 출구 쌍 348개 중 131개가 3분 넘게 줄었다(예: 주안역 6번 ↔ 1번 28분 → 5분). 개찰구 안을 지나야만 하는 역이면 실제와 다르다 — 역별로 가려내지 못했다.
- `stations` 이름으로 역을 고르는 측정 스크립트는 같은 이름의 다른 도시 역(화정: 고양 / 광주)을 집을 수 있다 → 좌표로 가까운 역을 고른다.

### 좌표
- `tools/transit-routing-benchmark/runner/add_station_pathways.py`, `test_add_station_pathways.py`, `build_otp_graph.sh`(2k), `otp-patches/`
- 측정 도구(추적 안 함, `tools/route-compare/`): `exit_walk_audit.py`, `xfer_walk_audit2.py`, `through_station.py`, `graph_ab_station.py` + `abs_cmp.py`, `why_missing*.py`

### 검증 (운영 그래프 `…-seoulbus` → 실험 그래프, 로컬에서 운영과 같은 OTP 이미지로 기동)
| 항목 | 운영 | 새 그래프 |
|---|---|---|
| 출구 → 승강장이 직선거리 기준보다 3분 넘게 긴 역(1,234개 중) | 304 | 0 |
| 그 쌍 수(5,700 중) / 경로 없음 | 923 / 4 | 0 / 0 |
| 출구 좌표에서 출발하는 실검색(주안·송내·신도림·가산디지털단지·을지로3가·동작·옥수·광운대·부천·구로·상록수·관악·제물포) | 다른 역이나 10~77분 걷기 | 그 역에서 1.5~3.2분 걷고 탑승 |
| 지하철 ↔ 지하철 환승 걷기가 피드보다 3분 넘게 긴 쌍 | 14(복정 +9.3분 등) | 0 |
| 역 이름 검색 80 OD 최단 소요 | — | ±1분 53, 빨라짐 21, 느려짐 6(뜯어 본 3개는 도착이 더 이름), 평균 −0.75분 |
| 카카오 최단 대비 5분 넘게 긴 구간(79 중) | 13 | 9 |
- 단위: `python3 -m unittest runner/test_add_station_pathways.py` 8 통과. 정식 도구의 `pathways.txt` 가 실험 도구와 같음(정렬 후 해시 일치, 6,174행).
- 남은 것: 지하철 ↔ 일반 열차(KTX 등) 승강장 27쌍은 여전히 3분 넘게 더 걷는다(수원 15분, 하양 23분 등 — 일반 열차 승강장에는 출구 자료가 없다).

### 미결
- 역 안을 지나는 걷기 경로의 역별 검증.
- 지하철 ↔ 일반 열차 환승.
- 환승 여유(`transferSlack` 기본 2분) 실험, 버스 ↔ 지하철 환승 걷기 측정.

## 통로 그래프 보완: 승강장 자리 출입구 + 일반 열차 승강장 연결 (2026-11-17 새벽, #601)
### 함정
- 🔴 OSM 에 출구가 한쪽만 있는 역(수색, 수성구민운동장 등)은 통로 그래프에서 승강장이 그 출구로만 닿는다 → 반대편 버스 정류장에서 선로를 돌아간다(1차 그래프: 수색역 정류장 → 수색 +25분). 버스 정류장 ↔ 승강장 2,670쌍을 재서 찾았다(출구 전수 점검은 "있는 출구"만 재서 못 잡았다).
### 확정
- 승강장마다 자기 자리에 출입구 `VEN_self_<P>`(90초 통로)를 둔다. 어떤 걷기도 통로 이전 + 90초보다 나빠지지 않는다.
- 일반 열차 승강장(`RS_TAGO_N…`)은 같은 모든 노선 역(`VSA_`)의 지하철 승강장과 400m 안이면 통로로 잇는다(transfers.txt 시간, 없으면 거리 ÷ 1.0m/s + 120초, 최소 180초). 58개 승강장, 86개 통로.
### 검증 (운영 그래프 → 2차 그래프, 로컬)
- 버스 정류장 ↔ 승강장 2,670쌍: 기준보다 5분 넘게 더 걷는 쌍 254 → 74, 운영보다 3분 넘게 길어진 쌍 0(2분 넘게 14, 최대 2.9분), 2분 넘게 짧아진 쌍 284.
- 출구 → 승강장: 3분 넘는 역 0, 경로 없음 0(1차와 같음). 역 이름 검색 80 OD: ±1분 54, 빨라짐 20, 느려짐 6. 카카오 대비 5분 넘게 긴 구간 13 → 9, ±5분 안 56 → 57.
- `python3 -m unittest runner/test_add_station_pathways.py` 10 통과.
- graph.obj sha256 bd82ecd2…4184 (graphVersion 은 1차와 같은 `…-seoulbus-pathways`, 1차는 운영에 나간 적 없음).

## 통로 도구: 같은 역의 일반 열차 승강장끼리 연결 (2026-11-17, #620)
### 배포
- 운영 그래프 `…-xfer-daytypes-seoulbus-pathways` 교체 완료(2026-11-17 11:30, sha bd82ecd2…4184). 운영 실측: 출구 → 승강장 3분 넘는 역 304 → 0, 80 OD 54 동일·20 빨라짐, ERROR 로그 0.
### 함정
- 운영 그래프에서 서울(KTX) ↔ 서울역(일반 열차) 걷기 12.4분, 아산 ↔ 천안아산 6분: 두 승강장이 각각 지하철 승강장과만 이어져 통로를 두 번 탄다.
### 확정
- 같은 모든 노선 역의 일반 열차 승강장끼리도 통로로 잇는다(최소 180초). **다음 그래프 재빌드(2027-01-15 전)부터 적용** — 이것만으로 운영 그래프를 다시 바꾸지 않는다.
### 검증
- `python3 -m unittest runner/test_add_station_pathways.py` 11 통과. 실제 피드에서 서울·아산 쌍이 생기는 것 확인.

## 통로 도구: 역 이름이 붙은 버스 정류장 자리에 출입구 (2026-11-17 낮, #620)
### 확정
- `add_station_pathways.py --stop-entrances config/otp-national/station-stop-entrances.tsv`(승강장, 버스 정류장): 정류장 자리에 그 역의 출입구 `VEN_bs_<정류장>_<승강장>` + 통로(거리 ÷ 1.0m/s + 60초, 최소 90초). `build_otp_graph.sh --station-pathways` 가 이 파일을 항상 쓴다.
- 목록은 **측정으로 만든다**(`tools/route-compare/bus_rail_walk_audit.py`): 승강장 150m 안 정류장 중 걷기가 기준보다 5분 넘게 길고, 정류장 이름에 역 이름이 들어 있는 58쌍. 역 이름이 없는 정류장(TBC건너, 장지동 등 16쌍)은 건너편일 수 있어 뺐다.
### 함정
- 원인은 통로가 아니라 정류장 ↔ 출구 사이 OSM 보행 길이 돌아가는 것(부산대역 정류장 → 39m 떨어진 출구 27.9분). OSM 을 고치려면 역마다 실제 길 확인이 필요해, 같은 가정("역 이름 정류장에서는 바로 걸어 들어간다")을 통로로 넣었다.
- 출구 자료가 없는 승강장(연천, 광명 KTX)은 출입구를 달 역(`VST_`)이 없어 건너뛴다(리포트 `busStopEntrancesSkipped` 4쌍).
- 도구 입력은 정류장을 건드리지 않는다(버스 정류장에 parent_station 을 주면 OTP 가 길에 안 붙인다).
### 검증 (로컬, 2차 = 운영 그래프 대비 3차)
- 버스 정류장 ↔ 승강장 2,670쌍: 기준보다 5분 넘게 더 걷는 쌍 74 → 19(옛 그래프 254), 10분 넘는 쌍 23 → 4. 2차보다 1분 넘게 길어진 쌍 0.
- 출구 → 승강장 3분 넘는 역 0, 경로 없음 0. 역 이름 검색 80 OD 는 2차와 전부 ±1분.
- 서울(KTX) ↔ 서울역 12.4 → 5.0분, 아산 ↔ 천안아산 6.0 → 5.0분(#621).
- `python3 -m unittest runner/test_add_station_pathways.py` 12 통과.
- 3차 graphVersion `…-seoulbus-pathways2`, graph.obj sha256 f78f95c2…71f8.
### 미결
- 남은 19쌍: 수성못 TBC건너(25.6분), 연천 3쌍, 인천공항2터미널, 김해공항 국내선, 복정 장지동 등 — 역 이름 없는 정류장이거나 출구 자료 없는 역.

## 통로 도구: 카카오로 확인한 정류장 7쌍 + 출구 자료 없는 역 (2026-11-17 오후, #620)
### 배포
- 3차 그래프 `…-seoulbus-pathways2` 운영 교체 완료(2026-11-17 12:27, sha f78f95c2…71f8). 운영 실측: 정류장 ↔ 승강장 5분 넘게 더 걷는 쌍 74 → 19, ERROR 0.
### 확정
- 남은 19쌍(16곳)을 카카오맵 걷기 길찾기(`map.kakao.com/link/by/walk/…`)와 대조: 수성못 TBC건너(카카오 3분 / 우리 25.6분), 연천(5 / 18.5), 인천공항2터미널(1 / 9.1), 김해공항 국내선(4 / 9.5), 신내 중랑공영차고지삼거리(5 / 10.0), 매천시장 농수산물도매시장건너(4 / 8.2), 광명 KTX 7번출구(2 / 7.0)만 실제 문제 → 목록에 추가. 어천, 구암, 복정 장지동, 고속터미널 서울성모병원, 인천 동일아파트, 대동은 카카오도 5 ~ 15분이라 그대로 둔다.
- 목록에 있는 승강장이 출구 자료가 없으면(연천, 광명 KTX, 인천공항2터미널) 다른 승강장처럼 처리한다: 역(`VST_<P>`)이 없으면 만들고, 승강장 자리 출입구 + 정류장 출입구.
### 함정
- 그런 승강장은 통로가 생기면서 길에 직접 안 붙는다 → 바로 옆 정류장은 90초가 더해진다(광명 KTX 3번출구 0.1 → 1.6분).
### 검증 (로컬, 운영 3차 대비 4차)
- 정류장 ↔ 승강장 5분 넘게 더 걷는 쌍 19 → 8(전부 카카오도 5분 이상), 10분 넘는 쌍 4 → 0. 운영보다 1분 넘게 길어진 쌍 2(광명 3번출구, +1.5분).
- 수성못 25.6 → 3.3분, 연천 18.5 → 2.9분, 인천공항2터미널 9.1 → 1.8분, 광명 7.0 → 2.5분, 김해공항 9.5 → 3.4분, 매천시장 8.2 → 2.9분, 신내 10.0 → 2.1분.
- 출구 → 승강장 3분 넘는 역 0, 역 이름 검색 80 OD 전부 ±1분. 단위 테스트 12 통과.
- 4차 graphVersion `…-seoulbus-pathways3`, graph.obj sha256 cfee41aa…1dc4.
## 환승 여유 1분 (#601 원인 2, 2026-11-17)
### 확정
- 검색 요청에 `preferences.transit.transfer.slack` 을 싣는다. 설정 `routing.otp.transfer-slack-seconds`(기본 60, null·음수면 안 보냄 = OTP 기본 2분). OTP 설정 파일(router-config)은 건드리지 않는다 — 운영 OTP 에 router-config 가 없어도 요청 값이 먹는 것을 운영 OTP 로 확인(서현→목동 73 → 68분).
- 본·추가·되찾기·재탐색 모든 검색이 `OtpRoutingAdapter.requestBody` 를 타므로 한 곳에서 적용된다.
### 함정
- 여유를 0 으로 하면 카카오보다 5분 넘게 짧은(낙관적인) 구간이 14 → 18로 늘어난다. 1분이 균형점.
- 통로 그래프(`…-pathways`)가 아닌 운영 그래프(`…-seoulbus`)에서는 환승 걷기가 길로 돌아가는 역이 있어 효과가 다를 수 있다 — 통로 그래프 교체와 같이 나가는 것이 전제다.
### 좌표
- `OtpRoutingAdapter.requestBody`, `OtpRoutingProperties.transferSlackSeconds`
### 검증
- 로컬(통로 그래프, router-config 로 같은 값 설정, 역 이름 검색 80 OD, 카카오 최단 대비):
| 환승 여유 | ±5분 안 | 5분 넘게 긴 구간 | 5분 넘게 짧은 구간 | 카카오 대비 평균 |
|---|---|---|---|---|
| 2분(지금) | 56 | 9 | 14 | −1.4분 |
| 1분 | 63 | 3 | 13 | −2.4분 |
| 0 | 59 | 2 | 18 | −3.9분 |
- `./gradlew test --tests '*OtpRoutingAdapter*' --tests '*OtpRoutingProperties*' --tests '*RouteSearchService*'` → 104 통과(신규 1: 기본 PT1M·필터와 같이 실림·0 → PT0S·null 이면 안 보냄).

## 환승 여유 1분: 오늘 카카오 대조와 배포 (2026-11-18 새벽)
### 검증
- 카카오 캡처(2026-11-17 14:18, 역 이름 80 OD)와 운영 OTP(4차 그래프 `…-seoulbus-pathways3`, 14:20 출발) 비교: 여유 2분 = 카카오 ±5분 56 · 5분 넘게 김 12 · 10분 넘게 김 2 · 5분 넘게 짧음 11 / **1분 = 62 · 6 · 1 · 11**. 짧아지는(낙관) 구간은 늘지 않았다.
- 사례: 가락시장 → 영통. 여유 2분이면 수서역에서 4분 걷고 2분 여유 → GTX-A 14:45 를 놓쳐 8호선 + 수인분당선 54분. 1분이면 3호선 → GTX-A → 수인분당선 42분(카카오 41분, 같은 경로).
### 배포
- 운영 반영은 이 PR 머지본으로 api·worker·worker2. 되돌리기 = `ROUTING_OTP_TRANSFER_SLACK_SECONDS=120`(compose env) 후 재생성.

## OTP 빌드 패치 0002: 피할 길에만 붙은 정류장에 보통 길 하나 더 (2026-11-18, #620)
### 확정
- 걷기가 돌아가는 근본 원인 = OTP `VertexLinker` 가 정류장·출입구를 가장 가까운 길 하나(0.001m 안)에만 붙이고 층을 안 본다. 카카오로 확인한 54쌍 중 39쌍이 이것, 15쌍은 OSM 에 길 자체가 없음.
- 고친 방식: 빌드 중 OSM 태그로 "피할 길" 표시 → 섬 정리 뒤 피할 길에만 붙은 정류장·출입구에 25m 안 가장 가까운 보통 길 1개 추가 연결(`otp-patches/0002…`). 그래프 직렬화 형식은 그대로라 운영 OTP 이미지가 읽는다.
### 함정
- "가장 가까운 길 + 25m 안 모든 길"(전체 확장)은 정류장당 연결 1 → 3.8개, 그래프 +101MB, 운영과 같은 메모리 제한에서 OOMKilled. 게다가 섬 정리 **전**에 붙이면 정류장이 작은 조각을 큰 길과 이어 정리가 안 된다(정류장 있는 조각 정리 1,004 → 95) → 오류동역 승강장 면이 살아남아 정류장·좌표가 거기 붙고 4 → 14분. 반드시 정리 뒤에.
- OTP 안에서는 다리·주차장 통로 같은 OSM 정보가 길이 만들어진 뒤 사라진다 → 빌드 중에만 쓰는 정적 표시(`LinkAvoidance`, 동일성 집합)로 넘기고, `splitDestructively` 가 표시를 물려준다.
- 🔴 2026-11-17 저녁 25m 전체 확장 실험(link25)은 빌드 폴더에 남아 있던, 사용자가 거부한 수정(카카오로 확인한 61쌍 정류장 출입구 추가)이 섞인 채 빌드됐다. 그 실험의 "카카오 확인 241쌍 64 → 4" 는 부풀려진 값이다. 이번(avoid25) 빌드는 깨끗한 main 으로 다시 했다.
### 검증 (로컬, 운영과 같은 OTP 이미지·힙 3,500MB)
- 섬 정리 결과 운영과 동일(PrunedStopIsland 1,004, GraphIslandWALK 8,493). 정류장 12,732·출입구 1,068 연결 추가.
- 걷기: 역 150~400m 4,096쌍 2분 넘게 짧아짐 49, 3분 넘게 길어짐 0. 150m 안 2,669쌍 짧아짐 16, 길어짐 0. 카카오로 확인한 241쌍 중 카카오보다 5분 넘게 김 64 → 44, 카카오보다 3분 넘게 짧음 5 → 8.
- 경로: 역 이름 80 OD 전부 ±1분. 장소 50 OD(좌표) 2곳만 ±2분.
- 메모리: GC 뒤 힙 중앙 3,030 → 3,096MB, 컨테이너 최대 3.98 → 4.03GiB.
- graphVersion `…-seoulbus-pathways3-avoid25`, graph.obj sha256 은 업로드 때 기록.

## 2026-11-24 장소 검색에 카카오 주소 검색 붙임 (S, fix/place-search-address)

### 확정
- 원인: 장소 검색이 카카오 `keyword.json` + 네이버 `/search/v1/local` 만 불렀다. 둘 다 가게·건물 이름 검색이라 동·호수가 붙은 주소("올림픽로 300 1001호", "중앙로 1305-30 101동 1203호")와 가게 없는 주택 주소는 0건. 운영에서 재현: 우리 0건, 카카오 키워드 0, 카카오 `address.json` 1건.
- 카카오 `address.json` 을 검색어에 숫자가 있을 때만 부른다(건물 번호 없는 검색어는 정확한 지점이 안 나옴). `address_type` 이 `ROAD_ADDR`·`REGION_ADDR` 인 것만 쓴다(REGION·ROAD 는 "역삼동"·"테헤란로" 같은 넓은 이름). size=3 받아 첫 정확 주소.
- 원래 검색어로 못 찾으면 끝의 `○동`·`○층`·`○호`·`지하○층`·`B○층`·괄호를 떼고 한 번 더(`AddressQueryTrimmer`). 앞이 공백·쉼표·괄호·다른 단위일 때만 뗀다 → "신림1동"·"목3동" 안전.
- 결과 맨 위에 넣는다. 같은 건물 가게가 이미 있으면(이름 정규화 일치 + 50m, 기존 `PlaceDeduplicator`) 넣지 않는다.
- 응답 계약 그대로: 앱은 `sources` 를 `'NAVER' | 'KAKAO'` 타입으로 받아서 새 값 안 만듦. 주소 항목은 `sources=["KAKAO"]`, `key="KAKAO_ADDRESS:<주소>"`, `category="주소"`, `name`=건물 이름(없으면 주소).
- 주소 검색 실패는 결과에서 빼기만 하고 `degraded` 로 안 올린다(키워드 결과는 유효). 키워드 둘 다 실패면 기존대로 503.
- 앱은 `limit=5` 로 부른다(`place-search-api.ts`). merged 는 개수 제한 없음이라 주소 1건이 더해져도 잘리지 않음.

### 좌표
- `application/place/service/PlaceSearchService.java` `findAddress`
- `application/place/service/AddressQueryTrimmer.java`
- `infrastructure/adapter/out/api/kakao/KakaoLocalSearchAdapter.java` `searchAddress`, `KakaoAddressSearchResponse.java`

### 함정
- 쉼표 뒤 단위("300, 1001호")를 떼면 쉼표가 남음 ← 단위 앞 `\s*` 만 먹음 / 가드: 뗀 뒤 끝 `[\s,]+` 정리 + 시험.
- 검색어는 로그에 안 남아서 신고된 주소를 운영 로그로 못 찾음. 예시 주소로 재현.

### 검증
- `./gradlew test --tests '*AddressQueryTrimmerTest' --tests '*PlaceSearchServiceTest' --tests '*KakaoLocalSearchAdapterTest' --tests '*PlaceDeduplicatorTest'` → 35 tests, 0 failures(16 + 10 + 5 + 4).

## 2026-11-26 #626 경기·TAGO 버스 정류장 id 비어 저장 (fix/journey-regional-stop-id)

### 확정
- 원인: `JourneyTransitIdEnricher.resolveBusStop` 이 서울 `bus_stop` 표만 봐서, 표에 없으면 WAIT_BUS·RIDE_BUS 의 `start_stop_id`·`end_stop_id` 가 null. 원천 `source_start_stop_id` 는 검색 응답 `startLocalStationID` 로 이미 실시간 도착 API id(9자리, `BSB…`)다. 앱 네이티브 엔진은 `startStopId` 로만 `/api/arrivals/bus` 를 물어서 대기 화면이 "확인 중".
- 운영 30일 WAIT_BUS: 경기 9자리 21건 중 19, TAGO 6/6, GTFS 원형 2/2, 서울 9자리 156건 중 14 null. **서울 9자리 14건은 전부 경기 노선(source_route_id 2xxxxxxxx)이 서울 번호 정류장에서 탄 경우**(정류장 표가 낡아서가 아님 — OTP 서울 지역 id 는 `OtpSeoulIdentityResolver` 가 bus_stop 에 있을 때만 냄).
- 고침: 서울 표 → 없으면 `BusRealtimeStopIds.realtimeId(원천)`. GTFS 원형이면 `of()`, 이미 뗀 9자리 그대로, 이미 뗀 TAGO 는 `isRealtimePrefix` 일 때만. 폴백을 `TransferStopResolver.resolveStop` 에 두지 않음(검색 시점에서 빈 값 = "서울 아님 → 지역 분기" 의미).
- `isOutsideSeoulGtfsStop` 은 계속 원천 값으로 판정(정규화 전).
- `MergedBusLaneChooser.stopIdOf`: `realtimeId(원천)` → 없으면 저장된 startStopId(9자리 게이트 제거, TAGO 도 물음). 이전에는 `of()` 가 GTFS 원형만 받아 원천 9자리에서 항상 빈 값 → **#614 PR-2 노선 옮기기가 경기 정류장에서 한 번도 안 돌았다.**
- **사용자 결정(11-26): 경기 환승 재탐색도 연다.** `RemainingPathCandidateProvider:155`(사건 기반)·`:881`(보드 계획 하차점)·`RerouteOriginResolver:60` 가 startStopId null 로 막혀 있었음. 운영 `JOURNEY_REROUTE_ALERT_ENABLED=true`, `BOARD_ENABLED=true` → 경기 환승 놓침 제안·푸시가 새로 나갈 수 있음. routeId·seq 는 null 이라 실시간 주소 후보는 아님.
- 서울 GTFS 원형 정류장 + 번호 폴백 서울 노선이면 9자리로 풀려 `resolveSeq` 가 순번을 맞출 수 있음(개선).

### 미결
- GTFS 원형 2건은 `sourceRouteId` 도 null 이라 앱이 여전히 못 묻는다(정류장·노선 지역 짝맞춤 별건).

### 검증
- 단위: `./gradlew test --tests '*JourneyTransitIdEnricherTest' --tests '*MergedBusLaneChooserTest' --tests '*BusRealtimeStopIdsTest' --tests '*RerouteOriginResolverTest' --tests '*RemainingPathCandidateProviderTest' --tests '*JourneyCompiler*' --tests '*JourneyEvaluationScheduleWriterLaneReselectTest'` → 95 tests, 0 failures.
- IT(st-pg :55432, st-redis :56379, env api·db·auth·oauth — fcm.env 넣으면 FirebaseApp 자격증명 없어 컨텍스트 실패): `*JourneyStartIT *RerouteAcceptIT *BusRouteSelectionIT *JourneyEvaluationIT` → 97 tests, 0 failures.
- 리뷰 확인(운영 DB): `bus_stop` 12,986행·`bus_route_stop` 41,783행 전부 9자리, `bus_route_stop` 에 경기 번호(2…) 정류장 3,158행 → 서울 노선 + 경기 정류장 9자리 seq 매칭은 같은 id 체계. `RemainingRouteSearchService.search` 의 stopId 는 로그·telemetry 용(출발점은 좌표). 맨 9자리 통과는 ODsay(롤백 전용) 경로에서만 다른 지역 id 가 들어올 수 있음 — 낮음.

## 2026-11-26 regional-bus-parity PR-1 재탐색 후보의 지역 승차 시각 (L, feat/regional-bus-parity)

### 확정
- 사용자 결정(11-26): 경기·지방이라도 데이터가 있으면 서울과 같은 여정 기능. 플랜 `docs/plan/regional-bus-parity/`(PLAN·SUMMARY, Opus 사전 리뷰 반영).
- 출발점 실측: 여정 555 보드가 남은 구간 검색 4번 → 후보 20개 전부 `unresolved-route`. `RemainingPathEtaComposer.unresolvedReason` 과 `BusBoardingTimeEstimator.hasScope` 가 서울 routeId+seq 요구.
- `BoardingQuery.sourceRouteId` 추가(6-인자 생성자 유지 = 지역 조회 없음). 지역 분기는 sourceRouteId 를 넘기는 곳(composer 후보, storedSteps 기준선)만 탄다. **수락 트랜잭션은 넘기지 않음**(잠금 잡고 최대 5초 대기 방지, fail-open 유지). `BusTransferTargetArrivalPredictor` 는 자기 지역 분기로 먼저 빠져 추정기 새 분기에 안 닿음.
- 지역 몫 두 칸: `reroute-gg-arrival`/`reroute-tago-arrival`(5000, 평가: 대기·환승·하차 창·자르기) + **`reroute-gg-candidate`/`reroute-tago-candidate`(1500, 후보·기준선)**. 후보가 평가 몫을 먹으면 모든 경기 여정 대기 화면이 비게 됨(리뷰 H1, 11-26 평가 몫 사용 154).
- 회차당 지역 후보 조회 상한 `regionalCandidateLookupsPerRun=4`(TRANSFER_WAIT 자리 먼저). 넘으면 `regional-cap` 제외(지표 허용 목록 추가).
- 몫은 실제 호출 때만: 경기 staOrder(`GyeonggiStopOrderPort.orderOf`) 비면 몫 전에 BLOCKED, 실패는 15초 음성 캐시, 캐시 2000칸 넘으면 만료 칸 정리.
- 경기 `predictSec1/2` 있으면 초 값(정밀, quality GOOD), 분뿐이면 분×60(APPROXIMATE). TAGO arrtime 초 = 정밀. `Lookup.precise`. arrivalAt/nextArrival(평가)도 초 값을 쓰게 됨.
- 실시간 창 밖 앵커(`modeFor==MODEL_ONLY`)·남은 예산 1초 미만이면 지역 조회 안 함.
- prepare 에서 모든 대기를 외부 호출 없이 검사(뒤 대기 미해석 후보가 앞 대기 몫을 쓰고 버려지지 않게).
- 같은 경로 거르기: 사건 경로 `currentRouteIds` 에 대기·직전 탑승의 고른 노선 sourceRouteId, 보드 `boardCurrentRouteIds` 에 다음 대기 sourceRouteId. 후보 쪽 `isSameAsCurrent` 는 원래 sourceRouteId 도 봄.
- 지역 평가 분기(대기 ETA·환승 판정·`RegionalRideLocator`)는 `JourneyLeg.startStopIdForRealtime()`/`endStopIdForRealtime()`(저장 실시간 id, 없으면 원천) — 원천 GTFS 원형이면 실패하던 것과 캐시 키 중복 제거(리뷰 M2).

### 함정
- 목(mock) JourneyLeg fixture 는 새 메서드 `startStopIdForRealtime()` 를 null 로 돌려줌 → `TransferTargetArrivalPredictorTest.regionalWaitLeg` 에 stub 추가.
- Prepared 레코드 안에서 `firstOption(leg)` 호출이 레코드 접근자 `firstOption()` 과 겹쳐 컴파일 오류 → `RemainingPathEtaComposer.firstOption(leg)` 로 한정.

### 검증
- 단위: `--tests '*RegionalArrivalLookupTest' '*BoardingTimeEstimatorTest' '*TransferTargetArrivalPredictorTest' '*WaitLegArrivalPredictorTest' '*RemainingPathEtaComposerTest' '*RemainingPathCandidateProviderTest' '*BoardingChainEtaCalculator*' '*RegionalRideLocatorTest' '*UpcomingStopWindowResolverTest' '*RideTruncationResolverTest' '*RerouteBoard*'` → 226 tests, 0 failures(신규 16).
- IT(st-pg, st-redis, env api·db·auth·oauth): `*RerouteAcceptIT *JourneyEvaluationIT *JourneyStartIT *Reroute*IT *BusRouteSelectionIT *RegionalBus*IT` → 166 tests, 0 failures, 1 skipped.
- 구현 리뷰(Opus) 반영:
  - 경기 순번 사전 확인(`GyeonggiStopOrderPort.orderOf`, JDBC)을 try 안으로 — 예외가 평가 호출부(대기 ETA·하차 창·자르기·환승 판정, catch 없음)로 새던 회귀. 예외 = BLOCKED.
  - 같은 구간 동시 조회 중복 깎기 방지: `RegionalArrivalLookup` 구간별 잠금(64줄무늬), 기다린 쪽은 캐시를 맞힘. 어댑터 내부 캐시(Redis 공유) 적중은 여기서 알 수 없어 몫이 깎인다(기존 동작, 주석에 명시).
  - 회차 상한은 **조회 수**(후보의 지역 대기 수 합)로 셈 — `Prepared.regionalLookups()`, 순수 규칙 `admitRegional(kinds, lookups, cap)`(TRANSFER_WAIT 먼저, 넘는 후보 건너뛰고 뒤 작은 후보 허용). 기준선 지역 대기는 안 셈(기준선 없으면 서울 후보도 이득 못 잼).
  - 뒤 대기 사전 검사는 **지역 후보만**(`boarding-unresolved`). 서울만 타는 후보는 예전처럼 overlay 에서 실패 → 보드 자리 "평가 못 함"(말풍선 유지) 동작 불변. 전부 사전 검사하면 자리가 `evaluatedEmpty` 로 숨겨지는 서울 동작 변화가 생겼다.
  - 지역 분기 진입 판정(`providerOf`)도 `startStopIdForRealtime()`.
  - 남은 것(알고 둠): 지역 조회는 예산 1초 미만이면 안 부를 뿐, 어댑터 합류 대기 최대 5초를 끊지 못한다(기준선은 호출자 스레드).
- 재검증: 단위 233 tests 0 failures, IT(+ContextLoads, WorkerProfileWiringTest) 167 tests 0 failures 1 skipped.


## 2026-11-26 synthetic-monitoring 합성 모니터링 + 5xx 1건 + 외부 API 실패 (M, feat/synthetic-monitoring)

### 확정
- 사용자 결정 4개(대화 11-26): 시나리오형 OD 두 쌍(검색 → 탈것 구간 → 앱과 같은 도착 조회) / 10분·운행 시간만 / 실패 3층 + 1분 뒤 재확인 / 호출 주체 = alert-analyzer. 플랜 `docs/plan/synthetic-monitoring/`.
- 호출 URL = 공개 도메인(nginx·TLS 포함). 분석기는 observability_default 만 속함(api 내부 주소 불가).
- 표시 헤더 `X-Nextroute-Synthetic: 1`(값 "1" 만). api: `route_search_event` 생략 + `http.server.requests` 태그 `synthetic`(`SyntheticAwareServerRequestObservationConvention`, Boot 3.5 `WebMvcObservationAutoConfiguration` 이 ObjectProvider 로 집어 감 — javap 확인).
- 실패 사유는 별도 메트릭이 아니라 `synthetic_probe_outcome` 의 `reason` 라벨(플랜 초안과 다름): Slack 요약에 사유가 바로 보이는 게 우선. 대가 = 실패 중 사유가 바뀌면 알림이 RESOLVED→FIRING 으로 다시 울림(드묾, 새 사유는 새 정보).
- /metrics 직접 작성(prometheus_client 안 씀): 게이지·카운터 7개뿐, 의존성·이미지 증가 대비 직접 구현 비용이 작음.
- 주간 퍼널 "경로 검색" = `http_server_requests_seconds_count{uri="/api/route/search",status=~"2..",synthetic!="true"}`(옛 `route_search_duration_seconds_count` 는 태그가 없어 합성 검색 주 약 1,500건이 섞임).
- 앱과 다른 점(알고 둠): 지하철 도착 대상에 앱의 `hasLiveSubwayFeed`·ITX 제외가 없음 → 서울역→강남역은 영향 없음, 걸려도 빈 배열 = 정상.

### 함정
- 5xx 카운터는 첫 오류 때 값 1로 새로 생기고 `increase()` 는 첫 값을 안 셈 ← 배포 잦음·저트래픽 / 가드: `(increase > 0.5) or (현재 시리즈 unless 5분 전 시리즈)`. 그대로 1건 문턱만 낮추면 30일 5묶음 중 4개 놓침(규칙 검증 에이전트 실측).
- 규칙 파일 `$A` 는 env 치환 안 됨(Grafana 12.0 rules_types.go: data.model·annotations 는 Raw). `$$A` 로 바꾸면 문자 그대로 남아 수식 오류.
- Grafana: 질의 하나라도 빈 결과면 math 전에 규칙 전체 NoData. 그래서 stalled 의 B 는 `or on() vector(0)`, A(하트비트) 비면 NoData=Alerting.
- `%g` 로 메트릭 숫자를 쓰면 unix 시각이 1.76413e+09 로 잘림 ← 테스트가 잡음 / 가드: 정수면 int, 아니면 repr.
- httpx timeout 은 단계별 → 전체 상한은 `asyncio.timeout` 으로 감쌈.
- 응답 모양이 계약과 다르면(AttributeError 등) 회차가 죽고 이전 outcome 이 남던 것 → bad_body(1) 로 게시.

### 좌표
- api: `common/observability/SyntheticRequest.java`, `common/config/SyntheticAwareServerRequestObservationConvention.java`, `RouteSearchController.java` search(3인자)
- 분석기: `alert-analyzer/analyzer/probe.py`(SCENARIOS, run_scenario, probe_loop, render_metrics), `app.py` lifespan·/metrics, `config.py` probe_*
- 규칙: `rules.yaml` nr-api-5xx, nr-synthetic-failed/degraded/stalled, nr-external-api-failure

### 미결
- OD 두 쌍 실검색 확정: api 배포 뒤 헤더 붙여 낮·저녁 검색(배포 전에 하면 퍼널에 남음).

### 배포
- 순서: api(헤더 인식) → 분석기 이미지 + `ANALYZER_PROBE_ENABLED=true` → target synthetic up 확인 → prometheus.yml·rules·대시보드 반영. 마이그레이션 없음.

### 검증
- 멀티 에이전트(사용자 지시): 구현 A(스크랩·통계 제외·주간 섹션) + 검증 B(api)·C(호출기 vs 서버 DTO)·D(규칙, Grafana 12.0 소스·운영 Prometheus 읽기) 병렬. 지적 반영: 퍼널 메트릭 교체(A), 모양 가드·전체 시간 상한·테스트 5개(C), Swagger 헤더 숨김(B), 5xx 첫 값 누락(D, HIGH).
- B: `@WebMvcTest` 로 헤더 1 → recorder 0회, 없으면 1회. 컨텍스트 러너로 필터 통과 시 `synthetic=true/false` 시계열 생성 확인(임시 테스트, 삭제).
- C: 서버 record 이름 = JSON 이름(naming strategy 없음), subPaths·startLocalStationID·busLocalBlID·transferArrivals·stations·wayCode·subwayCode 전부 앱·probe 와 일치.
## #645 지하철 역 도착 API 막 떠난 열차 1분 공백 (2026-11-26, 브랜치 fix/subway-departed-gap, 티어 S)
### 확정
- 원인은 이슈 본문 추정(`passed()`)이 아니다. 운영 Redis `subway:dep:2026-11-26:1002:외선:1002000214` 의 7443 행 from 21:13:47 / to 21:16:17 = movedStation 경로(직전 관측 ARRIVED 21:15:17 → 다음 역 21:16:17). 위치 API 는 조회역 DEPARTED 를 한 번도 안 냄 → `hasPassed` 첫 갈래 불가, lastSeen 이 조회역이라 둘째 갈래도 불가.
- 실제 원인: 도착 API 가 코드 2(조회역 출발)를 내면 `SubwayRealtimeArrivalReader.arrivals` 가 빼고, 역 도착 응답 departed 는 `SubwayDepartureLookup`(위치 출발 기록)만 봄. 위치 기록은 다음 역 관측 때 생겨 약 1분 늦음 → 그사이 열차가 응답 어디에도 없음.
- 수정: departed 에 캐시 `justDeparted`(코드 2 행) 중 출발 기록 없는 열차를 원천 ARRIVAL·시각 recptnDt 로 넣음. 출발 기록이 생기면 기록이 이김(trainNo 중복 제거). 최근 순 3대·10분 창 유지.
- #317 원칙(보인 떠난 열차는 고를 수 있다): `SubwayTrainSelectionService.select` 가 justDeparted 를 출발 기록보다 먼저 봄(대기·탑승 둘 다) → 추가 변경 불필요.
### 범위 밖
- `passed()` 둘째 갈래(위치가 하류인데 출발 기록 없음)는 비인접 이동일 때만 생김 → 이번엔 안 다룸.
- 이미 역에 있는데 arrivalSeconds 49~59초 남는 것(원천 barvlDt 늦음)은 별건.
### 검증
- `./gradlew test --tests 'watoo.grd.nextroute.application.arrival.*' --tests 'watoo.grd.nextroute.application.subway.*' --tests '*SubwayTrainSelectionServiceTest'` → 695 중 694 통과. SubwayStationArrivalQueryServiceTest 31/31(+4). 실패 1 = BusApproachStopNamesTransactionIT 컨텍스트 로드(env 미주입, 기존 무관).

## #645 후속: 도착 원천 행이 코드 2 없이 사라지는 경우 (2026-11-26, 브랜치 fix/subway-departed-gap-vanished, 티어 S)
### 확정
- #647 배포 뒤 실측(22:09~22:14, API + `realtime:subway:snapshot` 행 동시 녹화): 코드 2 를 거치는 열차는 드묾. 8461 은 5 → 3(전역 출발) → 행 사라짐(22:12:44), API 에선 22:12:48~22:13:30 어디에도 없음. 3478 은 0(진입) → 사라짐, 1분 넘게 공백. 원천 recptnDt 가 20~30초씩 건너뛰어 진입·도착·출발을 한 회차에 지나침.
- 수정: `SubwayArrivalDepartureRecorder` 를 전 노선으로(`realtime.subway.arrival-departure.all-lines` 기본 true, 끄면 옛 line-ids 6개). 사라짐 = 출발 직전 코드에 3 추가(0·1·3). `subway:adep` 를 읽는 곳은 `SubwayDepartureLookup` 하나 — 같은 열차는 위치 원천이 이김, M7 은 이 창구 안 씀.
- 역 도착 응답: 도착 원천(ARRIVAL) 떠난 열차가 같은 방향 곧 오는 목록에 있으면 뺌(행이 한 회차 빠졌다 돌아온 거짓 출발). 위치 원천은 관측된 출발이라 둠. 3대 제한 전에 거름.
### 함정
- 기록기 부분 응답 가드(행 수 < 직전 절반이면 회차 건너뜀) — 시험에서 행 1개 → 0개로 만들면 기록 안 됨. 남는 행을 같이 둬야 함.
### 검증
- `./gradlew test --tests 'watoo.grd.nextroute.application.arrival.service.*Test' --tests 'watoo.grd.nextroute.application.subway.*Test' --tests '*SubwayTrainSelectionServiceTest' --tests '*RealtimeSubwayCollector*Test'` → 697/697. 기록기 +3, 역 도착 +1.

## synthetic-monitoring 운영 배포 (2026-11-26 23:30 KST, PR #646 = 3bdf0406)

### 배포
- api: 별도 배포 안 함. 다른 세션의 #647 배포(7acc7a34, 21:32)가 3bdf0406 을 포함해 이미 반영됨. 3bdf0406 jar 를 따로 올리면 #647 을 되돌린다(머지 순서 3bdf0406 → 7acc7a34 → 3fbcc18a). 운영 jar 에 SyntheticRequest·SyntheticAwareServerRequestObservationConvention 포함 확인
- 분석기: env/alert-analyzer.env 에 ANALYZER_PROBE_ENABLED=true 추가(백업 env/alert-analyzer.env.bak-<ts>-pre-probe), GHCR latest(3bdf0406 빌드) pull 후 `docker compose -f compose.yaml -f compose.prod.yaml up -d --no-deps alert-analyzer`
- 관측 설정: `ops/prod-sync.sh apply`(origin/main 3fbcc18a, 드리프트 = 이 PR 의 4개 파일만) → prometheus 재시작 → synthetic 대상 up 확인 → grafana 재시작

### 함정
- Prometheus 컨테이너 안 busybox `wget http://alert-analyzer:8000` 은 "bad address" 지만 Prometheus 자체 수집은 up ← busybox 이름 해석 문제(loki 도 같은 실패). 수집 확인은 /api/v1/targets 로

### 검증
- 로컬에서 운영 대상으로 probe.run_scenario 두 쌍: subway search 0(6.7s) arrival 0, bus search 0(4.0s) arrival 0 → 출발지·도착지 쌍 확정(밤 23:30 기준, 낮 확인 남음)
- 헤더 검색 2회 뒤 route_search_event 최근 30분 0행(퍼널 기록기는 켜져 있음: 오늘 6행, 마지막 21:50 KST). http_server_requests_seconds_count{synthetic="true"} 에 /api/route/search 2, 도착 2개 uri 1
- 분석기 기동 직후 첫 실행: "probe subway outcome=0", "probe bus outcome=0"
- Prometheus targets: synthetic http://alert-analyzer:8000/metrics up, synthetic_probe_outcome 4개 모두 0
- Grafana provisioning 오류 없음, 규칙 13개 전부 health ok·inactive(합성 3개, 외부 API 1개 포함)
- 남음: 낮 시간 고장 주입(실패 → RESOLVED), 분석기 정지 → 멈춤 알림, 하루 뒤 합성 행 0 재확인

## 5xx 응답 로그 필터 (2026-11-27, 브랜치 fix/server-error-log, 티어 S)

### 확정
- 사용자 결정: RAG 전에 재료 빈칸부터(재료 없으면 RAG 소용없음). 핸들러별 수정 말고 공통 필터 한 곳(구조로 지킴). 레벨 ERROR(분석기는 ERROR 는 항상, WARN 은 평소보다 튈 때만 재료로 씀 — alert-analyzer/analyzer/context.py:243)
- 5xx 로 나간 응답마다 `[ServerError] status= method= uri= pattern= synthetic= exception=<class>: <msg>` + 스택. 예외는 DispatcherServlet.EXCEPTION_ATTRIBUTE(@ExceptionHandler 가 처리한 예외)에서 읽음
- 이미 스택을 남기는 GlobalExceptionHandler 두 곳(handleUnexpectedException, handleExceptionInternal 5xx)은 markLogged 로 표시해 중복 안 찍음
- 체인 밖으로 새는 예외는 다루지 않음(Tomcat 이 스택과 함께 남김)
- 부수 효과: 5xx 가 5분 5건 넘게 몰리면 "api 5xx 발생"과 "ERROR 로그 급증"이 같이 울림(사용자 수용)

### 함정
- 조용한 5xx 핸들러: RouteSearchController OdSayApiException(502/504), TossAuthController(502), GlobalExceptionHandler.handleBusinessException(503: SUBWAY_ROUTE_UNAVAILABLE, JourneyErrorCode 1개) ← 응답만 바꾸고 로그 없음 / 가드 = 이 필터
- 메시지만 남기는 log.error/warn(e.getMessage()) 약 160/410 — 이번 범위 밖(대부분 실패 허용 경로)

### 좌표
- src/main/java/watoo/grd/nextroute/global/error/ServerErrorLoggingFilter.java
- src/main/java/watoo/grd/nextroute/global/error/GlobalExceptionHandler.java (markLogged 2곳)

### 검증
- `./gradlew test --tests 'watoo.grd.nextroute.global.error.*' --tests '*RouteSearchControllerTest'` → ServerErrorLoggingFilterTest 5/5 통과(경로 검색 504 실제 DispatcherServlet 경유 스택 포함, BusinessException 503, 처리 안 된 예외 중복 없음, 예외 없는 5xx, 4xx/2xx 무시)
- 전체 `./gradlew test`: 4356개 중 411 실패 = 전부 "기존 무관"(로컬에 POSTGRES_USER 없어 IT 컨텍스트 로드 실패, password authentication failed). 그 외 실패 0 — @WebMvcTest 들이 새 필터 빈과 함께 통과

### 배포 (5xx 응답 로그 필터, 2026-11-27 00:49 KST)
- main 47d81acf jar(#648 3fbcc18a 포함, 사용자 승인) → api·worker `deploy.sh`(진행 여정 0, jar sha 7c500ce3… 대조, 백업 app.jar.bak-*-pre-47d81acf)
- 🔴 `deploy.sh worker` 가 worker2 를 교체하지 않음: 로그가 "[deploy] worker is healthy" 에서 끝나고 worker2 Recreate 줄 없음. 직후 has_service worker2 를 10번 돌려도 모두 true 라 원인 미확정(후보: has_service 의 compose config | grep -q 가 pipefail 아래에서 SIGPIPE 로 거짓). 수동 `docker compose --env-file .env up -d --no-deps --force-recreate worker2` → healthy. 가드: 배포 뒤 worker2 이미지 태그 확인(스크립트 5단계가 잡음)
- 검증: api·worker·worker2 = 47d81acf, healthy, 기동 5분 ERROR 0, 헤더 검색 200. 필터가 실제 5xx 를 찍는 것은 다음 5xx 때 Loki 에서 `[ServerError]` 로 확인

## RAG PR-1 빌드 커밋 메트릭 (2026-11-27, 브랜치 feat/rag-build-info, 티어 L 의 PR-1)

### 확정
- 플랜 docs/plan/rag-incident-context(PLAN·SUMMARY·seed-cards.json) 사용자 승인. Opus 독립 검토 12건 반영 — PR-1 은 deploy.sh·compose 대신 jar 에 커밋을 굽는다
- build.gradle springBoot.buildInfo additional: revision = git rev-parse HEAD(40자 hex 아니면 unknown), dirty = src·build.gradle·settings.gradle 에 커밋 안 된 변경(추적 안 하는 새 파일 포함) 있으면 true
- 메트릭 이름 app.build → Prometheus app_build{revision,dirty} 값 1. role·instance 는 수집 설정 라벨

### 함정
- micrometer-registry-prometheus 는 runtimeOnly 라 테스트에서 PrometheusMeterRegistry 를 못 씀 → testImplementation 으로 같은 아티팩트 추가(새 라이브러리 아님)
- `_info` 접미사는 Prometheus 클라이언트가 Info 타입으로 바꿔 노출 이름이 달라짐(검토 11) → app_build
- application.yaml 에 `app:` 키가 이미 있음(L387). 새 최상위 `app:` 블록은 기동 실패(검토 9) — 이번엔 yaml 안 씀

### 좌표
- build.gradle 끝 springBoot.buildInfo
- src/main/java/watoo/grd/nextroute/common/observability/BuildInfoMetrics.java

### 배포 (RAG PR-1, 2026-11-27 14:45 KST)
- main f07e1f59 jar(#652 도메인 이전 포함, 사용자 승인) → api·worker `deploy.sh`. 진행 여정 0, jar sha 62b6d353… 대조, build-info revision=f07e1f59…(40자) dirty=false
- 이번엔 deploy.sh worker 가 worker2 도 정상 교체("[deploy] worker2 is healthy"). 11-27 새벽 누락은 재현 안 됨, 원인 미확정 유지

### 검증
- `./gradlew test --tests '*BuildInfoMetricsTest'` 4/4
- Prometheus `app_build`: api·worker·worker2 모두 revision=f07e1f5920bad7d789a137fbf1c18ae0c37f10bd dirty=false, role·instance 라벨 붙음. 기동 4분 ERROR 0

## RAG PR-2 분석기 코드 수집 (2026-11-27, 브랜치 feat/rag-code-context)

### 확정
- analyzer/code.py: 스택 프레임(전체 stack_trace, Caused by 포함, watoo 패키지만, CGLIB 제외, lambda$m$0→m) → 로그 태그 "[Tag]"·알림 uri 라벨 키워드 순. 메서드 최대 5개, 본문 합계 24k 자(별도 한도)
- 배포 커밋 = Prometheus `last_over_time(app_build{job="nextroute-app"}[5m])` @ 알림 startsAt. role 에 값 둘(배포 중)·dirty·40자 아님 → 그 role 은 "코드 버전 불확실", fetch 안 함
- SourceCache: git init → sparse-checkout src/main/java → fetch --depth 1 --filter=blob:none origin <sha> → checkout. 토큰은 env(ANALYZER_GIT_PASSWORD) + askpass 스크립트로만, credential.helper 끔, 명령마다 30초·프로세스 그룹 kill, 최근 3커밋
- gather 가 fit_budget 전에 collect 호출. fit_budget 은 code 를 빼고 재서 나머지에만 40k 적용
- APP_SELECTOR 에 worker2 추가(전엔 worker2 로그를 아예 안 봤음), explore 링크도
- 프레임은 sample(앞 15줄) 이 아니라 FULL_SAMPLE_LINES 의 전체 stack_trace 에서. 템플릿이 안 맞으면 그 로거의 가장 큰 템플릿에 붙임
- mask_code: 비밀값 규칙만(좌표·uuid 규칙은 코드 리터럴을 바꿔서 제외)
- 플래그 ANALYZER_CODE_CONTEXT_ENABLED 기본 false, 켜면 ANALYZER_GITHUB_TOKEN 필수(없으면 기동 실패)

### 함정
- 메서드 경계: `@ExceptionHandler(X.class)` 의 `.class` 를 클래스 선언으로 오인 → 선언 판정은 `class\s+\w` 로. 수식어 없는 package-private 생성자(`Foo(List x) {`) 놓침 → 이름이 대문자면 허용
- 실저장소 1,162 파일·메서드 안 줄 1,597개 표본: 1,593 정확, 4 = 텍스트 블록 안 Lua(정상 None)
- 셸 `cd alert-analyzer &&` 는 REPL 작업 디렉터리를 바꾼다 → `.cwd()` 사용

### 좌표
- alert-analyzer/analyzer/code.py, context.py(gather·_logger_templates·fit_budget), masking.py(mask_code), config.py, app.py, worker.py, slack.py, prompts/system.md, Dockerfile(git)

### 검증
- `uv run --extra dev pytest -q` (alert-analyzer) → 202 passed (기존 175 + test_code 17 + test_code_wiring 10)
- SourceCache 는 로컬 bare repo(uploadpack.allowAnySHA1InWant·allowFilter)로 실제 git sparse fetch, docs/ 미포함·LRU 3·예외에 토큰/경로 없음 확인

### 함정 (독립 검토 반영, 9건)
- record 헤더 `public record Rec(...)` 를 메서드로 오인 → record 전체(최대 302줄)를 잡음(return 줄 5,152 중 455). 가드: 이름 앞이 record/enum 이면 제외, compact 생성자(`public Fare {`) 인식. 재측정 return 4,668줄 중 타입 전체 잡힘 0
- 태그는 한 클래스의 여러 메서드에 쓰인다([BusArrival] 4곳) → 템플릿의 가장 긴 고정 조각(template_hint)으로 줄 고름, 없으면 첫 사용
- 배포 직후 5분 version_unknown: `last_over_time(...[5m])` 는 staleness 를 무시해 옛 revision 도 보임(instance 라벨이 배포 후에도 같음) → 평범한 선택자 `app_build{job="nextroute-app"}`
- 알림 uri 에 HTTP 메서드가 없어 GET/DELETE 같은 경로면 첫 매핑만 → 파일 안 맞는 매핑 전부(최대 3)
- annotation 배열 `{..}` 이 블록으로 세져 메서드 시작 줄이 잘림 → 괄호 안 중괄호 무시
- git maintenance --detach 가 killpg·메모리 상한을 벗어남 → `-c maintenance.auto=false -c gc.auto=0`
- git 없음·디스크 오류(OSError)가 수집 전체를 날림, 반쯤 받은 디렉터리 잔존 → CodeFetchError 로 감싸고 .ok 없는 디렉터리 prune
- 코드용 bearer 규칙이 `BEARER = "Bearer ";` 를 바꿈 → 코드에는 20자 이상 토큰 모양만
- 토큰 테스트가 구조상 늘 통과(stderr 버림) → create_subprocess_exec 를 가로채 인자에 토큰 없음·env 에만 있음 확인
- 검증 갱신: pytest 213 passed. 실저장소 표본 1,597줄 중 1,593 정확(4 = Lua 텍스트 블록)

### 배포 (RAG PR-2, 2026-11-27 15:11 KST, main 96f7c499)
- CI: 테스트 컨테이너에 git 이 없어 SourceCache 실 git 테스트 2개 실패 → 워크플로 test 단계에서 git 설치(#655 에 포함)
- 이미지 104MB(git 2.47.3 포함, python:3.12-slim = trixie). 사용자가 ANALYZER_GITHUB_TOKEN(fine-grained, contents:read) 입력. 🔴 ENABLED 줄이 빠져 기동 로그 code=False → 내가 `ANALYZER_CODE_CONTEXT_ENABLED=true` 추가(백업 *-pre-code-flag) 후 --force-recreate → code=True. 컨테이너·파일 토큰 해시 일치
- #652 영향: env 의 ANALYZER_PROBE_BASE_URL=https://api.jettae.site, 합성 호출 4개 outcome 0

### 검증
- 운영 컨테이너에서 CodeCollector 실호출: app_build → api f07e1f59 → GitHub sparse fetch 2.4초, `RouteSearchController#search L47-67`(via stack) 정확. 같은 커밋 두 번째 0.01초(캐시). 캐시 13MB
- 메모리: 직후 120.8MiB/192MiB(anon 79MiB + 페이지 캐시 47MiB). 이 커널엔 memory.peak 없음 → 순간 최대는 미측정
- 실제 알림에서의 code_via 는 다음 실알림 "analyzed" 로그로 확인(남음)

## RAG PR-3 과거 장애 카드 + 고칠 곳 후보 (2026-11-27, 브랜치 feat/rag-incident-cards)

### 확정
- analyzer/incidents/cards.json: 씨앗 25장(seed-cards.json, C→K). analyzer/ 아래라 이미지 COPY 에 포함, Path(__file__) 로 읽음. 깨지면 카드 없이 진행 + 기동 경고
- analyzer/cards.py select: 고친곳 클래스가 코드 symbol·header·로거·프레임에 겹치면 3점, 도메인 낱말 1점(Service·Adapter·Arrival 등 일반 낱말 제외). **클래스 겹치는 카드가 있으면 그것만**, 없을 때만 낱말. 0점 제외, 최대 10장. 예: SubwayDirectionNormalizer → K03·K11·K15 (규칙 전엔 Subway 낱말로 7장 더, 시험에서 오도한 K12 포함)
- 카드는 bundle.cards(`k:K11`), ids() 에 없음 → 가설 evidence 의 k: 는 자동 무효. fix_ids() = s: ∪ k:
- Analysis.fix_candidates(place·why·refs) 기본 [], Verdict.fix_candidates 기본 [], check_fix 로 refs 대조·빈 후보 제거·[:3]
- Slack: 가설 아래 ":wrench: 고칠 곳 후보", 카드는 증상 40자+날짜
- scripts/cards_loo.py: 빼고 맞히기 재실행 스크립트(이미지에 포함돼 VPS 에서 python -m scripts.cards_loo). 플랜의 eval/ 대신 scripts/ — eval/ 은 이미지에 안 들어감

### 함정
- 고친곳에 Java 클래스가 없는 카드 K04(그래프 bbox)·K17(시간표)·K19(스키마)는 클래스 기준으로 안 뽑힘. README 에 명시, 쌓이면 기준 확장

### 검증
- `uv run --extra dev pytest -q` → 223 passed (PR-2 213 + test_cards 9 + test_cards_loo 1)

### 함정 (독립 검토 반영, 8건)
- 점수 합 ≥3 으로 "클래스 겹침"을 판정해 낱말만 3개 겹친 카드가 클래스 카드로 올라감(MapBusStopController 에 K24) → 클래스 겹침 개수를 따로 세고, 낱말은 카드 낱말 수 대비 비율
- Slack 고칠 곳 후보가 가설 뒤라 길면 통째로 잘림(테스트는 1562자라 자르기 분기 미실행) → 꼬리말 쪽(_fit 이 안 자르는 부분)으로 옮김, 3000자 넘는 테스트
- 카드 파일 실패가 기동 경고뿐 → collection_errors 에 "cards: …"
- 클래스 정규식이 OTPClient·JourneySchemaIT·"Calculator에서"(한글이 \b 를 깸) 놓침 → 대문자 2개+소문자 1개, 앞뒤 영숫자 아님. K19 도 이제 뽑힘(클래스 없는 카드 = K04·K17)
- 카드도 mask_bundle 통과(증상로그에 운영 로그 원문을 붙일 수 있어서)
- fix_candidates 는 SDK 가 선택 칸으로 만들어 API 거부 없음(anthropic 2.3.0 transform_schema 로 확인). 빠뜨림 방지는 프롬프트 "늘 쓰고 없으면 []"
- 검증: pytest 227 passed

### 배포 (RAG PR-3, 2026-11-27 15:33 KST, main ba7a3043)
- 사용자 명시 승인 후(자동 분류기가 첫 시도의 머지·재생성을 막음) #657 머지 → GHCR 빌드 → 분석기만 --force-recreate. 기동 로그 `code=True cards=25`

### 검증
- 운영 컨테이너 실분석 1회(연습 맥락: 성수지선 도착 0대, SubwayDirectionNormalizer 프레임): 코드 via=stack(SubwayDirectionNormalizer#fromPositionRow, 태그로 SeoulSubwayApiAdapter#getRealtimePosition), 카드 K11·K15·K14·K05·K03·K16(SeoulSubwayApiAdapter 클래스 겹침 포함)
- 응답: 가설 2개 근거 t:+s:, 고칠 곳 후보 2개 — SubwayDirectionNormalizer [s:1, k:K15], SubwayTrainPositionResolver [k:K11, k:K15]. 없는 근거 0/4, $0.027, 15.2초. structured output 의 fix_candidates 정상
- 남은 것: 실알림에서 code_via·cards·fix 로그와 Slack 표시 확인

## 합성 모니터링 고장 주입 시험 (2026-11-27 15:37~15:45 KST)

### 검증
- 방법: env ANALYZER_PROBE_BASE_URL=http://127.0.0.1:9(연결 거부) + ANALYZER_PROBE_INTERVAL_S=60, 백업 alert-analyzer.env.bak-fault-test → --force-recreate. 실서비스 무영향
- 15:37:55 첫 실패(search=2:connect, arrival=3:search_failed) → 60초 재확인 15:38:55 outcome=2 → Grafana "합성 확인 실패" firing 15:39:57 → Slack [FIRING:1] 15:40:17
- 분석기가 같은 알림 분석·스레드 답글: categories=infra×2, 없는 근거 0/4, $0.0156, 5.2초, code_via=none·cards=0·fix=0(스택·태그 없는 알림이라 정상)
- 15:40:44 백업으로 복원·재생성 → 첫 호출 outcome 0 → 규칙 inactive 15:43:03 → Slack [RESOLVED] 15:45:17
### 함정
- 정상 복귀 뒤에도 규칙이 약 1분 반 firing 유지 ← reason 라벨이 다른 시리즈(connect·search_failed)가 사라지는 방식으로 해제(MissingSeries, 평가 2회). RESOLVED Slack 은 group_interval 5분 뒤. 정상 복귀 → Slack 해제까지 최대 약 5분
- 재생성 직후 outcome 시리즈가 잠깐 비어 NoData(noDataState OK 라 무해)
- Slack conversations.history 의 oldest 에 소수점 긴 값을 주면 0건이 나왔다(정수 문자열은 정상) — 확인용 스크립트 함정

## 파이프라인 4단계 수정 코드 제안 (2026-11-27, 브랜치 feat/fix-proposal, 티어 M)

### 확정
- 플랜 docs/plan/pipeline-fix-proposal 사용자 승인. 결정: 조건 app_bug+확신도 high/medium+고칠 곳 후보 s: / 형식 SEARCH/REPLACE / 배포 커밋(D)과 main(M) 대조 ①제안 ②main_changed ③mismatch / Slack 두 번째 답글만, GitHub 읽기 권한 그대로
- 형식 시험(실제 fix 커밋 20건, 메서드 하나 안의 변경, Sonnet 5.5): 실제 수정이 메서드 밖이던 2건 제외 18건 — 적용 udiff 16 / 찾아바꾸기 18, 실제 고친 위치 13 / 16. udiff 실패 2건 = 덩어리 줄 수 오류(--recount 면 통과). 재실행 = eval/fix_format.py + scripts/fix_format_gen.py
- analyzer/fix.py: pick_target → LLM(prompts/fix.md, 메서드 원문·원인·후보 이유·카드 조치) → parse_edits(최대 3) → D 대조 → SourceCache.resolve("main")(git ls-remote) → M 대조 → difflib diff. main_changed 는 GitHub compare API(읽기 토큰)로 그 파일을 바꾼 커밋 최대 5개. 블록 없음 = skipped, 모든 예외 = failed(사유만)
- llm.complete: 텍스트 응답+비용(usage.iterations 없을 때 대체)
- worker: 분석 답글 뒤 live.fix → proposed/main_changed 만 Slack, 로그 `fix_proposal status=…`
- 플래그 ANALYZER_FIX_PROPOSAL_ENABLED 기본 false, 켜면 코드 수집도 켜져 있어야 기동
- SourceCache KEEP_REVISIONS 3→4, ls-remote 작업 디렉터리 .ls-remote 는 prune 제외

### 검증
- `uv run --extra dev pytest -q` → 241 passed in 2.78s

### 함정 (독립 검토 반영, 7건)
- main_changed 커밋 목록이 그 파일과 무관한 최신 커밋 5개일 수 있었음(compare API 는 커밋별 파일 정보 없음, 250개 상한) → compare 의 커밋 집합 ∩ commits?path= 이력
- SEARCH 를 마스킹한 뒤 대조해 비밀값 모양 줄이 늘 mismatch → 원문으로 대조, Slack diff 만 마스킹
- fix 단계가 단일 워커 큐를 최악 7분 넘게 막을 수 있음 → wait_for 150초 + LLM timeout 90초·재시도 1회
- resolve 의 stdout 파일 핸들 누수(ResourceWarning) → PIPE + communicate
- LLM 호출 뒤 실패 시 비용 0 기록, LlmFailure 사유 유실 → cost 를 try 밖에서 유지, reason 보존
- apply_edits 순차 적용: 앞 REPLACE 가 뒤 SEARCH 를 만족시키면 원문에 없는 블록이 통과 → 모든 SEARCH 를 원문에서 한꺼번에 검사, 겹침 거부, 뒤에서부터 치환
- CRLF 블록 파싱 실패, 줄 삭제 블록이 빈 줄을 남김 → \r\n 정규화, SEARCH 끝 줄바꿈 포함 줄 단위 파싱
- 검증: pytest 247 passed, resolve 테스트 -X dev -W error::ResourceWarning 통과

### 배포 (4단계, 2026-11-27 17:06 KST, main c74a365e)
- #660 머지 → GHCR → env ANALYZER_FIX_PROPOSAL_ENABLED=true(백업 *-pre-fix, 줄 확인) → --force-recreate. 기동 로그 `code=True cards=25 fix=True`

### 검증 (운영 컨테이너 실호출 3회)
- 연습 맥락(성수지선, 이미 10-22 에 고쳐진 코드): 분석 app_bug medium → 조건 통과 → 모델이 블록을 안 씀 → skipped($0.0078). 없는 수정을 지어내지 않음
- 실제로 고쳐진 버그(형식 시험 1번, 수정 커밋 21669ffc): 배포 커밋을 수정 직전 4b1e50cf 로 두고 propose → 블록이 배포 코드와 맞고 main 과 안 맞음 → main_changed, 커밋 목록 = "21669ffc fix(journey): regional metro trackability and nearby line names" 하나(실제 수정 커밋 정확)($0.0064)
- 가상 원인(lineId null 이면 Set.of contains NPE, D=M=c74a365e): proposed, diff = `if (label == null || lineId == null || !INVERTED_UPDN_LINES.contains(lineId))` 한 줄($0.0029)
- 남은 것: 실알림에서 fix_proposal 로그·Slack 두 번째 답글


## 파이프라인 5·6단계 PR-1: CI DB 덤프 + fix-verify 워크플로 뼈대 (2026-11-27, docs/plan/pipeline-fix-verify)

### 확정
- CI DB = `ops/ci/schema.sql`(운영 `--schema-only --no-owner --no-privileges` + `flyway_schema_history` `--inserts`). 갱신은 `ops/ci/refresh-schema.sh`(Mac, ssh vps, 읽기만). 갱신 시점: 운영 배포에 새 V__ 가 들어간 뒤, 또는 CI 에서 schema_drift
- 덤프 검사는 이름 grep 이 아니라 구조로: COPY 0, INSERT 는 flyway_schema_history 만, ROLE/PASSWORD 줄 0. 운영 적용 버전 ⊆ main 파일, 최대 버전 일치(운영에만 있는 V 면 Flyway validate 가 깨짐)
- 덤프·init script 는 워크플로 자신의 커밋(`trusted/`)에서 읽는다. 테스트 대상(`target/`)은 수정 코드가 돌 곳이라 믿지 않음
- `failOnNoMatchingTests=false` 는 build.gradle 이 아니라 init script(`ops/ci/ci-test.gradle`)로 — 아무 ref 에나 걸림
- 전역 concurrency 그룹 없음(대기 칸 1개 → 몰릴 때 대기 run 조용히 취소). PR-2 에서 thread_ts 별 그룹

### 함정
- 운영 pg_dump 는 17.5 라 `\restrict` 줄 없음. CI 의 postgis/postgis:17-3.5 는 떠 있는 태그라 더 새 17.x 일 수 있음 → 복원은 서비스 컨테이너 psql 로(러너 psql 16 아님)
- postgis/postgis 이미지는 POSTGRES_DB 에 postgis·topology·tiger 를 미리 만든다. 로컬 재현 때는 같은 확장 4개를 먼저 만들고 복원
- `REDIS_PORT` 기본값 없음(application.yaml:31). toolchain 17(build.gradle:13)

### 검증
- `ops/ci/refresh-schema.sh` → V80, 160,388 bytes, 검사 통과. flyway 행 80
- 로컬 st-pg 새 DB `fixverify_ci`(확장 4개 + `psql -v ON_ERROR_STOP=1 -f schema.sql`) → public 표 58, history 80
- 그 DB + st-redis 로 `./gradlew test --init-script ops/ci/ci-test.gradle --tests NextrouteApplicationTests --tests JourneyStartIT --tests RailServiceClassifierTest --tests NoSuchTest` → BUILD SUCCESSFUL 28s. contextLoads 1, JourneyStartIT 6, RailServiceClassifierTest 12 + `@Nested` 4클래스(외부 FQN 만으로 내부 클래스도 실행됨), 없는 이름은 무시
- actionlint 1.7.12 통과
- CI 1회차(PR #662 run 45996571852): pass, job 3m29s(그중 Gradle 2m41s: wrapper·의존성 받기 + 컴파일 + 테스트 3클래스). 복원 1초 미만

### 확정 (리뷰 반영)
- 서비스 health check 는 `pg_isready -h 127.0.0.1` — postgis 이미지는 초기화 때 unix 소켓만 듣는 임시 서버를 띄웠다 재시작한다. 소켓 검사는 그 사이에 통과해 복원이 재시작과 부딪힐 수 있음
- 테스트 목록은 `read -ra` 로 읽는다(따옴표 없는 for 는 `*` 를 파일 이름으로 펼침). 비면 중단 — 빈 `--tests` 는 전체 실행(30분+)
- dispatch 의 trusted checkout 은 `ref: main` 고정(dispatch 는 아무 브랜치에서나 시작 가능)
- refresh-schema: 마이그레이션 목록은 작업 트리 말고 `origin/main`(ls-tree). history 행 수 = 읽은 행 수 아니면 중단, success=false 행 있으면 중단, `''` 이스케이프 허용. installed_by(운영 DB 사용자 이름)는 `'ci'` 로
- 전역 concurrency 미루기(PR-2 에서 thread_ts 그룹)는 의도 — PR-1 엔 thread_ts 입력이 없음
- 🔴 PR-2 주의: init script 의 `failOnNoMatchingTests=false` 때문에 0건 실행도 exit 0 → summary 의 "0건 = error" 판정 필수
- refresh-schema 검사 시험(본문 python 만 떼어 가짜 입력): 정상 통과, 설명 안 `''` 통과, COPY 중단, success=false 중단, 운영에만 V81 중단
- CI 2회차(run 45997155316, 리뷰 반영): pass 4m4s. contextLoads 1, JourneyStartIT 12, RailServiceClassifierTest 6 + Nested 4클래스 14, 실패 0. 로그 "Successfully validated 81 migrations"(덤프 V80 + 파일 81개 일치, 새로 적용 없음)


## 파이프라인 5·6단계 PR-2: 수정 적용 + 테스트 선택 + artifact + Slack notify (2026-11-27)

### 확정
- `ops/ci/run_tests.py prepare`: apply_edits(EDITS env, base64 JSON) → `git diff` → fix.patch → select_tests → tests.txt. 블록 불일치는 apply_failed, 입력 오류는 error/bad_input 으로 summary 를 쓰고 이후 단계 skip
- `run_tests.py test`: compileJava+compileTestJava 먼저(실패=compile_failed, 오류 줄 repo 상대·중복 제거) → test → XML 집계. 0건=error(no_tests_ran/gradle_failed), Flyway validate 문구=error/schema_drift. 실패가 있으면 35분 안일 때 `git worktree add ../baseline HEAD`(수정 전 커밋)에서 실패 클래스만 재실행 → baseline 표시
- apply_edits 의 path 는 `src/main/java/**/*.java` 정규식만 허용(입력이 워크플로·ops/ci 를 못 건드림)
- notify: 워크플로 커밋의 ops/ci 만 sparse checkout, summary 의 모든 칸 타입 검사·길이 자름·비밀 모양 마스킹·mrkdwn escape. run 링크는 summary 가 아니라 github 컨텍스트로
- 참조 없는 변경 클래스 대체 범위 = 자기 패키지와 하위(PLAN 의 5단계 기준은 실측 130 클래스라 바꿈, PLAN "구현 중 바뀐 것")
- trusted = 워크플로 파일과 같은 커밋(PLAN "구현 중 바뀐 것")

### 함정
- `Path.read_text` 는 universal newline 이라 CRLF 를 \n 으로 접는다 → CRLF 보존하려면 read_bytes().decode ← 단위 테스트가 잡음
- 한 줄에 package·import 를 몰아 쓴 소스(시험 fixture)는 `^\s*import` 에 안 걸림 → `(?:^|(?<=;))` 로
- javac 오류는 Gradle 출력에 두 번(들여쓰기 다르게) 나온다 → strip 후 중복 제거

### 검증
- `python3 -I -m unittest discover -s ops/ci/tests` → 30 tests OK (apply_edits 경로 거부·정확히 1회·CRLF, select_tests 인터페이스 경유·추상 base 하위·같은 이름 다른 패키지·주석/문자열 무시·상속 테스트·참조 없는 클래스·record implements·ALL, notify 상태별·escape·마스킹·타입·길이·채널 검증, run_tests XML·drift·compile 오류·prepare)
- 실제 저장소 선택 수: JourneyStartService 45, HealthController 35, SubwayDirectionNormalizer 212, ParseUtils 201, RouteAlertDispatchScheduler 3, ClockConfig 209 (각 ~2초)
- 로컬 끝까지(st-pg fixverify_ci + st-redis, scratch worktree): 주석 1줄 → passed 6 tests 40s / 문법 오류 → compile_failed + 오류 줄 / RailServiceClassifier 반환값 바꿈(tests.txt 를 RailServiceClassifierTest 로 줄여서) → failed 1, baseline_checked=true, baseline=false(새 실패)
- actionlint 통과
- 브랜치 dispatch 끝까지 4건(시험 스레드 C0CCXF6UGN4 / 1795782729.655779, ref=bb35f9cf): apply_failed 0.7m, compile_failed 1.9m(오류 줄 1개), passed 4.2m(3클래스 6 tests), failed 8.4m(RailServiceClassifier 반환값 바꿈 → 63클래스, 통과 643 실패 11, baseline 재실행으로 새 실패 11·기존 0). 4건 모두 스레드 답글 확인(conversations.replies)

### 확정 (Opus 리뷰 반영, major 3·minor 8)
- 남은 시간은 job 시작(JOB_STARTED, 첫 단계에서 GITHUB_ENV)부터 55분 예산. gradle 호출마다 timeout=남은 시간-2분, 시간 초과는 error/timeout(부분 집계 포함). baseline 전에 summary 를 먼저 쓴다(재실행이 멈춰도 Slack 에 결과)
- compileJava 실패인데 `: error:` 줄이 없으면 compile_failed 가 아니라 error/gradle_failed(의존성 다운로드 등)
- prepare/test 의 모든 예외 → summary error/exception:<타입>
- 참조 없음 판정은 main 쪽 참조만(자기 단위 테스트 하나가 대체 범위를 끄던 문제: @Scheduled/@EventListener 26개). RouteAlertCheckScheduler 4 → 23
- `import static 타입.*` 도 그 타입 의존으로
- 빈 SEARCH 는 apply_failed 가 아니라 bad_input
- Slack: 백틱을 ' 로 바꿔 코드 블록 탈출 차단, 실패 메시지는 인라인 코드
- 보안 규칙 추가(PLAN): 이 저장소에 Actions cache 도입 금지. docker 격리는 후속
- 단위 테스트 38개 OK(run() 판정표 10경우, baseline None·바깥 클래스 재실행, 예외 summary, 백틱, static star, 자기 테스트만 있는 scheduler)
- 리뷰 반영 후 dispatch 재확인(run 46002045390): passed, 99 tests, 280s, notify success. PR scripts job 10s pass. #663 머지 308f1422


## 파이프라인 6단계 PR-3: 분석기 fix-verify dispatch (2026-11-27)

### 확정
- `analyzer/verify.py`: `github_dispatch(http, repo, token, channel)` → `dispatch(proposal, thread_ts, label) -> VerifyResult(dispatched, url, reason)`. POST `/actions/workflows/fix-verify.yml/dispatches` `{"ref":"main","inputs":{ref=main_sha, edits=base64 JSON, channel, thread_ts, label≤80},"return_run_details":true}`, timeout 10s, 재시도 없음. inputs 합 60,000자 넘으면 안 보냄
- 실측 응답(11-27 gh api): **200** `{"workflow_run_id", "run_url"(api), "html_url"}`. 204 도 성공으로 받고 그땐 워크플로 runs 목록 링크. html_url 이 https://github.com/ 로 시작 안 하면 runs 목록(링크 위조 방지)
- 응답 헤더 `Deprecation: 2026-03-10`, `Sunset: 2028-03-10` = 기본 API 버전(2022-11-28) 폐기 예고. 지금은 동작. 2028 전에 X-GitHub-Api-Version 올릴 것
- FixProposal 에 `edits`(마스킹 전 원문)·`repo_path`(`src/main/java/...`) 추가, proposed 일 때만 채움
- 워커: proposed + verify 켜짐 → `notifier.thread_of(job)`(reply 의 스레드 찾기를 메서드로 뺌) → 없으면 dispatch 안 함("스레드 못 찾음") → dispatch → 수정 제안 답글 끝에 한 줄. 전체 45s wait_for, 예외는 VerifyResult(False, 타입 이름) — 수정 제안 답글은 항상 나감. 로그 `fix_verify group= dispatched= reason=`
- `ANALYZER_FIX_VERIFY_ENABLED`(기본 false), fix 꺼져 있으면 시작 거부. 시작 로그에 `verify=`
- label = 경보 이름들(alertname 정렬, 쉼표)

### 검증
- `uv run --frozen --extra dev pytest -q` → 261 passed (verify 입력·응답 200/204/위조 링크/403/timeout·생략, 워커 dispatch·상태별·스레드 없음·예외, render 한 줄·길이, 설정 가드, fix edits/repo_path)

### 확정 (Opus 리뷰 반영, major 3·minor 6)
- 스레드 찾기는 SlackClient 가 작업별로 기억한다(없음도 기억, 64개). 한 작업이 분석·verify·수정 제안에서 세 번 찾던 것 → 한 번. 스레드가 없을 때 재시도 대기 ~40초 낭비가 사라짐. VERIFY_TIMEOUT_S 45 → 20(dispatch 만)
- 채널 id·thread_ts·main_sha 모양을 워크플로와 같은 정규식으로 분석기에서 먼저 검사(틀리면 1시간 테스트 뒤 notify 가 말없이 끝남). verify 켤 때 SLACK_CHANNEL_ID 가 C…/G… 아니면 시작 거부
- 계약 테스트: analyzer pytest 가 ops/ci/apply_edits.py·notify_slack.py 를 파일 경로로 불러 inputs → decode → apply 가 fix.apply_edits 와 같은지, CRLF 보존, 정규식 동일한지 확인. 그래서 alert-analyzer-image 워크플로가 저장소 전체를 마운트(-w /repo/alert-analyzer)하고 paths 에 두 파일 추가
- run 링크는 `https://github.com/{repo}/actions/runs/<숫자>` 만, 아니면 runs 목록. Slack 링크 escape
- label = 경보 이름 · 대상 심볼(수정 제안 답글이 실패해도 결과 답글이 혼자 읽힘)
- 공백뿐인 SEARCH 는 fix.apply_edits 도 거부(워크플로와 같은 규칙)
- 남긴 것: 코드 캐시 토큰이 Actions 쓰기도 갖게 됨(플랜이 수용). 분리하려면 ANALYZER_GITHUB_ACTIONS_TOKEN 별도 — 후속
- pytest 267 passed, ops/ci unittest 38 OK

### 배포 (6단계, 2026-11-27 22:13 KST, main e03dc14d)
- 사용자: 분석기 토큰에 Actions 쓰기 추가. VPS env 백업 *-pre-fix-verify → `ANALYZER_FIX_VERIFY_ENABLED=true` 줄 확인 → pull → `docker compose -f compose.yaml -f compose.prod.yaml up -d --no-deps --force-recreate alert-analyzer`. 기동 로그 `fix=True verify=True`

### 검증 (운영 컨테이너 실호출, 시험 스레드)
- 가상 원인(SubwayDirectionNormalizer lineId null NPE) propose → proposed($0.0029) → github_dispatch 200 run 46005381425 → 수정 제안 답글 + "테스트 요청함 · 진행 보기" 한 줄 → 워크플로 14.9분(212클래스) → notify 답글: 통과 2378 · 실패 9(새 실패 0, 기존 실패 9)
- 🔴 CI 에서만 늘 실패하는 기존 테스트 9개(수정 전 코드도 실패): 시각 정밀도(Linux 러너 Instant 는 나노초, Postgres 는 마이크로초 저장 → JourneyDueEvaluatorIT·JourneyReevaluationTriggerIT·JourneySubwayProtectionIT 등 equals 실패), SubwayRingExpressReplayIT 급행 카탈로그 1009-express 없음, RerouteRemainingPathIT No value present. Mac 은 시계가 마이크로초라 로컬에선 안 보임. 매 결과에 "기존 실패" 로 섞여 신호를 흐림 → 테스트 쪽 수정(시각 truncatedTo(MICROS)) 후속
- 남은 것: 실알림에서 fix_verify 로그·결과 답글


## CI 에서만 늘 실패하던 기존 테스트 9개 정리 (2026-11-27, S, 브랜치 fix/ci-env-test-failures)

### 함정
- 시각 equals 3개(JourneyDueEvaluatorIT·JourneyReevaluationTriggerIT·JourneySubwayProtectionIT) ← Linux JVM `Instant.now()` 는 나노초, Postgres 는 마이크로초로 **반올림** 저장(pgjdbc). macOS JVM 시계는 마이크로초라 로컬에선 안 보임 / 가드: testsupport `DbInstants.micros()`(반올림, 0.5 올림)로 맞춰 비교. 운영 소유권 확인은 SQL 등호라 양쪽이 같은 규칙으로 반올림돼 무관
- RerouteRemainingPathIT#acceptedRerouteKeepsWalkNames 50% 실패 ← "걷기 60초 · 버스 readyAt+60초" 경계값. readyAt 을 DB 에 넣을 때 반올림이 올라가면 사용자가 0.5µs 늦게 닿아 unboardable(지표 journey.reroute.candidate.filtered reason=unboardable 로 확인) / 가드: 이 IT 의 readyAt 5곳을 DbInstants.micros 로. (처음엔 평가 스케줄러 경쟁을 의심해 끄는 걸 넣었다가, 지표로 원인 확인 후 뺐다)
- SubwayRingExpressReplayIT 5개 ← 급행 카탈로그는 좌표 있는 역만 잇는데(SubwayLineStationIndex#candidates) 시험이 역을 좌표 없이 넣음. 로컬 DB 는 개발 역 마스터(좌표 있음)가 있어 통과 / 가드: 좌표까지 넣고, 같은 컨텍스트 앞 시험이 역 마스터를 이미 읽어 둔 경우를 위해 `SubwayLineStationIndex.reload()`(신규, 다음 호출에 다시 읽음) 호출
- 재현 방법: 로컬 Mac 은 시계가 마이크로초라 안 됨 → `docker run --cpus 2 eclipse-temurin:17-jdk ./gradlew test` + st-pg 의 빈 덤프 DB(fixverify_ci2) + st-redis db 7. 단 그 안에선 Testcontainers 쓰는 IT(급행 재생, outbox)는 Docker 를 못 찾아 시험 불가 → 그건 Mac 에서

### 검증
- Linux 컨테이너(--cpus 2): 시각 3개 통과, RerouteRemainingPathIT 4/4 통과(수정 전 2/2·1/2 실패)
- Mac 빈 역 마스터 DB: SubwayRingExpressReplayIT 5/5 + SubwayRingReplayIT 같은 실행 통과(수정 전 5 실패)
- Mac: 고친 5클래스 + application.subway.service.* 60클래스 전부 통과


## 파이프라인 7단계: 승인하면 Draft PR (2026-11-28, M, docs/plan/fix-approval-pr)

### 확정
- 저장소 설정(API, 11-28): environment `fix-approval`(required_reviewers=minsuk330, prevent_self_review=false), Actions 권한 `can_approve_pull_request_reviews=true`(기본 read 유지). 개인 저장소 기본이 false 라 GITHUB_TOKEN 으로 PR 생성이 안 됨(verify-spec 이 잡음)
- concurrency 를 job 단위로: test·notify 는 thread_ts 그룹, create-pr 은 run_id 그룹 — 승인 대기(최대 30일)가 같은 스레드 다음 run 을 막지 않게
- 승인 가능 판정은 notify(별도 VM, 워크플로 커밋 코드)가 `approvable()`: passed&failed==0, 또는 failed&baseline_checked&len(failures)==failed&전부 baseline. GITHUB_OUTPUT 은 Slack 전송 전에 씀
- create-pr: `!cancelled() && test success && approvable`. 워크플로 커밋($GITHUB_SHA)의 apply_edits/pr_body/notify_slack 만 RUNNER_TEMP 로 꺼내 실행. inputs.edits 를 IN_REF 에 다시 적용한 diff 와 fix-patch artifact 를 cmp — 다르면 중단(artifact 는 test job 이 overwrite 가능). 바뀐 경로만 add. 브랜치 fix/alert-<run_id>-<attempt>, Draft, GH_TOKEN. 실패 시 브랜치 삭제+스레드 알림
- 단위 46 OK(approvable 판정표 12경우, 출력이 Slack 실패 전에 쓰임, pr-url 허용·거부, pr_body 무력화)

### 검증 (7단계 e2e, 2026-11-28)
- C3: 같은 스레드 run A 46034048705 승인 대기 중 run B 46034594908 dispatch → B 의 test/notify 정상 진행, create-pr 대기. 승인 대기가 다음 실행 안 막음.
- C2: B 승인 → Draft PR #670 (isDraft true, head fix/alert-46034594908-1, base main, 작성자 app/github-actions, 파일 1개). 재적용 cmp 통과, Slack PR 링크 답글 `posted`. A 거절 → create-pr failure, step 0개(Slack 답글 없음).
- C4: 컴파일 실패 edits run 46096944079 → create-pr skipped.
- C5: #670 닫고 브랜치 삭제(ls-remote 빈 값).
- PR 본문 "실패 0(…기존 실패 0)" 어색 → 실패 0 이면 기존 실패 문구 생략(03f0f487, ops/ci 48 OK). #669 머지 a47e938d.
### 미결
- Opus #1 두 번째 겹: 환경 fix-approval 배포 브랜치 main 제한은 분류기가 막음([Undermining Oversight]) → 사용자 실행. 워크플로 조건은 #671.

## Slack 가독성 (slack-block-kit, 2026-11-28)
### 확정
- Grafana 본문 = provisioning templates.yaml 의 nr.slack.title/text. contact point settings 의 title/text 는 template 호출만(settings 만 env 치환 → 거기 `$` 금지).
- 분석기·notify_slack 답글 = Block Kit + 대체 text. Slack ok=false 면 blocks 빼고 text 만 한 번 재전송(전송 오류는 재전송 안 함).
- 메타(모델·토큰·시간·없는 근거)는 메시지에서 뺌. worker 로그 줄에 model 추가.
- TestAlert(contact point 시험 버튼)는 분석 제외(payload.SKIPPED_ALERTNAMES).
### 함정
- 새 템플릿은 Grafana 기동 직후 바로 안 먹음: receivers/test 가 "template nr.slack.title not defined" → 약 1분(alertmanager 설정 동기화) 뒤 정상. 운영 시험 알림은 재시작 1분 뒤에.
- Slack 이 메시지 저장 때 유니코드 이모지를 :red_circle: 같은 shortcode 로 바꿈(채널 history 의 채점 줄이 :white_check_mark: 로 보였음) → weekly.TITLE_NEW 는 둘 다 받음.
- templates/test API 의 resolved 샘플은 endsAt 이 과거여야 Status=resolved.
- REPL 에서 `cd X && ...` 를 쓰면 작업 디렉터리가 바뀜 → .cwd() 사용.
### 검증
- 로컬 grafana/grafana:12.0.0 templates/test: firing 🟡 ERROR 로그 급증 · worker2 / 대상 2개(공통 대상 없으면 제목에 대상 없음) / 7개(5줄 + "외 더 있음") / resolved "🟢 해결 · … " + fp. receivers/test(slack) 본문: attachments[0].title·text·fallback, title_link 있음, footer "Grafana v12.0.0".
- alert-analyzer pytest 277 passed, ops/ci unittest 50 OK.
- 시험 스레드 실 게시 7건 전부 ok=true (invalid_blocks 없음): 분석·수정 제안·실패·검증 통과/새 실패·PR 링크.


## prediction-pending (2026-12-08~10)
### 확정
- 검색 중 위치 조회·ML 을 예산 부족으로 못 붙인 lane = `TransferArrival.Status.PREDICTION_PENDING` + `stopId`(enricher ctx.stopId, 서울 stId)·`seq`(lc.targetSeq). 그 밖 상태는 두 필드 null. 앱이 `GET /api/transfer/predict?stopId&routeId&seq&userArrivalAt` 로 다시 묻는다.
- 판정: 위치 = outcome ERROR 이고 호출 뒤 잔여 예산 0(건너뜀·시간 초과). 예산 안의 오류는 ERROR 유지. ML = 잔여 0 으로 건너뜀 또는 예외 전부, 그리고 유효 차량 ≥1 일 때만. 운행 차량 없음·ML 이 답했는데 탈 차 없음 = NO_VEHICLE 유지.
- 메트릭 `transfer_arrival_pending_total{stage=position|ml}`(Metrics 전역 레지스트리). degradation = ML/TIMEOUT.
- 도착 조회(3b) 예산 부족은 범위 밖 — 지금처럼 ERROR(미결).
### 함정
- 위치 조회를 예산 부족으로 건너뛰면 지금까진 NO_VEHICLE 이 아니라 ERROR 였다(callPos → BusQueryResult.error()). ML 실패만 NO_VEHICLE.
- ml-serve 실패 호출의 timeout 은 3s 설정이 아니라 남은 검색 예산(`MlArrivalPredictorAdapter:83`). 실패 평균 0.26s.
### 검증
- bec36d10 기준 브랜치 feat/prediction-pending: TransferArrivalEnricherTest 46(새 6), SingleTransferPredictorTest 13, TransferPredictControllerTest 7, route·journey 패키지 1777 tests 0 failures.

- Opus 리뷰 6건 반영(12-10): ML 예외는 예산 0 일 때만 PENDING, 예산 안 실패 = MODEL_UNAVAILABLE(장애 때 앱 재조회 폭주 방지). reportStatus 의 PENDING 은 no-op(enrich 가 BUS_REALTIME/TIMEOUT 보고). 앱: boardable=false·음수 대기 = NO_VEHICLE(단건 예측은 탈 차 없으면 가장 이른 차를 돌려줌), 지하철 뒤 첫 버스 = APPROXIMATE, refetch dataUpdatedAt 반영, paused = failed, 채움 갱신이 당겨서 새로고침 startOver 를 지우지 않음.


## 2026-12-21 dest-access-point 구현 (워크트리 nextroute-destaccess, 브랜치 feat/dest-access-point, 기준 origin/main 7b3425e4)
### 확정
- 작업 0 결론(여정 도착 판정): 서버는 도착을 거리로 판정하지 않는다. 여정 끝은 앱의 "도착했어요" 버튼 → POST /api/journeys/{id}/complete (nextroute-mobile src/features/transit/navigation-screen.tsx:1292, journey-provider.tsx:446) 뿐이고 JourneyProgressService 는 앱이 보낸 진행 요약만 반영한다. 앱 진행 투영(journey-progress.ts projectLocationToJourneyLeg)은 경로선 위 남은 거리라 경로선이 E 에서 끝나면 남은 거리도 E 까지로 맞다. → 판정 반경에 E 와 원래 좌표를 둘 다 넣는 단계는 필요 없음(작업 5 에 추가 안 함)
- 작업 0 덧: "다른 경로"(same-destination-search.ts journeyDestination)는 마지막 구간 경로선의 마지막 점을 목적지로 다시 찾는다 → 바꾼 뒤엔 E 로 찾는다(endAddress 없이). 뒷길 좌표보다 E 가 낫고, 재탐색 범위 밖 결정(PLAN)과 같은 성질
- RoadAddress 는 PLAN 의 RoadAddressParser 안 record 대신 application/route/dto/RoadAddress.java 최상위 record: EntranceLookupPort(port.out)가 service 패키지 타입을 import 하지 않게
- WalkLegPort.walk 에 `Instant when` 인자 추가(PLAN 4장 시그니처에 없음, 2장 "when = 가장 이른 boardAt" 을 넘길 자리). 실패는 Optional 대신 예외: WalkLegTimeoutException = TIMEOUT, 그 밖 RuntimeException = ERROR
- DestinationAccessService.apply 는 deadline 인자를 받지 않는다: 자기 timeout-ms(300) 하나로 전체 기한. 검색 OTP 예산(otpMs 8s)과 묶으면 본 검색이 예산을 많이 쓴 경우 늘 TIMEOUT 이 된다
- Applied 에 outcome(지표 값) 칸 추가(테스트, 로그용). anyReplaced 계약은 PLAN 그대로
- 도보 답이 하나도 없고 오류도 없으면(OTP 가 주출입구까지 길 없음) NO_ENTRANCE 로 센다(PLAN 지표 목록에 따로 없음, ERROR 0 기준을 흐리지 않게)
- 시간 초과는 전부 아니면 무: 시작점 하나라도 기한 안에 답이 없으면 전부 원래 구간(TIMEOUT). 경로마다 끝점이 섞이지 않게
- 시작점 A: 직전 구간이 대중교통이면 그 하차 정류장(좌표 + 원천 id, OTP 에는 stopLocation 으로 묻고 ~~GraphQL 오류면 좌표로 다시~~ 취소: 없는 id 는 오류가 아니라 빈 답(아래 함정). 빈 답이거나 GraphQL 오류면 좌표로 다시), 아니면(도보만 일정) 마지막 도보 경로선 첫 점 좌표
- RouteSearchService 는 @RequiredArgsConstructor(onConstructor_=@Autowired) + 옛 15인자 보조 생성자(DestinationAccessService.disabled()). RouteSearchService 를 직접 만드는 테스트 5개가 그대로 컴파일
### 함정
- 시도 줄임말 중 충북, 충남, 경북, 경남은 정식 이름(충청북도 …)의 앞부분이 아니라 PLAN 2장 "접두 일치로 충분" 이 틀림 ← 주소DB 시도 16개(로컬 juso.entrance distinct) / 가드: RoadAddressParser 에 시도 표(줄임, 옛 이름 → 주소DB 이름) 전부 두고 조회는 starts_with(sido, 표 값). 표에 없는 첫 낱말은 시도 검사 안 함
- "경기 광주시" 와 "광주 서구"(전남광주통합특별시): 첫 낱말 "광주" 만 시도로 본다. "광주시" 는 시군구
### 좌표
- 도착 출입구 배선: application/route/service/RouteSearchService.java runOtpSearch (selectCandidates 뒤, toLegacy 앞)
- 도착 역 스냅 덧씌우기: infrastructure/adapter/out/api/otp/OtpRoutingAdapter.java searchOnce 끝(Endpoints.destinationUsesStation)
- statement_timeout 헬퍼: infrastructure/adapter/out/persistence/route/StatementTimeouts.java (PostgisSearchPointSnapAdapter 에서 뽑음)
### 함정 (이어서)
- OTP 에 없는 stopLocationId 를 주면 GraphQL 오류가 아니라 edges 빈 답 + routingErrors LOCATION_NOT_FOUND ← OTP 2.9 planConnection / 가드: OtpWalkLegAdapter 가 빈 답이어도 좌표로 다시 묻는다(OtpWalkLegAdapterTest stopIdFallsBackToCoordinate)
- 로컬 앱 기동용 새 DB 에 postgis 를 먼저 깔면 V1__baseline 이 "spatial_ref_sys already exists" ← V1 이 postgis 를 직접 만든다 / 가드: 빈 DB 대신 `CREATE DATABASE destaccess_app TEMPLATE mydatabase`(V80) 로 복제. 복제본엔 V81 이 만드는 osm_walk_way 가 이미 있어 그 표만 복제본에서 지우고 기동 → V81, V82 적용
- jar 를 로컬에서 띄우면 기본값 없는 `${KEY}` 9개(KAKAO_REST_API_KEY, GONG_API, SEOUL_BUS_USAGE, SEOUL_SUBWAY_MASTER, SEOUL_SUBWAY_ROUTE 등)에 더미가 없으면 SeoulSubwayApiAdapter 생성 실패. 지표 보려면 MANAGEMENT_ENDPOINTS_WEB_EXPOSURE_INCLUDE=health,prometheus
- 전체 `./gradlew test` 를 env 없이 돌리면 4,453 중 411 실패, 전부 컨텍스트 IT 의 `password authentication failed for user "${POSTGRES_USER}"` — 기존 무관(환경). st-pg, st-redis env + 더미 키로 다시 돌리면 0 실패
### 미결
- 합격 11(지연 p95 차 ≤ 100ms): 로컬 + 운영 OTP 터널에서 +179ms 로 넘음. 터널 왕복만 약 195ms(`{ __typename }` 8회 181~215ms, 도보 질의 5회 194~209ms)이고 dest_access 자체 지연 평균 142ms(32회 합 4.54s), 최대 246ms. 운영은 OTP 가 같은 호스트(도보 질의 약 10ms, PLAN 가정 표)라 배포 뒤 `route_search_dest_access_latency` 로 다시 판정해야 함
- 노원역 → 원터근린공원 운영 OTP 도보가 지금 620m(PLAN 실측 701m 와 다름, 같은 시각 플래그 끔도 620m). 판정(KEPT_SHORTER) 은 같음
### 검증 (서버 커밋 d4c22fe0 코드 기준, 노트 커밋 전)
- 적재(작업 1, 로컬 st-pg DB juso_v82): `PSQL=... tools/dest-access/load_juso_entrance.sh /Users/wa/Downloads/202611_위치정보요약DB_전체분` → exit 0, 504초, 파일 16개, 스테이징 6,427,851행, juso_entrance 6,413,256행(좌표 없는 14,595 뺌, 예상과 같음), juso_entrance_source base_month 202611. 적재 중 df 여유 40G
- `./gradlew compileJava` 성공, `./gradlew compileTestJava` 성공(기존 deprecation 경고만)
- 합격 1, 2 묶음(전체 실행 결과에서 클래스별): DestinationAccessServiceTest 13, RoadAddressParserTest 11, PostgisEntranceLookupAdapterIT 8, OtpWalkLegAdapterTest 6, RouteSearchServiceDestAccessTest 3, RouteSearchServiceTest 11, RouteSearchServiceOtpWiringTest 38, RouteSearchServicePointSnapTest 3, RemainingRouteSearchService* 19, SearchPointSnapServiceTest 16, RouteSearchControllerBindingTest 4, OtpRoutingAdapterHttpTest 36, PostgisSearchPointSnapAdapterIT 7 → 175개 실패 0
- 전체: `scratchpad/runfull.sh`(st-pg :55432 DB destaccess_app, st-redis :56379, 더미 키 5개, `./gradlew cleanTest test --continue`) → BUILD SUCCESSFUL 9m 5s, 4,453 중 실패 0, 건너뜀 16
- 합격 9~11 환경: 운영 이미지 대신 같은 커밋 bootJar(build/libs/nextroute-0.0.1-SNAPSHOT.jar)를 로컬 :18081 로 띄움(PLAN 은 "운영 이미지 로컬 기동"). OTP = 운영 OTP 터널 localhost:18080, DB = destaccess_app(juso_v82 에서 juso_entrance 6,413,256행 복사)
- 합격 9: 개봉역(37.4945461,126.8591568) → 경인중학교(endAddress "서울특별시 구로구 경인로 301 경인중학교", endCategory "교육,학문>중학교"). 플래그 끔 도보만 929m(12분), 켬 666m(9분). 대중교통 2개도 마지막 도보 307 → 256m. 로그 `[DestAccess] replaced 3/3 (kept 0) entrance=경인중학교 96m from request`, 경로선 끝 (37.49746,126.85384) = E 근처
- 합격 10: 노원역 → 원터근린공원(endCategory "여행,명소>근린공원", "서울특별시 노원구 동일로214길 21") 끔 620m, 켬 620m 같음. 지표 KEPT_SHORTER 1
- 합격 11: 서울시청 앞(37.5663,126.9779) → 경인중, 서현초, 신도림중, 온곡중, 잠실중 5 OD, OD 마다 데우기 1 + 5회. 끔 p95 4,149ms(p50 3,339), 켬 p95 4,328ms(p50 3,805) → 차 +179ms, 기준 넘음(위 미결: 터널 왕복). 켬 지표 REPLACED 31, KEPT_SHORTER 1, ERROR 0, TIMEOUT 0
- 앱(nextroute-mobile-destaccess 6e86931): `npm run test:destination-access` 4 통과, `npm run test:same-destination-search` 7 통과, `npm run typecheck` exit 0, 바꾼 파일 eslint exit 0 (node v22.22.2, node_modules 는 nextroute-mobile 것을 심볼릭 링크)

## 2026-12-21 tago-line-deviation 조사 (브랜치 feat/tago-line-deviation, 코드 변경 없음)
### 확정
- 사용자 결정: 서울, 경기는 하지 않고 지방만
- 12-21 00:48 운영에서 TAGO 위치 수집은 돌고 있지 않음(마지막 12-15 10:00~12:02, 다음 cron 12-22 10:00)
- 대상 1,594 = 도시 노선 중 TAGO 표에 있고 평일(12-22) 12회 이상, 700m 이상 구간 있음. chungju 피드(80dd4fdf)와 12-15 stations-all 기준
### 함정
- 12-15 cron 은 2시간에 3,243호출(호출당 약 2.2초, 예상 8,300) ← 낮 응답이 느림. 00:48 시험은 응답 p50 0.38초, 연결 재사용 0.20초 / 가드: 일 한도가 아니라 순차 속도로 예산을 잡을 것
- 같은 cron 오류 233 중 230 이 AttributeError, 본문을 안 남겨 원인 미확인
- 2분 간격으로 솎으면 H3 규칙이 부산 122 를 놓침(12-13 자료 재생). 1분 3시간이어도 창원 제외 68노선 중 긴 구간 80% 이상을 2회 이상 본 노선은 39
- 단계 2m(광주 등)은 경유점을 받지 않고 2l 은 그 노선의 waypoints 행을 뺌 → 지금은 광주 이탈을 고칠 수 없음
### 검증
- 12-18 05~23시 서울 30노선 85만 점을 공식 선에 H3 규칙으로 비교: 이탈 0(가짜 이탈이 없는지 확인용 1회, 서울은 범위 밖)
- 점 거리 1차 규칙(60m, 3점, 2회, 폭 200m)은 5분 간격에서 시작 시점 5가지 모두 122 를 잡음, 창원 제외 의심 3/68
- 하루 수집 가능성(12-13 자료 솎기, 창원 제외): 노선당 177회면 H3 규칙이 점 잇기 없이도 122 를 잡음, 88회면 0/2, 44회면 0/4. 다른 노선 오탐 0
### 확정 (12-21 01:00 사용자)
- 2단계 훑기 폐기. 12-22 하루만 수집(최대 45만 호출), 대상 1,594노선, 그 뒤 shapes 와 H3 비교
- ~~대상 1,594~~ select_gps_targets.py 로 다시 세면 1,591(거리 식 차이). 이 값을 씀
- 호출은 고른 간격(--rate), 동시 최대 3개(사용자 지시 12-21). VPS 는 cron 이 쓰는 tago-watch 폴더를 건드리지 않고 /root/apps/nextroute/tools/tago-gps-day 에 따로 올림
### 배포 (12-21, VPS 수집 도구만)
- systemd 타이머 tago-rate-test 12-21 10:05 KST 1회: 초당 1, 2, 4회 5분씩. 취소 = systemctl stop tago-rate-test.timer
### 검증 (7b3425e4 + 미커밋)
- h3 venv `python -m unittest discover -s runner -p 'test_*.py'` 281개, 실패 2(SubwayTable, 기존 무관). 새 test_gps_day 6 OK

### 확정 (H3 비교 코드, 12-21 01:11, 미커밋)
- 검사한 노선 집계에서 종점 쪽 두 정류장 구간은 뺌(load_gps_rows 가 그 GPS 를 버리므로 절대 채워지지 않음). 이 기준으로 12-13 자료는 창원 제외 68 중 46(전에 적은 39 는 빼기 전 값), 전체 83 중 61
- GPS ord, node 와 regional_bus_route_stop 의 seq, stop_id 는 12-13 자료 99.5% 일치. 어긋난 CJB270026600, CJB270026800 은 ord 가 1 밀림(목록 바뀜)
### 검증
- 12-13 GPS 재생(옛 선 = tagofix): lineWrong 122 하나, 창원 3 은 badGps(3.7~4.5km). 고친 chungju 피드: --require-fixed 통과, 122 나머지 차량 점 4/4 가 새 선 60m 안
- diff_feed_shapes.py 실피드 자기 비교: ok, 91초, 메모리 136MB. merge_tago_waypoints.py 실제 config 로 확인(광주 노선은 routes.tsv 에 안 들어가고 2m 거름에 남음)
- 전체 테스트 288, 실패 2(SubwayTable, 기존 무관). build_otp_graph.sh 는 bash -n 과 awk 조각만 확인, 전체 리허설 안 함

### 함정 (부산 122 원인 정정, 2026-12-21 01:26)
- ~~정류장 사이가 멀어 pfaedle 이 최단 길(동쪽)을 고름~~ 틀림. 고치기 전 선은 중곡에서 에코델타까지 2,097m 직선 하나(점 2개)로, 동쪽 길을 따른 것이 아님 ← 빌드에 쓰는 OSM(260929)에서 버스가 다니는 에코대로(way 879496575, 1187300291)가 highway=construction 이라 pfaedle 이 쓸 길이 없음
- 경유점으로 고친 선도 도로를 따르지 않고 경유점끼리 잇는 직선(323~808m). H3 한 칸 여유와 p90 8.6m 로는 안 보임. 지도에서 블록을 대각선으로 가로지르는 곳이 남음
- 도로를 따르게 하려면 osm-patches.osc 로 에코대로를 개통 처리하고 다시 맞춰야 함(미실행)
- 대상 1,591노선 중 800m 이상 직선 구간이 있는 노선 221, 1,500m 이상 22. 실제로 곧은 길인지, 도로가 빠진 것인지는 미확인
### 좌표
- 지도 다시 만든 것: ~/.local/share/nextroute-h3-map/gps-cell-deviation.html (네이버 client id 가 들어 있어 커밋 금지, localhost:8766 으로 열어야 함)

### 확정 (GPS 거리와 H3 의 역할, 2026-12-21)
- 122 가 p90 에 안 보인 이유: 12-13 GPS 354점 중 선에서 50m 넘는 점이 24개(6.8%)라 상위 10% 선인 p90 에 안 걸림(13.3m). p99 는 238m. H3 가 GPS 보다 정밀한 것이 아니라(셀 변 66m) 이탈 점이 어디에 이어져 있는지를 묶어 보는 것
- 오송역(청주 502, 대전 B1)은 122 와 다른 문제: pfaedle 이 정류장을 100m 안 고가에 붙임(osm_max_snap_distance 100, non_station_penalty 0.4). 실험에서만 고쳤고 runner 에 그 설정 변경 없음
- 복구: ~/.local/share/nextroute-h3-map/osong-explain.html (세션 00b7c3f2 기록의 Write 본문 그대로)

### 확정 (GPS 없이 하는 두 검사, 대상 1,591노선, 2026-12-21)
- 긴 직선(500m 이상) 877곳 중 823곳은 OSM 에 그 자리 차도가 있음(실제로 곧은 길). 도로가 없는 곳 51곳, 52노선. 그중 공사 중 도로가 근처(500m)인 곳 22곳, 14노선. 길이만으로는 못 가림(1,500m 이상 21곳 중 19곳이 진짜 도로)
- 122 는 경유점으로 고친 피드에서도 도로 없는 직선이 남음. 같은 에코델타 공사 구역에서 강서구8, 강서구15 도 걸림
- 정류장이 선에서 50m 넘는 곳 349곳. 30m 안에 일반 도로가 따로 있는 곳 251곳 307노선(오송역 유형 후보), 서비스 도로만 84곳 202노선(차고지, 환승센터), 도로 없음 14곳 29노선
- 판정 기준: 직선은 50m 마다 20m 안, 방향 차 15도 안 차도가 절반 미만이면 "도로 없음". 정류장 거리는 순서를 안 보고 선 전체에서 가장 가까운 거리. 지도로 하나씩 확인한 것은 아님
### 좌표
- 목록 docs/plan/tago-line-deviation/line-checks-20261221.tsv, 스크립트 ~/.local/share/nextroute-h3-map/scripts/ (아직 runner 에 안 넣음)

### 미결 (부산 122 공사 중 도로 개통 시험, 2026-12-21 02:22, pfaedle 은 아직 못 돌림)
- Docker Desktop 엔진 무응답(com.docker.virtualization 프로세스 없음, docker version 도 멈춤) ← 앱이 내가 띄운 것이 아니라 재시작하지 않음. 준비물과 run.sh: ~/.local/share/nextroute-h3-map/eco122/ (OSM 3종 × 입력 2종)
- 에코대로(879496575, 1187300291)만 열면 앞뒤 도로와 안 이어짐. 12-13 GPS 가 지난 공사 중 way 5개를 같이 열어야 이어짐: 위 2개 + 에코델타1로 1016039684, 에코델타7로 1332434824, 에코델타4로 1332434839
- 내 최단 경로 계산(pfaedle 아님, 중곡~에코델타 왕복 2구간, GPS 31점):
  - 5개 개통 + 정류장만: 최단 길이 에코델타1로(동쪽)라 GPS 50m 초과 20점, H3 이탈 8셀
  - 5개 개통 + GPS 경유점: p50 2.1m, p90 5.6m, 최대 7.1m, H3 이탈 0
  - 에코대로만 + 경유점: 50m 초과 11점(끊긴 곳이 남음)
- 뜻: OSM 개통만으로는 안 되고 경유점도 필요. 둘 다 있어야 도로를 따라 실제 길로 감

### 검증 (부산 122 도로 개통 시험, pfaedle 실제 실행, 2026-12-21 02:23, 기준 커밋 7b3425e4 + 미커밋)
- Docker Desktop 재시작(사용자 지시) 뒤 OSM 3종 × 입력 2종 모두 exit 0. 12-13 GPS 354점, 구간(중곡~에코델타) 38점
- 지금 OSM: 정류장만 p90 13.3 / 50m 초과 24점 / 도로 밖 3,226m / H3 8셀. 경유점 p90 8.6 / 13점 / 도로 밖 2,406m / H3 0
- 에코대로 2개만 개통: 정류장만은 지금과 같음. 경유점은 전체 68.0km 로 돌아가고 50m 초과 13점
- 공사 중 way 5개 개통: 정류장만 p90 8.4 / 20점 / 도로 밖 0 / H3 8셀(에코델타1로를 탐). 경유점 p90 6.0, 최대 10m / 0점 / 도로 밖 0 / H3 0
- 경유점에서 30m 넘게 떨어진 구간 GPS 24점도 최대 10.2m
- 원인 확정: 도로가 공사 중이라 직선 + 열어도 최단 길이 달라 경유점 필요. 둘 다 고쳐야 함
### 함정
- H3 이탈 0 은 고쳐졌다는 뜻이 아님(지금 OSM + 경유점이 0 인데 50m 초과 13점, 도로 밖 2.4km) / 가드: 고친 뒤 확인에 "50m 초과 점"과 "도로 밖 길이"를 더해야 함(미구현)
- p90 은 20점이 틀린 선에도 8.4m
### 미결
- osm-patches.osc 에 way 5개 넣기. apply_osm_patches.sh 는 create(새 way) 기준이라 기존 way 태그 수정(modify)이 되는지 미확인. OTP 거리망과 같은 파일이라 도보, 승용 경로에도 영향 가능
### 좌표
- 비교 지도 ~/.local/share/nextroute-h3-map/busan122-compare.html, 실행물 같은 폴더 eco122/

### 확정 (H3 없이 거리 규칙으로 되는지, 12-13 GPS 82노선, 2026-12-21)
- 스크립트 ~/.local/share/nextroute-h3-map/scripts/noh3.py. 노선 하나짜리 정답(122)으로 잰 것이라 일반화 근거는 약함
```
row keys ['t', 'rid', 'v', 'lat', 'lon', 'ord', 'node']
p90 | 122 원래 False | 122 개통만 False | 122 둘다(정상) False | 다른 노선 9 창원 9 그외 []
p95 | 122 원래 True | 122 개통만 True | 122 둘다(정상) False | 다른 노선 16 창원 13 그외 ['BSB 100-1', 'BSB 110', 'CJB 731']
p99 | 122 원래 True | 122 개통만 True | 122 둘다(정상) False | 다른 노선 28 창원 14 그외 ['BSB 사상구6', 'BSB 100', 'BSB 100-1', 'BSB 2000', 'BSB 110', 'BSB 38', 'DGB 724', 'CJB 509', 'CJB 109', 'CJB 503', 'CJB 831', 'CJB 20-1', 'CJB 115', 'CJB 731']
any20pts | 122 원래 True | 122 개통만 True | 122 둘다(정상) False | 다른 노선 17 창원 13 그외 ['BSB 100-1', 'BSB 110', 'DGB 724', 'CJB 509']
p90per1km | 122 원래 True | 122 개통만 True | 122 둘다(정상) False | 다른 노선 30 창원 14 그외 ['BSB 사상구6', 'BSB 100', 'BSB 124', 'BSB 100-1', 'BSB 110', 'BSB 38', 'DGB 726', 'DGB 724', 'DJB 707', 'DJB 66', 'CJB 509', 'CJB 109', 'CJB 503', 'CJB 20-1', 'CJB 115', 'CJB 731']
cluster300m | 122 원래 True | 122 개통만 True | 122 둘다(정상) False | 다른 노선 18 창원 13 그외 ['BSB 51', 'BSB 100-1', 'BSB 110', 'CJB 109', 'CJB 503']
cluster300m+5places | 122 원래 True | 122 개통만 True | 122 둘다(정상) False | 다른 노선 14 창원 11 그외 ['BSB 100-1', 'BSB 110', 'CJB 503']
same-rule-by-distance>50m | 122 원래 False | 122 개통만 False | 122 둘다(정상) False | 다른 노선 1 창원 1 그외 []
same-rule-by-distance>100m | 122 원래 False | 122 개통만 False | 122 둘다(정상) False | 다른 노선 1 창원 1 그외 []
same-rule-by-distance>130m | 122 원래 False | 122 개통만 False | 122 둘다(정상) False | 다른 노선 0 창원 0 그외 []
same-rule-square-grid | 122 원래 False | 122 개통만 False | 122 둘다(정상) False | 다른 노선 0 창원 0 그외 []
H3 | 122 원래 True | 122 개통만 True | 122 둘다(정상) False | 다른 노선 3 창원 3 그외 []
routes 82
```
- 기준값 바꿔 보기(noh3sweep.py):
```
row keys ['t', 'rid', 'v', 'lat', 'lon', 'ord', 'node']
settings 81 catch122 54 catch122 and no false outside Changwon 33 also Changwon<=3 17
(True, 0, 1, (50, 75, 350, 5))
(True, 0, 1, (100, 75, 350, 5))
(True, 0, 1, (130, 75, 350, 5))
(True, 0, 2, (50, 75, 350, 4))
(True, 0, 2, (100, 75, 350, 4))
(True, 0, 2, (100, 75, 450, 5))
(True, 0, 2, (130, 75, 350, 4))
(True, 0, 2, (130, 75, 450, 5))
(True, 0, 3, (50, 110, 350, 4))
(True, 0, 3, (50, 110, 350, 5))
(True, 0, 3, (100, 110, 350, 4))
(True, 0, 3, (100, 110, 350, 5))
(True, 0, 3, (100, 110, 450, 5))
(True, 0, 3, (130, 75, 450, 4))
(True, 0, 3, (130, 110, 350, 4))
H3 res 9 pass 1 cells 3 | 122 False False fixed False | 그외 0 창원 13
H3 res 9 pass 1 cells 4 | 122 False False fixed False | 그외 0 창원 13
H3 res 9 pass 1 cells 5 | 122 False False fixed False | 그외 0 창원 13
H3 res 9 pass 1 cells 6 | 122 False False fixed False | 그외 0 창원 13
H3 res 9 pass 1 cells 8 | 122 False False fixed False | 그외 0 창원 10
H3 res 9 pass 2 cells 3 | 122 False False fixed False | 그외 0 창원 7
H3 res 9 pass 2 cells 4 | 122 False False fixed False | 그외 0 창원 7
H3 res 9 pass 2 cells 5 | 122 False False fixed False | 그외 0 창원 6
H3 res 9 pass 2 cells 6 | 122 False False fixed False | 그외 0 창원 6
H3 res 9 pass 2 cells 8 | 122 False False fixed False | 그외 0 창원 6
H3 res 9 pass 3 cells 3 | 122 False False fixed False | 그외 0 창원 4
H3 res 9 pass 3 cells 4 | 122 False False fixed False | 그외 0 창원 1
H3 res 9 pass 3 cells 5 | 122 False False fixed False | 그외 0 창원 1
H3 res 9 pass 3 cells 6 | 122 False False fixed False | 그외 0 창원 0
H3 res 9 pass 3 cells 8 | 122 False False fixed False | 그외 0 창원 0
H3 res 10 pass 1 cells 3 | 122 True True fixed False | 그외 3 창원 12
H3 res 10 pass 1 cells 4 | 122 True True fixed False | 그외 3 창원 12
H3 res 10 pass 1 cells 5 | 122 True True fixed False | 그외 1 창원 12
H3 res 10 pass 1 cells 6 | 122 True True fixed False | 그외 0 창원 12
H3 res 10 pass 1 cells 8 | 122 True True fixed False | 그외 0 창원 9
H3 res 10 pass 2 cells 3 | 122 True True fixed False | 그외 2 창원 6
H3 res 10 pass 2 cells 4 | 122 True True fixed False | 그외 0 창원 4
H3 res 10 pass 2 cells 5 | 122 True True fixed False | 그외 0 창원 3
H3 res 10 pass 2 cells 6 | 122 True True fixed False | 그외 0 창원 1
H3 res 10 pass 2 cells 8 | 122 True True fixed False | 그외 0 창원 0
H3 res 10 pass 3 cells 3 | 122 False False fixed False | 그외 1 창원 2
H3 res 10 pass 3 cells 4 | 122 False False fixed False | 그외 0 창원 1
H3 res 10 pass 3 cells 5 | 122 False False fixed False | 그외 0 창원 1
H3 res 10 pass 3 cells 6 | 122 False False fixed False | 그외 0 창원 0
H3 res 10 pass 3 cells 8 | 122 False False fixed False | 그외 0 창원 0
H3 res 11 pass 1 cells 3 | 122 True True fixed False | 그외 30 창원 15
H3 res 11 pass 1 cells 4 | 122 True False fixed False | 그외 18 창원 14
H3 res 11 pass 1 cells 5 | 122 False False fixed False | 그외 14 창원 14
H3 res 11 pass 1 cells 6 | 122 False False fixed False | 그외 9 창원 13
H3 res 11 pass 1 cells 8 | 122 False False fixed False | 그외 5 창원 11
H3 res 11 pass 2 cells 3 | 122 False False fixed False | 그외 17 창원 10
H3 res 11 pass 2 cells 4 | 122 False False fixed False | 그외 9 창원 7
H3 res 11 pass 2 cells 5 | 122 False False fixed False | 그외 7 창원 4
H3 res 11 pass 2 cells 6 | 122 False False fixed False | 그외 4 창원 3
H3 res 11 pass 2 cells 8 | 122 False False fixed False | 그외 1 창원 3
H3 res 11 pass 3 cells 3 | 122 False False fixed False | 그외 10 창원 4
H3 res 11 pass 3 cells 4 | 122 False False fixed False | 그외 5 창원 3
H3 res 11 pass 3 cells 5 | 122 False False fixed False | 그외 3 창원 3
H3 res 11 pass 3 cells 6 | 122 False False fixed False | 그외 1 창원 2
H3 res 11 pass 3 cells 8 | 122 False False fixed False | 그외 1 창원 1
```

### 확정 (걸린 노선이 정말 틀렸는지 지도 확인, 12-13 GPS, 2026-12-21 02:30)
- ~~H3 는 122 만 잡고 가짜 0, p99 등은 14노선을 잘못 잡음~~ 틀림. 확인 안 하고 122 만 정답으로 가정했음. p99 에 걸린 창원 밖 14노선 중 11개가 실제 오류: 부산 100, 100-1, 110, 38, 사상구6, 청주 109, 503, 509, 831, 115, 731. 나머지 = 부산 2000(좌표 30.0/125.0 쓰레기 값 3점), 대구 724(판단 보류), 청주 20-1(점이 적어 미확인)
- 즉 H3 와 거리 묶기(5셀/5곳 이상)가 이 11개를 놓친 것. 원인: 점이 1분 간격이라 같은 자리에 몰려 서로 다른 셀이 5개가 안 됨
- 예: 110 온샘초 쪽 길을 안 지나고 동쪽 길로 그림(11대 19회), 100-1 신해운대역을 안 들름(12대), 100·100-1·110 장전역 북쪽 고리, 109 내수읍 안길 대신 큰길(선에서 300m 넘음), 503 오송 파라곤 일대, 509 오송역 광장(11대 17회)과 용암동, 831 복대국민체육센터
- 작거나 애매: 124(종점 회차 76m), 183(60m). 51 은 2대 4점이 흩어진 GPS 오차로 보임
- ~~509 는 서 있던 버스~~ 틀림. 11대가 17회 지나감, 6분 이상 머문 점 0
- ~~창원 GPS 품질 나쁨~~ 지도로 보니(100, 5000) 점이 도로를 따라 덕동 공영차고지까지 이어지고 ord 가 종점 근처 값에 멈춤 → 운행 끝난 버스의 차고지 이동으로 보임. 노선 오류 아님. 창원 나머지 노선은 좌표와 ord 로만 봄
- 대구 724, 726 은 위치의 93%(1105/1190, 1221/1318)가 정류장 좌표 그대로 → 실제 GPS 아님. ~~북부정류장, 영남일보앞을 GPS 로 확인~~ 취소(정류장이 선에서 60m 떨어져 있다는 뜻일 뿐)
### 미결
- 새 판정 규칙: 선에서 50m 초과 + 여러 차량이 같은 자리 반복. 빼기 = ord 가 멈춘 차고지 이동, 정류장 좌표 그대로인 위치, 30.0/125.0. "5셀 이상" 조건은 없애야 함
- 합격 기준의 "12-13 재생에서 122 만" 은 틀린 기준이라 고쳐야 함
### 좌표
- 지도 ~/.local/share/nextroute-h3-map/offline-gps.html

### 확정 (새 판정 규칙, 2026-12-21)
- 사용자 승인으로 교체. 규칙은 PLAN "정정 3". gps_cells.off_spots, in_service 추가, off_segments 와 city_quality 삭제
- 정답은 규칙을 짜기 전에 지점 단위로 고정: docs/plan/tago-line-deviation/gps-truth-1213.tsv (166곳 = 틀림 33, 작음 3, 보류 6, 정상 124. 지도로 직접 본 곳 63, 정상 103곳은 순번과 위치로만 판정)
- 노선 단위 정답은 쓸 수 없음: 창원 100 처럼 진짜 오류(창원대 정문)와 차고지 이동이 한 노선에 섞임
- ~~창원의 벗어난 점은 노선 오류가 아님~~ 일부 틀림. 창원 110(터미널삼거리, 사화롯데캐슬, 파티마병원, 마산대 종점, 창원대 정문), 100, 101, 122(창원대 정문)는 실제 오류. 옛 city_quality 규칙이 창원을 통째로 빼서 안 보였음
- stopsChanged 로 나온 곳(부산 100-1 신해운대역, 110 온샘초, 청주 503, 창원 110)은 피드의 정류장 목록이 옛것(가장 가까운 피드 정류장이 245~405m). 경유점이 아니라 정류장 갱신으로 고쳐야 함
- 대구 위치는 실제 GPS 가 아님: 12-13 10,658/10,658, 12-15 401/401 이 정류장 좌표 그대로. 이 검사 불가. 12-22 대상 1,591 중 대구 117노선
### 함정
- 잘못 잡은 4곳은 전부 창원의 종점 대기, 차고지 이동(106, 107, 109 두 곳). 종점 도착 직후라 순번이 멈춘 시간이 짧음
- 놓친 2곳: 청주 115 충북보건과학대(종점 대기로 빠짐), 창원 101 창원대 정문(운행 2회뿐)
- 원인 분류 틀림 1곳: 창원 100 창원대 정문이 branch
- 운행을 시계 30분 칸으로 나누면 경계에서 같은 버스가 둘로 세어짐 → classify 는 시간 차 30분으로 비교
- 운행 기준을 2회로 낮추면 32곳을 잡지만 잘못 잡음이 6곳 + 목록 밖 4곳으로 늘어 3회로 둠
### 검증
- 정답 시험(passes 3, 필터 켬): wrong 31/33, small 3/3, undecided 3/6, notWrong 4/124. 필터를 끄면 notWrong 97/124
- 부산, 청주의 틀린 12노선은 전부 걸림(옛 규칙은 122 하나)
- 독립 자료(12-15 cron, 15노선 측정): 2노선 3곳. 창원 156 창원대 정문, 창원중앙역 회차(작음), 울산 523 울산역(#690 에서 종점이 짧다고 이미 확인된 노선). 놓친 것이 있는지는 정답이 없어 모름
- python -m unittest discover runner: h3 venv 290개 중 실패 2, 시스템 python 290개 중 실패 2, 건너뜀 14. 실패 2는 SubwayTable(기존 무관). 커밋 안 함, 바탕 7b3425e4
- 122 선 4종을 새 규칙으로: 정류장만 2곳, 경유점만(지금 운영과 같은 방법) 3곳, 도로 5개 개통만 1곳, 개통+경유점 0곳
### 미결
- 🔴 지금 저장소의 122 경유점은 새 규칙으로는 "안 고쳐짐"이라, 이 브랜치로 그래프를 다시 빌드하면 2l 의 --require-fixed 에서 멈출 것으로 보임(실제 빌드는 안 해 봄). 도로 5개 개통을 osm-patches.osc 에 넣어야 풀림
- 대구 117노선을 12-22 대상에서 뺄지 사용자 결정 대기

### 검증 (TAGO 호출 속도 시험, 2026-12-21 10:05~10:20 KST, VPS)
- 동시 3개, 5분씩. rate=1: 257회, 0.85회/초, 오류 28(10.9%), 429 0, 지연 p50 2.34s p90 5.2s. rate=2: 312회, 1.02회/초, 오류 33(10.6%), 429 0, p50 2.33 p90 5.19. rate=4: 380회, 1.25회/초, 오류 45(11.8%), 429 0, p50 1.89 p90 5.19
- 오류는 1건(TimeoutError)만 빼고 전부 HTTP 200 + resultCode 99 "가용한 세션이 존재하지 않습니다. (30/30)". 본문 body 가 "" 라 parse 에서 AttributeError 로 기록됨. 여러 도시에 고르게 퍼짐, 속도와 무관하게 10~12%
- 같은 시간대 api, worker, worker2 로그에 TAGO 429, 세션 오류 0(전날 같은 시각도 0)
### 확정 (12-22 수집 예약)
- 🔴 실제 속도는 동시 3개 x 지연 약 2초에 묶여 최대 약 1.25회/초. 19시간이면 약 8.5만 회라 45만 한도와 1,591노선은 못 채움. 노선 수 = 1.25 x 68400 / 180 = 475 (노선당 약 6.3분마다 1회)
- targets.tsv 우선순위 상위 475개 → VPS tools/tago-gps-day/targets-20261222.tsv (대구 49개 포함, 사용자 결정 대기. 빼려면 05:00 전에 이 파일만 바꾸면 됨)
- systemd-run 타이머 tago-gps-day-20261222 → 2026-12-22 05:00 KST, run RATE=4 UNTIL=2026-12-23T00:00 MAX=450000, 출력 /srv/nextroute/tago-watch/day-20261222/. 기존 프로세스, 타이머 없음 확인. 화요일 10:00 cron(tago_route_watch) 은 lock 에 걸려 건너뜀
- 일시 타이머라 VPS 재부팅 시 사라짐
### 미결
- resultCode 99 세션 부족을 AttributeError 대신 이름 있는 오류로 남기고 재시도할지(지금은 그 호출만 버림)
- 사용자 결정(12-21 12:04): 12-22 대상에서 대구 제외. targets-20261222.tsv = 대구 뺀 우선순위 상위 475 (부산 86, 울산 68, 광주 60, 대전 49, 창원 38, 세종 33, 청주 21 등). 대구 포함 원본은 targets-20261222-with-dgb.tsv 로 보관

### 확정 (12-21 당일 전 노선 수집으로 변경, 사용자 지시 12:08)
- 목표 = 오늘 안에 대구 뺀 1,474노선 전부. 속도(약 1.25회/초)가 묶여 있어 하루 종일 3분 간격은 불가 → 2시간씩 6조로 나눔(우선순위 순, 조당 245~246노선, 노선당 약 3.3분 간격, 약 36회)
- s1 12:08~14:09(바로 시작), s2 14:10~16:07, s3 16:08~18:05, s4 18:06~20:03, s5 20:04~22:01, s6 22:02~24:00. 유닛 tago-gps-day-20261221-sN, 목록 VPS tools/tago-gps-day/targets-20261221-sN.tsv, 출력 /srv/nextroute/tago-watch/day-20261221-sN/. 조 사이 1분 틈(lock 충돌 방지)
- 12:05 에 시작한 475노선 수집은 멈추고 /srv/nextroute/tago-watch/day-20261221-first475-1205 로 옮김(약 3분치)
- 한계: 저녁 늦은 조(s5, s6, 우선순위 낮은 노선)는 운행이 적어 3회 이상 지나감을 못 채울 수 있음. 노선마다 2시간만 봄
- 12-22 05:00 타이머(475노선)는 아직 남아 있음
- 사용자 결정(12-21 12:10): 12-22 05:00 수집은 오늘 모자란 노선만. 모자람 = 버스 2대 미만 또는 운행 3회 미만(운행 = 차량별 30분 넘게 끊기면 새 운행, 오류 행 제외). VPS tools/tago-gps-day/shortfall_1221.py, 타이머 tago-shortfall-20261222 (12-22 00:05) 가 targets-20261222.tsv 를 덮어씀, 로그 /srv/nextroute/tago-watch/shortfall-20261222.log. 원래 475 목록은 targets-20261222-top475-backup.tsv
- 시험(12:10, s1 2분치): 1,474 중 충분 170, 모자람 1,304 → 스크립트 동작 확인. 노선 수가 적으면 노선당 호출 간격이 짧아질 뿐 하루 총량은 같음(약 8.5만)

### 검증 (12-21 1조 결과, 12:08~14:09, 14:12 확인)
- run.log: 246노선, 13,038회, 오류 608(4.7%), 429 0, 1.81회/초, 54바퀴(노선당 약 2.2분 간격), p50 0.81s p90 3.91s, stop=end
- 위치 110,015행. 오류 = 세션 부족(resultCode 99, 30/30) 605, TimeoutError 3
- 판정 가능(버스 2대+ 운행 3회+) 227, 모자람 2(KJB), 자료 없음 17(KUB 11, YCB 2, JJB 2, MPB 1, GRB 1). 버스 10대+ 139노선, 운행 10회+ 165노선
- 앱 api, worker, worker2 TAGO 429 0. 2조 14:10:00 정상 시작
- 낮 시간 지연이 시험 때(p50 약 2s)보다 짧아 속도가 1.25 → 1.81 로 오름. 동시 3개 제한은 그대로

### 검증 (12-21 17:13 현황)
- s2(14:10~16:07): 10,612회, 오류 760(7.2%), 429 0, 1.51회/초, 44바퀴, p50 1.36s p90 4.81s. 위치 61,322행(우선순위 낮아 노선당 버스가 적음)
- s3 16:08 시작, 17:13 기준 21,443행 오류 404. s4~s6, 00:05 모자람 목록, 05:00 재수집 타이머 대기 정상. 앱 TAGO 429 0
- shortfall_1221.py 기준(좌표 빈 행 제외) 1,474 중 판정 가능 621, 모자람 853(아직 안 돈 s4~s6 포함), 자료 없음 808
- 🔴 함정: 1조 자료 없음 17 중 KUB 11 은 차량 번호는 오는데 좌표가 빈 행. 좌표를 빼지 않고 세면 자료 있음으로 잘못 나옴. 판정은 shortfall_1221.py(좌표 빈 행 제외)로만 함

### 검증 (12-21 1~3조 자료로 새 규칙 실행, 18:10)
- 자료: s1~s3 pos.jsonl(12:08~18:05, 738노선) → scratchpad d1221/pos1221-part.jsonl 214,500행. 피드 = 로컬 FEED(tagofix-tagonew)
- 결과: 측정 644노선, 검사 403, 벗어남 182노선 245곳(선 틀림 138, 정류장 바뀜 48, 갈래 10, GPS 이상 16), 경유점 129노선 202행. 245곳 중 124곳이 딱 3회(최소)
- 정답 목록 대조(같은 노선, 독립된 날, 12-13 피드 old1213 으로): wrong 26곳 중 17 다시 잡힘, notWrong 64곳 중 1곳만 잘못 잡힘, 목록 밖 새 지점 2
- 새 도시 표본 6곳 지도 확인(offline-gps-1221.html): 세종 오송역(SJB293000342), 울산 서생교량(USB195000211) = 실제 오류로 보임. 창원 CWB379001600, CWB379060000 = 덕동공영차고지 안(노선 중간 회차지) → 잘못 잡음. 창원 CWB379007200 가포(3대 3점), 대전 DJB30300100 정류장 바뀜(점 1개) = 판단 보류
- 🔴 함정: 노선 중간의 차고지 회차(덕동공영차고지 ord 55/56)는 종점 필터(양 끝 1정류장)에 안 걸림. 대기 10분 미만이면 layover 도 안 걸림
### 좌표
- 지도 ~/.local/share/nextroute-h3-map/offline-gps-1221.html (245곳), 만든 스크립트 scratchpad d1221/buildmap.py

### 확정 (회차 지점 안 돌기 빼기, 사용자 승인 "시험" 12-21 18:12)
- gps_cells.TURN_AREA_M = 150: 회차 지점(_turns)에서 10분 미만 머문 위치 중 정류장에서 50~150m 는 빼고 why["turnaround"] 로 셈. 50m 안은 남김(선이 정류장을 놓친 경우), 150m 밖도 남김(다른 길)
- 정답 시험(12-13): 0, 100, 150m 모두 wrong 31/33, notWrong 4/124 로 같음. 200m 부터 청주 503 을 놓침(30/33) → 150 으로 정함. 정답 목록의 잘못 잡은 4곳(창원 106, 107, 109)은 이 필터로 안 빠짐(회차 지점이 아님)
- 오늘 자료(12-21 s1~s3): 182 → 174노선, 245 → 237곳. 빠진 8곳을 지도로 전부 봄: 창원 덕동공영차고지 2노선(1600, 60000) + 7300, 불모산종점(1160), 진천종합터미널(CJB 95), 광주 월드컵경기장(KJB138, 139), 울산 농소공영차고지(USB 393). 모두 터미널, 차고지 안 돌기라 노선 오류 아님
### 검증
- python -m unittest discover (h3 venv): 291개 중 실패 2(SubwayTable, 기존 무관). 새 테스트 test_turning_inside_a_depot_is_dropped 통과. 커밋 안 함
- 지도 offline-gps-1221.html 을 새 규칙 결과(237곳)로 다시 만듦

### 확정 (운행 끝난 버스 빼기, 사용자 "규칙을 변경해야" 12-21 18:50)
- gps_cells.RUN_END_DROP: 회차 지점(_turns)에서 순번이 멈춘 구간 뒤에 같은 버스가 30분 안에 보이지 않거나 순번이 거꾸로 가면 운행 끝 → 정류장 50m 밖 위치를 why["runEnded"] 로 뺌. 다음 정류장으로 넘어가면 남김(종점 쪽 실제 우회)
- 근거: 잘못 잡은 4곳(창원 107 불모산종점, 106 경남대, 109 여성회관창원관, 109 대우1차) 중 3곳의 구간이 전부 "다음 순번 없음, 38~62분 끊김, 순번 거꾸로". 틀림 지점의 회차 구간(청주 503, 115, 창원 110 대부분)은 다음 순번으로 넘어감
- 정답 시험: wrong 31/33 그대로, notWrong 4 → 1(남은 것 = 106 경남대 쪽, 마산남부시외버스터미널로 들어감). 지도 ~/.local/share/nextroute-h3-map/false-hits-4.html
- 오늘 자료: 174 → 169노선. 빠진 5곳 지도로 봄 = 청주 양청고등학교종점, 창원역, 불모산종점, 마산남부시외버스터미널, 광주 도용리 회차 뒤 큰길. 모두 운행 끝난 뒤 움직임으로 보임. 새로 생긴 곳 0
### 함정
- 테스트에서 정류장 좌표와 똑같은 위치를 쓰면 stopCoordinate(2m)로 먼저 빠짐 → 테스트 점은 정류장에서 몇 m 띄움
- Counter 에 0 을 더해도 키가 생김 → 뺀 게 있을 때만 셈
### 검증
- unittest: h3 venv 292개 실패 2, 시스템 python 292개 실패 2 건너뜀 16. 실패 2 = SubwayTable(기존 무관). 새 테스트 test_a_run_that_ends_at_the_turnaround_is_dropped, 기존 두 테스트는 "뒤에 다음 정류장으로 넘어감" 점을 더해 뜻을 유지

### 검증 (12-21 1~4조 자료로 다시 실행, 19:08, 4조는 18:06~19:08 1시간치)
- 자료 235,432행(scratchpad d1221/pos1221-s1to4.jsonl). 규칙 = runEnded, turnaround 포함 지금 코드
- 측정 824노선, 검사 448, 벗어남 188노선 252곳(선 틀림 155, 정류장 바뀜 66, GPS 이상 22, 갈래 9), 경유점 128노선 198행. 딱 3회인 곳 41
- ~~245곳 중 124곳이 딱 3회(최소)~~ 틀림: 운행 횟수가 없는 정류장 바뀜 등을 0으로 세어 3회 이하 칸에 넣었음. 다시 센 값은 위 41곳(252곳 기준)
- 정답 목록 대조(지금 피드 기준): 정상 96곳(노선 측정됨) 중 잘못 잡음 0, 틀림 29곳 중 16곳 다시 잡힘(지금 피드는 12-14 tagofix 로 일부 고쳐진 상태라 낮게 나옴)
- 지도 ~/.local/share/nextroute-h3-map/offline-gps-1221-s1to4.html (252곳)

### 검증 (H3 대신 거리로 묶기, 12-21 19:15, 사용자 요청)
- off_spots 의 "H3 칸 + 3칸 이웃" 묶기를 "50m 밖 점끼리 거리 N m 안이면 한 곳(단일 연결)"으로 바꿔 시험(scratchpad an/evdist.py, an/dtoday.py). 판정(2대, 3회)은 그대로
- 정답(12-13): H3, 100, 150, 200, 300m 모두 wrong 31/33, small 3/3, undecided 3/6, notWrong 1/124 로 같음. 놓친 곳, 잘못 잡은 곳도 같은 지점. 곳 수만 다름(H3 30, 100~200m 40~41, 300m 32)
- 오늘 자료(s1~s4): H3 188노선 252곳, 거리 300m 186노선 261곳(H3 에만 있는 노선 2), 거리 200m 177노선 269곳(H3 에만 11, 예: 창원 가포 CWB379007200 3대 3점). 거리로만 잡힌 노선 0
- 해석: res 10 칸 3칸 이웃은 중심 거리로 최대 약 340m 까지 묶음 → 거리 300m 묶기와 거의 같음. H3 는 판정에 기여하지 않고 묶는 반경만 정함. 반경이 넓을수록 흩어진 점을 모아 3회를 채우는 곳이 늘어남(근거 약한 쪽)

### 검증 (12-21 하루치로 경유점 수정 1차, 12-22 02:10, 사용자 "지금까지 수집한 걸로 수정 시작해")
- 자료: day-20261221-s1~s6 pos.jsonl 303,116행 → scratchpad d1221/pos1221-all.jsonl. 6조 합계 81,530호출, 앱 429 0. 12-22 00:05 모자람 판정: 1,474 중 충분 1,055, 모자람 419(자료 없음 262 포함) → 12-22 05:00 재수집 대상
- 비교(현재 운영 피드 tagofix-tagonew, --split-vehicles): 측정 1,104노선, 검사 621, 이탈 250노선(선 틀림 185, 정류장 바뀜 69, 갈래 12, GPS 이상 19), 경유점 171노선 261행
- 로컬 2l 흉내(scratchpad d1221/fix): 빈 refresh 에 merge_tago_waypoints.py(171노선 shape_only) → make_tago_lines prepare(--feed 운영 피드) → pfaedle(260929-nojeju-osmfix, 1분) → collect → apply_gbis_routes → check_stop_shape_distance(over 0) → compare --require-fixed
- 결과: 통과 74, 실패 97. 나머지 절반 차량(경유점 안 뽑은 차량, 28,839점)으로 잰 통과 72노선: p99 중앙값 105.2 → 34.3m, 선에서 100m 넘는 점 167 → 56, p90 15.0 → 13.4, p90 이나 p99 가 5m 넘게 나빠진 노선 0. 나머지 절반 확인(heldOut ok)까지 된 34노선: p99 136 → 30m, 100m 넘는 점 100 → 13
- p90 은 거의 안 움직임: 이탈이 노선 일부(수백 m)라 점의 90% 는 원래 선 위. 이번 수정의 지표는 p99 와 100m 넘는 점 수
- 실패 97 의 남은 이탈 124곳: 경유점을 넣었는데 pfaedle 이 안 지나감 57(대부분 역 광장, 종점 회차장, 버스 베이: 태화강역 2번 정류소, 대전역동광장, 조선대, 평성종점, 오월드 등), 경유점이 입력에서 빠짐 28(WAYPOINT_DETOUR 1.6배+300m), 경유점 없음 26(정류장 바뀜, GPS 이상, 갈래), 지나가는데 남음 13
- 시험: WAYPOINT_DETOUR 를 4.0배+1500m 로 풀면(scratchpad 사본, 저장소 코드는 안 바꿈) 통과 84(+10: 부산 115-1, 춘천 24, 청주 111, 대전 113, 117, 김해 26, 광주 82, 1002, 세종 221, 여수 23), 새로 깨진 노선 0, 정류장-선 거리 over 0. 나머지 절반으로 잰 통과 82노선: p99 108.4 → 32.4m, 100m 넘는 점 193 → 57, 나빠진 노선 p90 0 p99 0
- 지도: ~/.local/share/nextroute-h3-map/fix-unfixed-1221.html (실패 노선 남은 124곳, 파랑 옛 선, 빨강 점선 새 선, 보라 경유점)
### 함정
- 경유점이 버스 베이나 광장 안(OSM 에 버스 길 없음)이면 pfaedle 이 무시 → 새 선 = 옛 선. 경유점으로는 못 고침(OSM 에 길을 넣거나 판정에서 빼야 함)
- 운영 피드 route_id 는 BR_TAGO_ 접두사. 스크래치 스크립트에서 빠뜨리면 선을 못 찾음

### 확정 (경유점 조건 완화와 84노선 반영, 사용자 "진행하고" 12-22 18:20)
- make_tago_lines.WAYPOINT_DETOUR_RATIO 1.6 → 4.0, WAYPOINT_DETOUR_SLACK_M 300 → 1500. 근거: 위 시험에서 +10노선, 새로 깨진 노선 0, 정류장-선 거리 over 0
- config/otp-national/tago-refresh: 12-21 GPS 로 고쳐진 84노선 경유점 131행 추가(merge_tago_waypoints.py, --new-routes 포함). 결과 waypointRoutes 85(기존 122 포함), shape_only 추가 69, 2m 이 받는 노선 8, 이미 refresh 에 있던 노선 7. pos.jsonl.gz → ../../../data/tago-gps-20261221/pos.jsonl.gz (경유점 노선 GPS 32,975행)
- 못 고친 87노선은 목록에 넣지 않음. 지도: ~/.local/share/nextroute-h3-map/osm-noroad-1221.html (pfaedle 이 경유점을 안 지나간 59곳)
### 미결
- 이미 refresh 에 있던 7노선은 실제 2l 에서 TAGO 정류장으로 매칭됨(내 시험은 피드 정류장 shape_only). 2m 8노선은 --feed-coords. 시험과 결과가 다를 수 있어 --report-only 리허설로 확인해야 함
- 122 기존 경유점은 새 규칙으로 안 고쳐짐 → 리허설 2l --require-fixed 에서 멈출 가능성(OSM way 5개 개통 필요)
### 함정
- 접두사 YSB = 양산, YEB = 여수, GJB = 거제. 12-22 사용자 답변에서 YSB 를 여수로 잘못 적음
### 검증
- unittest(h3 venv, runner): 292개 실패 2(SubwayTable, 기존 무관). 커밋 안 함

### 확정 (pfaedle 매칭 묶음 나누기, 122 예외, 사용자 "제안안으로 진행한다" 12-22 19:35)
- 원인 확인: 정류장, 좌표 입력이 한 글자도 같은 24노선(아산 500번대, 울산 7xx 등)의 pfaedle 선이 같이 매칭한 노선 묶음에 따라 달라짐(최대 300m). 같은 입력을 두 번 돌리면 결과는 같음(결정적) → 묶음을 고정하면 됨
- make_tago_lines.py: groups 하위 명령, prepare --group, read_groups/group_names/pick_group. refresh 의 rematch.tsv(route_id, group) 에 든 노선은 그 묶음끼리 따로 매칭, base 는 그 전 입력 그대로(묶음이 추가한 shape_only 노선과 묶음 노선의 경유점을 뺌). 뒤 묶음 선이 이김
- merge_tago_waypoints.py --group: 새 경유점 노선을 rematch.tsv 에 그 이름으로 적음(없으면 예전처럼 한 번에)
- build_otp_graph.sh: match_lines() 로 2l, 2m 모두 묶음마다 prepare → pfaedle → collect. refresh 의 known-unfixed.tsv 가 있으면 --require-fixed 에 --allow-unfixed 로 넘김
- compare_tago_gps.py --allow-unfixed TSV: 목록 노선의 실패는 requireFixed.allowed 로 보고하고 exit 0
- diff_feed_shapes.py: 대상 노선은 운행과 정류장이 같으면 시각(arrival, departure, timepoint)이 달라도 targetTimesChanged 로 보고만 함. 2m 노선과 stops 방식 노선은 시각을 선 길이로 계산해서(광주 89 +313초 등)
- config/otp-national/tago-refresh: rematch.tsv(84노선, 20261221), known-unfixed.tsv(BSB5200122000, OSM way 5개 공사 중)
### 검증 (12-22 리허설, 입력 80dd4fdf, 기준 = 같은 입력 + HEAD refresh 설정 + 지금 코드)
- 리허설: build_otp_graph.sh --from-zip <80dd4fdf> --tago-refresh config/otp-national/tago-refresh --tago-new-routes config/otp-national/tago-new-routes --thresholds … --graph-version rehearsal-gpsfix-20261222 --report-only → exit 0. 2l 묶음 base + 20261221, require-fixed 77노선 실패 0, allowed 122. 2l over 0(6,063운행), 2m over 0(6,672운행), 2m require-fixed 8 실패 0. 게이트 SHAPE_OK 308,756 degraded 0 missing 0
- diff_feed_shapes(기준 vs 이번): stopsChanged false, 목록 밖 바뀐 노선 0, 목록 안 대상 아닌 노선 선 이동 최대 0.0m, 정류장이나 시각 바뀐 노선 0, 대상 84 선 바뀜, 시각만 바뀐 대상 14 → ok true
- 묶음 나누기 전에는 같은 비교에서 대상 아닌 24노선 시각 변화, 선 최대 300m 이동이었음
- unittest(h3 venv): 295개 실패 2(SubwayTable, 기존 무관). 새 테스트 MatchGroupTest 3, allow-unfixed, merge --group, diff targetTimesChanged
- 리허설 산출 보고서는 scratchpad d1221/fix/loose/reports 로 옮기고 data/otp-national/coverage-index.json 은 백업본으로 되돌림. 커밋 안 함

### 배포 준비 (12-22 20:13)
- 커밋 e332255a, PR #694 (feat/tago-line-deviation). 그래프 빌드와 교체는 사용자. 빌드 명령은 위 리허설 명령에서 --report-only 를 빼고 TAGO_CELLS_PY 지정

### 확정 (부산 122 에코델타 도로 열기, 사용자 "진행하자" 12-22 20:20)
- osm-patches.osc 에 modify 5개: w879496575, w1187300291(에코대로, construction=secondary → secondary), w1332434839(에코델타4로 → tertiary), w1016039684(에코델타1로), w1332434824(에코델타7로)(construction 값 없음 → tertiary). node, 다른 태그 그대로
- 처음엔 TAGO_OSM 전체를 새 pbf 로 바꿈 → 122 고쳐졌지만 부산 1003100, 1408000, 1415000, 천안 24 선 최대 300m, 청주 등 21노선 시각 바뀜(부산과 먼 노선까지 = pfaedle 이 입력 조금만 바뀌어도 동점 결과가 흔들림). 취소
- 그래서 매칭 묶음마다 도로를 고를 수 있게 함: tago-refresh/group-osm.tsv(group, pbf). 122 만 묶음 eco122 로 새 pbf 를 씀, 나머지는 osmfix 그대로. OTP 거리망(OTP_OSM)은 안 바꿈
- 함정: 122 를 묶음으로 빼면 base 입력(122 경유점)이 바뀌어 다른 노선이 또 흔들림(최대 18m, 21노선 시각). 가드: 자기 도로를 쓰는 묶음의 노선은 base 에서도 경유점 그대로 둠(make_tago_lines prepare, in_base)
- known-unfixed.tsv 삭제(122 고쳐짐). pbf 는 data/input(추적 안 함): runner/apply_osm_patches.sh data/input/south-korea-260929-nojeju.osm.pbf config/otp-national/osm-patches.osc data/input/south-korea-260929-nojeju-osmfix-eco.osm.pbf → sha256 fecca548…483c. 없으면 빌드가 이 명령을 알려 주고 멈춤
- 참고: osm-patches.osc 가 OTP_OSM(osmfix) 만들 때도 쓰이므로 다음에 osmfix 를 다시 만들면 에코델타 도로도 도보, 차량 거리망에 열림
### 검증 (122 에코델타, 12-22)
- 리허설 exit 0: 2l require-fixed 77 실패 0(allowed 없음), 2m 8 실패 0, over 0, 게이트 SHAPE_OK 308,756 degraded 0
- diff_feed_shapes(앞 리허설 final2 vs 이번): 목록 밖 0, 다른 목록 노선 선 0.0m, 정류장 시각 변화 0, 122 만 바뀜, ok true
- 122 GPS(12-21): n353 p90 8.6→6 p99 205.2→9.7 over100 9→0 dev 3→0 held null
- unittest 296개 실패 2(SubwayTable, 기존 무관). 새 테스트 test_cli_group_with_own_roads_leaves_base_as_it_was
