# My Pros: keep and rebook the pro you trust

Live app: https://uc-mypros.vercel.app (Vercel, root directory `mvp`).

Prototype for a product case study on repeat bookings in home services.
After a good job, customers trust that one professional, then get a stranger next time and go direct.
My Pros remembers the pros a customer liked (in their own browser), and plans the next booking so they can
ask for that pro in the app, pick a good backup themselves if that pro is busy, and tell the new pro what
was done last time.

It does not book, message anyone, act on any account, or scrape any website. It works only from what the
customer types. Phone numbers, emails and flat numbers are removed before text is sent to the AI (Google Gemini).
Nothing typed is stored on the server; saved pros stay in the user's browser.

Agent: a router picks one tool per message (log_jobs, plan_next, answer, out_of_scope) and each reply shows
which tool ran. Requests to book, message, pay directly or get discounts are refused.
