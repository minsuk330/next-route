package watoo.grd.nextroute.infrastructure.adapter.out.persistence.route;

import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.core.io.ClassPathResource;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.springframework.jdbc.datasource.init.ScriptUtils;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;
import org.testcontainers.utility.MountableFile;
import watoo.grd.nextroute.application.route.port.out.SearchPointSnapPort.WalkableKind;
import watoo.grd.nextroute.application.route.port.out.SearchPointSnapPort.WalkableSnap;

import java.sql.Connection;
import java.time.Duration;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * V81 + 실제 OSM 픽스처(tools/search-point-snap/extract_fixture.sh, 운영 그래프와 같은 pbf 에서 자름)로 B 규칙을 확인한다.
 * 기대 좌표는 2026-12-10 프로토타입 실측(docs/plan/search-point-snap/PLAN.md 합격 기준 2~5).
 */
class PostgisSearchPointSnapAdapterIT {

    @SuppressWarnings("resource")
    private static final PostgreSQLContainer<?> PG = new PostgreSQLContainer<>(
            DockerImageName.parse("postgis/postgis:17-3.5").asCompatibleSubstituteFor("postgres"))
            .withCopyFileToContainer(MountableFile.forClasspathResource("db/migration/V81__create_search_point_snap_osm.sql"),
                    "/docker-entrypoint-initdb.d/zz_v81.sql");

    private static final Duration T = Duration.ofSeconds(5);
    private static JdbcTemplate jdbc;
    private static PostgisSearchPointSnapAdapter adapter;

    @BeforeAll
    static void start() throws Exception {
        PG.start();
        jdbc = new JdbcTemplate(new DriverManagerDataSource(PG.getJdbcUrl(), PG.getUsername(), PG.getPassword()));
        try (Connection con = jdbc.getDataSource().getConnection()) {
            ScriptUtils.executeSqlScript(con, new ClassPathResource("pointsnap/fixture.sql"));
        }
        adapter = new PostgisSearchPointSnapAdapter(jdbc);
    }

    @AfterAll
    static void stop() {
        PG.stop();
    }

    private static double meters(double lat1, double lon1, double lat2, double lon2) {
        double dLat = Math.toRadians(lat2 - lat1);
        double dLon = Math.toRadians(lon2 - lon1) * Math.cos(Math.toRadians((lat1 + lat2) / 2));
        return 6_371_000 * Math.sqrt(dLat * dLat + dLon * dLon);
    }

    @Test
    @DisplayName("적재 출처가 있으면 hasSource")
    void hasSource() {
        assertThat(adapter.hasSource()).isTrue();
    }

    @Test
    @DisplayName("김포공항 국내선: 관계자 전용 도로에 붙던 점을 way 856228578 위 (37.5583228, 126.8037178) 근처로 옮긴다")
    void gimpoMovesToWalkableWay() {
        WalkableSnap s = adapter.snapToWalkable(37.55870, 126.80290, 100, T);
        assertThat(s.kind()).isEqualTo(WalkableKind.MOVED);
        assertThat(s.point().osmWayId()).isEqualTo(856228578L);
        assertThat(meters(s.point().lat(), s.point().lon(), 37.5583228, 126.8037178)).isLessThan(5);
        assertThat(s.point().movedMeters()).isBetween(1.0, 100.0);
    }

    @Test
    @DisplayName("인천공항 T1: 지하 service tunnel 대신 way 379901069 위로 옮긴다")
    void incheonMovesOffTunnel() {
        WalkableSnap s = adapter.snapToWalkable(37.44920, 126.45080, 100, T);
        assertThat(s.kind()).isEqualTo(WalkableKind.MOVED);
        assertThat(s.point().osmWayId()).isEqualTo(379901069L);
    }

    @Test
    @DisplayName("에버랜드: 가장 가까운 길이 걸을 수 있는 길이라 그대로 둔다")
    void everlandKept() {
        assertThat(adapter.snapToWalkable(37.29400, 127.20250, 100, T).kind()).isEqualTo(WalkableKind.NEAREST_GOOD);
    }

    @Test
    @DisplayName("태그가 전부 NULL 인 service 길은 걸을 수 있는 길이다(술어 NULL 회귀)")
    void nullTagsServiceIsGood() {
        // 픽스처와 먼 바다 위(33.0, 125.0)에 길 하나만 둔다
        jdbc.update("INSERT INTO osm_walk_way (osm_id, highway, geom) VALUES (-1, 'service', "
                + "ST_SetSRID(ST_MakeLine(ST_MakePoint(125.0, 33.0), ST_MakePoint(125.001, 33.0)), 4326))");
        try {
            assertThat(adapter.snapToWalkable(33.0001, 125.0005, 100, T).kind()).isEqualTo(WalkableKind.NEAREST_GOOD);
        } finally {
            jdbc.update("DELETE FROM osm_walk_way WHERE osm_id = -1");
        }
    }

    @Test
    @DisplayName("근처에 길이 없으면 NO_WAY_NEARBY")
    void noWayNearby() {
        assertThat(adapter.snapToWalkable(34.0, 124.0, 100, T).kind()).isEqualTo(WalkableKind.NO_WAY_NEARBY);
    }

    @Test
    @DisplayName("서울역 좌표는 이름 '서울' 역 구역 안, 구역 밖은 비어 있다")
    void stationArea() {
        assertThat(adapter.stationAreaNameAt(37.5547, 126.9707, T)).contains("서울");
        assertThat(adapter.stationAreaNameAt(37.55870, 126.80290, T)).isEmpty();
    }

}
