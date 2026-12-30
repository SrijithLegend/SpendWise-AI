"""Where the frozen model does better or worse, and whether a rising topic keeps rising.
python -m evaluation.breakdown   (writes reports/breakdown.csv, trend_check.csv and breakdown.md)

Descriptive only: written after the single Test run, changes nothing in the model or the policy.
"""
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from evaluation.run import md_table
from src.data.features import TOPICS
from src.model import train
from src.model.predict import FEATURES, load, predict

SEED, DRAWS = 0, 1000


def groups(d: pd.DataFrame):
    yield "all posts", np.ones(len(d), bool)
    for name, lo, hi in (("5 to 19 past posts", 5, 19), ("20 to 99 past posts", 20, 99), ("100 or more past posts", 100, np.inf)):
        yield name, d.hist_count.between(lo, hi).to_numpy()
    for name, lo, hi in (("steady creators", -np.inf, .3), ("in between", .3, .7), ("volatile creators", .7, np.inf)):
        yield name, ((d.spread_mad > lo) & (d.spread_mad <= hi)).to_numpy()
    for k in TOPICS:
        yield f"topic: {k.replace('_', ' ')}", d[f"topic_{k}"].astype(bool).to_numpy()


def errors(d: pd.DataFrame, p: pd.DataFrame) -> pd.DataFrame:
    """Per-post errors of the model and of the creator's plain median."""
    lr = lambda x: np.abs(np.log((d.views + 1) / (x + 1)))
    return pd.DataFrame({"channel_id": d.channel_id, "model": lr(p.point), "median": lr(d.base),
                         "model_abs": (d.views - p.point).abs(), "median_abs": (d.views - d.base).abs(),
                         "inside": (d.views >= p.low) & (d.views <= p.high), "width": p.high - p.low})


def interval(e: pd.DataFrame, draws=DRAWS) -> tuple[float, float]:
    """95% interval for mean(model error - median error), resampling whole creators: one creator's posts are not independent."""
    g = (e.model - e["median"]).groupby(e.channel_id).agg(["sum", "size"]).to_numpy(float)
    rng = np.random.default_rng(SEED)
    out = [(s := g[rng.integers(0, len(g), len(g))].sum(axis=0))[0] / s[1] for _ in range(draws)]
    return tuple(np.quantile(out, [.025, .975]))


def table(d, p) -> pd.DataFrame:
    e, rows = errors(d, p), []
    for name, mask in groups(d):
        x = e[mask]
        if len(x) == 0:
            continue
        lo, hi = interval(x)
        rows.append({"group": name, "posts": len(x), "creators": x.channel_id.nunique(), "model_log_error": x.model.mean(),
                     "median_log_error": x["median"].mean(), "difference": (x.model - x["median"]).mean(), "diff_low": lo, "diff_high": hi,
                     "model_median_miss": x.model_abs.median(), "median_median_miss": x.median_abs.median(),
                     "coverage": x.inside.mean(), "mean_width": x.width.mean()})
    return pd.DataFrame(rows)


def trend_check(d: pd.DataFrame, cfg: dict, until="2019-05-01") -> pd.DataFrame:
    """Forecast each topic's share of posts in the NEXT 4 weeks: 'no change' against 'the trend continues'.
    Planning dates every 4 weeks, all before the Test period."""
    until, rows = pd.Timestamp(until), []
    share = lambda a, b, k: (w := d[(d.upload_date >= a) & (d.upload_date < b)])[f"topic_{k}"].mean() if a < b else np.nan
    wk = lambda n: pd.Timedelta(weeks=n)
    T = d.upload_date.min().normalize() + wk(12)
    while T + wk(4) <= until:
        for k in TOPICS:
            prev, last, nxt = share(T - wk(12), T - wk(4), k), share(T - wk(4), T, k), share(T, T + wk(4), k)
            ratio = last / prev if prev else np.nan
            rows.append({"date": T, "topic": k, "last": last, "next": nxt, "ratio": ratio,
                         "status": "rising" if ratio >= cfg["rising_ratio"] else "falling" if ratio <= cfg["falling_ratio"] else "flat",
                         "err_no_change": abs(nxt - last), "err_trend": abs(nxt - last * ratio)})
        T += wk(4)
    r = pd.DataFrame(rows)
    r["rose_next"] = r.next > r["last"]
    return r


def main(features=train.DEFAULT, out=Path("reports")):
    cols = list(dict.fromkeys(["channel_id", "upload_date", "split", "views", "base", *FEATURES]))
    d = pd.read_parquet(features, columns=cols, filters=[("split", "==", "test")])
    t = table(d, predict(d, *load()))
    f = pd.read_parquet(features, columns=["upload_date", "split", *[f"topic_{k}" for k in TOPICS]], filters=[("split", "!=", "test")])
    r = trend_check(f, yaml.safe_load(open("config/policy.yaml"))["trend"])
    by = r.groupby("status").agg(cases=("topic", "size"), rose_next_4_weeks=("rose_next", "mean"),
                                 no_change_error=("err_no_change", "mean"), trend_continues_error=("err_trend", "mean")).reset_index()
    both = pd.DataFrame([{"status": "all", "cases": len(r), "rose_next_4_weeks": r.rose_next.mean(),
                          "no_change_error": r.err_no_change.mean(), "trend_continues_error": r.err_trend.mean()}])
    by = pd.concat([both, by], ignore_index=True)
    t.to_csv(out / "breakdown.csv", index=False)
    by.to_csv(out / "trend_check.csv", index=False)
    pct = by.assign(**{c: (100 * by[c]).round(3) for c in ("rose_next_4_weeks", "no_change_error", "trend_continues_error")})
    (out / "breakdown.md").write_text(
        "# Where the forecast is stronger and weaker\n\nFrozen model, Test posts (May to August 2019). Descriptive: made after the single Test run, "
        "and nothing was changed because of it.\n\nLog error is the mean of |log((views + 1) / (forecast + 1))|. `difference` is model minus the creator's plain "
        f"median, so below zero means the model is better. `diff_low` to `diff_high` is a 95% interval from {DRAWS:,} resamples of whole creators.\n\n"
        f"{md_table(t)}\n\n# Do topic trends continue?\n\nShare of posts on each topic in the next 4 weeks, forecast as 'no change' or as 'the last change "
        f"repeats'. {r.date.nunique()} planning dates before the Test period, {len(TOPICS)} topics. Errors are in percentage points of share; "
        f"`rose_next_4_weeks` is the percentage of cases where the share then rose.\n\n{md_table(pct)}\n", encoding="utf-8")
    print(t.round(4).to_string(index=False), "\n", pct.to_string(index=False))


if __name__ == "__main__":
    main()
