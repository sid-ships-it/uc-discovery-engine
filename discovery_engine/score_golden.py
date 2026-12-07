#!/usr/bin/env python3
"""Score the engine against the PM's golden set (data/golden_set.xlsx, labelled by hand).

For each field the engine predicts, report how often it agrees with the PM, Cohen's kappa
(agreement corrected for chance: 0 = no better than guessing, 1 = perfect), and every disagreement
with the text, so failures can be read. If the golden set is not labelled yet, writes a "pending" result.
"""
import json, os, re
from openpyxl import load_workbook
from sklearn.metrics import cohen_kappa_score

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "data")
import sys
RND = "_r2" if "--round2" in sys.argv else ""
OUT = os.path.join(D, f"golden_results{RND}.json")
GROUP = {"no_show_or_late": "reliability (no-show/late/cancel)", "poor_work": "work quality",
         "damage": "work quality", "pro_behaviour": "work quality", "safety": "work quality",
         "overcharge_or_upsell": "money (overcharge/fees/price)", "refund_or_fee": "money (overcharge/fees/price)",
         "price": "money (overcharge/fees/price)", "support": "support",
         "praise_pro": "praise (pro or platform)", "praise_platform": "praise (pro or platform)",
         "continuity_same_pro": "continuity / go direct / switch", "go_direct": "continuity / go direct / switch",
         "switch_other_option": "continuity / go direct / switch", "other": "other"}

ws = load_workbook(os.path.join(D, f"golden_set{RND}.xlsx"))["Label these"]
hdr = [c.value for c in ws[1]]
rows = [dict(zip(hdr, [c.value for c in r])) for r in ws.iter_rows(min_row=2)]
ids = json.load(open(os.path.join(D, f"golden_ids{RND}.json")))
vo = {json.loads(l)["id"]: json.loads(l)["voice"] for l in open(os.path.join(D, "corpus.jsonl"))}
labelled = [(i, r) for i, r in zip(ids, rows) if r.get("went_wrong") and r.get("in_scope", "yes") != "no" and not vo.get(i, "").startswith("out_of_scope")]
skipped = [(i, r) for i, r in zip(ids, rows) if not r.get("went_wrong") or vo.get(i, "").startswith("out_of_scope")]
if sum(1 for r in rows if r.get('went_wrong')) < 10:
    json.dump({"status": "pending", "labelled": len(labelled), "needed": 20}, open(OUT, "w"))
    print(f"golden set pending ({len(labelled)}/20 labelled)"); raise SystemExit
tag = {}
for l in open(os.path.join(D, "corpus_tagged.jsonl")):
    t = json.loads(l); tag[t["id"]] = t
txt = {json.loads(l)["id"]: json.loads(l)["text"] for l in open(os.path.join(D, "corpus.jsonl"))}

# did the new scope filter catch the rows the PM marked as out of scope?
notes = {i: (r.get("notes") or "").lower() for i, r in zip(ids, rows)}
human_out = {i for i, r in zip(ids, rows) if r.get("in_scope") == "no" or re.search(r"\binsta\b|insta ?help|insta service|not related|not in our research", notes[i])}
engine_out = {i for i in ids if vo.get(i, "").startswith("out_of_scope")}
res = {"status": "scored", "labelled": len(labelled), "fields": {},
       "scope_filter": {"human_out_of_scope": len(human_out), "engine_caught": len(human_out & engine_out),
                        "engine_extra": len(engine_out - human_out),
                        "missed": [txt.get(i, "")[:200] for i in human_out - engine_out]}}
def score(name, human, engine):
    pairs = [(h, e, i) for h, e, i in zip(human, engine, [i for i, _ in labelled]) if h not in (None, "")]
    if not pairs:
        return
    agree = sum(h == e for h, e, _ in pairs)
    try:
        k = round(cohen_kappa_score([h for h, _, _ in pairs], [e for _, e, _ in pairs]), 2)
    except Exception:
        k = None
    res["fields"][name] = {"n": len(pairs), "agreement_pct": round(100 * agree / len(pairs)), "kappa": k,
                           "disagreements": [{"human": h, "engine": e, "text": txt.get(i, "")[:300]}
                                             for h, e, i in pairs if h != e]}
H = [r for _, r in labelled]; T = [tag.get(i, {}) for i, _ in labelled]
score("went_wrong (model)", [h["went_wrong"] for h in H], [t.get("went_wrong") for t in T])
score("theme group (model)", [GROUP.get(h["main_theme"]) for h in H], [t.get("theme_group") for t in T])
score("wants_same_pro (rule)", [h["wants_same_pro"] for h in H],
      ["yes" if t.get("wants_same_pro") else "no" for t in T])
score("turned to local/society (rule)",
      [("yes" if h["turned_to"] in ("local_person", "society_or_whatsapp") else "no") if h.get("turned_to") else None for h in H],
      ["yes" if (t.get("turned_local") or t.get("turned_society")) else "no" for t in T])
json.dump(res, open(OUT, "w"), indent=1, ensure_ascii=False)
print("scope filter:", {k: v for k, v in res["scope_filter"].items() if k != "missed"}, "missed:", res["scope_filter"]["missed"])
for k, v in res["fields"].items():
    print(f"{k:34s} n={v['n']:2d} agree {v['agreement_pct']}% kappa {v['kappa']} disagreements {len(v['disagreements'])}")
