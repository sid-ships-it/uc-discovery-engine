#!/usr/bin/env python3
"""Parse raw text copied from Urban Company's Trustpilot pages into clean review records.

Why: Trustpilot blocks automated access (HTTP 403), so the PM copies pages by hand. This turns that
copied text into one record per review WITHOUT retyping anything, so customer words stay exactly as
written. Run it on a saved .txt file:

    python3 parse_trustpilot.py data/raw/manual/trustpilot_<date>.txt

What it does
  - finds each review by its header: name / country / "N review(s)" / date / "Rated X out of 5 stars"
  - keeps country, date, star rating, title and body text
  - DROPS the reviewer's name (not needed for analysis)
  - REDACTS phone numbers, emails and invoice numbers inside the text
  - flags reviews that still name a person after "Mr/Ms" so they are never quoted with the name
  - removes page furniture (Useful, Share, Advertisement, Top mentions...)
  - deduplicates on the text, and keeps the longer copy if one is a cut-off version of another
  - converts "7 days ago" to a date using the day the page was copied (--copied-on)
Output: data/raw/trustpilot_manual.jsonl (rewritten each run from all saved .txt files given)
"""
import argparse, datetime as dt, hashlib, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "raw", "trustpilot_manual.jsonl")

JUNK = {"Useful", "Share", "Advertisement", "Reset", "Search by keyword...", "Top mentions",
        "See if a website is trustworthy without leaving the page", "How Trustpilot labels reviews",
        "The Trustpilot Experience", "We're open to all", "We fight fake reviews", "Back", ","}
TOPIC = {"Service", "Staff", "Customer service", "Booking process", "Complaint", "Payment",
         "Cancellation", "Product", "Warning", "Price", "1-star", "2-star", "3-star", "4-star", "5-star"}
RATED = re.compile(r"^Rated ([1-5]) out of 5 stars$")
DATE = re.compile(r"^(Updated )?((\d+) (day|days|hour|hours) ago|[A-Z][a-z]{2} \d{1,2}, \d{4})$")
COUNTRY = re.compile(r"^[A-Z]{2}$")
NREV = re.compile(r"^\d+ reviews?$")
PHONE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s-]?)?(?:\d[\s-]?){9,11}\d(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
INVOICE = re.compile(r"\b(invoice|booking)\s*(number|no\.?|id)\s*[:#]?\s*[A-Z]*\d{6,}\b", re.I)
HONORIFIC = re.compile(r"\b(Mr|Ms|Mrs|Miss)\.?\s+[A-Z][a-z]+", re.U)
UC = re.compile(r"urban\s?company|urban\s?clap|urbanclap|\bUC\b|native", re.I)


def to_date(s, copied_on):
    s = s.replace("Updated ", "")
    m = re.match(r"(\d+) (day|days|hour|hours) ago", s)
    if m:
        days = int(m.group(1)) if m.group(2).startswith("day") else 0
        return (copied_on - dt.timedelta(days=days)).isoformat(), True
    return dt.datetime.strptime(s, "%b %d, %Y").date().isoformat(), False


def parse(text, copied_on, src):
    lines = [l.rstrip() for l in text.replace("\r", "").split("\n")]
    heads = [i for i, l in enumerate(lines) if RATED.match(l.strip())]
    out = []
    for k, i in enumerate(heads):
        # header sits just above "Rated": [name] [country] [•] [N reviews] [date]
        date_i = i - 1
        while date_i > 0 and not lines[date_i].strip():
            date_i -= 1
        dline = lines[date_i].strip()
        if not DATE.match(dline):
            continue
        country = ""
        for j in range(date_i - 1, max(-1, date_i - 6), -1):
            if COUNTRY.match(lines[j].strip()):
                country = lines[j].strip(); break
        # body runs until the next review's header block
        end = heads[k + 1] if k + 1 < len(heads) else len(lines)
        if k + 1 < len(heads):
            j = end - 1
            while j > i and not NREV.match(lines[j].strip()):
                j -= 1
            end = max(i + 1, j - 3)       # back up over name / country / bullet
        body = []
        for l in lines[i + 1:end]:
            t = l.strip()
            if not t or t in JUNK or t in TOPIC or t == "•" or re.fullmatch(r"\d+", t):
                continue
            if t.startswith(("Companies on Trustpilot", "Created with AI", "Reviews shaping")):
                continue
            body.append(t)
        if not body:
            continue
        title = body[0]
        rest = body[1:]
        if rest and rest[0].rstrip("…").strip() and rest[0].startswith(title.rstrip("…").strip()[:40]):
            pass  # title is the cut-off first line of the body; keep body as-is
        else:
            rest = body          # title not repeated: keep it as part of the text
        txt = " ".join(rest).strip()
        txt = EMAIL.sub("[email removed]", txt)
        txt = INVOICE.sub("[id removed]", txt)
        txt = PHONE.sub("[phone removed]", txt)
        date, approx = to_date(dline, copied_on)
        out.append({
            "source": "trustpilot", "collected": "manual", "kind": "review",
            "rating": int(RATED.match(lines[i].strip()).group(1)), "country": country,
            "date": date, "date_approx": approx, "title": title.rstrip("…").strip(), "text": txt,
            "mentions_uc": bool(UC.search(title + " " + txt)) or "unclear",
            "names_person": bool(HONORIFIC.search(txt)), "file": os.path.basename(src),
            "page_filter": "1-star only" if "1star" in os.path.basename(src) else "2/3/5-star filter",
            "url": "https://www.trustpilot.com/review/www.urbancompany.com",
        })
    return out


ap = argparse.ArgumentParser()
ap.add_argument("files", nargs="+")
ap.add_argument("--copied-on", default=dt.date.today().isoformat())
a = ap.parse_args()
copied_on = dt.date.fromisoformat(a.copied_on)

recs = []
for f in a.files:
    recs += parse(open(f, encoding="utf-8").read(), copied_on, f)

# dedupe: same text, or one is a cut-off prefix of the other -> keep the longer
norm = lambda t: re.sub(r"[^a-z0-9 ]", "", re.sub(r"\s+", " ", t.lower())).strip()
recs.sort(key=lambda r: -len(r["text"]))
kept = []
for r in recs:
    n = norm(r["text"]).rstrip(".")
    # a cut-off copy counts as a duplicate only if it is long enough to be distinctive (40+ chars);
    # short texts ("Unreliable service") must match exactly, or two different people get merged
    def same(k):
        kn = norm(k["text"]).rstrip(".")
        if k["rating"] != r["rating"]:
            return False
        return kn == n or (len(n) >= 40 and kn.startswith(n[:120]))
    if any(same(k) for k in kept):
        continue
    r["id"] = hashlib.sha1(("tp" + n).encode()).hexdigest()[:16]
    kept.append(r)
kept.sort(key=lambda r: r["date"], reverse=True)

with open(OUT, "w", encoding="utf-8") as fh:
    for r in kept:
        fh.write(json.dumps(r, ensure_ascii=False) + "\n")

from collections import Counter
print(f"parsed {len(recs)} review blocks -> {len(kept)} unique reviews -> {OUT}")
print("  stars:", dict(sorted(Counter(r['rating'] for r in kept).items())))
print("  country:", dict(Counter(r['country'] for r in kept).most_common()))
d = sorted(r["date"] for r in kept); print(f"  dates: {d[0]} to {d[-1]}" if d else "")
print("  phone/email/id redactions:", sum(("[phone removed]" in r["text"]) or ("[email removed]" in r["text"])
                                          or ("[id removed]" in r["text"]) for r in kept))
print("  still names a person after Mr/Ms (never quote these with the name):", sum(r["names_person"] for r in kept))
