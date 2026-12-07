#!/usr/bin/env python3
"""Discovery engine, stage 1f: fetch comments for every collected Reddit post.

The first Reddit run fetched comments for 66 of 203 posts. This fills in the rest. Comments matter more than
posts here: a post is usually one complaint, while the replies are where other people say what they
do instead ("I just call my society's electrician"), who they live with, and whether they kept using UC.

Uses the Arctic Shift archive's comment endpoint (cheap, ~1s per thread), 2.5s between calls.
Resumable: threads already fetched are skipped. Removed/deleted comments are dropped.
"""
import json, os, time, hashlib, datetime as dt, re, requests

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "data", "raw")
POSTS = os.path.join(RAW, "reddit_posts.jsonl")
OUT = os.path.join(RAW, "reddit_comments.jsonl")
API = "https://arctic-shift.photon-reddit.com/api/comments/search"
UA = {"User-Agent": "Mozilla/5.0 (academic product research)"}
UC = re.compile(r"urban\s?company|urbanclap|urban\s?clap|\bu\.?c\.?\b", re.I)

posts = [json.loads(l) for l in open(POSTS, encoding="utf-8")]
done = set()
if os.path.exists(OUT):
    for l in open(OUT, encoding="utf-8"):
        r = json.loads(l); done.add(r.get("parent_post") or r.get("post_id"))
todo = [p for p in posts if p["_post_id"] not in done and (p.get("num_comments") or 0) > 0]
print(f"posts {len(posts)}, with comments {sum(1 for p in posts if (p.get('num_comments') or 0) > 0)}, "
      f"to fetch {len(todo)}", flush=True)

fh = open(OUT, "a", encoding="utf-8")
total = 0
for n, p in enumerate(todo, 1):
    pid = p["_post_id"]
    data = None
    for attempt in range(4):
        try:
            r = requests.get(API, params={"link_id": pid, "limit": 100}, headers=UA, timeout=60)
            j = r.json()
            if j.get("error"):
                raise RuntimeError(j["error"])
            data = j.get("data") or []
            break
        except Exception as e:
            time.sleep(10 * (attempt + 1))
    if data is None:
        print(f"  gave up on {pid}", flush=True)
        continue
    kept = 0
    for c in data:
        body = (c.get("body") or "").strip()
        if body in ("[removed]", "[deleted]") or not body:
            continue
        kept += 1
        fh.write(json.dumps({
            "id": hashlib.sha1(("rc" + c["id"]).encode()).hexdigest()[:16],
            "source": "reddit", "kind": "comment", "parent_post": pid, "comment_id": c["id"],
            "parent_id": c.get("parent_id"), "subreddit": p.get("subreddit"),
            "date": dt.datetime.utcfromtimestamp(c.get("created_utc", 0)).strftime("%Y-%m-%d"),
            "score": c.get("score"), "text": body, "mentions_uc": bool(UC.search(body)),
            "family": p.get("family"), "contaminated": p.get("contaminated"), "city": p.get("city"),
            "title": p.get("title"), "query": p.get("query"),
            "url": p.get("url"),
        }, ensure_ascii=False) + "\n")
    if not data:  # record empty threads so a rerun does not refetch them
        fh.write(json.dumps({"id": "empty_" + pid, "parent_post": pid, "kind": "empty_thread", "text": ""}) + "\n")
    fh.flush()
    total += kept
    if n % 20 == 0:
        print(f"  {n}/{len(todo)} threads, {total} comments", flush=True)
    time.sleep(2.5)
print(f"DONE: {total} comments from {len(todo)} threads", flush=True)
