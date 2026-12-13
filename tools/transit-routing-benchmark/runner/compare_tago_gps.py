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
~20 m means the line follows the road the bus drives.  Stdlib only.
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


def xy(lat: float, lon: float) -> tuple[float, float]:
    return lon * math.cos(math.radians(lat)) * 111320, lat * 110540


def base_id(route_id: str) -> str | None:
    if not route_id.startswith("BR_TAGO_"):
        return None
    b = route_id[len("BR_TAGO_"):]
    return b[:-2] if b.endswith(("_U", "_D")) else b


def load_feed(path: Path, wanted: set[str]) -> dict[str, dict]:
    """route id → segment grid of all its shapes."""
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
    grids: dict[str, dict] = defaultdict(lambda: defaultdict(list))
    for sid, v in pts.items():
        p = [xy(a, b) for _, a, b in sorted(v)]
        for a, b in zip(p, p[1:]):
            x0, x1 = sorted((a[0], b[0]))
            y0, y1 = sorted((a[1], b[1]))
            for rid in shape_route[sid]:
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


def load_gps(path: Path) -> tuple[dict[str, list[tuple[float, float]]], Counter]:
    rows: dict[str, list[dict]] = defaultdict(list)
    with open(path, encoding="utf-8") as f:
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
                pts.append(p)
                filt["kept"] += 1
        out[rid] = pts
    return out, filt


def stats(ds: list[float]) -> dict:
    ds = sorted(ds)
    n = len(ds)
    q = lambda x: round(ds[min(n - 1, int(n * x))], 1)  # noqa: E731
    return {"n": n, "p50": q(.5), "p90": q(.9), "p99": q(.99), "over100": sum(1 for d in ds if d > 100)}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--feed", action="append", required=True, help="tag=path.gtfs.zip (repeat to compare)")
    p.add_argument("--gps", type=Path, required=True)
    p.add_argument("--report", type=Path, required=True)
    a = p.parse_args()
    gps, filt = load_gps(a.gps)
    gps = {k: v for k, v in gps.items() if len(v) >= MIN_POINTS}
    res: dict[str, dict] = defaultdict(dict)
    for spec in a.feed:
        tag, path = spec.split("=", 1)
        grids = load_feed(Path(path), set(gps))
        for rid, pts in gps.items():
            if rid in grids:
                res[rid][tag] = stats([dist(grids[rid], q) for q in pts])
    tags = [s.split("=", 1)[0] for s in a.feed]
    bad = {t: sorted(r for r, v in res.items() if t in v and v[t]["p90"] > BAD_P90_M) for t in tags}
    a.report.write_text(json.dumps({"filter": filt, "badP90": bad, "routes": res}, ensure_ascii=False, indent=1))
    print(json.dumps({"routes": len(res), "filter": filt, "badP90Count": {t: len(v) for t, v in bad.items()}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
