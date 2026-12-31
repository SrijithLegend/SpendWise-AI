"""What could make this plan wrong: specific failure conditions for the creators in it, next to how the
forecasts did on posts the model had never seen. Every number comes from the plan or from reports/."""
from pathlib import Path

import pandas as pd

from src.planning.explain import indian

THIN = 20  # past posts; ranges were measurably less reliable below this (see reports/coverage_test.csv)


def tested(reports=Path("reports")) -> dict | None:
    """Measured results shown to the manager. None when the reports are absent: then nothing is claimed."""
    try:
        cov = pd.read_csv(reports / "coverage_test.csv").set_index(["group", "bucket"])
        met = pd.read_csv(reports / "metrics_test.csv").set_index("method")
        bt = pd.read_csv(reports / "backtest.csv")
    except FileNotFoundError:
        return None
    bt = bt[bt.pricing.str.contains("main")]
    return {"posts": int(cov.loc[("all", "all"), "n"]), "period": "May to August 2019",
            "coverage_pct": round(100 * cov.loc[("all", "all"), "coverage"], 1),
            "coverage_thin_pct": round(100 * cov.loc[("history", "5-19"), "coverage"], 1),
            "mean_range_width": round(cov.loc[("all", "all"), "mean_width"]),
            "mae": {k: int(v + 0.5) for k, v in met.mae_views.items()},
            "median_error": {k: int(v + 0.5) for k, v in met.medae_views.items()},
            "replay": {"dates": len(bt), "won": int((bt.winner == "ours").sum()),
                       "no_post": int(bt.ours_missing.sum()), "bought": int(bt.ours_n.sum()),
                       "rows": [{"date": r.date, "ours_views": round(r.ours_views), "most_followed_views": round(r.base_views),
                                 "ours_missing": int(r.ours_missing), "ours_bought": int(r.ours_n),
                                 "most_followed_missing": int(r.base_missing), "most_followed_bought": int(r.base_n)}
                                for r in bt.itertuples()]}}


def risks(s: pd.DataFrame, evidence: dict | None) -> list[dict]:
    """s: the bought creators' rows of the decision table. Most consequential first."""
    if s.empty:
        return []
    out, total = [], s.point.sum()
    top = s.loc[s.point.idxmax()]
    out.append({"title": f"{top.alias} underperforms",
                "detail": f"{top.alias} carries {round(100 * top.point / total)}% of the expected views. At the low end of its range "
                          f"the plan loses {indian(top.point - top.low)} of {indian(total)} expected views.",
                "check": f"Look at {top.alias}'s latest posts before paying."})
    if evidence:
        r = evidence["replay"]
        out.append({"title": "A creator does not post in time",
                    "detail": f"When we replayed four past planning dates, {r['no_post']} of the {r['bought']} creators bought "
                              "posted nothing in the next 30 days.",
                    "check": "Agree a posting date before paying."})
        out.append({"title": "A result lands outside its range",
                    "detail": f"On {indian(evidence['posts'])} later posts, {evidence['coverage_pct']}% landed inside the 80% range. "
                              "So about one creator in five can miss it, high or low.",
                    "check": "Judge the plan on its total, not on one creator."})
    thin = s[s.hist_count < THIN].alias.tolist()
    if thin:
        tail = f" Ranges for creators with 5 to 19 past posts held only {evidence['coverage_thin_pct']}% of the time." if evidence else ""
        out.append({"title": "Short track record", "detail": f"{', '.join(thin)} had fewer than {THIN} past posts.{tail}",
                    "check": "Treat these ranges as too narrow."})
    flagged = s[s.audit_status.isin(["review", "unknown"]) | s.warnings.map(len).gt(0)].alias.tolist()
    if flagged:
        out.append({"title": "Something is worth checking",
                    "detail": f"{', '.join(flagged)}: a number looks unusual or is missing. That can have an ordinary cause.",
                    "check": "See the note beside each creator."})
    dear = s.loc[s.price.idxmax()]
    out.append({"title": "Real prices differ",
                "detail": f"Every price is simulated from subscriber count. {dear.alias} is the largest purchase at Rs {indian(dear.price)}; "
                          "a higher quote changes what fits.",
                "check": "Get quotes, then plan again with the real budget."})
    return out
