package watoo.grd.nextroute.application.route.mapping;

import watoo.grd.nextroute.testsupport.InMemoryRegionalBusRouteStopStore;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import watoo.grd.nextroute.application.route.routing.RoutingLeg;
import watoo.grd.nextroute.application.route.routing.RoutingMode;
import watoo.grd.nextroute.application.route.routing.StopOccurrence;
import watoo.grd.nextroute.domain.bus.repository.BusRouteRepository;
import watoo.grd.nextroute.domain.bus.repository.BusStopRepository;
import watoo.grd.nextroute.domain.subway.repository.NearbySubwayStationProjection;
import watoo.grd.nextroute.domain.subway.repository.SubwayStationRepository;

import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyDouble;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * 방법 B(실시간 규칙 resolver) 계약 테스트. OTP GTFS id/좌표 → 서울 provider id.
 * 스코프: 서울 버스(BS_TAGO_SEB) + 지하철 1~9호선만. 그 밖은 empty(STATIC).
 */
class OtpSeoulIdentityResolverTest {

    private final BusStopRepository busStopRepo = mock(BusStopRepository.class);
    private final BusRouteRepository busRouteRepo = mock(BusRouteRepository.class);
    private final SubwayStationRepository subwayRepo = mock(SubwayStationRepository.class);
    private final OtpSeoulIdentityResolver resolver =
            new OtpSeoulIdentityResolver(busStopRepo, busRouteRepo, subwayRepo,
                    InMemoryRegionalBusRouteStopStore.prefixTableOnlyLookup());

    // 익명 구현체(mockito 중첩 스터빙 회피). 미사용 accessor 는 null.
    private NearbySubwayStationProjection nearby(String statnId, String lineId, double dist) {
        return new NearbySubwayStationProjection() {
            public String getStationId() { return statnId; }
            public String getStationName() { return null; }
            public String getLineId() { return lineId; }
            public String getLineName() { return null; }
            public Double getLatitude() { return null; }
            public Double getLongitude() { return null; }
            public Double getDistMeters() { return dist; }
        };
    }

    @Test
    @DisplayName("버스: SEB prefix strip → stop_id/route_id, DB 존재 → 매핑")
    void busResolved() {
        when(busStopRepo.existsByStopId("101000041")).thenReturn(true);
        when(busRouteRepo.existsByRouteId("100100022")).thenReturn(true);

        Optional<SeoulBusIdentity> r = resolver.resolveBus(
                "1:BS_TAGO_SEB101000041", "1:BR_TAGO_SEB100100022", "143");

        assertThat(r).isPresent();
        assertThat(r.get().stopId()).isEqualTo("101000041");
        assertThat(r.get().routeId()).isEqualTo("100100022");
        assertThat(r.get().routeName()).isEqualTo("143");
    }

    @Test
    @DisplayName("버스: SEB 형식이나 stop DB 미존재 → empty(phantom 매핑 금지)")
    void busStopNotInDb() {
        when(busStopRepo.existsByStopId("999999999")).thenReturn(false);
        Optional<SeoulBusIdentity> r = resolver.resolveBus(
                "1:BS_TAGO_SEB999999999", "1:BR_TAGO_SEB100100022", "143");
        assertThat(r).isEmpty();
    }

    @Test
    @DisplayName("버스: 경기(GGB)·인천(ICB) prefix → empty(스코프 밖=STATIC)")
    void busOutOfScopePrefix() {
        assertThat(resolver.resolveBus("1:BS_TAGO_GGB210000001", "1:BR_TAGO_GGB210000001", "1000"))
                .isEmpty();
        assertThat(resolver.resolveBus("1:BS_TAGO_ICB160000001", "1:BR_TAGO_ICB160000001", "3")).isEmpty();
    }

    @Test
    @DisplayName("경기 버스: GGB prefix strip → GBIS stationId/routeId, DB 조회 없음(5600 잠실 실측값)")
    void gyeonggiBusResolved() {
        Optional<GyeonggiBusIdentity> r = resolver.resolveGyeonggiBus(
                "1:BS_TAGO_GGB123000001", "1:BR_TAGO_GGB228000184", "5600");

        assertThat(r).contains(new GyeonggiBusIdentity("123000001", "228000184", "5600"));
        org.mockito.Mockito.verifyNoInteractions(busStopRepo, busRouteRepo);
    }

    @Test
    @DisplayName("경기 마을버스: 노선이 1:BR_3100_<9자리> 로 와도 GBIS routeId 로 해석(고양 15번 실측값)")
    void gyeonggiVillageBusResolved() {
        assertThat(resolver.resolveGyeonggiBus("1:BS_TAGO_GGB228003392", "1:BR_3100_241419002", "15"))
                .contains(new GyeonggiBusIdentity("228003392", "241419002", "15"));
        // 다른 기관 코드(예 3657 광주 농어촌)는 경기로 보지 않는다
        assertThat(resolver.resolveGyeonggiBus("1:BS_TAGO_GGB228003392", "1:BR_3657_0601", "318")).isEmpty();
        assertThat(resolver.resolveGyeonggiBus("1:BS_TAGO_GGB228003392", "1:BR_3656_333000192", "율포71-1")).isEmpty();
    }

    @Test
    @DisplayName("경기 버스: 방향 분할 노선 _U/_D 접미사는 떼고 9자리만")
    void gyeonggiBusDirectionSuffix() {
        assertThat(resolver.resolveGyeonggiBus("1:BS_TAGO_GGB123000001", "1:BR_TAGO_GGB241000830_U", "1801"))
                .map(GyeonggiBusIdentity::routeId).contains("241000830");
        assertThat(resolver.resolveGyeonggiBus("1:BS_TAGO_GGB123000001", "1:BR_TAGO_GGB241000820_D", "8147"))
                .map(GyeonggiBusIdentity::routeId).contains("241000820");
    }

    @Test
    @DisplayName("TAGO 버스: 접두사 포함 id + 도시코드(부산 186 영도대교 실측값), DB 조회 없음")
    void tagoBusResolved() {
        Optional<TagoBusIdentity> r = resolver.resolveTagoBus(
                "1:BS_TAGO_BSB167850202", "1:BR_TAGO_BSB5200186000", "186");

        assertThat(r).contains(new TagoBusIdentity("21", "BSB167850202", "BSB5200186000", "186"));
        org.mockito.Mockito.verifyNoInteractions(busStopRepo, busRouteRepo);
    }

    @Test
    @DisplayName("TAGO 버스: 하이픈 노선 id(구미 171-1)는 그대로, _U/_D 접미사만 뗀다")
    void tagoBusRouteIdForms() {
        assertThat(resolver.resolveTagoBus("1:BS_TAGO_GMB119", "1:BR_TAGO_GMB171-110", "171-1"))
                .contains(new TagoBusIdentity("37050", "GMB119", "GMB171-110", "171-1"));
        assertThat(resolver.resolveTagoBus("1:BS_TAGO_ICB164000395", "1:BR_TAGO_ICB161000022_U", "?"))
                .map(TagoBusIdentity::routeId).contains("ICB161000022");
    }

    @Test
    @DisplayName("TAGO 버스: 서울·경기·표 밖 접두사·정류장/노선 접두사 불일치·null 은 empty")
    void tagoBusOutOfScope() {
        assertThat(resolver.resolveTagoBus("1:BS_TAGO_SEB123000001", "1:BR_TAGO_SEB100100209", "2412")).isEmpty();
        assertThat(resolver.resolveTagoBus("1:BS_TAGO_GGB123000001", "1:BR_TAGO_GGB228000184", "5600")).isEmpty();
        assertThat(resolver.resolveTagoBus("1:BS_TAGO_TSB309000122", "1:BR_TAGO_TSB309000001", "농어촌")).isEmpty();
        assertThat(resolver.resolveTagoBus("1:BS_TAGO_BEB275000704", "1:BR_TAGO_BEB275000044", "531")).isEmpty();
        assertThat(resolver.resolveTagoBus("1:BS_TAGO_BSB167850202", "1:BR_TAGO_DGB3000320000", "320")).isEmpty();
        assertThat(resolver.resolveTagoBus(null, "1:BR_TAGO_BSB5200186000", "186")).isEmpty();
    }

    @Test
    @DisplayName("경기 버스: SEB·ICB·형식 불일치·null 은 empty")
    void gyeonggiBusOtherPrefixes() {
        assertThat(resolver.resolveGyeonggiBus("1:BS_TAGO_SEB123000001", "1:BR_TAGO_SEB100100209", "2412")).isEmpty();
        assertThat(resolver.resolveGyeonggiBus("1:BS_TAGO_ICB160000001", "1:BR_TAGO_ICB160000001", "3")).isEmpty();
        assertThat(resolver.resolveGyeonggiBus("1:BS_TAGO_GGB123000001", "1:BR_TAGO_SEB100100209", "2412")).isEmpty();
        assertThat(resolver.resolveGyeonggiBus("1:BS_TAGO_GGB12300000", "1:BR_TAGO_GGB228000184", "5600")).isEmpty();
        assertThat(resolver.resolveGyeonggiBus(null, "1:BR_TAGO_GGB228000184", "5600")).isEmpty();
    }

    @Test
    @DisplayName("지하철: 서울4호선 + 좌표 → 해당 라인(1004) 최근접 statn_id")
    void subwayResolved() {
        when(subwayRepo.findNearby(anyDouble(), anyDouble(), anyDouble(), anyInt()))
                .thenReturn(List.of(
                        nearby("1002000205", "1002", 4.0),   // 다른 라인(2호선), 더 가깝지만 라인 불일치
                        nearby("1004000427", "1004", 6.0)));  // 4호선 = 목표

        Optional<SeoulSubwayIdentity> r = resolver.resolveSubway("서울4호선", 37.544618, 126.972135);

        assertThat(r).isPresent();
        assertThat(r.get().stationId()).isEqualTo("1004000427");
        assertThat(r.get().lineId()).isEqualTo("1004");
    }

    @Test
    @DisplayName("지하철: 호선번호 1~9 아님(경의중앙/신분당) → empty(스코프 밖)")
    void subwayOutOfScopeLine() {
        assertThat(resolver.resolveSubway("수도권경의·중앙선", 37.5, 127.0)).isEmpty();
        assertThat(resolver.resolveSubway("신분당선", 37.5, 127.0)).isEmpty();
    }

    @Test
    @DisplayName("지하철: 반경 내 목표 라인 후보 없음 → empty(STATIC)")
    void subwayNoLineMatchInRadius() {
        when(subwayRepo.findNearby(anyDouble(), anyDouble(), anyDouble(), anyInt()))
                .thenReturn(List.of(nearby("1002000205", "1002", 4.0)));
        assertThat(resolver.resolveSubway("서울4호선", 37.544618, 126.972135)).isEmpty();
    }

    @Test
    @DisplayName("dispatch: WALK/미지원 leg → empty")
    void dispatchNonTransit() {
        RoutingLeg walk = new RoutingLeg(RoutingMode.WALK, null, "1", null, null, null, null, null,
                null, null, 0, List.of(), List.of(), null, null, null);
        StopOccurrence stop = new StopOccurrence("x", null, null, 0, 127.0, 37.5, "x");
        assertThat(resolver.resolve(walk, stop)).isEmpty();
    }

    @Test
    @DisplayName("dispatch: BUS leg → SeoulBusIdentity")
    void dispatchBus() {
        when(busStopRepo.existsByStopId("101000041")).thenReturn(true);
        when(busRouteRepo.existsByRouteId("100100022")).thenReturn(true);
        StopOccurrence boarding = new StopOccurrence("1:BS_TAGO_SEB101000041", null, null, 0, 127.0, 37.5, "s");
        RoutingLeg bus = new RoutingLeg(RoutingMode.BUS, null, "1", "A1",
                "1:BR_TAGO_SEB100100022", "143", "trip", null, null, null, 0,
                List.of(boarding), List.of(), null, null, null);
        assertThat(resolver.resolve(bus, boarding))
                .get().isInstanceOf(SeoulBusIdentity.class);
    }

    @Test
    @DisplayName("dispatch: SUBWAY leg → SeoulSubwayIdentity(좌표+호선)")
    void dispatchSubway() {
        when(subwayRepo.findNearby(anyDouble(), anyDouble(), anyDouble(), anyInt()))
                .thenReturn(List.of(nearby("1004000427", "1004", 3.0)));
        StopOccurrence boarding = new StopOccurrence("1:RS_ACC1_S-1-0427", null, null, 0, 126.972135, 37.544618, "s");
        RoutingLeg sub = new RoutingLeg(RoutingMode.SUBWAY, null, "1", "A1",
                "1:RR_ACC1_S-1-04-1D", "서울4호선", "trip", null, null, null, 0,
                List.of(boarding), List.of(), null, null, null);
        assertThat(resolver.resolve(sub, boarding))
                .get().isInstanceOf(SeoulSubwayIdentity.class);
    }

    @Test
    @DisplayName("지하철: 두 자리 호선(11호선) 뒷자리 오매치 방지 → empty")
    void subwayTwoDigitLineRejected() {
        assertThat(resolver.resolveSubway("11호선", 37.5, 127.0)).isEmpty();
    }

    @Test
    @DisplayName("TAGO 버스: 영문 섞인 노선 id(부산 BSB5201002F00)도 TAGO 로 해석")
    void tagoBusRouteIdWithLetters() {
        assertThat(resolver.resolveTagoBus("1:BS_TAGO_BSB167850202", "1:BR_TAGO_BSB5201002F00", "1002"))
                .contains(new TagoBusIdentity("21", "BSB167850202", "BSB5201002F00", "1002"));
    }

    @Test
    @DisplayName("TAGO 버스: 노선 표가 있으면 접두사 표 밖(TSB)도 노선의 도시코드로 해석(#267)")
    void tagoBusCityCodeFromRouteTable() {
        InMemoryRegionalBusRouteStopStore store = new InMemoryRegionalBusRouteStopStore();
        store.replaceRoute(watoo.grd.nextroute.application.regionalbus.dto.RegionalBusProvider.TAGO,
                "TSB309000001", "1", "32050",
                java.util.List.of(new watoo.grd.nextroute.application.regionalbus.dto.RegionalRouteStop(
                        "TSB309000122", "s", 1, null, null, null, null, null)),
                java.time.Instant.EPOCH);
        TagoCityCodeLookup lookup = new TagoCityCodeLookup(store);
        lookup.refresh();
        OtpSeoulIdentityResolver withTable = new OtpSeoulIdentityResolver(busStopRepo, busRouteRepo, subwayRepo, lookup);

        assertThat(withTable.resolveTagoBus("1:BS_TAGO_TSB309000122", "1:BR_TAGO_TSB309000001", "농어촌"))
                .contains(new TagoBusIdentity("32050", "TSB309000122", "TSB309000001", "농어촌"));
    }

    @Test
    @DisplayName("인천 재번호: 그래프의 ICB1 정류장, 노선 id 를 지금 TAGO 의 ICB3 id 로 낸다")
    void incheonRenumberedIds() {
        InMemoryRegionalBusRouteStopStore store = new InMemoryRegionalBusRouteStopStore();
        store.replaceRoute(watoo.grd.nextroute.application.regionalbus.dto.RegionalBusProvider.TAGO,
                "ICB361000022", "22", "23",
                java.util.List.of(new watoo.grd.nextroute.application.regionalbus.dto.RegionalRouteStop(
                        "ICB364000395", "s", 1, null, null, null, null, null)),
                java.time.Instant.EPOCH);
        TagoCityCodeLookup lookup = new TagoCityCodeLookup(store);
        lookup.refresh();
        OtpSeoulIdentityResolver withTable = new OtpSeoulIdentityResolver(busStopRepo, busRouteRepo, subwayRepo, lookup);

        assertThat(withTable.resolveTagoBus("1:BS_TAGO_ICB164000395", "1:BR_TAGO_ICB161000022_U", "22"))
                .contains(new TagoBusIdentity("23", "ICB364000395", "ICB361000022", "22"));
        assertThat(withTable.busStopArrivalId("1:BS_TAGO_ICB164000395")).contains("ICB364000395");
        assertThat(withTable.busRouteArrivalId("1:BR_TAGO_ICB161000022_D")).contains("ICB361000022");
        assertThat(withTable.busStopArrivalId("1:BS_TAGO_ICB164000999")).contains("ICB164000999"); // 새 id 없음 → 그대로
    }

    @Test
    @DisplayName("노선 도착 id(#333): TAGO 는 도시코드를 알 때만 — 모르면 도착 API 가 늘 빈 결과라 id 를 주지 않는다")
    void busRouteArrivalIdNeedsTagoCityCode() {
        assertThat(resolver.busRouteArrivalId("1:BR_TAGO_BSB5202029000")).contains("BSB5202029000");
        assertThat(resolver.busRouteArrivalId("1:BR_TAGO_TSB309000001")).isEmpty();
        assertThat(resolver.busRouteArrivalId("1:BR_TAGO_GGB233000031")).contains("233000031");
    }
}
