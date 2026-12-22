#!/usr/bin/env python3
"""Pick the regional city routes whose lines are worth checking against vehicle GPS.

A line can leave the real road only where stops are far apart (pfaedle takes the
shortest way between them), and GPS can only show it where buses run often enough.
So: city routes (Seoul, Gyeonggi, Jeju, Incheon's old ids and the county feeds, which
group branches under one id, are left out) that TAGO still lists under the same id,
with ``--min-trips`` runs on ``--date`` and a gap of ``--min-gap`` m between stops.

Output TSV (route_id, city_code, trips, long_gaps, priority), highest trips x long gaps
first, so a run short on calls can take the head (``--limit``).  Stdlib only.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from compare_tago_gps import base_id
from detect_tago_route_changes import dist_m

EXCLUDE = ("SEB", "GGB", "JEB", "ICB", "TSB", "CNB", "MYB")


def active_services(z: zipfile.ZipFile, date: str) -> set[str]:
    rd = lambda n: csv.DictReader(io.TextIOWrapper(z.open(n), encoding="utf-8-sig", newline=""))  # noqa: E731
    day = datetime.strptime(date, "%Y%m%d").strftime("%A").lower()
    on = {r["service_id"] for r in rd("calendar.txt") if r[day] == "1" and r["start_date"] <= date <= r["end_date"]}
    if "calendar_dates.txt" in z.namelist():
        for r in rd("calendar_dates.txt"):
            if r["date"] == date:
                (on.add if r["exception_type"] == "1" else on.discard)(r["service_id"])
    return on


def city_codes(path: Path) -> dict[str, str]:
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            c = line.split("\t", 2)
            out.setdefault(c[0], c[1])
    return out


def select(feed: Path, cities: dict[str, str], date: str, min_trips: int, min_gap: float) -> list[tuple]:
    z = zipfile.ZipFile(feed)
    rd = lambda n: csv.DictReader(io.TextIOWrapper(z.open(n), encoding="utf-8-sig", newline=""))  # noqa: E731
    on = active_services(z, date)
    trips: Counter = Counter()
    rep: dict[str, str] = {}          # one trip per (route, shape) is enough to know its stops
    seen = set()
    for r in rd("trips.txt"):
        b = base_id(r["route_id"])
        if b is None or b.startswith(EXCLUDE) or b not in cities:
            continue
        trips[b] += r["service_id"] in on
        if (b, r.get("shape_id")) not in seen:
            seen.add((b, r.get("shape_id")))
            rep[r["trip_id"]] = b
    xy = {r["stop_id"]: (float(r["stop_lat"]), float(r["stop_lon"])) for r in rd("stops.txt")}
    st: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for r in rd("stop_times.txt"):
        if r["trip_id"] in rep:
            st[r["trip_id"]].append((int(r["stop_sequence"]), r["stop_id"]))
    gaps: dict[str, set] = defaultdict(set)
    for t, v in st.items():
        ids = [s for _, s in sorted(v) if s in xy]
        gaps[rep[t]].update((a, b) for a, b in zip(ids, ids[1:]) if dist_m(xy[a], xy[b]) >= min_gap)
    rows = [(b, cities[b], n, len(gaps[b]), n * len(gaps[b])) for b, n in trips.items() if n >= min_trips and gaps[b]]
    return sorted(rows, key=lambda r: (-r[4], r[0]))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--feed", type=Path, required=True)
    p.add_argument("--tago-stops", type=Path, required=True, help="regional_bus_route_stop dump (tago_route_watch.sh)")
    p.add_argument("--date", required=True, help="YYYYMMDD of the collection day")
    p.add_argument("--min-trips", type=int, default=12)
    p.add_argument("--min-gap", type=float, default=700.0)
    p.add_argument("--limit", type=int)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    rows = select(a.feed, city_codes(a.tago_stops), a.date, a.min_trips, a.min_gap)
    kept = rows[:a.limit] if a.limit else rows
    a.out.write_text("# route_id\tcity_code\ttrips\tlong_gaps\tpriority\n"
                     + "".join("\t".join(map(str, r)) + "\n" for r in kept), encoding="utf-8")
    print(json.dumps({"eligible": len(rows), "written": len(kept)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
