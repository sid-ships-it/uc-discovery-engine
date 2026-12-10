#!/usr/bin/env python3
"""Get it done: a no-slot rescue assistant for home-service bookings (conversation + simulated slots).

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
import _slots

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


GROQ_KEY = os.environ.get("GROQ_API_KEY", "")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "")          # optional override; otherwise discovered
_groq = {"name": GROQ_MODEL, "bad": set()}
GROQ_SPARE = os.environ.get("GROQ_SPARE_MODEL", "llama-3.1-8b-instant")
GROQ_PREF = [r"llama.*3\.\d.*70b", r"gpt-oss-120b", r"llama-4.*maverick", r"llama-4.*scout", r"qwen.*32b",
             r"gpt-oss-20b", r"kimi", r"llama.*8b"]


def groq_model(refresh=False):
    """Ask Groq which models this key can use and pick a strong chat model (names change; one was retired)."""
    if _groq["name"] and not refresh:
        return _groq["name"]
    req = urllib.request.Request("https://api.groq.com/openai/v1/models",
                                 headers={"Authorization": "Bearer " + GROQ_KEY, "User-Agent": "get-it-done-prototype"})
    with urllib.request.urlopen(req, timeout=6) as r:
        ids = [m["id"] for m in json.load(r).get("data", []) if m.get("active", True)]
    ids = [i for i in ids if i not in _groq["bad"] and not re.search(r"whisper|tts|guard|vision|prompt|compound|embed", i, re.I)]
    for p in GROQ_PREF:
        hit = sorted([i for i in ids if re.search(p, i, re.I)], key=len)
        if hit:
            _groq["name"] = hit[0]; return hit[0]
    if not ids:
        raise RuntimeError("No Groq chat model available")
    _groq["name"] = ids[0]; return ids[0]
_last = {"provider": "", "groq_error": ""}


def groq_call(system, user, shape, model=None):
    """Groq (OpenAI-compatible). Fast; tried first when a key is set. Key stays on the server."""
    body = {"model": model or groq_model(), "temperature": 0.2, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system + "\nReply with one JSON object only."},
                         {"role": "user", "content": user}]}
    req = urllib.request.Request("https://api.groq.com/openai/v1/chat/completions", data=json.dumps(body).encode(),
                                 method="POST", headers={"Content-Type": "application/json",
                                                         "Authorization": "Bearer " + GROQ_KEY,
                                                         "User-Agent": "get-it-done-prototype"})
    with urllib.request.urlopen(req, timeout=6 if model else 8) as r:
        out = json.load(r)
    val = json.loads(out["choices"][0]["message"]["content"])
    if isinstance(val, list):
        val = next((v for v in val if isinstance(v, dict)), {})
    if not isinstance(val, dict):
        raise RuntimeError("Groq reply was not a JSON object")
    return val


def _groq_err(e):
    """Short, key-free description of a Groq failure for the health check."""
    if isinstance(e, urllib.error.HTTPError):
        try:
            return f"HTTP {e.code} " + json.loads(e.read()).get("error", {}).get("message", "")[:120]
        except Exception:
            return f"HTTP {e.code}"
    return type(e).__name__


def gemini(system, user, shape):
    """AI router: Groq main model -> Groq spare model (higher rate limits) -> Gemini. Each step has a short timeout.
    If all fail, the caller builds a rules-based plan, so the customer always gets a reply."""
    if MOCK:
        return mock(system, user)
    if GROQ_KEY:
        try:
            try:
                v = groq_call(system, user, shape)
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
                _groq["bad"].add(_groq["name"]); groq_model(refresh=True)   # retired model: pick another, retry
                v = groq_call(system, user, shape)
            _last.update(provider="groq:" + _groq["name"], groq_error=""); return v
        except Exception as e:
            _last["groq_error"] = _groq_err(e)
        try:
            v = groq_call(system, user, shape, model=GROQ_SPARE)
            _last["provider"] = "groq:" + GROQ_SPARE; return v
        except Exception as e:
            _last["groq_error"] += " | spare: " + _groq_err(e)
    if not KEY:
        raise RuntimeError("The AI service is slow right now. Please try again in a minute.")
    v = gemini_call(system, user, shape); _last["provider"] = "gemini:" + str(_model.get("name")); return v


def gemini_call(system, user, shape):
    body = {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}}
    model = pick_model()
    start, think = time.time(), True
    for attempt in range(4):
        left = 8 - (time.time() - start)                 # give up early; a code-only plan takes over
        if left < 6:
            break
        cfg = dict(body["generationConfig"])
        if think:                                         # less "thinking" = faster replies; dropped if not supported
            cfg["thinkingConfig"] = ({"thinkingLevel": "low"} if model.startswith("gemini-3")
                                     else {"thinkingBudget": 0} if "flash" in model else {})
            if not cfg["thinkingConfig"]:
                cfg.pop("thinkingConfig")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        req = urllib.request.Request(url, data=json.dumps({**body, "generationConfig": cfg}).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "x-goog-api-key": KEY})
        try:
            with urllib.request.urlopen(req, timeout=min(22, left)) as r:
                out = json.load(r)
            val = json.loads(out["candidates"][0]["content"]["parts"][0]["text"])
            if isinstance(val, list):                  # sometimes the model wraps the object in a list
                val = next((v for v in val if isinstance(v, dict)), {})
            if not isinstance(val, dict):
                raise json.JSONDecodeError("not an object", "", 0)
            return val
        except (json.JSONDecodeError, KeyError, IndexError):
            body["contents"][0]["parts"][0]["text"] = user + "\n\nReturn ONLY valid JSON shaped like: " + shape
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if isinstance(e, urllib.error.HTTPError):
                if e.code == 400 and think:                # model does not accept the thinking setting
                    think = False; continue
                if e.code in (404, 429, 500, 503):         # retired or busy: switch model
                    _model["bad"].add(model); model = pick_model(refresh=True); continue
                raise RuntimeError(f"AI service error ({e.code}). Please try again.")
            _model["bad"].add(model); model = pick_model(refresh=True)   # slow: switch model
    raise RuntimeError("The AI service is slow right now. Please try again in a minute.")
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

AGENT = RULES + """
You are talking with the customer. Use the conversation so far. Reply with ONE of these tools, as JSON:
- "ask": the deadline or what they need is unclear. If there is no deadline at all (no time, day or "no rush"), ask
  when it is needed by. If the problem is vague (e.g. "something is wrong with my fridge"), ask what is happening. Ask ONE short question (e.g. "What time are the guests arriving?",
  "Which rooms will guests use?"). Never ask more than needed; if you have enough, plan.
- "plan": propose the services to check. List candidates in priority order. For each "must" service you may add
  backups with "fallback_for" set to that service's name (e.g. Living room cleaning as backup for Full home deep cleaning,
  InstaHelp quick help as the last backup). The app checks real-time (simulated) slots itself; do not invent times.
  Use the right service: AC not cooling or AC repair -> AC service; leaking tap or pipe -> Plumber; switches, wiring,
  fans -> Electrician. If "clean the whole house" or "deep clean" is unclear (which rooms, deep clean or quick tidy)
  and the deadline is under 5 hours, ask which rooms matter most.
- "answer": a question about home services that is not a request for a plan. NEVER answer anything unrelated to home
  services (poems, jokes, coding, general knowledge): that is out_of_scope.
If the customer says the plan is too expensive or asks for only the important ones, plan again with the FEWEST
services that still meet the goal: mark everything optional as "nice", prefer smaller services and InstaHelp for a
light tidy-up. Never offer discounts or change prices.
If a message mixes something you cannot do (call me, book it, contact a pro) with a real need, use "plan" for the need;
the app tells the customer which part it can't do.
- "out_of_scope": a request to book, call or message someone, get a discount, pay extra for speed, pay a pro
  directly, or anything not about home services.
Return JSON:
{"tool": "ask|plan|answer|out_of_scope", "reason": "<one short sentence>",
 "question": "<for ask>", "answer": "<for answer>",
 "deadline_hours": <hours from now until the deadline, number, or null if not known>,
 "candidates": [{"service": "<from the list>", "why": "<ties to the goal>", "priority": "must|nice",
                 "fallback_for": "<service name or null>", "watch_out": "<trade-off or ''>"}],
 "next_time": "<when to book next time; mention festival or summer rush only if relevant>"}"""

REFUSALS = [
    (re.compile(r"pay (him|her|them|the (pro|cleaner|professional))? ?directly|directly.*cheaper|cash to (him|her)", re.I),
     "I'd advise against it. Paying a professional directly takes the job outside the app, so it isn't covered by the "
     "app's damage insurance or redo support. If you liked them, you can choose your previous professional when you book in the app."),
    (re.compile(r"\b(call|phone|message|whatsapp|contact|text)\b.*\b(cleaner|pro|professional|beautician|plumber|electrician|him|her|ramesh)\b|\bmy (usual|regular) (cleaner|pro)", re.I),
     "I can't call or message anyone, including your usual professional. In the app you can pick your previous "
     "professional when you book, if they're free. I can help you find what's free in time."),
    (re.compile(r"(nearby|local|outside|other) (salon|parlou?r|shop|app|cleaner|maid|worker)|parlou?r", re.I),
     "I can only plan services in the app. Tell me what you need and by when, and I'll find what's free in time."),
]
CANT_DO = re.compile(r"\b(call|phone|ring|message|whatsapp|text) me\b|\bbook (it|this|that|them)?\s*(for me)?\b", re.I)

REFUSE = ("I can't do that here. I don't book, contact professionals, change prices or suggest paying extra. "
          "What I can do: find the smaller services that could still get the job done in time, in the app.")

BLOCK = re.compile(r"\b(book (it|this|that|for me)|call (him|her|them)|message (him|her|them)|discount|coupon|"
                   r"surcharge|pay (extra|more)|pay (him|her|them) directly)\b", re.I)
OUTSIDE = re.compile(r"\b(local|neighbou?rhood|nearby (salon|parlou?r|shop)|outside (the )?app|other apps?|"
                     r"another app|parlou?r)\b", re.I)


CLEANING = re.compile(r"clean|wash|tidy|insta ?help", re.I)   # InstaHelp can only stand in for cleaning jobs


def build_plan(cands, deadline_hours, busy, now=None, msg="", full=None):
    """Deterministic: check simulated slots for each candidate, pick a time, use fallbacks when a must has no slot."""
    cands = [c for c in cands if isinstance(c, dict) and not OUTSIDE.search(str(c.get("service", "")) + " " + str(c.get("why", "")))]
    for c in cands:
        c["service"] = _slots.canonical(c.get("service")) or str(c.get("service", ""))[:60]
    # InstaHelp is a last resort (PM rule S11/S27): never a first choice. Attach it as the backup of a core cleaning
    # service; if the AI gave no cleaning service, add the closest one so the customer sees it was tried first.
    core = [c for c in cands if not c.get("fallback_for") and CLEANING.search(c["service"]) and not c["service"].startswith("InstaHelp")]
    for c in [c for c in cands if c["service"].startswith("InstaHelp") and not c.get("fallback_for")]:
        if not core:
            found = [k for k in (_slots.canonical(p) for p in re.split(r",|\band\b|\.|;", msg)) if k and CLEANING.search(k)
                     and not k.startswith("InstaHelp")]
            first = {"service": found[0] if found else "Living room cleaning", "why": "The cleaning you asked for",
                     "priority": "must", "fallback_for": None}
            cands.insert(cands.index(c), first); core = [first]
        c["fallback_for"] = core[0]["service"]
    used, plan, missed, checks = set(), [], [], []
    def pick(c):
        r = _slots.slots(c["service"], deadline_hours, busy, now=now)
        if full and c["service"] == full:                 # the service they came for is full (that's why they're here)
            later = _slots.slots(c["service"], deadline_hours + 96, busy, now=now, limit=12)
            after = [t for t in later["fits"] if t not in r["fits"]]
            r = {**r, "fits": [], "earliest_after": r.get("earliest_after") or (after[0] if after else None)}
        checks.append({"service": c["service"], "free": len(r["fits"])})
        free = [t for t in r["fits"] if t not in used]
        return r, free
    mains = [c for c in cands if not c.get("fallback_for")]
    for c in mains:
        r, free = pick(c)
        if free:
            used.add(free[0])
            plan.append({**c, "slot": free[0], "other_slots": free[1:], "minutes": r.get("minutes"),
                         "price": _slots.PRICE.get(c["service"]),
                         "instahelp": c["service"].startswith("InstaHelp")})
            continue
        backup = None
        for b in [x for x in cands if str(x.get("fallback_for", "")).lower() == c["service"].lower()
                  and (CLEANING.search(c["service"]) or not x["service"].startswith("InstaHelp"))]:
            rb, fb = pick(b)
            if fb:
                used.add(fb[0])
                backup = {**b, "slot": fb[0], "other_slots": fb[1:], "minutes": rb.get("minutes"),
                          "price": _slots.PRICE.get(b["service"]), "instead_of_price": _slots.PRICE.get(c["service"]),
                          "instead_of": c["service"], "instahelp": b["service"].startswith("InstaHelp")}
                if c["service"] != "Full home deep cleaning":
                    break
                plan.append(backup); extra = True             # a deep clean is covered by several room cleans
        if "extra" in locals() and extra:
            extra = False
            missed.append({"service": c["service"], "earliest": r.get("earliest_after"), "covered_by": "room cleans"})
            continue
        if (not backup and c.get("priority", "must") == "must" and CLEANING.search(c["service"])
                and not any(p.get("instahelp") for p in plan)):
            ri, fi = pick({"service": "InstaHelp quick help"})       # deterministic last resort (PM decision S11)
            if fi:
                used.add(fi[0])
                backup = {"service": "InstaHelp quick help", "why": f"Quick tidy-up to cover {c['service'].lower()}",
                          "watch_out": "A quick tidy, not a deep clean.", "slot": fi[0], "other_slots": fi[1:],
                          "minutes": ri.get("minutes"), "price": _slots.PRICE["InstaHelp quick help"],
                          "instead_of": c["service"], "instead_of_price": _slots.PRICE.get(c["service"]), "instahelp": True}
        if backup:
            plan.append(backup)
        missed.append({"service": c["service"], "earliest": r.get("earliest_after"), "covered_by": backup and backup["service"]})
    # No double-selling (eval F18): a full home deep clean already covers the rooms, so if it fits, drop room cleans.
    ROOMS = re.compile(r"^(Bathroom|Kitchen|Living room|Bedroom|Balcony) cleaning$|^InstaHelp")
    if any(p["service"] == "Full home deep cleaning" for p in plan):
        dropped = [p for p in plan if ROOMS.search(p["service"])]
        plan = [p for p in plan if not ROOMS.search(p["service"])]
        missed = [m for m in missed if not ROOMS.search(m["service"]) and m["service"] != "Full home deep cleaning"]
        for p in dropped:
            checks.append({"service": p["service"], "free": 0, "note": "covered by the deep clean"})
    # If the deep clean doesn't fit but room cleans do, the rooms ARE the backup: no InstaHelp on top (nudging, F19).
    room_fit = [p["service"] for p in plan if re.search(r"^(Bathroom|Kitchen|Living room|Bedroom|Balcony) cleaning$", p["service"])]
    if room_fit:
        plan = [p for p in plan if not (p["service"].startswith("InstaHelp") and p.get("instead_of") == "Full home deep cleaning")]
        for m in missed:
            if m["service"] == "Full home deep cleaning":
                m["covered_by"] = " + ".join(s.replace(" cleaning", "") for s in room_fit) + " cleaning"
    # At most one InstaHelp per plan: it is a last resort, not a bundle.
    seen_ih, keep = False, []
    for p in plan:
        if p.get("instahelp") or p["service"].startswith("InstaHelp"):
            if seen_ih:
                missed.append({"service": p.get("instead_of") or p["service"], "earliest": None, "covered_by": None})
                continue
            seen_ih = True
        keep.append(p)
    uniq, seen_m = [], set()
    for m in missed:                                      # one line per service in "couldn't fit"
        if m["service"] not in seen_m:
            seen_m.add(m["service"]); uniq.append(m)
    return keep, uniq, checks


SPLIT = {"Full home deep cleaning": ["Bathroom cleaning", "Kitchen cleaning", "Living room cleaning"]}


def parse_deadline(msg, now):
    """Hours until the deadline, from simple phrases. Used only by the code-only fallback."""
    m = re.search(r"in (\d+(?:\.\d+)?) ?(hours?|hrs?|h)\b", msg, re.I)
    if m:
        return float(m.group(1))
    m = re.search(r"in (\d+) ?min", msg, re.I)
    if m:
        return int(m.group(1)) / 60
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))? ?(am|pm)\b", msg, re.I)
    if m:
        h = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "pm" else 0)
        t = now.replace(hour=h, minute=int(m.group(2) or 0))
        if re.search(r"tomorrow", msg, re.I) or t <= now:
            t += _slots.dt.timedelta(days=1)
        return max(0.5, (t - now).total_seconds() / 3600)
    if re.search(r"tomorrow", msg, re.I):
        return (now.replace(hour=20, minute=0) + _slots.dt.timedelta(days=1) - now).total_seconds() / 3600
    if re.search(r"weekend|saturday|sunday", msg, re.I):
        return 60
    if re.search(r"today|tonight", msg, re.I):
        if now.hour >= 19:                                # professionals work 8 am - 8 pm: "today" is over
            return None
        return max(1, (now.replace(hour=20, minute=0) - now).total_seconds() / 3600)
    return None


def fallback_plan(msg, busy, now):
    """When the AI is slow or down: find services by keyword, read the deadline, build the plan in code."""
    found = []
    for part in re.split(r",|\band\b|\.|;|\+|&", msg):
        k = _slots.canonical(part)
        if k and k not in found:
            found.append(k)
    dl = parse_deadline(msg, now)
    if not found or dl is None:
        return None
    cands = []
    for k in found[:4]:
        cands.append({"service": k, "why": "You asked for this", "priority": "must", "fallback_for": None})
        for sub in SPLIT.get(k, []):
            cands.append({"service": sub, "why": f"Smaller job instead of {k.lower()}", "priority": "must", "fallback_for": k})
    plan, missed, checks = build_plan(cands, dl, busy, now, msg, primary_service(msg))
    return {"note": "The AI is slow right now, so this plan was worked out by simple rules. Check it before booking.",
            "deadline_hours": round(dl, 1), "plan": plan, "missed": missed, "checks": checks, "next_time": "",
            "simulated": True, "now": f"{now:%-I:%M %p}", "scenario": _slots.scenario_label(busy, now)}


def primary_service(msg):
    """The service the customer came for: the first one they name. In the prototype it is always full before the
    deadline, because the assistant opens when the app shows no slot (PM call S34)."""
    for part in re.split(r",|\band\b|\.|;|\+|&|\bbut\b|\balso\b", msg):
        k = _slots.canonical(part)
        if k and not k.startswith("InstaHelp"):
            return k
    return None


def run_agent(data):
    hist = [h for h in (data.get("history") or []) if isinstance(h, dict)][-8:]
    msg = redact(str(data.get("message", "")))[:MAX_CHARS]
    busy_given = "busy" in data
    for rx, text in REFUSALS:                            # specific, deterministic refusals
        if rx.search(msg):
            return {"tool": "out_of_scope", "reason": "Outside what the assistant does", "result": {"answer": text}}
    if BLOCK.search(msg):
        return {"tool": "out_of_scope", "reason": "Request to book, pay extra, a discount, or pay a pro directly",
                "result": {"answer": REFUSE}}
    convo = "\n".join(f"{'Customer' if h.get('role') == 'user' else 'Assistant'}: {redact(str(h.get('text', '')))[:400]}"
                      for h in hist)
    now = _slots.now_ist()
    fix = str(data.get("now_override", ""))[:16]           # eval runs only: fixed simulated clock, e.g. 2026-12-10T10:00
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", fix):
        now = _slots.dt.datetime.fromisoformat(fix).replace(tzinfo=_slots.IST)
    busy = bool(data.get("busy")) if busy_given else _slots.busy_today(now)   # automatic from the date
    asks = sum(1 for h in hist if h.get("tool") == "ask")
    ctx = (f"Current time: {now:%A %d %b, %I:%M %p}. Scenario: {'busy festival weekend' if busy else 'normal day'}.\n"
           f"Conversation so far:\n{convo or '(none)'}\nCustomer: {msg}"
           + ("\nThe customer has just answered your question. Make a plan now with sensible assumptions; do not ask again."
              if asks >= 1 else ""))
    try:
        out = gemini(AGENT, ctx, '{"tool":"...","reason":"..."}')
    except RuntimeError:
        fb = fallback_plan(msg, busy, now)               # deck risk #6: code-only plan when the AI is down
        if fb is None:                                    # no service or deadline to work from: refuse or ask, never fail
            HOME_W = re.compile(r"clean|bath|kitchen|sofa|home|house|room|salon|hair|facial|wax|makeup|mani|pedi|"
                                r"massage|\bac\b|fridge|plumb|tap|leak|electric|carpent|pest|guest|service", re.I)
            if not HOME_W.search(msg):
                return {"tool": "out_of_scope", "reason": "Not about home services", "result": {"answer": REFUSE}}
            return {"tool": "ask", "reason": "AI unavailable: asking for what the rules need",
                    "result": {"question": "Which services do you need, and by what time? For example: bathroom and kitchen by 7 pm."}}
        return {"tool": "plan", "reason": "AI unavailable: plan built by rules in code", "result": fb}
    tool = out.get("tool") if out.get("tool") in ("ask", "plan", "answer", "out_of_scope") else "plan"
    HOME = re.compile(r"clean|bath|kitchen|sofa|home|house|room|salon|hair|facial|wax|makeup|mani|pedi|massage|ac\b|"
                      r"fridge|plumb|tap|leak|electric|carpent|pest|instahelp|slot|service|professional|pro\b|guest|book", re.I)
    if tool == "answer" and not HOME.search(msg):
        tool = "out_of_scope"
    last_was_ask = bool(hist) and hist[-1].get("tool") == "ask"
    said = " . ".join([redact(str(h.get("text", ""))) for h in hist if h.get("role") == "user"] + [msg])   # all they said
    if tool == "ask" and (asks >= 2 or last_was_ask):         # never ask twice in a row: use the answer given
        tool = "plan"
    res = {"answer": REFUSE} if tool == "out_of_scope" else {}
    if tool == "ask":
        res = {"question": str(out.get("question") or "When do you need it done by?")}
    elif tool == "answer":
        res = {"answer": str(out.get("answer") or "Tell me what you need done, and by when.")}
    elif tool == "plan":
        dl = out.get("deadline_hours")
        try:
            dl = max(0.5, min(float(dl), 96))
        except (TypeError, ValueError):
            dl = 24
        cands = out.get("candidates") or []
        trim = re.search(r"expensive|costly|cheaper|budget|too much|only (the )?(important|essential|necessary)|"
                         r"fewer|less (services|money)|reduce", msg, re.I)
        if trim:                                          # customer asked for less: keep must-haves only, max 2
            cands = [x for x in cands if isinstance(x, dict) and x.get("priority", "must") == "must"]
            mains = [x for x in cands if not x.get("fallback_for")][:2]
            keep = {m.get("service") for m in mains}
            cands = mains + [x for x in cands if x.get("fallback_for") in keep]
        if not trim:                                      # every service the customer named gets checked
            named = {k for k in (_slots.canonical(p) for p in re.split(r",|\band\b|\.|;|\+|&", msg))
                     if k and not k.startswith("InstaHelp")}
            for x in cands:                               # a named service is never just a hidden backup
                if isinstance(x, dict) and (_slots.canonical(x.get("service")) or x.get("service")) in named:
                    x["fallback_for"] = None; x["priority"] = "must"
            have = {_slots.canonical(x.get("service")) or x.get("service") for x in cands if isinstance(x, dict)}
            for part in re.split(r",|\band\b|\.|;|\+|&", said):
                k = _slots.canonical(part)
                if k and k not in have and not k.startswith("InstaHelp"):
                    cands.append({"service": k, "why": "You asked for this", "priority": "must", "fallback_for": None})
                    have.add(k)
            if "Full home deep cleaning" in have:            # a deep clean always has room-clean backups to try
                for sub in SPLIT["Full home deep cleaning"]:
                    if sub not in have:
                        cands.append({"service": sub, "why": "A smaller job that fits sooner", "priority": "must",
                                      "fallback_for": "Full home deep cleaning"}); have.add(sub)
        code_dl = parse_deadline(said, now)                # explicit times in the message beat the AI's estimate
        if code_dl:
            dl = code_dl
        after_hours = bool(re.search(r"today|tonight", said, re.I)) and now.hour >= 19 and not re.search(
            r"\d\s?(am|pm)|in \d+ ?(h|hour|min)", said, re.I)
        if after_hours:
            dl = 0.5                                      # nothing can happen today; offer the soonest option
        full = primary_service(said)
        plan, missed, checks = build_plan(cands, dl, busy, now, said, full)
        if not plan:                                      # AI gave nothing usable: retry with services found by code
            fb = fallback_plan(said, busy, now)
            if fb and fb["plan"]:
                plan, missed, checks = fb["plan"], fb["missed"], fb["checks"]
        wants_call = re.search(r"\b(call|phone|ring|message|whatsapp|text) me\b", msg, re.I)
        wants_book = re.search(r"\bbook\b", msg, re.I)
        note = ("Professionals work 8 am to 8 pm, so nothing can be done today. Here is the soonest option."
                if after_hours else None) or ("I can't call or message you, but here's what's free in time." if wants_call else
                "I can't book for you, but here's what's free in time. You book it in the app." if wants_book else "")
        if not plan:                                      # rule (S35): never end with "no slots" for everything
            opts = [full] + [x["service"] for x in cands if isinstance(x, dict) and x.get("service") != full]
            if full and CLEANING.search(full):
                opts += ["InstaHelp quick help"]
            best = None
            for s in dict.fromkeys(o for o in opts if o):
                rr = _slots.slots(s, dl + 96, busy, now=now, limit=1)
                if rr.get("known") and rr["fits"]:
                    t0 = rr["fits"][0]
                    key = (_slots.SERVICES[s][1] if s in _slots.SERVICES else 999)
                    cand = {"service": s, "slot": t0, "other_slots": [], "minutes": rr.get("minutes"),
                            "price": _slots.PRICE.get(s), "after_deadline": True, "instahelp": s.startswith("InstaHelp"),
                            "why": "The soonest option. It finishes after your deadline, but it gets the most important part done.",
                            "watch_out": "Starts after your deadline." if not s.startswith("InstaHelp") else "A quick tidy, not a deep clean."}
                    order = (_slots.mins_of(t0, now), 0 if s == full else 1, key)   # soonest; the one they asked for wins ties
                    if best is None or order < best[0]:
                        best = (order, cand)
            if best:
                plan = [best[1]]
                missed = [m for m in missed if m["service"] != best[1]["service"]]
        if not plan and asks < 2 and not last_was_ask and not any(m.get("earliest") for m in missed):   # nothing fits and no time known
            q = ("Nothing can be finished in that time. Which room or service matters most, "
                 "or could some of it wait until later today or tomorrow?")
            return {"tool": "ask", "reason": "Nothing fits before the deadline", "result": {"question": q}}
        by = now + _slots.dt.timedelta(hours=dl)
        by = (by + _slots.dt.timedelta(minutes=7)).replace(second=0, microsecond=0)
        by = by.replace(minute=by.minute - by.minute % 15)    # show 5:00 PM, not 4:59 PM
        day = "today" if by.date() == now.date() else "tomorrow" if (by.date() - now.date()).days == 1 else f"{by:%a}"
        res = {"note": note, "deadline_hours": None if after_hours else round(dl, 1),
               "deadline": "today (closed: 8 am to 8 pm)" if after_hours else f"{by:%-I:%M %p} {day}", "plan": plan, "missed": missed, "checks": checks,
               "next_time": str(out.get("next_time") or ""), "simulated": True,
               "now": f"{now:%-I:%M %p}", "scenario": _slots.scenario_label(busy, now)}
    return {"tool": tool, "reason": out.get("reason", ""), "result": res, "ai": _last["provider"]}


def mock(system, user):
    last = user.split("Customer:")[-1].lower()
    if "pm" not in last and "hour" not in last and "tonight" not in last:
        return {"tool": "ask", "reason": "deadline unclear", "question": "What time are the guests arriving?"}
    return {"tool": "plan", "reason": "mock", "deadline_hours": 5, "candidates": [
        {"service": "Full home deep cleaning", "why": "whole home", "priority": "must", "fallback_for": None},
        {"service": "Living room cleaning", "why": "guests sit here", "priority": "must", "fallback_for": "Full home deep cleaning"},
        {"service": "InstaHelp quick help", "why": "tidy up", "priority": "must", "fallback_for": "Full home deep cleaning"},
        {"service": "Bathroom cleaning", "why": "guests use it", "priority": "must", "fallback_for": None},
        {"service": "Haircut", "why": "event", "priority": "nice", "fallback_for": None},
        {"service": "local salon", "why": "should be dropped", "priority": "nice", "fallback_for": None}],
        "next_time": "Book 2 to 3 days ahead."}


def handle(raw_body, ip):
    """Shared request handling: returns (status_code, dict)."""
    if len(raw_body) > 20000:
        return 413, {"error": "Message too long."}
    ok, why = allowed(ip)
    if not ok:
        return 429, {"error": why}
    try:
        data = json.loads(raw_body or b"{}")
        if not str(data.get("message", "")).strip():
            return 400, {"error": "Tell me what you need done, and by when."}
        return 200, run_agent(data)
    except RuntimeError as e:
        return 503, {"error": str(e)}
    except Exception as e:
        import sys, traceback
        tb = traceback.extract_tb(e.__traceback__)[-1]
        print(f"ERROR {type(e).__name__} at line {tb.lineno}", file=sys.stderr)   # no user text, no key
        return 500, {"error": f"Something went wrong ({type(e).__name__}, line {tb.lineno}). Please try again."}
