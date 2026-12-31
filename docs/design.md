# Design

How SpendWise AI turns a sentence into a spending plan, and why it is built this way. Results are in the
[README](../README.md) and the [five-page report](../reports/SpendWise_AI_Report.pdf). Exact formulas are in the [spec](spec.md).

![How the parts fit together](images/architecture.svg)

The live app needs only the trained model, a 26 MB snapshot of 11,728 creators as of 1 June 2019, and three small result
files. It never touches the raw data.

## Rules that shape everything

1. **No peeking.** History for a post uses only posts at least 30 days older. Subscriber counts are at least 7 days older.
   Tests check both, and a data gate rebuilds one row by hand.
2. **The language model never supplies a number.** It picks out text and labels. Python parses amounts, and only from words
   the manager typed. A written reason or answer containing a number or creator that is not in the evidence is thrown away.
3. **Creators stay anonymous.** The snapshot has codes only, and video words are stored as hashes. A test checks that no
   channel ID appears in the responses.
4. **Unknown is not a pass.** Missing signals are shown as "unknown". Creators with fewer than 5 eligible posts get no forecast.

## Forecasts: Influencer Intel

The model predicts how a post will do *relative to the creator's own usual level*: the log ratio of its views to the
median of their last 10 eligible posts. Predicting raw views would mostly relearn who is big.

It is scikit-learn's `HistGradientBoostingRegressor` with absolute-error loss, because a few viral posts would dominate a
squared loss. The 28 features cover recent views and their spread, posting rhythm, subscriber growth, and past results on
the same topics ([full list](../data/README.md)).

| Split | Posts published | Posts | Used for |
|---|---|---|---|
| Train | Jan 2017 to Oct 2018 | 1,331,350 | fitting |
| Tune | Nov 2018 to Jan 2019 | 200,479 | choosing settings |
| Calibrate | Feb to Apr 2019 | 191,231 | sizing the ranges |
| Test | May to Aug 2019 | 258,435 | one final run |

**Ranges.** The 80% range is conformal: its width comes from the errors on Calibrate, scaled by how volatile the creator is
(spread + 0.6). Our first scale, max(spread, 0.2), covered 66% for steady creators and 92% for volatile ones on Tune. The
new one covers 78% to 81% across the same groups on Test. The cost is lower coverage for creators with short histories.

## The other two agents

- **Trend Scout** compares each topic's share of posts in the last 4 weeks with the 8 before. A rising or falling topic
  shifts a score by 1.5%, enough only to break near-ties. That is deliberate: on 108 cases before the Test period, assuming
  a trend continues was a worse forecast than assuming no change ([check](../reports/breakdown.md)).
- **Campaign Auditor** flags unusual subscriber jumps, unusual views, weak topic fit and excluded words. "Review" cuts the
  score by 10% and shows a warning. If a forecast is less than a third
  or more than three times a creator's usual views, the page says so, without changing the score. An excluded word rules the creator out, whatever the forecast.

When a review, trend or block changes the purchase, the plan says so.

## Choosing who to pay

**Topic fit.** A creator needs 10 or more past posts on the campaign's topics and, for skincare or sunscreen campaigns, 3 or
more on skincare or sunscreen. The old rule (3 posts on any topic) let in creators with almost no relevant history. We chose
the new one on three dates before the Test period ([report](../reports/pretest.md)). Dropping the product part got more views
there, but a third of the chosen creators had never posted about skincare.

**Preference score.** `expected views − 0.25 × (expected views − low end)`, then the review and trend adjustments. It favours
dependable creators and is never shown as predicted views.

**Optimiser.** An exact 0/1 knapsack in steps of ₹5,000, one post per creator. Tests compare it with brute force. "Why not
C4221?" puts that creator in, solves again, and shows who would be pushed out.

**When nothing fits,** the app names the limit that got in the way and the nearest choice that works, for example the
cheapest suitable creator. It never forces a purchase.

**Prices** are simulated at ₹0.50 per subscriber. Because prices can decide the winner, the backtest repeats with half the
rate, double the rate and square-root pricing.

## Plans, versions and approval

| Request | What it takes | What it does |
|---|---|---|
| `POST /plans` | `{"brief": "..."}`, or `{"fields": {...}}` from the form | makes version 1, or asks one question |
| `GET /plans/{id}` | nothing | returns the latest version and which versions were approved |
| `POST /plans/{id}/revise` | `{"message": "...", "version": n}` | answers, or saves a new version |
| `POST /plans/{id}/explain` | `{"version": n}` | swaps the plain reasons for AI wording |
| `POST /plans/{id}/approve` | `{"version": n}` | records that exact version, once |

Every answer has a `status`: `ok`, `needs_input`, `answer`, `approved` or `error`.

- **A change makes a new version.** It is solved again from its own inputs, then compared with the one before: added, kept,
  removed, spend and views.
- **Going back** saves the older inputs as a new version, so history is never rewritten.
- **Old pages cannot act.** A change or approval for an out-of-date version is refused.
- **Pressing approve twice** records one approval. An approved version's text never changes afterwards.
- **A failed change** leaves the last plan on screen and says so.
- **Every version is saved in SQLite**, so a restart loses nothing, as long as the host keeps the file.

## Using the language model, and coping without it

GPT-OSS 120B, an open model run by Groq, reads briefs, understands free-form replies, words the reasons and answers questions
about a plan. In our testing it replied in 1 to 2 seconds. The app still never waits for it needlessly:

- The plan appears with plain reasons first. AI wording replaces them when it arrives.
- Plain commands ("Why not C4221?", "Cut it to 6 lakh", "Undo", "What could make this wrong?") are handled in Python.
- If that model reaches a limit, the smaller GPT-OSS 20B takes over until the first is available again. In December 2026 Groq
  listed 100 requests a day and 8,000 tokens a minute for each.
- Its wording is checked in Python. A reason is replaced by a plain one if it has a number that is not in the evidence, spells
  a number out, says "above" or "below" wrongly, or talks about things the data cannot show, such as engagement. An answer
  with an unknown number or creator gets one more try, then a plain refusal.
- If the service is down, the manager can fill in a form instead, and the last plan stays as it was.
- Questions about sales always get the same honest answer from Python: this data cannot say.

All calls go through [`src/llm/client.py`](../src/llm/client.py), so changing provider means changing one file.

## The page

Plain HTML, CSS and JavaScript, with no build step. It follows the project handbook: a navy cover to
start, then a white page whose numbered sections are the handbook's nine steps, from brief to approval. A bar as long as the
budget is cut into one piece per creator, as wide as their price. When the budget changes, the old bar stays above the new
one on the same scale. Amber is used only for things worth checking. Agent names stay inside the evidence details.

The page works by keyboard and on a phone, and respects reduced motion. Its font, Inter, loads from Google Fonts; without it, the system font is used.

## Known weaknesses

- **The model has not been shown to improve the plan.** Over all Test posts its lead over a plain median is too small to be
  sure of. It clearly helps for creators with short histories and for volatile ones. Inside the planner, the median did
  better on the three earlier dates we compared. We found this after freezing and did not change the model in response.
- **Single hit posts dominate plan results**, so four backtest dates are weak evidence about small differences.
- **Topic fit uses keywords** in titles and tags. It misses posts that use other words and does not judge content.
- **One change per message.** "Cut it to 6 lakh and drop C943" gets a request to send one at a time.
- **One server process.** Plans are cached in memory, so running several workers would need locking in the database.
- **No sign-in or rate limits.** That is fine for a demo, but not for real use. Anyone with a plan's link can open it.
