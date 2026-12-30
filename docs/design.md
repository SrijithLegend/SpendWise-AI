# Design

How SpendWise AI turns a sentence into a spending plan, and why it is built this way.
Results are in the [README](../README.md); exact rules and formulas are in the [spec](spec.md).

## The path of a request

```
brief ──> Gemini extracts fields ──> Python checks the amount ──> candidate pool (topic fit)
                                                                       │
             ┌─────────────────────────┬───────────────────────────────┤
     Influencer Intel            Trend Scout                    Campaign Auditor
     (trained model)             (topic shares)                 (rules, statistics)
             └─────────────────────────┴───────────────┬───────────────┘
                                                preference score
                                                       │
                                         exact knapsack over the budget
                                                       │
                          plan + reasons ──> why not? / change / approve a version
```

The live app needs only the trained model and a 26 MB snapshot of 11,728 creators as of 1 June 2019. It never touches the raw data.

## Rules that shape everything

1. **No peeking.** History for a post uses only posts at least 30 days older. Subscriber counts are at least 7 days older.
   Tests check both, and a data gate rebuilds one row by hand.
2. **The language model never makes a number.** It picks out text and labels. Python parses amounts, and only from words
   the manager actually typed. If a written reason contains a number that is not in the facts, it is replaced by a template.
3. **Creators stay anonymous.** The snapshot has aliases only, and video words are stored as hashes. A test checks that no
   channel ID appears in the responses.
4. **Unknown is not a pass.** Missing signals are shown as "unknown". Creators with fewer than 5 eligible posts get no forecast.

## Forecasts: Influencer Intel

The model predicts how a post will do *relative to the creator's own usual level*: the log ratio of its views to the
median of their last 10 eligible posts. Predicting raw views would mostly relearn who is big.

It is scikit-learn's `HistGradientBoostingRegressor` with absolute-error loss, because a few viral posts would dominate a
squared loss. The 28 features cover recent views and their spread, posting rhythm, subscriber growth, and past results on
the same topics.

| Split | Posts published | Used for |
|---|---|---|
| Train | Jan 2017 to Oct 2018 | fitting |
| Tune | Nov 2018 to Jan 2019 | choosing settings |
| Calibrate | Feb to Apr 2019 | sizing the ranges |
| Test | May to Aug 2019 | one final run |

**Ranges.** The 80% range is conformal: its width comes from the errors on Calibrate, scaled by how volatile the creator is
(spread + 0.6). Our first scale, max(spread, 0.2), covered 66% for steady creators and 92% for volatile ones on Tune. The
new one covers 78% to 81% across the same groups. The cost is lower coverage for creators with short histories.

## The other two agents

- **Trend Scout** compares each topic's share of posts in the last 4 weeks with the 8 before. A rising or falling topic
  shifts a score by 1.5%, enough only to break near-ties.
- **Campaign Auditor** flags unusual subscriber jumps, unusual views and excluded words. "Review" cuts the score by 10% and
  shows a warning. An excluded word blocks the creator, whatever the forecast.

When a review, trend or block changes the purchase, the plan says so.

## Choosing who to pay

**Topic fit.** A creator needs 10 or more past posts on the campaign's topics and, for skincare or sunscreen campaigns, 3 or
more on skincare or sunscreen. The old rule (3 posts on any topic) let in creators with almost no relevant history. We chose
the new one on three dates before the Test period ([report](../reports/pretest.md)). Dropping the product part got more views
there, but a third of the chosen creators had never posted about skincare.

**Preference score.** `expected views − 0.25 × (expected views − low end)`, then the review and trend adjustments. It favours
dependable creators and is never shown as predicted views.

**Optimiser.** An exact 0/1 knapsack in steps of Rs 5,000, one post per creator. Tests compare it with brute force. "Why not
C10678?" forces that creator in, solves again, and shows who would be pushed out.

**Prices** are simulated at Rs 0.5 per subscriber. Because prices can decide the winner, the backtest repeats with half the
rate, double the rate and square-root pricing.

## Using Gemini, and coping without it

Gemini reads briefs, interprets free-form changes and writes one-line reasons. In our testing, replies took from 4 to more
than 50 seconds, so the app depends on it as little as possible:

- Plain commands ("Why not C012?", "Cut it to 6 lakh", "Approve") are handled in Python.
- Reasons have 10 seconds, then a template takes over.
- Other calls stop at 30 seconds with a clear message, and the last plan stays as it was.

All calls go through [`src/llm/client.py`](../src/llm/client.py), so changing provider means changing one file.

## Known weaknesses

- **The model has not been shown to improve the plan.** It is slightly more accurate than a plain median and provides
  calibrated ranges, but the median did better inside the planner on the three dates where we compared them. We found this
  after freezing and did not change the model in response.
- **Single hit posts dominate plan results**, so four backtest dates are weak evidence about small differences.
- **Topic fit uses keywords** in titles and tags. It misses posts that use other words and does not judge content.
- **Plans live in memory.** A restart loses open plans. Approvals are kept in SQLite, which also needs lasting storage on the host.
- **No sign-in or rate limits.** That is fine for a demo, but not for real use.
