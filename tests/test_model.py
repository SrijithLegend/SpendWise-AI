import numpy as np
import pandas as pd
import pytest

from evaluation import run as ev
from evaluation.baselines import coverage, metrics
from src.data import features as F
from src.model import predict as P
from src.model.calibrate import conformal_q
from src.model.train import fit
from tests.test_features import synth


def test_conformal_rank():
    assert conformal_q(range(1, 11)) == 9  # ceil(11 * 0.8) = 9th smallest
    assert conformal_q([1, 2, 3]) == float("inf")  # rank 4 > n
    assert conformal_q(range(1, 20)) == 16  # ceil(20 * 0.8) = 16 exactly, no float drift


def test_ranges_ordered_nonnegative_and_unavailable():
    v, s = synth(seed=3)
    f = F.build(v, s)
    m = fit(f, max_iter=20)
    short = f.head(3).assign(hist_count=3)
    p = P.predict(pd.concat([f, short], ignore_index=True), m, q=1.3)
    ok = p[p.status == "ok"]
    assert len(ok) == len(f)
    assert (ok.low <= ok.point).all() and (ok.point <= ok.high).all() and (ok.low >= 0).all()
    assert (p.status.tail(3) == "unavailable").all() and p.tail(3).point.isna().all()


def test_metrics_and_coverage():
    r = metrics([10, 20], [12, 20], [9, 9])
    assert r["mae_views"] == 1 and r["medae_views"] == 1
    assert np.isclose(r["mae_log_ratio"], np.log(13 / 11) / 2)
    d = pd.DataFrame({"views": [5, 50], "hist_count": [10, 200], "spread_mad": [0.1, 0.9]})
    c = coverage(d, pd.DataFrame({"low": [1, 60], "high": [10, 90]}))
    assert c.iloc[0].coverage == 0.5 and c.iloc[0].mean_width == 19.5


def test_test_split_refused_before_freeze(tmp_path, monkeypatch):
    monkeypatch.setattr(ev, "ART", tmp_path)
    with pytest.raises(SystemExit):
        ev.run(split="test")


def test_scale_is_volatility_plus_constant():
    assert np.allclose(P.scale(pd.DataFrame({"spread_mad": [0.0, 0.5]})), [0.6, 1.1])
