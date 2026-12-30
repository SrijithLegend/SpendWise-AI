# Data

Everything here except this page stays out of git: the raw files are large, and they name real creators.

## Source

**YouNiverse**, by Manoel Horta Ribeiro and Robert West: <https://zenodo.org/records/4650046>, listed as CC BY 4.0.
It covers public English-language YouTube channels. Views and likes were recorded in October and November 2019.

| File | Size | MD5 | Used for |
|---|---|---|---|
| `df_channels_en.tsv.gz` | 6 MB | `aa4d90892aeaae40089b5825c87607c8` | picking channels in Howto & Style |
| `df_timeseries_en.tsv.gz` | 571 MB | `689cf552e2a2c906ab7e41c01b2a8627` | weekly subscriber counts |
| `yt_metadata_en.jsonl.gz` | 13.6 GB | `0514b2ee52ffaa2c9c27c539038feb60` | posts: date, title, tags, views, likes, length |

`python -m src.data.download` fetches all three, resumes after a dropped connection and checks each MD5.

## Folders

| Path | What it holds | Names or channel IDs? |
|---|---|---|
| `raw/` | the three files above | yes, never share |
| `interim/` | 2,613,902 Howto & Style posts from 2016 on, and their subscriber history | yes, never share |
| `processed/features.parquet` | 1,981,495 rows, one per post, for training and testing | yes, never share |
| `processed/snapshot.parquet` | 11,728 creators as they looked on 1 June 2019 | no: codes such as C8514, and words stored as hashes |
| `processed/snapshot_meta.json` | planning date, topic trends, attribution | no |

The app needs only the two `snapshot` files.

## One row of `features.parquet`

Each row is a decision made just before one post. Everything on the left was knowable that day; the result was not.

| Columns | Meaning |
|---|---|
| `base` | median views of the creator's last 10 posts that were at least 30 days old |
| `spread_mad`, `trend`, `mean5`, `hist_count` | how much past views vary, whether they are moving, the last-5 average, how many posts |
| `posts_30d`, `posts_90d`, `days_since_last` | posting rhythm |
| `log_subs`, `subs_growth_4w`, `subs_growth_12w`, `snap_age_days`, `subs_missing` | subscriber count at least 7 days old, and its growth |
| `topic_*`, `topic_rel_*`, `topic_support_*` | the post's topics, and how the creator's past posts on them did |
| `month`, `weekday`, `duration_bucket` | when and how long |
| `views`, `y` | **the result**: views, and `log((views + 1) / (base + 1))`, which the model learns |
| `split` | `train`, `tune`, `calibrate` or `test`, by upload date |

Dates and row counts per split are in [docs/design.md](../docs/design.md); the quality gate's results are in
[reports/data_gate.json](../reports/data_gate.json).

## Choices that affect results

- **Random seed:** 0 everywhere.
- **Topics:** keywords in titles and tags, listed in [config/topics.yaml](../config/topics.yaml).
- **Prices:** simulated, from [config/pricing.yaml](../config/pricing.yaml). The dataset has no prices.
- **Left out:** other categories, posts before 2016, and posts with fewer than 5 earlier posts at least 30 days old.
