"""Compile the audit results into the local dashboard and a standalone HTML file."""

import sys
import json
import base64
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WEB = ROOT / "web"


def build(folder, out):
    from openlift.research import panel, long_csv, to_json
    from openlift.research_scoring import file_digest, read_model, verify_design

    def read(p):
        return json.loads((folder / p).read_text(encoding="utf-8"))

    def lines(p):
        return [json.loads(t) for t in (folder / p).read_text(encoding="utf-8").splitlines()]

    model = read_model(folder / "model.json", folder / "fit.jsonl")
    obj = read("validation.json")
    stability = read("stability.json")
    if (
        model != obj["model"]
        or obj["test_sha256"] != file_digest(folder / "test.jsonl")
        or model["fit_sha256"] != stability["fit_sha256"]
    ):
        raise ValueError("study manifest mismatch")
    obj["stability"] = stability
    extra = folder / "external" / "plugins.jsonl"
    if extra.is_file():
        rows = lines("test.jsonl")
        verify_design(rows, "test")
        pool = [row for row in rows if row["cars"] == 3]
        plugins = lines("external/plugins.jsonl")
        for row, p in zip(pool, plugins, strict=True):
            if (
                p["signature"] != row["signature"]
                or p["seed"] != row["seed"]
                or set(p["extra"]) != {"mpc", "peak"}
            ):
                raise ValueError("plugin input mismatch")
            for pair in p["extra"].values():
                for arm, r in pair.items():
                    if r["valid"] and (
                        r["total"] != r["done"]
                        or r["done"] != row["count"]
                        or r["deadline"] != row["runs"]["collective"][arm]["deadline"]
                    ):
                        raise ValueError("invalid plugin run")
            row["runs"].update(p["extra"])
        obj["plugins"] = panel(pool, model)
        (folder / "external" / "plugin_summary.json").write_bytes(to_json(obj["plugins"]))
        (folder / "external" / "matched.csv").write_bytes(long_csv(pool, model))
        obj["policies"].update(mpc="论文 MPC", peak="高峰 MPC")
    (folder / "dashboard.json").write_bytes(to_json(obj))
    html = (WEB / "research.html").read_text(encoding="utf-8")
    icon = "data:image/svg+xml;base64," + base64.b64encode((WEB / "icon.svg").read_bytes()).decode()
    html = html.replace("/icon.svg", icon)
    for name in ("lab", "research"):
        href = '<link rel="stylesheet" href="/' + name + '.css" />'
        html = html.replace(
            href, "<style>" + (WEB / (name + ".css")).read_text(encoding="utf-8") + "</style>"
        )
    script = (WEB / "research.js").read_text(encoding="utf-8")
    html = html.replace('<script defer src="/research.js"></script>', "")
    data = json.dumps(obj, allow_nan=False, ensure_ascii=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    html = html.replace(
        "</body>",
        "<script>window.OPENLIFT_STUDY="
        + data
        + ";</script><script>"
        + script
        + "</script></body>",
    )
    if 'src="/research.js"' in html or 'href="/lab.css"' in html or 'href="/research.css"' in html:
        raise ValueError("unexpected template")
    out.parent.mkdir(exist_ok=True, parents=True)
    out.write_text(html, encoding="utf-8")
    print(out)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--dir", type=Path, default=ROOT / "study")
    p.add_argument("--out", type=Path, default=ROOT / "dist" / "OpenLiftLab-V2-Report.html")
    a = p.parse_args()
    build(a.dir, a.out)
