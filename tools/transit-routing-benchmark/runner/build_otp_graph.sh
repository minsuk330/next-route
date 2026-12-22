#!/usr/bin/env bash
# Build an OTP graph with pfaedle transit shapes for a given profile.
#   --profile seoul     수도권 bbox feed (P3/P4). Graph built in a container via
#                       compose.seoul-otp.yml. Same behavior as the old
#                       build_seoul_graph.sh (which now just calls this).
#   --profile national  전국(제주 제외) feed (national-otp-shapes). Graph built with
#                       the host JVM: the no-shape national build peaked at 11.6GiB
#                       heap, more than the Docker Desktop VM (7.75GB) can give.
#
# Pipeline:
#   1. GTFS  — reuse the profile's input feed (seoul: or regenerate from KTDB raw
#              via prepare_gtfs.py --from-ktdb).
#   2. pfaedle — map-match trips of --mots against the nationwide OSM, adding
#                shapes.txt. Image is pinned by digest (NOT :latest); ENTRYPOINT is
#                `pfaedle`, so pass ARGS ONLY (a stray `pfaedle` word is read as a
#                second feed → "Multiple feeds only allowed in filter mode").
#   2b-2f — national zip→zip edits, in this order: 2b GBIS (--gbis), 2d bus runtimes
#              (--bus-runtime-coefficients), 2g added trips (--add-trips), 2e subway corrections
#              (--subway-corrections), 2c virtual stations (--station-entrances), 2f calendar end (--calendar-end),
#              2h metro weekday/Saturday/holiday services (--day-types + --holidays, after 2f so the holiday
#              guard sees the final service range).
#              --from-zip <finished feed> skips 1-2c and runs only 2g/2e/2f/2h on it.
#   3. gate  — compute_shape_quality.py prints the per-trip metric distribution and,
#              when --thresholds is given, writes coverage-index.json.
#   4. package — zip the shaped feed and (unless --report-only) rebuild the OTP graph.
#
# --report-only stops after step 3 (first run: get the distribution, then pick
# thresholds with the data — PLAN "임계값은 전량 실행 분포 보고 확정").
set -euo pipefail

# --- pins (change deliberately; recorded in release-manifest.json) ------------
PFAEDLE_DIGEST="sha256:af4fdc647699ea1ffe5150fd1f9d264c465c2876710ea749e8cb284f13abd20d"
PFAEDLE_IMAGE="ghcr.io/ad-freiburg/pfaedle@${PFAEDLE_DIGEST}"
OSM_ROADS="data/input/south-korea-260903.osm.pbf"   # pfaedle input (both profiles)

# --- options ------------------------------------------------------------------
PROFILE=""
REPORT_ONLY=0
FROM_KTDB=""
THRESHOLDS=""
GRAPH_VERSION=""
MOTS="bus"      # pfaedle -m (mode-of-transport to map-match).
MODES="bus"     # compute_shape_quality.py --modes (gate/report scope). Independent
                # of MOTS — e.g. report on bus+subway while only re-matching subway.
INPUT_OVERRIDE=""   # --input: feed dir or zip to match instead of the profile feed.
                    # Chain passes: pfaedle keeps other modes' shapes, so feed the
                    # bus-shaped output (dir) into the subway pass.
PFAEDLE_CONFIG=""   # --pfaedle-config: full pfaedle.cfg replacing the image default
                    # (e.g. config/otp-national/pfaedle-subway-rail.cfg).
SKIP_MATCH=0        # --skip-match: reuse the existing shape-build/gtfs-out (steps 1-2
                    # skipped), e.g. to build the graph from already reviewed passes.
FROM_SHAPED_ZIP=0   # --from-shaped-zip: steps 1-2 skipped, gtfs-out = the profile's current
                    # shaped zip (national: gtfs-out on disk no longer holds stop_times/shapes).
GBIS_DIR=""         # --gbis DIR: step 2b, rewrite Gyeonggi bus trips with GBIS stations and
                    # shapes (apply_gbis_routes.py; cache from fetch_gbis_routes.py).
BUS_RUNTIME_COEF="" # --bus-runtime-coefficients JSON: step 2d, re-time bus stop_times per region
                    # (calibrate_bus_runtimes.py; config/otp-national/bus-runtime-coefficients.json).
BUS_SECTION_TIMES="" # --bus-section-times CSV: with step 2d, stop-pair hourly running times (Seoul TOPIS,
                    # fetch_seoul_section_times.py) used instead of the formula where a pair is known.
STATION_ENTRANCES="" # --station-entrances CSV: step 2c, one virtual station per metro platform = platform + OSM exits
                    # (add_station_entrances.py; CSV = src/main/resources/subway/entrances.csv).
SUBWAY_CORRECTIONS="" # --subway-corrections JSON: step 2e (after 2d, before 2c), hand fixes to the KTDB metro
                    # timetable (apply_subway_corrections.py; config/otp-national/subway-corrections.json).
CALENDAR_END=""     # --calendar-end YYYYMMDD: step 2f, move calendar.txt end_date later (extend_calendar.py). Fails
                    # when build-config.json transitServiceEnd (P2M from today) would cut the graph earlier.
ADD_TRIPS=()        # --add-trips JSON (repeatable): step 2g (after 2d, before 2e), metro trips KTDB lacks, from the Seoul
                    # timetable API (add_missing_trips.py; config/otp-national/added-trips/*.json, #385 7호선 하행).
DAY_TYPES=""        # --day-types DIR: step 2h (last), routes with a data file move to M_WD and get Saturday/holiday
                    # trips (apply_day_types.py; config/otp-national/day-types/*.json, #557). Needs --holidays.
HOLIDAYS=""         # --holidays JSON: public holidays for step 2h (config/otp-national/kr-holidays.json).
SEOUL_BUS_DIR=""    # --seoul-bus DIR: step 2i (after 2h), rewrite Seoul bus trips with the official ws.bus.go.kr
                    # stations and shapes (apply_gbis_routes.py --provider seoul; cache from fetch_seoul_routes.py).
SEOUL_NEW_ROUTES="" # --seoul-new-routes TSV: step 2j, add Seoul routes the feed lacks (add_seoul_routes.py;
                    # route_id, name, type, headway min, first HHMM, last HHMM). Needs --seoul-bus.
TAGO_REFRESH=""     # --tago-refresh DIR: step 2l, TAGO regional routes whose stops changed since the feed (dir holds
                    # routes.tsv from detect_tago_route_changes.py and stations.tsv, a regional_bus_route_stop dump).
                    # Lines come from pfaedle on the TAGO station order (make_tago_lines.py), then
                    # apply_gbis_routes.py --provider tago rewrites the listed routes only.
TAGO_OSM="${TAGO_OSM:-data/input/south-korea-260929-nojeju-osmfix.osm.pbf}"   # step 2l pfaedle input (validated 2026-12-13)
# a match group may use other roads: <refresh>/group-osm.tsv (group, pbf relative to here), e.g. the Busan Eco Delta
# roads opened in osm-patches.osc for route 122 only, so the other routes keep the roads they were matched on
TAGO_CELLS_PY="${TAGO_CELLS_PY:-python3}"   # step 2l waypoint check: a python with h3 (only when DIR has waypoints.tsv)
TAGO_NEW_ROUTES=""  # --tago-new-routes DIR: step 2m (after 2l), add TAGO routes as new routes with trips built from
                    # first/last bus and headway (add_tago_routes.py). DIR holds routes.tsv (route_id, city, add|replace),
                    # stations.tsv, info.tsv (collect_tago_route_info.py), optional replace-prefix.txt (cities whose old
                    # routes all go, KJB #685). Its replace routes and prefix cities are dropped from step 2l's list.
STATION_PATHWAYS=0  # --station-pathways: step 2k (last feed edit), exit ↔ platform and transfer pathways
                    # (add_station_pathways.py). Needs the OTP build that re-links entrances after island
                    # pruning (otp-patches/): pass OTP_JAR and OTP_JAR_SHA256 for it.
FROM_ZIP=""         # --from-zip PATH: steps 1-2c skipped, start from a finished feed (e.g. the deployed zip) and
                    # run only 2e/2f on it. The output zip is PATH + suffixes, so PATH is never overwritten.
while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile) PROFILE="$2"; shift 2 ;;
    --subway-corrections) SUBWAY_CORRECTIONS="$2"; shift 2 ;;
    --calendar-end) CALENDAR_END="$2"; shift 2 ;;
    --add-trips) ADD_TRIPS+=("$2"); shift 2 ;;
    --day-types) DAY_TYPES="$2"; shift 2 ;;
    --holidays) HOLIDAYS="$2"; shift 2 ;;
    --from-zip) FROM_ZIP="$2"; shift 2 ;;
    --seoul-bus) SEOUL_BUS_DIR="$2"; shift 2 ;;
    --station-pathways) STATION_PATHWAYS=1; shift ;;
    --tago-refresh) TAGO_REFRESH="$2"; shift 2 ;;
    --tago-new-routes) TAGO_NEW_ROUTES="$2"; shift 2 ;;
    --seoul-new-routes) SEOUL_NEW_ROUTES="$2"; shift 2 ;;
    --input) INPUT_OVERRIDE="$2"; shift 2 ;;
    --pfaedle-config) PFAEDLE_CONFIG="$2"; shift 2 ;;
    --skip-match) SKIP_MATCH=1; shift ;;
    --from-shaped-zip) FROM_SHAPED_ZIP=1; shift ;;
    --gbis) GBIS_DIR="$2"; shift 2 ;;
    --station-entrances) STATION_ENTRANCES="$2"; shift 2 ;;
    --bus-runtime-coefficients) BUS_RUNTIME_COEF="$2"; shift 2 ;;
    --bus-section-times) BUS_SECTION_TIMES="$2"; shift 2 ;;
    --report-only) REPORT_ONLY=1; shift ;;
    --from-ktdb) FROM_KTDB="$2"; shift 2 ;;
    --thresholds) THRESHOLDS="$2"; shift 2 ;;
    --graph-version) GRAPH_VERSION="$2"; shift 2 ;;
    --mots) MOTS="$2"; shift 2 ;;
    --modes) MODES="$2"; shift 2 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"   # tools/transit-routing-benchmark
cd "$HERE"

# --- profile ------------------------------------------------------------------
case "$PROFILE" in
  seoul)
    # graph.obj 는 OTP serialization id 로 잠긴다. 배포 대상 OTP 와 다른 빌드로 만들면 로드 거부.
    # 배포용은 항상 VPS 에 떠 있는 이미지를 넘길 것: OTP_IMAGE=nextroute-otp:<tag> ...
    export OTP_IMAGE="${OTP_IMAGE:-opentripplanner/opentripplanner:2.9.0}"
    CAL_CENTER="20260907"
    CAL_MARGIN="62"
    BBOX="126.5,37.2,127.4,38.0"
    INPUT_ZIP="data/input/seoul-bbox-202503.gtfs.zip"
    SHAPED_ZIP="data/input/seoul-bbox-202503.gtfs.zip"   # replaced in-place on full build
    DEPLOY_DIR="data/otp-seoul"
    ;;
  national)
    [[ -z "$FROM_KTDB" ]] || { echo "--from-ktdb is seoul-only (national feed is fixed input, PLAN Phase 1)" >&2; exit 2; }
    INPUT_ZIP="data/input/national-nojeju-202503.gtfs.zip"
    SHAPED_ZIP="data/input/national-nojeju-202503-shaped.gtfs.zip"   # input stays untouched
    DEPLOY_DIR="data/otp-national"
    # Must be the jar baked into the deployed image (label site.refit.otp.jar-sha256).
    OTP_JAR="${OTP_JAR:-data/input/otp-h-only-9dbfb229.jar}"
    OTP_JAR_SHA256="${OTP_JAR_SHA256:-56aebe272e0f204f4af05ce945fc23514dbb354a750ea42fbd46945f7e1378f7}"
    OTP_SERIALIZATION_ID="278"
    OTP_JAVA="${OTP_JAVA:-/opt/homebrew/opt/openjdk@25/bin/java}"   # image runtime = Temurin 25
    OTP_BUILD_XMX="${OTP_BUILD_XMX:-12g}"
    # Street graph for OTP: Geofabrik 260929, Jeju cut off (south of 33.7N) with
    #   osmium extract -b 124.0,33.7,132.0,39.0 --strategy complete_ways
    # 260903 (the pfaedle input) is no longer on Geofabrik; shapes already live in GTFS,
    # so the street OSM date does not have to match the matching OSM.
    OTP_OSM="${OTP_OSM:-data/input/south-korea-260929-nojeju.osm.pbf}"
    ;;
  *) echo "--profile seoul|national is required" >&2; exit 2 ;;
esac
SOURCE_SHAPED_ZIP="$SHAPED_ZIP"
if [[ -n "$FROM_ZIP" ]]; then
  [[ "$PROFILE" == "national" ]] || { echo "--from-zip is national-only" >&2; exit 2; }
  # The rebuild-from-deployed-feed path: everything before 2e is already in the zip.
  [[ -z "$GBIS_DIR$BUS_RUNTIME_COEF$BUS_SECTION_TIMES$STATION_ENTRANCES$INPUT_OVERRIDE$PFAEDLE_CONFIG" ]] \
    || { echo "--from-zip skips steps 1-2c; drop --gbis/--bus-runtime-*/--station-entrances/--input/--pfaedle-config" >&2; exit 2; }
  [[ "$SKIP_MATCH$FROM_SHAPED_ZIP" == "00" ]] || { echo "--from-zip excludes --skip-match/--from-shaped-zip" >&2; exit 2; }
  [[ -n "$SUBWAY_CORRECTIONS$CALENDAR_END$DAY_TYPES$SEOUL_BUS_DIR$TAGO_REFRESH$TAGO_NEW_ROUTES" || ${#ADD_TRIPS[@]} -gt 0 || "$STATION_PATHWAYS" == "1" ]] \
    || { echo "--from-zip needs --add-trips, --subway-corrections, --calendar-end, --day-types --seoul-bus, --tago-refresh, --tago-new-routes and/or --station-pathways (else it would rebuild the same feed)" >&2; exit 2; }
  [[ "$FROM_ZIP" != /* && "$FROM_ZIP" == *.gtfs.zip ]] \
    || { echo "--from-zip must be a *.gtfs.zip path relative to tools/transit-routing-benchmark" >&2; exit 2; }
  test -s "$FROM_ZIP" || { echo "--from-zip not found: $FROM_ZIP" >&2; exit 2; }
  # Output = input name + suffixes below. Unlike --skip-match (which packages into the pfaedle zip), this
  # can never land on the from-zip, the pfaedle zip or an earlier rollback zip.
  SHAPED_ZIP="$FROM_ZIP"
fi
if [[ -n "$GBIS_DIR" ]]; then
  [[ "$PROFILE" == "national" ]] || { echo "--gbis is national-only" >&2; exit 2; }
  test -d "$GBIS_DIR" || { echo "--gbis dir not found: $GBIS_DIR" >&2; exit 2; }
  # Never overwrite the pfaedle-only zip: it is the rollback source.
  SHAPED_ZIP="${SHAPED_ZIP%.gtfs.zip}-gbis.gtfs.zip"
fi
if [[ -n "$BUS_RUNTIME_COEF" ]]; then
  [[ "$PROFILE" == "national" ]] || { echo "--bus-runtime-coefficients is national-only" >&2; exit 2; }
  test -s "$BUS_RUNTIME_COEF" || { echo "--bus-runtime-coefficients json not found: $BUS_RUNTIME_COEF" >&2; exit 2; }
  SHAPED_ZIP="${SHAPED_ZIP%.gtfs.zip}-busrt.gtfs.zip"
fi
if [[ -n "$BUS_SECTION_TIMES" ]]; then
  [[ -n "$BUS_RUNTIME_COEF" ]] || { echo "--bus-section-times needs --bus-runtime-coefficients" >&2; exit 2; }
  test -s "$BUS_SECTION_TIMES" || { echo "--bus-section-times csv not found: $BUS_SECTION_TIMES" >&2; exit 2; }
fi
if [[ -n "$STATION_ENTRANCES" ]]; then
  [[ "$PROFILE" == "national" ]] || { echo "--station-entrances is national-only" >&2; exit 2; }
  test -s "$STATION_ENTRANCES" || { echo "--station-entrances csv not found: $STATION_ENTRANCES" >&2; exit 2; }
  # Same rule as --gbis: keep the previous zip as the rollback source.
  SHAPED_ZIP="${SHAPED_ZIP%.gtfs.zip}-entrances.gtfs.zip"
fi
if [[ ${#ADD_TRIPS[@]} -gt 0 ]]; then
  [[ "$PROFILE" == "national" ]] || { echo "--add-trips is national-only" >&2; exit 2; }
  for f in "${ADD_TRIPS[@]}"; do test -s "$f" || { echo "--add-trips json not found: $f" >&2; exit 2; }; done
  SHAPED_ZIP="${SHAPED_ZIP%.gtfs.zip}-addtrips.gtfs.zip"
fi
if [[ -n "$SUBWAY_CORRECTIONS" ]]; then
  [[ "$PROFILE" == "national" ]] || { echo "--subway-corrections is national-only" >&2; exit 2; }
  test -s "$SUBWAY_CORRECTIONS" || { echo "--subway-corrections json not found: $SUBWAY_CORRECTIONS" >&2; exit 2; }
  SHAPED_ZIP="${SHAPED_ZIP%.gtfs.zip}-subwayfix.gtfs.zip"
fi
if [[ -n "$CALENDAR_END" ]]; then
  [[ "$PROFILE" == "national" ]] || { echo "--calendar-end is national-only (seoul: --from-ktdb window)" >&2; exit 2; }
  [[ "$CALENDAR_END" =~ ^[0-9]{8}$ ]] || { echo "--calendar-end must be YYYYMMDD" >&2; exit 2; }
  SHAPED_ZIP="${SHAPED_ZIP%.gtfs.zip}-calend${CALENDAR_END}.gtfs.zip"
fi
if [[ -n "$DAY_TYPES$HOLIDAYS" ]]; then
  [[ "$PROFILE" == "national" ]] || { echo "--day-types is national-only" >&2; exit 2; }
  [[ -n "$DAY_TYPES" && -n "$HOLIDAYS" ]] || { echo "--day-types and --holidays go together" >&2; exit 2; }
  compgen -G "$DAY_TYPES/*.json" > /dev/null || { echo "--day-types has no *.json: $DAY_TYPES" >&2; exit 2; }
  test -s "$HOLIDAYS" || { echo "--holidays json not found: $HOLIDAYS" >&2; exit 2; }
  SHAPED_ZIP="${SHAPED_ZIP%.gtfs.zip}-daytypes.gtfs.zip"
fi
if [[ -n "$SEOUL_BUS_DIR$SEOUL_NEW_ROUTES" ]]; then
  [[ "$PROFILE" == "national" ]] || { echo "--seoul-bus is national-only" >&2; exit 2; }
  [[ -n "$SEOUL_BUS_DIR" ]] || { echo "--seoul-new-routes needs --seoul-bus (same cache)" >&2; exit 2; }
  compgen -G "$SEOUL_BUS_DIR/*.stations.json" > /dev/null || { echo "--seoul-bus has no *.stations.json: $SEOUL_BUS_DIR" >&2; exit 2; }
  [[ -z "$SEOUL_NEW_ROUTES" ]] || test -s "$SEOUL_NEW_ROUTES" || { echo "--seoul-new-routes tsv not found: $SEOUL_NEW_ROUTES" >&2; exit 2; }
  SHAPED_ZIP="${SHAPED_ZIP%.gtfs.zip}-seoulbus.gtfs.zip"
fi
if [[ "$STATION_PATHWAYS" == "1" ]]; then
  [[ "$PROFILE" == "national" ]] || { echo "--station-pathways is national-only" >&2; exit 2; }
  # The stock OTP build leaves entrances on pruned street islands unreachable (구로, 상록수 …).
  [[ "$(basename "$OTP_JAR")" == *entrance-relink* ]] \
    || { echo "--station-pathways needs the entrance-relink OTP build: set OTP_JAR and OTP_JAR_SHA256 (see otp-patches/)" >&2; exit 2; }
  SHAPED_ZIP="${SHAPED_ZIP%.gtfs.zip}-pathways.gtfs.zip"
fi
if [[ -n "$TAGO_REFRESH" ]]; then
  [[ "$PROFILE" == "national" ]] || { echo "--tago-refresh is national-only" >&2; exit 2; }
  test -s "$TAGO_REFRESH/routes.tsv" && test -s "$TAGO_REFRESH/stations.tsv" \
    || { echo "--tago-refresh needs routes.tsv and stations.tsv in $TAGO_REFRESH" >&2; exit 2; }
  [[ -f "$TAGO_OSM" && $(stat -L -f %z "$TAGO_OSM") -gt 50000000 ]] || { echo "TAGO_OSM missing or too small: $TAGO_OSM" >&2; exit 2; }
  if [[ -s "$TAGO_REFRESH/waypoints.tsv" ]]; then
    # GPS waypoints (tago_route_watch.sh) re-match lines; the fix is checked on the same GPS with H3 cells
    TAGO_GPS="$TAGO_REFRESH/pos.jsonl"; [[ -s "$TAGO_GPS" ]] || TAGO_GPS="$TAGO_REFRESH/pos.jsonl.gz"
    test -s "$TAGO_GPS" || { echo "--tago-refresh: waypoints.tsv needs pos.jsonl[.gz] (the GPS it came from) in $TAGO_REFRESH" >&2; exit 2; }
    # a route step 2m adds (Gwangju, replaced routes) is matched there: its waypoints are fine too
    WP_LISTS=("$TAGO_REFRESH/routes.tsv"); [[ -n "$TAGO_NEW_ROUTES" ]] && WP_LISTS+=("$TAGO_NEW_ROUTES/routes.tsv")
    missing_wp="$(cat "${WP_LISTS[@]}" | awk -F'\t' 'NR==FNR { if ($0 !~ /^#/) r[$1]=1; next } $0 !~ /^#/ && !($1 in r) { print $1 }' - "$TAGO_REFRESH/waypoints.tsv" | sort -u | tr '\n' ' ')"
    [[ -z "$missing_wp" ]] || { echo "--tago-refresh: waypoints.tsv routes not in routes.tsv: $missing_wp" >&2; exit 2; }
    "$TAGO_CELLS_PY" -c "import h3" 2>/dev/null || { echo "--tago-refresh: waypoints.tsv needs h3 for $TAGO_CELLS_PY (pip install h3==4.5.1, or TAGO_CELLS_PY=<venv python>)" >&2; exit 2; }
  fi
  SHAPED_ZIP="${SHAPED_ZIP%.gtfs.zip}-tagofix.gtfs.zip"
fi
if [[ -n "$TAGO_NEW_ROUTES" ]]; then
  [[ "$PROFILE" == "national" ]] || { echo "--tago-new-routes is national-only" >&2; exit 2; }
  for f in routes.tsv stations.tsv info.tsv; do
    test -s "$TAGO_NEW_ROUTES/$f" || { echo "--tago-new-routes needs $f in $TAGO_NEW_ROUTES" >&2; exit 2; }
  done
  [[ -f "$TAGO_OSM" && $(stat -L -f %z "$TAGO_OSM") -gt 50000000 ]] || { echo "TAGO_OSM missing or too small: $TAGO_OSM" >&2; exit 2; }
  SHAPED_ZIP="${SHAPED_ZIP%.gtfs.zip}-tagonew.gtfs.zip"
fi
if [[ "$REPORT_ONLY" == "0" && -n "$TAGO_REFRESH$TAGO_NEW_ROUTES" && -e "$SHAPED_ZIP" ]]; then
  # --from-zip <deployed …-pathways.gtfs.zip> --tago-refresh would land on the deployed …-tagofix.gtfs.zip
  echo "refusing to overwrite $SHAPED_ZIP (deployed or earlier build): copy the input under a new name or move it away" >&2; exit 2
fi
if [[ -n "$FROM_ZIP" ]]; then
  [[ "$SHAPED_ZIP" != "$FROM_ZIP" && "$SHAPED_ZIP" != "$SOURCE_SHAPED_ZIP" ]] \
    || { echo "refusing to package into $SHAPED_ZIP" >&2; exit 2; }
fi
BUILD="$DEPLOY_DIR/shape-build"
GTFS_IN="$BUILD/gtfs-in"
GTFS_OUT="$BUILD/gtfs-out"

# Fail before the long steps, not after them.
if [[ "$REPORT_ONLY" == "0" ]]; then
  [[ -n "$GRAPH_VERSION" ]] || { echo "full build requires --graph-version" >&2; exit 2; }
fi
if [[ "$PROFILE" == "national" && "$REPORT_ONLY" == "0" ]]; then
  test -s "$OTP_JAR" || { echo "OTP jar not found: $OTP_JAR" >&2; exit 2; }
  actual_sha="$(shasum -a 256 "$OTP_JAR" | awk '{print $1}')"
  [[ "$actual_sha" == "$OTP_JAR_SHA256" ]] || { echo "OTP jar sha mismatch: $actual_sha != $OTP_JAR_SHA256" >&2; exit 2; }
  ser_id="$(unzip -p "$OTP_JAR" otp-project-info.properties | sed -n 's/^otp.serialization.version.id=//p')"
  [[ "$ser_id" == "$OTP_SERIALIZATION_ID" ]] || { echo "OTP serialization id $ser_id != $OTP_SERIALIZATION_ID" >&2; exit 2; }
  "$OTP_JAVA" -version >/dev/null 2>&1 || { echo "java not runnable: $OTP_JAVA" >&2; exit 2; }
  # OTP silently builds a street-less graph when the OSM source is missing (2026-09-30).
  [[ -f "$OTP_OSM" && $(stat -L -f %z "$OTP_OSM") -gt 100000000 ]] || { echo "OTP OSM missing or too small: $OTP_OSM" >&2; exit 2; }
fi
if [[ "$SKIP_MATCH" == "0" && "$FROM_SHAPED_ZIP" == "0" && -z "$FROM_ZIP" ]]; then
  [[ -f "$OSM_ROADS" && $(stat -L -f %z "$OSM_ROADS") -gt 50000000 ]] || { echo "pfaedle OSM missing or too small: $OSM_ROADS" >&2; exit 2; }
fi

# zip→zip steps 2e/2f chain through PENDING_ZIP instead of unzipping/rezipping gtfs-out between them;
# unstage() puts the feed back into gtfs-out before anything that reads the directory.
PENDING_ZIP=""
stage_in() {   # $1 = where to zip gtfs-out when no zip holds the current feed; prints the step's input zip
  if [[ -n "$PENDING_ZIP" ]]; then echo "$PENDING_ZIP"; return; fi
  rm -f "$1"; ( cd "$GTFS_OUT" && zip -q -r -X "$HERE/$1" . ); echo "$1"
}
match_lines() { # $1 = source dir, $2 = lines dir (relative to $HERE), rest = make_tago_lines.py prepare args
  # one pfaedle run per match group (rematch.tsv): a run's result for a trip depends on the other trips
  # in it, so routes added later run apart and the routes already there keep their lines; later groups win
  local src="$1" lines="$2" g; shift 2
  local osm
  for g in $(python3 runner/make_tago_lines.py groups --source "$src"); do
    mkdir -p "$lines/$g/gtfs-out"
    osm="$TAGO_OSM"
    if [[ -s "$src/group-osm.tsv" ]]; then
      osm=$(awk -F'\t' -v g="$g" '$1 == g {print $2}' "$src/group-osm.tsv"); osm="${osm:-$TAGO_OSM}"
    fi
    [[ -f "$osm" ]] || { echo "match group $g: roads $osm missing (runner/apply_osm_patches.sh <260929 pbf> config/otp-national/osm-patches.osc $osm)" >&2; exit 2; }
    echo "   match group $g (roads $osm)"
    python3 runner/make_tago_lines.py prepare --source "$src" --group "$g" --out "$lines/$g/gtfs-in" "$@"
    docker run --rm --platform linux/amd64 -v "$HERE/$lines/$g:/data" -v "$HERE/$osm:/data/roads.osm.pbf:ro" -w /data \
      "$PFAEDLE_IMAGE" -m bus -x /data/roads.osm.pbf -i /data/gtfs-in -o /data/gtfs-out
    python3 runner/make_tago_lines.py collect --pfaedle-out "$lines/$g/gtfs-out" --lines "$src/lines"
  done
}
stage_done() { # $1 = step input, $2 = step output
  [[ "$1" == "$FROM_ZIP" ]] || rm -f "$1"
  PENDING_ZIP="$2"
}
unstage() {
  [[ -n "$PENDING_ZIP" ]] || return 0
  rm -rf "$GTFS_OUT"; mkdir -p "$GTFS_OUT"
  unzip -o -q "$PENDING_ZIP" -d "$GTFS_OUT"
  [[ "$PENDING_ZIP" == "$FROM_ZIP" ]] || rm -f "$PENDING_ZIP"
  PENDING_ZIP=""
}

echo "== profile: $PROFILE =="
if [[ -n "$FROM_ZIP" ]]; then
  echo "== steps 1-2c skipped: --from-zip $FROM_ZIP (sha256 $(shasum -a 256 "$FROM_ZIP" | awk '{print $1}')) =="
  mkdir -p "$BUILD"
  PENDING_ZIP="$FROM_ZIP"
elif [[ "$FROM_SHAPED_ZIP" == "1" ]]; then
  test -s "$SOURCE_SHAPED_ZIP" || { echo "--from-shaped-zip: no $SOURCE_SHAPED_ZIP" >&2; exit 2; }
  echo "== steps 1-2 skipped: gtfs-out = $SOURCE_SHAPED_ZIP (sha256 $(shasum -a 256 "$SOURCE_SHAPED_ZIP" | awk '{print $1}')) =="
  rm -rf "$GTFS_OUT"; mkdir -p "$GTFS_OUT"
  unzip -o -q "$SOURCE_SHAPED_ZIP" -d "$GTFS_OUT"
elif [[ "$SKIP_MATCH" == "1" ]]; then
  test -s "$GTFS_OUT/shapes.txt" || { echo "--skip-match: no $GTFS_OUT/shapes.txt" >&2; exit 2; }
  echo "== steps 1-2 skipped: reusing $GTFS_OUT (shapes.txt lines: $(wc -l < "$GTFS_OUT/shapes.txt")) =="
else
echo "== step 1: GTFS =="
if [[ -n "$FROM_KTDB" ]]; then
  echo "regenerating normalized feed from KTDB raw: $FROM_KTDB"
  rm -rf "$BUILD/gtfs-normalized"
  python3 runner/prepare_gtfs.py "$FROM_KTDB" "$BUILD/gtfs-normalized" \
    --bbox "$BBOX" --calendar-center "$CAL_CENTER" --calendar-margin-days "$CAL_MARGIN"
  rm -rf "$GTFS_IN"; cp -r "$BUILD/gtfs-normalized" "$GTFS_IN"
elif [[ -n "$INPUT_OVERRIDE" && -d "$INPUT_OVERRIDE" ]]; then
  [[ "$(cd "$INPUT_OVERRIDE" && pwd)" != "$(mkdir -p "$GTFS_IN" "$GTFS_OUT" && cd "$GTFS_IN" && pwd)" ]] || { echo "--input must not be $GTFS_IN" >&2; exit 2; }
  [[ "$(cd "$INPUT_OVERRIDE" && pwd)" != "$(cd "$GTFS_OUT" && pwd)" ]] || { echo "--input must not be $GTFS_OUT (step 2 wipes it); move it first" >&2; exit 2; }
  echo "using feed dir: $INPUT_OVERRIDE"
  rm -rf "$GTFS_IN"; cp -R "$INPUT_OVERRIDE" "$GTFS_IN"
else
  INPUT_ZIP="${INPUT_OVERRIDE:-$INPUT_ZIP}"
  echo "reusing feed: $INPUT_ZIP"
  rm -rf "$GTFS_IN"; mkdir -p "$GTFS_IN"
  unzip -o -q "$INPUT_ZIP" -d "$GTFS_IN"
fi

echo "== step 2: pfaedle ($MOTS) =="
rm -rf "$GTFS_OUT"; mkdir -p "$GTFS_OUT"
PFAEDLE_ARGS=(-m "$MOTS" -x /data/roads.osm.pbf -i /data/gtfs-in -o /data/gtfs-out)
DOCKER_CFG=()
if [[ -n "$PFAEDLE_CONFIG" ]]; then
  test -s "$PFAEDLE_CONFIG" || { echo "pfaedle config not found: $PFAEDLE_CONFIG" >&2; exit 2; }
  # Mount over the image default so the stock config is not also read.
  DOCKER_CFG=(-v "$(cd "$(dirname "$PFAEDLE_CONFIG")" && pwd)/$(basename "$PFAEDLE_CONFIG"):/usr/local/etc/pfaedle/pfaedle.cfg:ro")
  echo "pfaedle config: $PFAEDLE_CONFIG (sha256 $(shasum -a 256 "$PFAEDLE_CONFIG" | awk '{print $1}'))"
fi
docker run --rm \
  -v "$HERE/$BUILD:/data" \
  -v "$HERE/$OSM_ROADS:/data/roads.osm.pbf:ro" \
  ${DOCKER_CFG[@]+"${DOCKER_CFG[@]}"} \
  -w /data \
  "$PFAEDLE_IMAGE" \
  "${PFAEDLE_ARGS[@]}"
test -s "$GTFS_OUT/shapes.txt" || { echo "pfaedle produced no shapes.txt" >&2; exit 1; }
echo "shapes.txt lines: $(wc -l < "$GTFS_OUT/shapes.txt")"
fi

if [[ -n "$GBIS_DIR" ]]; then
  echo "== step 2b: GBIS Gyeonggi stations + shapes =="
  rm -f "$BUILD/pre-gbis.gtfs.zip"
  ( cd "$GTFS_OUT" && zip -q -r -X "$HERE/$BUILD/pre-gbis.gtfs.zip" . )
  python3 runner/apply_gbis_routes.py "$BUILD/pre-gbis.gtfs.zip" "$BUILD/gbis.gtfs.zip" \
    --gbis "$GBIS_DIR" --report "$DEPLOY_DIR/gbis-apply-report.json"
  rm -rf "$GTFS_OUT"; mkdir -p "$GTFS_OUT"
  unzip -o -q "$BUILD/gbis.gtfs.zip" -d "$GTFS_OUT"
  rm -f "$BUILD/pre-gbis.gtfs.zip" "$BUILD/gbis.gtfs.zip"
fi

if [[ -n "$BUS_RUNTIME_COEF" ]]; then
  echo "== step 2d: bus runtimes (coefficients sha256 $(shasum -a 256 "$BUS_RUNTIME_COEF" | awk '{print $1}')${BUS_SECTION_TIMES:+, section times sha256 $(shasum -a 256 "$BUS_SECTION_TIMES" | awk '{print $1}')}) =="
  SECTION_ARGS=()
  [[ -z "$BUS_SECTION_TIMES" ]] || SECTION_ARGS=(--section-times "$BUS_SECTION_TIMES")
  rm -f "$BUILD/pre-busrt.gtfs.zip"
  ( cd "$GTFS_OUT" && zip -q -r -X "$HERE/$BUILD/pre-busrt.gtfs.zip" . )
  python3 runner/calibrate_bus_runtimes.py --in "$BUILD/pre-busrt.gtfs.zip" \
    --coefficients "$BUS_RUNTIME_COEF" ${SECTION_ARGS[@]+"${SECTION_ARGS[@]}"} --out "$BUILD/busrt.gtfs.zip" \
    --report "$DEPLOY_DIR/bus-runtime-report.json"
  rm -rf "$GTFS_OUT"; mkdir -p "$GTFS_OUT"
  unzip -o -q "$BUILD/busrt.gtfs.zip" -d "$GTFS_OUT"
  rm -f "$BUILD/pre-busrt.gtfs.zip" "$BUILD/busrt.gtfs.zip"
fi

if [[ ${#ADD_TRIPS[@]} -gt 0 ]]; then
  echo "== step 2g: added trips (${ADD_TRIPS[*]}) =="
  ADD_ARGS=()
  for f in "${ADD_TRIPS[@]}"; do
    echo "  $f sha256 $(shasum -a 256 "$f" | awk '{print $1}')"
    ADD_ARGS+=(--trips "$f")
  done
  step_in="$(stage_in "$BUILD/pre-addtrips.gtfs.zip")"
  python3 runner/add_missing_trips.py --in "$step_in" "${ADD_ARGS[@]}" \
    --out "$BUILD/addtrips.gtfs.zip" --report "$DEPLOY_DIR/added-trips-report.json"
  stage_done "$step_in" "$BUILD/addtrips.gtfs.zip"
fi

if [[ -n "$SUBWAY_CORRECTIONS" ]]; then
  echo "== step 2e: subway corrections (sha256 $(shasum -a 256 "$SUBWAY_CORRECTIONS" | awk '{print $1}')) =="
  step_in="$(stage_in "$BUILD/pre-subwayfix.gtfs.zip")"
  python3 runner/apply_subway_corrections.py --in "$step_in" --corrections "$SUBWAY_CORRECTIONS" \
    --out "$BUILD/subwayfix.gtfs.zip" --report "$DEPLOY_DIR/subway-corrections-report.json"
  stage_done "$step_in" "$BUILD/subwayfix.gtfs.zip"
fi

if [[ -n "$STATION_ENTRANCES" ]]; then
  unstage
  echo "== step 2c: virtual stations (platform + exits) =="
  rm -f "$BUILD/pre-entrances.gtfs.zip"
  ( cd "$GTFS_OUT" && zip -q -r -X "$HERE/$BUILD/pre-entrances.gtfs.zip" . )
  python3 runner/add_station_entrances.py --in "$BUILD/pre-entrances.gtfs.zip" \
    --entrances "$STATION_ENTRANCES" --out "$BUILD/entrances.gtfs.zip" \
    --report "$DEPLOY_DIR/station-entrances-report.json"
  rm -rf "$GTFS_OUT"; mkdir -p "$GTFS_OUT"
  unzip -o -q "$BUILD/entrances.gtfs.zip" -d "$GTFS_OUT"
  rm -f "$BUILD/pre-entrances.gtfs.zip" "$BUILD/entrances.gtfs.zip"
fi

if [[ -n "$CALENDAR_END" ]]; then
  echo "== step 2f: calendar end_date -> $CALENDAR_END (checked against config/otp-national/build-config.json) =="
  step_in="$(stage_in "$BUILD/pre-calendar.gtfs.zip")"
  python3 runner/extend_calendar.py --in "$step_in" --out "$BUILD/calendar.gtfs.zip" --end "$CALENDAR_END" \
    --otp-build-config config/otp-national/build-config.json --report "$DEPLOY_DIR/calendar-report.json"
  stage_done "$step_in" "$BUILD/calendar.gtfs.zip"
fi

if [[ -n "$DAY_TYPES" ]]; then
  echo "== step 2h: metro day types ($DAY_TYPES, holidays sha256 $(shasum -a 256 "$HOLIDAYS" | awk '{print $1}')) =="
  for f in "$DAY_TYPES"/*.json; do echo "  $f sha256 $(shasum -a 256 "$f" | awk '{print $1}')"; done
  step_in="$(stage_in "$BUILD/pre-daytypes.gtfs.zip")"
  python3 runner/apply_day_types.py --in "$step_in" --day-types "$DAY_TYPES" --holidays "$HOLIDAYS" \
    --out "$BUILD/daytypes.gtfs.zip" --report "$DEPLOY_DIR/day-types-report.json"
  stage_done "$step_in" "$BUILD/daytypes.gtfs.zip"
fi

if [[ -n "$SEOUL_BUS_DIR" ]]; then
  echo "== step 2i: Seoul bus official stations + shapes ($SEOUL_BUS_DIR, $(ls "$SEOUL_BUS_DIR" | grep -c '\.stations\.json$') routes cached) =="
  step_in="$(stage_in "$BUILD/pre-seoulbus.gtfs.zip")"
  python3 runner/apply_gbis_routes.py "$step_in" "$BUILD/seoulbus.gtfs.zip" \
    --provider seoul --source "$SEOUL_BUS_DIR" --report "$DEPLOY_DIR/seoul-bus-apply-report.json"
  stage_done "$step_in" "$BUILD/seoulbus.gtfs.zip"
fi

if [[ -n "$SEOUL_NEW_ROUTES" ]]; then
  echo "== step 2j: Seoul routes the feed lacks ($SEOUL_NEW_ROUTES sha256 $(shasum -a 256 "$SEOUL_NEW_ROUTES" | awk '{print $1}')) =="
  step_in="$(stage_in "$BUILD/pre-seoulnew.gtfs.zip")"
  python3 runner/add_seoul_routes.py "$step_in" "$BUILD/seoulnew.gtfs.zip" \
    --source "$SEOUL_BUS_DIR" --routes "$SEOUL_NEW_ROUTES" --report "$DEPLOY_DIR/seoul-new-routes-report.json"
  stage_done "$step_in" "$BUILD/seoulnew.gtfs.zip"
fi

if [[ -n "$TAGO_REFRESH" ]]; then
  echo "== step 2l: TAGO route refresh ($TAGO_REFRESH: routes.tsv sha256 $(shasum -a 256 "$TAGO_REFRESH/routes.tsv" | awk '{print $1}'), stations.tsv sha256 $(shasum -a 256 "$TAGO_REFRESH/stations.tsv" | awk '{print $1}')) =="
  step_in="$(stage_in "$BUILD/pre-tago.gtfs.zip")"
  TAGO_LINES="$BUILD/tago-lines"; TAGO_SRC="$BUILD/tago-source"
  rm -rf "$TAGO_LINES" "$TAGO_SRC"; mkdir -p "$TAGO_LINES/gtfs-out" "$TAGO_SRC"
  cp "$TAGO_REFRESH/routes.tsv" "$TAGO_REFRESH/stations.tsv" "$TAGO_SRC/"
  [[ -s "$TAGO_REFRESH/waypoints.tsv" ]] && cp "$TAGO_REFRESH/waypoints.tsv" "$TAGO_SRC/"
  [[ -s "$TAGO_REFRESH/move-stops.tsv" ]] && cp "$TAGO_REFRESH/move-stops.tsv" "$TAGO_SRC/"   # shared stops that follow TAGO (guarded)
  [[ -s "$TAGO_REFRESH/rematch.tsv" ]] && cp "$TAGO_REFRESH/rematch.tsv" "$TAGO_SRC/"         # match groups (make_tago_lines.py --group)
  [[ -s "$TAGO_REFRESH/group-osm.tsv" ]] && cp "$TAGO_REFRESH/group-osm.tsv" "$TAGO_SRC/"     # roads per match group
  ALLOW_ARGS=()   # waypoint routes known not to be fixed yet (reason in the file): reported, not failed
  [[ -s "$TAGO_REFRESH/known-unfixed.tsv" ]] && ALLOW_ARGS=(--allow-unfixed "$TAGO_REFRESH/known-unfixed.tsv")
  # routes step 2m deletes and rebuilds: their old trips must not pin shared stops in 2l
  # (only those with a first bus in info.tsv: 2m keeps a replace route it cannot add, e.g. ADB212)
  [[ -n "$TAGO_NEW_ROUTES" ]] && awk -F'\t' 'FILENAME == ARGV[1] { if ($0 !~ /^#/ && $7 != "") ok[$1] = 1; next }
      $0 !~ /^#/ && $3 == "replace" && ($1 in ok) { print $1 }' \
    "$TAGO_NEW_ROUTES/info.tsv" "$TAGO_NEW_ROUTES/routes.tsv" > "$TAGO_SRC/dropped-routes.tsv"
  if [[ -n "$TAGO_NEW_ROUTES" ]]; then
    # step 2m re-adds its replace routes and every route of its prefix cities: keep them out of 2l
    NEW_PREFIX="$TAGO_NEW_ROUTES/replace-prefix.txt"; [[ -f "$NEW_PREFIX" ]] || NEW_PREFIX=/dev/null
    for f in routes.tsv waypoints.tsv; do
      [[ -f "$TAGO_SRC/$f" ]] || continue
      awk -F'\t' 'FILENAME == ARGV[1] { if ($0 !~ /^#/ && $3 == "replace") x[$1] = 1; next }
                   FILENAME == ARGV[2] { if ($0 !~ /^#/ && $1 != "") p[$1] = 1; next }
                   { if ($0 ~ /^#/) { print; next } c = $1; sub(/[0-9].*/, "", c); if (!($1 in x) && !(c in p)) print }' \
        "$TAGO_NEW_ROUTES/routes.tsv" "$NEW_PREFIX" "$TAGO_SRC/$f" > "$TAGO_SRC/$f.keep"
      echo "   2l $f: $(grep -vc '^#' "$TAGO_SRC/$f" || true) → $(grep -vc '^#' "$TAGO_SRC/$f.keep" || true) rows (2m takes the rest)"
      mv "$TAGO_SRC/$f.keep" "$TAGO_SRC/$f"
    done
  fi
  WP_ARGS=()
  if [[ -s "$TAGO_SRC/waypoints.tsv" ]]; then
    echo "   waypoints.tsv sha256 $(shasum -a 256 "$TAGO_SRC/waypoints.tsv" | awk '{print $1}'), $(basename "$TAGO_GPS") sha256 $(shasum -a 256 "$TAGO_GPS" | awk '{print $1}')"
    WP_ARGS=(--waypoints "$TAGO_SRC/waypoints.tsv")
  fi
  # shape_only routes keep the feed's stops: their line is matched on those stops (--feed);
  # waypoints (GPS fixes where stops are too far apart to pin the road) go in the pfaedle input only
  match_lines "$TAGO_SRC" "$TAGO_LINES" --feed "$step_in" ${WP_ARGS[@]+"${WP_ARGS[@]}"}
  python3 runner/apply_gbis_routes.py "$step_in" "$BUILD/tago.gtfs.zip" --provider tago --source "$TAGO_SRC" \
    --report "$DEPLOY_DIR/tago-refresh-report.json"
  # OTP drops a shape (straight hops) when a stop sits > 150 m off it. The step keeps such trips old and
  # freezes the stops they use; fail if any trip of a listed route is newly over the limit anyway.
  python3 runner/check_stop_shape_distance.py "$BUILD/tago.gtfs.zip" --routes "$TAGO_SRC/routes.tsv" --baseline "$step_in" \
    --fail-over --report "$DEPLOY_DIR/tago-stop-shape-check.json"
  if [[ ${#WP_ARGS[@]} -gt 0 ]]; then
    # every waypoint route must now follow its buses: no H3 deviation left on the new feed and
    # p90 at most 5 m worse, on the GPS the waypoints came from, and the half of the vehicles the
    # waypoints were not taken from must sit on the new line; else stop (drop the route's rows)
    "$TAGO_CELLS_PY" runner/compare_tago_gps.py --feed old="$step_in" --feed new="$BUILD/tago.gtfs.zip" \
      --gps "$TAGO_GPS" --cells --tago-stops "$TAGO_SRC/stations.tsv" --split-vehicles \
      --require-fixed "$TAGO_SRC/waypoints.tsv" ${ALLOW_ARGS[@]+"${ALLOW_ARGS[@]}"} \
      --report "$DEPLOY_DIR/tago-gps-cells.json"
  fi
  stage_done "$step_in" "$BUILD/tago.gtfs.zip"
fi
if [[ -n "$TAGO_NEW_ROUTES" ]]; then
  echo "== step 2m: new TAGO routes ($TAGO_NEW_ROUTES: routes.tsv sha256 $(shasum -a 256 "$TAGO_NEW_ROUTES/routes.tsv" | awk '{print $1}'), info.tsv sha256 $(shasum -a 256 "$TAGO_NEW_ROUTES/info.tsv" | awk '{print $1}')) =="
  step_in="$(stage_in "$BUILD/pre-tagonew.gtfs.zip")"
  NEW_LINES="$BUILD/tagonew-lines"; NEW_SRC="$BUILD/tagonew-source"
  rm -rf "$NEW_LINES" "$NEW_SRC"; mkdir -p "$NEW_LINES/gtfs-out" "$NEW_SRC"
  cp "$TAGO_NEW_ROUTES/routes.tsv" "$TAGO_NEW_ROUTES/stations.tsv" "$TAGO_NEW_ROUTES/info.tsv" "$NEW_SRC/"
  [[ -f "$TAGO_NEW_ROUTES/replace-prefix.txt" ]] && cp "$TAGO_NEW_ROUTES/replace-prefix.txt" "$NEW_SRC/"
  # stops the feed has keep their coordinates in 2m, so pfaedle matches through those (--feed-coords)
  NEW_WP_ARGS=()
  if [[ -n "$TAGO_REFRESH" && -s "$TAGO_REFRESH/waypoints.tsv" ]]; then
    # the rows step 2l left out: waypoints of the routes added here
    awk -F'\t' 'NR==FNR { if ($0 !~ /^#/) r[$1] = 1; next } /^#/ || ($1 in r)' \
      "$NEW_SRC/routes.tsv" "$TAGO_REFRESH/waypoints.tsv" > "$NEW_SRC/waypoints.tsv"
    if grep -qv '^#' "$NEW_SRC/waypoints.tsv"; then NEW_WP_ARGS=(--waypoints "$NEW_SRC/waypoints.tsv"); fi
    [[ -s "$TAGO_REFRESH/rematch.tsv" ]] && cp "$TAGO_REFRESH/rematch.tsv" "$NEW_SRC/"
    [[ -s "$TAGO_REFRESH/group-osm.tsv" ]] && cp "$TAGO_REFRESH/group-osm.tsv" "$NEW_SRC/"
  fi
  match_lines "$NEW_SRC" "$NEW_LINES" --feed-coords "$step_in" ${NEW_WP_ARGS[@]+"${NEW_WP_ARGS[@]}"}
  python3 runner/add_tago_routes.py "$step_in" "$BUILD/tagonew.gtfs.zip" --source "$NEW_SRC" --lines "$NEW_SRC/lines" \
    --report "$DEPLOY_DIR/tago-new-routes-report.json"
  # no --baseline: a new trip can reuse an old trip id (KJB…_Ord001) and the baseline would hide it
  python3 runner/check_stop_shape_distance.py "$BUILD/tagonew.gtfs.zip" --routes "$NEW_SRC/routes.tsv" \
    --fail-over --report "$DEPLOY_DIR/tago-new-stop-shape-check.json"
  if [[ ${#NEW_WP_ARGS[@]} -gt 0 ]]; then     # same check as 2l; the input feed has no line for a new id
    "$TAGO_CELLS_PY" runner/compare_tago_gps.py --feed old="$step_in" --feed new="$BUILD/tagonew.gtfs.zip" \
      --gps "$TAGO_GPS" --cells --tago-stops "$NEW_SRC/stations.tsv" --split-vehicles \
      --require-fixed "$NEW_SRC/waypoints.tsv" ${ALLOW_ARGS[@]+"${ALLOW_ARGS[@]}"} --report "$DEPLOY_DIR/tago-new-gps-cells.json"
  fi
  stage_done "$step_in" "$BUILD/tagonew.gtfs.zip"
fi

if [[ "$STATION_PATHWAYS" == "1" ]]; then
  echo "== step 2k: station pathways (exit ↔ platform, transfer platforms) =="
  step_in="$(stage_in "$BUILD/pre-pathways.gtfs.zip")"
  python3 runner/add_station_pathways.py --in "$step_in" --out "$BUILD/pathways.gtfs.zip" \
    --stop-entrances config/otp-national/station-stop-entrances.tsv \
    --report "$DEPLOY_DIR/station-pathways-report.json"
  stage_done "$step_in" "$BUILD/pathways.gtfs.zip"
fi
unstage

echo "== step 3: gate (modes=$MODES) =="
GATE_ARGS=("$GTFS_OUT" --modes "$MODES" --metrics-out "$BUILD/coverage-metrics.csv")
if [[ -n "$THRESHOLDS" ]]; then
  [[ -n "$GRAPH_VERSION" ]] || { echo "--thresholds requires --graph-version" >&2; exit 2; }
  GATE_ARGS+=(--thresholds "$THRESHOLDS" --index-out "$DEPLOY_DIR/coverage-index.json" \
              --graph-version "$GRAPH_VERSION")
fi
python3 runner/compute_shape_quality.py "${GATE_ARGS[@]}"

if [[ "$REPORT_ONLY" == "1" ]]; then
  echo "== report-only: stop after gate =="
  exit 0
fi

echo "== step 4: package + graph build =="
if [[ "$PROFILE" == "national" ]]; then
  # route_color lives in the graph (#247); idempotent, rewrites routes.txt in place.
  python3 runner/apply_route_colors.py "$GTFS_OUT" \
    --colors config/otp-national/route-colors.json \
    --seoul-bus-types config/otp-national/seoul-bus-route-types.json
fi
if [[ "$PROFILE" == "seoul" ]]; then
  ( cd "$GTFS_OUT" && zip -q -r -X "$HERE/$SHAPED_ZIP" . )   # unchanged P3/P4 behavior
else
  rm -f "$HERE/$SHAPED_ZIP.tmp"
  ( cd "$GTFS_OUT" && zip -q -r -X "$HERE/$SHAPED_ZIP.tmp" . )
  mv "$HERE/$SHAPED_ZIP.tmp" "$HERE/$SHAPED_ZIP"
fi
echo "shaped feed → $SHAPED_ZIP"

if [[ "$PROFILE" == "seoul" ]]; then
  docker compose -f compose.seoul-otp.yml --profile build run --rm otp-build
else
  # Host-JVM build in a scratch dir holding only this build's inputs, so OTP
  # cannot pick up a stray feed/PBF from elsewhere.
  GRAPH_BUILD="$DEPLOY_DIR/graph-build"
  rm -rf "$GRAPH_BUILD"; mkdir -p "$GRAPH_BUILD"
  ln -s "$HERE/$OTP_OSM" "$GRAPH_BUILD/national.osm.pbf"
  ln -s "$HERE/$SHAPED_ZIP" "$GRAPH_BUILD/national.gtfs.zip"
  cp config/otp-national/otp-config.json "$GRAPH_BUILD/otp-config.json"
  # build-config.json sources point at the container path; rewrite to this dir.
  sed "s#file:///var/opentripplanner/#file://$HERE/$GRAPH_BUILD/#g" \
    config/otp-national/build-config.json > "$GRAPH_BUILD/build-config.json"
  "$OTP_JAVA" "-Xmx$OTP_BUILD_XMX" -XX:+UseStringDeduplication \
    -jar "$OTP_JAR" --build --save "$GRAPH_BUILD"
  mv "$GRAPH_BUILD/graph.obj" "$DEPLOY_DIR/graph.obj"
fi
test -s "$DEPLOY_DIR/graph.obj" || { echo "graph build produced no graph.obj" >&2; exit 1; }
echo "graph.obj rebuilt → $DEPLOY_DIR/graph.obj. Update release-manifest.json (digest/sha/graphVersion) before deploy."

echo "== step 5: release bundle (원자성) =="
echo "$DEPLOY_DIR/release-manifest.json 의 graph.sha256/gtfsShapedSha256/coverageIndexSha256/graphVersion/"
echo "otp jar·image 식별값을 이번 산출물로 갱신했는지 확인 후:"
echo "  python3 runner/verify_release_bundle.py --manifest $DEPLOY_DIR/release-manifest.json --write   # bundleHash 기록"
echo "  python3 runner/verify_release_bundle.py --manifest $DEPLOY_DIR/release-manifest.json           # 배포 전 재검증(부분 스왑 차단)"
