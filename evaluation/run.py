"""Required checks. python -m evaluation.run [--train] [--split tune|test] [--features PATH] [--out DIR]

Test is run ONCE, after the model and policy are frozen (artifacts/FROZEN exists).
The other two parts of the checks: python -m evaluation.llm_baseline, python -m evaluation.backtest.
"""
import argparse
import json
from pathlib import Path

import pandas as pd

from evaluation.baselines import baselines, coverage, metrics
from src.model import calibrate, train
from src.model.predict import ART, load, predict


def md_table(df: pd.DataFrame) -> str:
    fmt = lambda v: f"{v:,.4f}" if isinstance(v, float) else str(v)
    lines = ["| " + " | ".join(df.columns) + " |", "|" + "---|" * len(df.columns)]
    return "\n".join(lines + ["| " + " | ".join(fmt(v) for v in r) + " |" for r in df.itertuples(index=False)])


def run(split="tune", features=train.DEFAULT, out="reports", retrain=False):
    if split == "test" and not (ART / "FROZEN").exists():
        raise SystemExit("Refusing Test: run it once, after freezing model and policy (create artifacts/FROZEN).")
    if retrain:
        train.run(features)
        calibrate.run(features)
    f = pd.read_parquet(features)
    d = f[f.split == split]
    model, q = load()
    p = predict(d, model, q)
    assert (p.status == "ok").all(), "feature rows always have >= 5 posts"
    rows = [{"method": "influencer_intel", **metrics(d.views, p.point, d.base)}]
    rows += [{"method": k, **metrics(d.views, v, d.base)} for k, v in baselines(d).items()]
    m, cov = pd.DataFrame(rows), coverage(d, p)
    meta = json.loads((ART / "intel_meta.json").read_text())
    head = (f"Split: {split} | rows: {len(d):,} | data: {features} (md5 {train.file_md5(features)}) | "
            f"model code rev: {meta['code_rev']} | q = {q:.4f}")
    o = Path(out)
    o.mkdir(parents=True, exist_ok=True)
    m.to_csv(o / f"metrics_{split}.csv", index=False)
    cov.to_csv(o / f"coverage_{split}.csv", index=False)
    (o / f"metrics_{split}.md").write_text(f"{head}\n\n## Point error\n\n{md_table(m)}\n\n"
                                           f"## 80% range coverage\n\n{md_table(cov)}\n\n"
                                           f"LLM-guess baseline: reports/llm_baseline_{split}.md. Plan backtest: reports/backtest.md.\n")
    print(head, "\n", m.round(4).to_string(index=False), "\n", cov.round(4).to_string(index=False))
    return m, cov


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="tune", choices=["tune", "test"])
    ap.add_argument("--features", default=train.DEFAULT)
    ap.add_argument("--out", default="reports")
    ap.add_argument("--train", action="store_true", help="retrain and recalibrate first")
    a = ap.parse_args()
    run(a.split, a.features, a.out, a.train)
