"""Combine the three agents into one scored candidate table (README sections 9-10).
Rules: hard exclusion beats everything; "review" lowers the preference score and warns;
a rising trend never overrides an audit block and only breaks near-ties."""
import numpy as np
import pandas as pd
import yaml


def load_cfg():
    return yaml.safe_load(open("config/policy.yaml")), yaml.safe_load(open("config/pricing.yaml"))


def price_inr(subs, pricing):
    """SIMULATED price; NaN when no subscriber count is known before the planning date.
    scheme "sqrt" (backtest sensitivity only): rate * sqrt(anchor * subs), equal to the linear price at anchor."""
    s, r = np.asarray(subs, float), pricing["rate_per_subscriber"]
    raw = r * np.sqrt(pricing["sqrt_anchor_subscribers"] * s) if pricing.get("scheme") == "sqrt" else r * s
    p = np.round(raw / pricing["round_to"]) * pricing["round_to"]
    return np.where(np.isnan(p), np.nan, np.maximum(p, pricing["minimum"]))


def decide(cands, preds, trend, audits, brief_topics, policy, pricing) -> pd.DataFrame:
    t = cands[["alias", "base", "hist_count"] + [f"topic_support_{k}" for k in brief_topics]].copy()
    t[["intel_status", "point", "low", "high"]] = preds[["status", "point", "low", "high"]].to_numpy()
    for c in ("point", "low", "high"):
        t[c] = t[c].astype(float)
    t["price"] = price_inr(np.expm1(cands.log_subs.to_numpy(float)), pricing)
    a = {r["alias"]: r for r in audits}
    t["audit_status"] = t.alias.map(lambda x: a[x]["status"])
    t["audit_checks"] = t.alias.map(lambda x: a[x]["evidence"])
    t["value_base"] = t.point - policy["risk_weight"] * (t.point - t.low)
    t["review_mult"] = np.where(t.audit_status == "review", policy["review_factor"], 1.0)
    net = sum(t[f"topic_support_{k}"].gt(0).astype(int) * {"rising": 1, "falling": -1}.get(trend[k]["status"], 0)
              for k in brief_topics)
    t["trend_mult"] = 1 + policy["trend_tiebreak"] * np.sign(net)
    t["value"] = t.value_base * t.review_mult * t.trend_mult  # preference score, never "predicted views"
    t["blocked"] = t.audit_status == "blocked"
    t["eligible"] = (t.intel_status == "ok") & ~t.blocked & t.price.notna()
    t["warnings"] = [warnings(r) for r in t.itertuples()]
    return t


def warnings(r) -> list[str]:
    w = [c["reason"] for c in r.audit_checks if c["status"] in ("review", "unknown", "blocked")]
    if r.intel_status != "ok":
        w.append("fewer than 5 eligible posts: no forecast")
    if np.isnan(r.price):
        w.append("no subscriber count before the planning date: price unknown")
    return w


def aliases(channel_ids) -> dict:
    """Stable C001, C002... by hashed id order, so no alias reveals anything about a creator."""
    import hashlib
    ids = sorted(set(channel_ids), key=lambda c: hashlib.sha1(c.encode()).hexdigest())
    return {c: f"C{i + 1:03d}" for i, c in enumerate(ids)}


def snapshot(v, subs, T):
    """Everything the live app needs as of the planning date, keyed by alias only (no channel IDs, no titles).
    v: prepare()d posts. Returns (creator table, trend reports)."""
    from src.agents import auditor, trend
    from src.data.features import asof_rows
    policy, _ = load_cfg()
    c = asof_rows(v, subs, T, topics=[])
    c["alias"] = c.channel_id.map(aliases(v.channel_id))
    c = pd.concat([c, auditor.inputs(c, v, subs, T, policy["auditor"])], axis=1)
    return c.drop(columns=["channel_id"]).reset_index(drop=True), trend.run(v, T, policy["trend"])


def topic_fit(c, topics, pool) -> pd.Series:
    """Enough past posts on the brief's topics, including some on the product itself, not only on the audience."""
    ok = c[[f"topic_support_{k}" for k in topics]].sum(axis=1) >= pool["min_topic_posts"]
    if set(topics) & set(pool["product_topics"]):
        ok &= c[[f"topic_support_{k}" for k in pool["product_topics"]]].max(axis=1) >= pool["min_product_posts"]
    return ok


def build_table(snap, trend_r, T, topics, exclusions, model, q, duration_bucket=1):
    """Brief -> candidate pool -> three agents -> decision table. Returns (table, agent reports)."""
    from src.agents import auditor, intel
    from src.data.features import TOPICS
    policy, pricing = load_cfg()
    c = snap.assign(duration_bucket=duration_bucket, **{f"topic_{k}": k in topics for k in TOPICS})
    c = c[topic_fit(c, topics, policy["pool"])].reset_index(drop=True)
    preds, intel_r = intel.run(c, model, q, T)
    audit_r = auditor.run(c, topics, exclusions, policy["auditor"], T)
    t = decide(c, preds, trend_r, audit_r, topics, policy, pricing)
    return t, {"intel": intel_r, "trend": [trend_r[k] for k in topics], "auditor": audit_r}
