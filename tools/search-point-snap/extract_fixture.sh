#!/usr/bin/env bash
# IT 픽스처를 만든다: 검증 사례 4곳(김포공항 국내선, 인천공항 T1, 서울역, 에버랜드) 반경 약 400m 의 OSM 을 잘라
#   src/test/resources/pointsnap/fixture.osm.pbf   (적재 스크립트 셸 테스트 입력)
#   src/test/resources/pointsnap/fixture.sql       (PostgisSearchPointSnapAdapterIT 입력, V81 테이블 INSERT)
# 로 저장한다.
#
#   tools/search-point-snap/extract_fixture.sh <전국 osm.pbf>
#
# PSQL_ADMIN: 임시 DB 를 만들고 지울 psql 명령(기본: 로컬 스크래치 컨테이너 st-pg).
set -euo pipefail

PBF="${1:?usage: extract_fixture.sh <osm.pbf>}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/src/test/resources/pointsnap"
CONTAINER="${CONTAINER:-st-pg}"
PGUSER_="${PGUSER_:-myuser}"
DB=pointsnap_fixture
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$OUT"

# lat lon. 반경 약 400m = 위도 0.0036, 경도 0.0046
POINTS=(
  "37.55870 126.80290"   # 김포공항 국내선(출발)
  "37.44920 126.45080"   # 인천공항 1터미널(출발)
  "37.55470 126.97070"   # 서울역(도착)
  "37.29400 127.20250"   # 에버랜드(출발)
)
i=0
for p in "${POINTS[@]}"; do
  read -r lat lon <<<"$p"
  bbox="$(awk -v a="$lat" -v o="$lon" 'BEGIN{printf "%.5f,%.5f,%.5f,%.5f", o-0.0046, a-0.0036, o+0.0046, a+0.0036}')"
  osmium extract -b "$bbox" --strategy complete_ways "$PBF" -o "$WORK/p$i.osm.pbf" --overwrite
  i=$((i+1))
done
osmium merge "$WORK"/p*.osm.pbf -o "$OUT/fixture.osm.pbf" --overwrite

docker exec "$CONTAINER" psql -U "$PGUSER_" -d postgres -q -c "DROP DATABASE IF EXISTS $DB" -c "CREATE DATABASE $DB"
docker exec "$CONTAINER" psql -U "$PGUSER_" -d "$DB" -q -c "CREATE EXTENSION postgis"
docker exec -i "$CONTAINER" psql -U "$PGUSER_" -d "$DB" -v ON_ERROR_STOP=1 -q < "$ROOT/src/main/resources/db/migration/V81__create_search_point_snap_osm.sql"
PSQL="docker exec -i $CONTAINER psql -U $PGUSER_ -d $DB" "$ROOT/tools/search-point-snap/load_osm_snap_data.sh" "$OUT/fixture.osm.pbf"

{
  echo "-- extract_fixture.sh 로 만든 파일. 손으로 고치지 않는다."
  docker exec "$CONTAINER" pg_dump -U "$PGUSER_" -d "$DB" --data-only --inserts --no-owner --no-comments \
      -t osm_walk_way -t osm_station_area -t osm_snap_source \
    | grep -E '^INSERT INTO '
} > "$OUT/fixture.sql"

docker exec "$CONTAINER" psql -U "$PGUSER_" -d postgres -q -c "DROP DATABASE $DB"
echo "fixture.sql: $(grep -c '^INSERT' "$OUT/fixture.sql") 행" >&2
