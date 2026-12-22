#!/usr/bin/env python3
"""How far TAGO vehicle GPS points sit from a feed's route lines.

Input: one or more GTFS zips (``--feed tag=path``) and vehicle positions collected by
collect_tago_gps.py (JSON lines: t, rid, v, lat, lon, ord).  For each route with at
least ``MIN_POINTS`` usable points, reports p50/p90/p99 of the distance from each
point to the nearest of the route's shapes (capped at ``CAP_M``).

Filters (measured 2026-12-13, 83 routes): a point within ``STATIONARY_M`` of the
same vehicle's previous point is a parked or queued bus; a point within 1 stop of
either end of the run is terminus layover (vehicles parked 200 m+ off the line).
TAGO positions are raw GPS (only 3-11 % within 1 m of the line), so p90 under
~20 m means the line follows the road the bus drives.  Stdlib only, except --cells
(gps_cells.py, h3): which cells off the line buses drive, and waypoints to re-match them.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

CELL = 100.0
CAP_M = 300.0
STATIONARY_M = 10.0
MIN_POINTS = 20
BAD_P90_M = 30.0
FIXED_P90_SLACK_M = 5.0


def xy(lat: float, lon: float) -> tuple[float, float]:
    return lon * math.cos(math.radians(lat)) * 111320, lat * 110540


def base_id(route_id: str) -> str | None:
    if not route_id.startswith("BR_TAGO_"):
        return None
    b = route_id[len("BR_TAGO_"):]
    return b[:-2] if b.endswith(("_U", "_D")) else b


def load_lines(path: Path, wanted: set[str]) -> dict[str, list[list[tuple[float, float]]]]:
    """route id → its shapes as [(lat, lon), ...] lists."""
    z = zipfile.ZipFile(path)
    rd = lambda n: csv.DictReader(io.TextIOWrapper(z.open(n), encoding="utf-8-sig", newline=""))  # noqa: E731
    shape_route: dict[str, set[str]] = defaultdict(set)
    for r in rd("trips.txt"):
        b = base_id(r["route_id"])
        if b in wanted and r.get("shape_id"):
            shape_route[r["shape_id"]].add(b)
    pts: dict[str, list[tuple[int, float, float]]] = defaultdict(list)
    for r in rd("shapes.txt"):
        if r["shape_id"] in shape_route:
            pts[r["shape_id"]].append((int(r["shape_pt_sequence"]), float(r["shape_pt_lat"]), float(r["shape_pt_lon"])))
    lines: dict[str, list[list[tuple[float, float]]]] = defaultdict(list)
    for sid in sorted(pts):
        line = [(a, b) for _, a, b in sorted(pts[sid])]
        for rid in sorted(shape_route[sid]):
            lines[rid].append(line)
    return lines


def grids_of(lines: dict[str, list[list[tuple[float, float]]]]) -> dict[str, dict]:
    """route id → segment grid of all its shapes."""
    grids: dict[str, dict] = defaultdict(lambda: defaultdict(list))
    for rid, ls in lines.items():
        for line in ls:
            p = [xy(a, b) for a, b in line]
            for a, b in zip(p, p[1:]):
                x0, x1 = sorted((a[0], b[0]))
                y0, y1 = sorted((a[1], b[1]))
                g = grids[rid]
                for cx in range(int(x0 // CELL) - 1, int(x1 // CELL) + 2):
                    for cy in range(int(y0 // CELL) - 1, int(y1 // CELL) + 2):
                        g[(cx, cy)].append((a, b))
    return grids


def dist(grid, p) -> float:
    best = CAP_M
    for a, b in grid.get((int(p[0] // CELL), int(p[1] // CELL)), ()):
        dx, dy = b[0] - a[0], b[1] - a[1]
        seg = dx * dx + dy * dy
        t = 0 if seg == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / seg))
        best = min(best, math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy))
    return best


def load_feed(path: Path, wanted: set[str]) -> dict[str, dict]:
    """route id → segment grid of all its shapes."""
    return grids_of(load_lines(path, wanted))


def load_gps(path: Path) -> tuple[dict[str, list[tuple[float, float]]], Counter]:
    rows, filt = load_gps_rows(path)
    return {rid: [xy(r["lat"], r["lon"]) for r in rs] for rid, rs in rows.items()}, filt


def load_gps_rows(path: Path) -> tuple[dict[str, list[dict]], Counter]:
    """route id → kept fixes (lat/lon as floats), after the stationary and terminus filters."""
    rows: dict[str, list[dict]] = defaultdict(list)
    import gzip
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if "err" in r or not r.get("lat") or not r.get("lon"):
                continue
            rows[r["rid"]].append(r)
    out, filt = {}, Counter()
    for rid, rs in rows.items():
        ords = [r["ord"] for r in rs if isinstance(r.get("ord"), int)]
        lo, hi = (min(ords), max(ords)) if ords else (None, None)
        byv: dict[str, list[dict]] = defaultdict(list)
        for r in rs:
            byv[r.get("v")].append(r)
        pts = []
        for vs in byv.values():
            vs.sort(key=lambda r: r["t"])
            prev = None
            for r in vs:
                p = xy(float(r["lat"]), float(r["lon"]))
                if prev and math.hypot(p[0] - prev[0], p[1] - prev[1]) < STATIONARY_M:
                    filt["stationary"] += 1
                    prev = p
                    continue
                prev = p
                o = r.get("ord")
                if isinstance(o, int) and lo is not None and (o - lo <= 1 or hi - o <= 1):
                    filt["terminus"] += 1
                    continue
                pts.append({**r, "lat": float(r["lat"]), "lon": float(r["lon"])})
                filt["kept"] += 1
        out[rid] = pts
    return out, filt


def stats(ds: list[float]) -> dict:
    ds = sorted(ds)
    n = len(ds)
    q = lambda x: round(ds[min(n - 1, int(n * x))], 1)  # noqa: E731
    return {"n": n, "p50": q(.5), "p90": q(.9), "p99": q(.99), "over100": sum(1 for d in ds if d > 100)}


WAYPOINT_HEADER = "# route_id\tafter_stop\tafter_ord\tk\tlat\tlon\tpasses"


def write_waypoints(path: Path, wps: dict[str, list[dict]]) -> dict:
    lines, routes = [WAYPOINT_HEADER], 0
    for rid in sorted(wps):
        if not wps[rid]:
            continue
        routes += 1
        for w in wps[rid]:
            lines.append("\t".join(str(x) for x in (rid, w["after_stop"], w["after_ord"], w["k"], w["lat"], w["lon"], w["passes"])))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"routes": routes, "rows": len(lines) - 1}


def read_waypoint_routes(path: Path) -> list[str]:
    return sorted({l.split("\t")[0] for l in path.read_text(encoding="utf-8").splitlines()
                   if l.strip() and not l.startswith("#")})


def read_stops(path: Path, wanted: set[str]) -> dict[str, dict[int, tuple[str, float, float]]]:
    """route → {seq: (stop id, lat, lon)} from a regional_bus_route_stop dump (seq = GPS ord)."""
    out: dict[str, dict] = defaultdict(dict)
    with open(path, encoding="utf-8") as f:
        for line in f:
            c = line.rstrip("\n").split("\t")
            if len(c) > 6 and c[0] in wanted and c[5] and c[6]:
                out[c[0]][int(c[3])] = (c[2], float(c[5]), float(c[6]))
    return out


def to_fix(s: dict) -> bool:
    """A deviation waypoints should fix (without --tago-stops there is no kind: every near one)."""
    return not s["far"] and s.get("kind", "lineWrong") == "lineWrong"


def unfixed(routes: list[str], res: dict, dev: dict, base: str, target: str) -> list[dict]:
    """Waypoint routes the target feed did not fix: still deviating, p90 worse, or unmeasured."""
    out = []
    for rid in routes:
        r = res.get(rid, {})
        if target not in r:
            out.append({"route": rid, "why": "not measured on " + target})
        elif any(to_fix(s) for s in dev[target].get(rid, [])):
            n = sum(to_fix(s) for s in dev[target][rid])
            out.append({"route": rid, "why": f"{n} deviation(s) left"})
        elif base in r and r[target]["p90"] > r[base]["p90"] + FIXED_P90_SLACK_M:
            out.append({"route": rid, "why": f"p90 {r[base]['p90']} -> {r[target]['p90']}"})
    return out


def cell_report(lines: dict, rows: dict[str, list[dict]], stops: dict | None = None,
                split: bool = False, grids: dict | None = None) -> tuple[dict, dict]:
    """--cells: route id → deviations, route id → waypoint rows.

    With ``stops`` each deviation gets a kind and reason (gps_cells.classify) and only
    lineWrong ones get waypoints; with ``split`` those come from half of the vehicles."""
    import gps_cells as gc
    grids = grids_of(lines) if grids is None else grids
    dev, wps = {}, {}
    for rid in sorted(rows):
        if rid not in lines:
            continue
        traj = gc.trajectory_cells(rows[rid])
        line = gc.line_cells(lines[rid])
        segs = gc.off_spots(rows[rid], lambda q, g=grids[rid]: dist(g, xy(q["lat"], q["lon"])))
        if not segs:
            continue
        dev[rid], wps[rid] = [], []
        for seg in segs:
            off = gc.offset_m(seg, line)
            far = off > gc.FAR_M
            extra = {}
            if stops is not None:
                kind, why = gc.classify(seg, rows[rid], lines[rid], stops.get(rid, {}), off)
                extra = {"kind": kind, "reason": why, "h3": sorted(seg)}
            src = gc.halves(rows[rid])[0] if split else rows[rid]
            w = [] if far or extra.get("kind", "lineWrong") != "lineWrong" else gc.pick_waypoints(seg, src, traj)
            wps[rid] += w
            dev[rid].append({**extra, "cells": len(seg), "approxM": len(seg) * 66, "offsetM": round(off), "far": far,
                             "afterStops": sorted({f"{x['after_stop']}@{x['after_ord']}" for x in w}),
                             "polygons": [gc.polygon(c) for c in sorted(seg)]})
    return dev, wps


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--feed", action="append", required=True, help="tag=path.gtfs.zip (repeat to compare)")
    p.add_argument("--gps", type=Path, required=True)
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--cells", action="store_true", help="add H3 cell deviations (needs h3, see gps_cells.py)")
    p.add_argument("--deviations-geojson", type=Path, help="with --cells: deviation cells of the first --feed")
    p.add_argument("--waypoints-out", type=Path, help="with --cells: waypoint TSV for make_tago_lines.py --waypoints")
    p.add_argument("--waypoint-feed", help="with --waypoints-out: feed tag the waypoints fix (default: first)")
    p.add_argument("--require-fixed", type=Path, metavar="WAYPOINTS_TSV",
                   help="with --cells and 2+ feeds: every route in this TSV must have no deviation on the last "
                        f"feed and p90 at most {FIXED_P90_SLACK_M:g} m above the first feed's, else exit 1")
    p.add_argument("--allow-unfixed", type=Path, metavar="TSV",
                   help="with --require-fixed: route_id<TAB>reason of routes known not to be fixed; reported, not failed")
    p.add_argument("--tago-stops", type=Path, help="with --cells: regional_bus_route_stop dump → why each deviation "
                   "is there (only lineWrong gets waypoints), impossible jumps dropped, which routes count as inspected")
    p.add_argument("--split-vehicles", action="store_true", help="with --cells: waypoints from half of the vehicles; "
                   "--require-fixed then also checks the other half against the last feed")
    a = p.parse_args()
    if (a.tago_stops or a.split_vehicles) and not a.cells:
        p.error("--tago-stops and --split-vehicles need --cells")
    if a.split_vehicles and a.require_fixed and not a.tago_stops:
        p.error("--split-vehicles with --require-fixed needs --tago-stops")
    if (a.deviations_geojson or a.waypoints_out or a.require_fixed) and not a.cells:
        p.error("--deviations-geojson, --waypoints-out and --require-fixed need --cells")
    rows, filt = load_gps_rows(a.gps)
    stops, collected = None, len(rows)
    if a.tago_stops:
        import gps_cells as gc
        stops = read_stops(a.tago_stops, set(rows))
        before = sum(map(len, rows.values()))
        rows = {k: gc.drop_jumps(v) for k, v in rows.items()}
        filt["jump"] = before - sum(map(len, rows.values()))
        no_gps: dict[str, int] = Counter()
        for k, v in rows.items():
            rows[k], why = gc.in_service(v, stops.get(k, {}))
            filt.update(why)
            if 2 * why["stopCoordinate"] >= len(v) > 0:       # the operator sends stop coordinates, not GPS
                no_gps[gc.city_of(k)] += 1
        seen = {k: gc.seen_gaps(v, stops.get(k, {})) for k, v in rows.items()}
    rows = {k: v for k, v in rows.items() if len(v) >= MIN_POINTS}
    gps = {k: [xy(r["lat"], r["lon"]) for r in v] for k, v in rows.items()}
    res: dict[str, dict] = defaultdict(dict)
    tags = [s.split("=", 1)[0] for s in a.feed]
    dev, wps = {}, {}
    for spec in a.feed:
        tag, path = spec.split("=", 1)
        lines = load_lines(Path(path), set(gps))
        grids = grids_of(lines)
        for rid, pts in gps.items():
            if rid in grids:
                res[rid][tag] = stats([dist(grids[rid], q) for q in pts])
        if a.cells:
            dev[tag], wps[tag] = cell_report(lines, rows, stops, a.split_vehicles, grids)
    bad = {t: sorted(r for r, v in res.items() if t in v and v[t]["p90"] > BAD_P90_M) for t in tags}
    out = {"filter": filt, "badP90": bad, "routes": res}
    summary = {"routes": len(res), "filter": filt, "badP90Count": {t: len(v) for t, v in bad.items()}}
    if a.cells:
        out["deviations"] = dev
        # deviation = any off-line run; fixable = at least one within FAR_M (waypoints re-match those)
        summary["deviationRoutes"] = {t: len(v) for t, v in dev.items()}
        summary["fixableRoutes"] = {t: sum(any(not s["far"] for s in segs) for segs in v.values())
                                    for t, v in dev.items()}
        if stops is not None:
            # inspected: a route with a line here whose long gaps were mostly driven, not just polled
            insp = sorted(k for k, (n, m) in seen.items() if k in res and m and n >= gc.GAP_SEEN_SHARE * m)
            out["seenGaps"], out["inspected"] = seen, insp
            summary["collectedRoutes"], summary["inspectedRoutes"] = collected, len(insp)
            summary["routesWithoutGps"] = dict(sorted(no_gps.items()))
            kinds = {}
            for t, v in dev.items():
                by: dict[str, set] = defaultdict(set)
                for rid, segs in v.items():
                    for s in segs:
                        by[s["kind"]].add(rid)
                kinds[t] = {k: len(r) for k, r in sorted(by.items())}
            summary["routesByKind"] = kinds
    a.report.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    if a.deviations_geojson:
        t0 = tags[0]
        feats = [{"type": "Feature", "properties": {"route_id": rid, "feed": t0, "cells": s["cells"],
                                                     **{k: s[k] for k in ("kind", "reason") if k in s}},
                  "geometry": {"type": "MultiPolygon",
                               "coordinates": [[[[b, a2] for a2, b in pg + pg[:1]]] for pg in s["polygons"]]}}
                 for rid, segs in dev[t0].items() for s in segs]
        a.deviations_geojson.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
    if a.waypoints_out:
        t = a.waypoint_feed or tags[0]
        if t not in tags:
            p.error(f"--waypoint-feed {t}: no such --feed tag")
        n = write_waypoints(a.waypoints_out, wps[t])
        summary["waypoints"] = n
    rc = 0
    if a.require_fixed:
        failed = unfixed(read_waypoint_routes(a.require_fixed), res, dev, tags[0], tags[-1])
        if a.split_vehicles:
            held = {}
            for rid in read_waypoint_routes(a.require_fixed):
                cells = {c for s in dev[tags[0]].get(rid, []) if to_fix(s) for c in s["h3"]}
                if cells and rid in grids:      # grids: the last feed's
                    held[rid] = gc.held_out(gc.halves(rows[rid])[1], cells,
                                            lambda q, g=grids[rid]: dist(g, xy(q["lat"], q["lon"])))
            failed += [{"route": r, "why": f"held-out buses off the new line ({h['near']}/{h['n']} near)"}
                       for r, h in held.items() if h["ok"] is False]
            summary["heldOut"] = held
        known = read_waypoint_routes(a.allow_unfixed) if a.allow_unfixed else []
        summary["requireFixed"] = {"routes": len(read_waypoint_routes(a.require_fixed)),
                                   "failed": [f for f in failed if f["route"] not in known],
                                   "allowed": [f for f in failed if f["route"] in known]}
        rc = 1 if summary["requireFixed"]["failed"] else 0
    print(json.dumps(summary, ensure_ascii=False))
    return rc

if __name__ == "__main__":
    sys.exit(main())