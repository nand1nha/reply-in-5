"""Rule-based understanding of a brand email (no API key needed).

Used as the offline backend and as the fallback when the LLM call fails.
Returns the same shape as the LLM understanding step.
"""
from __future__ import annotations

import re

PT_MONTHS = {
    "janeiro": 1, "fevereiro": 2, "março": 3, "marco": 3, "abril": 4, "maio": 5, "junho": 6,
    "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12,
}
EN_MONTHS = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"])}

SCAM_PATTERNS = [
    r"verify your (identity|account)", r"claim (your|a) (prize|free)", r"you'?ve been selected",
    r"log ?in with your instagram", r"account (suspension|restriction)", r"dear (winner|paypal user)",
    r"click (here|the link)", r"/login", r"-login",
]
OFF_BRAND = {
    "crypto": r"\bcrypto|blockchain|\btrading platform",
    "gambling": r"\bbetting|\bcasino|\bbet\b",
    "alcohol": r"\bwine\b|\bvineyard|\bbeer\b|\bvodka|\bwhisk(e)?y",
    "tobacco/vape": r"\bvape|\bvaping|\btobacco|\bcigar",
    "diet products": r"detox tea|fat burn|diet pill|burn fat|weight[- ]loss (tea|pill)",
}
FOLLOW_UP = r"follow(ing)? ?up|checking in|haven'?t heard back|didn'?t hear back|from last week"
MEDIA_KIT = r"media kit|your rates|send (over )?your rates"
AFFILIATE = r"commission|affiliate|referral link"
GIFTING = r"\bfree\b|send you|sample|try (it|them) out|ship one|gift"
CLARIFY = {
    "ambassadorship": r"ambassador",
    "multi-brand campaign": r"multi-brand|multiple (fitness )?brands",
    "in-person appearance": r"in-person|appearance|grand opening",
}
HEAVY_TERMS = r"exclusivity|perpetual|usage rights for paid"

DELIV_TYPES = [
    ("reel", r"reels?"),
    ("tiktok", r"tiktoks?(?:\s+videos?)?"),
    ("story", r"(?:instagram\s+)?stor(?:y|ies)(?:\s+sets?)?|sequ[êe]ncias?\s+de\s+stories"),
    ("youtube", r"youtube\s+videos?"),
]
NUM_WORDS = {"a": 1, "an": 1, "one": 1, "a single": 1, "um": 1, "uma": 1, "two": 2, "three": 3, "dois": 2, "duas": 2}
LABEL = {"reel": ("Reel", "Reels"), "tiktok": ("TikTok", "TikToks"), "story": ("Story set", "Story sets"),
         "youtube": ("YouTube video", "YouTube videos")}


def detect_language(text: str) -> str:
    pt_hits = len(re.findall(r"\b(você|voce|obrigad|tudo bem|somos|queremos|orçamento|prazo|topa)\b", text.lower()))
    return "pt" if pt_hits >= 2 else "en"


def _money(raw: str, lang: str) -> int:
    raw = raw.strip()
    if lang == "pt" or re.fullmatch(r"\d{1,3}(\.\d{3})+", raw):
        raw = raw.replace(".", "").replace(",", ".")
    else:
        raw = raw.replace(",", "")
    return int(round(float(raw)))


def extract_budget(text: str, lang: str) -> int | None:
    # "$1,200/month ($3,600 total)" -> the total wins
    m = re.search(r"(?:US)?\$\s?([\d.,]+)\s*total", text, re.I)
    if m:
        return _money(m.group(1), lang)
    amounts = []
    for m in re.finditer(r"(?:US)?\$\s?(\d[\d.,]*\d|\d)", text):
        tail = text[m.end():m.end() + 12].lower()
        if "/month" in tail or "per month" in tail:
            continue
        amounts.append(_money(m.group(1), lang))
    return max(amounts) if amounts else None


def extract_deliverables(text: str) -> list[dict]:
    found: dict[str, int] = {}
    num = r"(\d+|a single|a|an|one|two|three|um|uma|dois|duas)"
    for kind, pat in DELIV_TYPES:
        for m in re.finditer(num + r"\s+(?:" + pat + r")\b(\s*per month\s*\((\d+) total\))?", text, re.I):
            n_raw = m.group(1).lower()
            n = int(m.group(3)) if m.group(3) else (int(n_raw) if n_raw.isdigit() else NUM_WORDS.get(n_raw, 1))
            found[kind] = found.get(kind, 0) + n
    return [{"type": k, "count": v} for k, v in found.items()]


def deliverable_label(d: dict) -> str:
    one, many = LABEL.get(d["type"], (d["type"], d["type"] + "s"))
    return f"{d['count']} {one if d['count'] == 1 else many}"


def extract_deadline(text: str) -> str | None:
    m = re.search(r"(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d{1,2}),?\s+(\d{4})", text, re.I)
    if m:
        return f"{int(m.group(3)):04d}-{EN_MONTHS[m.group(1).lower()]:02d}-{int(m.group(2)):02d}"
    m = re.search(r"(\d{1,2})\s+de\s+(" + "|".join(PT_MONTHS) + r")\s+de\s+(\d{4})", text, re.I)
    if m:
        return f"{int(m.group(3)):04d}-{PT_MONTHS[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"
    return None


def understand(email: dict, profile: dict) -> dict:
    text = f"{email.get('subject', '')}\n{email.get('body', '')}"
    low = text.lower()
    lang = detect_language(text)
    budget = extract_budget(text, lang)
    deliverables = extract_deliverables(email.get("body", ""))
    red_flags, clarify = [], []

    off_brand = [name for name, pat in OFF_BRAND.items() if re.search(pat, low)]
    if any(re.search(p, low) for p in SCAM_PATTERNS):
        category = "scam_or_phishing"
        red_flags.append("Asks you to click a login/verification link or claim a prize")
        budget, deliverables = None, []
    elif off_brand:
        category = "off_brand"
        red_flags.append("Blocked category: " + ", ".join(off_brand))
    elif re.search(FOLLOW_UP, low):
        category = "follow_up"
    elif re.search(MEDIA_KIT, low) and budget is None:
        category = "media_kit_request"
    elif re.search(AFFILIATE, low):
        category = "affiliate_offer"
    elif budget is None and re.search(GIFTING, low):
        category = "gifting_only"
    elif budget is not None and budget < profile["minimum_deal_usd"]:
        category = "low_budget"
    else:
        category = "paid_partnership"

    for name, pat in CLARIFY.items():
        if re.search(pat, low):
            clarify.append(name)
    heavy_terms = bool(re.search(HEAVY_TERMS, low))

    return {
        "category": category,
        "language": lang,
        "budget_usd": budget,
        "deliverables": deliverables,
        "deadline": extract_deadline(text),
        "missing_info": [],  # filled by the policy layer
        "needs_clarification": clarify,
        "heavy_terms": heavy_terms,
        "red_flags": red_flags,
        "summary": "",
        "source": "rules",
    }
