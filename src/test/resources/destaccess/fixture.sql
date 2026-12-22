-- juso_entrance IT 픽스처(dest-access-point PLAN 합격 기준 8). 앞 세 행은 202611 위치정보요약DB 원본 행의 좌표(EPSG:5179)를
-- 적재 도구와 같은 ST_Transform 으로 넣는다. 나머지는 조회 규칙을 보려고 만든 행이다.
INSERT INTO juso_entrance (road_code, ug, bon, bu, bjd, sido, sgg_nm, road_nm, bld_nm, grp, geom) VALUES
('115303000028', false, 301, 0, '1153010700', '서울특별시', '구로구', '경인로', '경인중학교', true,
 ST_Transform(ST_SetSRID(ST_MakePoint(942890.707277, 1944454.571122), 5179), 4326)),
('122403160003', false, 97, 0, '1224013000', '전남광주통합특별시', '서구', '금부로', NULL, false,
 ST_Transform(ST_SetSRID(ST_MakePoint(941657.077682, 1682923.476077), 5179), 4326)),
('361102000002', false, 2130, 0, '3611010300', '세종특별자치시', NULL, '한누리대로', '세종특별자치시청', false,
 ST_Transform(ST_SetSRID(ST_MakePoint(981082.123765, 1831360.418206), 5179), 4326)),
-- 같은 도로명 + 번호, 다른 시도(실제로 서울 마포구와 경기 여주시에 양화로 165 가 있다)
('114403000001', false, 165, 0, '1144012100', '서울특별시', '마포구', '양화로', NULL, false,
 ST_SetSRID(ST_MakePoint(126.9236422, 37.5570904), 4326)),
('416703000001', false, 165, 0, '4167025000', '경기도', '여주시', '양화로', NULL, true,
 ST_SetSRID(ST_MakePoint(127.5578791, 37.2377808), 4326)),
-- 같은 도로명코드 + 번호가 법정동 둘에 있다(안성 산수화아파트처럼). 좌표만 다르게 둔다
('999993000001', false, 10, 0, '9999910100', '경기도', '안성시', '시험로', '북쪽동', true,
 ST_SetSRID(ST_MakePoint(127.0, 37.01), 4326)),
('999993000001', false, 10, 0, '9999925000', '경기도', '안성시', '시험로', '남쪽동', true,
 ST_SetSRID(ST_MakePoint(127.0, 37.00), 4326)),
-- 지하 주소(해운대로 지하 626)
('263503000002', true, 626, 0, '2635010500', '부산광역시', '해운대구', '해운대로', '부산지하철 해운대역', false,
 ST_SetSRID(ST_MakePoint(129.1592165, 35.1637755), 4326));
INSERT INTO juso_entrance_source (id, file_name, base_month, row_count, loaded_at) VALUES (1, 'fixture', '202611', 8, now());
