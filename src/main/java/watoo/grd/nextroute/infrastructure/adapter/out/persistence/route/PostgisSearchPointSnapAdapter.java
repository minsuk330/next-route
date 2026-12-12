package watoo.grd.nextroute.infrastructure.adapter.out.persistence.route;

import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.ConnectionCallback;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;
import watoo.grd.nextroute.application.route.port.out.SearchPointSnapPort;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import java.time.Duration;
import java.util.Optional;

/**
 * V81 {@code osm_walk_way}, {@code osm_station_area} 조회. 질의마다 트랜잭션 안에서 {@code SET LOCAL statement_timeout} 을 걸어
 * 호출 쪽이 기다림을 포기해도 DB 에 질의가 남지 않게 한다(호출 쪽 기한은 SearchPointSnapService 가 따로 건다).
 */
@Repository
@RequiredArgsConstructor
public class PostgisSearchPointSnapAdapter implements SearchPointSnapPort {

    /**
     * 걸어 나갈 수 있는 길. NULL 이 나오면 안 된다(covered 등 빈 값 때문에 술어가 NULL 이 돼 후보가 사라지던 함정) — 전부 coalesce.
     * tools/search-point-snap/test_load.sh 와 같은 식이다.
     */
    static final String GOOD = """
            NOT (coalesce(w.access, '') IN ('private', 'no')
              OR coalesce(w.foot, '') = 'no'
              OR (w.highway = 'service' AND (w.tunnel IS NOT NULL OR w.bridge IS NOT NULL
                                             OR coalesce(w.layer, '0') <> '0' OR coalesce(w.covered, '') = 'yes'))
              OR w.highway IN ('busway', 'corridor', 'steps')
              OR (w.highway = 'cycleway' AND coalesce(w.foot, '') NOT IN ('yes', 'designated')))
            """;

    /** 가장 가까운 길을 찾는 범위(도, 약 150m). geography 캐스팅 ST_DWithin 은 GiST 를 안 타서 geometry 로 먼저 거른다. */
    private static final double NEAREST_DEG = 0.0015;
    /** 옮긴 점에서 다시 가장 가까운 길을 찾는 범위(도, 약 50m). */
    private static final double RECHECK_DEG = 0.0005;
    private static final double METERS_PER_DEG_LAT = 111_320.0;

    private static final String SNAP_SQL = """
            WITH p AS (SELECT ST_SetSRID(ST_MakePoint(?, ?), 4326) AS g),
            nearest AS (
                SELECT w.osm_id, (%1$s) AS good
                FROM osm_walk_way w, p
                WHERE ST_DWithin(w.geom, p.g, %2$s)
                ORDER BY w.geom <-> p.g
                LIMIT 1
            ),
            cand AS (
                SELECT w.osm_id, w.highway, ST_ClosestPoint(w.geom, p.g) AS cp
                FROM osm_walk_way w, p
                WHERE NOT (SELECT good FROM nearest)
                  AND ST_DWithin(w.geom, p.g, ?)
                  AND (%1$s)
                ORDER BY w.geom <-> p.g
                LIMIT 10
            ),
            checked AS (
                SELECT c.osm_id, c.highway, c.cp,
                       ST_Distance(c.cp::geography, p.g::geography) AS d,
                       (SELECT w2.osm_id FROM osm_walk_way w2
                         WHERE ST_DWithin(w2.geom, c.cp, %3$s)
                         ORDER BY w2.geom <-> c.cp, (w2.osm_id = c.osm_id) DESC
                         LIMIT 1) AS nn
                FROM cand c, p
            )
            SELECT (SELECT count(*) FROM nearest) AS has_nearest,
                   (SELECT good FROM nearest) AS nearest_good,
                   ch.osm_id, ch.highway, ST_Y(ch.cp) AS lat, ST_X(ch.cp) AS lon, ch.d
            FROM (SELECT 1) one
            LEFT JOIN LATERAL (
                SELECT * FROM checked WHERE nn = osm_id AND d <= ? ORDER BY d LIMIT 1
            ) ch ON true
            """.formatted(GOOD, NEAREST_DEG, RECHECK_DEG);

    private static final String STATION_SQL = """
            SELECT name FROM osm_station_area
            WHERE ST_Contains(geom, ST_SetSRID(ST_MakePoint(?, ?), 4326))
            ORDER BY ST_Area(geom)
            LIMIT 1
            """;

    private final JdbcTemplate jdbcTemplate;

    @Override
    public boolean hasSource() {
        Integer n = jdbcTemplate.queryForObject("SELECT count(*) FROM osm_snap_source", Integer.class);
        return n != null && n > 0;
    }

    @Override
    public Optional<String> stationAreaNameAt(double lat, double lon, Duration timeout) {
        return withTimeout(timeout, con -> {
            try (PreparedStatement ps = con.prepareStatement(STATION_SQL)) {
                ps.setDouble(1, lon);
                ps.setDouble(2, lat);
                try (ResultSet rs = ps.executeQuery()) {
                    return rs.next() ? Optional.ofNullable(rs.getString(1)) : Optional.<String>empty();
                }
            }
        });
    }

    @Override
    public WalkableSnap snapToWalkable(double lat, double lon, int radiusMeters, Duration timeout) {
        // 반경을 도 단위로 넉넉히(경도 쪽이 더 크다) 잡아 인덱스로 거르고, 실제 거리는 geography 로 다시 자른다.
        double radiusDeg = radiusMeters / (METERS_PER_DEG_LAT * Math.cos(Math.toRadians(lat)));
        return withTimeout(timeout, con -> {
            try (PreparedStatement ps = con.prepareStatement(SNAP_SQL)) {
                ps.setDouble(1, lon);
                ps.setDouble(2, lat);
                ps.setDouble(3, radiusDeg);
                ps.setDouble(4, radiusMeters);
                try (ResultSet rs = ps.executeQuery()) {
                    rs.next();
                    if (rs.getInt("has_nearest") == 0) {
                        return WalkableSnap.of(WalkableKind.NO_WAY_NEARBY);
                    }
                    if (rs.getBoolean("nearest_good")) {
                        return WalkableSnap.of(WalkableKind.NEAREST_GOOD);
                    }
                    long wayId = rs.getLong("osm_id");
                    if (rs.wasNull()) {
                        return WalkableSnap.of(WalkableKind.NO_CANDIDATE);
                    }
                    return new WalkableSnap(WalkableKind.MOVED, new SnappedPoint(
                            rs.getDouble("lat"), rs.getDouble("lon"), wayId, rs.getString("highway"), rs.getDouble("d")));
                }
            }
        });
    }

    private interface SqlWork<T> {
        T run(Connection con) throws SQLException;
    }

    private <T> T withTimeout(Duration timeout, SqlWork<T> work) {
        return jdbcTemplate.execute((ConnectionCallback<T>) con -> {
            boolean auto = con.getAutoCommit();
            con.setAutoCommit(false);
            try {
                try (Statement st = con.createStatement()) {
                    st.execute("SET LOCAL statement_timeout = " + Math.max(1, timeout.toMillis()));
                }
                T result = work.run(con);
                con.commit();
                return result;
            } catch (SQLException | RuntimeException e) {
                con.rollback();
                throw e;
            } finally {
                con.setAutoCommit(auto);
            }
        });
    }
}
