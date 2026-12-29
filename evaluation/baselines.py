"""Metrics and history baselines (README section 8, check 2)."""
import numpy as np
import pandas as pd


def metrics(views, pred, base):
    """MAE and median absolute error in views, and MAE on the log ratio log((v+1)/(base+1))."""
    views, pred, base = (np.asarray(a, float) for a in (views, pred, base))
    err = np.abs(views - pred)
    return {"mae_views": float(err.mean()), "medae_views": float(np.median(err)),
            "mae_log_ratio": float(np.abs(np.log((views + 1) / (pred + 1))).mean())}


def baselines(df: pd.DataFrame) -> dict:
    """Predicted views per baseline, on identical rows."""
    return {"mean_last5": df.mean5.to_numpy(float), "median10_base": df.base.to_numpy(float)}


def coverage(df: pd.DataFrame, pred: pd.DataFrame) -> pd.DataFrame:
    """Share of actual views inside [low, high] and mean width, overall and by history size / volatility."""
    d = df.assign(inside=(df.views >= pred.low) & (df.views <= pred.high), width=pred.high - pred.low)
    d["history"] = pd.cut(d.hist_count, [4, 19, 99, np.inf], labels=["5-19", "20-99", "100+"])
    d["volatility"] = pd.cut(d.spread_mad, [-np.inf, 0.3, 0.7, np.inf], labels=["low <0.3", "mid 0.3-0.7", "high >0.7"])
    rows = [{"group": "all", "bucket": "all", "n": len(d), "coverage": d.inside.mean(), "mean_width": d.width.mean()}]
    for g in ("history", "volatility"):
        for b, x in d.groupby(g, observed=True):
            rows.append({"group": g, "bucket": str(b), "n": len(x), "coverage": x.inside.mean(), "mean_width": x.width.mean()})
    return pd.DataFrame(rows)
