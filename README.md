# Reply in 5 — Brand Inbox Agent

OVO Hack 48 · Track 1 "Reply in 5 minutes": sort brand emails and draft a useful reply for a creator.

Creators get dozens of brand emails a week: real paid deals, gifting, affiliate pitches, lowball offers,
off-brand products and phishing. This agent reads each email, sorts it, pulls out the deal terms, prices
the ask against the creator's rate card, recommends what to do, and drafts a reply in the creator's voice.

All data is synthetic. The creator ("Lia Moraes") and every brand and sender are made up; all domains use the
reserved `.example` TLD.

## What it does

For every email it returns:

| Field | Example |
|---|---|
| `category` | paid_partnership, gifting_only, affiliate_offer, media_kit_request, follow_up, low_budget, off_brand, scam_or_phishing |
| `priority` | high / medium / low |
| `budget_usd`, `deliverables`, `deadline` | 3900 · ["3 Reels", "2 TikToks", "3 Story sets"] · 2026-12-28 |
| `missing_info` | what the creator still needs before committing |
| `recommended_action` | accept, negotiate, ask_for_info, decline, ignore_and_flag |
| `quote`, `counter_offer` | rate-card breakdown and a smaller package that fits the budget |
| `draft_reply` | ready-to-send reply in the creator's tone (English or Portuguese) |

## How it works

```
email ──► 1. Understand ──► 2. Decide ──► 3. Draft
          LLM (JSON schema)      deterministic     LLM writes the reply
          or rules fallback      policy: rate      from a decision brief,
                                 card math,        or template fallback
                                 action, priority
```

1. **Understand** (`inbox_agent/llm.py`, `inbox_agent/openai_compat.py`, `inbox_agent/rules.py`): an LLM
   (Adaption AI chat API by default, or Claude, or any OpenAI-compatible API) reads the email and returns a
   validated schema (category, budget, deliverables, deadline, missing info, red flags). Without an API key,
   or if the call fails, a rule-based extractor returns the same shape.
2. **Decide** (`inbox_agent/policy.py`): plain Python prices the deliverables from `data/creator_profile.json`,
   builds a counter-offer and picks the action and priority. The model never does the money math, so a
   draft can't quote a price the creator doesn't charge.
3. **Draft** (`inbox_agent/reply.py`, `inbox_agent/llm.py`, `inbox_agent/openai_compat.py`): the LLM writes the reply from the decision brief
   (only the numbers in the brief are allowed). Template fallback otherwise. Scams get no reply.

## Run it

```bash
python app.py              # demo inbox at http://localhost:8000 (rules mode, no install needed)
python eval.py --show      # score against the expected labels
```

### With Adaption AI (event sponsor, default)

```bash
cp .env.example .env       # paste your ADAPTION_API_KEY (pt_live_...) from adaptionlabs.ai
python scripts/list_models.py   # optional: see the models your key can use (default glm-5.2)
python app.py
python eval.py --backend adaption --limit 10 --no-llm-draft   # quick check, progress per email
python eval.py --backend adaption --out eval_results_adaption.json   # full run
```

Calls `POST https://api.prod.adaptionlabs.ai/api/v1/chat/completions` (OpenAI-compatible, JSON mode,
`reasoning_effort=low` for speed). The terminal logs every call (`understand: ok (3.1s)` or `FAILED ...`), and the
UI shows a warning on any email where the LLM failed and the rules took over.
No extra packages needed: the backend uses the standard library. `.env` is git-ignored.

On start, `app.py` processes the whole inbox in the background (`--workers 2`) and saves the results to
`.cache/` (git-ignored), so the list fills in live and the next start is instant. Use `--fresh` to redo it.

### With another OpenAI-compatible API (Gemini, Groq, OpenRouter, Ollama...)

Fill `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL` in `.env` instead (examples inside `.env.example`).

### With Claude

```bash
pip install -r requirements.txt
# put ANTHROPIC_API_KEY in .env
python app.py
python eval.py --backend claude --out eval_results_claude.json
```

`--backend auto` (default) picks Adaption AI if `ADAPTION_API_KEY` is set (or another OpenAI-compatible API if
`LLM_*` is set), else Claude if `ANTHROPIC_API_KEY` is set, else rules. Any LLM error falls back to rules for that email. Python 3.10+.

## Dataset

- `data/raw/emails_adaption_v1.json`: 40 synthetic emails generated with Adaption AI (domains sanitized).
- `data/emails.json`: the eval set (50 emails) built by `python scripts/build_dataset.py`:
  label fixes so all labels follow one policy, plus 10 hand-written ambiguous cases (hybrid affiliate +
  flat fee, phishing dressed as a big-brand deal, "wellness" detox tea, Portuguese email with `US$ 1.700`,
  in-person appearance, heavy exclusivity, same-day deadline, ...).
- `data/LABELING.md`: the labeling policy and every change made to the raw labels.

## Evaluation

`eval.py` compares each field with the expected label (exact match for category, priority, action, budget,
deadline; normalized counts for deliverables; keyword recall for missing info) and runs reply checks
(greets the sender, signed by the creator, no price outside the rate card/offer, no reply to scams).

Results on the 50 emails:

| | Rules (offline) | Adaption AI `glm-5.2` |
|---|---|---|
| category / priority / action | 100% / 100% / 100% | 100% / 100% / 100% |
| budget / deadline / deliverables | 100% / 100% / 100% | 100% / 100% / 100% |
| missing-info recall | 65% | 74.5% |
| reply checks (greeting, sign-off, no invented prices, no reply to scams) | 100% | 100% |
| time for the whole inbox | < 1 s | 421 s (2 in parallel, ~8 s per email) |
| emails that fell back to rules | n/a | 1 of 50 (one 45 s timeout) |

A first run with 4 parallel calls hit rate limits and had 7 of 50 fallbacks (429s, empty or truncated responses).
The client now honors `Retry-After`, retries empty/invalid JSON once, and defaults to 2 parallel calls.

Honest caveat: the rules were written while looking at this dataset, so 100% here means the rules match the
labeling policy, not that they generalize. Unseen emails (try "Paste an email" in the UI) are where the
LLM backend earns its place.

## AI tools used (required disclosure)

| Tool | Role |
|---|---|
| **Adaption AI** (event sponsor) | Generated the 40 synthetic brand emails, creator persona and first-pass labels in `data/raw/`. At runtime, its chat API (`glm-5.2` by default) reads each email into a structured schema and writes the reply draft. |
| **Claude API** (optional alternative backend) | Same runtime role as the Adaption chat API when `ANTHROPIC_API_KEY` is set. Without any key, the app falls back to rules. |
| **Claude Code** (Anthropic) | Coding assistant during the hackathon: helped fix dataset labels, write the 10 ambiguous emails, and write the agent, eval script and demo UI. All code was written during the event; no code was reused from earlier projects. |

## Project layout

```
app.py                  demo server + API (stdlib)
eval.py                 evaluation script
static/index.html       inbox UI
inbox_agent/            agent: rules.py, llm.py (Claude), openai_compat.py, policy.py, reply.py, agent.py
data/                   creator profile, emails, labeling policy, raw Adaption export
scripts/build_dataset.py
```
