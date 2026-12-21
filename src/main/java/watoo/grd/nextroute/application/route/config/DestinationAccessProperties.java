package watoo.grd.nextroute.application.route.config;

import lombok.Getter;
import lombok.Setter;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

/**
 * 도착 출입구(dest-access-point). 검색이 끝난 뒤 마지막 도보 구간을 그 도로명주소의 주출입구(V82 juso_entrance)까지로 다시 묻는다.
 * api, worker 가 같은 값을 가진다(compose.prod.yaml 공통 앵커). 알림 소요시간 추정은 주소를 안 넘겨 이번엔 타지 않는다.
 */
@Getter
@Setter
@Component
@ConfigurationProperties(prefix = "routing.dest-access")
public class DestinationAccessProperties {

    private boolean enabled = false;
    /** 요청 도착 좌표에서 주출입구가 이보다 멀면 버린다(다른 건물 주소일 수 있다). */
    private int maxEntranceMeters = 400;
    /** 요청 도착 좌표와 주출입구가 이보다 가까우면 바꿀 일이 없다. */
    private int nearMeters = 15;
    /** 마지막 도보 구간이 이보다 짧으면 그대로 둔다. */
    private int minLegMeters = 100;
    /** 장소 분류가 이 패턴에 맞으면 지금 좌표와 주출입구 중 도보가 짧은 쪽을 고른다(단지, 공원은 쪽문이 많다). */
    private String categoryComparePattern = "아파트|주거|공원";
    /** 장소 분류가 이 패턴에 맞으면 적용하지 않는다(역 건물 주출입구로 그리지 않는다). */
    private String categorySkipPattern = "지하철|전철|기차역|철도역";
    /** 주소 조회 + 도보 질의 전체 기한. 넘으면 원래 구간 그대로(fail-open). */
    private int timeoutMs = 300;
    /** 전용 스레드 수. DB, OTP 가 막혀도 이 수만큼만 묶인다. */
    private int poolSize = 8;
    /** 대기열. 꽉 차면 즉시 원래 구간으로 간다. */
    private int queueCapacity = 64;
}
