package watoo.grd.nextroute.application.route.service;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import watoo.grd.nextroute.application.bus.dto.BusArrivalInfo;
import watoo.grd.nextroute.application.bus.dto.BusPositionInfo;
import watoo.grd.nextroute.application.route.config.MlPredictorProperties;
import watoo.grd.nextroute.application.route.config.TransferArrivalProperties;
import watoo.grd.nextroute.application.route.dto.*;
import watoo.grd.nextroute.application.route.observability.DegradeReason;
import watoo.grd.nextroute.application.route.observability.RouteSearchContext;
import watoo.grd.nextroute.application.route.observability.SearchComponent;
import watoo.grd.nextroute.application.route.port.out.MlArrivalPredictorPort;
import watoo.grd.nextroute.application.route.port.out.MlArrivalPredictorPort.MlFeatureVector;
import watoo.grd.nextroute.application.route.port.out.MlArrivalPredictorPort.MlPrediction;
import watoo.grd.nextroute.application.route.port.out.SearchTimeBusQueryPort;
import watoo.grd.nextroute.application.route.port.out.SearchTimeBusQueryPort.BusQueryResult;
import watoo.grd.nextroute.application.route.port.out.SearchTimeBusQueryPort.Outcome;
import watoo.grd.nextroute.application.route.service.TransferStopResolver.RouteResolution;
import watoo.grd.nextroute.application.route.service.TransferStopResolver.SeqResolution;
import watoo.grd.nextroute.application.route.service.TransferStopResolver.StopResolution;

import java.time.Duration;
import java.time.Instant;
import java.util.*;
import java.util.concurrent.TimeUnit;
import java.util.function.LongSupplier;
import java.util.stream.IntStream;

/**
 * 버스 승차 지점별 도착예측 보강.
 * dependency-aware wave fan-out: wave 내 항목은 병렬 dedupe, wave 간에는 직전 결과를 타임라인에 반영.
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class TransferArrivalEnricher {

    private static final int TRAFFIC_BUS = 2;
    private static final int TRAFFIC_WALK = 3;
    private static final long STALE_BEFORE_SEC = 120;
    private static final long STALE_AFTER_SEC = 60;

    private final TransferArrivalProperties props;
    private final MlPredictorProperties mlProps;
    private final SearchTimeBusQueryPort busPort;
    private final MlArrivalPredictorPort mlPort;
    private final TransferStopResolver resolver;
    private final MlFeatureVectorBuilder featureBuilder;
    private final PredictionSupportService predictionSupport;
    private final java.time.Clock clock;
    /** 경기·TAGO 도착 조회(search-regional-bus-wait PR-2). null 이면 지역 조회 없음(시험 대역). */
    private final SearchRegionalArrivalService regional;

    // ── 공개 API ────────────────────────────────────────────────────────────

    /**
     * 전체 검색 컨텍스트의 남은 예산과 이 단계 상한 중 짧은 값을 버스·ML 호출까지 전파하고,
     * 결과의 per-arrival {@link TransferArrival.Status}를 degradation으로 보고한다.
     */
    public RouteSearchResult enrich(RouteSearchResult result, Instant searchStartedAt,
                                    RouteSearchContext searchCtx) {
        long stageStartedNanos = System.nanoTime();
        long stageLimitMs = props.getDeadlineMs();
        LongSupplier remainingBudget = () -> {
            long requestRemaining = searchCtx.remainingMillis();
            if (stageLimitMs <= 0) return requestRemaining;
            long stageElapsedMs = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - stageStartedNanos);
            return Math.max(0, Math.min(requestRemaining, stageLimitMs - stageElapsedMs));
        };
        Enriched enriched = enrichInternal(result, searchStartedAt, remainingBudget, true);
        if (remainingBudget.getAsLong() <= 0) {
            searchCtx.degrade(SearchComponent.BUS_REALTIME, DegradeReason.TIMEOUT);
        }
        reportArrivalOutcomes(enriched.result(), searchCtx);
        return withoutEnded(enriched);
    }

    /**
     * 실시간이 "운행종료"라고 한 버스 구간을 지나는 경로를 뺀다(#400, 2026-10-13 사용자 결정 — 이 경우만 숨김 허용). 남은 경로 순서는
     * 그대로다. 실시간을 못 읽은 구간(경기·TAGO·차단·예산)은 판정 근거가 없어 남긴다.
     */
    private RouteSearchResult withoutEnded(Enriched enriched) {
        RouteSearchResult result = enriched.result();
        if (enriched.endedPaths().isEmpty()) {
            return result;
        }
        List<PathResult> kept = new ArrayList<>();
        int busCount = result.busCount();
        int subwayCount = result.subwayCount();
        for (int pi = 0; pi < result.paths().size(); pi++) {
            PathResult path = result.paths().get(pi);
            if (!enriched.endedPaths().contains(pi)) {
                kept.add(path);
                continue;
            }
            busCount--;
            if (path.subPaths().stream().anyMatch(sp -> sp.trafficType() == 1)) {
                subwayCount--;
            }
        }
        log.info("[RouteSearch] 운행 종료 경로 제외 hidden={} kept={} routes={}",
                enriched.endedPaths().size(), kept.size(), enriched.endedRoutes());
        return new RouteSearchResult(result.searchType(), Math.max(0, busCount), Math.max(0, subwayCount),
                result.trainCount(), result.airCount(), kept);
    }

    private void reportArrivalOutcomes(RouteSearchResult result, RouteSearchContext searchCtx) {
        if (result.paths() == null) return;
        result.paths().stream()
                .filter(p -> p.subPaths() != null)
                .flatMap(p -> p.subPaths().stream())
                .filter(sp -> sp.transferArrivals() != null && !sp.transferArrivals().isEmpty())
                .peek(sp -> searchCtx.requested(SearchComponent.BUS_REALTIME))
                .flatMap(sp -> sp.transferArrivals().stream())
                .forEach(arrival -> reportStatus(arrival.status(), searchCtx));
    }

    /** 정상 조회(버스가 실제로 없는 NO_VEHICLE 포함)는 degradation 이 아니다. */
    private void reportStatus(TransferArrival.Status status, RouteSearchContext searchCtx) {
        switch (status) {
            case AVAILABLE, ARRIVAL_TIME_APPROXIMATE, NO_VEHICLE, ARRIVAL_ONLY -> { }
            // 예산이 0 일 때만 생긴다 → enrich() 가 이미 BUS_REALTIME/TIMEOUT 으로 보고한다(단계 구분은 메트릭 stage)
            case PREDICTION_PENDING -> { }
            case DISABLED -> searchCtx.degrade(SearchComponent.BUS_REALTIME, DegradeReason.DISABLED);
            case BLOCKED -> searchCtx.degrade(SearchComponent.BUS_REALTIME, DegradeReason.BLOCKED);
            case LIMITED -> searchCtx.degrade(SearchComponent.BUS_REALTIME, DegradeReason.LIMITED);
            case STOP_MAPPING_FAILED -> searchCtx.degrade(SearchComponent.BUS_REALTIME, DegradeReason.NO_DATA);
            case MODEL_UNAVAILABLE, UNSUPPORTED_ROUTE ->
                    searchCtx.degrade(SearchComponent.ML, DegradeReason.NO_DATA);
            case UPSTREAM_UNAVAILABLE, ERROR ->
                    searchCtx.degrade(SearchComponent.BUS_REALTIME, DegradeReason.UPSTREAM_ERROR);
        }
    }

    public RouteSearchResult enrich(RouteSearchResult result, Instant searchStartedAt) {
        Instant deadline = props.getDeadlineMs() > 0
                ? clock.instant().plusMillis(props.getDeadlineMs())
                : null;
        return enrichInternal(result, searchStartedAt, () -> remainingMillis(deadline), false).result();
    }

    /** 보강 결과와, 실시간 운행종료 구간을 지나는 경로 인덱스. */
    private record Enriched(RouteSearchResult result, Set<Integer> endedPaths, List<String> endedRoutes) {
        static Enriched of(RouteSearchResult result) {
            return new Enriched(result, Set.of(), List.of());
        }
    }

    private Enriched enrichInternal(RouteSearchResult result, Instant searchStartedAt,
                                    LongSupplier remainingBudget, boolean requestBudgetAware) {
        if (result.paths() == null || result.paths().isEmpty()) return Enriched.of(result);

        List<SubPathCtx> all = collectContexts(result);
        if (all.isEmpty()) return Enriched.of(result);

        if (!props.isEnabled()) {
            return Enriched.of(rebuild(result, all, buildDisabledResults(all, searchStartedAt)));
        }

        // 정적 resolve (wave 무관)
        resolveStatic(all);

        int maxWave = all.stream().mapToInt(c -> c.waveIndex).max().orElse(-1);

        // pathIdx → (직전 wave 대표 lane 예측 도착시각, 직전 버스 subPath 인덱스, 대표 laneIndex, conditional)
        Map<Integer, PrevWaveInfo> prevWave = new HashMap<>();

        Map<Integer, Map<Integer, List<TransferArrival>>> resultMap = new HashMap<>();

        // 검색당 외부 호출 상한(provider fan-out cap). 0 이하면 무제한.
        java.util.concurrent.atomic.AtomicInteger callBudget = new java.util.concurrent.atomic.AtomicInteger(
                props.getMaxExternalCallsPerSearch() > 0 ? props.getMaxExternalCallsPerSearch() : Integer.MAX_VALUE);
        // 검색당 경기·TAGO 조회 상한(정류장·노선 단위). 0 이하 = 상한 없음 — 결과에 나온 지역 버스를 모두 묻는다(경로 수가 상한)
        java.util.concurrent.atomic.AtomicInteger regionalBudget = new java.util.concurrent.atomic.AtomicInteger(
                props.getRegionalMaxCallsPerSearch() > 0 ? props.getRegionalMaxCallsPerSearch() : Integer.MAX_VALUE);

        for (int wave = 0; wave <= maxWave; wave++) {
            int w = wave;
            List<SubPathCtx> waveCtxs = all.stream().filter(c -> c.waveIndex == w).toList();
            if (waveCtxs.isEmpty()) continue;

            if (remainingBudget.getAsLong() <= 0) {
                // deadline 초과 — 외부 호출 없이 이 wave 전부 ERROR
                fillError(waveCtxs, searchStartedAt, resultMap);
                continue;
            }

            processWave(wave, waveCtxs, result, searchStartedAt, prevWave, resultMap,
                    callBudget, regionalBudget, remainingBudget, requestBudgetAware);
        }

        Set<Integer> endedPaths = new TreeSet<>();
        List<String> endedRoutes = new ArrayList<>();
        for (SubPathCtx ctx : all) {
            if (isEnded(ctx, searchStartedAt)) {
                endedPaths.add(ctx.pathIdx);
                ctx.laneContexts.forEach(lc -> endedRoutes.add(lc.routeName != null ? lc.routeName : lc.routeId));
            }
        }
        return new Enriched(withoutEndedLanes(rebuild(result, all, resultMap), all, searchStartedAt),
                endedPaths, endedRoutes);
    }

    /**
     * 묶인 버스 중 실시간이 "운행종료"라고 한 노선을 그 구간에서 뺀다(2026-11-17 사용자 결정) — 탈 수 없는 버스를
     * 고르게 하지 않는다. 구간의 노선이 <b>전부</b> 끝났으면 건드리지 않는다(그 경로는 {@link #withoutEnded} 가 통째로 뺀다).
     * 실시간을 못 읽은 노선(경기·TAGO·차단·예산)은 판정 근거가 없어 남긴다.
     *
     * <p>lane 순번이 당겨지므로 그 순번을 가리키는 세 곳을 함께 고친다: 이 구간의 {@code transferArrivals[].laneIndex},
     * 다음 버스 구간의 {@code basisLaneIndex}(이 구간의 어느 버스를 탔다고 봤나), 앞 버스 구간의
     * {@code onwardWaits[].laneIndex}(이 구간의 어느 버스를 기다리나).
     */
    private RouteSearchResult withoutEndedLanes(RouteSearchResult result, List<SubPathCtx> all, Instant now) {
        // (경로, 구간) → 옛 lane 순번 → 새 순번(빠진 노선은 없음)
        Map<Integer, Map<Integer, Map<Integer, Integer>>> remaps = new HashMap<>();
        for (SubPathCtx ctx : all) {
            if (ctx.upstreamUnavailable || ctx.laneContexts.size() < 2) {
                continue;
            }
            Map<Integer, Integer> remap = new HashMap<>();
            int next = 0;
            for (LaneCtx lc : ctx.laneContexts) {
                boolean ended = lc.arrOutcome == Outcome.OK
                        && BusServiceEnded.isEnded(lc.arrMatched, now, ctx.estimatedUserArrivalAt);
                if (!ended) {
                    remap.put(lc.laneIdx, next++);
                }
            }
            if (!remap.isEmpty() && remap.size() < ctx.laneContexts.size()) {
                remaps.computeIfAbsent(ctx.pathIdx, k -> new HashMap<>()).put(ctx.subPathIdx, remap);
            }
        }
        if (remaps.isEmpty()) {
            return result;
        }
        List<PathResult> paths = new ArrayList<>(result.paths().size());
        for (int pi = 0; pi < result.paths().size(); pi++) {
            PathResult path = result.paths().get(pi);
            Map<Integer, Map<Integer, Integer>> byLeg = remaps.get(pi);
            if (byLeg == null) {
                paths.add(path);
                continue;
            }
            List<Integer> busLegs = new ArrayList<>();
            for (int si = 0; si < path.subPaths().size(); si++) {
                if (path.subPaths().get(si).trafficType() == TRAFFIC_BUS) {
                    busLegs.add(si);
                }
            }
            List<SubPathResult> subs = new ArrayList<>(path.subPaths());
            for (int b = 0; b < busLegs.size(); b++) {
                int si = busLegs.get(b);
                Map<Integer, Integer> own = byLeg.get(si);
                Map<Integer, Integer> prev = b > 0 ? byLeg.get(busLegs.get(b - 1)) : null;
                Map<Integer, Integer> following = b + 1 < busLegs.size() ? byLeg.get(busLegs.get(b + 1)) : null;
                if (own == null && prev == null && following == null) {
                    continue;
                }
                SubPathResult sp = subs.get(si);
                List<LaneResult> lanes = sp.lanes();
                if (own != null && lanes != null) {
                    List<LaneResult> kept = new ArrayList<>(own.size());
                    for (int i = 0; i < lanes.size(); i++) {
                        if (own.containsKey(i)) {
                            kept.add(lanes.get(i));
                        }
                    }
                    lanes = kept;
                }
                List<TransferArrival> arrivals = null;
                if (sp.transferArrivals() != null) {
                    arrivals = new ArrayList<>(sp.transferArrivals().size());
                    for (TransferArrival ta : sp.transferArrivals()) {
                        Integer lane = own == null ? Integer.valueOf(ta.laneIndex()) : own.get(ta.laneIndex());
                        if (lane == null) {
                            continue;   // 운행이 끝난 노선
                        }
                        Integer basis = ta.basisLaneIndex();
                        if (prev != null && basis != null) {
                            basis = prev.get(basis);
                        }
                        TransferArrival moved = ta.reindexed(lane, basis);
                        if (following != null && ta.onwardWaits() != null) {
                            List<OnwardWait> waits = new ArrayList<>();
                            for (OnwardWait w : ta.onwardWaits()) {
                                Integer to = following.get(w.laneIndex());
                                if (to != null) {
                                    waits.add(new OnwardWait(to, w.routeId(), w.userArrivalAt(),
                                            w.predictedArrivalAt(), w.waitSeconds(), w.source()));
                                }
                            }
                            moved = moved.withOnwardWaits(waits);
                        }
                        arrivals.add(moved);
                    }
                }
                subs.set(si, sp.withLanesAndTransferArrivals(lanes, arrivals));
            }
            paths.add(new PathResult(path.pathType(), path.info(), subs, path.laneGraphics()));
        }
        return new RouteSearchResult(result.searchType(), result.busCount(), result.subwayCount(),
                result.trainCount(), result.airCount(), paths);
    }

    /** 구간의 노선이 <b>전부</b> 실시간 운행종료일 때만 — 같은 정류장의 다른 노선이 살아 있으면 그걸 타면 된다. */
    private static boolean isEnded(SubPathCtx ctx, Instant now) {
        if (ctx.upstreamUnavailable || ctx.laneContexts.isEmpty()) {
            return false;
        }
        return ctx.laneContexts.stream().allMatch(lc -> lc.arrOutcome == Outcome.OK
                && BusServiceEnded.isEnded(lc.arrMatched, now, ctx.estimatedUserArrivalAt));
    }

    /**
     * 검색당 외부 호출 상한·deadline 내에서 도착정보 조회.
     * deadline 초과→ERROR, 상한 소진→LIMITED. cache hit은 provider 미호출이라 budget 복원.
     */
    private BusQueryResult<BusArrivalInfo> callArr(String stopId, String routeId, int ord,
                                                   java.util.concurrent.atomic.AtomicInteger callBudget,
                                                   LongSupplier remainingBudget,
                                                   boolean requestBudgetAware) {
        long remainingMs = remainingBudget.getAsLong();
        if (remainingMs <= 0) {
            log.debug("[TransferEnricher] deadline exceeded — skip arr {}:{}", stopId, routeId);
            return BusQueryResult.error();
        }
        if (callBudget.getAndDecrement() <= 0) {
            callBudget.incrementAndGet();
            log.debug("[TransferEnricher] per-search call budget exhausted — skip arr {}:{}", stopId, routeId);
            return BusQueryResult.limited();
        }
        BusQueryResult<BusArrivalInfo> r = requestBudgetAware
                ? busPort.getArrInfoByStop(stopId, routeId, ord, remainingMs)
                : busPort.getArrInfoByStop(stopId, routeId, ord);
        if (r.cacheHit()) callBudget.incrementAndGet();   // cache hit은 provider 호출 아님 → cap 미소모
        return r;
    }

    /**
     * 검색당 외부 호출 상한·deadline 내에서 위치정보 조회.
     * deadline 초과→ERROR, 상한 소진→LIMITED. cache hit은 budget 복원.
     */
    private BusQueryResult<BusPositionInfo> callPos(String routeId,
                                                    java.util.concurrent.atomic.AtomicInteger callBudget,
                                                    LongSupplier remainingBudget,
                                                    boolean requestBudgetAware) {
        long remainingMs = remainingBudget.getAsLong();
        if (remainingMs <= 0) {
            log.debug("[TransferEnricher] deadline exceeded — skip pos {}", routeId);
            return BusQueryResult.error();
        }
        if (callBudget.getAndDecrement() <= 0) {
            callBudget.incrementAndGet();
            log.debug("[TransferEnricher] per-search call budget exhausted — skip pos {}", routeId);
            return BusQueryResult.limited();
        }
        BusQueryResult<BusPositionInfo> r = requestBudgetAware
                ? busPort.getBusPosByRtid(routeId, remainingMs)
                : busPort.getBusPosByRtid(routeId);
        if (r.cacheHit()) callBudget.incrementAndGet();
        return r;
    }

    private TransferArrival.Status mapOutcome(Outcome outcome) {
        return switch (outcome) {
            case BLOCKED -> TransferArrival.Status.BLOCKED;
            case LIMITED -> TransferArrival.Status.LIMITED;
            default -> TransferArrival.Status.ERROR;
        };
    }

    private void fillError(List<SubPathCtx> ctxs, Instant calculatedAt,
                           Map<Integer, Map<Integer, List<TransferArrival>>> resultMap) {
        for (SubPathCtx ctx : ctxs) {
            List<TransferArrival> lanes = new ArrayList<>();
            for (LaneCtx lc : ctx.laneContexts) {
                lanes.add(noResult(lc.routeId, lc.laneIdx,
                        TransferArrival.Source.NONE, TransferArrival.Status.ERROR,
                        calculatedAt, null));
            }
            resultMap.computeIfAbsent(ctx.pathIdx, k -> new HashMap<>())
                    .put(ctx.subPathIdx, lanes);
        }
    }

    // ── 1단계: context 수집 ─────────────────────────────────────────────────

    private List<SubPathCtx> collectContexts(RouteSearchResult result) {
        List<SubPathCtx> list = new ArrayList<>();
        for (int pi = 0; pi < result.paths().size(); pi++) {
            PathResult path = result.paths().get(pi);
            if (path.subPaths() == null) continue;
            int busCount = 0;
            for (int si = 0; si < path.subPaths().size(); si++) {
                SubPathResult sp = path.subPaths().get(si);
                if (sp.trafficType() != TRAFFIC_BUS) continue;
                int lanes = sp.lanes() != null ? sp.lanes().size() : 0;
                if (lanes == 0) continue;
                SubPathCtx ctx = new SubPathCtx(pi, si, busCount, sp.lanes().size());
                list.add(ctx);
                busCount++;
            }
        }
        return list;
    }

    // ── 2단계: 정적 resolve ─────────────────────────────────────────────────

    private void resolveStatic(List<SubPathCtx> all) {
        for (SubPathCtx ctx : all) {
            // stopId는 context에서 직접 꺼내야 하므로 여기서는 준비만
            // 실제 resolve는 processWave에서 수행 (원본 subPath 접근 필요)
        }
    }

    // ── 3단계: wave 처리 ────────────────────────────────────────────────────

    private void processWave(
            int wave,
            List<SubPathCtx> waveCtxs,
            RouteSearchResult result,
            Instant searchStartedAt,
            Map<Integer, PrevWaveInfo> prevWave,
            Map<Integer, Map<Integer, List<TransferArrival>>> resultMap,
            java.util.concurrent.atomic.AtomicInteger callBudget,
            java.util.concurrent.atomic.AtomicInteger regionalBudget,
            LongSupplier remainingBudget,
            boolean requestBudgetAware) {

        Instant calculatedAt = searchStartedAt;

        // 3a: estimatedUserArrivalAt 계산
        for (SubPathCtx ctx : waveCtxs) {
            PathResult path = result.paths().get(ctx.pathIdx);
            SubPathResult busSubPath = path.subPaths().get(ctx.subPathIdx);

            if (wave == 0) {
                long sumSec = 0;
                boolean approx = false;
                for (int k = 0; k < ctx.subPathIdx; k++) {
                    SubPathResult sp = path.subPaths().get(k);
                    if (sp.trafficType() == 1) approx = true; // 지하철 대기시간 미반영
                    sumSec += travelSeconds(sp);
                }
                ctx.estimatedUserArrivalAt = searchStartedAt.plusSeconds(sumSec);
                ctx.precedingSubway = approx;
                ctx.basisLaneIndex = null;
                ctx.conditional = false;
            } else {
                PrevWaveInfo prev = prevWave.get(ctx.pathIdx);
                if (prev == null || !prev.boardable) {
                    ctx.upstreamUnavailable = true;
                    ctx.estimatedUserArrivalAt = searchStartedAt; // 사용 안 함
                    if (!props.isArrivalOnlyEnabled()) {
                        continue;
                    }
                    // 도착 시각은 모르지만 실시간 도착은 묻는다 → 3f 에서 ARRIVAL_ONLY(대기 계산 없음). 아래 정적 해석으로 간다
                } else {
                    // 직전 버스 ride time + 사이 이동 시간
                    SubPathResult prevBusSp = path.subPaths().get(prev.subPathIdx);
                    // 탄다고 본 lane(가장 먼저 오는 노선)의 탑승시간으로 잰다. 구간 sectionTime 은 대표 노선 값이라, 묶인 다른
                    // 노선이 먼저 오면 그 차만큼 환승 정류장 도착이 어긋난다(bus-lane-selection PR-1). 모르면 구간 값.
                    long sumSec = rideSeconds(prevBusSp, prev.basisLaneIndex);
                    for (int k = prev.subPathIdx + 1; k < ctx.subPathIdx; k++) {
                        sumSec += travelSeconds(path.subPaths().get(k));
                    }
                    ctx.estimatedUserArrivalAt = prev.predictedArrivalAt.plusSeconds(sumSec);
                    ctx.basisLaneIndex = prev.basisLaneIndex;
                    ctx.conditional = prev.conditional;
                }
            }

            // static resolve 실행 (subPath 접근 필요)
            SubPathResult sp = busSubPath;
            Optional<StopResolution> stopRes = resolver.resolveStop(sp.startLocalStationID());
            if (stopRes.isEmpty()) {
                ctx.stopId = null;
            } else {
                ctx.stopId = stopRes.get().stopId();
            }

            for (int li = 0; li < sp.lanes().size(); li++) {
                LaneResult lane = sp.lanes().get(li);
                LaneCtx lc = ctx.laneContexts.get(li);
                Optional<RouteResolution> routeRes = resolver.resolveRoute(lane.busLocalBlID(), lane.busNo());
                if (routeRes.isEmpty()) {
                    lc.routeId = null;
                    lc.routeName = null;
                    // 서울 노선이 아니면 경기·TAGO 로 묻는다(id 모양으로 판정)
                    if (regionalOn()) {
                        lc.regional = SearchRegionalArrivalService
                                .providerOf(lane.busLocalBlID(), sp.startLocalStationID()).orElse(null);
                        lc.regionalRouteId = lc.regional == null ? null : lane.busLocalBlID();
                        lc.regionalStopId = lc.regional == null ? null : sp.startLocalStationID();
                    }
                } else {
                    lc.routeId = routeRes.get().routeId();
                    lc.routeName = routeRes.get().routeName();
                    if (ctx.stopId != null && lc.routeId != null) {
                        SeqResolution seqRes = resolver.resolveSeq(lc.routeId, ctx.stopId);
                        lc.seqCandidates = seqRes.candidates();
                        // 사용자가 노선·정류장을 특정한 상황이라 seq는 단일. getArrInfoByRoute(ord) 입력으로 미리 확정.
                        lc.targetSeq = lc.seqCandidates.size() == 1 ? lc.seqCandidates.get(0) : null;
                    }
                }
            }
        }

        // 3b-0: 경기·TAGO 도착을 먼저 띄운다 — 서울 도착 조회(순차)와 겹쳐 돌게(search-regional-bus-wait PR-2)
        Map<String, SearchRegionalArrivalService.Pending> regionalPending = new HashMap<>();
        if (regionalOn()) {
            for (SubPathCtx ctx : waveCtxs) {
                if (ctx.upstreamUnavailable && !props.isArrivalOnlyEnabled()) continue;
                for (LaneCtx lc : ctx.laneContexts) {
                    if (lc.regional == null) continue;
                    String key = lc.regional + ":" + lc.regionalStopId + ":" + lc.regionalRouteId;
                    if (!regionalPending.containsKey(key)) {
                        if (regionalBudget.getAndDecrement() <= 0) continue;   // 검색당 상한 → 이 lane 은 기존 status
                        regionalPending.put(key, regional.start(lc.regional, lc.regionalRouteId, lc.regionalStopId));
                    }
                }
            }
        }
        long regionalDeadlineNanos = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(
                Math.max(0, Math.min(remainingBudget.getAsLong(), props.getRegionalTimeoutMs())));

        // 3b: arrival API 조회 — (stopId, routeId, ord) 단위 dedupe (정류장·노선·순번 특정 상황)
        Map<String, BusQueryResult<BusArrivalInfo>> arrCache = new HashMap<>();
        for (SubPathCtx ctx : waveCtxs) {
            if ((ctx.upstreamUnavailable && !props.isArrivalOnlyEnabled()) || ctx.stopId == null) continue;
            for (LaneCtx lc : ctx.laneContexts) {
                if (lc.routeId == null || lc.targetSeq == null) continue;  // seq 미확정 lane은 조회 불가
                String key = ctx.stopId + ":" + lc.routeId + ":" + lc.targetSeq;
                BusQueryResult<BusArrivalInfo> r = arrCache.get(key);
                if (r == null) {
                    r = callArr(ctx.stopId, lc.routeId, lc.targetSeq, callBudget,
                            remainingBudget, requestBudgetAware);
                    arrCache.put(key, r);
                }
                lc.arrOutcome = r.outcome();
                if (r.isOk()) {
                    lc.arrMatched = r.data().stream()
                            .filter(a -> lc.routeId.equals(a.routeId()))
                            .findFirst().orElse(null);
                }
            }
        }

        // 3b': 경기·TAGO 결과 — 3b-0 에서 띄운 조회를 남은 시간만큼 기다린다
        if (!regionalPending.isEmpty()) {
            Map<String, SearchRegionalArrivalService.Result> done = new HashMap<>();
            for (Map.Entry<String, SearchRegionalArrivalService.Pending> e : regionalPending.entrySet()) {
                long left = TimeUnit.NANOSECONDS.toMillis(regionalDeadlineNanos - System.nanoTime());
                SearchRegionalArrivalService.Result r = e.getValue().await(left);
                if (r.outcome() == SearchRegionalArrivalService.Outcome.TIMEOUT) {
                    regional.recordAbandoned(e.getValue().provider());
                }
                done.put(e.getKey(), r);
            }
            for (SubPathCtx ctx : waveCtxs) {
                for (LaneCtx lc : ctx.laneContexts) {
                    if (lc.regional == null) continue;
                    lc.regionalResult = done.get(lc.regional + ":" + lc.regionalStopId + ":" + lc.regionalRouteId);
                }
            }
        }

        // 3c: REALTIME 판정 + ML 후보 수집
        Set<String> mlRouteIds = new HashSet<>();
        for (SubPathCtx ctx : waveCtxs) {
            if (ctx.upstreamUnavailable) continue;
            for (LaneCtx lc : ctx.laneContexts) {
                if (lc.routeId == null) continue;
                if (lc.targetSeq == null) continue;              // 3f에서 STOP_MAPPING_FAILED
                if (lc.arrOutcome != Outcome.OK) continue;       // 3f에서 mapOutcome (차단/제한/오류)

                // REALTIME 판정 (응답은 해당 노선 1건)
                if (lc.arrMatched != null) {
                    Optional<Instant> realtimeAt = earliestRealtimeArrival(lc.arrMatched, ctx.estimatedUserArrivalAt);
                    if (realtimeAt.isPresent()) {
                        String vehicleId = pickVehicleId(lc.arrMatched, realtimeAt.get());
                        lc.realtimeResult = buildAvailable(
                                lc.routeId, lc.laneIdx,
                                TransferArrival.Source.REALTIME,
                                calculatedAt, ctx.estimatedUserArrivalAt, realtimeAt.get(),
                                vehicleId, null,
                                ctx.basisLaneIndex, ctx.conditional, ctx.precedingSubway);
                        // 묶인 다른 버스를 타면 더 늦게 닿는다 — 그 시각이 실시간(다음 두 대) 밖이면 모델로 잰다
                        if (mlProps.isEnabled() && needsModelForOnward(lc, onwardUserArrivals(ctx, result, prevWave.get(ctx.pathIdx), resultMap))
                                && predictionSupport.support(lc.routeId) != PredictionSupportService.Support.UNSUPPORTED) {
                            lc.modelForOnward = true;
                            mlRouteIds.add(lc.routeId);
                        }
                        continue;
                    }
                }

                // ML 후보: 모델 미지원(UNSUPPORTED)만 제외. 수집 대상과 무관 — 로테이션으로 빠진 노선도
                // 모델에 학습돼 있으면 포함. 캐시 미적재(UNKNOWN)는 serving 권위에 위임해 시도한다.
                if (predictionSupport.support(lc.routeId) != PredictionSupportService.Support.UNSUPPORTED) {
                    mlRouteIds.add(lc.routeId);
                } else {
                    lc.unsupportedRoute = true;
                }
            }
        }

        // 3d: position API dedupe (ML 후보 routeId만). ML 꺼져 있으면 조회 불필요(MODEL_UNAVAILABLE 확정)
        Map<String, List<BusPositionInfo>> positionMap = new HashMap<>();
        Map<String, Outcome> positionOutcomeMap = new HashMap<>();
        // 예산이 끝나 위치를 못 받은 노선(건너뜀·시간 초과). 조회 오류와 달리 앱이 다시 물으면 답이 나올 수 있다 → PREDICTION_PENDING
        Set<String> positionCutRoutes = new HashSet<>();
        if (mlProps.isEnabled()) {
            for (String routeId : mlRouteIds) {
                BusQueryResult<BusPositionInfo> posRes = callPos(routeId, callBudget,
                        remainingBudget, requestBudgetAware);
                positionMap.put(routeId, posRes.data());
                positionOutcomeMap.put(routeId, posRes.outcome());
                if (posRes.outcome() == Outcome.ERROR && remainingBudget.getAsLong() <= 0) {
                    positionCutRoutes.add(routeId);
                }
            }
        }

        // 3e: ML feature + batch call
        List<MlFeatureVector> mlVectors = new ArrayList<>();
        // requestId: pathIdx:subPathIdx:laneIdx:vehicleId
        for (SubPathCtx ctx : waveCtxs) {
            if (ctx.upstreamUnavailable) continue;
            for (LaneCtx lc : ctx.laneContexts) {
                if ((lc.realtimeResult != null && !lc.modelForOnward) || lc.routeId == null
                        || predictionSupport.support(lc.routeId) == PredictionSupportService.Support.UNSUPPORTED) continue;
                if (lc.targetSeq == null || lc.arrOutcome != Outcome.OK) continue;

                List<BusPositionInfo> positions = positionMap.getOrDefault(lc.routeId, List.of());
                for (BusPositionInfo pos : positions) {
                    if (!isValidVehicle(pos, lc.targetSeq, calculatedAt)) continue;
                    String reqId = ctx.pathIdx + ":" + ctx.subPathIdx + ":" + lc.laneIdx + ":" + pos.vehicleId();
                    featureBuilder.build(reqId, pos, lc.targetSeq, lc.routeId)
                            .ifPresent(mlVectors::add);
                }
            }
        }

        Map<String, MlPrediction> mlResults = new HashMap<>();
        // 예산이 끝나 예측을 못 붙였다(건너뜀·시간 초과) → 유효 차량이 있던 lane 은 PREDICTION_PENDING.
        // 예산이 남았는데 실패(ml-serve 5xx·연결 거부) → MODEL_UNAVAILABLE. 다시 물어도 같은 답이라 앱을 부르지 않는다.
        boolean mlCut = false;
        boolean mlFailed = false;
        if (!mlVectors.isEmpty() && mlProps.isEnabled()) {
            long remainingMs = remainingBudget.getAsLong();
            try {
                if (remainingMs > 0) {
                    List<MlPrediction> predictions = requestBudgetAware
                            ? mlPort.predict(mlVectors, remainingMs)
                            : mlPort.predict(mlVectors);
                    predictions.forEach(p -> mlResults.put(p.requestId(), p));
                } else {
                    mlCut = true;
                }
            } catch (Exception e) {
                if (remainingBudget.getAsLong() <= 0) {
                    mlCut = true;
                } else {
                    mlFailed = true;
                }
                log.warn("[TransferEnricher] ML predict failed remainingMs={}: {}", remainingMs, e.getMessage());
            }
        }

        // 3e': lane 마다 모델이 본 차량별 도착 시각 — 다음 환승 대기(onwardWaits)가 실시간 밖일 때 쓴다
        if (!mlResults.isEmpty()) {
            for (SubPathCtx ctx : waveCtxs) {
                for (LaneCtx lc : ctx.laneContexts) {
                    if (lc.routeId == null || lc.targetSeq == null) continue;
                    lc.modelArrivals = modelArrivals(ctx, lc, positionMap, mlResults, calculatedAt);
                }
            }
        }

        // 3f: 결과 확정
        Map<Integer, Instant> pathBestArrivalThisWave = new HashMap<>();
        Map<Integer, Integer> pathBestLaneThisWave = new HashMap<>();
        Map<Integer, Boolean> pathConditionalThisWave = new HashMap<>();
        Map<Integer, Boolean> pathBoardableThisWave = new HashMap<>();

        for (SubPathCtx ctx : waveCtxs) {
            List<TransferArrival> laneResults = new ArrayList<>();

            if (ctx.upstreamUnavailable) {
                for (LaneCtx lc : ctx.laneContexts) {
                    // 도착 시각을 모른다 — 실시간 도착이 있으면 그것만 싣고(대기 없음), 없으면 앞 버스 결과 없음
                    Optional<Instant> next = props.isArrivalOnlyEnabled() ? nextArrival(lc, calculatedAt) : Optional.empty();
                    laneResults.add(next.isPresent()
                            ? new TransferArrival(lc.regional != null ? lc.regionalRouteId : lc.routeId, lc.laneIdx,
                                    TransferArrival.Source.REALTIME, TransferArrival.Status.ARRIVAL_ONLY,
                                    calculatedAt, null, next.get(), null, null, null, null, true)
                            : noResult(lc.routeId, lc.laneIdx,
                                    TransferArrival.Source.NONE, TransferArrival.Status.UPSTREAM_UNAVAILABLE,
                                    calculatedAt, ctx.estimatedUserArrivalAt));
                }
                resultMap.computeIfAbsent(ctx.pathIdx, k -> new HashMap<>())
                        .put(ctx.subPathIdx, laneResults);
                continue;
            }

            for (LaneCtx lc : ctx.laneContexts) {
                TransferArrival ta;

                if (lc.regional != null && lc.regionalResult != null) {
                    ta = regionalResult(ctx, lc, calculatedAt);
                } else if (ctx.stopId == null) {
                    ta = noResult(lc.routeId, lc.laneIdx,
                            TransferArrival.Source.NONE, TransferArrival.Status.STOP_MAPPING_FAILED,
                            calculatedAt, ctx.estimatedUserArrivalAt);
                } else if (lc.routeId == null) {
                    ta = noResult(null, lc.laneIdx,
                            TransferArrival.Source.NONE, TransferArrival.Status.UNSUPPORTED_ROUTE,
                            calculatedAt, ctx.estimatedUserArrivalAt);
                } else if (lc.targetSeq == null) {
                    // seq 유일 확정 실패 — getArrInfoByRoute(ord) 호출 불가
                    ta = noResult(lc.routeId, lc.laneIdx,
                            TransferArrival.Source.NONE, TransferArrival.Status.STOP_MAPPING_FAILED,
                            calculatedAt, ctx.estimatedUserArrivalAt);
                } else if (lc.arrOutcome != Outcome.OK) {
                    // 도착 조회 차단/제한/오류 — "버스 없음"과 구분
                    ta = noResult(lc.routeId, lc.laneIdx,
                            TransferArrival.Source.NONE, mapOutcome(lc.arrOutcome),
                            calculatedAt, ctx.estimatedUserArrivalAt);
                } else if (lc.realtimeResult != null) {
                    ta = lc.realtimeResult;
                } else if (lc.unsupportedRoute) {
                    ta = noResult(lc.routeId, lc.laneIdx,
                            TransferArrival.Source.NONE, TransferArrival.Status.UNSUPPORTED_ROUTE,
                            calculatedAt, ctx.estimatedUserArrivalAt);
                } else if (!mlProps.isEnabled()) {
                    ta = noResult(lc.routeId, lc.laneIdx,
                            TransferArrival.Source.NONE, TransferArrival.Status.MODEL_UNAVAILABLE,
                            calculatedAt, ctx.estimatedUserArrivalAt);
                } else if (positionCutRoutes.contains(lc.routeId)) {
                    ta = pendingResult(ctx, lc, calculatedAt, "position");
                } else if (positionOutcomeMap.getOrDefault(lc.routeId, Outcome.OK) != Outcome.OK) {
                    // position 조회 차단/제한/오류 — MODEL 분기 불가
                    ta = noResult(lc.routeId, lc.laneIdx,
                            TransferArrival.Source.NONE, mapOutcome(positionOutcomeMap.get(lc.routeId)),
                            calculatedAt, ctx.estimatedUserArrivalAt);
                } else {
                    // ML 결과에서 가장 이른 boardable 차량 탐색
                    ta = pickMlResult(ctx, lc, positionMap, mlResults, mlCut, mlFailed, calculatedAt);
                }

                laneResults.add(ta);
            }

            resultMap.computeIfAbsent(ctx.pathIdx, k -> new HashMap<>())
                    .put(ctx.subPathIdx, laneResults);

            // 앞 버스 구간의 lane 마다 "그 버스를 타면 여기서 얼마나 기다리나"를 붙인다
            attachOnwardWaits(ctx, result, prevWave.get(ctx.pathIdx), resultMap);

            // 다음 wave 타임라인 업데이트
            updatePrevWave(ctx.pathIdx, ctx.subPathIdx, laneResults,
                    pathBestArrivalThisWave, pathBestLaneThisWave,
                    pathConditionalThisWave, pathBoardableThisWave);
        }

        // prevWave 갱신
        for (SubPathCtx ctx : waveCtxs) {
            Instant best = pathBestArrivalThisWave.get(ctx.pathIdx);
            boolean boardable = Boolean.TRUE.equals(pathBoardableThisWave.get(ctx.pathIdx));
            Integer bestLane = pathBestLaneThisWave.get(ctx.pathIdx);
            boolean conditional = Boolean.TRUE.equals(pathConditionalThisWave.get(ctx.pathIdx));
            prevWave.put(ctx.pathIdx, new PrevWaveInfo(
                    boardable ? best : null, ctx.subPathIdx, bestLane, conditional, boardable));
        }
    }

    private long remainingMillis(Instant deadline) {
        if (deadline == null) return Long.MAX_VALUE;
        long millis = Duration.between(clock.instant(), deadline).toMillis();
        return Math.max(0, millis);
    }

    // ── 헬퍼 ────────────────────────────────────────────────────────────────

    /**
     * 앞 버스 구간의 탈 수 있는 lane 마다, 그 버스를 타고 이 정류장에 닿은 뒤 lane 별 대기를 계산해 앞 구간 결과에 붙인다
     * (bus-lane-selection). 이 구간의 {@code transferArrivals} 는 가장 먼저 오는 lane 을 탔다고 본 값 하나뿐이라, 묶인 다른
     * 버스를 탈 때의 환승 대기는 여기서만 알 수 있다. 먼저 이 구간 lane 들이 이미 받은 도착 정보(서울 실시간
     * {@code arrMatched}, 경기·TAGO {@code regionalResult})로 잰다. 그 정보는 <b>다음 한두 대</b>뿐이라 닿는 시각이 그 뒤면
     * 서울 노선은 <b>도착 예측 모델</b>(운행 중인 차량별 예측, {@code modelArrivals})로 잰다 — 대표 lane 의 환승 대기와 같은
     * 순서다. 둘 다 없으면 대기를 모른다(null) — 차가 없다는 뜻이 아니다.
     */
    private void attachOnwardWaits(SubPathCtx ctx, RouteSearchResult result, PrevWaveInfo prev,
                                   Map<Integer, Map<Integer, List<TransferArrival>>> resultMap) {
        Map<Integer, Instant> userArrivals = onwardUserArrivals(ctx, result, prev, resultMap);
        if (userArrivals.isEmpty()) {
            return;
        }
        Map<Integer, List<TransferArrival>> byPath = resultMap.get(ctx.pathIdx);
        List<TransferArrival> prevLanes = byPath.get(prev.subPathIdx);
        List<TransferArrival> updated = new ArrayList<>(prevLanes.size());
        for (int i = 0; i < prevLanes.size(); i++) {
            TransferArrival prevLane = prevLanes.get(i);
            Instant userAt = userArrivals.get(i);
            if (userAt == null) {
                updated.add(prevLane);
                continue;
            }
            List<OnwardWait> waits = new ArrayList<>(ctx.laneContexts.size());
            for (LaneCtx lc : ctx.laneContexts) {
                Optional<Instant> realtime = realtimeAfter(lc, userAt);
                // 실시간 밖이면 모델 — 운행 중인 차량별 예측 중 닿은 뒤 가장 먼저 오는 차
                Optional<Instant> model = realtime.isPresent() || lc.regional != null
                        ? Optional.empty()
                        : lc.modelArrivals.stream().filter(at -> !at.isBefore(userAt)).min(Instant::compareTo);
                Optional<Instant> next = realtime.isPresent() ? realtime : model;
                waits.add(new OnwardWait(lc.laneIdx, lc.regional != null ? lc.regionalRouteId : lc.routeId, userAt,
                        next.orElse(null),
                        next.map(at -> Math.max(0, Duration.between(userAt, at).toSeconds())).orElse(null),
                        realtime.isPresent() ? TransferArrival.Source.REALTIME
                                : model.isPresent() ? TransferArrival.Source.MODEL : null));
            }
            updated.add(prevLane.withOnwardWaits(waits));
        }
        byPath.put(prev.subPathIdx, updated);
    }

    /**
     * 앞 버스 구간의 lane 순번(목록 위치) → 그 버스를 타고 이 정류장에 닿는 시각. 탈 수 없는 lane 은 없다.
     * 앞 구간이 없거나 도착 시각을 모르면 빈 맵.
     */
    private Map<Integer, Instant> onwardUserArrivals(SubPathCtx ctx, RouteSearchResult result, PrevWaveInfo prev,
                                                     Map<Integer, Map<Integer, List<TransferArrival>>> resultMap) {
        if (prev == null || ctx.upstreamUnavailable) {
            return Map.of();
        }
        Map<Integer, List<TransferArrival>> byPath = resultMap.get(ctx.pathIdx);
        List<TransferArrival> prevLanes = byPath == null ? null : byPath.get(prev.subPathIdx);
        if (prevLanes == null || prevLanes.isEmpty()) {
            return Map.of();
        }
        PathResult path = result.paths().get(ctx.pathIdx);
        SubPathResult prevBusSp = path.subPaths().get(prev.subPathIdx);
        long betweenSec = 0;
        for (int k = prev.subPathIdx + 1; k < ctx.subPathIdx; k++) {
            betweenSec += travelSeconds(path.subPaths().get(k));
        }
        Map<Integer, Instant> arrivals = new HashMap<>();
        for (int i = 0; i < prevLanes.size(); i++) {
            TransferArrival prevLane = prevLanes.get(i);
            boolean boardable = prevLane.predictedArrivalAt() != null
                    && (prevLane.status() == TransferArrival.Status.AVAILABLE
                        || prevLane.status() == TransferArrival.Status.ARRIVAL_TIME_APPROXIMATE);
            if (boardable) {
                arrivals.put(i, prevLane.predictedArrivalAt()
                        .plusSeconds(rideSeconds(prevBusSp, prevLane.laneIndex()) + betweenSec));
            }
        }
        return arrivals;
    }

    /** 서울은 실시간 도착, 경기·TAGO 는 이미 받은 조회 결과 — 둘 다 다음 한두 대만 안다. */
    private Optional<Instant> realtimeAfter(LaneCtx lc, Instant userAt) {
        if (lc.regional != null) {
            return lc.regionalResult == null ? Optional.empty() : lc.regionalResult.boardableAt(userAt);
        }
        return lc.arrMatched == null ? Optional.empty() : earliestRealtimeArrival(lc.arrMatched, userAt);
    }

    /** 묶인 다른 버스로 닿는 시각 중 실시간이 못 덮는 것이 있나(서울 lane 만 — 모델은 서울 노선만 안다). */
    private boolean needsModelForOnward(LaneCtx lc, Map<Integer, Instant> userArrivals) {
        if (lc.regional != null) {
            return false;
        }
        return userArrivals.values().stream().anyMatch(userAt -> realtimeAfter(lc, userAt).isEmpty());
    }

    /** 모델이 본 이 lane 의 차량별 도착 시각(운행 중이고 아직 이 정류장 전인 차량만). */
    private List<Instant> modelArrivals(SubPathCtx ctx, LaneCtx lc, Map<String, List<BusPositionInfo>> positionMap,
                                        Map<String, MlPrediction> mlResults, Instant calculatedAt) {
        List<Instant> arrivals = new ArrayList<>();
        for (BusPositionInfo pos : positionMap.getOrDefault(lc.routeId, List.of())) {
            if (!isValidVehicle(pos, lc.targetSeq, calculatedAt)) continue;
            MlPrediction pred = mlResults.get(ctx.pathIdx + ":" + ctx.subPathIdx + ":" + lc.laneIdx + ":" + pos.vehicleId());
            if (pred == null || pred.status() != MlArrivalPredictorPort.MlPredictionStatus.AVAILABLE
                    || pred.secondsToArrival() == null) continue;
            BusTimeParser.parse(pos.dataTm())
                    .ifPresent(snap -> arrivals.add(snap.plusSeconds(pred.secondsToArrival().longValue())));
        }
        return arrivals;
    }

    /** 버스 구간을 laneIndex 노선으로 타는 시간(초). 그 노선 값을 모르면 구간 값(대표 노선). */
    static long rideSeconds(SubPathResult busSp, Integer laneIndex) {
        if (laneIndex != null && busSp.lanes() != null && laneIndex >= 0 && laneIndex < busSp.lanes().size()) {
            Integer lane = busSp.lanes().get(laneIndex).rideSeconds();
            if (lane != null && lane > 0) {
                return lane;
            }
        }
        return busSp.sectionTime() * 60L;
    }

    private long travelSeconds(SubPathResult sp) {
        if (sp.trafficType() == TRAFFIC_WALK && sp.walkTotalTimeSeconds() != null) {
            return sp.walkTotalTimeSeconds();
        }
        return sp.sectionTime() * 60L;
    }

    private Optional<Instant> earliestRealtimeArrival(BusArrivalInfo ai, Instant userAt) {
        return RealtimeArrivalCalculator.earliest(ai, userAt);
    }

    private String pickVehicleId(BusArrivalInfo ai, Instant realtimeAt) {
        Optional<Instant> mkTm = BusTimeParser.parse(ai.dataTimestamp());
        if (mkTm.isEmpty()) return null;
        Instant base = mkTm.get();
        if (ai.sectionTime1() != null && base.plusSeconds(ai.sectionTime1()).equals(realtimeAt)) return ai.vehicleId1();
        if (ai.sectionTime2() != null && base.plusSeconds(ai.sectionTime2()).equals(realtimeAt)) return ai.vehicleId2();
        return null;
    }

    private boolean isValidVehicle(BusPositionInfo pos, int targetSeq, Instant calculatedAt) {
        if (!"1".equals(pos.isRunYn())) return false;
        if (pos.sectionOrder() == null || pos.dataTm() == null) return false;
        if (pos.sectionOrder() > targetSeq) return false;
        Optional<Instant> snapOpt = BusTimeParser.parse(pos.dataTm());
        if (snapOpt.isEmpty()) return false;
        Instant snap = snapOpt.get();
        return !snap.isBefore(calculatedAt.minusSeconds(STALE_BEFORE_SEC))
                && !snap.isAfter(calculatedAt.plusSeconds(STALE_AFTER_SEC));
    }

    private TransferArrival pickMlResult(
            SubPathCtx ctx, LaneCtx lc,
            Map<String, List<BusPositionInfo>> positionMap,
            Map<String, MlPrediction> mlResults,
            boolean mlCut,
            boolean mlFailed,
            Instant calculatedAt) {

        List<BusPositionInfo> positions = positionMap.getOrDefault(lc.routeId, List.of());
        if (positions.isEmpty()) {
            return noResult(lc.routeId, lc.laneIdx,
                    TransferArrival.Source.MODEL, TransferArrival.Status.NO_VEHICLE,
                    calculatedAt, ctx.estimatedUserArrivalAt);
        }

        Instant bestArrival = null;
        String bestVehicle = null;
        String bestModelVersion = null;
        boolean anyValidVehicle = false;

        for (BusPositionInfo pos : positions) {
            if (!isValidVehicle(pos, lc.targetSeq, calculatedAt)) continue;
            anyValidVehicle = true;
            String reqId = ctx.pathIdx + ":" + ctx.subPathIdx + ":" + lc.laneIdx + ":" + pos.vehicleId();
            MlPrediction pred = mlResults.get(reqId);
            if (pred == null) continue;
            if (pred.status() != MlArrivalPredictorPort.MlPredictionStatus.AVAILABLE) continue;
            if (pred.secondsToArrival() == null) continue;

            Optional<Instant> snapOpt = BusTimeParser.parse(pos.dataTm());
            if (snapOpt.isEmpty()) continue;
            Instant modelAt = snapOpt.get().plusSeconds(pred.secondsToArrival().longValue());
            if (modelAt.isBefore(ctx.estimatedUserArrivalAt)) continue;
            if (bestArrival == null || modelAt.isBefore(bestArrival)) {
                bestArrival = modelAt;
                bestVehicle = pos.vehicleId();
                bestModelVersion = pred.modelVersion();
            }
        }

        if (bestArrival == null) {
            if (mlCut && anyValidVehicle) {
                return pendingResult(ctx, lc, calculatedAt, "ml");
            }
            if (mlFailed && anyValidVehicle) {
                return noResult(lc.routeId, lc.laneIdx,
                        TransferArrival.Source.NONE, TransferArrival.Status.MODEL_UNAVAILABLE,
                        calculatedAt, ctx.estimatedUserArrivalAt);
            }
            return noResult(lc.routeId, lc.laneIdx,
                    TransferArrival.Source.MODEL, TransferArrival.Status.NO_VEHICLE,
                    calculatedAt, ctx.estimatedUserArrivalAt);
        }

        return buildAvailable(lc.routeId, lc.laneIdx,
                TransferArrival.Source.MODEL,
                calculatedAt, ctx.estimatedUserArrivalAt, bestArrival,
                bestVehicle, bestModelVersion,
                ctx.basisLaneIndex, ctx.conditional, ctx.precedingSubway);
    }

    private boolean regionalOn() {
        return regional != null && regional.enabled();
    }

    /** 지금부터 가장 이른 도착(서울 실시간 또는 경기·TAGO). ARRIVAL_ONLY 용. */
    private Optional<Instant> nextArrival(LaneCtx lc, Instant now) {
        if (lc.regional != null) {
            return lc.regionalResult == null ? Optional.empty() : lc.regionalResult.boardableAt(now);
        }
        return lc.arrMatched == null ? Optional.empty() : earliestRealtimeArrival(lc.arrMatched, now);
    }

    /** 경기·TAGO 조회 결과 → lane 결과. 정류장 도착 시각 뒤 첫 버스가 있으면 실시간 대기(다음 버스 계산에도 쓰인다). */
    private TransferArrival regionalResult(SubPathCtx ctx, LaneCtx lc, Instant calculatedAt) {
        SearchRegionalArrivalService.Result r = lc.regionalResult;
        return switch (r.outcome()) {
            case OK -> r.boardableAt(ctx.estimatedUserArrivalAt)
                    .map(at -> buildAvailable(lc.regionalRouteId, lc.laneIdx, TransferArrival.Source.REALTIME,
                            calculatedAt, ctx.estimatedUserArrivalAt, at, null, null,
                            ctx.basisLaneIndex, ctx.conditional, ctx.precedingSubway))
                    .orElseGet(() -> noResult(lc.regionalRouteId, lc.laneIdx, TransferArrival.Source.NONE,
                            TransferArrival.Status.NO_VEHICLE, calculatedAt, ctx.estimatedUserArrivalAt));
            case LIMITED -> noResult(lc.regionalRouteId, lc.laneIdx, TransferArrival.Source.NONE,
                    TransferArrival.Status.LIMITED, calculatedAt, ctx.estimatedUserArrivalAt);
            case ERROR, TIMEOUT -> noResult(lc.regionalRouteId, lc.laneIdx, TransferArrival.Source.NONE,
                    TransferArrival.Status.ERROR, calculatedAt, ctx.estimatedUserArrivalAt);
        };
    }

    private TransferArrival buildAvailable(
            String routeId, int laneIdx, TransferArrival.Source source,
            Instant calculatedAt, Instant userAt, Instant predictedAt,
            String vehicleId, String modelVersion,
            Integer basisLaneIndex, boolean conditional, boolean precedingSubway) {

        long waitSec = Math.max(0, Duration.between(userAt, predictedAt).toSeconds());
        TransferArrival.Status status = precedingSubway
                ? TransferArrival.Status.ARRIVAL_TIME_APPROXIMATE
                : TransferArrival.Status.AVAILABLE;
        return new TransferArrival(routeId, laneIdx, source, status,
                calculatedAt, userAt, predictedAt, waitSec,
                vehicleId, modelVersion, basisLaneIndex, conditional);
    }

    /** 예산이 끝나 못 채운 lane. stage = position|ml (메트릭 transfer_arrival_pending_total). */
    private TransferArrival pendingResult(SubPathCtx ctx, LaneCtx lc, Instant calculatedAt, String stage) {
        io.micrometer.core.instrument.Metrics.counter("transfer.arrival.pending", "stage", stage).increment();
        return TransferArrival.pending(lc.routeId, lc.laneIdx, calculatedAt, ctx.estimatedUserArrivalAt,
                ctx.basisLaneIndex, ctx.conditional, ctx.stopId, lc.targetSeq);
    }

    private TransferArrival noResult(String routeId, int laneIdx,
                                     TransferArrival.Source source, TransferArrival.Status status,
                                     Instant calculatedAt, Instant userAt) {
        return new TransferArrival(routeId, laneIdx, source, status,
                calculatedAt, userAt, null, null, null, null, null, null);
    }

    private void updatePrevWave(
            int pathIdx, int subPathIdx,
            List<TransferArrival> laneResults,
            Map<Integer, Instant> bestArrival,
            Map<Integer, Integer> bestLane,
            Map<Integer, Boolean> conditional,
            Map<Integer, Boolean> boardable) {

        List<TransferArrival> boardables = laneResults.stream()
                .filter(TransferArrival::isBoardable)
                .toList();

        if (boardables.isEmpty()) {
            boardable.put(pathIdx, false);
            return;
        }

        boardable.put(pathIdx, true);
        conditional.put(pathIdx, boardables.size() > 1);

        TransferArrival rep = boardables.stream()
                .min(Comparator.comparing(TransferArrival::predictedArrivalAt))
                .orElseThrow();
        bestArrival.put(pathIdx, rep.predictedArrivalAt());
        bestLane.put(pathIdx, rep.laneIndex());
    }

    // ── DISABLED 처리 ────────────────────────────────────────────────────────

    private Map<Integer, Map<Integer, List<TransferArrival>>> buildDisabledResults(
            List<SubPathCtx> all, Instant calculatedAt) {
        Map<Integer, Map<Integer, List<TransferArrival>>> map = new HashMap<>();
        for (SubPathCtx ctx : all) {
            List<TransferArrival> laneResults = IntStream.range(0, ctx.laneCount)
                    .mapToObj(li -> new TransferArrival(
                            null, li, TransferArrival.Source.NONE, TransferArrival.Status.DISABLED,
                            calculatedAt, null, null, null, null, null, null, null))
                    .toList();
            map.computeIfAbsent(ctx.pathIdx, k -> new HashMap<>())
                    .put(ctx.subPathIdx, laneResults);
        }
        return map;
    }

    // ── 재구성 ───────────────────────────────────────────────────────────────

    private RouteSearchResult rebuild(
            RouteSearchResult original,
            List<SubPathCtx> contexts,
            Map<Integer, Map<Integer, List<TransferArrival>>> resultMap) {

        // path별 subPath 오버라이드 맵
        Map<Integer, Map<Integer, List<TransferArrival>>> overrides = resultMap;

        List<PathResult> newPaths = new ArrayList<>(original.paths().size());
        for (int pi = 0; pi < original.paths().size(); pi++) {
            PathResult path = original.paths().get(pi);
            Map<Integer, List<TransferArrival>> pathOverrides = overrides.get(pi);

            if (pathOverrides == null || pathOverrides.isEmpty()) {
                newPaths.add(path);
                continue;
            }

            List<SubPathResult> newSubs = new ArrayList<>(path.subPaths().size());
            for (int si = 0; si < path.subPaths().size(); si++) {
                SubPathResult sp = path.subPaths().get(si);
                List<TransferArrival> arrivals = pathOverrides.get(si);
                if (arrivals == null) {
                    newSubs.add(sp);
                } else {
                    newSubs.add(withTransferArrivals(sp, arrivals));
                }
            }
            newPaths.add(new PathResult(path.pathType(), path.info(), newSubs, path.laneGraphics()));
        }

        return new RouteSearchResult(
                original.searchType(), original.busCount(), original.subwayCount(),
                original.trainCount(), original.airCount(), newPaths);
    }

    private SubPathResult withTransferArrivals(SubPathResult sp, List<TransferArrival> arrivals) {
        return new SubPathResult(
                sp.trafficType(), sp.sectionTime(), sp.distance(),
                sp.lanes(), sp.stations(), sp.startName(), sp.endName(),
                sp.startX(), sp.startY(), sp.endX(), sp.endY(),
                sp.trainType(), sp.payment(), sp.startId(), sp.way(), sp.wayCode(),
                sp.polyline(),
                sp.startExitNo(), sp.startExitX(), sp.startExitY(),
                sp.endExitNo(), sp.endExitX(), sp.endExitY(),
                sp.walkSteps(),
                sp.startLocalStationID(), sp.endLocalStationID(),
                sp.startArsID(), sp.endArsID(), sp.endID(),
                sp.walkTotalTimeSeconds(), arrivals, sp.trainKind(),
                sp.plannedBoardAt(), sp.plannedAlightAt(), sp.plannedWaitSeconds()
        );
    }

    // ── 내부 상태 클래스 ──────────────────────────────────────────────────────

    static class SubPathCtx {
        final int pathIdx, subPathIdx, waveIndex, laneCount;
        String stopId;
        Instant estimatedUserArrivalAt;
        Integer basisLaneIndex;
        boolean conditional;
        boolean upstreamUnavailable;
        boolean precedingSubway;
        final List<LaneCtx> laneContexts;

        SubPathCtx(int pathIdx, int subPathIdx, int waveIndex, int laneCount) {
            this.pathIdx = pathIdx;
            this.subPathIdx = subPathIdx;
            this.waveIndex = waveIndex;
            this.laneCount = laneCount;
            this.laneContexts = new ArrayList<>();
            for (int i = 0; i < laneCount; i++) {
                laneContexts.add(new LaneCtx(i));
            }
        }
    }

    static class LaneCtx {
        final int laneIdx;
        String routeId;
        String routeName;
        List<Integer> seqCandidates = List.of();
        Integer targetSeq;
        boolean unsupportedRoute;
        Outcome arrOutcome = Outcome.OK;        // 도착 조회 결과(BLOCKED/LIMITED/ERROR면 lane status로 반영)
        BusArrivalInfo arrMatched;              // 해당 노선 도착 1건(OK일 때만)
        TransferArrival realtimeResult;
        boolean modelForOnward;                 // 실시간으로 잡았지만 묶인 다른 버스의 도착 시각은 모델이 필요하다
        List<Instant> modelArrivals = List.of(); // 모델이 본 차량별 도착 시각(onwardWaits 용)
        SearchRegionalArrivalService.Provider regional;   // 경기·TAGO 로 물을 lane(서울 해석 실패 + id 모양)
        String regionalRouteId;
        String regionalStopId;
        SearchRegionalArrivalService.Result regionalResult;

        LaneCtx(int laneIdx) { this.laneIdx = laneIdx; }
    }

    record PrevWaveInfo(Instant predictedArrivalAt, int subPathIdx, Integer basisLaneIndex,
                        boolean conditional, boolean boardable) {}
}
