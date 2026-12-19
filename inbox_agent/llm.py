"""Claude backend: reads the email (structured output) and writes the reply.

Only used when ANTHROPIC_API_KEY (or another Anthropic credential) is available.
Any failure returns None and the agent falls back to the rule-based path.
"""
from __future__ import annotations

import json
import os
from typing import List, Literal, Optional

try:
    from pydantic import BaseModel, Field
except ImportError:  # offline mode works without pydantic
    BaseModel = None

MODEL = os.environ.get("INBOX_AGENT_MODEL", "claude-opus-5-5")
CATEGORIES = ["paid_partnership", "gifting_only", "affiliate_offer", "media_kit_request",
              "follow_up", "low_budget", "off_brand", "scam_or_phishing"]

if BaseModel is not None:
    Category = Literal["paid_partnership", "gifting_only", "affiliate_offer", "media_kit_request",
                       "follow_up", "low_budget", "off_brand", "scam_or_phishing"]


    class Deliverable(BaseModel):
        type: Literal["reel", "tiktok", "story", "youtube", "other"]
        count: int
        label: str = Field(description="As written, e.g. '2 Reels'")


    class Understanding(BaseModel):
        category: Category
        language: Literal["en", "pt", "es", "other"]
        budget_usd: Optional[int] = Field(description="Total cash offered in USD. Null (never 0) when no cash is offered, or if the email is a scam.")
        deliverables: List[Deliverable]
        deadline: Optional[str] = Field(description="ISO date YYYY-MM-DD or null")
        missing_info: List[str] = Field(description="What the creator still needs to know before committing (max 4, short)")
        needs_clarification: List[str] = Field(description="Deal shapes the rate card can't price: ambassadorship, multi-brand, in-person appearance. Empty if none.")
        heavy_terms: bool = Field(description="True if the offer demands exclusivity or long/perpetual usage rights")
        red_flags: List[str]
        summary: str = Field(description="One sentence summary for the inbox list")


def _client():
    if BaseModel is None:
        return None
    try:
        import anthropic
    except ImportError:
        return None
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        return None
    return anthropic.Anthropic()


def available() -> bool:
    return _client() is not None


def understand_system(profile: dict) -> str:
    return (
        "You triage brand-partnership emails for a content creator.\n"
        f"Creator profile (JSON):\n{json.dumps(profile, ensure_ascii=False)}\n\n"
        "Category rules:\n"
        "- scam_or_phishing: asks to log in, verify an account, click to claim a prize, or impersonates a brand/platform.\n"
        "- off_brand: product in the creator's blocked categories, whatever the budget.\n"
        "- follow_up: the sender says they are following up / checking in on an earlier email.\n"
        "- media_kit_request: asks for media kit or rates, no concrete offer.\n"
        "- affiliate_offer: commission-based (may include a small flat fee).\n"
        "- gifting_only: free product, no cash.\n"
        "- low_budget: cash offer below the creator's minimum deal.\n"
        "- paid_partnership: any other cash offer.\n"
        "Story and Story set both map to type 'story'. Read amounts like 'US$ 1.700' as 1700."
    )


def understand(email: dict, profile: dict) -> "Optional[dict]":
    client = _client()
    if client is None:
        return None
    try:
        resp = client.messages.parse(
            model=MODEL,
            max_tokens=4000,
            output_config={"effort": "low"},
            system=understand_system(profile),
            messages=[{"role": "user", "content": (
                f"From: {email.get('from_name')} <{email.get('from_email')}>\n"
                f"Subject: {email.get('subject')}\nReceived: {email.get('received_at')}\n\n{email.get('body')}")}],
            output_format=Understanding,
        )
        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            return None
        out = resp.parsed_output.model_dump()
        out["deliverables"] = [{"type": d["type"], "count": d["count"]} for d in out["deliverables"] if d["type"] != "other"]
        out["source"] = "claude"
        return out
    except Exception as exc:  # network, auth, validation: fall back to rules
        print(f"[llm] understand failed: {type(exc).__name__}: {exc}")
        return None


def draft_system(profile: dict) -> str:
    return (
        f"You write email replies as the creator {profile['name']}. Tone: {json.dumps(profile['tone'])}.\n"
        "Follow the decision brief exactly. Use only the prices in the brief; never invent numbers, "
        "dates or promises. Reply in the brief's reply_language. Keep it under 160 words. "
        "Output only the email body, starting with the greeting."
    )


def draft_user(email: dict, understanding: dict, decision: dict, template: str) -> str:
    brief = {
        "action": decision["recommended_action"],
        "category": decision["category"],
        "reasons": decision["reasons"],
        "budget_usd": understanding.get("budget_usd"),
        "deadline": understanding.get("deadline"),
        "rate_breakdown": decision["quote"],
        "counter_offer": decision.get("counter_offer"),
        "questions_to_ask": decision["missing_info"],
        "reply_language": understanding.get("language", "en"),
    }
    return (
        f"Incoming email:\nFrom: {email.get('from_name')}\nSubject: {email.get('subject')}\n\n{email.get('body')}\n\n"
        f"Decision brief (JSON):\n{json.dumps(brief, ensure_ascii=False)}\n\n"
        f"A plain template draft you may improve on:\n{template}"
    )


def draft(email: dict, understanding: dict, decision: dict, profile: dict, template: str) -> Optional[str]:
    client = _client()
    if client is None or decision["recommended_action"] == "ignore_and_flag":
        return None
    try:
        resp = client.messages.create(
            model=MODEL,
            max_tokens=4000,
            output_config={"effort": "medium"},
            system=draft_system(profile),
            messages=[{"role": "user", "content": draft_user(email, understanding, decision, template)}],
        )
        if resp.stop_reason == "refusal":
            return None
        text = "".join(b.text for b in resp.content if b.type == "text").strip()
        return text or None
    except Exception as exc:
        print(f"[llm] draft failed: {type(exc).__name__}: {exc}")
        return None
