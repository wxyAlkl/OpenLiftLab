"""V2 paired measurements. No V2 scoring coefficients enter the controller or plant."""

from dataclasses import asdict
from math import ceil, sqrt, isfinite
from statistics import fmean
from time import perf_counter_ns

from .engine import Car, Plant, DT
from .research_cases import BASE, controller
from .traffic import validate, signature


def quantile_rank(values, q):
    return sorted(values)[max(0, ceil(q * len(values)) - 1)]


def cvar95(values):
    """Mean of exactly the worst 5% of empirical mass, including fractional boundary."""
    if not values:
        raise ValueError("empty distribution")
    seq = sorted(values, reverse=True)
    whole, rem = divmod(len(seq), 20)
    return (20 * sum(seq[:whole]) + rem * seq[whole]) / len(seq)


def peak_end(rows):
    # First maximum of rolling (t-30,t] within this demand, not a policy-specific queue.
    left = 0
    best = 0
    for i, row in enumerate(rows):
        while row[0] - rows[left][0] >= 30:
            left += 1
        if i - left + 1 > best:
            best = i - left + 1
            end = row[0]
    return end


class Timed:
    def __init__(self, reg):
        self.reg = reg
        self.samples = []

    def create(self, name):
        self.target = controller(name, self.reg)
        return self

    def decide(self, frame):
        start = perf_counter_ns()
        try:
            return self.target.decide(frame)
        finally:
            self.samples.append((perf_counter_ns() - start) / 1e6)

    def close(self):
        self.target.close()

    def timing(self):
        hot = self.samples[1:] or self.samples or [0.0]
        return dict(
            calls=len(self.samples),
            first_ms=self.samples[0] if self.samples else 0.0,
            mean_ms=fmean(hot),
            p99_ms=quantile_rank(hot, 0.99),
            max_ms=max(self.samples or [0.0]),
        )


class MeteredCar(Car):
    empty = 0.0
    useless = 0
    exchanged = False

    def step(self):
        old = self.distance
        if self.phase == "run" and (not self.locked or self.load > self.config.capacity):
            raise RuntimeError("unsafe travel")
        ev = super().step()
        if self.load == 0:
            self.empty += self.distance - old
        if ev == "到站" and self.phase == "idle":
            self.useless += 1
        if ev == "开门到位":
            self.exchanged = False
        if ev == "关门到位" and not self.exchanged:
            self.useless += 1
        if (self.door or self.phase in ("open", "opening", "closing")) and not self.level:
            raise RuntimeError("door outside a landing")
        if self.load > self.config.capacity:
            raise RuntimeError("overload")
        return ev


class MeteredPlant(Plant):
    def _transfer(self, c):
        before = c.served, len(c.riders)
        super()._transfer(c)
        if (c.served, len(c.riders)) != before:
            c.exchanged = True


def audit(g):
    """Always active, including python -O. Check identity as well as population."""
    g.check()
    if not g.complete or len(g.finished) != len(g.rows) or g.error or g.invalid:
        raise ValueError(g.error or "超过时限或未完成全部运送和关门")
    if sorted(p.id for p in g.finished) != list(range(1, len(g.rows) + 1)):
        raise ValueError("人数核对失败")
    for p in g.people:
        if (p.at, p.origin, p.destination, p.kg) != g.rows[p.id - 1]:
            raise ValueError("名单改变")
        if not (p.at <= p.board <= p.end <= g.time and 1 <= p.car <= g.b.cars):
            raise ValueError("乘客时序不合法")
    if any(not c.locked or not c.level or c.load or c.riders for c in g.cars):
        raise ValueError("终态异常")


def fault_window(rows):
    begin = ceil(rows[0][0] * 20 - 1e-9)
    return begin, begin + 1200


def measure(b, rows, policy, reg, fault, stop, deadline=None, detail=False):
    timed = Timed(reg)
    g = None
    try:
        g = MeteredPlant(b, rows, policy, timed)
        g.cars = [MeteredCar(i + 1, float(b.start), b) for i in range(b.cars)]
        on, off = fault_window(rows)
        if fault:
            if on:
                g.skip(on)
            if g.tick != on:
                raise ValueError("未到检修窗口")
            g.inject(dict(action="fault", car=1, fault="service"))
            g.run((off - 0.25) / 20, stop)
            if g.error:
                raise ValueError(g.error)
            if g.tick != off or g.cars[0].distance:
                raise ValueError("检修不可移动")
            g.inject(dict(action="fault", car=1, fault=""))
        g.run(deadline, stop)
        audit(g)
        m = g.stats()
        waits = [round(p.board - p.at, 3) for p in g.people]
        t = peak_end(rows)
        release = off / 20
        exposed = [p for p in g.people if p.at < release]
        direct = sum(abs(x[1] - x[2]) * b.height for x in rows)
        empty = sum(c.empty for c in g.cars)
        useless = sum(c.useless for c in g.cars)
        # Equalize metering time *after* completion with exactly the idle/sleep dynamics.
        if deadline is None:
            deadline = ceil(
                g.time + max(180, g.time - rows[-1][0], 2 * b.floors * b.height / b.speed + 60)
            )
        gap = ceil(20 * deadline) - g.tick
        if gap < 0:
            raise ValueError("超出共同截止时间")
        wh = m["wh"]
        for c in g.cars:
            awake = min(gap, max(0, 600 - c.idle))
            wh += DT * (95 * awake + 9 * (gap - awake)) / 3600
        result = dict(
            **m,
            **timed.timing(),
            end=g.time,
            deadline=deadline,
            common_wh=wh,
            energy=wh * 1000 / direct,
            work_m=direct,
            empty_m=empty,
            empty_stops=useless,
            deadhead=(empty + b.height * useless) / direct,
            cvar=cvar95(waits),
            excess=sqrt(fmean(max(0, w - 60) ** 2 for w in waits)),
            peak_at=t,
            clear=max(0, max(p.board for p in g.people if p.at <= t) - t),
            recovery=fmean(max(0, p.board - release) for p in exposed),
            exposed=len(exposed),
            release=release,
            valid=True,
            reason="",
        )
        if not all(isfinite(v) for v in result.values() if isinstance(v, float)):
            raise ValueError("非有限指标")
        if detail:
            result["passengers"] = [
                [
                    p.id,
                    p.at,
                    p.origin,
                    p.destination,
                    p.kg,
                    p.car,
                    p.board,
                    p.end,
                    w,
                    round(p.end - p.board, 3),
                ]
                for p, w in zip(g.people, waits)
            ]
        return result
    except InterruptedError:
        raise
    except Exception as ex:
        return dict(
            valid=False,
            reason=str(ex)[:300] or type(ex).__name__,
            done=len(g.finished) if g else 0,
            total=len(rows),
            **timed.timing(),
        )
    finally:
        if g:
            g.close()


def pair(b, rows, policies, reg=None, stop=lambda: False, progress=None, detail=False):
    rows = validate(b, rows)
    if not rows:
        raise ValueError("科研评测需要非空名单")
    names = list(dict.fromkeys([BASE, *policies]))
    result = {}
    for i, k in enumerate(names):
        result[k] = {}
        for j, arm in enumerate(("normal", "fault")):
            if stop():
                raise InterruptedError("试验已取消")
            if progress:
                progress(k, arm, 2 * i + j, 2 * len(names))
            limit = None if k == BASE else result[BASE][arm]["deadline"]
            r = measure(b, rows, k, reg, j == 1, stop, limit, detail)
            if k == BASE and not r["valid"]:
                raise ValueError("参照策略未通过准入：" + r["reason"])
            result[k][arm] = r
    return dict(building=asdict(b), signature=signature(b, rows), size=len(rows), runs=result)
