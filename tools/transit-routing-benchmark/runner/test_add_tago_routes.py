"""add_tago_routes.py (build step 2m) and make_tago_lines --feed-coords.  Stdlib only."""

from __future__ import annotations

import csv
import io
import json
import sys
import tempfile
import unittest
import zipfile
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import add_tago_routes as at  # noqa: E402
import make_tago_lines as mt  # noqa: E402

LAT, LON = 35.15, 126.85
DLON_PER_M = 1 / 91_000          # about 1 m of longitude at 35°N


def pt(m: float) -> tuple[float, float]:
    return LAT, LON + m * DLON_PER_M


def info(st="0600", et="2200", iv="30", sa="", su="") -> dict:
    return {"routeno": "", "routetp": "", "startnodenm": "", "endnodenm": "", "startvehicletime": st,
            "endvehicletime": et, "intervaltime": iv, "intervalsattime": sa, "intervalsuntime": su}


class ScheduleTest(unittest.TestCase):
    def test_headway(self):
        s, why = at.schedule(info(iv="90"), "10-1")
        self.assertIsNone(why)
        self.assertEqual(s[0][0], "B1")
        self.assertEqual(s[0][2][:2], [6 * 3600, 7 * 3600 + 1800])
        self.assertEqual(s[0][2][-1], 22 * 3600)                   # 21:00 then the 22:00 last bus off the grid

    def test_last_bus_after_midnight_wraps(self):
        s, _ = at.schedule(info(st="2300", et="0030", iv="30"), "x")
        self.assertEqual(s[0][2], [23 * 3600, 23 * 3600 + 1800, 24 * 3600, 24 * 3600 + 1800])

    def test_no_headway_first_and_last_bus(self):
        self.assertEqual(at.schedule(info(st="0630", et="1945", iv=""), "나주600")[0][0][2], [6 * 3600 + 1800, 19 * 3600 + 2700])
        self.assertEqual(at.schedule(info(st="0555", et="0555", iv="0"), "559")[0][0][2], [5 * 3600 + 3300])

    def test_last_bus_kept_off_grid(self):
        deps = at.schedule(info(st="0500", et="2250", iv="40"), "1115")[0][0][2]
        self.assertEqual(deps[-2:], [22 * 3600 + 1200, 22 * 3600 + 3000])
        self.assertEqual(at.schedule(info(st="0600", et="0700", iv="30"), "x")[0][0][2], [21600, 23400, 25200])

    def test_too_many_trips_is_bad_headway(self):
        self.assertEqual(at.schedule(info(st="0000", et="2359", iv="1"), "x"), (None, "badHeadway"))

    def test_no_times_is_no_info(self):
        self.assertEqual(at.schedule(info(st="", et=""), "x"), (None, "noInfo"))
        self.assertEqual(at.schedule(None, "x"), (None, "noInfo"))

    def test_weekend_headways_split_services(self):
        s, _ = at.schedule(info(iv="20", sa="30"), "x")
        self.assertEqual([(a, b) for a, b, _ in s], [("M_WD", "WD"), ("M_SA", "SA"), ("M_HO", "HO")])
        self.assertEqual(len(s[2][2]), len(s[1][2]))          # holiday falls back to Saturday

    def test_commuter_name_weekday_only(self):
        s, _ = at.schedule(info(iv="20", sa="30"), "1001(출근)")
        self.assertEqual([a for a, _, _ in s], ["M_WD"])

    def test_speed_clamp(self):
        self.assertEqual(at.clamp_speed(60 / 3.6), (30 / 3.6, True))
        self.assertEqual(at.clamp_speed(5 / 3.6), (12 / 3.6, True))
        self.assertEqual(at.clamp_speed(20 / 3.6), (20 / 3.6, False))

    def test_trip_speed_removes_dwell(self):
        # 3000 m, 4 stops, 600 s moving + 3 x 10 s dwell -> 5 m/s, and offsets give the old total back
        v = at.trip_speed(3000, 630, 4)
        self.assertAlmostEqual(v, 5.0)
        self.assertEqual(at.offsets([0, 1000, 2000, 3000], v)[-1], 630)


def _zip(path: Path, tables: dict[str, list[list]]):
    with zipfile.ZipFile(path, "w") as z:
        for name, rows in tables.items():
            buf = io.StringIO()
            csv.writer(buf, lineterminator="\n").writerows(rows)
            z.writestr(name, buf.getvalue())


def _read(path: Path, name: str) -> list[dict]:
    with zipfile.ZipFile(path) as z:
        return list(csv.DictReader(io.TextIOWrapper(z.open(name), encoding="utf-8-sig")))


ST_HDR = ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence", "stop_headsign",
          "pickup_type", "drop_off_type", "shape_dist_traveled", "timepoint"]


def _old_trips(route: str, stops: list[str], n: int, run_s: int, prefix: str = ""):
    """n trips over stops 0..3000 m, run_s seconds end to end."""
    trips, st = [], []
    for k in range(1, n + 1):
        tid = f"{route}_{prefix}Ord{k:03d}"
        trips.append([route, "B1", tid, f"shp_{route}"])
        dep = 6 * 3600 + k * 600
        for i, s in enumerate(stops):
            t = dep + round(run_s * i / (len(stops) - 1))
            hh = f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}"
            st.append([tid, hh, hh, s, i + 1, "", 0, 0, f"{1000 * i:.1f}", 0])
    return trips, st


class RunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        share = mock.patch.object(at, "MAX_FAIL_SHARE", 0.5)       # 1 far route of 4 is fine here
        share.start()
        self.addCleanup(share.stop)
        src = self.tmp / "src"
        lines = self.tmp / "lines"
        src.mkdir()
        lines.mkdir()
        self.src, self.lines = src, lines
        s = [f"BS_TAGO_KJBS{i}" for i in range(4)]
        u = [f"BS_TAGO_USBS{i}" for i in range(4)]
        stops = [["stop_id", "stop_name", "stop_lat", "stop_lon", "location_type", "wheelchair_boarding"]]
        for i in range(4):
            la, lo = pt(1000 * i)
            stops.append([s[i], f"s{i}", f"{la:.6f}", f"{lo:.6f}", "0", "0"])
            stops.append([u[i], f"u{i}", f"{la + 0.1:.6f}", f"{lo:.6f}", "0", "0"])
        stops.append(["BS_TAGO_CWBS0", "c0", "35.3", "126.9", "0", "0"])
        kt, kst = _old_trips("BR_TAGO_KJB100", s, 2, 900)
        ut, ust = _old_trips("BR_TAGO_USB9", u, 4, 225)            # 3000 m in 225 s incl dwell: 60+ km/h
        at_, ast = _old_trips("BR_TAGO_ADB1", u, 1, 900)
        ct, cst = _old_trips("BR_TAGO_CWB1", u, 1, 900)
        self.feed = self.tmp / "in.gtfs.zip"
        shapes = [["shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence", "shape_dist_traveled"]]
        for r in ("BR_TAGO_KJB100", "BR_TAGO_USB9", "BR_TAGO_ADB1", "BR_TAGO_CWB1"):
            for i in range(2):
                la, lo = pt(3000 * i)
                shapes.append([f"shp_{r}", la, lo, i + 1, 3000 * i])
        _zip(self.feed, {
            "routes.txt": [["route_id", "agency_id", "route_short_name", "route_long_name", "route_type"],
                           ["BR_TAGO_KJB100", "A1", "충효188", "-", "3"], ["BR_TAGO_USB9", "A1", "1115", "-", "3"],
                           ["BR_TAGO_ADB1", "A1", "212", "-", "3"], ["BR_TAGO_CWB1", "A1", "100", "-", "3"]],
            "trips.txt": [["route_id", "service_id", "trip_id", "shape_id"]] + kt + ut + at_ + ct,
            "stop_times.txt": [ST_HDR] + kst + ust + ast + cst,
            "stops.txt": stops,
            "shapes.txt": shapes,
            "calendar.txt": [["service_id", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
                              "sunday", "start_date", "end_date"]] +
                            [[x, 1, 1, 1, 1, 1, 1, 1, "20260729", "20270115"] for x in ("B1", "M_WD", "M_SA", "M_HO")],
            "transfers.txt": [["from_stop_id", "to_stop_id", "from_route_id", "to_route_id", "from_trip_id", "to_trip_id",
                               "transfer_type", "min_transfer_time"],
                              [s[0], s[1], "", "", "BR_TAGO_KJB100_Ord001", "", "1", ""],
                              [u[0], u[1], "BR_TAGO_CWB1", "", "", "", "2", "60"]],
        })
        # TAGO: KJB new route on the old stops (one moved 40 m in TAGO) + one new stop, a waypoint row,
        # USB9 replaced, ADB1 replace without info, KJB far route
        rows = []
        for i in range(4):
            la, lo = pt(1000 * i)
            rows.append(["KJB500", "24", f"KJBS{i}", str(i * 2 + 1), "f", f"{la + (0.00036 if i == 1 else 0):.6f}", f"{lo:.6f}", f"s{i}"])
        la, lo = pt(1500)
        rows.append(["KJB500", "24", "WPX", "4", "t", f"{la + 0.01:.6f}", f"{lo:.6f}", "wp"])
        la, lo = pt(3500)
        rows.append(["KJB500", "24", "KJBNEW", "9", "f", f"{la:.6f}", f"{lo:.6f}", "new"])
        for i in range(4):
            la, lo = pt(1000 * i)
            rows.append(["USB9", "26", f"USBS{i}", str(i + 1), "f", f"{la + 0.1:.6f}", f"{lo:.6f}", f"u{i}"])
            rows.append(["ADB1", "37040", f"USBS{i}", str(i + 1), "f", f"{la + 0.1:.6f}", f"{lo:.6f}", f"u{i}"])
            rows.append(["KJB600", "24", "KJBFAR" if i == 2 else f"KJBS{i}", str(i + 1), "f",
                         f"{la + (0.01 if i == 2 else 0):.6f}", f"{lo:.6f}", f"s{i}"])      # new stop 1.1 km off
        (src / "stations.tsv").write_text("\n".join("\t".join(r) for r in rows) + "\n", encoding="utf-8")
        (src / "routes.tsv").write_text("# h\nKJB500\t24\tadd\tx\nKJB600\t24\tadd\tx\nUSB9\t26\treplace\tx\n"
                                        "ADB1\t37040\treplace\tx\n", encoding="utf-8")
        inf = "\t".join
        (src / "info.tsv").write_text("#h\n" + "\n".join([
            inf(["KJB500", "24", "500", "", "", "", "0600", "0700", "30", "", "", "t"]),
            inf(["KJB600", "24", "600", "", "", "", "0600", "0700", "30", "", "", "t"]),
            inf(["USB9", "26", "1115", "", "", "", "0600", "0600", "", "", "", "t"]),
            inf(["ADB1", "37040", "212", "", "", "", "", "", "", "", "", "t"]),
        ]) + "\n", encoding="utf-8")
        (src / "replace-prefix.txt").write_text("KJB\n")
        for rid, lat_off, end_m in (("KJB500", 0, 3500), ("KJB600", 0, 3000), ("USB9", 0.1, 3000)):
            pts = [[pt(m)[0] + lat_off, pt(m)[1]] for m in range(0, end_m + 1, 250)]
            (lines / f"{rid}.line.json").write_text(json.dumps({"points": pts}))
        self.out = self.tmp / "out.gtfs.zip"
        (self.tmp / "in.bak.zip").write_bytes(self.feed.read_bytes())

    def run_step(self):
        return at.run(self.feed, self.out, self.src, self.lines, self.tmp / "rep.json")

    def test_replaces_city_and_routes(self):
        s = self.run_step()
        routes = {r["route_id"]: r for r in _read(self.out, "routes.txt")}
        self.assertNotIn("BR_TAGO_KJB100", routes)                 # replace-prefix city
        self.assertEqual(routes["BR_TAGO_KJB500"]["route_short_name"], "500")
        self.assertIn("BR_TAGO_CWB1", routes)                      # other city kept
        self.assertIn("BR_TAGO_ADB1", routes)                      # replace without info keeps old
        self.assertEqual(s["replaceKeptOld"], ["ADB1"])
        self.assertEqual(s["skipped"]["stopFarFromLine"], ["KJB600"])
        trips = _read(self.out, "trips.txt")
        self.assertFalse([t for t in trips if t["route_id"] == "BR_TAGO_KJB100"])
        self.assertEqual([t["trip_id"] for t in trips if t["route_id"] == "BR_TAGO_USB9"], ["BR_TAGO_USB9_Ord001"])
        self.assertEqual(len([t for t in trips if t["route_id"] == "BR_TAGO_ADB1"]), 1)
        st = _read(self.out, "stop_times.txt")
        self.assertFalse([r for r in st if r["trip_id"].startswith("BR_TAGO_KJB100_")])
        shapes = {r["shape_id"] for r in _read(self.out, "shapes.txt")}
        self.assertNotIn("shp_BR_TAGO_KJB100", shapes)
        self.assertIn("shp_BR_TAGO_ADB1", shapes)
        tr = _read(self.out, "transfers.txt")
        self.assertEqual([r["from_route_id"] for r in tr], ["BR_TAGO_CWB1"])

    def test_stops_keep_feed_coords_and_waypoints_dropped(self):
        self.run_step()
        stops = {r["stop_id"]: r for r in _read(self.out, "stops.txt")}
        self.assertEqual(float(stops["BS_TAGO_KJBS1"]["stop_lat"]), round(pt(1000)[0], 6))   # not TAGO's +40 m
        self.assertIn("BS_TAGO_KJBNEW", stops)
        self.assertNotIn("BS_TAGO_WPX", stops)
        seq = [r["stop_id"] for r in _read(self.out, "stop_times.txt") if r["trip_id"] == "BR_TAGO_KJB500_Ord001"]
        self.assertEqual(seq, [f"BS_TAGO_KJBS{i}" for i in range(4)] + ["BS_TAGO_KJBNEW"])

    def test_times_and_speed(self):
        s = self.run_step()
        rows = [r for r in _read(self.out, "stop_times.txt") if r["trip_id"] == "BR_TAGO_KJB500_Ord001"]
        self.assertEqual(rows[0]["arrival_time"], "06:00:00")
        self.assertEqual([r["timepoint"] for r in rows], ["1", "0", "0", "0", "0"])
        trips = [t for t in _read(self.out, "trips.txt") if t["route_id"] == "BR_TAGO_KJB500"]
        self.assertEqual(len(trips), 3)                            # 06:00, 06:30, 07:00
        self.assertEqual(s["citySpeed"]["KJB"]["kmh"], 16.0)       # too few city trips: default
        usb = s["perRoute"]["USB9"]
        self.assertEqual((usb["speedFrom"], usb["kmh"]), ("ownTripsClamped", 30.0))

    def test_old_pace_kept_for_replace_route(self):
        # USB9 old trips: 3000 m in 900 s with 3 dwell stops -> new total stays 900 s (within 5 %)
        self.setUp_slow()
        s = self.run_step()
        st = [r for r in _read(self.out, "stop_times.txt") if r["trip_id"] == "BR_TAGO_USB9_Ord001"]
        t = [int(x[:2]) * 3600 + int(x[3:5]) * 60 + int(x[6:]) for x in (st[0]["departure_time"], st[-1]["arrival_time"])]
        self.assertLess(abs((t[1] - t[0]) - 900) / 900, 0.05)
        self.assertEqual(s["perRoute"]["USB9"]["speedFrom"], "ownTrips")

    def setUp_slow(self):
        """Rebuild the feed with USB9 old trips at 900 s (12 km/h moving, inside the clamp)."""
        tables = {}
        with zipfile.ZipFile(self.tmp / "in.bak.zip") as zb:
            for n in zb.namelist():
                tables[n] = list(csv.reader(io.TextIOWrapper(zb.open(n), encoding="utf-8")))
        for r in tables["stop_times.txt"][1:]:
            if r[0].startswith("BR_TAGO_USB9_"):
                k, i = int(r[0][-3:]), int(r[4]) - 1
                t = 6 * 3600 + k * 600 + 300 * i
                r[1] = r[2] = f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}"
        _zip(self.feed, tables)

    def test_id_clash_fails(self):
        # an old KJB trip id kept by a non-prefix city would clash: make USB9's new trip id exist elsewhere
        tables = {}
        with zipfile.ZipFile(self.feed) as zb:
            for n in zb.namelist():
                tables[n] = list(csv.reader(io.TextIOWrapper(zb.open(n), encoding="utf-8")))
        tables["trips.txt"].append(["BR_TAGO_CWB1", "B1", "BR_TAGO_KJB500_Ord001", "shp_BR_TAGO_CWB1"])
        _zip(self.feed, tables)
        with self.assertRaises(SystemExit):
            self.run_step()

    def test_route_listed_twice_fails(self):
        p = self.src / "routes.tsv"
        p.write_text(p.read_text() + "KJB500\t24\tadd\tx\n")
        with self.assertRaises(SystemExit):
            self.run_step()

    def test_missing_service_fails(self):
        tables = {}
        with zipfile.ZipFile(self.feed) as zb:
            for n in zb.namelist():
                tables[n] = list(csv.reader(io.TextIOWrapper(zb.open(n), encoding="utf-8")))
        tables["calendar.txt"] = [r for r in tables["calendar.txt"] if r[0] != "B1"]
        _zip(self.feed, tables)
        with self.assertRaises(SystemExit):
            self.run_step()

    def test_fail_share(self):
        (self.lines / "KJB500.line.json").unlink()
        (self.lines / "USB9.line.json").unlink()
        with self.assertRaises(SystemExit):                       # noLine 2 + far 1 of 4 > 50 %
            self.run_step()


class CollectInfoTest(unittest.TestCase):
    def test_parse_and_row(self):
        import collect_tago_route_info as ci
        body = {"response": {"body": {"items": {"item": {"routeno": "10-1", "startvehicletime": 600,
                                                          "endvehicletime": 2200, "intervaltime": 90}}}}}
        item = ci.parse(body)
        row = ci.row("KJB105", "24", item, "t").split("\t")
        self.assertEqual(row[2], "10-1")
        self.assertEqual(row[6:9], ["0600", "2200", "90"])
        self.assertEqual(ci.cell("endvehicletime", 40), "0040")
        self.assertEqual(ci.cell("intervaltime", 5), "5")
        self.assertIsNone(ci.parse({"response": {"body": {"items": ""}}}))
        empty = ci.row("X", "24", None, "t").split("\t")
        self.assertEqual(empty[2:11], [""] * 9)
        # what add_tago_routes reads back
        p = Path(tempfile.mkdtemp()) / "info.tsv"
        p.write_text(ci.HEADER + "\n" + "\t".join(row) + "\n", encoding="utf-8")
        self.assertEqual(at.read_info(p)["KJB105"]["intervaltime"], "90")


class FeedCoordsTest(unittest.TestCase):
    def test_feed_coords_replace_tago(self):
        st = {"R": [("KJBS1", 35.0, 126.0, "a"), ("KJBNEW", 35.1, 126.1, "b")]}
        n = mt.use_feed_coords(st, {"KJBS1": (35.001, 126.0)})
        self.assertEqual(st["R"][0][1:3], (35.001, 126.0))
        self.assertEqual(st["R"][1][1:3], (35.1, 126.1))
        self.assertEqual(n, 1)


if __name__ == "__main__":
    unittest.main()
