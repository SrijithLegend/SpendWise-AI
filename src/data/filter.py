"""Stream yt_metadata_en.jsonl.gz, keep Howto & Style videos uploaded >= 2016-01-01.
Usage: python -m src.data.filter   ->  data/interim/videos.parquet"""
import gzip
from pathlib import Path

import orjson
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

RAW = Path("data/raw")
OUT = Path("data/interim/videos.parquet")
CATEGORY = "Howto & Style"  # only matching category_cc value (printed, not guessed)
START = "2016-01-01"
KEEP = ["channel_id", "display_id", "upload_date", "crawl_date", "duration",
        "view_count", "like_count", "title", "tags"]
SCHEMA = pa.schema([("channel_id", pa.string()), ("display_id", pa.string()),
                    ("upload_date", pa.string()), ("crawl_date", pa.string()),
                    ("duration", pa.float64()), ("view_count", pa.float64()),
                    ("like_count", pa.float64()), ("title", pa.string()), ("tags", pa.string())])


def channel_ids():
    c = pd.read_csv(RAW / "df_channels_en.tsv.gz", sep="\t", usecols=["category_cc", "channel"])
    return set(c.loc[c.category_cc == CATEGORY, "channel"])


def keep(rec, ids):
    return rec["channel_id"] in ids and (rec.get("upload_date") or "") >= START


def run(src=RAW / "yt_metadata_en.jsonl.gz", out=OUT, batch=200_000):
    ids = channel_ids()
    out.parent.mkdir(parents=True, exist_ok=True)
    rows, seen, kept = [], 0, 0
    with gzip.open(src, "rb") as f, pq.ParquetWriter(out, SCHEMA) as w:
        for line in f:
            seen += 1
            rec = orjson.loads(line)
            if seen == 1:
                missing = set(KEEP) - rec.keys()
                assert not missing, f"jsonl lacks fields {missing}; keys={list(rec)}"
            if keep(rec, ids):
                rows.append({k: rec.get(k) for k in KEEP})
            if len(rows) >= batch:
                w.write_table(pa.Table.from_pylist(rows, SCHEMA)); kept += len(rows); rows = []
                print(f"seen {seen:,} kept {kept:,}", flush=True)
        if rows:
            w.write_table(pa.Table.from_pylist(rows, SCHEMA)); kept += len(rows)
    print(f"done: seen {seen:,} kept {kept:,} -> {out}")


if __name__ == "__main__":
    run()
