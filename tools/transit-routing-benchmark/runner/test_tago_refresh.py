"""Tests for --provider tago (apply_gbis_routes.py), detect_tago_route_changes.py, make_tago_lines.py."""

import csv
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import apply_gbis_routes as ag  # noqa: E402
import detect_tago_route_changes as dt  # noqa: E402
import make_tago_lines as ml  # noqa: E402

LAT = 36.0


def lon(k: float) -> float:
    return 127.0 + k * 0.004   # ~360 m per step (ends of a 3-step trip are > LOOP_M apart)


def _csv(rows):
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(rows)
    return buf.getvalue()


class SpeedTimeTest(unittest.TestCase):
    def test_speed_excludes_old_dwells_and_adds_new_ones(self):
        # old: 3 stops, 1000 m, 07:00:00 -> 07:02:10 with one 10 s dwell => 120 s running, 8.333 m/s
        old = [(25200, 25200), (25260, 25270), (25330, 25330)]
        out = ag.synthesize_by_speed(old, 1000.0, [0.0, 500.0, 1000.0, 1500.0])
        self.assertEqual(out[0], (25200, 25200, True))
        self.assertEqual(out[1], (25260, 25270, False))      # 500 m / v = 60 s
        self.assertEqual(out[2], (25330, 25340, False))      # 120 s + one dwell
        self.assertEqual(out[3], (25400, 25400, False))      # 180 s + two dwells, last stop dep == arr

    def test_rejects_bad_speed(self):
        self.assertIsNone(ag.synthesize_by_speed([(0, 0), (10, 10)], 1000.0, [0, 10]))   # 100 m/s
        self.assertIsNone(ag.synthesize_by_speed([(0, 0), (0, 0)], 1000.0, [0, 10]))     # no running time
        self.assertIsNone(ag.synthesize_by_speed([(0, 0), (600, 600)], 0.0, [0, 10]))    # no old length


def _gbis(stations, line_pts, turn=None):
    g = ag.Gbis(line=ag.Line(line_pts), stations=stations, turn=turn)
    g.station_meas, g.station_resid = ag.monotone_measures(
        g.line, [ag._to_m(s["y"], s["x"]) for s in stations], first_may_be_line_start=True)
    return g


class TagoSpanTest(unittest.TestCase):
    def setUp(self):
        ag.configure("gbis")

    def test_one_way_extension_takes_the_whole_direction(self):
        sts = [{"stationId": f"N{k}", "stationName": f"s{k}", "y": LAT, "x": lon(k), "upDown": "0"} for k in range(6)]
        g = _gbis(sts, [(LAT, lon(0)), (LAT, lon(5))])
        old = ["N0", "N1", "N2", "N3"]                       # route now runs on to N5
        span = ag.choose_span_tago(g, old, [ag._to_m(LAT, lon(k)) for k in range(4)], False)
        self.assertEqual(span, (0, 5, "half"))

    def test_short_run_keeps_choose_span(self):
        sts = [{"stationId": f"N{k}", "stationName": f"s{k}", "y": LAT, "x": lon(k), "upDown": "0"} for k in range(10)]
        g = _gbis(sts, [(LAT, lon(0)), (LAT, lon(9))])
        old = ["N2", "N3", "N4"]
        span = ag.choose_span_tago(g, old, [ag._to_m(LAT, lon(k)) for k in (2, 3, 4)], False)
        self.assertEqual(span[:2], (2, 4))

    def test_up_down_codes_split_halves(self):
        sts = ([{"stationId": f"U{k}", "stationName": "", "y": LAT, "x": lon(k), "upDown": "0"} for k in range(4)]
               + [{"stationId": f"D{k}", "stationName": "", "y": LAT + 0.0003, "x": lon(3 - k), "upDown": "1"} for k in range(4)])
        g = _gbis(sts, [(LAT, lon(0)), (LAT, lon(3)), (LAT + 0.0003, lon(3)), (LAT + 0.0003, lon(0))], turn=4)
        span = ag.choose_span_tago(g, ["D0", "D1", "D2"], [None, None, None], False)
        self.assertEqual(span, (4, 7, "half"))


class TagoEndToEndTest(unittest.TestCase):
    """One listed one-way route extended past its old end; one unlisted TAGO route sharing a stop."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        src = self.tmp / "src"
        (src / "lines").mkdir(parents=True)
        (src / "routes.tsv").write_text("# header\nXXB100\t99\t1\t12\t0\tstops\nXXB300\t99\t3\t0\t0\tshape_only\n")
        rows = []
        for k in range(5):     # XXB100 now: N0..N4 along LAT (N4 is the extension)
            rows.append(["XXB100", "99", f"XXN{k}", str(k + 1), "f", f"{LAT}", f"{lon(k)}", f"정류장{k}", "0", "f", "1"])
        rows.append(["XXB100", "99", "XXW", "6", "t", f"{LAT}", f"{lon(4.5)}", "경유", "0", "f", "1"])
        for k in range(3):
            rows.append(["XXB300", "99", f"XXN{k}", str(k + 1), "f", f"{LAT}", f"{lon(k)}", f"정류장{k}", "", "f", "3"])
        (src / "stations.tsv").write_text("\n".join("\t".join(r) for r in rows) + "\n")
        for rid, n in (("XXB100", 4), ("XXB300", 2)):
            (src / "lines" / f"{rid}.line.json").write_text(json.dumps({"points": [[LAT, lon(0)], [LAT, lon(n)]]}))
        self.src = src
        hdr = ["stop_id", "stop_name", "stop_lat", "stop_lon"]
        # XXN1 is shared with the unlisted route; its coordinate has 5 decimals (must stay byte-identical)
        stops = [hdr, ["BS_TAGO_XXN0", "옛0", f"{LAT:.6f}", f"{lon(0):.6f}"],
                 ["BS_TAGO_XXN1", "옛1", "36.0", "127.004"],
                 ["BS_TAGO_XXN2", "옛2", f"{LAT:.6f}", f"{lon(2):.6f}"],
                 ["BS_TAGO_XXN3", "옛3", f"{LAT:.6f}", f"{lon(3):.6f}"]]
        st_hdr = ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence", "pickup_type",
                  "drop_off_type", "shape_dist_traveled", "timepoint"]
        self.other = [["O1", "08:00:00", "08:00:00", "BS_TAGO_XXN1", "1", "0", "0", "0.0", "1"],
                      ["O1", "08:05:00", "08:05:00", "BS_TAGO_XXN0", "2", "0", "0", "90.0", "1"]]
        self.inp = self.tmp / "in.zip"
        with zipfile.ZipFile(self.inp, "w") as z:
            z.writestr("routes.txt", "route_id,route_short_name\nBR_TAGO_XXB100,1\nBR_TAGO_XXB200,2\nBR_TAGO_XXB300,3\n")
            z.writestr("trips.txt", _csv([["route_id", "service_id", "trip_id", "shape_id"],
                                          ["BR_TAGO_XXB100", "B1", "T1", "old1"],
                                          ["BR_TAGO_XXB200", "B1", "O1", "old2"],
                                          ["BR_TAGO_XXB300", "B1", "T3", "old3"]]))
            z.writestr("stops.txt", _csv(stops))
            z.writestr("stop_times.txt", _csv([st_hdr,
                ["T1", "07:00:00", "07:00:00", "BS_TAGO_XXN0", "1", "0", "0", "0.0", "1"],
                ["T1", "07:01:00", "07:01:10", "BS_TAGO_XXN1", "2", "0", "0", "360.0", "1"],
                ["T1", "07:02:10", "07:02:20", "BS_TAGO_XXN2", "3", "0", "0", "720.0", "1"],
                ["T1", "07:03:20", "07:03:20", "BS_TAGO_XXN3", "4", "0", "0", "1080.0", "1"],
                ["T3", "09:00:00", "09:00:00", "BS_TAGO_XXN0", "1", "0", "0", "0.0", "1"],
                ["T3", "09:02:00", "09:02:00", "BS_TAGO_XXN2", "2", "0", "0", "180.0", "1"]] + self.other))
            z.writestr("shapes.txt", _csv([["shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence", "shape_dist_traveled"],
                                           ["old1", "36.1", "127", "1", "0"], ["old1", "36.1", "127.003", "2", "270"],
                                           ["old2", "36.2", "127", "1", "0"], ["old2", "36.2", "127.001", "2", "90"],
                                           ["old3", "36.3", "127", "1", "0"], ["old3", "36.3", "127.002", "2", "180"]]))
        ag.configure("tago", src / "routes.tsv")
        self.out = self.tmp / "out.zip"
        self.rep = ag.run(self.inp, self.out, src, self.tmp / "rep.json")
        z = zipfile.ZipFile(self.out)
        self.z = z
        self.read = lambda n: list(csv.DictReader(io.TextIOWrapper(z.open(n), encoding="utf-8")))  # noqa: E731

    def tearDown(self):
        ag.configure("gbis")

    def test_extended_one_way_trip_runs_to_new_end_with_speed_times(self):
        st = [r for r in self.read("stop_times.txt") if r["trip_id"] == "T1"]
        self.assertEqual([r["stop_id"] for r in st], [f"BS_TAGO_XXN{k}" for k in range(5)])   # waypoint dropped
        self.assertEqual(st[0]["departure_time"], "07:00:00")
        # old: 1080 m in 200 s minus 20 s of dwells = 6 m/s; new stops 360 m apart -> 60 s + 10 s dwell each
        arr = [ag.parse_time(r["arrival_time"]) for r in st]
        for got, want in zip(arr[1:], ["07:01:00", "07:02:10", "07:03:20", "07:04:30"]):
            self.assertAlmostEqual(got, ag.parse_time(want), delta=6)   # line metres vs degree steps
        self.assertEqual([r["timepoint"] for r in st], ["1", "0", "0", "0", "0"])
        self.assertEqual(self.rep["timeBySpeed"], 1)
        self.assertTrue({r["trip_id"]: r["shape_id"] for r in self.read("trips.txt")}["T1"].startswith("tago_XXB100_"))

    def test_unlisted_route_and_shared_stop_rows_are_byte_identical(self):
        raw = io.TextIOWrapper(self.z.open("stop_times.txt"), encoding="utf-8").read()
        for r in self.other:
            self.assertIn(",".join(r) + "\n", raw)
        stops = io.TextIOWrapper(self.z.open("stops.txt"), encoding="utf-8").read()
        self.assertIn("BS_TAGO_XXN1,옛1,36.0,127.004\n", stops)    # shared: not rewritten even at 0 m
        trips = {r["trip_id"]: r["shape_id"] for r in self.read("trips.txt")}
        self.assertEqual(trips["O1"], "old2")
        new = {r["stop_id"]: r for r in self.read("stops.txt")}
        self.assertIn("BS_TAGO_XXN4", new)                       # new station added with TAGO name
        self.assertEqual(new["BS_TAGO_XXN4"]["stop_name"], "정류장4")

    def test_shape_only_route_keeps_stops_and_times(self):
        st = [r for r in self.read("stop_times.txt") if r["trip_id"] == "T3"]
        self.assertEqual([(r["stop_id"], r["arrival_time"]) for r in st],
                         [("BS_TAGO_XXN0", "09:00:00"), ("BS_TAGO_XXN2", "09:02:00")])
        self.assertEqual(self.rep["shapeOnlyListed"], 1)
        self.assertTrue({r["trip_id"]: r["shape_id"] for r in self.read("trips.txt")}["T3"].startswith("tago_XXB300_s"))

    def test_filter_ignores_unlisted_ids(self):
        self.assertEqual(self.rep["trips"], 2)


class DetectTest(unittest.TestCase):
    def test_far_new_counts_tago_stops_away_from_every_feed_stop(self):
        tago = {"R1": {"city": "1", "name": "1",
                       "stops": [(1, "a", LAT, lon(0), "a"), (2, "b", LAT, lon(0.125), "b"), (3, "c", LAT + 0.01, lon(0), "c")]}}
        feed = {"R1": {"name": "1", "stops": [(LAT, lon(0), "a"), (LAT - 0.01, lon(0), "z")]}}
        r = dt.compare(tago, feed)[0]
        self.assertEqual((r["farNew"], r["farGone"]), (1, 1))     # b is 45 m away (near), c is ~1.1 km
        self.assertEqual(dt.compare(tago, {"R2": feed["R1"]}), [])


class OffLineGuardTest(unittest.TestCase):
    def test_trip_whose_shared_stop_is_off_the_new_line_is_kept(self):
        tmp = Path(tempfile.mkdtemp())
        src = tmp / "src"
        (src / "lines").mkdir(parents=True)
        (src / "routes.tsv").write_text("XXB100\t99\t1\t12\t0\tstops\n")
        rows = [["XXB100", "99", f"XXN{k}", str(k + 1), "f", f"{LAT}", f"{lon(k)}", f"s{k}", "0", "f", "1"] for k in range(4)]
        (src / "stations.tsv").write_text("\n".join("\t".join(r) for r in rows) + "\n")
        (src / "lines" / "XXB100.line.json").write_text(json.dumps({"points": [[LAT, lon(0)], [LAT, lon(3)]]}))
        # XXN1 is shared with an unlisted trip and sits 300 m north of the line in the feed
        stops = [["stop_id", "stop_name", "stop_lat", "stop_lon"]] + [
            [f"BS_TAGO_XXN{k}", "", f"{LAT + (0.0027 if k == 1 else 0):.6f}", f"{lon(k):.6f}"] for k in range(4)]
        hdr = ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence", "shape_dist_traveled"]
        st = [hdr] + [["T1", f"07:0{k}:00", f"07:0{k}:00", f"BS_TAGO_XXN{k}", str(k + 1), str(k * 360.0)] for k in (0, 2, 3)]
        st += [["O1", "08:00:00", "08:00:00", "BS_TAGO_XXN1", "1", "0"], ["O1", "08:05:00", "08:05:00", "BS_TAGO_XXN0", "2", "360"]]
        inp = tmp / "in.zip"
        with zipfile.ZipFile(inp, "w") as z:
            z.writestr("routes.txt", "route_id\nBR_TAGO_XXB100\nBR_TAGO_XXB200\n")
            z.writestr("trips.txt", _csv([["route_id", "service_id", "trip_id", "shape_id"],
                                          ["BR_TAGO_XXB100", "B1", "T1", "old1"], ["BR_TAGO_XXB200", "B1", "O1", "old2"]]))
            z.writestr("stops.txt", _csv(stops))
            z.writestr("stop_times.txt", _csv(st))
            z.writestr("shapes.txt", _csv([["shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence"],
                                           ["old1", "36", "127", "1"], ["old1", "36", "127.012", "2"],
                                           ["old2", "36", "127", "1"], ["old2", "36", "127.004", "2"]]))
        ag.configure("tago", src / "routes.tsv")
        try:
            rep = ag.run(inp, tmp / "out.zip", src, tmp / "rep.json")
        finally:
            ag.configure("gbis")
        self.assertEqual(rep["rewritten"], 0)
        self.assertEqual(rep["unchanged"].get("stopOffLine"), 1)
        trips = {r["trip_id"]: r["shape_id"] for r in csv.DictReader(
            io.TextIOWrapper(zipfile.ZipFile(tmp / "out.zip").open("trips.txt"), encoding="utf-8"))}
        self.assertEqual(trips["T1"], "old1")


def _feed(tmp: Path, stops, stop_times, trips, shapes, routes=("XXB100", "XXB200")) -> Path:
    inp = tmp / "in.zip"
    with zipfile.ZipFile(inp, "w") as z:
        z.writestr("routes.txt", "route_id\n" + "".join(f"BR_TAGO_{r}\n" for r in routes))
        z.writestr("trips.txt", _csv([["route_id", "service_id", "trip_id", "shape_id"]] + trips))
        z.writestr("stops.txt", _csv([["stop_id", "stop_name", "stop_lat", "stop_lon"]] + stops))
        z.writestr("stop_times.txt", _csv([["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence",
                                             "shape_dist_traveled"]] + stop_times))
        z.writestr("shapes.txt", _csv([["shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence"]] + shapes))
    return inp


def _src(tmp: Path, listed: str, stations, line) -> Path:
    src = tmp / "src"
    (src / "lines").mkdir(parents=True)
    (src / "routes.tsv").write_text(listed)
    (src / "stations.tsv").write_text("\n".join("\t".join(r) for r in stations) + "\n")
    (src / "lines" / "XXB100.line.json").write_text(json.dumps({"points": line}))
    return src


def _run(inp, src, tmp):
    ag.configure("tago", src / "routes.tsv")
    try:
        return ag.run(inp, tmp / "out.zip", src, tmp / "rep.json")
    finally:
        ag.configure("gbis")


def _read(path: Path, name: str):
    return list(csv.DictReader(io.TextIOWrapper(zipfile.ZipFile(path).open(name), encoding="utf-8")))


class TagoFixesTest(unittest.TestCase):
    """verify-code 1st round: loop extension, frozen stops of kept trips, shape id re-run."""

    def test_round_trip_whose_loop_grew_runs_the_whole_loop(self):
        tmp = Path(tempfile.mkdtemp())
        # TAGO loop N0..N5 (N5 ~30 m from N0); the old loop ran N1..N4 (N4 ~170 m from N1), i.e. the
        # terminus moved out to N0 (like KUB352000073: old ids sit at TAGO index 5..38 of 44)
        pts = [(LAT, lon(0)), (LAT, lon(1)), (LAT, lon(2)), (LAT + 0.004, lon(2)), (LAT + 0.0015, lon(1)), (LAT + 0.0003, lon(0))]
        stations = [["XXB100", "99", f"XXN{k}", str(k + 1), "f", f"{la}", f"{lo}", f"s{k}", "", "f", "1"] for k, (la, lo) in enumerate(pts)]
        src = _src(tmp, "XXB100\t99\t1\t12\t0\tstops\n", stations, [[la, lo] for la, lo in pts])
        stops = [[f"BS_TAGO_XXN{k}", "", f"{la:.6f}", f"{lo:.6f}"] for k, (la, lo) in enumerate(pts)]
        st = [["T1", "07:00:00", "07:00:00", "BS_TAGO_XXN1", "1", "0"], ["T1", "07:05:00", "07:05:10", "BS_TAGO_XXN2", "2", "360"],
              ["T1", "07:10:00", "07:10:10", "BS_TAGO_XXN3", "3", "800"], ["T1", "07:15:00", "07:15:00", "BS_TAGO_XXN4", "4", "1150"]]
        inp = _feed(tmp, stops, st, [["BR_TAGO_XXB100", "B1", "T1", "old1"]], [["old1", "36", "127", "1"], ["old1", "36", "127.01", "2"]], ("XXB100",))
        rep = _run(inp, src, tmp)
        self.assertEqual(rep["spanHow"].get("loopExtended"), 1)
        ids = [r["stop_id"] for r in _read(tmp / "out.zip", "stop_times.txt") if r["trip_id"] == "T1"]
        self.assertEqual(ids, [f"BS_TAGO_XXN{k}" for k in range(6)])

    def test_stop_of_a_kept_trip_is_frozen_and_reverts_the_trip_it_would_push_off(self):
        tmp = Path(tempfile.mkdtemp())
        north = 0.0018   # TAGO says XXN2 is now ~200 m north
        stations = [["XXB100", "99", f"XXN{k}", str(k + 1), "f", f"{LAT + (north if k == 2 else 0)}", f"{lon(k)}", f"s{k}", "0", "f", "1"] for k in range(5)]
        line = [[LAT, lon(0)], [LAT, lon(1)], [LAT + north, lon(2)], [LAT, lon(3)], [LAT, lon(4)]]
        src = _src(tmp, "XXB100\t99\t1\t12\t0\tstops\n", stations, line)
        stops = [[f"BS_TAGO_XXN{k}", "", f"{LAT:.6f}", f"{lon(k):.6f}"] for k in range(4)]
        st = [["T1", f"07:0{k}:00", f"07:0{k}:00", f"BS_TAGO_XXN{k}", str(k + 1), str(k * 360.0)] for k in range(4)]
        # T2: same route, timetable too slow for any span -> kept; it uses XXN2
        st += [["T2", f"08:0{k}:00", f"08:0{k}:00", f"BS_TAGO_XXN{k}", str(k + 1), str(k * 3000.0)] for k in (1, 2, 3)]
        inp = _feed(tmp, stops, st, [["BR_TAGO_XXB100", "B1", "T1", "old1"], ["BR_TAGO_XXB100", "B1", "T2", "old2"]],
                    [["old1", "36", "127", "1"], ["old1", "36", "127.012", "2"], ["old2", "36", "127.004", "1"], ["old2", "36", "127.012", "2"]])
        rep = _run(inp, src, tmp)
        xy = {r["stop_id"]: r for r in _read(tmp / "out.zip", "stops.txt")}
        self.assertEqual(xy["BS_TAGO_XXN2"]["stop_lat"], f"{LAT:.6f}")      # not moved: T2 still uses it
        self.assertEqual(rep["rewritten"], 0)
        self.assertEqual(rep["unchanged"].get("stopOffLineFrozen"), 1)       # T1 would leave XXN2 200 m off

    def test_rerun_on_refreshed_feed_does_not_duplicate_shape_rows(self):
        tmp = Path(tempfile.mkdtemp())
        stations = [["XXB100", "99", f"XXN{k}", str(k + 1), "f", f"{LAT}", f"{lon(k)}", f"s{k}", "0", "f", "1"] for k in range(5)]
        src = _src(tmp, "XXB100\t99\t1\t12\t0\tstops\n", stations, [[LAT, lon(0)], [LAT, lon(4)]])
        stops = [[f"BS_TAGO_XXN{k}", "", f"{LAT:.6f}", f"{lon(k):.6f}"] for k in range(5)]
        st = [["T1", f"07:0{k}:00", f"07:0{k}:10", f"BS_TAGO_XXN{k}", str(k + 1), str(k * 360.0)] for k in range(4)]
        inp = _feed(tmp, stops, st, [["BR_TAGO_XXB100", "B1", "T1", "old1"]], [["old1", "36", "127", "1"], ["old1", "36", "127.012", "2"]], ("XXB100",))
        _run(inp, src, tmp)
        first = tmp / "first.zip"
        (tmp / "out.zip").rename(first)
        _run(first, src, tmp)
        rows = _read(tmp / "out.zip", "shapes.txt")
        seqs = [(r["shape_id"], r["shape_pt_sequence"]) for r in rows]
        self.assertEqual(len(seqs), len(set(seqs)))
        sid = {r["trip_id"]: r["shape_id"] for r in _read(tmp / "out.zip", "trips.txt")}["T1"]
        self.assertTrue(any(r["shape_id"] == sid for r in rows))

    def test_shape_only_trip_off_the_new_line_is_kept(self):
        tmp = Path(tempfile.mkdtemp())
        stations = [["XXB100", "99", f"XXN{k}", str(k + 1), "f", f"{LAT}", f"{lon(k)}", f"s{k}", "0", "f", "1"] for k in range(3)]
        src = _src(tmp, "XXB100\t99\t1\t0\t0\tshape_only\n", stations, [[LAT, lon(0)], [LAT, lon(2)]])
        stops = [["BS_TAGO_XXN0", "", f"{LAT:.6f}", f"{lon(0):.6f}"], ["BS_TAGO_XXN1", "", f"{LAT + 0.003:.6f}", f"{lon(1):.6f}"],
                 ["BS_TAGO_XXN2", "", f"{LAT:.6f}", f"{lon(2):.6f}"]]
        st = [["T1", f"07:0{k}:00", f"07:0{k}:00", f"BS_TAGO_XXN{k}", str(k + 1), str(k * 360.0)] for k in range(3)]
        inp = _feed(tmp, stops, st, [["BR_TAGO_XXB100", "B1", "T1", "old1"]], [["old1", "36", "127", "1"], ["old1", "36", "127.008", "2"]], ("XXB100",))
        rep = _run(inp, src, tmp)
        self.assertEqual(rep["unchanged"].get("shapeOnlyOffLine"), 1)
        self.assertEqual({r["trip_id"]: r["shape_id"] for r in _read(tmp / "out.zip", "trips.txt")}["T1"], "old1")

    def test_configure_tago_needs_the_list(self):
        with self.assertRaises(ValueError):
            ag.configure("tago")
        ag.configure("gbis")


class MinHopTest(unittest.TestCase):
    def test_same_point_stops_get_one_second_apart(self):
        times = [(0, 0, True), (100, 110, False), (110, 120, False), (200, 200, False)]
        self.assertEqual(ag.min_hop(times), [(0, 0, True), (100, 110, False), (111, 121, False), (200, 200, False)])

    def test_speed_times_on_a_repeated_measure(self):
        t = ag.min_hop(ag.synthesize_by_speed([(0, 0), (300, 300)], 3000.0, [0.0, 1000.0, 1000.0, 3000.0]))
        self.assertTrue(all(b[0] > a[1] for a, b in zip(t, t[1:])))


class DetectFlagTest(unittest.TestCase):
    def test_threshold_and_county_exclusion(self):
        rows = [{"rid": "BSB1", "farNew": 10}, {"rid": "BSB2", "farNew": 9}, {"rid": "TSB1", "farNew": 40}, {"rid": "CNB1", "farNew": 12}]
        self.assertEqual([r["rid"] for r in dt.flag(rows, 10, ("TSB", "CNB", "MYB"))], ["BSB1"])


class CheckStopShapeTest(unittest.TestCase):
    def test_baseline_only_counts_new_problems(self):
        import check_stop_shape_distance as ck
        tmp = Path(tempfile.mkdtemp())
        stops = [["A", "", "36.000000", "127.000000"], ["B", "", "36.003000", "127.004000"], ["C", "", "36.000000", "127.008000"]]
        st = [["T1", "07:00:00", "07:00:00", s, str(k + 1), "0"] for k, s in enumerate("ABC")]
        trips = [["BR_TAGO_XXB100", "B1", "T1", "sh"]]
        shapes = [["sh", "36", "127", "1"], ["sh", "36", "127.008", "2"]]
        feed = _feed(tmp, stops, st, trips, shapes, ("XXB100",))
        w = ck.worst_by_trip(feed, {"XXB100"}, "tago_")
        self.assertGreater(w["T1"][1], 150)     # B is ~330 m off: over in both feeds -> not counted with --baseline
        routes = tmp / "r.tsv"
        routes.write_text("XXB100\t99\n")
        import subprocess
        p = subprocess.run([sys.executable, str(Path(ck.__file__)), str(feed), "--routes", str(routes), "--baseline", str(feed),
                            "--fail-over"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        p = subprocess.run([sys.executable, str(Path(ck.__file__)), str(feed), "--routes", str(routes), "--fail-over"],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 1)


class FeedPatternsTest(unittest.TestCase):
    def test_longest_trip_stops_per_shape_only_route(self):
        tmp = Path(tempfile.mkdtemp())
        stops = [[f"BS_TAGO_XXN{k}", f"n{k}", f"{LAT:.6f}", f"{lon(k):.6f}"] for k in range(3)]
        st = [["T1", "07:00:00", "07:00:00", "BS_TAGO_XXN0", "1", "0"], ["T1", "07:01:00", "07:01:00", "BS_TAGO_XXN1", "2", "0"],
              ["T2", "08:00:00", "08:00:00", "BS_TAGO_XXN0", "1", "0"], ["T2", "08:01:00", "08:01:00", "BS_TAGO_XXN1", "2", "0"],
              ["T2", "08:02:00", "08:02:00", "BS_TAGO_XXN2", "3", "0"]]
        feed = _feed(tmp, stops, st, [["BR_TAGO_XXB100", "B1", "T1", "s"], ["BR_TAGO_XXB100", "B1", "T2", "s"]], [["s", "36", "127", "1"]], ("XXB100",))
        pat = ml.feed_patterns(feed, {"XXB100"})
        self.assertEqual([s for s, *_ in pat["XXB100"]], ["BS_TAGO_XXN0", "BS_TAGO_XXN1", "BS_TAGO_XXN2"])


class GpsTest(unittest.TestCase):
    def test_collector_parses_one_or_many_items(self):
        import collect_tago_gps as cg
        one = {"response": {"body": {"items": {"item": {"vehicleno": "A", "gpslati": 35.1, "gpslong": 129.0, "nodeord": 5, "nodeid": "N"}}}}}
        many = {"response": {"body": {"items": {"item": [{"vehicleno": "A"}, {"vehicleno": "B"}]}}}}
        none = {"response": {"body": {"items": ""}}}
        self.assertEqual(cg.parse(one, "R", 1), [{"t": 1, "rid": "R", "v": "A", "lat": 35.1, "lon": 129.0, "ord": 5, "node": "N"}])
        self.assertEqual(len(cg.parse(many, "R", 1)), 2)
        self.assertEqual(cg.parse(none, "R", 1), [])

    def test_compare_filters_parked_and_terminus_points(self):
        import compare_tago_gps as cmp
        tmp = Path(tempfile.mkdtemp())
        rows = []
        for k in range(30):     # bus A moving along the line, ords 3..32 of 0..40
            rows.append({"t": k, "rid": "R", "v": "A", "lat": LAT, "lon": 127.0 + k * 0.001, "ord": 3 + k})
        rows.append({"t": 99, "rid": "R", "v": "B", "lat": LAT + 0.01, "lon": 127.0, "ord": 0})   # terminus layover
        rows.append({"t": 99, "rid": "R", "v": "C", "lat": LAT, "lon": 127.0, "ord": 40})
        (tmp / "pos.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        pts, filt = cmp.load_gps(tmp / "pos.jsonl")
        self.assertEqual(filt["terminus"], 2)
        self.assertEqual(len(pts["R"]), 30)


class LinesTest(unittest.TestCase):
    def test_prepare_and_collect(self):
        tmp = Path(tempfile.mkdtemp())
        st = {"R1": [("a", LAT, lon(0), "a"), ("b", LAT, lon(1), "b")], "R2": [("a", LAT, lon(0), "a")]}
        s = ml.prepare(["R1", "R2"], st, tmp / "in")
        self.assertEqual(s, {"routes": 1, "missing": ["R2"]})
        self.assertIn("R1,06:01:00,06:01:00,b,2", (tmp / "in" / "stop_times.txt").read_text())
        pf = tmp / "pf"
        pf.mkdir()
        (pf / "trips.txt").write_text("route_id,service_id,trip_id,shape_id\nR1,S,R1,sh1\n")
        (pf / "shapes.txt").write_text("shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\nsh1,36,127.001,2\nsh1,36,127,1\n")
        self.assertEqual(ml.collect(pf, tmp / "lines"), {"lines": 1, "trips": 1})
        self.assertEqual(json.loads((tmp / "lines" / "R1.line.json").read_text())["points"], [[36.0, 127.0], [36.0, 127.001]])


if __name__ == "__main__":
    unittest.main()
