package watoo.grd.nextroute.infrastructure.adapter.out.api.otp;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import okhttp3.mockwebserver.MockResponse;
import okhttp3.mockwebserver.MockWebServer;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.core.io.ClassPathResource;
import org.springframework.web.client.RestClient;
import watoo.grd.nextroute.application.route.config.OtpRoutingProperties;
import watoo.grd.nextroute.application.route.dto.CoordPoint;
import watoo.grd.nextroute.application.route.routing.EncodedPolyline;
import watoo.grd.nextroute.application.route.routing.RoutingDeadline;
import watoo.grd.nextroute.application.route.routing.RoutingLeg;
import watoo.grd.nextroute.application.route.routing.RoutingMode;
import watoo.grd.nextroute.application.route.routing.WalkLegPort;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.TimeUnit;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.within;

/**
 * 도보만 질의 어댑터와 매퍼(dest-access-point PLAN 작업 4). 픽스처 walkleg-success.json 은 2026-12-21 운영 OTP 실응답
 * (개봉역 앞 37.49456, 126.85843 → 경인중학교 주출입구 37.497587, 126.853919).
 */
class OtpWalkLegAdapterTest {

    private static final Instant WHEN = Instant.parse("2026-12-22T00:00:00Z");
    private MockWebServer server;
    private OtpWalkLegAdapter adapter;
    private final Clock clock = Clock.systemUTC();

    @BeforeEach
    void setUp() throws IOException {
        server = new MockWebServer();
        server.start();
        OtpRoutingProperties props = new OtpRoutingProperties();
        props.setBaseUrl(server.url("/").toString().replaceAll("/$", ""));
        adapter = new OtpWalkLegAdapter(RestClient.builder(), new ObjectMapper(), new OtpPlanConnectionMapper(), props,
                clock);
    }

    @AfterEach
    void tearDown() throws IOException {
        server.shutdown();
    }

    private void enqueue(String fixture) throws IOException {
        server.enqueue(new MockResponse().setResponseCode(200).setHeader("Content-Type", "application/json")
                .setBody(new ClassPathResource("otp/" + fixture).getContentAsString(StandardCharsets.UTF_8)));
    }

    private Optional<RoutingLeg> call(String stopId) {
        return adapter.walk(37.49456, 126.85843, stopId, 37.497587, 126.853919, WHEN, RoutingDeadline.of(clock, 2000));
    }

    private JsonNode sent() throws Exception {
        return new ObjectMapper().readTree(server.takeRequest(1, TimeUnit.SECONDS).getBody().readUtf8());
    }

    @Test
    @DisplayName("도보 응답 → 구간 하나: WALK, 거리 769.7, 607초, 걷기 안내, 경로선은 주출입구에서 끝남")
    void success() throws Exception {
        enqueue("walkleg-success.json");

        RoutingLeg leg = call(null).orElseThrow();

        assertThat(leg.mode()).isEqualTo(RoutingMode.WALK);
        assertThat(leg.distanceMeters()).isEqualTo(769.7);
        assertThat(leg.rideDurationSeconds()).isEqualTo(607);
        assertThat(leg.walkSteps()).hasSize(11);
        List<CoordPoint> line = EncodedPolyline.decode(leg.geometry().displayPoints());
        assertThat(line).hasSizeGreaterThan(2);
        CoordPoint end = line.get(line.size() - 1);
        assertThat(end.y()).isCloseTo(37.497587, within(2e-4));
        assertThat(end.x()).isCloseTo(126.853919, within(2e-4));

        JsonNode body = sent();
        assertThat(body.path("query").asText()).contains("directOnly: true", "direct: [WALK]");
        JsonNode vars = body.path("variables");
        assertThat(vars.path("origin").path("location").path("coordinate").path("latitude").asDouble()).isEqualTo(37.49456);
        assertThat(vars.path("destination").path("location").path("coordinate").path("longitude").asDouble())
                .isEqualTo(126.853919);
        assertThat(vars.path("when").asText()).isEqualTo("2026-12-22T09:00+09:00");
    }

    @Test
    @DisplayName("빈 일정 → 빈 값")
    void empty() throws Exception {
        enqueue("walkleg-empty.json");
        assertThat(call(null)).isEmpty();
    }

    @Test
    @DisplayName("GraphQL 오류 → 예외(호출부가 ERROR 로 센다)")
    void graphqlError() throws Exception {
        enqueue("walkleg-error.json");
        assertThatThrownBy(() -> call(null)).isInstanceOf(IllegalStateException.class);
    }

    @Test
    @DisplayName("정류장 id 로 묻고, 모르는 id(빈 일정 LOCATION_NOT_FOUND)면 좌표로 다시 묻는다")
    void stopIdFallsBackToCoordinate() throws Exception {
        server.enqueue(new MockResponse().setResponseCode(200).setHeader("Content-Type", "application/json")
                .setBody("{\"data\":{\"planConnection\":{\"edges\":[],\"routingErrors\":[{\"code\":\"LOCATION_NOT_FOUND\","
                        + "\"description\":\"Origin is unknown\"}]}}}"));
        enqueue("walkleg-success.json");

        assertThat(call("1:STOP")).isPresent();
        assertThat(server.getRequestCount()).isEqualTo(2);
        assertThat(sent().path("variables").path("origin").path("location").path("stopLocation")
                .path("stopLocationId").asText()).isEqualTo("1:STOP");
        assertThat(sent().path("variables").path("origin").path("location").has("coordinate")).isTrue();
    }

    @Test
    @DisplayName("정류장 id 로 답이 오면 한 번만 묻는다")
    void stopIdAnswered() throws Exception {
        enqueue("walkleg-success.json");
        assertThat(call("1:STOP")).isPresent();
        assertThat(server.getRequestCount()).isEqualTo(1);
    }

    @Test
    @DisplayName("기한 안에 답이 없으면 WalkLegTimeoutException, 5xx 는 예외")
    void timeoutAndServerError() {
        server.enqueue(new MockResponse().setResponseCode(200).setBody("{}").setHeadersDelay(1, TimeUnit.SECONDS));
        assertThatThrownBy(() -> adapter.walk(37.49, 126.85, null, 37.5, 126.86, WHEN, RoutingDeadline.of(clock, 200)))
                .isInstanceOf(WalkLegPort.WalkLegTimeoutException.class);

        server.enqueue(new MockResponse().setResponseCode(503).setBody("boom"));
        assertThatThrownBy(() -> call(null)).isInstanceOf(IllegalStateException.class)
                .isNotInstanceOf(WalkLegPort.WalkLegTimeoutException.class);
    }
}
