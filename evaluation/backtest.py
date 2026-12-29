"""Plan backtest (README section 8, check 4).
python -m evaluation.backtest [--videos PATH] [--subs PATH] [--dates 2019-05-01 ...] [--out reports]

At each planning date, with the same creator pool, budget and prices for both:
  ours     = the optimiser's plan
  baseline = the most-subscribed affordable creators, bought in order while they still fit
Outcome = each chosen creator's FIRST post in the 30 days from the planning date. A creator with no post
in that window is counted as missing, never as zero views and never swapped. Losing dates are reported.
Repeated at rates 0.25 and 1.0 and with square-root pricing, since prices can change the winner.
Dates on or after the Test start need artifacts/FROZEN (Test is run once, after freezing).
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from evaluation.run import md_table
from src.data.features import SPLITS, prepare
from src.model.predict import ART, load
from src.planning import optimise as O
from src.planning.decide import aliases, build_table, load_cfg, price_inr, snapshot

DATES = ["2019-05-01", "2019-06-01", "2019-07-01", "2019-08-01"]
BRIEF = {"topics": ["skincare", "sunscreen", "college_student"], "budget": 1_000_000}  # the demo brief
WINDOW = pd.Timedelta(days=30)
TEST_START = pd.Timestamp(dict((s, a) for s, a, _ in SPLITS)["test"])


def pricings(main: dict) -> dict:
    out = {f"rate {main['rate_per_subscriber']} (main)": main}
    out |= {f"rate {r}": {**main, "rate_per_subscriber": r} for r in main["sensitivity_rates"]}
    out["square root"] = {**main, "scheme": "sqrt"}
    return out


def by_subscribers(t: pd.DataFrame, budget: int) -> list[str]:
    """Baseline: eligible creators from most to least subscribed, each bought if it still fits the budget."""
    left, out = budget, []
    for r in t[t.eligible].sort_values(["subs", "alias"], ascending=[False, True]).itertuples():
        if r.price <= left:
            out.append(r.alias)
            left -= r.price
    return out


def first_post_views(v: pd.DataFrame, T) -> pd.Series:
    """channel_id -> views of its first post uploaded in [T, T + 30 days). Creators without one are absent."""
    T = pd.Timestamp(T)
    w = v[(v.upload_date >= T) & (v.upload_date < T + WINDOW)]
    return w.sort_values("upload_date", kind="stable").groupby("channel_id").view_count.first()


def score(chosen, t, outcome: pd.Series) -> dict:
    views = pd.Series(chosen, dtype=object).map(outcome)
    return {"n": len(chosen), "spend": float(t.loc[t.alias.isin(chosen), "price"].sum()),
            "observed": int(views.notna().sum()), "missing": int(views.isna().sum()),
            "views": float(views.sum())}  # sum skips missing: never filled with zero


def one_date(v, subs, T, model, q, main_pricing):
    snap, trend = snapshot(v, subs, T)
    t0, _ = build_table(snap, trend, T, BRIEF["topics"], [], model, q)
    t0["subs"] = np.expm1(t0.alias.map(snap.set_index("alias").log_subs).astype(float))
    fp = first_post_views(v, T)
    outcome = pd.Series(fp.to_numpy(), index=fp.index.map(aliases(v.channel_id)))  # alias -> views
    rows = []
    for name, pr in pricings(main_pricing).items():
        t = t0.assign(price=price_inr(t0.subs, pr))
        t["eligible"] = (t.intel_status == "ok") & ~t.blocked & t.price.notna()
        ours = O.solve(t, BRIEF["budget"])
        base = by_subscribers(t, BRIEF["budget"])
        a, b = score(ours, t, outcome), score(base, t, outcome)
        assert a["spend"] <= BRIEF["budget"] and b["spend"] <= BRIEF["budget"]
        rows.append({"pricing": name, "date": str(pd.Timestamp(T).date()), "pool": int(t.eligible.sum()),
                     **{f"ours_{k}": x for k, x in a.items()}, **{f"base_{k}": x for k, x in b.items()},
                     "winner": "ours" if a["views"] > b["views"] else "baseline" if b["views"] > a["views"] else "tie"})
    return rows


def run(videos="data/interim/videos.parquet", subs="data/interim/subs.parquet", dates=DATES, out="reports"):
    if any(pd.Timestamp(d) >= TEST_START for d in dates) and not (ART / "FROZEN").exists():
        raise SystemExit("Refusing Test-period dates: run the backtest once, after freezing (artifacts/FROZEN).")
    v, s = prepare(pd.read_parquet(videos)), pd.read_parquet(subs)
    model, q = load()
    _, main = load_cfg()
    r = pd.DataFrame([row for d in dates for row in one_date(v, s, d, model, q, main)])
    o = Path(out)
    o.mkdir(parents=True, exist_ok=True)
    r.to_csv(o / "backtest.csv", index=False)
    wins = r.groupby("pricing", sort=False).winner.apply(lambda w: f"{(w == 'ours').sum()} of {len(w)}")
    (o / "backtest.md").write_text(
        f"# Plan backtest\n\nBrief: topics {', '.join(BRIEF['topics'])}, budget Rs {BRIEF['budget']:,}. "
        f"Data: {videos}. Prices are SIMULATED.\n\n"
        "Outcome: each chosen creator's first post in the 30 days after the planning date. `missing` = no post "
        "in that window; it is not counted as zero, so `views` sums observed posts only. View counts are as of "
        "the dataset crawl, so later dates had less time to collect views (the same for both plans).\n\n"
        f"## Dates won by our plan\n\n{md_table(wins.reset_index().rename(columns={'winner': 'ours won'}))}\n\n"
        f"## All dates, including losses\n\n{md_table(r)}\n")
    print(r.to_string(index=False))
    return r


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--videos", default="data/interim/videos.parquet")
    ap.add_argument("--subs", default="data/interim/subs.parquet")
    ap.add_argument("--dates", nargs="+", default=DATES)
    ap.add_argument("--out", default="reports")
    a = ap.parse_args()
    run(a.videos, a.subs, a.dates, a.out)
