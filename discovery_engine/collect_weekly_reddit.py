#!/usr/bin/env python3
"""Weekly collector for Reddit (used by the scheduled run), via the public Arctic Shift archive (no login).

Collects posts newer than the newest Reddit post already held: the whole of r/UrbanCompany, plus title searches for
UC and competitor names on national subs, then comments on new threads with real discussion. Same record format and
id scheme as collect_reddit.py. Research-recruitment threads are flagged contaminated and excluded downstream.

The archive rate-limits hard, so the step has a time budget. If the archive is slow or unreachable, the step logs
and exits cleanly: the weekly run never fails because of Reddit.
"""
import datetime as dt, json, os, time
import collect_reddit as cr

RAW = cr.RAW
POSTS = os.path.join(RAW, "reddit_posts_weekly.jsonl")
COMMENTS = os.path.join(RAW, "reddit_comments_weekly.jsonl")
BUDGET = 8 * 60                                       # seconds
START = time.time()
cr.SEARCH_GAP = 6.0


def left():
    return BUDGET - (time.time() - START)


def held(names):
    ids, newest = set(), ""
    for f in names:
        p = os.path.join(RAW, f)
        if os.path.exists(p):
            for line in open(p, encoding="utf-8"):
                if line.strip():
                    r = json.loads(line)
                    ids.add(r["id"])
                    if r.get("kind") == "post":
                        newest = max(newest, r.get("date") or "")
    return ids, newest


have, newest = held(["reddit_posts.jsonl", "reddit_posts_weekly.jsonl"])
chave, _ = held(["reddit_comments.jsonl", "reddit_comments_weekly.jsonl"])
after = newest or (dt.date.today() - dt.timedelta(days=14)).isoformat()
plan = [("UrbanCompany", None, "uc_mention", "(whole sub)")]
for sub in ("AskIndia", "IndianHomeowners", "india", "TwoXIndia"):
    for term in ("urban company", "urbanclap"):
        plan.append((sub, term, "uc_mention", term))
for term in ("snabbit", "pronto", "yes madam", "nobroker"):
    plan.append(("IndianHomeowners", term, "competitor_mention", term))

new_posts = []
try:
    for sub, term, family, q in plan:
        if left() < 30:
            print("  time budget reached; stopping searches"); break
        params = {"subreddit": sub, "limit": 50 if term is None else cr.SEARCH_PAGE, "after": after}
        if term:
            params["title"] = term
        for p in cr.get("posts/search", params, cr.SEARCH_GAP, tries=2):
            rec = cr.norm_post(p, family, q)
            if rec["id"] not in have:
                have.add(rec["id"]); new_posts.append(rec)
        print(f"  r/{sub:16s} {q:14s} new posts so far {len(new_posts)}", flush=True)
except Exception as e:
    print(f"  Reddit search skipped ({type(e).__name__})")

new_comments = []
try:
    for p in sorted([p for p in new_posts if not p["contaminated"] and (p.get("num_comments") or 0) >= 3],
                    key=lambda p: -(p.get("num_comments") or 0))[:20]:
        if left() < 15:
            break
        for c in cr.comments_for(p["_post_id"]):
            body = (c.get("body") or "").strip()
            rec = cr.norm_comment(c, p)
            if body and body not in ("[deleted]", "[removed]") and rec["id"] not in chave:
                chave.add(rec["id"]); new_comments.append(rec)
except Exception as e:
    print(f"  Reddit comments skipped ({type(e).__name__})")

for path, rows in ((POSTS, new_posts), (COMMENTS, new_comments)):
    with open(path, "a", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
print(f"reddit added this week: {len(new_posts)} posts, {len(new_comments)} comments (newer than {after})")
