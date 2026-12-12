package watoo.grd.nextroute.application.route.service;

import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import watoo.grd.nextroute.application.route.config.SearchPointSnapProperties;
import watoo.grd.nextroute.application.route.dto.CoordPoint;
import watoo.grd.nextroute.application.route.dto.PathResult;
import watoo.grd.nextroute.application.route.dto.RouteSearchResult;
import watoo.grd.nextroute.application.route.dto.SubPathResult;
import watoo.grd.nextroute.application.route.port.out.SearchPointSnapPort;
import watoo.grd.nextroute.application.route.service.SearchPointSnapService.Result;
import watoo.grd.nextroute.application.route.service.SearchPointSnapService.SnapPair;

import java.time.Duration;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.BiFunction;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/** fail-open 계약: 어떤 실패에도 원래 좌표가 나가고, 기한(커넥션 대기 포함) 안에 돌아온다. PLAN 합격 기준 7, 12. */
class SearchPointSnapServiceTest {

    private static final double O_LAT = 37.55870, O_LON = 126.80290, D_LAT = 37.49790, D_LON = 127.02760;
    private final SimpleMeterRegistry registry = new SimpleMeterRegistry();
    private final CountDownLatch never = new CountDownLatch(1);
    private SearchPointSnapService service;

    @AfterEach
    void tearDown() {
        never.countDown();
        if (service != null) {
            service.shutdown();
        }
    }

    private static SearchPointSnapProperties enabled() {
        SearchPointSnapProperties p = new SearchPointSnapProperties();
        p.setEnabled(true);
        return p;
    }

    /** snap 동작만 바꾼 가짜 포트. */
    private static SearchPointSnapPort port(boolean hasSource,
                                            BiFunction<Double, Double, SearchPointSnapPort.WalkableSnap> snap) {
        return port(hasSource, snap, null);
    }

    /** areaName 이 있으면 어느 좌표든 그 역 구역 안으로 답한다. */
    private static SearchPointSnapPort port(boolean hasSource,
                                            BiFunction<Double, Double, SearchPointSnapPort.WalkableSnap> snap,
                                            String areaName) {
        return new SearchPointSnapPort() {
            @Override public boolean hasSource() { return hasSource; }
            @Override public Optional<String> stationAreaNameAt(double lat, double lon, Duration t) { return Optional.ofNullable(areaName); }
            @Override public WalkableSnap snapToWalkable(double lat, double lon, int r, Duration t) { return snap.apply(lat, lon); }
        };
    }

    private static SearchPointSnapPort.WalkableSnap moved(double lat, double lon) {
        return new SearchPointSnapPort.WalkableSnap(SearchPointSnapPort.WalkableKind.MOVED,
                new SearchPointSnapPort.SnappedPoint(lat, lon, 856228578L, "footway", 83.5));
    }

    private SnapPair run(SearchPointSnapPort port, SearchPointSnapProperties props) {
        service = new SearchPointSnapService(port, props, registry);
        return service.snapEndpoints(O_LAT, O_LON, "김포공항", D_LAT, D_LON, "강남역");
    }

    private void assertOriginal(SnapPair p, Result r) {
        assertThat(p.origin().result()).isEqualTo(r);
        assertThat(p.origin().lat()).isEqualTo(O_LAT);
        assertThat(p.origin().lon()).isEqualTo(O_LON);
        assertThat(p.origin().name()).isEqualTo("김포공항");
        assertThat(p.destination().lat()).isEqualTo(D_LAT);
        assertThat(p.destination().lon()).isEqualTo(D_LON);
    }

    @Test
    @DisplayName("플래그 끔 → DISABLED, 원래 좌표, 포트를 부르지 않는다")
    void disabled() {
        SearchPointSnapPort p = mock(SearchPointSnapPort.class);
        assertOriginal(run(p, new SearchPointSnapProperties()), Result.DISABLED);
        org.mockito.Mockito.verifyNoInteractions(p);
    }

    @Test
    @DisplayName("데이터가 비어 있으면(osm_snap_source 없음) NOT_READY, 원래 좌표 — 플래그 끔과 같은 결과")
    void notReady() {
        assertOriginal(run(port(false, (a, b) -> moved(1, 1)), enabled()), Result.NOT_READY);
    }

    @Test
    @DisplayName("MOVED → OTP 에 보낼 좌표는 옮긴 점, 이름은 그대로")
    void moved() {
        SnapPair p = run(port(true, (lat, lon) -> lat == O_LAT ? moved(37.5583228, 126.8037178)
                : SearchPointSnapPort.WalkableSnap.of(SearchPointSnapPort.WalkableKind.NEAREST_GOOD)), enabled());
        assertThat(p.origin().result()).isEqualTo(Result.MOVED);
        assertThat(p.origin().lat()).isEqualTo(37.5583228);
        assertThat(p.origin().lon()).isEqualTo(126.8037178);
        assertThat(p.origin().name()).isEqualTo("김포공항");
        assertThat(p.destination().result()).isEqualTo(Result.KEPT_GOOD);
        assertThat(p.destination().lat()).isEqualTo(D_LAT);
        assertThat(registry.counter(SearchPointSnapService.SNAP, "end", "origin", "result", "moved").count()).isEqualTo(1);
    }

    @Test
    @DisplayName("질의가 기한을 넘기면 TIMEOUT, 원래 좌표, 기한 + 여유 안에 돌아온다")
    void slowQueryTimesOut() {
        long t0 = System.nanoTime();
        SnapPair p = run(port(true, (a, b) -> { sleep(1000); return moved(1, 1); }), enabled());
        assertThat(TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - t0)).isLessThan(400);
        assertOriginal(p, Result.TIMEOUT);
        assertThat(p.destination().result()).isEqualTo(Result.TIMEOUT);
    }

    @Test
    @DisplayName("커넥션 대기로 막혀도(블로킹 포트) 기한 안에 TIMEOUT")
    void blockedConnectionTimesOut() {
        long t0 = System.nanoTime();
        SnapPair p = run(port(true, (a, b) -> { await(never); return moved(1, 1); }), enabled());
        assertThat(TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - t0)).isLessThan(400);
        assertOriginal(p, Result.TIMEOUT);
    }

    @Test
    @DisplayName("hasSource 확인에서 막혀도 기한 안에 TIMEOUT")
    void blockedReadyCheckTimesOut() {
        SearchPointSnapPort p = new SearchPointSnapPort() {
            @Override public boolean hasSource() { await(never); return true; }
            @Override public Optional<String> stationAreaNameAt(double lat, double lon, Duration t) { return Optional.empty(); }
            @Override public WalkableSnap snapToWalkable(double lat, double lon, int r, Duration t) { return moved(1, 1); }
        };
        long t0 = System.nanoTime();
        SnapPair pair = run(p, enabled());
        assertThat(TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - t0)).isLessThan(400);
        assertOriginal(pair, Result.TIMEOUT);
    }

    @Test
    @DisplayName("보정 풀이 꽉 차면 기다리지 않고 바로 TIMEOUT")
    void saturatedPoolRejectsImmediately() {
        SearchPointSnapProperties props = enabled();
        props.setPoolSize(1);
        props.setQueueCapacity(1);
        props.setTimeoutMs(5000);
        AtomicInteger calls = new AtomicInteger();
        service = new SearchPointSnapService(port(true, (a, b) -> { calls.incrementAndGet(); await(never); return moved(1, 1); }),
                props, registry);
        // 첫 검색이 스레드 1개 + 대기열 1개를 다 묶는다(기한 5초라 끝나기 전에 다음 검색을 낸다)
        Thread first = new Thread(() -> service.snapEndpoints(O_LAT, O_LON, "a", D_LAT, D_LON, "b"));
        first.setDaemon(true);
        first.start();
        while (calls.get() == 0) {
            sleep(5);
        }
        long t0 = System.nanoTime();
        SnapPair p = service.snapEndpoints(O_LAT, O_LON, "김포공항", D_LAT, D_LON, "강남역");
        assertThat(TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - t0)).isLessThan(100);
        assertOriginal(p, Result.TIMEOUT);
    }

    @Test
    @DisplayName("포트 예외 → ERROR, 원래 좌표")
    void errorFailsOpen() {
        assertOriginal(run(port(true, (a, b) -> { throw new IllegalStateException("db down"); }), enabled()), Result.ERROR);
    }

    @Test
    @DisplayName("사후 확인: 옮긴 점과 OTP 도보 시작점이 15m 안이면 match, 멀면 mismatch, 첫 구간이 도보가 아니면 skipped")
    void verification() {
        SnapPair p = run(port(true, (lat, lon) -> moved(lat, lon)), enabled());   // 제자리로 "옮김"
        service.recordVerification(p, result(walk(O_LON, O_LAT, D_LON, D_LAT)));
        service.recordVerification(p, result(walk(O_LON + 0.001, O_LAT, D_LON, D_LAT)));   // 출발 약 88m 차이
        service.recordVerification(p, result(bus()));
        assertThat(count("origin", "match")).isEqualTo(1);
        assertThat(count("origin", "mismatch")).isEqualTo(1);
        assertThat(count("origin", "skipped")).isEqualTo(1);
        assertThat(count("destination", "match")).isEqualTo(2);
    }

    private static SearchPointSnapProperties stationOnly() {
        SearchPointSnapProperties p = new SearchPointSnapProperties();
        p.setStationAreaEnabled(true);
        return p;
    }

    @Test
    @DisplayName("C: 이름 없는 도착 좌표가 역 구역 안 → STATION_AREA, 이름만 '서울', 좌표 그대로, B 안 부름")
    void stationAreaFillsMissingDestinationName() {
        AtomicInteger bCalls = new AtomicInteger();
        service = new SearchPointSnapService(port(true, (a, b) -> { bCalls.incrementAndGet(); return moved(1, 1); }, "서울"),
                stationOnly(), registry);
        SnapPair p = service.snapEndpoints(O_LAT, O_LON, "평택역", 37.5547, 126.9707, null);
        assertThat(p.destination().result()).isEqualTo(Result.STATION_AREA);
        assertThat(p.destination().name()).isEqualTo("서울");
        assertThat(p.destination().lat()).isEqualTo(37.5547);
        assertThat(p.destination().lon()).isEqualTo(126.9707);
        assertThat(p.origin().result()).isEqualTo(Result.DISABLED);   // B 플래그 꺼짐
        assertThat(bCalls.get()).isZero();
    }

    @Test
    @DisplayName("C: 도착 이름이 있으면('서울역 1호선', '잠실역 8호선', 공백 아님) 바꾸지 않는다 — 노선 지정 보존")
    void stationAreaKeepsGivenName() {
        service = new SearchPointSnapService(port(true, (a, b) -> moved(1, 1), "서울"), stationOnly(), registry);
        for (String name : List.of("서울역 1호선", "잠실역 8호선", "서울역")) {
            SnapPair p = service.snapEndpoints(O_LAT, O_LON, "a", 37.5547, 126.9707, name);
            assertThat(p.destination().result()).isEqualTo(Result.DISABLED);
            assertThat(p.destination().name()).isEqualTo(name);
        }
        // 공백 이름은 없는 것으로 본다
        assertThat(service.snapEndpoints(O_LAT, O_LON, "a", 37.5547, 126.9707, "  ").destination().name()).isEqualTo("서울");
    }

    @Test
    @DisplayName("C: 이름 없는 출발 좌표는 역 구역 안이어도 그대로(현재 위치를 역에 붙이지 않는다)")
    void stationAreaNotForOrigin() {
        service = new SearchPointSnapService(port(true, (a, b) -> moved(1, 1), "서울"), stationOnly(), registry);
        SnapPair p = service.snapEndpoints(37.5547, 126.9707, null, D_LAT, D_LON, "강남역");
        assertThat(p.origin().result()).isEqualTo(Result.DISABLED);
        assertThat(p.origin().name()).isNull();
    }

    @Test
    @DisplayName("C 플래그 끔: 이름 없는 도착이 역 구역 안이어도 B 만 탄다")
    void stationAreaFlagOff() {
        service = new SearchPointSnapService(port(true, (a, b) -> SearchPointSnapPort.WalkableSnap.of(
                SearchPointSnapPort.WalkableKind.NEAREST_GOOD), "서울"), enabled(), registry);
        SnapPair p = service.snapEndpoints(O_LAT, O_LON, "a", 37.5547, 126.9707, null);
        assertThat(p.destination().result()).isEqualTo(Result.KEPT_GOOD);
        assertThat(p.destination().name()).isNull();
    }

    @Test
    @DisplayName("C 는 사후 확인을 세지 않는다 — 역 앞 정류장에서 걷는 도보는 정상이라 실패로 볼 수 없다(역 스냅 결과는 resolver 가 센다)")
    void stationAreaNotVerifiedHere() {
        service = new SearchPointSnapService(port(true, (a, b) -> moved(1, 1), "서울"), stationOnly(), registry);
        SnapPair p = service.snapEndpoints(O_LAT, O_LON, "a", 37.5547, 126.9707, null);
        service.recordVerification(p, result(bus()));
        service.recordVerification(p, result(walk(1, 1, 2, 2)));
        assertThat(registry.find(SearchPointSnapService.VERIFY).tag("end", "destination").counters()).isEmpty();
    }

    @Test
    @DisplayName("미리 돌리기: 켜져 있으면 풀 스레드 수만큼 준비 확인과 보정 질의를 미리 하고, 그 뒤 첫 검색은 준비 확인을 다시 안 한다")
    void warmUpRunsQueriesAhead() {
        AtomicInteger sourceChecks = new AtomicInteger();
        AtomicInteger snaps = new AtomicInteger();
        SearchPointSnapPort p = new SearchPointSnapPort() {
            @Override public boolean hasSource() { sourceChecks.incrementAndGet(); return true; }
            @Override public Optional<String> stationAreaNameAt(double lat, double lon, Duration t) { return Optional.empty(); }
            @Override public WalkableSnap snapToWalkable(double lat, double lon, int r, Duration t) {
                snaps.incrementAndGet();
                return WalkableSnap.of(SearchPointSnapPort.WalkableKind.NEAREST_GOOD);
            }
        };
        service = new SearchPointSnapService(p, enabled(), registry);
        service.warmUp();
        assertThat(snaps.get()).isEqualTo(enabled().getPoolSize());
        int checks = sourceChecks.get();
        assertThat(checks).isGreaterThanOrEqualTo(1);
        service.snapEndpoints(O_LAT, O_LON, "a", D_LAT, D_LON, "b");
        assertThat(sourceChecks.get()).isEqualTo(checks);
        // 미리 돌리기는 검색 지표에 안 잡힌다
        assertThat(registry.find(SearchPointSnapService.SNAP).counters().stream().mapToDouble(c -> c.count()).sum()).isEqualTo(2);
    }

    @Test
    @DisplayName("미리 돌리기: 플래그가 둘 다 꺼져 있으면 포트를 부르지 않고, 포트가 실패해도 기동을 막지 않는다")
    void warmUpSkippedOrFailsQuietly() {
        SearchPointSnapPort p = mock(SearchPointSnapPort.class);
        service = new SearchPointSnapService(p, new SearchPointSnapProperties(), registry);
        service.warmUp();
        org.mockito.Mockito.verifyNoInteractions(p);

        service = new SearchPointSnapService(port(true, (a, b) -> { throw new IllegalStateException("db down"); }),
                enabled(), registry);
        service.warmUp();   // 예외 없이 끝난다
    }

    private double count(String end, String r) {
        return registry.counter(SearchPointSnapService.VERIFY, "end", end, "result", r).count();
    }

    private static RouteSearchResult result(SubPathResult sub) {
        PathResult path = mock(PathResult.class);
        when(path.subPaths()).thenReturn(List.of(sub));
        RouteSearchResult r = mock(RouteSearchResult.class);
        when(r.paths()).thenReturn(List.of(path));
        return r;
    }

    private static SubPathResult walk(double x1, double y1, double x2, double y2) {
        SubPathResult s = mock(SubPathResult.class);
        when(s.trafficType()).thenReturn(3);
        when(s.distance()).thenReturn(500.0);
        when(s.polyline()).thenReturn(List.of(new CoordPoint(x1, y1), new CoordPoint(x2, y2)));
        return s;
    }

    private static SubPathResult bus() {
        SubPathResult s = mock(SubPathResult.class);
        when(s.trafficType()).thenReturn(2);
        return s;
    }

    private static void sleep(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }

    private static void await(CountDownLatch l) {
        try {
            l.await();
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }
}
