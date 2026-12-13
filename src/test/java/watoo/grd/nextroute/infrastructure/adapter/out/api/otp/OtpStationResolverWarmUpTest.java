package watoo.grd.nextroute.infrastructure.adapter.out.api.otp;

import com.fasterxml.jackson.databind.ObjectMapper;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import okhttp3.mockwebserver.MockResponse;
import okhttp3.mockwebserver.MockWebServer;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.web.client.RestClient;
import watoo.grd.nextroute.application.route.config.OtpRoutingProperties;

import java.io.IOException;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.concurrent.TimeUnit;

import static org.assertj.core.api.Assertions.assertThat;

/** 기동 직후 역 목록 미리 받기와 역 스냅 결과 지표(2026-12-12 재시작 직후 "서울역" 도착이 좌표로 가던 문제). */
class OtpStationResolverWarmUpTest {

    private MockWebServer server;
    private OtpRoutingProperties props;
    private SimpleMeterRegistry registry;
    private OtpStationResolver resolver;

    @BeforeEach
    void setUp() throws IOException {
        server = new MockWebServer();
        server.start();
        props = new OtpRoutingProperties();
        props.setBaseUrl(server.url("/").toString().replaceAll("/$", ""));
        props.setStationSnapEnabled(true);
        registry = new SimpleMeterRegistry();
        resolver = new OtpStationResolver(RestClient.builder(), new ObjectMapper(), props,
                Clock.fixed(Instant.parse("2026-12-12T00:00:00Z"), ZoneOffset.UTC), registry);
    }

    @AfterEach
    void tearDown() throws IOException {
        server.shutdown();
    }

    private void enqueueStations() {
        server.enqueue(new MockResponse().setResponseCode(200).setHeader("Content-Type", "application/json")
                .setBody("{\"data\":{\"stations\":[{\"gtfsId\":\"1:VSA_G\",\"name\":\"가\",\"stops\":["
                        + "{\"gtfsId\":\"1:VSA_P_P1\",\"name\":\"가(2호선)\",\"lat\":37.5602,\"lon\":126.97,\"vehicleMode\":null},"
                        + "{\"gtfsId\":\"1:VSA_P_P2\",\"name\":\"가(8호선)\",\"lat\":37.5610,\"lon\":126.97,\"vehicleMode\":null}]}]}}"));
    }

    private double count(String result) {
        return registry.counter(OtpStationResolver.SNAP_METRIC, "result", result).count();
    }

    @Test
    @DisplayName("기동 직후(ApplicationReady) 역 목록을 받아 두어 첫 검색부터 역에 붙는다")
    void warmUpLoadsBeforeFirstSearch() throws Exception {
        enqueueStations();
        resolver.warmUp();
        assertThat(server.takeRequest(2, TimeUnit.SECONDS).getBody().readUtf8()).contains("stations");
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(2);
        while (resolver.snap(37.56, 126.97, "가역").isEmpty() && System.nanoTime() < deadline) {
            Thread.sleep(10);
        }
        assertThat(resolver.snap(37.56, 126.97, "가역")).get()
                .extracting(OtpStationResolver.Snap::stationId).isEqualTo("1:VSA_G");
        assertThat(count("hit")).isGreaterThanOrEqualTo(1);
    }

    @Test
    @DisplayName("역 판별이 꺼져 있으면 미리 받지 않는다")
    void warmUpSkippedWhenDisabled() throws Exception {
        props.setStationSnapEnabled(false);
        resolver.warmUp();
        assertThat(server.takeRequest(300, TimeUnit.MILLISECONDS)).isNull();
    }

    @Test
    @DisplayName("지표: 목록이 아직 없으면 not_loaded, 승강장이 반경 밖이면 no_platform, 그런 역이 없으면 not_station, 역 이름 모양이 아니면 세지 않는다")
    void snapOutcomeMetric() throws Exception {
        enqueueStations();
        assertThat(resolver.snap(37.56, 126.97, "가역")).isEmpty();      // 목록 없음 → 백그라운드 적재 시작
        assertThat(count("not_loaded")).isEqualTo(1);
        server.takeRequest(2, TimeUnit.SECONDS);
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(2);
        while (resolver.snap(37.0, 127.5, "가역").isEmpty() && count("no_platform") == 0 && System.nanoTime() < deadline) {
            Thread.sleep(10);
        }
        assertThat(count("no_platform")).isGreaterThanOrEqualTo(1);
        assertThat(count("not_station")).isZero();
        double noPlatform = count("no_platform");
        assertThat(resolver.snap(37.56, 126.97, "소공동")).isEmpty();   // 한 단어라 역 이름 모양, 그런 역은 없음
        assertThat(count("not_station")).isEqualTo(1);
        assertThat(count("no_platform")).isEqualTo(noPlatform);
        double before = count("hit") + count("no_platform") + count("not_loaded") + count("not_station");
        resolver.snap(37.56, 126.97, "가역 스타벅스");
        assertThat(count("hit") + count("no_platform") + count("not_loaded") + count("not_station")).isEqualTo(before);
    }
}
