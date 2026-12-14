#!/usr/bin/env bash
# Periodic check that our regional bus lines still match where TAGO buses run.
#   1. dump regional_bus_route_stop (provider TAGO, refreshed by the app's
#      RegionalBusCatalogScheduler) → detect_tago_route_changes.py: routes whose current
#      stops are far from the feed's stops (farNew ≥ 10, county feeds excluded)
#   2. collect_tago_gps.py: vehicle GPS for those routes + a control sample, sequential
#   3. compare_tago_gps.py: p90 distance from GPS to the deployed lines, and H3 cells the
#      buses drive off the lines (--cells, needs h3: $HERE/venv) with GPS waypoints for them
#   4. routes with waypoints join the refresh list as shape_only (stops kept, line re-matched)
# Output = a dated directory with the refresh list (input to build_otp_graph.sh
# --tago-refresh: routes.tsv, stations.tsv, waypoints.tsv, pos.jsonl), the GPS evidence and
# deviations.geojson (map check).  Runs on the VPS (DB, key); read-only on prod.
#   one-time: python3 -m venv "$HERE/venv" && "$HERE/venv/bin/pip" install h3==4.5.1
#
#   FEED=/srv/.../shaped.gtfs.zip OUT=/srv/nextroute/tago-watch tago_route_watch.sh [hours]
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOURS="${1:-2}"
: "${FEED:?FEED=<deployed shaped gtfs zip>}"
: "${OUT:?OUT=<output root>}"
PG="${PG_CONTAINER:-nextroute-postgres-1}"
PY="$HERE/venv/bin/python"
[[ -x "$PY" ]] && "$PY" -c "import h3" 2>/dev/null \
  || { echo "no h3 venv at $HERE/venv (python3 -m venv $HERE/venv && $HERE/venv/bin/pip install h3==4.5.1)" >&2; exit 2; }
D="$OUT/$(date +%Y%m%d-%H%M)"
mkdir -p "$D"
exec 9>"$OUT/.lock"; flock -n 9 || { echo "another tago_route_watch is running" >&2; exit 3; }

echo "[watch] 1/4 dump + detect"
docker exec -i "$PG" sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At' > "$D/stations-all.tsv" <<'SQL'
select concat_ws(E'\t', route_id, city_code, stop_id, seq, case when waypoint then 't' else 'f' end, lat, lon,
                 replace(stop_name, E'\t', ' '), coalesce(up_down::text, ''), case when turn then 't' else 'f' end, route_no)
  from regional_bus_route_stop where provider = 'TAGO' order by route_id, seq;
SQL
python3 "$HERE/detect_tago_route_changes.py" --tago-stops "$D/stations-all.tsv" --feed "$FEED" \
  --report "$D/detect-report.json" --list-out "$D/routes.tsv"
awk -F'\t' 'NR==FNR { if ($0 !~ /^#/) w[$1]=1; next } ($1 in w)' "$D/routes.tsv" "$D/stations-all.tsv" > "$D/stations.tsv"

echo "[watch] 2/4 GPS (${HOURS}h, sequential)"
# flagged routes + 30 unflagged control routes, so a GPS-wide problem shows up as control failures
python3 - "$D/detect-report.json" "$D/routes.tsv" > "$D/gps-routes.tsv" <<'PY'
import json, random, sys
rows = json.load(open(sys.argv[1]))["rows"]
flagged = {l.split("\t")[0] for l in open(sys.argv[2]) if l.strip() and not l.startswith("#")}
ctrl = [r for r in rows if r["farNew"] == 0 and r["rid"] not in flagged]
random.Random(20261214).shuffle(ctrl)
for r in [r for r in rows if r["rid"] in flagged][:120] + ctrl[:30]:
    print(f"{r['rid']}\t{r['city']}")
PY
set -a; . /root/apps/nextroute/env/api.env; set +a     # TAGO_BUS_API (not echoed)
python3 "$HERE/collect_tago_gps.py" --routes "$D/gps-routes.tsv" --out "$D/pos.jsonl" --hours "$HOURS"

echo "[watch] 3/4 compare"
"$PY" "$HERE/compare_tago_gps.py" --feed deployed="$FEED" --gps "$D/pos.jsonl" --report "$D/gps-compare.json" \
  --cells --deviations-geojson "$D/deviations.geojson" --waypoints-out "$D/waypoints.tsv" --waypoint-feed deployed

echo "[watch] 4/4 waypoint routes → refresh list (shape_only)"
# a route with waypoints but no stop change (e.g. a control route) is re-matched on the feed's
# own stops; build_otp_graph.sh checks the fix on this GPS and stops if a deviation is left
added="$(awk -F'\t' 'NR==FNR { if ($0 !~ /^#/) r[$1]=1; next } $0 !~ /^#/ && !($1 in r) && !s[$1]++ { print $1 }' \
  "$D/routes.tsv" "$D/waypoints.tsv")"
for rid in $added; do
  printf '%s\t%s\t\t0\t0\tshape_only\n' "$rid" "$(awk -F'\t' -v r="$rid" '$1==r { print $2; exit }' "$D/stations-all.tsv")" >> "$D/routes.tsv"
done
awk -F'\t' 'NR==FNR { if ($0 !~ /^#/) w[$1]=1; next } ($1 in w)' "$D/routes.tsv" "$D/stations-all.tsv" > "$D/stations.tsv"
echo "[watch] waypoint routes added: $(printf '%s\n' $added | grep -c . || true)"
echo "[watch] done: $D (refresh list routes.tsv + stations.tsv + waypoints.tsv + pos.jsonl → build_otp_graph.sh --tago-refresh $D)"
