#!/usr/bin/env bash
# One long TAGO GPS collection, evenly paced (collect_tago_gps.py --rate). Runs on the VPS.
# Shares tago_route_watch.sh's lock, so the two never call TAGO at the same time.
#
#   tago_gps_day.sh test ROUTES OUTDIR                    1, 2, 4 calls/s for 5 min each, stops at the first 429
#   tago_gps_day.sh run  ROUTES OUTDIR RATE UNTIL [MAX]   until UNTIL (YYYY-MM-DDTHH:MM) or MAX calls (450000)
#
# WORKERS (default 3) caps the calls in flight: 4-5 at once got HTTP 429 (2026-12-13).
set -euo pipefail
export TZ=Asia/Seoul
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODE="${1:?test|run}"; ROUTES="${2:?routes tsv}"; D="${3:?output dir}"
WORKERS="${WORKERS:-3}"
LOCK="${LOCK:-/srv/nextroute/tago-watch/.lock}"
ENV_FILE="${ENV_FILE:-/root/apps/nextroute/env/api.env}"
test -s "$ROUTES" || { echo "no routes: $ROUTES" >&2; exit 2; }
mkdir -p "$D"
exec 9>"$LOCK"; flock -n 9 || { echo "another TAGO collection is running" >&2; exit 3; }
[[ "$(df -Pk "$D" | awk 'NR==2 { print $4 }')" -gt 5000000 ]] || { echo "less than 5 GB free at $D" >&2; exit 2; }
set -a; . "$ENV_FILE"; set +a     # TAGO_BUS_API (not echoed)

case "$MODE" in
  test)
    for rate in 1 2 4; do
      s="$(python3 "$HERE/collect_tago_gps.py" --routes "$ROUTES" --out "$D/test-$rate.jsonl" \
        --rate "$rate" --workers "$WORKERS" --hours 0.0834 --max-calls 1500)" || true
      echo "$(date +%T) rate=$rate $s" | tee -a "$D/test.log"
      python3 -c 'import json,sys; sys.exit(json.loads(sys.argv[1])["http429"] > 0)' "$s" \
        || { echo "429 at rate $rate: stop" | tee -a "$D/test.log"; break; }
    done ;;
  run)
    RATE="${4:?calls per second}"; UNTIL="${5:?YYYY-MM-DDTHH:MM}"; MAX="${6:-450000}"
    echo "$(date '+%F %T') start rate=$RATE until=$UNTIL max=$MAX routes=$(grep -vc '^#' "$ROUTES")" | tee -a "$D/run.log"
    python3 "$HERE/collect_tago_gps.py" --routes "$ROUTES" --out "$D/pos.jsonl" \
      --rate "$RATE" --workers "$WORKERS" --until "$UNTIL" --max-calls "$MAX" | tee -a "$D/run.log" ;;
  *) echo "unknown mode $MODE" >&2; exit 2 ;;
esac
