import pytest

from src.llm.parse import AmountError, BriefDraft, RevisionDraft, parse_amount, parse_brief, parse_revision


class FakeLLM:
    def __init__(self, out):
        self.out = out

    def structured(self, system, user, schema):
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


def test_client_missing_credentials_is_llm_error():
    from src.llm.client import Client, LLMError

    def no_creds(**kw):
        raise TypeError('"Could not resolve authentication method. Expected one of api_key, auth_token..."')
    with pytest.raises(LLMError, match="not configured"):
        Client()._call(no_creds)


def test_five_digit_aliases_work_in_revisions():
    """The full dataset has more than 9,999 creators."""
    llm = FakeLLM(dict(intent="why_not", alias="C10492", budget_text=None, brief_change=None))
    assert parse_revision("why not C10492?", llm, ["C10492"]) == {"intent": "why_not", "alias": "C10492"}
