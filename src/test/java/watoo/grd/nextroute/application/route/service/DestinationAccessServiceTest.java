package watoo.grd.nextroute.application.route.service;

import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import watoo.grd.nextroute.application.route.config.DestinationAccessProperties;
import watoo.grd.nextroute.application.route.dto.CoordPoint;
import watoo.grd.nextroute.application.route.dto.RoadAddress;
import watoo.grd.nextroute.application.route.dto.RouteSearchRequest;
import watoo.grd.nextroute.application.route.port.out.EntranceLookupPort;
import watoo.grd.nextroute.application.route.routing.EncodedPolyline;
import watoo.grd.nextroute.application.route.routing.Enrichment;
import watoo.grd.nextroute.application.route.routing.Fare;
import watoo.grd.nextroute.application.route.routing.GeometryQuality;
import watoo.grd.nextroute.application.route.routing.GeometrySource;
import watoo.grd.nextroute.application.route.routing.LegGeometry;
import watoo.grd.nextroute.application.route.routing.RealtimeCoverage;
import watoo.grd.nextroute.application.route.routing.RoutingDeadline;
import watoo.grd.nextroute.application.route.routing.RoutingItinerary;
import watoo.grd.nextroute.application.route.routing.RoutingLeg;
import watoo.grd.nextroute.application.route.routing.RoutingMode;
import watoo.grd.nextroute.application.route.routing.RoutingProvider;
import watoo.grd.nextroute.application.route.routing.RoutingResult;
import watoo.grd.nextroute.application.route.routing.RoutingWalkStep;
import watoo.grd.nextroute.application.route.routing.StopOccurrence;
import watoo.grd.nextroute.application.route.routing.WalkLegPort;
import watoo.grd.nextroute.application.route.service.DestinationAccessService.Applied;
import watoo.grd.nextroute.application.route.service.DestinationAccessService.Result;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicInteger;

import static org.assertj.core.api.Assertions.assertThat;

/** dest-access-point PLAN 합격 기준 1, 4~7(가짜 포트). */
class DestinationAccessServiceTest {

    /** 경인중학교 주출입구(V82 실측)와 지금 장소 좌표(부지 가운데 쪽). */
    private static final double E_LAT = 37.497587, E_LON = 126.853919;
    private static final double DEST_LAT = 37.4985, DEST_LON = 126.8551;
    private static final double STOP_LAT = 37.4940, STOP_LON = 126.8580;
    private static final String SCHOOL = "서울특별시 구로구 경인로 301";
    private static final Instant T0 = Instant.parse("2026-12-22T00:10:00Z");   // 09:10 KST

    private final SimpleMeterRegistry registry = new SimpleMeterRegistry();
    private final DestinationAccessProperties props = new DestinationAccessProperties();

    private final AtomicInteger lookups = new AtomicInteger();
    private final List<double[]> walkCalls = new CopyOnWriteArrayList<>();
    private final List<Instant> walkWhens = new CopyOnWriteArrayList<>();
    private final List<String> walkStopIds = new CopyOnWriteArrayList<>();

    private double entranceLat = E_LAT, entranceLon = E_LON;
    private double walkMeters = 764;
    private int walkSeconds = 600;
    private long walkSleepMs = 0;

    private final EntranceLookupPort entrances = (RoadAddress a, double lat, double lon, Duration t) -> {
        lookups.incrementAndGet();
        return Optional.of(new EntranceLookupPort.Entrance(entranceLat, entranceLon, "경인중학교", true));
    };

    private final WalkLegPort walks = (fromLat, fromLon, stopId, toLat, toLon, when, deadline) -> {
        walkCalls.add(new double[]{fromLat, fromLon, toLat, toLon});
        walkWhens.add(when);
        walkStopIds.add(String.valueOf(stopId));
        if (walkSleepMs > 0) {
            try {
                Thread.sleep(walkSleepMs);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
        }
        // OTP 는 질의 시각 기준 절대 시각을 준다 — 서비스는 이것을 복사하지 않아야 한다(VERIFY #3)
        return Optional.of(walk(walkMeters, walkSeconds, when.plusSeconds(3600),
                List.of(new CoordPoint(fromLon, fromLat), new CoordPoint(toLon, toLat))));
    };

    private DestinationAccessService service() {
        props.setEnabled(true);
        return new DestinationAccessService(entrances, walks, props, registry, Clock.systemUTC());
    }

    private static RouteSearchRequest request(String address, String category) {
        return new RouteSearchRequest(126.8580, 37.4900, DEST_LON, DEST_LAT, "개봉역", "경인중학교", null, null,
                address, category);
    }

    // ── 픽스처 ──────────────────────────────────────────────────────────────

    static RoutingLeg walk(double meters, int seconds, Instant boardAt, List<CoordPoint> line) {
        return new RoutingLeg(RoutingMode.WALK, null, null, null, null, null, null, null, null,
                boardAt, boardAt == null ? null : boardAt.plusSeconds(seconds), seconds, List.of(),
                List.of(new RoutingWalkStep(meters, "DEPART", "경인로")),
                new LegGeometry(GeometrySource.OTP_STREET, GeometryQuality.STREET_FALLBACK, "OTP street walk", null,
                        encode(line), encode(line)),
                Enrichment.staticOnly(RealtimeCoverage.NONE), Set.of(), null, meters);
    }

    private static RoutingLeg bus(String alightStopId, double lat, double lon, Instant alightAt) {
        return new RoutingLeg(RoutingMode.BUS, "BUS", "1", "1:A", "1:R", "6513", "1:T", null,
                alightAt.minusSeconds(600), alightAt, 600,
                List.of(new StopOccurrence("1:BOARD", null, null, 0, 126.86, 37.49, "탄 곳"),
                        new StopOccurrence(alightStopId, null, null, 1, lon, lat, "내린 곳")),
                List.of(), LegGeometry.missing("x"), Enrichment.staticOnly(RealtimeCoverage.STATIC_SCHEDULE), Set.of());
    }

    /** 버스 → 걷기(originalMeters, originalSeconds). 걷기는 boardAt 에 시작해 원래 장소 좌표 쪽 뒷길에서 끝난다. */
    private static RoutingItinerary busThenWalk(String stopId, double stopLat, double stopLon, Instant boardAt,
                                                double originalMeters, int originalSeconds) {
        RoutingLeg w = walk(originalMeters, originalSeconds, boardAt,
                List.of(new CoordPoint(stopLon, stopLat), new CoordPoint(DEST_LON + 0.001, DEST_LAT + 0.001)));
        return new RoutingItinerary(boardAt.plusSeconds(originalSeconds), 600, 120, originalSeconds + 60, 0, false,
                List.of(), Fare.unknown(), List.of(bus(stopId, stopLat, stopLon, boardAt), w), 1000);
    }

    private static RoutingResult result(boolean stationSnapped, RoutingItinerary... its) {
        return new RoutingResult(RoutingProvider.OTP, "v", "n", "g", null, null, T0, List.of(), List.of(its),
                stationSnapped);
    }

    private static RoutingResult result(RoutingItinerary... its) {
        return result(false, its);
    }

    private double count(Result r) {
        var c = registry.find(DestinationAccessService.METRIC).tag("result", r.name()).counter();
        return c == null ? 0 : c.count();
    }

    private static RoutingLeg lastLeg(RoutingItinerary it) {
        return it.legs().get(it.legs().size() - 1);
    }

    // ── 기준 4~6 ────────────────────────────────────────────────────────────

    @Test
    @DisplayName("기준 4 학교: 원래 1,034m → 주출입구 764m. 도착 시각, walkSeconds 가 도보 시간 차만큼 줄고 경로선 끝 = E")
    void schoolShorter() {
        RoutingItinerary before = busThenWalk("1:S1", STOP_LAT, STOP_LON, T0, 1034, 820);
        walkMeters = 764;
        walkSeconds = 600;

        Applied a = service().apply(result(before), request(SCHOOL, "교육,학문>중학교"), null);

        assertThat(a.anyReplaced()).isTrue();
        assertThat(a.outcome()).isEqualTo(Result.REPLACED);
        RoutingItinerary after = a.result().itineraries().get(0);
        RoutingLeg leg = lastLeg(after);
        assertThat(leg.distanceMeters()).isEqualTo(764.0);
        assertThat(leg.rideDurationSeconds()).isEqualTo(600);
        assertThat(after.staticArrivalAt()).isEqualTo(before.staticArrivalAt().minusSeconds(220));
        assertThat(after.walkSeconds()).isEqualTo(before.walkSeconds() - 220);
        assertThat(after.moveSeconds()).isEqualTo(before.moveSeconds());
        assertThat(after.waitSeconds()).isEqualTo(before.waitSeconds());
        List<CoordPoint> line = EncodedPolyline.decode(leg.geometry().displayPoints());
        assertThat(line.get(line.size() - 1).y()).isEqualTo(E_LAT, org.assertj.core.data.Offset.offset(1e-5));
        assertThat(line.get(line.size() - 1).x()).isEqualTo(E_LON, org.assertj.core.data.Offset.offset(1e-5));
        // 하차 정류장에서 출발, 정류장 id 로 묻는다. 버스 구간은 그대로
        assertThat(walkCalls).hasSize(1);
        assertThat(walkCalls.get(0)[0]).isEqualTo(STOP_LAT);
        assertThat(walkStopIds).containsExactly("1:S1");
        assertThat(after.legs().get(0)).isEqualTo(before.legs().get(0));
        assertThat(count(Result.REPLACED)).isEqualTo(1);
        assertThat(registry.find(DestinationAccessService.DELTA).tag("direction", "shorter").summary().totalAmount())
                .isEqualTo(270.0);
    }

    @Test
    @DisplayName("기준 5 학교, 길어짐: 원래 469m, E 쪽 514m → 그래도 바꾼다(REPLACED, delta +45)")
    void schoolLongerStillReplaced() {
        walkMeters = 514;
        Applied a = service().apply(result(busThenWalk("1:S1", STOP_LAT, STOP_LON, T0, 469, 380)),
                request(SCHOOL, "교육,학문>초등학교"), null);

        assertThat(a.outcome()).isEqualTo(Result.REPLACED);
        assertThat(lastLeg(a.result().itineraries().get(0)).distanceMeters()).isEqualTo(514.0);
        assertThat(registry.find(DestinationAccessService.DELTA).tag("direction", "longer").summary().totalAmount())
                .isEqualTo(45.0);
    }

    @Test
    @DisplayName("기준 6 아파트, 공원: 주택>아파트 701m vs E 1,155m → 그대로(KEPT_SHORTER), 1,000m vs 800m → 바꾼다")
    void apartmentPicksShorter() {
        walkMeters = 1155;
        RoutingItinerary longer = busThenWalk("1:S1", STOP_LAT, STOP_LON, T0, 701, 560);
        Applied kept = service().apply(result(longer), request("서울 노원구 동일로214길 21", "주택>아파트"), null);
        assertThat(kept.outcome()).isEqualTo(Result.KEPT_SHORTER);
        assertThat(kept.anyReplaced()).isFalse();
        assertThat(kept.result().itineraries().get(0)).isEqualTo(longer);

        walkMeters = 800;
        Applied replaced = service().apply(result(busThenWalk("1:S1", STOP_LAT, STOP_LON, T0, 1000, 800)),
                request("서울 노원구 동일로214길 21", "여행,명소>근린공원"), null);
        assertThat(replaced.outcome()).isEqualTo(Result.REPLACED);
        assertThat(lastLeg(replaced.result().itineraries().get(0)).distanceMeters()).isEqualTo(800.0);
    }

    // ── 기준 7, 1 ───────────────────────────────────────────────────────────

    @Test
    @DisplayName("기준 1: 플래그 꺼짐이면 포트 호출 0, 결과 그대로, 지표 없음")
    void disabledCallsNothing() {
        RoutingResult r = result(busThenWalk("1:S1", STOP_LAT, STOP_LON, T0, 1034, 820));
        Applied a = new DestinationAccessService(entrances, walks, props, registry, Clock.systemUTC())
                .apply(r, request(SCHOOL, "교육,학문>중학교"), null);
        assertThat(a.result()).isSameAs(r);
        assertThat(a.outcome()).isNull();
        assertThat(lookups.get()).isZero();
        assertThat(walkCalls).isEmpty();
        assertThat(registry.find(DestinationAccessService.METRIC).counters()).isEmpty();
    }

    @Test
    @DisplayName("endAddress 없음, 지번 주소 → DB, OTP 호출 0 (SKIPPED_NO_ADDRESS)")
    void noAddress() {
        RoutingResult r = result(busThenWalk("1:S1", STOP_LAT, STOP_LON, T0, 1034, 820));
        assertThat(service().apply(r, request(null, null), null).outcome()).isEqualTo(Result.SKIPPED_NO_ADDRESS);
        assertThat(service().apply(r, request("구로동 123-4", null), null).outcome()).isEqualTo(Result.SKIPPED_NO_ADDRESS);
        assertThat(lookups.get()).isZero();
        assertThat(walkCalls).isEmpty();
        assertThat(count(Result.SKIPPED_NO_ADDRESS)).isEqualTo(2);
    }

    @Test
    @DisplayName("역 스냅 도착(destinationStationSnapped), 역 구역 이름 보정, 역 분류 → 호출 0 (SKIPPED)")
    void stationsSkipped() {
        RoutingItinerary it = busThenWalk("1:S1", STOP_LAT, STOP_LON, T0, 1034, 820);
        assertThat(service().apply(result(true, it), request(SCHOOL, null), null).outcome()).isEqualTo(Result.SKIPPED);
        assertThat(service().apply(result(it), request("서울 구로구 경인로 지하 1", "교통,수송>지하철,전철"), null).outcome())
                .isEqualTo(Result.SKIPPED);
        SearchPointSnapService.SnapPair area = new SearchPointSnapService.SnapPair(
                new SearchPointSnapService.SnapDecision(37.49, 126.858, "개봉역", SearchPointSnapService.Result.DISABLED, 0),
                new SearchPointSnapService.SnapDecision(DEST_LAT, DEST_LON, "개봉", SearchPointSnapService.Result.STATION_AREA, 0));
        assertThat(service().apply(result(it), request(SCHOOL, null), area).outcome()).isEqualTo(Result.SKIPPED);
        assertThat(lookups.get()).isZero();
        assertThat(walkCalls).isEmpty();
    }

    @Test
    @DisplayName("마지막 구간 90m → 그대로(SKIPPED), 마지막 구간이 버스면 그대로")
    void shortOrNonWalkLegSkipped() {
        Applied a = service().apply(result(busThenWalk("1:S1", STOP_LAT, STOP_LON, T0, 90, 70)),
                request(SCHOOL, null), null);
        assertThat(a.outcome()).isEqualTo(Result.SKIPPED);
        RoutingItinerary busOnly = new RoutingItinerary(T0, 600, 0, 0, 0, false, List.of(), Fare.unknown(),
                List.of(bus("1:S1", STOP_LAT, STOP_LON, T0)), 1);
        assertThat(service().apply(result(busOnly), request(SCHOOL, null), null).outcome()).isEqualTo(Result.SKIPPED);
        assertThat(lookups.get()).isZero();
        assertThat(walkCalls).isEmpty();
    }

    @Test
    @DisplayName("주출입구가 요청 좌표에서 450m → NO_ENTRANCE, 10m → NEAR. 둘 다 도보 질의 0")
    void entranceTooFarOrNear() {
        RoutingResult r = result(busThenWalk("1:S1", STOP_LAT, STOP_LON, T0, 1034, 820));
        entranceLat = DEST_LAT + 450 / 111_320.0;
        entranceLon = DEST_LON;
        assertThat(service().apply(r, request(SCHOOL, null), null).outcome()).isEqualTo(Result.NO_ENTRANCE);
        entranceLat = DEST_LAT + 10 / 111_320.0;
        assertThat(service().apply(r, request(SCHOOL, null), null).outcome()).isEqualTo(Result.NEAR);
        assertThat(walkCalls).isEmpty();
    }

    @Test
    @DisplayName("기한 300ms 초과 → 원래 결과와 같은 구간, 지표 TIMEOUT 1")
    void timeoutKeepsOriginal() {
        walkSleepMs = 600;
        RoutingResult r = result(busThenWalk("1:S1", STOP_LAT, STOP_LON, T0, 1034, 820));
        long start = System.nanoTime();
        Applied a = service().apply(r, request(SCHOOL, null), null);
        long tookMs = (System.nanoTime() - start) / 1_000_000;

        assertThat(a.outcome()).isEqualTo(Result.TIMEOUT);
        assertThat(a.anyReplaced()).isFalse();
        assertThat(a.result().itineraries()).isEqualTo(r.itineraries());
        assertThat(count(Result.TIMEOUT)).isEqualTo(1);
        assertThat(tookMs).isLessThan(550);
    }

    @Test
    @DisplayName("일정 10개가 하차 정류장 2곳 → OTP 도보 질의 2회")
    void oneWalkPerStart() {
        List<RoutingItinerary> its = new ArrayList<>();
        for (int i = 0; i < 10; i++) {
            its.add(i % 2 == 0
                    ? busThenWalk("1:S1", STOP_LAT, STOP_LON, T0.plusSeconds(60L * i), 1034, 820)
                    : busThenWalk("1:S2", STOP_LAT + 0.002, STOP_LON, T0.plusSeconds(60L * i), 900, 700));
        }
        Applied a = service().apply(result(its.toArray(RoutingItinerary[]::new)), request(SCHOOL, null), null);

        assertThat(walkCalls).hasSize(2);
        assertThat(lookups.get()).isEqualTo(1);
        assertThat(a.result().itineraries()).allSatisfy(it -> assertThat(lastLeg(it).distanceMeters()).isEqualTo(764.0));
    }

    @Test
    @DisplayName("같은 A 를 쓰는 일정 2개(08:10, 08:25): 각자 boardAt 유지, alightAt = boardAt + 도보 시간, 질의 시각 = 08:10")
    void sharedStartKeepsEachBoardAt() {
        Instant b1 = Instant.parse("2026-12-21T23:10:00Z");
        Instant b2 = Instant.parse("2026-12-21T23:25:00Z");
        walkSeconds = 600;
        Applied a = service().apply(result(
                        busThenWalk("1:S1", STOP_LAT, STOP_LON, b2, 1034, 820),
                        busThenWalk("1:S1", STOP_LAT, STOP_LON, b1, 1034, 820)),
                request(SCHOOL, null), null);

        assertThat(walkCalls).hasSize(1);
        assertThat(walkWhens).containsExactly(b1);
        RoutingLeg first = lastLeg(a.result().itineraries().get(0));
        RoutingLeg second = lastLeg(a.result().itineraries().get(1));
        assertThat(first.boardAt()).isEqualTo(b2);
        assertThat(first.alightAt()).isEqualTo(b2.plusSeconds(600));
        assertThat(second.boardAt()).isEqualTo(b1);
        assertThat(second.alightAt()).isEqualTo(b1.plusSeconds(600));
    }

    @Test
    @DisplayName("도보만 일정은 경로선 첫 점에서 좌표로 묻는다")
    void walkOnlyStartsAtLineStart() {
        RoutingLeg only = walk(1034, 820, T0, List.of(new CoordPoint(126.8585, 37.4925),
                new CoordPoint(DEST_LON + 0.001, DEST_LAT + 0.001)));
        RoutingItinerary it = new RoutingItinerary(T0.plusSeconds(820), 0, 0, 820, 0, false, List.of(), Fare.unknown(),
                List.of(only), 900);
        Applied a = service().apply(result(it), request(SCHOOL, null), null);

        assertThat(a.outcome()).isEqualTo(Result.REPLACED);
        assertThat(walkCalls.get(0)[0]).isEqualTo(37.4925, org.assertj.core.data.Offset.offset(1e-5));
        assertThat(walkStopIds).containsExactly("null");
        assertThat(a.result().itineraries().get(0).walkSeconds()).isEqualTo(600);
    }

    @Test
    @DisplayName("DB 오류 → ERROR, 결과 그대로")
    void lookupErrorFailsOpen() {
        props.setEnabled(true);
        EntranceLookupPort broken = (a, lat, lon, t) -> {
            throw new IllegalStateException("db down");
        };
        RoutingResult r = result(busThenWalk("1:S1", STOP_LAT, STOP_LON, T0, 1034, 820));
        Applied a = new DestinationAccessService(broken, walks, props, registry, Clock.systemUTC())
                .apply(r, request(SCHOOL, null), null);
        assertThat(a.outcome()).isEqualTo(Result.ERROR);
        assertThat(a.result()).isSameAs(r);
    }

    // ── 인코더(EncodedPolyline.decode 의 역, precision 5) ──────────────────────

    static String encode(List<CoordPoint> points) {
        StringBuilder sb = new StringBuilder();
        long lastLat = 0, lastLon = 0;
        for (CoordPoint p : points) {
            long lat = Math.round(p.y() * 1e5);
            long lon = Math.round(p.x() * 1e5);
            put(sb, lat - lastLat);
            put(sb, lon - lastLon);
            lastLat = lat;
            lastLon = lon;
        }
        return sb.toString();
    }

    private static void put(StringBuilder sb, long v) {
        long s = v < 0 ? ~(v << 1) : v << 1;
        while (s >= 0x20) {
            sb.append((char) ((0x20 | (s & 0x1f)) + 63));
            s >>= 5;
        }
        sb.append((char) (s + 63));
    }
}
