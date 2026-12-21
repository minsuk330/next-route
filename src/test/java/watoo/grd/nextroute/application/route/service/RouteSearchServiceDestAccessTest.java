package watoo.grd.nextroute.application.route.service;

import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import watoo.grd.nextroute.application.route.config.DestinationAccessProperties;
import watoo.grd.nextroute.application.route.config.OtpRoutingProperties;
import watoo.grd.nextroute.application.route.config.RouteSearchDeadlineProperties;
import watoo.grd.nextroute.application.route.config.RoutingProviderProperties;
import watoo.grd.nextroute.application.route.dto.CoordPoint;
import watoo.grd.nextroute.application.route.dto.RouteSearchRequest;
import watoo.grd.nextroute.application.route.dto.RouteSearchResult;
import watoo.grd.nextroute.application.route.dto.SubPathResult;
import watoo.grd.nextroute.application.route.observability.RouteSearchMetrics;
import watoo.grd.nextroute.application.route.port.out.EntranceLookupPort;
import watoo.grd.nextroute.application.route.port.out.OdSayApiPort;
import watoo.grd.nextroute.application.route.routing.Enrichment;
import watoo.grd.nextroute.application.route.routing.Fare;
import watoo.grd.nextroute.application.route.routing.LegGeometry;
import watoo.grd.nextroute.application.route.routing.OtpConcurrencyGate;
import watoo.grd.nextroute.application.route.routing.OtpPermit;
import watoo.grd.nextroute.application.route.routing.RealtimeCoverage;
import watoo.grd.nextroute.application.route.routing.RoutingDeadline;
import watoo.grd.nextroute.application.route.routing.RoutingItinerary;
import watoo.grd.nextroute.application.route.routing.RoutingLeg;
import watoo.grd.nextroute.application.route.routing.RoutingMode;
import watoo.grd.nextroute.application.route.routing.RoutingOutcome;
import watoo.grd.nextroute.application.route.routing.RoutingPort;
import watoo.grd.nextroute.application.route.routing.RoutingProvider;
import watoo.grd.nextroute.application.route.routing.RoutingProviderSelector;
import watoo.grd.nextroute.application.route.routing.RoutingQuery;
import watoo.grd.nextroute.application.route.routing.RoutingResult;
import watoo.grd.nextroute.application.route.routing.StopOccurrence;
import watoo.grd.nextroute.application.route.routing.WalkLegPort;

import java.time.Clock;
import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.spy;
import static org.mockito.Mockito.verify;

/** 도착 출입구 배선(dest-access-point PLAN 합격 기준 7 끝 두 줄): RouteSearchService 를 거친다. */
class RouteSearchServiceDestAccessTest {

    private static final double E_LAT = 37.497587, E_LON = 126.853919;
    private static final double DEST_LAT = 37.4985, DEST_LON = 126.8551;
    private static final double STOP_LAT = 37.4940, STOP_LON = 126.8580;

    private boolean stationSnapped;
    private final AtomicInteger otpCalls = new AtomicInteger();
    private final AtomicInteger lookups = new AtomicInteger();
    private final AtomicInteger walkCalls = new AtomicInteger();

    private final RoutingPort otp = new RoutingPort() {
        @Override public RoutingOutcome search(RoutingQuery q, RoutingDeadline d) {
            otpCalls.incrementAndGet();
            return busThenWalk().withDestinationStationSnapped(stationSnapped);
        }
        @Override public RoutingProvider provider() { return RoutingProvider.OTP; }
    };

    private final OtpConcurrencyGate gate = new OtpConcurrencyGate() {
        @Override public Optional<OtpPermit> tryAcquire(RoutingDeadline d, String role) {
            return Optional.of(new OtpPermit("t"));
        }
        @Override public void release(OtpPermit permit) { }
    };

    private final EntranceLookupPort entrances = (a, lat, lon, t) -> {
        lookups.incrementAndGet();
        return Optional.of(new EntranceLookupPort.Entrance(E_LAT, E_LON, "경인중학교", true));
    };

    private final WalkLegPort walks = (fLat, fLon, stopId, tLat, tLon, when, deadline) -> {
        walkCalls.incrementAndGet();
        return Optional.of(DestinationAccessServiceTest.walk(764, 600, when,
                List.of(new CoordPoint(fLon, fLat), new CoordPoint(tLon, tLat))));
    };

    private RoutingResult busThenWalk() {
        Instant t = Instant.now().plusSeconds(3600);
        RoutingLeg bus = new RoutingLeg(RoutingMode.BUS, "BUS", "1", "1:A1", "1:R", "6513", "1:T", null,
                t.minusSeconds(600), t, 600,
                List.of(new StopOccurrence("1:B", null, null, 0, 126.86, 37.49, "탄 곳"),
                        new StopOccurrence("1:S1", null, null, 1, STOP_LON, STOP_LAT, "내린 곳")),
                List.of(), LegGeometry.missing("x"), Enrichment.staticOnly(RealtimeCoverage.STATIC_SCHEDULE), Set.of());
        RoutingLeg walk = DestinationAccessServiceTest.walk(1034, 820, t,
                List.of(new CoordPoint(STOP_LON, STOP_LAT), new CoordPoint(DEST_LON + 0.001, DEST_LAT + 0.001)));
        RoutingItinerary it = new RoutingItinerary(t.plusSeconds(820), 600, 0, 820, 0, false, List.of(), Fare.unknown(),
                List.of(bus, walk), 1000);
        return new RoutingResult(RoutingProvider.OTP, "v", "202503", "g1", null, null, Instant.now(), List.of(),
                List.of(it));
    }

    private RouteSearchService service(SearchPointSnapService snap, boolean enabled) {
        RoutingProviderProperties props = new RoutingProviderProperties();
        props.setDefaultProvider(RoutingProvider.OTP);
        props.setOtpEnabled(true);
        TransferArrivalEnricher enricher = mock(TransferArrivalEnricher.class);
        given(enricher.enrich(any(), any(), any())).willAnswer(call -> call.getArgument(0));
        OdSayApiPort odsay = (sx, sy, ex, ey, t) -> { throw new AssertionError("ODsay 호출 금지"); };
        DestinationAccessProperties dp = new DestinationAccessProperties();
        dp.setEnabled(enabled);
        return new RouteSearchService(
                odsay, mock(watoo.grd.nextroute.application.route.port.out.TmapPedestrianPort.class),
                mock(WalkSegmentEnricher.class), enricher,
                new RouteSearchMetrics(new SimpleMeterRegistry()), new RouteSearchDeadlineProperties(),
                new RoutingProviderSelector(props, List.of(otp)),
                new LegacyRouteResponseMapper(mock(watoo.grd.nextroute.application.route.mapping.OtpSeoulIdentityResolver.class)),
                new DepartureTimeResolver(Clock.systemDefaultZone()), gate, Clock.systemDefaultZone(),
                new OtpRoutingProperties(), new WalkCoordResolver(),
                new watoo.grd.nextroute.application.route.routing.ExpressFilterPolicy(
                        watoo.grd.nextroute.application.subway.service.SubwayExpressRouteFixtures.railServiceClassifier()),
                snap,
                new DestinationAccessService(entrances, walks, dp, new SimpleMeterRegistry(), Clock.systemUTC()));
    }

    private static final RouteSearchRequest SCHOOL = new RouteSearchRequest(126.8580, 37.4900, DEST_LON, DEST_LAT,
            "개봉역", "경인중학교", null, null, "서울특별시 구로구 경인로 301", "교육,학문>중학교");

    private static SubPathResult lastSub(RouteSearchResult r) {
        List<SubPathResult> subs = r.paths().get(0).subPaths();
        return subs.get(subs.size() - 1);
    }

    @Test
    @DisplayName("켬 + 주소: 마지막 도보가 주출입구까지로 바뀌고, 화면 끝 좌표, 이름은 요청 값, recordVerification(skipDestination=true)")
    void replacedThroughService() {
        SearchPointSnapService snap = spy(SearchPointSnapService.disabled());
        RouteSearchResult r = service(snap, true).search(SCHOOL);

        SubPathResult walk = lastSub(r);
        assertThat(walk.distance()).isEqualTo(764.0);
        assertThat(walk.endX()).isEqualTo(DEST_LON);
        assertThat(walk.endY()).isEqualTo(DEST_LAT);
        assertThat(walk.endName()).isEqualTo("경인중학교");
        CoordPoint end = walk.polyline().get(walk.polyline().size() - 1);
        assertThat(end.y()).isEqualTo(E_LAT, org.assertj.core.data.Offset.offset(1e-5));
        assertThat(r.paths().get(0).info().totalWalk()).isEqualTo(764);
        verify(snap).recordVerification(any(), any(), eq(true));
    }

    @Test
    @DisplayName("OTP 가 도착 역 스냅 결과를 주면 보충 검색(withItineraries)을 거쳐도 주출입구 DB, 도보 질의 0")
    void stationSnappedSurvivesSupplementarySearches() {
        stationSnapped = true;
        SearchPointSnapService snap = spy(SearchPointSnapService.disabled());
        RouteSearchResult r = service(snap, true).search(SCHOOL);

        assertThat(otpCalls.get()).isGreaterThan(0);
        assertThat(lookups.get()).isZero();
        assertThat(walkCalls.get()).isZero();
        assertThat(lastSub(r).distance()).isEqualTo(1034.0);
        verify(snap).recordVerification(any(), any(), eq(false));
    }

    @Test
    @DisplayName("플래그 끔: 주소가 와도 포트 호출 0, 도보 1,034m 그대로(기준 1)")
    void disabledKeepsOriginal() {
        RouteSearchResult r = service(SearchPointSnapService.disabled(), false).search(SCHOOL);
        assertThat(lookups.get()).isZero();
        assertThat(walkCalls.get()).isZero();
        assertThat(lastSub(r).distance()).isEqualTo(1034.0);
    }
}
