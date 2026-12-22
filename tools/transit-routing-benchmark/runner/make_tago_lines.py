#!/usr/bin/env python3
"""Route lines for TAGO routes from their station order, via pfaedle.

TAGO publishes station lists but no route polyline.  ``prepare`` writes a
one-trip-per-route GTFS (stations in TAGO order, waypoints dropped) for pfaedle;
With ``--waypoints`` GPS points from compare_tago_gps.py go in after the stop the
buses last passed (pfaedle input only).  ``collect`` turns pfaedle's shapes into ``lines/<route_id>.line.json``
(``{"points": [[lat, lon], ...]}``) read by apply_gbis_routes.py --provider tago.
On 2026-12-13 the same input reproduced the production pfaedle lines for 78 of
82 measured routes.  Stdlib only.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path


def read_stations(path: Path, wanted: set[str]) -> dict[str, list[tuple[str, float, float, str]]]:
    by: dict[str, list[tuple[int, str, float, float, str]]] = defaultdict(list)
    with open(path, encoding="utf-8") as f:
        for line in f:
            c = line.rstrip("\n").split("\t")
            if len(c) < 8 or c[0] not in wanted or c[4] == "t" or not c[5] or not c[6]:
                continue
            by[c[0]].append((int(c[3]), c[2], float(c[5]), float(c[6]), c[7]))
    return {k: [(s, la, lo, n) for _, s, la, lo, n in sorted(v)] for k, v in by.items()}


def read_routes(path: Path) -> list[str]:
    return [l.split("\t")[0] for l in path.read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.startswith("#")]


def feed_patterns(zip_path: Path, wanted: set[str]) -> dict[str, list[tuple[str, float, float, str]]]:
    """route id → the stop list of its longest trip in the feed (ids without BS_TAGO_).

    Shape-only routes keep the feed's stops, so their line must pass those stops,
    not TAGO's coordinates (which can sit 150 m+ away for the same stop id)."""
    import io
    import zipfile
    z = zipfile.ZipFile(zip_path)

    def rd(name):
        return csv.DictReader(io.TextIOWrapper(z.open(name), encoding="utf-8-sig", newline=""))

    route_of = {}
    for r in rd("routes.txt"):
        rid = r["route_id"]
        b = rid[len("BR_TAGO_"):] if rid.startswith("BR_TAGO_") else None
        if b and b.endswith(("_U", "_D")):
            b = b[:-2]
        if b in wanted:
            route_of[rid] = b
    trip_route = {r["trip_id"]: route_of[r["route_id"]] for r in rd("trips.txt") if r["route_id"] in route_of}
    seq: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for r in rd("stop_times.txt"):
        if r["trip_id"] in trip_route:
            seq[r["trip_id"]].append((int(r["stop_sequence"]), r["stop_id"]))
    xy = {r["stop_id"]: (float(r["stop_lat"]), float(r["stop_lon"]), r["stop_name"]) for r in rd("stops.txt")}
    best: dict[str, list[str]] = {}
    for t, v in seq.items():
        ids = [s for _, s in sorted(v)]
        if len(ids) > len(best.get(trip_route[t], [])):
            best[trip_route[t]] = ids
    return {b: [(s, *xy[s]) for s in ids if s in xy] for b, ids in best.items()}


def read_groups(path: Path) -> dict[str, str]:
    """rematch.tsv (route_id, group) → route id → group.  Missing file: every route is in "base"."""
    if not path.exists():
        return {}
    out = {}
    for l in path.read_text(encoding="utf-8").splitlines():
        c = l.split("\t")
        if l.strip() and not l.startswith("#") and len(c) > 1 and c[1].strip():
            out[c[0]] = c[1].strip()
    return out


def group_names(routes: list[str], groups: dict[str, str]) -> list[str]:
    """"base" first, then the groups that hold a route of this run, in order."""
    return ["base"] + sorted({groups[r] for r in routes if r in groups})


def pick_group(routes: list[str], shape_only: set[str], groups: dict[str, str], group: str) -> list[str]:
    """Routes one pfaedle run matches.  pfaedle's result for a trip depends on the other trips of
    the run (2026-12-22: same input, 24 other routes moved up to 300 m when 69 routes joined), so
    routes added later run apart and "base" keeps the input it had before: every route except the
    shape_only ones a group added, with no waypoints of a group (applied in main)."""
    if group == "base":
        return [r for r in routes if not (r in groups and r in shape_only)]
    return [r for r in routes if groups.get(r) == group]


def read_shape_only(path: Path) -> set[str]:
    out = set()
    for l in path.read_text(encoding="utf-8").splitlines():
        c = l.split("\t")
        if l.strip() and not l.startswith("#") and len(c) > 5 and c[5].strip() == "shape_only":
            out.add(c[0])
    return out


WAYPOINT_DETOUR_RATIO = 4.0   # stop → waypoints → next stop may be at most this × the direct
WAYPOINT_DETOUR_SLACK_M = 1500.0  # distance plus this; else the waypoints belong elsewhere
                                 # (other direction of a loop, wrong occurrence) and are dropped


def _hav(a: tuple[float, float], b: tuple[float, float]) -> float:
    import math
    t = math.pi / 180
    dl, dn = (b[0] - a[0]) * t, (b[1] - a[1]) * t
    x = math.sin(dl / 2) ** 2 + math.cos(a[0] * t) * math.cos(b[0] * t) * math.sin(dn / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(x))


def feed_stop_coords(zip_path: Path) -> dict[str, tuple[float, float]]:
    """TAGO stop id (without BS_TAGO_) → the feed's coordinates."""
    import io
    import zipfile
    z = zipfile.ZipFile(zip_path)
    out = {}
    with z.open("stops.txt") as f:
        for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig", newline="")):
            sid = r["stop_id"]
            if sid.startswith("BS_TAGO_"):
                out[sid[len("BS_TAGO_"):]] = (float(r["stop_lat"]), float(r["stop_lon"]))
    return out


def use_feed_coords(stations: dict, coords: dict[str, tuple[float, float]]) -> int:
    """Stops the feed already has keep its coordinates (add_tago_routes.py does not move them), so
    the match must run through those, not TAGO's (150 m+ apart for some ids, 2026-12-14)."""
    n = 0
    for rid, st in stations.items():
        for i, (sid, la, lo, name) in enumerate(st):
            key = sid[len("BS_TAGO_"):] if sid.startswith("BS_TAGO_") else sid
            if key in coords and coords[key] != (la, lo):
                n += _hav(coords[key], (la, lo)) > 5
                st[i] = (sid, coords[key][0], coords[key][1], name)
    return n


def read_waypoints(path: Path) -> dict[tuple[str, str, int], list[tuple[int, float, float]]]:
    """(route, after_stop, after_ord) → [(k, lat, lon)] from compare_tago_gps.py --waypoints-out."""
    out: dict[tuple[str, str, int], list[tuple[int, float, float]]] = defaultdict(list)
    for l in path.read_text(encoding="utf-8").splitlines():
        if not l.strip() or l.startswith("#"):
            continue
        c = l.split("\t")
        out[(c[0], c[1], int(c[2]))].append((int(c[3]), float(c[4]), float(c[5])))
    return {k: sorted(v) for k, v in out.items()}


def insert_waypoints(stations: dict, waypoints: dict) -> dict:
    """Put GPS waypoints into the pfaedle input after the stop the buses last passed, so the
    match follows the road they drive where stops are too far apart to pin it (Busan 122,
    2026-12-14: 2 km between stops, pfaedle took the shorter parallel road).  They exist only
    in the pfaedle input; collect keeps the line, the feed keeps its stops."""
    norm = lambda s: s[len("BS_TAGO_"):] if s.startswith("BS_TAGO_") else s  # noqa: E731
    rep = {"waypointRoutes": 0, "waypointsInserted": 0, "waypointMissing": 0, "waypointDetour": 0}
    by_route: dict[str, list] = defaultdict(list)
    for (rid, after, ordv), pts in waypoints.items():
        by_route[rid].append((after, ordv, pts))
    for rid, groups in sorted(by_route.items()):
        st = stations.get(rid)
        if not st:
            rep["waypointMissing"] += sum(len(g[2]) for g in groups)
            continue
        inserts = []
        for after, ordv, pts in groups:
            idx = [i for i, s in enumerate(st) if norm(s[0]) == after and i + 1 < len(st)]
            if not idx:
                rep["waypointMissing"] += len(pts)
                continue
            i = min(idx, key=lambda j: (abs(j - (ordv - 1)), j))
            a, b = (st[i][1], st[i][2]), (st[i + 1][1], st[i + 1][2])
            path = [a] + [(la, lo) for _, la, lo in pts] + [b]
            length = sum(_hav(p, q) for p, q in zip(path, path[1:]))
            if length > _hav(a, b) * WAYPOINT_DETOUR_RATIO + WAYPOINT_DETOUR_SLACK_M:
                rep["waypointDetour"] += len(pts)
                continue
            inserts.append((i, [(f"WP_{rid}_{ordv}_{k}", la, lo, "(경유점)") for k, la, lo in pts]))
        for i, wps in sorted(inserts, key=lambda x: -x[0]):
            st[i + 1:i + 1] = wps
            rep["waypointsInserted"] += len(wps)
        rep["waypointRoutes"] += bool(inserts)
    return rep


def prepare(routes: list[str], stations: dict, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)

    def w(name, header, rows):
        with open(out / name, "w", newline="", encoding="utf-8") as f:
            wr = csv.writer(f, lineterminator="\n")
            wr.writerow(header)
            wr.writerows(rows)

    w("agency.txt", ["agency_id", "agency_name", "agency_url", "agency_timezone"],
      [["TAGO", "TAGO", "https://www.tago.go.kr", "Asia/Seoul"]])
    w("calendar.txt", ["service_id", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
                       "sunday", "start_date", "end_date"], [["S", 1, 1, 1, 1, 1, 1, 1, "20260101", "20271231"]])
    done = [r for r in routes if len(stations.get(r, [])) >= 2]
    w("routes.txt", ["route_id", "agency_id", "route_short_name", "route_type"], [[r, "TAGO", r, 3] for r in done])
    w("trips.txt", ["route_id", "service_id", "trip_id"], [[r, "S", r] for r in done])
    stops, st = {}, []
    for r in done:
        for k, (sid, la, lo, name) in enumerate(stations[r]):
            stops.setdefault(sid, [sid, name, f"{la:.6f}", f"{lo:.6f}"])
            t = f"{6 + k // 60:02d}:{k % 60:02d}:00"
            st.append([r, t, t, sid, k + 1])
    w("stops.txt", ["stop_id", "stop_name", "stop_lat", "stop_lon"], list(stops.values()))
    w("stop_times.txt", ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"], st)
    return {"routes": len(done), "missing": [r for r in routes if r not in done]}


def collect(pf_out: Path, lines: Path) -> dict:
    lines.mkdir(parents=True, exist_ok=True)
    with open(pf_out / "trips.txt", encoding="utf-8") as f:
        trip_shape = {r["trip_id"]: r["shape_id"] for r in csv.DictReader(f)}
    pts: dict[str, list[tuple[int, float, float]]] = defaultdict(list)
    with open(pf_out / "shapes.txt", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            pts[r["shape_id"]].append((int(r["shape_pt_sequence"]), float(r["shape_pt_lat"]), float(r["shape_pt_lon"])))
    n = 0
    for trip, shape in trip_shape.items():
        p = [[la, lo] for _, la, lo in sorted(pts.get(shape, []))]
        if len(p) >= 2:
            (lines / f"{trip}.line.json").write_text(json.dumps({"points": p}))
            n += 1
    return {"lines": n, "trips": len(trip_shape)}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    a1 = sub.add_parser("prepare")
    a1.add_argument("--source", type=Path, required=True, help="refresh dir with routes.tsv and stations.tsv")
    a1.add_argument("--out", type=Path, required=True)
    a1.add_argument("--feed", type=Path, help="GTFS zip: shape_only routes take its stops instead of TAGO's")
    a1.add_argument("--waypoints", type=Path, help="compare_tago_gps.py --waypoints-out TSV: GPS points the match must pass")
    a1.add_argument("--feed-coords", type=Path, help="GTFS zip: stops it already has use its coordinates (add_tago_routes.py)")
    a1.add_argument("--group", help="with rematch.tsv in --source: only this match group (base, or a group name)")
    a3 = sub.add_parser("groups", help="print the match groups of --source, base first")
    a3.add_argument("--source", type=Path, required=True)
    a2 = sub.add_parser("collect")
    a2.add_argument("--pfaedle-out", type=Path, required=True)
    a2.add_argument("--lines", type=Path, required=True)
    a = p.parse_args()
    if a.cmd == "groups":
        print("\n".join(group_names(read_routes(a.source / "routes.tsv"), read_groups(a.source / "rematch.tsv"))))
        return 0
    if a.cmd == "prepare":
        routes = read_routes(a.source / "routes.tsv")
        groups = read_groups(a.source / "rematch.tsv")
        if a.group:
            routes = pick_group(routes, read_shape_only(a.source / "routes.tsv"), groups, a.group)
        stations = read_stations(a.source / "stations.tsv", set(routes))
        shape_only = read_shape_only(a.source / "routes.tsv")
        if shape_only:
            if a.feed is None:
                p.error("routes.tsv lists shape_only routes: --feed is required")
            stations.update(feed_patterns(a.feed, shape_only))
        moved = use_feed_coords(stations, feed_stop_coords(a.feed_coords)) if a.feed_coords else None
        wrep = None
        if a.waypoints:
            # a group with its own roads (group-osm.tsv) re-matches routes that base keeps as they were,
            # waypoints included; other groups take their routes' waypoints out of base
            reroad = set(read_groups(a.source / "group-osm.tsv"))
            in_base = lambda r: r not in groups or groups[r] in reroad  # noqa: E731
            wps = {k: v for k, v in read_waypoints(a.waypoints).items() if k[0] in set(routes)
                   and (not a.group or (in_base(k[0]) if a.group == "base" else groups.get(k[0]) == a.group))}
            wrep = insert_waypoints(stations, wps)
        s = prepare(routes, stations, a.out)
        if wrep is not None:
            s.update(wrep)
        if moved is not None:
            s["feedCoordStops"] = moved
    else:
        s = collect(a.pfaedle_out, a.lines)
    print(json.dumps(s, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
