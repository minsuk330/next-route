#!/usr/bin/env python3
"""Distance from each trip's stops (final stops.txt coordinates) to its shape, for shapes with a prefix.

OTP drops a trip's shape when a stop sits more than ~150 m from it (ShapeGeometryTooFar)
and draws straight hops.  Run on a feed after apply_gbis_routes.py to list such trips
before a graph build.  Stdlib only.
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_gbis_routes import Line, monotone_measures, _to_m  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("feed", type=Path)
    p.add_argument("--shape-prefix", default="tago_")
    p.add_argument("--limit-m", type=float, default=150.0)
    p.add_argument("--report", type=Path)
    p.add_argument("--fail-over", action="store_true", help="exit 1 when any trip is over the limit")
    a = p.parse_args()
    z = zipfile.ZipFile(a.feed)
    rd = lambda n: csv.DictReader(io.TextIOWrapper(z.open(n), encoding="utf-8-sig", newline=""))  # noqa: E731
    trips = {r["trip_id"]: (r["route_id"], r["shape_id"]) for r in rd("trips.txt") if r["shape_id"].startswith(a.shape_prefix)}
    shapes = defaultdict(list)
    for r in rd("shapes.txt"):
        if r["shape_id"].startswith(a.shape_prefix):
            shapes[r["shape_id"]].append((int(r["shape_pt_sequence"]), float(r["shape_pt_lat"]), float(r["shape_pt_lon"])))
    st = defaultdict(list)
    for r in rd("stop_times.txt"):
        if r["trip_id"] in trips:
            st[r["trip_id"]].append((int(r["stop_sequence"]), r["stop_id"]))
    xy = {r["stop_id"]: (float(r["stop_lat"]), float(r["stop_lon"])) for r in rd("stops.txt")}
    lines = {s: Line([(la, lo) for _, la, lo in sorted(v)]) for s, v in shapes.items()}
    bad = defaultdict(list)
    worst = []
    for t, (rid, sid) in trips.items():
        pts = [_to_m(*xy[s]) for _, s in sorted(st[t])]
        _, resid = monotone_measures(lines[sid], pts)
        m = max(resid)
        worst.append(m)
        if m > a.limit_m:
            k = max(range(len(resid)), key=lambda i: resid[i])
            bad[rid].append({"trip": t, "maxM": round(m), "stop": sorted(st[t])[k][1]})
    worst.sort()
    out = {"trips": len(trips), "over": sum(len(v) for v in bad.values()), "routesOver": len(bad),
           "p50": round(worst[len(worst) // 2], 1) if worst else None, "p99": round(worst[int(len(worst) * .99)], 1) if worst else None,
           "byRoute": {k: {"trips": len(v), "maxM": max(x["maxM"] for x in v), "example": v[0]} for k, v in sorted(bad.items())}}
    if a.report:
        a.report.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "byRoute"}, ensure_ascii=False))
    print(json.dumps(out["byRoute"], ensure_ascii=False)[:3000])
    return 1 if a.fail_over and out["over"] else 0


if __name__ == "__main__":
    sys.exit(main())
