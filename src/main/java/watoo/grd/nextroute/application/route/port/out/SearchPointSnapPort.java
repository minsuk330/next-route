package watoo.grd.nextroute.application.route.port.out;

import java.time.Duration;
import java.util.Optional;

/** 검색 좌표 보정용 OSM 데이터(V81) 조회. 구현은 PostGIS. */
public interface SearchPointSnapPort {

    /** 적재된 데이터가 있는가(osm_snap_source 행). 없으면 보정은 아무것도 하지 않는다. */
    boolean hasSource();

    /** 좌표를 품은 이름 있는 역 구역 중 가장 작은 것의 이름. */
    Optional<String> stationAreaNameAt(double lat, double lon, Duration timeout);

    /**
     * 가장 가까운 길이 피할 길이면, radiusMeters 안에서 "그 점의 가장 가까운 길이 자기 자신"인 걸을 수 있는 길 위 점을 찾는다.
     */
    WalkableSnap snapToWalkable(double lat, double lon, int radiusMeters, Duration timeout);

    enum WalkableKind {
        /** 근처(약 150m)에 길이 하나도 없다. */
        NO_WAY_NEARBY,
        /** 가장 가까운 길이 걸을 수 있는 길이라 그대로 둔다. */
        NEAREST_GOOD,
        /** 걸을 수 있는 길 위 점으로 옮긴다. */
        MOVED,
        /** 가장 가까운 길은 피할 길인데 옮길 곳이 없다. */
        NO_CANDIDATE
    }

    record SnappedPoint(double lat, double lon, long osmWayId, String highway, double movedMeters) {
    }

    /** point 는 MOVED 일 때만 있다. */
    record WalkableSnap(WalkableKind kind, SnappedPoint point) {
        public static WalkableSnap of(WalkableKind kind) {
            return new WalkableSnap(kind, null);
        }
    }
}
