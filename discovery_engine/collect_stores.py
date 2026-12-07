#!/usr/bin/env python3
"""Discovery engine, stage 1: collect public app-store reviews.

Sources (both public, neither requires login, neither touches the UC app or a UC account):
  - Apple App Store: Apple's own public customer-reviews RSS feed (India storefront)
  - Google Play: public review listings via the open-source google-play-scraper library

Bias handling starts here, at collection time:
  - Play reviews are pulled BOTH by recency AND stratified by star rating, so we know how the
    written-review sample compares to the true rating distribution, instead of guessing.
  - Every record keeps its star rating and date so later stages can re-weight.

Output: data/raw/<source>.jsonl, one review per line, normalised schema.
"""
import json, os, time, hashlib, datetime as dt
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "data", "raw")
os.makedirs(RAW, exist_ok=True)

IOS_APP_ID = "1032480595"            # Urban Company: Home Services (Urban Company Limited)
PLAY_APP_ID = "com.urbanclap.urbanclap"
UA = {"User-Agent": "Mozilla/5.0 (academic product research; low volume)"}


def rid(*parts):
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:16]


def write(name, rows):
    path = os.path.join(RAW, name + ".jsonl")
    with open(path, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"  wrote {len(rows):>5} -> {os.path.relpath(path, HERE)}")
    return path


# --------------------------------------------------------------------------- App Store
def collect_app_store():
    """Apple caps the public RSS at 10 pages x 50 reviews per sort order."""
    out, seen = [], set()
    for sort in ("mostrecent", "mosthelpful"):
        for page in range(1, 11):
            url = (f"https://itunes.apple.com/in/rss/customerreviews/page={page}"
                   f"/id={IOS_APP_ID}/sortby={sort}/json")
            try:
                d = requests.get(url, headers=UA, timeout=20).json()
            except Exception as e:
                print(f"  app store {sort} p{page}: {e}"); break
            entries = d.get("feed", {}).get("entry", [])
            if isinstance(entries, dict):
                entries = [entries]
            got = 0
            for e in entries:
                if "im:rating" not in e:          # first entry can be app metadata
                    continue
                key = e["id"]["label"]
                if key in seen:
                    continue
                seen.add(key); got += 1
                out.append({
                    "id": rid("ios", key),
                    "source": "app_store",
                    "rating": int(e["im:rating"]["label"]),
                    "title": e.get("title", {}).get("label", ""),
                    "text": e.get("content", {}).get("label", ""),
                    "date": e.get("updated", {}).get("label", "")[:10],
                    "app_version": e.get("im:version", {}).get("label", ""),
                    "sample_frame": f"ios_{sort}",
                    "url": f"https://apps.apple.com/in/app/id{IOS_APP_ID}",
                })
            if got == 0:
                break
            time.sleep(0.6)
    return out


# --------------------------------------------------------------------------- Google Play
def collect_play(newest_n=4000, per_star_n=700):
    from google_play_scraper import reviews, Sort

    out, seen = [], set()

    def add(batch, frame):
        n = 0
        for r in batch:
            key = r.get("reviewId")
            if not key or key in seen:
                continue
            seen.add(key); n += 1
            at = r.get("at")
            out.append({
                "id": rid("play", key),
                "source": "play_store",
                "rating": int(r.get("score") or 0),
                "title": "",
                "text": r.get("content") or "",
                "date": at.strftime("%Y-%m-%d") if isinstance(at, dt.datetime) else "",
                "app_version": r.get("reviewCreatedVersion") or "",
                "thumbs_up": r.get("thumbsUpCount", 0),
                "has_dev_reply": bool(r.get("replyContent")),
                "sample_frame": frame,
                "url": f"https://play.google.com/store/apps/details?id={PLAY_APP_ID}",
            })
        return n

    # 1) recency frame: what customers are saying now
    token, got = None, 0
    while got < newest_n:
        batch, token = reviews(PLAY_APP_ID, lang="en", country="in", sort=Sort.NEWEST,
                               count=min(200, newest_n - got), continuation_token=token)
        if not batch:
            break
        got += add(batch, "play_newest")
        time.sleep(0.8)
        if token is None:
            break
    print(f"  play newest: {got}")

    # 2) stratified frame: equal-ish pull per star rating, so 4-5 star reviewers are not drowned
    #    out by the negativity skew of written reviews
    for star in (1, 2, 3, 4, 5):
        token, got = None, 0
        while got < per_star_n:
            batch, token = reviews(PLAY_APP_ID, lang="en", country="in", sort=Sort.NEWEST,
                                   count=min(200, per_star_n - got), filter_score_with=star,
                                   continuation_token=token)
            if not batch:
                break
            got += add(batch, f"play_star{star}")
            time.sleep(0.8)
            if token is None:
                break
        print(f"  play {star}-star: {got}")
    return out


if __name__ == "__main__":
    print("App Store (Apple public RSS, India)")
    write("app_store", collect_app_store())
    print("Google Play (public listings, India, English)")
    write("play_store", collect_play())
