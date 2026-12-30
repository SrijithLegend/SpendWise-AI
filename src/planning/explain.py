"""One-line reasons per bought creator. The LLM sees only aliases and validated facts; any reply
containing a number not in those facts is rejected and replaced by a template sentence."""
import re

from pydantic import BaseModel, ConfigDict

from src.llm.client import LLMError

TIMEOUT = 45  # seconds; asked for after the plan is shown, so a slow AI service never holds it up
UNKNOWABLE = re.compile(r"engag|audience|viewers|follower|loyal|fraud|fake|sales|influen", re.I)  # nothing in the data supports these
WORDED = re.compile(r"\b(two|twice|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|twenty|thirty|forty|fifty|sixty|seventy|"
                    r"eighty|ninety|hundred|thousand|lakhs?)\b", re.I)  # spelled out, a number would slip past the check on digits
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


NAMES = {"college_student": "student-life", "budget": "affordable-product"}


def standouts(s) -> dict:
    """What sets each bought creator apart inside this plan, in words worked out here, not by the AI."""
    out = {a: [] for a in s.alias}
    if len(s) > 1:
        rate = s.point / s.price
        out[s.alias[s.point.idxmax()]].append("brings the most expected views in this plan")
        out[s.alias[rate.idxmax()]].append("gives the most expected views for the money in this plan")
        for k in [c for c in s.columns if c.startswith("topic_support_")]:
            if s[k].max() > 0:
                name = k[len("topic_support_"):]
                out[s.alias[s[k].idxmax()]].append(f"has the most {NAMES.get(name, name)} posts in this plan")
    for r in s.itertuples():
        if (v := versus(r.point, r.base)) != "close to their usual views":
            out[r.alias].append(f"next post is forecast {v}")
    return out


def versus(expected, usual) -> str:
    """Compared here, because the check on AI wording covers numbers but cannot catch a wrong "above" or "below"."""
    x = (expected + 1) / (usual + 1)
    return "above their usual views" if x >= 1.1 else "below their usual views" if x <= 0.9 else "close to their usual views"


def facts(r, stands_out=()) -> dict:
    """Only what a reason may use. Views, range, price and warnings already sit beside it on the page."""
    return {"alias": r.alias, "stands_out": list(stands_out), "expected_views_per_simulated_rupee": f"{r.point / r.price:.1f}",
            "past_posts_on_topic": {NAMES.get(k[len("topic_support_"):], k[len("topic_support_"):]): int(getattr(r, k))
                                    for k in r._fields if k.startswith("topic_support_") and getattr(r, k)}}


def numbers(text: str) -> set[str]:
    return {m.group().rstrip(",.").replace(",", "") for m in NUM.finditer(text)}


def allowed(f: dict) -> set[str]:
    return numbers(str(f)) | {"80"}


def template(f: dict) -> str:
    posts = [f"{n} {k}" for k, n in f["past_posts_on_topic"].items()]
    lead = "; ".join(f["stands_out"])
    return ((lead[0].upper() + lead[1:] + ". " if lead else "")
            + f"About {f['expected_views_per_simulated_rupee']} expected views per simulated rupee"
            + (f", with {' and '.join(filter(None, [', '.join(posts[:-1]), posts[-1]]))} posts behind them." if posts else "."))


def valid(reason: str, f: dict, aliases: set[str]) -> bool:
    mentioned = set(re.findall(r"\bC\d{3,}\b", reason))
    return bool(reason.strip()) and numbers(reason) <= allowed(f) and mentioned <= aliases and not UNKNOWABLE.search(reason) and not WORDED.search(reason) \
        and all(f"{w} their usual" in str(f) for w in ("above", "below") if re.search(rf"\b{w}\b", reason, re.I))


class Reason(BaseModel):
    model_config = ConfigDict(extra="forbid")
    alias: str
    reason: str


class Reasons(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reasons: list[Reason]


SYSTEM = """You explain a creator spending plan to a brand manager in plain words.
For each creator write ONE complete, natural sentence of 12 to 30 words, with a subject and a verb, on why they earned a
place in this plan. Mention everything in stands_out, including anything unflattering, then add their past posts on the
campaign's topics or their expected views per simulated rupee. Sound like a colleague talking, not a list of facts. Never
write the alias. Write every number as digits. If stands_out is empty, just use the posts and the views per rupee. Vary
how the sentences start. Two examples of the style, with made-up numbers:
"Nobody else here has posted more about skincare (64 posts), though their next post is forecast below their usual views."
"With 9 skincare and 14 student-life posts, they know the subject and bring 1.8 expected views per simulated rupee."
Use only the facts given, and add no praise or judgement they do not contain. Nothing is known about the audience,
engagement or quality.
Copy any number exactly as it appears in the facts; never compute, round or invent a number.
Say "simulated" for prices."""


def explain(t, selected, llm) -> dict:
    """{alias: (reason, source)} where source is 'llm' or 'template'."""
    s = t[t.alias.isin(selected)]
    stands = standouts(s)
    rows = {r.alias: facts(r, stands[r.alias]) for r in s.itertuples()}
    out = {a: (template(f), "template") for a, f in rows.items()}
    if not rows or llm is None:
        return out
    try:
        got = llm.structured(SYSTEM, str(list(rows.values())), Reasons, timeout=TIMEOUT)
    except LLMError:
        return out
    for r in got.reasons:
        if r.alias in rows and valid(r.reason, rows[r.alias], set(rows)):
            text = re.sub(rf"^{r.alias}['’]s ", "Their ", r.reason.strip()).removeprefix(r.alias + " ")  # the page shows the alias beside it
            out[r.alias] = (text[:1].upper() + text[1:], "llm")
    return out


ASK = """You answer a brand manager's question about the creator spending plan below, in at most three short plain sentences.
Use only the facts given and copy numbers exactly as written; never compute a difference, round or invent one. For how a forecast
compares with a creator's usual views, use next_post_forecast. Creators are known only by alias. Prices are simulated. Views are not unique reach and say nothing about sales. If the facts do not answer the
question, say so. Write numbers as digits, in plain text without markdown. Unusual metrics are "worth checking", never fraud."""


def answer(question: str, plan_facts: dict, llm) -> str:
    """A grounded reply, or a plain refusal when the AI brings in a number or creator the plan does not contain."""
    ask = f"FACTS\n{plan_facts}\n\nQUESTION\n{question}"
    known = set(re.findall(r"\bC\d{3,}\b", str(plan_facts)))
    for _ in range(2):
        text = llm.text(ASK, ask, timeout=TIMEOUT).strip()
        extra = sorted(set(m.group() for m in WORDED.finditer(text)) - {"two"}) + sorted(numbers(text) - allowed(plan_facts)) + sorted(set(re.findall(r"\bC\d{3,}\b", text)) - known)
        if not extra:
            return text
        ask += f"\n\nYour last answer used {', '.join(extra)}, which the facts do not contain. Answer again without them."
    return "I could not answer that using only this plan's evidence. Try asking about one creator, the budget or the risks."
