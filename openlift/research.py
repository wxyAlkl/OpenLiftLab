"""Build matched summaries, confidence intervals, fronts and exports for V2."""

import json
import io
import math
import zipfile
from collections import defaultdict
from statistics import fmean
from random import Random
from .research_cases import BASE, MIX, NAMES, SCENES
from .research_meter import pair
from .research_scoring import (
    compare,
    read_model,
    frontier,
    percentile,
    DEFAULT_AXES,
    VERSION,
    METRICS,
    PRIOR,
    ARMS,
)
from .traffic import schedule_csv, csv_bytes


def names_of(rows):
    if not rows:
        raise ValueError("没有试验")
    names = list(rows[0]["runs"])
    if BASE not in names or any(set(r["runs"]) != set(names) for r in rows):
        raise ValueError("所有批次必须使用相同的算法集合")
    if len({r["signature"] for r in rows}) != len(rows):
        raise ValueError("相同输入不能重复计作独立批次")
    return names


def metadata(model):
    return dict(version=VERSION, policies=NAMES, scenes=SCENES, metrics=METRICS, model=model)


def scorecard(measurements, model, axes=DEFAULT_AXES):
    c = compare(measurements, model, axes)
    # Strip sensitive per-rider records from the screen summary, retain them in local downloads.
    data = {k: v for k, v in measurements.items() if k != "runs"}
    data["runs"] = {
        n: {a: {k: v for k, v in m.items() if k != "passengers"} for a, m in pair.items()}
        for n, pair in measurements["runs"].items()
    }
    return {**data, **c}


def assess(
    b,
    rows,
    policies,
    reg=None,
    source="本地输入",
    stop=lambda: False,
    progress=None,
    axes=DEFAULT_AXES,
):
    model = read_model()
    if not set(policies) - {BASE}:
        raise ValueError("至少选择一种非基准算法")
    measurements = pair(b, rows, policies, reg, stop, progress, True)
    measurements["source"] = source
    result = scorecard(measurements, model, axes)
    return result, measurements


def blocks(rows):
    groups = defaultdict(list)
    for i, r in enumerate(rows):
        groups[(r["scene"], r["scale"])].append(i)
    scenes = {k for k, s in groups}
    scale_count = {k: sum(sc == k for sc, _ in groups) for k in scenes}
    if len(scenes) == 1:
        return [(1 / len(groups), v) for _, v in sorted(groups.items())]
    total = sum(MIX[k] for k in scenes)
    return [(MIX[k] / total / scale_count[k], v) for (k, s), v in sorted(groups.items())]


def aggregate(rows, model, axes=DEFAULT_AXES, draws=2000):
    names = names_of(rows)
    cells = blocks(rows)
    items = [compare(row, model, axes)["scores"] for row in rows]

    def avg(getter):
        return math.fsum(mass * fmean(getter(i) for i in idx) for mass, idx in cells)

    scores = {}
    for n in names:
        failed = sum(not item[n]["valid"] for item in items)
        s = dict(
            valid=failed == 0,
            failed=failed,
            score=avg(lambda i: items[i][n]["score"]),
            scores_by_arm={
                a: avg(lambda i: items[i][n].get("arm_scores", {}).get(a, 0)) for a in ARMS
            },
            mean_difference=avg(lambda i: items[i][n]["score"] - items[i][BASE]["score"]),
            wins=sum(item[n]["score"] >= item[BASE]["score"] + 0.01 for item in items),
            losses=sum(item[n]["score"] <= item[BASE]["score"] - 0.01 for item in items),
        )
        if failed:
            s.update(
                reason="存在未通过工况，按零分计入均值并取消排名", costs={}, points={}, physical={}
            )
        else:
            s.update(
                reason="",
                points={k: avg(lambda i: items[i][n]["points"][k]) for k in METRICS},
                costs={k: 100 * (1 - avg(lambda i: items[i][n]["utility"][k])) for k in METRICS},
                physical={k: avg(lambda i: items[i][n]["costs"][k]) for k in METRICS},
                capped=sum(any(x < 1 for x in item[n]["factors"].values()) for item in items),
            )
        scores[n] = s
    if draws:
        # Resample complete paired input lists within each building x traffic cell.
        rng = Random(20261228)
        boot = {n: [] for n in names}
        for _ in range(draws):
            sample = [(mass / len(idx), rng.choices(idx, k=len(idx))) for mass, idx in cells]
            for n in names:
                val = sum(w * sum(items[i][n]["score"] for i in indices) for w, indices in sample)
                boot[n].append(val)
        for n, s in scores.items():
            ds = [x - y for x, y in zip(boot[n], boot[BASE])]
            s["ci95"] = [percentile(ds, 0.025), percentile(ds, 0.975)]
            s["score_ci95"] = [percentile(boot[n], 0.025), percentile(boot[n], 0.975)]
            s["paired_ci95"] = {}
            for rival in names:
                if rival != n:
                    differences = [x - y for x, y in zip(boot[n], boot[rival], strict=True)]
                    s["paired_ci95"][rival] = [
                        percentile(differences, 0.025),
                        percentile(differences, 0.975),
                    ]
    dominated = frontier({n: s["costs"] for n, s in scores.items() if s["valid"]}, axes)
    return dict(
        batches=len(rows),
        cases=sum(r["size"] for r in rows),
        scales=sorted({r["scale"] for r in rows}),
        axes=list(axes),
        scores=scores,
        dominated_by=dominated,
        front=[n for n, v in dominated.items() if not v],
        ranking=sorted(dominated, key=lambda n: -scores[n]["score"]),
    )


def sensitivity(rows, model):
    outcomes = {}
    for method in ("frozen", "prior", "half", "slope75", "slope125", "equalTime"):
        copy = dict(model)
        if method in ("prior", "half"):
            lam = 0 if method == "prior" else 0.5
            copy["weights"] = {
                k: (1 - lam) * v + lam * model["objective"][k] for k, v in PRIOR.items()
            }
        if method.startswith("slope"):
            factor = 0.75 if method == "slope75" else 1.25
            copy["alpha"] = {k: x * factor for k, x in model["alpha"].items()}
        batch = rows
        if method == "equalTime":
            batch = [
                {
                    **r,
                    "runs": {
                        n: {a: {**m, "p99_ms": 0.0} for a, m in p.items()}
                        for n, p in r["runs"].items()
                    },
                }
                for r in rows
            ]
        result = aggregate(batch, copy, draws=0)
        outcomes[method] = dict(
            scores={k: s["score"] for k, s in result["scores"].items()}, ranking=result["ranking"]
        )
    return outcomes


def panel(rows, model, draws=2000):
    overall = aggregate(rows, model, draws=draws)
    by_scene = {
        k: aggregate([r for r in rows if r["scene"] == k], model, draws=draws)
        for k in dict.fromkeys(r["scene"] for r in rows)
    }
    by_scale = {
        k: aggregate([r for r in rows if r["scale"] == k], model, draws=draws)
        for k in overall["scales"]
    }
    return dict(
        overall=overall, by_scene=by_scene, by_scale=by_scale, sensitivity=sensitivity(rows, model)
    )


def to_json(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8") + b"\n"


def long_csv(rows, model):
    lines = []
    for case in rows:
        c = compare(case, model)
        for n, arms in case["runs"].items():
            s = c["scores"][n]
            for arm, m in arms.items():
                lines.append(
                    dict(
                        split=case.get("split", "local"),
                        scene=case.get("scene", "local"),
                        scale=case.get("scale", "local"),
                        seed=case.get("seed", ""),
                        signature=case["signature"],
                        policy=n,
                        condition=arm,
                        admitted=int(s["valid"]),
                        score=s["score"],
                        front=int(n in c["front"]),
                        arm_score=s.get("arm_scores", {}).get(arm),
                        penalty=s.get("factors", {}).get(arm),
                        **{k: v for k, v in m.items() if k not in ("passengers", "reason")},
                        **{"points_" + k: s["points"].get(k) for k in METRICS},
                    )
                )
    keys = list(dict.fromkeys(k for r in lines for k in r))
    return csv_bytes(keys, ([r.get(k) for k in keys] for r in lines))


def files(result, measurements, rows):
    model = read_model()
    data = {
        "report.json": to_json(result),
        "model.json": to_json(model),
        "metrics.csv": long_csv([measurements], model),
        "demand.csv": schedule_csv(rows),
    }
    for n, arms in measurements["runs"].items():
        for arm, r in arms.items():
            if "passengers" in r:
                data[f"{n}_{arm}.csv"] = csv_bytes(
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
    return data


def archive(data):
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, body in data.items():
            z.writestr(name, body)
    return f.getvalue()
