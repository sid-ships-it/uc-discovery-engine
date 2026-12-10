"""Simulated slot availability for the prototype (labelled as simulated everywhere in the app).

The MVP cannot read Urban Company's live slots (no scraping, no account access). In the real app this module would be
replaced by UC's own availability data. Until then, availability follows simple rules that can be explained:

  base chance a 30-min start slot is free, by service (deep cleans need a long free block, so they are scarcest)
  x lead time   within 2 hours 0.4, 2-6 hours 0.7, later 1.0   (same-day is hardest: reviews and interviews say so)
  x evening     after 5 pm 0.7
  x weekend     Sat/Sun 0.8
  x busy day    weekends and festival weeks 0.45, applied automatically from the date; InstaHelp 0.75 and no
                same-day penalty, since it is built for short notice
  x AC season   April-June 0.4 for AC services (engine: AC mentions peak at ~10% of reviews in Apr-May, 0.7% by Nov)
Working hours 8:00-20:00, 30-minute start slots, earliest start 45 minutes from now (travel time). A job must finish before the customer's deadline.
Randomness is seeded by (service, date, slot, scenario), so the same question always gives the same slots.
"""
import datetime as dt, hashlib, re

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

# service: (match pattern, minutes, base chance a start slot is free)
SERVICES = {
    "Bathroom cleaning":        (r"bath ?room|washroom|toilet", 90, 0.55),
    "Kitchen cleaning":         (r"kitchen", 120, 0.50),
    "Sofa cleaning":            (r"sofa|couch", 60, 0.45),
    "Living room cleaning":     (r"living ?room|hall|drawing room", 90, 0.50),
    "Bedroom cleaning":         (r"bed ?room", 90, 0.50),
    "Full home deep cleaning":  (r"deep|full home|whole home|entire home", 300, 0.20),
    "Carpet cleaning":          (r"carpet|rug", 60, 0.45),
    "Mattress cleaning":        (r"mattress", 60, 0.45),
    "Balcony cleaning":         (r"balcony", 60, 0.55),
    "Haircut":                  (r"hair ?cut|haircut|trim", 45, 0.55),
    "Facial":                   (r"facial|clean ?up", 60, 0.45),
    "Manicure and pedicure":    (r"mani|pedi", 75, 0.50),
    "Waxing":                   (r"wax", 45, 0.55),
    "Threading":                (r"thread", 20, 0.60),
    "Makeup":                   (r"make ?up", 60, 0.35),
    "Massage":                  (r"massage|spa", 60, 0.40),
    "AC service":               (r"\bac\b|a\.c|air ?condition", 60, 0.50),
    "Plumber":                  (r"plumb|tap|leak", 60, 0.60),
    "Electrician":              (r"electric|switch|wiring", 60, 0.60),
    "Carpenter":                (r"carpent", 60, 0.50),
    "Pest control":             (r"pest|cockroach|termite", 90, 0.40),
    "InstaHelp quick help":     (r"insta ?help|quick help", 90, 0.70),
}


# Indicative prices in INR, SIMULATED placeholders for the prototype (labelled in the app). Not UC's prices.
PRICE = {"Bathroom cleaning": 499, "Kitchen cleaning": 799, "Sofa cleaning": 599, "Living room cleaning": 699, "Bedroom cleaning": 599,
         "Full home deep cleaning": 3499, "Carpet cleaning": 449, "Mattress cleaning": 449, "Balcony cleaning": 399,
         "Haircut": 349, "Facial": 999, "Manicure and pedicure": 899, "Waxing": 499, "Threading": 99, "Makeup": 1999,
         "Massage": 1299, "AC service": 599, "Plumber": 199, "Electrician": 199, "Carpenter": 199,
         "Pest control": 999, "InstaHelp quick help": 199}


# Busy days, applied automatically by date (no switch for the customer): weekends and festival weeks.
FESTIVAL_DAYS = {"2026-12-24", "2026-12-25", "2026-12-31", "2027-01-01", "2027-01-14", "2027-03-22", "2027-03-23"}


def busy_today(now=None):
    now = now or now_ist()
    return now.weekday() >= 5 or now.strftime("%Y-%m-%d") in FESTIVAL_DAYS


def scenario_label(busy, now=None):
    now = now or now_ist()
    if not busy:
        return "normal day"
    return "festival rush" if now.strftime("%Y-%m-%d") in FESTIVAL_DAYS else "weekend rush"


def canonical(name):
    n = str(name or "")
    for k in SERVICES:                                  # exact service name first
        if k.lower() == n.strip().lower():
            return k
    if re.search(SERVICES["Living room cleaning"][0], n, re.I):   # "living room/sofa" -> living room
        return "Living room cleaning"
    for k, (rx, _, _) in SERVICES.items():
        if re.search(rx, n, re.I):
            return k
    return None


def now_ist():
    return dt.datetime.now(IST).replace(second=0, microsecond=0)


def _start_of_search(now):
    t = now + dt.timedelta(minutes=45)                   # a professional needs at least ~45 min to reach
    t = t + dt.timedelta(minutes=(30 - t.minute % 30) % 30)
    if t.hour >= 20:
        t = (t + dt.timedelta(days=1)).replace(hour=8, minute=0)
    if t.hour < 8:
        t = t.replace(hour=8, minute=0)
    return t


def _free(service, t, now, busy):
    _, mins, base = SERVICES[service]
    hours_ahead = (t - now).total_seconds() / 3600
    p = base * (1.0 if service.startswith("InstaHelp") else 0.4 if hours_ahead < 2 else 0.7 if hours_ahead < 6 else 1.0)
    if t.hour >= 17:
        p *= 0.7
    if t.weekday() >= 5:
        p *= 0.8
    if busy:
        p *= 0.75 if service.startswith("InstaHelp") else 0.45   # quick-help pool is built for short notice
    if service == "AC service" and t.month in (4, 5, 6):
        p *= 0.4
    h = int(hashlib.sha1(f"{service}|{t:%Y-%m-%d %H:%M}|{busy}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return h < p


def mins_of(label, now=None):
    """Minutes from now for a label like "Today 2:00 PM" / "Tomorrow 8:00 AM" / "Sat 10:00 AM" (for sorting)."""
    now = now or now_ist()
    m = re.match(r"(\w+) (\d+):(\d+) (AM|PM)", label or "")
    if not m:
        return 10 ** 6
    day = {"Today": 0, "Tomorrow": 1}.get(m.group(1))
    if day is None:
        day = (["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].index(m.group(1)) - now.weekday()) % 7
    h = int(m.group(2)) % 12 + (12 if m.group(4) == "PM" else 0)
    return day * 1440 + h * 60 + int(m.group(3)) - (now.hour * 60 + now.minute)


def slots(service, deadline_hours, busy=False, now=None, limit=4):
    """Free start times for a service that finish before the deadline. Also the earliest slot after it."""
    service = canonical(service) or service
    if service not in SERVICES:
        return {"service": service, "known": False, "fits": [], "earliest_after": None}
    now = now or now_ist()
    mins = SERVICES[service][1]
    deadline = now + dt.timedelta(hours=float(deadline_hours or 48))
    t, fits, after = _start_of_search(now), [], None
    for _ in range(24 * 2 * 4):                          # search up to 4 days ahead
        if 8 <= t.hour < 20 and _free(service, t, now, busy):
            if t + dt.timedelta(minutes=mins) <= deadline:
                if len(fits) < limit:
                    fits.append(t)
            elif after is None:
                after = t
        if after and len(fits) >= limit:
            break
        t += dt.timedelta(minutes=30)
        if t.hour >= 20:
            t = (t + dt.timedelta(days=1)).replace(hour=8, minute=0)
    def fmt(x):                                          # "Today 2:00 PM" reads better than "Thu 2:00 PM"
        d = (x.date() - now.date()).days
        day = "Today" if d == 0 else "Tomorrow" if d == 1 else x.strftime("%a")
        return f"{day} {x:%-I:%M %p}"
    return {"service": service, "known": True, "minutes": mins,
            "fits": [fmt(x) for x in fits], "earliest_after": fmt(after) if after else None}
