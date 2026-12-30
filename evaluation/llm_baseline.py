"""LLM-guess baseline (README section 8, check 2).
python -m evaluation.llm_baseline [--split test|tune] [--features PATH] [--out reports]

A fixed, seeded subset of 200 posts. The LLM sees the same anonymised numbers the model gets (no IDs,
names, titles or URLs) and guesses the view count. Raw answers are cached, so a rerun costs nothing and
returns the same result. A reply that is not one non-negative whole number is counted as invalid.
Every method is scored on the same rows: those where the LLM gave a valid reply.
Calls the paid AI service once per uncached post. Test needs artifacts/FROZEN.
"""
import argparse
import hashlib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

from evaluation.baselines import baselines, metrics
from evaluation.run import md_table
from src.llm.client import LLMError
from src.model import train
from src.model.predict import ART, FEATURES, load, predict

N, SEED = 200, 0
MODEL = "gemini-3.5-flash-lite"  # gave the saved replies in reports/. The app has since moved to Groq: to ask again, name a Groq
# model here and delete the saved replies, or the two would be mixed
WORKERS, MAX_FAILED = 4, 8  # requests at once; failures before giving up on this run
SYSTEM = ("You forecast YouTube video views. You get anonymised numbers about one creator's history before an "
          "upcoming post. Reply with one whole number: your best guess of that post's view count. No other text.")
LEGEND = ("base = median views of the last 10 posts uploaded 30+ days before; spread_mad = volatility of log "
          "views; trend = recent vs older log views; log_* values are natural logs; topic_* = post is on that "
          "topic; topic_rel_* = creator's past views on that topic relative to usual; topic_support_* = past posts "
          "on it; subs_missing = 1 when no subscriber count was known.")


def subset(f: pd.DataFrame, split: str) -> pd.DataFrame:
    d = f[f.split == split]
    return d.sample(min(N, len(d)), random_state=SEED).sort_index()


def prompt(r) -> str:
    vals = {"base": round(float(r.base)), **{k: (None if pd.isna(getattr(r, k)) else round(float(getattr(r, k)), 4))
                                              for k in FEATURES}}
    return f"{LEGEND}\n\n{json.dumps(vals)}"


def parse_views(raw: str):
    s = raw.strip().replace(",", "")
    return float(s) if re.fullmatch(r"\d+", s) else None


def key(p: str) -> str:
    return hashlib.sha1((MODEL + "\n" + SYSTEM + "\n" + p).encode()).hexdigest()


def answers(prompts, llm, cache: Path) -> list[str]:
    """Raw replies, from the cache when present; new replies are appended as they arrive."""
    have = {}
    if cache.exists():
        have = {(j := json.loads(l))["key"]: j["raw"] for l in cache.read_text().splitlines() if l.strip()}
    failed = []
    with ThreadPoolExecutor(WORKERS) as ex:
        jobs = {ex.submit(llm.text, SYSTEM, p, timeout=120): key(p) for p in dict.fromkeys(prompts) if key(p) not in have}
        for j in as_completed(jobs):
            try:
                raw = j.result()
            except LLMError as e:
                failed.append(e)
                if len(failed) == MAX_FAILED:
                    ex.shutdown(wait=False, cancel_futures=True)
                    break  # as_completed would wait for ever for the cancelled ones
                continue
            have[jobs[j]] = raw
            with cache.open("a") as fh:
                fh.write(json.dumps({"key": jobs[j], "raw": raw}) + "\n")
    if failed:  # no result from a partial set; a rerun asks only for the missing replies
        raise LLMError(f"{len(failed)} requests failed, last: {failed[-1]} Rerun to resume from the cache.")
    return [have[key(p)] for p in prompts]


def patient(prompts, llm, cache: Path, pause=60) -> list[str]:
    """answers(), waiting out per-minute limits for as long as each pass adds replies to the cache."""
    size = lambda: cache.stat().st_size if cache.exists() else 0
    while True:
        before = size()
        try:
            return answers(prompts, llm, cache)
        except LLMError:
            if size() == before:
                raise
            time.sleep(pause)


def run(split="test", features=train.DEFAULT, out="reports", llm=None):
    if split == "test" and not (ART / "FROZEN").exists():
        raise SystemExit("Refusing Test: run it once, after freezing model and policy (create artifacts/FROZEN).")
    if llm is None:
        from src.llm.client import Client
        llm = Client((MODEL,))
        llm.name = MODEL
    d = subset(pd.read_parquet(features), split)
    o = Path(out)
    o.mkdir(parents=True, exist_ok=True)
    raw = patient([prompt(r) for r in d.itertuples()], llm, o / f"llm_baseline_cache_{split}.jsonl")
    guess = np.array([parse_views(x) for x in raw], dtype=float)
    ok = ~np.isnan(guess)
    model, q = load()
    v = d[ok]
    rows = [{"method": "influencer_intel", **metrics(v.views, predict(v, model, q).point, v.base)},
            {"method": "llm_guess", **metrics(v.views, guess[ok], v.base)}]
    rows += [{"method": k, **metrics(v.views, x, v.base)} for k, x in baselines(v).items()]
    m = pd.DataFrame(rows)
    head = (f"LLM: {getattr(llm, 'name', 'test stand-in')} | Split: {split} | seeded subset: {len(d)} posts (seed {SEED}) | valid LLM replies: {int(ok.sum())} | "
            f"invalid: {int((~ok).sum())} | all methods scored on the {int(ok.sum())} valid rows")
    m.to_csv(o / f"llm_baseline_{split}.csv", index=False)
    (o / f"llm_baseline_{split}.md").write_text(f"{head}\n\n{md_table(m)}\n")
    print(head, "\n", m.round(4).to_string(index=False))
    return m, int((~ok).sum())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="test", choices=["tune", "test"])
    ap.add_argument("--features", default=train.DEFAULT)
    ap.add_argument("--out", default="reports")
    a = ap.parse_args()
    run(a.split, a.features, a.out)
