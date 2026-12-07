#!/usr/bin/env python3
"""Test each interview finding (I1-I5) against the public corpus.

For each finding: how many UC customer items match (raw), the star-weighted share of UC Play reviews
(negativity-bias corrected), how the matches split by star (does it happen when nothing went wrong?),
how often it shows up in need-talk / competitor reviews, and a few short quotes.
Output: data/interview_vs_engine.json and printed summary.
Rules are keyword patterns, written to match the finding; the golden set checks them.
"""
import collections, json, os, re, random

HERE = os.path.dirname(os.path.abspath(__file__))
C = [json.loads(l) for l in open(os.path.join(HERE, "data", "corpus.jsonl"), encoding="utf-8")]

RULES = {
 "I1 first service decides / hop to other app": (
   r"\b(switch(ed)? to|moved to|shifted to|now (i )?use|go (with|for) (snabbit|pronto|yes ?madam|nobroker|"
   r"another|other)|better (to use|go with)|uninstall(ed)?|other (apps?|platforms?)|another (app|platform)|"
   r"never (book|use|using)\w* (again|uc|urban))"),
 "I2 pro offers direct contact / go direct": (
   r"\b((gave|shared|offered|asked me to save|left) (me )?(his|her|their) (number|contact|card)|"
   r"call (me|him|her|them) directly|book(ed|ing)? (him|her|them) directly|directly (call|contact|book|pay)|"
   r"pay (him|her|them|me) directly|outside (the |of )?(app|platform|uc)|without (the |using )?(app|uc)|"
   r"personal number|(his|her) (own )?number|bypass|commission)\b"),
 "I3 no-show / pro busy with another booking": (
   r"\b(no[- ]?show|did(n'?t| not) (turn up|show up|come|arrive)|never (came|showed|turned|arrived)|"
   r"nobody (came|showed|turned)|no ?one (came|showed|turned)|another (booking|job|customer)|"
   r"second booking|other booking)\b"),
 "I4 different pro each time / want the same pro": (
   r"\b(same (person|professional|pro|guy|lady|girl|cleaner|maid|beautician|technician|therapist|helper)|"
   r"different (person|professional|guy|lady|cleaner|maid|beautician|technician|people)\b.{0,25}(every|each)|"
   r"new (person|professional|cleaner|maid|stranger)s?\b.{0,25}(every|each)|(every|each) time.{0,30}"
   r"(different|new) (person|professional|cleaner)|choose (the |my |whom|who)|favou?rite (professional|pro)|"
   r"(request|ask)(ed)? for (her|him|the same))"),
 "I5 repair made worse / unit damaged": (
   r"(?=.*\b(repair|technician|ac|a\.c|fridge|refrigerator|washing machine|geyser|tv|purifier|ro)\b)"
   r"(?=.*\b(damag\w*|broke\w*|worse|short circuit|replace (the )?(whole|entire|full|compressor|motherboard|"
   r"pcb|unit)|buy a new|new (ac|unit|machine|lock)|destroy\w*|useless)\b)"),
}
RX = {k: re.compile(v, re.I | re.S) for k, v in RULES.items()}

play = [r for r in C if r["source"] == "play_store" and r["rating"] in (1, 2, 3, 4, 5)]
W = sum(r["weight"] for r in play)
uc = [r for r in C if r["voice"] == "uc_customer"]
need = [r for r in C if r["voice"] == "need_talk"]
sw = [r for r in C if r["voice"] == "switcher_signal"]
random.seed(3)
out = {}
for k, rx in RX.items():
    m_uc = [r for r in uc if rx.search(r["text"])]
    m_play = [r for r in play if rx.search(r["text"])]
    stars = collections.Counter(r["rating"] for r in m_play)
    happy = [r for r in m_play if r["rating"] >= 4]
    quotes = []
    for pool in (happy, [r for r in m_uc if r["source"] in ("reddit", "trustpilot")], m_play):
        for r in random.sample(pool, min(2, len(pool))):
            t = " ".join(r["text"].split())
            if len(t) > 30 and all(t[:40] != q["text"][:40] for q in quotes):
                quotes.append({"source": r["source"], "rating": r["rating"], "text": t[:240]})
    out[k] = {
        "uc_items_raw": len(m_uc),
        "uc_play_raw_share_pct": round(100 * len(m_play) / len(play), 2),
        "uc_play_weighted_share_pct": round(100 * sum(r["weight"] for r in m_play) / W, 2),
        "play_matches_by_star": dict(sorted(stars.items())),
        "share_of_play_matches_4_5_star_pct": round(100 * len(happy) / max(1, len(m_play)), 1),
        "need_talk_items": sum(1 for r in need if rx.search(r["text"])),
        "switcher_items": sum(1 for r in sw if rx.search(r["text"])),
        "quotes": quotes[:4],
    }
json.dump(out, open(os.path.join(HERE, "data", "interview_vs_engine.json"), "w"), indent=1, ensure_ascii=False)
for k, v in out.items():
    print(f"\n{k}\n  UC items {v['uc_items_raw']} | Play raw {v['uc_play_raw_share_pct']}% -> weighted "
          f"{v['uc_play_weighted_share_pct']}% | by star {v['play_matches_by_star']} | 4-5 star "
          f"{v['share_of_play_matches_4_5_star_pct']}% | need-talk {v['need_talk_items']} | switchers {v['switcher_items']}")
    for q in v["quotes"]:
        print(f"    [{q['source']} {q['rating']}*] {q['text'][:180]}")
