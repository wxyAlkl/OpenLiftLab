import csv
import io
import json
import math
import threading
import time
import unittest
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer
from copy import deepcopy
from openlift.controllers import Registry
from openlift.traffic import Building
from openlift.research_cases import design, scenario, POLICIES
from openlift.research_meter import cvar95, peak_end, pair
from openlift.research_scoring import (
    fit,
    verify_design,
    read_model,
    utility,
    frontier,
    compare,
    tail_factor,
    METRICS,
    file_digest,
)
from openlift.research import aggregate, blocks, archive
from openlift.research_runner import single, suite
from openlift.server import Lab, Handler
from openlift.evaluate import evaluate

ROOT = Path(__file__).resolve().parents[1]
S = ROOT / "study"
B = Building(floors=6, cars=2)
T = ((0, 1, 4, 70), (0.021, 1, 4, 80), (5, 3, 2, 60))
SPEC = {
    "scene": "pulse",
    "seed": 59,
    "count": 9,
    "duration": 30,
    "building": {"cars": 2, "floors": 6},
}


def records(f):
    return [
        json.loads(line) for line in (S / (f + ".jsonl")).read_text(encoding="utf-8").splitlines()
    ]


class Math(unittest.TestCase):
    def test_fractional_cvar(self):
        self.assertEqual(cvar95([0.25]), 0.25)
        self.assertEqual(cvar95([1, 2, 3, 4]), 4)
        self.assertAlmostEqual(cvar95([20, 10] + [0] * 28), (20 + 5) / 1.5)
        self.assertEqual(cvar95(range(1, 101)), 98)
        with self.assertRaises(ValueError):
            cvar95([])

    def test_peak(self):
        self.assertEqual(peak_end([(0,), (1,), (30,)]), 1)
        self.assertEqual(peak_end([(0,), (1,), (3,), (91,), (91,), (91,)]), 3)

    def test_penalty(self):
        self.assertEqual(tail_factor(120), 1)
        self.assertAlmostEqual(tail_factor(600), 1 / 3)
        self.assertGreater(tail_factor(180), tail_factor(181))

    def test_single_stranded_passenger(self):
        def case(seconds):
            m = dict(
                wait=(9990 + seconds) / 1000,
                ride=20,
                p95=10,
                worst=seconds,
                cvar=cvar95([10] * 999 + [seconds]),
                excess=(seconds - 60) / math.sqrt(1000),
                energy=1,
                deadhead=0.4,
                clear=10,
                p99_ms=0,
                recovery=0,
                valid=True,
            )
            return {"normal": m, "fault": m}

        from openlift.research_scoring import score

        model = read_model()
        ref = case(61)
        self.assertAlmostEqual(score(ref, ref, model)["score"], 52.5)
        self.assertAlmostEqual(score(case(600), ref, model)["score"], 15.29051, places=4)

    def test_curves(self):
        model = read_model()
        self.assertAlmostEqual(sum(model["weights"].values()), 100)
        for k in METRICS:
            if k == "p99_ms":
                self.assertEqual(utility(50, 2, k, {}), 0.5)
                continue

            def f(x):
                return utility(x, 10, k, model["alpha"])

            self.assertGreater(f(5), f(10))
            self.assertGreater(f(10), f(20))
            self.assertAlmostEqual(f(10), 0.5)
            if k != "energy":
                self.assertEqual(utility(0, 0, k, model["alpha"]), 0.5)
                self.assertLess(utility(1, 0, k, model["alpha"]), 0.5)

    def test_front(self):
        d = {
            "a": dict(wait=1, energy=1, cvar=2),
            "b": dict(wait=1, energy=1, cvar=2),
            "c": dict(wait=1, energy=2, cvar=1),
            "d": dict(wait=2, energy=2, cvar=3),
        }
        self.assertEqual(frontier(d), {"a": [], "b": [], "c": [], "d": ["a", "b", "c"]})
        self.assertEqual(frontier(d, ("wait", "energy"))["c"], ["a", "b"])
        with self.assertRaises(ValueError):
            frontier(d, ("wait", "wait"))
        with self.assertRaises(ValueError):
            frontier({"bad": dict(wait=1, energy=math.nan, cvar=0)})

    def test_balance(self):
        r = [
            dict(scene=k, scale=g)
            for k, g in [("pulse", "a"), ("pulse", "a"), ("pulse", "b"), ("s16", "d")]
        ]
        cells = blocks(r)
        self.assertAlmostEqual(sum(v for v, _ in cells), 1)
        self.assertEqual([round(v, 5) for v, g in cells], [0.3, 0.3, 0.4])


class Trials(unittest.TestCase):
    def test_v1_unchanged(self):
        b = Building()
        from openlift.traffic import parse_csv

        r, _ = parse_csv((ROOT / "examples/trips.csv").read_text(encoding="utf-8-sig"), b)
        v = evaluate(b, r, "relay")
        self.assertEqual(v["version"], "OpenLiftLab/1.0")
        self.assertEqual(v["signature"][:14], "1950c6fe1ca208")
        self.assertEqual(v["candidate"]["score"], 85.51)
        self.assertEqual(v["candidate"]["metrics"]["done"], 10)

    def test_normal_matches_v1(self):
        a = evaluate(B, T, "relay")
        b = pair(B, T, ["relay"])
        for key, n in [("candidate", "relay"), ("reference", "collective")]:
            self.assertEqual(a[key]["metrics"]["wait"], b["runs"][n]["normal"]["wait"])
            self.assertAlmostEqual(a[key]["metrics"]["wh"], b["runs"][n]["normal"]["wh"])

    def test_solo_recovery(self):
        b = Building(cars=1, floors=3)
        p = pair(b, [(0.03, 1, 2, 72)], ["relay"], detail=True)
        for row in p["runs"].values():
            a, f = row["normal"], row["fault"]
            self.assertTrue(f["valid"])
            self.assertEqual(f["release"], 60.05)
            self.assertGreaterEqual(f["passengers"][0][6], 60.05)
            self.assertAlmostEqual(f["recovery"], f["passengers"][0][6] - 60.05)
            self.assertEqual(a["empty_m"], 0)

    def test_scores_and_common_clock(self):
        p = pair(B, T, POLICIES)
        r = compare(p, read_model())
        for name, score in r["scores"].items():
            self.assertTrue(score["valid"])
            self.assertAlmostEqual(sum(score["points"].values()), score["score"])
            self.assertAlmostEqual(
                score["score"],
                0.9 * score["arm_scores"]["normal"] + 0.1 * score["arm_scores"]["fault"],
            )
            for arm, m in p["runs"][name].items():
                self.assertEqual(m["deadline"], p["runs"]["collective"][arm]["deadline"])
                self.assertGreaterEqual(m["common_wh"], m["wh"])
                self.assertEqual(m["done"], len(T))
                self.assertLessEqual(m["p99_ms"], m["max_ms"])

    def test_rejection(self):
        class Invalid:
            cmd = True

            def create(self, k):
                return self

            def decide(self, frame):
                return [dict(car=1, target=9999)]

            def close(self):
                pass

        p = pair(B, T, ["custom"], Invalid())
        s = compare(p, read_model())
        self.assertFalse(s["scores"]["custom"]["valid"])
        self.assertEqual(s["scores"]["custom"]["score"], 0)
        self.assertEqual(s["front"], ["collective"])

    def test_empty_and_cancel(self):
        with self.assertRaises(ValueError):
            pair(B, [], ["relay"])
        with self.assertRaises(InterruptedError):
            pair(B, T, ["relay"], stop=lambda: True)

    def test_archive(self):
        s, f = single(SPEC, Registry(), ["zone", "fifo", "pool"])
        with zipfile.ZipFile(io.BytesIO(archive(f))) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(
                len(list(csv.DictReader(io.StringIO(z.read("metrics.csv").decode("utf-8-sig"))))), 8
            )
            self.assertEqual(s["signature"], json.loads(z.read("report.json"))["signature"])
            self.assertIn("pool_fault.csv", z.namelist())

    def test_repeats(self):
        r, files = suite(Registry(), ["nearest"], repeat=(SPEC, 3))
        raw = [json.loads(line) for line in files["runs.jsonl"].splitlines()]
        self.assertEqual([case["seed"] for case in raw], [59, 60, 61])
        self.assertEqual([case["size"] for case in raw], [9, 9, 9])
        self.assertTrue(all(case["building"]["cars"] == 2 for case in raw))
        self.assertEqual(r["overall"]["batches"], 3)
        self.assertEqual(r["overall"]["scores"]["collective"]["ci95"], [0, 0])

    def test_api_and_v1_independence(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
            http.lab = Lab(Registry())
            addr = "http://127.0.0.1:" + str(http.server_port)
            threading.Thread(target=http.serve_forever, daemon=True).start()
            try:
                req = Request(
                    addr + "/api/v2/run",
                    data=json.dumps(dict(policies=["relay"], spec=SPEC)).encode(),
                    headers={"Content-Type": "application/json"},
                )
                with urlopen(req, timeout=4) as r:
                    self.assertEqual(r.status, 200)
                for _ in range(150):
                    with urlopen(addr + "/api/v2/job", timeout=3) as r:
                        job = json.load(r)
                    if job["state"] != "running":
                        break
                    time.sleep(0.05)
                self.assertEqual(job["state"], "done")
                self.assertEqual(http.lab.job["state"], "idle")
                with (
                    urlopen(addr + "/download/v2", timeout=4) as r,
                    zipfile.ZipFile(io.BytesIO(r.read())) as z,
                ):
                    self.assertIsNone(z.testzip())
            finally:
                http.shutdown()
                http.lab.plant.close()


class Frozen(unittest.TestCase):
    def test_no_leakage(self):
        a = records("fit")
        b = records("test")
        self.assertFalse({r["signature"] for r in a} & {r["signature"] for r in b})
        self.assertFalse({r["seed"] for r in a} & {r["seed"] for r in b})
        with self.assertRaises(ValueError):
            fit(b, "invalid")
        a[0] = b[0]
        with self.assertRaises(ValueError):
            fit(a, "invalid")

    def test_fit_matches(self):
        m = read_model()
        other = fit(records("fit"), file_digest(S / "fit.jsonl"))
        self.assertEqual(other["fit_sha256"], m["fit_sha256"])
        for k in ("weights", "alpha"):
            for n, v in m[k].items():
                self.assertAlmostEqual(v, other[k][n], places=9)

    def test_matrices(self):
        for split, n in [("fit", 180), ("test", 152)]:
            data = records(split)
            verify_design(data, split)
            self.assertEqual(len(data), n)
            self.assertTrue(
                all(
                    m["valid"] for row in data for run in row["runs"].values() for m in run.values()
                )
            )
            for spec, row in list(zip(design(split), data))[::38]:
                if spec["scene"] != "s16":
                    self.assertEqual(scenario(spec)[-1], row["signature"])

    def test_failed_never_ranks(self):
        row = deepcopy(records("test")[0])
        row["runs"]["relay"]["fault"].update(valid=False, reason="bad")
        comp = aggregate([row], read_model(), draws=0)
        self.assertNotIn("relay", comp["ranking"])
        self.assertNotIn("relay", comp["front"])
        self.assertEqual(comp["scores"]["relay"]["score"], 0)

    def test_dashboard(self):
        file = json.loads((S / "dashboard.json").read_text(encoding="utf-8"))
        self.assertEqual(file["test_sha256"], file_digest(S / "test.jsonl"))
        data = records("test")
        actual = aggregate(data, read_model(), draws=0)
        self.assertEqual(actual["front"], file["overall"]["front"])
        for n, s in actual["scores"].items():
            self.assertAlmostEqual(s["score"], file["overall"]["scores"][n]["score"])
        self.assertNotIn("plugins", file)
        self.assertEqual(set(file["overall"]["scores"]), set(POLICIES))
        self.assertEqual(file["overall"]["batches"], 152)
        for view in [*file["by_scene"].values(), *file["by_scale"].values()]:
            self.assertEqual(set(view["scores"]), set(POLICIES))


if __name__ == "__main__":
    unittest.main()
