-- 도착 출입구(dest-access-point, docs/plan/dest-access-point/PLAN.md 3장).
-- 도로명주소 위치정보요약DB(juso.go.kr) 주출입구 좌표. 도로명주소 하나에 주출입구 하나(후문 없음).
-- tools/dest-access/load_juso_entrance.sh 로 적재한다(운영 적재는 사용자 실행). 앱은 읽기만 한다. 비어 있으면 아무것도 안 바꾼다.
-- 좌표 없는 행(비공개 건물)은 넣지 않는다. 원천 좌표 EPSG:5179(GRS80 UTM-K) → 4326 으로 바꿔 넣는다.

CREATE TABLE juso_entrance (
    road_code  varchar(12)  NOT NULL,   -- 도로명코드(시군구코드 5 + 도로명번호 7)
    ug         boolean      NOT NULL,   -- 지하 여부(원값 '1' 만 true. 0, 3 은 false)
    bon        integer      NOT NULL,   -- 건물본번
    bu         integer      NOT NULL,   -- 건물부번
    bjd        varchar(10)  NOT NULL,   -- 법정동코드(PK 일부: 같은 도로명코드+번호가 법정동별로 겹친다)
    sido       varchar(20)  NOT NULL,
    sgg_nm     varchar(40),             -- 세종은 빈 값
    road_nm    varchar(80)  NOT NULL,
    bld_nm     varchar(200),
    grp        boolean      NOT NULL,   -- 건물군 여부
    geom       geometry(Point, 4326) NOT NULL,
    PRIMARY KEY (road_code, ug, bon, bu, bjd)
);
-- 주소 문자열에는 도로명코드가 없어 도로명 + 번호로 찾는다. 공간 인덱스는 두지 않는다(주소로만 찾는다).
CREATE INDEX juso_entrance_name ON juso_entrance (road_nm, bon, bu);

CREATE TABLE juso_entrance_source (
    id          smallint PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    file_name   text,
    base_month  varchar(6),
    row_count   bigint,
    loaded_at   timestamptz
);
