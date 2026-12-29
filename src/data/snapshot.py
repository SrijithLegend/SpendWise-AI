"""Small aliased snapshot for the live app (README section 12). The app never needs the raw dataset.
Usage: python -m src.data.snapshot [--videos PATH] [--as-of 2019-06-01]"""
import argparse
import json
from pathlib import Path

import pandas as pd

from src.data.features import prepare
from src.planning.decide import snapshot

OUT = Path("data/processed")


def run(videos="data/interim/videos.parquet", subs="data/interim/subs.parquet", as_of="2019-06-01", out=OUT):
    snap, trend = snapshot(prepare(pd.read_parquet(videos)), pd.read_parquet(subs), as_of)
    out.mkdir(parents=True, exist_ok=True)
    snap.to_parquet(out / "snapshot.parquet")
    meta = {"as_of": as_of, "creators": len(snap), "trend": trend, "source_videos": str(videos),
            "data_source": "YouNiverse (Ribeiro and West), CC BY 4.0", "platform": "YouTube (English), Howto & Style"}
    (out / "snapshot_meta.json").write_text(json.dumps(meta, indent=2, default=float))
    mb = (out / "snapshot.parquet").stat().st_size / 1e6
    assert mb < 100, f"snapshot is {mb:.1f} MB, over the 100 MB limit"
    assert "channel_id" not in snap.columns
    print(f"snapshot: {len(snap)} creators, {mb:.2f} MB, as of {as_of}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--videos", default="data/interim/videos.parquet")
    ap.add_argument("--as-of", default="2019-06-01")
    a = ap.parse_args()
    run(a.videos, as_of=a.as_of)
