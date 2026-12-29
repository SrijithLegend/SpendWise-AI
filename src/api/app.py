"""SpendWise AI API. Run: uvicorn src.api.app:create_app --factory
POST /plans, POST /plans/{id}/revise, POST /plans/{id}/approve. Responses carry aliases only."""
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.data.features import TOPICS
from src.llm.client import Client, LLMError
from src.llm.parse import Brief, parse_brief, parse_revision
from src.planning import optimise as O
from src.planning.decide import build_table
from src.planning.explain import explain

WEB = Path("web")
LIMITS = ["Views and likes were recorded in Oct-Nov 2019, after the planning date.",
          "English-language YouTube only, mostly not India-specific; nothing generalises to Instagram.",
          "Only videos that still existed at crawl time are present (survivorship bias).",
          "Organic posts, not sponsorships; no claim about sales or ROI."]


class BriefIn(BaseModel):
    brief: str | None = Field(None, max_length=2000)
    fields: dict | None = None  # manager-edited assumptions (skips the LLM)


class ReviseIn(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)


class ApproveIn(BaseModel):
    version: int


def load_ctx(root=Path("data/processed")):
    from src.model.predict import load
    meta = json.loads((root / "snapshot_meta.json").read_text())
    model, q = load()
    return {"snap": pd.read_parquet(root / "snapshot.parquet"), "meta": meta, "model": model, "q": q}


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
    state = {"ctx": ctx, "llm": llm or Client(), "plans": {}}
    db = sqlite3.connect(db_path, check_same_thread=False)
    db.execute("CREATE TABLE IF NOT EXISTS approvals (plan_id TEXT, version INTEGER, approved_at TEXT, plan_json TEXT)")

    def C():
        if state["ctx"] is None:
            state["ctx"] = load_ctx()
        return state["ctx"]

    def footer():
        m = C()["meta"]
        return {"data_source": m["data_source"], "platform": m["platform"], "planning_date": m["as_of"],
                "prices": "Prices are simulated (subscribers x Rs 0.5).", "limits": LIMITS}

    def table_for(brief: Brief):
        c = C()
        return build_table(c["snap"], c["meta"]["trend"], c["meta"]["as_of"], brief.topics, brief.exclusions,
                           c["model"], c["q"])

    def render(p, notice=None):
        t, plan, brief = p["table"], p["plan"], p["brief"]
        trend = {r["evidence"]["topic"]: r["status"] for r in p["reports"]["trend"]}
        reasons = explain(t, plan["selected"], trend, state["llm"]) if p.get("reasons") is None else p["reasons"]
        p["reasons"] = reasons
        rows = t.set_index("alias")
        item = lambda a: {"alias": a, "price": r0(rows.price[a]), "expected_views": r0(rows.point[a]),
                          "low": r0(rows.low[a]), "high": r0(rows.high[a]), "usual_level": r0(rows.base[a]),
                          "audit_status": rows.audit_status[a], "warnings": list(rows.warnings[a])}
        shown = set(plan["selected"]) | ({plan["best_alternative"]} if plan["best_alternative"] else set())
        v = {"status": "ok", "plan_id": p["id"], "version": len(p["versions"]) + 1,
             "interpreted": {**brief.model_dump(exclude={"question"}), "budget_inr": p["budget"]},
             "purchases": [dict(item(a), reason=reasons[a][0], reason_source=reasons[a][1]) for a in plan["selected"]],
             "spend": r0(plan["spend"]), "unspent": r0(plan["unspent"]), "budget": p["budget"],
             "expected_views_total": r0(plan["expected_views_total"]), "views_note": plan["views_note"],
             "best_alternative": item(plan["best_alternative"]) if plan["best_alternative"] else None,
             "what_would_change": O.what_would_change(t, p["budget"], plan["selected"]),
             "rule_log": plan["rule_log"], "forced": p["force"], "excluded": p["exclude"],
             "evidence": {"intel": [r for r in p["reports"]["intel"] if r["alias"] in shown],
                          "trend": p["reports"]["trend"],
                          "auditor": [r for r in p["reports"]["auditor"] if r["alias"] in shown]},
             "notice": notice, "footer": footer()}
        prev = p["versions"][-1] if p["versions"] else None
        if prev:
            before, after = {x["alias"] for x in prev["purchases"]}, set(plan["selected"])
            v["comparison"] = {"from_version": prev["version"], "added": sorted(after - before),
                               "removed": sorted(before - after), "spend_before": prev["spend"], "spend_after": v["spend"],
                               "views_before": prev["expected_views_total"], "views_after": v["expected_views_total"],
                               "budget_before": prev["budget"], "budget_after": p["budget"]}
        p["versions"].append(clean(v))
        return p["versions"][-1]

    def solve(p):
        t = p["table"].assign(eligible=p["table"].eligible & ~p["table"].alias.isin(p["exclude"]))
        p["table"], p["reasons"] = t, None
        p["plan"] = O.plan(t, p["budget"], force=p["force"])

    def get(pid):
        if pid not in state["plans"]:
            raise HTTPException(404, "Unknown plan.")
        return state["plans"][pid]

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
        t, reports = table_for(brief)
        if not t.eligible.any():
            return {"status": "needs_input", "question": "No creators fit these topics. Try different topics.",
                    "interpreted": brief.model_dump()}
        pid = uuid.uuid4().hex[:12]
        p = state["plans"][pid] = {"id": pid, "brief": brief, "brief_text": body.brief or "", "budget": brief.budget_inr,
                                   "force": [], "exclude": [], "table": t, "reports": reports, "versions": []}
        solve(p)
        return render(p)

    @app.post("/plans/{pid}/revise")
    def revise(pid: str, body: ReviseIn):
        p = get(pid)
        last = p["versions"][-1]
        try:
            r = parse_revision(body.message, state["llm"], p["table"].alias.tolist())
        except LLMError as e:
            return {"status": "error", "error": f"{e} Your last plan is unchanged.", "plan": last}
        intent = r["intent"]
        if intent == "unclear":
            return {"status": "answer", "answer": {"message": r["message"]}, "plan": last}
        if intent == "approve":
            return approve(pid, ApproveIn(version=last["version"]))
        if intent == "why_not":
            return {"status": "answer", "answer": O.why_not(p["table"], p["budget"], r["alias"], p["plan"]["selected"]),
                    "plan": last}
        if intent == "change_budget":
            p["budget"] = r["budget_inr"]
            p["force"] = [a for a in p["force"] if p["table"].set_index("alias").price[a] <= p["budget"]]
            solve(p)
            return render(p, f"Budget changed to Rs {p['budget']:,}; plan re-solved from scratch.")
        if intent == "exclude":
            p["exclude"] = sorted(set(p["exclude"]) | {r["alias"]})
            p["force"] = [a for a in p["force"] if a != r["alias"]]
            solve(p)
            return render(p, f"{r['alias']} excluded.")
        if intent == "include":
            w = O.why_not(p["table"], p["budget"], r["alias"], p["plan"]["selected"])
            if w["outcome"] == "not_possible":
                return {"status": "answer", "answer": w, "plan": last}
            p["force"] = sorted(set(p["force"]) | {r["alias"]})
            p["exclude"] = [a for a in p["exclude"] if a != r["alias"]]
            solve(p)
            return render(p, f"{r['alias']} added at the manager's request.")
        if intent == "change_brief":
            text = (p["brief_text"] + "\n" + r["brief_change"]).strip()
            try:
                brief = parse_brief(text, state["llm"])
            except LLMError as e:
                return {"status": "error", "error": f"{e} Your last plan is unchanged.", "plan": last}
            if brief.question:
                return {"status": "answer", "answer": {"message": brief.question}, "plan": last}
            p.update(brief=brief, brief_text=text, budget=brief.budget_inr, force=[], exclude=[])
            p["table"], p["reports"] = table_for(brief)
            solve(p)
            return render(p, "Brief updated; plan rebuilt.")
        return {"status": "answer", "answer": {"message": "I did not understand that."}, "plan": last}

    @app.post("/plans/{pid}/approve")
    def approve(pid: str, body: ApproveIn):
        p = get(pid)
        latest = p["versions"][-1]["version"]
        if body.version != latest:
            raise HTTPException(409, f"Version {body.version} is stale; the latest is version {latest}.")
        db.execute("INSERT INTO approvals VALUES (?, ?, ?, ?)", (pid, latest, datetime.now(timezone.utc).isoformat(),
                                                                 json.dumps(p["versions"][-1])))
        db.commit()
        return {"status": "approved", "plan_id": pid, "version": latest}

    @app.get("/")
    def index():
        return FileResponse(WEB / "index.html")

    if WEB.exists():
        app.mount("/static", StaticFiles(directory=WEB), name="static")
    return app
