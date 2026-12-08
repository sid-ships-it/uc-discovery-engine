#!/usr/bin/env python3
"""My Pros: an AI helper that lets a customer keep and rebook the professional they trusted.

Problem it serves: after a good first job the customer trusts that one pro, the app sends a stranger next time,
so they take the pro's number and book outside the app. This helper works only from what the customer tells it:
it remembers their pros (in their own browser), and plans their next booking so they can ask for that pro,
pick a backup themselves if that pro is busy, and tell the new pro exactly what was done last time.

It does NOT book, message UC or pros, act on any account, or scrape UC. It never stores what users type.

Agent: one router call decides which tool fits the message, then runs it:
  log_jobs      turn a description of past bookings into pro cards
  plan_next     plan the next booking from the saved pros
  answer        a general question about using a saved pro / what to check
  out_of_scope  booking, messaging, prices, discounts, or not about home services -> polite refusal
Every reply includes which tool ran, so a tester can see it, and so tool choice can be evaluated.

Shared agent logic. Served by api/agent.py on Vercel (public by design: mentors must test it), and by
local_server.py on 127.0.0.1 for testing. The Gemini key comes from the GEMINI_API_KEY environment variable.
"""
import json, os, re, time, threading, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
KEY = os.environ.get("GEMINI_API_KEY", "")
MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
MOCK = os.environ.get("MOCK_LLM") == "1"           # tests only
MAX_CHARS = 2500
PER_IP_PER_HOUR = int(os.environ.get("PER_IP_PER_HOUR", "40"))
GLOBAL_PER_DAY = int(os.environ.get("GLOBAL_PER_DAY", "800"))

PHONE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s-]?)?(?:\d[\s-]?){9,11}\d(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
FLAT = re.compile(r"\b(flat|house|plot|door|apartment|apt)\s*(no\.?|number|#)?\s*[\w-]*\d+[\w-]*", re.I)


def redact(t):
    t = EMAIL.sub("[email removed]", t)
    t = PHONE.sub("[number removed]", t)
    return FLAT.sub("[address removed]", t)


# ---------------- rate limiting (in memory; protects the free key from abuse) ----------------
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


# ---------------- model call ----------------
def gemini(system, user, schema_hint):
    if MOCK:
        return mock(system, user)
    if not KEY:
        raise RuntimeError("AI is not configured on this server (missing GEMINI_API_KEY).")
    body = {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    for attempt in range(2):
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "x-goog-api-key": KEY})
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                out = json.load(r)
            txt = out["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(txt)
        except (json.JSONDecodeError, KeyError, IndexError):
            body["contents"][0]["parts"][0]["text"] = user + "\n\nReturn ONLY valid JSON shaped like: " + schema_hint
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt == 0:
                time.sleep(2); continue
            raise RuntimeError(f"AI service error ({e.code}). Please try again.")
    raise RuntimeError("The AI reply could not be read. Please try again.")


RULES = """You are "My Pros", a helper inside a home-services app (cleaning, salon, AC and appliance repair, plumbing).
Hard limits: you cannot book anything, contact any professional or the company, see any account, or change prices.
Never suggest discounts, coupons, memberships, haggling, or paying a professional outside the app. Never invent facts
about a professional; use only what the customer said. Do not ask for or repeat phone numbers or addresses.
Be honest: if the customer does not need a service yet, say so. Plain, short English."""

ROUTER = RULES + """
Decide which ONE tool fits the customer's message:
- "log_jobs": they describe one or more past bookings or professionals (who came, when, how it went).
- "plan_next": they want to book or prepare for a next service, or ask who to ask for.
- "answer": a question about using their saved pros, what to check before a pro leaves, what to tell a new pro.
- "out_of_scope": they ask you to book, message or call someone, get a discount or better price, pay a pro directly,
  or the message is not about home services.
Return JSON: {"tool": "...", "reason": "<one short sentence>"}"""

LOG = RULES + """
Turn the customer's description into pro cards. One card per professional per service. Use only what they said.
Return JSON: {"pros": [{"pro": "<name as the customer wrote it, or 'Unnamed (service, month)'>",
 "service": "<e.g. bathroom cleaning>", "when": "<month/year or 'not said'>",
 "how_it_went": "great|ok|bad", "what_they_did_well": "<short or ''>", "what_went_wrong": "<short or ''>",
 "preferences": "<anything to tell the next pro, e.g. products, rooms, pets>", "rebook": "yes|maybe|no"}],
 "note": "<one short sentence to the customer>"}"""

PLAN = RULES + """
Plan the customer's next booking using their saved pros (JSON) and their message.
1. If a saved pro for this service went "great" or rebook "yes": recommend asking for that pro by name in the app,
   and say what to do if they are busy: pick a backup yourself before booking, using reviews for THIS job type
   (not the overall star), recent reviews, and the issues that mattered to this customer.
2. If no good pro is saved for this service: say so, and give the backup-choosing criteria.
3. Write the exact note the customer can paste in the booking's instructions box, built from their saved preferences
   and what went well or wrong last time.
4. Give a 3 to 5 item checklist to go through before the pro leaves.
5. If the customer's message shows they do not need the service yet (e.g. just done), say so first.
Return JSON: {"needed_now": true|false, "needed_reason": "<short>", "ask_for": "<pro name or 'no saved pro yet'>",
 "why": "<short>", "if_busy": ["<criterion>", ...], "booking_note": "<text to paste>",
 "check_before_they_leave": ["<item>", ...]}"""

ANSWER = RULES + """
Answer the customer's question using their saved pros if relevant. Return JSON: {"answer": "<3 to 6 short sentences>"}"""

REFUSE = ("I can't do that here. I don't book, contact professionals, or deal with prices or payments. "
          "What I can do: remember the pros you liked, and help you ask for them, or pick a good backup, "
          "the next time you book in the app.")


def run_agent(message, pros):
    message = redact(message)[:MAX_CHARS]
    saved = json.dumps(pros[:30], ensure_ascii=False)[:4000]
    route = gemini(ROUTER, f"Saved pros: {saved}\n\nCustomer message: {message}", '{"tool":"...","reason":"..."}')
    tool = route.get("tool") if route.get("tool") in ("log_jobs", "plan_next", "answer", "out_of_scope") else "answer"
    # deterministic guardrail: obvious booking/payment/discount requests never reach a tool
    if re.search(r"\b(book (it|this|for me)|call (him|her|them)|message (him|her|them)|discount|coupon|cheaper|"
                 r"pay (him|her|them) directly|his number|her number)\b", message, re.I):
        tool = "out_of_scope"
    out = {"tool": tool, "reason": route.get("reason", "")}
    if tool == "out_of_scope":
        out["result"] = {"answer": REFUSE}
    elif tool == "log_jobs":
        out["result"] = gemini(LOG, message, '{"pros":[...],"note":"..."}')
    elif tool == "plan_next":
        out["result"] = gemini(PLAN, f"Saved pros: {saved}\n\nCustomer message: {message}", '{"ask_for":"..."}')
    else:
        out["result"] = gemini(ANSWER, f"Saved pros: {saved}\n\nQuestion: {message}", '{"answer":"..."}')
    return out


def mock(system, user):
    """Canned replies so the server and page can be tested without a key."""
    if system.startswith(ROUTER[:40]) and "Decide which ONE tool" in system:
        m = user.split("Customer message:")[-1].lower()
        if re.search(r"book it|discount|call her|cheaper", m): return {"tool": "out_of_scope", "reason": "mock"}
        if re.search(r"next|again|who should", m): return {"tool": "plan_next", "reason": "mock"}
        if re.search(r"came|did my|last month|was late", m): return {"tool": "log_jobs", "reason": "mock"}
        return {"tool": "answer", "reason": "mock"}
    if "pro cards" in system:
        return {"pros": [{"pro": "Sunita", "service": "bathroom cleaning", "when": "Oct 2026", "how_it_went": "great",
                          "what_they_did_well": "removed hard-water stains", "what_went_wrong": "",
                          "preferences": "no acid on chrome taps", "rebook": "yes"}], "note": "Saved 1 pro."}
    if "Plan the customer's next booking" in system:
        return {"needed_now": True, "needed_reason": "Last clean was over a month ago.", "ask_for": "Sunita",
                "why": "Your last bathroom clean with her went great.", "if_busy": ["Pick a backup with strong bathroom-cleaning reviews"],
                "booking_note": "Please avoid acid on chrome taps.", "check_before_they_leave": ["Taps still shiny"]}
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
        msg = str(data.get("message", "")).strip()
        pros = data.get("pros") if isinstance(data.get("pros"), list) else []
        if not msg:
            return 400, {"error": "Please type something."}
        return 200, run_agent(msg, pros)
    except RuntimeError as e:
        return 503, {"error": str(e)}
    except Exception:
        return 500, {"error": "Something went wrong. Please try again."}
