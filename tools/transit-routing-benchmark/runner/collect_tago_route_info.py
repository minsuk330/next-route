#!/usr/bin/env python3
"""TAGO route info (first bus, last bus, headways) for routes added to the graph.

BusRouteInfoInqireService/getRouteInfoIem gives startvehicletime, endvehicletime
(HHMM), intervaltime and, for some routes, intervalsattime / intervalsuntime
(minutes).  add_tago_routes.py builds trips from these; the build never calls
the API, so the result is committed (config/otp-national/tago-new-routes/info.tsv).

The key is the production key (env TAGO_BUS_API, already URL-encoded; never
logged).  Calls are strictly sequential (concurrent calls get HTTP 429,
2026-12-13), with up to 2 retries per route.  --routes: TSV route_id,
city_code ('#' = comment, more columns ignored).  Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

URL = ("http://apis.data.go.kr/1613000/BusRouteInfoInqireService/getRouteInfoIem"
       "?serviceKey={key}&_type=json&cityCode={city}&routeId={rid}")
FIELDS = ["routeno", "routetp", "startnodenm", "endnodenm", "startvehicletime", "endvehicletime",
          "intervaltime", "intervalsattime", "intervalsuntime"]
HEADER = "# route_id\tcity_code\t" + "\t".join(FIELDS) + "\tfetched_at"


def parse(body: dict) -> dict | None:
    """The route's item, or None when TAGO has none."""
    b = body["response"]["body"]
    items = b.get("items") if isinstance(b.get("items"), dict) else {}
    it = (items or {}).get("item")
    if isinstance(it, list):
        it = it[0] if it else None
    return it or None


def cell(field: str, v) -> str:
    if v is None:
        return ""
    s = str(v).strip().replace("\t", " ")
    if field.endswith("vehicletime") and s.isdigit() and len(s) < 4:    # 600 → 0600, 40 → 0040 (JSON numbers lose zeros)
        s = s.zfill(4)
    return s


def row(rid: str, city: str, item: dict | None, now: str) -> str:
    return "\t".join([rid, city, *[cell(f, (item or {}).get(f)) for f in FIELDS], now])


def fetch(key: str, city: str, rid: str, retries: int = 2) -> tuple[dict | None, str | None]:
    err = None
    for k in range(retries + 1):
        try:
            with urllib.request.urlopen(URL.format(key=key, city=city, rid=rid), timeout=15) as r:
                return parse(json.load(r)), None
        except Exception as e:  # noqa: BLE001 - one failed route must not stop the run
            err = f"{type(e).__name__}:{getattr(e, 'code', '')}"
            time.sleep(1.0 + k)
    return None, err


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
    p.add_argument("--gap", type=float, default=0.2, help="seconds between calls (sequential)")
    a = p.parse_args()
    key = os.environ.get("TAGO_BUS_API")
    if not key:
        p.error("TAGO_BUS_API is not set")
    lines, empty, errors = [HEADER], [], []
    for rid, city in read_routes(a.routes):
        item, err = fetch(key, city, rid)
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if err:
            errors.append(rid)
        elif item is None:
            empty.append(rid)
        lines.append(row(rid, city, item, now))
        time.sleep(a.gap)
    a.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"routes": len(lines) - 1, "empty": len(empty), "errors": errors}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
