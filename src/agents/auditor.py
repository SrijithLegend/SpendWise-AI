"""Campaign Auditor: rules and statistics, no ML. Unusual metrics are "worth checking", never "fraud".
A missing signal is "unknown", never "pass". MAD of 0 is never divided by: it goes to review."""
import hashlib
import re

import numpy as np
import pandas as pd

ORDER = {"blocked": 3, "review": 2, "unknown": 1, "pass": 0}


def token_hashes(text: str) -> set[str]:
    """Lowercase words as short hashes, so a creator snapshot can be matched without storing titles."""
    return {hashlib.sha1(w.encode()).hexdigest()[:12] for w in re.findall(r"[a-z0-9]+", text.lower())}


def robust_outlier(history, latest, z_limit, what):
    """Is latest far from the creator's own median, in MAD units?"""
    h = np.asarray(history, float)
    h = h[~np.isnan(h)]
    if len(h) < 4 or latest is None or np.isnan(latest):
        return "unknown", f"too little {what} history to judge", f"collect more {what} data"
    med = np.median(h)
    mad = np.median(np.abs(h - med))
    if mad == 0:
        return "review", f"{what} never varies (MAD 0), cannot judge spread", f"look at the raw {what} series"
    z = abs(latest - med) / mad
    if z > z_limit:
        return "review", f"latest {what} is {z:.1f} MADs from usual, worth checking", f"check the {what} spike by hand"
    return "pass", f"latest {what} within usual range ({z:.1f} MADs)", "none"


def check(alias, sub_deltas, recent_lv, past_lv, topic_support, tokens, exclusions, cfg):
    checks = []
    st, why, nxt = robust_outlier(sub_deltas[:-1], sub_deltas[-1] if len(sub_deltas) else None,
                                  cfg["z_review"], "weekly subscriber change")
    checks.append({"check": "subscriber_jump", "status": st, "reason": why, "next_check": nxt})
    worst = max(recent_lv, key=lambda x: abs(x - np.median(past_lv)), default=None) if len(past_lv) else None
    st, why, nxt = robust_outlier(past_lv, worst, cfg["z_review"], "views")
    checks.append({"check": "recent_views", "status": st, "reason": why, "next_check": nxt})
    if topic_support >= cfg["min_topic_posts"]:
        checks.append({"check": "topic_fit", "status": "pass", "reason": f"{topic_support} past posts on the brief's topics", "next_check": "none"})
    else:
        checks.append({"check": "topic_fit", "status": "review", "reason": f"only {topic_support} past posts on the brief's topics", "next_check": "review recent content"})
    hit = [e for e in exclusions if token_hashes(e) and token_hashes(e) <= tokens]
    if hit:
        checks.append({"check": "exclusions", "status": "blocked", "reason": f"recent posts match excluded term(s): {', '.join(hit)}", "next_check": "confirm with the brand before overriding"})
    elif exclusions and not tokens:
        checks.append({"check": "exclusions", "status": "unknown", "reason": "no recent text to check exclusions", "next_check": "review content by hand"})
    status = max((c["status"] for c in checks), key=ORDER.get)
    return status, checks


def run(cands: pd.DataFrame, v: pd.DataFrame, subs: pd.DataFrame, T, brief_topics, exclusions, cfg, as_of=None):
    """cands: as-of rows with alias + channel_id. Uses only posts <= T - 30d and snapshots <= T - 7d."""
    T = pd.Timestamp(T)
    hv = v[v.upload_date <= T - pd.Timedelta(days=30)]
    hs = subs[subs.datetime <= T - pd.Timedelta(days=7)].sort_values("datetime")
    by_v, by_s = dict(tuple(hv.groupby("channel_id"))), dict(tuple(hs.groupby("channel")))
    reports = []
    for r in cands.itertuples():
        g = by_v.get(r.channel_id, hv.iloc[:0])
        s = by_s.get(r.channel_id, hs.iloc[:0]).tail(cfg["sub_weeks"] + 1)
        lv = np.log1p(g.view_count.to_numpy(float))
        n = cfg["recent_posts"]
        recent = g.tail(20)
        tokens = token_hashes(" ".join(recent.title.fillna("") + " " + recent.tags.fillna("")))
        support = sum(getattr(r, f"topic_support_{t}") for t in brief_topics)
        status, checks = check(r.alias, np.diff(s.subs.to_numpy(float)), lv[-n:], lv[:-n][-50:],
                               support, tokens, exclusions, cfg)
        reports.append({"agent": "campaign_auditor", "alias": r.alias, "as_of": str(T.date()), "status": status,
                        "evidence": checks, "support_count": len(g),
                        "limitations": "keyword and statistics checks only; no content review",
                        "effect_on_plan": {"blocked": "never bought", "review": "value x0.9 and a warning",
                                           "unknown": "warning shown", "pass": "none"}[status]})
    return reports
