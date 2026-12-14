#!/usr/bin/env python3
"""H3 cell comparison of TAGO vehicle GPS against route lines (needs the h3 package).

A route's GPS points become the set of H3 cells buses actually drove through; the
route's line becomes the set of cells it crosses.  Driven cells that sit off the
line (outside its 1-ring) and cluster into a run of ``MIN_SEG_CELLS``+ cells are a
deviation: the bus uses a road the line does not.  A per-route p90 hides these when
most of the route is right (Busan 122, 2026-12-14: p90 normal, 1.3 km on a parallel
road).

Measured 2026-12-14 on the 2026-12-13 GPS (83 routes): with these constants the
pre-refresh feed flags exactly the 5 routes the refresh replaced, the refreshed feed
flags Busan 122 only, and Changwon GPS fails wholesale (city quality filter).
Joining consecutive fixes with no distance limit drew chords across hills on curved
roads (false deviations on Busan 2000, Cheongju 109/833/503), hence ``MAX_GAP_M``.

Only compare_tago_gps.py --cells imports this; the rest of the pipeline stays stdlib.
"""

from __future__ import annotations

import math
import re
import statistics
from collections import defaultdict

import h3

H3_RES = 10            # edge ~66 m
MAX_GAP_M = 250.0      # join consecutive fixes of one vehicle only this close...
MAX_DT_S = 150         # ...and this soon after each other
STEP_M = 10.0          # fill step along joined fixes and along lines
PASS_BUCKET_S = 1800   # a "pass" through a cell = distinct (vehicle, 30 min bucket)
MIN_PASS = 2           # cells driven at least this often count
LINE_RING = 1          # line cells plus their neighbours = "on the line"
LINK_RING = 3          # off-line cells this close (~200 m) belong to one deviation
MIN_SEG_CELLS = 5      # smaller clusters are noise
WAYPOINTS_PER_GROUP = 3
WAYPOINT_SPACING_M = 200.0
LOW_GPS_MIN_ROUTES = 3
FAR_M = 800.0          # deviations farther than this from the line are not a road the
                       # route takes (2026-12-13: 3 Changwon routes, 2-6 buses each, parked
                       # 3.5-4.4 km off their lines mid-run, likely a depot) → no waypoints


def hav(a: tuple[float, float], b: tuple[float, float]) -> float:
    t = math.pi / 180
    dl, dn = (b[0] - a[0]) * t, (b[1] - a[1]) * t
    x = math.sin(dl / 2) ** 2 + math.cos(a[0] * t) * math.cos(b[0] * t) * math.sin(dn / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(x))


def cell(lat: float, lon: float) -> str:
    return h3.latlng_to_cell(lat, lon, H3_RES)


def _fill(a: tuple[float, float], b: tuple[float, float]):
    n = max(1, int(hav(a, b) / STEP_M))
    for k in range(n + 1):
        f = k / n
        yield cell(a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)


def trajectory_cells(points: list[dict]) -> dict[str, set[tuple[str, int]]]:
    """cell → {(vehicle, time bucket)} for one route's fixes (dicts with t, v, lat, lon)."""
    byv: dict[str, list[dict]] = defaultdict(list)
    for p in points:
        byv[p.get("v")].append(p)
    out: dict[str, set[tuple[str, int]]] = defaultdict(set)
    for v, ps in byv.items():
        ps = sorted(ps, key=lambda p: p["t"])
        for p, q in zip(ps, ps[1:]):
            a, b = (p["lat"], p["lon"]), (q["lat"], q["lon"])
            key = (v, p["t"] // PASS_BUCKET_S)
            if q["t"] - p["t"] <= MAX_DT_S and hav(a, b) <= MAX_GAP_M:
                for c in _fill(a, b):
                    out[c].add(key)
            else:
                out[cell(*a)].add(key)
        if ps:
            out[cell(ps[-1]["lat"], ps[-1]["lon"])].add((v, ps[-1]["t"] // PASS_BUCKET_S))
    return out


def line_cells(lines: list[list[tuple[float, float]]]) -> set[str]:
    out: set[str] = set()
    for line in lines:
        if len(line) == 1:
            out.add(cell(*line[0]))
        for a, b in zip(line, line[1:]):
            out.update(_fill(a, b))
    return out


def _ring(cells, k: int) -> set[str]:
    out: set[str] = set()
    for c in cells:
        out.update(h3.grid_disk(c, k))
    return out


def off_segments(traj: dict[str, set], line: set[str]) -> list[set[str]]:
    """Clusters of driven (MIN_PASS+) cells off the line, MIN_SEG_CELLS+ cells, largest first."""
    driven = {c for c, s in traj.items() if len(s) >= MIN_PASS}
    off = driven - _ring(line, LINE_RING)
    segs = []
    while off:
        c = off.pop()
        seg, stack = {c}, [c]
        while stack:
            for y in h3.grid_disk(stack.pop(), LINK_RING):
                if y in off:
                    off.remove(y)
                    seg.add(y)
                    stack.append(y)
        if len(seg) >= MIN_SEG_CELLS:
            segs.append(seg)
    return sorted(segs, key=lambda s: (-len(s), min(s)))


def offset_m(seg: set[str], line: set[str]) -> float:
    """Largest distance from a deviation cell to the nearest line cell (centre to centre)."""
    if not line:
        return math.inf
    lc = [h3.cell_to_latlng(c) for c in line]
    return max(min(hav(h3.cell_to_latlng(c), q) for q in lc) for c in seg)


def polygon(c: str) -> list[list[float]]:
    return [[round(a, 6), round(b, 6)] for a, b in h3.cell_to_boundary(c)]


def pick_waypoints(seg: set[str], points: list[dict], traj: dict[str, set]) -> list[dict]:
    """Real fixes inside a deviation that a re-match should pass, grouped by the stop the
    bus last passed (TAGO node + ord).  Per group: one fix per driven cell (closest to the
    cell centre), ordered by median time since the bus left that stop, then first, middle
    and last kept if WAYPOINT_SPACING_M apart."""
    # time since the vehicle's run at this (node, ord) began
    runs: dict[tuple, int] = {}
    byv: dict[str, list[dict]] = defaultdict(list)
    for p in points:
        byv[p.get("v")].append(p)
    elapsed: dict[int, int] = {}
    for v, ps in byv.items():
        ps = sorted(ps, key=lambda p: p["t"])
        start = None
        for i, p in enumerate(ps):
            if i == 0 or (p.get("node"), p.get("ord")) != (ps[i - 1].get("node"), ps[i - 1].get("ord")):
                start = p["t"]
            elapsed[id(p)] = p["t"] - start
    groups: dict[tuple, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for p in points:
        c = cell(p["lat"], p["lon"])
        if c in seg and len(traj.get(c, ())) >= MIN_PASS and p.get("node") and isinstance(p.get("ord"), int):
            groups[(p["node"], p["ord"])][c].append(p)
    out = []
    for (node, ordv), cells in sorted(groups.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        reps = []
        for c, ps in cells.items():
            ctr = h3.cell_to_latlng(c)
            rep = min(ps, key=lambda p: (hav(ctr, (p["lat"], p["lon"])), p["t"]))
            reps.append((statistics.median(elapsed[id(p)] for p in ps), c, rep, len(traj[c])))
        reps.sort(key=lambda r: (r[0], r[1]))
        order = [0, len(reps) - 1, len(reps) // 2][:WAYPOINTS_PER_GROUP]
        chosen: list[tuple] = []
        for i in order:
            r = reps[i]
            if all(hav((r[2]["lat"], r[2]["lon"]), (o[2]["lat"], o[2]["lon"])) >= WAYPOINT_SPACING_M for o in chosen):
                chosen.append(r)
        chosen.sort(key=lambda r: (r[0], r[1]))
        for k, r in enumerate(chosen, 1):
            out.append({"after_stop": node, "after_ord": ordv, "k": k,
                        "lat": round(r[2]["lat"], 6), "lon": round(r[2]["lon"], 6), "passes": r[3]})
    return out


def city_of(route_id: str) -> str:
    """TAGO route ids start with the operator-city letters (BSB Busan, CWB Changwon, ...)."""
    m = re.match(r"[A-Z]+", route_id)
    return m.group(0) if m else route_id


def city_quality(measured: list[str], deviating: set[str]) -> list[str]:
    """Cities whose GPS is unusable: LOW_GPS_MIN_ROUTES+ routes measured and at least half
    of them deviating on the same feed (2026-12-13: Changwon 10 of 15)."""
    by: dict[str, list[str]] = defaultdict(list)
    for r in measured:
        by[city_of(r)].append(r)
    return sorted(c for c, rs in by.items()
                  if len(rs) >= LOW_GPS_MIN_ROUTES and 2 * sum(r in deviating for r in rs) >= len(rs))
