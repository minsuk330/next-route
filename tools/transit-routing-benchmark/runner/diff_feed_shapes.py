#!/usr/bin/env python3
"""Check that re-matching some route lines changed nothing else between two feeds.

  unlisted routes        trips, stop_times and shapes rows identical
  listed, not a target   stops and times identical, line at most --max-dev m away
                         (one pfaedle run matches all listed routes, so a longer list
                         moves the others a little: 22 m at most on 2026-12-15)
  targets (waypoints)    trips and stops identical; times may follow the new line (listed as
                         targetTimesChanged: step 2m speed and stops-mode routes time by length)
  stops.txt              identical

Rows are compared as order-free digests per route, so the 18M-row stop_times is read
once per feed without keeping it.  Exit 1 on any difference.  Stdlib only.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

from compare_tago_gps import base_id, dist, grids_of, xy

MASK = (1 << 64) - 1


def key(route_id: str) -> str:
    return base_id(route_id) or route_id


def table(z: zipfile.ZipFile, name: str):
    r = csv.reader(io.TextIOWrapper(z.open(name), encoding="utf-8-sig", newline=""))
    return next(r), r


class Feed:
    def __init__(self, path: Path, loose: set[str]):
        """``loose``: routes whose shape ids and shape_dist_traveled may differ."""
        z = self.z = zipfile.ZipFile(path)
        self.trips: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        self.times: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        self.seqs: dict[str, list[int]] = defaultdict(lambda: [0, 0])     # stop_times without the clock
        self.trip_shape, trip_route, self.shape_routes = {}, {}, defaultdict(set)
        h, rows = table(z, "trips.txt")
        ri, ti, si = h.index("route_id"), h.index("trip_id"), h.index("shape_id")
        for r in rows:
            k = key(r[ri])
            trip_route[r[ti]] = k
            self.shape_routes[r[si]].add(k)
            if k in loose:
                self.trip_shape[r[ti]] = (k, r[si])
                r[si] = ""
            self._add(self.trips[k], tuple(r))
        h, rows = table(z, "stop_times.txt")
        ti, di = h.index("trip_id"), h.index("shape_dist_traveled") if "shape_dist_traveled" in h else None
        clock = [h.index(c) for c in ("arrival_time", "departure_time", "timepoint") if c in h]   # timepoint 0 = interpolated
        for r in rows:
            k = trip_route.get(r[ti], "?")
            if di is not None and k in loose:
                r[di] = ""
            self._add(self.times[k], tuple(r))
            if k in loose:
                for c in clock:
                    r[c] = ""
                self._add(self.seqs[k], tuple(r))
        self.shapes: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        h, rows = table(z, "shapes.txt")
        si = h.index("shape_id")
        for r in rows:
            self._add(self.shapes[r[si]], tuple(r))
        h, rows = table(z, "stops.txt")
        self.stops = [0, 0]
        for r in rows:
            self._add(self.stops, tuple(zip(h, r)))

    @staticmethod
    def _add(d: list[int], row: tuple) -> None:
        d[0] += 1
        d[1] = (d[1] + hash(row)) & MASK

    def lines(self, wanted: set[str]) -> dict[str, list[tuple[float, float]]]:
        h, rows = table(self.z, "shapes.txt")
        si, la, lo, q = (h.index(c) for c in ("shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence"))
        pts = defaultdict(list)
        for r in rows:
            if r[si] in wanted:
                pts[r[si]].append((int(r[q]), float(r[la]), float(r[lo])))
        return {s: [(a, b) for _, a, b in sorted(v)] for s, v in pts.items()}


def deviation(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> float:
    """Largest distance from either line (every 10 m) to the other, capped at 300 m."""
    worst = 0.0
    for p, q in ((a, b), (b, a)):
        grid = grids_of({"x": [q]})["x"]
        for (la, lo), (lb, lp) in zip(p, p[1:]):
            x0, y0 = xy(la, lo)
            x1, y1 = xy(lb, lp)
            n = max(1, int(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** .5 / 10))
            for k in range(n + 1):
                worst = max(worst, dist(grid, (x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n)))
    return worst


def read_ids(paths: list[Path]) -> set[str]:
    return {key(l.split("\t")[0]) for p in paths for l in p.read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.startswith("#")}


def compare(old_zip: Path, new_zip: Path, listed: set[str], targets: set[str], max_dev: float) -> dict:
    loose = listed | targets
    old, new = Feed(old_zip, loose), Feed(new_zip, loose)
    out = {"stopsChanged": old.stops != new.stops, "unlistedChanged": [], "stopsOrTimesChanged": [], "lineMoved": {},
           "targetsMoved": 0, "maxListedDevM": 0.0, "targetTimesChanged": []}
    changed_shapes = {s for s in set(old.shapes) | set(new.shapes) if old.shapes.get(s) != new.shapes.get(s)}
    by_shape = {r for s in changed_shapes for r in old.shape_routes.get(s, set()) | new.shape_routes.get(s, set())}
    for r in sorted(set(old.trips) | set(new.trips)):
        same = old.trips.get(r) == new.trips.get(r) and old.times.get(r) == new.times.get(r)
        if r in targets and not same and old.trips.get(r) == new.trips.get(r) and old.seqs.get(r) == new.seqs.get(r):
            # same trips and stops, other clock: times that come from the line's length (step 2m speed, a
            # stops-mode refresh route) follow the new line; reported, not a failure
            out["targetTimesChanged"].append(r)
        elif r in loose:
            if not same:
                out["stopsOrTimesChanged"].append(r)
        elif not same or r in by_shape:
            out["unlistedChanged"].append(r)
    pairs: dict[str, set] = defaultdict(set)
    for t, (r, s) in old.trip_shape.items():
        s2 = new.trip_shape.get(t, (r, None))[1]
        if s2 is not None and (s != s2 or s in changed_shapes):
            pairs[r].add((s, s2))
    ol = old.lines({a for v in pairs.values() for a, _ in v})
    nl = new.lines({b for v in pairs.values() for _, b in v})
    for r, v in sorted(pairs.items()):
        d = max(deviation(ol.get(a, []), nl.get(b, [])) for a, b in v)
        if r in targets:
            out["targetsMoved"] += d > 1
        else:
            out["maxListedDevM"] = max(out["maxListedDevM"], round(d, 1))
            if d > max_dev:
                out["lineMoved"][r] = round(d, 1)
    out["ok"] = not (out["stopsChanged"] or out["unlistedChanged"] or out["stopsOrTimesChanged"] or out["lineMoved"])
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("old", type=Path)
    p.add_argument("new", type=Path)
    p.add_argument("--listed", type=Path, action="append", default=[], help="routes.tsv of --tago-refresh / --tago-new-routes")
    p.add_argument("--targets", type=Path, required=True, help="waypoints.tsv rows added since the old feed")
    p.add_argument("--max-dev", type=float, default=30.0)
    a = p.parse_args()
    out = compare(a.old, a.new, read_ids(a.listed), read_ids([a.targets]), a.max_dev)
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
