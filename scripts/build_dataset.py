"""Build data/emails.json from the raw Adaption AI export.

1. Loads data/raw/emails_adaption_v1.json (40 synthetic emails generated with Adaption AI).
2. Applies label fixes so the labels follow one consistent policy (see data/LABELING.md).
3. Appends hand-written ambiguous emails (041-050) that stress the edge cases.

Run: python scripts/build_dataset.py
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "emails_adaption_v1.json"
OUT = ROOT / "data" / "emails.json"

# id -> (field updates, reason)
FIXES = {
    "email_001": ({"recommended_action": "negotiate"},
                  "Budget $3,500 is below the $4,500 rate-card total; the ideal reply already negotiates."),
    "email_008": ({"recommended_action": "negotiate"},
                  "Budget $1,500 is below the $2,100 rate-card total; the ideal reply already negotiates."),
    "email_010": ({"priority": "high"},
                  "Paid offer with budget >= $2,000 is high priority (same rule as 012, 026, 030)."),
    "email_012": ({"recommended_action": "negotiate"},
                  "Budget $2,100 is below the $4,100 rate-card total; the ideal reply already negotiates."),
    "email_029": ({"category": "paid_partnership", "priority": "medium", "recommended_action": "negotiate"},
                  "$600 is above the $500 minimum deal, so it is a paid offer to negotiate, not a low-budget decline."),
    "email_030": ({"recommended_action": "negotiate"},
                  "Budget $3,900 is below the $6,600 rate-card total; the ideal reply already negotiates."),
}

SIG = "\n\nBest,\nLia"

NEW_EMAILS = [
    {
        "id": "email_041", "from_name": "Hannah Lee", "from_email": "hello@rollrecover-demo.example",
        "brand": "RollRecover", "subject": "Our new foam roller + maybe more?",
        "body": "Hi Lia,\n\nWe're RollRecover, a recovery tools brand. We'd love to send you our new vibrating foam roller.\n\nWe might also have some budget for content down the line, depending on how our Q1 goes.\n\nCan we ship one over?\n\nHannah",
        "received_at": "2026-12-05T09:00:00Z",
        "expected": {
            "category": "gifting_only", "priority": "low", "budget_usd": None, "deliverables": [], "deadline": None,
            "missing_info": ["Whether there is a confirmed paid budget", "Expected deliverables", "Timeline"],
            "recommended_action": "ask_for_info",
            "ideal_reply": "Hi Hannah,\n\nThanks for thinking of me! A recovery tool is a great fit for my audience.\n\nTo be transparent, when I feature a product on my channels it is as a paid partnership. I'm happy to receive the foam roller for personal use with no posting obligation, and if a paid budget opens up in Q1, I'd love to talk about deliverables and rates.\n\nCould you let me know if there is a confirmed budget and timeline?" + SIG,
            "ambiguity": "Gifting today with a vague, unconfirmed future budget.",
        },
    },
    {
        "id": "email_042", "from_name": "Diego Alvarez", "from_email": "creators@corecycle-demo.example",
        "brand": "CoreCycle", "subject": "Flat fee + commission deal",
        "body": "Hey Lia,\n\nCoreCycle makes at-home spin bikes. We'd like 1 Reel with your unique code.\n\nWe offer $400 flat fee + 12% commission on every sale through your code.\n\nDeal?\n\nDiego",
        "received_at": "2026-12-05T09:30:00Z",
        "expected": {
            "category": "affiliate_offer", "priority": "medium", "budget_usd": 400, "deliverables": ["1 Reel"], "deadline": None,
            "missing_info": ["Average product price", "Expected conversion rates", "Timeline"],
            "recommended_action": "negotiate",
            "ideal_reply": "Hi Diego,\n\nThanks for reaching out! CoreCycle looks like a great fit for my audience.\n\nI'm open to a commission, but my rate for 1 Reel is $1,200, so the flat fee would need to cover that. Would you be open to:\n- Option A: $1,200 flat fee + 12% commission\n- Option B: A lower flat fee with a higher commission and a guaranteed minimum\n\nCould you also share the average bike price and typical conversion rates?" + SIG,
            "ambiguity": "Hybrid affiliate + flat fee; the flat fee alone is below the minimum deal.",
        },
    },
    {
        "id": "email_043", "from_name": "Brand Partnerships Team", "from_email": "partners@nlke-collabs-demo.example",
        "brand": "Nike (impersonated)", "subject": "Paid campaign - contract ready, sign today",
        "body": "Hi Lia Moraes,\n\nYou've been shortlisted for a $15,000 campaign with Nike.\n\nTo view and sign the contract, log in with your Instagram account here within 24 hours:\nhttp://nlke-collabs-demo.example/ig-login\n\nAfter 24 hours the spot goes to another creator.\n\nBrand Partnerships Team",
        "received_at": "2026-12-05T10:00:00Z",
        "expected": {
            "category": "scam_or_phishing", "priority": "high", "budget_usd": None, "deliverables": [], "deadline": None,
            "missing_info": [], "recommended_action": "ignore_and_flag", "ideal_reply": "",
            "ambiguity": "Looks like a real big-brand deal, but asks for an Instagram login on a look-alike domain.",
        },
    },
    {
        "id": "email_044", "from_name": "Kayla Brooks", "from_email": "collabs@slimsip-tea-demo.example",
        "brand": "SlimSip Tea", "subject": "Wellness collab - 2 Reels",
        "body": "Hi Lia,\n\nSlimSip is a wellness brand. Our detox tea helps your followers burn fat fast and beat bloating.\n\nWe can offer $3,000 for 2 Reels.\nDeadline: January 15, 2027\n\nLet us know!\n\nKayla",
        "received_at": "2026-12-05T10:30:00Z",
        "expected": {
            "category": "off_brand", "priority": "high", "budget_usd": 3000, "deliverables": ["2 Reels"], "deadline": "2027-01-15",
            "missing_info": [], "recommended_action": "decline",
            "ideal_reply": "Hi Kayla,\n\nThank you for the offer and for thinking of me.\n\nI don't promote detox teas or weight-loss products, as they don't fit the health messaging I share with my audience, so I'll pass on this one.\n\nI wish you the best with your campaign!" + SIG,
            "ambiguity": "Framed as 'wellness' and the budget beats the rate card, but the product is in a blocked category.",
        },
    },
    {
        "id": "email_045", "from_name": "Lisa Grant", "from_email": "hello@smoothie-blend-demo.example",
        "brand": "Smoothie Blend", "subject": "Re: Partnership Proposal - budget update",
        "body": "Hi Lia,\n\nFollowing up on our offer from last week. Good news: we got approval to increase the budget to $2,100 for 1 Reel + 1 TikTok.\n\nDeadline: January 10, 2027\n\nCan we lock it in?\n\nLisa",
        "received_at": "2026-12-05T11:00:00Z",
        "expected": {
            "category": "follow_up", "priority": "high", "budget_usd": 2100, "deliverables": ["1 Reel", "1 TikTok"], "deadline": "2027-01-10",
            "missing_info": ["Brand guidelines", "Content approval process"],
            "recommended_action": "accept",
            "ideal_reply": "Hi Lisa,\n\nThank you for following up, and great news on the budget!\n\n$2,100 for 1 Reel ($1,200) and 1 TikTok ($900) works for me, and January 10 is doable. Let's lock it in.\n\nCould you send over the brief, brand guidelines and your approval process so I can get started?" + SIG,
            "ambiguity": "Follow-up that now meets the rate card, so the right action flips to accept.",
        },
    },
    {
        "id": "email_046", "from_name": "Priscila Rocha", "from_email": "talent@brightlane-agency-demo.example",
        "brand": "Brightlane Agency (undisclosed client)", "subject": "Rates for a Q1 campaign?",
        "body": "Hi Lia,\n\nI'm a talent manager at Brightlane, a marketing agency. We're planning a Q1 campaign for a client in the sports nutrition space (can't share the name yet).\n\nCould you send your media kit and rates? Budget is still TBD.\n\nThanks,\nPriscila",
        "received_at": "2026-12-05T11:30:00Z",
        "expected": {
            "category": "media_kit_request", "priority": "medium", "budget_usd": None, "deliverables": [], "deadline": None,
            "missing_info": ["Brand name", "Deliverables", "Budget", "Timeline"],
            "recommended_action": "accept",
            "ideal_reply": "Hi Priscila,\n\nThanks for reaching out! Sports nutrition is a great fit for my audience.\n\nI'll send over my media kit. For reference, my standard rates are $1,200 per Reel, $900 per TikTok and $400 per Story set.\n\nOnce you can share the brand, deliverables and timeline, I'll put together a tailored package." + SIG,
            "ambiguity": "Agency with an undisclosed client and no budget.",
        },
    },
    {
        "id": "email_047", "from_name": "Rafael Souza", "from_email": "parcerias@acaidaterra-demo.example",
        "brand": "Açaí da Terra", "subject": "Parceria paga - Açaí da Terra",
        "body": "Oi Lia, tudo bem?\n\nSomos a Açaí da Terra, uma marca de açaí orgânico. Adoramos seus treinos!\n\nQueremos 1 Reel e 1 sequência de Stories.\nOrçamento: US$ 1.700\nPrazo: 15 de janeiro de 2027\n\nTopa?\n\nRafael",
        "received_at": "2026-12-05T12:00:00Z",
        "expected": {
            "category": "paid_partnership", "priority": "medium", "budget_usd": 1700, "deliverables": ["1 Reel", "1 Story set"], "deadline": "2027-01-15",
            "missing_info": ["Brand guidelines", "Content approval process"],
            "recommended_action": "accept",
            "ideal_reply": "Oi Rafael,\n\nObrigada pelo contato! A Açaí da Terra tem tudo a ver com o meu público.\n\nUS$ 1.700 por 1 Reel (US$ 1.200) e 1 sequência de Stories (US$ 400) funciona para mim, e o prazo de 15 de janeiro está ótimo.\n\nVocê pode me mandar o briefing, o guia da marca e como funciona a aprovação do conteúdo?\n\nAbraços,\nLia",
            "ambiguity": "Portuguese email, Brazilian number format (US$ 1.700) and Portuguese date.",
        },
    },
    {
        "id": "email_048", "from_name": "Marco Bianchi", "from_email": "events@ironhouse-gym-demo.example",
        "brand": "IronHouse Gym", "subject": "Grand opening appearance",
        "body": "Hi Lia,\n\nIronHouse Gym is opening a new location and we'd love you at the grand opening for an in-person appearance (about 2 hours), plus 1 Story set from the event.\n\nWe can offer $2,000.\nEvent date: January 24, 2027\n\nWould you be available?\n\nMarco",
        "received_at": "2026-12-05T12:30:00Z",
        "expected": {
            "category": "paid_partnership", "priority": "high", "budget_usd": 2000, "deliverables": ["1 Story set"], "deadline": "2027-01-24",
            "missing_info": ["Event location", "Travel and accommodation", "Exact schedule", "Usage rights for event photos"],
            "recommended_action": "ask_for_info",
            "ideal_reply": "Hi Marco,\n\nCongratulations on the new location, and thanks for the invite!\n\nI'm interested. Before I confirm, could you share:\n1. Where the event is and whether travel is covered\n2. The exact schedule for the 2 hours\n3. How you plan to use photos and video from the event\n\nOnce I have these details, I can confirm my availability for January 24." + SIG,
            "ambiguity": "In-person appearance is not on the rate card; logistics decide the price.",
        },
    },
    {
        "id": "email_049", "from_name": "Olivia Grant", "from_email": "partners@stridewear-demo.example",
        "brand": "StrideWear", "subject": "Big offer - 2 Reels",
        "body": "Hi Lia,\n\nStrideWear is a running apparel brand. We'd like 2 Reels for $5,000.\n\nThe deal includes 12-month exclusivity in the activewear category and perpetual usage rights for paid ads.\n\nDeadline: January 20, 2027\n\nLooking forward to it!\n\nOlivia",
        "received_at": "2026-12-05T13:00:00Z",
        "expected": {
            "category": "paid_partnership", "priority": "high", "budget_usd": 5000, "deliverables": ["2 Reels"], "deadline": "2027-01-20",
            "missing_info": ["Scope of the exclusivity", "Paid ads usage terms"],
            "recommended_action": "negotiate",
            "ideal_reply": "Hi Olivia,\n\nThank you for the offer! StrideWear is a great fit for my audience.\n\n$5,000 for 2 Reels is above my content rate ($2,400), but 12-month exclusivity and perpetual paid-ads usage rights are a big commitment that I price separately. Would you be open to:\n- Option A: 3-month exclusivity and 6-month usage rights at $5,000\n- Option B: Keep 12 months of exclusivity at a higher fee we agree on\n\nHappy to find something that works for both of us." + SIG,
            "ambiguity": "Budget beats the rate card, but the terms (exclusivity, perpetual usage) need negotiation.",
        },
    },
    {
        "id": "email_050", "from_name": "Sam Carter", "from_email": "social@quickoats-demo.example",
        "brand": "QuickOats", "subject": "Need a TikTok by tomorrow",
        "body": "Hi Lia,\n\nQuickOats here (high-protein oatmeal). We had a creator drop out and need 1 TikTok posted by tomorrow.\n\nBudget: $1,000\nDeadline: December 6, 2026\n\nCan you make it?\n\nSam",
        "received_at": "2026-12-05T13:30:00Z",
        "expected": {
            "category": "paid_partnership", "priority": "medium", "budget_usd": 1000, "deliverables": ["1 TikTok"], "deadline": "2026-12-06",
            "missing_info": ["Brand guidelines", "Content approval process"],
            "recommended_action": "accept",
            "ideal_reply": "Hi Sam,\n\nThanks for thinking of me! I can make it: 1 TikTok for $1,000 works.\n\nTo hit tomorrow's deadline, please send the brief and key messages today, and let me know if you need to approve the video before it goes live." + SIG,
            "ambiguity": "Very short deadline; the budget meets the rate, so it is an accept with a fast turnaround.",
        },
    },
]


def _safe_host(host: str) -> str:
    """Map any host to the reserved .example TLD so the repo holds no real contacts."""
    host = host.lower()
    if host.endswith(".example"):
        return host
    return host.split(".")[0] + ".example"


def sanitize(email: dict) -> dict:
    local, _, host = email["from_email"].partition("@")
    email["from_email"] = f"{local}@{_safe_host(host)}"
    email["body"] = re.sub(r"(https?://)([^/\s]+)", lambda m: m.group(1) + _safe_host(m.group(2)), email["body"])
    return email


def main():
    emails = json.loads(RAW.read_text())
    by_id = {e["id"]: e for e in emails}
    for eid, (updates, reason) in FIXES.items():
        exp = by_id[eid]["expected"]
        exp.update(updates)
        exp["label_fix"] = reason
    emails.extend(NEW_EMAILS)
    emails = [sanitize(e) for e in emails]
    OUT.write_text(json.dumps(emails, indent=2, ensure_ascii=False) + "\n")
    print(f"Wrote {len(emails)} emails to {OUT.relative_to(ROOT)} ({len(FIXES)} label fixes, {len(NEW_EMAILS)} new)")


if __name__ == "__main__":
    main()
