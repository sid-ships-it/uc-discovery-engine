#!/usr/bin/env python3
"""Golden set round 2: 20 fresh items for the PM to label, to re-test the fixed engine (classify v2).

- In scope only (no InstaHelp, no off-topic Reddit): the PM's round-1 feedback.
- Never seen before: excludes the 360 AI-labelled training items and the 20 round-1 items.
- 14 items stratified by source and star rating, plus 6 items the rare-signal rules flagged (same pro,
  go direct, local/society, praise for a specific pro), so those rules are tested on rows where they fire.
  The rows are shuffled, and the sheet does NOT say which were flagged, so labels stay blind.
Output: data/golden_set_r2.xlsx (+ copy in ~/Downloads), data/golden_ids_r2.json
"""
import json, os, random, re, shutil
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "data")
C = [json.loads(l) for l in open(os.path.join(D, "corpus.jsonl"), encoding="utf-8")]
tag = {json.loads(l)["id"]: json.loads(l) for l in open(os.path.join(D, "corpus_tagged.jsonl"))}
seen = set(json.loads(l)["id"] for l in open(os.path.join(D, "label_sample.jsonl")))
seen |= set(json.load(open(os.path.join(D, "golden_ids.json"))))
random.seed(2026)
pool = [r for r in C if r["voice"] in ("uc_customer", "switcher_signal") and r["id"] not in seen
        and len(r["text"].split()) >= 10]

def pick(items, n, out):
    items = [r for r in items if r["id"] not in {x["id"] for x in out}]
    random.shuffle(items); out += items[:n]

chosen = []
pick([r for r in pool if r["source"] == "play_store" and r["rating"] in (1, 2)], 4, chosen)
pick([r for r in pool if r["source"] == "play_store" and r["rating"] == 3], 2, chosen)
pick([r for r in pool if r["source"] == "play_store" and r["rating"] in (4, 5)], 4, chosen)
pick([r for r in pool if r["source"] == "trustpilot"], 2, chosen)
pick([r for r in pool if r["source"] == "reddit"], 1, chosen)
pick([r for r in pool if r["voice"] == "switcher_signal"], 1, chosen)
flag = lambda r, k: tag.get(r["id"], {}).get(k)
pick([r for r in pool if flag(r, "wants_same_pro")], 2, chosen)
pick([r for r in pool if flag(r, "go_direct")], 1, chosen)
pick([r for r in pool if flag(r, "turned_local") or flag(r, "turned_society")], 2, chosen)
pick([r for r in pool if flag(r, "praise_specific_pro")], 1, chosen)
random.shuffle(chosen)

COLS = [("went_wrong", ["yes", "no", "unclear"]),
        ("main_theme", ["no_show_or_late", "poor_work", "damage", "overcharge_or_upsell", "support",
                        "refund_or_fee", "pro_behaviour", "safety", "price", "continuity_same_pro",
                        "go_direct", "praise_pro", "praise_platform", "switch_other_option", "other"]),
        ("turned_to", ["uc_again", "same_pro_direct", "local_person", "society_or_whatsapp",
                       "friends_family", "other_app", "brand_service", "diy", "none_mentioned"]),
        ("wants_same_pro", ["yes", "no"]),
        ("expected_after_job", ["warranty_or_redo", "follow_up_or_support", "record_of_work",
                                "reminder_next_service", "same_pro_next_time", "none_mentioned"]),
        ("need_trigger", ["breakdown_or_fault", "routine_or_schedule", "season_or_festival",
                          "event_or_guests", "moving_home", "none_mentioned"]),
        ("in_scope", ["yes", "no"])]
wb = Workbook(); ws = wb.active; ws.title = "Label these"
ws.append(["#", "source", "stars", "text"] + [c for c, _ in COLS] + ["notes"])
for c in ws[1]:
    c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F4E79")
for i, r in enumerate(chosen, 1):
    ws.append([i, r["source"], r["rating"], r["text"][:1500]] + [""] * (len(COLS) + 1))
for col, w in zip("ABCDEFGHIJKL", [4, 12, 6, 90, 12, 22, 20, 14, 20, 20, 10, 30]):
    ws.column_dimensions[col].width = w
for row in ws.iter_rows(min_row=2):
    row[3].alignment = Alignment(wrap_text=True, vertical="top")
for j, (name, opts) in enumerate(COLS):
    col = "EFGHIJK"[j]
    dv = DataValidation(type="list", formula1='"' + ",".join(opts) + '"', allow_blank=True)
    ws.add_data_validation(dv); dv.add(f"{col}2:{col}{len(chosen)+1}")
g = wb.create_sheet("How to label")
for line in [
    "Round 2. Same columns as round 1, plus in_scope. Label from the text only; do not ask the AI.",
    "in_scope: 'no' if the row is about InstaHelp or not about home services. If no, leave the other columns empty.",
    "went_wrong: did something actually go wrong with a booking?",
    "main_theme: the ONE thing the text is mostly about.",
    "turned_to: who or what they used or will use next time; none_mentioned if not said.",
    "wants_same_pro: yes only if they want, request, or praise a specific pro in a way that shows they would rebook that person.",
    "expected_after_job: what they expected from UC after the job; none_mentioned if not said.",
    "need_trigger: what made them need the service; none_mentioned if not said.",
    "About 20 to 25 minutes. Save with the same name when done.",
]:
    g.append([line])
g.column_dimensions["A"].width = 120
out = os.path.join(D, "golden_set_r2.xlsx"); wb.save(out)
shutil.copy(out, os.path.expanduser("~/Downloads/UC_golden_set_ROUND2_TO_LABEL.xlsx"))
json.dump([r["id"] for r in chosen], open(os.path.join(D, "golden_ids_r2.json"), "w"))
print(f"round 2: {len(chosen)} items, none seen before:", not ({r['id'] for r in chosen} & seen))
