"""Score an explicitly registered, trusted external controller on compatible holdouts.

The external policy does not contribute to calibration. Only signs of compatibility
are checked; this is not a sandbox for untrusted programs.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def job(args):
    from openlift.research_cases import scenario
    from openlift.controllers import Registry
    from openlift.research_meter import measure

    spec, raw, src, plugins = args
    b, rows, signature = scenario(spec, src)
    if signature != raw["signature"]:
        raise ValueError("Input does not match reference")
    result = {}
    for k, path in plugins.items():
        result[k] = {}
        for a in ["normal", "fault"]:
            limit = raw["runs"]["collective"][a]["deadline"]
            result[k][a] = measure(
                b, rows, "custom", Registry(plugin=path), a == "fault", lambda: False, limit
            )
    return dict(**spec, signature=signature, extra=result)


def main():
    from openlift.research_cases import design
    from openlift.research_scoring import read_model, verify_design
    from openlift.research import panel, to_json

    p = argparse.ArgumentParser()
    p.add_argument(
        "--research",
        required=True,
        type=Path,
        help="Trusted checkout of LiftLab-Peak-Research with its plugin entry points",
    )
    p.add_argument("--data-dir", type=Path)
    p.add_argument("--out", type=Path, default=ROOT / "output" / "external")
    p.add_argument("--jobs", type=int, default=3)
    a = p.parse_args()
    plugins = {k: a.research / ("openlift_" + k + ".py") for k in ("mpc", "peak")}
    if not all(f.is_file() for f in plugins.values()):
        p.error("missing plugin entry points")
    rows = [
        json.loads(t)
        for t in (ROOT / "study" / "test.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    model = read_model()
    verify_design(rows, "test")
    cases = [
        (spec, row, a.data_dir, plugins)
        for spec, row in zip(design("test"), rows)
        if spec["cars"] == 3
    ]
    a.out.mkdir(exist_ok=True, parents=True)
    with (
        (a.out / "plugins.jsonl").open("x", encoding="utf-8", newline="\n") as f,
        ProcessPoolExecutor(max_workers=a.jobs) as pool,
    ):
        for i, item in enumerate(pool.map(job, cases)):
            f.write(
                json.dumps(item, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"
            )
            f.flush()
            cases[i][1]["runs"].update(item["extra"])
            print(i + 1, "/", len(cases), flush=True)
    comparison = panel([t[1] for t in cases], model)
    (a.out / "plugin_summary.json").write_bytes(to_json(comparison))
    print(comparison["overall"]["ranking"])


if __name__ == "__main__":
    main()
