"""Leak-free feature rows. Usage: python -m src.data.features -> data/processed/features.parquet

Time rules (README section 6):
- history for a post at t = creator's posts uploaded at or before t - 30 days
- subscribers = latest weekly snapshot at or before t - 7 days, with its age
- "posts in last 30/90 days" count back from the history cutoff (t - 30d), since nothing newer is allowed
"""
import re
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

HIST_LAG = pd.Timedelta(days=30)
SUBS_LAG = pd.Timedelta(days=7)
MIN_HIST, BASE_N = 5, 10
SPLITS = [("train", "2017-01-01", "2018-10-31"), ("tune", "2018-11-01", "2019-01-31"),
          ("calibrate", "2019-02-01", "2019-04-30"), ("test", "2019-05-01", "2019-08-31")]
TOPICS = list(yaml.safe_load(open("config/topics.yaml")))


def topic_flags(text: pd.Series) -> pd.DataFrame:
    cfg = yaml.safe_load(open("config/topics.yaml"))
    low = text.fillna("").str.lower()
    return pd.DataFrame({f"topic_{k}": low.str.contains(
        r"(?<!\w)(?:" + "|".join(map(re.escape, v)) + r")(?!\w)", regex=True)
        for k, v in cfg.items()})


def split_of(t: pd.Series) -> pd.Series:
    out = pd.Series(pd.NA, index=t.index, dtype="string")
    for name, a, b in SPLITS:
        out[(t >= a) & (t < pd.Timestamp(b) + pd.Timedelta(days=1))] = name
    return out


def history_end(times: np.ndarray, t) -> int:
    """Number of leading posts (times sorted) uploaded at or before t - 30 days."""
    return int(np.searchsorted(times, np.datetime64(t - HIST_LAG), side="right"))


def mad(x):
    return float(np.median(np.abs(x - np.median(x))))


def arrays(g: pd.DataFrame):
    """One creator's posts (sorted by upload) as numpy arrays."""
    views = g.view_count.to_numpy(float)
    return dict(times=g.upload_date.to_numpy("datetime64[ns]"), views=views,
                likes=g.like_count.to_numpy(float), lv=np.log1p(views),
                tflags={k: g[f"topic_{k}"].to_numpy(bool) for k in TOPICS})


def hist_features(a: dict, t) -> dict | None:
    """Features for a post planned at time t, from posts uploaded <= t - 30 days. None if < 5 posts."""
    times, views, likes, lv = a["times"], a["views"], a["likes"], a["lv"]
    k = history_end(times, t)
    if k < MIN_HIST:
        return None
    last = slice(max(0, k - BASE_N), k)
    base = float(np.median(views[last]))
    rl = lv[last]
    cutoff = np.datetime64(t - HIST_LAG)
    r = dict(hist_last_time=pd.Timestamp(times[k - 1]),
             base=base, log_base=np.log1p(base), spread_mad=mad(rl),
             mean5=float(views[k - 5:k].mean()),  # baseline: mean of last 5 eligible posts
             trend=rl[-5:].mean() - rl[:-5].mean() if len(rl) >= 10 else np.nan,
             hist_count=k,
             like_view=likes[last].sum() / views[last].sum() if views[last].sum() > 0 else np.nan,
             days_since_last=(t - pd.Timestamp(times[k - 1])).days,
             posts_30d=int(k - np.searchsorted(times, cutoff - np.timedelta64(30, "D"), side="right")),
             posts_90d=int(k - np.searchsorted(times, cutoff - np.timedelta64(90, "D"), side="right")))
    hall = np.median(lv[:k])
    for tp in TOPICS:
        m = a["tflags"][tp][:k]
        r[f"topic_rel_{tp}"] = np.median(lv[:k][m]) - hall if m.any() else np.nan
        r[f"topic_support_{tp}"] = int(m.sum())
    return r


def channel_rows(g: pd.DataFrame, targets: pd.Series) -> list[dict]:
    """g: one creator's posts sorted by upload time. targets: boolean mask of rows to featurise."""
    a = arrays(g)
    rows = []
    for i in np.flatnonzero(targets.to_numpy()):
        r = hist_features(a, pd.Timestamp(a["times"][i]))
        if r is not None:
            r.update(display_id=g.display_id.iat[i], views=a["views"][i],
                     y=np.log((a["views"][i] + 1) / (r["base"] + 1)))
            rows.append(r)
    return rows


def add_subscribers(df: pd.DataFrame, subs: pd.DataFrame) -> pd.DataFrame:
    """subs: channel, datetime, subs. Adds latest snapshot <= t - 7d plus 4/12-week growth."""
    s = subs.sort_values("datetime")
    q = df[["channel_id", "upload_date"]].assign(asof=df.upload_date - SUBS_LAG).reset_index()
    q = pd.merge_asof(q.sort_values("asof"), s.rename(columns={"datetime": "snap_time"}),
                      left_on="asof", right_on="snap_time", left_by="channel_id", right_by="channel",
                      direction="backward").drop(columns="channel")
    have = q[q.snap_time.notna()]  # no snapshot -> growth stays NaN (missing, not zero)
    for w in (4, 12):
        m = pd.merge_asof(have.assign(prev=have.snap_time - pd.Timedelta(weeks=w)).sort_values("prev")[["index", "channel_id", "prev"]],
                          s.rename(columns={"datetime": "t_prev", "subs": "subs_prev"}),
                          left_on="prev", right_on="t_prev", left_by="channel_id", right_by="channel",
                          direction="backward", tolerance=pd.Timedelta(days=6))
        q[f"subs_growth_{w}w"] = np.log1p(q.subs) - np.log1p(q["index"].map(m.set_index("index").subs_prev))
    q = q.set_index("index").sort_index()
    out = df.copy()
    out["snap_time"] = q.snap_time
    out["log_subs"] = np.log1p(q.subs)
    out["snap_age_days"] = (out.upload_date - q.snap_time).dt.days
    out["subs_missing"] = q.subs.isna()
    out["subs_growth_4w"], out["subs_growth_12w"] = q.subs_growth_4w, q.subs_growth_12w
    return out


def prepare(videos: pd.DataFrame) -> pd.DataFrame:
    """Clean, dedupe, sort by creator and time, add topic flags and split."""
    v = videos.dropna(subset=["view_count", "upload_date"]).copy()
    v["upload_date"] = pd.to_datetime(v.upload_date)
    v = v.drop_duplicates("display_id").sort_values(["channel_id", "upload_date"], kind="stable")
    v = pd.concat([v.reset_index(drop=True),
                   topic_flags(v.title.fillna("") + " " + v.tags.fillna("")).reset_index(drop=True)], axis=1)
    v["like_count"] = v.like_count.fillna(0)
    v["split"] = split_of(v.upload_date)
    return v


def calendar(f: pd.DataFrame) -> pd.DataFrame:
    f["month"], f["weekday"] = f.upload_date.dt.month, f.upload_date.dt.day_of_week
    return f


def build(videos: pd.DataFrame, subs: pd.DataFrame) -> pd.DataFrame:
    v = prepare(videos)
    rows = []
    for _, g in v.groupby("channel_id", sort=False):
        rows += channel_rows(g, g.split.notna())
    f = pd.DataFrame(rows).merge(
        v[["display_id", "channel_id", "upload_date", "split", "duration"] + [f"topic_{k}" for k in TOPICS]],
        on="display_id")
    f["duration_bucket"] = pd.cut(f.duration, [-1, 240, 600, 1200, np.inf], labels=False)
    return add_subscribers(calendar(f), subs)


def asof_rows(v: pd.DataFrame, subs: pd.DataFrame, T, topics, duration_bucket=1) -> pd.DataFrame:
    """One row per creator for a post planned at T (campaign plan supplies topic and duration).
    v: output of prepare(). Creators with < 5 eligible posts before T - 30d are left out."""
    T = pd.Timestamp(T)
    rows = []
    for ch, g in v[v.upload_date < T].groupby("channel_id", sort=False):
        r = hist_features(arrays(g), T)
        if r is not None:
            rows.append(dict(r, channel_id=ch))
    f = pd.DataFrame(rows).assign(upload_date=T, duration_bucket=duration_bucket,
                                  **{f"topic_{k}": k in topics for k in TOPICS})
    return add_subscribers(calendar(f), subs)


def load_subs(ids) -> pd.DataFrame:
    s = pd.read_csv("data/raw/df_timeseries_en.tsv.gz", sep="\t", usecols=["channel", "datetime", "subs"])
    s = s[s.channel.isin(ids)]
    # ~43% of stamps are 23:00 or 01:00 (timezone artefact). Round UP to midnight: treating a snapshot as
    # later than it was can only hide data, never leak it, and restores the 7-day grid.
    s["datetime"] = pd.to_datetime(s.datetime).dt.ceil("D")
    return s


if __name__ == "__main__":
    vids = pd.read_parquet("data/interim/videos.parquet")
    subs = load_subs(set(vids.channel_id))
    subs.to_parquet("data/interim/subs.parquet")
    feats = build(vids, subs)
    Path("data/processed").mkdir(parents=True, exist_ok=True)
    feats.to_parquet("data/processed/features.parquet")
    print(feats.split.value_counts(dropna=False).to_string())
