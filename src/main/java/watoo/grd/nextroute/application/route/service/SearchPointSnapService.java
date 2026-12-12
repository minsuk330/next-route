package watoo.grd.nextroute.application.route.service;

import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import jakarta.annotation.PreDestroy;
import lombok.extern.slf4j.Slf4j;
import org.springframework.lang.Nullable;
import org.springframework.stereotype.Service;
import watoo.grd.nextroute.application.route.config.SearchPointSnapProperties;
import watoo.grd.nextroute.application.route.dto.CoordPoint;
import watoo.grd.nextroute.application.route.dto.RouteSearchResult;
import watoo.grd.nextroute.application.route.dto.SubPathResult;
import watoo.grd.nextroute.application.route.port.out.SearchPointSnapPort;
import watoo.grd.nextroute.application.route.port.out.SearchPointSnapPort.WalkableSnap;

import java.time.Duration;
import java.util.List;
import java.util.Locale;
import java.util.Optional;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.Future;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * 검색 좌표 보정(search-point-snap, docs/plan/search-point-snap/PLAN.md 4.3).
 *
 * <p>OTP 는 검색 좌표를 "가장 가까운 길 하나"에 붙인다. 그 길이 관계자 전용, 지하, 고가 차도면 사람이 못 걸어 나가는 길을 따라
 * 돌아 걷는다(김포공항 국내선 출발 도보 1,383m). 그래서 OTP 에 보내기 전에 걸을 수 있는 길 위로 옮긴다(B).
 *
 * <p>실패해도 검색은 원래 좌표로 간다(fail-open). 출발, 도착 보정 전체에 기한을 걸고(커넥션 대기 포함), 전용 작은 풀에서 돌려
 * DB 가 막혀도 검색 스레드가 묶이지 않게 한다. 화면에 보이는 좌표와 이름은 바꾸지 않는다(호출부가 원래 요청 값을 쓴다).
 */
@Slf4j
@Service
public class SearchPointSnapService {

    public static final String SNAP = "route.search.point_snap";
    public static final String LATENCY = "route.search.point_snap.latency";
    public static final String VERIFY = "route.search.point_snap.verify";
    private static final long READY_CACHE_NANOS = TimeUnit.MINUTES.toNanos(5);
    private static final int TRAFFIC_TYPE_WALK = 3;

    public enum Endpoint { ORIGIN, DESTINATION }

    public enum Result { DISABLED, NOT_READY, KEPT_GOOD, MOVED, STATION_AREA, NO_CANDIDATE, TIMEOUT, ERROR }

    /** OTP 에 보낼 좌표, 이름. MOVED 면 옮긴 점, STATION_AREA 면 이름만 바뀐다. 나머지는 원래 값. */
    public record SnapDecision(double lat, double lon, @Nullable String name, Result result, double movedMeters) {
        static SnapDecision keep(double lat, double lon, @Nullable String name, Result result) {
            return new SnapDecision(lat, lon, name, result, 0);
        }
    }

    public record SnapPair(SnapDecision origin, SnapDecision destination) {
    }

    private final SearchPointSnapPort port;
    private final SearchPointSnapProperties props;
    private final MeterRegistry registry;
    private volatile ThreadPoolExecutor executor;
    private volatile long readyCheckedAt;
    private volatile boolean readyValue;
    private volatile boolean readyKnown;

    public SearchPointSnapService(SearchPointSnapPort port, SearchPointSnapProperties props, MeterRegistry registry) {
        this.port = port;
        this.props = props;
        this.registry = registry;
    }

    /** 플래그 꺼진 인스턴스(RouteSearchService 를 직접 만드는 테스트용). */
    public static SearchPointSnapService disabled() {
        return new SearchPointSnapService(null, new SearchPointSnapProperties(), new SimpleMeterRegistry());
    }

    public SnapPair snapEndpoints(double originLat, double originLon, @Nullable String originName,
                                  double destLat, double destLon, @Nullable String destName) {
        if (!props.isEnabled() && !props.isStationAreaEnabled()) {
            return new SnapPair(SnapDecision.keep(originLat, originLon, originName, Result.DISABLED),
                    SnapDecision.keep(destLat, destLon, destName, Result.DISABLED));
        }
        long start = System.nanoTime();
        long deadline = start + TimeUnit.MILLISECONDS.toNanos(props.getTimeoutMs());
        Future<SnapDecision> fo = submit(() -> decide(Endpoint.ORIGIN, originLat, originLon, originName));
        Future<SnapDecision> fd = submit(() -> decide(Endpoint.DESTINATION, destLat, destLon, destName));
        SnapDecision o = await(fo, deadline, Endpoint.ORIGIN, originLat, originLon, originName);
        SnapDecision d = await(fd, deadline, Endpoint.DESTINATION, destLat, destLon, destName);
        Timer.builder(LATENCY).register(registry).record(System.nanoTime() - start, TimeUnit.NANOSECONDS);
        count(Endpoint.ORIGIN, o.result());
        count(Endpoint.DESTINATION, d.result());
        return new SnapPair(o, d);
    }

    /**
     * 사후 확인(PLAN 4.6). 옮긴 끝점에서 OTP 가 실제로 걷기 시작한 점이 옮긴 점과 가까운지 센다. 다시 묻지 않는다.
     * 1위 경로의 그 끝 구간이 도보이고 distance > 0 일 때만 판정한다(역 이름이면 어댑터가 역에서 출발시켜 도보가 없다).
     */
    public void recordVerification(SnapPair pair, @Nullable RouteSearchResult result) {
        try {
            if (pair == null || result == null || result.paths() == null || result.paths().isEmpty()) {
                return;
            }
            List<SubPathResult> subs = result.paths().get(0).subPaths();
            if (subs == null || subs.isEmpty()) {
                return;
            }
            verifyEnd(Endpoint.ORIGIN, pair.origin(), subs.get(0), true);
            verifyEnd(Endpoint.DESTINATION, pair.destination(), subs.get(subs.size() - 1), false);
        } catch (RuntimeException e) {
            log.debug("[PointSnap] verify skipped: {}", e.toString());
        }
    }

    private void verifyEnd(Endpoint end, SnapDecision decision, SubPathResult sub, boolean first) {
        if (decision.result() == Result.STATION_AREA) {
            // 역 스냅이 먹었으면 끝 구간이 도보가 아니거나 0m 다. 도보가 남았으면 어댑터 스냅이 실패한 것(원래 좌표로 검색됨).
            boolean walked = sub.trafficType() == TRAFFIC_TYPE_WALK && sub.distance() != null && sub.distance() > 0;
            verifyCount(end, walked ? "station_miss" : "station_hit");
            return;
        }
        if (decision.result() != Result.MOVED) {
            return;
        }
        List<CoordPoint> line = sub.polyline();
        if (sub.trafficType() != TRAFFIC_TYPE_WALK || sub.distance() == null || sub.distance() <= 0
                || line == null || line.isEmpty()) {
            verifyCount(end, "skipped");
            return;
        }
        CoordPoint p = first ? line.get(0) : line.get(line.size() - 1);
        double gap = meters(decision.lat(), decision.lon(), p.y(), p.x());
        if (gap > props.getVerifyToleranceMeters()) {
            verifyCount(end, "mismatch");
            log.info("[PointSnap] mismatch end={} gap={}m", end, Math.round(gap));
        } else {
            verifyCount(end, "match");
        }
    }

    private SnapDecision decide(Endpoint end, double lat, double lon, @Nullable String name) {
        if (!ready()) {
            return SnapDecision.keep(lat, lon, name, Result.NOT_READY);
        }
        Duration timeout = Duration.ofMillis(props.getTimeoutMs());
        // C(PLAN 4.5): 이름 없는 도착 좌표가 역 구역 안이면 이름만 구역 이름으로 채운다. 실제 역 스냅은 기존 어댑터가 정하고
        // (실패하면 원래 좌표 = 지금 동작), B 는 건너뛴다. 이름이 있으면(노선 지정 포함) 건드리지 않는다. 출발점은 안 한다 —
        // 현재 위치를 역에 붙이면 승강장에 비용 0 으로 선 것처럼 돼 못 타는 열차를 안내한다(OtpStationResolver 의 결정).
        if (end == Endpoint.DESTINATION && props.isStationAreaEnabled() && (name == null || name.isBlank())) {
            Optional<String> area = port.stationAreaNameAt(lat, lon, timeout);
            if (area.isPresent()) {
                return SnapDecision.keep(lat, lon, area.get(), Result.STATION_AREA);
            }
        }
        if (!props.isEnabled()) {
            return SnapDecision.keep(lat, lon, name, Result.DISABLED);
        }
        WalkableSnap snap = port.snapToWalkable(lat, lon, props.getSearchRadiusMeters(), timeout);
        return switch (snap.kind()) {
            case NEAREST_GOOD -> SnapDecision.keep(lat, lon, name, Result.KEPT_GOOD);
            case NO_WAY_NEARBY, NO_CANDIDATE -> SnapDecision.keep(lat, lon, name, Result.NO_CANDIDATE);
            case MOVED -> {
                log.debug("[PointSnap] moved end={} way={} highway={} {}m", end, snap.point().osmWayId(),
                        snap.point().highway(), Math.round(snap.point().movedMeters()));
                yield new SnapDecision(snap.point().lat(), snap.point().lon(), name, Result.MOVED,
                        snap.point().movedMeters());
            }
        };
    }

    /** 데이터가 적재됐는가. 5분 캐시. 보정 스레드에서만 부른다(DB 호출). */
    private boolean ready() {
        long now = System.nanoTime();
        if (!readyKnown || now - readyCheckedAt > READY_CACHE_NANOS) {
            readyValue = port.hasSource();
            readyCheckedAt = now;
            readyKnown = true;
        }
        return readyValue;
    }

    private Future<SnapDecision> submit(Callable<SnapDecision> task) {
        try {
            return executor().submit(task);
        } catch (RejectedExecutionException e) {
            return null;    // 대기열 포화 → await 에서 TIMEOUT
        }
    }

    private SnapDecision await(@Nullable Future<SnapDecision> f, long deadline, Endpoint end,
                               double lat, double lon, @Nullable String name) {
        if (f == null) {
            return SnapDecision.keep(lat, lon, name, Result.TIMEOUT);
        }
        try {
            long remaining = deadline - System.nanoTime();
            if (remaining <= 0 && !f.isDone()) {
                f.cancel(true);
                return SnapDecision.keep(lat, lon, name, Result.TIMEOUT);
            }
            return f.get(Math.max(0, remaining), TimeUnit.NANOSECONDS);
        } catch (TimeoutException e) {
            f.cancel(true);
            return SnapDecision.keep(lat, lon, name, Result.TIMEOUT);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            f.cancel(true);
            return SnapDecision.keep(lat, lon, name, Result.TIMEOUT);
        } catch (ExecutionException e) {
            log.warn("[PointSnap] error end={}: {}", end, String.valueOf(e.getCause()));
            return SnapDecision.keep(lat, lon, name, Result.ERROR);
        }
    }

    private ThreadPoolExecutor executor() {
        ThreadPoolExecutor ex = executor;
        if (ex == null) {
            synchronized (this) {
                ex = executor;
                if (ex == null) {
                    AtomicInteger seq = new AtomicInteger();
                    ex = new ThreadPoolExecutor(props.getPoolSize(), props.getPoolSize(), 60, TimeUnit.SECONDS,
                            new ArrayBlockingQueue<>(props.getQueueCapacity()), r -> {
                                Thread t = new Thread(r, "point-snap-" + seq.incrementAndGet());
                                t.setDaemon(true);
                                return t;
                            }, new ThreadPoolExecutor.AbortPolicy());
                    ex.allowCoreThreadTimeOut(true);
                    executor = ex;
                }
            }
        }
        return ex;
    }

    @PreDestroy
    void shutdown() {
        ThreadPoolExecutor ex = executor;
        if (ex != null) {
            ex.shutdownNow();
        }
    }

    private void count(Endpoint end, Result result) {
        registry.counter(SNAP, "end", tag(end), "result", result.name().toLowerCase(Locale.ROOT)).increment();
    }

    private void verifyCount(Endpoint end, String result) {
        registry.counter(VERIFY, "end", tag(end), "result", result).increment();
    }

    private static String tag(Endpoint end) {
        return end == Endpoint.ORIGIN ? "origin" : "destination";
    }

    static double meters(double lat1, double lon1, double lat2, double lon2) {
        double r = 6_371_000;
        double dLat = Math.toRadians(lat2 - lat1);
        double dLon = Math.toRadians(lon2 - lon1);
        double a = Math.sin(dLat / 2) * Math.sin(dLat / 2)
                + Math.cos(Math.toRadians(lat1)) * Math.cos(Math.toRadians(lat2)) * Math.sin(dLon / 2) * Math.sin(dLon / 2);
        return 2 * r * Math.asin(Math.sqrt(a));
    }
}
