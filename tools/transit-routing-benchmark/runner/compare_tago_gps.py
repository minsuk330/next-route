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


def write_waypoints(path: Path, wps: dict[str, list[dict]], low_cities: list[str]) -> dict:
    """Waypoint TSV, routes of low-GPS cities left out."""
    from gps_cells import city_of
    lines, routes, skipped = [WAYPOINT_HEADER], 0, 0
    for rid in sorted(wps):
        if not wps[rid]:
            continue
        if city_of(rid) in low_cities:
            skipped += 1
            continue
        routes += 1
        for w in wps[rid]:
            lines.append("\t".join(str(x) for x in (rid, w["after_stop"], w["after_ord"], w["k"], w["lat"], w["lon"], w["passes"])))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"routes": routes, "rows": len(lines) - 1, "lowGpsSkipped": skipped}


def read_waypoint_routes(path: Path) -> list[str]:
    return sorted({l.split("\t")[0] for l in path.read_text(encoding="utf-8").splitlines()
                   if l.strip() and not l.startswith("#")})


def unfixed(routes: list[str], res: dict, dev: dict, base: str, target: str) -> list[dict]:
    """Waypoint routes the target feed did not fix: still deviating, p90 worse, or unmeasured."""
    out = []
    for rid in routes:
        r = res.get(rid, {})
        if target not in r:
            out.append({"route": rid, "why": "not measured on " + target})
        elif any(not s["far"] for s in dev[target].get(rid, [])):
            n = sum(not s["far"] for s in dev[target][rid])
            out.append({"route": rid, "why": f"{n} deviation(s) left"})
        elif base in r and r[target]["p90"] > r[base]["p90"] + FIXED_P90_SLACK_M:
            out.append({"route": rid, "why": f"p90 {r[base]['p90']} -> {r[target]['p90']}"})
    return out


def cell_report(lines: dict, rows: dict[str, list[dict]]) -> tuple[dict, list[str], dict]:
    """--cells: route id → deviations, low-GPS cities, route id → waypoint rows."""
    import gps_cells as gc
    dev, wps, measured = {}, {}, []
    for rid in sorted(rows):
        if rid not in lines:
            continue
        measured.append(rid)
        traj = gc.trajectory_cells(rows[rid])
        line = gc.line_cells(lines[rid])
        segs = gc.off_segments(traj, line)
        if not segs:
            continue
        dev[rid], wps[rid] = [], []
        for seg in segs:
            off = gc.offset_m(seg, line)
            far = off > gc.FAR_M
            w = [] if far else gc.pick_waypoints(seg, rows[rid], traj)
            wps[rid] += w
            dev[rid].append({"cells": len(seg), "approxM": len(seg) * 66, "offsetM": round(off), "far": far,
                             "afterStops": sorted({f"{x['after_stop']}@{x['after_ord']}" for x in w}),
                             "polygons": [gc.polygon(c) for c in sorted(seg)]})
    near = {r for r, segs in dev.items() if any(not s["far"] for s in segs)}
    return dev, gc.city_quality(measured, near), wps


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
    a = p.parse_args()
    if (a.deviations_geojson or a.waypoints_out or a.require_fixed) and not a.cells:
        p.error("--deviations-geojson, --waypoints-out and --require-fixed need --cells")
    rows, filt = load_gps_rows(a.gps)
    rows = {k: v for k, v in rows.items() if len(v) >= MIN_POINTS}
    gps = {k: [xy(r["lat"], r["lon"]) for r in v] for k, v in rows.items()}
    res: dict[str, dict] = defaultdict(dict)
    tags = [s.split("=", 1)[0] for s in a.feed]
    dev, low, wps = {}, {}, {}
    for spec in a.feed:
        tag, path = spec.split("=", 1)
        lines = load_lines(Path(path), set(gps))
        grids = grids_of(lines)
        for rid, pts in gps.items():
            if rid in grids:
                res[rid][tag] = stats([dist(grids[rid], q) for q in pts])
        if a.cells:
            dev[tag], low[tag], wps[tag] = cell_report(lines, rows)
    bad = {t: sorted(r for r, v in res.items() if t in v and v[t]["p90"] > BAD_P90_M) for t in tags}
    out = {"filter": filt, "badP90": bad, "routes": res}
    summary = {"routes": len(res), "filter": filt, "badP90Count": {t: len(v) for t, v in bad.items()}}
    if a.cells:
        out["deviations"], out["lowGpsCities"] = dev, low
        # deviation = any off-line run; fixable = at least one within FAR_M (waypoints re-match those)
        summary["deviationRoutes"] = {t: len(v) for t, v in dev.items()}
        summary["fixableRoutes"] = {t: sum(any(not s["far"] for s in segs) for segs in v.values())
                                    for t, v in dev.items()}
        summary["lowGpsCities"] = low
    a.report.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    if a.deviations_geojson:
        t0 = tags[0]
        feats = [{"type": "Feature", "properties": {"route_id": rid, "feed": t0, "cells": s["cells"]},
                  "geometry": {"type": "MultiPolygon",
                               "coordinates": [[[[b, a2] for a2, b in pg + pg[:1]]] for pg in s["polygons"]]}}
                 for rid, segs in dev[t0].items() for s in segs]
        a.deviations_geojson.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
    if a.waypoints_out:
        t = a.waypoint_feed or tags[0]
        if t not in tags:
            p.error(f"--waypoint-feed {t}: no such --feed tag")
        n = write_waypoints(a.waypoints_out, wps[t], low[t])
        summary["waypoints"] = n
    rc = 0
    if a.require_fixed:
        failed = unfixed(read_waypoint_routes(a.require_fixed), res, dev, tags[0], tags[-1])
        summary["requireFixed"] = {"routes": len(read_waypoint_routes(a.require_fixed)), "failed": failed}
        rc = 1 if failed else 0
    print(json.dumps(summary, ensure_ascii=False))
    return rc

if __name__ == "__main__":
    sys.exit(main())