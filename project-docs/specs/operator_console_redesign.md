# Operator Console redesign: one professional admin console for Metorite and Aroh

<!-- ste-tier: strict -->

**Status: ACTIVE, 2026-12-28.** Ishaan asked for the plan in chat on 2026-12-28.
On the same day he saw the mock, asked for icons, fewer words and clear groups,
and told the agents to build. He approves the captures before the merge to
`main` (§8). Task **6961** (OPC-0), epic 2253.

**This file owns** the navigation, the page layouts and the look of
`workbench/operator_console`. `operator_console_money.md` keeps the money words
and the money rules (D94). `operator_identity_and_access.md` keeps the roles.
`signin_and_joining.md` keeps who makes a member. `aroh_look.md` keeps the Aroh
colours.

**The mock:** `mockups/operator_console_redesign.html`. It is clickable, it
shows both brands, and all its data is sample data.

---

## 1. The result in one view

| | Today | After |
|---|---|---|
| Entries in the sidebar | 10, in 4 groups | 4, in one list |
| Tabs on a customer | 5 | 3 |
| Pages to set up one AI tier | 4 (Providers, Models, Tiers, Pricing) | 1 page with 2 tabs |
| Places that draw the same tiers | 2 (Tiers, Pricing) | 1 table |
| Row height in the customer list | 86 px | 44 px |
| Row acts | Words and boxes | Icons |

No write act that people use goes away. §5 lists each one and its new place.

## 2. What changed in the system

The console was drawn for one product that sold a flat seat. Four facts are
different now.

1. **Aroh is a product with its own console.** `operator.aroh.si` runs the same
   code with `BRAND=aroh`. Each console has its own database and customers.
2. **"Aroh" in the menu is an older thing.** The page `/aroh` and the customer
   tab "Aroh" belong to CP-APP. That was a separate Aroh app for a Metorite
   customer. The owner ended it on 2026-11-10 (task 2611). The removal was not
   built. So the Aroh console offers to connect Aroh to itself.
3. **Create a customer makes the company too** (SGN-8, dark). SGN-9 is a
   proposal. On Aroh, it stops an operator from making a member or an owner.
4. **Seats have tiers** (PLN-1 to PLN-5b). A flat list of plans does not fit.

## 3. The gaps

**Method.** All 11 pages and 5 customer tabs ran in a browser at 1440 px with
test data. Three also ran at 390 px. The findings below come from the layout
and the code. They do not depend on the test data. Nobody opened production.

### 3.1 Things to remove or merge

| # | Finding | Where |
|---|---|---|
| G1 | Two surfaces serve the ended CP-APP product | `/aroh`, customer tab "Aroh" |
| G2 | Tiers and Pricing each draw a card for the same tier. A tier needs both pages before it earns | `TierBoard.tsx`, `PriceBoard.tsx` |
| G3 | A setup checklist holds a permanent menu entry. A customer list banner repeats it | `/setup`, `page.tsx` |
| G4 | A takedown tool with one field holds a menu entry beside Customers | `/forms` |
| G5 | The customer list and Money show the same four money figures for each customer | `CustomerTable.tsx`, `MoneyBoard.tsx` |
| G6 | "Seat a person by email" repeats the seat act of the roster | `Actions.tsx` |
| G7 | The path Trial, Paid, Cancelled, Deleted sits on each customer. It shows "Cancelled" as the next step of a healthy account | `lifecycle.ts` |

### 3.2 Things that work badly

| # | Finding | Where |
|---|---|---|
| G8 | The content is 908 px wide on a 1440 px screen. The customer table does not fit, so the seat column is cut off | `globals.css`, `.wrap` |
| G9 | One money cell can hold a figure, an "est." chip and an info button. The same mark repeats on each row | `CustomerTable.tsx` |
| G10 | "Delete permanently" shows on each person, beside "Remove" | `MembersPanel` |
| G11 | Forms are always open. Billing starts with a form of 420 px, and the balance is below it | `Actions.tsx` |
| G12 | Confirm steps have three forms: a browser dialog, a row that opens, and none. Release a seat and Deactivate an operator run on one click | `Actions.tsx`, `OperatorAdmin.tsx` |
| G13 | On a phone the page title starts about 650 px down, below the whole menu | `globals.css` |
| G14 | A vendor alert pushes each page down, on each page | `ProviderAlert.tsx` |
| G15 | Most seat, credit and key acts reload the page, so the person loses the place | `Actions.tsx` |

### 3.3 Things that look unfinished

| # | Finding |
|---|---|
| G16 | The stylesheet has 16 font sizes, 5 of them with half pixels. It has 14 rules for capital letters |
| G17 | Status, category, vendor, count and warning all use the same pill shape. Nothing stands out |
| G18 | A page explains itself in long text. The Tiers page holds about 810 words, and Pricing about 680 |
| G19 | Internal words reach the screen: "Router", "litellm", "BYOK", "tier-vision", two env variable names |
| G20 | Two texts are wrong on Aroh. The forms field shows `forms.metorite.com`. The operator form names "our Microsoft directory", which D70 ended |

### 3.4 Data that exists and does not show

| # | Finding | Cost |
|---|---|---|
| G21 | The audit log takes a customer filter. The customer page does not show its own acts | Screen only |
| G22 | `GET /catalog/health` and `GET /catalog/providers` hold a fault list and a vendor registry. No screen reads them | Screen only (tasks 2458, 2483) |
| G23 | Customer payments (`/billing/orders`) have no operator read | New backend read |
| G24 | Who waits for a seat lives in the app database. This console cannot read it | New backend read |

## 4. The new design

### 4.0 The person we design for

A new employee of Aroh or Metorite opens the console on the first day, with no
training. Each menu entry answers one question that this person asks.

| Entry | The question | Tabs |
|---|---|---|
| **Customers** | Who are our customers, and who needs help? | Accounts, Public forms |
| **Money** | Do we earn? | By customer, by vendor |
| **AI** | What runs the AI, and what does it cost? | Tiers, Models |
| **Team** | Who works here, and who did what? | Activity, Staff |

**Things sit inside the thing that they belong to:**

- A vendor sells models. So each model sits under its vendor.
- A tier uses models. So each tier shows its models in order.
- Tiers group by job: Chat, Voice, Images, and Behind the scenes.
- Seats, credits, people and keys belong to a customer. So they show only there.

**The `?` button** in the top bar opens "How it fits". It shows six linked
steps: customer, seats, credits, tier, model, vendor. Each step has at most
eight words, and it opens its page.

**Links follow the same path.** A customer name in Money or Activity opens the
customer. A model in a tier opens the model, and "Used by" opens the tier. A
fault shows its count on the AI entry, then on the tab, then on the row.

### 4.1 What professional consoles do

| Rule | Source | Used here |
|---|---|---|
| A list is one full-width table with filters above it | Cloudscape, table view | Customers, Tiers, Models, Activity, Staff |
| A summary stays above the tabs. One tab holds one task. At most 7 tabs | Cloudscape, details page with tabs | Customer page |
| A detail page has a main column, and a side column for facts | Stripe, full-page apps | Customer Overview |
| Create and edit open over the page, so the list stays in place | Stripe, full-page apps | Dialogs, and the tier drawer |
| A hard act needs a dialog. The worst acts need a typed name | Cloudscape, delete patterns | §5 |
| Use an indicator only when a person must act. Pair colour with a shape | Carbon, status indicators | All tables |

Sources: [table view](https://cloudscape.design/patterns/resource-management/view/table-view),
[tabs](https://cloudscape.design/patterns/resource-management/details/details-page-with-tabs/),
[delete](https://cloudscape.design/patterns/resource-management/delete/),
[Stripe](https://docs.stripe.com/stripe-apps/patterns/full-page-apps.md),
[Carbon](https://carbondesignsystem.com/patterns/status-indicator-pattern/).

### 4.2 The navigation

| Today | Decision | New place | Old address |
|---|---|---|---|
| Customers | Keep | **Customers** `/`, tab Accounts | same |
| Public forms | Move | **Customers**, tab Public forms | `/forms` stays |
| Money | Keep | **Money** `/money` | same |
| Tiers & backups | Merge | **AI** `/ai`, tab Tiers | `/tiers` redirects |
| Pricing | Merge | **AI**, tab Tiers | `/pricing` redirects |
| Models | Merge | **AI**, tab Models `/ai/models` | `/models` redirects |
| Providers | Merge | **AI**, tab Models, as the group rows | `/providers` redirects |
| Activity | Move | **Team** `/team`, tab Activity | `/activity` redirects |
| Operators | Move | **Team**, tab Staff `/team/staff` | `/operators` redirects |
| Setup checklist | Remove the page | The open steps show on **AI**, until all are done | `/setup` redirects to `/ai` |
| Aroh | Delete | None | `/aroh` redirects to `/` |

The quick search (⌘K) gets the same list and keeps the old words as search
terms. A redirect keeps the query of the old address.

### 4.3 The pages

- **Customers.** One table of 8 columns: customer, status, alert, seats, credits
  left, we charged, profit, and the renew date. One line under the table says
  which profit is an estimate. The four cards go.
- **Customer.** The name with a pencil, the state, and icons for each act on the
  account. Five facts stay above the tabs. The tabs are Overview, Billing and
  People. API keys and the last acts of our staff sit on Overview.
- **Money.** Four figures, one chart, then a table by customer or by vendor.
- **AI, Tiers.** One row for each tier: its models in order, what we pay, what
  we charge, the margin and the state. A row opens a drawer with the models,
  the price and a test call. The credit price sits beside the tabs.
- **AI, Models.** One table. Each vendor is a group row with its state, its
  balance and its key acts. Its models are the rows below it. Tasks 2458 and
  2483 own model setup, and they build inside this table.
- **Team.** Activity is the log of today, with times in IST. Staff is the list
  of operators and their roles.

### 4.4 The look

From the `unslop` skill (Damir Sokolovsky, CC BY 4.0):

- **Product:** a few staff run each customer account, its seats, its credits
  and the AI behind it.
- **Character:** exact, dense, unhurried.
- **World:** an account ledger and a switchboard.
- **Moments:** the daily usage chart, and the tier table.
- **Signature:** the model chain. Linked nodes show the first model and its
  backups. Only a tier shows it.

**Rules:**

1. One neutral ground with one soft wash of the accent, and one accent. The accent marks the main button, the
   selected item and the chart. A tone colour shows only a real state.
2. The type sizes are 13, 14, 16, 20 and 24. The page title uses 24. A money
   figure uses 32, and a figure of the Usage tab uses 40. The weights are 400,
   500, 600 and 700. No label in capital letters.
3. Each space is a multiple of 4 px. A table row is 48 px. Numbers align right.
4. A state is a shape and a word: a circle, a diamond or a square. No pills.
5. **Few words.** A screen holds no text that explains the page. A label has at
   most three words. A dialog has one line of at most ten words. A page title
   shows once.
6. **Depth, not lines** (29 Dec 2026, task 7053. Decided by night-orch for Ishaan, review by Ishaan pending).
   A card is opaque, and a soft shadow lifts it. A line separates two rows only.
   Glass is for the menu, the top bar, a dialog, a drawer, the palette and an
   open menu. One wash of the accent sits at the left edge, behind the glass
   menu. It is the only gradient. Reduced transparency and forced colours turn
   the glass and the wash off. This replaces "no gradient, no glow and no shadow
   on a card". Fences: `theme.test.ts` and `ui.test.ts`.
7. **An act on a thing is an icon.** It sits beside the thing. The main button
   of a page is a plus and one noun. Each icon has a tooltip and an accessible
   name. A hard act turns red on hover, and its dialog names the target.
8. **One icon for one act, on each page:**

| Act | Icon | Act | Icon |
|---|---|---|---|
| Edit, rename, change | Pencil | Give a seat | Person with a tick |
| Add, create | Plus | Release a seat | Person with a minus |
| Suspend | Pause | Remove a person | Person with a cross |
| Resume | Play | Delete, remove a key or model | Bin |
| Cancel, revoke, deactivate | Circle with a bar | Replace a key | Key |
| Refresh | Round arrow | Make owner | Shield |
| Start paid plan | Card | Sign out | Door with an arrow |


### 4.5 One code base, two brands

**Aroh and Metorite have parity.** One layout draws both, from the same files.
No page, part or style file exists for one brand only.

**A brand changes tokens only.** Aroh keeps the colours of `aroh_look.md` §3,
between the `BRAND-LAYER` markers. When that file and `unslop` differ,
`aroh_look.md` wins. Metorite keeps its blue and graphite.
Both brands draw the wash of §4.4 rule 6, each from its own accent.

Both skins use Geist, which the app already ships. The console
imports nothing from `control_plane` (D35.4).

**The fence:** the parity test reads the source. It fails when a file outside
the allowlist reads `BRAND`. The allowlist starts with the files that need a
different fact today: the mark, the product name, the forms address, and "Make
owner" until SGN-9.

The same test compares the menu of both brands. OPC-1 adds it.

## 5. Each write act and its new place

**The Danger zone (Ishaan, 2026-12-29, task 7049).** An act that takes something
away has no place in a row of people or in the head of a customer. It is at the
bottom of what it acts on, in a closed section.

A staff role that may not do such an act does not see it. The server check stays the lock. `src/lib/dangerActs.ts`
holds the rule. Fences: `acts.test.ts` and `dangerActs.test.ts`.

Roles come from `operator_roles.py` and do not change. Each confirm step uses
one shared dialog. "Typed" means that the person types the name.

| Act | Role | New place | Confirm |
|---|---|---|---|
| Create a customer | editor | Customers, main button | Form |
| Start a paid plan | editor | Customer, header icon | Form |
| Add credits | editor, admin over 15,000 | Customer, main button | Form |
| Change the seat count | admin | Customer, pencil on Seats | Form with a reason |
| Give a seat | editor | People, icon in the Seat cell | Dialog |
| Release a seat | editor | People, icon in the Seat cell | Dialog (none today) |
| Change a seat tier, cancel the change | editor | People, pencil in the Seat cell | Dialog with the date |
| Make owner (Aroh) | editor | People, icon in the Role cell, until SGN-9 | Dialog |
| Remove a person, revoke an invite | editor | People, the person, Danger zone | Dialog |
| Delete a person | admin | People, the person, Danger zone, last | Typed |
| Rename the organization | editor | Customer, pencil on the name | Form |
| Resume, end the trial, reinstate | admin | Customer, header icon | Dialog with a reason |
| Suspend | admin | Customer, Overview, Danger zone | Dialog with a reason |
| Cancel the account | admin | Customer, Overview, Danger zone | Dialog with a reason |
| Mark the account deleted | admin | Customer, Overview, Danger zone, when cancelled | Typed |
| Purge the data | admin | Customer, Overview, Danger zone, when deleted | Typed, as today |
| Issue an API key | admin | Customer, Overview | Form, key shown once |
| Revoke an API key | admin | Customer, Overview | Dialog |
| Bind, order or remove a tier's models | admin | AI, tier drawer | Save |
| Set a tier price or a profit goal | admin | AI, tier drawer | Save |
| Set the credit price | admin | AI, pencil beside the tabs | Form |
| Set a vendor price for a model | admin | AI, Models, drawer | Save |
| Try a decision, speech or an image | admin | AI, tier drawer | None |
| Add, edit or remove a model, refresh prices | editor | AI, Models | Dialog for remove |
| Add, replace or remove a vendor key | admin | AI, Models, vendor row | Dialog for remove |
| Check the vendor balance | editor | AI, Models, refresh | None |
| Add an operator, change a role | admin | Team, Staff | Form |
| Deactivate an operator | admin | Team, Staff | Dialog (none today) |
| Find and take down a form | admin | Customers, Public forms | As today |
| Open or close an elevation window | admin | Account menu, when the Console requires it | As today |
| Sign out | any | Account menu | None |
| Give Aroh to a customer, connect the hub | admin | **Removed** (task 2611) | |

**A seat for a new address.** Today "Seat a person by email" makes a member on
Aroh. Until SGN-9 is decided, People keeps it as the button "Add a person" on
Aroh only. SGN-9 removes one button, and the layout does not change.

### 5.1 What the new console does not have

Ishaan sees this list before the merge. No item writes data.

- **"What if a vendor goes down?"** The old Tiers page tried it on paper. The
  state of each tier now shows a vendor that backs itself up.
- **"Models that no tier uses."** Each model now shows the tiers that use it.
- **The person filter of Activity** lists our staff and the loaded rows. The old
  one took any address.
- **On Metorite, a seat by email with no people list.** The old form worked when
  the list did not load. Now the act is on the row of the person.

**Before Pro goes on sale on Metorite:** "Give a seat" gives the first plan that
the price list sells. A second plan needs a choice in that dialog.

## 6. The slices

The agents build on one branch, `opc/redesign`, cut from `main`. No customer or
employee sees a half-built console. No slice changes a role or a money
rule. Only OPC-6 changes the database (§6.1).

| Slice | What it does | Files it owns | Tier |
|---|---|---|---|
| **OPC-1, base** (task 6962). Built and verified 2026-12-28 on `opc/redesign`, not on `main` | The shell, the 4 entries, the redirects, ⌘K, "How it fits". The shared parts: icon, icon button, table, tabs, dialog, drawer, status, chart. The two fences. It removes the CP-APP screens (task 2611) | `app/ui/`, `Header`, `globals.css`, the layout, the menu | HIGH |
| **OPC-2, customers** (task 6963). Built 2026-12-28 on `opc/redesign`, not on `main` | The Customers table, the customer page, People, Public forms | `app/page.tsx`, `app/customers/`, `app/forms/` | HIGH |
| **OPC-3, AI** (task 6964). Built 2026-12-28 on `opc/redesign`, not on `main` | The tier table and its drawer, the models by vendor, the credit price | `app/ai/`, and the old `tiers`, `pricing`, `models`, `providers` | HIGH |
| **OPC-4, money and team** (task 6965). Built 2026-12-28 on `opc/redesign`, not on `main` | Money, Activity, Staff, sign-in | `app/money/`, `app/team/`, `app/login/` | HIGH |
| **OPC-5, join** (task 6966). In check 2026-12-28. The old styles are gone | Delete the old styles. Walk each page on both brands, and each act of §5. Captures for Ishaan. One pull request to `main` | All | HIGH |

**Order.** OPC-1 is first and alone. OPC-2, OPC-3 and OPC-4 then run at the same
time, one agent and one worktree each. OPC-5 is last.

**How three agents do not collide.** An agent edits only the files that it
owns. It puts page styles in a CSS module beside the page. Only the lead edits
`app/ui/` and `globals.css`. An agent that needs a shared part asks the lead,
and does not make its own.

**OPC-1 has a limit.** It removes the old CP-APP screens only. It does not
touch the Aroh brand, the brand layer or `BRAND`. Before the merge to `main`, a
read on both production Consoles must show that no organization has the app on.
The Console API routes and tables stay for a later release (R6).

**Board work that gets a place, and is not in these slices:** the tier of each
model call (156) in the customer Overview. Failed sign-ins (711) in
Activity: §6.1 has it. Failure counts (3550, 3431) and WhatsApp number health (2709) as tabs
beside the AI pages. App promotion (5583) in Team. The reads of G23 and G24
need their own backend tasks.

### 6.1 OPC-6: the sign-ins that found no customer (task 711, H-176)

**Tier** HIGH. **Rung** 2, with the demo of task 2925. **Gate** the build and the
dark merge are agent-safe. The flip is `enforcement-flip` (`work_plan.md` §6 D4).
**Status:** built, dark.

**What.** A person signs in and belongs to no company on that box. Today only
the journal of the box knows it. Activity shows the address, the box, the last
time and the count, so staff can answer "I cannot sign in".

**How.** The Console writes one row for each address and box, in
`unrouted_signin` (migration 054). It writes at the two places of
`POST /registry/resolve` that answer an empty list. The flag is
`CUSTOMER_CONSOLE_RECORD_UNROUTED_SIGNINS`, off by default.

**What it keeps.** The address, the box, two times and a count. No name and no
IP address. A row lives 14 days at most, from the first try. The table holds
10,000 rows at most for each box. A sweeper runs each hour, also with the flag
off. So a row can stay one hour longer, and the table can hold more rows until the
next sweep.
The purge of a customer deletes the rows of its members. No act deletes one
address on request: the row goes by itself. The 14 days are a
proposal of the builder: the person who approves the flip decides them.

**Know this before you read the list:**

- An address is what the box sent. Not each box proves it, so no text may say
  "verified".
- A new customer passes here before the company exists. The list hides that
  person when the company is there.
- The list is wider than the log line `access_request_no_matching_org`. That
  line skips a person whose mail domain belongs to a customer.
- The count can be low: a write that waits more than 200 ms for a lock is lost.
- A box that does not call resolve records nothing. Check
  `CUSTOMER_CONSOLE_RESOLVE_ENABLED` and `SIGNIN_LANDING_ENABLED` before a flip.

**Not in this slice:** the flip, a mail or an alert, an "invite" act, and any
change of a sign-in answer.

**Done when:**

1. With the flag on, a resolve that lists no organization makes one row. A
   second one adds 1 to the count and moves the last time. The case of the
   letters makes no second row.
2. The status and the body are the same bytes with the flag on, with the flag
   off, with a write that fails, and with the row locked by another connection.
   The locked case answers in less than 1 second.
3. With the flag off, resolve writes no row.
4. These make no row: a 403 for a closed company, a resolve by staff, and a
   removed or suspended member or a company with the app off, on an app box. A
   company that is placed on an app box and never had the app does make a row.
5. The list hides a person who then gets a company on that box. It keeps a
   person whose company is on another box, or on none.
6. One sweep deletes a row that is 14 days old, also when the person tried
   again today. It deletes a row of a person who got a company, and each row
   above the cap of its box. It does so with the flag off.
7. Right after the purge of a company, no row holds the address of a member. A
   new try after that makes a new row.
8. `GET /signins/unrouted` gives a viewer 200 rows at most, newest first, and
   says when more exist. A box key and a caller with no key get a refusal.
9. After OPC-ID-9b, a person with a scope of assigned customers gets 403,
   because a row names no customer.
10. Activity hides the block while the Console does not record and holds no row,
    and on a Console that does not have the route. Any other failed read shows an
    error, and never an empty list.
11. No log line of this slice holds the address.

**Fences.** 1 to 8 and 11: `tests/unit/test_unrouted_signin_r8.py` (R8). 10:
`workbench/operator_console/src/lib/unrouted.test.ts`. 9 is advisory until
OPC-ID-9b is on `main`.

## 7. How we check it

For each slice:

1. `npm run typecheck`, `npm run test` and `npm run build` in
   `workbench/operator_console`.
2. The capture rig in `e2e/visual`, in both brands, light and dark, at 1440,
   1280 and 390 px. No page scrolls sideways.
3. A person looks at the captures beside the mock (`DESIGN.md` §8).
4. A new fence walks `src/app/api/operator`, and fails when a write route has
   no caller on a screen. OPC-1 adds it. It proves §5 on each later slice.
5. A new fence fails on a menu entry or a redirect with no page. OPC-1 adds it.
6. The parity fence of §4.5 passes, and each capture exists for both brands.
7. **The first-day test.** A fresh agent that did not read this file gets the
   running console and six questions. Which customer needs help? Who suspended
   Mira Clinics? What does Balanced cost us? Which vendor has no key? How do I
   give a person a seat? Who may add staff? It answers each one in at most
   three clicks. A miss is a defect of the layout.

Many tests in `src/lib` read the source of the pages. A slice that moves a page
updates its tests in the same pull request. It never deletes a safety test:
`console.test.ts`, `route_gate.test.ts`, `source.test.ts`, `identity.test.ts`,
`otp.test.ts` and `login.test.ts` keep their checks. `DESIGN.md` changes in
OPC-1, and `AGENTS.md` changes in the slice that moves a file it names.

## 8. The decisions

Ishaan told the agents to build on 2026-12-28, after he saw the mock. The build
uses the recommendation of each row. He can change one until the merge.

| # | Question | Used in the build |
|---|---|---|
| Q1 | The 4 entries and 3 customer tabs of §4 | Yes |
| Q2 | Join Tiers and Pricing. Pricing became its own page on purpose | Join. One tier is one row, and a missing price shows beside the model |
| Q3 | Task 6129 wants the onboarding gradient and pill buttons on the Aroh console, and a Metorite console that does not change | This plan replaces 6129. Both consoles change. Both were flat until task 7053 gave both the glass look (§4.4 rule 6) |
| Q4 | The first theme of each console | No change: Aroh light, Metorite dark |
| Q5 | The merge to `main` | It waits for Ishaan's yes on the captures |

**Named staff sign-in** has its own plan, task 6967. This redesign changes the
look of the sign-in screen only.

**Vijay's console.** The same code draws the Metorite console, so this
work changes it too. D243 lets this fleet merge. Post the captures on the task,
so he can look before the merge.
