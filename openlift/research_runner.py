"""Common runner for the local dashboard, one-off CLI and matched multi-seed evaluation."""

import json
import sys
from dataclasses import asdict
from pathlib import Path
import threading


from .traffic import Building, SCENES as ORIGINAL, inputs
from .research_cases import BASE, POLICIES, NAMES, SCENES, make_rows, design, scenario
from .research_meter import pair
from .research_scoring import DEFAULT_AXES, read_model
from .research import assess, archive, files, to_json, panel, long_csv


def prepare(spec, directory=None):
    name = spec.get("scene", "pulse")
    if name in ("lunch", "stress"):
        b = Building(**spec.get("building", {}))
        seed = spec.get("seed", 25)
        n = spec.get("count", 120)
        t = spec.get("duration", 360)
        if (
            type(n) is not int
            or n < 1
            or type(seed) is not int
            or type(t) not in (int, float)
            or not 0 < t < float("inf")
        ):
            raise ValueError("人数、种子或时段有误")
        if name == "stress":
            n = round(n * 1.4)
            t = t * 0.65
        return (
            b,
            make_rows(b, name, n, seed, t),
            f"{SCENES[name]} / 种子 {seed}，实际 {n} 人，{t:g} s",
        )
    if name == "s16" and directory:
        from .s16 import rebuild

        b = Building(**spec.get("building", {}))
        rows, label = rebuild(b, spec.get("seed", 25), directory)
        return b, rows, label
    if name == "quiet" or name not in ORIGINAL:
        raise ValueError("请指定非空客流")
    return inputs(spec)


def selected(reg, policies):
    if not isinstance(policies, (list, tuple)) or not all(isinstance(k, str) for k in policies):
        raise ValueError("算法列表格式有误")
    candidates = list(dict.fromkeys([BASE, *policies]))
    if len(candidates) < 2 or any(
        k not in POLICIES and not (k == "custom" and reg.cmd) for k in candidates
    ):
        raise ValueError("至少选择一种已注册的非基准算法")
    return candidates


def single(
    spec,
    reg,
    methods,
    directory=None,
    stop=lambda: False,
    progress=None,
    axes=DEFAULT_AXES,
    web=False,
):
    policies = selected(reg, methods)
    b, rows, label = prepare(spec, directory)
    if web and (len(rows) > 20000 or (rows and rows[-1][0] > 604800)):
        raise ValueError("网页单批上限为 2 万人、7 天")
    result, measurements = assess(b, rows, policies, reg, label, stop, progress, axes)
    return result, files(result, measurements, rows)


def suite(reg, methods, directory=None, subset=None, repeat=None, progress=None):
    """Each study is re-run; there is no lookup of previously published performance."""
    policies = selected(reg, methods)
    model = read_model()
    results = []
    if repeat:
        spec, count = repeat
        if count < 2 or spec.get("scene") == "csv":
            raise ValueError("重复试验至少两批，仅适用于有随机种子的场景")
        from .traffic import signature

        def stream():
            for i in range(count):
                s = {**spec, "seed": spec["seed"] + i}
                b, rows, _ = prepare(s, directory)
                yield (
                    dict(
                        scene=s["scene"],
                        seed=s["seed"],
                        scale=f"{b.cars}x{b.floors}",
                        requested_count=s.get("count"),
                        requested_duration=s.get("duration"),
                    ),
                    b,
                    rows,
                    signature(b, rows),
                )
    else:

        def stream():
            for spec in design("test"):
                if subset and spec["cars"] != subset:
                    continue
                yield spec, *scenario(spec, directory)

    for case, b, rows, digest in stream():
        if progress:
            progress(case)
        raw = pair(b, rows, policies, reg)
        if raw["signature"] != digest:
            raise ValueError("名单不一致")
        results.append({**case, **raw})
    if not results:
        raise ValueError("验证集没有该规模")
    stats = panel(results, model)
    return stats, {
        "summary.json": to_json(stats),
        "model.json": to_json(model),
        "metrics.csv": long_csv(results, model),
        "runs.jsonl": b"".join(
            json.dumps(x, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
            + b"\n"
            for x in results
        ),
    }


def cli(args, reg):
    if args.policy and args.policies:
        raise ValueError("请选择 --policy 或 --policies")
    if args.suite_cars is not None and (not args.suite or args.suite_cars not in (2, 3, 5)):
        raise ValueError("--suite-cars 仅可在 --suite 下选择 2、3 或 5")
    if args.suite and args.csv:
        raise ValueError("固定套件不能另传 CSV")
    if args.axes and (args.suite or args.repeat is not None):
        raise ValueError("--axes 仅用于单批")
    if args.repeat is not None and args.repeat < 2:
        raise ValueError("--repeat 至少为 2")
    if args.policies:
        methods = [x.strip() for x in args.policies.split(",")]
    elif args.policy:
        methods = [args.policy]
    else:
        methods = [*POLICIES] + (["custom"] if reg.cmd else [])
    b = Building(**{k: getattr(args, k) for k in asdict(Building())})
    spec = dict(
        scene="csv" if args.csv else args.scene,
        building=asdict(b),
        count=args.count,
        duration=args.duration,
        seed=args.seed,
        csv=args.csv.read_text(encoding="utf-8-sig") if args.csv else "",
    )
    if args.suite or args.repeat is not None:
        result, data = suite(
            reg,
            methods,
            args.data_dir,
            args.suite_cars,
            (spec, args.repeat) if args.repeat else None,
            lambda s: print(s["scene"], s["seed"], file=sys.stderr, flush=True),
        )
        board = result["overall"]
    else:
        axes = [s.strip() for s in args.axes.split(",")] if args.axes else DEFAULT_AXES
        board, data = single(spec, reg, methods, args.data_dir, axes=axes)
    folder = Path(args.out)
    # The default V1 export lives in output/. Avoid overwriting it.
    if folder == Path("output"):
        folder = folder / "research"
    folder.mkdir(parents=True, exist_ok=True)
    for filename, content in data.items():
        (folder / filename).write_bytes(content)
    print(json.dumps(board, ensure_ascii=False, indent=2, allow_nan=False))
    return int(any(not s["valid"] for s in board["scores"].values()))


class ResearchSession:
    """Independent of the V1 live and score slots. Never accept code or local paths via HTTP."""

    def __init__(self, reg):
        self.reg = reg
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.job = {"state": "idle"}
        self.payload = None

    def start(self, data):
        spec = data["spec"]
        b = Building(**spec.get("building", {}))
        if b.cars > 128 or b.floors > 500 or spec.get("count", 0) > 20000:
            raise ValueError("网页资源上限 128 梯、500 层、2 万人")
        methods = selected(self.reg, data["policies"])
        with self.lock:
            if self.job["state"] == "running":
                raise ValueError("已有科研试验在运行")
            self.cancel.clear()
            self.job = dict(state="running", stage="读取并校验名单")
            self.payload = None

        def progress(name, arm, i, n):
            label = "正常" if arm == "normal" else "检修"
            self.job = dict(state="running", stage=f"{i + 1}/{n}　{NAMES[name]}　{label}")

        def work():
            try:
                result, out = single(
                    spec, self.reg, methods, stop=self.cancel.is_set, progress=progress, web=True
                )
                payload = archive(out)
                with self.lock:
                    if self.cancel.is_set():
                        raise InterruptedError("试验已取消")
                    self.payload = payload
                    self.job = dict(state="done", result=result)
            except Exception as e:
                self.job = dict(state="error", stage=str(e)[:300])

        threading.Thread(target=work, daemon=True).start()
