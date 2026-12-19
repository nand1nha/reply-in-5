"""Triage pipeline: understand -> decide -> draft."""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import llm, openai_compat, policy, reply, rules
from .rules import deliverable_label

DATA = Path(__file__).resolve().parent.parent / "data"


def load_profile() -> dict:
    return json.loads((DATA / "creator_profile.json").read_text())


def load_emails() -> list[dict]:
    return json.loads((DATA / "emails.json").read_text())


def pick_backend(backend: str = "auto"):
    """'auto' -> Adaption/OpenAI-compatible if ADAPTION_API_KEY or LLM_* is set, else Claude if
    ANTHROPIC_API_KEY, else rules."""
    if backend == "claude":
        return llm
    if backend in ("openai", "adaption"):
        return openai_compat
    if backend == "auto":
        if openai_compat.available():
            return openai_compat
        if llm.available():
            return llm
    return None


def backend_name(backend: str = "auto") -> str:
    m = pick_backend(backend)
    if m is llm:
        return f"Claude ({llm.MODEL})"
    if m is openai_compat:
        return openai_compat.provider_name() or "rules (offline)"
    return "rules (offline)"


def triage(email: dict, profile: dict | None = None, backend: str = "auto", llm_draft: bool = True) -> dict:
    """backend: 'auto', 'claude', 'openai' or 'rules'."""
    profile = profile or load_profile()
    t0 = time.time()
    engine = pick_backend(backend)
    use_llm = engine is not None

    warnings: list[str] = []
    u = engine.understand(email, profile) if use_llm else None
    if use_llm and u is None:
        err = openai_compat.last_error() if engine is openai_compat else ""
        warnings.append("LLM call failed, used rules instead" + (f" ({err})" if err else ""))
    if u is None:
        u = rules.understand(email, profile)
    d = policy.decide(u, profile)
    draft = reply.draft_template(email, u, d, profile)
    draft_source = "template"
    if use_llm and llm_draft:
        better = engine.draft(email, u, d, profile, draft)
        if not better and d["recommended_action"] != "ignore_and_flag":
            err = openai_compat.last_error() if engine is openai_compat else ""
            warnings.append("LLM draft failed, used template" + (f" ({err})" if err else ""))
        if better:
            draft, draft_source = better, "claude" if engine is llm else openai_compat.provider_name()

    return {
        "id": email.get("id"),
        "category": d["category"],
        "priority": d["priority"],
        "budget_usd": u.get("budget_usd"),
        "deliverables": [deliverable_label(x) for x in u.get("deliverables") or []],
        "deadline": u.get("deadline"),
        "missing_info": d["missing_info"],
        "recommended_action": d["recommended_action"],
        "reasons": d["reasons"],
        "red_flags": u.get("red_flags") or [],
        "quote": d["quote"],
        "counter_offer": d["counter_offer"],
        "language": u.get("language", "en"),
        "summary": u.get("summary") or "",
        "draft_reply": draft,
        "sources": {"understanding": u.get("source"), "draft": draft_source},
        "warnings": warnings,
        "latency_ms": int((time.time() - t0) * 1000),
    }
