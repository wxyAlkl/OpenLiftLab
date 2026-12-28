"""Run the fixed design. No score, no rank and no optimization during sampling."""

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def job(task):
    from openlift.research_cases import scenario, POLICIES
    from openlift.research_meter import pair

    spec, directory = task
    b, rows, digest = scenario(spec, directory)
    res = pair(b, rows, POLICIES)
    if digest != res["signature"]:
        raise RuntimeError("demand changed")
    return {**spec, **res}


def main():
    from openlift.research_cases import design

    ap = argparse.ArgumentParser()
    ap.add_argument("split", choices=["fit", "test"])
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--out", type=Path, default=ROOT / "study")
    ap.add_argument("--data-dir", type=Path)
    ap.add_argument("--resume", action="store_true")
    args = ap.parse_args()
    if args.split == "test":
        from openlift.research_scoring import read_model

        read_model(args.out / "model.json", args.out / "fit.jsonl")
    path = args.out / (args.split + ".jsonl")
    args.out.mkdir(exist_ok=True, parents=True)
    specs = list(design(args.split))
    if args.resume and path.exists():
        previous = [json.loads(r) for r in path.read_text(encoding="utf-8").splitlines()]
        if any(any(r[k] != specs[i][k] for k in specs[i]) for i, r in enumerate(previous)):
            raise ValueError("existing file does not match the plan")
    else:
        previous = []
    start = time.perf_counter()
    with (
        path.open("a" if args.resume else "x", encoding="utf-8", newline="\n") as output,
        ProcessPoolExecutor(max_workers=args.jobs) as pool,
    ):
        for i, r in enumerate(
            pool.map(job, ((s, args.data_dir) for s in specs[len(previous) :])), len(previous) + 1
        ):
            output.write(
                json.dumps(r, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
            )
            output.flush()
            if i % 10 == 0 or i == len(specs):
                print(i, "/", len(specs), round(time.perf_counter() - start, 1), "s", flush=True)
    print("Completed", path)


if __name__ == "__main__":
    main()
