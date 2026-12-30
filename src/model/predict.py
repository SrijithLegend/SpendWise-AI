"""Influencer Intel predictions: point, 80% range, status. Shared by train/calibrate/evaluation/app."""
import hashlib
import json
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

ART = Path("artifacts")
S_ADD = 0.6  # chosen on Tune for even coverage across steady and volatile creators
MIN_POSTS = 5
FEATURES = ["log_base", "spread_mad", "trend", "hist_count", "like_view", "days_since_last",
            "posts_30d", "posts_90d", "log_subs", "subs_growth_4w", "subs_growth_12w",
            "snap_age_days", "subs_missing", "month", "weekday", "duration_bucket",
            "topic_skincare", "topic_sunscreen", "topic_college_student", "topic_budget",
            "topic_rel_skincare", "topic_rel_sunscreen", "topic_rel_college_student", "topic_rel_budget",
            "topic_support_skincare", "topic_support_sunscreen", "topic_support_college_student",
            "topic_support_budget"]


def X(df):
    # No past posts on a topic -> relative performance 0; topic_support_* = 0 marks it as unknown.
    # (sklearn's binning also crashes on an all-NaN column, which sparse topics can produce.)
    x = df[FEATURES].astype(float)
    rel = [c for c in FEATURES if c.startswith("topic_rel_")]
    x[rel] = x[rel].fillna(0.0)
    return x


def scale(df):
    """Creator volatility s = MAD of recent log views + 0.6."""
    return df.spread_mad.to_numpy(float) + S_ADD


def load():
    return joblib.load(ART / "intel.joblib"), json.loads((ART / "calibration.json").read_text())["q"]


@lru_cache
def version() -> str:
    """Short fingerprint of the trained model and its calibration, so a purchase traces back to them."""
    files = [ART / "intel.joblib", ART / "calibration.json"]
    return hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()[:10] if all(f.exists() for f in files) else "untrained"


def predict(df: pd.DataFrame, model, q: float) -> pd.DataFrame:
    out = pd.DataFrame({"status": "unavailable", "y_hat": np.nan, "point": np.nan,
                        "low": np.nan, "high": np.nan}, index=df.index)
    ok = df.hist_count.ge(MIN_POSTS) & df.base.notna()
    if not ok.any():
        return out
    d = df[ok]
    y_hat, s, b = model.predict(X(d)), scale(d), d.base.to_numpy(float) + 1
    out.loc[ok, "status"] = "ok"
    out.loc[ok, "y_hat"] = y_hat
    for col, shift in (("point", 0), ("low", -q * s), ("high", q * s)):
        out.loc[ok, col] = np.clip(b * np.exp(y_hat + shift) - 1, 0, None)
    return out
