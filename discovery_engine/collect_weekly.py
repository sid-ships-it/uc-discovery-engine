#!/usr/bin/env python3
"""Weekly collector (used by the scheduled run).

Fetches the newest UC Google Play reviews and appends only those dated AFTER the newest review already held,
to data/raw/play_store_weekly.jsonl. Appending only strictly newer days means a weekly run can never re-add a
review the engine already has under a different id (the double-counting bug F4).
"""
import datetime as dt, hashlib, json, os
from google_play_scraper import reviews, Sort

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "data", "raw")
APP = "com.urbanclap.urbanclap"
OUT = os.path.join(RAW, "play_store_weekly.jsonl")

latest = ""
for f in ("play_store.jsonl", "play_store_expansion.jsonl", "play_store_weekly.jsonl"):
    p = os.path.join(RAW, f)
    if os.path.exists(p):
        for l in open(p, encoding="utf-8"):
            if l.strip():
                latest = max(latest, json.loads(l).get("date") or "")
have = set()
if os.path.exists(OUT):
    have = {json.loads(l)["id"] for l in open(OUT, encoding="utf-8") if l.strip()}

new, token = [], None
for _ in range(10):                                   # up to 2,000 newest reviews
    batch, token = reviews(APP, lang="en", country="in", sort=Sort.NEWEST, count=200, continuation_token=token)
    if not batch:
        break
    stop = False
    for r in batch:
        d = r["at"].strftime("%Y-%m-%d") if isinstance(r.get("at"), dt.datetime) else ""
        if d <= latest:
            stop = True
            continue
        i = hashlib.sha1(("play" + r["reviewId"]).encode()).hexdigest()[:16]
        if i in have:
            continue
        have.add(i)
        new.append({"id": i, "source": "play_store", "rating": int(r.get("score") or 0), "title": "",
                    "text": r.get("content") or "", "date": d, "thumbs_up": r.get("thumbsUpCount", 0),
                    "sample_frame": "weekly", "url": f"https://play.google.com/store/apps/details?id={APP}"})
    if stop or token is None:
        break
with open(OUT, "a", encoding="utf-8") as fh:
    for r in new:
        fh.write(json.dumps(r, ensure_ascii=False) + "\n")
print(f"newest held {latest}; appended {len(new)} newer reviews")
