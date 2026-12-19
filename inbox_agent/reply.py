"""Template replies in the creator's tone (offline backend and LLM fallback)."""
from __future__ import annotations


def first_name(email: dict) -> str:
    name = (email.get("from_name") or "").strip()
    if not name or any(w in name.lower() for w in ("team", "security", "admin", "prize")):
        return "there"
    return name.split()[0]


def _money(v: int, lang: str) -> str:
    if lang == "pt":
        return "US$ " + f"{v:,}".replace(",", ".")
    return f"${v:,}"


def _brand(email: dict) -> str:
    return (email.get("brand") or "").split(" (")[0]


def draft_template(email: dict, u: dict, d: dict, profile: dict) -> str:
    lang = u.get("language", "en")
    action, cat = d["recommended_action"], d["category"]
    if action == "ignore_and_flag":
        return ""
    name, brand = first_name(email), _brand(email)
    quote, budget = d["quote"], u.get("budget_usd")
    m = lambda v: _money(v, lang)  # noqa: E731

    if lang == "pt":
        hi, sign = f"Oi {name},", "Abraços,\nLia"
        thanks = f"Obrigada pelo contato! {('A ' + brand) if brand else 'A proposta'} tem tudo a ver com o meu público."
    else:
        hi, sign = f"Hi {name},", profile["tone"]["signoff"]
        thanks = f"Thank you for reaching out! {brand or 'This'} sounds like a great fit for my audience."
        if cat == "follow_up":
            thanks = "Thank you for following up, and sorry for the slow reply!"

    breakdown = "\n".join(f"- {line['label']}: {m(line['amount'])}" for line in quote["lines"])
    body: list[str] = [thanks]

    if action == "decline" and cat == "off_brand":
        body = ["Thank you for the offer and for thinking of me.",
                "This product category doesn't fit the brand guidelines I keep for my audience, so I'll pass on this one.",
                "I wish you the best with your campaign!"]
    elif action == "decline":
        body = [f"Thank you for reaching out! I appreciate your interest.",
                f"My rates start at {m(profile['minimum_deal_usd'])} per collaboration"
                + (f" (for this ask: {m(quote['total'])})" if quote["total"] else "")
                + ", so I can't take this one at the current budget.",
                "If the budget changes, I'd be happy to talk again!"]
    elif action == "accept" and cat == "media_kit_request":
        r = profile["rate_card"]
        body += ["I'll send over my media kit. For reference, my standard rates are "
                 f"{m(r['reel'])} per Reel, {m(r['tiktok'])} per TikTok and {m(r['story'])} per Story set.",
                 "Once you can share the deliverables, budget and timeline, I'll put together a tailored package."]
    elif action == "accept":
        if lang == "pt":
            body += [f"{m(budget)} por:\n{breakdown}\nfunciona para mim.",
                     "Você pode me mandar o briefing, o guia da marca e como funciona a aprovação do conteúdo?"]
        else:
            body += [f"{m(budget)} for:\n{breakdown}\nworks for me"
                     + (f", and {u['deadline']} is doable" if u.get("deadline") else "") + ". Let's lock it in.",
                     "Could you send over the brief, brand guidelines and your content approval process?"]
    elif action == "negotiate":
        if u.get("heavy_terms"):
            body += [f"The content itself is covered, but exclusivity and long-term usage rights are priced separately on top of my {m(quote['total'])} content rate.",
                     "Would you be open to a shorter exclusivity window and limited usage period, or a higher fee for the full terms?"]
        else:
            opts = [f"- Option A: Increasing the budget to {m(quote['total'])}"]
            if d.get("counter_offer"):
                c = d["counter_offer"]
                opts.append(f"- Option B: Reducing to {' + '.join(c['items'])} ({m(c['total'])})")
            else:
                opts.append("- Option B: Adjusting the deliverables to fit the budget")
            opts.append("- Option C: Discussing a custom package")
            what = "flat fee" if cat == "affiliate_offer" else "budget"
            body += [f"Here's how my rates break down:\n{breakdown}\nTotal: {m(quote['total'])}",
                     f"I see the {what} is {m(budget)}. I'm flexible and want to make this work. Would you be open to:\n" + "\n".join(opts)]
    elif action == "ask_for_info":
        if cat == "gifting_only":
            body = ["Thanks for thinking of me! I appreciate the offer to try your products.",
                    "To be transparent: when I feature a product on my channels, it's as a paid partnership. "
                    "I'm happy to try it personally with no posting obligation, and if you'd like a paid collaboration I'd love to talk deliverables and rates."]
        else:
            qs = "\n".join(f"{i}. {q}" for i, q in enumerate(d["missing_info"], 1))
            body += ["I'm interested. Before I commit, could you share:\n" + qs,
                     "Once I have these details, I can confirm."]
    return "\n\n".join([hi, *body, sign])
