# Urban Company repeat-booking discovery engine

Why do customers who had a completed Urban Company booking book again within 90 days, or not?
This engine reads public customer feedback at scale and turns it into comparable, bias-corrected evidence.

**Results page:** https://sid-ships-it.github.io/uc-discovery-engine/
**Re-run it yourself:** Actions tab → "weekly-discovery-run" → Run workflow. It also runs every Monday 09:00 IST.

## What it does

| Stage | Script | What happens |
|---|---|---|
| Collect | `collect_*.py`, `parse_trustpilot.py`, `add_manual.py` | Public sources only: UC Google Play reviews, 15 competitor/substitute apps, Reddit (Arctic Shift archive), Trustpilot (copied by hand; the site blocks bots), UC shareholder letters, earnings call and IPO prospectus |
| Combine | `build_corpus.py` | One schema; drops AI-written summaries, duplicates, removed posts; moves InstaHelp (excluded from the metric) and off-topic posts out of scope; redacts phone numbers |
| Bias 1 | `build_corpus.py` | Negativity bias: each Play review is weighted by its star rating's real share of all 2.15M UC ratings (1-star 2.9% of ratings but 35% of our sample) |
| Bias 2 | `build_corpus.py`, `themes.py` | Silent non-returners: competitor reviews that mention UC, "need talk" with no UC mention, UC's cohort table, interviews |
| Themes (AI) | `data/ai_labels_*.jsonl`, `classify.py` | AI agents labelled a 360-item stratified sample against a codebook; a text classifier learned from those labels and tags every item. Rare signals use keyword rules |
| Check | `test_interview_findings.py` | Tests each interview finding against the corpus |
| Validate | `score_golden.py` | Agreement with a hand-labelled golden set (two rounds, 20 items each) |
| Publish | `build_dashboard.py` | Builds `site/index.html` |

Run everything: `python3 discovery_engine/run_engine.py` (add `--collect` to fetch new Play reviews first).

## Privacy
Public data only. Reviewer names were never stored; phone numbers are redacted. No logged-in Urban Company pages or the app were accessed. Sites that block bots or opt out of AI crawlers were respected and recorded as gaps.
