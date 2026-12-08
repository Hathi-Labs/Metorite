# Compass: the founder's destination, the monthly review, and a plan that changes on the record

> **Product:** Metorite (customer name Aroh) · **Workstream:** WS-DIR · **Updated:** 2026-12-09 · **Owner:** vjvarada

> **Status: ACTIVE (D262, accepted by delegation).** The owner asked for the plan in chat on 2026-12-08. The owner then wrote: "whatever you think is sound ... realistically achievable ... plan it out and put it up on Metorite". So the recommendations of §9.1 stand by delegation. Points 2 and 4 wait for a confirm on epic 5708.

> **Built:** nothing yet. DIR-0 (task 5709) writes this spec.

> **Verified against code on 2026-12-09** at `origin/main` `548b8403fa`, for each path of §11.

> **Board:** project "Compass (Founder Direction)" under Metorite Application. Epic task 5708. Slices and demos are in §7.

> **Names.** WS-DIR, the slice prefix DIR-n, the flag `COMPASS_ORGS` and the app name "Compass" did not occur on `main` before this spec (R2).

> **Gate summary.** Each build row is AGENT-SAFE and ships dark. §9.3 names the owner gates.

> **Research first.** `project-docs/research/founder_direction_2026-12.md`, and the research comments of 2026-12-08 on task 5304.

---

## 0. The answer in one screen

**A founder takes a company to a destination.** The destination can be an IPO, a sale, a lifestyle business, or growth with no exit. The same discount, late project or hire is good or bad, depending on the destination. So Compass starts from the destination.

1. **The destination.** The founder states the path, the date and the target in a short session with Mira. It sits above the goal tree, and only the founder and the named co-owners see it (§5.1).
2. **One set of measures.** Goals with measures (tier A of `people_intelligence.md`) roll up to the destination. The money measures come from the books (§5.2).
3. **"Where do we stand?"** A review shows each figure with its source, the drivers of the path, and what Aroh cannot see yet (§5.3).
4. **The monthly review.** Each miss splits into "the plan was off" and "we fell short". The founder confirms what the plan counts on. Mira argues the case against the plan (§4.4, §5.4, §5.6).
5. **Change course on the record.** A re-plan is a founder decision. Each answer makes a new plan version, and the old one stays (§5.5).
6. **Later rungs:** the flow from enquiry to cash, and the worth of a lever. Then scenarios and pivots, and the team.

**The founder is the first user. The team comes at rung 7.** The pilot is Fracktal Works. Tally is connected. Its CRM holds 575 deals, but only 12 have a close date and none has a lost reason. So the first review shows the open pipeline, and lists the gaps.

**The mockups:** `specs/mockups/company_direction.html` (eight screens, at 390 px and at desktop width).

---

## 1. The owner's ask

The owner's words, in chat on 2026-12-08, shortened:

```text
"review this again from the perspective of ... somebody who runs the entire
company and the founder who actually wants to take the company somewhere.
Whether it's to IPO, whether it's to cash out/acquisition, or a lifestyle
business. Aroh needs to enable them ... run the company in the direction of
their vision and goal ... iterate and adapt to changing market scenarios,
changing goals, and even pivots ... be as critical as possible and only
distill it to the main core things that need to be built."

"whatever you think is sound and ultimately will be a product that will be
loved by all SMEs and MSMEs in India ... realistically achievable ... with
proper UI/UX ... the system needs to be able to work with people in a way in
which people will actually like it ... plan it out and put it up on
Metorite."
```

This spec follows three earlier rounds of the same day: the CFO lens, the revenue seat and the value flow. Their research is in the research note.

---

## 2. Scope and non-goals

### 2.1 In scope

- The destination record and its privacy (§5.1).
- Money measures from the books, and progress in the unit of the path (§5.2).
- The review, the monthly review, and the Monday line (§4, §5.3).
- Assumptions ("what we are counting on"), the miss split, plan versions, and Mira's challenge (§5.4 to §5.6).
- The Compass page, and the chat twin of each act (§4, §6).
- The ladder of rungs 1 to 7, with full rows for rungs 1 to 3 (§7).

### 2.2 Non-goals

1. **No statutory books.** Tally, Zoho Books and Business Central stay the record (`operations_apps.md` §1.2).
2. **No second store of goals or measures.** The destination is a Goal. Its targets and assumptions are tier A measures (`people_intelligence.md` §4).
3. **No second decision primitive.** A re-plan is a `pm_decisions` row (ALN-2a).
4. **No act on money, and no message to a customer, without a person** (D131, CLAUDE.md §3a rule 3).
5. **No score of a person** (ALN-Q5, D240). A figure is about a goal or a record.
6. **No outside market research** in rungs 1 to 3. A market figure that the founder states carries the estimate mark.
7. **No review email on a schedule** until the send job of H-111 exists (`projects_reports.md`).
8. **Later:** exit checklists, a data room, the wealth gap, a WhatsApp line, and outside market research.

---

## 3. What exists, and the gap

Checked on `origin/main` and the board on 2026-12-09.

| Need | What exists | State | The gap |
|---|---|---|---|
| A top goal | The Goal type, `pm_task_types.is_goal` and `pm_tasks.goal_task_id` (migration 516) | On main | No period above the year, no path, no privacy rule for an exit plan |
| Goals with measures | Tier A of `people_intelligence.md`, PPL-A1 to PPL-A7 (tasks 3873 to 3879) | Backlog | Not started |
| A decision for a named person | `pm_decisions`, `routes/projects/decisions.py` (ALN-2a) | On main | No re-plan kind yet |
| Books reads | Tally bridge `trial_balance`, `profit_and_loss`, `outstanding`, `stock_summary`. Zoho Books API invoices with balance | On main | Zoho Books has no op for the P&L of the org |
| CRM reports | `routes/crm/reports.py`: pipeline, funnel, win/loss, owners. The Reports tab is live | On main | Imported deals carry no lost reason, and no close date until the f4 backfill |
| Number checks | `number_check.py`, `number_sense.py` | On main | None |
| Scheduled report email | The saved reports of Projects, with a weekly schedule | Send not built (H-111) | No monthly send |
| A model of what the company is | `company_model.md` (WS-ONT) | Backlog | Holds definitions, not plan values |

**Data on production (read-only counts, 2026-12-08 and 2026-12-09).** Books are connected in three orgs, through three different doors: a Tally MCP, a Zoho Books MCP and a Zoho Books API. The Tally org (Fracktal Works) has 575 deals, 18 stage moves, 12 deals with a close date and no deal with a lost reason. So a win rate cannot show for the pilot until deals carry a reason and a close date.

---

## 4. The experience

### 4.1 Principles

Each rule has its source in the research note. The mockups in `specs/mockups/company_direction.html` show each screen of this section.

1. **The founder first.** One honest monthly ritual gives value before any nudge to the team does.
2. **App first, plain words.** Compass opens on the destination. Setup sits behind one button (UX harness, task 5593). Members see "What we are counting on", "the plan was off" and "we fell short". The words "assumption" and "variance" stay in specs.
3. **Show the result while setting up.** The destination card fills as the founder answers (the setup rule of 2026-10-27).
4. **Phone first.** For 71% of Indian MSMEs, the smartphone is the main business device (PayNearby MSME index 2025). Each Compass screen works at 390 px, and every money figure uses lakh and crore (`numberFormat.mjs`).
5. **Every number opens its source.** A figure that rests on an outside or an entered value carries the estimate mark. A figure that `number_check` rejects does not show.
6. **Say what Aroh cannot see.** Each review ends with "What Aroh cannot see yet", and one fix button for each gap.
7. **The founder decides.** Mira prepares, checks and argues. She never approves a change to the plan (Microsoft's guidelines for human-AI interaction, Amershi et al. 2019. Anthropic, Project Vend 2).
8. **Calm.** One monthly review, one Monday line, and no other interrupt in rungs 1 to 3.
9. **Progress, not pressure.** Show progress toward the destination. Treat a setback gently. A setback weighs two to three times more than progress (Amabile and Kramer, *The Progress Principle*).
10. **Full chat parity.** Each act on the page also works in the chat (owner rule of 2026-11-01).

### 4.2 The Compass page (DIR-4)

The page shows four parts, from the top:

1. **The destination card.** The path, the date, the target, and the progress in the unit of the path (§5.2). "How we know" opens the sources.
2. **"Where do we stand?"** One button. It runs the review (§5.3) in the chat dock, and shows the newest review.
3. **Past reviews.** One line each, newest first.
4. **"What Aroh cannot see yet".** Each gap has a fix button, such as "Connect your books" or "Link this project to its order".

"Set our destination" (§4.3), "Monthly review" (§4.4) and "Plan history" (§5.5) sit in the app bar. Rung 4 adds "The flow".

### 4.3 Set the destination (DIR-2)

1. The founder taps "Set our destination", or says it in the chat.
2. Mira asks at most 8 questions, one at a time, in plain words:
   - Where do you want the company in 3 to 7 years? A listing, a sale, a business that pays you well for fewer hours, or growth with no exit?
   - By when?
   - What number would tell you that you got there?
   - What will your role be after it?
   - What will you not do to get there?
   - Who owns the company with you?
   - Where do you play, and how do you win, in two lines?
3. The card beside the chat fills as each answer lands.
4. One write card shows the whole destination. The founder confirms it. Nothing is saved before the confirm.

### 4.4 The monthly review (DIR-9)

A guided review of 20 to 30 minutes. One step per screen, with Back and Next. The founder may stop and come back later.

| Step | What the founder sees | What the founder does |
|---|---|---|
| 1. The numbers | Each goal against target. Each miss split into "the plan was off ₹X" and "we fell short ₹Y" | Opens a source, or asks Mira why |
| 2. What we are counting on | Each assumption with its status: holding, at risk or broken | Taps "still true", "at risk" or "no longer true" |
| 3. Risks and chances | At most 5 of each, priced, each with a source | Marks one to act on |
| 4. Mira's challenge | The case against the plan, its records, and Mira's track record | Agrees, or says why not |
| 5. Decide and commit | The open re-plan decisions, and space for three priorities | Answers each decision, and sets the priorities |

The review saves as one document. The founder can share it with co-founders, an advisor or the accountant by link.

### 4.5 The Monday line (DIR-12)

The founder's 07:30 brief on Monday carries one Compass line. It holds three parts:
- where the destination stands, with its arrow
- the biggest change of the week
- the one priority that matters most, from the last review

Only the founder and the named co-owners get it.

### 4.6 Words that members see

| Member word | Spec word |
|---|---|
| Destination | The top Goal, with the period `horizon` |
| What we are counting on | Assumption |
| The plan was off | Planning variance |
| We fell short | Operating variance |
| Mira's challenge | The case-against pass |
| Plan history | Plan versions |
| Change course | A re-plan decision |

---

## 5. The model

### 5.1 The destination (DIR-1)

- **One destination for each org.** It is a Goal with the period `horizon`, a multi-year period above the year. It amends `people_intelligence.md` §4.2 (D262).
- **The path:** `ipo`, `sale`, `lifestyle` or `growth`. One column on the goal, next to the tier A columns of PPL-A4.
- **The target:** 1 to 3 tier A measures (PPL-A5) with a target date. Examples:
  - "Company value ₹60 to 80 crore by March 2031" (sale)
  - "EBITDA over ₹1 crore in 2 of 3 years by FY 2029" (IPO)
  - "Take-home ₹2 lakh a month, 30 hours a week" (lifestyle)
- **The policy:** two lines in the goal's description: where we play, and how we win.
- **Privacy.** The destination lives in a private project of the founder. The founder shares it with named co-owners through a D12 grant. A year goal may name it as its parent. A reader who cannot open it sees "a goal you cannot open", never its title (tier A §4.4).
- **A change of the destination** makes a new plan version (§5.5).
- **The migration** is expand only, and takes the next free number at build time (R1, R6).
- **DIR-1 starts with a design check.** Three rules are not yet proven:
  - `core.assert_goal_link` lets a writer link only a Goal that the writer can see. So the founder links the year goals, or a co-owner grant lets a lead see the destination.
  - A D12 grant on a private project for named co-owners.
  - A parent goal in another project, for the tier A parent of PPL-A4.
  The check writes its answer into this section before the migration.

### 5.2 Measures, money from the books, and progress in the path's unit (DIR-5, DIR-6)

**Six money measures, each defined once in code:**
- revenue
- gross margin
- EBITDA by financial year
- debtor days
- cash
- top-5 customer share

Their measure source kind is `books`. When ONT-3d exists, each definition points to the company-model measure.

**Where the values come from:**
- **Tally:** the bridge reports (`trial_balance`, `profit_and_loss`, `outstanding`).
- **Zoho Books:** invoices with balance. Its API has no P&L of the org, so revenue comes from invoices, and EBITDA needs the books MCP or an entered figure.

**The refresh starts with a design check (DIR-5).**
- A scheduled read of a connection, as its connecting admin, is the connector rung of `proactive_loop.md` (CSY-R0, CSY-1, CSY-2, LOOP-12, LOOP-13).
- The workflow engine starts an unattended run only for an org on `WORKFLOW_UNATTENDED_ORGS`. `jobs/unattended.py` keeps the at-most-once ledger of such runs. It does not read a connection.
- A finding on books data reaches only the connecting admin (`proactive_loop.md` §8.5).
- Each value passes `number_check` before it is saved.
- Until the check passes, rung 2 refreshes when the founder runs "Where do we stand?" in the chat.

**Progress in the unit of the path (DIR-6):**

| Path | What the card shows | Rule |
|---|---|---|
| Sale | A value range: trailing EBITDA × a multiple range | The founder or an advisor enters and confirms the multiple range. Aroh never picks it. The range carries the estimate mark |
| IPO | The eligibility line of NSE Emerge: EBITDA of ₹1 crore from operations in 2 of the last 3 financial years, positive net worth, positive FCFE in 2 of 3 years, post-issue paid-up capital up to ₹25 crore | NSE circular NSE/CML/65739, 23 Dec 2024. Each test is annual. DIR-3 reads the NSE definition of FCFE first. Until then, the line shows FCFE as "check with your auditor". The SEBI consultation paper of 14 Oct 2026 shows as "proposed" only, until a notification |
| Lifestyle | Take-home against target, and the cash reserve in months of fixed cost | Take-home is entered or read from a named ledger account |
| Growth | Revenue and EBITDA growth against the targets | None |

### 5.3 The review: "Where do we stand?" (DIR-3)

**One skill composes the review in the founder's own turn, as the founder.** It reads:
- the books, through the connection
- the CRM reports
- Projects

**Code computes each figure:**
- the revenue and margin trend
- debtor days and ageing
- the open pipeline by stage, and the win rate when deals carry a reason and a close date
- top-1 and top-5 customer share
- cash
- the drivers of the path (§5.2)

**Where the arithmetic runs.** A server tool in the gateway computes each figure in Python, from the tool results of the reads. It does not use `compute_run`, which waits on an owner flip (KG-25).

**The rules:**
- Each figure passes `number_check`.
- The model writes the words, and never a figure.
- "What Aroh cannot see yet" lists each missing source, with its fix.
- The review saves as one document through the one file writer.
- Model calls go through the Router, under one usage name and a credit cap.

### 5.4 What we are counting on, and the miss split (DIR-7, DIR-8)

**An assumption** is a tier A measure with the kind `assumption`. It holds:
- an expected range
- an owner
- a test date
- a status: `guess`, `holding`, `at risk` or `broken`

The status comes from the newest value against the range. The owner may also set it, with a reason. "Broken" needs two periods outside the range.

**The miss split.** For each goal measure in a period, code computes three figures:
- **The plan miss.** The original target against the target that the actual assumption values give.
- **The execution miss.** The actual against that revised target.
- **The total miss.** The two parts sum to it.

Example: revenue missed by ₹40 lakh. ₹30 lakh is the plan, because the market grew 4% and not 10%. ₹10 lakh is execution, because the win rate fell.

A measure with no linked assumption shows the total only, with the note "add what we are counting on to split this".

### 5.5 Plan versions and changing course (DIR-10)

**Three triggers raise a re-plan proposal:**
- an assumption "broken" for two periods
- a total miss over the founder's threshold, with a small execution part
- a change of the destination

**The proposal** is one `pm_decisions` row for the founder, with 2 to 4 options. For example: keep the plan, lower the target, or change the bet.

**The answer** writes a plan version: a dated snapshot of the targets and assumptions of the destination's tree. The old version stays. "Plan history" lists the versions, each with its reason.

**A pivot** is a new path or a new policy. It makes a new version, and proposes company-model changes through ONT-5. Nothing changes the plan without a founder answer (D235.4).

### 5.6 Mira's challenge (DIR-11)

One pass on the decide tier, before each monthly review, under one usage name and a credit cap. It finds the strongest evidence against the three biggest assumptions.

The rules:
1. **Each claim cites a record.** A claim with no record drops.
2. **A base rate or a range comes before any point value.**
3. **The pass reads the data before the founder's notes,** so it does not echo a hoped-for answer.
4. **Each forecast of the pass is scored later** against the outcome. The card shows the track record.

### 5.7 Privacy and tenancy

1. **Each table is tenant-scoped,** under FORCE row level security at the `get_db()` seam (R5).
2. **The destination, its versions and its reviews** follow the D12 grant of the founder's private project.
3. **The team sees goals, never the path or the exit target,** until rung 7 sets its own rule.
4. **Books data reaches a member** only through §8.5 of `proactive_loop.md`.
5. **No figure names a person** (ALN-Q5).

---

## 6. Shell manifest (R9)

| Part | Value |
|---|---|
| Section | Apps |
| Team | Founders and co-owners |
| Purpose | "Where the company is going, where it stands, and why" |
| Jobs | Set our destination (§4.3). Where do we stand? (§5.3). Monthly review (§4.4). Change course (§5.5) |
| Search provider | Reviews and plan versions, by title |
| "Needs you" items | An open re-plan decision (through the waiting seam) |
| Home card | The destination card, for the founder and co-owners only |
| Agent | Mira, with the chat tools of each job |
| Status | `preview` until the owner approves the DIR-4 captures (D145) |

---

## 7. The ladder and the slices

Each rung ends in its demo on production, on the pilot (D211). Each slice blocks its demo, and demo N blocks demo N+1. The tags are `Compass Rung N` and `Demo`. All slice tasks are in the project "Compass (Founder Direction)". Rungs 4 to 7 have one design row each, which writes their slice rows (`orchestration_playbook.md` §6d rule 8).

### 7.1 Rung 1: the founder sets a destination and gets an honest review (demo task 5714)

| Row | Task | Outcome | Tier · gate | Flag | Fence (R7) | Depends on |
|---|---|---|---|---|---|---|
| DIR-0 | 5709 | This spec, its INDEX row, D262, the research note, the cohesion-map row, the pointer lines | LOW docs · AGENT-SAFE · spec-auditor | none | `test_index_completeness.py`, `test_decision_ids.py`, `test_cohesion_map.py`, ste-lint on the added lines | none |
| DIR-1 | 5710 | The destination on a Goal: `horizon`, the path, privacy (§5.1) | HIGH (migration, visibility) · AGENT-SAFE dark | `COMPASS_ORGS` | `test_company_direction_destination_r8.py` (new) | DIR-0, PPL-A4 (3876), PPL-A5 (3877) |
| DIR-2 | 5711 | Set the destination with Mira, and the chat tools `get_destination` and `set_destination` (§4.3) | STANDARD · AGENT-SAFE dark | `COMPASS_ORGS` | `test_chat_parity.py`, a Vitest of the card (new) | DIR-1 |
| DIR-3 | 5712 | The review "Where do we stand?" (§5.3) | HIGH (model calls, credits, connector reads) · AGENT-SAFE dark | `COMPASS_ORGS` | `test_company_direction_review.py` (new) | DIR-1 |
| DIR-4 | 5713 | The Compass page v1 (§4.2, §6) | STANDARD UI · owner preview before the nav entry goes live | `COMPASS_ORGS` | The UI conformance suite, the UI gate, a Vitest of the page (new) | DIR-2, DIR-3 |

**Done when (each task holds the full text):**
- **DIR-1:** one destination per org. A year goal under it. A member outside the grant reads no title, path or target. A second destination is refused.
- **DIR-2:** in a scripted session of 8 answers, the card shows each value before the confirm, and nothing saves before it.
- **DIR-3:** on Tally fixtures, each figure has a source link. The eligibility line is right for 3 fixture years. A missing source is listed with its fix. A figure that `number_check` rejects does not show.
- **DIR-4:** the UI gate captures pass. A member outside the grant sees no Compass entry and gets a 404.

### 7.2 Rung 2: goals under the destination move with the books (demo task 5721)

| Row | Task | Outcome | Tier · gate | Flag | Fence (R7) | Depends on |
|---|---|---|---|---|---|---|
| DIR-5 | 5716 | Six money measures from the books, refreshed as the connecting admin (§5.2) | HIGH (connector reads, credits) · AGENT-SAFE dark | `COMPASS_ORGS` | `test_company_direction_books_measures_r8.py` (new) | PPL-A6 (3878), DIR-1 |
| DIR-6 | 5718 | Progress in the unit of the path (§5.2) | STANDARD · AGENT-SAFE dark | `COMPASS_ORGS` | `test_company_direction_progress.py` (new) | DIR-5 |
| PPL-A6, PPL-A7 | 3878, 3879 | Sourced measures and the goal tree view, from tier A | As in `people_intelligence.md` §4.7 | `GOAL_ALIGN_ORGS` | As there | As there |

**Done when:**
- **DIR-5:** on Tally fixtures, the six measures equal the hand-computed values. A value that fails `number_check` is not saved. A refresh for an org that is not on the list does not run.
- **DIR-6:** fixtures for each path give the expected card. With no multiple entered, the sale card shows "add a multiple range" and no value.

### 7.3 Rung 3: the monthly review and a new plan version (demo task 5728)

| Row | Task | Outcome | Tier · gate | Flag | Fence (R7) | Depends on |
|---|---|---|---|---|---|---|
| DIR-7 | 5722 | What we are counting on (§5.4) | HIGH (migration) · AGENT-SAFE dark | `COMPASS_ORGS` | `test_company_direction_assumptions_r8.py` (new) | PPL-A5 (3877) |
| DIR-8 | 5723 | The miss split (§5.4) | STANDARD · AGENT-SAFE dark | `COMPASS_ORGS` | `test_company_direction_variance.py` (new) | DIR-7 |
| DIR-9 | 5724 | The monthly review in five steps (§4.4) | STANDARD UI · owner preview | `COMPASS_ORGS` | `test_chat_parity.py`, the UI gate | DIR-8, DIR-10, DIR-11 |
| DIR-10 | 5725 | Change course, and plan versions (§5.5) | HIGH (migration, decision writes) · AGENT-SAFE dark | `COMPASS_ORGS` | `test_company_direction_plan_versions_r8.py` (new) | DIR-7 |
| DIR-11 | 5726 | Mira's challenge (§5.6) | HIGH (model calls, credits) · AGENT-SAFE dark | `COMPASS_ORGS` | `test_company_direction_challenge.py` (new) | DIR-7 |
| DIR-12 | 5727 | The Monday line (§4.5) | STANDARD · AGENT-SAFE dark | `COMPASS_ORGS` | `test_company_direction_brief_line.py` (new) | DIR-9 |

**Done when:**
- **DIR-7:** a value outside the range sets "at risk". Two periods outside set "broken". A reader inherits the visibility of the goal.
- **DIR-8:** fixtures with known driver values give the expected split, and the parts sum to the total.
- **DIR-9:** a scripted review runs end to end at 390 px and on desktop. Each step has a chat twin.
- **DIR-10:** a broken assumption raises one decision. The answer makes version 2, and version 1 stays readable. Without an answer, nothing changes.
- **DIR-11:** each claim cites a record that exists. A claim with no record drops. The run stays inside its credit cap.
- **DIR-12:** the founder's Monday brief holds the line, and a team member's brief does not.

### 7.4 Rung 4: the flow from enquiry to cash (demo task 5731)

DIR-13 (task 5730) writes this section. Its design names three things:
- **The stages.** The CRM statuses and the books ageing come first.
- **The two numbers at each stage:** the value waiting and the days it waits, checked by Little's law.
- **The leaks:** lost deals by named competitor, discounts, rework, and debts over 90 days.

A named competitor on a lost deal needs a row in `crm_app.md`.

### 7.5 Rung 5: what a lever is worth to the destination (demo task 5733)

DIR-14 (task 5732) writes this section. It defines `value_at_stake` on the finding contract (`proactive_loop.md` §6.1), in the unit of the path. It waits on the ONT rung 1 demo (task 5305), because margin by product family needs the Finance area of the company model.

### 7.6 Rung 6: scenarios, signposts and pivots (demo task 5735)

DIR-15 (task 5734) writes this section. A scenario holds the values of the assumptions it implies. A signpost raises a re-plan through DIR-10, and never changes the plan by itself.

### 7.7 Rung 7: the team moves with it (demo task 5738)

DIR-16 (task 5736) writes this section. It covers three things:
- "Your part of the plan" in the My Day of a goal owner.
- Priced nudges by role, through LOOP-29 to LOOP-31.
- The rule that a member sees amounts on records they can open, and never the path or the margins.

It waits on LOOP-30 (task 4198).

### 7.8 Later

Exit checklists and a data room. The wealth gap (Exit Planning Institute). A WhatsApp line. Outside market research. A review email on a schedule, after H-111. Each one gets a row and a task when it enters a rung.

---

## 8. Measures and targets

| Measure | How it is counted | Target for the pilot |
|---|---|---|
| Setup time | Minutes from "Set our destination" to the confirm | Under 10 minutes |
| Sourced figures | The share of review figures with a source link | 100% |
| Honest gaps | The share of missing sources that "What Aroh cannot see yet" lists | 100% on the fixtures |
| Review completion | Monthly reviews finished out of months since setup | Reported, no target before the pilot |
| Re-plans on the record | Plan changes made through a decision | 100% |
| Challenge track record | Hit rate of Mira's flagged risks after 3 months | Reported |

---

## 9. Decisions and owner gates

### 9.1 D262: the recommendations accepted by delegation on 2026-12-08

The owner delegated the choices in chat. The owner may overrule any point on epic 5708. Points 2 and 4 wait for a confirm, because point 2 amends D240.

1. **The founder is the first user.** The team comes at rung 7.
2. **The destination is a Goal with the period `horizon`, above the year.** It amends `people_intelligence.md` §4.2.
3. **Plan values have one home:** targets, assumptions and plan versions live in the tier A store. Definitions stay in the company model (cohesion-map row, `building_blocks.md` §10.1).
4. **The pilot is Fracktal Works.**
5. **A cost split** (rung 5 and later) is proposed by Aroh and certified by a person.
6. **Aroh never picks a valuation multiple.** The founder or an advisor enters it.

### 9.2 What D262 amends

- `people_intelligence.md` §4.2. A period `horizon` sits above the year, and the tree may hold the destination above its three levels.
- `building_blocks.md` §10.1. One new row for plan values.
- `proactive_loop.md` §6.1. A pointer to `value_at_stake` (rung 5).

### 9.3 Owner gates and open questions

| Id | Question or gate | Recommended default |
|---|---|---|
| Gate | The nav entry of Compass (owner preview, D145) | At DIR-4 |
| Gate | Each production flag flip, with captures first (D218) | At each demo |
| Gate | `WORKFLOW_UNATTENDED_ORGS` for the pilot (DIR-5) | At the rung 2 demo |
| Gate | An eval over USD 0.50 | Owner OK first |
| DIR-Q1 | The founder's miss threshold for a re-plan trigger | 10% of the target |
| DIR-Q2 | Who besides the founder gets the Monday line | The named co-owners only |

---

## 10. Fences and verification commands

| Rule | Fence (R7) |
|---|---|
| The spec is in the INDEX | `test_index_completeness.py` (V) |
| D262 is unique | `test_decision_ids.py` (V) |
| Plan values have one home | `test_cohesion_map.py` (V) |
| Each act has a chat twin | `test_chat_parity.py` (V) |
| A figure is never about a person | `test_finding_contract.py` (V) refuses `person` |
| The destination stays private | `test_company_direction_destination_r8.py` (P, DIR-1) |
| A plan changes only through a decision | `test_company_direction_plan_versions_r8.py` (P, DIR-10) |

```bash
# DIR-0 (this spec). pr-check runs them. A skip is not a pass.
uv run pytest tests/unit/test_index_completeness.py tests/unit/test_decision_ids.py tests/unit/test_cohesion_map.py -q

# DIR-0 ste-lint: the new files whole, then the added lines of the changed files
node .claude/hooks/ste-lint.mjs project-docs/specs/company_direction.md project-docs/research/founder_direction_2026-12.md

# DIR-1, DIR-5, DIR-7, DIR-10 (R8: a real database first, see engineering_practice.md §1.1)
uv run pytest tests/unit/test_company_direction_destination_r8.py tests/unit/test_company_direction_books_measures_r8.py tests/unit/test_company_direction_assumptions_r8.py tests/unit/test_company_direction_plan_versions_r8.py -q

# DIR-2, DIR-3, DIR-6, DIR-8, DIR-11, DIR-12 (hermetic)
uv run pytest tests/unit/test_company_direction_review.py tests/unit/test_company_direction_progress.py tests/unit/test_company_direction_variance.py tests/unit/test_company_direction_challenge.py tests/unit/test_company_direction_brief_line.py tests/unit/test_chat_parity.py -q

# DIR-4, DIR-9 (frontend)
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/theme/
```

---

## 11. Current file paths

Verified on `origin/main` `548b8403fa`, 2026-12-09.

| Path | Why it matters |
|---|---|
| `infra/postgres/516_pm_goals.sql` | The Goal type and `goal_task_id` |
| `apps/services/gateway/gateway/routes/projects/core.py` | `is_goal_type`, the one reader of the Goal type |
| `infra/postgres/332_pm_decisions.sql`, `apps/services/gateway/gateway/routes/projects/decisions.py` | The decision primitive for a re-plan |
| `apps/connectors/tally_bridge/tally_bridge/tools/reports.py` | `trial_balance`, `profit_and_loss`, `outstanding`, `stock_summary` |
| `apps/services/gateway/gateway/connections/api/zoho_books.py` | The Zoho Books ops. No P&L of the org |
| `apps/services/gateway/gateway/routes/crm/reports.py` | Pipeline, funnel, win/loss, owners |
| `packages/acb_common/acb_common/number_check.py`, `packages/acb_common/acb_common/number_sense.py` | The number checks |
| `apps/services/gateway/gateway/jobs/unattended.py` | The at-most-once ledger of unattended runs, for a refresh (DIR-5 design check) |
| `apps/services/gateway/gateway/routes/shell/finding_contract.py` | The finding contract (rung 5) |
| `apps/services/gateway/gateway/brief/` | The brief, for the Monday line |
| `apps/services/orchestrator/orchestrator/api_tools.py` | `make_document`, the review document |
| `packages/acb_skills/acb_skills/chat_parity.py` | The chat parity table |
| `workbench/control_plane/src/lib/nav.ts`, `workbench/control_plane/src/lib/numberFormat.mjs` | The nav manifest, lakh and crore |

---

## 12. What other apps do

The research note holds the full table, with each source type and each "Not verified" mark. In short:

- **Founder exit tools** (Value Builder, BizEquity, Carta, Qapita, EquityList) work from data that the founder types in, or from a cap table. None reads the books, the CRM and the calendar. **We take:** the drivers as a checklist, kept current from data. **We skip:** their offer multiples, which are self-reported marketing.
- **Strategy tools for small firms** (Ninety, Bloom Growth, Cascade, Quantive) hold the meeting cadence. They hold no assumptions, scenarios or pivots. **We take:** the monthly ritual. **We add:** the miss split and plan versions.
- **Planning tools** (Fathom, Jirav, Runway, Causal) hold the numbers, but not the goals or the people. **We take:** driver-based numbers, computed in code.
- **Small-firm "AI CFO" features** (Zoho Zia, QuickBooks, Accounting Seed) flag overdue invoices and project cash. **We take:** the baseline. **We add:** the destination and the founder's decisions.
- **AI as an advisor.** In the Harvard and BCG field study, consultants with AI were less accurate on a strategy-style task outside the "frontier". In Project Vend 2, an AI "manager" was too lenient. **We take:** the founder decides, Mira argues the case against, and limits sit in code.
