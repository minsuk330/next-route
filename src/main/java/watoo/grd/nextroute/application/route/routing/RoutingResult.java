package watoo.grd.nextroute.application.route.routing;

import java.time.Instant;
import java.util.List;

/**
 * 성공 결과(canonical). legacy 응답은 API 경계의 LegacyRouteResponseMapper 가 여기서 파생한다.
 * 4개 버전(network/graph/mapping/geometry)을 모두 보존해 캐시 키·graph pinning·형상 무효화에 쓴다.
 *
 * @param graphVersion    OTP graph 버전. ODsay 는 {@link #ODSAY_NO_GRAPH} sentinel
 * @param mappingVersion  ID 매핑 artifact 버전(P2-D). 없으면 null
 * @param geometryVersion 형상 버전(P3). 없으면 null
 * @param destinationStationSnapped 어댑터가 도착을 역(stopLocation)으로 보내 찾았는가(dest-access-point). 그러면 마지막 도보는
 *                                  역 출구에서 끝나 도착 출입구로 다시 그리지 않는다. 매퍼는 모르고(false) 어댑터가 덧씌운다
 */
public record RoutingResult(
        RoutingProvider provider,
        String schemaVersion,
        String networkDataVersion,
        String graphVersion,
        String mappingVersion,
        String geometryVersion,
        Instant departureAt,
        List<String> warnings,
        List<RoutingItinerary> itineraries,
        boolean destinationStationSnapped
) implements RoutingOutcome {

    /** ODsay 는 graphVersion 이 없음을 명시하는 provider 별 sentinel(OTP 버전과 혼용 금지). */
    public static final String ODSAY_NO_GRAPH = "ODSAY_NO_GRAPH";

    public RoutingResult {
        warnings = warnings == null ? List.of() : List.copyOf(warnings);
        itineraries = itineraries == null ? List.of() : List.copyOf(itineraries);
    }

    /** 역 스냅 여부를 모르는 원천(매퍼, ODsay, 테스트)용 하위호환 생성자. false 가 곧 옛 동작이다. */
    public RoutingResult(RoutingProvider provider, String schemaVersion, String networkDataVersion, String graphVersion,
                         String mappingVersion, String geometryVersion, Instant departureAt, List<String> warnings,
                         List<RoutingItinerary> itineraries) {
        this(provider, schemaVersion, networkDataVersion, graphVersion, mappingVersion, geometryVersion, departureAt,
                warnings, itineraries, false);
    }

    @Override
    public boolean success() {
        return true;
    }
    /** itineraries 만 바꾼 복사본(나머지 필드 보존). */
    public RoutingResult withItineraries(java.util.List<RoutingItinerary> newItineraries) {
        return new RoutingResult(provider, schemaVersion, networkDataVersion, graphVersion, mappingVersion,
                geometryVersion, departureAt, warnings, newItineraries, destinationStationSnapped);
    }

    /** 도착 역 스냅 여부만 바꾼 복사본(나머지 필드 보존). */
    public RoutingResult withDestinationStationSnapped(boolean snapped) {
        return new RoutingResult(provider, schemaVersion, networkDataVersion, graphVersion, mappingVersion,
                geometryVersion, departureAt, warnings, itineraries, snapped);
    }
}
