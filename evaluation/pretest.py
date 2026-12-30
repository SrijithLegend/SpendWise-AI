"""Two questions answered on planning dates BEFORE the Test period -> reports/pretest.md
python -m evaluation.pretest

1. Topic-fit rule: how do different minimums of past topic / product posts do? (Used to choose config/policy.yaml.)
2. Does the trained model improve the plan? Same planner and rule, but valuing creators by their plain
   median-of-10 views instead of the model's forecast.
Same brief, budget, prices and outcome as evaluation.backtest. Three dates only: a guide, not proof.
"""
import copy
from pathlib import Path

import numpy as np
import pandas as pd

import src.planning.decide as D
from evaluation.backtest import BRIEF, TEST_START, WINDOW, by_subscribers, first_post_views, score
from evaluation.run import md_table
from src.data.features import prepare
from src.model.predict import load
from src.planning import optimise as O

DATES = ["2018-11-01", "2018-12-01", "2019-01-01"]
RULES = [(3, 0), (5, 0), (10, 0), (20, 0), (10, 3), (10, 5), (10, 10)]  # (topic posts, product posts)


def table(snap, trend, T, model, q, rule=None):
    """build_table under another topic-fit rule; None = the rule in config/policy.yaml."""
    real = D.load_cfg
    policy, pricing = copy.deepcopy(real())
    if rule:
        policy["pool"].update(min_topic_posts=rule[0], min_product_posts=rule[1])
        policy["auditor"]["min_topic_posts"] = rule[0]
    D.load_cfg = lambda: (policy, pricing)
    try:
        t, _ = D.build_table(snap, trend, T, BRIEF["topics"], [], model, q)
    finally:
        D.load_cfg = real
    return t.assign(subs=np.expm1(t.alias.map(snap.set_index("alias").log_subs).astype(float)))


def run(videos="data/interim/videos.parquet", subs="data/interim/subs.parquet", out="reports"):
    assert all(pd.Timestamp(d) + WINDOW <= TEST_START for d in DATES)
    v, s = prepare(pd.read_parquet(videos)), pd.read_parquet(subs)
    model, q = load()
    rules, forecasts = [], []
    for d in DATES:
        snap, trend = D.snapshot(v, s, d)
        fp = first_post_views(v, d)
        outcome = pd.Series(fp.to_numpy(), index=fp.index.map(D.aliases(v.channel_id)))
        row = lambda chosen, t: {k: x for k, x in score(chosen, t, outcome).items() if k != "spend"}
        for r in RULES:
            t = table(snap, trend, d, model, q, r)
            chosen = O.solve(t, BRIEF["budget"])
            no_product = int(t[t.alias.isin(chosen)][["topic_support_skincare", "topic_support_sunscreen"]].max(axis=1).eq(0).sum())
            rules.append({"topic_posts": r[0], "product_posts": r[1], "date": d, **row(chosen, t), "no_product_posts": no_product,
                          "most_subscribed_views": score(by_subscribers(t, BRIEF["budget"]), t, outcome)["views"]})
        t = table(snap, trend, d, model, q)
        for name, x in (("trained model", t), ("plain median", t.assign(value=t.base * t.review_mult * t.trend_mult))):
            forecasts.append({"forecast": name, "date": d, **row(O.solve(x, BRIEF["budget"]), t)})
        print(d, "done", flush=True)
    a, b = pd.DataFrame(rules), pd.DataFrame(forecasts)
    total = lambda f, by: f.drop(columns="date").groupby(by, sort=False).sum().reset_index()
    o = Path(out)
    a.to_csv(o / "pretest_rules.csv", index=False)
    b.to_csv(o / "pretest_forecasts.csv", index=False)
    (o / "pretest.md").write_text(
        "# Checks on planning dates before the Test period\n\nviews = actual views of each chosen creator's first post in the "
        "next 30 days; missing = no such post (not counted as zero). Three dates, often dominated by one hit post: a guide, not proof.\n\n"
        f"## Topic-fit rule, all dates\n\n{md_table(total(a, ['topic_posts', 'product_posts']))}\n\n## By date\n\n{md_table(a)}\n\n"
        f"## Trained model or plain median in the same planner, all dates\n\n{md_table(total(b, 'forecast'))}\n\n## By date\n\n{md_table(b)}\n")
    print(total(a, ["topic_posts", "product_posts"]).to_string(index=False), "\n", total(b, "forecast").to_string(index=False))


if __name__ == "__main__":
    run()
