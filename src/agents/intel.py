"""Influencer Intel agent: wraps the trained model's predictions in the common agent format."""
import pandas as pd

from src.model.predict import predict, version


def run(cands: pd.DataFrame, model, q: float, as_of) -> tuple[pd.DataFrame, list[dict]]:
    p = predict(cands, model, q)
    reports = [{"agent": "influencer_intel", "alias": a, "as_of": str(as_of)[:10], "status": r.status,
                "model_version": version(),
                "evidence": {"unit": "views", "expected_views": r.point, "low": r.low, "high": r.high, "usual_level": b,
                             "relative_to_usual": (r.point + 1) / (b + 1), "range_pct": 80},
                "support_count": int(h), "limitations": "organic posts, views recorded Oct-Nov 2019, English YouTube",
                "effect_on_plan": "sets expected views and range used in the policy value"}
               for a, r, b, h in zip(cands.alias, p.itertuples(), cands.base, cands.hist_count)]
    return p, reports
