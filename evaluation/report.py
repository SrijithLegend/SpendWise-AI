"""Five-page PDF report. python -m evaluation.report [path to Chrome or Edge]
Writes reports/SpendWise_AI_Report.html and, when a browser is given or found, the PDF beside it.
Every result in it is read from reports/ or worked out from the frozen model; none is typed in."""
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

from src.planning.explain import indian

R = Path("reports")
OUT = R / "SpendWise_AI_Report.html"
CHROME = [r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
          "/usr/bin/google-chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
TEAL, INK, GREY, LINE = "#0F7C78", "#14284B", "#8A94A6", "#CBD6E0"
DEMO = ["skincare", "sunscreen", "college_student"]
lakh = lambda v: f"{v / 1e5:.1f} lakh" if v >= 1e5 else indian(v)
date = lambda d: f"{pd.Timestamp(d).day} {pd.Timestamp(d):%b %Y}"


def table(head, rows, cls=""):
    return (f'<table class="{cls}"><thead><tr>{"".join(f"<th>{h}</th>" for h in head)}</tr></thead><tbody>'
            + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</tbody></table>")


def timeline(n):
    parts = [("Train", "Jan 2017 to Oct 2018", n["train"], 22), ("Tune", "Nov 2018 to Jan 2019", n["tune"], 3),
             ("Calibrate", "Feb to Apr 2019", n["calibrate"], 3), ("Test", "May to Aug 2019", n["test"], 4)]
    x, out, widths = 0, [], [300, 126, 126, 128]
    for (name, when, rows, _), w, fill in zip(parts, widths, (TEAL, "#5BA8A4", "#8FC7C3", INK)):
        ink = "#fff" if name in ("Train", "Test") else INK
        out.append(f'<path d="M{x + 7} 0H{x + w + 5}L{x + w - 2} 42H{x}z" fill="{fill}"/><text x="{x + 16}" y="18" fill="{ink}" font-weight="600">{name}</text>'
                   f'<text x="{x + 16}" y="34" fill="{ink}" font-size="9.5">{rows:,} posts</text><text x="{x + 8}" y="57" font-size="9.5" fill="#4D5F7C">{when}</text>')
        x += w
    return f'<svg viewBox="0 0 690 62" role="img" aria-label="Posts split by date into Train, Tune, Calibrate and Test">{"".join(out)}</svg>'


def differences(b):
    """Dot and interval per group: model error minus median error."""
    x = lambda v: 215 + (v + .25) / .40 * 400
    out = [f'<path d="M{x(v)} 6V{len(b) * 17 + 8}" stroke="{INK if v == 0 else LINE}" stroke-width="{1.2 if v == 0 else .7}"/>'
           f'<text x="{x(v)}" y="{len(b) * 17 + 20}" text-anchor="middle" font-size="9" fill="#4D5F7C">{f"{v:+.2f}" if v else "0"}</text>' for v in (-.2, -.1, 0, .1)]
    for i, r in enumerate(b.itertuples()):
        y, sure = 15 + i * 17, r.diff_high < 0
        out.append(f'<text x="0" y="{y + 3.5}" font-size="10.5">{r.group[0].upper() + r.group[1:]}</text><path d="M{x(max(r.diff_low, -.25))} {y}H{x(r.diff_high)}" stroke="{TEAL if sure else GREY}" stroke-width="4" stroke-linecap="round" opacity=".45"/>'
                   f'<circle cx="{x(r.difference)}" cy="{y}" r="4" fill="{TEAL if sure else GREY}"/><text x="640" y="{y + 3.5}" font-size="10" fill="#4D5F7C">{r.posts:,}</text>')
    return f'<svg viewBox="0 0 690 {len(b) * 17 + 24}" role="img" aria-label="Model error minus median error by group">{"".join(out)}<text x="640" y="3" font-size="9" fill="#4D5F7C">posts</text></svg>'


def replay(m):
    top, out = m.ours_views.max(), []
    for i, r in enumerate(m.itertuples()):
        y = i * 40
        w = lambda v: max(1.5, 430 * v / top)
        base = f"none of the {r.base_n} posted" if r.base_missing == r.base_n else lakh(r.base_views)
        out.append(f'<text x="0" y="{y + 20}" font-size="11" font-weight="600">{date(r.date)}</text>'
                   f'<rect x="80" y="{y + 3}" width="{w(r.ours_views)}" height="11" rx="2" fill="{TEAL}"/><text x="{88 + w(r.ours_views)}" y="{y + 12.5}" font-size="10.5">{lakh(r.ours_views)}</text>'
                   f'<rect x="80" y="{y + 17}" width="{w(r.base_views)}" height="11" rx="2" fill="{GREY}"/><text x="{88 + w(r.base_views)}" y="{y + 26.5}" font-size="10.5">{base}</text>')
    return f'<svg viewBox="0 0 690 {len(m) * 40}" role="img" aria-label="Views collected by our plan and by the most-followed plan on four dates">{"".join(out)}</svg>'


def demo():
    """The sunscreen campaign, solved with the frozen model."""
    from src.model.predict import load, version
    from src.planning import optimise as O
    from src.planning.decide import build_table
    meta = json.loads(Path("data/processed/snapshot_meta.json").read_text())
    model, q = load()
    t, rep = build_table(pd.read_parquet("data/processed/snapshot.parquet"), meta["trend"], meta["as_of"], DEMO, [], model, q)
    p10, p6 = O.plan(t, 1_000_000), O.plan(t, 600_000)
    s = t[t.alias.isin(p10["selected"])]
    r = s[s.audit_status == "review"].nlargest(1, "point").iloc[0]
    return {"t": t, "p10": p10, "p6": p6, "r": r, "why": O.why_not(t, 1_000_000, p10["best_alternative"], p10["selected"]),
            "trend": {x["evidence"]["topic"]: x["status"] for x in rep["trend"]}, "version": version(), "as_of": meta["as_of"]}


CSS = f"""@page{{size:A4;margin:14mm 15mm 12mm}}*{{box-sizing:border-box}}
body{{margin:0;font:10.6px/1.47 "Anek Latin","Segoe UI",Arial,sans-serif;color:{INK};-webkit-print-color-adjust:exact;print-color-adjust:exact}}
img{{display:block;width:100%;border:.7px solid {LINE};border-radius:4px}}.tight{{gap:6px;font-size:10.3px}}
section{{break-after:page;height:270mm;display:flex;flex-direction:column;gap:7.5px;overflow:hidden}}section:last-child{{break-after:auto}}
h1{{font-size:31px;line-height:1;margin:0;font-weight:700;font-stretch:88%}}h2{{font-size:19px;line-height:1.1;margin:0 0 2px;font-weight:600}}h3{{font-size:12.5px;margin:5px 0 0;font-weight:600}}
p,ul,ol{{margin:0}}ul,ol{{padding-left:15px}}li{{margin:1.5px 0}}.lead{{font-size:12.6px}}.soft{{color:#4D5F7C}}
table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}th{{text-align:left;font-weight:600;border-bottom:1.3px solid {INK};padding:3px 7px 2px 0;vertical-align:bottom}}
td{{border-bottom:.7px solid {LINE};padding:2.7px 7px 2.2px 0;vertical-align:top}}.num td:not(:first-child),.num th:not(:first-child){{text-align:right}}.num tr:first-child td{{font-weight:600}}
svg{{width:100%;display:block;fill:{INK};overflow:visible}}.two{{display:grid;grid-template-columns:1fr 1fr;gap:18px}}
.note{{border-left:4px solid #FFC53D;padding:4px 0 3px 10px}}.key i{{display:inline-block;width:13px;height:9px;margin:0 5px 0 12px}}a{{color:inherit}}
footer{{margin-top:auto;color:#4D5F7C;font-size:9.3px;display:flex;justify-content:space-between}}"""


def html() -> str:
    gate, frozen = json.loads((R / "data_gate.json").read_text()), json.loads((R / "freeze.json").read_text())
    met, cov = pd.read_csv(R / "metrics_test.csv").set_index("method"), pd.read_csv(R / "coverage_test.csv")
    llm, br = pd.read_csv(R / "llm_baseline_test.csv").set_index("method"), pd.read_csv(R / "breakdown.csv")
    bt, tr = pd.read_csv(R / "backtest.csv"), pd.read_csv(R / "trend_check.csv").set_index("status")
    pre = pd.read_csv(R / "pretest_forecasts.csv").groupby("forecast").views.sum()
    d, n, main = demo(), gate["feature_rows_by_split"], bt[bt.pricing.str.contains("main")]
    allp, r, p10, p6 = br.iloc[0], d["r"], d["p10"], d["p6"]
    name = {"influencer_intel": "Our model", "median10_base": "Creator's median, last 10 posts", "mean_last5": "Creator's mean, last 5 posts", "llm_guess": "Language model's guess"}
    scores = lambda m: table(["Method", "Mean error (views)", "Median error (views)", "Mean log error"],
                             [[name[k], f"{int(m.mae_views[k] + .5):,}", f"{int(m.medae_views[k] + .5):,}", f"{m.mae_log_ratio[k]:.3f}"] for k in name if k in m.index], "num")
    gained = [a for a in p6["selected"] if a not in p10["selected"]]
    review = next((x for x in p10["rule_log"] if x["rule"] == "review penalty"), None)
    topics = gate["topic_post_counts"]
    tmap = {"flat": "steady"}
    foot = lambda i: f'<footer><span>SpendWise AI, EnCode 2027: Spend It Right</span><span>Page {i} of 5</span></footer>'
    label = {"rate 0.5 (main)": "₹0.50 per subscriber (main)", "rate 0.25": "₹0.25 per subscriber", "rate 1.0": "₹1.00 per subscriber",
             "square root": "Big creators discounted (square root)"}
    schemes = []
    for k, g in bt.groupby("pricing", sort=False):
        schemes.append([label[k], f"{(g.winner == 'ours').sum()} of {len(g)}", lakh(g.ours_views.sum()), lakh(g.base_views.sum()), f"{g.ours_n.min()} to {g.ours_n.max()}", f"{g.ours_missing.sum()} of {g.ours_n.sum()}"])
    cv = lambda g, b: cov[(cov.group == g) & (cov.bucket == b)].iloc[0]
    covrows = [[lab, f"{x.n:,}", f"{100 * x.coverage:.1f}%", f"{x.mean_width:,.0f}"] for lab, x in
               [("All posts", cv("all", "all")), ("5 to 19 past posts", cv("history", "5-19")), ("20 to 99", cv("history", "20-99")), ("100 or more", cv("history", "100+")),
                ("Steady creators", cv("volatility", "low <0.3")), ("In between", cv("volatility", "mid 0.3-0.7")), ("Volatile creators", cv("volatility", "high >0.7"))]]
    g = br.set_index("group")
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>SpendWise AI report</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Anek+Latin:wdth,wght@75..125,400..700&display=block"><style>{CSS}</style></head><body>
<section><h1>SpendWise AI</h1><p class="lead">A brand manager writes one sentence, such as "We need college students to notice our sunscreen. We have ₹10 lakh." SpendWise AI answers
with a plan: which creators to pay, how much, how many views to expect, why, and what could go wrong. The manager can question it, change it and approve it.</p>
<h2>1. The problem and the data</h2>
<p>A common shortcut is to pay the biggest names a budget allows. That ignores three questions a manager must answer before paying: how the <i>next</i> post is likely to do, how sure we are, and which mix of creators fits the budget. We answer them with a model trained on real posts and an exact optimiser. A language model handles the conversation only.</p>
<h3>What the model predicts</h3>
<p>For one creator's next post: the log ratio of its views to that creator's usual level, <b>log((views + 1) / (base + 1))</b>, where base is the median of their last 10 posts that were at least 30 days old. Predicting raw views would mostly relearn who is big.</p>
<h3>Source and permission</h3>
<p>YouNiverse, by Ribeiro and West (zenodo.org/records/4650046), listed as CC BY 4.0. It holds public posts from English-language YouTube channels. We use the Howto &amp; Style category from 2016 on.</p>
{table(["What we have", "Count"], [["Posts kept", f"{gate['videos_kept']:,}"], ["Creators", f"{gate['channels_kept']:,}"], ["Creators with 15 or more posts", f"{gate['creators_15plus_posts']:,}"],
  ["Duplicate posts", gate["duplicate_video_ids"]], ["Test posts with an earlier subscriber count", f"{gate['test_posts_with_prior_snapshot_pct']}%"], ["Posts with no like count", f"{gate['missing_pct']['like_count']:.1f}%"],
  ["Posts on skincare / sunscreen", f"{topics['skincare']:,} / {topics['sunscreen']:,}"], ["Posts on student life / affordable products", f"{topics['college_student']:,} / {topics['budget']:,}"]])}
<h3>Planning date</h3><p>The app plans as if today were <b>{date(d['as_of'])}</b>, and says so on screen. Everything it uses was known by then, with one exception: views and likes were recorded in October and November 2019, so older posts had longer to collect them.</p>
<h3>What we left out</h3><ul><li>Posts with fewer than 5 earlier posts at least 30 days old. The model gives no forecast for these creators.</li><li>Creator names, handles, channel IDs and titles. They never reach the app, the language model or this report. Creators appear as codes such as {r.alias}.</li>
<li>Instagram, paid posts, sales and comments. The data has none of them, so we make no claim about them.</li></ul>
<p class="note"><b>All prices are simulated:</b> ₹0.50 per subscriber, rounded to ₹5,000, at least ₹10,000. We have no real rate card. Because this choice can decide the winner, page 4 repeats the test under other prices.</p><img src="../docs/images/start.png" alt="The first screen: one text box" style="width:54%;margin:4px auto 0">{foot(1)}</section>

<section><h2>2. Features, model, agents and policy</h2>
<h3>Features that cannot see the future</h3><p>Each training row is a decision made just before one post. Past posts count only if they were at least 30 days old that day, and subscriber counts only if they were at least 7 days old. The 28 features cover recent views and how much they vary, posting rhythm, subscriber growth, season, video length, and how the creator's past posts on each topic did. Automated tests check both cut-offs, and a gate rebuilds one row by hand before training may start.</p>
<h3>Model</h3><p>A gradient-boosted tree model (scikit-learn, absolute-error loss, so a few viral posts do not dominate), trained on {n['train']:,} posts. The 80% range is conformal: its width comes from the model's errors on {n['calibrate']:,} later posts, scaled by how volatile each creator is.</p>
<h3>Three agents, one decision</h3>
{table(["Agent", "What it does", "How it changes the plan"], [["<b>Influencer Intel</b> (trained)", "Forecasts the next post, with an 80% range", "Supplies the value the optimiser maximises"],
 ["<b>Trend Scout</b> (statistics)", "Compares each topic's share of posts in the last 4 weeks with the 8 before", "Moves a score by 1.5%, enough only to settle near-ties"],
 ["<b>Campaign Auditor</b> (rules)", "Looks for unusual subscriber growth or views, weak topic fit, and words the brand wants to avoid", "A review cuts the score by 10% and adds a warning. An avoided word rules the creator out"]])}
<h3>Policy, in order</h3><ol><li><b>Exclude.</b> Nobody who matches an avoided word can be bought, whatever the forecast.</li>
<li><b>Fit.</b> At least 10 past posts on the campaign's topics and, for skincare or sunscreen, at least 3 on the product itself.</li>
<li><b>Score.</b> Preference = expected views − 0.25 × (expected views − low end), then the review and trend adjustments. This is never shown as predicted views.</li>
<li><b>Buy.</b> An exact 0/1 knapsack picks the best set that fits the budget, one post per creator. Money may be left over. A new budget is solved again from scratch, never scaled.</li></ol>
<h3>Where the language model is allowed</h3><p>An open language model (GPT-OSS 120B, run by Groq) reads the brief, understands replies such as "Finance just cut us to 6 lakh", words the reasons and answers questions about the plan. It never supplies a number: Python reads amounts, and only from words the manager typed. If a written reason or answer contains a number that is not in the evidence, it is thrown away and a plain sentence is used. If the service is down, plans can still be made from a form, and the last plan stays on screen.</p>
<div class="two"><div><h3>Do topic trends continue?</h3><p>We checked {int(tr.cases['all'])} cases before the Test period. Assuming a trend continues gave an average error of {100 * tr.trend_continues_error['all']:.2f} points of share, against {100 * tr.no_change_error['all']:.2f} for "no change". So a trend may only settle near-ties.</p></div>
<div><h3>Do all three agents matter?</h3><p>Automated tests switch one signal at a time and confirm that each can change the purchase alone, and that no forecast, however large, lets in an excluded creator.</p></div></div><img src="../docs/images/architecture.svg" alt="How the parts fit together" style="width:88%;margin:4px auto 0">{foot(2)}</section>

<section class="tight"><h2>3. Does the forecast work on later posts?</h2>
<p>We split posts by date, never at random. Model and policy were frozen on {date(frozen['frozen_at'][:10])}, with file fingerprints on record, and the Test period was then scored once.</p>{timeline(n)}
<h3>Against simple baselines, on the same {n['test']:,} Test posts</h3>{scores(met)}
<h3>Against a language model's guess, on 200 random Test posts</h3>{scores(llm)}
<p>This test used Gemini, which the app relied on at the time. It saw the same anonymised numbers as our model. The result is mixed: its typical miss was smaller than ours, but its mean error and log error were larger. No method won on every measure for these 200 posts.</p>
<h3>Where the model helps: its log error minus the median's</h3>{differences(br)}
<p class="soft">Left of zero, the model is better. Bars are 95% intervals from 1,000 resamples of whole creators; green means the whole bar is left of zero. Made after the Test run; nothing was changed because of it.</p>
<p class="note"><b>Over all posts, the model's lead is too small to be sure of</b> ({allp.difference:+.3f}, interval {allp.diff_low:+.3f} to {allp.diff_high:+.3f}). It clearly helps for creators with short histories ({g.difference['5 to 19 past posts']:+.3f}), volatile creators ({g.difference['volatile creators']:+.3f}) and skincare posts ({g.difference['topic: skincare']:+.3f}). For steady creators, their own median is just as good or better.</p>
<h3>Do the 80% ranges hold 80% of results?</h3>{table(["Group", "Posts", "Inside the range", "Mean width (views)"], covrows, "num")}
<p>Overall, yes. The weak spot is creators with fewer than 20 past posts: their ranges are too narrow, and the app says so when one is bought.</p>{foot(3)}</section>

<section><h2>4. Would the plan have beaten paying the most-followed creators?</h2>
<p>We replayed four planning dates in the Test period. Both plans had the same date, ₹10 lakh, the same suitable creators and the same simulated prices. The rival buys the most-subscribed creators it can afford. The result is the real views of each creator's first post in the next 30 days.</p>
<p class="key"><i style="background:{TEAL}"></i>our plan<i style="background:{GREY}"></i>most-followed creators</p>{replay(main)}
{table(["Date", "Creators bought (ours / rival)", "Spend (ours / rival)", "Did not post (ours / rival)", "Views per ₹ (ours / rival)", "Difference in views"],
 [[date(x.date), f"{x.ours_n} / {x.base_n}", f"₹{indian(x.ours_spend)} / ₹{indian(x.base_spend)}", f"{x.ours_missing} / {x.base_missing}", f"{x.ours_views / x.ours_spend:.2f} / {x.base_views / x.base_spend:.2f}", "+" + indian(x.ours_views - x.base_views)] for x in main.itertuples()], "")}
<h3>The same test under other prices</h3>{table(["Simulated price", "Dates won", "Our views, all dates", "Rival's views", "Creators we bought", "Did not post"], schemes)}
<p>Our plan won on every date under every price assumption, so there are no losing dates to report in this test. That is weaker evidence than it sounds, for four reasons:</p>
<ul><li><b>The rival is easy to beat.</b> At these prices it can afford only one or two very large creators.</li><li><b>One win is partly by default.</b> On {date(main.date.iloc[0])}, neither of the rival's creators posted in time.</li>
<li><b>Missing posts are not zeros.</b> Creators who did not post are counted as missing, so views cover only posts that happened. {main.ours_missing.sum()} of our {main.ours_n.sum()} purchases had no post in the window.</li><li><b>Four dates are few,</b> and a single hit post can decide one.</li></ul>
<p class="note"><b>Where we lost.</b> On three earlier dates, before the Test period, we ran the same optimiser on two forecasts: our trained model, and each creator's plain median. The plain median's plans collected more views: {lakh(pre['plain median'])} against {lakh(pre['trained model'])}. Three dates cannot settle it, but we have <b>not</b> shown that the trained model improves the plan. The win over the most-followed plan belongs to the whole method: topic fit, many mid-sized creators, and exact budgeting. We found this after freezing and did not change the model in response.</p>
<h3>What we would do next</h3><ul><li>Test on more dates, against a stronger rival, such as a specialist's shortlist.</li><li>Collect real quotes and paid-post results, which this dataset does not have.</li><li>Widen the ranges for creators with short histories.</li></ul>{foot(4)}</section>

<section><h2>5. One decision, start to finish</h2>
<p><b>Brief:</b> sunscreen, college students, ₹10 lakh, planning on {date(d['as_of'])}. <b>Plan:</b> {len(p10['selected'])} creators from {int(d['t'].eligible.sum()):,} suitable ones, ₹{indian(p10['spend'])} spent, {lakh(p10['expected_views_total'])} expected views (added up post by post, not unique people). Model version {d['version']}.</p>
<h3>When the agents disagree: {r.alias}</h3>
{table(["Step", "What it said", "Effect"], [["Influencer Intel", f"{indian(r.point)} expected views, 80% range {indian(r.low)} to {indian(r.high)}; their usual is {indian(r.base)}", f"Start: {indian(r.point)}"],
 ["Held back for uncertainty", f"0.25 × ({indian(r.point)} − {indian(r.low)})", f"Preference {indian(r.value_base)}"],
 ["Campaign Auditor", f"Worth checking: {r.warnings[0]}", f"× 0.9 = {indian(r.value_base * r.review_mult)}"],
 ["Trend Scout", ", ".join(f"{k.replace('_', ' ')} {tmap.get(v, v)}" for k, v in d['trend'].items()), "Slight lift" if r.trend_mult > 1 else "No change" if r.trend_mult == 1 else "Slight cut"],
 ["Decision", f"Still worth its simulated ₹{indian(r.price)}", "<b>Bought, with the warning shown</b>"]])}
<p>{f"The review rule did change this plan. Without it, the plan would have added {' and '.join(review['without_it_adds'])} and dropped {' and '.join(review['without_it_drops'])}." if review else "The review rule did not change this plan."}</p>
<div class="two"><div><h3>"Why not {d['why']['alias']}?"</h3><p>The app puts that creator in and solves again. They would push out {', '.join(d['why']['displaces'])}, and expected views would change by {indian(d['why']['views_change']) if d['why']['views_change'] >= 0 else '−' + indian(-d['why']['views_change'])}.</p></div>
<div><h3>"Cut it to 6 lakh"</h3><p>Solved again: {len(p6['selected'])} creators, ₹{indian(p6['spend'])}, {lakh(p6['expected_views_total'])} expected views. {len(set(p10['selected']) - set(p6['selected']))} creators leave and {len(gained) or 'none'} {'joins' if len(gained) == 1 else 'join'}.</p></div></div>
<img src="../docs/images/cut.png" alt="The plan before and after the budget cut" style="width:80%;margin:4px auto 0">
<h3>Limits</h3><ul><li><b>Old data, one platform.</b> English-language YouTube in 2019, mostly not about India. Nothing here carries over to Instagram.</li>
<li><b>Late view counts.</b> Views were recorded in late 2019, after the planning dates, which affects both history and results.</li><li><b>Survivors only.</b> Posts deleted before the data was collected are missing.</li>
<li><b>Ordinary posts, not paid ones.</b> Paid posts may do better or worse. There is no evidence here about sales or return on spend.</li><li><b>Audience is unknown.</b> "Student life" means topics a creator posts about, not who watches.</li>
<li><b>Keywords decide topics.</b> Posts that use other words are missed, and content is not judged.</li><li><b>Views are not reach.</b> One person can watch several creators.</li><li><b>Prices are simulated.</b> Real quotes would change the plan.</li></ul>
<h3>Repeat it</h3><p>Code, tests and result files: <b>github.com/SrijithLegend/SpendWise-AI</b>. <b>python -m src.pipeline</b> downloads the data, checks its fingerprints, rebuilds the features and trains the model. The README lists the commands for each check, and <b>python -m evaluation.report</b> rebuilds this report from the result files.</p>
<h3>Sources</h3><p class="soft">M. H. Ribeiro and R. West, YouNiverse: Large-Scale Channel and Video Metadata from English-Speaking YouTube, ICWSM 2021; data at zenodo.org/records/4650046. F. Pedregosa et al., Scikit-learn, JMLR 2011. Y. Romano, E. Patterson and E. Candès, Conformalized Quantile Regression, NeurIPS 2019 (background on conformal ranges). EnCode 2027 brief, Spend It Right.</p>{foot(5)}</section>
</body></html>"""


if __name__ == "__main__":
    OUT.write_text(html(), encoding="utf-8")
    browser = next((c for c in (sys.argv[1:] or CHROME) if Path(c).exists()), None)
    if browser:
        subprocess.run([browser, "--headless=new", "--no-pdf-header-footer", "--virtual-time-budget=8000", f"--print-to-pdf={OUT.with_suffix('.pdf').resolve()}",
                        OUT.resolve().as_uri()], check=True, capture_output=True)
    print("wrote", OUT, "and the PDF" if browser else "(no browser found: print it to PDF by hand)")
