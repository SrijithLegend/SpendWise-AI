import pytest

from src.llm.client import LLMError
from src.llm.parse import AmountError, BriefDraft, RevisionDraft, parse_amount, parse_brief, parse_revision


class FakeLLM:
    def __init__(self, out):
        self.out = out

    def structured(self, system, user, schema, timeout=None):
        return schema(**self.out)


DRAFT = dict(product="sunscreen", audience="college students", objective="launch", budget_text="Rs 10 lakh",
             exclusions=[], timing=None, topics=["sunscreen"], inferred_fields=["objective"])


@pytest.mark.parametrize("text,want", [("6L", 600_000), ("10 lakh", 1_000_000), ("Rs 10,00,000", 1_000_000),
                                       ("₹1.5 crore", 15_000_000), ("Rs 50k", 50_000), ("500000", 500_000)])
def test_amounts(text, want):
    assert parse_amount(text) == want


@pytest.mark.parametrize("text,why", [("", "no budget"), ("minus 5 lakh", "negative"), ("-6L", "negative"),
                                      ("$5000", "rupees"), ("5000 USD", "rupees"), ("0", "more than zero"),
                                      ("6L or 8L", "more than one")])
def test_bad_amounts(text, why):
    with pytest.raises(AmountError, match=why):
        parse_amount(text)


def test_brief_budget_validated_in_python_and_topics_unioned():
    text = "We are launching sunscreen for college students. We have Rs 10 lakh."
    b = parse_brief(text, FakeLLM(DRAFT))
    assert b.budget_inr == 1_000_000 and b.question is None
    assert set(b.topics) == {"sunscreen", "skincare", "college_student"}  # keywords add skincare (sunscreen is a skincare word) and college


def test_brief_invented_budget_is_ignored_and_asked():
    b = parse_brief("Launching sunscreen for students.", FakeLLM(DRAFT))  # LLM claims "Rs 10 lakh" but it was never typed
    assert b.budget_inr is None and "budget" in b.question


def test_brief_without_topic_asks():
    b = parse_brief("Promote our new phone. We have 6L.", FakeLLM(dict(DRAFT, topics=[], budget_text="6L")))
    assert b.budget_inr == 600_000 and "content fits" in b.question


def test_revision_budget_and_alias_validation():
    rev = lambda out, text: parse_revision(text, FakeLLM(dict(dict(alias=None, budget_text=None, brief_change=None), **out)), ["C012", "C200"])
    assert rev({"intent": "change_budget", "budget_text": "6 lakh"}, "Cut it to 6 lakh") == {"intent": "change_budget", "budget_inr": 600_000}
    assert rev({"intent": "why_not", "alias": "c12"}, "why not c12?") == {"intent": "why_not", "alias": "C012"}
    assert rev({"intent": "why_not", "alias": "C999"}, "why not C999?")["intent"] == "unclear"
    assert rev({"intent": "change_budget", "budget_text": "$5000"}, "make it $5000")["intent"] == "unclear"


def test_schemas_forbid_extra_fields():
    assert BriefDraft.model_json_schema()["additionalProperties"] is False
    assert RevisionDraft.model_json_schema()["additionalProperties"] is False


def fake_post(monkeypatch, *replies):
    """Groq stand-in: each reply is (status, json[, headers]). Returns the list of requests sent."""
    from src.llm import client as c
    sent, left = [], list(replies)

    def post(url, json, headers, timeout):
        sent.append(json)
        status, data, *h = left.pop(0)
        return type("R", (), {"status_code": status, "ok": status < 400, "headers": h[0] if h else {}, "json": lambda self: data})()
    monkeypatch.setattr(c.requests, "post", post)
    monkeypatch.setattr(c.time, "sleep", lambda s: None)
    client = c.Client()
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    return client, sent


def reply(text):
    return 200, {"choices": [{"message": {"role": "assistant", "content": text}}]}


def test_client_missing_or_rejected_key_is_llm_error(monkeypatch):
    client, sent = fake_post(monkeypatch, (401, {"error": {"code": "invalid_api_key", "message": "Invalid API Key"}}))
    with pytest.raises(LLMError, match="not accepted"):
        client.text("s", "u")
    monkeypatch.delenv("GROQ_API_KEY")
    with pytest.raises(LLMError, match="not configured"):
        client.text("s", "u")
    assert len(sent) == 1  # nothing is sent without a key


def test_client_retries_temporary_errors_and_switches_model_at_a_limit(monkeypatch):
    client, sent = fake_post(monkeypatch, (503, {}), reply(" 42 "))
    assert client.text("s", "u") == "42" and len(sent) == 2
    day = (429, {"error": {"message": "Rate limit reached on requests per day (RPD): Limit 100"}}, {"retry-after": "700"})
    minute = (429, {"error": {"message": "Rate limit reached on tokens per minute (TPM)"}}, {"retry-after": "7"})
    for limit in (day, minute):
        client, sent = fake_post(monkeypatch, limit, reply("a"), reply("b"))
        assert client.text("s", "u") == "a" and client.text("s", "u") == "b"  # the second model takes over
        assert [x["model"] for x in sent] == [client.models[0], client.models[1], client.models[1]]
    client, sent = fake_post(monkeypatch, day, day)
    for _ in range(2):  # the second time, both models are resting and nothing is sent
        with pytest.raises(LLMError, match="daily limit"):
            client.text("s", "u")
    assert len(sent) == 2
    client, sent = fake_post(monkeypatch, day, minute)
    with pytest.raises(LLMError, match="in a minute"):
        client.text("s", "u")


def test_client_structured_output_is_validated(monkeypatch):
    good = '{"intent": "approve", "alias": null, "budget_text": null, "brief_change": null}'
    client, sent = fake_post(monkeypatch, reply(good), reply('{"intent": "buy_everything"}'), reply(""))
    assert client.structured("s", "u", RevisionDraft).intent == "approve"
    asked = sent[0]["response_format"]["json_schema"]
    assert asked["strict"] is True and asked["schema"]["type"] == "object"
    for match in ("unreadable", "empty"):
        with pytest.raises(LLMError, match=match):
            client.structured("s", "u", RevisionDraft)


def test_five_digit_aliases_work_in_revisions():
    """The full dataset has more than 9,999 creators."""
    llm = FakeLLM(dict(intent="why_not", alias="C10492", budget_text=None, brief_change=None))
    assert parse_revision("why not C10492?", llm, ["C10492"]) == {"intent": "why_not", "alias": "C10492"}


def test_client_timeout_is_llm_error(monkeypatch):
    from src.llm import client as c
    client, _ = fake_post(monkeypatch)

    def slow(*a, timeout, **kw):
        assert timeout == 10
        raise c.requests.ReadTimeout()
    monkeypatch.setattr(c.requests, "post", slow)
    with pytest.raises(LLMError, match="too long"):
        client.structured("s", "u", RevisionDraft, timeout=10)


def test_plain_commands_skip_the_llm_and_others_do_not():
    from src.llm.parse import quick_revision
    rev = lambda text: parse_revision(text, None, ["C012", "C10492"])  # llm=None: any AI call would crash
    assert rev("Why not C10492?") == {"intent": "why_not", "alias": "C10492"}
    assert rev("remove  c12") == {"intent": "exclude", "alias": "C012"}
    assert rev("Include C012") == {"intent": "include", "alias": "C012"}
    assert rev("Cut it to 6 lakh") == {"intent": "change_budget", "budget_inr": 600_000}
    assert rev("Set the budget to Rs 7,50,000.") == {"intent": "change_budget", "budget_inr": 750_000}
    assert rev("Approve") == {"intent": "approve"}
    assert rev("why not C999?")["intent"] == "unclear"
    for text in ("cut it by 2 lakh", "don't approve", "why not C012 instead of C10492?", "cut it to 6 lakh and drop C012",
                 "cut it to $5000", "approve if C012 is out"):
        assert quick_revision(text) is None


def test_plain_questions_need_no_ai():
    from src.llm.parse import quick_revision
    for text, intent in {"Why didn't you pick C012?": "why_not", "why isn't C012 in the plan": "why_not", "undo": "undo",
                         "go back to version 2": "undo", "What could make this wrong?": "risks",
                         "Cut the budget to 6,00,000.": "change_budget"}.items():
        assert quick_revision(text).intent == intent, text
    assert quick_revision("cut it to 6 lakh and remove C012") is None


def test_currency_conflict_asks_then_accepts_the_answer():
    from src.llm.parse import BriefDraft, parse_brief

    class L:
        def structured(self, s, text, schema, timeout=None):
            return BriefDraft(product="sunscreen", audience=None, objective=None, budget_text="Rs 10 lakh" if "10 lakh" in text else None,
                              exclusions=[], timing=None, topics=["sunscreen"], inferred_fields=["product", "topics"])
    b = parse_brief("Sunscreen launch, Rs 10 lakh or $12,000", L())
    assert "product" not in b.inferred_fields and "topics" in b.inferred_fields
    assert "another currency" in b.question and b.budget_inr is None
    b = parse_brief("Sunscreen launch, Rs 10 lakh or $12,000\n6L", L())
    assert b.budget_inr == 600000 and b.question is None and "objective" in b.inferred_fields
    assert parse_brief("Sunscreen launch\nfor people aged 18", L()).budget_inr is None


def test_client_tries_again_when_the_connection_drops(monkeypatch):
    import requests
    from src.llm import client as c
    client, _ = fake_post(monkeypatch)
    calls = []

    def drops(times):
        def post(url, json, headers, timeout):
            calls.append(1)
            if len(calls) <= times:
                raise requests.ConnectionError("dropped")
            return type("R", (), {"status_code": 200, "ok": True, "headers": {}, "json": lambda self: reply("ok")[1]})()
        return post
    monkeypatch.setattr(c.requests, "post", drops(1))
    assert client.text("s", "u") == "ok" and len(calls) == 2
    calls.clear()
    monkeypatch.setattr(c.requests, "post", drops(9))
    with pytest.raises(LLMError, match="Could not reach"):
        client.text("s", "u")
    assert len(calls) == 3
