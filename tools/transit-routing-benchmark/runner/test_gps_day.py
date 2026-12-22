"""Tests for the paced TAGO GPS collection (collect_tago_gps.py --rate) and its route list."""

import io
import json
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect_tago_gps as C  # noqa: E402
import select_gps_targets as S  # noqa: E402

ROUTES = [("R1", "1"), ("R2", "1"), ("R3", "2")]


class PacedTest(unittest.TestCase):
    def run_it(self, call, rate=100.0, workers=3, max_calls=12, secs=5.0, calls=0):
        f, saved = io.StringIO(), []
        s = C.run_paced(ROUTES, call, f, rate, workers, max_calls, time.time() + secs, calls, saved.append)
        return s, [json.loads(l) for l in f.getvalue().splitlines()], saved

    def test_even_spacing_round_robin_and_cap(self):
        sent, lock = [], threading.Lock()

        def call(city, rid, c):
            with lock:
                sent.append((time.time(), rid))
            return [{"t": 0, "rid": rid, "c": c}], 0.0, 200
        s, rows, saved = self.run_it(call, rate=50.0)
        self.assertEqual(s["calls"], 12)
        self.assertEqual(s["stop"], "max-calls")
        self.assertEqual({r: sum(x[1] == r for x in sent) for r, _ in ROUTES}, {"R1": 4, "R2": 4, "R3": 4})
        self.assertGreaterEqual(sent[-1][0] - sent[0][0], 11 / 50.0 * 0.9)
        self.assertEqual(saved[-1], 12)
        self.assertEqual(len(rows), 12)

    def test_slow_answers_never_exceed_workers_nor_bunch(self):
        live, peak, sent, lock = [0], [0], [], threading.Lock()

        def call(city, rid, c):
            with lock:
                live[0] += 1
                peak[0] = max(peak[0], live[0])
                sent.append(time.time())
            time.sleep(0.05 if len(sent) > 3 else 0.2)
            with lock:
                live[0] -= 1
            return [], 0.05, 200
        self.run_it(call, rate=40.0, workers=2)
        self.assertLessEqual(peak[0], 2)
        sent.sort()
        self.assertGreaterEqual(min(b - a for a, b in zip(sent, sent[1:])), 1 / 40.0 * 0.5)

    def test_429_pauses_slows_and_gives_up(self):
        old = C.PAUSE_429_S
        C.PAUSE_429_S = 0.05
        try:
            s, _, _ = self.run_it(lambda *a: ([{"err": "ValueError", "code": 429}], 0.0, 429), workers=1, max_calls=100)
        finally:
            C.PAUSE_429_S = old
        self.assertEqual(s["stop"], "429")
        self.assertEqual(s["http429"], C.MAX_429_IN_A_ROW)
        self.assertLess(s["endRate"], 100.0)

    def test_end_time_and_resume_count(self):
        s, _, _ = self.run_it(lambda *a: ([], 0.0, 200), max_calls=10, calls=8)
        self.assertEqual(s["calls"], 10)
        s, _, _ = self.run_it(lambda *a: ([], 0.0, 200), rate=20.0, max_calls=1000, secs=0.3)
        self.assertEqual(s["stop"], "end")
        self.assertLessEqual(s["calls"], 8)

    def test_bad_body_is_kept_without_the_key(self):
        class Conn:
            def request(self, *a): pass
            def close(self): pass
            def getresponse(self):
                class R:
                    status = 200
                    def read(self): return b'{"response": "LIMIT SECRETKEY"}'
                return R()
        call = C.Caller("SECRETKEY")
        call.local.conn = Conn()
        rows, _, status = call("1", "R1", 7)
        self.assertEqual((status, rows[0]["c"], rows[0]["rid"]), (200, 7, "R1"))
        self.assertIn("LIMIT KEY", rows[0]["body"])
        self.assertNotIn("SECRETKEY", json.dumps(rows))


class SelectTest(unittest.TestCase):
    def test_trips_gap_scope_and_order(self):
        with tempfile.TemporaryDirectory() as d:
            feed, stops = Path(d, "f.zip"), Path(d, "s.tsv")
            trips = [("BR_TAGO_BSB1", "W", 3), ("BR_TAGO_BSB2", "W", 5), ("BR_TAGO_BSB3", "W", 1), ("BR_TAGO_BSB4", "W", 5),
                     ("BR_TAGO_SEB1", "W", 5), ("BR_TAGO_TSB1", "W", 5), ("BR_TAGO_BSB9", "W", 5), ("BR_TAGO_BSB3", "H", 9)]
            t, st = "route_id,service_id,trip_id,shape_id\n", "trip_id,stop_id,stop_sequence\n"
            for i, (r, sv, n) in enumerate(trips):
                for k in range(n):
                    t += f"{r},{sv},T{i}_{k},S{i}\n"
                    for q, s in enumerate(("A", "B") if r.endswith("BSB4") else ("A", "B", "C"), 1):
                        st += f"T{i}_{k},{s},{q}\n"
            with zipfile.ZipFile(feed, "w") as z:
                z.writestr("calendar.txt", "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
                           "W,1,1,1,1,1,0,0,20260101,20271231\nH,0,0,0,0,0,0,1,20260101,20271231\n")
                z.writestr("stops.txt", "stop_id,stop_lat,stop_lon\nA,35.0,129.0\nB,35.003,129.0\nC,35.02,129.0\n")
                z.writestr("trips.txt", t)
                z.writestr("stop_times.txt", st)
            stops.write_text("".join(f"{r}\t21\tX\n" for r in ("BSB1", "BSB2", "BSB3", "BSB4", "SEB1", "TSB1")))
            rows = S.select(feed, S.city_codes(stops), "20261222", 2, 700)
        # BSB3 runs once that day, BSB4 has no long gap, SEB/TSB out of scope, BSB9 unknown to TAGO
        self.assertEqual(rows, [("BSB2", "21", 5, 1, 5), ("BSB1", "21", 3, 1, 3)])


if __name__ == "__main__":
    unittest.main()
