#!/usr/bin/env python3
"""H3 cell comparison of TAGO vehicle GPS against route lines (needs the h3 package).

A deviation is a place more than ``OFF_M`` from the route's line where buses keep being
(``SPOT_PASSES``+ passes, 2+ vehicles); H3 cells only group nearby fixes into one place.
A per-route p90 hides such places when most of the route is right (Busan 122: p90 normal,
1.3 km on a parallel road).

Until 2026-12-21 a deviation also needed 5+ cells.  Positions come about a minute apart and
repeat at the same spots, so that missed 11 of the 12 wrong Busan and Cheongju routes.
Checked by eye on 166 off-line places (docs/plan/tago-line-deviation/gps-truth-1213.tsv):
31 of 33 wrong places found, 4 of 124 right ones flagged.  in_service() is what keeps depot
runs out; without it 97 of the 124 are flagged.

Only compare_tago_gps.py --cells imports this; the rest of the pipeline stays stdlib.
"""

from __future__ import annotations

import math
import re
import statistics
import zlib
from collections import Counter, defaultdict

import h3

H3_RES = 10            # edge ~66 m
MAX_GAP_M = 250.0      # join consecutive fixes of one vehicle only this close...
MAX_DT_S = 150         # ...and this soon after each other
STEP_M = 10.0          # fill step along joined fixes and along lines
PASS_BUCKET_S = 1800   # a "pass" through a cell = distinct (vehicle, 30 min bucket)
MIN_PASS = 2           # cells driven at least this often count
LINK_RING = 3          # off-line cells this close (~200 m) belong to one deviation
WAYPOINTS_PER_GROUP = 3
WAYPOINT_SPACING_M = 200.0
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


def off_spots(points: list[dict], dist_to_line) -> list[set[str]]:
    """Places off the line that buses keep driving: cells of the fixes more than OFF_M from the
    line, linked within LINK_RING, with SPOT_PASSES+ passes by 2+ vehicles (one is enough on a
    route with a single vehicle).  The number of cells does not matter: positions come about a
    minute apart, so a short wrong stretch repeats the same one or two cells."""
    by: dict[str, list[dict]] = defaultdict(list)
    for p in points:
        if dist_to_line(p) > OFF_M:
            by[cell(p["lat"], p["lon"])].append(p)
    need = min(2, len({p.get("v") for p in points}))
    left, spots = set(by), []
    while left:
        c = min(left)
        left.remove(c)
        seg, stack = {c}, [c]
        while stack:
            for y in h3.grid_disk(stack.pop(), LINK_RING):
                if y in left:
                    left.remove(y)
                    seg.add(y)
                    stack.append(y)
        ps = [p for x in seg for p in by[x]]
        if len({pass_key(p) for p in ps}) >= SPOT_PASSES and len({p.get("v") for p in ps}) >= need:
            spots.append(seg)
    return sorted(spots, key=lambda s: (-sum(len(by[c]) for c in s), min(s)))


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



# --- whole-day runs (compare_tago_gps.py --tago-stops) -------------------------------------
JUMP_MPS = 120 / 3.6       # a bus is not faster than this between fixes...
JUMP_SLACK_M = 500.0       # ...plus this: TAGO can return a fix that is a minute or so old
JUMP_MAX_DROPS = 3         # after this many in a row the new place is real
GAP_M = 700.0              # stops this far apart can hide a deviation
GAP_SEEN_SHARE = 0.8       # inspected = this share of a route's gaps seen by MIN_PASS+ passes
STOP_OFF_LINE_M = 150.0    # a listed stop farther than this from the line: the line is not this route's
ON_LINE_M = 40.0
BRANCH_SHARE = 0.25        # buses also on the line's own road: at least this share of the off-line passes
SHARED_M = 60.0
HELD_MIN_POINTS = 3
HELD_NEAR_M = 60.0
HELD_NEAR_SHARE = 0.9


# what a fix must be before it says anything about the line (checked on a map, 2026-12-21)
OFF_M = 50.0               # farther than this from the line = off it
SPOT_PASSES = 3            # passes that make a place off the line real
KOREA = (33.0, 39.0, 124.5, 132.0)      # TAGO also sends (30.0, 125.0)
STOP_COORD_M = 2.0         # on a listed stop this exactly: the stop's coordinate, not GPS (Daegu 724: 93 %)
OFF_DUTY_M = 500.0         # farther than the stop gap plus this from both stops it is between: out of service
LAYOVER_S = 600            # at the turnaround with the same stop number this long: waiting or parked
TURN_M = 100.0             # consecutive stops (or the ones before and after) this close: the route turns back
AT_STOP_M = 50.0
RUN_END_DROP = True          # at a turnaround, a bus never seen moving on to a later stop afterwards has ended its run
TURN_AREA_M = 150.0        # shorter stops at a turnaround: fixes this close to it are the bus turning in a depot or terminal


def _turns(stations: dict[int, tuple[str, float, float]]) -> set[int]:
    """Stop numbers where the route turns back, and both ends."""
    out = {min(stations), max(stations)} if stations else set()
    for o in stations:
        if o + 1 in stations and hav(stations[o][1:], stations[o + 1][1:]) <= TURN_M:
            out |= {o, o + 1}
        if o - 1 in stations and o + 1 in stations and hav(stations[o - 1][1:], stations[o + 1][1:]) <= TURN_M:
            out.add(o)
    return out


def in_service(points: list[dict], stations: dict[int, tuple[str, float, float]]) -> tuple[list[dict], Counter]:
    """(fixes of buses on their run, why the others were dropped).

    Dropped: coordinates outside Korea, a stop's own coordinate sent as the position, no stop
    number, buses driving to or from a depot (the stop number freezes while they move away) and
    buses waiting at the turnaround.  A waiting bus within AT_STOP_M of a stop stays: if the line
    is not there, the line misses the stop."""
    why, byv, out = Counter(), defaultdict(list), []
    places = [s[1:] for s in stations.values()]
    for p in points:
        a = (p["lat"], p["lon"])
        if not (KOREA[0] <= a[0] <= KOREA[1] and KOREA[2] <= a[1] <= KOREA[3]):
            why["badCoordinate"] += 1
        elif any(abs(a[0] - s[0]) < 3e-5 and hav(a, s) <= STOP_COORD_M for s in places):
            why["stopCoordinate"] += 1
        elif not isinstance(p.get("ord"), int):
            why["noStopNumber"] += 1
        else:
            byv[p.get("v")].append(p)
    turns = _turns(stations)
    for ps in byv.values():
        ps.sort(key=lambda p: p["t"])
        i = 0
        while i < len(ps):
            j, o = i + 1, ps[i]["ord"]
            while j < len(ps) and ps[j]["ord"] == o and ps[j]["t"] - ps[j - 1]["t"] <= PASS_BUCKET_S:
                j += 1
            run, i0 = ps[i:j], i
            i = j
            ends = [stations[x][1:] for x in (o, o + 1) if x in stations]
            if not ends:
                out += run
                continue
            far = (hav(*ends) if len(ends) == 2 else 0.0) + OFF_DUTY_M
            away = lambda p: min(hav((p["lat"], p["lon"]), e) for e in ends)      # noqa: E731
            if any(away(p) > far for p in run):
                why["offDuty"] += len(run)
                continue
            # until the next stop number, unless the bus went silent
            till = ps[j]["t"] if j < len(ps) and ps[j]["t"] - ps[j - 1]["t"] <= PASS_BUCKET_S else ps[j - 1]["t"]
            if {o, o + 1} & turns and till - ps[i0]["t"] >= LAYOVER_S:
                keep = [p for p in run if away(p) <= AT_STOP_M]
                why["layover"] += len(run) - len(keep)
                out += keep
                continue
            nxt = ps[j] if j < len(ps) and ps[j]["t"] - ps[j - 1]["t"] <= PASS_BUCKET_S else None
            if RUN_END_DROP and {o, o + 1} & turns and (nxt is None or nxt["ord"] < o):
                keep = [p for p in run if away(p) <= AT_STOP_M]
                if len(keep) < len(run):
                    why["runEnded"] += len(run) - len(keep)
                out += keep
                continue
            if {o, o + 1} & turns and TURN_AREA_M > AT_STOP_M:
                tps = [stations[x][1:] for x in {o, o + 1} & turns]
                near = lambda p: min(hav((p["lat"], p["lon"]), e) for e in tps)      # noqa: E731
                keep = [p for p in run if not AT_STOP_M < near(p) <= TURN_AREA_M]
                if len(keep) < len(run):
                    why["turnaround"] += len(run) - len(keep)
                out += keep
                continue
            out += run
    return out, why


def pass_key(p: dict) -> tuple:
    return p.get("v"), p["t"] // PASS_BUCKET_S


def drop_jumps(points: list[dict]) -> list[dict]:
    """Without fixes a bus could not have reached from its previous one."""
    byv: dict[str, list[dict]] = defaultdict(list)
    for p in points:
        byv[p.get("v")].append(p)
    out = []
    for ps in byv.values():
        prev, dropped = None, 0
        for p in sorted(ps, key=lambda p: p["t"]):
            if prev is not None and dropped < JUMP_MAX_DROPS:
                d = hav((prev["lat"], prev["lon"]), (p["lat"], p["lon"]))
                if d > JUMP_SLACK_M + JUMP_MPS * (p["t"] - prev["t"]):
                    dropped += 1
                    continue
            prev, dropped = p, 0
            out.append(p)
    return out


def halves(points: list[dict]) -> tuple[list[dict], list[dict]]:
    """(pick, held out): every other vehicle, or before/after noon-of-its-day for a single one,
    so waypoints are checked on buses they were not taken from."""
    vs = sorted({str(p.get("v")) for p in points}, key=lambda v: (zlib.crc32(v.encode()), v))
    if len(vs) < 2:
        ts = sorted(p["t"] for p in points)
        mid = ts[len(ts) // 2] if ts else 0
        return [p for p in points if p["t"] < mid], [p for p in points if p["t"] >= mid]
    first = set(vs[::2])
    return [p for p in points if str(p.get("v")) in first], [p for p in points if str(p.get("v")) not in first]


def seen_gaps(points: list[dict], stations: dict[int, tuple[str, float, float]]) -> tuple[int, int]:
    """(gaps seen, gaps) among stop pairs GAP_M+ apart.  The first and last two stops are left
    out: load_gps_rows drops every fix there (terminus filter)."""
    seqs = sorted(stations)
    seen: dict[int, set] = defaultdict(set)
    for p in points:
        seen[p.get("ord")].add(pass_key(p))
    gaps = [a for a, b in zip(seqs[2:-2], seqs[3:-1]) if hav(stations[a][1:], stations[b][1:]) >= GAP_M]
    return sum(len(seen[a]) >= MIN_PASS for a in gaps), len(gaps)


def nearest_on(lines: list[list[tuple[float, float]]], p: tuple[float, float]) -> tuple[float, tuple[float, float]]:
    """(metres, point) of the nearest point on any of the lines."""
    kx, ky = math.cos(math.radians(p[0])) * 111320, 110540
    best, at = math.inf, p
    for line in lines:
        for a, b in zip(line, line[1:] or line):
            ax, ay = (a[1] - p[1]) * kx, (a[0] - p[0]) * ky
            dx, dy = (b[1] - a[1]) * kx, (b[0] - a[0]) * ky
            s = dx * dx + dy * dy
            t = 0.0 if s == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / s))
            d = math.hypot(ax + t * dx, ay + t * dy)
            if d < best:
                best, at = d, (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
    return best, at


def classify(seg: set[str], points: list[dict], lines: list[list[tuple[float, float]]],
             stations: dict[int, tuple[str, float, float]], offset: float) -> tuple[str, str]:
    """Why buses leave the line here: (kind, reason).  Only lineWrong is re-matched.

    badGps        farther than FAR_M from the line (depot, bad fixes)
    stopsChanged  the stop list moved: the bus reports other stops than the table, or the
                  table's stops there are off the line → a stop refresh, not waypoints
    weak          one vehicle of several, or too few passes
    branch        other runs of the same id drive the line's own road there
    """
    if offset > FAR_M:
        return "badGps", f"{round(offset)} m off the line"
    inside = [p for p in points if cell(p["lat"], p["lon"]) in seg]
    ords = {p["ord"] for p in inside if isinstance(p.get("ord"), int)}
    nodes: dict[int, Counter] = defaultdict(Counter)
    for p in inside:
        if p.get("ord") in ords and p.get("node"):
            nodes[p["ord"]][p["node"]] += 1
    for o in sorted(nodes):
        node = nodes[o].most_common(1)[0][0]
        if stations and (o not in stations or stations[o][0] != node):
            return "stopsChanged", f"ord {o}: bus reports {node}, table {stations[o][0] if o in stations else None}"
    for o in sorted({x for o in ords for x in (o, o + 1)} & set(stations)):
        d, _ = nearest_on(lines, stations[o][1:])
        if d > STOP_OFF_LINE_M:
            return "stopsChanged", f"stop {stations[o][0]} (ord {o}) is {round(d)} m off the line"
    vehicles, off = {p.get("v") for p in inside}, {pass_key(p) for p in inside}
    if len(vehicles) < 2 and (len({p.get("v") for p in points}) > 1 or len(off) < 3):
        return "weak", f"{len(vehicles)} vehicle(s), {len(off)} pass(es)"
    # the stretch of line the buses skip: opposite the cells in the farther half of the deviation
    near = [nearest_on(lines, cell_center(c)) for c in seg]
    far_half = max(d for d, _ in near) / 2
    skipped = [q for d, q in near if d >= far_half]
    beside = [p for p in points if p.get("ord") in ords and cell(p["lat"], p["lon"]) not in seg
              and any(hav((p["lat"], p["lon"]), q) <= 100 for q in skipped)
              and nearest_on(lines, (p["lat"], p["lon"]))[0] <= ON_LINE_M]
    # where buses that do leave the line are still (or again) on it says nothing about a branch
    left = defaultdict(list)
    for p in inside:
        left[p.get("v")].append(p["t"])
    leaves = [any(abs(p["t"] - t) <= PASS_BUCKET_S for t in left.get(p.get("v"), ())) for p in beside]
    shared = [(p["lat"], p["lon"]) for p, gone in zip(beside, leaves) if gone]
    on = {pass_key(p) for p, gone in zip(beside, leaves) if not gone
          and all(hav((p["lat"], p["lon"]), q) > SHARED_M for q in shared)}
    if len(on) >= MIN_PASS and len(on) >= BRANCH_SHARE * len(off):
        return "branch", f"{len(on)} pass(es) on the line, {len(off)} off it"
    return "lineWrong", f"{len(vehicles)} vehicles, {len(off)} passes off the line, {len(on)} on it"


def cell_center(c: str) -> tuple[float, float]:
    return h3.cell_to_latlng(c)


def held_out(points: list[dict], cells: set[str], dist_to_new) -> dict:
    """Do buses the waypoints were not taken from sit on the new line where the old one was off?"""
    ds = [dist_to_new(p) for p in points if cell(p["lat"], p["lon"]) in cells]
    near = sum(d <= HELD_NEAR_M for d in ds)
    ok = None if len(ds) < HELD_MIN_POINTS else near >= HELD_NEAR_SHARE * len(ds)
    return {"n": len(ds), "near": near, "ok": ok}       # ok None = too few points to say
