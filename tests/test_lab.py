import csv
import io
import json
import time
import unittest
import tempfile
import threading
import zipfile
from pathlib import Path
from urllib import request, error
from http.server import ThreadingHTTPServer

from openlift.controllers import Registry
from openlift.engine import Building, Plant
from openlift.traffic import generate, parse_csv, schedule_csv, signature
from openlift.evaluate import acceptance, evaluate, archive
from openlift.server import Handler, Lab, guard

BASE = Path(__file__).resolve().parents[1]
B = Building()
TINY = ((0, 1, 4, 70), (0.021, 1, 4, 80), (5, 3, 2, 60))


class Traffic(unittest.TestCase):
    def test_time_and_order(self):
        rows, _ = parse_csv(
            "timestamp,origin,destination,kg\n2025-02-03T08:04:03.230Z,2,3,77\n2025-02-03T08:04:01Z,1,2,\n2025-02-03T08:04:01Z,1,3,62",
            B,
        )
        self.assertEqual(rows, ((0, 1, 2, 75), (0, 1, 3, 62), (2.23, 2, 3, 77)))

    def test_import(self):
        r, label = parse_csv("time_ms,origin,destination\n954,5,8", B)
        self.assertEqual(r, ((0.954, 5, 8, 75),))
        self.assertIn("1 人", label)

    def test_bad(self):
        for line in [
            "-1,1,2,50",
            "nan,1,2,60",
            "0,1,11,75",
            "0,2,2,55",
            "0,1,3,0",
            "0,3,2,801",
            "0,1,2.1,66",
        ]:
            with self.assertRaises(ValueError):
                parse_csv("time_s,origin,destination,kg\n" + line, B)

    def test_validation(self):
        for kw in [
            dict(cars=0),
            dict(floors=True),
            dict(floors=2, start=3),
            dict(dwell=float("nan")),
        ]:
            with self.assertRaises(ValueError):
                Building(**kw)
        with self.assertRaises(ValueError):
            guard({"building": {"cars": 129}})
        self.assertEqual(Building(cars=129, floors=501).cars, 129)

    def test_round_trip(self):
        r = generate(B, "mixed", 90)
        r2, _ = parse_csv(schedule_csv(r).decode(), B)
        self.assertEqual(signature(B, r), signature(B, r2))
        self.assertNotEqual(signature(B, r), signature(Building(start=4), r))

    def test_no_future(self):
        a = Plant(B, [(0, 1, 4, 60), (30, 9, 5, 75)])
        b = Plant(B, [(0, 1, 7, 60)])
        for _ in range(12):
            self.assertEqual(a.observation(), b.observation())
            self.assertNotIn("future", a.observation())
            a.step()
            b.step()


class Simulation(unittest.TestCase):
    def test_scaling(self):
        for n, f in ((1, 2), (1, 16), (4, 25), (14, 75)):
            cfg = Building(n, f)
            g = Plant(cfg, [(0, 1, f, 74), (4, f, 1, 80)])
            g.run()
            g.check()
            self.assertTrue(g.complete)
            self.assertEqual(len(g.finished), 2)

    def test_dynamics(self):
        g = Plant(Building(1, 7), [(0, 1, 7, 70)])
        c = g.cars[0]
        vmax = 0
        while not g.complete and g.time < 100:
            g.step()
            g.check()
            vmax = max(vmax, abs(c.speed))
            if c.phase == "run":
                self.assertTrue(c.locked)
            if c.door:
                self.assertTrue(c.level)
        self.assertTrue(g.complete)
        self.assertAlmostEqual(c.distance, 6 * 3.42, places=4)
        self.assertEqual(vmax, 2.5)
        self.assertGreater(c.wh, 0)

    def test_every_scene(self):
        for sc in ("pulse", "day", "up", "down", "mixed"):
            g = Plant(B, generate(B, sc, 18, 121, 12)).run()
            g.check()
            self.assertTrue(g.complete)

    def test_fifo(self):
        g = Plant(Building(1, 4, capacity=100), [(0, 1, 3, 70), (0, 1, 2, 60), (0, 1, 4, 20)]).run()
        self.assertLess(g.people[0].board, g.people[1].board)
        self.assertEqual(g.people[1].board, g.people[2].board)

    def test_interlock(self):
        g = Plant(policy="manual")
        g.inject(dict(action="go", car=1, target=10))
        g.step()
        for action in ["open", "hold", "fault"]:
            with self.assertRaises(ValueError):
                g.inject(dict(action=action, car=1, fault="lock"))
        self.assertEqual(g.cars[0].door, 0)
        with self.assertRaises(ValueError):
            g.inject(dict(action="call", floor=10, direction=1))

    def test_manual_fault(self):
        g = Plant(policy="manual")
        g.inject(dict(action="fault", car=1, fault="overload"))
        for _ in range(100):
            g.step()
        self.assertEqual(g.cars[0].phase, "open")
        with self.assertRaises(ValueError):
            g.command(dict(car=1, target=3))

    def test_manual_door(self):
        g = Plant(Building(1), [(0, 1, 2, 80)], "manual")
        g.command(dict(car=1, action="open"))
        for _ in range(17):
            g.step()
        g.command(dict(car=1, action="close"))
        g.step()
        self.assertEqual(g.cars[0].phase, "open")

    def test_sleep_skip(self):
        a = Plant(B, [(240.321, 1, 2, 70)])
        b = Plant(B, [(240.321, 1, 2, 70)])
        a.run()
        while not b.complete:
            b.step()
        self.assertEqual(a.time, b.time)
        self.assertAlmostEqual(a.stats()["wh"], b.stats()["wh"], 8)

    def test_suite(self):
        for n in (2, 10):
            for kind in ("relay", "collective", "nearest"):
                self.assertEqual(acceptance(Building(floors=n), kind)["passed"], 8)


class Evaluation(unittest.TestCase):
    def test_scoring(self):
        report = evaluate(B, TINY, "collective")
        left = report["candidate"]
        right = report["reference"]
        self.assertEqual(left, right)
        self.assertIsNot(left, right)
        self.assertEqual(left["points"]["energy"], 16)
        self.assertTrue(0 < left["score"] < 100)
        self.assertEqual(left["metrics"]["done"], 3)
        self.assertEqual(left["metrics"]["p95"], left["metrics"]["worst"])
        self.assertAlmostEqual(
            left["metrics"]["trip"], left["metrics"]["wait"] + left["metrics"]["ride"]
        )

    def test_archive(self):
        blob = archive(evaluate(B, TINY, "nearest"))
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(len(z.namelist()), 6)
            sig = json.loads(z.read("report.json"))["signature"]
            self.assertEqual(sig, signature(B, parse_csv(z.read("demand.csv").decode(), B)[0]))
            for side in ["reference", "candidate"]:
                data = list(
                    csv.DictReader(
                        io.StringIO(z.read(side + "_passengers.csv").decode("utf-8-sig"))
                    )
                )
                self.assertEqual(len(data), 3)
                self.assertTrue(all(r["end_s"] for r in data))

    def test_plugin(self):
        x = Registry(plugin=BASE / "examples" / "my_controller.py")
        self.assertTrue(evaluate(B, TINY, "custom", x)["candidate"]["valid"])

    def test_single_plugin(self):
        x = Registry(plugin=BASE / "examples" / "single_controller.py")
        self.assertEqual(acceptance(Building(1, 4), "custom", x)["passed"], 8)

    def test_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "bad.py"
            f.write_text('def decide(s): return [{"car":1,"target":99}]', encoding="utf-8")
            result = evaluate(B, TINY, "custom", Registry(plugin=f))["candidate"]
            self.assertFalse(result["valid"])
            self.assertEqual(result["score"], 0)
            self.assertEqual(result["metrics"]["invalid"], 1)

    def test_timeout_and_no_service(self):
        class Dummy:
            def create(self, name):
                return self if name == "custom" else Registry().create(name)

            def decide(self, obs):
                return []

            def close(self):
                pass

        r = evaluate(B, TINY, "custom", Dummy())
        self.assertEqual(r["candidate"]["score"], 0)
        self.assertEqual(r["candidate"]["end"], r["deadline"])
        self.assertEqual(r["candidate"]["metrics"]["done"], 0)

    def test_invalid_empty(self):
        with self.assertRaises(ValueError):
            evaluate(B, [], "relay")
        with self.assertRaises(ValueError):
            evaluate(B, TINY, "manual")

    def test_interrupted(self):
        with self.assertRaises(InterruptedError):
            evaluate(B, TINY, "nearest", stop=lambda: True)


class LocalServer(unittest.TestCase):
    def test_lab_replay(self):
        lab = Lab(Registry())
        lab.configure({"building": {"cars": 1}, "scene": "quiet"})
        lab.post(dict(op="input", command=dict(action="add", origin=1, destination=3)))
        before = lab.plant.time
        lab.experiment("snapshot", {})
        for _ in range(250):
            if lab.job["state"] != "running":
                break
            time.sleep(0.02)
        self.assertEqual(lab.job["state"], "done")
        self.assertEqual(lab.plant.time, before)
        self.assertEqual(lab.job["result"]["candidate"]["metrics"]["done"], 1)
        lab.post(dict(op="step"))
        self.assertEqual(len(lab.trace), 2)
        lab.plant.close()

    def test_local_only(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
            http.lab = Lab(Registry())
            url = "http://127.0.0.1:" + str(http.server_port)
            threading.Thread(target=http.serve_forever, daemon=True).start()
            try:
                with request.urlopen(url + "/api/meta") as r:
                    self.assertNotIn("custom", json.load(r)["policies"])
                req = request.Request(
                    url + "/api/command",
                    data=b'{"op":"play"}',
                    headers={"Content-Type": "application/json", "Origin": "https://example.org"},
                )
                with self.assertRaises(error.HTTPError) as ctx:
                    request.urlopen(req)
                self.assertEqual(ctx.exception.code, 403)
                ctx.exception.close()
            finally:
                http.shutdown()
                http.lab.plant.close()
