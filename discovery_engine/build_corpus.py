#!/usr/bin/env python3
"""Discovery engine, stage 2: build one unified corpus from every collector's output.

Input : data/raw/*.jsonl   Output: data/corpus.jsonl + data/corpus_report.json

What happens, in order (each step is counted in the report so nothing disappears silently):
 1. Load every source into one schema:
      id, source, voice, rating, date, text, mentions_uc, country, city, competitor_group, url, weight
    voice = who is speaking:
      uc_customer      a review/post about UC by someone who used it
      switcher_signal  a competitor review that mentions UC (often a person who moved away from UC)
      need_talk        a person talking about a home need with no UC mention (Reddit need threads,
                       competitor reviews without UC); shows what people do outside UC
      company          UC's own filings (investor letters, prospectus); not customer voice
 2. Drop what must never be counted:
      - platform AI summaries (Trustpilot "Created with AI", Google AI Mode)
      - manual items superseded by the full Trustpilot transcription
      - Reddit research-recruitment threads ("contaminated")
      - empty text, and Reddit [removed]/[deleted]
 3. Dedupe. App-store reviews (UC and competitor Play) dedupe on review id ONLY: many different people
    write the identical "good service", and removing those would delete happy customers and make the
    negativity bias worse (this happened once; see build log F6). Other sources dedupe on normalised
    text, because there the same post or comment can genuinely be copied twice.
 4. Negativity-bias weight for UC Play reviews:
      weight(star) = share of that star among ALL 2.15M ratings / share among reviews we hold.
    A 1-star review stands for fewer customers than a 5-star one. Raw counts are kept too; the report
    shows both, so the correction is visible rather than hidden.
    Trustpilot and Reddit get weight 1 and are flagged as "voice only, not for prevalence".
"""
import collections, hashlib, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "data", "raw")
OUT = os.path.join(HERE, "data", "corpus.jsonl")
REPORT = os.path.join(HERE, "data", "corpus_report.json")
report = collections.OrderedDict()


def load(name):
    p = os.path.join(RAW, name)
    return [json.loads(l) for l in open(p, encoding="utf-8")] if os.path.exists(p) else []


PHONE_RX = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")


def norm(t):
    return re.sub(r"\s+", " ", (t or "").lower()).strip()


def rec(r, source, voice, **kw):
    text = " ".join(x for x in [(r.get("title") or "").strip(), (r.get("text") or "").strip()] if x)
    text = PHONE_RX.sub("[phone removed]", text)
    base = dict(id=r.get("id") or hashlib.sha1((source + text).encode()).hexdigest()[:16],
                source=source, voice=voice, rating=r.get("rating"), date=r.get("date") or "",
                text=text, mentions_uc=r.get("mentions_uc") is True or r.get("mentions_uc") == "yes",
                country=r.get("country") or ("IN" if source in ("play_store", "competitor_play") else ""),
                city=r.get("city") or "", competitor_group=r.get("competitor_group") or "",
                competitor=r.get("competitor") or "", url=r.get("url") or "", weight=1.0)
    base.update(kw)
    return base


rows, dropped = [], collections.Counter()

# UC Play Store
for f in ("play_store.jsonl", "play_store_expansion.jsonl", "play_store_weekly.jsonl"):
    for r in load(f):
        rows.append(rec(r, "play_store", "uc_customer", sample_frame=r.get("sample_frame", "")))

# Competitor Play Store
for r in load("competitor_play.jsonl") + load("competitor_play_weekly.jsonl"):
    rows.append(rec(r, "competitor_play", "switcher_signal" if r.get("mentions_uc") else "need_talk"))

# Reddit posts and comments
for f in ("reddit_posts.jsonl", "reddit_comments.jsonl", "reddit_posts_weekly.jsonl", "reddit_comments_weekly.jsonl"):
    for r in load(f):
        if r.get("kind") == "empty_thread":
            continue
        if r.get("contaminated"):
            dropped["reddit: research-recruitment thread"] += 1
            continue
        if (r.get("text") or "").strip() in ("[removed]", "[deleted]"):
            dropped["reddit: removed/deleted"] += 1
            continue
        voice = "uc_customer" if r.get("mentions_uc") else "need_talk"
        rows.append(rec(r, "reddit", voice, subreddit=r.get("subreddit", ""), reddit_kind=r.get("kind", "")))

# Trustpilot (full manual transcription)
for r in load("trustpilot_manual.jsonl"):
    rows.append(rec(r, "trustpilot", "uc_customer", page_filter=r.get("page_filter", "")))

# Other hand-collected items
for r in load("manual_sources.jsonl"):
    if r.get("kind") == "platform_ai_summary":
        dropped["manual: platform AI summary (not customer voice)"] += 1
        continue
    if r.get("superseded"):
        dropped["manual: superseded by full Trustpilot set"] += 1
        continue
    rows.append(rec(r, r.get("platform") or "manual", "uc_customer", collected="manual"))

# UC filings
for r in load("investor_passages.jsonl"):
    rows.append(rec(r, "investor_doc", "company", doc=r.get("doc", ""), page=r.get("page")))

report["loaded_by_source"] = dict(collections.Counter(r["source"] for r in rows))

# drop empties, dedupe within voice
seen, kept = set(), []
for r in rows:
    n = norm(r["text"])
    if len(n) < 3:
        dropped["empty text"] += 1
        continue
    if r["source"] in ("play_store", "competitor_play"):
        key = ("id", r["source"], r["id"])
    else:
        key = (r["voice"], hashlib.sha1(n.encode()).hexdigest())
    if key in seen:
        dropped[f"duplicate text ({r['source']})"] += 1
        continue
    seen.add(key)
    kept.append(r)
report["dropped"] = dict(dropped)

# Scope (added 2026-12-07 after the PM's golden-set labels): the metric excludes InstaHelp, and some Reddit
# posts are not about home services at all (property, business promotion). Those are kept in the file but moved
# to their own voice so they are never counted. Rule: InstaHelp named, or a Reddit item with no home-service word.
INSTA = re.compile(r"\binsta ?(help|maid|pack|gold|super ?saver|service)\b|\binstahelp\b|\binstamaid\b|\binstant (workers?|helpers?|help)\b", re.I)
HOME = re.compile(r"\b(clean\w*|salon|wax\w*|facial|massage|spa|beautician|haircut|ac|a\.c|air ?condition\w*|repair\w*|"
                  r"plumb\w*|electrician|carpenter|paint\w*|pest|maid|helper|technician|service (person|man|professional)|"
                  r"fridge|washing machine|geyser|purifier|urban ?company|urban ?clap|\buc\b)", re.I)
scope = collections.Counter()
for r in kept:
    if r["voice"] == "company":
        continue
    if INSTA.search(r["text"]):
        r["voice"] = "out_of_scope_instahelp"; scope["InstaHelp (excluded from the metric)"] += 1
    elif r["source"] == "reddit" and not HOME.search(r["text"]):
        r["voice"] = "out_of_scope_off_topic"; scope["Reddit not about home services"] += 1
report["moved_out_of_scope"] = dict(scope)

# negativity-bias weights for UC Play reviews
listing = json.load(open(os.path.join(RAW, "play_listing.json")))
hist = listing["histogram"]                      # 1..5 star counts across all ratings
pop = {s + 1: hist[s] / sum(hist) for s in range(5)}
play = [r for r in kept if r["source"] == "play_store" and r["rating"] in (1, 2, 3, 4, 5)]
samp = collections.Counter(r["rating"] for r in play)
w = {s: pop[s] / (samp[s] / len(play)) for s in range(1, 6)}
for r in play:
    r["weight"] = round(w[r["rating"]], 4)
report["negativity_bias"] = {
    "all_ratings_share": {s: round(100 * pop[s], 1) for s in pop},
    "our_uc_play_sample_share": {s: round(100 * samp[s] / len(play), 1) for s in range(1, 6)},
    "weight_per_star": {s: round(w[s], 3) for s in w},
    "meaning": "weight<1 means that star is over-represented in our sample, so each review counts for less",
}

with open(OUT, "w", encoding="utf-8") as fh:
    for r in kept:
        fh.write(json.dumps(r, ensure_ascii=False) + "\n")
report["corpus_by_voice"] = dict(collections.Counter(r["voice"] for r in kept))
report["corpus_by_source"] = dict(collections.Counter(r["source"] for r in kept))
report["total"] = len(kept)
json.dump(report, open(REPORT, "w"), indent=1)
print(json.dumps(report, indent=1))
