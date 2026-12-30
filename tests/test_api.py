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
