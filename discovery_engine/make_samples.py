#!/usr/bin/env python3
"""Draw two disjoint samples from the corpus.

1. data/label_sample.jsonl  (~360 items) for the AI labellers (LLM agents label these against the codebook).
   A classifier is trained on those labels and tags the whole corpus.
2. data/golden_set.xlsx     (20 items) for the PM to label by hand. Never shown to the AI labellers,
   so it is a fair test of both the AI labels and the classifier.

Both are stratified: by source and star rating, plus items that mention continuity or going direct, so rare
but important themes are present. Only items with 8+ words (short ones have nothing to label).
"""
import json, os, random, re
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

HERE = os.path.dirname(os.path.abspath(__file__))
C = [json.loads(l) for l in open(os.path.join(HERE, "data", "corpus.jsonl"), encoding="utf-8")]
random.seed(42)
pool = [r for r in C if r["voice"] != "company" and len(r["text"].split()) >= 8]

RARE = re.compile(r"same (person|professional|cleaner|guy|lady|maid)|directly|his number|her number|local|whatsapp|society|switched|moved to", re.I)
strata = {
    "uc_play_1_2": [r for r in pool if r["source"] == "play_store" and r["rating"] in (1, 2)],
    "uc_play_3": [r for r in pool if r["source"] == "play_store" and r["rating"] == 3],
    "uc_play_4_5": [r for r in pool if r["source"] == "play_store" and r["rating"] in (4, 5)],
    "trustpilot": [r for r in pool if r["source"] == "trustpilot"],
    "reddit": [r for r in pool if r["source"] == "reddit"],
    "switcher": [r for r in pool if r["voice"] == "switcher_signal"],
    "need_talk_competitor": [r for r in pool if r["voice"] == "need_talk" and r["source"] == "competitor_play"],
    "rare_signal": [r for r in pool if RARE.search(r["text"]) and r["voice"] == "uc_customer"],
}
GOLD_N = {"uc_play_1_2": 4, "uc_play_3": 2, "uc_play_4_5": 4, "trustpilot": 2, "reddit": 3,
          "switcher": 2, "need_talk_competitor": 1, "rare_signal": 2}
LAB_N = {"uc_play_1_2": 70, "uc_play_3": 35, "uc_play_4_5": 70, "trustpilot": 35, "reddit": 45,
         "switcher": 35, "need_talk_competitor": 30, "rare_signal": 40}

used, gold, lab = set(), [], []
for k, items in strata.items():
    items = items[:]; random.shuffle(items)
    for target, bucket, n in ((gold, "gold", GOLD_N[k]), (lab, "lab", LAB_N[k])):
        got = 0
        for r in items:
            if got >= n:
                break
            if r["id"] in used:
                continue
            used.add(r["id"]); got += 1
            target.append({**r, "stratum": k})

with open(os.path.join(HERE, "data", "label_sample.jsonl"), "w", encoding="utf-8") as fh:
    for i, r in enumerate(lab):
        fh.write(json.dumps({"n": i, "id": r["id"], "stratum": r["stratum"], "source": r["source"],
                             "rating": r["rating"], "text": r["text"][:1200]}, ensure_ascii=False) + "\n")

# golden set workbook for the PM
COLS = [("went_wrong", ["yes", "no", "unclear"]),
        ("main_theme", ["no_show_or_late", "poor_work", "damage", "overcharge_or_upsell", "support",
                        "refund_or_fee", "pro_behaviour", "safety", "price", "continuity_same_pro",
                        "go_direct", "praise_pro", "praise_platform", "switch_other_option", "other"]),
        ("turned_to", ["uc_again", "same_pro_direct", "local_person", "society_or_whatsapp",
                       "friends_family", "other_app", "brand_service", "diy", "none_mentioned"]),
        ("wants_same_pro", ["yes", "no"]),
        ("expected_after_job", ["warranty_or_redo", "follow_up_or_support", "record_of_work", "reminder_next_service",
                                "same_pro_next_time", "none_mentioned"]),
        ("need_trigger", ["breakdown_or_fault", "routine_or_schedule", "season_or_festival", "event_or_guests",
                          "moving_home", "none_mentioned"])]
wb = Workbook(); ws = wb.active; ws.title = "Label these"
hdr = ["#", "source", "stars", "text"] + [c for c, _ in COLS] + ["notes"]
ws.append(hdr)
for c in ws[1]:
    c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F4E79")
for i, r in enumerate(gold, 1):
    ws.append([i, r["source"], r["rating"], r["text"][:1500]] + [""] * (len(COLS) + 1))
for col, w in zip("ABCDEFGHIJK", [4, 12, 6, 90, 12, 22, 20, 14, 20, 20, 30]):
    ws.column_dimensions[col].width = w
for row in ws.iter_rows(min_row=2):
    row[3].alignment = Alignment(wrap_text=True, vertical="top")
for j, (name, opts) in enumerate(COLS):
    col = "EFGHIJ"[j]
    dv = DataValidation(type="list", formula1='"' + ",".join(opts) + '"', allow_blank=True)
    ws.add_data_validation(dv); dv.add(f"{col}2:{col}{len(gold)+1}")
g = wb.create_sheet("How to label")
for line in [
    "Label each row yourself, from the text only. Do not ask the AI. Pick one value per column from the dropdown.",
    "went_wrong: did something actually go wrong with a booking? (no-show, damage, poor work, overcharge, rude pro...)",
    "main_theme: the ONE thing the text is mostly about.",
    "turned_to: who or what the person used or says they will use next time. none_mentioned if nothing.",
    "wants_same_pro: yes only if the person wants (or praises so they would want) the same professional again.",
    "expected_after_job: what the person expected from UC AFTER the job (warranty/redo, follow-up, a record, a reminder, the same pro next time). none_mentioned if nothing.",
    "need_trigger: what made them need the service (something broke, routine, season/festival, guests/event, moving). none_mentioned if not said.",
    "Takes about 20 to 30 minutes. Save the file with the same name when done.",
]:
    g.append([line])
g.column_dimensions["A"].width = 120
wb.save(os.path.join(HERE, "data", "golden_set.xlsx"))
json.dump([r["id"] for r in gold], open(os.path.join(HERE, "data", "golden_ids.json"), "w"))
print(f"label sample {len(lab)} | golden set {len(gold)} (disjoint: {not set(r['id'] for r in gold) & set(r['id'] for r in lab)})")
