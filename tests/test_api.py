import re
import sqlite3

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.data import features as F
from src.llm.client import LLMError
from src.llm.parse import BriefDraft, RevisionDraft
from src.model.train import fit
from src.planning.decide import snapshot
from tests.test_features import synth

UCID = re.compile(r"UC[\w-]{22}")


class FakeLLM:
    def __init__(self):
        self.revisions, self.fail = [], False

    def structured(self, system, user, schema, timeout=None):
        if self.fail:
            raise LLMError("The AI service is busy.")
        if schema is BriefDraft:
            return BriefDraft(product="sunscreen", audience="students", objective=None,
                              budget_text="Rs 10 lakh" if "10 lakh" in user else None, exclusions=[], timing=None,
                              topics=["skincare"], inferred_fields=[])
        if schema is RevisionDraft:
            return RevisionDraft(**self.revisions.pop(0))
        raise LLMError("explainer off in tests")  # explainer falls back to templates


@pytest.fixture
def client(tmp_path):
    v, s = synth(seed=4, n_ch=8, n=120)
    ids = {f"C{i}": f"UC{i:022d}" for i in range(8)}  # realistic-looking channel IDs that must never leak
    v["channel_id"], s["channel"] = v.channel_id.map(ids), s.channel.map(ids)
    v["title"] = "Skincare routine " + v.title
    snap, trend = snapshot(F.prepare(v), s, "2019-06-01")
    model = fit(F.build(v, s), max_iter=20)
    ctx = {"snap": snap, "meta": {"as_of": "2019-06-01", "trend": trend, "data_source": "test", "platform": "test"},
           "model": model, "q": 1.0}
    llm = FakeLLM()
    return TestClient(create_app(ctx, llm, db_path=str(tmp_path / "a.db"))), llm, tmp_path / "a.db"


def no_ids(resp):
    assert not UCID.search(resp.text) and "channel" not in resp.text.lower()


def test_brief_to_approval_flow(client):
    c, llm, db = client
    r = c.post("/plans", json={"brief": "Launching sunscreen for college students. We have Rs 10 lakh."})
    assert r.status_code == 200, r.text
    p = r.json()
    no_ids(r)
    assert p["status"] == "ok" and p["version"] == 1 and p["spend"] <= 1_000_000 and p["purchases"]
    assert all(x["low"] <= x["expected_views"] <= x["high"] for x in p["purchases"])
    assert "not unique reach" in p["views_note"] and "simulated" in p["footer"]["prices"]

    llm.revisions.append(dict(intent="change_budget", alias=None, budget_text="6 lakh", brief_change=None))
    r2 = c.post(f"/plans/{p['plan_id']}/revise", json={"message": "Cut it to 6 lakh"})
    p2 = r2.json()
    no_ids(r2)
    assert p2["version"] == 2 and p2["budget"] == 600_000 and p2["spend"] <= 600_000
    assert p2["comparison"]["budget_before"] == 1_000_000

    assert c.post(f"/plans/{p['plan_id']}/approve", json={"version": 1}).status_code == 409  # stale
    ok = c.post(f"/plans/{p['plan_id']}/approve", json={"version": 2})
    assert ok.json() == {"status": "approved", "plan_id": p["plan_id"], "version": 2}
    assert sqlite3.connect(db).execute("SELECT version FROM approvals").fetchall() == [(2,)]


def test_missing_budget_asks(client):
    c, _, _ = client
    r = c.post("/plans", json={"brief": "Launching sunscreen for college students."})
    assert r.json()["status"] == "needs_input" and "budget" in r.json()["question"]


def test_llm_failure_keeps_last_plan(client):
    c, llm, _ = client
    p = c.post("/plans", json={"brief": "Sunscreen for students, Rs 10 lakh"}).json()
    llm.fail = True
    r = c.post(f"/plans/{p['plan_id']}/revise", json={"message": "we lost some money, only 6 lakh now"}).json()
    assert r["status"] == "error" and "unchanged" in r["error"] and r["plan"]["version"] == 1
    r = c.post(f"/plans/{p['plan_id']}/revise", json={"message": "cut it to 6 lakh"}).json()  # plain: no AI needed
    assert r["status"] == "ok" and r["version"] == 2 and r["budget"] == 600_000
    assert c.post("/plans", json={"brief": "Sunscreen, Rs 10 lakh"}).status_code == 503


def test_why_not_and_edited_assumptions(client):
    c, llm, _ = client
    p = c.post("/plans", json={"fields": {"budget_inr": 300000, "topics": ["skincare"], "product": "sunscreen"}}).json()
    assert p["status"] == "ok" and p["spend"] <= 300000
    other = p["best_alternative"]["alias"] if p["best_alternative"] else p["purchases"][0]["alias"]
    llm.revisions.append(dict(intent="why_not", alias=other, budget_text=None, brief_change=None))
    r = c.post(f"/plans/{p['plan_id']}/revise", json={"message": f"why not {other}?"})
    no_ids(r)
    assert r.json()["status"] == "answer" and r.json()["answer"]["alias"] == other
    assert c.post("/plans", json={"fields": {"budget_inr": -5, "topics": ["skincare"]}}).status_code == 422


FIELDS = {"budget_inr": 300000, "topics": ["skincare"], "product": "sunscreen"}


def new_plan(c, **kw):
    p = c.post("/plans", json={"fields": {**FIELDS, **kw}}).json()
    assert p["status"] == "ok", p
    return p


def say(c, p, message, **kw):
    return c.post(f"/plans/{p['plan_id']}/revise", json={"message": message, **kw})


def aliases(p):
    return {x["alias"] for x in p["purchases"]}


def test_double_approval_is_recorded_once(client):
    c, _, db = client
    p = new_plan(c)
    for _ in range(3):
        assert c.post(f"/plans/{p['plan_id']}/approve", json={"version": 1}).json()["status"] == "approved"
    assert say(c, p, "approve").json()["status"] == "approved"
    assert sqlite3.connect(db).execute("SELECT count(*) FROM approvals").fetchone() == (1,)
    assert c.get(f"/plans/{p['plan_id']}").json()["approved"] == [1]


def test_go_back_and_stale_edit(client):
    c, _, _ = client
    p1 = new_plan(c)
    p2 = say(c, p1, "cut it to 1 lakh", version=1).json()
    gone = sorted(aliases(p2))[0]
    p3 = say(c, p1, f"remove {gone}", version=2).json()
    assert gone not in aliases(p3) and p3["undo_to"] == 2
    assert say(c, p1, "cut it to 2 lakh", version=1).status_code == 409
    p4 = say(c, p1, "undo").json()
    assert aliases(p4) == aliases(p2) and p4["version"] == 4 and p4["budget"] == 100000
    p5 = say(c, p1, "undo").json()  # a second undo keeps going back instead of flipping between two versions
    assert aliases(p5) == aliases(p1) and p5["budget"] == 300000 and p5["undo_to"] is None
    assert "no earlier version" in say(c, p1, "go back").json()["answer"]["message"]
    assert aliases(say(c, p1, "go back to version 3").json()) == aliases(p3)


def test_plans_survive_a_restart(client):
    c, llm, db = client
    p = say(c, new_plan(c), "cut it to 2 lakh").json()
    again = TestClient(create_app(c.app.state.ctx, llm, db_path=str(db)))
    q = again.get(f"/plans/{p['plan_id']}").json()
    assert q["version"] == 2 and q["purchases"] == p["purchases"] and q["approved"] == []
    assert say(again, p, "cut it to 1 lakh").json()["version"] == 3
    assert again.get("/plans/nope").status_code == 404


def test_impossible_requests_explain_and_change_nothing(client):
    c, _, _ = client
    r = c.post("/plans", json={"fields": {**FIELDS, "budget_inr": 5000}}).json()
    assert r["status"] == "needs_input" and "cheapest suitable one is C" in r["question"]
    p = new_plan(c)
    r = say(c, p, "cut it to 5000").json()
    assert r["status"] == "answer" and "buys no creator" in r["answer"]["message"] and r["plan"]["version"] == 1
    for a in sorted(aliases(p))[:2]:
        say(c, p, f"remove {a}")
        kept = say(c, p, f"add {a}").json()
        assert a in kept["forced"] and a in aliases(kept)
    r = say(c, p, "cut it to 10000").json()  # two creators the manager insisted on do not fit together
    assert "asked to keep" in r["answer"]["message"]
    r = c.post("/plans", json={"fields": {**FIELDS, "exclusions": ["routine"]}}).json()
    assert r["status"] == "needs_input" and "ruled out" in r["question"]


def test_risks_are_specific_and_need_no_ai(client):
    c, llm, _ = client
    llm.fail = True
    p = new_plan(c)
    r = say(c, p, "What could make this wrong?").json()
    assert r["answer"]["outcome"] == "risks"
    top = max(p["purchases"], key=lambda x: x["expected_views"])["alias"]
    assert top in p["risks"][0]["title"] and all(x["detail"] and x["check"] for x in p["risks"])
    assert p["tested"]["coverage_pct"] == 79.6 and p["tested"]["replay"]["won"] <= p["tested"]["replay"]["dates"]


def test_sales_goal_gets_a_plain_caveat(client):
    c, llm, _ = client
    assert "sales" in new_plan(c, objective="drive sales")["notes"][0]
    assert "profit" in new_plan(c, objective="profit")["notes"][0]
    p = new_plan(c, objective="awareness")
    assert p["notes"] == []
    for intent in ("risks", "question"):
        llm.revisions.append(dict(intent=intent, alias=None, budget_text=None, brief_change=None))
        assert "cannot show whether posts lead to sales" in say(c, p, "Will this increase our sales?").json()["answer"]["message"]


def test_questions_are_grounded(client):
    c, llm, _ = client
    p = new_plan(c)
    ask = dict(intent="question", alias=None, budget_text=None, brief_change=None)
    for reply, ok in (("We bought them for views.", True), ("Expect 98765432 views.", False), ("C99999 is better.", False)):
        llm.revisions.append(ask)
        llm.text = lambda system, user, timeout=None: reply
        got = say(c, p, "is this any good?").json()["answer"]["message"]
        assert (got == reply) == ok


def test_ai_wording_arrives_later_and_never_changes_an_approved_plan(client):
    from src.planning.explain import Reason, Reasons
    c, llm, _ = client
    p = new_plan(c)
    a = p["purchases"][0]["alias"]
    llm.structured = lambda *_, **__: Reasons(reasons=[Reason(alias=a, reason="A steady fit for this campaign.")])
    url = f"/plans/{p['plan_id']}"
    assert c.post(url + "/explain", json={"version": 1}).json()["reasons"][a] == ["A steady fit for this campaign.", "llm"]
    assert c.get(url).json()["purchases"][0]["reason_source"] == "llm"
    c.post(url + "/approve", json={"version": 1})
    llm.structured = lambda *_, **__: Reasons(reasons=[Reason(alias=a, reason="Something else.")])
    assert c.post(url + "/explain", json={"version": 1}).json()["reasons"][a][0] == "A steady fit for this campaign."


def test_demo_mode_works_on_a_fresh_clone_and_says_it_is_invented(tmp_path):
    from src.demo import context
    c = TestClient(create_app(context(), FakeLLM(), db_path=str(tmp_path / "d.db")))
    p = new_plan(c, budget_inr=1000000, topics=["skincare", "sunscreen", "college_student"])
    assert "invented" in p["notes"][0] and p["tested"] is None and len(p["purchases"]) > 3
    p6 = say(c, p, "cut it to 6 lakh").json()
    assert p6["version"] == 2 and p6["spend"] <= 600000


def test_a_forecast_far_from_usual_views_is_flagged():
    from src.api.app import odd_usual
    assert odd_usual(84325, 959953) and odd_usual(4000, 1000)
    assert odd_usual(900, 1000) == [] and odd_usual(float("nan"), 1000) == []


def test_names_show_locally_but_never_reach_the_ai(client):
    c, llm, _ = client
    p = c.post("/plans", json={"brief": "Sunscreen for students. Rs 10 lakh."}).json()
    a, seen = p["purchases"][0]["alias"], []
    assert c.get("/names").json() == {}
    c.app.state.ctx["names"] = {a: "Jo's (Real) Name", "C999": "Me"}
    assert c.get("/names").json()[a] == "Jo's (Real) Name"

    def spy(system, user, schema, timeout=None):
        seen.append(user)
        raise LLMError("busy")
    llm.structured = spy
    c.post(f"/plans/{p['plan_id']}/revise", json={"message": "is jo's (real) name a good pick for me?"})
    assert seen == [f"is {a} a good pick for me?"]
    r = c.post(f"/plans/{p['plan_id']}/revise", json={"message": "Remove Jo's (real) name."}).json()
    assert r["excluded"] == [a] and len(seen) == 1 and "(Real)" not in str(r)
