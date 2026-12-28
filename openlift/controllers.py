"""Reference controllers and a newline-delimited JSON boundary for local algorithms."""

import json
import os
import subprocess
import sys
from queue import Queue, Empty
from threading import Thread
from pathlib import Path

LABELS = {
    "collective": "顺向集选",
    "nearest": "最近空梯",
    "relay": "高峰增援",
    "manual": "手动控制",
    "custom": "我的算法",
}


class Reference:
    def __init__(self, kind):
        self.kind = kind

    def close(self):
        pass

    def decide(self, obs):
        if self.kind == "manual":
            return []
        out = []
        cars = [c for c in obs["cars"] if c["available"]]
        idle = [c for c in cars if c["phase"] == "idle" and c["locked"]]
        free = [c for c in idle if not c["inside"]]
        calls = sorted(obs["calls"], key=lambda h: (-h["age"], h["floor"], h["direction"]))

        # No unboarded destination is exposed, even to reference controllers.
        def covers(c, h):
            f, d = h["floor"], h["direction"]
            if c["kg"] + h["first_kg"] > c["capacity"]:
                return False
            if c["phase"] == "run":
                return c["goal"] == f and c["pickup"] == d
            return c["phase"] in ("opening", "open") and c["floor"] == f and c["pickup"] in (0, d)

        covered = {(h["floor"], h["direction"]): sum(covers(c, h) for c in cars) for h in calls}
        for c in idle:
            if not c["inside"]:
                continue
            f = c["floor"]
            d = c["direction"] or 1
            dest = min(c["inside"], key=lambda v: ((v - f) * d < 0, abs(v - f)))
            d = 1 if dest > f else -1 if dest < f else d
            if self.kind != "nearest":
                for h in calls:
                    v = h["floor"]
                    k = v, h["direction"]
                    if (
                        (v - f) * d > 0
                        and abs(v - f) < abs(dest - f)
                        and d == k[1]
                        and not covered[k]
                        and c["kg"] + h["first_kg"] <= c["capacity"]
                    ):
                        dest = v
            if (dest, d) in covered:
                covered[dest, d] += 1
            out.append(
                {
                    "car": c["id"],
                    "target": dest,
                    "direction": d if 1 <= dest + d <= obs["building"]["floors"] else 0,
                }
            )

        def dispatch(h):
            v, d = h["floor"], h["direction"]
            c = min(free, key=lambda c: (abs(c["floor"] - v), c["stops"], c["id"]))
            free.remove(c)
            covered[v, d] += 1
            out.append({"car": c["id"], "target": v, "direction": d})

        pending = [h for h in calls if not covered[h["floor"], h["direction"]]]
        while pending and free:

            def rank(h):
                dist = min(abs(c["floor"] - h["floor"]) for c in free)
                return (
                    dist
                    if self.kind == "nearest"
                    else dist - 0.65 * h["age"] - min(h["count"], 10) * 0.28
                )

            h = min(pending, key=rank)
            pending.remove(h)
            dispatch(h)
        if self.kind == "relay":
            for h in calls:
                k = h["floor"], h["direction"]
                while free and h["count"] * 75 > covered[k] * obs["building"]["capacity"]:
                    dispatch(h)
        return out


class Remote:
    """Supervise a trusted local controller. This is process isolation, not a sandbox."""

    def __init__(self, cmd, timeout):
        self.timeout = timeout
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,
            bufsize=-1,
            env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"},
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.inbox = Queue(1)
        self.responses = Queue(1)
        self.sent = False
        self.worker = Thread(target=self._io, daemon=True)
        self.worker.start()

    def _io(self):
        try:
            while True:
                line = self.inbox.get()
                if line is None:
                    return
                self.proc.stdin.write(line)
                self.proc.stdin.flush()
                reply = self.proc.stdout.readline(1024 * 1024 + 1)
                if not reply or not reply.endswith(b"\n"):
                    raise ValueError("控制器已退出或输出超过 1 MiB")
                self.responses.put(json.loads(reply))
        except (OSError, ValueError) as ex:
            self.responses.put({"error": str(ex)})

    def decide(self, obs):
        self.inbox.put_nowait((json.dumps(obs, separators=(",", ":")) + "\n").encode())
        try:
            v = self.responses.get(timeout=self.timeout if self.sent else max(8, self.timeout))
        except Empty as ex:
            self.close()
            raise ValueError("自定义控制器响应超时") from ex
        self.sent = True
        if isinstance(v, dict) and "error" in v:
            raise ValueError("自定义控制器错误：" + str(v["error"])[:250])
        return v

    def close(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait(timeout=4)
        if self.worker.is_alive() and self.inbox.empty():
            self.inbox.put_nowait(None)
        self.worker.join(timeout=1)
        self.proc.stdin.close()
        self.proc.stdout.close()


class Registry:
    def __init__(self, plugin=None, program=None, timeout=2.0):
        self.cmd = None
        self.timeout = timeout
        if plugin:
            p = Path(plugin).resolve()
            if not p.is_file():
                raise ValueError("找不到 Python 插件")
            self.cmd = (
                [sys.executable]
                + (
                    []
                    if getattr(sys, "frozen", False)
                    else ["-B", str(Path(__file__).resolve().parents[1] / "run.py")]
                )
                + ["worker", str(p)]
            )
        elif program:
            self.cmd = [str(Path(program).resolve())]

    def create(self, name):
        if name == "custom":
            if not self.cmd:
                raise ValueError("请在启动时指定 --plugin 或 --program")
            return Remote(self.cmd, self.timeout)
        if name not in LABELS:
            raise ValueError("策略不存在")
        return Reference(name)


def worker(path):
    import runpy
    import contextlib

    channel = sys.stdout
    sys.path.insert(0, str(Path(path).parent))
    # Redirect ordinary plugin prints to stderr so the wire stays unambiguous.
    with contextlib.redirect_stdout(sys.stderr):
        try:
            mod = runpy.run_path(path)
            decide = mod["Controller"]().decide if "Controller" in mod else mod["decide"]
            for line in sys.stdin:
                result = decide(json.loads(line))
                print(
                    json.dumps(result, allow_nan=False, separators=(",", ":")),
                    file=channel,
                    flush=True,
                )
        except Exception as ex:
            print(json.dumps({"error": f"{type(ex).__name__}: {ex}"}), file=channel, flush=True)
