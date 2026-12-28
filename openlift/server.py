"""One loopback lab per process. Algorithms can only be registered at process startup."""

import json
import os
import threading
import time
import subprocess
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from collections import deque

from .controllers import LABELS
from .engine import Plant, FAULTS
from .evaluate import acceptance, evaluate, archive
from .traffic import inputs, SCENES, schedule_csv, csv_bytes
from .research_runner import ResearchSession

WEB = Path(__file__).resolve().parent.parent / "web"
STATIC = {
    "/": "index.html",
    **{
        "/" + k: k
        for k in [
            "lab.css",
            "app.js",
            "research.html",
            "research.js",
            "research.css",
            "elevator3d.js",
            "vendor/three.module.min.js",
            "vendor/THREE-LICENSE.txt",
            "icon.svg",
        ]
    },
}
TYPES = {
    ".css": "text/css",
    ".html": "text/html",
    ".js": "text/javascript",
    ".svg": "image/svg+xml",
    ".txt": "text/plain",
}
TRACE = [
    "time_s",
    "car",
    "floor",
    "position",
    "goal",
    "velocity_mps",
    "level",
    "locked",
    "door_ratio",
    "state",
    "kg",
    "inside",
    "fault",
]


def guard(spec):
    if not isinstance(spec, dict) or not isinstance(spec.get("building", {}), dict):
        raise ValueError("参数格式错误")
    b = spec.get("building", {})
    if b.get("cars", 3) > 128 or b.get("floors", 10) > 500 or spec.get("count", 200) > 20000:
        raise ValueError("网页单次上限 128 梯、500 层、2 万人。更大试验请使用命令行。")
    building, rows, label = inputs(spec)
    if len(rows) > 20000 or (rows and rows[-1][0] > 604800):
        raise ValueError("网页单次最多 2 万人、7 天，请切分或使用命令行")
    return building, rows, label


class Lab:
    def __init__(self, registry):
        self.registry = registry
        self.research = ResearchSession(registry)
        self.lock = threading.RLock()
        self.jobs = threading.Lock()
        self.done = threading.Event()
        self.job = {"state": "idle"}
        self.cancel = threading.Event()
        self.payload = None
        self.epoch = 0
        self.last = 0.0
        self.speed = 1
        self.trace = deque(maxlen=60000)
        self.configure(
            {
                "scene": "pulse",
                "count": 120,
                "duration": 320,
                "policy": "custom" if registry.cmd else "relay",
                "building": {"cars": 3, "floors": 10},
            },
            not registry.cmd,
        )

    def configure(self, spec, preview=False):
        b, rows, label = guard(spec)
        g = Plant(b, rows, spec.get("policy", "relay"), self.registry)
        if preview:
            g.run(12)
        with self.lock:
            old = getattr(self, "plant", None)
            self.plant = g
            self.spec = {
                k: v
                for k, v in spec.items()
                if k in ("scene", "policy", "count", "seed", "duration")
            }
            self.source = label
            self.epoch += 1
            self.playing = preview or bool(spec.get("play", False))
            self.trace.clear()
            self._trace()
            if old:
                old.close()

    def _trace(self):
        p = self.plant
        if len(p.cars) != 1:
            return
        c = p.cars[0]
        self.trace.append(
            [
                p.time,
                c.id,
                c.floor,
                round(c.pos, 6),
                c.goal,
                round(c.speed, 4),
                int(c.level),
                int(c.locked),
                round(c.door, 4),
                c.phase,
                c.load,
                " ".join(map(str, c.inside)),
                c.fault,
            ]
        )

    def advance(self, n):
        for _ in range(n):
            p = self.plant
            p.step()
            self._trace()
            if p.error or p.complete:
                self.playing = False
                break

    def loop(self):
        last = time.monotonic()
        remainder = 0
        epoch = None
        while not self.done.wait(0.015):
            now = time.monotonic()
            elapsed = min(now - last, 0.35)
            last = now
            with self.lock:
                if not self.playing or now - self.last > 3:
                    remainder = 0
                    continue
                if epoch != self.epoch:
                    epoch = self.epoch
                    remainder = 0
                remainder += elapsed * self.speed * 20
                if remainder >= 1:
                    try:
                        self.advance(int(remainder))
                    except Exception as ex:
                        self.playing = False
                        self.plant.error = str(ex)
                    remainder %= 1

    def state(self):
        with self.lock:
            self.last = time.monotonic()
            return {
                **self.plant.snapshot(),
                "playing": self.playing,
                "speed": self.speed,
                "epoch": self.epoch,
                "source": self.source,
                "spec": self.spec,
            }

    def experiment(self, op, body):
        spec = body.get("spec", {})
        with self.jobs:
            if self.job.get("state") == "running":
                raise ValueError("上一项试验尚未结束")
            self.cancel.clear()
            self.payload = None
            self.job = dict(state="running", kind=op, stage="正在校验输入")

        def stage(s):
            self.job = dict(state="running", kind=op, stage=s)

        def work():
            try:
                policy = spec.get("policy", "relay")
                if op == "test":
                    b, _, _ = guard(
                        {"building": {**spec.get("building", {}), "cars": 1}, "scene": "quiet"}
                    )
                    stage("正在逐项执行单梯验收")
                    result = acceptance(b, policy, self.registry, self.cancel.is_set)
                    payload = json.dumps(result, indent=2, ensure_ascii=False).encode()
                else:
                    if op == "snapshot":
                        with self.lock:
                            b = self.plant.b
                            rows = [
                                (p.at, p.origin, p.destination, p.kg) for p in self.plant.people
                            ]
                            source = self.source + " / 本轮名单快照，已忽略按键与故障"
                            policy = self.plant.policy
                    else:
                        b, rows, source = guard(spec)
                    result = evaluate(
                        b, rows, policy, self.registry, source, self.cancel.is_set, stage
                    )
                    payload = archive(result)
                    for key in ("candidate", "reference"):
                        r = result[key]
                        r.pop("passengers")
                        history = r["history"]
                        if len(history) > 1500:
                            r["history"] = history[:: len(history) // 1500 + 1] + [history[-1]]
                if self.cancel.is_set():
                    raise InterruptedError("试验已取消")
                with self.jobs:
                    self.payload = payload
                    self.job = dict(state="done", kind=op, result=result)
            except Exception as e:
                self.job = dict(state="error", kind=op, stage=str(e)[:300])

        threading.Thread(target=work, daemon=True).start()

    def post(self, body):
        op = body.get("op")
        if op in ("test", "grade", "snapshot"):
            self.experiment(op, body)
            return
        if op == "cancel":
            self.cancel.set()
            return
        if op == "configure":
            self.configure(body["spec"])
            return
        with self.lock:
            p = self.plant
            if op == "pause":
                self.playing = False
            elif op == "play":
                self.playing = True
            elif op == "step":
                self.playing = False
                self.advance(1)
            elif op == "reset":
                g = Plant(p.b, p.rows, p.policy, self.registry)
                self.plant = g
                self.playing = False
                self.epoch += 1
                self.trace.clear()
                self._trace()
                p.close()
            elif op == "speed" and body["speed"] in (1, 2, 5, 10, 20, 50):
                self.speed = body["speed"]
            elif op == "input":
                p.inject(body["command"])
            else:
                raise ValueError("未知操作")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def check_local(self):
        port = self.server.server_port
        hosts = [f"127.0.0.1:{port}", f"localhost:{port}"]
        origin = self.headers.get("Origin")
        if self.headers.get("Host") not in hosts or (
            origin and origin not in ["http://" + h for h in hosts]
        ):
            self.send_error(403)
            return False
        return True

    def respond(self, obj, mime="application/json", code=200, filename=None):
        data = (
            obj
            if isinstance(obj, bytes)
            else json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()
        )
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        if filename:
            self.send_header("Content-Disposition", 'attachment; filename="' + filename + '"')
        self.end_headers()
        try:
            self.wfile.write(data)
        except OSError:
            pass

    def do_GET(self):
        if not self.check_local():
            return
        lab = self.server.lab
        p = urlsplit(self.path).path
        if p in STATIC:
            f = WEB / STATIC[p]
            return self.respond(f.read_bytes(), TYPES[f.suffix])
        if p == "/api/state":
            return self.respond(lab.state())
        if p == "/download/v2-plugins":
            f = WEB.parent / "study" / "external" / "matched.csv"
            if not f.is_file():
                return self.send_error(404)
            return self.respond(
                f.read_bytes(), "text/csv; charset=utf-8", filename="OpenLiftLab-2.0-three-car.csv"
            )
        if p == "/api/v2/job":
            return self.respond(lab.research.job)
        if p in ("/api/v2/validation", "/download/v2-study"):
            study = WEB.parent / "study"
            if p.startswith("/download"):
                return self.respond(
                    (study / "measurements.csv").read_bytes(),
                    "text/csv; charset=utf-8",
                    filename="OpenLiftLab-2.0-measurements.csv",
                )
            return self.respond((study / "dashboard.json").read_bytes())
        if p == "/download/v2":
            with lab.research.lock:
                if lab.research.payload is None:
                    return self.respond({"error": "尚无科研报告"}, code=404)
                return self.respond(
                    lab.research.payload, "application/zip", filename="OpenLiftLab-2.0-report.zip"
                )
        if p == "/api/meta":
            return self.respond(
                dict(
                    scenes=SCENES,
                    policies={n: v for n, v in LABELS.items() if n != "custom" or lab.registry.cmd},
                    faults=FAULTS,
                )
            )
        if p == "/api/job":
            return self.respond(lab.job)
        if p == "/download/result":
            with lab.jobs:
                if lab.payload is None:
                    return self.respond({"error": "尚无结果"}, code=404)
                test = lab.job["kind"] == "test"
                return self.respond(
                    lab.payload,
                    "application/json" if test else "application/zip",
                    filename="acceptance.json" if test else "openlift-report.zip",
                )
        if p in ("/download/demand", "/download/trace"):
            with lab.lock:
                if p.endswith("trace"):
                    data = csv_bytes(TRACE, lab.trace)
                else:
                    data = schedule_csv(
                        (q.at, q.origin, q.destination, q.kg) for q in lab.plant.people
                    )
            return self.respond(data, "text/csv; charset=utf-8", filename=p.split("/")[-1] + ".csv")
        self.send_error(404)

    def do_POST(self):
        if not self.check_local():
            return
        if self.path not in ("/api/command", "/api/v2/run", "/api/v2/cancel"):
            return self.send_error(404)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 4_000_000 or self.headers.get_content_type() != "application/json":
                raise ValueError("仅接收小于 4 MB 的 JSON")
            obj = json.loads(self.rfile.read(n))
            if self.path == "/api/v2/run":
                self.server.lab.research.start(obj)
                return self.respond({"ok": True})
            if self.path == "/api/v2/cancel":
                self.server.lab.research.cancel.set()
                return self.respond({"ok": True})
            self.server.lab.post(obj)
            self.respond({"ok": True})
        except (
            ValueError,
            RuntimeError,
            TypeError,
            KeyError,
            AttributeError,
            OverflowError,
            OSError,
        ) as e:
            self.respond({"error": str(e)[:300]}, code=400)


def serve(registry, port, launch, research_page=False):
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as http:
        lab = http.lab = Lab(registry)
        url = f"http://127.0.0.1:{http.server_port}/"
        if research_page:
            url += "research.html"
        print("OpenLiftLab  " + url + "   Ctrl+C 停止", flush=True)
        threading.Thread(target=lab.loop, daemon=True).start()
        if launch:
            exe = (
                Path(os.environ.get("ProgramFiles", "C:/Program Files"))
                / "Citro Labs/ego lite/Application/ego.exe"
            )
            try:
                if exe.is_file():
                    subprocess.Popen([str(exe), url])
                else:
                    import webbrowser

                    webbrowser.open(url)
            except OSError:
                print("请使用浏览器打开上方地址")
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            lab.done.set()
            lab.cancel.set()
            lab.research.cancel.set()
            with lab.lock:
                lab.plant.close()
