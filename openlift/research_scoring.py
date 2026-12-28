"""OpenLiftLab V2.0: a frozen, paired relative score. Higher utility is better."""

from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import fmean
from .research_cases import BASE, POLICIES, design

VERSION = "OpenLiftLab/2.0"
DEFAULT = Path(__file__).resolve().parents[1] / "study" / "model.json"
# label, unit, prior points, offset in physical units
METRICS = {
    "wait": ("平均候梯", "s", 20, 1),
    "ride": ("平均乘梯", "s", 10, 1),
    "p95": ("候梯 P95", "s", 10, 1),
    "cvar": ("最慢 5% 均值", "s", 10, 1),
    "excess": ("超 60 秒均方根", "s", 10, 5),
    "energy": ("单位电耗", "Wh/人公里", 15, 0),
    "deadhead": ("空驶及无效停站比", "比值", 5, 0.01),
    "clear": ("高峰消散", "s", 10, 1),
    "p99_ms": ("决策 P99", "ms", 5, None),
    "recovery": ("检修残余等待", "s", 5, 1),
}
DEFAULT_AXES = ("wait", "cvar", "energy")
KEYS = tuple(k for k in METRICS if k != "p99_ms")
ARMS = {"normal": 0.9, "fault": 0.1}
PRIOR = {k: v[2] for k, v in METRICS.items()}
BLEND = 0.3


def file_digest(path):
    return sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def read_model(path=DEFAULT, data=None):
    model = json.loads(Path(path).read_text(encoding="utf-8"))
    if (
        model["version"] != VERSION
        or set(model["weights"]) != set(METRICS)
        or set(model["alpha"]) != set(KEYS)
    ):
        raise ValueError("V2 参数版本不匹配")
    if data and file_digest(data) != model["fit_sha256"]:
        raise ValueError("校准样本摘要不匹配")
    if not math.isclose(sum(model["weights"].values()), 100) or any(
        not (0 < w < 100) for w in model["weights"].values()
    ):
        raise ValueError("权重不合法")
    if any(not 0.65 <= q <= 8 for q in model["alpha"].values()):
        raise ValueError("斜率不合法")
    return model


def same_estimate(model, other):
    """Tolerate only floating-point roundoff from other libm/CPython builds."""
    if isinstance(model, dict):
        return (
            isinstance(other, dict)
            and model.keys() == other.keys()
            and all(same_estimate(v, other[k]) for k, v in model.items())
        )
    if isinstance(model, float):
        return isinstance(other, (float, int)) and math.isclose(
            model, other, rel_tol=1e-11, abs_tol=1e-12
        )
    return model == other


def verify_design(rows, split):
    specs = list(design(split))
    if len(rows) != len(specs) or len({r["signature"] for r in rows}) != len(rows):
        raise ValueError("批次数不完整或存在重复输入")
    for i, (r, s) in enumerate(zip(rows, specs, strict=True)):
        if any(r[k] != v for k, v in s.items()) or set(r["runs"]) != set(POLICIES):
            raise ValueError(f"第 {i + 1} 批与协议不一致")
        for a in ARMS:
            ref = r["runs"][BASE][a]
            if not ref["valid"]:
                raise ValueError("参照未通过")
            for run in r["runs"].values():
                x = run[a]
                if x["valid"] and not (
                    x["done"] == x["total"] == s["count"]
                    and x["invalid"] == 0
                    and x["end"] <= ref["deadline"] == x["deadline"]
                    and x["work_m"] == ref["work_m"]
                ):
                    raise ValueError("配对核对失败")


def eligible(pair):
    return all(pair[a]["valid"] for a in ARMS)


def measure_of(pair, arm, k):
    return pair["fault" if k == "recovery" else arm][k]


def distance(x, b, k):
    offset = METRICS[k][3]
    if not (math.isfinite(x) and math.isfinite(b) and min(x, b) >= 0):
        raise ValueError("非有限或负指标")
    if x == b:
        return 0.0
    return math.log((x + offset) / (b + offset))


def utility(x, b, k, alpha):
    if k == "p99_ms":
        if not math.isfinite(x) or x < 0:
            raise ValueError("耗时不合法")
        return 1 / (1 + (x / 50) ** 2)
    z = max(-700, min(700, alpha[k] * distance(x, b, k)))
    return 1 / (1 + math.exp(z))


def percentile(x, p):
    vals = sorted(x)
    t = (len(vals) - 1) * p
    j = math.floor(t)
    return vals[j] + (t - j) * (vals[math.ceil(t)] - vals[j])


def raw_utility(pair, ref, alpha):
    return {
        a: {k: utility(measure_of(pair, a, k), measure_of(ref, a, k), k, alpha) for k in METRICS}
        for a in ARMS
    }


def average_arms(obj):
    return {k: sum(w * obj[a][k] for a, w in ARMS.items()) for k in METRICS}


def fit(rows, digest):
    # Enforce the split even if the function is invoked outside the CLI.
    verify_design(rows, "fit")
    return _estimate(rows, digest)


def _estimate(rows, digest):
    """Estimator shared with resampling. Never permit test rows, even in a bootstrap."""
    if any(row["split"] != "fit" for row in rows):
        raise ValueError("拟合只能使用校准样本")
    diffs = {k: [] for k in KEYS}
    for row in rows:
        ref = row["runs"][BASE]
        for name, pair in row["runs"].items():
            if name == BASE or not eligible(pair):
                continue
            for k in KEYS:
                for a in ("fault",) if k == "recovery" else ARMS:
                    diffs[k].append(abs(distance(measure_of(pair, a, k), measure_of(ref, a, k), k)))
    q80 = {k: percentile(v, 0.8) for k, v in diffs.items()}
    alpha = {k: max(0.65, min(8, math.log(3) / max(q, 1e-12))) for k, q in q80.items()}
    # Remove scene difficulty before measuring dispersion & redundancy.
    columns = {k: [] for k in KEYS}
    for row in rows:
        ref = row["runs"][BASE]
        block = [
            average_arms(raw_utility(r, ref, alpha)) for r in row["runs"].values() if eligible(r)
        ]
        for k in KEYS:
            avg = fmean(x[k] for x in block)
            columns[k].extend(x[k] - avg for x in block)
    sd = {k: math.sqrt(fmean(v * v for v in arr)) for k, arr in columns.items()}

    def corr(k, j):
        denom = sd[k] * sd[j]
        if denom < 1e-15:
            return 1 if k == j else 0
        return max(-1, min(1, fmean(x * y for x, y in zip(columns[k], columns[j])) / denom))

    rho = {k: {j: corr(k, j) for j in KEYS} for k in KEYS}
    info = {k: sd[k] * sum(1 - rho[k][j] for j in KEYS) for k in KEYS}
    total = sum(info.values())
    objective = {k: 95 * info[k] / total if total > 0 else PRIOR[k] for k in KEYS}
    objective["p99_ms"] = 5.0
    weights = {k: (1 - BLEND) * PRIOR[k] + BLEND * objective[k] for k in METRICS}
    return dict(
        version=VERSION,
        fit_sha256=digest,
        batches=len(rows),
        fit_values=len(columns["wait"]),
        prior=PRIOR,
        blend=BLEND,
        objective=objective,
        weights=weights,
        alpha=alpha,
        q80=q80,
        sd=sd,
        correlation=rho,
    )


def tail_factor(worst):
    return 1 / (1 + max(0, worst - 120) / 240)


def score(pair, ref, model):
    if not eligible(ref):
        raise ValueError("基准不合格，拒绝评分")
    if not eligible(pair):
        reasons = [a + " / " + pair[a]["reason"] for a in ARMS if not pair[a]["valid"]]
        return dict(
            valid=False, score=0.0, reason="，".join(reasons), points={}, utility={}, costs={}
        )
    arms = raw_utility(pair, ref, model["alpha"])
    weights = model["weights"]
    factors = {a: tail_factor(pair[a]["worst"]) for a in ARMS}
    pre = {a: sum(weights[k] * x for k, x in u.items()) for a, u in arms.items()}
    points = {
        k: weights[k] * sum(w * arms[a][k] * factors[a] for a, w in ARMS.items()) for k in METRICS
    }
    costs = {k: sum(w * measure_of(pair, a, k) for a, w in ARMS.items()) for k in METRICS}
    return dict(
        valid=True,
        reason="",
        score=sum(points.values()),
        points=points,
        utility=average_arms(arms),
        costs=costs,
        raw=pre,
        factors=factors,
        arm_scores={a: pre[a] * factors[a] for a in ARMS},
    )


def frontier(costs, axes=DEFAULT_AXES):
    """Strict Pareto dominance on unrounded minimized costs; identical vectors tie."""
    if (
        not 2 <= len(set(axes)) <= len(METRICS)
        or len(set(axes)) != len(axes)
        or set(axes) - METRICS.keys()
    ):
        raise ValueError("需要至少两个不同的有效指标")
    if any(not math.isfinite(v[k]) for k in axes for v in costs.values()):
        raise ValueError("非有限坐标")

    def better(u, v):
        return all(u[k] <= v[k] for k in axes) and any(u[k] < v[k] for k in axes)

    return {n: [j for j, u in costs.items() if better(u, v)] for n, v in costs.items()}


def compare(measurements, model, axes=DEFAULT_AXES):
    runs = measurements["runs"]
    ref = runs[BASE]
    scores = {n: score(p, ref, model) for n, p in runs.items()}
    dominated = frontier({n: s["costs"] for n, s in scores.items() if s["valid"]}, axes)
    return dict(
        version=VERSION,
        axes=list(axes),
        scores=scores,
        dominated_by=dominated,
        front=[n for n, d in dominated.items() if not d],
        weights=model["weights"],
        fit_sha256=model["fit_sha256"],
    )
