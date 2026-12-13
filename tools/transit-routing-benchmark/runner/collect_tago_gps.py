#!/usr/bin/env python3
"""Collect TAGO vehicle positions for a list of routes, one call at a time.

TAGO's BusLcInfoInqireService/getRouteAcctoBusLcList returns each running bus's
raw GPS (gpslati, gpslong) and its last stop order (nodeord).  The key is the
production key (env TAGO_BUS_API, already URL-encoded; never logged): calls are
strictly sequential because 4-5 concurrent calls already get HTTP 429
(2026-12-13), and every route is polled once per ``--interval`` seconds.

Writes JSON lines (t, rid, v, lat, lon, ord, node) read by compare_tago_gps.py.
``--routes``: TSV route_id, city_code (more columns ignored, '#' = comment).
Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

URL = ("http://apis.data.go.kr/1613000/BusLcInfoInqireService/getRouteAcctoBusLcList"
       "?serviceKey={key}&_type=json&numOfRows=200&cityCode={city}&routeId={rid}")


def parse(body: dict, rid: str, t: int) -> list[dict]:
    b = body["response"]["body"]
    items = (b.get("items") or {}) if isinstance(b.get("items"), dict) else {}
    it = items.get("item") or []
    it = it if isinstance(it, list) else [it]
    return [{"t": t, "rid": rid, "v": v.get("vehicleno"), "lat": v.get("gpslati"), "lon": v.get("gpslong"),
             "ord": v.get("nodeord"), "node": v.get("nodeid")} for v in it]


def poll(key: str, city: str, rid: str, t: int) -> list[dict]:
    try:
        with urllib.request.urlopen(URL.format(key=key, city=city, rid=rid), timeout=15) as r:
            return parse(json.load(r), rid, t)
    except Exception as e:  # noqa: BLE001 - one failed call must not stop the run
        return [{"t": t, "rid": rid, "err": type(e).__name__, "code": getattr(e, "code", None)}]


def read_routes(path: Path) -> list[tuple[str, str]]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            c = line.split("\t")
            out.append((c[0], c[1]))
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--routes", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--hours", type=float, default=3.0)
    p.add_argument("--interval", type=float, default=60.0)
    p.add_argument("--gap", type=float, default=0.2, help="seconds between calls (sequential)")
    a = p.parse_args()
    key = os.environ.get("TAGO_BUS_API")
    if not key:
        p.error("TAGO_BUS_API is not set")
    routes = read_routes(a.routes)
    end = time.time() + a.hours * 3600
    calls = errors = 0
    with open(a.out, "a", encoding="utf-8") as f:
        while time.time() < end:
            t0 = time.time()
            for rid, city in routes:
                for row in poll(key, city, rid, int(t0)):
                    errors += "err" in row
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                calls += 1
                time.sleep(a.gap)
            f.flush()
            time.sleep(max(0.0, a.interval - (time.time() - t0)))
    print(json.dumps({"routes": len(routes), "calls": calls, "errors": errors}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
