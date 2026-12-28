"""Reproducible input boundary. Only the plant owns future arrivals and destinations."""

import csv
import io
import math
from dataclasses import dataclass, asdict
from random import Random
from datetime import datetime
from hashlib import sha256
import json

SCENES = {
    "up": "上班高峰",
    "down": "下班高峰",
    "mixed": "层间混合",
    "pulse": "五波突发",
    "day": "办公日缩时",
    "quiet": "空载调试",
    "csv": "逐人 CSV",
    "s16": "S16 实测分布重建",
}


@dataclass(frozen=True)
class Building:
    cars: int = 3
    floors: int = 10
    capacity: int = 800
    speed: float = 2.5
    height: float = 3.42
    accel: float = 1.2
    dwell: float = 2.2
    door_time: float = 0.85
    start: int = 1

    def __post_init__(self):
        for k, low in [("cars", 1), ("floors", 2), ("capacity", 1), ("start", 1)]:
            v = getattr(self, k)
            if type(v) is not int or v < low:
                raise ValueError(f"{k} 必须是 ≥ {low} 的整数")
        if self.start > self.floors:
            raise ValueError("起始层越界")
        for k, lo, hi in [
            ("speed", 0.1, 30),
            ("accel", 0.1, 6),
            ("height", 2, 12),
            ("dwell", 0.5, 30),
            ("door_time", 0.2, 8),
        ]:
            v = getattr(self, k)
            if type(v) not in (int, float) or not lo <= v <= hi:
                raise ValueError(f"{k} 范围为 {lo}–{hi}")
            object.__setattr__(self, k, float(v))


def trip(b, t, a, d, kg):
    if type(t) not in (int, float) or not math.isfinite(t) or t < 0:
        raise ValueError("时间须为非负有限秒数")
    if any(type(x) is not int or not 1 <= x <= b.floors for x in (a, d)) or a == d:
        raise ValueError("起止楼层必须在大楼范围内且不同")
    if type(kg) is not int or not 1 <= kg <= b.capacity:
        raise ValueError("体重必须是正整数且不超过单梯容量")
    return (round(float(t), 3), a, d, kg)


def validate(b, rows):
    return tuple(sorted((trip(b, *r) for r in rows), key=lambda r: r[0]))


def parse_csv(text, b):
    if not isinstance(text, str):
        raise ValueError("CSV 需要 UTF-8 文本")
    lines = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    cols = set(lines.fieldnames or [])
    key = next((k for k in ("time_s", "time_ms", "timestamp", "到达秒") if k in cols), None)
    a, d, k = (
        ("出发层", "目标层", "重量kg") if "出发层" in cols else ("origin", "destination", "kg")
    )
    if not key or not {a, d} <= cols:
        raise ValueError("需要 time_s,origin,destination,kg，也可用 time_ms 或 ISO 8601 timestamp")
    start = None
    rows = []
    missing = 0
    for n, r in enumerate(lines, 2):
        try:
            if key == "timestamp":
                dt = datetime.fromisoformat(r[key].replace("Z", "+00:00"))
                if start is None:
                    start = dt
                t = (dt - start).total_seconds()
            else:
                t = float(r[key]) / (1000 if key == "time_ms" else 1)
            w = r.get(k) or "75"
            missing += int(not r.get(k))

            def whole(x):
                val = float(x)
                if not val.is_integer():
                    raise ValueError("楼层和载重应为整数")
                return int(val)

            rows.append((t, whole(r[a]), whole(r[d]), whole(w)))
        except (ValueError, OverflowError, TypeError, AttributeError) as e:
            raise ValueError(f"CSV 第 {n} 行格式错误") from e
    if not rows:
        raise ValueError("CSV 没有乘客")
    offset = min(r[0] for r in rows) if start else 0
    valid = []
    for n, (t, a, d, w) in enumerate(rows, 2):
        try:
            valid.append(trip(b, t - offset, a, d, w))
        except ValueError as e:
            raise ValueError(f"CSV 第 {n} 行，{e}") from e
    return validate(b, valid), f"本地逐人 CSV，{missing} 人按 75 kg 补重。" + (
        "以最早时间为零点。" if start else ""
    )


def generate(b, scene="up", n=200, seed=25, duration=720):
    if scene not in SCENES or scene in ("csv", "s16"):
        raise ValueError("请提供客流数据")
    if (
        type(n) is not int
        or n < 1
        or type(seed) is not int
        or type(duration) not in (int, float)
        or not math.isfinite(duration)
        or duration <= 0
    ):
        raise ValueError("人数、种子或时长有误")
    if scene == "quiet":
        return ()
    rnd = Random(seed)
    rows = []
    for i in range(n):
        t = rnd.random() * duration
        a, d = rnd.sample(range(1, b.floors + 1), 2)
        if scene == "pulse":
            t = (i * 5 // n) * duration / 5 + rnd.random() * min(4, duration / 8)
        typ = (
            scene
            if scene != "day"
            else ("up" if t < duration * 0.32 else "mixed" if t < duration * 0.72 else "down")
        )
        if typ == "pulse" or (typ in ("up", "down") and rnd.random() < 0.9):
            a, d = 1, rnd.randint(2, b.floors)
            if typ == "down":
                a, d = d, a
        rows.append((t, a, d, min(b.capacity, rnd.randint(48, 104))))
    return validate(b, rows)


def inputs(spec):
    b = Building(**spec.get("building", {}))
    scene = spec.get("scene", "up")
    if scene == "csv":
        rows, label = parse_csv(spec.get("csv", ""), b)
    elif scene == "s16":
        from .s16 import rebuild

        rows, label = rebuild(b, spec.get("seed", 25))
    else:
        rows = generate(
            b, scene, spec.get("count", 200), spec.get("seed", 25), spec.get("duration", 720)
        )
        label = "合成 / " + SCENES[scene]
        if scene != "quiet":
            label += f" / 种子 {spec.get('seed', 25)}，时段 {spec.get('duration', 720):g} s"
    return b, rows, label


def csv_bytes(headers, rows):
    f = io.StringIO(newline="")
    w = csv.writer(f)
    w.writerow(headers)
    w.writerows(rows)
    return f.getvalue().encode("utf-8-sig")


def schedule_csv(rows):
    return csv_bytes(("time_s", "origin", "destination", "kg"), rows)


def signature(b, rows):
    blob = json.dumps([asdict(b), rows], separators=(",", ":"), sort_keys=True)
    return sha256(blob.encode()).hexdigest()
