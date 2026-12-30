import itertools

import numpy as np
import pandas as pd

from src.agents import auditor, trend
from src.planning import optimise as O
from src.planning.decide import price_inr

POLICY = {"risk_weight": 0.25, "review_factor": 0.9, "trend_tiebreak": 0.015}
AUD = {"z_review": 5.0, "min_topic_posts": 3, "recent_posts": 5, "sub_weeks": 26}


def brute(costs, values, cap):
    best, pick = 0.0, ()
    for r in range(len(costs) + 1):
        for c in itertools.combinations(range(len(costs)), r):
            if sum(costs[i] for i in c) <= cap and sum(values[i] for i in c) > best + 1e-9:
                best, pick = sum(values[i] for i in c), c
    return best


def table(points, prices, blocked=(), review=()):
    n = len(points)
    t = pd.DataFrame({"alias": [f"C{i:03d}" for i in range(n)], "point": np.array(points, float),
                      "price": np.array(prices, float)})
    t["low"] = t.point * 0.5
    t["intel_status"] = "ok"
    t["blocked"] = t.alias.isin(blocked)
    t["audit_status"] = np.where(t.blocked, "blocked", np.where(t.alias.isin(review), "review", "pass"))
    t["value_base"] = t.point - 0.25 * (t.point - t.low)
    t["review_mult"] = np.where(t.audit_status == "review", 0.9, 1.0)
    t["trend_mult"] = 1.0
    t["value"] = t.value_base * t.review_mult
    t["eligible"] = ~t.blocked
    t["warnings"] = [["recent posts match excluded term(s): x"] if b else [] for b in t.blocked]
    return t


def test_knapsack_matches_brute_force_and_respects_budget():
    rng = np.random.default_rng(0)
    for _ in range(300):
        n = int(rng.integers(1, 10))
        costs, values = rng.integers(1, 12, n).tolist(), rng.uniform(0, 100, n).tolist()
        cap = int(rng.integers(0, 40))
        got = O.knapsack(costs, values, cap)
        assert sum(costs[i] for i in got) <= cap
        assert np.isclose(sum(values[i] for i in got), brute(costs, values, cap))


def test_blocked_creator_never_bought():
    t = table([1e9, 10, 10], [10000, 10000, 10000], blocked=["C000"])
    p = O.plan(t, 1_000_000)
    assert "C000" not in p["selected"]
    assert any(r["rule"] == "audit block" and "C000" in r["without_it_adds"] for r in p["rule_log"])


def test_changing_one_prediction_changes_plan():
    t = table([100, 90, 80], [10000, 10000, 10000])
    assert O.plan(t, 20000)["selected"] == ["C000", "C001"]
    t2 = table([100, 90, 500], [10000, 10000, 10000])
    assert set(O.plan(t2, 20000)["selected"]) == {"C002", "C000"}


def test_budget_edit_gives_fresh_optimum():
    rng = np.random.default_rng(1)
    t = table(rng.uniform(0, 1000, 9), rng.integers(2, 12, 9) * 5000)
    for budget in (60000, 30000, 15000):  # e.g. "cut it to 6 lakh" style edits
        sel = O.plan(t, budget)["selected"]
        s = t[t.alias.isin(sel)]
        assert s.price.sum() <= budget
        assert np.isclose(s.value.sum(), brute((t.price // 5000).astype(int).tolist(), t.value.tolist(), budget // 5000))


def test_review_lowers_value_and_logs_rule():
    t = table([100, 95], [10000, 10000], review=["C000"])
    p = O.plan(t, 10000)
    assert p["selected"] == ["C001"]
    assert p["rule_log"][0]["rule"] == "review penalty"


def test_why_not_forces_and_reports_displacement_or_substitute():
    t = table([100, 90, 50], [10000, 10000, 10000], blocked=["C001"])
    cur = O.plan(t, 10000)["selected"]
    w = O.why_not(t, 10000, "C002", cur)
    assert w["outcome"] == "forced" and w["displaces"] == ["C000"] and w["plan"]["selected"] == ["C002"]
    b = O.why_not(t, 10000, "C001", cur)
    assert b["outcome"] == "not_possible" and b["substitute"] == "C002"


def test_price_simulated_rounding_and_minimum():
    assert price_inr([3_000_000, 1000, 12_345], {"rate_per_subscriber": 0.5, "round_to": 5000, "minimum": 10000}).tolist() == [1_500_000, 10000, 10000]
    assert np.isnan(price_inr([np.nan], {"rate_per_subscriber": 0.5, "round_to": 5000, "minimum": 10000})[0])


def test_auditor_mad_zero_review_missing_unknown_exclusion_blocked():
    st, why, _ = auditor.robust_outlier([5, 5, 5, 5, 5], 5, 5, "views")
    assert st == "review" and "MAD 0" in why
    st, why, _ = auditor.robust_outlier([0.1 + 0.2, 0.3, 0.1 + 0.2, 0.3, 0.3 - 1e-16], 9, 5, "views")
    assert st == "review" and "MAD 0" in why  # float rounding is not a real spread
    assert auditor.robust_outlier([1, 2], 3, 5, "views")[0] == "unknown"
    tok = auditor.token_hashes("My vodka party haul")
    s, checks = auditor.check("C1", np.array([10., 12, 11, 13, 12]), [5.0], [5.1, 4.9, 5.0, 5.2, 4.8], 4, tok, ["vodka"], AUD)
    assert s == "blocked"
    s, _ = auditor.check("C1", np.array([]), [5.0], [5.1, 4.9, 5.0, 5.2, 4.8], 4, tok, [], AUD)
    assert s == "unknown"  # missing subscriber history is unknown, never pass


def test_trend_rising_requires_five_creators():
    cfg = {"recent_weeks": 4, "previous_weeks": 8, "rising_ratio": 1.1, "falling_ratio": 0.9, "min_creators": 5, "min_topic_posts": 10}
    T = pd.Timestamp("2019-06-01")
    def posts(n_creators_growing):
        rows = []
        for w in range(12):
            day = T - pd.Timedelta(weeks=12 - w) - pd.Timedelta(days=T.day_of_week)
            for c in range(10):
                topic = (w >= 8 and c < n_creators_growing) or (w < 8 and c == 9 and w % 4 == 0)
                rows.append({"channel_id": f"c{c}", "upload_date": day, **{f"topic_{k}": topic for k in trend.TOPICS}})
        return pd.DataFrame(rows)
    assert trend.run(posts(6), T, cfg)["skincare"]["status"] == "rising"
    assert trend.run(posts(3), T, cfg)["skincare"]["status"] == "flat"


def test_best_alternative_is_cheapest_swap_not_biggest_name():
    # Plan = C000 + C001. C002 has the biggest unselected value but would displace both; C003 is the true runner-up.
    assert O.plan(table([100, 90, 120, 85], [10000, 10000, 20000, 10000]), 20000)["best_alternative"] == "C003"


def test_topic_fit_needs_product_posts_only_for_product_campaigns():
    from src.planning.decide import topic_fit
    pool = {"min_topic_posts": 10, "min_product_posts": 3, "product_topics": ["skincare", "sunscreen"]}
    c = pd.DataFrame({"topic_support_skincare": [0, 3, 2, 9], "topic_support_sunscreen": [0, 0, 3, 0],
                      "topic_support_college_student": [40, 7, 7, 0], "topic_support_budget": [0, 0, 0, 0]})
    assert topic_fit(c, ["skincare", "college_student"], pool).tolist() == [False, True, False, False]
    assert topic_fit(c, ["skincare", "sunscreen", "college_student"], pool).tolist() == [False, True, True, False]
    assert topic_fit(c, ["college_student"], pool).tolist() == [True, False, False, False]


def handbook():
    """The worked example: invented test points, one post each."""
    t = table([9, 6, 4, 7], [500000, 300000, 200000, 400000])
    return t.assign(alias=list("ABCD"), value=[9.0, 6.0, 4.0, 7.0], value_base=[9.0, 6.0, 4.0, 7.0])


def test_worked_budget_change():
    t = handbook()
    assert set(O.plan(t, 1_000_000)["selected"]) == set("ABC")
    w = O.why_not(t, 1_000_000, "D", list("ABC"))
    assert set(w["plan"]["selected"]) == set("BCD") and w["plan"]["spend"] == 900000 and w["preference_change"] == -2
    assert set(O.plan(t, 600_000)["selected"]) == set("CD")


def test_each_agent_can_change_the_purchase_alone():
    from src.planning.decide import decide
    pricing = {"rate_per_subscriber": 0.5, "round_to": 5000, "minimum": 10000}
    c = pd.DataFrame({"alias": ["C001", "C002"], "base": [100.0, 100.0], "hist_count": [50, 50],
                      "topic_support_skincare": [20, 0], "topic_support_budget": [0, 20], "log_subs": np.log1p([20000, 20000])})

    def bought(points=(100, 101), status=("pass", "pass"), skincare="flat"):
        p = np.array(points, float)
        preds = pd.DataFrame({"status": "ok", "point": p, "low": p / 2, "high": p * 2})
        audits = [{"alias": a, "status": s, "evidence": []} for a, s in zip(c.alias, status)]
        t = decide(c, preds, {"skincare": {"status": skincare}, "budget": {"status": "flat"}}, audits,
                   ["skincare", "budget"], POLICY, pricing)
        return O.plan(t, 10000)["selected"]
    assert bought() == ["C002"]
    assert bought(points=(103, 101)) == ["C001"]                       # forecast
    assert bought(status=("pass", "review")) == ["C001"]               # audit warning
    assert bought(points=(1, 1e9), status=("pass", "blocked")) == ["C001"]  # no forecast admits a blocked creator
    assert bought(skincare="rising") == ["C001"]                       # trend breaks a near-tie
    assert bought(points=(90, 101), skincare="rising") == ["C002"]     # but only a near-tie
