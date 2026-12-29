"""Trend Scout: weekly share of each topic among all eligible posts; last 4 complete weeks vs previous 8."""
import pandas as pd

from src.data.features import TOPICS


def run(v: pd.DataFrame, T, cfg: dict) -> dict:
    """v: prepare()d posts. Uses only posts before T. Returns {topic: agent report}."""
    T = pd.Timestamp(T)
    week_end = T.normalize() - pd.Timedelta(days=T.day_of_week)  # Monday of T's week: weeks before it are complete
    r0 = week_end - pd.Timedelta(weeks=cfg["recent_weeks"])
    p0 = r0 - pd.Timedelta(weeks=cfg["previous_weeks"])
    w = v[(v.upload_date >= p0) & (v.upload_date < week_end)]
    rec, prev = w[w.upload_date >= r0], w[w.upload_date < r0]
    out = {}
    for tp in TOPICS:
        col = f"topic_{tp}"
        s_rec = rec[col].mean() if len(rec) else float("nan")
        s_prev = prev[col].mean() if len(prev) else float("nan")
        n_topic = int(w[col].sum())
        # creators whose weekly rate of topic posts went up
        rate = lambda d, weeks: d[d[col]].groupby("channel_id").size() / weeks
        grow = rate(rec, cfg["recent_weeks"]).sub(rate(prev, cfg["previous_weeks"]), fill_value=0)
        n_grow = int((grow > 0).sum())
        ratio = s_rec / s_prev if s_prev and s_prev > 0 else float("nan")
        if n_topic < cfg["min_topic_posts"] or ratio != ratio:
            status = "insufficient"
        elif ratio >= cfg["rising_ratio"] and n_grow >= cfg["min_creators"]:
            status = "rising"
        elif ratio <= cfg["falling_ratio"]:
            status = "falling"
        else:
            status = "flat"
        out[tp] = {"agent": "trend_scout", "alias": None, "as_of": str(T.date()), "status": status,
                   "evidence": {"topic": tp, "share_last_4w": s_rec, "share_prev_8w": s_prev,
                                "ratio": ratio, "creators_growing": n_grow},
                   "support_count": n_topic,
                   "limitations": "share of posts, not of views; English YouTube Howto & Style only",
                   "effect_on_plan": "breaks near-ties only (within ~3%)"}
    return out
