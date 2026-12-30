# SpendWise AI

A brand manager types: *"We are launching sunscreen for college students. We have Rs 10 lakh."*
SpendWise AI answers with a creator spending plan: who to pay, how much, the views to expect (with a range),
why, and what could prove it wrong. The manager can ask "Why not this creator?", say "Cut it to 6 lakh", and approve.

Built for EnCode 2027 (IIT Guwahati, with Live2.ai), problem "Spend It Right".

- **A trained model makes the forecasts**, using 1.33 million real posts. The language model never produces a number in the plan.
- **An exact optimiser spends the budget.** Every budget change is solved again from scratch.
- **Creators are anonymous.** They appear only as aliases such as C1147.
- **Prices are simulated** (Rs 0.5 per subscriber). We have no real rate card.

How it works and why: [docs/design.md](docs/design.md). Original build spec: [docs/spec.md](docs/spec.md)
(code comments that say "README section N" mean the spec).

## Results

Model and spending policy were frozen before the Test period was opened ([reports/freeze.json](reports/freeze.json)).
Test was then run once.

**Forecast error on 258,435 Test posts, May to August 2019** ([full report](reports/metrics_test.md))

| Method | Mean error (views) | Median error (views) | Error on log ratio |
|---|---|---|---|
| **Our model** | **60,107** | **1,799** | **0.860** |
| Median of the creator's last 10 posts | 62,116 | 1,951 | 0.866 |
| Mean of the creator's last 5 posts | 91,091 | 3,130 | 1.094 |

The 80% range contained the actual views 79.6% of the time. It is weaker for creators with only 5 to 19 past posts (69%).

**Plan backtest on four planning dates, May to August 2019** ([full report](reports/backtest.md)):
our plan got more actual views than buying the most-subscribed affordable creators on 4 of 4 dates, under all four
pricing assumptions.

**What these results do not show**

- The model's lead over a simple median is small: under 1% on log ratio, 8% on median error.
- We have not shown that the model improves the *plan*. On three earlier dates, the same optimiser fed with each
  creator's plain median got more views (224 lakh against 185 lakh; [report](reports/pretest.md)). Three dates cannot
  settle it, but the backtest win should be credited to the whole planner, not to the model alone.
- The backtest opponent is easy to beat: at the main price it can afford only one or two very large creators. On
  1 May 2019 neither of them posted, so that win is partly by default.
- The comparison with a language model's guess is not finished.

## Run the app

Needs Python 3.11 and these files, which are not in git: `artifacts/intel.joblib`, `artifacts/calibration.json`,
`data/processed/snapshot.parquet` and `data/processed/snapshot_meta.json`. Get them from a teammate or rebuild them (next section).

```bash
python -m venv .venv
.venv\Scripts\activate             # Windows; on macOS or Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env               # then add your Gemini API key
uvicorn src.api.app:create_app --factory --port 8000
```

Open http://localhost:8000. Without a Gemini key, typed briefs show an error, but plain commands such as
"Cut it to 6 lakh" work on an existing plan.

With Docker, and the four files in place:

```bash
docker build -t spendwise .
docker run -p 7860:7860 -e GEMINI_API_KEY=your-key spendwise
```

## Rebuild from the raw data

```bash
python -m src.pipeline                 # download, filter, features, Gate 1, train, snapshot
python -m src.pipeline --start train   # or start from a later step
```

This downloads 14.2 GB, needs about 20 GB of disk and 16 GB of memory, and takes several hours. It stops at the first
failed step, including the data-quality gate ([reports/data_gate.json](reports/data_gate.json)).

The final checks refuse to run until the model is frozen, so nobody looks at Test by accident:

```bash
python -m evaluation.pretest           # rule choice and model-or-median check, before the Test period
echo frozen > artifacts/FROZEN         # only once model and policy are final
python -m evaluation.run --split test
python -m evaluation.backtest
python -m evaluation.llm_baseline      # about 200 Gemini calls; resumes if interrupted
```

Tests: `python -m pytest`

## Limits

- Views and likes were recorded in October and November 2019, after the planning dates. This affects history features and outcomes.
- English-language YouTube only, category Howto & Style, mostly not India-specific. Nothing here generalises to Instagram.
- Only videos that still existed when the data was collected are included (survivorship bias).
- Posts are organic, not sponsored. We make no claim about sales or return on investment.
- Total views add up posts. They are not unique reach.

## Data

YouNiverse, by Manoel Horta Ribeiro and Robert West: https://zenodo.org/records/4650046, listed as CC BY 4.0.
Raw data, trained models and creator identities are not in this repository.
