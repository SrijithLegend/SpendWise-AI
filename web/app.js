{
const $ = id => document.getElementById(id);
const TOPICS = {skincare: "skincare", sunscreen: "sunscreen", college_student: "student life", budget: "affordable products"};
const TREND = {rising: "rising", falling: "falling", flat: "steady", insufficient: "too few posts to say"};
const CHECKS = {subscriber_jump: "Subscriber growth", recent_views: "Recent views", topic_fit: "Topic fit", exclusions: "Things to avoid"};

// h`...` escapes everything put into it, except the output of another h`...`
class Safe { constructor(s) { this.s = s; } toString() { return this.s; } }
const text = v => v instanceof Safe ? v.s : Array.isArray(v) ? v.map(text).join("") : String(v ?? "")
  .replace(/\bRs\.? ?(?=\d)/g, "₹").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const h = (parts, ...vals) => new Safe(parts.reduce((out, p, i) => out + text(vals[i - 1]) + p));
const put = (el, safe) => { el.innerHTML = safe.s; };

const full = v => v == null ? "unknown" : Number(v).toLocaleString("en-IN");
const rs = v => v == null ? "unknown" : "₹" + full(v);
const short = v => v == null ? "unknown" : v >= 1e7 ? +(v / 1e7).toFixed(1) + " crore" : v >= 1e5 ? +(v / 1e5).toFixed(1) + " lakh"
  : full(v >= 1000 ? Math.round(v / 100) * 100 : v);
const list = (a, none = "nobody") => a.length ? a.length === 1 ? a[0] : a.slice(0, -1).join(", ") + " and " + a.at(-1) : none;
const few = a => a.length > 6 ? `${a.slice(0, 4).join(", ")} and ${a.length - 4} others` : list(a);
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : s;
const day = d => new Date(d + "T00:00").toLocaleDateString("en-IN", {day: "numeric", month: "long", year: "numeric"});

const DOWN = "The planner isn't running or can't be reached. If it runs on this computer, double-click start.bat, wait a few seconds, then try again.";
let plan = null, previous = null, pending = "";

async function call(url, body) {
  let r;
  try {
    r = await fetch(url, body === undefined ? {} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  } catch { throw new Error(DOWN); }
  const data = await r.json().catch(() => null);
  if (!r.ok && !data?.status) throw new Error(typeof data?.detail === "string" ? data.detail : `Something went wrong (${r.status}). Try again.`);
  return data;
}

function status(msg, bad) {
  $("status").hidden = !msg; $("status").textContent = msg || ""; $("status").classList.toggle("error", !!bad);
}

// a long wait says so instead of looking frozen
function working(first) {
  status(first); document.body.dataset.busy = "";
  const t = setTimeout(() => status("The AI service is slow right now. Still working on it."), 9000);
  return () => { clearTimeout(t); delete document.body.dataset.busy; };
}

/* ---- the ribbon ---- */
const byPrice = p => [...p.purchases].sort((a, b) => b.price - a.price);
const HINT = "Each piece is one creator, as wide as their simulated price. Select one to see why they are in.";

function ribbon(p) {
  const c = p.comparison, before = c && previous?.version === c.from_version ? previous : null;
  const scale = Math.max(p.budget, before?.budget || 0), added = new Set(before ? c.added : []), gone = new Set(c?.removed);
  const wide = v => `width:calc(${100 * v / scale}% - 2px)`, rest = left => left > 0 ? h`<div class="left" style="${wide(left)}"></div>` : "";
  put($("ribbon"), h`${before ? h`<div class="striplabel"><b>Before: version ${before.version}</b><span>${rs(before.spend)} of ${rs(before.budget)}</span></div>
    <div class="strip before" aria-hidden="true">${byPrice(before).map(x => h`<div class="${gone.has(x.alias) ? "gone" : ""}" style="${wide(x.price)}"></div>`)}</div>` : ""}
    <div class="striplabel"><b>${before ? `Now: version ${p.version}` : "Where the budget goes"}</b><span>${rs(p.spend)} of ${rs(p.budget)}${p.unspent ? `, ${rs(p.unspent)} left over` : ", nothing left over"}</span></div>
    <div class="strip" role="group" aria-label="Creators bought, widest is most expensive">${byPrice(p).map(x => h`<button type="button" class="${added.has(x.alias) ? "new" : ""}" data-row="${x.alias}" style="${wide(x.price)}"
      aria-label="${x.alias}, ${rs(x.price)}, about ${short(x.expected_views)} views"><span>${x.alias}</span></button>`)}${rest(p.unspent)}</div>
    <p class="readout" id="readout">${HINT}</p>${c ? revised(p, c, before) : ""}`);
}

// step 8, laid out like the handbook's worked budget change
function revised(p, c, before) {
  const was = new Map((before?.purchases || []).map(x => [x.alias, x])), is = new Map(p.purchases.map(x => [x.alias, x]));
  const all = [...new Map([...was, ...is]).values()].sort((a, b) => b.price - a.price), cell = x => h`<td class="num">${x ? rs(x.price) : "—"}</td>`;
  return h`<div class="call revised" id="s8"><b>8 · Revised allocation</b>
    <p>Spend went from ${rs(c.spend_before)} to ${rs(c.spend_after)}, and expected views from ${short(c.views_before)} to ${short(c.views_after)}.</p>
    <ul class="swaps"><li><i class="i-new"></i>Added: ${list(c.added)}</li><li><i class="i-kept"></i>Kept: ${list(c.retained)}</li><li><i class="i-gone"></i>Removed: ${list(c.removed)}</li></ul>
    ${before ? h`<details><summary>Compare creator by creator</summary><table><thead><tr><th>Creator</th><th class="num">Version ${before.version}</th><th class="num">Version ${p.version}</th></tr></thead>
      <tbody>${all.map(x => h`<tr><th scope="row">${x.alias}</th>${cell(was.get(x.alias))}${cell(is.get(x.alias))}</tr>`)}</tbody>
      <tfoot><tr><th scope="row">Total</th><td class="num">${rs(c.spend_before)}</td><td class="num">${rs(c.spend_after)}</td></tr></tfoot></table></details>` : ""}
    ${p.undo_to ? h`<button type="button" class="plain" data-ask="Go back to version ${p.undo_to}">Go back to version ${p.undo_to}</button>` : ""}</div>`;
}

function steps(p) {
  const S = [["Brief", "s1"], ["Recommended plan", "s2"], ["Outcomes and uncertainty", "s3"], ["Reasons", "s4"], ["Risks and limits", "s5"], ["Alternatives", "s6"],
    ["Change it", "desk"], ["Revised allocation", p.comparison && "s8"], ["Review and approve", "approveBox"]];
  put($("steps"), h`${S.map(([name, to], i) => h`<li>${to ? h`<a href="#${to}" class="${i % 8 ? "" : "mark"}"><b>${i + 1}</b>${name}</a>` : h`<span><b>${i + 1}</b>${name}</span>`}</li>`)}`);
}

/* ---- the plan ---- */
function goal(p) {
  const g = p.interpreted, guess = new Set(g.inferred_fields || []);
  const line = (name, v, f) => v ? h`<tr><th scope="row">${name}</th><td><span class="${guess.has(f) ? "guess" : ""}">${v}</span>${guess.has(f) ? h` <small>(assumed)</small>` : ""}</td></tr>` : "";
  put($("goal"), h`${line("Product", cap(g.product), "product")}${line("Audience", cap(g.audience), "audience")}${line("Objective", cap(g.objective), "objective")}
    ${line("Budget", rs(p.budget), "budget")}${line("Timing", cap(g.timing), "timing")}${line("Avoid", g.exclusions?.join(", "), "exclusions")}
    ${line("Creators post about", cap(list(g.topics.map(t => TOPICS[t] || t))), "topics")}
    <tr><th scope="row">Planning date</th><td>${day(p.footer.planning_date)}. ${p.footer.platform.includes("demo") ? "Every creator is invented." : "Past YouTube data only, not live and not Instagram."}</td></tr>
    <tr><th scope="row">Prices</th><td>Simulated, at ₹0.50 per subscriber</td></tr>`);
}

function niceStep(max) {
  const raw = max / 4, mag = 10 ** Math.floor(Math.log10(raw));
  return [1, 2, 5, 10].map(k => k * mag).find(s => s >= raw);
}

function buy(p) {
  const top = Math.max(...p.purchases.map(x => Math.max(x.high, x.usual_level || 0)), 1), step = niceStep(top), max = top * 1.02;
  const at = v => `${Math.min(100, 100 * v / max)}%`;
  put($("buy"), h`<thead><tr><th scope="col">Creator</th><th scope="col" class="num">Simulated price</th><th scope="col" class="num">Expected views</th><th scope="col" class="num">80% range (views)</th><th scope="col" class="num">Usual post (views)</th>
      <th class="plotcell" aria-hidden="true"><div class="axis">${Array.from({length: Math.floor(max / step) + 1}, (_, i) => i * step).filter((v, i, a) => v / max < .9 && (a.length < 4 || i % 2 === 0)).map(v => h`<span style="left:${at(v)}">${v ? short(v) : "0"}</span>`)}</div></th></tr></thead>
    <tbody>${byPrice(p).map(x => h`<tr data-row="${x.alias}"><th scope="row"><button type="button">${x.alias}</button></th><td class="num">${rs(x.price)}</td><td class="num"><b>${short(x.expected_views)}</b></td><td class="num">${short(x.low)} to ${short(x.high)}</td><td class="num">${short(x.usual_level)}</td>
      <td class="plotcell" aria-hidden="true"><span class="plot"><i class="rng" style="left:${at(x.low)};width:calc(${at(x.high)} - ${at(x.low)})"></i><i class="use" style="left:${at(x.usual_level)}"></i><i class="pt" style="left:${at(x.expected_views)}"></i></span></td></tr>`)}</tbody>
    <tfoot><tr><th scope="row">Total</th><td class="num">${rs(p.spend)}</td><td class="num">${short(p.expected_views_total)}</td><td colspan="3">Views added up post by post, not unique reach</td></tr></tfoot>`);
  put($("reasons"), h`${byPrice(p).map(x => reason(p, x))}`);
}

function reason(p, x) {
  const ev = p.evidence, audit = ev.auditor.find(r => r.alias === x.alias), rel = ev.intel.find(r => r.alias === x.alias)?.evidence.relative_to_usual;
  return h`<details class="row" id="row-${x.alias}" data-row="${x.alias}"><summary><b>${x.alias}</b><span class="why" data-why="${x.alias}">${x.reason}</span>
    ${x.warnings.map(w => h`<span class="flag"><b>Worth checking:</b> ${w}</span>`)}</summary><div class="more">
    <dl><div><dt>Expected views</dt><dd>${full(x.expected_views)}</dd></div><div><dt>80% range</dt><dd>${full(x.low)} to ${full(x.high)}</dd></div>
      <div><dt>Their usual post</dt><dd>${full(x.usual_level)} views</dd></div>${rel ? h`<div><dt>Compared with usual</dt><dd>${rel.toFixed(2)} times</dd></div>` : ""}
      <div><dt>Past posts used</dt><dd>${full(x.past_posts)}, all from before ${day(p.footer.planning_date)}</dd></div><div><dt>Simulated price</dt><dd>${rs(x.price)}</dd></div></dl>
    ${audit ? h`<ul class="checks"><li><b>Topic trends:</b> ${ev.trend.map(t => `${TOPICS[t.evidence.topic]} ${TREND[t.status]}`).join(", ")}.</li>${audit.evidence.map(c => h`<li><b>${CHECKS[c.check] || c.check}:</b> ${{pass: "fine", review: "worth checking", unknown: "unknown", blocked: "ruled out"}[c.status]}, ${c.reason}.${c.next_check !== "none" ? ` Next: ${c.next_check}.` : ""}</li>`)}</ul>` : ""}
    <button type="button" class="plain" data-ask="Remove ${x.alias}">Remove ${x.alias} from the plan</button></div></details>`;
}

function alternative(p) {
  const a = p.best_alternative, w = p.alternative_tradeoff;
  put($("alt"), !a ? h`<p>Nobody else suitable fits this budget.</p>` : h`<p>The best creator left out is <b>${a.alias}</b>.</p>
    <table class="facts"><tbody><tr><th scope="row">Simulated price</th><td>${rs(a.price)}</td></tr><tr><th scope="row">Expected views</th><td>${short(a.expected_views)}, between ${short(a.low)} and ${short(a.high)}</td></tr>
    ${w?.outcome === "forced" ? h`<tr><th scope="row">If you paid them</th><td>It would push out ${list(w.displaces)}${w.adds.length > 1 ? `, bring in ${list(w.adds.filter(x => x !== a.alias))}` : ""} and ${views(w.views_change)}.</td></tr>` : ""}</tbody></table>
    <button type="button" class="plain" data-ask="Include ${a.alias}">Swap ${a.alias} in anyway</button>`);
}
const views = d => Math.round(d) === 0 ? "leave expected views the same" : `${d < 0 ? "lower" : "raise"} expected views by ${short(Math.abs(d))}`;

function wrong(p) {
  const e = p.tested, top = e && Math.max(...e.replay.rows.flatMap(r => [r.ours_views, r.most_followed_views]));
  const bar = (cls, v, missing, n) => h`<div class="bar ${cls}"><i style="width:${62 * v / top}%"></i>${missing === n ? `none of the ${n} posted` : short(v)}</div>`;
  put($("wrong"), h`<table class="stack"><thead><tr><th scope="col">What could go wrong</th><th scope="col">Why</th><th scope="col">What to do</th></tr></thead>
    <tbody>${p.risks.map(r => h`<tr><th scope="row">${r.title}</th><td>${r.detail}</td><td>${r.check}</td></tr>`)}</tbody></table>
    ${e ? h`<div class="call navy"><b>Tested on the past</b>
      <p>Same budget, same simulated prices, four planning dates in 2019. Real views collected by the first post each creator made in the next 30 days:</p>
      <p class="key"><span><i class="k-us"></i>this method</span><span><i class="k-them"></i>paying the most-followed creators</span></p>
      <div class="replay">${e.replay.rows.map(r => h`<span>${new Date(r.date + "T00:00").toLocaleDateString("en-IN", {day: "numeric", month: "short"})}</span>
        <div>${bar("", r.ours_views, r.ours_missing, r.ours_bought)}${bar("them", r.most_followed_views, r.most_followed_missing, r.most_followed_bought)}</div>`)}</div>
      <p>Four dates are few, and these were ordinary posts, not paid ones. For single posts, the forecast was only a little better than assuming a creator's usual views: typical miss ${full(e.median_error.influencer_intel)} against ${full(e.median_error.median10_base)} views, over ${full(e.posts)} posts.</p></div>` : ""}`);
}

function change(p) {
  const items = p.what_would_change.map(w => w.trigger === "budget_increase"
    ? h`<li><b>${rs(w.amount)} more</b> would add ${list(w.adds)}${w.drops.length ? ` and drop ${list(w.drops)}` : ""}.</li>`
    : w.changes ? h`<li><b>If everyone landed at the low end</b> of their range, the better plan would add ${few(w.adds)} and drop ${few(w.drops)}.</li>`
    : h`<li><b>If everyone landed at the low end</b> of their range, this would still be the best plan.</li>`);
  const RULE = {"review penalty": "Creators with something worth checking lose 10% preference", "trend tie-break": "A rising topic settles near-ties",
    "audit block": "Creators matching what you want to avoid are never bought"};
  items.push(...p.rule_log.map(r => h`<li><b>${RULE[r.rule] || r.rule}.</b> Without that rule the plan would add ${few(r.without_it_adds)} and drop ${few(r.without_it_drops)}.</li>`));
  put($("change"), h`<h3>What would change this plan</h3><ul>${items}</ul>`);
}

function method(p) {
  const pc = v => v == null ? "unknown" : (100 * v).toFixed(2) + "%";
  put($("methodBody"), h`<p>${full(p.considered)} suitable creators were compared. The plan is the set with the highest preference score that fits the budget: expected views, held back a little for uncertainty. It is worked out again for every change.</p>
    <h3>Topic trends (Trend Scout)</h3><ul>${p.evidence.trend.map(t => h`<li>${TOPICS[t.evidence.topic]}: ${TREND[t.status]}. Share of posts ${pc(t.evidence.share_prev_8w)} in the earlier 8 weeks, ${pc(t.evidence.share_last_4w)} in the last 4, from ${full(t.support_count)} posts. Only settles near-ties.</li>`)}</ul>
    <h3>Forecasts (Influencer Intel)</h3><p>A model trained on past posts, version ${p.evidence.intel[0]?.model_version || "unknown"}. It uses only what was known on ${day(p.footer.planning_date)}.</p>
    <h3>Checks (Campaign Auditor)</h3><p>Looks for unusual subscriber growth or views, too few posts on your topics, and words you asked to avoid. Open a creator above to see each check.</p>
    <h3>Limits</h3><ul>${p.footer.limits.map(l => h`<li>${l}</li>`)}</ul>`);
}

function approval(p, done) {
  const box = $("approveBox"), again = done && p.approved?.length && !p.approved.includes(p.version);
  box.classList.toggle("done", !!done && !again);
  $("approveBtn").disabled = !!done && !again;
  $("approveBtn").textContent = done && !again ? `Version ${p.version} approved` : `Approve version ${p.version}`;
  $("approveText").textContent = `${p.purchases.length} creators, ${rs(p.spend)} of ${rs(p.budget)}, about ${short(p.expected_views_total)} expected views.` +
    (done && !again ? " This exact version is saved. Any change makes a new one to approve." : "");
}

function asks(p) {
  const cut = Math.round(p.budget * .6 / 5000) * 5000, a = p.best_alternative?.alias;
  put($("asks"), h`${[a && `Why not ${a}?`, cut >= 10000 && `Cut the budget to ${rs(cut)}`, "What could make this wrong?"].filter(Boolean)
    .map(q => h`<button type="button" data-ask="${q}">${q}</button>`)}`);
}

function render(p) {
  if (plan && plan.plan_id === p.plan_id && plan.version !== p.version) previous = plan;
  plan = p;
  document.body.dataset.view = "plan";
  $("start").hidden = $("goalForm").hidden = true; $("plan").hidden = false;
  history.replaceState(null, "", "#" + p.plan_id);
  $("asof").textContent = `Creator spending plan, version ${p.version}`;
  goal(p);
  $("headline").textContent = `Pay ${p.purchases.length} creator${p.purchases.length === 1 ? "" : "s"}. Expect about ${short(p.expected_views_total)} views.`;
  $("subline").textContent = `It spends ${rs(p.spend)} of ${rs(p.budget)}${p.unspent ? ` and leaves ${rs(p.unspent)}` : ""}. Chosen from ${full(p.considered)} suitable creators.`;
  put($("notes"), h`${p.notes.map(n => h`<div class="call warn"><b>Please note</b><p>${n}</p></div>`)}`);
  steps(p); ribbon(p); buy(p); alternative(p); wrong(p); change(p); method(p); asks(p); approval(p, p.approved?.includes(p.version));
  put($("foot"), h`Data: ${p.footer.data_source}. Platform: ${p.footer.platform}. Planning date: ${day(p.footer.planning_date)}. ${p.footer.prices.replace(" x ", " × ")}`);
  if (!p.approved?.includes(p.version)) reword(p);
}

// the plan is already on screen; the AI's wording replaces the plain reasons when it arrives
async function reword(p) {
  if (p.purchases.every(x => x.reason_source === "llm")) return;
  try {
    const d = await call(`/plans/${p.plan_id}/explain`, {version: p.version});
    if (plan !== p) return;
    for (const x of p.purchases) {
      [x.reason, x.reason_source] = d.reasons[x.alias] || [x.reason, x.reason_source];
      const el = document.querySelector(`[data-why="${x.alias}"]`);
      if (el) el.innerHTML = text(x.reason);
    }
  } catch { /* the plain reasons stay */ }
}

/* ---- conversation ---- */
function answer(a) {
  if (a.outcome === "forced") return h`<p>${a.alias} fits, but the plan would be weaker. It would push out ${list(a.displaces)}${a.adds.length > 1 ? ` and bring in ${list(a.adds.filter(x => x !== a.alias))}` : ""}, and ${views(a.views_change)}.</p>
    <button type="button" class="plain" data-ask="Include ${a.alias}">Include ${a.alias} anyway</button>`;
  if (a.outcome === "risks") return h`<p>${plan.risks[0]?.title}: ${plan.risks[0]?.detail}</p>${plan.tested ? h`<p>When tested on later posts, ${plan.tested.coverage_pct}% of results landed inside the 80% range.</p>` : ""}<a href="#s5">See every risk and the test results</a>`;
  return h`<p>${a.message}</p>${a.substitute ? h`<p>Closest suitable choice: ${a.substitute}.</p><button type="button" class="plain" data-ask="Why not ${a.substitute}?">Why not ${a.substitute}?</button>` : ""}`;
}

async function ask(msg) {
  if (!plan || !msg || $("reviseBtn").disabled) return;
  const say = (cls, body) => { const d = document.createElement("div"); d.className = cls; put(d, body); $("thread").append(d); $("thread").scrollTop = 1e6; return d; };
  say("me", h`${msg}`);
  const reply = say("them wait", h``);
  $("reviseBtn").disabled = true; $("revise").value = "";
  const finish = (body, bad) => { reply.className = "them" + (bad ? " error" : ""); put(reply, body); $("thread").scrollTop = 1e6; };
  try {
    const d = await call(`/plans/${plan.plan_id}/revise`, {message: msg, version: plan.version});
    if (d.status === "ok") {
      render(d); finish(h`<p>${d.notice}</p><a href="#s8">See what changed</a>`);
      if (d.comparison && innerWidth > 1080) $("s2").scrollIntoView();
    } else if (d.status === "approved") { markApproved(d); finish(h`<p>Version ${d.version} is approved and saved.</p>`); }
    else if (d.status === "answer") finish(answer(d.answer));
    else finish(h`<p>${d.error}</p>`, true);
  } catch (e) { finish(h`<p>${e.message}</p>`, true); $("revise").value = msg; }
  $("reviseBtn").disabled = false;
}

function markApproved(d) { plan.approved = [...(plan.approved || []), d.version]; approval(plan, true); }

/* ---- first screen and form ---- */
async function make(body, first) {
  const stop = working(first), buttons = document.querySelectorAll(".primary");
  buttons.forEach(b => { b.disabled = true; });
  try {
    const d = await call("/plans", body);
    status("");
    if (d.status === "ok") { previous = plan = null; pending = ""; $("thread").textContent = ""; render(d); scrollTo(0, 0); $("headline").focus({preventScroll: true}); }
    else return d;
  } catch (e) { return {status: "error", error: e.message}; }
  finally { stop(); buttons.forEach(b => { b.disabled = false; }); if (plan) approval(plan, plan.approved?.includes(plan.version)); }
}

$("briefForm").addEventListener("submit", async e => {
  e.preventDefault();
  const typed = $("brief").value.trim();
  if (!typed) { $("question").hidden = false; $("question").textContent = "Describe the campaign first: what it is, who it is for, and the total budget."; $("brief").focus(); return; }
  const brief = (pending ? pending + "\n" : "") + typed;
  const d = await make({brief}, "Reading your brief and comparing creators.");
  if (!d) return;
  if (d.status === "needs_input") {
    pending = brief; $("brief").value = ""; $("brief").placeholder = "Your answer"; $("brief").focus();
    put($("question"), h`${d.question}`); $("question").hidden = false;
  } else if (d.error?.startsWith(DOWN)) status(DOWN, true);  // the form needs the planner too
  else { status(`${d.error} You can also fill in the details yourself.`, true); openForm({}); }
});

function openForm(g, budget) {
  $("g_product").value = g.product || ""; $("g_audience").value = g.audience || ""; $("g_objective").value = g.objective || "";
  $("g_budget").value = budget || ""; $("g_excl").value = (g.exclusions || []).join(", ");
  put($("g_topics"), h`${Object.entries(TOPICS).map(([k, v]) => h`<label><input type="checkbox" value="${k}" ${g.topics?.includes(k) ? "checked" : ""}>${cap(v)}</label>`)}`);
  $("goalForm").hidden = false; $("goalForm").scrollIntoView({block: "center"}); $("g_product").focus({preventScroll: true});
}
$("manualBtn").addEventListener("click", () => openForm({}));
$("goalCancel").addEventListener("click", () => { $("goalForm").hidden = true; });
$("goalForm").addEventListener("submit", async e => {
  e.preventDefault();
  const v = id => $(id).value.trim() || null, topics = [...$("g_topics").querySelectorAll("input:checked")].map(i => i.value);
  if (!topics.length) { status("Pick at least one thing the creators should post about.", true); return; }
  const d = await make({fields: {product: v("g_product"), audience: v("g_audience"), objective: v("g_objective") || "awareness", budget_inr: Number($("g_budget").value),
    topics, exclusions: $("g_excl").value.split(",").map(s => s.trim()).filter(Boolean)}}, "Comparing creators.");
  if (d) status(d.question?.replace(/\bRs /g, "₹") || d.error, true);
});

/* ---- names ---- */
// Everything works with codes. If this computer has a names file, the page shows the name wherever a code would appear.
call("/names").then(names => {
  if (!Object.keys(names).length) return;
  const named = s => s.replace(/\bC\d{3,}\b/g, a => names[a] || a);
  const swap = root => {
    const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = root.nodeType === 3 ? root : walk.nextNode(); n; n = walk.nextNode()) { const s = named(n.data); if (s !== n.data) n.data = s; }
    root.querySelectorAll?.("[aria-label]").forEach(el => el.setAttribute("aria-label", named(el.getAttribute("aria-label"))));
  };
  document.body.dataset.names = "";
  const watch = new MutationObserver(ms => { ms.forEach(m => m.addedNodes.forEach(swap)); watch.takeRecords(); });
  swap(document.body); watch.observe(document.body, {childList: true, subtree: true});
}).catch(() => { /* codes stay */ });

/* ---- wiring ---- */
$("reviseForm").addEventListener("submit", e => { e.preventDefault(); ask($("revise").value.trim()); });
$("approveBtn").addEventListener("click", async () => {
  $("approveBtn").disabled = true;
  try { markApproved(await call(`/plans/${plan.plan_id}/approve`, {version: plan.version})); }
  catch (e) { $("approveBtn").disabled = false; $("approveText").textContent = e.message; }
});
document.addEventListener("click", e => {
  const cell = e.target.closest("tr[data-row]"), t = cell || e.target.closest("button"); if (!t) return;
  if (t.dataset.ask) { ask(t.dataset.ask); if (!t.closest(".desk")) $("desk").scrollIntoView({block: "nearest"}); }
  if (t.dataset.example) { $("brief").value = t.dataset.example; $("brief").focus(); }
  if (t.id === "editBtn") openForm(plan.interpreted, plan.budget);
  if (t.dataset.row) { const r = $("row-" + t.dataset.row); r.open = true; r.scrollIntoView({block: "center"}); r.querySelector("summary").focus({preventScroll: true}); }
});
// pointing at a creator anywhere lights up the same creator in the ribbon and the list
const point = e => {
  const a = e.target.closest?.("[data-row]")?.dataset.row, x = plan?.purchases.find(p => p.alias === a);
  document.querySelectorAll("[data-row].on").forEach(el => el.classList.remove("on"));
  if (x) document.querySelectorAll(`[data-row="${a}"]`).forEach(el => el.classList.add("on"));
  if ($("readout")) $("readout").textContent = x ? `${x.alias} costs ${rs(x.price)}, about ${short(x.expected_views)} expected views (${short(x.low)} to ${short(x.high)}).` : HINT;
};
document.addEventListener("pointerover", point); document.addEventListener("focusin", point);

// a reload, or a link to a plan, opens its latest version
if (/^#[0-9a-f]{12}$/.test(location.hash)) call("/plans/" + location.hash.slice(1)).then(render).catch(e => { history.replaceState(null, "", "/"); status(e.message, true); });
}
