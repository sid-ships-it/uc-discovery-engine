#!/usr/bin/env python3
"""Discovery engine, stage 1b: collect Reddit discussion via the Arctic Shift public archive.

Why an archive: Reddit blocks unauthenticated access (HTTP 403) and we have no API key. Arctic Shift
(https://arctic-shift.photon-reddit.com) is a public, no-login research archive of Reddit data.
This is a judgement call and is recorded as such in the Evidence Log.

Two query families, deliberately:

  A. UC-MENTION    posts/comments that mention Urban Company by name
                   -> what UC users say: expectations, why they did / did not come back

  B. NEED-WITHOUT-UC  posts asking how to find a plumber, electrician, AC service, cleaner, etc.
                   with NO requirement to mention UC
                   -> this is the survivorship-bias counterweight. Customers who quietly stopped
                      using UC leave no review, but when they next need a plumber they still ask
                      their city subreddit. These threads show what wins the repeat instead of UC.

Contamination guard: threads that look like research recruitment ("did you book again or not",
"for my project", "survey", "interview") are flagged contaminated=True. Answers to those are shaped
by the same prompt we are investigating, so the analysis stage excludes them.
"""
import json, os, re, time, hashlib, datetime as dt
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "data", "raw")
os.makedirs(RAW, exist_ok=True)

BASE = "https://arctic-shift.photon-reddit.com/api"
UA = {"User-Agent": "Mozilla/5.0 (academic product research; low volume; respects rate limits)"}

# Measured against the archive on 2026-11-28, not guessed:
#   - full-text post search is expensive (~7s) and returns HTTP 422 "slow down" for page sizes
#     above ~15, even after a long cooldown, and also if called again too soon
#   - comment fetch by thread id is cheap (~1s) and accepts limit=100
SEARCH_PAGE = 15
SEARCH_GAP = 10.0      # seconds after each search
COMMENT_GAP = 2.5      # seconds after each comment fetch

CITY_SUBS = {
    "delhi": "Delhi NCR", "gurgaon": "Delhi NCR", "noida": "Delhi NCR",
    "mumbai": "Mumbai", "bangalore": "Bengaluru", "hyderabad": "Hyderabad",
    "chennai": "Chennai", "kolkata": "Kolkata", "pune": "Pune", "ahmedabad": "Ahmedabad",
}
NATIONAL_SUBS = {"india": None, "IndianHomeowners": None, "AskIndia": None}

# Equal depth for every city: no city is weighted up. Interview cities (Pune, Mumbai) are deliberately
# NOT prioritised, so the engine's picture of the problem is not pre-shaped by where we happen to
# have respondents. City differences are then something the analysis finds, not something we built in.
#
# Budget: each search costs ~17s end to end on the archive, so the plan is sized to ~30 minutes.
UC_QUERIES = ["urban company", "urbanclap"]
NEED_QUERIES = ["plumber", "electrician", "ac service", "deep cleaning", "pest control", "carpenter"]
# one sub per metro for the need family, so each metro gets the same number of need queries
NEED_SUBS = ["delhi", "mumbai", "bangalore", "hyderabad", "chennai", "kolkata", "pune", "ahmedabad"]
DEPTH = {}
DEFAULT_DEPTH_A = 30
DEFAULT_DEPTH_B = 15

CONTAM = re.compile(
    r"did you book again|book again or not|for (my|a) (college |uni |university )?(project|assignment|research|thesis)"
    r"|survey|questionnaire|interview(s)? (for|with)|fellowship|graduation project|need respondents",
    re.I)

UC_RX = re.compile(r"urban\s?company|urbanclap|urban\s?clap|\buc\b app", re.I)


def get(path, params, gap, tries=5):
    """GET with adaptive backoff. 422/429 mean 'slow down', so wait progressively longer."""
    for i in range(tries):
        try:
            r = requests.get(f"{BASE}/{path}", params=params, headers=UA, timeout=60)
            if r.status_code == 200:
                time.sleep(gap)
                return r.json().get("data") or []
            if r.status_code in (422, 429, 503):
                time.sleep(15 * (i + 1))
                continue
            print(f"   HTTP {r.status_code} {path}")
            return []
        except requests.RequestException as e:
            print(f"   err {e}; retry")
            time.sleep(10 * (i + 1))
    print(f"   gave up: {path} {params.get('subreddit')} {params.get('query') or params.get('link_id')}")
    return []


CITY_WORDS = {
    "Delhi NCR": r"\bdelhi\b|\bncr\b|gurgaon|gurugram|noida",
    "Mumbai": r"mumbai|bombay|thane|navi mumbai", "Bengaluru": r"bangalore|bengaluru",
    "Hyderabad": r"hyderabad", "Chennai": r"chennai", "Kolkata": r"kolkata",
    "Pune": r"\bpune\b", "Ahmedabad": r"ahmedabad",
}


def city_from_text(text):
    for city, rx in CITY_WORDS.items():
        if re.search(rx, text, re.I):
            return city
    return None


def norm_post(p, family, query):
    sub = p.get("subreddit", "")
    text = (p.get("title") or "") + "\n" + (p.get("selftext") or "")
    return {
        "id": hashlib.sha1(("rp" + p["id"]).encode()).hexdigest()[:16],
        "source": "reddit",
        "kind": "post",
        "family": family,
        "query": query,
        "subreddit": sub,
        "city": CITY_SUBS.get(sub.lower()) or city_from_text(text),
        "title": p.get("title") or "",
        "text": (p.get("selftext") or "").strip(),
        "score": p.get("score"),
        "num_comments": p.get("num_comments"),
        "date": dt.datetime.utcfromtimestamp(p.get("created_utc", 0)).strftime("%Y-%m-%d"),
        "mentions_uc": bool(UC_RX.search(text)),
        "contaminated": bool(CONTAM.search(text)),
        "url": f"https://www.reddit.com{p.get('permalink', '')}",
        "_post_id": p["id"],
    }


def norm_comment(c, parent):
    body = (c.get("body") or "").strip()
    return {
        "id": hashlib.sha1(("rc" + c["id"]).encode()).hexdigest()[:16],
        "source": "reddit",
        "kind": "comment",
        "family": parent["family"],
        "query": parent["query"],
        "subreddit": parent["subreddit"],
        "city": parent["city"],
        "title": parent["title"],
        "text": body,
        "score": c.get("score"),
        "date": dt.datetime.utcfromtimestamp(c.get("created_utc", 0)).strftime("%Y-%m-%d"),
        "mentions_uc": bool(UC_RX.search(body)),
        "contaminated": parent["contaminated"],     # inherit: replies to a recruitment post are shaped by it
        "url": parent["url"],
        "parent_post": parent["_post_id"],
    }


def search_posts(sub, query, max_items=45, after="2023-01-01"):
    """Paginate backwards in time in small pages, because large pages time out on the archive."""
    out, before = [], None
    while len(out) < max_items:
        params = {"subreddit": sub, "query": query, "limit": SEARCH_PAGE,
                  "after": after, "sort": "desc"}
        if before:
            params["before"] = before
        page = get("posts/search", params, SEARCH_GAP)
        if not page:
            break
        out.extend(page)
        if len(page) < SEARCH_PAGE:
            break
        before = min(p["created_utc"] for p in page)
    return out[:max_items]


def comments_for(post_id, limit=100):
    return get("comments/search", {"link_id": post_id, "limit": limit}, COMMENT_GAP)


def save(name, rows):
    with open(os.path.join(RAW, name), "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def main(max_comment_threads=150):
    """Plan after the PM's redirect (Build Session Log S3): no city-by-city search.

    1. r/UrbanCompany: the whole sub, via cheap listing (no text search needed)
    2. National subs, TITLE search (measured ~4s vs ~7s and far fewer timeouts than full-text):
       UC names, competitor names, and home-maintenance needs
    3. Comments for the threads with real discussion
    """
    posts, seen = [], set()

    def take(batch, family, q):
        new = 0
        for p in batch:
            if p["id"] in seen:
                continue
            seen.add(p["id"]); new += 1
            posts.append(norm_post(p, family, q))
        return new

    # 1. the UC subreddit, whole thing
    for sub in ("UrbanCompany",):
        batch = get("posts/search", {"subreddit": sub, "limit": 100}, SEARCH_GAP)
        print(f"  r/{sub}: {take(batch, 'uc_mention', '(whole sub)')}", flush=True)

    # 2. national subs, title search
    national = ["AskIndia", "IndiaSpeaks", "IndianHomeowners", "india", "indianrealestate", "TwoXIndia"]
    uc_terms = ["urban company", "urbanclap"]
    competitor_terms = ["snabbit", "pronto", "yes madam", "justdial", "nobroker", "housejoy"]
    need_terms = ["plumber", "electrician", "ac service", "deep cleaning", "pest control", "maid"]

    def title_search(sub, term, depth=45):
        out, before = [], None
        while len(out) < depth:
            params = {"subreddit": sub, "title": term, "limit": SEARCH_PAGE, "after": "2023-01-01"}
            if before:
                params["before"] = before
            page = get("posts/search", params, SEARCH_GAP)
            if not page:
                break
            out.extend(page)
            if len(page) < SEARCH_PAGE:
                break
            before = min(p["created_utc"] for p in page)
        return out

    for sub in national:
        for term in uc_terms:
            print(f"  {sub:18s} UC   '{term}': {take(title_search(sub, term), 'uc_mention', term)}", flush=True)
        for term in competitor_terms:
            print(f"  {sub:18s} COMP '{term}': {take(title_search(sub, term, 30), 'competitor_mention', term)}", flush=True)
        save("reddit_posts.jsonl", posts)
    # need-without-UC: only the home-owner focused sub, where these questions actually get asked
    for term in need_terms:
        print(f"  IndianHomeowners NEED '{term}': {take(title_search('IndianHomeowners', term, 30), 'need_without_uc', term)}", flush=True)
    save("reddit_posts.jsonl", posts)

    print(f"\n  posts: {len(posts)}  (contaminated: {sum(p['contaminated'] for p in posts)})", flush=True)

    # 3. comments: where the substance lives. Skip contaminated threads entirely.
    candidates = [p for p in posts if not p["contaminated"] and (p.get("num_comments") or 0) >= 3]
    candidates.sort(key=lambda p: (p["family"] != "uc_mention", -(p.get("num_comments") or 0)))
    comments, cseen = [], set()
    todo = candidates[:max_comment_threads]
    for i, p in enumerate(todo, 1):
        for c in comments_for(p["_post_id"]):
            body = (c.get("body") or "").strip()
            if c["id"] in cseen or not body or body in ("[deleted]", "[removed]"):
                continue
            cseen.add(c["id"])
            comments.append(norm_comment(c, p))
        if i % 20 == 0:
            save("reddit_comments.jsonl", comments)
            print(f"  comments: {i}/{len(todo)} threads, {len(comments)} comments", flush=True)
    save("reddit_comments.jsonl", comments)
    print(f"  DONE comments: {len(comments)} from {len(todo)} threads", flush=True)


if __name__ == "__main__":
    main()
