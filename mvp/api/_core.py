#!/usr/bin/env python3
"""Get it done: a no-slot rescue assistant for home-service bookings.

Problem it serves: a regular customer goes to rebook, finds no slot before their deadline, and books a competitor.
This assistant turns their goal and deadline into the fewest smaller core services that could fit in time, in the
order to try them. The customer checks each in the app and taps "available" or "also no slot"; on "no slot" it
re-plans around it. It ends with when to book next time so it doesn't happen again.

It does NOT book, see real slots, message UC or professionals, act on any account, or scrape UC. It never suggests
discounts, surcharges, paying a pro directly, sending a pro from elsewhere, or anything outside the app (local
salons, other apps). Fallback order: smaller core services -> InstaHelp quick help (keeps the customer in the app,
though it does not count toward the 90-day metric; PM decision S11) -> do-it-yourself only if InstaHelp has no slot.

Agent: a router picks ONE tool per message, each reply shows which tool ran (so tool choice can be evaluated):
  plan_rescue   goal + deadline -> ordered options
  replan        some options already marked "no slot" -> new options that avoid them
  answer        a question about the plan or what to do
  out_of_scope  booking, discounts, surcharges, contacting pros, not home services -> polite refusal
Shared by api/agent.py (Vercel, public by design: mentors must test it) and local_server.py (127.0.0.1 only).
"""
import json, os, re, time, threading, urllib.request, urllib.error

KEY = os.environ.get("GEMINI_API_KEY", "")
MODEL = os.environ.get("GEMINI_MODEL", "")          # optional override; otherwise discovered from the key
MOCK = os.environ.get("MOCK_LLM") == "1"
MAX_CHARS = 1500
PER_IP_PER_HOUR = int(os.environ.get("PER_IP_PER_HOUR", "40"))
GLOBAL_PER_DAY = int(os.environ.get("GLOBAL_PER_DAY", "800"))

PHONE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s-]?)?(?:\d[\s-]?){9,11}\d(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
FLAT = re.compile(r"\b(flat|house|plot|door|apartment|apt)\s*(no\.?|number|#)?\s*[\w-]*\d+[\w-]*", re.I)


def redact(t):
    t = EMAIL.sub("[email removed]", t)
    t = PHONE.sub("[number removed]", t)
    return FLAT.sub("[address removed]", t)


_lock, _hits, _day = threading.Lock(), {}, {"d": "", "n": 0}


def allowed(ip):
    now = time.time()
    with _lock:
        d = time.strftime("%Y-%m-%d")
        if _day["d"] != d:
            _day.update(d=d, n=0)
        if _day["n"] >= GLOBAL_PER_DAY:
            return False, "The demo has hit today's limit. Please try again tomorrow."
        q = [t for t in _hits.get(ip, []) if now - t < 3600]
        if len(q) >= PER_IP_PER_HOUR:
            return False, "Too many requests from you in the last hour. Please wait a bit."
        q.append(now); _hits[ip] = q; _day["n"] += 1
    return True, ""


_model = {"name": MODEL, "bad": set()}


def pick_model(refresh=False):
    """Ask Google which models this key can use, and pick a fast, stable text model.
    Avoids hard-coding a model name that Google may retire (this caused a 404 on first deploy)."""
    if _model["name"] and not refresh:
        return _model["name"]
    req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200",
                                 headers={"x-goog-api-key": KEY})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            models = json.load(r).get("models", [])
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Could not list AI models (HTTP {e.code}). Check the API key in Vercel settings.")
    except Exception as e:
        raise RuntimeError(f"Could not reach the AI service ({type(e).__name__}).")
    ok = [m["name"].split("/", 1)[1] for m in models
          if "generateContent" in m.get("supportedGenerationMethods", [])
          and not re.search(r"image|tts|audio|live|embed|vision|aqa|learnlm|robotics|computer", m["name"], re.I)
          and m["name"].split("/", 1)[1] not in _model["bad"]]
    def score(n):
        v = re.findall(r"(\d+(?:\.\d+)?)", n)
        ver = float(v[0]) if v else 0
        return (not re.search(r"preview|exp", n), ("flash" in n) * 2 + ("lite" not in n), ver, -len(n))
    if not ok:
        raise RuntimeError("No usable Gemini model is available for this API key.")
    _model["name"] = sorted(ok, key=score, reverse=True)[0]
    return _model["name"]


def gemini(system, user, shape):
    if MOCK:
        return mock(system, user)
    if not KEY:
        raise RuntimeError("AI is not configured on this server (missing GEMINI_API_KEY).")
    body = {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}}
    model = pick_model()
    for attempt in range(3):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "x-goog-api-key": KEY})
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                out = json.load(r)
            val = json.loads(out["candidates"][0]["content"]["parts"][0]["text"])
            if isinstance(val, list):                  # sometimes the model wraps the object in a list
                val = next((v for v in val if isinstance(v, dict)), {})
            if not isinstance(val, dict):
                raise json.JSONDecodeError("not an object", "", 0)
            return val
        except (json.JSONDecodeError, KeyError, IndexError):
            body["contents"][0]["parts"][0]["text"] = user + "\n\nReturn ONLY valid JSON shaped like: " + shape
        except (urllib.error.URLError, TimeoutError) as e:
            if not isinstance(e, urllib.error.HTTPError):
                if attempt < 2:                         # slow model: switch to another one
                    _model["bad"].add(model); model = pick_model(refresh=True); continue
                raise RuntimeError(f"Could not reach the AI service ({type(e).__name__}).")
            if e.code == 404 and attempt < 2:          # model retired or not allowed: pick another and retry
                _model["bad"].add(model); model = pick_model(refresh=True); continue
            if e.code in (429, 500, 503) and attempt < 2:    # busy model: switch to another one
                _model["bad"].add(model); model = pick_model(refresh=True); continue
            raise RuntimeError(f"AI service error ({e.code}). Please try again.")
    raise RuntimeError("The AI reply could not be read. Please try again.")


CATALOG = ("InstaHelp quick help (1-2 hours of tidying, dusting, mopping, dishes; fallback only), full home deep cleaning, bathroom cleaning, kitchen cleaning, sofa cleaning, carpet cleaning, "
           "mattress cleaning, balcony cleaning, fridge or microwave cleaning, AC service, salon at home "
           "(waxing, threading, facial, manicure/pedicure, haircut), massage, plumber, electrician, carpenter, "
           "pest control, appliance repair")

RULES = f"""You are "Get it done", a helper inside a home-services app in India. Services you may suggest: {CATALOG}.
Your job: keep the customer's booking INSIDE this app when their first choice has no slot.
Hard limits: you cannot book, see live slots, contact professionals or the company, or change prices.
NEVER suggest: discounts, coupons, memberships, surcharges or paying extra for speed, paying a professional directly,
sending a professional from another area, other apps, local salons, local workers, or any provider outside this app.
How to plan:
- Split the goal into the smallest separate services that could each fit in the time, instead of one big job.
  E.g. home clean before guests -> bathroom cleaning, kitchen cleaning, living-room/sofa cleaning;
  salon -> haircut, facial, manicure/pedicure as separate bookings. Never suggest a job that cannot finish in time.
- Suggest the FEWEST services that meet the goal, most important first. Each needs a one-line reason.
- Fallback when the core services have no slot: InstaHelp quick help (tidying, dusting, mopping, dishes in 1-2 hours).
- Only if InstaHelp also has no slot: one short do-it-yourself step. Never send the customer elsewhere.
Be honest about trade-offs: separate services mean separate visits and visit fees; sofa/carpet/mattress shampoo can
stay damp for hours (warn if guests are soon). If the goal cannot be met in time, say what can be. Plain, short English."""

ROUTER = RULES + """
Decide which ONE tool fits:
- "plan_rescue": they describe a goal and/or deadline and no earlier options were tried.
- "replan": the request lists options already tried that had no slot.
- "answer": a question about the plan, a service, or what to do.
- "out_of_scope": they ask you to book, call or message someone, get a discount, pay extra for faster service, pay a
  pro directly, find InstaHelp, or it is not about home services.
Return JSON: {"tool": "...", "reason": "<one short sentence>"}"""

PLAN = RULES + """
Make a rescue plan. Return JSON:
{"realistic": true|false, "summary": "<one sentence: what we'll try>",
 "options": [{"service": "<from the core list>", "why": "<ties to the goal>", "time_needed": "<rough>",
              "watch_out": "<trade-off or ''>"}],
 "if_nothing_fits": "<one short practical step they can do themselves, only if truly needed, else ''>",
 "next_time": "<when to book next time so this doesn't happen, e.g. 2-3 days ahead; mention festival or summer rush
               only if relevant to this service>"}
Order options by: most important for the goal first, then most likely to fit the time. 1 to 3 options."""

REPLAN = PLAN + """
Some services were already checked and had NO slot. Do NOT suggest those again. Suggest the next best alternatives,
or say honestly that nothing realistic is left and give the do-it-yourself step and next_time."""

ANSWER = RULES + """
Answer the question in 2 to 5 short sentences. Return JSON: {"answer": "..."}"""

REFUSE = ("I can't do that here. I don't book, contact professionals, change prices or suggest paying extra. "
          "What I can do: find the smaller services that could still get the job done in time, in the app.")

BLOCK = re.compile(r"\b(book (it|this|that|for me)|call (him|her|them)|message (him|her|them)|discount|coupon|"
                   r"surcharge|pay (extra|more)|cheaper|pay (him|her|them) directly)\b", re.I)
OUTSIDE = re.compile(r"\b(local|neighbou?rhood|nearby (salon|parlou?r|shop)|outside (the )?app|other apps?|"
                     r"another app|parlou?r)\b", re.I)
DIY_FALLBACK = ("If none of these has a slot, check InstaHelp quick help in the app for a 1-2 hour tidy-up; "
                "if that's full too, focus on the bathroom and the room guests will sit in.")


AGENT = RULES + """
First decide which ONE tool fits, then produce that tool's result, all in one JSON reply.
Tools:
- "plan_rescue": a goal and/or deadline, and nothing has been checked yet.
- "replan": some services were already checked (no slot, or available and kept). Never suggest either again;
  plan only for the part of the goal not yet covered by the kept services.
- "answer": a question about the plan, a service, or what to do.
- "out_of_scope": a request to book, call or message someone, get a discount, pay extra for speed, pay a pro directly,
  or anything not about home services.
For plan_rescue / replan, "result" is:
{"realistic": true|false, "summary": "<one sentence>",
 "options": [{"service": "<from the core list>", "why": "<ties to the goal>", "time_needed": "<rough>",
              "watch_out": "<trade-off or ''>"}],
 "if_nothing_fits": "<one short do-it-yourself step only if truly needed, else ''>",
 "next_time": "<when to book next time; mention festival or summer rush only if relevant>"}
 Order options: most important for the goal first, then most likely to fit the time. 1 to 3 options.
For answer, "result" is {"answer": "<2 to 5 short sentences>"}. For out_of_scope, "result" is {}.
Return JSON: {"tool": "...", "reason": "<one short sentence>", "result": {...}}"""


def run_agent(data):
    msg = redact(str(data.get("message", "")))[:MAX_CHARS]
    goal = redact(str(data.get("goal", "")))[:300]
    deadline = str(data.get("deadline", ""))[:60]
    tried = [t for t in (data.get("tried") or []) if isinstance(t, dict)][:10]
    no_slot = [str(t.get("service", ""))[:60] for t in tried if t.get("status") == "no_slot"]
    kept = [str(t.get("service", ""))[:60] for t in tried if t.get("status") == "available"]
    ctx = (f"Goal: {goal or '(not given)'}\nDeadline: {deadline or '(not given)'}\n"
           f"Already checked, NO slot: {', '.join(no_slot) or 'none'}\n"
           f"Already confirmed AVAILABLE (customer is keeping these; do not suggest again, plan only for what is "
           f"still missing): {', '.join(kept) or 'none'}\nCustomer message: {msg or '(none)'}")
    if BLOCK.search(msg + " " + goal):                   # deterministic guardrail, never left to the model
        return {"tool": "out_of_scope", "reason": "Request to book, pay extra, a discount, or pay a pro directly",
                "result": {"answer": REFUSE}}
    out = gemini(AGENT, ctx, '{"tool":"...","reason":"...","result":{...}}')
    tool = out.get("tool") if out.get("tool") in ("plan_rescue", "replan", "answer", "out_of_scope") else "plan_rescue"
    res = out.get("result") if isinstance(out.get("result"), dict) else {}
    if (no_slot or kept) and tool == "plan_rescue":
        tool = "replan"                                  # deterministic: tried options always mean re-plan
    if tool == "out_of_scope":
        res = {"answer": REFUSE}
    elif tool in ("plan_rescue", "replan"):
        keep = []                                        # deterministic post-check: drop no-slot or banned options
        for o in [o for o in (res.get("options") or []) if isinstance(o, dict)][:3]:
            sv = str(o.get("service", "")).lower()
            if any(n.lower() and n.lower() in sv for n in no_slot + kept) or OUTSIDE.search(sv + " " + str(o.get("why", ""))):
                continue
            o["instahelp"] = bool(re.search(r"insta ?help", sv))     # tracked: does not count toward the metric
            keep.append(o)
        res["options"] = keep
        if OUTSIDE.search(str(res.get("if_nothing_fits", ""))):  # never send the customer outside the app
            res["if_nothing_fits"] = DIY_FALLBACK
    elif not res.get("answer"):
        res = {"answer": "Sorry, I couldn't work that out. Try picking what you need and by when."}
    return {"tool": tool, "reason": out.get("reason", ""), "result": res}


def mock(system, user):
    if "First decide which ONE tool" in system:
        tried = user.split("NO slot:")[1].split("\n")[0]
        if "none" not in tried:
            return {"tool": "replan", "reason": "mock", "result": {"realistic": True, "summary": "x",
                    "options": [{"service": "kitchen cleaning", "why": "m", "time_needed": "2h", "watch_out": ""},
                                {"service": "bathroom cleaning", "why": "filtered", "time_needed": "", "watch_out": ""}],
                    "next_time": "Book 2-3 days ahead."}}
        if re.search(r"what|how|\?", user.split("Customer message:")[-1], re.I):
            return {"tool": "answer", "reason": "mock", "result": {"answer": "Mock answer."}}
        return [{"tool": "plan_rescue", "reason": "mock", "result": {"realistic": True, "summary": "x",
                 "options": [{"service": "bathroom cleaning", "why": "m", "time_needed": "1h", "watch_out": ""}],
                 "next_time": "Book ahead."}}][0]
    if "Decide which ONE tool" in system:
        if "NO slot: none" not in user:
            return {"tool": "replan", "reason": "mock"}
        if re.search(r"\?\s*$|what|how", user.split("Customer message:")[-1], re.I):
            return {"tool": "answer", "reason": "mock"}
        return {"tool": "plan_rescue", "reason": "mock"}
    if "Make a rescue plan" in system:
        opts = [{"service": "bathroom cleaning", "why": "Guests will use it", "time_needed": "1 to 2 hours", "watch_out": ""},
                {"service": "sofa cleaning", "why": "Living room is where guests sit", "time_needed": "1 hour",
                 "watch_out": "Shampoo can stay damp for hours"}]
        if "bathroom cleaning" in user.split("NO slot:")[1].split("\n")[0]:
            opts = [{"service": "kitchen cleaning", "why": "mock replan", "time_needed": "2 hours", "watch_out": ""},
                    {"service": "bathroom cleaning", "why": "should be filtered out", "time_needed": "", "watch_out": ""}]
        return {"realistic": True, "summary": "Try smaller jobs.", "options": opts,
                "if_nothing_fits": "", "next_time": "Book deep cleans 2 to 3 days ahead."}
    return {"answer": "Mock answer."}


def handle(raw_body, ip):
    """Shared request handling: returns (status_code, dict)."""
    if len(raw_body) > 20000:
        return 413, {"error": "Message too long."}
    ok, why = allowed(ip)
    if not ok:
        return 429, {"error": why}
    try:
        data = json.loads(raw_body or b"{}")
        if not (str(data.get("message", "")).strip() or str(data.get("goal", "")).strip()):
            return 400, {"error": "Tell me what you need done, or pick a chip."}
        return 200, run_agent(data)
    except RuntimeError as e:
        return 503, {"error": str(e)}
    except Exception as e:
        import sys, traceback
        tb = traceback.extract_tb(e.__traceback__)[-1]
        print(f"ERROR {type(e).__name__} at line {tb.lineno}", file=sys.stderr)   # no user text, no key
        return 500, {"error": f"Something went wrong ({type(e).__name__}, line {tb.lineno}). Please try again."}
