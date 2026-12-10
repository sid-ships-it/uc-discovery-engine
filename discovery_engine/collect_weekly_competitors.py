#!/usr/bin/env python3
"""Weekly collector for competitor app reviews (used by the scheduled run).

Why weekly: customers who leave UC after finding no free slot stop reviewing UC and start reviewing the app they
moved to (interviews R4, R5). New reviews on competitor listings are where that shows up first.

For each competitor in collect_competitors.COMPETITORS, appends only reviews dated AFTER the newest review already
held for that app, to data/raw/competitor_play_weekly.jsonl. Same record format and id scheme as the one-off
collection, so build_corpus dedupes on id. A failing app is skipped and logged; the run always continues.
"""
import datetime as dt, hashlib, json, os, time
from google_play_scraper import reviews, Sort
from collect_competitors import COMPETITORS, UC_RX

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "data", "raw")
OUT = os.path.join(RAW, "competitor_play_weekly.jsonl")
PER_APP = 400                                         # newest reviews checked per app per week

latest, have = {}, set()
for f in ("competitor_play.jsonl", "competitor_play_weekly.jsonl"):
    p = os.path.join(RAW, f)
    if os.path.exists(p):
        for line in open(p, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                have.add(r["id"])
                latest[r["app_id"]] = max(latest.get(r["app_id"], ""), r.get("date") or "")

added = 0
with open(OUT, "a", encoding="utf-8") as fh:
    for app_id, name, group, _ in COMPETITORS:
        newest, new, token, seen = latest.get(app_id, ""), 0, None, 0
        try:
            while seen < PER_APP:
                batch, token = reviews(app_id, lang="en", country="in", sort=Sort.NEWEST, count=200,
                                       continuation_token=token)
                if not batch:
                    break
                stop = False
                for r in batch:
                    seen += 1
                    at = r.get("at")
                    d = at.strftime("%Y-%m-%d") if isinstance(at, dt.datetime) else ""
                    if d <= newest:
                        stop = True
                        continue
                    i = hashlib.sha1(("cp" + r["reviewId"]).encode()).hexdigest()[:16]
                    if i in have:
                        continue
                    have.add(i); new += 1
                    text = r.get("content") or ""
                    fh.write(json.dumps({"id": i, "source": "competitor_play", "competitor": name,
                                         "competitor_group": group, "app_id": app_id,
                                         "rating": int(r.get("score") or 0), "text": text, "date": d,
                                         "thumbs_up": r.get("thumbsUpCount", 0),
                                         "mentions_uc": bool(UC_RX.search(text)), "sample_frame": "weekly",
                                         "url": f"https://play.google.com/store/apps/details?id={app_id}"},
                                        ensure_ascii=False) + "\n")
                if stop or token is None:
                    break
                time.sleep(0.8)
        except Exception as e:                        # one app failing never stops the weekly run
            print(f"  {name}: skipped ({type(e).__name__})")
        print(f"  {name:24s} newest held {newest or '-'}  added {new}")
        added += new
print(f"competitor reviews added this week: {added}")
