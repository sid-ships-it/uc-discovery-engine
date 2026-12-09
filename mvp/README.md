# Get it done: when there's no slot

Live app: https://uc-mypros.vercel.app (Vercel, root directory `mvp`).

Prototype for a product case study on repeat bookings in home services. When a regular customer goes to rebook and
finds no slot before their deadline, they book a competitor. Here the customer writes what they need and by when; the
assistant asks a question if something is missing, splits the job into smaller services, checks (simulated) slots
itself, uses backups when a service has no slot (InstaHelp quick help as the last one), and builds a plan with times the
customer can change before finalising.

Slots are SIMULATED (api/_slots.py, rules documented there): fewer slots within 2 hours, evenings and weekends tighter,
deep cleans scarcest, AC scarce in April-June (from the discovery engine's seasonal finding), and a "busy festival
weekend" switch. In the real app this would read Urban Company's live availability.

It does not book, message anyone, act on any account, or scrape any website. It never suggests discounts, surcharges,
paying a pro directly, or anything outside the app. Phone numbers, emails and flat numbers are removed before text is
sent to the AI (Google Gemini). Nothing typed is stored.

Agent: one AI call per message picks a tool (ask, plan, answer, out_of_scope). Slot checks, backups, removing anything
outside the app, and refusing pricing/booking requests are done in code, not left to the model. Each reply shows its tool.

Local test: `MOCK_LLM=1 python3 mvp/local_server.py` then open http://127.0.0.1:8787
