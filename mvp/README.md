# Get it done: when there's no slot

Live app: https://uc-discovery-engine-mvp.vercel.app/

Prototype for a product case study on repeat bookings in home services. When a regular customer needs something done
by a time and the slot list is full, they book another app or call the pro directly. This assistant appears at that
moment: a "No slot when you need it?" button on a mock home screen opens it, the customer writes what they need and by
when, and it returns a plan of smaller services that still fit, with times and prices to book.

## How it works
- **One AI call per message** picks a tool: ask a question, make a plan, answer, or refuse. Each reply shows the tool.
- **Code, not the AI,** checks the (simulated) slots, adds backups, drops anything outside the app, removes phone
  numbers and flat numbers, reads explicit times ("7 pm", "in 3 hours"), and makes sure every service the customer
  named is checked.
- **InstaHelp is the last resort:** it only appears after a core cleaning service has been tried and shown full, and
  never for salon, AC or repairs (it doesn't count toward the repeat metric).
- **AI providers:** Groq first (open model, usually 1-3 s), a smaller Groq model if busy, then Google Gemini, then a
  plan built by rules in code. The customer always gets a reply.

## Simulated slots and prices
The first service the customer names is always treated as full before their deadline, because the assistant only
opens when the app shows no slot. The plan then shows its earliest free time and any alternatives that fit.
`api/_slots.py` documents the rules: fewer slots on the same day, evenings and weekends tighter, deep cleans scarcest,
AC scarce in April-June, and busier on weekends and festival days, set automatically by the date. Prices are
indicative placeholders. In the real app both would come from Urban Company's live data.

## What it never does
It does not book, message anyone, act on any account, or scrape any website. It never suggests discounts, surcharges,
paying a professional directly, or providers outside the app. Nothing typed is stored.

## Testing
- `evidence_log/agent_eval/`: 30 test messages labelled by hand, the runner, and results for three rounds.
- Local run with a fake AI: `MOCK_LLM=1 python3 mvp/local_server.py`, then open http://127.0.0.1:8787
