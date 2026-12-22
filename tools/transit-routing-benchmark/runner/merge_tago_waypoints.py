#!/usr/bin/env python3
"""Add new GPS waypoints to a refresh directory (build_otp_graph.sh --tago-refresh).

Copies ``--refresh`` to ``--out`` and adds the routes of ``--waypoints`` (from
compare_tago_gps.py): a route the build does not know yet joins routes.tsv as shape_only
with its stations, a route step 2m adds (``--new-routes``) needs no row.  pos.jsonl.gz
becomes the GPS of waypoint routes only, old ones from the refresh directory's file and
new ones from ``--gps``: the build re-checks every waypoint route on it.  Stdlib only.
"""

from __future__ import annotations

import argparse
import gzip
import json
import shutil
import sys
from pathlib import Path


def rows(path: Path) -> list[str]:
    return [l for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def ids(lines: list[str]) -> set[str]:
    return {l.split("\t")[0] for l in lines if not l.startswith("#")}


def gps_lines(path: Path, wanted: set[str]):
    with (gzip.open if path.suffix == ".gz" else open)(path, "rt", encoding="utf-8") as f:
        for l in f:
            r = json.loads(l)
            if r.get("rid") in wanted and "err" not in r:
                yield l if l.endswith("\n") else l + "\n"


def merge(refresh: Path, waypoints: Path, gps: Path, stops: Path, new_routes: Path | None, out: Path,
          group: str | None = None) -> dict:
    if out.exists():
        raise SystemExit(f"{out} exists")
    new = rows(waypoints)
    new_ids = ids(new)
    old = rows(refresh / "waypoints.tsv") if (refresh / "waypoints.tsv").exists() else []
    old_gps = next((refresh / n for n in ("pos.jsonl", "pos.jsonl.gz") if (refresh / n).exists()), None)
    shutil.copytree(refresh, out, ignore=shutil.ignore_patterns("pos.jsonl*", "waypoints.tsv"))
    if group:
        # these routes are matched in their own pfaedle run (make_tago_lines.py --group), so the
        # lines of the routes already there come out as before
        rm = out / "rematch.tsv"
        old_rm = [l for l in rows(rm) if not l.startswith("#") and l.split("\t")[0] not in new_ids] if rm.exists() else []
        rm.write_text("\n".join(["# route_id\tgroup"] + old_rm + [f"{r}\t{group}" for r in sorted(new_ids)]) + "\n",
                      encoding="utf-8")
    kept = [l for l in old if not l.startswith("#") and l.split("\t")[0] not in new_ids]      # new GPS wins
    head = [l for l in new if l.startswith("#")]
    (out / "waypoints.tsv").write_text("\n".join(head + kept + [l for l in new if not l.startswith("#")]) + "\n", encoding="utf-8")
    known = ids(rows(refresh / "routes.tsv"))
    in_2m = ids(rows(new_routes)) if new_routes else set()
    add = new_ids - known - in_2m
    city, st = {}, []
    with open(stops, encoding="utf-8") as f:
        for l in f:
            c = l.split("\t", 2)
            if c[0] in add:
                city[c[0]] = c[1]
                st.append(l if l.endswith("\n") else l + "\n")
    if add - set(city):
        raise SystemExit(f"no stations for {sorted(add - set(city))}")
    with open(out / "routes.tsv", "a", encoding="utf-8") as f:
        f.writelines(f"{r}\t{city[r]}\t\t0\t0\tshape_only\n" for r in sorted(add))
    with open(out / "stations.tsv", "a", encoding="utf-8") as f:
        f.writelines(st)
    n = 0
    with gzip.open(out / "pos.jsonl.gz", "wt", encoding="utf-8") as f:
        for path, wanted in ((old_gps, ids(kept)), (gps, new_ids)):
            for l in gps_lines(path, wanted) if path and wanted else ():
                f.write(l)
                n += 1
    return {"waypointRoutes": len(ids(kept) | new_ids), "new": len(new_ids), "shapeOnlyAdded": len(add),
            "step2m": len(new_ids & in_2m), "gpsRows": n}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--refresh", type=Path, required=True)
    p.add_argument("--waypoints", type=Path, required=True)
    p.add_argument("--gps", type=Path, required=True)
    p.add_argument("--tago-stops", type=Path, required=True)
    p.add_argument("--new-routes", type=Path, help="config/otp-national/tago-new-routes/routes.tsv")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--group", help="match these routes in their own pfaedle run (rematch.tsv), e.g. the GPS date")
    a = p.parse_args()
    print(json.dumps(merge(a.refresh, a.waypoints, a.gps, a.tago_stops, a.new_routes, a.out, a.group)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
