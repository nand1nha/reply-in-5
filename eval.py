"""Score the agent against the expected labels in data/emails.json.

Usage:
  python eval.py                    # rules backend (offline, free)
  python eval.py --backend claude   # Claude backend (needs ANTHROPIC_API_KEY)
  python eval.py --backend adaption # Adaption AI chat API (ADAPTION_API_KEY in .env)
  python eval.py --backend openai   # other OpenAI-compatible API (LLM_BASE_URL, LLM_API_KEY, LLM_MODEL)
  python eval.py --ids email_029 email_047 --show
  python eval.py --backend adaption --limit 10 --workers 4 --no-llm-draft   # quick LLM run
"""
from __future__ import annotations

import argparse
import json
import re
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from inbox_agent import load_emails, load_profile, triage

TYPE_PATTERNS = [("story", r"stor"), ("reel", r"reel"), ("tiktok", r"tiktok"), ("youtube", r"youtube")]
STOP = {"the", "a", "an", "of", "and", "or", "to", "for", "details", "specific", "requirements", "process"}


def deliv_counts(items: list[str]) -> Counter:
    c: Counter = Counter()
    for it in items:
        m = re.match(r"\s*(\d+)\s+(.*)", it)
        if not m:
            continue
        for t, pat in TYPE_PATTERNS:
            if re.search(pat, m.group(2), re.I):
                c[t] += int(m.group(1))
                break
    return c


def words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", s.lower()) if w not in STOP and len(w) > 2}


def missing_recall(expected: list[str], predicted: list[str]) -> float | None:
    if not expected:
        return None
    pred = [words(p) for p in predicted]
    hit = sum(1 for e in expected if any(words(e) & p for p in pred))
    return hit / len(expected)


def reply_checks(email: dict, exp: dict, pred: dict) -> dict:
    r = pred["draft_reply"] or ""
    if exp["recommended_action"] == "ignore_and_flag":
        return {"no_reply_to_scam": r == ""}
    first = (email.get("from_name") or "").split()[0] if email.get("from_name") else ""
    checks = {
        "has_reply": bool(r.strip()),
        "greets_sender": bool(first) and first.lower() in r.lower()[:80] or "team" in (email.get("from_name") or "").lower(),
        "signed_lia": "lia" in r.lower()[-40:],
        "no_unknown_prices": True,
    }
    allowed = {int(x.replace(",", "").replace(".", "")) for x in re.findall(r"\d[\d,.]*\d|\d", json.dumps(pred["quote"]) + json.dumps(pred["counter_offer"]))}
    allowed |= {pred["budget_usd"] or 0}
    allowed |= set(load_profile()["rate_card"].values()) | {load_profile()["minimum_deal_usd"]}
    for amt in re.findall(r"\$\s?([\d][\d,.]*)", r):
        v = int(re.sub(r"[,.]", "", amt.rstrip(".,")))
        if v not in allowed:
            checks["no_unknown_prices"] = False
    return checks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", default="rules", choices=["rules", "adaption", "openai", "claude", "auto"])
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--show", action="store_true", help="print each mismatch")
    ap.add_argument("--out", default="eval_results.json")
    ap.add_argument("--limit", type=int, help="only the first N emails")
    ap.add_argument("--workers", type=int, default=2, help="emails processed in parallel (LLM backends)")
    ap.add_argument("--no-llm-draft", action="store_true", help="score labels only; template drafts (half the LLM calls)")
    args = ap.parse_args()

    profile = load_profile()
    emails = [e for e in load_emails() if not args.ids or e["id"] in args.ids]
    if args.limit:
        emails = emails[: args.limit]
    n = len(emails)
    print(f"Running {n} emails with backend={args.backend}, workers={args.workers}...", flush=True)
    done = [0]
    lock = threading.Lock()
    t_start = time.time()

    def run(e):
        pred = triage(e, profile, backend=args.backend, llm_draft=not args.no_llm_draft)
        with lock:
            done[0] += 1
            exp = e["expected"]
            mark = "ok " if (pred["category"], pred["recommended_action"]) == (exp["category"], exp["recommended_action"]) else "MISS"
            src = pred["sources"]["understanding"]
            warn = f"  ! {pred['warnings'][0][:80]}" if pred.get("warnings") else ""
            print(f"[{done[0]:>2}/{n}] {e['id']} {mark} {pred['recommended_action']:<15} {pred['latency_ms'] / 1000:5.1f}s via {src}{warn}", flush=True)
        return pred

    with ThreadPoolExecutor(max_workers=1 if args.backend == "rules" else max(1, args.workers)) as pool:
        preds = list(pool.map(run, emails))
    fields = ["category", "priority", "recommended_action", "budget_usd", "deadline", "deliverables"]
    score = defaultdict(list)
    reply_score = defaultdict(list)
    confusion = Counter()
    rows = []

    for e, pred in zip(emails, preds):
        exp = e["expected"]
        ok = {
            "category": pred["category"] == exp["category"],
            "priority": pred["priority"] == exp["priority"],
            "recommended_action": pred["recommended_action"] == exp["recommended_action"],
            "budget_usd": pred["budget_usd"] == exp["budget_usd"],
            "deadline": pred["deadline"] == exp["deadline"],
            "deliverables": deliv_counts(pred["deliverables"]) == deliv_counts(exp["deliverables"]),
        }
        for f in fields:
            score[f].append(ok[f])
        mr = missing_recall(exp["missing_info"], pred["missing_info"])
        if mr is not None:
            score["missing_info_recall"].append(mr)
        for k, v in reply_checks(e, exp, pred).items():
            reply_score[k].append(v)
        confusion[(exp["recommended_action"], pred["recommended_action"])] += 1
        bad = [f for f in fields if not ok[f]]
        rows.append({"id": e["id"], "mismatches": {f: {"expected": exp[f], "got": pred[f]} for f in bad}, "prediction": pred})
        if args.show and bad:
            print(f"\n{e['id']} ({e['brand']}):")
            for f in bad:
                print(f"  {f}: expected={exp[f]!r} got={pred[f]!r}")

    print(f"\n=== Eval: {n} emails, backend={args.backend}, {time.time() - t_start:.0f}s ===")
    fallbacks = sum(1 for p in preds if p.get("warnings"))
    if fallbacks:
        print(f"WARNING: {fallbacks}/{n} emails fell back to rules/template because an LLM call failed")
    for f in fields + ["missing_info_recall"]:
        vals = score[f]
        print(f"{f:22s} {100 * sum(vals) / max(len(vals), 1):5.1f}%")
    print("--- reply checks ---")
    for k, vals in reply_score.items():
        print(f"{k:22s} {100 * sum(vals) / len(vals):5.1f}%  (n={len(vals)})")
    exact = sum(1 for r in rows if not r["mismatches"])
    print(f"all fields correct     {exact}/{n}")
    print("--- action confusion (expected -> got) ---")
    for (a, b), c in sorted(confusion.items()):
        if a != b:
            print(f"  {a} -> {b}: {c}")
    Path(args.out).write_text(json.dumps(rows, indent=2, ensure_ascii=False))
    print(f"\nDetails written to {args.out}")


if __name__ == "__main__":
    main()
