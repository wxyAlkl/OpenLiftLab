"""Shared V2.0 experimental design. V1 dispatch and CSV generation remain unchanged."""

from random import Random
from .traffic import Building, generate, validate, signature
from .controllers import Reference, LABELS

POLICIES = ("collective", "nearest", "relay", "fifo", "zone", "pool")
NAMES = {**LABELS, "fifo": "先到先服务", "zone": "软分区", "pool": "短时合乘"}
MIX = {"up": 15, "down": 15, "lunch": 10, "mixed": 10, "pulse": 15, "stress": 15, "s16": 10}
SCENES = {
    "up": "上行高峰",
    "down": "下行高峰",
    "lunch": "午间餐厅",
    "mixed": "层间混合",
    "pulse": "五波突发",
    "stress": "持续过载",
    "s16": "S16 调查分布重建",
}
SCALES = ((2, 6, 60, 240), (3, 10, 120, 360), (5, 18, 200, 540))
REPEATS = {"fit": 10, "test": 8}
BASE = "collective"


class Experimental:
    """Three deliberately different comparators, using the same frame as plugins."""

    def __init__(self, kind):
        self.kind = kind

    def close(self):
        pass

    def decide(self, frame):
        kind = self.kind
        out = []
        live = [c for c in frame["cars"] if c["available"]]
        free = []
        covered = set()
        for c in live:
            if c["phase"] == "run" and c["pickup"]:
                covered.add((c["goal"], c["pickup"]))
            elif c["phase"] in ("open", "opening") and c["pickup"] and c["kg"] < c["capacity"]:
                covered.add((c["floor"], c["pickup"]))
            if c["phase"] != "idle" or not c["locked"]:
                continue
            if not c["inside"]:
                free.append(c)
                continue
            f = c["floor"]
            way = c["direction"] or 1
            stop = min(c["inside"], key=lambda x: ((x - f) * way < 0, abs(x - f)))
            out.append({"car": c["id"], "target": stop})
        b = frame["building"]
        for h in sorted(frame["calls"], key=lambda h: (-h["age"], h["floor"], h["direction"])):
            if not free:
                break
            f = h["floor"]
            d = h["direction"]
            if (f, d) in covered:
                continue
            if kind == "pool" and 0 < h["count"] < 3 and h["age"] < 4:
                continue

            def cost(c):
                distance = abs(c["floor"] - f)
                if kind == "zone":
                    center = 1 + (c["id"] - 0.5) * (b["floors"] - 1) / b["cars"]
                    distance += 1.25 * abs(f - center)
                return (distance, c["stops"], c["id"])

            choice = min(free, key=cost)
            free.remove(choice)
            out.append({"car": choice["id"], "target": f, "direction": d})
        return out


def controller(name, registry):
    if name in POLICIES[:3]:
        return Reference(name)
    if name in POLICIES[3:]:
        return Experimental(name)
    if name == "custom" and registry is not None:
        return registry.create(name)
    raise ValueError("科研评测需要已注册的自动控制器")


def make_rows(b, scene, n, seed, seconds):
    if scene == "lunch":
        rng = Random(seed)
        rows = []
        hub = max(2, b.floors // 3)
        for _ in range(n):
            a = rng.choice([f for f in range(1, b.floors + 1) if f != hub])
            t = rng.random() * seconds
            origin, dest = (
                (a, hub) if rng.random() < (0.85 if t < seconds / 2 else 0.15) else (hub, a)
            )
            rows.append((t, origin, dest, min(b.capacity, rng.randint(48, 104))))
        return validate(b, rows)
    if scene == "stress":
        return generate(b, "mixed", n, seed, seconds)
    return generate(b, scene, n, seed, seconds)


def design(split):
    count = REPEATS[split]
    for scale, (cars, floors, n, duration) in enumerate(SCALES):
        for index, scene in enumerate(MIX):
            if scene == "s16":
                continue
            for rep in range(count):
                seed = (100000 if split == "fit" else 200000) + scale * 10000 + index * 100 + rep
                yield dict(
                    split=split,
                    scene=scene,
                    scale=f"{cars}x{floors}",
                    seed=seed,
                    cars=cars,
                    floors=floors,
                    count=round(n * 1.4) if scene == "stress" else n,
                    seconds=duration * 0.65 if scene == "stress" else duration,
                )
    if split == "test":
        for rep in range(count):
            yield dict(
                split=split,
                scene="s16",
                scale="3x9",
                seed=300000 + rep,
                cars=3,
                floors=9,
                count=939,
                seconds=31500,
            )


def scenario(spec, directory=None):
    b = Building(cars=spec["cars"], floors=spec["floors"])
    if spec["scene"] == "s16":
        from .s16 import rebuild

        rows, _ = rebuild(b, spec["seed"], directory)
    else:
        rows = make_rows(b, spec["scene"], spec["count"], spec["seed"], spec["seconds"])
    if len(rows) != spec["count"]:
        raise ValueError("客流样本量不匹配")
    return b, rows, signature(b, rows)
