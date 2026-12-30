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
    if mad <= 1e-6 * max(1.0, abs(med)):  # zero up to float rounding
        return "review", f"{what} never varies (MAD 0), cannot judge spread", f"look at the raw {what} series"
    z = abs(latest - med) / mad
    if z > z_limit:
        return "review", f"latest {what} far outside the usual range ({z:.1f} times the typical swing)", f"check the {what} spike by hand"
    return "pass", f"latest {what} within the usual range ({z:.1f} times the typical swing)", "none"


def check(alias, sub_deltas, recent_lv, past_lv, topic_support, tokens, exclusions, cfg):
    checks = []
    st, why, nxt = robust_outlier(sub_deltas[:-1], sub_deltas[-1] if len(sub_deltas) else None,
                                  cfg["z_review"], "weekly subscriber change")
    checks.append({"check": "subscriber_jump", "status": st, "reason": why, "next_check": nxt})
    med = np.median(past_lv) if len(past_lv) else None
    worst = max(recent_lv, key=lambda x: abs(x - med), default=None) if len(past_lv) else None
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


def inputs(cands: pd.DataFrame, v: pd.DataFrame, subs: pd.DataFrame, T, cfg) -> pd.DataFrame:
    """Per-creator audit inputs, precomputable into the app snapshot (no titles: words are hashed).
    Uses only posts <= T - 30d and snapshots <= T - 7d."""
    T = pd.Timestamp(T)
    hv = v[v.upload_date <= T - pd.Timedelta(days=30)]
    hs = subs[subs.datetime <= T - pd.Timedelta(days=7)].sort_values("datetime")
    by_v, by_s = dict(tuple(hv.groupby("channel_id"))), dict(tuple(hs.groupby("channel")))
    n, rows = cfg["recent_posts"], []
    for ch in cands.channel_id:
        g = by_v.get(ch, hv.iloc[:0])
        s = by_s.get(ch, hs.iloc[:0]).tail(cfg["sub_weeks"] + 1)
        lv = np.log1p(g.view_count.to_numpy(float))
        recent = g.tail(20)
        rows.append({"sub_deltas": np.diff(s.subs.to_numpy(float)).tolist(), "recent_lv": lv[-n:].tolist(),
                     "past_lv": lv[:-n][-50:].tolist(),
                     "tokens": sorted(token_hashes(" ".join(recent.title.fillna("") + " " + recent.tags.fillna(""))))})
    return pd.DataFrame(rows, index=cands.index)


def run(c: pd.DataFrame, brief_topics, exclusions, cfg, T) -> list[dict]:
    """c: candidates with alias, topic_support_* and the inputs() columns."""
    reports = []
    for r in c.itertuples():
        support = sum(getattr(r, f"topic_support_{t}") for t in brief_topics)
        status, checks = check(r.alias, np.asarray(r.sub_deltas, float), list(r.recent_lv), list(r.past_lv),
                               support, set(r.tokens), exclusions, cfg)
        reports.append({"agent": "campaign_auditor", "alias": r.alias, "as_of": str(pd.Timestamp(T).date()),
                        "status": status, "evidence": checks, "support_count": int(r.hist_count),
                        "limitations": "keyword and statistics checks only; no content review",
                        "effect_on_plan": {"blocked": "never bought", "review": "value x0.9 and a warning",
                                           "unknown": "warning shown", "pass": "none"}[status]})
    return reports
