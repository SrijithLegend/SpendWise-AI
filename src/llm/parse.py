"""Brief and revision parsing. The LLM only extracts text spans and picks labels;
every amount is validated in Python and must appear verbatim in what the manager typed."""
import re
from typing import Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict

from src.data.features import TOPICS, topic_flags

Topic = Literal["skincare", "sunscreen", "college_student", "budget"]
Intent = Literal["change_budget", "why_not", "exclude", "include", "change_brief", "approve", "undo",
                 "risks", "question", "unclear"]
UNITS = {"lakh": 10**5, "lakhs": 10**5, "lac": 10**5, "lacs": 10**5, "l": 10**5,
         "crore": 10**7, "crores": 10**7, "cr": 10**7, "k": 10**3, "thousand": 10**3}
FOREIGN_SUM = re.compile(r"[$€£]\s*\d|\d\s*(?:usd|dollars?|eur|euros?|gbp|pounds?)\b", re.I)
MONEY = re.compile(r"rs\.?\s*\d|₹\s*\d|inr|\d\s*(?:lakhs?|lacs?|crores?|cr|l|k|thousand|rupees?)\b|\d{4,}|\d,\d", re.I)
FOREIGN = re.compile(r"\$|€|£|\b(usd|dollars?|eur|euros?|gbp|pounds?)\b", re.I)
AMOUNT = re.compile(r"(-|minus\s*)?(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|cr|thousand|k|l)?(?![a-z])", re.I)


class AmountError(ValueError):
    pass


def parse_amount(text: str) -> int:
    """'10 lakh', '6L', 'Rs 10,00,000', '1.5 crore' -> rupees. Raises AmountError with a reason."""
    if not text or not text.strip():
        raise AmountError("no budget given")
    if FOREIGN.search(text):
        raise AmountError("budgets must be in rupees")
    found = [m for m in AMOUNT.finditer(text) if m.group(2).strip(",")]
    if not found:
        raise AmountError("no amount found")
    values = set()
    for m in found:
        if m.group(1):
            raise AmountError("budget cannot be negative")
        v = float(m.group(2).replace(",", "")) * UNITS.get((m.group(3) or "").lower(), 1)
        values.add(round(v))
    if len(values) > 1:
        raise AmountError("more than one amount given")
    v = values.pop()
    if v <= 0:
        raise AmountError("budget must be more than zero")
    return v


class BriefDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product: str | None
    audience: str | None
    objective: str | None
    budget_text: str | None
    exclusions: list[str]
    timing: str | None
    topics: list[Topic]
    inferred_fields: list[str]


class Brief(BaseModel):
    product: str | None = None
    audience: str | None = None
    objective: str | None = None
    budget_inr: int | None = None
    exclusions: list[str] = []
    timing: str | None = None
    topics: list[str] = []
    inferred_fields: list[str] = []
    question: str | None = None  # set when the plan cannot be made without an answer


class RevisionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: Intent
    alias: str | None
    budget_text: str | None
    brief_change: str | None


BRIEF_SYSTEM = """You read a brand manager's campaign brief for paid YouTube creator posts (beauty and style).
Extract fields. Rules:
- budget_text: copy the budget phrase exactly as written (e.g. "Rs 10 lakh", "6L"). Never convert or compute it. null if absent.
- topics: pick the creator content topics that fit the campaign from: skincare, sunscreen, college_student, budget (budget = affordable/cheap products).
- exclusions: words for content or brands the manager says to avoid, as short keywords.
- inferred_fields: names of fields you guessed rather than read directly.
Do not invent facts or numbers."""

REVISION_SYSTEM = """You classify a brand manager's follow-up about a creator spending plan into one intent:
change_budget (new total budget), why_not (asks why a creator alias like C012 is not chosen),
exclude (remove a creator), include (add a creator), change_brief (changes product, audience, topics or exclusions),
approve (accepts the plan), undo (go back to the previous plan or an earlier version),
risks (asks in general what could go wrong with the plan, how sure we are, or how the forecast was tested),
question (any other question, including one about a particular creator, about sales, or about how the plan was made), unclear (anything else, or a message asking for more than one change at once).
alias: the creator alias exactly as written (like C012), else null.
budget_text: the new budget phrase exactly as written, else null. Never convert or compute numbers.
brief_change: for change_brief, the manager's new instruction in their words, else null."""


def _verbatim(span: str | None, text: str) -> str | None:
    """Keep an LLM-quoted span only if the manager actually typed it."""
    return span if span and span.strip().lower() in text.lower() else None


def parse_brief(text: str, llm) -> Brief:
    d = llm.structured(BRIEF_SYSTEM, text, BriefDraft)
    b = Brief(**d.model_dump(exclude={"budget_text"}))
    topics = set(d.topics) | {k for k in TOPICS if topic_flags(pd.Series([text]))[f"topic_{k}"].iat[0]}
    b.topics = [k for k in TOPICS if k in topics]
    b.inferred_fields = [f for f in b.inferred_fields  # what the manager typed is not a guess
                         if not (isinstance(v := getattr(b, f, None), str) and v.lower() in text.lower())]
    if not b.objective:
        b.objective = "awareness"  # the data holds views only, so this is the one goal it can serve
        b.inferred_fields = [*b.inferred_fields, "objective"]
    lines = [x for x in text.splitlines() if x.strip()]
    answered = len(lines) > 1 and MONEY.search(lines[-1]) or None  # a later line corrects an earlier amount
    span = lines[-1] if answered else _verbatim(d.budget_text, text)
    try:
        if not answered and FOREIGN_SUM.search(text):
            raise AmountError("the brief mentions another currency; budgets must be in rupees")
        b.budget_inr = parse_amount(span or "")
    except AmountError as e:
        b.question = f"What is the total budget in rupees? ({e})"
    if not b.topics and not b.question:
        b.question = "Which kind of creator content fits this campaign: skincare, sunscreen, college/student or budget products?"
    return b


ALIAS = r"(?P<alias>c\d+)"
QUICK = [("why_not", rf"why (?:not|did ?n[o']?t you (?:pick|choose|buy)|is ?n[o']?t) {ALIAS}(?: in(?: the plan)?| chosen| picked)?"),
         ("undo", r"undo(?: that| it| this)?|go back(?: to (?:the )?(?:previous|last) (?:plan|version)| to version \d+)?"),
         ("risks", r"what (?:could|can|might) (?:make (?:this|it|the plan) (?:go )?wrong|go wrong)"), ("exclude", rf"(?:remove|drop|exclude) {ALIAS}"),
         ("include", rf"(?:include|add) {ALIAS}"), ("approve", r"approve(?: it| the plan| this plan)?"),
         ("change_budget", r"(?:cut|reduce|increase|raise|change|set) (?:it|the budget|budget) to "
                           r"(?P<budget>(?:rs\.? ?|₹ ?)?\d[\d,.]* ?(?:lakhs?|lacs?|crores?|cr|thousand|k|l)?)")]


def quick_revision(text: str) -> RevisionDraft | None:
    """Plain commands ("Why not C012?", "Cut it to 6 lakh") need no AI call. Anything else returns None."""
    t = re.sub(r"\s+", " ", text).strip(" .!?")
    for intent, pattern in QUICK:
        if m := re.fullmatch(pattern, t, re.I):
            g = m.groupdict()
            return RevisionDraft(intent=intent, alias=g.get("alias"), budget_text=g.get("budget"), brief_change=None)
    return None


def parse_revision(text: str, llm, known_aliases) -> dict:
    d = quick_revision(text) or llm.structured(REVISION_SYSTEM, text, RevisionDraft)
    out = {"intent": d.intent}
    if d.intent in ("why_not", "exclude", "include"):
        m = re.fullmatch(r"[cC](\d+)", (d.alias or "").strip())
        alias = f"C{int(m.group(1)):03d}" if m else None
        if not alias or alias not in set(known_aliases) or not _verbatim(d.alias, text):
            return {"intent": "unclear", "message": "Which creator? Type them exactly as shown in the plan."}
        out["alias"] = alias
    if d.intent == "undo":
        m = re.search(r"\bversion (\d+)", text, re.I)
        out["version"] = int(m.group(1)) if m else None
    if d.intent == "change_budget":
        try:
            out["budget_inr"] = parse_amount(_verbatim(d.budget_text, text) or "")
        except AmountError as e:
            return {"intent": "unclear", "message": f"I could not read the new budget: {e}."}
    if d.intent == "change_brief":
        out["brief_change"] = d.brief_change or text
    if d.intent == "unclear":
        out["message"] = "Ask for one change at a time. I can change the budget, explain why a creator was not chosen, add or remove a creator, change the brief, go back, or say what could go wrong."
    return out
