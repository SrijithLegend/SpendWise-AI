<div align="center">

# SpendWise AI

**Tell it what you are launching and what you can spend. It tells you which creators to pay, how much, and why.**

Built for EnCode 2027 (IIT Guwahati with Live2.ai), problem "Spend It Right"

### [Open the app](http://localhost:8000)

This link works on the computer running the app. Start it first: double-click `start.bat`, or follow the steps below.

[Try it in 5 minutes](#try-it-in-5-minutes) &nbsp;|&nbsp; [How it works](#how-it-works) &nbsp;|&nbsp; [Does it work?](#does-it-work) &nbsp;|&nbsp; [Five-page report](reports/SpendWise_AI_Report.pdf)

<img src="docs/images/plan.png" alt="A plan for a sunscreen campaign: pay 14 creators, expect about 14.9 lakh views, with the budget drawn as a bar cut into one piece per creator" width="820">

</div>

## What it does

A brand manager types one sentence:

> We are launching sunscreen for college students. We have Rs 10 lakh.

SpendWise AI answers with a spending plan. The manager can then argue with it before approving it.

| You say | It does |
|---|---|
| *"Why not C4221?"* | Puts that creator in, solves the plan again, and shows who would lose their place |
| *"Cut it to 6 lakh"* | Makes a new plan and shows what changed |
| *"What could make this wrong?"* | Lists the risks, with the results of our own tests |
| *"Undo"* | Goes back to the plan before |
| **Approve** | Records exactly the version you are looking at |

<div align="center">
<img src="docs/images/cut.png" alt="The plan after cutting the budget to 6 lakh, with the old budget bar above the new one" width="720">
</div>

**Three things to know first**

- Creators are shown by code, such as C4221. With the full dataset on your own computer, `python -m src.data.names` makes the app
  show channel names instead. The names stay on that computer: they are never sent to the AI service or put in this repository.
- Prices are **simulated** at ₹0.50 per subscriber. We have no real price list.
- 1 lakh is 100,000, so ₹10 lakh is ₹1,000,000.

## Try it in 5 minutes

You need [Python 3.11](https://www.python.org/downloads/) and [Git](https://git-scm.com/downloads). You do not need the
dataset or an AI key.

**1. Get the code**

```bash
git clone https://github.com/SrijithLegend/SpendWise-AI.git
cd SpendWise-AI
```

**2. Install what it needs**

On Windows (PowerShell):

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

On macOS or Linux:

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

**3. Start the demo**

```bash
.venv\Scripts\python -m src.demo     # Windows
.venv/bin/python -m src.demo         # macOS or Linux
```

**4. Open http://localhost:8000**, choose **Fill in a form instead**, and make a plan. Then try "Cut it to 6 lakh".

The demo runs the real app on **invented creators**, so its numbers mean nothing. The page says so too.

**Want to type a brief in your own words?** Get a free [Groq API key](https://console.groq.com/keys). Copy `.env.example`
to a new file called `.env`, paste the key after `GROQ_API_KEY=`, and start the demo again. Never share or commit `.env`.

<details>
<summary><b>Something went wrong?</b></summary>

| What you see | What to do |
|---|---|
| `py` or `python3.11` is not found | Install Python 3.11, then open a new terminal |
| `No module named ...` | Run step 2 again, from inside the `SpendWise-AI` folder |
| The port is already in use | Close the other program that is using port 8000 |
| A typed brief shows an error | There is no working AI key. Use the form instead |

</details>

## Run it on the real creators

The real app needs four files that are not in this repository, because they come from the dataset:

```text
artifacts/intel.joblib
artifacts/calibration.json
data/processed/snapshot.parquet
data/processed/snapshot_meta.json
```

Get them from a teammate, or [rebuild them](#rebuild-everything-from-the-raw-data). Then, on Windows, double-click [start.bat](start.bat), or run:

```bash
.venv\Scripts\python -m uvicorn src.api.app:create_app --factory --port 8000
```

On macOS or Linux, start the command with `.venv/bin/python`. With Docker instead, open http://localhost:7860 after:

```bash
docker build -t spendwise .
docker run -p 7860:7860 -e GROQ_API_KEY=your-key spendwise
```

To put it online, follow the [deployment guide](docs/deploy.md).

## How it works

<div align="center">
<img src="docs/images/architecture.svg" alt="How the parts of SpendWise AI fit together" width="820">
</div>

1. **Read the brief.** A language model (GPT-OSS, run by Groq) picks out the product, audience and budget words. Python does the arithmetic.
2. **Forecast views.** A model trained on 1.33 million real YouTube posts predicts each creator's next post, with a range.
3. **Check each creator.** Two helpers look for unusual numbers, weak topic fit, excluded words, and rising or falling topics.
4. **Spend the budget.** An exact optimiser finds the best set of creators for the money. It does not guess.
5. **Explain it.** The language model words the reasons. If it writes a number that is not in the evidence, its text is thrown away.

**The language model never supplies a number in the plan.** The reasons behind each choice are in the [design notes](docs/design.md).

## Does it work?

Partly. We fixed the model and the spending rules first ([record](reports/freeze.json)), then ran the final test once, on posts
the model had never seen.

**Forecasts: a little better than a simple rule.** Error on 258,435 posts from May to August 2019; lower is better.

| Method | Average error (views) | Middle error (views) | Error relative to the creator's usual views (log scale) |
|---|---|---|---|
| **Our model** | **60,107** | **1,799** | **0.860** |
| Median of the creator's last 10 posts | 62,116 | 1,951 | 0.866 |
| Average of the creator's last 5 posts | 91,091 | 3,130 | 1.094 |

**Ranges: close to what they promise.** The "80% range" held the real result 79.6% of the time. For creators with only 5 to 19
past posts, it was 69.0%.

**Plans: better than buying the biggest names.** On four planning dates, our plan got more actual views than buying the
most-subscribed creators the budget allowed. It won all four dates under each of four price assumptions.

### What we have not shown

- **That the model beats a simple median overall.** Its lead on the relative error is too small to be sure of. It clearly helps
  for creators with short histories and for those with volatile views ([breakdown](reports/breakdown.md)).
- **That the model makes better plans.** On three earlier dates, the same planner using plain medians got more views: 224 lakh
  against 185 lakh ([details](reports/pretest.md)). Credit the backtest win to the whole planner, not to the model.
- **That the backtest was a hard contest.** Buying the biggest names is an easy plan to beat. On one date, at the main price,
  neither of its two creators posted.
- **That it clearly beats asking an AI to guess.** We tested against Gemini, which the app used at the time. On 200 posts, our
  model had the lower average and relative errors, but Gemini had the lower middle error. The plain median had the best relative error of all ([details](reports/llm_baseline_test.md)).

More: [forecast test](reports/metrics_test.md), [plan backtest](reports/backtest.md), [five-page report](reports/SpendWise_AI_Report.pdf).

## Limits

- The data is English-language YouTube from 2019, in the Howto & Style category. It is mostly not about India, and says nothing about Instagram.
- Posts are ordinary ones, not sponsored. We make **no claim about sales**.
- View and like counts were collected in October and November 2019, after the planning dates. That affects both the histories
  the model learns from and the results.
- Videos deleted before the data was collected are missing.
- Views are added up post by post, so one person can be counted more than once.

## Find your way around

| Folder | What is inside |
|---|---|
| [web/](web) | The page you see: plain HTML, CSS and JavaScript |
| [src/api/](src/api) | The web server, plan versions and approvals |
| [src/planning/](src/planning) | Choosing creators, "why not", reasons and risks |
| [src/agents/](src/agents) | The forecaster, trend and checking helpers |
| [src/model/](src/model) | Training the model and sizing its ranges |
| [src/data/](src/data) | Turning the raw dataset into tables |
| [src/llm/](src/llm) | Everything that talks to the language model |
| [evaluation/](evaluation) | The tests of forecasts and plans, and the report builder |
| [reports/](reports) | Every result quoted here |
| [docs/](docs) | [Design notes](docs/design.md), [original spec](docs/spec.md), [video script](docs/video-script.md) |

Code comments that say "README section N" mean the [spec](docs/spec.md).

## For developers

The commands below assume the virtual environment is active: `.venv\Scripts\activate` on Windows, `source .venv/bin/activate`
elsewhere.

**Run the tests** (no dataset or key needed):

```bash
python -m pytest
```

### Rebuild everything from the raw data

```bash
python -m src.pipeline                 # download, filter, features, data check, train, snapshot
python -m src.pipeline --start train   # or start from a later step
```

This downloads 14.2 GB and needs about 20 GB of disk, 16 GB of memory and several hours. It stops at the first step that
fails, including the [data check](reports/data_gate.json). What each file holds is in the [data guide](data/README.md).

We checked this on 30 December 2026. A rebuild from a fresh clone, on the same computer and starting from the same downloaded
files, produced identical data tables and range settings. The retrained model gave the same forecast for all 11,728 creators.

<details>
<summary><b>Repeat the evaluation</b></summary>

The final checks refuse to run until the model is marked as frozen, so nobody looks at the test results by accident.

```bash
python -m evaluation.pretest           # compare spending rules on dates before the test period
echo frozen > artifacts/FROZEN         # only once the model and rules are final
python -m evaluation.run --split test  # forecast errors and range coverage
python -m evaluation.backtest          # plans against buying the biggest names
python -m evaluation.breakdown         # where the model helps and where it does not
python -m evaluation.llm_baseline      # scores the 200 saved Gemini replies again
python -m evaluation.report            # build the PDF report (needs Google Chrome)
```

</details>

## Data and credit

The data is [YouNiverse](https://zenodo.org/records/4650046) by Manoel Horta Ribeiro and Robert West, listed as CC BY 4.0. Raw
data, trained models and creator identities are not in this repository.
