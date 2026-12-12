#!/usr/bin/env bash
# 보정 질의(PostgisSearchPointSnapAdapter 와 같은 SQL) 지연을 잰다. ods_div.tsv 100 끝점, 한 세션에서 첫 질의로 데운 뒤.
#   PSQL="docker exec -i st-pg psql -U myuser -d pointsnap" tools/search-point-snap/bench_snap_query.sh
# 출력: p50, p95, max (ms). 합격 기준 6: p95 <= 50ms
set -euo pipefail
: "${PSQL:?PSQL 환경 변수에 psql 명령을 준다}"
DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$DIR/../.." && pwd)"
ADAPTER="$ROOT/src/main/java/watoo/grd/nextroute/infrastructure/adapter/out/persistence/route/PostgisSearchPointSnapAdapter.java"

# 어댑터의 GOOD 술어를 그대로 가져온다(두 벌 관리 금지).
GOOD="$(awk '/static final String GOOD = """/{f=1;next} f&&/""";/{f=0} f' "$ADAPTER")"

sql_for() {   # lat lon
  local lat=$1 lon=$2
  local rdeg; rdeg="$(awk -v a="$lat" 'BEGIN{printf "%.8f", 100/(111320*cos(a*3.14159265358979/180))}')"
  cat <<SQL
WITH p AS (SELECT ST_SetSRID(ST_MakePoint($lon, $lat), 4326) AS g),
nearest AS (SELECT w.osm_id, ($GOOD) AS good FROM osm_walk_way w, p WHERE ST_DWithin(w.geom, p.g, 0.0015) ORDER BY w.geom <-> p.g LIMIT 1),
cand AS (SELECT w.osm_id, w.highway, ST_ClosestPoint(w.geom, p.g) AS cp FROM osm_walk_way w, p
         WHERE NOT (SELECT good FROM nearest) AND ST_DWithin(w.geom, p.g, $rdeg) AND ($GOOD) ORDER BY w.geom <-> p.g LIMIT 10),
checked AS (SELECT c.osm_id, c.highway, c.cp, ST_Distance(c.cp::geography, p.g::geography) AS d,
       (SELECT w2.osm_id FROM osm_walk_way w2 WHERE ST_DWithin(w2.geom, c.cp, 0.0005) ORDER BY w2.geom <-> c.cp, (w2.osm_id = c.osm_id) DESC LIMIT 1) AS nn
     FROM cand c, p)
SELECT (SELECT count(*) FROM nearest), (SELECT good FROM nearest), ch.osm_id
FROM (SELECT 1) one LEFT JOIN LATERAL (SELECT * FROM checked WHERE nn = osm_id AND d <= 100 ORDER BY d LIMIT 1) ch ON true;
SQL
}

{
  echo '\timing on'
  sql_for 37.5547 126.9707       # 데우기(측정 제외)
  cat "$DIR/ods_div.tsv" | while IFS=$'\t' read -r name olat olon dlat dlon rest; do
    [ -n "$olat" ] || continue
    sql_for "$olat" "$olon"
    sql_for "$dlat" "$dlon"
  done
} | $PSQL -q -At 2>&1 | grep -o 'Time: [0-9.]*' | awk '{print $2}' | tail -n +2 | sort -n | awk '
  {a[NR]=$1} END {
    if (NR == 0) { print "no samples"; exit 1 }
    p50=a[int(NR*0.5)>0?int(NR*0.5):1]; p95=a[int(NR*0.95)>0?int(NR*0.95):1];
    printf "samples=%d p50=%.1fms p95=%.1fms max=%.1fms\n", NR, p50, p95, a[NR] }'
