package watoo.grd.nextroute.application.route.service;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import watoo.grd.nextroute.application.route.dto.RoadAddress;

import static org.assertj.core.api.Assertions.assertThat;

/** dest-access-point PLAN 합격 기준 3. */
class RoadAddressParserTest {

    @Test
    @DisplayName("서울특별시 구로구 경인로 301 → (서울특별시, 구로구, 경인로, 지상, 301, 0)")
    void plain() {
        assertThat(RoadAddressParser.parse("서울특별시 구로구 경인로 301"))
                .contains(new RoadAddress("서울특별시", "구로구", "경인로", false, 301, 0));
    }

    @Test
    @DisplayName("부산 해운대구 해운대로 지하 626 → 지하, 시도는 부산광역시")
    void underground() {
        assertThat(RoadAddressParser.parse("부산 해운대구 해운대로 지하 626"))
                .contains(new RoadAddress("부산광역시", "해운대구", "해운대로", true, 626, 0));
    }

    @Test
    @DisplayName("경기 성남시 분당구 야탑로 81-2 → 본번 81 부번 2, 시군구 두 낱말")
    void subNumber() {
        assertThat(RoadAddressParser.parse("경기 성남시 분당구 야탑로 81-2"))
                .contains(new RoadAddress("경기도", "성남시 분당구", "야탑로", false, 81, 2));
    }

    @Test
    @DisplayName("지번 주소 구로동 123-4 → 비움")
    void jibun() {
        assertThat(RoadAddressParser.parse("구로동 123-4")).isEmpty();
        assertThat(RoadAddressParser.parse("서울 구로구 구로동 123-4")).isEmpty();
    }

    @Test
    @DisplayName("서울 마포구 양화로 165 상진빌딩 13층 → 양화로 165(뒤 덧말 버림)")
    void trailingWords() {
        assertThat(RoadAddressParser.parse("서울 마포구 양화로 165 상진빌딩 13층"))
                .contains(new RoadAddress("서울특별시", "마포구", "양화로", false, 165, 0));
    }

    @Test
    @DisplayName("광주 서구 금부로 97 1층 (금호동) → 시도 전남광주통합특별시, 금부로 97")
    void gwangjuMerged() {
        assertThat(RoadAddressParser.parse("광주 서구 금부로 97 1층 (금호동)"))
                .contains(new RoadAddress("전남광주통합특별시", "서구", "금부로", false, 97, 0));
        assertThat(RoadAddressParser.parse("전라남도 순천시 중앙로 1").map(RoadAddress::sido))
                .contains("전남광주통합특별시");
    }

    @Test
    @DisplayName("줄임말이 정식 이름 앞부분이 아닌 시도(충북, 경남)도 주소DB 이름으로")
    void abbreviatedSido() {
        assertThat(RoadAddressParser.parse("충북 청주시 상당구 상당로 82").map(RoadAddress::sido)).contains("충청북도");
        assertThat(RoadAddressParser.parse("경남 창원시 의창구 중앙대로 151").map(RoadAddress::sido)).contains("경상남도");
        assertThat(RoadAddressParser.parse("강원 춘천시 중앙로 1").map(RoadAddress::sido)).contains("강원특별자치도");
    }

    @Test
    @DisplayName("주소 정보 없음, 빈 값, null → 비움")
    void noAddress() {
        assertThat(RoadAddressParser.parse("주소 정보 없음")).isEmpty();
        assertThat(RoadAddressParser.parse("")).isEmpty();
        assertThat(RoadAddressParser.parse(null)).isEmpty();
        assertThat(RoadAddressParser.parse("서울특별시 구로구")).isEmpty();
    }

    @Test
    @DisplayName("세종특별자치시 한누리대로 2130 → 시군구 빈 값으로 성공")
    void sejong() {
        assertThat(RoadAddressParser.parse("세종특별자치시 한누리대로 2130"))
                .contains(new RoadAddress("세종특별자치시", "", "한누리대로", false, 2130, 0));
    }

    @Test
    @DisplayName("읍면 낱말은 시군구에 넣지 않는다, 숫자 붙은 길 이름")
    void eupAndNumberedRoad() {
        assertThat(RoadAddressParser.parse("경기도 양평군 양평읍 양평로 30"))
                .contains(new RoadAddress("경기도", "양평군", "양평로", false, 30, 0));
        assertThat(RoadAddressParser.parse("서울 노원구 동일로214길 21"))
                .contains(new RoadAddress("서울특별시", "노원구", "동일로214길", false, 21, 0));
    }

    @Test
    @DisplayName("시도 없이 시군구부터 시작하면 시도는 빈 값(검사 안 함). 경기 광주시는 광주(시도)로 보지 않는다")
    void noSido() {
        assertThat(RoadAddressParser.parse("구로구 경인로 301"))
                .contains(new RoadAddress("", "구로구", "경인로", false, 301, 0));
        assertThat(RoadAddressParser.parse("광주시 오포읍 문형산길 1"))
                .contains(new RoadAddress("", "광주시", "문형산길", false, 1, 0));
    }
}
