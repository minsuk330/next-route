#!/usr/bin/env python3
"""운영 API 로 50 OD 를 묻고 첫, 마지막 도보와 총시간을 적는다(검색 좌표 보정 배포 전후 비교).

    python3 tools/search-point-snap/measure_ods.py --out after.json [--baseline before.json] [--departure 2026-12-15T09:00:00+09:00]

- startName, endName 은 보내지 않는다(2026-12-08 측정과 같은 조건. 역 이름을 보내면 기존 역 스냅이 먼저 먹어 C 효과가 안 보인다).
- 합성 헤더 X-Nextroute-Synthetic: 1 (사용 통계에서 빠진다).
- 돌아 걷기 판정: 도보 > 직선 x 2 + 150m (12-08 측정과 같은 기준).
- --baseline 을 주면 1위 총시간이 2분 넘게 나빠진 OD 를 따로 적는다(합격 기준 10).
"""
import argparse
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request

API = "https://api.jettae.site/api/route/search"
HERE = os.path.dirname(os.path.abspath(__file__))


def meters(lat1, lon1, lat2, lon2):
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    return 6371000 * math.hypot(d_lat, d_lon)


def search(olat, olon, dlat, dlon, departure):
    q = urllib.parse.urlencode({"startX": olon, "startY": olat, "endX": dlon, "endY": dlat, "departureAt": departure})
    req = urllib.request.Request(API + "?" + q, headers={"X-Nextroute-Synthetic": "1", "User-Agent": "route-compare"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)


def summarize(body):
    paths = body.get("paths") or []
    if not paths:
        return None
    p = paths[0]
    subs = p.get("subPaths") or []
    first = subs[0] if subs and subs[0].get("trafficType") == 3 else None
    last = subs[-1] if subs and subs[-1].get("trafficType") == 3 else None
    return {
        "total": p["info"]["totalTime"],
        "firstWalk": round(first.get("distance") or 0) if first else 0,
        "lastWalk": round(last.get("distance") or 0) if last else 0,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--baseline")
    ap.add_argument("--departure", default=time.strftime("%Y-%m-%dT09:00:00+09:00", time.localtime(time.time() + 86400)))
    args = ap.parse_args()

    rows = []
    with open(os.path.join(HERE, "ods_div.tsv"), encoding="utf-8") as f:
        for line in f:
            cols = line.rstrip("\n").split("\t")
            if len(cols) < 5:
                continue
            name, olat, olon, dlat, dlon = cols[0], *map(float, cols[1:5])
            try:
                s = summarize(search(olat, olon, dlat, dlon, args.departure))
            except Exception as e:  # noqa: BLE001 - 측정 도구, 실패는 표에 남긴다
                s = {"error": str(e)}
            rows.append({"name": name, "o": [olat, olon], "d": [dlat, dlon], **(s or {"error": "no paths"})})
            r = rows[-1]
            print(f"{name}\t{r.get('total', '-')}\t{r.get('firstWalk', '-')}\t{r.get('lastWalk', '-')}\t{r.get('error', '')}")
            time.sleep(0.5)

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump({"departure": args.departure, "rows": rows}, f, ensure_ascii=False, indent=1)

    if args.baseline:
        with open(args.baseline, encoding="utf-8") as f:
            base = {r["name"]: r for r in json.load(f)["rows"]}
        worse = [(r["name"], base[r["name"]]["total"], r["total"]) for r in rows
                 if "total" in r and "total" in base.get(r["name"], {}) and r["total"] - base[r["name"]]["total"] > 2]
        print(f"\n2분 넘게 나빠진 OD: {len(worse)}")
        for w in worse:
            print(f"  {w[0]}: {w[1]} -> {w[2]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
