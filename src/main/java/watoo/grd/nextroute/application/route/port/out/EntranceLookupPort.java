package watoo.grd.nextroute.application.route.port.out;

import watoo.grd.nextroute.application.route.dto.RoadAddress;

import java.time.Duration;
import java.util.Optional;

/**
 * 도로명주소 → 주출입구 좌표(V82 {@code juso_entrance}, dest-access-point). 비어 있으면 언제나 빈 값이다.
 */
public interface EntranceLookupPort {

    /**
     * 도로명 + 지하 + 본번 + 부번이 같고, 시도(빈 값이면 검사 안 함)와 시군구(어느 쪽이든 빈 값이면 검사 안 함)가 맞는 행 중
     * 기준 좌표와 가장 가까운 1개. 질의에 {@code timeout} 을 statement_timeout 으로 건다.
     */
    Optional<Entrance> find(RoadAddress address, double nearLat, double nearLon, Duration timeout);

    /** 주출입구. {@code group} = 건물군(아파트 단지, 큰 학교 등). */
    record Entrance(double lat, double lon, String bldNm, boolean group) {
    }
}
