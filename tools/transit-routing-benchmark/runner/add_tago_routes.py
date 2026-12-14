#!/usr/bin/env python3
"""Add TAGO routes the feed lacks or carries under an old pattern (build step 2m).

Gwangju reorganised its whole network in 2025 (#685): the 2025-03 feed's 118
routes are gone and TAGO lists 367 new ones, so rewriting old trips (step 2l)
has nothing to pair with.  Some other routes kept their id but now run a
different path (#686 ③).  For both this step:

1. measures a speed per city (and per replace route) from the feed's own trips:
   line length / (run time - DWELL_S per hop), so adding DWELL_S back gives the
   old total time; clamped to 12-30 km/h (intercity runs inflate some cities);
2. deletes the old routes: every route of a replace-prefix city (KJB) and each
   'replace' route that is added again (a replace route that cannot be added
   keeps its old trips), with their trips, stop_times, transfers and shapes no
   kept trip uses;
3. adds each listed route: stops in TAGO order (waypoint rows dropped), the
   pfaedle line from make_tago_lines.py, round trips from the first to the last
   bus every headway (getRouteInfoIem, collect_tago_route_info.py), 10 s dwell,
   timepoint 0 after the first stop.  A route with only first and last bus gets
   those two trips.  Weekend headways -> M_WD/M_SA/M_HO, names with 출근, 퇴근 or
   평일 -> M_WD only, else B1 (never B1 and M_* on one route: weekends double);
4. fails (exit 1) on a trip or route id clash, or when noLine + stopFarFromLine
   exceed 10 % of the list.

Times are an ESTIMATE like add_seoul_routes.py (step 2j).  Stops the feed has keep
their coordinates (make_tago_lines.py prepare --feed-coords matched the line
through them); new stops get TAGO's.  Stdlib only.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import statistics
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import apply_gbis_routes as ag  # noqa: E402
from add_seoul_routes import hhmm  # noqa: E402
from check_stop_shape_distance import base_id  # noqa: E402
from make_tago_lines import read_stations  # noqa: E402

csv.field_size_limit(min(sys.maxsize, 2**31 - 1))

DWELL_S = 10
MAX_TRIPS = 400
FAR_M = 150.0
MAX_FAIL_SHARE = 0.10
SPEED_MIN_MS, SPEED_MAX_MS = 12 / 3.6, 30 / 3.6
DEFAULT_SPEED_MS = 16 / 3.6
MIN_CITY_TRIPS = 10
MIN_ROUTE_TRIPS = 3
CITY_RE = re.compile(r"^[A-Z]+")
COUNTY_RE = re.compile(r"^(화순|담양|나주|장성|함평|영광|곡성)")
WEEKDAY_ONLY_RE = re.compile(r"출근|퇴근|평일")
INFO_FIELDS = ["routeno", "routetp", "startnodenm", "endnodenm", "startvehicletime", "endvehicletime",
               "intervaltime", "intervalsattime", "intervalsuntime"]
FAIL_REASONS = ("noLine", "stopFarFromLine")


def city(tago_id: str) -> str:
    m = CITY_RE.match(tago_id)
    return m.group(0) if m else ""


def read_list(path: Path) -> list[tuple[str, str]]:
    """(route id, mode) in file order; a route listed twice is an error (its rows would double)."""
    out, seen = [], set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            c = line.split("\t")
            mode = c[2].strip() if len(c) > 2 else "add"
            if mode not in ("add", "replace"):
                raise SystemExit(f"routes.tsv: mode must be add or replace: {line}")
            if c[0] in seen:
                raise SystemExit(f"routes.tsv lists {c[0]} twice")
            seen.add(c[0])
            out.append((c[0], mode))
    return out


def read_info(path: Path) -> dict[str, dict]:
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            c = (line.split("\t") + [""] * 12)[:12]
            out[c[0]] = dict(zip(INFO_FIELDS, c[2:11]))
    return out


def _int(s: str) -> int:
    s = (s or "").strip()
    return int(s) if s.isdigit() else 0


def departures(first: int, last: int, headway_min: int) -> list[int] | None:
    """First to last bus every headway (last bus after midnight wraps).  No headway: the
    first and last bus only.  None when that makes more than MAX_TRIPS trips."""
    if last < first:
        last += 24 * 3600
    if headway_min <= 0:
        return [first] if last == first else [first, last]
    step = headway_min * 60
    out = list(range(first, last + 1, step))
    if out[-1] < last:
        out.append(last)                  # the last bus runs even when it is off the headway grid
    return None if len(out) > MAX_TRIPS else out


def schedule(info: dict | None, name: str) -> tuple[list[tuple[str, str, list[int]]] | None, str | None]:
    """[(service_id, trip id suffix, departures)] or (None, reason)."""
    if not info:
        return None, "noInfo"
    first, last = hhmm(info["startvehicletime"]), hhmm(info["endvehicletime"])
    if first is None or last is None:
        return None, "noInfo"
    wd, sa, su = _int(info["intervaltime"]), _int(info["intervalsattime"]), _int(info["intervalsuntime"])
    if WEEKDAY_ONLY_RE.search(name):
        plan = [("M_WD", "", wd)]
    elif sa or su:
        plan = [("M_WD", "WD", wd), ("M_SA", "SA", sa or wd), ("M_HO", "HO", su or sa or wd)]
    else:
        plan = [("B1", "", wd)]
    out = []
    for service, suffix, hw in plan:
        deps = departures(first, last, hw)
        if deps is None:
            return None, "badHeadway"
        out.append((service, suffix, deps))
    return out, None


def clamp_speed(v: float) -> tuple[float, bool]:
    c = min(SPEED_MAX_MS, max(SPEED_MIN_MS, v))
    return c, c != v


def trip_speed(dist_m: float, run_s: int, n_stops: int) -> float | None:
    moving = run_s - DWELL_S * (n_stops - 1)
    return dist_m / moving if dist_m > 0 and moving > 60 else None


def offsets(meas: list[float], speed: float) -> list[int]:
    out, t = [], 0.0
    for k in range(len(meas)):
        if k:
            t += max(0.0, meas[k] - meas[k - 1]) / speed + DWELL_S
        out.append(int(round(t)))
    return out


def _csv_row(line: bytes) -> list[str]:
    return next(csv.reader([line.decode("utf-8-sig").rstrip("\r\n")]))


def measure_speeds(zin: zipfile.ZipFile, trip_route: dict[str, str], cities: set[str]) -> tuple[dict, dict]:
    """city -> [m/s], route (TAGO id) -> [m/s] from the feed's trips of those cities."""
    want = {t for t, r in trip_route.items() if r.startswith("BR_TAGO_") and city(base_id(r)) in cities}
    acc: dict[str, list] = {}
    with zin.open("stop_times.txt") as f:
        hdr = _csv_row(f.readline())
        ix = {c: i for i, c in enumerate(hdr)}
        ai, di, si = ix["arrival_time"], ix["departure_time"], ix["shape_dist_traveled"]
        for line in f:
            if not line.startswith(b"BR_TAGO_"):
                continue
            tid = line.split(b",", 1)[0].decode()
            if tid not in want:
                continue
            c = _csv_row(line)
            a = acc.setdefault(tid, [None, None, None, None, 0])   # first dep, last arr, first sdt, last sdt, n
            dep, arr = ag.parse_time(c[di] or c[ai]), ag.parse_time(c[ai] or c[di])
            sdt = float(c[si]) if c[si] else None
            if a[0] is None:
                a[0], a[2] = dep, sdt
            a[1], a[3] = arr, sdt
            a[4] += 1
    by_city, by_route = defaultdict(list), defaultdict(list)
    for tid, (d0, a1, s0, s1, n) in acc.items():
        if None in (d0, a1, s0, s1):
            continue
        v = trip_speed(s1 - s0, a1 - d0, n)
        if v:
            rid = base_id(trip_route[tid])
            by_city[city(rid)].append(v)
            by_route[rid].append(v)
    return by_city, by_route


def run(in_zip: Path, out_zip: Path, source: Path, lines_dir: Path, report_path: Path) -> dict:
    zin = zipfile.ZipFile(in_zip)

    def table(name):
        rd = csv.reader(io.TextIOWrapper(zin.open(name), encoding="utf-8-sig", newline=""))
        hdr = next(rd)
        return hdr, {c: i for i, c in enumerate(hdr)}, list(rd)

    listed = read_list(source / "routes.tsv")
    info = read_info(source / "info.tsv")
    prefixes = set()
    pf = source / "replace-prefix.txt"
    if pf.exists():
        prefixes = {l.strip() for l in pf.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")}
    stations = read_stations(source / "stations.tsv", {r for r, _ in listed})

    r_hdr, R, route_rows = table("routes.txt")
    t_hdr, T, trip_rows = table("trips.txt")
    s_hdr, S, stop_rows = table("stops.txt")
    _, C, cal_rows = table("calendar.txt")
    services = {r[C["service_id"]] for r in cal_rows}
    feed_xy = {r[S["stop_id"]]: (float(r[S["stop_lat"]]), float(r[S["stop_lon"]])) for r in stop_rows
               if r[S["stop_id"]].startswith("BS_TAGO_")}
    stop_template = next((r for r in stop_rows if r[S["stop_id"]].startswith("BS_TAGO_")), stop_rows[0])
    route_template = {}
    for r in route_rows:
        rid = r[R["route_id"]]
        if rid.startswith("BR_TAGO_"):
            route_template.setdefault(city(base_id(rid)), r)
    any_template = next((r for r in route_rows if r[R["route_id"]].startswith("BR_TAGO_")), route_rows[0])

    # geometry and schedule per listed route (speed comes later)
    per_route, skipped = {}, defaultdict(list)
    ready = []
    for rid, mode in listed:
        inf = info.get(rid)
        name = (inf or {}).get("routeno") or rid
        sched, why = schedule(inf, name)
        st = stations.get(rid, [])
        if why is None and len(st) < 2:
            why = "tooFewStations"
        line_file = lines_dir / f"{rid}.line.json"
        if why is None and not line_file.exists():
            why = "noLine"
        meas = line = None
        if why is None:
            line = ag.Line([tuple(p) for p in json.loads(line_file.read_text())["points"]])
            xy = [feed_xy.get("BS_TAGO_" + s, (la, lo)) for s, la, lo, _ in st]
            meas, resid = ag.monotone_measures(line, [ag._to_m(*p) for p in xy])
            k = max(range(len(resid)), key=lambda i: resid[i])
            if resid[k] > FAR_M:
                why = "stopFarFromLine"
                per_route[rid] = {"name": name, "maxStopM": round(resid[k]), "stop": st[k][0]}
            elif meas[-1] - meas[0] < 100:
                why = "tooFewStations"
        if why == "noInfo" and COUNTY_RE.match(name):
            why = "countyNoInfo"
        if why:
            skipped[why].append(rid)
            continue
        ready.append((rid, mode, name, sched, st, line, meas))

    added_ids = {r for r, *_ in ready}
    replace_added = {r for r, mode, *_ in ready if mode == "replace"}
    replace_kept = [r for r, mode in listed if mode == "replace" and r not in added_ids]

    def dropped(route_id: str) -> bool:
        if not route_id.startswith("BR_TAGO_"):
            return False
        b = base_id(route_id)
        return city(b) in prefixes or b in replace_added

    trip_route = {r[T["trip_id"]]: r[T["route_id"]] for r in trip_rows}
    by_city, by_route = measure_speeds(zin, trip_route, {city(r) for r in added_ids})
    city_speed, city_rep = {}, {}
    for c in sorted({city(r) for r in added_ids}):
        vs = by_city.get(c, [])
        raw = statistics.median(vs) if len(vs) >= MIN_CITY_TRIPS else DEFAULT_SPEED_MS
        v, clamped = clamp_speed(raw)
        city_speed[c] = v
        city_rep[c] = {"kmh": round(v * 3.6, 1), "rawKmh": round(raw * 3.6, 1), "trips": len(vs), "clamped": clamped}

    drop_routes = {r[R["route_id"]] for r in route_rows if dropped(r[R["route_id"]])}
    drop_trips = {t for t, r in trip_route.items() if r in drop_routes}
    kept_shapes = {r[T["shape_id"]] for r in trip_rows if r[T["trip_id"]] not in drop_trips}
    drop_shapes = {r[T["shape_id"]] for r in trip_rows if r[T["trip_id"]] in drop_trips} - kept_shapes
    kept_trip_ids = set(trip_route) - drop_trips
    kept_route_ids = {r[R["route_id"]] for r in route_rows} - drop_routes

    new_routes, new_trips, new_st, new_shapes, new_stops, clashes = [], [], [], [], [], []
    stop_ids = {r[S["stop_id"]] for r in stop_rows}
    for rid, mode, name, sched, st, line, meas in ready:
        c = city(rid)
        speed, src = city_speed[c], "city"
        own = by_route.get(rid, []) if mode == "replace" else []
        if len(own) >= MIN_ROUTE_TRIPS:
            speed, clamped = clamp_speed(statistics.median(own))
            src = "ownTrips" + ("Clamped" if clamped else "")
        route_id = "BR_TAGO_" + rid
        if route_id in kept_route_ids:
            clashes.append(route_id)
        row = list(route_template.get(c, any_template))
        row[R["route_id"]], row[R["route_short_name"]] = route_id, name
        if "route_long_name" in R:
            row[R["route_long_name"]] = "-"
        new_routes.append(row)
        shape_id = f"tagonew_{rid}"
        for k, (la, lo, d) in enumerate(line.cut(meas[0], meas[-1]), 1):
            new_shapes.append({"shape_id": shape_id, "shape_pt_lat": f"{la:.6f}", "shape_pt_lon": f"{lo:.6f}",
                               "shape_pt_sequence": str(k), "shape_dist_traveled": f"{d:.3f}"})
        for sid, la, lo, sname in st:
            gid = "BS_TAGO_" + sid
            if gid not in stop_ids:
                stop_ids.add(gid)
                srow = [""] * len(s_hdr)
                for col in ("location_type", "wheelchair_boarding"):
                    if col in S:
                        srow[S[col]] = stop_template[S[col]]
                srow[S["stop_id"]], srow[S["stop_name"]] = gid, sname
                srow[S["stop_lat"]], srow[S["stop_lon"]] = f"{la:.6f}", f"{lo:.6f}"
                new_stops.append(srow)
        offs = offsets(meas, speed)
        n_trips = 0
        for service, suffix, deps in sched:
            if service not in services:
                raise SystemExit(f"feed has no service {service}")
            for n, dep in enumerate(deps, 1):
                trip_id = f"{route_id}_{suffix}Ord{n:03d}" if suffix else f"{route_id}_Ord{n:03d}"
                if trip_id in kept_trip_ids:
                    clashes.append(trip_id)
                new_trips.append({"route_id": route_id, "service_id": service, "trip_id": trip_id,
                                  "shape_id": shape_id, "wheelchair_accessible": "0", "bikes_allowed": "0"})
                for k, (sid, *_rest) in enumerate(st):
                    arr = dep + offs[k]
                    new_st.append({"trip_id": trip_id, "arrival_time": ag.fmt_time(arr),
                                   "departure_time": ag.fmt_time(arr + (DWELL_S if 0 < k < len(st) - 1 else 0)),
                                   "stop_id": "BS_TAGO_" + sid, "stop_sequence": str(k + 1),
                                   "pickup_type": "0", "drop_off_type": "0",
                                   "shape_dist_traveled": f"{meas[k] - meas[0]:.3f}",
                                   "timepoint": "1" if k == 0 else "0"})
                n_trips += 1
        per_route[rid] = {"name": name, "mode": mode, "trips": n_trips,
                          "services": sorted({s for s, _, _ in sched}), "stops": len(st),
                          "kmh": round(speed * 3.6, 1), "speedFrom": src,
                          "runMinutes": round(offs[-1] / 60), "lengthKm": round((meas[-1] - meas[0]) / 1000, 1)}

    fails = sum(len(skipped.get(k, [])) for k in FAIL_REASONS)
    by = defaultdict(int)
    for r in drop_routes:
        by[city(base_id(r))] += 1
    summary = {
        "input": str(in_zip), "output": str(out_zip), "listed": len(listed), "routesAdded": len(ready),
        "tripsAdded": len(new_trips), "stopsAdded": len(new_stops),
        "skippedCount": {k: len(v) for k, v in skipped.items()}, "skipped": dict(skipped),
        "replaceKeptOld": replace_kept, "deletedRoutes": len(drop_routes), "deletedRoutesByCity": dict(sorted(by.items())),
        "deletedTrips": len(drop_trips), "deletedShapes": len(drop_shapes),
        "citySpeed": city_rep, "failShare": round(fails / max(1, len(listed)), 3),
        "idClashes": clashes[:20], "perRoute": per_route,
    }
    report_path.write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    if clashes:
        raise SystemExit(f"id clash with kept feed rows: {clashes[:5]}")
    if fails > MAX_FAIL_SHARE * len(listed):
        raise SystemExit(f"{fails} of {len(listed)} routes have no usable line ({', '.join(FAIL_REASONS)}): over 10 %")

    drop_by_col = {
        "routes.txt": {"route_id": drop_routes},
        "trips.txt": {"trip_id": drop_trips},
        "stop_times.txt": {"trip_id": drop_trips},
        "shapes.txt": {"shape_id": drop_shapes},
        "transfers.txt": {"from_route_id": drop_routes, "to_route_id": drop_routes,
                          "from_trip_id": drop_trips, "to_trip_id": drop_trips},
        "attributions.txt": {"route_id": drop_routes, "trip_id": drop_trips},
    }
    appends = {"routes.txt": (None, new_routes), "stops.txt": (None, new_stops), "trips.txt": ("dict", new_trips),
               "stop_times.txt": ("dict", new_st), "shapes.txt": ("dict", new_shapes)}
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_zip.with_suffix(out_zip.suffix + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
        for zi in zin.infolist():
            name = zi.filename
            with zin.open(name) as src, zout.open(name, "w", force_zip64=True) as dst:
                first = src.readline()
                dst.write(first)
                hdr = _csv_row(first) if first else []
                rules = [(hdr.index(c), ids) for c, ids in drop_by_col.get(name, {}).items() if c in hdr and ids]
                fast = len(rules) == 1 and rules[0][0] == 0
                last_byte = first[-1:] or b"\n"
                for line in src:
                    if rules:
                        if fast:
                            if line.split(b",", 1)[0].decode() in rules[0][1]:
                                continue
                        elif b"BR_TAGO_" in line:
                            c = _csv_row(line)
                            if any(i < len(c) and c[i] in ids for i, ids in rules):
                                continue
                    dst.write(line)
                    last_byte = line[-1:]
                if name in appends and appends[name][1]:
                    kind, rows = appends[name]
                    buf = io.StringIO()
                    w = csv.writer(buf, lineterminator="\n")
                    for row in rows:
                        w.writerow(row if kind is None else [row.get(col, "") for col in hdr])
                    dst.write((b"" if last_byte == b"\n" else b"\n") + buf.getvalue().encode("utf-8"))
    tmp.replace(out_zip)
    return summary


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("in_zip", type=Path)
    p.add_argument("out_zip", type=Path)
    p.add_argument("--source", type=Path, required=True, help="dir with routes.tsv, stations.tsv, info.tsv[, replace-prefix.txt]")
    p.add_argument("--lines", type=Path, required=True, help="make_tago_lines.py collect output (<route_id>.line.json)")
    p.add_argument("--report", type=Path, required=True)
    a = p.parse_args()
    s = run(a.in_zip, a.out_zip, a.source, a.lines, a.report)
    print(json.dumps({k: v for k, v in s.items() if k not in ("perRoute", "skipped")}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
