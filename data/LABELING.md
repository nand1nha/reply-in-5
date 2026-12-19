# Labeling policy

Every expected label in `data/emails.json` follows these rules, using the creator profile in
`data/creator_profile.json` (Reel $1,200 · TikTok $900 · Story/Story set $400 · minimum deal $500).

## Category (first match wins)
1. `scam_or_phishing`: asks to log in, verify an account, or claim a prize; impersonation.
2. `off_brand`: product in a blocked category (crypto, betting, alcohol, vaping, detox/diet products), whatever the budget.
3. `follow_up`: sender says they are following up on an earlier email.
4. `media_kit_request`: asks for media kit/rates without a concrete offer.
5. `affiliate_offer`: commission-based (may include a flat fee).
6. `gifting_only`: free product, no cash.
7. `low_budget`: cash offer below the $500 minimum deal.
8. `paid_partnership`: any other cash offer.

## Recommended action
| Situation | Action |
|---|---|
| Scam | `ignore_and_flag` (no reply) |
| Off-brand, or budget below the minimum | `decline` |
| Media kit request | `accept` (send kit + rates) |
| Gifting only | `ask_for_info` (offer a paid collab) |
| Affiliate | `ask_for_info`; `negotiate` if a flat fee is below the rate |
| Paid with no budget, or a shape the rate card can't price (ambassadorship, multi-brand, in-person) | `ask_for_info` |
| Paid with exclusivity / long usage rights | `negotiate` |
| Paid, budget below the rate-card total | `negotiate` |
| Paid, budget covers the rate-card total | `accept` |

## Priority
- `high`: scams and off-brand (act fast, don't get tempted), paid offers with budget >= $2,000, follow-ups with a budget.
- `low`: gifting only, low budget.
- `medium`: everything else.

## Changes from the raw Adaption AI export (`data/raw/`)
`scripts/build_dataset.py` applies these and records the reason in `expected.label_fix`:
- 001, 008, 012, 030: `accept` -> `negotiate` (budget below rate-card total; the ideal replies already negotiated).
- 029: `low_budget/decline` -> `paid_partnership/negotiate` ($600 is above the $500 minimum).
- 010: priority `medium` -> `high` (budget $2,200 >= $2,000, same as 012/026/030).
- All sender domains and links rewritten to the reserved `.example` TLD (no real contacts).
- Added 041-050: hand-written ambiguous cases, each with an `expected.ambiguity` note.
