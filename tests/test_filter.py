import gzip

import orjson
import pandas as pd

from src.data import filter as flt


def test_filter_keeps_category_and_date(tmp_path, monkeypatch):
    monkeypatch.setattr(flt, "channel_ids", lambda: {"A"})
    base = dict(crawl_date="2019-11-01", duration=60.0, view_count=10.0, like_count=1.0,
                title="t", tags="x")
    recs = [dict(base, channel_id="A", display_id="1", upload_date="2016-01-01 00:00:00"),
            dict(base, channel_id="A", display_id="2", upload_date="2015-12-31 00:00:00"),
            dict(base, channel_id="B", display_id="3", upload_date="2018-01-01 00:00:00")]
    src = tmp_path / "m.jsonl.gz"
    with gzip.open(src, "wb") as f:
        f.writelines(orjson.dumps(r) + b"\n" for r in recs)
    out = tmp_path / "v.parquet"
    flt.run(src, out, batch=1)
    assert pd.read_parquet(out).display_id.tolist() == ["1"]
