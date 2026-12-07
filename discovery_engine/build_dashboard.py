#!/usr/bin/env python3
"""Build site/index.html: the public, read-only results page of the discovery engine.

One static file (no server, no tracking, no personal data). Shows: sources and volume, both bias fixes,
answers to each Part 1 question, interview check, golden-set score, and a search box over a sample of
customer quotes (reviewer names were never stored; phone numbers redacted).
"""
import collections, html, json, os, random, re, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "data")
SITE = os.path.join(HERE, "site"); os.makedirs(SITE, exist_ok=True)
J = lambda f: json.load(open(os.path.join(D, f)))
rep, th, eng, iv = J("corpus_report.json"), J("themes_results.json"), J("engine_results.json"), J("interview_vs_engine.json")
gold = J("golden_results.json") if os.path.exists(os.path.join(D, "golden_results.json")) else {"status": "pending"}
C = [json.loads(l) for l in open(os.path.join(D, "corpus.jsonl"), encoding="utf-8")]
tag = {json.loads(l)["id"]: json.loads(l) for l in open(os.path.join(D, "corpus_tagged.jsonl"))}
E = html.escape
PHONE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s-]?)?(?:\d[\s-]?){9,11}\d(?!\d)")

def table(head, rows):
    h = "".join(f"<th>{E(str(x))}</th>" for x in head)
    b = "".join("<tr>" + "".join(f"<td>{E(str(x))}</td>" for x in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>"

nb = rep["negativity_bias"]
src = rep["corpus_by_source"]
sections = []
sections.append(("Sources and volume", table(["Source", "Items in corpus"], [
    ["UC Google Play reviews", src.get("play_store", 0)], ["Competitor/substitute app reviews (15 apps)", src.get("competitor_play", 0)],
    ["Reddit posts + comments", src.get("reddit", 0)], ["Trustpilot (copied by hand; 1-star filter heavy)", src.get("trustpilot", 0)],
    ["UC filings: shareholder letters, earnings call, IPO prospectus (passages)", src.get("investor_doc", 0)],
    ["Other hand-collected", src.get("unknown_pending", 0)]]) +
    "<p>Not available: iOS App Store (Apple's public feed returns 0 reviews), YouTube comments (needs API key), Facebook/Instagram (login), "
    "complaint forums that block or opt out of AI crawlers. Recorded as gaps.</p>"))
sections.append(("Bias 1: angry people write more (negativity bias)", table(
    ["Stars", "Share of all 2.15M UC ratings", "Share of our review sample", "Weight per review"],
    [[s, f"{nb['all_ratings_share'][s]}%", f"{nb['our_uc_play_sample_share'][s]}%", nb["weight_per_star"][s]] for s in "12345"]) +
    "<p>Each review counts by how common its star rating really is. Every number below shows raw and corrected values.</p>"))
ww = eng["results"]["went_wrong"]
sections.append(("Bias 2: people who never came back leave no trace", "<ul>"
    "<li><b>Competitor reviews that mention UC</b> (115): people reviewing the app they moved to.</li>"
    f"<li><b>Need talk</b> ({rep['corpus_by_voice']['need_talk']:,} items): people talking about a home need without UC, showing who they turn to.</li>"
    "<li><b>UC's own cohort table</b> (IPO prospectus p407): every yearly cohort 2019 to 2023 falls to 0.60 to 0.84 of first-year spend in year 2. Covers all customers, including silent ones. Measures spend, not people.</li>"
    "<li><b>Interviews</b> with non-repeaters (see below).</li></ul>"))
sections.append(("Did something go wrong? (AI-trained model, cross-validated accuracy "
                 f"{int(100*eng['cv']['went_wrong']['accuracy'])}% vs {int(100*eng['cv']['went_wrong']['majority_baseline'])}% by guessing)",
                 table(["Went wrong", "Raw share of UC reviews", "Bias-corrected share"],
                       [[k, f"{v['raw_pct']}%", f"{v['weighted_pct']}%"] for k, v in ww.items()]) +
                 "<p>Raw, 39% of UC reviews describe a failure. Corrected for negativity bias, about 8%. Most customers had nothing go wrong, "
                 "so failures alone cannot explain the people who do not book again.</p>"))
sections.append(("What customers talk about (rule themes, v1)", table(
    ["Theme", "UC items", "Raw %", "Bias-corrected %", "% of matches that are 4-5 star"],
    [[r["theme"], r["uc_items"], r["raw_pct"], r["weighted_pct"], r["pct_matches_4_5_star"]] for r in th["themes"]])))
sections.append(("Who people turn to instead of UC", table(
    ["Where", "Need-talk items", "Competitor reviews mentioning UC", "UC customers"],
    [[r["where"], r["need_talk"], r["competitor_reviews_mentioning_uc"], r["uc_customers"]] for r in th["turn_to"]])))
bc = th["by_category_pct_of_items"]
keys = ["No-show / late / pro cancelled", "Poor or incomplete work", "Damage during service", "Overcharging / upsell / parts", "Same pro / continuity"]
sections.append(("By service category (% of that category's UC items)", table(
    ["Category", "Items"] + keys, [[c, v["items"]] + [v[k] for k in keys] for c, v in bc.items()])))
sg = eng["results"]["signals"]
sections.append(("What they expect after the job, and what triggers a need", table(
    ["Signal", "UC items", "Bias-corrected % (all)", "% when nothing went wrong"],
    [[k, v["uc_items"], v["weighted_pct_all"], v["weighted_pct_when_nothing_went_wrong"]] for k, v in sg.items()])))
se = eng["results"]["seasonal_pct_of_month_reviews"]
sections.append(("When needs arise: share of each month's reviews mentioning a category", table(
    ["Month", "AC", "Deep/bathroom cleaning", "Salon", "Reviews"], [[m, v["AC"], v["deep/bathroom cleaning"], v["salon"], v["n"]] for m, v in se.items()]) +
    "<p>AC peaks in April to May (10%) and falls to 0.7% by November: AC need is seasonal and arrives before summer.</p>"))
sections.append(("Interviews vs engine", table(
    ["Interview finding", "UC items", "Bias-corrected % of UC reviews", "% of matches 4-5 star"],
    [[k, v["uc_items_raw"], v["uc_play_weighted_share_pct"], v["share_of_play_matches_4_5_star_pct"]] for k, v in iv.items()]) +
    "<p>Findings that need a failure (no-show, damage, switching after a bad first job) are common in public reviews. "
    "The two that happen when the service went well, wanting the same pro again and going direct to that pro, are almost invisible "
    "publicly (0.10% and 0.05%) but came up in interviews: a happy customer who calls the pro directly has nothing to complain about.</p>"))
if gold.get("status") == "scored":
    g = table(["Field", "Items", "Agreement with my labels", "Kappa"], [[k, v["n"], f"{v['agreement_pct']}%", v["kappa"]] for k, v in gold["fields"].items()])
else:
    g = f"<p>Pending: {gold.get('labelled', 0)}/20 items hand-labelled.</p>"
g2 = J("golden_results_r2.json") if os.path.exists(os.path.join(D, "golden_results_r2.json")) else {"status": "pending"}
if g2.get("status") == "scored":
    g += "<h3>Round 2 (after fixes, fresh items)</h3>" + table(["Field", "Items", "Agreement with my labels", "Kappa"], [[k, v["n"], f"{v['agreement_pct']}%", v["kappa"]] for k, v in g2["fields"].items()])
else:
    g += "<p>Round 2 (after fixes, 20 fresh items): pending my labels.</p>"
sections.append(("Validation: golden set labelled by hand (round 1, then round 2 after fixes)", g))

# searchable quotes: up to 1,500 UC-customer items with 12+ words, mixed by star
random.seed(1)
uc = [r for r in C if r["voice"] in ("uc_customer", "switcher_signal") and len(r["text"].split()) >= 12]
by = collections.defaultdict(list)
for r in uc:
    by[(r["source"], r["rating"])].append(r)
quotes = []
for k, v in by.items():
    random.shuffle(v); quotes += v[:120]
quotes = quotes[:1500]
qdata = [{"s": r["source"], "r": r["rating"], "d": r["date"][:7],
          "w": tag.get(r["id"], {}).get("went_wrong", ""), "g": tag.get(r["id"], {}).get("theme_group", ""),
          "t": PHONE.sub("[phone removed]", " ".join(r["text"].split()))[:600]} for r in quotes]

body = "".join(f"<section><h2>{E(t)}</h2>{h}</section>" for t, h in sections)
page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Urban Company repeat-booking discovery engine</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:1100px;margin:auto;padding:16px;color:#1a1a1a}}
h1{{font-size:26px}}h2{{font-size:20px;margin-top:32px;border-bottom:2px solid #1F4E79}}
table{{border-collapse:collapse;width:100%;font-size:15px}}th,td{{border:1px solid #ccc;padding:6px 8px;text-align:left}}
th{{background:#1F4E79;color:#fff}}tr:nth-child(even){{background:#f4f6f9}}.q{{border-left:4px solid #1F4E79;padding:6px 10px;margin:8px 0;background:#f7f7f7}}
.meta{{color:#555;font-size:14px}}input,select{{font-size:16px;padding:6px;margin:4px}}</style></head><body>
<h1>Why customers do or do not book Urban Company again: discovery engine results</h1>
<p class="meta">Built from public data only. Updated {dt.date.today():%d %b %Y}. Reruns weekly via a scheduled job. Personal names were never stored; phone numbers are redacted.</p>
{body}
<section><h2>Search customer quotes</h2>
<p class="meta">A sample of {len(qdata):,} UC customer items, mixed across sources and star ratings. Type a word (e.g. "same person", "directly", "local", "warranty").</p>
<input id="q" placeholder="search text" oninput="go()"><select id="w" onchange="go()"><option value="">went wrong: any</option><option>yes</option><option>no</option></select>
<select id="s" onchange="go()"><option value="">any source</option><option>play_store</option><option>trustpilot</option><option>reddit</option><option>competitor_play</option></select>
<div id="n" class="meta"></div><div id="out"></div></section>
<script>const Q={json.dumps(qdata, ensure_ascii=False)};
function esc(x){{return x.replace(/[&<>]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;'}}[c]))}}
function go(){{const q=document.getElementById('q').value.toLowerCase(),w=document.getElementById('w').value,s=document.getElementById('s').value;
const m=Q.filter(x=>(!q||x.t.toLowerCase().includes(q))&&(!w||x.w==w)&&(!s||x.s==s));
document.getElementById('n').textContent=m.length+' matches';
document.getElementById('out').innerHTML=m.slice(0,60).map(x=>'<div class="q">'+esc(x.t)+'<div class="meta">'+x.s+' · '+(x.r?x.r+'★':'')+' · '+x.d+' · went wrong: '+x.w+' · '+x.g+'</div></div>').join('')}}go()</script>
</body></html>"""
open(os.path.join(SITE, "index.html"), "w", encoding="utf-8").write(page)
print("wrote", os.path.join(SITE, "index.html"), f"{len(page)//1024} KB")
