package watoo.grd.nextroute.application.route.dto;

/**
 * 도로명주소에서 주출입구를 찾는 데 쓰는 칸(dest-access-point). {@code RoadAddressParser} 가 앱이 보낸 주소 문자열에서 만든다.
 *
 * @param sido       주소DB 시도 이름(서울특별시, 전남광주통합특별시 …). 주소에 시도가 없거나 모르는 이름이면 빈 값(검사 안 함)
 * @param sgg        시군구(성남시 분당구처럼 여러 낱말이면 공백으로 잇는다). 세종처럼 없으면 빈 값(검사 안 함)
 * @param roadNm     도로명(로, 길, 대로, 거리로 끝나는 낱말)
 * @param underground 지하 여부("지하" 낱말)
 * @param bon        건물본번
 * @param bu         건물부번(없으면 0)
 */
public record RoadAddress(String sido, String sgg, String roadNm, boolean underground, int bon, int bu) {
}
