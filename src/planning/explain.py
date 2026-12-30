"""One-line reasons per bought creator. The LLM sees only aliases and validated facts; any reply
containing a number not in those facts is rejected and replaced by a template sentence."""
import re

from pydantic import BaseModel, ConfigDict

from src.llm.client import LLMError

TIMEOUT = 45  # seconds; asked for after the plan is shown, so a slow AI service never holds it up
NUM = re.compile(r"(?<![A-Za-z0-9])\d[\d,]*(?:\.\d+)?")


def indian(n) -> str:
    """12,34,567 style grouping: last three digits, then pairs."""
    s = str(int(round(float(n))))
    head, tail = s[:-3], s[-3:]
    pairs = []
    while len(head) > 2:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    return ",".join(([head] if head else []) + pairs + [tail])


def facts(r, trend_status: dict) -> dict:
    f = {"alias": r.alias, "expected_views": indian(r.point), "range_80pct": f"{indian(r.low)} to {indian(r.high)}",
         "expected_views_per_simulated_rupee": f"{r.point / r.price:.1f}", "usual_level_views": indian(r.base), "simulated_price_inr": indian(r.price),
         "audit": r.audit_status, "warnings": list(r.warnings),
         "topic_posts": {k[len("topic_support_"):]: int(getattr(r, k)) for k in r._fields if k.startswith("topic_support_")},
         "topic_trends": trend_status}
    return f


def numbers(text: str) -> set[str]:
    return {m.group().rstrip(",.").replace(",", "") for m in NUM.finditer(text)}


def allowed(f: dict) -> set[str]:
    return numbers(str(f)) | {"80"}


def template(f: dict) -> str:
    posts = ", ".join(f"{n} {k.replace('_', '/')}" for k, n in f["topic_posts"].items() if n)
    return (f"About {f['expected_views_per_simulated_rupee']} expected views per simulated rupee"
            + (f"; past posts on this campaign's topics: {posts}." if posts else "."))


def valid(reason: str, f: dict, aliases: set[str]) -> bool:
    mentioned = set(re.findall(r"\bC\d{3,}\b", reason))
    return bool(reason.strip()) and numbers(reason) <= allowed(f) and mentioned <= aliases


class Reason(BaseModel):
    model_config = ConfigDict(extra="forbid")
    alias: str
    reason: str


class Reasons(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reasons: list[Reason]


SYSTEM = """You explain a creator spending plan to a brand manager in plain words.
For each creator give ONE short sentence on why they were bought. Use only the facts given.
Copy any number exactly as it appears in the facts; never compute, round or invent a number.
Refer to creators only by alias. Say "simulated" for prices. Unusual metrics are "worth checking", never fraud."""


def explain(t, selected, trend_status, llm) -> dict:
    """{alias: (reason, source)} where source is 'llm' or 'template'."""
    rows = {r.alias: facts(r, trend_status) for r in t[t.alias.isin(selected)].itertuples()}
    out = {a: (template(f), "template") for a, f in rows.items()}
    if not rows or llm is None:
        return out
    try:
        got = llm.structured(SYSTEM, str(list(rows.values())), Reasons, timeout=TIMEOUT)
    except LLMError:
        return out
    for r in got.reasons:
        if r.alias in rows and valid(r.reason, rows[r.alias], set(rows)):
            out[r.alias] = (r.reason, "llm")
    return out


ASK = """You answer a brand manager's question about the creator spending plan below, in at most three short plain sentences.
Use only the facts given and copy numbers exactly as written; never compute, round or invent one. Creators are known only
by alias. Prices are simulated. Views are not unique reach and say nothing about sales. If the facts do not answer the
question, say so. Unusual metrics are "worth checking", never fraud."""


def answer(question: str, plan_facts: dict, llm) -> str:
    """A grounded reply, or a plain refusal when the AI brings in a number or creator the plan does not contain."""
    text = llm.text(ASK, f"FACTS\n{plan_facts}\n\nQUESTION\n{question}", timeout=TIMEOUT).strip()
    known = set(re.findall(r"\bC\d{3,}\b", str(plan_facts)))
    if numbers(text) <= allowed(plan_facts) and set(re.findall(r"\bC\d{3,}\b", text)) <= known:
        return text
    return "I could not answer that using only this plan's evidence. Try asking about one creator, the budget or the risks."
