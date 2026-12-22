package watoo.grd.nextroute.infrastructure.adapter.out.api.otp;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.extern.slf4j.Slf4j;
import org.springframework.core.io.ClassPathResource;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.lang.Nullable;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import watoo.grd.nextroute.application.route.config.OtpRoutingProperties;
import watoo.grd.nextroute.application.route.routing.RoutingDeadline;
import watoo.grd.nextroute.application.route.routing.RoutingLeg;
import watoo.grd.nextroute.application.route.routing.WalkLegPort;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.SocketTimeoutException;
import java.net.http.HttpTimeoutException;
import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Optional;

/**
 * 두 점 사이 도보만 planConnection(dest-access-point, {@code otp/walkLeg.graphql}). 응답 첫 일정 첫 구간을
 * {@link OtpPlanConnectionMapper#firstWalkLeg} 로 옮긴다.
 *
 * <p>HTTP 는 {@link OtpRoutingAdapter} 와 같은 {@link SimpleClientHttpRequestFactory} 다(POST body 가 멈추던 JDK 클라이언트 함정,
 * OtpRoutingAdapter javadoc). read timeout 은 남은 기한이고, 시간 초과 분류도 같다(예외 원인 사슬에서 SocketTimeoutException).
 *
 * <p>시작점이 정류장, 역이면 그 id(stopLocation)로 묻는다 — 지하철에서 내린 뒤 걷기는 승강장에서 통로, 출구를 지나 시작한다.
 * 그 id 로 답이 없으면(모르는 id 는 빈 일정 + LOCATION_NOT_FOUND, 또는 GraphQL 오류) 좌표로 한 번 더 묻는다.
 */
@Slf4j
@Component
public class OtpWalkLegAdapter implements WalkLegPort {

    private static final String GRAPHQL_PATH = "/otp/routers/default/index/graphql";
    private static final ZoneId FEED_ZONE = ZoneId.of("Asia/Seoul");

    private final RestClient.Builder restClientBuilder;
    private final ObjectMapper objectMapper;
    private final OtpPlanConnectionMapper mapper;
    private final OtpRoutingProperties properties;
    private final Clock clock;
    private final String query;

    public OtpWalkLegAdapter(RestClient.Builder restClientBuilder, ObjectMapper objectMapper,
                             OtpPlanConnectionMapper mapper, OtpRoutingProperties properties, Clock clock) {
        this.restClientBuilder = restClientBuilder;
        this.objectMapper = objectMapper;
        this.mapper = mapper;
        this.properties = properties;
        this.clock = clock;
        try {
            this.query = new ClassPathResource("otp/walkLeg.graphql").getContentAsString(StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new IllegalStateException("walkLeg.graphql 로드 실패", e);
        }
    }

    @Override
    public Optional<RoutingLeg> walk(double fromLat, double fromLon, @Nullable String fromStopId,
                                     double toLat, double toLon, Instant when, RoutingDeadline deadline) {
        Map<String, Object> to = coordinate(toLat, toLon);
        if (fromStopId != null && !fromStopId.isBlank()) {
            // 모르는 id 는 GraphQL 오류가 아니라 빈 일정 + LOCATION_NOT_FOUND 로 온다(2026-12-21 운영 OTP 실측) — 빈 답도 좌표로 다시.
            try {
                Optional<RoutingLeg> byStop = once(Map.of("location", Map.of("stopLocation",
                        Map.of("stopLocationId", fromStopId))), to, when, deadline);
                if (byStop.isPresent()) {
                    return byStop;
                }
                log.debug("[DestAccess] 정류장 id {} 도보 답 없음 → 좌표로", fromStopId);
            } catch (GraphQlError e) {
                log.debug("[DestAccess] 정류장 id 도보 질의 실패({}) → 좌표로", e.getMessage());
            }
        }
        return once(coordinate(fromLat, fromLon), to, when, deadline);
    }

    private static Map<String, Object> coordinate(double lat, double lon) {
        return Map.of("location", Map.of("coordinate", Map.of("latitude", lat, "longitude", lon)));
    }

    private Optional<RoutingLeg> once(Map<String, Object> origin, Map<String, Object> destination, Instant when,
                                      RoutingDeadline deadline) {
        long budget = deadline.remainingMillis(clock);
        if (budget <= 0) {
            throw new WalkLegTimeoutException("도보 질의 전에 기한이 지남");
        }
        Map<String, Object> vars = new LinkedHashMap<>();
        vars.put("origin", origin);
        vars.put("destination", destination);
        vars.put("when", when.atZone(FEED_ZONE).toOffsetDateTime().toString());
        String body;
        try {
            body = objectMapper.writeValueAsString(Map.of("query", query, "variables", vars));
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
        JsonNode root;
        try {
            root = objectMapper.readTree(send(body, budget));
        } catch (IOException e) {
            throw new IllegalStateException("OTP 도보 응답 JSON 파싱 실패");
        }
        JsonNode errors = root.path("errors");
        if (errors.isArray() && !errors.isEmpty()) {
            throw new GraphQlError(errors.get(0).path("message").asText("GraphQL error"));
        }
        return mapper.firstWalkLeg(root);
    }

    private String send(String body, long budgetMs) {
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(Duration.ofMillis(Math.min(budgetMs, properties.getConnectTimeoutMs())));
        factory.setReadTimeout(Duration.ofMillis(budgetMs));
        RestClient client = restClientBuilder.clone().requestFactory(factory).build();
        ResponseEntity<String> response;
        try {
            response = client.post()
                    .uri(properties.getBaseUrl() + GRAPHQL_PATH)
                    .contentType(MediaType.APPLICATION_JSON)
                    .accept(MediaType.APPLICATION_JSON)
                    .body(body)
                    .retrieve()
                    .onStatus(status -> true, (req, res) -> { })
                    .toEntity(String.class);
        } catch (Exception e) {
            if (isTimeout(e)) {
                throw new WalkLegTimeoutException("OTP 도보 응답 시간 초과 budgetMs=" + budgetMs);
            }
            throw new IllegalStateException("OTP 도보 호출 실패(" + e.getClass().getSimpleName() + ")", e);
        }
        int status = response.getStatusCode().value();
        if (status >= 400) {
            throw new IllegalStateException("OTP 도보 HTTP_" + status);
        }
        String responseBody = response.getBody();
        if (responseBody == null || responseBody.isBlank()) {
            throw new IllegalStateException("OTP 도보 빈 응답");
        }
        return responseBody;
    }

    private static boolean isTimeout(Throwable e) {
        for (Throwable t = e; t != null; t = t.getCause()) {
            if (t instanceof SocketTimeoutException || t instanceof HttpTimeoutException) {
                return true;
            }
            if (t.getCause() == t) {
                break;
            }
        }
        return false;
    }

    /** GraphQL 최상위 errors(모르는 정류장 id 등). 정류장 id 질의면 좌표로 다시 묻는다. */
    static final class GraphQlError extends IllegalStateException {
        GraphQlError(String message) {
            super(message);
        }
    }
}
