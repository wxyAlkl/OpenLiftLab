"""Locked evaluations, single lift acceptance tests, and portable reports."""

from dataclasses import asdict, replace
from pathlib import Path
from math import ceil
import json
import io
import zipfile

from .engine import Plant
from .traffic import validate, signature, csv_bytes, schedule_csv

SCORE = "OpenLiftLab/1.0"
BASE = "collective"
CATEGORIES = {"wait": 30, "p95": 15, "long": 15, "trip": 20, "energy": 20}


def components(m, ref_wh):
    return dict(
        wait=30 / (1 + m["wait"] / 60),
        p95=15 / (1 + m["p95"] / 90),
        long=15 * (1 - m["long"] / m["total"]),
        trip=20 / (1 + m["trip"] / 120),
        energy=20 / (1 + m["wh"] / (4 * ref_wh)),
    )


def run_case(b, rows, policy, registry, base=None, stop=lambda: False, limit=None):
    if not rows or policy == "manual":
        raise ValueError("评分需要非空名单和自动控制器")
    g = Plant(b, rows, policy, registry)
    try:
        g.run(limit, stop)
        g.check()
        m = g.stats()
        valid = g.complete and not g.error and m["invalid"] == 0 and m["total"] == m["done"]
        reason = g.error or ("" if valid else "达到时限仍有未送达乘客、请求或未关门轿厢")
        points = components(m, base or m["wh"]) if valid else dict.fromkeys(CATEGORIES, 0)
        return dict(
            policy=policy,
            valid=valid,
            reason=reason,
            score=round(sum(points.values()), 2),
            points=points,
            metrics=m,
            end=g.time,
            cars=[c.view() for c in g.cars],
            history=g.history,
            passengers=[
                (
                    p.id,
                    p.at,
                    p.origin,
                    p.destination,
                    p.kg,
                    p.car,
                    p.board,
                    p.end,
                    round(p.board - p.at, 3) if p.board is not None else None,
                    round(p.end - p.board, 3) if p.end is not None else None,
                )
                for p in g.people
            ],
        )
    finally:
        g.close()


def evaluate(b, rows, policy, registry=None, source="本地输入", stop=lambda: False, progress=None):
    rows = validate(b, rows)
    if not rows:
        raise ValueError("请先选客流或导入文件")
    if progress:
        progress("正在运行顺向集选基准")
    ref = run_case(b, rows, BASE, registry, stop=stop)
    if not ref["valid"]:
        raise RuntimeError("基准未完成，不能评分")
    # Set a finite budget using only the reference, never the candidate's performance.
    deadline = ceil(
        ref["end"] + max(180, ref["end"] - rows[-1][0], 0.5 * (ref["end"] - rows[0][0]))
    )
    if progress:
        progress("正在运行参评控制器")
    run = run_case(b, rows, policy, registry, ref["metrics"]["wh"], stop, deadline)
    return dict(
        version=SCORE,
        building=asdict(b),
        source=source,
        signature=signature(b, rows),
        deadline=deadline,
        reference=ref,
        candidate=run,
        weights=CATEGORIES,
    )


def summary(report):
    return {
        **report,
        **{
            key: {n: v for n, v in report[key].items() if n not in ("passengers", "history")}
            for key in ("candidate", "reference")
        },
    }


def artifacts(report):
    files = {
        "report.json": json.dumps(
            summary(report), ensure_ascii=False, indent=2, allow_nan=False
        ).encode()
    }
    for key in ("reference", "candidate"):
        r = report[key]
        files[key + "_passengers.csv"] = csv_bytes(
            [
                "id",
                "time_s",
                "origin",
                "destination",
                "kg",
                "car",
                "board_s",
                "end_s",
                "wait_s",
                "ride_s",
            ],
            r["passengers"],
        )
        files[key + "_trace.csv"] = csv_bytes(["time_s", "waiting", "served", "wh"], r["history"])
    files["demand.csv"] = schedule_csv(p[1:5] for p in report["reference"]["passengers"])
    return files


def archive(report):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for k, v in artifacts(report).items():
            z.writestr(k, v)
    return data.getvalue()


def export(report, folder):
    p = Path(folder)
    p.mkdir(parents=True, exist_ok=True)
    for k, v in artifacts(report).items():
        (p / k).write_bytes(v)


def acceptance(b, policy, registry=None, stop=lambda: False):
    if policy == "manual":
        raise ValueError("自动验收需要选择控制算法")
    cfg = replace(b, cars=1, start=1)
    top = cfg.floors
    kg = min(75, cfg.capacity)
    mid = max(2, (top + 1) // 2)
    options = [
        ("内选与平层", "inside"),
        ("上行外呼与载客", "up"),
        ("下行外呼与返程", "down"),
        ("中途追加内选", "sequence"),
        ("光幕保护再开门", "beam"),
        ("门锁断开与恢复", "lock"),
        ("超载联锁与恢复", "overload"),
        ("满载分批运送", "split"),
    ]
    out = []
    for name, case in options:
        if stop():
            raise InterruptedError("实验已取消")
        rows = []
        if case == "up":
            rows = [(0, 1, top, kg)]
        if case == "down":
            rows = [(0, top, 1, kg)]
        if case == "split":
            rows = [(0, 1, top, cfg.capacity), (0, 1, top, kg)]
        g = Plant(cfg, rows, policy, registry)
        car = g.cars[0]
        injected = False
        cleared = False
        seen = []
        fault_time = 0
        reason = ""
        log = []
        try:
            if case in ("inside", "sequence"):
                g.inject(dict(action="select", car=1, floor=top))
            if case in ("beam", "lock", "overload"):
                g.inject(dict(action="call", floor=1, direction=1))
                if case != "beam":
                    g.inject(dict(action="select", car=1, floor=top))
                    g.inject(dict(action="fault", car=1, fault=case))
                    injected = True
            timeout = max(
                100,
                ceil(
                    7
                    * (
                        cfg.height * top / cfg.speed
                        + cfg.speed / cfg.accel
                        + 2 * cfg.door_time
                        + cfg.dwell
                        + 10
                    )
                ),
            )
            while g.time < timeout and not g.error:
                if g.tick % 200 == 0 and stop():
                    raise InterruptedError("实验已取消")
                if case == "sequence" and not injected and car.phase == "run":
                    g.inject(dict(action="select", car=1, floor=mid if mid != top else 1))
                    injected = True
                if case == "beam" and not injected and car.phase == "closing":
                    g.inject(dict(action="fault", car=1, fault="beam"))
                    injected = True
                    fault_time = g.time
                if injected and case in ("beam", "lock", "overload") and not cleared:
                    if car.phase == "run":
                        reason = "联锁期间发生运行"
                        break
                    if g.time - fault_time >= max(2, cfg.door_time * 2) and car.phase == "open":
                        g.inject(dict(action="fault", car=1, fault=""))
                        cleared = True
                        if case == "beam":
                            g.inject(dict(action="select", car=1, floor=top))
                before = car.phase
                g.step()
                if before != car.phase:
                    log.append([g.time, car.floor, car.phase])
                    if car.phase == "open":
                        seen.append(car.floor)
                if g.complete:
                    break
            g.check()
            ok = g.complete and not reason and not g.error and top in seen
            if case == "sequence":
                ok = ok and injected and (mid if mid != top else 1) in seen
            if case in ("beam", "lock", "overload"):
                ok = ok and cleared and (case != "beam" or g.reopen > 0)
            if case == "split":
                ok = ok and seen.count(top) >= 2
            out.append(
                dict(
                    name=name,
                    ok=ok,
                    seconds=g.time,
                    visits=seen[:24],
                    trace=log[:120],
                    reason="" if ok else (reason or g.error or "到站顺序、联锁或完成条件未通过"),
                )
            )
        finally:
            g.close()
    return dict(
        passed=sum(x["ok"] for x in out),
        total=len(out),
        checks=out,
        building=asdict(cfg),
        policy=policy,
    )
