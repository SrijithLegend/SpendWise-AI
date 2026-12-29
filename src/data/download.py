"""Resumable YouNiverse download with MD5 check. Usage: python -m src.data.download [name ...]"""
import hashlib
import sys
from pathlib import Path

import requests

BASE = "https://zenodo.org/records/4650046/files/{}?download=1"
FILES = {  # name -> (bytes, md5) from https://zenodo.org/api/records/4650046
    "df_channels_en.tsv.gz": (5960728, "aa4d90892aeaae40089b5825c87607c8"),
    "df_timeseries_en.tsv.gz": (571058429, "689cf552e2a2c906ab7e41c01b2a8627"),
    "yt_metadata_en.jsonl.gz": (13636127630, "0514b2ee52ffaa2c9c27c539038feb60"),
}
RAW = Path("data/raw")


def md5(path, chunk=1 << 22):
    h = hashlib.md5()
    with open(path, "rb") as f:
        while b := f.read(chunk):
            h.update(b)
    return h.hexdigest()


def fetch(name):
    size, want = FILES[name]
    dest = RAW / name
    RAW.mkdir(parents=True, exist_ok=True)
    while (have := dest.stat().st_size if dest.exists() else 0) < size:
        try:
            with requests.get(BASE.format(name), headers={"Range": f"bytes={have}-"},
                              stream=True, timeout=60) as r:
                r.raise_for_status()
                if have and r.status_code != 206:
                    raise RuntimeError("server ignored Range; refusing to append")
                with open(dest, "ab") as f:
                    for c in r.iter_content(1 << 20):
                        f.write(c)
        except (requests.RequestException, OSError) as e:  # resume on next loop
            print(f"{name}: retry after {e!r}", flush=True)
        print(f"{name}: {dest.stat().st_size / size:.1%}", flush=True)
    got = md5(dest)
    if got != want:
        raise SystemExit(f"{name}: MD5 mismatch {got} != {want}")
    print(f"{name}: OK md5 {got}", flush=True)


if __name__ == "__main__":
    for n in sys.argv[1:] or FILES:
        fetch(n)
