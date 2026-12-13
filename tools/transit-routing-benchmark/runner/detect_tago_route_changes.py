#!/usr/bin/env python3
"""Find TAGO regional bus routes whose stops moved since the feed was built.

The national feed carries 2025-03 KTDB stop lists.  The production table
``regional_bus_route_stop`` (provider TAGO) is refreshed from TAGO's route
station API.  A route is flagged when at least ``--min-far-new`` of its current
TAGO stops are more than ``FAR_M`` from every stop of the feed's route (stop ids
are not compared: some regions renumbered their stops).  Measured 2026-12-13 on
83 routes with vehicle GPS: the 5 routes whose buses really run elsewhere had
13-34 such stops, the 59 routes matching GPS had at most 5.

``--tago-stops``: TSV dump of the table (route_id, city_code, stop_id, seq,
waypoint t/f, lat, lon, stop_name, up_down, turn t/f, route_no).
Writes a JSON report (every comparable route) and the refresh list TSV
(route_id, city_code, name, farNew, farGone, reason=stops).  Stdlib only.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

FAR_M = 100.0
CELL_DEG = (1 / 500, 1 / 400)   # ~220 m x ~220 m in Korea


def dist_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot((a[0] - b[0]) * 110540, (a[1] - b[1]) * 111320 * math.cos(math.radians(a[0])))


class Near:
    """Nearest-point distance (capped) over a grid of points."""

    def __init__(self, pts: list[tuple[float, float]]):
        self.cell: dict[tuple[int, int], list[tuple[float, float]]] = defaultdict(list)
        for p in pts:
            self.cell[self._key(p)].append(p)

    @staticmethod
    def _key(p):
        return int(p[0] / CELL_DEG[0]), int(p[1] / CELL_DEG[1])

    def dist(self, p, cap: float = 1e9) -> float:
        kx, ky = self._key(p)
        best = cap
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for q in self.cell.get((kx + dx, ky + dy), ()):
                    best = min(best, dist_m(p, q))
        return best


def load_tago(path: Path) -> dict[str, dict]:
    routes: dict[str, dict] = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            c = line.rstrip("\n").split("\t")
            if len(c) < 8 or c[4] == "t" or not c[5] or not c[6]:
                continue
            r = routes.setdefault(c[0], {"city": c[1], "name": c[10] if len(c) > 10 else "", "stops": []})
            r["stops"].append((int(c[3]), c[2], float(c[5]), float(c[6]), c[7]))
    for r in routes.values():
        r["stops"].sort()
    return routes


def load_feed(zip_path: Path) -> dict[str, dict]:
    """route id (without BR_TAGO_ and _U/_D) → name and stop coordinates of all its trips."""
    z = zipfile.ZipFile(zip_path)

    def rd(name):
        return csv.DictReader(io.TextIOWrapper(z.open(name), encoding="utf-8-sig", newline=""))

    base = {}
    names = {}
    for r in rd("routes.txt"):
        rid = r["route_id"]
        if not rid.startswith("BR_TAGO_"):
            continue
        b = rid[len("BR_TAGO_"):]
        if b.endswith(("_U", "_D")):
            b = b[:-2]
        base[rid] = b
        names[b] = r.get("route_short_name", "")
    trip_route = {r["trip_id"]: base[r["route_id"]] for r in rd("trips.txt") if r["route_id"] in base}
    stops_of: dict[str, set[str]] = defaultdict(set)
    for r in rd("stop_times.txt"):
        b = trip_route.get(r["trip_id"])
        if b:
            stops_of[b].add(r["stop_id"])
    xy = {r["stop_id"]: (float(r["stop_lat"]), float(r["stop_lon"]), r["stop_name"]) for r in rd("stops.txt")}
    return {b: {"name": names.get(b, ""), "stops": [xy[s] for s in sorted(ss) if s in xy]} for b, ss in stops_of.items()}


def compare(tago: dict[str, dict], feed: dict[str, dict]) -> list[dict]:
    out = []
    for rid, g in feed.items():
        t = tago.get(rid)
        if t is None or not g["stops"]:
            continue
        gn = Near([(a, b) for a, b, _ in g["stops"]])
        tn = Near([(a, b) for _, _, a, b, _ in t["stops"]])
        far_new = [s for s in t["stops"] if gn.dist((s[2], s[3]), FAR_M + 1) > FAR_M]
        far_gone = [s for s in g["stops"] if tn.dist((s[0], s[1]), FAR_M + 1) > FAR_M]
        out.append({"rid": rid, "name": t["name"] or g["name"], "city": t["city"], "tagoN": len(t["stops"]),
                    "gtfsN": len(g["stops"]), "farNew": len(far_new), "farGone": len(far_gone),
                    "farNewNames": [s[4] for s in far_new][:6], "farGoneNames": [s[2] for s in far_gone][:6]})
    return out


def flag(rows: list[dict], min_far_new: int, exclude: tuple[str, ...]) -> list[dict]:
    """Routes to refresh: at least min_far_new far stops, county feeds excluded."""
    return sorted((r for r in rows if r["farNew"] >= min_far_new and not r["rid"].startswith(exclude)),
                  key=lambda r: r["rid"])


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tago-stops", type=Path, required=True)
    p.add_argument("--feed", type=Path, required=True)
    p.add_argument("--min-far-new", type=int, default=10)
    p.add_argument("--exclude-prefix", default="TSB,CNB,MYB",
                   help="county-level feeds whose TAGO lists group branches under one id")
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--list-out", type=Path, required=True)
    a = p.parse_args()
    rows = compare(load_tago(a.tago_stops), load_feed(a.feed))
    excl = tuple(x for x in a.exclude_prefix.split(",") if x)
    flagged = flag(rows, a.min_far_new, excl)
    a.report.write_text(json.dumps({"compared": len(rows), "flagged": len(flagged),
                                    "flaggedExcluded": sum(1 for r in rows if r["farNew"] >= a.min_far_new
                                                           and r["rid"].startswith(excl)),
                                    "rows": rows}, ensure_ascii=False))
    with open(a.list_out, "w", encoding="utf-8") as f:
        f.write("# route_id\tcity_code\tname\tfarNew\tfarGone\treason\n")
        for r in flagged:
            f.write(f"{r['rid']}\t{r['city']}\t{r['name']}\t{r['farNew']}\t{r['farGone']}\tstops\n")
    print(json.dumps({"compared": len(rows), "flagged": len(flagged)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
