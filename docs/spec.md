# SpendWise AI: CLAUDE.md

EnCode 2027 (IIT Guwahati, with Live2.ai), problem "Spend It Right".

## 1. Mission

A brand manager types one or two sentences, for example:
"We are launching sunscreen for college students. We have Rs 10 lakh."

The app returns a creator spending plan: who to pay, how much, expected views with a
range, why, what was given up, and what could prove it wrong. The manager can ask
"Why not this creator?", say "Cut it to 6 lakh", and approve.

It is NOT a creator search engine, a dashboard, or a chatbot without a trained model.

## 2. Deadline and deliverables

- Round 1 submission: **6 January 2027, 11:59 PM IST**. Team registration closes end of 5 January IST.
- One ZIP containing: GitHub repo link, PDF report (max 5 pages), live prototype, 2-minute demo video.
- Judging: AI-native experience 40%, prediction and reasoning 40%, technical execution 20%.

## 3. How you (Claude Code) must work

1. Build in the milestone order in section 15. Do not start a milestone until the previous gate passes.
2. Before each milestone, state the plan in 5 lines or fewer. After it, run the checks and show real output.
3. Never invent data, metrics, results or API behaviour. If unsure about a library or file format, inspect it or read its docs.
4. Never report a test as passing without running it.
5. If a gate fails, stop and say so with evidence. Do not work around it silently.
6. Prefer the smallest code that works. No new dependency without a one-line reason.
7. Write a test with every piece of numeric or timing logic.
8. Commit after each working step. Never commit data, secrets or creator identities.
9. Ask before changing the prediction target, dataset, splits or spending policy.

## 4. Non-negotiable rules

- Influencer Intel is a model **we train** on real posts with real outcomes. Prompting an LLM does not count.
- Predictions must be able to change the allocation.
- The LLM parses, explains and converses. It never produces a number shown in the plan.
- Every displayed number comes from the model, the data, the manager, or a simulation labelled "simulated".
- No post published on or after the planning date may influence a decision.
- Creator names, handles, channel IDs, URLs and video titles never appear in the UI, logs, screenshots, report, video, repo or LLM prompts. Use aliases (C001, C002).
  Exception, decided by the project owner on 31 Dec 2026: the app on the owner's own computer may show names (`python -m src.data.names`).
- Never contact creators. Unusual metrics are "worth checking", never "fraud".
- A missing signal is "unknown", never "pass".

## 5. Data

### Source
YouNiverse (Ribeiro and West), https://zenodo.org/records/4650046, listed as CC BY 4.0. Cite it.

| File | Size | Use |
|---|---|---|
| `df_channels_en.tsv.gz` | 6 MB | Channel category and join date |
| `df_timeseries_en.tsv.gz` | 571 MB | Weekly dated subscriber counts, Jan 2015 to Sep 2019 |
| `yt_metadata_en.jsonl.gz` | 13.6 GB | Video title, tags, duration, upload date, views, likes, crawl date |

Do not download the comments file (77 GB). Do not use the YouTube Data API to collect
training data: its developer policies restrict derived metrics and limit storage to 30 days.

### Extraction
- Download with resume support. Keep about 20 GB of disk free. Verify the MD5 shown on Zenodo.
- Never decompress the whole video file. Stream it line by line with `gzip` and `orjson`.
- First load the channel table and **print the distinct `category_cc` values**. Do not guess them.
- Choose Howto/Style/Beauty channel IDs, then keep only their videos with `upload_date >= 2016-01-01`.
- Save the filtered rows to `data/interim/videos.parquet`.
- Define topic flags (skincare, sunscreen, college/student, budget) by keywords in `config/topics.yaml`.

### Known limits (state these in the README, report and UI footer)
- Views and likes were recorded in Oct-Nov 2019, **after** the planning date. This applies to history
  features and labels. The brief allows old data and asks for late-recorded fields to be disclosed.
- English-language YouTube only, mostly not India-specific. Nothing generalises to Instagram.
- Only videos that still existed at crawl time are present (survivorship bias).
- Organic posts, not sponsorships. No claim about sales or ROI.

### Gate 1 (must pass before modelling)
Print and save to `reports/data_gate.json`:
- channels and videos kept, date range, duplicate video IDs, missing % per field
- creators with 15 or more eligible posts (need at least 200)
- topic post counts (need at least 300 skincare-related posts in total)
- share of test-period posts with a subscriber snapshot dated before them (need at least 80%)

If skincare is too thin, widen to beauty and style and say so. Then rebuild ONE feature row
by hand and compare it with the pipeline output.

## 6. Time rules and splits

- History for a post published at time t uses only posts published **30 days or more before t**.
- Subscriber count is the latest weekly snapshot **at least 7 days before t**, with its age.
- Never use channel-table subscriber counts or categories as features (recorded at crawl).

| Split | Upload dates |
|---|---|
| Train | 2017-01-01 to 2018-10-31 |
| Tune | 2018-11-01 to 2019-01-31 |
| Calibrate | 2019-02-01 to 2019-04-30 |
| Test (run once) | 2019-05-01 to 2019-08-31 |

Demo planning date: 2019-06-01, always shown on screen.
Write a test asserting that every history row is at least 30 days older than its target.

## 7. Influencer Intel (the trained model)

### Target
    base  = median views of the creator's last 10 eligible posts (require at least 5)
    y     = log((views + 1) / (base + 1))
    views = (base + 1) * exp(y_hat) - 1      (clip at 0)

### Features
- log base views, spread (MAD) and trend of recent log views, history count
- recent like/view ratio
- days since last post, posts in last 30 and 90 days
- log subscribers as of t, 4-week and 12-week subscriber growth, snapshot age, missing flag
- planned month, weekday, duration bucket, topic flags
- creator's past relative performance on the same topic, with support count

Planned duration and topic come from the actual post in evaluation and from the campaign
plan in the app. Disclose this. Never use the final title text, likes or comments of the target post.

### Model
`sklearn.ensemble.HistGradientBoostingRegressor(loss="absolute_error")`, fixed seed.
Tune a small grid (depth, learning rate, iterations, min samples per leaf) on Tune only.
Save the model, feature list, data hash and code revision to `artifacts/`.

### Range (80%, scaled by creator volatility)
    s      = MAD of creator's recent log views + 0.6
             (was max(MAD, 0.2): on Tune that covered 66% for steady creators and 92% for volatile ones)
    score  = |y - y_hat| / s                 on the Calibrate split
    q      = score at rank ceil((n + 1) * 0.80)
    low    = (base + 1) * exp(y_hat - q * s) - 1
    high   = (base + 1) * exp(y_hat + q * s) - 1

Fewer than 5 eligible posts: status "unavailable". Do not guess.

## 8. Four required checks (`python -m evaluation.run`)

1. **Later posts:** results on Test only, after the model and policy are frozen.
2. **Two baselines** on identical rows:
   - mean views of the creator's last 5 eligible posts
   - LLM guess from the same anonymised information. Use a fixed, seeded subset of 200 test posts,
     cache raw answers, count invalid replies.
   Also report the median-of-10 `base` on its own. If the model cannot beat it, say so.
   Metrics: MAE, median absolute error (views), and MAE on the log ratio.
3. **Coverage:** observed share inside the 80% range, mean width, by history size and volatility.
4. **Plan backtest** at 2019-05-01, 06-01, 07-01, 08-01:
   - same creator pool, budget and prices for both plans
   - ours vs buying the most-subscribed affordable creators in order
   - outcome is each chosen creator's FIRST post in the following 30 days
   - missing follow-up is reported, never filled with zero or swapped
   - report losing dates too

Output tables to `reports/` as CSV and Markdown. The report copies these; never type results by hand.

## 9. Other two agents

All agents return:
`{agent, alias, as_of, status, evidence, support_count, limitations, effect_on_plan}`

**Trend Scout:** weekly share of each topic among all eligible posts. Compare the last 4 complete
weeks with the previous 8. Status `rising | flat | falling | insufficient`. Require growth across
at least 5 creators. Effect: breaks near-ties only (within 3%).

**Campaign Auditor:** rules and statistics, no ML needed.
- sudden weekly subscriber change against the creator's own median and MAD
- recent views far outside the usual range
- topic fit from keyword match; explicit exclusion keywords from the brief
Status `pass | review | blocked | unknown`, each with a reason and a next check.
If MAD is 0, do not divide; mark for review.

**Disagreements:** hard exclusion beats everything. "review" lowers the preference score and shows
a warning. A rising trend never overrides an audit block. Log which rule changed the result.

## 10. Prices and optimiser

- Price (SIMULATED) = `subscribers_asof * 0.5` rupees, rounded to Rs 5,000, minimum Rs 10,000. Set in `config/pricing.yaml`.
- Backtest also with rate 0.25, rate 1.0 and square-root pricing, since prices affect the winner.
- Policy value = `point - 0.25 * (point - low)`, times 0.9 if status is "review".
  This is a preference score. Never label it predicted views.
- Exact 0/1 knapsack (dynamic programming, Rs 5,000 units), one post per creator. Never exceed budget.
  Unspent money is allowed.
- Candidate pool: creators with topic fit and 5+ eligible posts as of the planning date. Topic fit = 10+ past posts
  on the brief's topics and, for skincare or sunscreen campaigns, 3+ posts on skincare or sunscreen.
- "Why not C?": force C in, re-solve the rest, show what it displaces. If C is blocked or
  unaffordable, say so and offer the closest substitute.
- A budget change re-runs the optimiser. Never scale the old plan.
- Total views are not unique reach. Say so beside the total.

## 11. LLM layer

- Provider behind one interface (`llm/client.py`); key in `.env`, server-side only.
- Brief parser returns a Pydantic object: product, audience, objective, budget_inr (integer),
  exclusions, timing, inferred_fields. Handle "10 lakh", "6L", "Rs 10,00,000".
  Validate the amount in Python. If budget is missing, ask. Ask only if the answer changes the plan.
- Revision parser returns one intent: `change_budget | why_not | exclude | include | change_brief | approve | unclear`.
- Plain commands ("Why not C012?", "Cut it to 6 lakh") are matched in Python first; only other messages go to the LLM.
- Explainer receives only aliases and validated facts. Reject any reply containing a number not in
  those facts and use a template sentence instead.
- LLM failure: keep the last plan, show a clear message. Never make up a plan.

## 12. Stack and structure

Python 3.11, pandas, pyarrow, numpy, scikit-learn, FastAPI, Pydantic, pytest.
UI: one server-served HTML page with plain CSS and JavaScript. SQLite only for approvals.
No React, LangGraph, vector database or Prophet unless everything else is finished.

    config/        topics.yaml, pricing.yaml, policy.yaml
    data/          raw/, interim/, processed/   (gitignored)
    src/data/      download.py, filter.py, features.py
    src/model/     train.py, calibrate.py, predict.py
    src/agents/    trend.py, intel.py, auditor.py
    src/planning/  decide.py, optimise.py, explain.py
    src/llm/       client.py, parse.py
    src/api/       app.py
    web/           index.html, app.js, styles.css
    evaluation/    run.py, baselines.py, backtest.py
    tests/  reports/  artifacts/  docs/design.md  README.md

The live app loads a small precomputed, aliased snapshot (under 100 MB) as of the planning date.
It must not need the raw dataset.

API: `POST /plans`, `POST /plans/{id}/revise`, `POST /plans/{id}/approve`.
Approval names a plan version; reject approval of a stale version.

## 13. Manager screen

Order: interpreted goal and assumptions (editable), then the purchase (alias, price, expected views,
range, usual level), total spend and unspent, one-line reason each, warnings beside the affected
creator, best alternative, "what would change this plan", a text box for changes, before/after
comparison, Approve.

One clear answer, not three agent reports. Agent details sit behind "Show evidence".
Footer: data source, platform, planning date, "prices are simulated". Show loading and error states.

## 14. Tests that must pass

- no history post within 30 days of its target; no subscriber snapshot after the cutoff
- optimiser matches brute force on small random cases and never exceeds budget
- a blocked creator is never bought, however high the forecast
- changing one prediction can change the plan
- budget edit gives a fresh optimum
- low <= point <= high, all non-negative
- explainer rejects invented numbers
- no channel ID, channel name or URL in any API response
- amount parsing: "6L", "10 lakh", missing, negative, wrong currency

## 15. Milestones

| Dates | Build | Gate |
|---|---|---|
| Dec 29-30 | Download, filter, features | Gate 1 passes |
| Dec 31-Jan 1 | Baselines, model, ranges | Metrics on Tune; runs from one command |
| Jan 2 | Agents, decision, optimiser | Tests in section 14 pass for planning |
| Jan 3 | API, LLM parsing, screen | Brief to approval works locally |
| Jan 4 | Freeze, run Test once, backtest, deploy | Live URL works in a fresh browser |
| Jan 5 | README, report, video | Clean-clone rerun succeeds |
| Jan 6 | Buffer and submit | ZIP uploaded well before 11:59 PM |

If behind, cut in this order: styling, trend forecasting beyond share comparison, pricing sensitivity.
Never cut: trained model, four checks, all three agents, live prototype, revision and approval.

## 16. Report (5 pages) and video (2 minutes)

Report: problem and data; features, model and agents; errors and coverage; backtest including
losses; one decision trace and limitations.

Video: brief typed (0:00), plan (0:25), one recommendation explained (0:45), "Why not this
creator?" (1:05), "Cut it to 6 lakh" (1:20), what could be wrong (1:40), approve (1:50).

## 17. Definition of done

A stranger can type a goal, understand who to pay and why, challenge one choice, cut the budget,
see a recalculated plan and approve it. A teammate can reproduce every reported number from a
clean clone.