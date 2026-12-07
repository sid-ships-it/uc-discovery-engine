#!/usr/bin/env python3
"""Discovery engine, stage 1c: Urban Company public investor documents.

Source: shareholder letters and earnings-call transcripts that UC files with NSE/BSE under SEBI
Regulation 30. These are public regulatory filings, hosted on the exchange announcements bucket.

These matter for a reason the reviews cannot supply: they are the only source that speaks for the
customers who never write a review. Company disclosures on repeat rate, frequency and cohort
behaviour describe the whole base, so they anchor the survivorship-bias correction.

Output:
  data/raw/investor/<file>.pdf
  data/raw/investor_docs.jsonl          one record per page of text
  data/raw/investor_passages.jsonl      passages that mention retention / repeat / frequency
"""
import json, os, re, io, hashlib
import requests
from pypdf import PdfReader

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "data", "raw")
INV = os.path.join(RAW, "investor")
os.makedirs(INV, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (academic product research)"}

B = "https://nse-bse-announcements.s3.ap-south-1.amazonaws.com/urbanco/"
DOCS = [
    ("Q2 FY27 shareholder letter", "2026-10-16", B + "URBANCO_16102026160706_Urban_Company_Shareholders_Letter_Q2_FY27.pdf"),
    ("Q2 FY27 media release",      "2026-10-16", B + "URBANCO_16102026161112_Urban_Company_Q2_FY27_results_Media_release.pdf"),
    ("Q1 FY27 shareholder letter", "2026-07-31", B + "URBANCO_31072026160303_Urban_Company_Shareholders_Letter_Q1_FY27.pdf"),
    ("Q1 FY27 earnings call transcript", "2026-07-31", B + "URBANCO_02082026165817_UrbanCompany_Transcript_July312026.pdf"),
    ("Q4 FY26 shareholder letter + results", "2026-05-08", B + "URBANCO_08052026153731_Urban_Company_Shareholders_Letter_and_Results_Q4_FY26.pdf"),
    ("Q3 FY26 shareholder letter", "2026-01-23", "https://files.tijorifinance.com/insight/india/58974/Investor%20Presentation/IP-Jan26.pdf"),
]

KEY = re.compile(
    r"repeat|retention|retain|cohort|frequency|re-?order|re-?book|returning|lifetime|"
    r"churn|habit|engag|monthly transacting|annual transacting|NPS|net promoter|"
    r"wallet share|share of wallet|subscription|plus member|native|InstaHelp",
    re.I)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def main():
    pages, passages = [], []
    for title, date, url in DOCS:
        fn = os.path.join(INV, slug(title) + ".pdf")
        if not os.path.exists(fn):
            try:
                r = requests.get(url, headers=UA, timeout=60)
                r.raise_for_status()
                open(fn, "wb").write(r.content)
            except Exception as e:
                print(f"  FAILED {title}: {e}")
                continue
        try:
            reader = PdfReader(fn)
        except Exception as e:
            print(f"  unreadable {title}: {e}")
            continue
        n_hits = 0
        for i, pg in enumerate(reader.pages, 1):
            txt = (pg.extract_text() or "").strip()
            if not txt:
                continue
            pages.append({"doc": title, "date": date, "page": i, "url": url, "text": txt})
            # paragraph-ish split, keep passages that talk about retention behaviour
            for para in re.split(r"\n\s*\n|(?<=[.!?])\s{2,}", txt):
                para = " ".join(para.split())
                if len(para) < 60 or not KEY.search(para):
                    continue
                n_hits += 1
                passages.append({
                    "id": hashlib.sha1((title + str(i) + para[:60]).encode()).hexdigest()[:16],
                    "source": "investor_doc", "doc": title, "date": date, "page": i,
                    "url": url, "text": para,
                    "keywords": sorted({m.group(0).lower() for m in KEY.finditer(para)}),
                })
        print(f"  {title:42s} pages {len(reader.pages):>3}  retention passages {n_hits}")

    with open(os.path.join(RAW, "investor_docs.jsonl"), "w", encoding="utf-8") as fh:
        for p in pages:
            fh.write(json.dumps(p, ensure_ascii=False) + "\n")
    with open(os.path.join(RAW, "investor_passages.jsonl"), "w", encoding="utf-8") as fh:
        for p in passages:
            fh.write(json.dumps(p, ensure_ascii=False) + "\n")
    print(f"\n  {len(pages)} pages, {len(passages)} retention-relevant passages")


if __name__ == "__main__":
    main()
