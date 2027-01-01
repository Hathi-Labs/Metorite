# Operator Console — money clarity and the UI rebuild (WS-50)

**Status:** ACTIVE. Minted 2026-10-09 by **D94**. Verified against the code on
2026-10-09 at `main` `5405a0b7f`.

- Slice 0 (the backend): merged in PR #779.
- Slices 1 and 2: merged in PR #782.
- Slice 3a (a price on a manual grant): merged in PR #786.
- Slice 3: merged in PR #789.
- Slice 4: merged in PR #788.
- Slice 5: merged in PR #794. Slice 6 (the visual pass) ran on every slice
  before its PR.
- Slice 5b (a margin per price, the cached price on every card, AI margin on
  Money): merged in PR #796. The owner set every price at a 60 percent margin on
  2026-10-09 (D94 follow-up, recorded in the PR).
- Slice 7a (the usage reads take a date range): merged in PR #798. Slice 7b
  (the period picker): BUILT.
- Open gaps: HANDOFF H-283 and H-284.

**Owner request, 2026-10-09.** The owner wants to see, for each customer, what
their AI costs us and what we charge them. The owner also wants no ambiguity
anywhere in the console.

## 1. The problem, measured on 2026-10-09

1. **No page shows revenue, cost and profit together.** The customer page shows
   seat revenue (MRR, in rupees) and AI cost (in dollars) in separate panels. No
   page adds credit revenue to seat revenue. No page shows AI cost in rupees. No
   page shows profit, for one customer or for the business.
2. **Six labels name the vendor cost:** "Our cost", "Cost to us", "Provider
   cost", "Vendor cost", "Cost" and "costs us".
3. **"Margin" names four different numbers.** `/usage` and the customer page
   show a ratio of credits to dollars ("2.5× cost"). The breakdown shows a
   realised percent. `/pricing` shows a planned percent and a 7-day percent.
4. **The realised margin values a FREE credit as revenue.** It multiplies every
   credit spent by the current credit price, and a trial or promotion credit
   earned nothing.
5. **Runway hides its own window.** It divides the balance by the average
   daily spend of the last 7 days. The panel around it says "last 30 days".
6. **Every explanation lives in a `title` attribute.** It is invisible until a
   person suspects it exists, and it does not work on a touch screen. The
   customer page and `/usage` have almost none.
7. **Internal codes reach the screen:** H-numbers, D-numbers, migration
   numbers, env var names, "Router", "litellm", "BYOK", raw JSON.
8. **Two acts are both called "Activate".** "Activate subscription" (billing)
   and "Activate account" (lifecycle) differ, and only a hint says how.

## 2. Scope and non-goals

**In scope:** the Operator Console (`workbench/operator_console`), and one
additive Console read (§3).

**Non-goals:**

- No change to what a customer is billed. This work reads money. It never
  moves money.
- No change to the customer-facing app (`workbench/control_plane`).
- No new pricing decision. The credit price and the seat price stay where the
  owner sets them (`/pricing`, `plan_catalog`).
- The "not attributed" email calls (97 percent of email calls on 2026-10-09)
  are an attribution defect in the email pipeline. It is out of scope here.

## 3. The money model (D94)

One vocabulary, on every page. `src/lib/money.ts` is its only home.

| Word | Meaning | Unit |
|---|---|---|
| **We charged** | Seat revenue for the period, plus the value of PAID credits the customer spent | ₹ |
| **Seats** | Seats bought × the plan price, for an active subscription | ₹ a month |
| **Paid credits** | Credits spent from a `purchase` lot, at the price that lot was sold at | ₹ |
| **AI cost** | What the AI vendors charged us for this customer's calls | ₹, with $ in the tooltip |
| **Given away** | The AI cost of calls paid with FREE credits (trial, promotion, grant, refund) | ₹ |
| **Profit** | We charged − AI cost | ₹ |
| **Margin** | Profit ÷ We charged | percent |
| **Credits left** | The credit balance | credits |
| **Days left** | Credits left ÷ average credits a day over the last 7 days | days |

**D94 rules:**

1. **A free credit is not revenue.** Its AI cost is "Given away".
2. **Rupees everywhere.** A dollar figure converts at the planning rate saved
   on `/pricing`. The tooltip shows the dollar figure and the rate.
3. **"We charged" is the value of what the customer used in the period**, not
   cash received. Cash received (credits bought) is on the customer's
   "Credits and billing" tab. Seats count only when a payment is on record: a
   provider and a paid period, also one that ended (Ishaan, 2026-12-28, task
   7044). An operator can set a customer active with no
   payment, and that customer earns us nothing.
4. **One PR per slice**, in order, each merged and deployed before the next.

**Slice 0 — the backend (BUILT).** Migration `036_credit_draw.sql` adds
`credit_draw`, one row per lot that a usage charge drew from.
`store.add_credit` writes the rows in the same transaction as the ledger row.
A charge that no lot covers writes one more row with a NULL `lot_id`.
`GET /admin/usage/orgs` gains, per row: `paidCredits`, `paidValueInr`,
`unpricedPaidCredits`, `freeCredits`, `unbackedCredits`, `lifePaidUsed`,
`lifePaidValueInr`, `lifeUnpricedPaidUsed`, `lifeFreeUsed` and `creditsLast7Days`. The view gains
`drawsSince`, and the saved credit price as `inrPerCredit` and `usdToInr`.

**An estimate is labelled, never hidden.** Draws begin when migration 036
applies. For the part of a window before `drawsSince`, the console splits the
untraced credits by the customer's lifetime lot mix and labels the figure
"estimated". A `purchase` lot with no recorded price is valued at the current
credit price and labelled the same way.

## 3a. The clean start (OPC-8, task 7048)

**Decided for Aroh by Ishaan, 2026-12-29.** No Aroh customer has a real paid plan
now. Each one is a free test customer, so each one gets a clean start. The act on
a Metorite customer is Vijay's. The page opens only with `OPERATOR_CLEAN_START`.
`deploy/gcp/gcp.prod.conf` holds the value of Aroh production, and Metorite has none.

`POST /orgs/clean-start` takes a list of customers, and only an admin may send it.
For each customer, in one transaction:

1. **State.** The organization and the subscription go to `trial` with the given
   end date. The paid period and the provider go, so no Renews date and no seat
   money stay. This is the only way from `active` back to `trial`. The graph of
   `lifecycle.py` still refuses it.
2. **Credits.** One `adjustment` row brings the balance to the given number, up or
   down. The rest of each old lot moves to `credit_lot.credits_retired`, and one
   free lot of the given number opens. So the balance and the lots agree. An open
   hold is not spent, so the act counts it as part of the balance.
3. **Start date.** `organization.counts_from` holds 00:00 in India of a day. The
   operator reads of usage, charges, draws and AI cost count from it. `older=true`
   counts everything. The 7-day burn and "last seen" ignore it, because an alert
   needs them. The vendor bill and the customer's own pages ignore it too.
4. **Record.** `control_audit` gets `org.clean_start` with the run, the reason and
   the old and new values.

**What it leaves alone.** People, seats, chats, files, connections, keys, usage
rows and ledger rows stay. No mail goes out. The spend gate does not change.

**Who it leaves alone.** `cancelled` and `deleted` always. `suspended` needs its own
tick. A customer with a captured online payment needs its own tick too.

**The run.** `dry_run` is true by default and writes nothing. Each customer is its
own transaction, so one failure stops that customer only.

**The name of a run.** One name changes no customer twice. The page makes the name
from the two dates and the credits. So a second click or a reload on the same day
gives nothing again. On a later day the start day changes, so it is a new run. The
preview shows it.

**Facts to know.**

- A trial has no credits below zero, and an active customer has 100.
- The end date of a trial only shows. Nothing stops a customer on that day.
- The old seats stay. A paid plan that starts later adds its seats to them.
- A seat change that waits for the end of the old period keeps its date.

Fences: `tests/unit/test_customer_console_clean_start.py` (R8),
`tests/unit/test_aroh_operator_clean_start_setting.py`, `cleanStart.test.ts` and
`countsFrom.test.ts`.

## 3b. How a new company starts (OPC-9, task 7055)

Ishaan, 2026-12-29: "New companies can start with 5,000 credits and trial till
31 March 2027." This is for Aroh. Metorite keeps its values, and Vijay decides
those.

- Two settings of the deployment hold the start: `CUSTOMER_CONSOLE_STARTER_CREDITS`
  and `CUSTOMER_CONSOLE_TRIAL_ENDS_ON`. Blank keeps 500 credits and 14 days.
- The console form and the self sign-up use the same create act, so both get them.
- The trial holds the whole fixed day in India. When that day is over, the normal
  14 days apply with no act by anybody.
- A company that joins near the fixed day gets a short trial. The end date is a
  display date, and nothing stops on it.
- A bad value gives the normal start, and a log line names it.
- The two limits of the free credits stay: one grant for each owner email, and 20
  grants in 24 hours.
- A repeat of a create, and a customer that exists, change nothing.

Fences: `test_customer_console_new_company_start.py` and `test_aroh_new_company_start_setting.py`.

## 3c. The credit limit (task 7139)

Ishaan, 2026-12-29: "AI stops after 5,000 credits." and "If someone goes out of
credit, we should be able to give them more credits." This is for Aroh.

- `CUSTOMER_CONSOLE_SPEND_GATE` turns the limit on. Off, nothing in this section shows.
- **The last credit.** With `CUSTOMER_CONSOLE_SPEND_TO_LAST_CREDIT` on, a call may
  start while any credit is left. The last answer
  pays its real price, so it can end a little below zero. No company has the grace
  of 100 credits then, paid or trial. Ishaan decided this on 2026-12-29.
- **Answers side by side at the end.** A reserve does not count as spent, on a page
  or at the gate. While credits are left, the running answers of a company may
  reserve up to 800 credits more than is left (`store.LAST_CREDIT_OVERLAP`), so 10
  helpers of one agent run together at the usual reserve of 80 or less. After that
  a call is refused.
  The first call that does not fit in what is left reserves what is left, or 80
  credits when that is more (`store.LAST_CREDIT_CALL`). So one large document can
  start near the end, and it does not block a colleague. The next calls must fit
  in the 800 with their full reserve, so ten large documents cannot start at once.
  That one large answer can cost more than its reserve, and the company then ends
  further below zero. A sandbox step always reserves its full price, because its
  bill stops at its reserve. It uses none of the 800, so a long step never stops the
  chats of a company. The other doors (speech, pictures, search)
  reserve nothing, and they stop when the credits are used.
- **The warning.** `credits.credit_notice` is the one rule. A balance at zero or
  below is `out`. When 80% is used, it is `low`. A one-time grant has no month, so
  the 80% is of the balance just after the last top-up (`store.last_top_up_by_org`).
  A clean start counts as a top-up, and a correction does not.
  So a company that got credits only by a correction gets no `low`. For goodwill
  credits, staff use "Free". The customer's admin sees a line above each page, and staff see "No
  credits" or "Low credits" in the customer list. A new company that got no free
  credits shows "No credits" too.
- **The price.** With `CUSTOMER_CONSOLE_SHOW_CREDIT_PRICE` on, each customer page
  shows the price in `credit_price`, the one that "We charged" reads. With no saved
  price, no page shows rupees. Ishaan, 2026-12-29: "Rs 1 per credit" on Aroh.
  Metorite sends no price, so its pages keep ₹10.
- **The switch.** On Aroh, `AROH_CREDIT_LIMIT` turns on the gate, the last credit and
  the estimate of a stopped answer together. It refuses to go on with no contact.
- **The contact.** `CUSTOMER_CONSOLE_CREDIT_CONTACT` holds the email address that a
  customer writes to, until a customer can pay in the app. The repository is public,
  so no file holds it. `deploy/gcp/infra.sh credit-contact` reads it from the keyboard
  and stores it on the VM. With no address, a page shows none.
- **The numbers check.** `GET /credits/check` is read-only and for staff. It lists
  each customer whose usage rows, ledger, lots or reserves do not agree. An empty
  list is good. `credit_check.py` owns the rules.
- **Add credits.** Until a customer can pay in the app, the button sends a request.
  It charges nothing and adds nothing. A company has one open request, and staff
  see the person, the number and the time on the customer. A top-up closes it.
  With no top-up it ends after 7 days, so staff can also leave it. When a top-up and
  a request come in the same second, the request can stay open. Staff read the
  history before they add credits a second time.
  When payment comes, the same button opens the payment. So the right to spend
  (`billing:purchase`) shows it. A Manager without that right sees no button.
- **Ask an admin.** A member asks at most once a day. The admins see how many
  people asked in the line above each page. The answer names nobody. Both asks are rows of `control_audit`
  (`credits.requested`, `credits.asked`), so they need no table of their own.
- **The chat at zero.** It is a calm notice with no reference, no raw text and no
  copy button. The Billing page shows 0, and small text says how much the next
  top-up pays back.
- **The contact on the screen** shows only in a small "Need help?" line.
  Fences: `test_customer_console_credit_ask.py` (R8), `test_billing_proxy_route.py`
  and `outOfCreditsCard.test.ts`.

Fences: `test_customer_console_credit_notice.py` (R8),
`test_customer_console_credit_check.py` (R8), `test_aroh_credit_limit_setting.py`, `creditNotice.test.ts` and `roster.test.ts`.

## 4. The slices

Every slice is **AGENT-SAFE**. None flips a flag, moves money or writes a live
organization.

| Slice | What | Done when |
|---|---|---|
| 0 | `credit_draw` and the usage read fields (§3) | `test_customer_console_credit_draw.py` passes against a real Postgres |
| 1 | `lib/money.ts`: the D94 model, one function per word, with the estimate flags | `money.test.ts` covers paid, free, unbacked, unpriced, the estimate, and a missing credit price |
| 2 | `Explain`: an ⓘ tooltip that opens on hover, focus and tap, and a glossary in `lib/glossary.ts`. Each tooltip shows the definition, the formula and the row's own numbers | Every money figure on the customer page and on Money has an `Explain`. `glossary.test.ts` fails on an entry with no formula |
| 3 | Customer page: a money strip, a lifecycle bar, tabs, one "Start paid plan" act, one seats panel, the rupee value on a credit grant | The strip shows We charged, AI cost, Profit, Margin, Credits left and Days left for the last 30 days |
| 3a | `POST /credits/grant` takes an optional `price_paid_inr`, legal only on `manual` or `purchase` with positive credits. The lot records what the customer paid | `test_customer_console_manual_credits.py` passes against a real Postgres |
| 4 | Customer list columns from §3, and a Money page that replaces AI usage, with the vendor bill moved onto it | The ratio "× cost" appears on no page |
| 5 | Navigation groups, plain words, no internal codes, Activity in sentences, a Setup page for the go-live checklist | `words`-style test refuses `H-[0-9]`, `D[0-9]`, `migration [0-9]` and env names in rendered strings |
| 7 | A chosen date range. `/admin/usage/orgs`, `/admin/usage/daily`, `/admin/usage/breakdown` and `/providers/spend` take `from` and `to`: inclusive calendar days in India. With no `from`, every read answers the last N days as before. The Money page and the customer page get a range picker | `test_customer_console_usage_range.py` passes against a real Postgres: the India-midnight edges, the daily span, the default unchanged, and a 422 for an unanswerable range |
| 6 | A visual pass: dark, light and phone width, with the fixture rig in `e2e/visual/` | Screenshots of every page reviewed before each PR |

## 5. Files

- Backend: `infra/customer_console/036_credit_draw.sql`,
  `apps/services/customer_console/customer_console/store.py`
  (`record_draws`, `draws_by_org`), `.../main.py` (`OrgUsageRow`,
  `OrgUsageView`, `admin_usage_by_org`, `_ORG_PURGE_KEEPS_TABLES`).
- Console: `workbench/operator_console/src/lib/usage.ts`, `src/lib/money.ts`
  (new), `src/lib/glossary.ts` (new), `src/app/Explain.tsx` (new),
  `src/app/customers/[slug]/*`, `src/app/page.tsx`, `src/app/CustomerTable.tsx`,
  `src/app/usage/*`, `src/app/Header.tsx`.

## 6. Verification

```bash
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_customer_console_credit_draw.py \
  tests/unit/test_customer_console_credit_lots.py \
  tests/unit/test_org_purge_console.py -q
cd workbench/operator_console && npx tsc --noEmit && npx vitest run && npm run build
```

## 7. Fences (R7)

- `tests/unit/test_customer_console_credit_draw.py`: the draw rows, the
  overdraft row, the window split and the sold-at price.
- `tests/unit/test_org_purge_console.py`: `credit_draw` is in the purge keeps.
- `workbench/operator_console/src/lib/money.test.ts` (slice 1).
- `workbench/operator_console/src/lib/glossary.test.ts` (slice 2).
