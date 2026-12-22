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
import watoo.grd.nextroute.application.route.dto.RoadAddress;
import watoo.grd.nextroute.application.route.port.out.EntranceLookupPort.Entrance;
import watoo.grd.nextroute.application.route.service.RoadAddressParser;

import java.sql.Connection;
import java.time.Duration;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.within;

/**
 * V82 실제 마이그레이션 + 픽스처 행으로 주소 조회 규칙을 본다(dest-access-point PLAN 합격 기준 8). 주소는 파서를 거쳐 넣는다 —
 * 서비스가 실제로 넘기는 값과 같게.
 */
class PostgisEntranceLookupAdapterIT {

    @SuppressWarnings("resource")
    private static final PostgreSQLContainer<?> PG = new PostgreSQLContainer<>(
            DockerImageName.parse("postgis/postgis:17-3.5").asCompatibleSubstituteFor("postgres"))
            .withCopyFileToContainer(MountableFile.forClasspathResource("db/migration/V82__create_juso_entrance.sql"),
                    "/docker-entrypoint-initdb.d/zz_v82.sql");

    private static final Duration T = Duration.ofSeconds(5);
    private static PostgisEntranceLookupAdapter adapter;

    @BeforeAll
    static void start() throws Exception {
        PG.start();
        JdbcTemplate jdbc = new JdbcTemplate(new DriverManagerDataSource(PG.getJdbcUrl(), PG.getUsername(), PG.getPassword()));
        try (Connection con = jdbc.getDataSource().getConnection()) {
            ScriptUtils.executeSqlScript(con, new ClassPathResource("destaccess/fixture.sql"));
        }
        adapter = new PostgisEntranceLookupAdapter(jdbc);
    }

    @AfterAll
    static void stop() {
        PG.stop();
    }

    private static Optional<Entrance> find(String address, double nearLat, double nearLon) {
        RoadAddress a = RoadAddressParser.parse(address).orElseThrow();
        return adapter.find(a, nearLat, nearLon, T);
    }

    @Test
    @DisplayName("(경인로, 301) → 37.497587, 126.853919 ±1e-5 (UTM-K 원본을 ST_Transform)")
    void gyeonginMiddleSchool() {
        Entrance e = find("서울특별시 구로구 경인로 301", 37.4985, 126.8551).orElseThrow();
        assertThat(e.lat()).isCloseTo(37.497587, within(1e-5));
        assertThat(e.lon()).isCloseTo(126.853919, within(1e-5));
        assertThat(e.bldNm()).isEqualTo("경인중학교");
        assertThat(e.group()).isTrue();
    }

    @Test
    @DisplayName("세종: 주소DB 시군구가 비어 있어도 맞는다")
    void sejongWithoutSgg() {
        assertThat(find("세종특별자치시 한누리대로 2130", 36.48, 127.289)).isPresent();
    }

    @Test
    @DisplayName("'광주 서구 금부로 97' 이 전남광주통합특별시 행에 맞는다")
    void gwangjuMerged() {
        Entrance e = find("광주 서구 금부로 97 1층 (금호동)", 35.14, 126.86).orElseThrow();
        assertThat(e.lat()).isCloseTo(35.1398386, within(1e-5));
    }

    @Test
    @DisplayName("같은 도로명 + 번호가 법정동 2개에 있으면 기준 좌표와 가까운 행")
    void nearestOfTwoBjd() {
        assertThat(find("경기 안성시 시험로 10", 37.009, 127.0).map(Entrance::bldNm)).contains("북쪽동");
        assertThat(find("경기 안성시 시험로 10", 37.001, 127.0).map(Entrance::bldNm)).contains("남쪽동");
    }

    @Test
    @DisplayName("다른 시도의 같은 도로명 + 번호는 시도로 거른다(기준 좌표가 반대쪽에 가까워도)")
    void sidoFilters() {
        Entrance seoul = find("서울 마포구 양화로 165", 37.2377, 127.5578).orElseThrow();
        assertThat(seoul.lat()).isCloseTo(37.5570904, within(1e-5));
        Entrance yeoju = find("경기도 여주시 양화로 165", 37.557, 126.923).orElseThrow();
        assertThat(yeoju.lat()).isCloseTo(37.2377808, within(1e-5));
    }

    @Test
    @DisplayName("시군구가 다르면 비고, 시군구 일부(분당구 ⊂ 성남시 분당구)는 맞는다")
    void sggFilters() {
        assertThat(find("서울특별시 강서구 경인로 301", 37.4985, 126.8551)).isEmpty();
        assertThat(find("시험로 10", 37.0, 127.0)).isPresent();   // 시도, 시군구 없음 = 검사 안 함
    }

    @Test
    @DisplayName("지하 주소는 지하 행에만, 지상 주소는 지하 행에 안 맞는다")
    void underground() {
        assertThat(find("부산 해운대구 해운대로 지하 626", 35.16, 129.16)).isPresent();
        assertThat(find("부산 해운대구 해운대로 626", 35.16, 129.16)).isEmpty();
    }

    @Test
    @DisplayName("없는 주소는 빈 값")
    void missing() {
        assertThat(find("서울특별시 구로구 경인로 99999", 37.4985, 126.8551)).isEmpty();
    }
}
