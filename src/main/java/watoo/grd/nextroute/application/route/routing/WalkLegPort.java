package watoo.grd.nextroute.application.route.routing;

import org.springframework.lang.Nullable;

import java.time.Instant;
import java.util.Optional;

/**
 * 두 점 사이 도보만 질의(dest-access-point). 검색이 끝난 경로의 마지막 도보 구간을 도착 출입구까지로 다시 물을 때 쓴다.
 */
public interface WalkLegPort {

    /**
     * @param fromStopId 시작점이 하차 정류장, 역이면 그 원천 id(OTP 가 정류장에서 걷기 시작하게 한다). 모르면 null = 좌표
     * @param when       출발 시각(도보 시간은 시각과 무관하지만 OTP 질의에 필요하다)
     * @return 도보 구간 하나. 경로가 없으면 빈 값
     * @throws WalkLegTimeoutException 기한 안에 답이 없을 때
     * @throws RuntimeException        OTP 오류(GraphQL errors, 5xx, 연결 실패)
     */
    Optional<RoutingLeg> walk(double fromLat, double fromLon, @Nullable String fromStopId,
                              double toLat, double toLon, Instant when, RoutingDeadline deadline);

    /** 기한 초과. 호출부가 TIMEOUT 으로 센다. */
    final class WalkLegTimeoutException extends RuntimeException {
        public WalkLegTimeoutException(String message) {
            super(message);
        }
    }
}
