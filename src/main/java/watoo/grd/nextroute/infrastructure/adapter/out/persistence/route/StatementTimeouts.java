package watoo.grd.nextroute.infrastructure.adapter.out.persistence.route;

import org.springframework.jdbc.core.ConnectionCallback;
import org.springframework.jdbc.core.JdbcTemplate;

import java.sql.Connection;
import java.sql.SQLException;
import java.sql.Statement;
import java.time.Duration;

/**
 * 질의 하나를 트랜잭션 안에서 {@code SET LOCAL statement_timeout} 을 걸고 돌린다. 호출 쪽이 기다림을 포기해도 DB 에 질의가
 * 남지 않게 한다(호출 쪽 기한은 서비스가 따로 건다). 검색 좌표 보정과 도착 출입구 어댑터가 같이 쓴다.
 */
final class StatementTimeouts {

    interface SqlWork<T> {
        T run(Connection con) throws SQLException;
    }

    private StatementTimeouts() {
    }

    static <T> T withTimeout(JdbcTemplate jdbcTemplate, Duration timeout, SqlWork<T> work) {
        return jdbcTemplate.execute((ConnectionCallback<T>) con -> {
            boolean auto = con.getAutoCommit();
            con.setAutoCommit(false);
            try {
                try (Statement st = con.createStatement()) {
                    st.execute("SET LOCAL statement_timeout = " + Math.max(1, timeout.toMillis()));
                }
                T result = work.run(con);
                con.commit();
                return result;
            } catch (SQLException | RuntimeException e) {
                con.rollback();
                throw e;
            } finally {
                con.setAutoCommit(auto);
            }
        });
    }
}
