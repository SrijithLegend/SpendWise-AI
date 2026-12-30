import numpy as np
import pandas as pd

from src.data import features as F
from src.data.gate import hand_row


def synth(seed=0, n_ch=4, n=80):
    rng = np.random.default_rng(seed)
    vids, subs = [], []
    for c in range(n_ch):
        days = np.sort(rng.choice(np.arange(0, 1300), n, replace=False))
        t = pd.Timestamp("2016-03-01") + pd.to_timedelta(days, "D")
        vids.append(pd.DataFrame(dict(channel_id=f"C{c}", display_id=[f"{c}_{i}" for i in range(n)],
                                      upload_date=t.astype(str), view_count=rng.integers(0, 10**6, n).astype(float),
                                      like_count=rng.integers(0, 10**4, n).astype(float), duration=rng.integers(30, 3000, n).astype(float),
                                      title=rng.choice(["Skincare routine", "Budget haul", "vlog"], n), tags="")))
        w = pd.date_range("2016-01-04", "2019-09-30", freq="7D")
        subs.append(pd.DataFrame(dict(channel=f"C{c}", datetime=w, subs=np.cumsum(rng.integers(0, 500, len(w))).astype(float))))
    return pd.concat(vids), pd.concat(subs)


def test_history_at_least_30_days_older_and_snapshot_before_cutoff():
    v, s = synth()
    f = F.build(v, s)
    assert len(f) > 50
    assert (f.upload_date - f.hist_last_time >= pd.Timedelta(days=30)).all()
    assert (f.snap_time <= f.upload_date - pd.Timedelta(days=7)).all()
    assert f.hist_count.min() >= 5


def test_channel_without_snapshots_is_missing_not_crash():
    v, s = synth(seed=2)
    f = F.build(v, s[s.channel != "C0"])
    c0 = f[f.channel_id == "C0"]
    assert len(c0) > 0 and c0.subs_missing.all() and c0.subs_growth_4w.isna().all()
    assert f.loc[f.channel_id != "C0", "subs_missing"].eq(False).all()


def test_base_matches_brute_force():
    v, s = synth(seed=1)
    f = F.build(v, s).set_index("display_id")
    v["upload_date"] = pd.to_datetime(v.upload_date)
    for did, row in f.sample(30, random_state=0).iterrows():
        g = v[v.channel_id == row.channel_id]
        hist = g[g.upload_date <= row.upload_date - pd.Timedelta(days=30)].sort_values("upload_date")
        assert len(hist) == row.hist_count
        assert np.isclose(np.median(hist.view_count.tail(10)), row.base)
        assert np.isclose(np.log((row.views + 1) / (row.base + 1)), row.y)


def test_topic_flags_whole_word():
    t = F.topic_flags(pd.Series(["My SKINCARE routine", "unicorn example", "uni life on a budget"]))
    assert t.topic_skincare.tolist() == [True, False, False]
    assert t.topic_college_student.tolist() == [False, False, True]
    assert t.topic_budget.tolist() == [False, False, True]


def test_gate_hand_row_matches_when_posts_share_a_day():
    """Upload dates have no time of day; the hand check must break ties by file order like the pipeline."""
    v, s = synth(seed=4, n_ch=1, n=400)
    v["upload_date"] = (pd.to_datetime(v.upload_date).dt.to_period("M").dt.start_time).astype(str)  # many ties
    f = F.build(v, s)
    v["upload_date"] = pd.to_datetime(v.upload_date)
    assert hand_row(v, s, f)["match"]
