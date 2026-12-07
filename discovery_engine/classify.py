#!/usr/bin/env python3
"""Discovery engine, stage 3b: learn from the AI labels, tag the whole corpus.

Why a hybrid:
  - Common fields (went_wrong, main_theme) have enough AI-labelled examples (360) for a text classifier:
    word + character n-gram TF-IDF, logistic regression. Accuracy is measured by 5-fold cross-validation
    on the AI labels and, separately, against the PM's golden set.
  - Rare fields (wants_same_pro, go direct, turned_to, expected_after_job, need_trigger) had too few
    positive AI labels (e.g. 4 "wants same pro" in 360), so a model cannot learn them. Those use the
    keyword rules from themes.py, also checked against the golden set.
Output: data/corpus_tagged.jsonl, data/engine_results.json
"""
import collections, json, os, re
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_predict, StratifiedKFold
from sklearn.pipeline import make_pipeline, make_union
from sklearn.metrics import accuracy_score

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "data")
C = [json.loads(l) for l in open(os.path.join(D, "corpus.jsonl"), encoding="utf-8")]
L = [json.loads(l) for l in open(os.path.join(D, "ai_labels_all.jsonl"), encoding="utf-8")]
by_id = {r["id"]: r for r in C}

# coarse groups for main_theme so every class has enough examples
GROUP = {"no_show_or_late": "reliability (no-show/late/cancel)", "poor_work": "work quality",
         "damage": "work quality", "pro_behaviour": "work quality", "safety": "work quality",
         "overcharge_or_upsell": "money (overcharge/fees/price)", "refund_or_fee": "money (overcharge/fees/price)",
         "price": "money (overcharge/fees/price)", "support": "support",
         "praise_pro": "praise (pro or platform)", "praise_platform": "praise (pro or platform)",
         "continuity_same_pro": "continuity / go direct / switch", "go_direct": "continuity / go direct / switch",
         "switch_other_option": "continuity / go direct / switch", "other": "other"}


def model():
    return make_pipeline(make_union(
        TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True),
        TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2, sublinear_tf=True)),
        LogisticRegression(max_iter=2000, class_weight="balanced", C=4))


# v2 (2026-12-07, after golden set round 1):
#  (a) drop training labels whose item is out of scope (InstaHelp, off-topic Reddit); the model was learning from them
#  (b) add the PM's own round-1 golden labels as extra training rows. Fair, because round 2 tests on new rows.
L = [r for r in L if not by_id.get(r["id"], {}).get("voice", "").startswith("out_of_scope")]
from openpyxl import load_workbook
gws = load_workbook(os.path.join(D, "golden_set.xlsx"))["Label these"]
ghdr = [c.value for c in gws[1]]
gids = json.load(open(os.path.join(D, "golden_ids.json")))
for gid, row in zip(gids, gws.iter_rows(min_row=2, values_only=True)):
    g = dict(zip(ghdr, row))
    if gid in by_id and not by_id[gid]["voice"].startswith("out_of_scope") and g.get("went_wrong") and g.get("main_theme"):
        L.append({"id": gid, "text": by_id[gid]["text"], "went_wrong": g["went_wrong"], "main_theme": g["main_theme"]})
texts = [by_id[r["id"]]["text"] if r["id"] in by_id else r["text"] for r in L]
report = {"training_items": len(L), "cv": {}}
fitted = {}
for field, ys in (("went_wrong", [r["went_wrong"] for r in L]),
                  ("theme_group", [GROUP[r["main_theme"]] for r in L])):
    y = np.array(ys)
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=0)
    pred = cross_val_predict(model(), texts, y, cv=cv)
    base = collections.Counter(ys).most_common(1)[0][1] / len(ys)
    report["cv"][field] = {"accuracy": round(accuracy_score(y, pred), 3), "majority_baseline": round(base, 3),
                           "classes": dict(collections.Counter(ys))}
    fitted[field] = model().fit(texts, y)

# rules for rare signals (from themes.py)
import importlib.util
spec = importlib.util.spec_from_file_location("themes_rules", os.path.join(HERE, "themes.py"))
RULES = {
 "wants_same_pro": re.compile(r"\b(same (person|professional|pro|guy|lady|girl|cleaner|maid|beautician|technician|therapist|helper)|choose (the |my |whom|who)|favou?rite (professional|pro)|(request|ask)(ed)? for (her|him|the same))", re.I),
 "go_direct": re.compile(r"\b((gave|shared|offered) (me )?(his|her|their) (number|contact)|call (me|him|her) directly|book(ed)? (him|her|them) directly|pay (him|her|them) directly|outside (the )?(app|platform)|personal number)\b", re.I),
 "praise_specific_pro": re.compile(r"\b(he|she) (was|is) (very )?(good|polite|professional|excellent|amazing|thorough)|\brecommend (him|her)\b", re.I),
 "expect_warranty_redo": re.compile(r"\b(warranty|revisit|re-?visit|redo|guarantee)\b", re.I),
 "trigger_breakdown": re.compile(r"\b(not (working|cooling)|stopped working|broke(n)?|leak\w*|repair)\b", re.I),
 "trigger_season_festival": re.compile(r"\b(summer|monsoon|rain|diwali|festival|winter|holi)\b", re.I),
 "trigger_guests_event": re.compile(r"\b(guests?|wedding|function|party|ceremony|event)\b", re.I),
 "trigger_moving": re.compile(r"\b(shift(ed|ing)|moved? (in|to)|new (flat|house|home)|relocat\w*)\b", re.I),
 "turned_local": re.compile(r"\b(local (guy|person|plumber|electrician|technician|vendor|maid|cleaner|worker|mechanic))\b", re.I),
 "turned_society": re.compile(r"\b(whatsapp|society (group|plumber|electrician|people)|building group|rwa|mygate)\b", re.I),
}

tagged = []
items = [r for r in C if r["voice"] != "company"]
X = [r["text"] for r in items]
ww = fitted["went_wrong"].predict(X)
tg = fitted["theme_group"].predict(X)
for r, a, b in zip(items, ww, tg):
    t = {"id": r["id"], "source": r["source"], "voice": r["voice"], "rating": r["rating"], "date": r["date"],
         "weight": r["weight"], "went_wrong": a, "theme_group": b}
    for k, rx in RULES.items():
        t[k] = bool(rx.search(r["text"]))
    tagged.append(t)
with open(os.path.join(D, "corpus_tagged.jsonl"), "w") as fh:
    for t in tagged:
        fh.write(json.dumps(t) + "\n")

# results: UC customers, raw vs star-weighted (UC Play only for weighted)
uc = [t for t in tagged if t["voice"] == "uc_customer"]
play = [t for t in uc if t["source"] == "play_store" and t["rating"] in (1, 2, 3, 4, 5)]
W = sum(t["weight"] for t in play)
def share(sel, key, val=True):
    m = [t for t in sel if t[key] == val]
    return len(m)
res = {"went_wrong": {}, "theme_group": {}, "signals": {}}
for v in sorted(set(ww)):
    m = [t for t in play if t["went_wrong"] == v]
    res["went_wrong"][v] = {"raw_pct": round(100 * len(m) / len(play), 1),
                            "weighted_pct": round(100 * sum(t["weight"] for t in m) / W, 1)}
for v in sorted(set(tg)):
    m = [t for t in play if t["theme_group"] == v]
    res["theme_group"][v] = {"raw_pct": round(100 * len(m) / len(play), 1),
                             "weighted_pct": round(100 * sum(t["weight"] for t in m) / W, 1)}
# among reviews where nothing went wrong: what share mention a specific pro / same pro?
ok = [t for t in play if t["went_wrong"] == "no"]
Wok = sum(t["weight"] for t in ok)
for k in RULES:
    m = [t for t in play if t[k]]
    mo = [t for t in ok if t[k]]
    res["signals"][k] = {"uc_items": sum(1 for t in uc if t[k]),
                         "weighted_pct_all": round(100 * sum(t["weight"] for t in m) / W, 2),
                         "weighted_pct_when_nothing_went_wrong": round(100 * sum(t["weight"] for t in mo) / max(Wok, 1e-9), 2)}

# seasonal check: share of UC Play reviews mentioning AC / cleaning by month
SEAS = {"AC": re.compile(r"\b(a\.?c\.?|air ?condition\w*)\b", re.I),
        "deep/bathroom cleaning": re.compile(r"\b(deep[- ]?clean\w*|bathroom clean\w*|full (home|house) clean\w*)\b", re.I),
        "salon": re.compile(r"\b(salon|wax\w*|facial|threading|pedicure|manicure|massage)\b", re.I)}
txt = {r["id"]: r["text"] for r in C}
months = collections.defaultdict(lambda: collections.Counter())
for t in play:
    m = t["date"][:7]
    if not m.startswith("2026"):
        continue
    months[m]["n"] += 1
    for k, rx in SEAS.items():
        if rx.search(txt[t["id"]]):
            months[m][k] += 1
res["seasonal_pct_of_month_reviews"] = {m: {k: round(100 * v[k] / v["n"], 1) for k in SEAS} | {"n": v["n"]}
                                        for m, v in sorted(months.items()) if v["n"] >= 300}
report["results"] = res
json.dump(report, open(os.path.join(D, "engine_results.json"), "w"), indent=1)
print(json.dumps(report, indent=1))
