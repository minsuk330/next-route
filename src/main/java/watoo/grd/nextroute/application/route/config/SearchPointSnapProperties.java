package watoo.grd.nextroute.application.route.config;

import lombok.Getter;
import lombok.Setter;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

/**
 * 검색 좌표 보정(search-point-snap). 경로 검색 출발, 도착 좌표를 OTP 에 보내기 전에 우리 DB(V81 OSM 길)로 바로잡는다.
 * api, worker 가 같은 값을 가져야 한다(알림 소요시간 추정도 같은 검색을 탄다). compose.prod.yaml 공통 앵커에 둔다.
 */
@Getter
@Setter
@Component
@ConfigurationProperties(prefix = "routing.point-snap")
public class SearchPointSnapProperties {

    /** B: 가장 가까운 길이 피할 길(관계자 전용, 지하, 고가 차도 등)이면 걸을 수 있는 길 위로 옮긴다. */
    private boolean enabled = false;
    /** C: 이름 없는 도착 좌표가 OSM 역 구역 안이면 이름을 구역 이름으로 채워 기존 역 스냅을 태운다. */
    private boolean stationAreaEnabled = false;
    /** B 에서 옮겨 갈 길을 찾는 반경. */
    private int searchRadiusMeters = 100;
    /** 출발, 도착 보정 전체(커넥션 대기 포함) 상한. 넘으면 원래 좌표로 검색한다(fail-open). */
    private int timeoutMs = 150;
    /** 옮긴 점과 OTP 가 실제로 붙인 도보 시작점의 차이가 이보다 크면 mismatch 로 센다(지표만). */
    private int verifyToleranceMeters = 15;
    /** 보정 전용 스레드 수. DB 커넥션 대기가 길어져도 이 수만큼만 묶인다. */
    private int poolSize = 4;
    /** 보정 대기열. 꽉 차면 즉시 원래 좌표로 간다. */
    private int queueCapacity = 32;
}
