"""Diagnostic only. Does not change model parameters or access validation data."""

import json
import sys
from collections import defaultdict
from random import Random
from pathlib import Path
import argparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def stability(folder, draws=300):
    from openlift.research_scoring import _estimate, read_model, file_digest, fit, percentile
    from openlift.research import to_json

    source = folder / "fit.jsonl"
    locked = read_model(folder / "model.json", source)
    rows = [json.loads(v) for v in source.read_text(encoding="utf-8").splitlines()]
    from openlift.research_scoring import same_estimate

    if not same_estimate(locked, fit(rows, file_digest(source))):
        raise ValueError("frozen model drift")
    cells = defaultdict(list)
    for row in rows:
        cells[row["scale"], row["scene"]].append(row)
    rng = Random(421985)
    values = []
    for _ in range(draws):
        sample = [x for group in cells.values() for x in rng.choices(group, k=len(group))]
        values.append(_estimate(sample, "resampling-only"))
    res = {"draws": draws, "seed": 421985, "fit_sha256": locked["fit_sha256"]}
    for field in ("weights", "alpha"):
        res[field] = {
            k: [percentile([v[field][k] for v in values], q) for q in (0.025, 0.975)]
            for k in locked[field]
        }
    (folder / "stability.json").write_bytes(to_json(res))
    return res


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--dir", type=Path, default=ROOT / "study")
    print(stability(p.parse_args().dir))
