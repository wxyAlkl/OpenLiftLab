"""Freeze model.json using only the registered development rows."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    from openlift.research_scoring import fit, file_digest

    p = argparse.ArgumentParser()
    p.add_argument("--dir", type=Path, default=ROOT / "study")
    args = p.parse_args()
    src = args.dir / "fit.jsonl"
    model = fit(
        [json.loads(line) for line in src.read_text(encoding="utf-8").splitlines()],
        file_digest(src),
    )
    with (args.dir / "model.json").open("x", encoding="utf-8", newline="\n") as f:
        json.dump(model, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")
    for k, w in model["weights"].items():
        print(k, round(w, 4), round(model["alpha"].get(k, 0), 4))
    print("Fit only:", model["batches"], model["fit_sha256"])


if __name__ == "__main__":
    main()
