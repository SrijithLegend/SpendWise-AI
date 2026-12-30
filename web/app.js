{
const $ = id => document.getElementById(id);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const n = v => v == null ? "unknown" : Number(v).toLocaleString("en-IN");
const rs = v => v == null ? "unknown" : "Rs " + n(v);
const TOPICS = {skincare: "Skincare", sunscreen: "Sunscreen", college_student: "College / student", budget: "Budget products"};
let plan = null, pending = "";

async function call(url, body) {
  const r = await fetch(url, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  let data = null;
  try { data = await r.json(); } catch { data = null; }
  if (!r.ok && !(data && data.status)) throw new Error(data?.detail || `Request failed (${r.status}).`);
  return data;
}

function status(msg, kind) {
  const s = $("status");
  s.hidden = !msg; s.textContent = msg || ""; s.className = "status" + (kind ? " " + kind : "");
}

function busy(btn, on, label) {
  btn.disabled = on;
  if (on) { btn.dataset.label = btn.textContent; btn.textContent = label; } else if (btn.dataset.label) btn.textContent = btn.dataset.label;
}

function renderGoal(p) {
  const g = p.interpreted, inf = new Set(g.inferred_fields || []);
  const items = [["Product", g.product, "product"], ["Audience", g.audience, "audience"], ["Objective", g.objective, "objective"],
    ["Budget", rs(p.budget), "budget"], ["Creator topics", (g.topics || []).map(t => TOPICS[t] || t).join(", "), "topics"],
    ["Avoid", (g.exclusions || []).join(", ") || "nothing stated", "exclusions"], ["Timing", g.timing, "timing"]];
  $("goalView").innerHTML = items.filter(i => i[1]).map(([k, v, f]) =>
    `<div><dt>${esc(k)}</dt><dd class="${inf.has(f) ? "inferred" : ""}">${esc(v)}</dd></div>`).join("");
  $("g_product").value = g.product || ""; $("g_audience").value = g.audience || "";
  $("g_budget").value = p.budget || ""; $("g_excl").value = (g.exclusions || []).join(", ");
  $("g_topics").innerHTML = Object.entries(TOPICS).map(([k, v]) =>
    `<label><input type="checkbox" value="${k}" ${g.topics?.includes(k) ? "checked" : ""}> ${esc(v)}</label>`).join("");
}

function renderPlan(p) {
  plan = p;
  $("plan").hidden = false;
  $("asof").textContent = "Planning as of " + p.footer.planning_date;
  renderGoal(p);
  $("notice").hidden = !p.notice; $("notice").textContent = p.notice || "";
  $("totals").innerHTML = [["Total spend", rs(p.spend)], ["Unspent", rs(p.unspent)], ["Creators", p.purchases.length],
    ["Expected views", n(p.expected_views_total)]].map(([k, v]) => `<div>${esc(k)}<b>${esc(v)}</b></div>`).join("") +
    `<div style="align-self:end">${esc(p.views_note)}</div>`;
  $("buy").tBodies[0].innerHTML = p.purchases.map(x => `<tr>
    <td class="alias">${esc(x.alias)}</td><td class="num">${rs(x.price)}</td><td class="num">${n(x.expected_views)}</td>
    <td class="num">${n(x.low)} – ${n(x.high)}</td><td class="num">${n(x.usual_level)}</td>
    <td class="why">${esc(x.reason)}${x.warnings.map(w => `<span class="warn">Worth checking: ${esc(w)}</span>`).join("")}</td></tr>`).join("")
    || `<tr><td colspan="6">No creator fits this budget. Try a larger budget.</td></tr>`;
  const a = p.best_alternative;
  $("alt").innerHTML = `<h2>Best alternative</h2>` + (a ? `<p><b>${esc(a.alias)}</b>: ${rs(a.price)} simulated, expected ${n(a.expected_views)} views
    (${n(a.low)} – ${n(a.high)}). It is the creator that costs this plan least to swap in.</p>
    <button type="button" class="link" data-ask="Why not ${esc(a.alias)}?">Why not ${esc(a.alias)}?</button>` : `<p class="muted">No affordable alternative.</p>`);
  $("change").innerHTML = `<h2>What would change this plan</h2><ul>` + p.what_would_change.map(w =>
    w.trigger === "budget_increase" ? `<li>${rs(w.amount)} more budget would add ${esc(w.adds.join(", ") || "nobody")}${w.drops.length ? " and drop " + esc(w.drops.join(", ")) : ""}.</li>`
    : w.changes ? `<li>If every creator only reached the low end of their range, the plan would add ${esc(w.adds.join(", ") || "nobody")} and drop ${esc(w.drops.join(", ") || "nobody")}.</li>`
    : `<li>The plan holds even if every creator only reaches the low end of their range.</li>`).join("") +
    (p.rule_log.length ? p.rule_log.map(r => `<li>The ${esc(r.rule)} changed the result: without it the plan would add ${esc(r.without_it_adds.join(", ") || "nobody")}.</li>`).join("") : "") + `</ul>`;
  const c = p.comparison;
  $("compare").hidden = !c;
  if (c) $("compare").innerHTML = `<b>Before → after (version ${c.from_version} → ${p.version})</b><br>
    Budget ${rs(c.budget_before)} → ${rs(c.budget_after)} · Spend ${rs(c.spend_before)} → ${rs(c.spend_after)} · Expected views ${n(c.views_before)} → ${n(c.views_after)}<br>
    <span class="add">Added: ${esc(c.added.join(", ") || "none")}</span> · <span class="rem">Removed: ${esc(c.removed.join(", ") || "none")}</span>`;
  $("versionLbl").textContent = `Version ${p.version}`;
  $("approveBtn").disabled = false; $("approveBtn").textContent = "Approve plan";
  document.querySelector(".approve").classList.remove("done");
  $("approveNote").textContent = "Approving records this exact version.";
  const ev = p.evidence;
  $("evidenceBody").innerHTML =
    `<h3>Trend Scout</h3>` + ev.trend.map(t => `<p>${esc(TOPICS[t.evidence.topic] || t.evidence.topic)}: <b>${esc(t.status)}</b> (${esc(t.support_count)} topic posts in 12 weeks; ${esc(t.effect_on_plan)})</p>`).join("") +
    `<h3>Campaign Auditor</h3>` + ev.auditor.map(r => `<p><b>${esc(r.alias)}</b>: ${esc(r.status)}</p><ul>${r.evidence.map(c =>
      `<li>${esc(c.check)}: ${esc(c.status)}, ${esc(c.reason)}${c.next_check !== "none" ? " (next: " + esc(c.next_check) + ")" : ""}</li>`).join("")}</ul>`).join("") +
    `<h3>Influencer Intel</h3>` + ev.intel.map(r => `<p><b>${esc(r.alias)}</b>: expected ${n(r.evidence.expected_views)} (${n(r.evidence.low)} – ${n(r.evidence.high)}), usual ${n(r.evidence.usual_level)}, from ${esc(r.support_count)} past posts.</p>`).join("") +
    `<p class="muted">${esc(p.footer.limits.join(" "))}</p>`;
  $("foot").textContent = `Data: ${p.footer.data_source} · Platform: ${p.footer.platform} · Planning date: ${p.footer.planning_date} · ${p.footer.prices}`;
}

function renderAnswer(a, isError) {
  const box = $("answer");
  box.hidden = false; box.className = "answer" + (isError ? " error" : "");
  if (a.outcome === "forced") box.innerHTML = `<b>Why not ${esc(a.alias)}?</b> Forcing it in would push out ${esc(a.displaces.join(", ") || "nobody")}
    and add ${esc(a.adds.join(", "))}, lowering the plan's preference score by ${n(Math.round(-a.preference_change))}.
    The current plan scores higher. <button type="button" class="link" data-ask="Include ${esc(a.alias)}">Include it anyway</button>`;
  else if (a.outcome === "not_possible") box.innerHTML = `${esc(a.message)}${a.substitute ? ` Closest substitute: <b>${esc(a.substitute)}</b>.` : ""}`;
  else box.textContent = a.message || "";
}

$("briefForm").addEventListener("submit", async e => {
  e.preventDefault();
  const text = (pending ? pending + "\n" : "") + $("brief").value.trim();
  if (!text) { status("Type a brief first.", "error"); return; }
  busy($("planBtn"), true, "Planning…"); status("Reading the brief and running the three agents…");
  try {
    const d = await call("/plans", {brief: text});
    if (d.status === "needs_input") {
      pending = text; $("brief").value = "";
      $("question").hidden = false; $("question").textContent = d.question; status("");
      $("brief").placeholder = "Your answer";
    } else if (d.status === "error") status(d.error, "error");
    else { pending = ""; $("question").hidden = true; status(""); $("answer").hidden = true; renderPlan(d); }
  } catch (err) { status(err.message, "error"); }
  busy($("planBtn"), false);
});

$("editBtn").addEventListener("click", () => { $("goalForm").hidden = !$("goalForm").hidden; });
$("goalForm").addEventListener("submit", async e => {
  e.preventDefault();
  const topics = [...$("g_topics").querySelectorAll("input:checked")].map(i => i.value);
  const fields = {product: $("g_product").value || null, audience: $("g_audience").value || null,
    budget_inr: Number($("g_budget").value), topics, objective: plan?.interpreted.objective || null,
    exclusions: $("g_excl").value.split(",").map(s => s.trim()).filter(Boolean)};
  status("Re-planning with your assumptions…");
  try {
    const d = await call("/plans", {fields});
    if (d.status === "ok") { status(""); $("goalForm").hidden = true; $("answer").hidden = true; renderPlan(d); }
    else status(d.question || d.error || d.detail, "error");
  } catch (err) { status(err.message, "error"); }
});

async function revise(msg) {
  if (!plan || !msg) return;
  busy($("reviseBtn"), true, "Working…");
  try {
    const d = await call(`/plans/${plan.plan_id}/revise`, {message: msg});
    if (d.status === "ok") { $("answer").hidden = true; renderPlan(d); $("revise").value = ""; }
    else if (d.status === "approved") markApproved(d);
    else if (d.status === "answer") renderAnswer(d.answer);
    else renderAnswer({message: d.error}, true);
  } catch (err) { renderAnswer({message: err.message}, true); }
  busy($("reviseBtn"), false);
}
$("reviseForm").addEventListener("submit", e => { e.preventDefault(); revise($("revise").value.trim()); });
document.addEventListener("click", e => { const q = e.target.dataset?.ask; if (q) { $("revise").value = q; revise(q); } });

function markApproved(d) {
  document.querySelector(".approve").classList.add("done");
  $("approveBtn").disabled = true; $("approveBtn").textContent = "Approved";
  $("approveNote").textContent = `Version ${d.version} approved and recorded.`;
}
$("approveBtn").addEventListener("click", async () => {
  if (!plan) return;
  busy($("approveBtn"), true, "Approving…");
  try {
    const d = await call(`/plans/${plan.plan_id}/approve`, {version: plan.version});
    if (d.status === "approved") markApproved(d); else { busy($("approveBtn"), false); $("approveNote").textContent = d.detail || "Could not approve."; }
  } catch (err) { busy($("approveBtn"), false); $("approveNote").textContent = err.message; }
});
}
