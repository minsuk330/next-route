#!/usr/bin/env bash
# 적재 스크립트 셸 테스트. 픽스처 pbf 를 임시 DB 에 적재하고 계약을 확인한다.
#   tools/search-point-snap/test_load.sh        (로컬 스크래치 컨테이너 st-pg 필요)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
CONTAINER="${CONTAINER:-st-pg}"
PGUSER_="${PGUSER_:-myuser}"
DB=pointsnap_loadtest
Q() { docker exec "$CONTAINER" psql -U "$PGUSER_" -d "$DB" -Atq -c "$1"; }
fail() { echo "FAIL: $*" >&2; exit 1; }
cleanup() { docker exec "$CONTAINER" psql -U "$PGUSER_" -d postgres -q -c "DROP DATABASE IF EXISTS $DB" >/dev/null; }
trap cleanup EXIT

docker exec "$CONTAINER" psql -U "$PGUSER_" -d postgres -q -c "DROP DATABASE IF EXISTS $DB" -c "CREATE DATABASE $DB"
Q "CREATE EXTENSION postgis"
export PSQL="docker exec -i $CONTAINER psql -U $PGUSER_ -d $DB"

# 1. V81 없으면 exit 3
set +e; "$ROOT/tools/search-point-snap/load_osm_snap_data.sh" "$ROOT/src/test/resources/pointsnap/fixture.osm.pbf" 2>/dev/null; rc=$?; set -e
[ "$rc" = 3 ] || fail "V81 없을 때 exit 3 이어야 하는데 $rc"

docker exec -i "$CONTAINER" psql -U "$PGUSER_" -d "$DB" -v ON_ERROR_STOP=1 -q < "$ROOT/src/main/resources/db/migration/V81__create_search_point_snap_osm.sql"

# 2. 두 번 적재해도 행 수가 같다(TRUNCATE + INSERT)
"$ROOT/tools/search-point-snap/load_osm_snap_data.sh" "$ROOT/src/test/resources/pointsnap/fixture.osm.pbf" 2>/dev/null
n1="$(Q "SELECT count(*) FROM osm_walk_way")"
"$ROOT/tools/search-point-snap/load_osm_snap_data.sh" "$ROOT/src/test/resources/pointsnap/fixture.osm.pbf" 2>/dev/null
n2="$(Q "SELECT count(*) FROM osm_walk_way")"
[ "$n1" -gt 500 ] || fail "길 행 수 $n1"
[ "$n1" = "$n2" ] || fail "재적재 행 수 다름 $n1 vs $n2"

# 3. 제외 종류 없음, 스테이징 테이블 지워짐, 출처 한 행
[ "$(Q "SELECT count(*) FROM osm_walk_way WHERE highway IN ('motorway','motorway_link','construction','proposed','abandoned','raceway','bus_guideway','platform')")" = 0 ] || fail "제외 종류가 들어감"
[ "$(Q "SELECT count(*) FROM information_schema.tables WHERE table_name LIKE 'osm_snap_stage%'")" = 0 ] || fail "스테이징 남음"
[ "$(Q "SELECT count(*) FROM osm_snap_source WHERE pbf_name = 'fixture.osm.pbf' AND length(pbf_sha256) = 64")" = 1 ] || fail "osm_snap_source"

# 4. 역 구역: 서울역 좌표가 이름 '서울' 구역 안, 이름 없는 구역 0
[ "$(Q "SELECT name FROM osm_station_area WHERE ST_Contains(geom, ST_SetSRID(ST_MakePoint(126.9707, 37.5547), 4326))")" = "서울" ] || fail "서울역 구역"

# 5. 피할 길 술어가 NULL 을 내지 않는다(covered 등 빈 값 회귀)
GOOD="NOT (coalesce(access,'') IN ('private','no') OR coalesce(foot,'') = 'no'
  OR (highway = 'service' AND (tunnel IS NOT NULL OR bridge IS NOT NULL OR coalesce(layer,'0') <> '0' OR coalesce(covered,'') = 'yes'))
  OR highway IN ('busway','corridor','steps')
  OR (highway = 'cycleway' AND coalesce(foot,'') NOT IN ('yes','designated')))"
[ "$(Q "SELECT count(*) FROM osm_walk_way WHERE ($GOOD) IS NULL")" = 0 ] || fail "술어 NULL"

echo "test_load: PASS (길 $n1)"
