"""80% range from the Calibrate split (README section 7). python -m src.model.calibrate [--features PATH]"""
import argparse
import json
import math

import joblib
import numpy as np
import pandas as pd

from src.model.predict import ART, S_FLOOR, X, scale

LEVEL = 0.80


def conformal_q(scores, level=LEVEL):
    """Score at rank ceil((n + 1) * level), 1-indexed; inf if that rank exceeds n."""
    s = np.sort(np.asarray(scores, float))
    r = math.ceil(round((len(s) + 1) * level, 9))
    return float("inf") if r > len(s) else float(s[r - 1])


def run(features="data/processed/features.parquet"):
    f = pd.read_parquet(features)
    c = f[f.split == "calibrate"]
    m = joblib.load(ART / "intel.joblib")
    q = conformal_q(np.abs(c.y - m.predict(X(c))) / scale(c))
    out = {"q": q, "level": LEVEL, "s_floor": S_FLOOR, "n_calibrate": len(c), "data_path": str(features)}
    (ART / "calibration.json").write_text(json.dumps(out, indent=2))
    print(out)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--features", default="data/processed/features.parquet")
    run(ap.parse_args().features)
