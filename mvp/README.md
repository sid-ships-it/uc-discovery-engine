# Get it done: when there's no slot

Live app: https://uc-mypros.vercel.app (Vercel, root directory `mvp`).

Prototype for a product case study on repeat bookings in home services. When a regular customer goes to rebook and
finds no slot before their deadline, they book a competitor. This assistant turns the goal and deadline
("guests in 5 hours, bathroom and living room") into the fewest smaller core services that could fit in time, in the
order to try them. The customer checks each in the app and taps "available" or "also no slot"; on "no slot" it
re-plans. It ends with when to book next time.

It does not book, see live slots, message anyone, act on any account, or scrape any website. It never suggests
discounts, surcharges, paying a pro directly, or quick 10-minute housekeeping. Phone numbers, emails and flat numbers
are removed before text is sent to the AI (Google Gemini). Nothing typed is stored.

Agent: a router picks one tool per message (plan_rescue, replan, answer, out_of_scope); each reply shows which tool
ran. Two rules are enforced in code, not left to the model: services already marked "no slot" are never suggested
again, and requests to book, pay extra, get discounts or InstaHelp are refused.

Local test: `MOCK_LLM=1 python3 mvp/local_server.py` then open http://127.0.0.1:8787
