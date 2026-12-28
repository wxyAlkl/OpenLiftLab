"""50 ms training plant. Coordinates in floors, speeds in metres per second."""

from collections import deque
from dataclasses import dataclass, asdict, field
from math import sqrt, ceil
from statistics import fmean
from .traffic import Building, validate, trip
from .controllers import Registry

DT = 0.05
PHASES = {"idle": "待机", "opening": "开门中", "open": "已开门", "closing": "关门中", "run": "运行"}
FAULTS = {"beam": "光幕遮挡", "lock": "门锁断开", "overload": "超载", "service": "检修", "": "正常"}


@dataclass
class Passenger:
    id: int
    at: float
    origin: int
    destination: int
    kg: int
    board: float | None = None
    end: float | None = None
    car: int = 0

    @property
    def way(self):
        return 1 if self.destination > self.origin else -1


@dataclass
class Car:
    id: int
    pos: float
    config: Building
    phase: str = "idle"
    speed: float = 0
    door: float = 0
    goal: int = 0
    direction: int = 0
    pickup: int = 0
    dwell: float = 0
    transfer_time: float = 0
    held: bool = False
    park: bool = False
    fault: str = ""
    riders: list = field(default_factory=list)
    requests: set = field(default_factory=set)
    wh: float = 0
    distance: float = 0
    stops: int = 0
    idle: int = 0
    served: int = 0
    load: int = 0

    @property
    def floor(self):
        return int(self.pos + 0.5)

    @property
    def level(self):
        return abs(self.floor - self.pos) < 1e-7 and not self.speed

    @property
    def locked(self):
        return self.door == 0 and self.fault != "lock"

    @property
    def inside(self):
        return sorted(self.requests | {p.destination for p in self.riders})

    @property
    def available(self):
        return not self.fault and not self.held

    def status(self):
        if self.fault:
            return FAULTS[self.fault]
        if self.held:
            return "保持开门"
        if self.phase == "run":
            return "上行" if self.direction > 0 else "下行"
        return PHASES[self.phase]

    def view(self):
        return dict(
            id=self.id,
            floor=self.floor,
            pos=round(self.pos, 6),
            speed=round(self.speed, 5),
            direction=self.direction,
            goal=self.goal,
            pickup=self.pickup,
            phase=self.phase,
            door=round(self.door, 5),
            locked=self.locked,
            level=self.level,
            available=self.available,
            held=self.held,
            capacity=self.config.capacity,
            count=len(self.riders),
            kg=self.load,
            inside=self.inside,
            alarm=self.fault,
            status=self.status(),
            stops=self.stops,
            delivered=self.served,
            meters=round(self.distance, 2),
            wh=round(self.wh, 5),
            light=self.idle < 600,
            dwell=round(max(0, self.dwell), 3),
            transfer_time=round(max(0, self.transfer_time), 3),
        )

    def open(self, way=0):
        if self.phase == "run" or not self.level:
            raise ValueError("未平层，禁止开门")
        if self.phase == "open":
            self.dwell = max(self.transfer_time, self.config.dwell)
        else:
            self.phase = "opening"
        self.idle = 0
        self.pickup = way

    def drive(self, f, way, park):
        if not self.available or not self.locked or self.load > self.config.capacity:
            raise ValueError("门锁、负载或检修联锁阻止运行")
        if self.phase == "run":
            remaining = (f - self.pos) * self.direction * self.config.height
            if f != self.goal and (
                (f - self.goal) * self.direction > 0
                or remaining < self.speed**2 / (2 * self.config.accel) + 0.015
            ):
                raise ValueError("途中改派只能选择同方向且可制动的沿途楼层")
        elif self.phase != "idle" or not self.level:
            raise ValueError("关门完成后才能运行")
        if self.pos == f:
            if not park:
                self.open(way)
            return
        self.idle = 0
        self.direction = 1 if f > self.pos else -1
        self.goal = f
        self.pickup = way
        self.park = park
        self.phase = "run"

    def step(self):
        b = self.config
        self.wh += DT * (9 if self.idle >= 600 else 95) / 3600
        if self.phase in ("opening", "closing"):
            self.wh += DT * 180 / 3600
        if self.phase == "run":
            if not self.locked or self.fault or self.load > b.capacity:
                raise RuntimeError("运行互锁失败")
            old = abs(self.speed)
            gap = abs(self.goal - self.pos) * b.height
            a = b.accel
            limit = max(
                0, sqrt(max(0, (a * DT / 2) ** 2 + 2 * a * gap - a * DT * old)) - a * DT / 2
            )
            nxt = min(b.speed, old + a * DT, limit)
            dx = min(gap, (old + nxt) * DT / 2)
            self.wh += dx / b.height * (2.2 + 0.003 * self.load) + (1.5 if not old else 0)
            self.distance += dx
            self.speed = nxt * self.direction
            self.pos += self.direction * dx / b.height
            if gap - dx < 1e-6:
                self.pos = float(self.goal)
                self.speed = 0
                self.goal = 0
                self.stops += 1
                self.phase = "idle" if self.park else "opening"
                self.park = False
                return "到站"
        elif self.phase == "opening":
            self.door = min(1, self.door + DT / b.door_time)
            if self.door >= 1 - 1e-7:
                self.door = 1
                self.phase = "open"
                self.dwell = b.dwell
                return "开门到位"
        elif self.phase == "open":
            self.transfer_time = max(0, self.transfer_time - DT)
            if self.fault or self.held:
                return
            self.dwell -= DT
            if self.dwell <= 1e-7:
                self.phase = "closing"
                return "开始关门"
        elif self.phase == "closing":
            if self.fault or self.held:
                self.open(self.pickup)
                return "保护再开门"
            self.door = max(0, self.door - DT / b.door_time)
            if self.door <= 1e-7:
                self.door = 0
                self.phase = "idle"
                self.pickup = 0
                return "关门到位"
        else:
            self.idle += 1


class Plant:
    def __init__(self, building=Building(), rows=(), policy="relay", registry=None):
        self.b = building
        self.rows = validate(building, rows)
        self.policy = policy
        self.cars = [Car(i + 1, float(building.start), building) for i in range(building.cars)]
        self.people = [Passenger(i + 1, *r) for i, r in enumerate(self.rows)]
        self.future = deque(self.people)
        self.lines = {}
        self.since = {}
        self.registry = registry or Registry()
        self.control = self.registry.create(policy)
        self.tick = 0
        self.events = deque(maxlen=120)
        self.finished = []
        self.history = []
        self.dirty = True
        self.invalid = 0
        self.error = ""
        self.reopen = 0
        self.max_queue = 0
        self.distance = 0
        self._arrivals()
        self.record()

    @property
    def time(self):
        return self.tick / 20

    @property
    def resting(self):
        return not self.lines and all(
            c.phase == "idle" and not c.requests and not c.riders and not c.fault for c in self.cars
        )

    @property
    def complete(self):
        return not self.future and self.resting and len(self.people) == len(self.finished)

    def close(self):
        self.control.close()

    def log(self, car, text):
        self.events.appendleft((self.time, car, text))

    def signal(self, a, d, p=None):
        if (
            type(a) is not int
            or type(d) is not int
            or not 1 <= a <= self.b.floors
            or d not in (-1, 1)
            or not 1 <= a + d <= self.b.floors
        ):
            raise ValueError("楼层或外呼方向无效")
        line = self.lines.setdefault((a, d), deque())
        self.since.setdefault((a, d), self.time)
        if p:
            line.append(p)
        self.dirty = True

    def _arrivals(self):
        while self.future and self.future[0].at <= self.time:
            p = self.future.popleft()
            self.signal(p.origin, p.way, p)
        self.max_queue = max(
            self.max_queue,
            len(self.people)
            - len(self.future)
            - len(self.finished)
            - sum(len(x.riders) for x in self.cars),
        )

    def observation(self):
        return dict(
            time=self.time,
            building=asdict(self.b),
            cars=[c.view() for c in self.cars],
            calls=[
                dict(
                    floor=f,
                    direction=d,
                    count=len(line),
                    first_kg=line[0].kg if line else 0,
                    age=round(self.time - (line[0].at if line else self.since[f, d]), 3),
                )
                for (f, d), line in self.lines.items()
            ],
        )

    def _car(self, i):
        if type(i) is not int or not 1 <= i <= self.b.cars:
            raise ValueError("梯号越界")
        return self.cars[i - 1]

    def _floor(self, f):
        if type(f) is not int or not 1 <= f <= self.b.floors:
            raise ValueError("楼层越界")
        return f

    def command(self, cmd):
        c = self._car(cmd.get("car"))
        action = cmd.get("action", "go")
        way = cmd.get("direction", 0)
        if type(way) is not int or way not in (-1, 0, 1):
            raise ValueError("方向需为 -1、0 或 1")
        if action in ("go", "park"):
            f = self._floor(cmd.get("target"))
            if way and not 1 <= f + way <= self.b.floors:
                raise ValueError("端站方向错误")
            c.drive(f, way, action == "park")
        elif action in ("open", "hold"):
            c.open(way)
            c.held = action == "hold"
        elif action == "close":
            if c.phase != "open" or c.fault:
                raise ValueError("请在全开且无遮挡时关门")
            c.held = False
            c.dwell = c.transfer_time
        else:
            raise ValueError("未知控制动作")

    def inject(self, cmd):
        action = cmd.get("action")
        if action == "call":
            self.signal(cmd.get("floor"), cmd.get("direction"))
        elif action == "add":
            n = cmd.get("count", 1)
            if type(n) is not int or not 1 <= n <= 500:
                raise ValueError("每次可加 1–500 人")
            t, a, d, w = trip(
                self.b, self.time, cmd.get("origin"), cmd.get("destination"), cmd.get("kg", 75)
            )
            for _ in range(n):
                p = Passenger(len(self.people) + 1, t, a, d, w)
                self.people.append(p)
                self.signal(a, p.way, p)
        elif action == "select":
            c = self._car(cmd.get("car"))
            c.requests.add(self._floor(cmd.get("floor")))
        elif action == "fault":
            c = self._car(cmd.get("car"))
            fault = cmd.get("fault")
            if fault not in FAULTS or c.phase == "run":
                raise ValueError("仅允许静止时改变故障")
            c.fault = fault
            if fault and c.phase == "idle":
                c.open()
        else:
            self.command(cmd)
        self.dirty = True
        self.log(cmd.get("car", 0), "面板操作 " + str(action))

    def _transfer(self, c):
        if c.phase != "open":
            return
        out = [p for p in c.riders if p.destination == c.floor]
        for p in out:
            c.riders.remove(p)
            p.end = self.time
            self.finished.append(p)
            c.served += 1
            c.load -= p.kg
        if out:
            c.transfer_time = max(c.transfer_time, min(3, 0.65 + 0.28 * len(out)))
            c.dwell = max(c.dwell, c.transfer_time)
            self.log(c.id, f"{c.floor} 层送达 {len(out)} 人")
        c.requests.discard(c.floor)
        if not c.available:
            return
        dirs = (c.pickup,) if c.pickup else (1, -1)
        keys = [(c.floor, d) for d in dirs if (c.floor, d) in self.lines]
        if not keys:
            return
        key = min(keys, key=self.since.get)
        line = self.lines[key]
        if line and c.load + line[0].kg > self.b.capacity:
            return
        c.direction = c.pickup = key[1]
        n = 0
        while line and line[0].kg + c.load <= self.b.capacity:
            p = line.popleft()
            p.board = self.time
            p.car = c.id
            c.riders.append(p)
            c.load += p.kg
            n += 1
        if not line:
            del self.lines[key], self.since[key]
        if n:
            c.transfer_time = max(c.transfer_time, min(3, 0.65 + 0.28 * n))
            c.dwell = max(c.dwell, c.transfer_time)
        self.dirty = True
        self.log(c.id, f"{c.floor} 层接客 {n} 人" if n else f"响应 {c.floor} 层外呼")

    def _decide(self):
        self.dirty = False
        try:
            commands = self.control.decide(self.observation())
            if not isinstance(commands, list) or len(commands) > self.b.cars:
                raise ValueError("每次必须返回列表，每部梯至多一个动作")
            seen = set()
            for cmd in commands:
                if (
                    not isinstance(cmd, dict)
                    or type(cmd.get("car")) is not int
                    or cmd["car"] in seen
                ):
                    raise ValueError("梯号缺失或重复")
                seen.add(cmd["car"])
                if set(cmd) - {"car", "target", "direction", "action"}:
                    raise ValueError("指令含有未知字段")
                self.command(cmd)
        except Exception as e:
            self.invalid += 1
            self.error = str(e) or type(e).__name__
            self.log(0, self.error)

    def step(self):
        if self.error:
            return
        if (self.dirty or self.tick % 5 == 0) and not self.resting:
            self._decide()
        if self.error:
            return
        self.tick += 1
        for c in self.cars:
            if c.phase == "idle" and not c.fault and not c.riders and not c.requests:
                c.wh += DT * (9 if c.idle >= 600 else 95) / 3600
                c.idle += 1
                continue
            event = c.step()
            if event:
                self.dirty = True
                self.log(c.id, f"{c.floor}F {event}")
                if event == "保护再开门":
                    self.reopen += 1
            if c.phase == "open":
                self._transfer(c)
            if not (
                1 <= c.pos <= self.b.floors and 0 <= c.door <= 1 and 0 <= c.load <= self.b.capacity
            ) or (c.door and not c.level):
                raise RuntimeError("模型不变量失败")
        if self.future and self.future[0].at <= self.time:
            self._arrivals()
        if self.tick % 20 == 0:
            self.record()

    def skip(self, ticks):
        # Skip only an eventless interval without requests, using identical hotel loads.
        for c in self.cars:
            awake = min(ticks, max(0, 600 - c.idle))
            c.wh += DT * (awake * 95 + (ticks - awake) * 9) / 3600
            c.idle += ticks
        self.tick += ticks
        self._arrivals()
        self.record()

    def run(self, until=None, stopped=lambda: False):
        if until is None:
            end = self.people[-1].at if self.people else self.time
            travel = (
                self.b.floors * self.b.height / self.b.speed
                + self.b.speed / self.b.accel
                + 2 * self.b.door_time
                + self.b.dwell
                + 10
            )
            until = max(self.time, end) + max(300, ceil(2.5 * travel * (len(self.people) + 1)))
        limit = ceil(until * 20)
        while self.tick < limit and not self.error and not self.complete:
            if self.tick % 200 == 0 and stopped():
                raise InterruptedError("实验已取消")
            if self.future and self.resting:
                gap = min(limit, ceil(self.future[0].at * 20 - 1e-9)) - self.tick
                if gap > 0:
                    self.skip(gap)
                    continue
            self.step()
        if self.history[-1][0] != self.time:
            self.record()
        return self

    def check(self):
        ids = []
        for c in self.cars:
            assert c.load == sum(p.kg for p in c.riders) and c.load <= self.b.capacity
            assert not c.door or c.level
            ids.extend(p.id for p in c.riders)
        for group in [*self.lines.values(), self.future, self.finished]:
            ids.extend(p.id for p in group)
        if sorted(ids) != list(range(1, len(self.people) + 1)):
            raise RuntimeError("乘客守恒校验失败")
        if any(
            p.end is None or p.board is None or p.end < p.board or p.board < p.at
            for p in self.finished
        ):
            raise RuntimeError("乘客时间错误")

    def record(self):
        q = sum(map(len, self.lines.values()))
        self.max_queue = max(self.max_queue, q)
        self.history.append(
            (self.time, q, len(self.finished), round(sum(c.wh for c in self.cars), 5))
        )

    def stats(self):
        waits = sorted(round(p.board - p.at, 4) for p in self.finished)
        n = len(waits)
        return dict(
            total=len(self.people),
            done=n,
            future=len(self.future),
            waiting=sum(len(v) for v in self.lines.values()),
            aboard=sum(len(c.riders) for c in self.cars),
            wait=fmean(waits) if n else None,
            p95=waits[ceil(n * 0.95) - 1] if n else None,
            long=sum(w > 60 for w in waits),
            worst=max(waits, default=None),
            ride=fmean(p.end - p.board for p in self.finished) if n else None,
            trip=fmean(p.end - p.at for p in self.finished) if n else None,
            wh=sum(c.wh for c in self.cars),
            meters=sum(c.distance for c in self.cars),
            stops=sum(c.stops for c in self.cars),
            peak=self.max_queue,
            invalid=self.invalid,
        )

    def snapshot(self):
        return {
            **self.observation(),
            "metrics": self.stats(),
            "history": self.history[-180:],
            "events": list(self.events)[:25],
            "complete": self.complete,
            "error": self.error,
            "policy": self.policy,
        }
