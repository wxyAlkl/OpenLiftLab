"""Command line entry point. Run python -m openlift -h for options."""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from openlift.controllers import Registry, LABELS, worker
from openlift.traffic import Building, SCENES, inputs, schedule_csv
from openlift.evaluate import evaluate, export, acceptance, summary


def main(argv=None):
    # Pipe output is also consumed by scripts and the JSONL worker.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and not stream.isatty() and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "worker":
        worker(argv[1])
        return 0
    p = argparse.ArgumentParser(prog="openlift")
    p.add_argument(
        "task",
        choices=("serve", "score", "research", "test", "generate", "s16"),
        nargs="?",
        default="serve",
    )
    p.add_argument("--port", type=int, default=8771)
    p.add_argument("--open", action="store_true", help="启动时打开浏览器")
    p.add_argument("--no-open", action="store_true")
    for name, default in asdict(Building()).items():
        p.add_argument("--" + name.replace("_", "-"), type=type(default), default=default)
    p.add_argument("--scene", choices=list(SCENES) + ["lunch", "stress"], default="pulse")
    p.add_argument("--research-page", action="store_true", help="服务启动时打开 V2 科研评测页")
    p.add_argument("--policies", help="V2 逗号分隔的算法列表。始终包括顺向集选")
    p.add_argument("--axes", help="V2 指定单批 Pareto 指标名，以逗号分隔")
    study = p.add_mutually_exclusive_group()
    study.add_argument("--repeat", type=int, help="V2 连续种子重复评测次数")
    study.add_argument("--suite", action="store_true", help="V2 重跑 152 批固定验证集")
    p.add_argument("--suite-cars", type=int, help="仅重跑指定梯数的固定验证批次")
    p.add_argument("--csv", type=Path)
    p.add_argument("--data-dir", type=Path, help="s16 离线读取两个指定工作簿")
    p.add_argument("--count", type=int, default=200)
    p.add_argument("--seed", type=int, default=25)
    p.add_argument("--duration", type=float, default=720)
    p.add_argument("--policy", choices=list(LABELS))
    p.add_argument("--out", type=Path, default=Path("output"))
    p.add_argument("--timeout", type=float, default=2.0)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--plugin", type=Path, help="显式启动可信的 Python 控制器")
    g.add_argument("--program", type=Path, help="显式启动本地 JSONL 控制器")
    args = p.parse_args(argv)
    try:
        if not 0 < args.timeout <= 120:
            raise ValueError("超时范围 (0,120] 秒")
        reg = Registry(args.plugin, args.program, args.timeout)
        policy = args.policy or ("custom" if reg.cmd else "relay")
        if args.task == "serve":
            from openlift.server import serve

            serve(
                reg,
                args.port,
                not args.no_open and (args.open or getattr(sys, "frozen", False)),
                args.research_page,
            )
            return 0
        if args.task == "research":
            from openlift.research_runner import cli

            return cli(args, reg)
        if (
            args.policies
            or args.axes
            or args.repeat is not None
            or args.suite
            or args.suite_cars is not None
            or args.scene in ("lunch", "stress")
        ):
            p.error("这些选项只用于 research。原 score 仍采用 V1.0。")
        b = Building(**{k: getattr(args, k) for k in asdict(Building())})
        if args.task == "test":
            result = acceptance(b, policy, reg)
            args.out.mkdir(parents=True, exist_ok=True)
            (args.out / "test.json").write_text(
                json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            for row in result["checks"]:
                print("PASS" if row["ok"] else "FAIL", row["name"], row["seconds"], row["reason"])
            return int(result["passed"] != result["total"])
        if args.task == "s16" or (args.scene == "s16" and args.data_dir):
            from openlift.s16 import rebuild

            rows, label = rebuild(b, args.seed, args.data_dir)
        else:
            b, rows, label = inputs(
                dict(
                    scene="csv" if args.csv else args.scene,
                    building=asdict(b),
                    seed=args.seed,
                    count=args.count,
                    duration=args.duration,
                    csv=args.csv.read_text(encoding="utf-8-sig") if args.csv else "",
                )
            )
        if args.task in ("generate", "s16"):
            args.out.mkdir(parents=True, exist_ok=True)
            (args.out / "demand.csv").write_bytes(schedule_csv(rows))
            print(label, len(rows))
            return 0
        result = evaluate(b, rows, policy, reg, label)
        export(result, args.out)
        print(json.dumps(summary(result), indent=2, ensure_ascii=False))
        return int(not result["candidate"]["valid"])
    except (OSError, TypeError, RuntimeError, ValueError) as e:
        p.error(str(e))


if __name__ == "__main__":
    sys.exit(main())
