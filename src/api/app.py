"""SpendWise AI API. Run: uvicorn src.api.app:create_app --factory
POST /plans, POST /plans/{id}/revise, POST /plans/{id}/explain, POST /plans/{id}/approve, GET /plans/{id}.
Plans carry aliases only; GET /names gives this computer's names for them, if data/names.json exists. Every version is saved, so a restart loses nothing."""
import json
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.data.features import TOPICS
from src.data.names import OUT as NAMES, coded
from src.llm.client import Client, LLMError
from src.llm.parse import Brief, parse_brief, parse_revision, quick_revision
from src.planning import optimise as O
from src.planning.decide import build_table
from src.planning.explain import answer, explain, indian, versus
from src.planning.risks import risks, tested

WEB = Path("web")
KEEP = 50  # plans held in memory; older ones are rebuilt from the database
NO_SALES = "This plan aims for views. The data cannot show whether posts lead to sales, profit or a return on spend."
SALES = re.compile(r"\b(sales?|sell|profits?|profitable|earnings?|roi|revenue|conversions?|purchases|installs?|sign[- ]?ups?|leads)\b", re.I)
LIMITS = ["Views and likes were recorded in Oct-Nov 2019, after the planning date.",
          "English-language YouTube only, mostly not India-specific; nothing generalises to Instagram.",
          "Only videos that still existed at crawl time are present (survivorship bias).",
          "Organic posts, not sponsorships; no claim about sales or ROI."]


class BriefIn(BaseModel):
    brief: str | None = Field(None, max_length=2000)
    fields: dict | None = None  # manager-edited assumptions (skips the LLM)


class ReviseIn(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)
    version: int | None = None  # the version the manager is looking at; a stale one is rejected


class ApproveIn(BaseModel):
    version: int


def load_ctx(root=Path("data/processed")):
    from src.model.predict import load
    meta = json.loads((root / "snapshot_meta.json").read_text())
    model, q = load()
    return {"snap": pd.read_parquet(root / "snapshot.parquet"), "meta": meta, "model": model, "q": q,
            "names": json.loads(NAMES.read_text(encoding="utf-8")) if NAMES.exists() else {}}


def clean(o):
    """JSON-safe: NaN/inf -> None, numpy scalars -> Python."""
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)):
        return [clean(v) for v in o]
    if hasattr(o, "item"):
        o = o.item()
    if isinstance(o, float) and (o != o or o in (float("inf"), float("-inf"))):
        return None
    return o


class SafeJSON(JSONResponse):
    def render(self, content) -> bytes:
        return json.dumps(clean(content), allow_nan=False, default=str).encode()


def r0(x):
    return None if x is None or x != x else int(round(float(x)))


def odd_usual(expected, usual) -> list[str]:
    """A forecast far from the usual level means the usual level itself may mislead, for example after one burst of hits."""
    x = (expected + 1) / (usual + 1)
    if x < 1 / 3 or x > 3:  # never true when the usual level is unknown (NaN)
        size = f"only {max(1, round(100 * x))}% of" if x < 1 else f"{x:.1f} times"
        return [f"the forecast is {size} their usual views, so their recent posts may not be typical"]
    return []


def edited_brief(fields: dict) -> Brief:
    b = Brief(**{k: v for k, v in fields.items() if k in Brief.model_fields and k != "question"})
    if not b.budget_inr or b.budget_inr <= 0:
        raise HTTPException(422, "Budget must be a positive number of rupees.")
    b.topics = [k for k in TOPICS if k in set(b.topics)]
    if not b.topics:
        raise HTTPException(422, "Pick at least one topic.")
    return b


def create_app(ctx=None, llm=None, db_path="approvals.sqlite3") -> FastAPI:
    app = FastAPI(title="SpendWise AI", default_response_class=SafeJSON)
    state = {"ctx": ctx if ctx is not None else load_ctx(), "llm": llm or Client(), "plans": {}}
    app.state.ctx = state["ctx"]
    demo = bool(state["ctx"].get("demo"))  # invented creators (src/demo.py): the real test results do not describe them
    evidence, opening = None if demo else tested(), threading.Lock()
    db = sqlite3.connect(db_path, check_same_thread=False)
    db.execute("CREATE TABLE IF NOT EXISTS approvals (plan_id TEXT, version INTEGER, approved_at TEXT, plan_json TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS versions (plan_id TEXT, version INTEGER, saved_at TEXT, inputs_json TEXT, "
               "plan_json TEXT, PRIMARY KEY (plan_id, version))")

    def C():
        return state["ctx"]

    def now():
        return datetime.now(timezone.utc).isoformat()

    def footer():
        m = C()["meta"]
        return {"data_source": m["data_source"], "platform": m["platform"], "planning_date": m["as_of"],
                "prices": "Prices are simulated (subscribers x Rs 0.5).", "limits": LIMITS}

    def table_for(brief: Brief):
        c = C()
        t, reports = build_table(c["snap"], c["meta"]["trend"], c["meta"]["as_of"], brief.topics, brief.exclusions,
                                 c["model"], c["q"])
        # Shown to the manager only. It comes after the scores are fixed, so it never changes who is chosen.
        t["warnings"] = [[*r.warnings, *odd_usual(r.point, r.base)] for r in t.itertuples()]
        return t, reports

    def approved(pid):
        return [v for v, in db.execute("SELECT DISTINCT version FROM approvals WHERE plan_id = ? ORDER BY version", (pid,))]

    def view(p, inputs, t, plan, notice):
        """One saved version: everything the page shows, with template reasons (POST /explain improves the wording)."""
        brief, budget, chosen = p["brief"], inputs["budget"], plan["selected"]
        reasons = explain(t, chosen, None)
        rows = t.set_index("alias")
        item = lambda a: {"alias": a, "price": r0(rows.price[a]), "expected_views": r0(rows.point[a]),
                          "low": r0(rows.low[a]), "high": r0(rows.high[a]), "usual_level": r0(rows.base[a]),
                          "past_posts": r0(rows.hist_count[a]), "audit_status": rows.audit_status[a],
                          "warnings": list(rows.warnings[a])}
        alt = plan["best_alternative"]
        shown = set(chosen) | ({alt} if alt else set())
        notes = ["Demo: every creator, view count and forecast here is invented."] if demo else []
        if SALES.search(f"{brief.objective or ''} {inputs['brief_text']}"):
            notes.append(NO_SALES)
        v = {"status": "ok", "plan_id": p["id"], "version": len(p["versions"]) + 1, "undo_to": inputs["prev"],
             "interpreted": {**brief.model_dump(exclude={"question"}), "budget_inr": budget},
             "purchases": [dict(item(a), reason=reasons[a][0], reason_source=reasons[a][1]) for a in chosen],
             "spend": r0(plan["spend"]), "unspent": r0(plan["unspent"]), "budget": budget, "considered": int(t.eligible.sum()),
             "expected_views_total": r0(plan["expected_views_total"]), "views_note": plan["views_note"],
             "best_alternative": item(alt) if alt else None,
             "alternative_tradeoff": O.why_not(t, budget, alt, chosen, inputs["force"]) if alt else None,
             "what_would_change": O.what_would_change(t, budget, chosen, inputs["force"]),
             "risks": risks(t[t.alias.isin(chosen)], evidence), "tested": evidence, "notes": notes,
             "rule_log": plan["rule_log"], "forced": inputs["force"], "excluded": inputs["exclude"],
             "evidence": {"intel": [r for r in p["reports"]["intel"] if r["alias"] in shown],
                          "trend": p["reports"]["trend"],
                          "auditor": [r for r in p["reports"]["auditor"] if r["alias"] in shown]},
             "notice": notice, "footer": footer()}
        prev = p["versions"][-1] if p["versions"] else None
        if prev:
            before, after = {x["alias"] for x in prev["purchases"]}, set(chosen)
            v["comparison"] = {"from_version": prev["version"], "added": sorted(after - before),
                               "removed": sorted(before - after), "retained": sorted(before & after),
                               "spend_before": prev["spend"], "spend_after": v["spend"],
                               "views_before": prev["expected_views_total"], "views_after": v["expected_views_total"],
                               "budget_before": prev["budget"], "budget_after": budget}
        return clean(v)

    def advance(p, notice=None, prev=None, **changes):
        """Solve with the changed inputs and save a new version. If no plan is possible nothing changes and the
        reason comes back as text."""
        inputs = {**p["inputs"][-1], "prev": prev, **changes} if p["inputs"] else {**changes, "prev": None}
        brief = Brief(**inputs["brief"])
        same = brief == p.get("brief")
        base, reports = (p["base"], p["reports"]) if same else table_for(brief)
        t = base.assign(eligible=base.eligible & ~base.alias.isin(inputs["exclude"]))
        problem = O.blocker(t, inputs["budget"], inputs["force"])
        if problem:
            return problem
        p.update(brief=brief, base=base, reports=reports, table=t)
        p["plan"] = O.plan(t, inputs["budget"], force=inputs["force"])
        v = view(p, inputs, t, p["plan"], notice)
        with db:
            db.execute("INSERT INTO versions VALUES (?, ?, ?, ?, ?)",
                       (p["id"], v["version"], now(), json.dumps(inputs), json.dumps(v)))
        p["inputs"].append(inputs)
        p["versions"].append(v)
        return v

    def get(pid):
        with opening:
            if pid not in state["plans"]:
                rows = db.execute("SELECT inputs_json, plan_json FROM versions WHERE plan_id = ? ORDER BY version", (pid,)).fetchall()
                if not rows:
                    raise HTTPException(404, "This plan was not found. Start a new one.")
                p = {"id": pid, "inputs": [json.loads(i) for i, _ in rows], "versions": [json.loads(v) for _, v in rows],
                     "lock": threading.RLock(), "brief": Brief(**json.loads(rows[-1][0])["brief"])}
                p["base"], p["reports"] = table_for(p["brief"])
                last = p["inputs"][-1]
                p["table"] = p["base"].assign(eligible=p["base"].eligible & ~p["base"].alias.isin(last["exclude"]))
                p["plan"] = {"selected": [x["alias"] for x in p["versions"][-1]["purchases"]]}
                keep(p)
            return state["plans"][pid]

    def keep(p):
        # ponytail: oldest-first eviction in one process; use one worker, or lock in the database, if this ever scales out
        state["plans"][p["id"]] = p
        while len(state["plans"]) > KEEP:
            state["plans"].pop(next(iter(state["plans"])))

    def fresh(p, version):
        latest = p["versions"][-1]["version"]
        if version is not None and version != latest:
            raise HTTPException(409, f"Version {version} is out of date; the latest is version {latest}. Reload to see it.")
        return latest

    def record(p):
        """Save one approval per version, however often the button is pressed."""
        pid, last = p["id"], p["versions"][-1]
        if last["version"] not in approved(pid):
            with db:
                db.execute("INSERT INTO approvals VALUES (?, ?, ?, ?)", (pid, last["version"], now(), json.dumps(last)))
        return {"status": "approved", "plan_id": pid, "version": last["version"]}

    def facts(last):
        """The plan as the AI may quote it: aliases and already formatted numbers only."""
        f = lambda x: {"alias": x["alias"], "simulated_price": indian(x["price"]), "expected_views": indian(x["expected_views"]),
                       "range": f"{indian(x['low'])} to {indian(x['high'])}", "usual_views": indian(x["usual_level"]),
                       "next_post_forecast": versus(x["expected_views"], x["usual_level"]),
                       "past_posts": x["past_posts"], "worth_checking": x["warnings"]}
        alt = last["best_alternative"]
        return {"budget": indian(last["budget"]), "spend": indian(last["spend"]), "unspent": indian(last["unspent"]),
                "expected_views_total": indian(last["expected_views_total"]), "creators_bought": len(last["purchases"]),
                "creators_considered": last["considered"], "campaign": {k: last["interpreted"][k] for k in ("product", "audience", "objective", "topics")},
                "purchases": [dict(f(x), reason=x["reason"]) for x in last["purchases"]], "best_alternative": f(alt) if alt else None,
                "topic_trends": {r["evidence"]["topic"]: r["status"] for r in last["evidence"]["trend"]},
                "risks": last["risks"], "limits": last["footer"]["limits"], "planning_date": last["footer"]["planning_date"]}

    @app.post("/plans")
    def create(body: BriefIn):
        if body.fields:
            brief = edited_brief(body.fields)
        elif body.brief and body.brief.strip():
            try:
                brief = parse_brief(body.brief, state["llm"])
            except LLMError as e:
                return SafeJSON({"status": "error", "error": str(e)}, 503)
            if brief.question:
                return {"status": "needs_input", "question": brief.question, "interpreted": brief.model_dump()}
        else:
            raise HTTPException(422, "Type a brief.")
        p = {"id": uuid.uuid4().hex[:12], "inputs": [], "versions": [], "lock": threading.RLock()}
        v = advance(p, brief=brief.model_dump(), brief_text=body.brief or "", budget=brief.budget_inr, force=[], exclude=[])
        if isinstance(v, str):
            return {"status": "needs_input", "question": v, "interpreted": brief.model_dump()}
        keep(p)
        return v

    @app.get("/plans/{pid}")
    def read(pid: str):
        return {**get(pid)["versions"][-1], "approved": approved(pid)}

    @app.post("/plans/{pid}/explain")
    def reword(pid: str, body: ApproveIn):
        """AI wording for the latest version's reasons. The AI is called outside the lock; a plan that has moved on,
        or was approved meanwhile, keeps the text it had."""
        p = get(pid)
        with p["lock"]:
            fresh(p, body.version)
            last, t = p["versions"][-1], p["table"]
        got = explain(t, [x["alias"] for x in last["purchases"]], state["llm"])
        with p["lock"]:
            if p["versions"][-1] is last and last["version"] not in approved(pid):
                for x in last["purchases"]:
                    x["reason"], x["reason_source"] = got[x["alias"]]
                with db:
                    db.execute("UPDATE versions SET plan_json = ? WHERE plan_id = ? AND version = ?",
                               (json.dumps(last), pid, last["version"]))
        return {"version": last["version"], "reasons": {x["alias"]: [x["reason"], x["reason_source"]] for x in last["purchases"]}}

    @app.post("/plans/{pid}/revise")
    def revise(pid: str, body: ReviseIn):
        p = get(pid)
        with p["lock"]:
            fresh(p, body.version)
            return change(p, body.message)

    def change(p, message):
        last, cur = p["versions"][-1], p["inputs"][-1]
        say = lambda text, **kw: {"status": "answer", "answer": {"message": text, **kw}, "plan": last}
        done = lambda v: say(f"{v} Your plan is unchanged.") if isinstance(v, str) else v
        if not quick_revision(message):
            message = coded(message, C().get("names", {}), sorted(set(re.findall(r"\bC\d{3,}\b", json.dumps(last)))))
        failed = lambda e: {"status": "error", "error": f"{e} Your last plan is unchanged.", "plan": last}
        try:
            r = parse_revision(message, state["llm"], C()["snap"].alias.tolist())
        except LLMError as e:
            return failed(e)
        intent, alias, v = r["intent"], r.get("alias"), last["version"]
        if intent == "approve":
            return record(p)
        if intent in ("risks", "question") and SALES.search(message):  # answered here, whatever the AI would say
            return say(NO_SALES)
        if intent == "risks":
            return say("Here is what could make this plan wrong, and how the forecasts did when tested.", outcome="risks")
        if intent == "question":
            try:
                return say(answer(message, facts(last), state["llm"]))
            except LLMError as e:
                return failed(e)
        if intent == "undo":
            to = r["version"] or cur["prev"]
            if not to or not 1 <= to <= v:
                return say("There is no earlier version to go back to." if not r["version"] else f"There is no version {to}.")
            if to == v:
                return say(f"Version {v} is the one you are looking at.")
            return done(advance(p, f"Back to version {to}, saved as version {v + 1}.", **p["inputs"][to - 1]))
        if intent == "change_budget":
            return done(advance(p, f"Budget changed to Rs {indian(r['budget_inr'])}. The plan was worked out again from scratch.",
                                v, budget=r["budget_inr"]))
        if intent == "exclude":
            return done(advance(p, f"{alias} removed.", v, exclude=sorted({*cur["exclude"], alias}),
                                force=[a for a in cur["force"] if a != alias]))
        if intent in ("why_not", "include"):
            back = intent == "include" and alias in cur["exclude"]  # adding back someone removed earlier
            t = p["base"] if back else p["table"]
            w = O.why_not(t, cur["budget"], alias, p["plan"]["selected"], cur["force"])
            if intent == "why_not" or w["outcome"] == "not_possible":
                return {"status": "answer", "answer": w, "plan": last}
            return done(advance(p, f"{alias} added because you asked for it.", v, force=sorted({*cur["force"], alias}),
                                exclude=[a for a in cur["exclude"] if a != alias]))
        if intent == "change_brief":
            text = (cur["brief_text"] + "\n" + r["brief_change"]).strip()
            try:
                brief = parse_brief(text, state["llm"])
            except LLMError as e:
                return failed(e)
            if not cur["brief_text"] and brief.question:  # the plan came from edited fields: keep its budget
                brief.budget_inr, brief.question = cur["budget"], None if brief.topics else brief.question
            if brief.question:
                return say(brief.question)
            return done(advance(p, "Brief updated and the plan rebuilt.", v, brief=brief.model_dump(), brief_text=text,
                                budget=brief.budget_inr, force=[], exclude=[]))
        return say(r.get("message") or "I did not understand that.")

    @app.post("/plans/{pid}/approve")
    def approve(pid: str, body: ApproveIn):
        p = get(pid)
        with p["lock"]:
            fresh(p, body.version)
            return record(p)

    @app.get("/names")
    def names():
        return C().get("names", {})

    @app.get("/")
    def index():
        return FileResponse(WEB / "index.html")

    if WEB.exists():
        app.mount("/static", StaticFiles(directory=WEB), name="static")
    return app
