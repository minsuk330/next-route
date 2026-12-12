#!/usr/bin/env bash
# 검색 좌표 보정(search-point-snap)용 OSM 데이터를 V81 테이블에 적재한다.
#
#   tools/search-point-snap/load_osm_snap_data.sh <osm.pbf>
#
# PSQL 환경 변수에 psql 실행 명령을 준다(표준 입력으로 데이터를 흘려 보낸다). 예:
#   PSQL="docker exec -i st-pg psql -U myuser -d pointsnap"                       # 로컬
#   PSQL="ssh vps docker exec -i nextroute-postgres psql -U <user> -d <db>"     # 운영(사용자 실행)
#
# - 테이블은 만들지 않는다. V81 이 앱 기동 때 Flyway 로 만든다. 없으면 "V81 먼저 배포" 로 실패한다.
# - 길과 역 구역을 UNLOGGED 스테이징 테이블에 COPY 한 뒤, 한 트랜잭션에서 TRUNCATE + INSERT + osm_snap_source upsert.
#   그래서 앱은 적재 도중에도 옛 데이터 또는 새 데이터 중 하나만 본다.
# - 필요: osmium(1.14+), sha256sum 또는 shasum.
set -euo pipefail

PBF="${1:?usage: load_osm_snap_data.sh <osm.pbf>}"
: "${PSQL:?PSQL 환경 변수에 psql 명령을 준다}"
[ -f "$PBF" ] || { echo "pbf 없음: $PBF" >&2; exit 2; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

psql_c() { $PSQL -v ON_ERROR_STOP=1 -Atq -c "$1"; }

# 0. V81 확인
if [ "$(psql_c "SELECT count(*) FROM information_schema.tables WHERE table_name IN ('osm_walk_way','osm_station_area','osm_snap_source')")" != "3" ]; then
  echo "V81 테이블이 없다. V81 포함 앱을 먼저 배포한다." >&2
  exit 3
fi

if command -v sha256sum >/dev/null; then SHA="$(sha256sum "$PBF" | cut -d' ' -f1)"; else SHA="$(shasum -a 256 "$PBF" | cut -d' ' -f1)"; fi
NAME="$(basename "$PBF")"

# 1. 길: highway 가 있는 way 전부(제외 종류는 INSERT 에서 거른다)
osmium tags-filter "$PBF" w/highway -o "$WORK/hw.osm.pbf" --overwrite
osmium export "$WORK/hw.osm.pbf" --geometry-types=linestring -a id -f geojsonseq \
  --format-option=print_record_separator=false -o "$WORK/hw.geojsonseq" --overwrite

# 2. 역 구역: public_transport=station 또는 railway=station 인 닫힌 way, multipolygon relation
osmium tags-filter "$PBF" nwr/public_transport=station nwr/railway=station -o "$WORK/st.osm.pbf" --overwrite
osmium export "$WORK/st.osm.pbf" --geometry-types=polygon -a type,id -f geojsonseq \
  --format-option=print_record_separator=false -o "$WORK/st.geojsonseq" --overwrite

echo "길 $(wc -l < "$WORK/hw.geojsonseq" | tr -d ' ') 개, 역 구역 후보 $(wc -l < "$WORK/st.geojsonseq" | tr -d ' ') 개" >&2

# 3. 스테이징(UNLOGGED, 적재 뒤 지움). QUOTE, DELIMITER 를 본문에 없는 제어 문자로 둬 한 줄 = jsonb 한 값.
psql_c "DROP TABLE IF EXISTS osm_snap_stage_way, osm_snap_stage_area;
        CREATE UNLOGGED TABLE osm_snap_stage_way (j jsonb);
        CREATE UNLOGGED TABLE osm_snap_stage_area (j jsonb);"
$PSQL -v ON_ERROR_STOP=1 -q -c "\\copy osm_snap_stage_way(j) FROM STDIN WITH (FORMAT csv, QUOTE e'\\x01', DELIMITER e'\\x02')" < "$WORK/hw.geojsonseq"
$PSQL -v ON_ERROR_STOP=1 -q -c "\\copy osm_snap_stage_area(j) FROM STDIN WITH (FORMAT csv, QUOTE e'\\x01', DELIMITER e'\\x02')" < "$WORK/st.geojsonseq"

# 4. 한 트랜잭션에서 교체
$PSQL -v ON_ERROR_STOP=1 -q <<SQL
BEGIN;
TRUNCATE osm_walk_way, osm_station_area;
INSERT INTO osm_walk_way (osm_id, highway, service, access, foot, bridge, tunnel, layer, covered, indoor, geom)
SELECT (p->>'@id')::bigint, p->>'highway', p->>'service', p->>'access', p->>'foot', p->>'bridge', p->>'tunnel',
       p->>'layer', p->>'covered', p->>'indoor', ST_SetSRID(ST_GeomFromGeoJSON(j->>'geometry'), 4326)
FROM (SELECT j, j->'properties' AS p FROM osm_snap_stage_way) s
WHERE p->>'highway' NOT IN ('motorway','motorway_link','construction','proposed','abandoned','raceway','bus_guideway','platform')
ON CONFLICT (osm_id) DO NOTHING;
INSERT INTO osm_station_area (osm_type, osm_id, name, tags, geom)
SELECT left(p->>'@type', 1), (p->>'@id')::bigint, btrim(p->>'name'),
       concat_ws(';', 'public_transport=' || (p->>'public_transport'), 'railway=' || (p->>'railway'), 'building=' || (p->>'building')),
       ST_Multi(ST_SetSRID(ST_GeomFromGeoJSON(j->>'geometry'), 4326))
FROM (SELECT j, j->'properties' AS p FROM osm_snap_stage_area) s
WHERE coalesce(btrim(p->>'name'), '') <> ''
  AND (p->>'public_transport' = 'station' OR p->>'railway' = 'station')
ON CONFLICT (osm_type, osm_id) DO NOTHING;
INSERT INTO osm_snap_source (id, pbf_name, pbf_sha256, loaded_at) VALUES (1, '$NAME', '$SHA', now())
ON CONFLICT (id) DO UPDATE SET pbf_name = EXCLUDED.pbf_name, pbf_sha256 = EXCLUDED.pbf_sha256, loaded_at = EXCLUDED.loaded_at;
COMMIT;
DROP TABLE osm_snap_stage_way, osm_snap_stage_area;
ANALYZE osm_walk_way;
ANALYZE osm_station_area;
SQL

psql_c "SELECT 'osm_walk_way=' || count(*) FROM osm_walk_way" >&2
psql_c "SELECT 'osm_station_area=' || count(*) FROM osm_station_area" >&2
psql_c "SELECT 'source=' || pbf_name || ' ' || pbf_sha256 FROM osm_snap_source" >&2
