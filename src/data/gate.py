"""Gate 1 (README section 5). Usage: python -m src.data.gate -> reports/data_gate.json"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.data.features import TOPICS, topic_flags


def hand_row(v, s, f):
    """Rebuild one test-period feature row from raw tables with plain pandas; compare to pipeline."""
    row = f[f.split == "test"].sample(1, random_state=7).iloc[0]
    g = v[v.channel_id == row.channel_id].sort_values("upload_date", kind="stable")  # same-day ties: file order
    hist = g[g.upload_date <= row.upload_date - pd.Timedelta(days=30)]
    last = hist.tail(10)
    snap = s[(s.channel == row.channel_id) & (s.datetime <= row.upload_date - pd.Timedelta(days=7))].tail(1)
    hand = {"hist_count": len(hist), "base": float(last.view_count.median()),
            "spread_mad": float((np.log1p(last.view_count) - np.log1p(last.view_count).median()).abs().median()),
            "days_since_last": (row.upload_date - hist.upload_date.iloc[-1]).days,
            "log_subs": float(np.log1p(snap.subs.iloc[0])) if len(snap) else None}
    pipe = {k: (None if pd.isna(row[k]) else float(row[k])) for k in hand}
    match = all((a is None and b is None) or np.isclose(a, b) for a, b in zip(hand.values(), pipe.values()))
    return {"alias_row": "one sampled test row (id withheld)", "hand": hand, "pipeline": pipe, "match": bool(match)}


def run(videos="data/interim/videos.parquet", subs="data/interim/subs.parquet",
        feats="data/processed/features.parquet", out="reports/data_gate.json"):
    v = pd.read_parquet(videos)
    s = pd.read_parquet(subs).sort_values("datetime")
    f = pd.read_parquet(feats)
    dup = int(v.display_id.duplicated().sum())
    v = v.drop_duplicates("display_id")
    v["upload_date"] = pd.to_datetime(v.upload_date)
    elig = v.dropna(subset=["view_count"])
    per = elig.groupby("channel_id").size()
    flags = topic_flags(elig.title.fillna("") + " " + elig.tags.fillna(""))
    test = f[f.split == "test"]
    g = {
        "channels_kept": int(v.channel_id.nunique()), "videos_kept": int(len(v)),
        "date_range": [str(v.upload_date.min().date()), str(v.upload_date.max().date())],
        "duplicate_video_ids": dup,
        "missing_pct": {c: round(float(v[c].isna().mean() * 100), 3) for c in v.columns},
        "creators_15plus_posts": int((per >= 15).sum()),
        "topic_post_counts": {k: int(flags[f"topic_{k}"].sum()) for k in TOPICS},
        "test_posts_with_prior_snapshot_pct": round(float(test.snap_time.notna().mean() * 100), 2),
        "feature_rows_by_split": f.split.value_counts().to_dict(),
        "hand_check": hand_row(elig, s, f),
    }
    g["checks"] = {"creators>=200": g["creators_15plus_posts"] >= 200,
                   "skincare>=300": g["topic_post_counts"]["skincare"] >= 300,
                   "snapshot>=80%": g["test_posts_with_prior_snapshot_pct"] >= 80,
                   "hand_row_match": g["hand_check"]["match"]}
    g["passed"] = all(g["checks"].values())
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(g, indent=2, default=str))
    print(json.dumps(g, indent=2, default=str))
    return g


if __name__ == "__main__":
    if not run()["passed"]:
        raise SystemExit("Gate 1 FAILED: see reports/data_gate.json. Stop here; do not model.")
