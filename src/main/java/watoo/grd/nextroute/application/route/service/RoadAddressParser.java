package watoo.grd.nextroute.application.route.service;

import org.springframework.lang.Nullable;
import watoo.grd.nextroute.application.route.dto.RoadAddress;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 장소 검색이 준 주소 문자열 → {@link RoadAddress}(dest-access-point PLAN 2장 2).
 *
 * <p>도로명(로, 길, 대로, 거리로 끝나는 낱말) 뒤 선택 "지하", 본번[-부번] 을 읽는다. 그 뒤의 건물명, 층, 괄호(법정동)는 버린다.
 * 도로명 앞 낱말 중 첫째가 시도면 시도, 시, 군, 구로 끝나는 낱말은 시군구다(읍, 면은 버린다). 지번 주소("구로동 123-4")와
 * "주소 정보 없음" 처럼 도로명이 없으면 비운다.
 *
 * <p>시도는 주소DB 이름으로 바꾼다. 장소 검색은 줄임말(서울, 충북)이나 옛 이름(광주광역시, 전라남도)을 주는데 주소DB 는
 * 2026-11 기준 이름 하나뿐이다. 광주와 전남은 전남광주통합특별시로 합쳐졌고(VERIFY #10), 충북, 경남처럼 줄임말이
 * 정식 이름의 앞부분이 아닌 시도도 있어 접두 일치만으로는 못 맞춘다. 표에 없는 첫 낱말은 시도로 보지 않는다(검사 안 함).
 */
public final class RoadAddressParser {

    private static final Map<String, String> SIDO = buildSido();
    private static final Pattern ROAD = Pattern.compile("^[가-힣A-Za-z0-9.·]+(로|길|거리)$");
    private static final Pattern NUMBER = Pattern.compile("^(\\d{1,5})(?:-(\\d{1,5}))?[,.]?$");
    private static final Pattern SGG = Pattern.compile("^[가-힣]+(시|군|구)$");

    private RoadAddressParser() {
    }

    public static Optional<RoadAddress> parse(@Nullable String address) {
        if (address == null || address.isBlank()) {
            return Optional.empty();
        }
        // 괄호 안(법정동, 건물명)은 번호 뒤에 붙는 덧말이다. 번호 앞에 괄호가 오는 주소는 없다.
        String cleaned = address.replaceAll("\\(.*?\\)|\\[.*?]", " ").replace(',', ' ').trim();
        String[] tokens = cleaned.split("\\s+");
        for (int i = 0; i < tokens.length; i++) {
            if (!ROAD.matcher(tokens[i]).matches() || i == 0 && SIDO.containsKey(tokens[i])) {
                continue;
            }
            int n = i + 1;
            boolean underground = false;
            if (n < tokens.length && tokens[n].equals("지하")) {
                underground = true;
                n++;
            }
            if (n >= tokens.length) {
                return Optional.empty();
            }
            Matcher m = NUMBER.matcher(tokens[n]);
            if (!m.matches()) {
                continue;
            }
            int bon = Integer.parseInt(m.group(1));
            int bu = m.group(2) == null ? 0 : Integer.parseInt(m.group(2));
            String sido = "";
            List<String> sgg = new ArrayList<>();
            for (int j = 0; j < i; j++) {
                String t = tokens[j];
                if (j == 0 && SIDO.containsKey(t)) {
                    sido = SIDO.get(t);
                } else if (SGG.matcher(t).matches()) {
                    sgg.add(t);
                }
            }
            return Optional.of(new RoadAddress(sido, String.join(" ", sgg), tokens[i], underground, bon, bu));
        }
        return Optional.empty();
    }

    private static Map<String, String> buildSido() {
        Map<String, String> m = new java.util.HashMap<>();
        put(m, "서울특별시", "서울", "서울시", "서울특별시");
        put(m, "부산광역시", "부산", "부산시", "부산광역시");
        put(m, "대구광역시", "대구", "대구시", "대구광역시");
        put(m, "인천광역시", "인천", "인천시", "인천광역시");
        put(m, "대전광역시", "대전", "대전시", "대전광역시");
        put(m, "울산광역시", "울산", "울산시", "울산광역시");
        put(m, "세종특별자치시", "세종", "세종시", "세종특별자치시");
        put(m, "경기도", "경기", "경기도");
        put(m, "강원특별자치도", "강원", "강원도", "강원특별자치도");
        put(m, "충청북도", "충북", "충청북도");
        put(m, "충청남도", "충남", "충청남도");
        put(m, "전북특별자치도", "전북", "전라북도", "전북특별자치도");
        put(m, "전남광주통합특별시", "광주", "광주광역시", "전남", "전라남도", "전남광주통합특별시");
        put(m, "경상북도", "경북", "경상북도");
        put(m, "경상남도", "경남", "경상남도");
        put(m, "제주특별자치도", "제주", "제주도", "제주특별자치도");
        return Map.copyOf(m);
    }

    private static void put(Map<String, String> m, String canonical, String... names) {
        for (String n : names) {
            m.put(n, canonical);
        }
    }
}
