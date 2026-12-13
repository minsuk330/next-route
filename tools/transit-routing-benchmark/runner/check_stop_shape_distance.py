#!/usr/bin/env python3
"""Distance from each trip's stops (final stops.txt coordinates) to its shape.

OTP drops a trip's shape when a stop sits more than ~150 m from it (ShapeGeometryTooFar)
and draws straight hops.  Run after apply_gbis_routes.py --provider tago on every trip of
the listed routes (``--routes``, rewritten or not: a moved stop can push a kept trip
off its old shape) or on shapes with a prefix.  With ``--baseline`` (the step's input
feed) only trips that are over the limit now but were not before count, so problems
the old feed already had do not fail the build.  Stdlib only.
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


def base_id(route_id: str) -> str:
    b = route_id[len("BR_TAGO_"):] if route_id.startswith("BR_TAGO_") else route_id
    return b[:-2] if b.endswith(("_U", "_D")) else b


def worst_by_trip(feed: Path, routes: set[str] | None, prefix: str) -> dict[str, tuple[str, float, str]]:
    """trip id → (route id, max stop-to-shape metres, worst stop id)."""
    z = zipfile.ZipFile(feed)
    rd = lambda n: csv.DictReader(io.TextIOWrapper(z.open(n), encoding="utf-8-sig", newline=""))  # noqa: E731
    trips = {}
    for r in rd("trips.txt"):
        if (routes is not None and base_id(r["route_id"]) in routes) or (routes is None and r["shape_id"].startswith(prefix)):
            trips[r["trip_id"]] = (r["route_id"], r["shape_id"])
    want = {s for _, s in trips.values()}
    shapes = defaultdict(list)
    for r in rd("shapes.txt"):
        if r["shape_id"] in want:
            shapes[r["shape_id"]].append((int(r["shape_pt_sequence"]), float(r["shape_pt_lat"]), float(r["shape_pt_lon"])))
    st = defaultdict(list)
    for r in rd("stop_times.txt"):
        if r["trip_id"] in trips:
            st[r["trip_id"]].append((int(r["stop_sequence"]), r["stop_id"]))
    xy = {r["stop_id"]: (float(r["stop_lat"]), float(r["stop_lon"])) for r in rd("stops.txt")}
    lines = {s: Line([(la, lo) for _, la, lo in sorted(v)]) for s, v in shapes.items() if len(v) >= 2}
    out, memo = {}, {}
    for t, (rid, sid) in trips.items():
        seq = tuple(s for _, s in sorted(st[t]))
        if sid not in lines or len(seq) < 2:
            continue
        key = (sid, seq)
        if key not in memo:
            _, resid = monotone_measures(lines[sid], [_to_m(*xy[s]) for s in seq])
            k = max(range(len(resid)), key=lambda i: resid[i])
            memo[key] = (resid[k], seq[k])
        out[t] = (rid, memo[key][0], memo[key][1])
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("feed", type=Path)
    p.add_argument("--routes", type=Path, help="refresh list TSV: check every trip of these routes")
    p.add_argument("--shape-prefix", default="tago_")
    p.add_argument("--baseline", type=Path, help="input feed: only count trips newly over the limit")
    p.add_argument("--limit-m", type=float, default=150.0)
    p.add_argument("--report", type=Path)
    p.add_argument("--fail-over", action="store_true", help="exit 1 when any counted trip is over the limit")
    a = p.parse_args()
    routes = None
    if a.routes:
        routes = {l.split("\t")[0] for l in a.routes.read_text(encoding="utf-8").splitlines()
                  if l.strip() and not l.startswith("#")}
    now = worst_by_trip(a.feed, routes, a.shape_prefix)
    before = worst_by_trip(a.baseline, routes, a.shape_prefix) if a.baseline else {}
    bad = defaultdict(list)
    for t, (rid, m, stop) in now.items():
        if m > a.limit_m and not (t in before and before[t][1] > a.limit_m):
            bad[rid].append({"trip": t, "maxM": round(m), "stop": stop})
    vals = sorted(m for _, m, _ in now.values())
    out = {"trips": len(now), "over": sum(len(v) for v in bad.values()), "routesOver": len(bad),
           "alreadyOverInBaseline": sum(1 for t, v in before.items() if v[1] > a.limit_m),
           "p50": round(vals[len(vals) // 2], 1) if vals else None, "p99": round(vals[int(len(vals) * .99)], 1) if vals else None,
           "byRoute": {k: {"trips": len(v), "maxM": max(x["maxM"] for x in v), "example": v[0]} for k, v in sorted(bad.items())}}
    if a.report:
        a.report.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "byRoute"}, ensure_ascii=False))
    print(json.dumps(out["byRoute"], ensure_ascii=False)[:3000])
    return 1 if a.fail_over and out["over"] else 0


if __name__ == "__main__":
    sys.exit(main())
