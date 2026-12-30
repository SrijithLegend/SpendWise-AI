import numpy as np
import pandas as pd
import pytest

from evaluation import backtest as B
from evaluation import llm_baseline as L
from src.model.predict import FEATURES
from src.planning.decide import price_inr

T = pd.Timestamp("2019-01-01")


def table():
    return pd.DataFrame({"alias": ["C001", "C002", "C003", "C004", "C005"],
                         "subs": [900_000, 500_000, 400_000, 100_000, 2_000_000],
                         "price": [450_000, 250_000, 600_000, 50_000, 1_000_000],
                         "eligible": [True, True, True, True, False]})


def test_baseline_buys_most_subscribed_that_still_fit():
    # C005 is ineligible; C003 no longer fits after C001 + C002; C004 still does
    assert B.by_subscribers(table(), 1_000_000) == ["C001", "C002", "C004"]


def test_first_post_in_window_only():
    v = pd.DataFrame({"channel_id": ["a", "a", "a", "b", "c"],
                      "upload_date": [T - pd.Timedelta(days=1), T + pd.Timedelta(days=5), T + pd.Timedelta(days=2),
                                      T + pd.Timedelta(days=30), T + pd.Timedelta(days=29)],
                      "view_count": [1, 50, 20, 7, 9]})
    o = B.first_post_views(v, T)
    assert o.to_dict() == {"a": 20, "c": 9}  # b's post is on day 30: outside; a's post before T ignored


def test_missing_follow_up_is_not_zero():
    s = B.score(["C001", "C002"], table(), pd.Series({"C001": 100.0}))
    assert (s["observed"], s["missing"], s["views"]) == (1, 1, 100.0)


def test_sqrt_pricing_matches_linear_at_anchor():
    main = {"rate_per_subscriber": 0.5, "round_to": 5000, "minimum": 10000, "sqrt_anchor_subscribers": 100_000}
    sq = {**main, "scheme": "sqrt"}
    assert price_inr([100_000], sq)[0] == price_inr([100_000], main)[0] == 50_000
    assert price_inr([400_000], sq)[0] == 100_000  # 4x the subscribers, 2x the price
    assert np.isnan(price_inr([np.nan], sq)[0])


def test_test_dates_need_freeze(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "ART", tmp_path)
    with pytest.raises(SystemExit):
        B.run(dates=["2019-06-01"])
    monkeypatch.setattr(L, "ART", tmp_path)
    with pytest.raises(SystemExit):
        L.run("test")


def test_parse_views():
    assert L.parse_views(" 12,345 ") == 12345
    for bad in ["about 5000", "-3", "1.5k", "", "5000 views"]:
        assert L.parse_views(bad) is None


class Fake:
    def __init__(self, replies):
        self.replies, self.calls = replies, 0

    def text(self, system, user, timeout=None):
        self.calls += 1
        return self.replies[(self.calls - 1) % len(self.replies)]


def features(n=300):
    rng = np.random.default_rng(1)
    f = pd.DataFrame({c: rng.random(n) for c in FEATURES})
    return f.assign(split=["tune"] * n, base=1000.0, mean5=900.0, views=rng.integers(0, 5000, n).astype(float),
                    channel_id="UCsecretchannel0000000", display_id="secretvid01")


def test_llm_baseline_cached_seeded_and_counts_invalid(tmp_path, monkeypatch):
    p = tmp_path / "f.parquet"
    features().to_parquet(p)
    monkeypatch.setattr(L, "load", lambda: (None, 1.0))
    monkeypatch.setattr(L, "WORKERS", 1)  # the stand-in replies in call order
    monkeypatch.setattr(L, "predict", lambda d, m, q: pd.DataFrame({"point": d.base.to_numpy()}))
    llm = Fake(["1,000", "no idea"])
    m, invalid = L.run("tune", p, tmp_path, llm)
    assert llm.calls == 200 and invalid == 100
    assert set(m.method) == {"influencer_intel", "llm_guess", "mean_last5", "median10_base"}
    again = Fake(["5"])
    assert L.run("tune", p, tmp_path, again)[1] == 100 and again.calls == 0  # served from the cache
    assert L.subset(features(), "tune").index.equals(L.subset(features(), "tune").index)


def test_llm_prompt_has_no_identities():
    p = L.prompt(next(features(1).itertuples()))
    assert "secret" not in p and "UC" not in p


def test_llm_baseline_failures_keep_good_replies_and_give_no_result(tmp_path):
    from src.llm.client import LLMError

    class Flaky:
        down = True

        def text(self, system, user, timeout=None):
            if self.down and user == "b":
                raise LLMError("slow.")
            return user.upper()
    llm, cache = Flaky(), tmp_path / "c.jsonl"
    with pytest.raises(LLMError, match="1 requests failed"):
        L.answers(["a", "b", "c"], llm, cache)
    assert len(cache.read_text().splitlines()) == 2
    llm.down = False
    assert L.answers(["a", "b", "c", "a"], llm, cache) == ["A", "B", "C", "A"]


def test_llm_baseline_gives_up_when_everything_fails(tmp_path):
    from src.llm.client import LLMError

    class Down:
        calls = 0

        def text(self, system, user, timeout=None):
            self.calls += 1
            raise LLMError("daily limit.")
    llm = Down()
    with pytest.raises(LLMError, match="requests failed"):
        L.answers([str(i) for i in range(200)], llm, tmp_path / "c.jsonl")
    assert llm.calls < 200


def test_breakdown_interval_and_trend_check():
    from evaluation import breakdown as B
    rng = np.random.default_rng(0)
    e = pd.DataFrame({"channel_id": np.repeat(np.arange(50), 4), "median": 1.0, "model": 1.0 + rng.normal(-.2, .05, 200)})
    lo, hi = B.interval(e, 200)
    assert lo < (e.model - e["median"]).mean() < hi < 0
    days = pd.date_range("2018-01-01", "2018-12-31")
    d = pd.DataFrame({"upload_date": np.repeat(days, 20)})
    for k in B.TOPICS:
        d[f"topic_{k}"] = (np.arange(len(d)) % 20) < 5  # a constant share: always flat, no error either way
    r = B.trend_check(d, {"rising_ratio": 1.1, "falling_ratio": .9}, until="2018-12-01")
    assert (r.status == "flat").all() and r.err_no_change.max() < 1e-12 and r.date.max() + pd.Timedelta(weeks=4) <= pd.Timestamp("2018-12-01")
