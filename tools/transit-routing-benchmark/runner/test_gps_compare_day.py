"""Tests for the whole-day GPS check: deviation kinds, inspected routes, held-out vehicles,
merging waypoints into a refresh directory, and the feed diff."""

import gzip
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import diff_feed_shapes as df  # noqa: E402
import merge_tago_waypoints as mw  # noqa: E402
from test_tago_refresh import DLAT_M, HAS_H3, LINE, _feed_zip, _parallel_rows  # noqa: E402

EAST = 400 / (111320 * 0.809)
FIXED = [(35.99, 127.0), (36.005, 127.0), (36.005, 127.0 + EAST), (36.0175, 127.0 + EAST), (36.0175, 127.0), (36.04, 127.0)]
# ord → stop: 5 = P just before the parallel road, 6 = Q after it, 1.4 km apart
STOPS = {1: ("N1", 35.991, 127.0), 2: ("N2", 35.995, 127.0), 3: ("N3", 35.998, 127.0), 4: ("N4", 36.001, 127.0),
         5: ("P", 36.004, 127.0), 6: ("Q", 36.0178, 127.0), 7: ("N7", 36.019, 127.0), 8: ("N8", 36.03, 127.0),
         9: ("N9", 36.035, 127.0), 10: ("N10", 36.039, 127.0)}


def straight(vehicles, t0=100000):
    """Buses that stay on the line between P and Q."""
    return [{"t": t0 + n * 3600 + k * 30, "rid": "R", "v": v, "lat": 36.005 + k * 150 * DLAT_M, "lon": 127.0, "ord": 5, "node": "P"}
            for n, v in enumerate(vehicles) for k in range(9)]


@unittest.skipUnless(HAS_H3, "h3 not installed (pip install h3==4.5.1)")
class KindTest(unittest.TestCase):
    def kind(self, rows, stops=STOPS, line=LINE, east=400):
        import gps_cells as gc
        lc = gc.line_cells([line])
        seg = gc.off_spots(rows, lambda p: gc.nearest_on([line], (p["lat"], p["lon"]))[0])[0]
        return gc.classify(seg, rows, [line], stops, gc.offset_m(seg, lc))[0]

    def test_kinds(self):
        three = _parallel_rows("R", ["A", "B", "C"], 400)
        self.assertEqual(self.kind(three), "lineWrong")
        self.assertEqual(self.kind(three + straight("DE")), "branch")
        self.assertEqual(self.kind(three + straight("D")), "lineWrong")            # one stray run is not a branch
        self.assertEqual(self.kind(_parallel_rows("R", ["A", "B", "C"], 1500)), "badGps")
        self.assertEqual(self.kind(three, {**STOPS, 5: ("X", 36.004, 127.0)}), "stopsChanged")
        self.assertEqual(self.kind(three, {**STOPS, 6: ("Q", 36.0178, 127.0 + EAST)}), "stopsChanged")
        self.assertEqual(self.kind(_parallel_rows("R", ["A", "A", "A"], 400)), "lineWrong")   # the route's only bus

    def test_buses_seen_on_the_line_just_before_leaving_it_are_no_branch(self):
        # 110 m off at one place; every bus is also seen on the line beside it, some only there
        off = [{"t": n * 3600, "v": v, "lat": 36.010, "lon": 127.0 + 110 / (111320 * 0.809), "ord": 5, "node": "P"}
               for n, v in enumerate("ABC")]
        before = [{"t": n * 3600 - 60, "v": v, "lat": 36.0097, "lon": 127.0, "ord": 5, "node": "P"}
                  for n, v in enumerate("ABCDE")]
        self.assertEqual(self.kind(off + before), "lineWrong")

    def test_only_buses_on_their_run_count(self):
        import gps_cells as gc
        ride = [r for r in _parallel_rows("R", ["A"], 400) if r["ord"] == 5]
        kept, why = gc.in_service(ride, STOPS)
        self.assertEqual((len(kept), sum(why.values())), (len(ride), 0))          # a detour on a long gap stays
        one = {"t": 0, "v": "Z", "lat": 36.02, "lon": 127.001, "ord": 7, "node": "N7"}

        def dropped(*rows, stops=STOPS):
            k, w = gc.in_service([dict(r) for r in rows], stops)
            self.assertEqual(len(k) + sum(w.values()), len(rows))
            return dict(w)
        self.assertEqual(dropped({**one, "lat": 30.0, "lon": 125.0}), {"badCoordinate": 1})
        self.assertEqual(dropped({**one, "lat": STOPS[7][1], "lon": STOPS[7][2]}), {"stopCoordinate": 1})
        self.assertEqual(dropped({**one, "ord": None}), {"noStopNumber": 1})
        # the stop number stays 7 while the bus drives 5 km away: the whole stretch goes
        depot = [{**one, "t": k * 60, "lat": 36.02 + k * 0.01} for k in range(6)]
        self.assertEqual(dropped(*depot), {"offDuty": 6})
        # Daegu numbers stops 1001...: not in the table, so not judged
        self.assertEqual(dropped({**one, "ord": 1007}), {})

    def test_waiting_at_the_turnaround(self):
        import gps_cells as gc
        turn = {**STOPS, 7: ("T", 36.019, 127.0), 8: ("T2", 36.0192, 127.0)}
        yard = [{"t": k * 60, "v": "A", "lat": 36.0205, "lon": 127.001 + k * 2e-4, "ord": 7, "node": "T"} for k in range(12)]
        kept, why = gc.in_service(yard, turn)
        self.assertEqual((len(kept), dict(why)), (0, {"layover": 12}))
        moves_on = yard[:5] + [{"t": 300, "v": "A", "lat": 36.01925, "lon": 127.0, "ord": 8, "node": "T2"}]
        self.assertEqual(len(gc.in_service(moves_on, turn)[0]), 6)                 # four minutes, then on: driving round
        at_stop = [{**p, "lat": 36.0191, "lon": 127.0003 + k * 1e-6} for k, p in enumerate(yard)]
        self.assertEqual(len(gc.in_service(at_stop, turn)[0]), 12)                 # waits at the stop itself
        self.assertEqual(len(gc.in_service(yard, STOPS)[0]), 12)                   # no turnaround here: a jam

    def test_a_run_that_ends_at_the_turnaround_is_dropped(self):
        # 2026-12-13 Changwon 109: at the last stop the bus drives 300-600 m off and is never seen at a later stop
        import gps_cells as gc
        turn = {**STOPS, 7: ("T", 36.019, 127.0), 8: ("T2", 36.0192, 127.0)}
        off = [{"t": k * 60, "v": "A", "lat": 36.0215, "lon": 127.0 + k * 5e-4, "ord": 7, "node": "T"} for k in range(3)]
        kept, why = gc.in_service(off, turn)                                       # vanished afterwards
        self.assertEqual((len(kept), dict(why)), (0, {"runEnded": 3}))
        back = off + [{"t": 240, "v": "A", "lat": 36.01905, "lon": 127.0, "ord": 2, "node": "N2"}]
        self.assertEqual(gc.in_service(back, turn)[1]["runEnded"], 3)              # stop number went back
        on = off + [{"t": 240, "v": "A", "lat": 36.01925, "lon": 127.0, "ord": 8, "node": "T2"}]
        self.assertEqual(len(gc.in_service(on, turn)[0]), 4)                       # moved on: a real detour, kept
        self.assertEqual(len(gc.in_service(off, STOPS)[0]), 3)                     # not a turnaround: kept

    def test_turning_inside_a_depot_is_dropped(self):
        # 2026-12-21 Changwon 1600: buses loop through the depot lot 100-150 m from its stop in 3-4 min
        import gps_cells as gc
        turn = {**STOPS, 7: ("T", 36.019, 127.0), 8: ("T2", 36.0192, 127.0)}
        loop = [{"t": k * 60, "v": "A", "lat": 36.0181, "lon": 127.0005 + k * 1e-4, "ord": 7, "node": "T"} for k in range(4)]
        loop.append({"t": 240, "v": "A", "lat": 36.01925, "lon": 127.0, "ord": 8, "node": "T2"})   # then on to the next stop
        kept, why = gc.in_service(loop, turn)
        self.assertEqual((len(kept), dict(why)), (1, {"turnaround": 4}))
        self.assertEqual(len(gc.in_service(loop, STOPS)[0]), 4)                    # not a turnaround: kept
        far = [{**p, "lat": 36.016} for p in loop]                                 # 330 m away: a road, kept
        self.assertEqual(len(gc.in_service(far, turn)[0]), 4)
        near = [{**p, "lat": 36.0187, "lon": 127.0002} for p in loop]              # at the stop itself: kept
        self.assertEqual(len(gc.in_service(near, turn)[0]), 4)

    def test_impossible_jumps_are_dropped_but_a_real_move_is_kept(self):
        import gps_cells as gc
        p = [{"t": k * 60, "v": "A", "lat": 36.0 + k * 0.003, "lon": 127.0} for k in range(10)]
        bad = {"t": 150, "v": "A", "lat": 36.5, "lon": 127.0}
        self.assertEqual(sorted(x["t"] for x in gc.drop_jumps(p + [bad])), [x["t"] for x in p])
        moved = p[:2] + [{**x, "lat": x["lat"] + 1} for x in p[2:]]
        self.assertEqual(len(gc.drop_jumps(moved)), 10 - gc.JUMP_MAX_DROPS)

    def test_seen_gaps_needs_two_passes_and_skips_the_ends(self):
        import gps_cells as gc
        rows = _parallel_rows("R", ["A", "B"], 400)          # long gaps: P→Q (ord 5), N7→N8 (ord 7)
        self.assertEqual(gc.seen_gaps(rows, STOPS), (2, 2))
        self.assertEqual(gc.seen_gaps([r for r in rows if r["ord"] != 7], STOPS), (1, 2))
        self.assertEqual(gc.seen_gaps(_parallel_rows("R", ["A"], 400), STOPS), (0, 2))

    def test_halves_split_by_vehicle_and_hold_out(self):
        import gps_cells as gc
        rows = _parallel_rows("R", ["A", "B", "C", "D"], 400)
        a, b = gc.halves(rows)
        self.assertEqual(len(a) + len(b), len(rows))
        self.assertFalse({r["v"] for r in a} & {r["v"] for r in b})
        one = gc.halves(_parallel_rows("R", ["A", "A"], 400))
        self.assertTrue(one[0] and one[1])
        cells = {gc.cell(r["lat"], r["lon"]) for r in rows if r["ord"] == 5}
        self.assertTrue(gc.held_out(b, cells, lambda p: 5.0)["ok"])
        self.assertFalse(gc.held_out(b, cells, lambda p: 200.0)["ok"])
        self.assertIsNone(gc.held_out([], cells, lambda p: 5.0)["ok"])

    def test_cli_whole_day_flow(self):
        tmp = Path(tempfile.mkdtemp())
        rows = _parallel_rows("R", ["A", "B", "C", "D", "E", "F"], 400) + [{**r, "rid": "S"} for r in _parallel_rows("S", ["E", "F", "I"], 400) + straight("GH")]
        (tmp / "pos.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        (tmp / "st.tsv").write_text("".join(f"{rid}\t21\t{s}\t{o}\tf\t{la}\t{lo}\t{s}\t\tf\t1\n"
                                            for rid in "RS" for o, (s, la, lo) in STOPS.items()))
        old = _feed_zip(tmp / "old.zip", {"R": LINE, "S": LINE})
        new = _feed_zip(tmp / "new.zip", {"R": FIXED, "S": LINE})

        def run(*a):
            p = subprocess.run([sys.executable, str(HERE / "compare_tago_gps.py"), "--gps", str(tmp / "pos.jsonl"), "--report",
                                str(tmp / "r.json"), "--cells", "--tago-stops", str(tmp / "st.tsv"), "--split-vehicles", *a],
                               capture_output=True, text=True)
            self.assertTrue(p.stdout, p.stderr)
            return p.returncode, json.loads(p.stdout)
        rc, s = run("--feed", f"d={old}", "--waypoints-out", str(tmp / "w.tsv"), "--deviations-geojson", str(tmp / "d.json"))
        self.assertEqual((rc, s["routesByKind"]["d"]), (0, {"branch": 1, "lineWrong": 1}))
        self.assertEqual({l.split("\t")[0] for l in (tmp / "w.tsv").read_text().splitlines()[1:]}, {"R"})
        self.assertEqual({f["properties"]["kind"] for f in json.loads((tmp / "d.json").read_text())["features"]}, {"branch", "lineWrong"})
        rc, s = run("--feed", f"old={old}", "--feed", f"new={new}", "--require-fixed", str(tmp / "w.tsv"))
        self.assertEqual((rc, s["heldOut"]["R"]["ok"]), (0, True), s)
        rc, s = run("--feed", f"old={old}", "--feed", f"new={old}", "--require-fixed", str(tmp / "w.tsv"))
        self.assertEqual((rc, len(s["requireFixed"]["failed"])), (1, 2))        # deviation left, held-out buses off


class MergeTest(unittest.TestCase):
    def test_merge(self):
        tmp = Path(tempfile.mkdtemp())
        ref = tmp / "ref"
        ref.mkdir()
        head = "# route_id\tafter_stop\tafter_ord\tk\tlat\tlon\tpasses\n"
        (ref / "routes.tsv").write_text("# h\nOLD\t21\tn\t0\t0\tshape_only\nSTOPS\t21\tn\t12\t0\tstops\n")
        (ref / "stations.tsv").write_text("OLD\t21\ta\t1\nSTOPS\t21\ta\t1\n")
        (ref / "waypoints.tsv").write_text(head + "OLD\ta\t1\t1\t35\t129\t2\n")
        (ref / "move-stops.tsv").write_text("x\n")
        with gzip.open(ref / "pos.jsonl.gz", "wt") as f:
            f.write('{"rid": "OLD", "t": 1}\n{"rid": "ELSE", "t": 1}\n')
        (tmp / "w.tsv").write_text(head + "".join(f"{r}\ta\t1\t1\t35\t129\t2\n" for r in ("NEW", "STOPS", "KJB9")))
        (tmp / "pos.jsonl").write_text('{"rid": "NEW", "t": 2}\n{"rid": "NEW", "err": "x"}\n{"rid": "OLD", "t": 2}\n{"rid": "KJB9", "t": 2}\n')
        (tmp / "st.tsv").write_text("NEW\t22\ta\t1\nKJB9\t24\ta\t1\n")
        (tmp / "new.tsv").write_text("KJB9\t24\tadd\n")
        s = mw.merge(ref, tmp / "w.tsv", tmp / "pos.jsonl", tmp / "st.tsv", tmp / "new.tsv", tmp / "out")
        self.assertEqual(s, {"waypointRoutes": 4, "new": 3, "shapeOnlyAdded": 1, "step2m": 1, "gpsRows": 3})
        r = (tmp / "out" / "routes.tsv").read_text()
        self.assertIn("NEW\t22\t\t0\t0\tshape_only", r)
        self.assertIn("STOPS\t21\tn\t12\t0\tstops", r)            # keeps its own mode
        self.assertNotIn("KJB9", r)
        self.assertTrue((tmp / "out" / "move-stops.tsv").exists())
        self.assertIn("NEW\t22", (tmp / "out" / "stations.tsv").read_text())
        with gzip.open(tmp / "out" / "pos.jsonl.gz", "rt") as f:
            self.assertEqual(sorted(json.loads(l)["rid"] for l in f), ["KJB9", "NEW", "OLD"])
        self.assertFalse((tmp / "out" / "rematch.tsv").exists())      # no --group: one match run as before
        (ref / "rematch.tsv").write_text("# route_id\tgroup\nOLD\t20261201\nSTOPS\t20261201\n")
        mw.merge(ref, tmp / "w.tsv", tmp / "pos.jsonl", tmp / "st.tsv", tmp / "new.tsv", tmp / "out2", "20261221")
        rm = (tmp / "out2" / "rematch.tsv").read_text().splitlines()
        self.assertEqual(rm, ["# route_id\tgroup", "OLD\t20261201", "KJB9\t20261221", "NEW\t20261221", "STOPS\t20261221"])


class DiffTest(unittest.TestCase):
    def feed(self, name, shift=None, times=None, stop="36.0"):
        path = Path(tempfile.mkdtemp()) / name
        shift, times = shift or {}, times or {}
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("stops.txt", f"stop_id,stop_lat,stop_lon\nA,{stop},127.0\n")
            z.writestr("trips.txt", "route_id,trip_id,shape_id\n" + "".join(f"BR_TAGO_{r},t{r},s{r}\n" for r in "ABC"))
            z.writestr("stop_times.txt", "trip_id,departure_time,stop_id,shape_dist_traveled\n"
                       + "".join(f"t{r},{times.get(r, '08:00:00')},A,{shift.get(r, 0)}\n" for r in "ABC"))
            z.writestr("shapes.txt", "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n" + "".join(
                f"s{r},{36 + k * .01},{127 + shift.get(r, 0) / (111320 * .809):.7f},{k}\n" for r in "ABC" for k in range(2)))
        return path

    def test_only_targets_may_move(self):
        c = lambda **k: df.compare(self.feed("o.zip"), self.feed("n.zip", **k), {"B"}, {"C"}, 30)  # noqa: E731
        self.assertTrue(c()["ok"])
        s = c(shift={"B": 20, "C": 200})
        self.assertEqual((s["ok"], s["targetsMoved"], round(s["maxListedDevM"])), (True, 1, 20))
        self.assertEqual(list(c(shift={"B": 50})["lineMoved"]), ["B"])
        self.assertEqual(c(shift={"A": 1})["unlistedChanged"], ["A"])
        t = c(times={"C": "08:01:00"})              # a target's clock follows its new line
        self.assertEqual((t["ok"], t["targetTimesChanged"], t["stopsOrTimesChanged"]), (True, ["C"], []))
        self.assertEqual(c(times={"B": "08:01:00"})["stopsOrTimesChanged"], ["B"])     # not for another listed route
        self.assertFalse(c(stop="36.1")["ok"])


if __name__ == "__main__":
    unittest.main()
