#!/usr/bin/env python3
"""Add hand-collected posts/reviews to the manual dataset (data/raw/manual_sources.jsonl).

Why a separate file: these items were found and copied by the PM, not gathered by the automated
collectors. Keeping them apart (collected="manual") lets the deck say exactly which findings come from
the pipeline and which from hand-picked items. Hand-picked items carry selection bias (we chose them),
so they are tagged and can be excluded from any counts.

kind:
  review               one person's own words (counts as customer voice)
  platform_ai_summary  text a platform's own AI wrote (e.g. Trustpilot "Created with AI"). NOT customer
                       voice; never counted. Kept only as a comparison point for our own theming.

Single item:
  python3 add_manual.py --platform reddit --url "" --mentions-uc yes|no|unclear [--date ...] < post.txt
Batch:
  python3 add_manual.py --batch items.json      (a JSON list of objects with the same fields + "text")
"""
import argparse, datetime as dt, hashlib, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "raw", "manual_sources.jsonl")

PII = {
    "phone number": r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)",
    "email": r"[\w.+-]+@[\w-]+\.[\w.]+",
    "flat/house number": r"\b(flat|house|plot|door)\s*(no\.?|number|#)?\s*\d+",
}
FIELDS = ["platform", "url", "mentions_uc", "date", "date_approx", "country", "kind",
          "truncated", "category", "note"]


def existing_ids():
    if not os.path.exists(OUT):
        return set()
    return {json.loads(l)["id"] for l in open(OUT, encoding="utf-8")}


def add(item, seen):
    text = (item.get("text") or "").strip()
    if not text:
        return "skip: empty"
    found = [k for k, rx in PII.items() if re.search(rx, text, re.I)]
    if found:
        return f"STOP: looks like it contains {', '.join(found)}; not added"
    if item.get("mentions_uc") not in ("yes", "no", "unclear"):
        return "STOP: mentions_uc must be yes/no/unclear"
    rid = hashlib.sha1(re.sub(r"\s+", " ", text.lower()).encode()).hexdigest()[:16]
    if rid in seen:
        return f"duplicate of {rid}, not added"
    rec = {"id": rid, "source": "manual", "collected": "manual",
           "collected_on": dt.date.today().isoformat(), "rating": item.get("rating")}
    for f in FIELDS:
        rec[f] = item.get(f, "" if f not in ("truncated",) else False)
    rec["kind"] = rec["kind"] or "review"
    rec["text"] = text
    with open(OUT, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    seen.add(rid)
    return f"added {rid}"


ap = argparse.ArgumentParser()
ap.add_argument("--batch")
ap.add_argument("--platform")
ap.add_argument("--url", default="")
ap.add_argument("--mentions-uc", choices=["yes", "no", "unclear"])
ap.add_argument("--date", default="")
ap.add_argument("--note", default="")
a = ap.parse_args()

seen = existing_ids()
if a.batch:
    items = json.load(open(a.batch, encoding="utf-8"))
    for i, it in enumerate(items, 1):
        print(f"  {i:2d}. [{it.get('kind', 'review'):19s}] {it.get('label', '')[:40]:40s} {add(it, seen)}")
else:
    if not a.platform or not a.mentions_uc:
        sys.exit("--platform and --mentions-uc are required for a single item")
    print(add({"platform": a.platform, "url": a.url, "mentions_uc": a.mentions_uc, "date": a.date,
               "note": a.note, "text": sys.stdin.read()}, seen))
n = sum(1 for _ in open(OUT, encoding="utf-8")) if os.path.exists(OUT) else 0
print(f"manual dataset now has {n} item(s)")
