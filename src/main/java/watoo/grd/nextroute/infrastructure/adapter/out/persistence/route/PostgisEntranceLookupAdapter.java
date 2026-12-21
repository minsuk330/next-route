package watoo.grd.nextroute.infrastructure.adapter.out.persistence.route;

import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;
import watoo.grd.nextroute.application.route.dto.RoadAddress;
import watoo.grd.nextroute.application.route.port.out.EntranceLookupPort;

import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.time.Duration;
import java.util.Optional;

/**
 * V82 {@code juso_entrance} 조회(dest-access-point PLAN 2장 3). 도로명 + 번호 인덱스로 찾고 시도, 시군구로 거른다.
 *
 * <p>시군구는 공백을 뺀 이름끼리 어느 한쪽이 다른 쪽을 품으면 맞는다("분당구" 와 "성남시 분당구"). 세종은 주소DB 시군구가
 * 비어 있어(27,943행) 빈 값은 검사를 통과한다(VERIFY #6). 같은 도로명 + 번호가 여러 행이면(법정동이 다른 행, 다른 시의 같은
 * 도로명) 기준 좌표와 가까운 행.
 */
@Repository
@RequiredArgsConstructor
public class PostgisEntranceLookupAdapter implements EntranceLookupPort {

    static final String SQL = """
            SELECT ST_Y(geom) AS lat, ST_X(geom) AS lon, bld_nm, grp
            FROM juso_entrance
            WHERE road_nm = ? AND bon = ? AND bu = ? AND ug = ?
              AND (? = '' OR starts_with(sido, ?))
              AND (? = '' OR coalesce(sgg_nm, '') = ''
                   OR strpos(replace(sgg_nm, ' ', ''), ?) > 0 OR strpos(?, replace(sgg_nm, ' ', '')) > 0)
            ORDER BY geom <-> ST_SetSRID(ST_MakePoint(?, ?), 4326)
            LIMIT 1
            """;

    private final JdbcTemplate jdbcTemplate;

    @Override
    public Optional<Entrance> find(RoadAddress a, double nearLat, double nearLon, Duration timeout) {
        String sido = a.sido() == null ? "" : a.sido();
        String sgg = a.sgg() == null ? "" : a.sgg().replace(" ", "");
        return StatementTimeouts.withTimeout(jdbcTemplate, timeout, con -> {
            try (PreparedStatement ps = con.prepareStatement(SQL)) {
                int i = 1;
                ps.setString(i++, a.roadNm());
                ps.setInt(i++, a.bon());
                ps.setInt(i++, a.bu());
                ps.setBoolean(i++, a.underground());
                ps.setString(i++, sido);
                ps.setString(i++, sido);
                ps.setString(i++, sgg);
                ps.setString(i++, sgg);
                ps.setString(i++, sgg);
                ps.setDouble(i++, nearLon);
                ps.setDouble(i, nearLat);
                try (ResultSet rs = ps.executeQuery()) {
                    if (!rs.next()) {
                        return Optional.<Entrance>empty();
                    }
                    return Optional.of(new Entrance(rs.getDouble("lat"), rs.getDouble("lon"),
                            rs.getString("bld_nm"), rs.getBoolean("grp")));
                }
            }
        });
    }
}
