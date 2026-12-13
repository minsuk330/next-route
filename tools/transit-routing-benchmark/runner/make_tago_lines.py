#!/usr/bin/env python3
"""Route lines for TAGO routes from their station order, via pfaedle.

TAGO publishes station lists but no route polyline.  ``prepare`` writes a
one-trip-per-route GTFS (stations in TAGO order, waypoints dropped) for pfaedle;
``collect`` turns pfaedle's shapes into ``lines/<route_id>.line.json``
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


def read_shape_only(path: Path) -> set[str]:
    out = set()
    for l in path.read_text(encoding="utf-8").splitlines():
        c = l.split("\t")
        if l.strip() and not l.startswith("#") and len(c) > 5 and c[5].strip() == "shape_only":
            out.add(c[0])
    return out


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
    a2 = sub.add_parser("collect")
    a2.add_argument("--pfaedle-out", type=Path, required=True)
    a2.add_argument("--lines", type=Path, required=True)
    a = p.parse_args()
    if a.cmd == "prepare":
        routes = read_routes(a.source / "routes.tsv")
        stations = read_stations(a.source / "stations.tsv", set(routes))
        shape_only = read_shape_only(a.source / "routes.tsv")
        if shape_only:
            if a.feed is None:
                p.error("routes.tsv lists shape_only routes: --feed is required")
            stations.update(feed_patterns(a.feed, shape_only))
        s = prepare(routes, stations, a.out)
    else:
        s = collect(a.pfaedle_out, a.lines)
    print(json.dumps(s, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
