"""Exact 0/1 knapsack over SIMULATED prices in Rs 5,000 units. One post per creator. Never exceeds budget;
unspent money is allowed. A budget change always re-solves; an old plan is never scaled."""
import numpy as np
import pandas as pd

from src.planning.explain import indian

UNIT = 5000


def knapsack(costs, values, cap) -> list[int]:
    """Indices maximising sum(values) with sum(costs) <= cap (integers). Exact dynamic programming."""
    best = np.zeros(cap + 1)
    keep = np.zeros((len(costs), cap + 1), bool)
    for i, (c, v) in enumerate(zip(costs, values)):
        if c > cap or not v > 0:
            continue
        cand = best[: cap + 1 - c] + v  # uses the previous row: each item at most once
        better = cand > best[c:]
        keep[i, c:] = better
        best[c:] = np.where(better, cand, best[c:])
    chosen, w = [], cap
    for i in range(len(costs) - 1, -1, -1):
        if keep[i, w]:
            chosen.append(i)
            w -= costs[i]
    return chosen[::-1]


def solve(t: pd.DataFrame, budget: int, value="value", force=(), eligible="eligible") -> list[str]:
    """Aliases bought. force: aliases that must be in (assumed eligible and affordable)."""
    cap = int(budget) // UNIT
    f = t[t.alias.isin(force)]
    cap -= int((f.price // UNIT).sum())
    if cap < 0:
        raise ValueError("forced creators exceed the budget")
    pool = t[t[eligible] & ~t.alias.isin(force)]
    idx = knapsack((pool.price // UNIT).astype(int).tolist(), pool[value].tolist(), cap)
    return list(f.alias) + pool.alias.iloc[idx].tolist()


def summary(t: pd.DataFrame, chosen, budget) -> dict:
    s = t[t.alias.isin(chosen)].sort_values("value", ascending=False)
    spend = float(s.price.sum())
    assert spend <= budget, "budget exceeded"
    return {"selected": s.alias.tolist(), "spend": spend, "unspent": float(budget - spend),
            "expected_views_total": float(s.point.sum()),
            "views_note": "sum of expected views per post; not unique reach"}


def runner_up(t: pd.DataFrame, budget: int, chosen, top=15, force=()):
    """Unselected creator whose forced inclusion costs the plan the least preference (checks the top 15 by value)."""
    base = t[t.alias.isin(chosen)].value.sum()
    rest = t[t.eligible & ~t.alias.isin(chosen) & (t.price <= budget)].nlargest(top, "value")
    loss = {a: base - t[t.alias.isin(solve(t, budget, force=[*force, a]))].value.sum()
            for a in rest.alias if t.loc[t.alias.isin([*force, a]), "price"].sum() <= budget}
    return min(loss, key=loss.get) if loss else None


def plan(t: pd.DataFrame, budget: int, force=()) -> dict:
    """Optimal plan (with any manager-forced creators) plus a log of which rule changed the result
    versus a counterfactual without it."""
    chosen = solve(t, budget, force=force)
    out = summary(t, chosen, budget)
    out["best_alternative"] = runner_up(t, budget, chosen, force=force)
    cf = {"review penalty": solve(t.assign(v=t.value_base * t.trend_mult), budget, "v", force=force),
          "trend tie-break": solve(t.assign(v=t.value_base * t.review_mult), budget, "v", force=force),
          "audit block": solve(t.assign(e=(t.intel_status == "ok") & t.price.notna()), budget, eligible="e", force=force)}
    out["rule_log"] = [{"rule": k, "without_it_adds": sorted(set(c) - set(chosen)),
                        "without_it_drops": sorted(set(chosen) - set(c))}
                       for k, c in cf.items() if set(c) != set(chosen)]
    return out


def substitute(t, budget, alias, exclude):
    """Closest eligible, affordable substitute by price (then higher value)."""
    p = t.loc[t.alias == alias, "price"].iloc[0]
    r = t[t.eligible & (t.price <= budget) & ~t.alias.isin(list(exclude) + [alias])]
    if r.empty:
        return None
    r = r.assign(gap=(r.price - p).abs() if p == p else 0).sort_values(["gap", "value"], ascending=[True, False])
    return r.alias.iloc[0]


def why_not(t: pd.DataFrame, budget: int, alias: str, current: list[str], force=()) -> dict:
    """Force a creator in, re-solve the rest, show what it displaces."""
    if alias not in set(t.alias):
        return {"alias": alias, "outcome": "not_possible", "substitute": None,
                "message": f"{alias} was not considered: too few past posts on this campaign's topics."}
    r = t[t.alias == alias].iloc[0]
    if alias in current:
        return {"alias": alias, "outcome": "already_selected", "message": f"{alias} is already in the plan."}
    reason = ("blocked by the campaign auditor: " + "; ".join(r.warnings)) if r.blocked else \
             "no forecast: fewer than 5 eligible posts" if r.intel_status != "ok" else \
             "price unknown: no subscriber count before the planning date" if r.price != r.price else \
             "it costs more than the whole budget" if r.price > budget else \
             "removed at your request" if not r.eligible else \
             "it does not fit beside the creators you asked to keep" \
             if t.loc[t.alias.isin([*force, alias]), "price"].sum() > budget else None
    if reason:
        return {"alias": alias, "outcome": "not_possible", "message": f"{alias} cannot be bought: {reason}.",
                "substitute": substitute(t, budget, alias, current)}
    new = solve(t, budget, force=[*force, alias])
    old, alt = t[t.alias.isin(current)], t[t.alias.isin(new)]
    return {"alias": alias, "outcome": "forced", "plan": summary(t, new, budget),
            "displaces": sorted(set(current) - set(new)), "adds": sorted(set(new) - set(current)),
            "preference_change": float(alt.value.sum() - old.value.sum()),
            "views_change": float(alt.point.sum() - old.point.sum())}


def blocker(t: pd.DataFrame, budget: int, force=()) -> str | None:
    """Why no plan is possible, with the binding limit and the nearest feasible choice; None when one is."""
    if t.empty:
        return "No creator has enough past posts on these topics. Try different topics."
    ok = t[t.eligible]
    if ok.empty:
        return f"All {len(t)} creators on these topics are ruled out by your exclusions or by missing data. Relax what to avoid."
    kept = t.loc[t.alias.isin(force), "price"].sum()
    if kept > budget:
        return f"The creators you asked to keep ({', '.join(force)}) cost Rs {indian(kept)} together, more than Rs {indian(budget)}. Remove one, or raise the budget."
    if ok.price.min() > budget:
        c = ok.sort_values(["price", "value"], ascending=[True, False]).iloc[0]
        return f"Rs {indian(budget)} buys no creator. The cheapest suitable one is {c.alias} at a simulated Rs {indian(c.price)}."
    return None


def what_would_change(t: pd.DataFrame, budget: int, current: list[str], force=(), max_steps=40) -> list[dict]:
    """Concrete triggers: the smallest budget rise that changes the plan, and the plan if every creator hit only its low end."""
    out = []
    for k in range(1, max_steps + 1):
        alt = solve(t, budget + k * UNIT, force=force)
        if set(alt) != set(current):
            out.append({"trigger": "budget_increase", "amount": k * UNIT,
                        "adds": sorted(set(alt) - set(current)), "drops": sorted(set(current) - set(alt))})
            break
    low = solve(t.assign(v=t.low * t.review_mult * t.trend_mult), budget, "v", force=force)
    out.append({"trigger": "every_creator_at_low_end", "changes": set(low) != set(current),
                "adds": sorted(set(low) - set(current)), "drops": sorted(set(current) - set(low))})
    return out
