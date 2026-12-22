#!/usr/bin/env python3
"""Collect TAGO vehicle positions for a list of routes, one call at a time.

TAGO's BusLcInfoInqireService/getRouteAcctoBusLcList returns each running bus's
raw GPS (gpslati, gpslong) and its last stop order (nodeord).  The key is the
production key (env TAGO_BUS_API, already URL-encoded; never logged): calls are
strictly sequential because 4-5 concurrent calls already get HTTP 429
(2026-12-13), and every route is polled once per ``--interval`` seconds.

Writes JSON lines (t, rid, v, lat, lon, ord, node) read by compare_tago_gps.py.
``--routes``: TSV route_id, city_code (more columns ignored, '#' = comment).
``--rate``: instead of the per-interval loop, send calls evenly spaced at this many per
second over all routes, round robin, at most ``--workers`` in flight (a late answer delays
the next call, never bunches them).  On HTTP 429 everything pauses and the rate drops; rows
get the call's own time (t) and the round number (c).  Progress in ``<out>.state.json``,
so a restarted run keeps counting toward ``--max-calls``.
Stdlib only.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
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


PAUSE_429_S = 60.0       # everything waits this long after a 429...
RATE_DROP = 0.75         # ...and goes on at this share of the rate
MAX_429_IN_A_ROW = 5     # then give up: the app uses the same key
HOST = "apis.data.go.kr"


class Caller:
    """One keep-alive connection per thread; returns (rows, seconds, http status or None)."""

    def __init__(self, key: str, timeout: float = 15.0):
        self.key, self.timeout, self.local = key, timeout, threading.local()

    def __call__(self, city: str, rid: str, c: int) -> tuple[list[dict], float, int | None]:
        t, t0, status = int(time.time()), time.monotonic(), None
        try:
            conn = getattr(self.local, "conn", None)
            if conn is None:
                conn = self.local.conn = http.client.HTTPConnection(HOST, timeout=self.timeout)
            conn.request("GET", URL.format(key=self.key, city=city, rid=rid).split(HOST, 1)[1])
            r = conn.getresponse()
            status, raw = r.status, r.read()
            if status != 200:
                raise ValueError(f"http {status}")
            try:
                rows = parse(json.loads(raw), rid, t)
            except Exception as e:  # noqa: BLE001 - unexpected body: keep its start, never the key
                head = raw[:400].decode("utf-8", "replace").replace(self.key, "KEY")[:120]
                rows = [{"t": t, "rid": rid, "err": type(e).__name__, "code": status, "body": head}]
        except Exception as e:  # noqa: BLE001 - one failed call must not stop the run
            conn = getattr(self.local, "conn", None)
            if conn is not None:
                conn.close()
            self.local.conn = None
            rows = [{"t": t, "rid": rid, "err": type(e).__name__, "code": status}]
        return [{**row, "c": c} for row in rows], time.monotonic() - t0, status


def run_paced(routes, call, f, rate: float, workers: int, max_calls: int, end: float, calls: int = 0,
              save=lambda calls: None, now=time.time, sleep=time.sleep) -> dict:
    """Round-robin over routes, one call every 1/rate s, at most ``workers`` in flight."""
    lock, slots = threading.Lock(), threading.Semaphore(workers)
    st = {"errors": 0, "http429": 0, "row429": 0, "pause": 0.0, "rate": rate, "lat": []}
    start, first = now(), calls

    def one(city, rid, c):
        try:
            rows, secs, status = call(city, rid, c)
            with lock:
                st["lat"].append(secs)
                st["errors"] += any("err" in r for r in rows)
                if status == 429:
                    st["http429"] += 1
                    st["row429"] += 1
                    if now() >= st["pause"]:          # calls already in flight do not cut it twice
                        st["pause"] = now() + PAUSE_429_S
                        st["rate"] *= RATE_DROP
                elif status == 200:
                    st["row429"] = 0
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
        finally:
            slots.release()

    nxt, c, stop = now(), 0, None
    with ThreadPoolExecutor(workers) as ex:
        while routes and stop is None:
            for rid, city in routes:
                slots.acquire()
                with lock:
                    pause, r429, cur = st["pause"], st["row429"], st["rate"]
                if r429 >= MAX_429_IN_A_ROW:
                    stop = "429"
                elif calls >= max_calls:
                    stop = "max-calls"
                at = max(nxt, pause)
                if stop is None and max(at, now()) >= end:
                    stop = "end"
                if stop:
                    slots.release()
                    break
                if at > now():
                    sleep(at - now())
                nxt = max(at, now()) + 1.0 / cur      # from the real send time: no catch-up burst
                calls += 1
                ex.submit(one, city, rid, c)
            c += 1
            with lock:
                f.flush()
            save(calls)
    f.flush()
    save(calls)
    lat = sorted(st["lat"])
    q = lambda x: round(lat[min(len(lat) - 1, int(len(lat) * x))], 2) if lat else None  # noqa: E731
    secs = max(1e-9, now() - start)
    return {"routes": len(routes), "calls": calls, "errors": st["errors"], "http429": st["http429"], "rounds": c,
            "stop": stop, "callsPerS": round((calls - first) / secs, 2), "endRate": round(st["rate"], 2),
            "latP50": q(.5), "latP90": q(.9), "latMax": q(1)}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--routes", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--hours", type=float, default=3.0)
    p.add_argument("--interval", type=float, default=60.0)
    p.add_argument("--gap", type=float, default=0.2, help="seconds between calls (sequential)")
    p.add_argument("--rate", type=float, help="calls per second over all routes, evenly spaced (replaces --interval/--gap)")
    p.add_argument("--workers", type=int, default=1, help="with --rate: calls in flight at most")
    p.add_argument("--max-calls", type=int, default=450_000, help="with --rate: stop after this many (restarts included)")
    p.add_argument("--until", help="with --rate: stop at this local time, YYYY-MM-DDTHH:MM (replaces --hours)")
    a = p.parse_args()
    if a.rate is not None and a.rate <= 0:
        p.error("--rate must be positive")
    key = os.environ.get("TAGO_BUS_API")
    if not key:
        p.error("TAGO_BUS_API is not set")
    routes = read_routes(a.routes)
    end = time.time() + a.hours * 3600
    if a.rate is not None:
        if a.until:
            end = datetime.fromisoformat(a.until).timestamp()
        state = a.out.with_name(a.out.name + ".state.json")
        done = json.loads(state.read_text())["calls"] if state.exists() else 0
        with open(a.out, "a", encoding="utf-8") as f:
            s = run_paced(routes, Caller(key), f, a.rate, a.workers, a.max_calls, end, done,
                          save=lambda n: state.write_text(json.dumps({"calls": n})))
        print(json.dumps(s))
        return 4 if s["stop"] == "429" else 0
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
