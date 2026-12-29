"""Rebuild everything from the raw dataset in one command: python -m src.pipeline [--start STEP]
download (resumable, MD5-checked) -> filter -> features -> Gate 1 -> train + calibrate + Tune report -> app snapshot.
Stops at the first failing step, including a failed Gate 1. Test, the LLM baseline and the backtest are NOT run
here: they run once, by hand, after freezing (artifacts/FROZEN)."""
import argparse
import subprocess
import sys

STEPS = {"download": ["src.data.download"], "filter": ["src.data.filter"], "features": ["src.data.features"],
         "gate": ["src.data.gate"], "train": ["evaluation.run", "--train"], "snapshot": ["src.data.snapshot"]}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="download", choices=list(STEPS))
    names = list(STEPS)[list(STEPS).index(ap.parse_args().start):]
    for n in names:
        print(f"== {n}", flush=True)
        if subprocess.run([sys.executable, "-m", *STEPS[n]]).returncode:
            raise SystemExit(f"stopped at step '{n}'")
    print("pipeline done: reports/data_gate.json, reports/metrics_tune.md, data/processed/snapshot.parquet")
