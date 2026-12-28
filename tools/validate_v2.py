"""Recompute every held-out score, CI, front, and sensitivity result from the measured log."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def summarize(folder, draws=2000):
    from openlift.research_scoring import verify_design, read_model, fit, file_digest, same_estimate
    from openlift.research import panel, metadata, long_csv, to_json

    def read(key):
        rows = [
            json.loads(x)
            for x in (folder / (key + ".jsonl")).read_text(encoding="utf-8").splitlines()
        ]
        verify_design(rows, key)
        return rows

    a, b = read("fit"), read("test")
    model = read_model(folder / "model.json", folder / "fit.jsonl")
    if not same_estimate(model, fit(a, model["fit_sha256"])):
        raise ValueError("参数与校准样本不一致")
    for k in ("seed", "signature"):
        if {r[k] for r in a} & {r[k] for r in b}:
            raise ValueError("数据分组重复")
    result = {
        **metadata(model),
        "test_sha256": file_digest(folder / "test.jsonl"),
        "protocol_sha256": file_digest(folder / "PROTOCOL.md")
        if (folder / "PROTOCOL.md").is_file()
        else None,
        "bootstrap": draws,
        "calibration": panel(a, model, draws=0)["overall"],
        **panel(b, model, draws),
    }
    (folder / "validation.json").write_bytes(to_json(result))
    (folder / "measurements.csv").write_bytes(long_csv(a + b, model))
    for key, item in [
        ("all", result["overall"]),
        *result["by_scene"].items(),
        *result["by_scale"].items(),
    ]:
        print(
            key,
            item["batches"],
            item["front"],
            [(k, round(v["score"], 3), v["failed"]) for k, v in item["scores"].items()],
        )
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--dir", type=Path, default=ROOT / "study")
    summarize(p.parse_args().dir)
