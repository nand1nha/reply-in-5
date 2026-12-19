"""Deterministic business rules: price the ask, choose the action and priority.

The LLM reads the email; this module does the money math. Prices never come
from the model, so a draft can't quote a rate the creator doesn't have.
"""
from __future__ import annotations

from .rules import deliverable_label

DEFAULT_MISSING = {
    "paid_partnership": ["Brand guidelines", "Content approval process"],
    "follow_up": ["Brand guidelines", "Content approval process"],
    "affiliate_offer": ["Average product price", "Expected conversion rates", "Marketing materials provided"],
    "gifting_only": ["No paid component mentioned"],
    "media_kit_request": [],
    "low_budget": [],
    "off_brand": [],
    "scam_or_phishing": [],
}


def price(deliverables: list[dict], profile: dict) -> dict:
    lines, total, unpriced = [], 0, []
    for d in deliverables:
        unit = profile["rate_card"].get(d["type"])
        if unit is None:
            unpriced.append(deliverable_label(d))
            continue
        amount = unit * d["count"]
        total += amount
        lines.append({"label": deliverable_label(d), "amount": amount})
    return {"lines": lines, "total": total, "unpriced": unpriced}


def counter_package(deliverables: list[dict], budget: int, profile: dict) -> dict | None:
    """A smaller mix of the same deliverables that fits the budget."""
    rates = profile["rate_card"]
    ask = {d["type"]: d["count"] for d in deliverables if d["type"] in rates}
    full = sum(rates[t] * c for t, c in ask.items())
    if not ask or budget >= full:
        return None
    ratio = budget / full
    pkg = {t: int(c * ratio) for t, c in ask.items()}  # scale every line down
    spent = sum(rates[t] * c for t, c in pkg.items())
    # top up with the most valuable pieces that still fit
    for t in sorted(ask, key=lambda t: rates[t], reverse=True):
        while pkg[t] < ask[t] and spent + rates[t] <= budget:
            pkg[t] += 1
            spent += rates[t]
    items = [{"type": t, "count": c} for t, c in pkg.items() if c]
    if not items or spent < profile["minimum_deal_usd"]:
        return None
    return {"items": [deliverable_label(i) for i in items], "total": spent}


def decide(u: dict, profile: dict) -> dict:
    cat = u["category"]
    budget = u.get("budget_usd")
    quote = price(u.get("deliverables") or [], profile)
    reasons: list[str] = []
    counter = None

    if cat == "scam_or_phishing":
        action, reasons = "ignore_and_flag", ["Phishing signals: do not click links or reply"]
    elif cat == "off_brand":
        action, reasons = "decline", ["Product is in a blocked category"]
    elif cat == "low_budget" or (budget and budget < profile["minimum_deal_usd"] and cat not in ("affiliate_offer", "gifting_only", "media_kit_request")):
        cat = "low_budget"
        action, reasons = "decline", [f"Budget {'$' + format(budget, ',') if budget else 'offered'} is below the ${profile['minimum_deal_usd']:,} minimum deal"]
    elif cat == "media_kit_request":
        action, reasons = "accept", ["Send media kit and rates"]
    elif cat == "gifting_only":
        action, reasons = "ask_for_info", ["Gifting only: offer a paid collaboration instead"]
    elif cat == "affiliate_offer":
        if budget is not None and quote["total"] and budget < quote["total"]:
            action, reasons = "negotiate", [f"Flat fee ${budget:,} is below the ${quote['total']:,} rate; commission can sit on top"]
        else:
            action, reasons = "ask_for_info", ["Need product price, commission terms and materials"]
    elif budget is None:
        action, reasons = "ask_for_info", ["No budget stated"]
    elif u.get("needs_clarification"):
        action, reasons = "ask_for_info", ["Needs clarification: " + ", ".join(u["needs_clarification"])]
    elif u.get("heavy_terms"):
        action, reasons = "negotiate", ["Exclusivity / usage-rights terms must be priced separately"]
    elif quote["total"] and budget < quote["total"]:
        action = "negotiate"
        reasons = [f"Budget ${budget:,} is below the ${quote['total']:,} rate-card total"]
        counter = counter_package(u["deliverables"], budget, profile)
    else:
        action, reasons = "accept", [f"Budget ${budget:,} covers the ${quote['total']:,} rate-card total"]

    # priority
    if cat in ("scam_or_phishing", "off_brand"):
        priority = "high"
    elif cat in ("gifting_only", "low_budget"):
        priority = "low"
    elif cat == "follow_up":
        priority = "high" if budget else "medium"
    elif cat == "paid_partnership" and budget is not None and budget >= profile["high_priority_budget_usd"]:
        priority = "high"
    else:
        priority = "medium"

    # policy checklist first (what this creator always needs), then what the model spotted
    missing = list(DEFAULT_MISSING.get(cat, []))
    if cat in ("paid_partnership", "follow_up") and not u.get("deadline") and action != "decline":
        missing.insert(0, "Deadline / timeline")
    if cat == "follow_up" and budget is None:
        missing = ["Budget", "Deliverables", "Paid vs. gifting"]
    if action not in ("decline", "ignore_and_flag"):
        seen = {m.lower() for m in missing}
        for m in u.get("missing_info") or []:
            if m.lower() not in seen and len(missing) < 5:
                missing.append(m)
                seen.add(m.lower())

    return {
        "category": cat,
        "priority": priority,
        "recommended_action": action,
        "reasons": reasons,
        "quote": quote,
        "counter_offer": counter,
        "missing_info": missing,
    }
