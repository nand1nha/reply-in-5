"""OpenAI-compatible chat backend: Adaption AI (default preset), Gemini, Groq, OpenRouter, Ollama...

Configured by environment variables (or the git-ignored .env file):
  Adaption AI:  ADAPTION_API_KEY (pt_live_...), optional ADAPTION_MODEL (default glm-5.2)
                -> POST https://api.prod.adaptionlabs.ai/api/v1/chat/completions
  Any other:    LLM_BASE_URL, LLM_API_KEY, LLM_MODEL

Standard library only (urllib). Any failure returns None and the agent falls back to rules.
"""
from __future__ import annotations

import json
import os
import random
import re
import threading
import time
import urllib.error
import urllib.request

from .llm import CATEGORIES, draft_system, draft_user, understand_system

SCHEMA_HINT = """Return ONLY a JSON object with exactly these keys:
{
  "category": one of %s,
  "language": "en" | "pt" | "es" | "other",
  "budget_usd": integer total CASH offered in USD; null when no cash is offered (gifting, affiliate-only, media kit) or for scams. Never 0.
  "deliverables": [{"type": "reel"|"tiktok"|"story"|"youtube"|"other", "count": integer}],
  "deadline": "YYYY-MM-DD" or null,
  "missing_info": [short strings, max 4],
  "needs_clarification": [ "ambassadorship" | "multi-brand campaign" | "in-person appearance" ] or [],
  "heavy_terms": true if exclusivity or long/perpetual usage rights are demanded, else false,
  "red_flags": [short strings],
  "summary": "one sentence"
}""" % json.dumps(CATEGORIES)


ADAPTION_BASE = "https://api.prod.adaptionlabs.ai/api/v1"


def list_models(base: str, key: str) -> list[str]:
    req = urllib.request.Request(f"{base}/models", headers={"Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return [m["id"] for m in json.loads(r.read()).get("data", [])]


def _cfg():
    if os.environ.get("ADAPTION_API_KEY"):
        base = os.environ.get("ADAPTION_BASE_URL", "https://api.prod.adaptionlabs.ai").rstrip("/") + "/api/v1"
        key, model = os.environ["ADAPTION_API_KEY"], os.environ.get("ADAPTION_MODEL") or "glm-5.2"
        return (base, key, model) if model else None
    base = os.environ.get("LLM_BASE_URL", "").rstrip("/")
    key = os.environ.get("LLM_API_KEY", "")
    model = os.environ.get("LLM_MODEL", "")
    return (base, key, model) if base and key and model else None


def provider_name() -> str:
    cfg = _cfg()
    if not cfg:
        return ""
    return ("Adaption AI · " if os.environ.get("ADAPTION_API_KEY") else "LLM · ") + cfg[2]


def available() -> bool:
    return _cfg() is not None


_last = threading.local()


def last_error() -> str:
    return getattr(_last, "error", "")


def _chat(messages: list[dict], json_mode: bool, step: str) -> str | None:
    _last.error = ""
    cfg = _cfg()
    if cfg is None:
        return None
    base, key, model = cfg
    name = provider_name()
    body = {"model": model, "messages": messages, "temperature": 0.2,
            "max_tokens": int(os.environ.get("LLM_MAX_TOKENS", "4000"))}  # room for reasoning + answer
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if os.environ.get("ADAPTION_API_KEY"):
        # keep reasoning models (glm-5.2) fast enough for an interactive inbox
        body["reasoning_effort"] = os.environ.get("ADAPTION_REASONING_EFFORT", "low")
    timeout = float(os.environ.get("LLM_TIMEOUT", "45"))
    req = urllib.request.Request(
        f"{base}/chat/completions", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    t0 = time.time()
    empty_retries = 1
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read())
            content = (data.get("choices") or [{}])[0].get("message", {}).get("content")
            if not content:
                _last.error = "empty response"
                if empty_retries > 0:  # reasoning models sometimes return nothing: try once more
                    empty_retries -= 1
                    print(f"[{name}] {step}: empty response, retrying")
                    continue
                print(f"[{name}] {step}: empty response ({time.time() - t0:.1f}s)")
                return None
            print(f"[{name}] {step}: ok ({time.time() - t0:.1f}s)")
            return content
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:300].decode("utf-8", "replace")
            if exc.code in (429, 503) and attempt < 4:
                wait = _retry_after(exc, detail, attempt)
                print(f"[{name}] {step}: rate limited, retrying in {wait:.0f}s")
                time.sleep(wait)
                continue
            _last.error = f"HTTP {exc.code}: {detail}"
        except Exception as exc:  # timeout, DNS, connection reset...
            _last.error = f"{type(exc).__name__}: {exc}"
        break
    print(f"[{name}] {step}: FAILED after {time.time() - t0:.1f}s -> {_last.error}")
    return None


def _retry_after(exc: urllib.error.HTTPError, detail: str, attempt: int) -> float:
    """Honor Retry-After / 'retry after N seconds', else back off 5, 10, 20, 40s (+ jitter)."""
    hdr = exc.headers.get("Retry-After") if exc.headers else None
    if hdr and hdr.strip().isdigit():
        return min(float(hdr), 90) + random.uniform(0, 3)
    m = re.search(r"retry after (\d+) ?s", detail)
    if m:
        return min(float(m.group(1)), 90) + random.uniform(0, 3)
    return 5 * (2 ** attempt) + random.uniform(0, 2)


def _parse_json(text: str) -> dict | None:
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        return json.loads(m.group(0)) if m else None


def _clean(raw: dict) -> dict | None:
    """Validate and coerce the model output to the agent's schema."""
    if raw.get("category") not in CATEGORIES:
        return None
    def as_int(v):
        try:
            return int(round(float(str(v).replace(",", "")))) if v not in (None, "", "null") else None
        except ValueError:
            return None
    deliv = []
    for d in raw.get("deliverables") or []:
        if isinstance(d, dict) and d.get("type") in ("reel", "tiktok", "story", "youtube") and as_int(d.get("count")):
            deliv.append({"type": d["type"], "count": as_int(d["count"])})
    deadline = raw.get("deadline")
    if not (isinstance(deadline, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", deadline)):
        deadline = None
    lst = lambda k: [str(x) for x in (raw.get(k) or []) if x][:6]  # noqa: E731
    return {
        "category": raw["category"],
        "language": raw.get("language") if raw.get("language") in ("en", "pt", "es") else "en",
        "budget_usd": None if raw["category"] == "scam_or_phishing" else (as_int(raw.get("budget_usd")) or None),
        "deliverables": deliv,
        "deadline": deadline,
        "missing_info": lst("missing_info")[:4],
        "needs_clarification": lst("needs_clarification"),
        "heavy_terms": bool(raw.get("heavy_terms")),
        "red_flags": lst("red_flags"),
        "summary": str(raw.get("summary") or ""),
        "source": provider_name(),
    }


def understand(email: dict, profile: dict) -> dict | None:
    messages = [
        {"role": "system", "content": understand_system(profile) + "\n\n" + SCHEMA_HINT},
        {"role": "user", "content": (
            f"From: {email.get('from_name')} <{email.get('from_email')}>\n"
            f"Subject: {email.get('subject')}\nReceived: {email.get('received_at')}\n\n{email.get('body')}")},
    ]
    for attempt in range(2):  # one retry if the JSON comes back broken
        text = _chat(messages, json_mode=True, step="understand")
        if not text:
            return None
        try:
            raw = _parse_json(text)
        except json.JSONDecodeError:
            raw = None
        out = _clean(raw) if isinstance(raw, dict) else None
        if out is not None:
            return out
        _last.error = "model did not return valid JSON"
        print(f"[{provider_name()}] understand: invalid JSON{', retrying' if attempt == 0 else ''}")
    return None


def draft(email: dict, understanding: dict, decision: dict, profile: dict, template: str) -> str | None:
    if decision["recommended_action"] == "ignore_and_flag":
        return None
    text = _chat([
        {"role": "system", "content": draft_system(profile)},
        {"role": "user", "content": draft_user(email, understanding, decision, template)},
    ], json_mode=False, step="draft")
    return text.strip() if text and text.strip() else None
