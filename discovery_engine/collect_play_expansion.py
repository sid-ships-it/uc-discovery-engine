#!/usr/bin/env python3
"""Discovery engine, stage 1e: expand Urban Company Play Store coverage.

Google Play is the richest source we are clearly permitted to read, so it carries the most weight.
The first pull (collect_stores.py) took the newest 4,000 reviews, which only reach back ~2 months.
This expansion adds three frames, each for a reason:

  play_deep      newest reviews further back in time (~12k more), so seasonal needs show up
                 (AC before summer, deep cleaning before Diwali). Repeat-booking behaviour is seasonal,
                 so a 2-month window would hide it.
  play_hindi     Hindi-language reviews. The English-only pull silently excludes a segment of users,
                 and Hindi reviewers may differ by city and household type.
  play_relevant  Google's "most relevant" ordering, which surfaces longer, more-upvoted reviews that
                 the newest-first order buries. These tend to be the most explanatory.

Deduplicated against data/raw/play_store.jsonl by review id.
"""
import json, os, time, hashlib, datetime as dt
from google_play_scraper import reviews, Sort

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "data", "raw")
APP = "com.urbanclap.urbanclap"


def rid(k):
    return hashlib.sha1(("play" + k).encode()).hexdigest()[:16]


existing = set()
for l in open(os.path.join(RAW, "play_store.jsonl"), encoding="utf-8"):
    existing.add(json.loads(l)["id"])
print(f"existing UC Play reviews: {len(existing)}", flush=True)

out, seen = [], set(existing)


def pull(frame, n, lang="en", sort=Sort.NEWEST, skip_first=0):
    token, kept, fetched = None, 0, 0
    while fetched < n + skip_first:
        try:
            batch, token = reviews(APP, lang=lang, country="in", sort=sort,
                                   count=200, continuation_token=token)
        except Exception as e:
            print(f"  {frame}: stopped ({type(e).__name__})", flush=True)
            break
        if not batch:
            break
        fetched += len(batch)
        for r in batch:
            k = r.get("reviewId")
            i = rid(k) if k else None
            if not i or i in seen:
                continue
            seen.add(i); kept += 1
            at = r.get("at")
            out.append({
                "id": i, "source": "play_store", "rating": int(r.get("score") or 0),
                "title": "", "text": r.get("content") or "",
                "date": at.strftime("%Y-%m-%d") if isinstance(at, dt.datetime) else "",
                "app_version": r.get("reviewCreatedVersion") or "",
                "thumbs_up": r.get("thumbsUpCount", 0),
                "has_dev_reply": bool(r.get("replyContent")),
                "lang": lang, "sample_frame": frame,
                "url": f"https://play.google.com/store/apps/details?id={APP}",
            })
        time.sleep(0.7)
        if fetched % 2000 < 200:
            print(f"  {frame}: fetched {fetched}, new {kept}", flush=True)
            save()
        if token is None:
            break
    print(f"  {frame}: DONE fetched {fetched}, new {kept}", flush=True)


def save():
    with open(os.path.join(RAW, "play_store_expansion.jsonl"), "w", encoding="utf-8") as fh:
        for r in out:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


pull("play_deep", 16000)                               # first 4k overlap with what we have
pull("play_hindi", 3000, lang="hi")
pull("play_relevant", 3000, sort=Sort.MOST_RELEVANT)
save()
print(f"\nexpansion total new: {len(out)}", flush=True)
