package watoo.grd.nextroute.application.route.service;

import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import watoo.grd.nextroute.application.route.config.OtpRoutingProperties;
import watoo.grd.nextroute.application.route.config.RouteSearchDeadlineProperties;
import watoo.grd.nextroute.application.route.config.RoutingProviderProperties;
import watoo.grd.nextroute.application.route.config.SearchPointSnapProperties;
import watoo.grd.nextroute.application.route.dto.RouteSearchRequest;
import watoo.grd.nextroute.application.route.dto.RouteSearchResult;
import watoo.grd.nextroute.application.route.observability.RouteSearchMetrics;
import watoo.grd.nextroute.application.route.port.out.OdSayApiPort;
import watoo.grd.nextroute.application.route.port.out.SearchPointSnapPort;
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

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.BDDMockito.given;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.spy;
import static org.mockito.Mockito.verify;

/** 검색 좌표 보정 배선: OTP 에는 옮긴 좌표, 화면 도보 끝점에는 원래 요청 좌표(PLAN 합격 기준 8). */
class RouteSearchServicePointSnapTest {

    private static final double MOVED_LAT = 37.5583228, MOVED_LON = 126.8037178;

    private final List<RoutingQuery> asked = new ArrayList<>();
    private final RoutingPort otp = new RoutingPort() {
        @Override public RoutingOutcome search(RoutingQuery q, RoutingDeadline d) {
            asked.add(q);
            return busItinerary();
        }
        @Override public RoutingProvider provider() { return RoutingProvider.OTP; }
    };

    private final OtpConcurrencyGate grantingGate = new OtpConcurrencyGate() {
        @Override public Optional<OtpPermit> tryAcquire(RoutingDeadline d, String role) {
            return Optional.of(new OtpPermit("t"));
        }
        @Override public void release(OtpPermit permit) { }
    };

    /** 출발만 옮기는 포트. */
    private final SearchPointSnapPort port = new SearchPointSnapPort() {
        @Override public boolean hasSource() { return true; }
        @Override public Optional<String> stationAreaNameAt(double lat, double lon, Duration t) {
            return lat == 37.5547 ? Optional.of("서울") : Optional.empty();
        }
        @Override public WalkableSnap snapToWalkable(double lat, double lon, int r, Duration t) {
            if (lat == 37.55870) {
                return new WalkableSnap(WalkableKind.MOVED, new SnappedPoint(MOVED_LAT, MOVED_LON, 856228578L, "footway", 83.5));
            }
            return WalkableSnap.of(WalkableKind.NEAREST_GOOD);
        }
    };

    private RouteSearchService service(SearchPointSnapService snap, WalkCoordResolver walk) {
        RoutingProviderProperties props = new RoutingProviderProperties();
        props.setDefaultProvider(RoutingProvider.OTP);
        props.setOtpEnabled(true);
        TransferArrivalEnricher enricher = mock(TransferArrivalEnricher.class);
        given(enricher.enrich(any(), any(), any())).willAnswer(call -> call.getArgument(0));
        OdSayApiPort odsay = (sx, sy, ex, ey, t) -> { throw new AssertionError("ODsay 호출 금지"); };
        return new RouteSearchService(
                odsay, mock(watoo.grd.nextroute.application.route.port.out.TmapPedestrianPort.class),
                mock(WalkSegmentEnricher.class), enricher,
                new RouteSearchMetrics(new SimpleMeterRegistry()), new RouteSearchDeadlineProperties(),
                new RoutingProviderSelector(props, List.of(otp)),
                new LegacyRouteResponseMapper(mock(watoo.grd.nextroute.application.route.mapping.OtpSeoulIdentityResolver.class)),
                new DepartureTimeResolver(Clock.systemDefaultZone()), grantingGate, Clock.systemDefaultZone(),
                new OtpRoutingProperties(), walk,
                new watoo.grd.nextroute.application.route.routing.ExpressFilterPolicy(
                        watoo.grd.nextroute.application.subway.service.SubwayExpressRouteFixtures.railServiceClassifier()),
                snap);
    }

    private static RoutingResult busItinerary() {
        RoutingLeg bus = new RoutingLeg(RoutingMode.BUS, "BUS", "1", "1:A1", "1:R", "143",
                "1:T", null, Instant.now(), Instant.now(), 600,
                List.of(new StopOccurrence("1:S1", null, null, 0, 126.98, 37.55, "정류장1")),
                List.of(), LegGeometry.missing("x"),
                Enrichment.staticOnly(RealtimeCoverage.STATIC_SCHEDULE), Set.of());
        RoutingItinerary it = new RoutingItinerary(Instant.now(), 600, 0, 0, 0, false,
                List.of(), Fare.unknown(), List.of(bus));
        return new RoutingResult(RoutingProvider.OTP, "v", "202503", "g1",
                null, null, Instant.now(), List.of(), List.of(it));
    }

    private static final RouteSearchRequest GIMPO = new RouteSearchRequest(126.80290, 37.55870, 127.02760, 37.49790,
            "김포공항", "강남역");

    @Test
    @DisplayName("MOVED: 모든 OTP 질의는 옮긴 출발 좌표, fillWalkEndpoints 에는 원래 요청 좌표와 이름")
    void movedPointGoesToOtpOnly() {
        SearchPointSnapProperties props = new SearchPointSnapProperties();
        props.setEnabled(true);
        WalkCoordResolver walk = spy(new WalkCoordResolver());
        RouteSearchResult r = service(new SearchPointSnapService(port, props, new SimpleMeterRegistry()), walk).search(GIMPO);

        assertThat(r.paths()).isNotEmpty();
        assertThat(asked).isNotEmpty().allSatisfy(q -> {
            assertThat(q.originLat()).isEqualTo(MOVED_LAT);
            assertThat(q.originLon()).isEqualTo(MOVED_LON);
            assertThat(q.originName()).isEqualTo("김포공항");
            assertThat(q.destLat()).isEqualTo(37.49790);
            assertThat(q.destLon()).isEqualTo(127.02760);
        });
        verify(walk).fillWalkEndpoints(any(), eq(126.80290), eq(37.55870), eq("김포공항"),
                eq(127.02760), eq(37.49790), eq("강남역"));
    }

    @Test
    @DisplayName("C: 이름 없는 서울역 도착 → OTP 질의 destName='서울'(기존 역 스냅이 VSA 로 붙인다), 좌표와 화면 이름은 원래 값")
    void stationAreaNameGoesToOtpOnly() {
        SearchPointSnapProperties props = new SearchPointSnapProperties();
        props.setStationAreaEnabled(true);
        WalkCoordResolver walk = spy(new WalkCoordResolver());
        service(new SearchPointSnapService(port, props, new SimpleMeterRegistry()), walk)
                .search(new RouteSearchRequest(127.08530, 36.99070, 126.9707, 37.5547, "평택역", null));
        assertThat(asked).isNotEmpty().allSatisfy(q -> {
            assertThat(q.destName()).isEqualTo("서울");
            assertThat(q.destLat()).isEqualTo(37.5547);
            assertThat(q.destLon()).isEqualTo(126.9707);
            assertThat(q.originName()).isEqualTo("평택역");
        });
        verify(walk).fillWalkEndpoints(any(), eq(127.08530), eq(36.99070), eq("평택역"),
                eq(126.9707), eq(37.5547), eq(null));
    }

    @Test
    @DisplayName("플래그 끔: OTP 질의는 요청 좌표 그대로(옛 동작)")
    void disabledKeepsRequest() {
        service(SearchPointSnapService.disabled(), new WalkCoordResolver()).search(GIMPO);
        assertThat(asked).isNotEmpty().allSatisfy(q -> {
            assertThat(q.originLat()).isEqualTo(37.55870);
            assertThat(q.originLon()).isEqualTo(126.80290);
        });
    }
}
