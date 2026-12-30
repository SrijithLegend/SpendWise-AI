"""Train Influencer Intel on Train, pick settings on Tune. python -m src.model.train [--features PATH]"""
import argparse
import hashlib
import itertools
import json
import subprocess

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from src.model.predict import ART, FEATURES, X

SEED = 0
GRID = {"max_depth": [4, 8], "learning_rate": [0.05, 0.1], "max_iter": [300], "min_samples_leaf": [50, 200]}
DEFAULT = "data/processed/features.parquet"


def file_md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        while b := f.read(1 << 22):
            h.update(b)
    return h.hexdigest()


def code_rev():
    git = lambda *a: subprocess.run(["git", *a], capture_output=True, text=True).stdout.strip()
    return git("rev-parse", "HEAD") + ("-dirty" if git("status", "--porcelain", "--", "src", "config", "evaluation", "requirements.txt") else "")


def fit(train, **params):
    m = HistGradientBoostingRegressor(loss="absolute_error", random_state=SEED, **params)
    return m.fit(X(train), train.y)


def run(features=DEFAULT):
    rev = code_rev()  # at the start: edits made while training must not relabel the model
    f = pd.read_parquet(features)
    tr, tu = f[f.split == "train"], f[f.split == "tune"]
    results = []
    for vals in itertools.product(*GRID.values()):
        p = dict(zip(GRID, vals))
        m = fit(tr, **p)
        mae = float(np.abs(tu.y - m.predict(X(tu))).mean())
        results.append({"params": p, "tune_mae_log": mae, "model": m})
        print(p, "tune MAE(log ratio):", round(mae, 4), flush=True)
    best = min(results, key=lambda r: r["tune_mae_log"])
    ART.mkdir(exist_ok=True)
    joblib.dump(best["model"], ART / "intel.joblib")
    meta = {"params": best["params"], "tune_mae_log": best["tune_mae_log"], "features": FEATURES,
            "data_path": str(features), "data_md5": file_md5(features), "code_rev": rev,
            "seed": SEED, "n_train": len(tr), "n_tune": len(tu),
            "grid": [{k: r[k] for k in ("params", "tune_mae_log")} for r in results]}
    (ART / "intel_meta.json").write_text(json.dumps(meta, indent=2))
    print("best:", best["params"], round(best["tune_mae_log"], 4))
    return meta


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--features", default=DEFAULT)
    run(ap.parse_args().features)
