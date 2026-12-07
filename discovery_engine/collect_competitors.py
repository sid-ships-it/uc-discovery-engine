#!/usr/bin/env python3
"""Discovery engine, stage 1d: competitor and substitute app reviews (Google Play, public).

Added at the PM's direction (Build Session Log S3): "check all the competitors' data, maybe we find
something there that answers our questions."

Why competitor reviews matter for THIS metric:
  A customer who quietly stops using Urban Company does not review Urban Company again. They leave no
  trace on UC's own listing. But when the next need comes up, they use something else, and some of them
  review THAT. So competitor and substitute listings are one of the few public places where UC's silent
  non-returners become visible. This is the main counterweight to survivorship bias.

Competitors are grouped by the question each one answers:

  direct        same multi-category model as UC           -> what else do UC-type customers try
  instant_help  10-minute house help (InstaHelp's rivals) -> excluded from the metric, but shows the
                                                             frequency habit UC's core categories lack
  salon         salon-at-home specialists                 -> category-level switching for beauty
  directory     find-a-local-provider directories         -> the "local guy" route, outside any platform
  society       residential-society apps                  -> the building / WhatsApp-group route
  brand_direct  appliance brands' own service apps        -> going to the manufacturer instead (RO, AC)

Every review is flagged mentions_uc. Reviews on a competitor's listing that name Urban Company are
the highest-value records: people comparing the two in their own words.
"""
import json, os, re, time, hashlib, datetime as dt
from google_play_scraper import reviews, Sort

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "data", "raw")
os.makedirs(RAW, exist_ok=True)

COMPETITORS = [
    # (app_id, name, group, n_newest)
    ("com.hometriangle.consumer",                  "HomeTriangle",            "direct",       1500),
    ("com.nobroker.homeservices",                  "NoBroker Home Services",  "direct",       1500),
    ("com.grownext.homeneedprouserapp",            "Home Needs Pro",          "direct",        800),
    ("com.cleanfanatics",                          "Clean Fanatics",          "direct",        800),
    ("com.knockman",                               "Knockman",                "direct",        800),
    ("com.snabbit.customer",                       "Snabbit",                 "instant_help", 2000),
    ("com.company.pronto",                         "Pronto",                  "instant_help", 2000),
    ("yesmadamservices.app.com.yesmadamservices",  "YesMadam",                "salon",        2000),
    ("salon.look.ui",                              "GetLook",                 "salon",        1000),
    ("com.urbanculture.hys",                       "Urban Culture",           "salon",        1000),
    ("com.justdial.search",                        "Justdial",                "directory",    2000),
    ("sulekha.yellowpages.lcf",                    "Sulekha",                 "directory",    1500),
    ("com.app.nobrokerhood",                       "NoBrokerHood",            "society",      2000),
    ("com.efl.eurekaforbes",                       "Eureka Forbes Aquaguard", "brand_direct", 1500),
    ("com.sar.livsaath",                           "Livpure Service",         "brand_direct",  800),
]

UC_RX = re.compile(r"urban\s?company|urbanclap|urban\s?clap|\bu\.?c\.?\b", re.I)


def collect(app_id, name, group, n):
    out, token, got, seen = [], None, 0, set()
    while got < n:
        try:
            batch, token = reviews(app_id, lang="en", country="in", sort=Sort.NEWEST,
                                   count=min(200, n - got), continuation_token=token)
        except Exception as e:
            print(f"    {name}: stopped ({type(e).__name__})")
            break
        if not batch:
            break
        for r in batch:
            k = r.get("reviewId")
            if not k or k in seen:
                continue
            seen.add(k); got += 1
            text = r.get("content") or ""
            at = r.get("at")
            out.append({
                "id": hashlib.sha1(("cp" + k).encode()).hexdigest()[:16],
                "source": "competitor_play",
                "competitor": name,
                "competitor_group": group,
                "app_id": app_id,
                "rating": int(r.get("score") or 0),
                "text": text,
                "date": at.strftime("%Y-%m-%d") if isinstance(at, dt.datetime) else "",
                "thumbs_up": r.get("thumbsUpCount", 0),
                "mentions_uc": bool(UC_RX.search(text)),
                "url": f"https://play.google.com/store/apps/details?id={app_id}",
            })
        time.sleep(0.8)
        if token is None:
            break
    return out


def main():
    allrows = []
    for app_id, name, group, n in COMPETITORS:
        rows = collect(app_id, name, group, n)
        uc = sum(r["mentions_uc"] for r in rows)
        print(f"  {group:12s} {name:24s} reviews {len(rows):>5}   mention UC {uc:>3}", flush=True)
        allrows.extend(rows)
        with open(os.path.join(RAW, "competitor_play.jsonl"), "w", encoding="utf-8") as fh:
            for r in allrows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"\n  total {len(allrows)} competitor reviews, {sum(r['mentions_uc'] for r in allrows)} mention UC")


if __name__ == "__main__":
    main()
