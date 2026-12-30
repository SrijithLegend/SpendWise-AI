import pandas as pd

from src.llm.client import LLMError
from src.planning.explain import Reasons, explain, indian


class FakeLLM:
    def __init__(self, reasons=None, fail=False):
        self.reasons, self.fail = reasons, fail

    def structured(self, system, user, schema, timeout=None):
        if self.fail:
            raise LLMError("down")
        assert "UC" not in user and "channel" not in user  # only aliases and facts reach the LLM
        return Reasons(reasons=self.reasons)


T = pd.DataFrame({"alias": ["C001", "C002"], "point": [38559.0, 12000.0], "low": [21330.0, 5000.0],
                  "high": [69702.0, 30000.0], "base": [44140.0, 11000.0], "price": [25000.0, 10000.0],
                  "audit_status": ["pass", "review"], "warnings": [[], ["latest views is 6.1 MADs from usual"]],
                  "topic_support_skincare": [12, 4]})


def test_indian_grouping():
    assert [indian(x) for x in (999, 12345, 1234567, 10000000)] == ["999", "12,345", "12,34,567", "1,00,00,000"]


def test_explainer_rejects_invented_numbers():
    r = explain(T, ["C001", "C002"], {}, FakeLLM([
        {"alias": "C001", "reason": "Expected 38,559 views for a simulated Rs 25,000, near the usual 44,140."},
        {"alias": "C002", "reason": "Should bring 2,00,000 views."}]))  # 200000 is not in C002's facts
    assert r["C001"][1] == "llm"
    assert r["C002"][1] == "template" and r["C002"][0] == "About 1.2 expected views per simulated rupee, with 4 skincare posts behind them."


def test_explainer_rejects_unknown_alias_and_survives_llm_failure():
    r = explain(T, ["C001"], {}, FakeLLM([{"alias": "C001", "reason": "Better than C777."}]))
    assert r["C001"][1] == "template"
    assert all(src == "template" for _, src in explain(T, ["C001", "C002"], {}, FakeLLM(fail=True)).values())


def test_reason_naming_an_unselected_long_alias_is_rejected():
    from src.planning.explain import valid
    assert valid("C012 fits the topic.", {"alias": "C012"}, {"C012"})
    assert not valid("C012 is better than C10492.", {"alias": "C012"}, {"C012"})


def test_reasons_say_what_sets_a_creator_apart():
    r = explain(T.assign(base=[90000.0, 11000.0]), ["C001", "C002"], {}, None)
    assert r["C001"][0].startswith("Brings the most expected views in this plan; gives the most expected views for the money")
    assert "below their usual views" in r["C001"][0] and "most" not in r["C002"][0]
