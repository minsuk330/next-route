package watoo.grd.nextroute.application.route.service;

import io.micrometer.core.instrument.DistributionSummary;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import jakarta.annotation.PreDestroy;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.lang.Nullable;
import org.springframework.stereotype.Service;
import watoo.grd.nextroute.application.route.config.DestinationAccessProperties;
import watoo.grd.nextroute.application.route.dto.CoordPoint;
import watoo.grd.nextroute.application.route.dto.RoadAddress;
import watoo.grd.nextroute.application.route.dto.RouteSearchRequest;
import watoo.grd.nextroute.application.route.port.out.EntranceLookupPort;
import watoo.grd.nextroute.application.route.port.out.EntranceLookupPort.Entrance;
import watoo.grd.nextroute.application.route.routing.EncodedPolyline;
import watoo.grd.nextroute.application.route.routing.RoutingDeadline;
import watoo.grd.nextroute.application.route.routing.RoutingItinerary;
import watoo.grd.nextroute.application.route.routing.RoutingLeg;
import watoo.grd.nextroute.application.route.routing.RoutingMode;
import watoo.grd.nextroute.application.route.routing.RoutingResult;
import watoo.grd.nextroute.application.route.routing.StopOccurrence;
import watoo.grd.nextroute.application.route.routing.WalkLegPort;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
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
import java.util.regex.Pattern;

/**
 * 도착 출입구(dest-access-point, docs/plan/dest-access-point/PLAN.md 2장).
 *
 * <p>OTP 는 도착 좌표를 가장 가까운 길에 붙인다. 학교, 단지처럼 큰 부지 가운데 좌표는 그 길이 뒷골목이라 부지를 돌아 들어간다
 * (개봉역 → 경인중학교 1,034m, 주출입구로 주면 764m). 검색이 끝난 뒤 각 경로의 <b>마지막 도보 구간만</b> 그 장소 도로명주소의
 * 주출입구(V82)까지로 다시 묻는다. 시작점(하차 정류장 또는 출발점)이 같은 경로는 한 번만 묻고, 시작점끼리는 병렬로 묻는다.
 *
 * <p>장소 분류가 아파트, 주거, 공원이면 지금 구간과 주출입구 쪽 중 짧은 쪽, 나머지는 주출입구 쪽으로 바꾼다(단지, 공원은
 * 주소가 정문 하나라 쪽문으로 들어가는 길을 못 본다, 두 표본 실측). 바꾼 구간의 경로선, 걷기 안내, 거리, 시간은 OTP 가 준 값이고
 * 시작 시각은 원래 값, 끝 시각은 시작 + 도보 시간이다. 경로 도착 시각과 도보 합은 차이만큼 고친다.
 *
 * <p>실패(기한 초과, DB, OTP 오류)면 원래 결과 그대로다(fail-open). 전체 기한을 걸고 전용 작은 풀에서 돌려 검색 스레드가
 * 묶이지 않게 한다.
 */
@Slf4j
@Service
public class DestinationAccessService {

    public static final String METRIC = "route.search.dest_access";
    public static final String DELTA = "route.search.dest_access.delta_meters";
    public static final String LATENCY = "route.search.dest_access.latency";

    /** 검색 한 번의 결과. SKIPPED = 적용하지 않는 경우(역 스냅, 역 분류, 비도보, 짧은 구간). */
    public enum Result { REPLACED, KEPT_SHORTER, NEAR, NO_ENTRANCE, SKIPPED_NO_ADDRESS, SKIPPED, TIMEOUT, ERROR }

    /**
     * @param anyReplaced 바꾼 경로가 하나라도 있는가. 그러면 검색 좌표 보정의 도착 쪽 검증을 건너뛴다(끝점이 주출입구라)
     * @param outcome     지표 값. 플래그가 꺼져 있으면 null
     */
    public record Applied(RoutingResult result, boolean anyReplaced, @Nullable Result outcome) {
        static Applied unchanged(RoutingResult result, @Nullable Result outcome) {
            return new Applied(result, false, outcome);
        }
    }

    private final EntranceLookupPort entrances;
    private final WalkLegPort walks;
    private final DestinationAccessProperties props;
    private final MeterRegistry registry;
    private final Clock clock;
    private volatile ThreadPoolExecutor executor;

    @Autowired
    public DestinationAccessService(EntranceLookupPort entrances, WalkLegPort walks, DestinationAccessProperties props,
                                    MeterRegistry registry, Clock clock) {
        this.entrances = entrances;
        this.walks = walks;
        this.props = props;
        this.registry = registry;
        this.clock = clock;
    }

    /** 플래그 꺼진 인스턴스(RouteSearchService 를 직접 만드는 테스트용). */
    public static DestinationAccessService disabled() {
        return new DestinationAccessService(null, null, new DestinationAccessProperties(), new SimpleMeterRegistry(),
                Clock.systemUTC());
    }

    public Applied apply(RoutingResult result, RouteSearchRequest request,
                         @Nullable SearchPointSnapService.SnapPair snap) {
        if (!props.isEnabled() || result == null || request == null) {
            return Applied.unchanged(result, null);
        }
        long start = System.nanoTime();
        Applied applied;
        try {
            applied = decide(result, request, snap);
        } catch (RuntimeException e) {
            log.warn("[DestAccess] error: {}", e.toString());
            applied = Applied.unchanged(result, Result.ERROR);
        }
        Timer.builder(LATENCY).register(registry).record(System.nanoTime() - start, TimeUnit.NANOSECONDS);
        registry.counter(METRIC, "result", applied.outcome().name()).increment();
        return applied;
    }

    /** 바꿀 경로 하나: 몇째 경로, 마지막 도보 구간, 그 시작점, 원래 거리. */
    private record Target(int index, RoutingLeg lastLeg, Start start, double originalMeters) {
    }

    private record Start(double lat, double lon, @Nullable String stopId) {
        String key() {
            return stopId != null ? "s:" + stopId : String.format("c:%.6f,%.6f", lat, lon);
        }
    }

    private Applied decide(RoutingResult result, RouteSearchRequest request,
                           @Nullable SearchPointSnapService.SnapPair snap) {
        String address = request.endAddress();
        if (address == null || address.isBlank()) {
            return Applied.unchanged(result, Result.SKIPPED_NO_ADDRESS);
        }
        // 역으로 보낸 도착(어댑터 역 스냅, 또는 검색 좌표 보정 C 가 이름을 채운 역 구역)은 역 출구에서 끝난다. 역 장소도 같다.
        boolean stationArea = snap != null && snap.destination() != null
                && snap.destination().result() == SearchPointSnapService.Result.STATION_AREA;
        if (result.destinationStationSnapped() || stationArea || matches(props.getCategorySkipPattern(), request.endCategory())) {
            return Applied.unchanged(result, Result.SKIPPED);
        }
        Optional<RoadAddress> parsed = RoadAddressParser.parse(address);
        if (parsed.isEmpty()) {
            return Applied.unchanged(result, Result.SKIPPED_NO_ADDRESS);
        }
        List<Target> targets = targets(result);
        if (targets.isEmpty()) {
            return Applied.unchanged(result, Result.SKIPPED);
        }

        long deadline = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(props.getTimeoutMs());
        RoutingDeadline walkDeadline = RoutingDeadline.of(clock, props.getTimeoutMs());
        double destLat = request.endY();
        double destLon = request.endX();

        // 1. 주출입구
        Duration dbTimeout = Duration.ofMillis(props.getTimeoutMs());
        Future<Optional<Entrance>> lookup = submit(() -> entrances.find(parsed.get(), destLat, destLon, dbTimeout));
        Optional<Entrance> found;
        try {
            found = await(lookup, deadline);
        } catch (TimeoutException e) {
            return Applied.unchanged(result, Result.TIMEOUT);
        } catch (ExecutionException e) {
            log.warn("[DestAccess] entrance lookup error: {}", String.valueOf(e.getCause()));
            return Applied.unchanged(result, Result.ERROR);
        }
        if (found.isEmpty()) {
            return Applied.unchanged(result, Result.NO_ENTRANCE);
        }
        Entrance e = found.get();
        double gap = SearchPointSnapService.meters(destLat, destLon, e.lat(), e.lon());
        if (gap > props.getMaxEntranceMeters()) {
            log.debug("[DestAccess] entrance too far {}m: {}", Math.round(gap), address);
            return Applied.unchanged(result, Result.NO_ENTRANCE);
        }
        if (gap < props.getNearMeters()) {
            return Applied.unchanged(result, Result.NEAR);
        }

        // 2. 시작점마다 도보 한 번(병렬). when = 그 시작점을 쓰는 경로 중 가장 이른 원래 시작 시각.
        Map<String, List<Target>> byStart = new LinkedHashMap<>();
        for (Target t : targets) {
            byStart.computeIfAbsent(t.start().key(), k -> new ArrayList<>()).add(t);
        }
        Map<String, Future<Optional<RoutingLeg>>> futures = new LinkedHashMap<>();
        for (Map.Entry<String, List<Target>> group : byStart.entrySet()) {
            Start s = group.getValue().get(0).start();
            Instant when = earliestBoardAt(group.getValue(), result.departureAt());
            futures.put(group.getKey(), submit(() -> walks.walk(s.lat(), s.lon(), s.stopId(), e.lat(), e.lon(), when,
                    walkDeadline)));
        }
        Map<String, RoutingLeg> walked = new LinkedHashMap<>();
        int errors = 0;
        for (Map.Entry<String, Future<Optional<RoutingLeg>>> f : futures.entrySet()) {
            try {
                await(f.getValue(), deadline).ifPresent(leg -> walked.put(f.getKey(), leg));
            } catch (TimeoutException ex) {
                futures.values().forEach(other -> {
                    if (other != null) other.cancel(true);
                });
                return Applied.unchanged(result, Result.TIMEOUT);
            } catch (ExecutionException ex) {
                if (ex.getCause() instanceof WalkLegPort.WalkLegTimeoutException) {
                    futures.values().forEach(other -> {
                        if (other != null) other.cancel(true);
                    });
                    return Applied.unchanged(result, Result.TIMEOUT);
                }
                log.warn("[DestAccess] walk error: {}", String.valueOf(ex.getCause()));
                errors++;
            }
        }

        // 3. 판정과 교체
        boolean compare = matches(props.getCategoryComparePattern(), request.endCategory());
        List<RoutingItinerary> its = new ArrayList<>(result.itineraries());
        int replaced = 0;
        int kept = 0;
        for (Target t : targets) {
            RoutingLeg w = walked.get(t.start().key());
            Double newMeters = w == null ? null : LegacyRouteResponseMapper.walkDistance(w);
            if (newMeters == null) {
                continue;
            }
            if (compare && newMeters >= t.originalMeters()) {
                kept++;
                continue;
            }
            its.set(t.index(), replaceLastLeg(its.get(t.index()), t.lastLeg(), w, newMeters));
            recordDelta(newMeters - t.originalMeters());
            replaced++;
        }
        if (replaced > 0) {
            log.info("[DestAccess] replaced {}/{} (kept {}) entrance={} {}m from request", replaced, targets.size(), kept,
                    e.bldNm(), Math.round(gap));
            return new Applied(result.withItineraries(its), true, Result.REPLACED);
        }
        if (kept > 0) {
            return Applied.unchanged(result, Result.KEPT_SHORTER);
        }
        // 도보 답이 하나도 없다: 오류였으면 ERROR, 길이 없었으면(주출입구에 못 닿음) NO_ENTRANCE.
        return Applied.unchanged(result, errors > 0 ? Result.ERROR : Result.NO_ENTRANCE);
    }

    private List<Target> targets(RoutingResult result) {
        List<Target> out = new ArrayList<>();
        List<RoutingItinerary> its = result.itineraries();
        for (int i = 0; i < its.size(); i++) {
            List<RoutingLeg> legs = its.get(i).legs();
            if (legs.isEmpty()) {
                continue;
            }
            RoutingLeg last = legs.get(legs.size() - 1);
            if (last.mode() != RoutingMode.WALK) {
                continue;
            }
            Double meters = LegacyRouteResponseMapper.walkDistance(last);
            if (meters == null || meters < props.getMinLegMeters()) {
                continue;
            }
            Start start = startOf(legs, last);
            if (start != null) {
                out.add(new Target(i, last, start, meters));
            }
        }
        return out;
    }

    /** 하차 정류장(직전 구간이 대중교통이면) 아니면 도보 경로선 첫 점. 둘 다 모르면 null. */
    @Nullable
    private static Start startOf(List<RoutingLeg> legs, RoutingLeg last) {
        if (legs.size() >= 2) {
            RoutingLeg prev = legs.get(legs.size() - 2);
            if (prev.isTransit() && !prev.stops().isEmpty()) {
                StopOccurrence s = prev.stops().get(prev.stops().size() - 1);
                return new Start(s.lat(), s.lon(), s.sourceStopId());
            }
        }
        if (last.geometry() == null) {
            return null;
        }
        List<CoordPoint> points = EncodedPolyline.decode(last.geometry().displayPoints());
        return points.isEmpty() ? null : new Start(points.get(0).y(), points.get(0).x(), null);
    }

    private Instant earliestBoardAt(List<Target> group, @Nullable Instant fallback) {
        Instant earliest = null;
        for (Target t : group) {
            Instant b = t.lastLeg().boardAt();
            if (b != null && (earliest == null || b.isBefore(earliest))) {
                earliest = b;
            }
        }
        if (earliest != null) {
            return earliest;
        }
        return fallback != null ? fallback : clock.instant();
    }

    /**
     * 마지막 구간을 OTP 도보 구간으로 바꾼다. 시작 시각은 원래 값(결과 하나를 여러 경로가 같이 쓴다), 끝 = 시작 + 도보 시간.
     * 경로선 끝에 원래 좌표로 가는 직선을 덧붙이지 않는다(LegGeometry 계약).
     */
    static RoutingItinerary replaceLastLeg(RoutingItinerary it, RoutingLeg old, RoutingLeg walk, double newMeters) {
        int seconds = walk.rideDurationSeconds();
        Instant board = old.boardAt();
        Instant alight = board == null ? null : board.plusSeconds(seconds);
        RoutingLeg leg = new RoutingLeg(old.mode(), old.sourceDetailType(), old.feedId(), old.agencyId(),
                old.sourceRouteId(), old.sourceRouteName(), old.sourceRouteDirection(), old.tripId(), old.serviceDate(),
                board, alight, seconds, old.stops(), walk.walkSteps(), walk.geometry(), old.enrichment(), old.missing(),
                old.sourceRouteColor(), walk.distanceMeters() != null ? walk.distanceMeters() : newMeters,
                old.sourceRouteLongName(), old.patternCode(), old.trainKind(), old.alternatives());
        List<RoutingLeg> legs = new ArrayList<>(it.legs());
        legs.set(legs.size() - 1, leg);
        int delta = seconds - old.rideDurationSeconds();
        Instant arrival = it.staticArrivalAt() == null ? null : it.staticArrivalAt().plusSeconds(delta);
        return new RoutingItinerary(arrival, it.moveSeconds(), it.waitSeconds(), Math.max(0, it.walkSeconds() + delta),
                it.transferCount(), it.navigationSupported(), it.navigationBlockedReasons(), it.fare(), legs,
                it.generalizedCost());
    }

    private void recordDelta(double delta) {
        DistributionSummary.builder(DELTA).tag("direction", delta < 0 ? "shorter" : "longer")
                .register(registry).record(Math.abs(delta));
    }

    private static boolean matches(@Nullable String pattern, @Nullable String category) {
        return pattern != null && !pattern.isBlank() && category != null && !category.isBlank()
                && Pattern.compile(pattern).matcher(category).find();
    }

    private <T> Future<T> submit(Callable<T> task) {
        try {
            return executor().submit(task);
        } catch (RejectedExecutionException e) {
            return null;    // 대기열 포화 → await 에서 TIMEOUT
        }
    }

    private static <T> T await(@Nullable Future<T> f, long deadline) throws TimeoutException, ExecutionException {
        if (f == null) {
            throw new TimeoutException("rejected");
        }
        try {
            long remaining = deadline - System.nanoTime();
            if (remaining <= 0 && !f.isDone()) {
                f.cancel(true);
                throw new TimeoutException("deadline");
            }
            return f.get(Math.max(0, remaining), TimeUnit.NANOSECONDS);
        } catch (TimeoutException e) {
            f.cancel(true);
            throw e;
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            f.cancel(true);
            throw new TimeoutException("interrupted");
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
                                Thread t = new Thread(r, "dest-access-" + seq.incrementAndGet());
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
}
