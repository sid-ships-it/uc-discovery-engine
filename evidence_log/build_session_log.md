# Build Session Log — Discovery Engine

Purpose: the mentors grade **who drove the work**. This log records what I (the PM) asked the AI to do,
what it produced, and where I corrected, redirected or overrode it. Entries are written as they happen,
not reconstructed later.

Format per entry: **what the AI proposed → what I changed → why**.

---

## 2026-11-28

### S1. Tooling constraint set by me
- **AI proposed:** asked whether I had API access (Claude/OpenAI) or n8n/Zapier.
- **My call:** no API access for now. Gather from the open internet first, before any interviews.
- **Effect:** engine built as Python collectors + analysis with no paid API; LLM steps to be added later.

### S2. Rejected city-weighted collection
- **AI proposed:** a Reddit collector that pulled Pune and Mumbai twice as deep as other cities, because
  that is where my interviewees are.
- **My correction:** "don't be city specific, search all over India, at least the major cities."
- **Why:** weighting the cities where I happen to have friends would shape the engine's picture of the
  problem before the evidence says those cities are representative. City differences should be a
  *finding*, not something built into the sample.
- **Effect:** rebalanced to equal depth across 10 metros.

### S3. Dropped city-by-city Reddit search entirely; added UC-specific subs and competitors
- **AI proposed:** (after S2) the equal-depth, city-by-city search, which was also hitting the archive's
  rate limit: searches on large city subs like r/delhi failed repeatedly ("Timeout. Maybe slow down a bit").
- **My correction:** "drop the city-wise search in Reddit, it doesn't make sense. Check if there are any
  UC-like subreddits, and check all the competitors' data, maybe we find something there that answers
  our questions."
- **Why:** city subs are mostly noise for this question and expensive to search. A sub about UC itself
  concentrates the people who actually used it. And competitor data is where the *non-returners* show
  up: someone who stopped using UC does not review UC again, but they do review the app they moved to.
  That directly attacks the survivorship-bias requirement in the brief.
- **Effect:** see entries below.

## 2026-11-29

### S4. My observation: beauty and deep cleaning as the focus
- **Context:** after reading the collected reviews and Google's AI answer, I observed that beauty and
  deep cleaning seem to be the most asked-for services, they repeat, and UC insures them if something
  goes wrong.
- **What I asked the AI to do:** check each part against the data instead of accepting it.
- **What the data said (2026-11-29):**
  - *Most asked:* depends on the source. On Reddit, beauty is the most discussed category (36% of
    category mentions). In UC Play reviews it is 8%, and deep cleaning 2%; maids/InstaHelp (28%) and
    other cleaning (24%) lead. Reviews measure complaints, not bookings, so neither is booking volume.
    UC's own category mix is not yet extracted from the filings.
  - *Repeatable:* UC's IPO prospectus (p207) separates "high-frequency cleaning" (bathroom, balcony;
    weekly or monthly) from "professional cleaning" (deep cleaning). So bathroom cleaning repeats inside
    90 days; a full-home deep clean usually does not. Beauty runs on a 3 to 5 week cycle (to verify).
  - *Insurance:* confirmed on UC's own blog: the "Urban Company Insurance Protection Programme" covers
    damage during a booked service, "up to Rs. 10,000". Trustpilot reviewers who claimed say the payout
    fell short (e.g. Rs 2,500 on a damaged bathroom; "1/6 of the cost of the table").
- **Decision:** pending (mine).

## 2026-12-05

### S5. My interviews redirected the analysis
- **Context:** deadline moved to 9 Dec. I ran my interviews and gave five findings (research/INTERVIEW_FINDINGS.md):
  I1 first service decides; I2 after a good service the pro offers their number and a lower direct rate;
  I3 pros work several apps at once and miss bookings; I4 a different pro every time, people wish they had
  kept the first good pro's number; I5 repairs made worse by unskilled or rude pros.
- **What I asked the AI to do:** test each finding against the public corpus (test_interview_findings.py).
- **Result (keyword rules, star-weighted share of UC Play reviews):** I1 0.23%, I3 0.20%, I5 0.15% (almost all
  1-star); I2 0.05% and I4 0.10%. The two "nothing went wrong" findings (I2, I4) are nearly invisible in public
  reviews. Expected: a customer who moves to a good pro directly has no complaint to write. This is the
  survivorship gap the brief describes, and the interviews filled it.
- **Known weakness:** the keyword rules have false positives (e.g. "uninstallation" matched "uninstall";
  "commission" matched a complaint about overcharging). Precision to be measured with the golden set.
- **Decision:** pending (mine): which finding becomes the problem.

### S6. My golden-set labels exposed a scope error in the engine (2026-12-07)
- **What I did:** labelled the 20-item golden set myself. I refused to label rows that were about InstaHelp
  ("About insta service NA") or not about home services at all ("Not related to UC / our research"), and said
  the wants_same_pro column was useless because no one mentioned it directly.
- **What it exposed:** the engine had been counting InstaHelp reviews, which the metric excludes, and Reddit
  posts about property and business promotion. 6 of my 20 rows were out of scope.
- **What changed:** added a scope filter (build_corpus.py). 970 InstaHelp items and 379 off-topic Reddit items
  are now kept aside and never counted. Golden-set scoring now uses only in-scope rows.
- **On wants_same_pro:** agreed it is rare. Only 1 of my 20 said yes, which matches the engine (0.10% of reviews).
  The rarity is itself the finding: wanting the same pro shows up in interviews, not in public reviews.
- **A note that challenges my own idea:** two positive reviews said each time a different person came and each
  did a good job. So a different pro is not always a problem; it matters when the first one was very good.
- **Engine v2 after round 1:** removed 40 out-of-scope items from the model's training labels, and added my 7
  in-scope round-1 labels as extra training examples (fair only because round 2 tests on new rows). Cross-validated
  accuracy: went_wrong 83.1% -> 83.8%, theme group 66.7% -> 67.6%. Kept classify.v1.py for comparison.
- **Round 2:** 20 fresh in-scope items, none seen in training or round 1, including 6 rows the rare-signal rules
  flagged (blind: the sheet does not say which), so those rules are tested where they fire.

### S7. Round 2 and the scope call (2026-12-07)
- Labelled 20 fresh rows. I marked 10 as not in scope, using "in scope" to mean relevant to our problem, so mostly
  complaints were labelled (9 of 10 "went wrong: yes").
- Engine v2 on my 9 labelled rows: went_wrong 100%, theme 67%, wants_same_pro rule 78%, local/society rule 89%.
- Said again the wants_same_pro column was not useful. Dropped it from future golden sets; the engine still counts
  the signal, and its evidence comes from my interviews.
- Limit to state in the evidence log: round 2 tests the engine mainly on complaints, not on happy customers.
- My note on row 17 ("people are asking to pay them directly") matches the engine's go-direct rule on the same row.

### S8. I checked the UC app myself before building (2026-12-08)
- **Why:** the AI's first MVP idea (choose and rebook your pro) might already exist. A second AI's search said
  "partly"; the AI then verified its links (Handy Pro Team and UC Dubai "same cleaner" confirmed; several quoted
  sources could not be found).
- **What I saw in my own UC app (as a normal customer, no booking made):** at rebooking you can already select your
  previous pro, or "best available pro".
- **Effect:** dropped "choose your pro" and "pick a backup" as the differentiator. What remains unaddressed, per
  reviews and interviews: what happens AFTER you pick your previous pro and they drop out (silent switch to a
  stranger, no notes carried over), and what happens when no slot is available (I6).

### S9. Dropped "ask me before you switch my pro" (2026-12-08)
- **AI proposed:** lead the solution with "ask me before you switch my pro" (not found in any home-services app online).
- **My correction:** from the app, UC already asks the user before assigning the best-available pro, so this part is
  not solid; dropped. As a user, when there is no slot I simply leave and book a competitor app (matches R4, I6).
- **Lesson:** a feature "not found online" can still exist in the app. The in-app check beat the web search.

### S10. Chose the no-slot rescue, framed as "don't hand the booking to a competitor" (2026-12-08)
- **My idea:** an AI chat that understands "guests in 5 hours, need bathroom and room clean" and, when there is no slot,
  offers an alternative instead of letting me leave. Motive: don't transfer all the money we could earn to competitors
  just because our pros are busy at that slot.
- **AI checked it:** "describe your problem" AI already exists (Thumbtack, Angi AI Helper, FixWhistle; TaskRabbit in
  Claude checks availability). Re-planning around no slot and a deadline was not found. A second AI agreed; its
  Angi and TaskRabbit claims were verified.
- **AI pushed back on two parts, I agreed:** sending a nearby pro (pro management) and a surcharge (pricing) are banned;
  InstaHelp keeps money in UC but does not count toward the metric, so it stays out of the MVP.
- **Fixes adopted from the review:** a check-and-replan loop (the MVP cannot see slots), restraint rules, tap chips
  instead of typing, a "book by" tip for next time, DIY only as a last resort.

### S11. First live test: two corrections to the AI's plan (2026-12-09)
- **Test:** "facial, haircut, manicure-pedicure and home cleaned in the next 5 hours".
- **What the AI did wrong:** (1) told the customer to "visit a local neighborhood salon", sending the booking to a
  competitor, the exact thing the product exists to stop; (2) told the customer to do a manual wipe-down themselves;
  (3) suggested a full deep clean while warning it might not finish in time.
- **My correction:** "why are you asking the manual work to be done by the user, assign an InstaHelp to do that!"
- **Decision:** InstaHelp becomes the last-resort fallback before do-it-yourself. Trade-off recorded: it keeps the
  customer and revenue in UC but does not count toward the 90-day metric; options are tagged so this can be tracked.
- **Fixes:** rules now forbid anything outside the app (enforced in code: such options are dropped and the fallback
  text replaced); plans split jobs into smaller services (bathroom, kitchen, sofa; haircut, facial, mani-pedi) and never
  suggest a job that cannot finish in time.

### S12. Usability fix from my own test: don't re-plan on every click (2026-12-09)
- **Problem I hit:** with several options, clicking "no slot" on one re-planned and refreshed everything, so I lost the
  options I had not checked yet and had to wait each time.
- **My correction:** let me check each option in the app and mark it here; when I'm done, mark my final slots and
  customise the plan.
- **Change:** marks no longer trigger a re-plan. "Find more for what's left" re-plans once, keeping what I marked
  available and avoiding what had no slot; "This is my plan" builds the final list to book. First usability iteration.

### S13. Asked for simulated slots so the assistant does the checking (2026-12-09)
- **My push:** "this AI would look foolish since we just ask the user to check themselves... we need to simulate the slots."
- **Options I was given:** A random slots; B slots from rules grounded in the engine; C = B plus a busy-day switch.
- **Decision:** B + C. A left out: random slots can't be explained. Rules: same-day hardest, evenings and weekends
  tighter, deep cleans scarcest, AC scarce Apr-Jun (engine: AC ~10% of reviews in Apr-May vs 0.7% in Nov), festival
  rush switch. Same input gives the same slots, so tests repeat. Labelled "simulated" in the app.

### S14. Dropped the chips for a chat, added a starter prompt, prices and an app-style design (2026-12-09)
- **My calls:** remove the goal/deadline chips and let the customer write everything; keep a starter line ("take a look
  around your home and jot down what you want done today"); the welcome text must not look like an input box; the end
  "nothing is booked" looked incomplete, so add prices and a checkout-style summary; the graphics needed work.
- **Changes:** the assistant asks at most two questions, then plans; simulated indicative prices with a total and the
  price of the service it replaced; "Book all in the app" ends in a labelled prototype checkout; phone-style layout.

### S15. Caught InstaHelp offered instead of a salon service (2026-12-09)
- **My catch:** "why is this recommended instead of salon, what will InstaHelp do here?" Also time chips reshuffled.
- **Fix:** InstaHelp can only back up cleaning jobs, enforced in code. Salon with no slot shows the earliest time.

### S16. Locked Part 2 and the problem segment (2026-12-09)
- **Part 2:** option C. Category first (cleaning has the shortest need cycle, DRHP p207), then a funnel inside it:
  need returns x tries UC x a slot is free x the booking completes. Our product works on "a slot is free".
- **Segment:** regular cleaning customers in metros at the moment there is no slot before they need it (today or
  this weekend). Chosen over "anyone with a deadline" because regulars are the ones whose habit moves out of UC.

### S17. Sizing: raised "go elsewhere" to 70% and chose base + range (2026-12-09)
- **Kiro suggested** 30/50/70% for "of those who hit no slot, how many go elsewhere".
- **My call:** 70% as the base: "why someone with urgent work that needs to be done won't go to competitors when they
  hit a dead end". Kept the headline at base with the low-high range, since the high case stacks four optimistic guesses.

### S18. Widened the problem from cleaning to "no slot" in any category (2026-12-09)
- **Kiro's draft:** segment and sizing limited to regular cleaning customers (cleaning ~42-46%, shortest cycle).
- **My call:** "I would suggest no slot as the main problem instead of just cleaning." People hit no slot across
  services, and the MVP already handles salon, AC and repairs.
- **Decision:** problem = no slot before the customer needs it, any category. Segment defined by behaviour (regular
  metro customers at that moment), with cleaning shown as the biggest share. Rejected building for bad service: banned
  framing, ~8% of reviews, and UC already offers redo, warranty and insurance.
- **Correction to Kiro:** Kiro wrote that sizing assumed every category hits no slot equally. I disagreed: cleaning
  is definitely more than 50% of no-slot cases. Engine check: 13 of 28 named no-slot reviews (46%) are cleaning.

### S19. Agent eval, round 1: I labelled 30 test messages, the agent matched 20/29 (2026-12-09)
- **Set-up:** Kiro wrote 30 test messages covering every tool and hard rule; I labelled the correct tool for each
  before seeing any output. The set ran against the live app.
- **Result:** 20/29 strict (one 503 error). After I reviewed the outputs I accepted four alternatives (refusing a
  discount or "pay extra" is fine; asking for the date on "book at 3 pm" is fine; refusing mehendi is fine since it is
  not a listed service): 24/29. Hard-rule checks in code: 30/30 pass.
- **Failures:** wrote a poem when asked (A21); planned a vague fridge problem instead of asking (A11); refused a real
  bathroom need because the message also said "call me" (A22); generic refusals where I wanted specific ones (A18, A19:
  say it can't contact pros, and advise against paying a pro directly); A23 left as a disagreement.
- **Test bug:** round 1 ran at 11 pm, so "today" requests had no slots. Round 2 uses a fixed clock (Thu 10:00).
- **Fixes:** off-topic requests forced to out of scope in code; ask when there is no deadline or the problem is vague;
  plan the real need and say which part it can't do; specific refusals for contacting pros, paying directly and
  outside providers.

### S20. Agent eval, round 2 after fixes: 25/30 strict, 28/30 with my accepted alternatives (2026-12-09)
- Same 30 messages, fixed simulated clock (Thu 10:00), live app.
- Fixed from round 1: poem refused (A21); fridge now asks "what is the fridge doing?" (A11); "clean the bathroom,
  call me" now plans the bathroom and says it can't call (A22); specific replies for contacting a pro and paying directly.
- Still different from my label: A19 (I said answer; it refuses with the advice I asked for, so the reply is right but
  the tool name differs) and A23 ("deep clean in 30 minutes": I said ask; it plans and finds nothing that fits, which
  leaves the customer with an empty plan). Hard rules 30/30.

### S21. My review of round-2 plans: 1 of 19 items not needed, plus three fixes (2026-12-09)
- **Nudging:** I marked 1 of 19 plan items as not needed (5%): an Electrician for "fix the AC". Blank = none needed.
- **My catches:** "I can't call" shown when the customer only asked to book (A17); "deep clean" in 30 minutes is unclear,
  it should ask which part (A23); "clean the whole house" answered with InstaHelp without asking if a deep clean or a
  quick tidy was wanted, and Electrician instead of AC service (A24).
- **Fixes:** the note now matches the request (book vs call); AC -> AC service, tap -> Plumber; when nothing fits it
  asks what matters most instead of showing an empty plan; asks which rooms when a whole-house clean is unclear and time is short.

### S22. Rejected the first deck draft as reading like AI (2026-12-09)
- **Kiro's first draft:** 10 dense slides, the same table layout on every slide, long polished titles, little "I".
- **My call:** "make it look human... more human than AI."
- **Change:** first-person titles and text, about a third less text, a "what I got wrong" note on each story slide,
  my own corrections quoted on the MVP slide (lightly cleaned for typos; originals in S11, S13, S15), varied layouts.
  Facts unchanged.

### S23. User test 1: "this is just a chatbot", it was slow, and how would it sit inside UC? (2026-12-10)
- **Tester's words (relayed by me):** "this is just a chat bot, what's innovative? Why is this so slow? [got] 'The AI
  service is slow right now'. How are you going to integrate it in UC? Maybe show 1-2 clicks before this screen, then
  the chat opening could make more sense."
- **What it told me:** on its own the assistant looks like a generic chatbot; its value is the moment it appears.
- **Changes:** (1) the MVP now opens on a booking screen: pick a service, today's slots show "Full", a card says
  "No slot when you need it?", pick a deadline, and the assistant opens with the request already written and sent,
  so there's no typing. (2) If the AI is slow, it gives up after 25 seconds and code builds the plan from the message
  (services by keyword, deadline from phrases like "by 7 pm"), labelled as a rules-based plan.

### S24. Moved the entry to the home screen, under search (2026-12-10)
- **My call:** shared a screenshot of the UC home screen: "maybe we can add a button here and let users click it and
  then open the chatbot. I don't like the current button layout."
- **Change:** the MVP opens on a mock home screen (no UC name, logo or images): dark header, search bar, and a
  "No slot when you need it?" button right under search that opens the assistant. Category tiles still lead to a
  full-slots screen with the same card, for the moment a slot list comes back empty.

### S25. "Fix this AI, it's the backbone": moved to Groq, then re-ran the eval (2026-12-10)
- **My call:** "Fix this AI please, it's the backbone of our app; let's move to another AI if that's not going to work."
  Also: only the home-screen button should open the assistant; other tiles just say no slots are available.
- **What happened:** added Groq as the main AI. First live try failed: Kiro had hard-coded a retired model name
  (404, same mistake as F8). Now the app asks Groq which models exist and picks one (gpt-oss-120b), with a spare Groq
  model for rate limits, Gemini as third, and the rules-based plan last.
- **Live check, 12 requests:** 12/12 answered, median 1.5 s (Gemini alone: 8-44 s with timeouts).
- **Eval round 3 on Groq:** 25/30 strict, 28/30 with my accepted alternatives, hard rules 30/30. A23 ("deep clean in
  30 minutes") now asks first, matching my label. New difference: A06 ("plumber in 2 hours") asks because no simulated
  slot fits in time; I had labelled it plan.

### S26. User tests 2 and 3: "what value are you adding?" (2026-12-10)
- **Testers' feedback (relayed by me):** "Cleaning & Pest Control" next to "Pest Control" is confusing; had to scroll to
  see the no-slots message; "Thu/Fri" confuses, use today/tomorrow; the footer ("I can't book... Google Gemini") looks
  odd; asked "this looks expensive, give me only the important alternatives" and got the same plan; "I can't
  understand what value you're adding, it's just a chat box."
- **Changes:** tile renamed Home Cleaning; the no-slots message pops up over the screen; slot times read "Today 2:00 PM"
  / "Tomorrow"; footer removed (it also still said Gemini); "too expensive / only the important ones" now re-plans with
  the must-have services only (max 2), never a discount; every plan opens with the work done ("The app would have said
  no slots. I checked N services against your deadline, X fit, swapped Y"), and the welcome text says what it does.
- **What I take from it:** the assistant's work was invisible, so it read as a chatbot. Showing the checks is the value.

### S27. Testers again: InstaHelp jumped the queue, and the busy-day switch made no sense (2026-12-10)
- **Feedback (relayed by me):** make the value line light and italic; "bedroom cleaned and haircut in 3 hours" went
  straight to InstaHelp without showing that cleaning had no slot, so the "last resort" logic wasn't visible; remove
  the Normal day / Festival rush switch and set it automatically by date, with a line saying which applies today;
  show in the deck that InstaHelp is the last resort.
- **Changes:** InstaHelp can only be a backup, enforced in code: a core cleaning service is always tried first (added
  Bedroom cleaning, which was missing) and shown as "no slot" before InstaHelp appears. The switch is gone: weekends and
  festival days are busier automatically, and the header says "today: normal day / weekend rush (set by date)".

---

## Engine failures found during QA (for the Evidence Log's "where it failed")

Kept separate from my own corrections above: these are cases where the engine's logic was wrong and a
check caught it. They are not claimed as my steering.

| # | Stage | What went wrong | How it was caught | Fix | Impact |
|---|---|---|---|---|---|
| F1 | Competitor collector, "mentions UC" flag | The short pattern `\bUC\b` also matched **Urban Culture** reviews, where "UC" is that app's own initials ("UC wallet", "UC service is very good") | Audited flagged reviews that matched only the short pattern; Urban Culture had 10 of 22 | On Urban Culture's listing, require the full name "Urban Company" | UC-mention count 125 → 115; 10 false comparisons removed |
| F2 | App Store collector | Apple's public review feed returned **zero** reviews for the UC app across every page and sort order | Volume check after collection | Not fixable from public sources. iOS left out; recorded as a coverage gap | Discovery runs on Android reviews only; note in limitations |
| F3 | Reddit collector | Full-text search on large subs (r/delhi, r/india) repeatedly returned HTTP 422 "Timeout"; a first run collected 0 posts for some subs | Log showed `gave up` lines | Measured the archive's limits, moved to small pages, then (on my direction) dropped city subs for title search on national subs | Reddit volume is lower than planned; recorded |
| F4 | Play expansion collector | Reported 16,000 "new" reviews with zero overlap, though its first 4,000 should have matched the existing pull. The two collectors hashed review ids differently, so the id-based dedupe never matched | A zero-overlap result was implausible, so I re-checked on (date, rating, text) | Dedupe on content, not on ids | 16,338 → 8,852 genuinely new; 7,016 copies of existing reviews and 769 internal repeats removed |
| F5 | Trustpilot parser, dedupe | "Treat a review as a duplicate if its text is the start of a longer one" merged two different people who both wrote just "Unreliable service" | Counted review headers in the raw files (215) against parsed records (214), then found which title went missing | Short texts (under 40 characters) must now match exactly; only longer cut-off copies are merged | 214 → 215 reviews; no customer lost |
| F6 | Unified corpus, dedupe | Deduping app-store reviews on identical text removed 3,178 UC reviews and 5,922 competitor reviews. 82% of the removed UC ones were 5-star one-liners ("good", 619 times; "good service", 301): different people, same words. It made the negativity bias worse | Removed count was implausibly high; broke it down by star and length | App-store reviews dedupe on review id only; text dedupe kept for Reddit and filings | UC Play 13,528 → 16,852 kept; 5-star share of sample 37.7% → 46.5% |
| F7 | Unified corpus, scope | The engine counted InstaHelp reviews (excluded from the metric) and off-topic Reddit posts. My first fix also had a bug: the word "installation" matched "insta", and "instant workers" was missed | the PM's golden-set notes marked 6 of 20 rows out of scope; I compared his rows with the engine's | Scope filter with a word-boundary pattern incl. "instant help/workers" | 970 InstaHelp + 379 off-topic items moved out of counts; filter catches 6 of the 8 rows the PM excluded (the 2 missed are competitor reviews, which are not counted as UC anyway) |
| F8 | MVP, first live deploy | The AI call failed with a 404: the Gemini model name was hard-coded and is not available to the key (Google renames and retires models) | the PM ran the first real task on the live app and saw "AI service error (404)" | The app now asks Google which models the key can use and picks a fast, stable one; on a 404 it picks another and retries | Live MVP works without depending on one model name |
| F9 | Part 1, first Pages deploy | GitHub Pages deploy step failed: the workflow did not declare the github-pages environment | Added the environment, configure-pages and a commit-back step; rerun passed and the page loads logged out |
| F10 | MVP, live | The AI service returned 503 (overloaded), then timeouts and 429 (free quota) | One AI call per message instead of two, switch to another model on 503/timeout, stable models preferred, 60 s limit |
| F11 | MVP, live test | Offered a slot 4 minutes away; mapped "living room" to sofa cleaning; plan left a gap with no backup | 45-minute travel lead time; exact name mapping; code adds InstaHelp as last backup for cleaning |
| F12 | MVP, user test 1 | A tester got "The AI service is slow right now"; live timing showed 8 s, 44 s, then a 503 at 23 s | 25-second AI budget, then a code-only plan built from the message, labelled as such |
| F13 | MVP, switching to Groq | First Groq call returned 404: Kiro hard-coded `llama-3.3-70b-versatile`, which is retired | Discover models from Groq's list, prefer strong chat models, re-pick on 404; spare model for rate limits |
| F14 | MVP, live check after user tests | Same request (guests at 7 pm, 4 services) planned fine twice, then once said "nothing can be finished in time": the AI sometimes returns a wrong deadline or no usable services | Code reads explicit times ("7 pm", "in 3 hours") and overrides the AI; if the AI's services find nothing, code retries with services it detects before saying nothing fits |
| F15 | MVP, 15-run stability check | Same 4-service request: 15/15 answered (median 2.2 s), but 2 runs planned only 2 of the 4 named services | Code adds every service the customer named that the AI left out (unless they asked to cut the plan) |

---

## Evidence of AI output I rejected or corrected (for the Evidence Log, 2–3 required)

| # | What the AI produced | What was wrong | What I did |
|---|---|---|---|
| R1 | City-weighted Reddit sample (Pune/Mumbai ×2) | Biases the problem toward my interview cities | Rejected; equal weight, then dropped city search (S2, S3) |
| R2 | (2026-12-07) MVP option A, "Before you go direct" check: customer enters the pro's direct offer and the tool shows what they lose (damage cover, warranty, recourse) | "Why would a customer say on the app that they are going via the cleaner just because he offered money next time?" Nobody announces they are about to bypass the app. The trigger moment does not exist in the product | Dropped. Moved to choosing a pro by ratings (T1) |
| R3 | (2026-12-08) Two metric-breakdown frameworks from another AI, for Part 2 | Generic app funnel with no step for the need coming back or for going direct; unsourced numbers (45-55% of repeaters by day 30, 30% baseline, +1.5-2.5% effect size, salon every 21-35 days); bathroom cleaning put on a 60-90+ day cycle when UC's own prospectus (p207) calls it high-frequency; InstaHelp counted as a repeat when the brief excludes it; SQL on UC data we don't have | Kept the exact formula with exclusions, time to second booking, redo/refund guardrails and the 30-day early read; corrected InstaHelp and the cleaning cycle; dropped every unsourced number. Part 2 became category first, then a funnel (S16) |
