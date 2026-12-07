#!/usr/bin/env python3
"""Discovery engine, stage 3 (first pass): tag themes with a rule codebook and quantify them.

Rules are keyword patterns (version 1). They will be checked against the PM's golden-set labels; until
then, treat counts as directional. Output: data/themes_results.json + printed tables.

Three views:
 1. UC customer themes: raw share vs star-weighted share of UC Play reviews (negativity-bias corrected),
    plus how many matches are 4-5 star ("nothing obviously went wrong").
 2. Who people turn to outside UC: in need-talk items (no UC mention) and competitor reviews.
 3. Themes by service category (UC customer items).
"""
import collections, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
C = [json.loads(l) for l in open(os.path.join(HERE, "data", "corpus.jsonl"), encoding="utf-8")]

THEMES = {
 "No-show / late / pro cancelled": r"\b(no[- ]?show|did(n'?t| not) (turn up|show up|come|arrive)|never (came|showed|turned)|no ?one (came|showed|turned)|cancel+ed (at the )?last minute|last[- ]minute cancel\w*|resched\w*|late by|came late|arrived late|delay\w*)\b",
 "Poor or incomplete work": r"\b(not clean(ed)? properly|half (done|the work)|incomplete|did(n'?t| not) (clean|finish|complete)|left (without|halfway)|poor (quality|work|service|job)|not (done|repaired) properly|still dirty)\b",
 "Damage during service": r"\b(damag\w*|broke\w*|scratch\w*|ruin\w*|destroy\w*|short circuit|stain\w*)\b",
 "Overcharging / upsell / parts": r"\b(overcharg\w*|extra (money|charge|amount)|charged (me )?(extra|more)|hidden (charges?|fees?)|gas (refill|filling|leak)|spare parts?|motherboard|compressor|pcb|3 times rate|inflated)\b",
 "Support / chatbot": r"\b(customer (care|support|service)|helpline|chat ?bot|\bbot\b|ai (bot|assistant|chat)|virtual (agent|assistant)|no (one|body) (to talk|respond)|call cent(er|re))\b",
 "Refund / cancellation fee": r"\b(refund\w*|cancell?ation (fee|charge)s?|deducted|wallet)\b",
 "Pro behaviour (rude/unprofessional)": r"\b(rude\w*|unprofessional|misbehav\w*|attitude|arrogant|abusive|argu\w*)\b",
 "Safety / trust in the home": r"\b(unsafe|safe(ty)?|harass\w*|sleazy|steal\w*|stole|theft|threat\w*|uncomfortable)\b",
 "Pro skill / training": r"\b(untrained|unskilled|not trained|no (knowledge|experience)|inexperienced|novice|don'?t know (the|how))\b",
 "Price / expensive": r"\b(expensive|costly|overpriced|too (high|much)|price\w* (is|are) (high|more))\b",
 "Same pro / continuity": r"\b(same (person|professional|pro|guy|lady|girl|cleaner|maid|beautician|technician|therapist|helper)|(different|new) (person|professional|cleaner|maid|people|stranger)s?\b.{0,25}(every|each)|choose (the |my |whom|who)|favou?rite (professional|pro))",
 "Go direct to the pro": r"\b((gave|shared|offered) (me )?(his|her|their) (number|contact)|call (me|him|her) directly|book(ed)? (him|her|them) directly|pay (him|her|them) directly|outside (the )?(app|platform)|personal number)\b",
 "Praise for a named/specific pro": r"\b(he|she) (was|is) (very )?(good|polite|professional|excellent|amazing|thorough)|\b(recommend (him|her))|(thank|thanks) (to )?[A-Z][a-z]+ (for|ji)\b",
 "Recurring / regular use": r"\b(regular(ly)?|every (month|week)|monthly|weekly|long[- ]time (user|customer)|been using|years? of using|subscription)\b",
}
TURN_TO = {
 "Local person / local technician": r"\b(local (guy|person|plumber|electrician|technician|vendor|maid|cleaner|parlou?r|salon|worker|mechanic)|road ?side)\b",
 "Society / WhatsApp / building group": r"\b(whatsapp|society (group|people|office)|building group|rwa|mygate|security (guard)?)\b",
 "Friends / family / neighbours": r"\b(friend|neighbou?r|relative|family member|colleague)s?\b.{0,40}\b(recommend\w*|suggest\w*|told|number|referred)",
 "Another app": r"\b(snabbit|pronto|yes ?madam|nobroker|housejoy|justdial|sulekha|hometriangle|other (app|platform)s?)\b",
 "Brand's own service centre": r"\b(authori[sz]ed (service|centre|center|engineer)|service cent(er|re)|company technician|brand('s)? (own )?service)\b",
 "Do it myself": r"\b(did it myself|do it myself|diy|myself (cleaned|fixed|did))\b",
}
CAT = {
 "salon/beauty": r"\b(salon|facial|wax(ing)?|threading|pedicure|manicure|hair ?cut|beautician|massage|spa|makeup|keratin)\b",
 "cleaning": r"\b(clean(ing|er)?|deep[- ]?clean|bathroom|kitchen|sofa|washroom)\b",
 "AC": r"\b(a\.?c\.?|air ?condition\w*)\b",
 "appliance repair": r"\b(washing machine|fridge|refrigerator|geyser|microwave|tv|chimney|purifier|\bro\b)\b",
 "plumber/electrician/carpenter": r"\b(plumb\w*|electrician|carpenter|wiring)\b",
 "InstaHelp/maid": r"\b(insta ?help|instamaid|maid|helper)\b",
}
cmp = lambda d: {k: re.compile(v, re.I | re.S) for k, v in d.items()}
TH, TT, CA = cmp(THEMES), cmp(TURN_TO), cmp(CAT)

uc = [r for r in C if r["voice"] == "uc_customer"]
play = [r for r in uc if r["source"] == "play_store" and r["rating"] in (1, 2, 3, 4, 5)]
W = sum(r["weight"] for r in play)
out = {"n": {"uc_customer": len(uc), "uc_play": len(play)}}

rows = []
for k, rx in TH.items():
    m = [r for r in play if rx.search(r["text"])]
    allm = [r for r in uc if rx.search(r["text"])]
    rows.append({"theme": k, "uc_items": len(allm),
                 "raw_pct": round(100 * len(m) / len(play), 2),
                 "weighted_pct": round(100 * sum(r["weight"] for r in m) / W, 2),
                 "pct_matches_4_5_star": round(100 * sum(r["rating"] >= 4 for r in m) / max(1, len(m)), 1)})
rows.sort(key=lambda x: -x["weighted_pct"])
out["themes"] = rows

need = [r for r in C if r["voice"] == "need_talk"]
sw = [r for r in C if r["voice"] == "switcher_signal"]
APPS = ["snabbit", "pronto", "yes ?madam", "nobroker", "housejoy", "justdial", "sulekha", "hometriangle"]
def other_app(r):
    # a competitor's review naming its OWN app is not "turning to another app"
    own = (r.get("competitor") or "").lower()
    hits = [a for a in APPS if re.search(r"\b" + a + r"\b", r["text"], re.I)]
    hits = [a for a in hits if not re.search(a, own.replace(" ", ""), re.I) and not re.search(a, own, re.I)]
    return bool(hits) or bool(re.search(r"\bother (app|platform)s?\b", r["text"], re.I))
def hit(k, rx, r):
    return other_app(r) if k == "Another app" else bool(rx.search(r["text"]))
out["turn_to"] = [{"where": k,
                   "need_talk": sum(1 for r in need if hit(k, rx, r)),
                   "competitor_reviews_mentioning_uc": sum(1 for r in sw if hit(k, rx, r)),
                   "uc_customers": sum(1 for r in uc if hit(k, rx, r))} for k, rx in TT.items()]

bycat = {}
for c, crx in CA.items():
    items = [r for r in uc if crx.search(r["text"])]
    bycat[c] = {"items": len(items)}
    for k, rx in TH.items():
        bycat[c][k] = round(100 * sum(1 for r in items if rx.search(r["text"])) / max(1, len(items)), 1)
out["by_category_pct_of_items"] = bycat
json.dump(out, open(os.path.join(HERE, "data", "themes_results.json"), "w"), indent=1)

print(f"UC customer items {len(uc)}, of which UC Play {len(play)}\n")
print(f"{'theme':38s} {'items':>6} {'raw%':>6} {'weighted%':>10} {'4-5 star%':>10}")
for r in rows:
    print(f"{r['theme']:38s} {r['uc_items']:6d} {r['raw_pct']:6.2f} {r['weighted_pct']:10.2f} {r['pct_matches_4_5_star']:10.1f}")
print(f"\n{'turn to':38s} {'need-talk':>10} {'switchers':>10} {'UC cust':>8}")
for r in out["turn_to"]:
    print(f"{r['where']:38s} {r['need_talk']:10d} {r['competitor_reviews_mentioning_uc']:10d} {r['uc_customers']:8d}")
print("\nby category (% of that category's UC items mentioning theme)")
keys = ["No-show / late / pro cancelled", "Poor or incomplete work", "Damage during service",
        "Overcharging / upsell / parts", "Same pro / continuity", "Go direct to the pro"]
print(f"{'category':30s} {'n':>5} " + " ".join(f"{k[:10]:>10}" for k in keys))
for c, v in bycat.items():
    print(f"{c:30s} {v['items']:5d} " + " ".join(f"{v[k]:10.1f}" for k in keys))
