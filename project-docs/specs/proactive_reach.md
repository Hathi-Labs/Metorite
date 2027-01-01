# Reach — the chief of staff speaks first

**Status: ACTIVE, 2026-10-14.** Owner directive of 2026-10-14. The owner
accepted every proposal of §12 the same day, recorded as **D103**. Board row
**WS-59**.

**RE-1a is BUILT, 2026-10-14** (branch `ws59-proactive-reach`, migration
266, dark). `gateway/reach/` holds the classes, the planner, the outbox, the
WhatsApp adapter, the loop and two routes. My Profile shows "Messages
Metorite starts", with a preview and "Send my brief now". `REACH_ENABLED` is
off, and `REACH_ORGS` and `REACH_MEMBERS` are empty.

**RE-1a is LIVE, 2026-10-15,** for the two members with a WhatsApp link. The
first morning sent one brief and lost one brief and one interrupt to a closed
window. **RE-2a is LIVE, 2026-10-15** (#1042, no migration). A message in a closed
window waits for the member's next message. It goes as a template instead
when `REACH_BRIEF_TEMPLATE` or `REACH_NEEDS_YOU_TEMPLATE` names an approved
one (§8.1a, H-315).

**RE-5 is BUILT, 2026-10-15** (branch `ws59-tell-me`,
migration 271). `tell_me()`, `reach_requests`, the email rule action
`NOTIFY_ME` and the workflow step `notify.whatsapp` are wired.
`POST /reach/tell-me` is built. The assistant tool that calls it is RE-5b,
because it lives in the orchestrator's tool manifests (§11.4).

**D177, 2026-11-05, amended by D276, 2026-12-28 (owner).** Each nudge is an item
with one chat of its own, and My Day is its home. A member can pause Reach. §19
holds it, with the slices NDG-1 to NDG-6.

**NDG-1 is BUILT, dark, 2026-12-29** (Metorite 7003, branch
`mt-dbf8eefb-ndg-1`). The empty state of a new chat lists the open items of
"Needs you" (§19.2). `NEW_CHAT_ITEMS_ORGS` is empty, so no member sees it.

**NDG-2 is BUILT, dark, 2026-12-29** (Metorite 7004, branch
`mt-ab06ddec-ndg-2`, no migration). A chat question that got no answer in 7 days
stays in "Needs you" for 7 more days, with the act "Ask again" (§19.2). The same
flag gates it, and so do the three gates of WAIT-1a.

**WhatsApp nudges, 2026-12-29 (owner ask, epic 7150).** §20 holds the consent
rule, the settings, the email question and the slices WN-1 to WN-9. ⚠️ Reach
sends nothing on WhatsApp in production now. Production sets `REACH_ORGS=*`, and
`reach/flags.py` drops `*`, so no organization may reach (§20.2).

**What this spec owns.** How Metorite decides to contact a member outside the
app, and how the message reaches them. That covers the outbound path, the
attention budget, the delivery ledger, the channel adapters, the reply loop
and the scale plan for all of them.

**What this spec does not own.**

- **What needs the member.** `my_day_feed.md` (WS-58) owns the signals, the
  cards, the `decide` questions and their cost. Reach reads its cards, and
  adds no second feed and no second registry.
- **The WhatsApp conversation.** `whatsapp_assistant_channel.md` (WS-47) owns
  the bot, the link, the inbound run and the reply. Reach adds an outbound
  door to the same bot.
- **How Metorite writes.** `agent_writing_voice.md` (WS-52) owns the voice and
  the chief-of-staff role (§11 of that spec).
- **Web push transport.** `chat_run_continuity.md` §S7 (WS-51, H-289) owns
  the push subscription. Reach uses it as a second channel.

---

## 0. The answer in one screen

1. **One brain, one mouth.** My Day already judges what needs the member, as
   a chief of staff would. Reach is the mouth. It takes a judged card and
   decides whether, when and where to say it. It never finds a signal of its
   own.
2. **Every app joins through one contract.** An app registers a My Day
   provider. It declares a reach class for each kind. Meetings, tickets, notes, a knowledge base and company insights join
   the same way. No app sends a message itself.
3. **A funnel keeps it cheap.** Code finds signals for free. Code drops most
   of them. `decide` judges the few that are left, inside the calls My Day
   already makes. A text model writes only the daily brief. So the cost of a
   member grows with the messages they get, not with the data they hold.
4. **An attention budget keeps it useful.** Each member has a daily cap,
   quiet hours from their own schedule, and a batch window. A message that
   does not fit waits for the next brief. Fewer, better messages also keep
   the bot number's quality rating high at Meta.
5. **A durable outbox makes it scale.** Each planned message is a row in
   Postgres. Workers drain it with `FOR UPDATE SKIP LOCKED`, so any number of
   processes can deliver, and a crash loses nothing.
6. **The member trains it with a tap.** Each message carries three buttons:
   Useful, Not for WhatsApp, and Mute. The answer becomes a correction that
   the next judgment reads. The member sets three things at most: the channel,
   the cap and the brief time. For WhatsApp nudges, §20.4 widens the settings and
   §20.8 replaces the buttons.

---

## 1. What the owner asked for (2026-10-14)

- The WhatsApp bot sends messages first, about what the member should know:
  important email, the day's work, and context from projects. Later apps add
  more.
- An important email reaches the member on WhatsApp, without a rule for each
  case.
- An app may offer a control, for example an email rule that escalates to
  WhatsApp. The default needs no low-level setup.
- The same items show in My Day.
- **Scale.** The design must hold for many members and many organizations.
  It must balance a useful experience against the cost to deliver it.
- **Growth.** Meetings, operations, ticketing, notes and a knowledge base
  join later. They fit the same design.
- **Persona.** The bot acts as a chief of staff or an executive assistant.
  That is the persona of the chat (`agent_writing_voice.md` §11), now on
  WhatsApp too.

---

## 2. Scope and non-goals

### 2.1 In scope

- The reach class that each card kind declares (§4.2).
- The reach judgment, which is the `my_day.nudge` question that already
  exists and that nothing asks (§5).
- The attention budget, quiet hours and batching (§6).
- The outbox table and the delivery workers (§7).
- The WhatsApp adapter: the 24-hour window, templates, opt-in, STOP and
  START (§8.1, §20.3).
- The daily brief, the interrupt and the end-of-day note (§9).
- The reply loop: buttons, card acts and corrections (§10).
- The email override: one rule action, "Tell me on WhatsApp" (§11).
- The scale plan (§13).

### 2.2 Non-goals

- **No second feed, registry or judge.** My Day owns them (§0 item 1).
- **No message to anyone but the member.** Reach never writes to a customer,
  a colleague or a group. An outward message to another person stays an
  Action Broker act with its own approval.
  A post to a team channel is CH-TEAM's (`whatsapp_assistant_channel.md`
  §19), and this spec adds nothing for it.
  **Amended 2026-11-28 (D235.2, task 4150).** A risk nudge may go to the
  member that the router of `proactive_loop.md` LOOP-30 picks. The order is
  the record owner, then the lead, then an admin. Each step is re-checked
  against what that member may open. The router gives the recipient. Request input never names
  one (R5). RE-11 builds it. A message to a customer or to any person outside
  the org stays an Action Broker act.
- **One sender, and a second way out (D286, 2026-12-29).** The linked WhatsApp
  number of a company can carry the nudges of its own team
  (`team_chats.md` §7.12.8). It is a transport under this seam, and Reach stays
  the one sender. It has no 24-hour window, no template and no Meta fee.
- **No marketing template.** Every template is in the utility category.
- **No SMS and no email channel in v1.** The member already has their own
  email digest (`email/digest.py`).
- **No open-domain chat.** Meta's 2026 policy binds
  (`whatsapp_assistant_channel.md` §2.3). A proactive message is always
  about the member's own company data.

---

## 3. What exists today — measured 2026-10-14

| Part | State | Where |
|---|---|---|
| Signals and cards | Live. Providers for tasks, projects, email, approvals and calendar | `routes/shell/needs.py`, `routes/shell/feed.py` |
| New sources | MD-3b adds `MY_DAY_PROVIDERS`, a gated list (PR #1024, open) | `my_day_feed.md` §5.8 |
| The judge | The `my_day` loop is live. Each `my_day.*` decide mode is `off` | `gateway/my_day_loop.py` |
| `my_day.nudge` | Registered. Nothing asks it | `gateway/decide_features.py:176` |
| Loop throughput | One gateway process. 60 s tick. 3 orgs and 3 members at once | `my_day_loop.py:106-122` |
| The change bus | In-process only | `ingestion/event_hooks.py` |
| WhatsApp sends | Replies only. No template send, no window check, no proactive path | `routes/whatsapp_channel/bot_run.py:1652` |
| Template primitive | `send_template` exists in the provider, and nothing in the bot calls it | `whatsapp_ingestion/providers/cloud_api.py:114` |
| Opt-in | ✅ WN-1 reads and writes `whatsapp_member_links.opted_in_at` and `stopped_at` (§20.3) | `reach/consent.py`, `infra/postgres/888_whatsapp_member_links_stopped_at.sql` |
| Notify seam | None. The bell, the feed, the activity stream and the email digest are separate | — |
| Quiet hours | None. `day_start_hour`, `day_end_hour` and `work_schedule` can serve | `gateway/work_schedule.py` |
| Web push | Built (PN-1, 2026-10-25, dark): migration 306, `gateway/push/`, `public/sw.js`. Its first sender is RE-9b | `chat_run_continuity.md` §S7, `calendar_events_reminders.md` §5.6 |
| Email rule actions | Ten types. No notify action | `routes/email/automation/actions.py:448` |

---

## 4. The model

```
 producers (apps)          My Day (WS-58)                 Reach (WS-59)                         channels
 ─────────────────         ───────────────────            ─────────────────────────────         ──────────────
 Tasks, Projects  ─┐                                       ┌─ gate (code): reach class,
 Email, Calendar  ─┤  signals ─▶ cards ─▶ judged by  ─────▶│  state, opt-in, mutes        ─┐
 CRM, Approvals   ─┤  (free)    (free)   decide in the     ├─ judge: my_day.nudge          │    ┌▶ WhatsApp
 Meetings*        ─┤                     member pass       │  (packed into the same pass)  ├─▶ outbox ─▶ worker ┼▶ web push
 Tickets*, Notes* ─┤                                       └─ plan (code): budget, quiet  ─┘    └▶ (later)
 KB*, Insights*   ─┘                                          hours, batch, channel
                                                                                ▲
 * = later apps, same contract                     reply, tap, STOP ─────────────┘ (feedback and acts)
```

### 4.1 The contract for an app

An app reaches a member through My Day and through nothing else. To join, an
app does three things.

1. **It registers a provider** under `MY_DAY_PROVIDERS` (MD-3b). The provider
   returns signals with the fields of `my_day_feed.md` §4.1.
2. **It declares a reach class for each kind** in the same registry (§4.2).
3. **It emits a bus event on change** that names the members it affects, so
   the feed goes dirty (`my_day_feed.md` §8.2).

That is all. The app writes no message, opens no channel and holds no
preference. A new app costs one provider, one card template and one row in
the reach-class table.

**Fence (RE-1a, built).** `tests/unit/test_reach_plan.py::TestTheClasses`
fails when a kind that a provider can give has no reach class.
**Fence (RE-1, to build).** `TestNoDirectSend` fails when a module outside
`gateway/reach/` imports a channel adapter.

### 4.2 Reach classes

A reach class is the most a kind may ever do outside the app. Code sets it,
and `decide` can lower it, never raise it.
The learner of LOOP-5 can also lower it, one step for one member, and never
raises it (`proactive_loop.md` §7.3).

| Class | Meaning | Examples |
|---|---|---|
| `none` | Feed only. Never leaves the app | `agent_ask_expired`, `comment`, `day_overbooked` for a later day, a report that moved |
| `brief` | May appear in the daily brief or the day-end note | `due_today`, `no_plan_yet`, a deal that went quiet |
| `interrupt` | May interrupt within the budget, when the judge says yes | `needs_reply` from an important sender, `approval`, `block_soon`, `mention`, `agent_asks` |
| `urgent` | May interrupt and may use the urgent allowance (§6.1) | Only by an explicit member rule (§11), or a later kind that the owner names |

**The default is `none`.** A kind without a reviewed class never leaves the
app.

### 4.3 Kinds that later apps add — illustrative

This table shows that later apps fit. Each row is decided by that app's own
spec, not here.

| App | Kind | Class |
|---|---|---|
| Meetings | `meeting_prep_ready`, `meeting_starts_soon`, `action_item_assigned` | `interrupt`, `interrupt`, `brief` |
| Ticketing | `ticket_breaching_sla`, `ticket_assigned` | `interrupt`, `brief` |
| Operations | `stock_below_minimum`, `order_late` | `interrupt`, `brief` |
| Notes and knowledge base | `doc_shared_with_me`, `doc_needs_review` | `brief`, `brief` |
| Insights (project "Proactive Intelligence") | `metric_moved`, `opportunity_found`, `decision_needed` | `brief`, `brief`, `interrupt` |

### 4.4 The apps of a company, and what makes each item matter

An item matters because of what it touches in other apps. An email alone is
one more email. An email from the buyer on an open deal that closes this
week is the item of the day. So each row below names the join that lifts it.

| App | Kinds (class) | The join that makes it matter | Source of the kind |
|---|---|---|---|
| **Email** | `needs_reply` (interrupt), `no_answer` (brief), `promise_due` (brief) | The sender is a CRM contact on an open deal, a person on my project, or my manager | Live, and MD-3 for the other two |
| **CRM and sales** | `lead_replied` (interrupt), `crm_followup_due` (interrupt), `deal_close_passed` (brief), `deal_quiet` (brief), `deal_stage_changed` (brief) | The deal's value and close date. A meeting today with the contact | MD-3 and MD-9 |
| **Sales follow-ups** | `no_answer` on a deal thread (interrupt), `crm_followup_due` (interrupt) | A quote I sent waits for an answer, and the deal is open | MD-3 |
| **Calendar** | `block_soon` (interrupt), `block_overlap` (brief), `meeting_prep_ready` (interrupt, later) | The attendees' open deals, open threads and tasks | Live, and MD-11 for meetings |
| **Projects and tasks** | `notification` assigned or mention (interrupt), `overdue` (brief), `due_today` (brief), `unblocked` (brief) | A task blocks someone else, or the project has a date this week | Live, and MD-3 |
| **Finance** | `invoice_overdue`, `payment_received`, `bill_due` (each brief, later) | The customer is a CRM organization with an open deal | No app yet. Mail about invoices reaches the member as email until then |
| **Approvals and people** | `approval` (interrupt), `colleague_out` (brief) | The action waits on me and blocks a person | Live, and MD-3 |
| **Agents** | `agent_asks` (interrupt), `agent_done` (brief) | I started the run | MD-3 and MD-9 |

### 4.5 The context join — what Reach asks of My Day

A judge is only as good as the facts it reads. So Reach asks My Day for one
new step, after the providers and before the fold: **the context join**.

- **What it adds.** Each card gets a `related` fact. It is a short list of
  `{app, type, id, label, facts}` for the entities that the card touches in
  other apps. Examples: the open deal of an email's sender, the project of a
  task, the attendees of a block.
- **How it runs.** Code does the join with bounded, indexed reads, and no
  model. Each lookup goes through the owning app's own authorized read, with
  the member's `UserContext`. So a member never sees a deal that they cannot
  open in the CRM.
- **The first three joins.** Email sender to CRM contact to open deals.
  Email sender to a person in the People app. A task to its project and
  that project's next date.
- **What it gives.** The judge reads `related` in its state, so "the buyer
  on a large deal wrote" outranks a newsletter with no rule. The message
  names the join in one clause: "Priya Shah (Acme, Proposal, closes Fri)".
- **The owner of the join is WS-58,** because it changes the cards. §17
  lists it as a request to that workstream.

---

## 5. The judgment — is this worth an interrupt?

### 5.1 The gate in code comes first

The loop asks the judge only about a card that passes every test below. Each
test is free.

1. Its class is `brief`, `interrupt` or `urgent`.
2. It is new, or its fingerprint changed (`my_day_feed.md` §6.3).
3. The member is linked, opted in and not stopped (§8.1).
4. No mute in `my_day_prefs` covers its kind, sender or project.
5. The ledger holds no delivery of this `signal_id` with this fingerprint.

On a normal day this gate drops about nine cards in ten.

**The gate in code today.** `plan.interrupt_candidates` lets only `interrupt`
and `urgent` through rule 1. Its `lowered` argument applies the step down of
LOOP-5 before that test (`proactive_loop.md` §7.3, built 2026-11-26). Only the kind mute of rule 4 exists. It reaches
Reach through the learned feed of LOOP-4a (`proactive_loop.md` §7.2).

### 5.2 One typed question, in a pass that already runs

The member pass of MD-6a already sends up to 16 questions in one `decide`
request. Reach adds `my_day.nudge` to that request, for the cards that passed
§5.1. So reach adds questions, and almost never a call.

- **The question.** "Would this member want to hear about this now, at the
  next brief, or not outside the app?" The options are `now`, `brief` and
  `feed`.
- **The state.** The card's facts, the member's corrections (§10.3), their
  focus for today, and the context hash of `my_day_feed.md` §10.4. For mail,
  the facts include the sender's history with the member and whether a
  project names the sender.
- **The gate.** The loop takes `now` only above a confidence of 0.7. Below
  it, the card falls to `brief`.
- **The cap.** Each answer counts against the member's 60 daily calls of
  `my_day_feed.md` §9.1 rule 8. Past the cap, the judge answers `brief` by
  rule.

### 5.3 The persona

The chief of staff of `agent_writing_voice.md` §11 prepares a decision and
never makes it. On WhatsApp that means three rules.

- **Lead with what the member must do,** then why, in one line.
- **Offer the act, never take it.** A button runs a card act that code
  built. The member taps, and the confirmation of WAC-4 still applies to a
  write.
- **Say less, more rarely.** One message holds every item of the same hour.
  The brief holds what can wait.

---

## 6. The attention budget

### 6.1 The rules

| Rule | Default | Source |
|---|---|---|
| Interrupts per day | 3 | `my_day_feed.md` §6.5 |
| Urgent allowance | 1 more each day, for class `urgent` only | Proposed, D-RE-3 |
| Quiet hours | Outside `work_schedule`, and outside `day_start_hour` to `day_end_hour` | `my_day_feed.md` §6.5 |
| Batch window | 15 minutes. A `now` waits up to 15 minutes for a partner, then goes | Proposed, D-RE-4 |
| Daily brief | 1, at `day_start_hour`, on a working day | §9.1 |
| Day-end note | 0 by default. The member can turn it on | §9.3 |
| Per-organization ceiling | Set by the operator. Default 10 interrupts for each seat each day | §13.4 |

**An interrupt that does not fit** goes to the next brief. It never drops in
silence, and the feed always shows the card.

**The urgent allowance ignores quiet hours only when the member's own rule
says so** (§11). The judge alone can never wake a member.

### 6.2 Where the budget lives

The counters are Redis keys through `acb_common.tenant_redis`:
`reach:sent:<member>:<local date>` and `reach:sent:org:<date>`, with a 26 h
TTL. The ledger (§7) is the truth. A lost Redis key is rebuilt from the
ledger on the next plan, so a Redis restart can never double the budget.

---

## 7. The outbox — `reach_outbox`

### 7.1 The table

One row is one planned message to one member on one channel. Tenant-scoped,
with FORCE ROW LEVEL SECURITY at the `get_db()` seam (R5).

| Column | Meaning |
|---|---|
| `id` | UUID |
| `organization_id` | The tenant. The RLS key |
| `member_email` | The recipient. Always the member, never a third person. RE-11 (D235.2) adds a routed recipient that only the router of LOOP-30 sets |
| `channel` | `whatsapp` or `web_push` |
| `kind` | `brief`, `interrupt`, `day_end` or `system` (opt-in, STOP reply). RE-9b adds `reminder_due`, `reminder_check` and `reminder_unconfirmed` |
| `signal_ids` | The cards this message carries, as text[] |
| `dedupe_key` | Unique. A hash of the member, the channel, the kind, and the sorted pairs of signal and fingerprint |
| `not_before` | The earliest send time. The batch window and quiet hours set it |
| `state` | `planned`, `sending`, `sent`, `delivered`, `read`, `failed`, `skipped` |
| `regime` | `free_text` or `template`, chosen at send time (§8.1) |
| `template_name` | The template, when the regime is `template` |
| `provider_message_id` | Meta's id, for the status webhook and for the reply loop |
| `attempts`, `last_error` | Retry state |
| `cost_class` | `free`, `utility` or `push`. Feeds the cost report (§13.5) |
| `created_at`, `sent_at`, `outcome_at` | Times |
| `feedback`, `feedback_at` | `useful`, `not_here`, `muted` or null, and the first time of that answer (§10, §20.9) |
| `cards` | The items that an interrupt shows: signal, kind and state fingerprint. No title (§20.9) |
| `remind_at` | When the message may go one more time after a LATER (§20.9) |

**Amended 2026-11-06 (BR-5 slice 2b-1, owner).** `reach_outbox.feedback` rates a whole message. The rating of one card for one exception rule lives on `reach_signal_log` (`rule_id`, `feedback`, `feedback_at`, migration 350). `core_brief.md` §6 owns it. RE-6 reads it and adds no second table.

**Indexes.** `(state, not_before)` for the workers. `(organization_id,
member_email, created_at)` for the budget and the report. A unique index on
`dedupe_key`.

**The channel and the budget (RE-9b, 2026-10-30).** Migration 266 allows
only the channel `whatsapp` and the kinds `brief` and `interrupt`
(`reach_outbox_channel_known`, `reach_outbox_kind_known`). RE-9b adds one
expand-only migration. It took 318 on 2026-10-31
(`318_reach_outbox_web_push.sql`). It adds `web_push` and the three reminder
kinds. **RE-9b is BUILT 2026-10-31** (`calendar_events_reminders.md` §5.6).

As built, the WhatsApp budget reads `_SENT_SINCE_SQL` and `_URGENT_SINCE_SQL`
(`reach/outbox.py`) count `channel = 'whatsapp'` only. `outbox.plan` still
writes WhatsApp rows only, and `outbox.plan_push` writes a push row. A push
row never counts in the WhatsApp cap. `reminder_due`
has its own counter, with a limit of 10 each day for each member. Each cap
counts `sent` rows on `web_push` for one member and one local date.
`reminder_check` counts its own `web_push` rows against `REACH_DAILY_CAP`.

**Retention.** A sweep deletes rows older than 30 days. A monthly summary row
keeps the counts for the cost report.

### 7.2 The planner

The planner runs inside the member pass, after the judge. It is pure code.

1. Take the cards with `now` and the cards with `brief`.
2. For `now`, check the budget and quiet hours. A fit gets a row with
   `not_before` at the end of the batch window. When a message is already
   planned in the window, the card joins that row instead. The update runs
   only while the row's state is `planned`.
3. A `now` that does not fit, and every `brief`, joins the member's next
   brief row.
4. Insert with `ON CONFLICT (dedupe_key) DO NOTHING`. So a pass that runs
   twice plans once.

### 7.3 The workers

- A worker claims up to 50 due rows with `FOR UPDATE SKIP LOCKED`, in the
  order of `not_before`. It sets each claimed row to `sending`.
- **Discovery across tenants.** The claim runs as a tenant-discovery site,
  registered in `tests/unit/test_db_engine_seam.py`, the same way the
  `my_day` loop finds organizations. The send of each row then runs inside
  `tenant_session` for that row's organization.
- **The checks at send time.** The worker reads the link, the opt-in, the
  STOP state, the window and the budget again. A row that fails one becomes
  `skipped` with a reason. So a member who sent STOP a second ago gets
  nothing.
- **Retries.** A transient error, a 429 or a 5xx, goes back to `planned` with
  backoff of 1, 5 and 30 minutes. After three tries the row is `failed`.
  A brief that fails past its day is `skipped`.
- **A row stuck in `sending`** for 10 minutes goes back to `planned`. The
  dedupe key and Meta's own message id stop a double send.
- **Status webhooks** from Meta move a row to `delivered` or `read`. The
  webhook route exists for the bot (`routes/whatsapp_channel/inbound.py`).

**Fence (RE-1a, built).** `tests/unit/test_reach_r8.py`, on a real database
(R8). A replayed plan inserts once. A row of org A is never visible in a
session of org B. Only an inbound message opens the window. Only an active,
current link is used.

**Fence (RE-1, to build).** Two workers claim one row, and one wins. A STOP
between plan and send gives `skipped`.

---

## 8. Channels

### 8.1 WhatsApp

**Who may get a message.** Only a member with a current, active link in the
row's organization, `opted_in_at` set and no STOP. The lookup is a
tenant-bound select on `whatsapp_member_links`. ⚠️ `is_current` can point at
another organization, so the adapter checks that the current link is in this
row's organization. Otherwise it skips.

**Opt-in.** The member says yes once, and a yes sets `opted_in_at`. "STOP"
records the time in `stopped_at`. "START" records a new yes. §20.3 holds the
rule, the two ways to say yes and Meta's own text. WN-1 builds it.

**The 24-hour window.** The adapter reads the time of the newest message of the
member in `whatsapp_bot_messages` (`reach/whatsapp.py`). Then:

| Window | Regime | Cost |
|---|---|---|
| Open | `free_text`, with interactive buttons | A service message. Free for the first 1,000 a month of the bot number, then charged |
| Closed | `template`, a utility template with a quick-reply button | One utility charge. A tap opens the window |

**The brief opens the day.** The brief goes as a template when the window is
closed. Most members tap a button or reply. That opens the window, and each
interrupt of the next 24 hours goes as free text. So most members cost about
one template a working day.

⚠️ **Meta's pricing changes. Read the live rate card at build time.** These
facts come from Meta's own pricing page, read on 2026-12-29:
<https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing>.

- Since 1 October 2026 Meta charges for service messages again. A service
  message is each message that is not a template.
- "Each business phone number has one free tier of 1,000 delivered service
  messages per month." The rest of a month does not roll over.
- Since 1 October 2026 Meta also charges for a utility template inside an open
  window. The free rule of July 2025 ended.
- With no payment method, Meta stops the service messages after the free tier.
- Meta charges for a delivered message. The category and the country code of
  the recipient set the rate.
- A tap on some ads opens a free entry point window, where messages are free.
  A nudge does not open one.

All organizations share one bot number (§13.4), so they share the 1,000 free
messages too. The chat replies of the bot use the same free tier.

**Templates.** Three, each in the utility category, each in English first.

| Name | When | Body (category UTILITY, language `en`) | Button (quick reply) |
|---|---|---|---|
| `metorite_daily_brief` | The brief, window closed, in the first 3 hours of the day | Hi {{1}}, your Metorite brief for {{2}} is ready. {{3}} items need you today, starting with: {{4}}. Tap below to see the full brief. | Show my brief |
| `metorite_needs_you` | An interrupt of `approval` cards only, window closed | Hi {{1}}, your approval is pending in Metorite: "{{2}}". Tap below to review it. | Show me |
| `metorite_opt_in` | The link flow, when Metorite asks for opt-in | Later, when a slice needs it (§20.8) | Yes · No |

**The owner submits them at Meta** (H-315). The auto-mode classifier refused
an agent's submission through the Graph API on 2026-10-15. Then the operator
sets `REACH_BRIEF_TEMPLATE=metorite_daily_brief` and
`REACH_NEEDS_YOU_TEMPLATE=metorite_needs_you`.

**Measured 2026-10-15.** On the test account, `metorite_task_reminder` and
`metorite_meeting_reminder` are approved utility templates. Their words do
not fit a brief, and they have no button, so Reach does not use them.

**Measured 2026-10-15, at submission.** Meta's pre-check refused three general
bodies for `metorite_needs_you` as utility, and it recommended marketing:

1. `Hi {{1}}, something in Metorite needs you now: {{2}}. Tap below to see it.`
2. `Hi {{1}}, an item in your Metorite account needs your action: {{2}}. ...`
3. `Hi {{1}}, an update from Metorite: "{{2}}" is waiting for your response. ...`

The approval body in the table passed the pre-check. The owner chose to narrow
the template, not to make it marketing. So the template carries an approval
only, and every other interrupt in a closed window waits (§8.1a).

### 8.1a Hold, then catch up (RE-2a)

The window is closed for most members at the brief time. On 2026-10-15 the
first live morning sent one brief and dropped one brief and one interrupt
for that reason. So Reach holds a message instead of dropping it.

- **An interrupt in a closed window** goes as `metorite_needs_you` when that
  template is set and every card in it is of kind `approval`. Otherwise Reach
  holds it: it plans nothing and logs nothing. The first tick after the member writes to the bot sends it as
  free text, inside the cap and outside quiet hours.
- **A brief in a closed window** goes as `metorite_daily_brief` in the first
  3 hours of the day, when that template is set. Otherwise Reach holds it
  until the member writes to the bot that day.
- **After a template brief,** the first open window that day gets the full
  brief once, as free text.
- **A held message never jumps the rules.** The cap, quiet hours and the
  12-hour freshness of a thread apply when it goes, not when it was held.

### 8.2 Web push

Web push is the second channel. It reuses the subscription table and the
VAPID key of `chat_run_continuity.md` §S7. PN-1 built that transport, and
RE-9b sends the first push on it. It costs nothing per message.

A push of any other card kind holds no content, only a count and a link, as
§S7 decides. A reminder push is the one exception (D114.4). It carries the
title and the time of the reminder. The member can turn on "Hide details on
the lock screen". Then the title reads "Metorite: a reminder". The payload
holds no title or time text.

> ⚠️ **2026-10-25, D114.** WS-66 builds S7's transport as PN-1. Three card
> kinds join §4: `reminder_due` (`urgent`, outside the daily cap, at most 10
> each day), `reminder_check` (`interrupt`, inside the cap) and
> `reminder_unconfirmed` (`brief`). The owning text is
> `calendar_events_reminders.md` §5.6.

**Settled 2026-10-30 (RE-9).** The push channel runs when
`WEB_PUSH_ENABLED` and `CALENDAR_REMINDERS` are on. It does not need
`REACH_ENABLED`, `REACH_ORGS` or `REACH_MEMBERS`. Those flags gate WhatsApp
only.

Each step of the reminder loop plans one `web_push` outbox row, on its own
session. A send step in `gateway/reach/` sends it. The reminder loop calls
that step after the commit. `reach/loop.py` never runs it. WS-51 S7 reuses
that step later.
`calendar_events_reminders.md` §5.6 holds the six decisions.

### 8.3 The order of channels

A member who has both picks one main channel in Settings. Reach sends on that
channel only. A second channel is a fallback only when the first fails.
§20.4 changes this rule when WN-2 ships: the member then picks the channels for
each kind group.

---

## 9. The three message shapes

### 9.1 The daily brief

- **When.** At `day_start_hour`, on a working day, after the morning pass of
  the `my_day` loop.
- **What.** The top items of Now and Needs you, and what is due today. Then
  every `brief` item since the last brief. At most 7 lines. Then the act
  buttons.
- **Who writes it.** A template writes each line from the card's own words.
  A text model writes one lead sentence when there are 4 items or more, and
  only after `my_day.compose` says yes. That is one composition for each
  member each day.
- **Skip rule.** A day with nothing to say sends nothing. "Nothing needs you"
  is not a message.
- **The same brief in the app.** The brief is also the MD-7 card at the top
  of My Day. One composition serves both.

### 9.2 The interrupt

- **What.** One line for each card: the headline and the why line, which
  code already wrote. At most 3 cards. Then up to 3 buttons.
- **No model writes an interrupt.** The words are the card's own templates.
  So an interrupt costs no text model.

### 9.3 The day-end note

Off by default. When on, it lists what was handled today and what moved to
tomorrow. It reads the Handled group of MD-2c. It sends only on a day with
at least one item.

### 9.4 The link of each item (WN-4)

**Built, dark (task 7155, part A).** `REACH_LINK_ORGS` is empty, and a message
then keeps the text of before. For a listed org, each line of a message carries
the link of its item, below the line: `<app>/open?item=<key>&org=<organization id>`.

- **The key is a digest of the signal id.** The link holds no token and no
  private text. ⚠️ A signal id never goes in a link, because the thread id of an
  IMAP mailbox can hold the address of the sender. `reach/item_link.py` makes
  the key.
- **The key opens nothing by itself.** `POST /shell/feed/open-item` looks for it
  in the messages of the signed-in member, in the bound organization, for 30
  days. It then reads the item again as that member. Each miss gives the same
  404.
- **Where the link goes.** With `ITEM_CHAT_ORGS` on, it opens the chat of the
  item (§19.1). With the flag off, it opens the item in its app. A batch card
  opens My Day, and a request opens the link that it recorded.
- **A card ends before its task.** The block starts, or the member reads the
  mention in the bell. The link then opens the task, when the member may see it.
- **Two companies.** `OrgLinkGate` switches to the signed-in account of `org`,
  or it asks the member to sign in. The page asks for the item only after that.
  ⚠️ The gate compares accounts. It cannot choose between two companies that
  share one address.
- **Sign-in.** A signed-out member signs in and lands on the item. ⚠️ A sign-in
  that fails, for example with a wrong account, loses the link. The member then
  taps the message again.
- **Hidden details (§20.4).** A message then has no line of a card, so it carries
  no link of a card. For a listed org, the line of a request carries the link of
  its item, and never the address of its page.
- **Length.** The words stay under 1,000 characters, and the message with its
  links stays under 3,500. So the links take no card of normal length out of a
  message. A line and its link leave together.

`REACH_ORGS` and `REACH_MEMBERS` still decide who gets a message. A template
message carries no link of an item. §20.9 owns the words LATER and FEWER (part B).
**The home screen (WN-9).** A tab that a link opened shows the install offer at
the third such visit, one time in 30 days. A normal tab offers as before.
Inside the browser of WhatsApp nothing can install. So the page says how to open
Safari or Chrome, and that hint has its own rest of 30 days. ⚠️ WhatsApp can
also open a real Safari sheet or a Chrome tab. Those can install, so they get
the offer. A person checks both on a real phone.

Fences: `test_reach_open_link.py`, `test_reach_open_link_r8.py` and
`e2e/open-link.spec.ts`. A check inside WhatsApp on a real iPhone and a real
Android phone stays open for a person.

---

## 10. The reply loop

### 10.1 Buttons

⚠️ WN-4 builds the words LATER and FEWER (§20.9), and no button. §20.8 says which
buttons stay for a later slice.

Each interactive message carries up to three reply buttons. The button id
holds the outbox row id and an act key. The bot's inbound path routes it.

| Button | Effect |
|---|---|
| A card act, for example "Reply", "Approve", "Block 11:00" | Runs the card act of `my_day_feed.md` §11. A write still asks for the WAC-4 confirmation |
| Useful | `feedback = useful` on the row. A positive correction for that kind |
| Not for WhatsApp | `feedback = not_here`. A correction: three in 30 days lower that kind to `brief` (§10.3) |
| Mute | Opens a list: mute this sender, this project or this kind. Writes the mute to `my_day_prefs` |

### 10.2 Free replies

A free reply to a reach message runs the normal bot turn of WAC. The bot gets
the cards of that message in its context, so "draft a reply to the second
one" works. The channel changes the delivery, never the function. One exception: code
reads the words LATER and FEWER in a reply to a nudge, with no bot turn (§20.9).

### 10.3 Corrections

The feedback goes into the corrections list of `my_day_prefs`
(`my_day_feed.md` §10.5). The judge reads them in its state. Three
`not_here` on one kind in 30 days lower that kind to `brief` for this member
by rule, with no model.
RE-6 adds that count to the lowered set of LOOP-5, so one step serves both
(`proactive_loop.md` §7.3, L6 and L9).

**What the member sees.** Settings → Notifications lists each learned rule in
words, for example "Mail from newsletters: brief only". The member can remove
one.

---

## 11. "Tell me on WhatsApp" — one primitive for every app

**Owner, 2026-10-15:** "Tell me on WhatsApp can be used across to send any
sort of information to WhatsApp." So it is not an email feature. It is one
call that every app, rule, workflow and the assistant can make. RE-5 builds
it.

### 11.1 The call

`gateway.reach.requests.tell_me(org, member, *, source, title, body=None,
href=None, entity=None, urgency="normal", requested_by, key=None)` records
one request. It is the ONLY way for an app to ask Reach to say something.
It sends nothing itself.

| Argument | Meaning |
|---|---|
| `source` | The app or the rule that asks: `email.rule`, `chat`, `workflow`, and later more |
| `title` | One line the member reads first. Code or the member wrote it, never a model alone |
| `body` | Optional text, at most 1,000 characters |
| `href` | Optional link into Metorite, built by code |
| `entity` | Optional `{type, id}` of the thing it is about |
| `urgency` | `normal` or `urgent` |
| `requested_by` | The member who asked, or the rule's owner |
| `key` | Optional dedupe key. The same key twice records one request |

**The member is always the recipient.** A request names one member, and
`member` comes from a session or from the rule's owner, never from request
input. No request can address another person (§2.2).

### 11.2 The table — `reach_requests`

Tenant-scoped, FORCE RLS. One row for each request. The columns are `id`,
`organization_id`, `member_email`, `source`, `title`, `body`, `href`,
`entity_type`, `entity_id`, `urgency` and `requested_by`. Then `dedupe_key`
(unique for each org), `created_at` and `expires_at` (48 hours by default). The outbox row that
delivered it keeps the link, through its `signal_ids`
(`request:<id>`).

### 11.3 How it reaches the member

The Reach loop reads the member's open requests and makes one card for
each, kind `notify_me`, signal `request:<id>`. From there the card takes
the normal path: the log, the window hold, templates, the thread record.

| Who asked | Class | Cap | Quiet hours |
|---|---|---|---|
| The member, now (the assistant, "Send my brief now") | `urgent` | Not counted | Ignored. The member is awake, because they just asked |
| A rule or a workflow, `normal` | `interrupt` | Counted | Respected |
| A rule or a workflow, `urgent` | `urgent` | The urgent allowance of §6.1 | Ignored only for `urgent` |

A request that expires before it can go is logged `expired`. The feed shows
nothing for it in RE-5. My Day may show requests later (§17, W6).

### 11.4 The first three callers (RE-5)

1. **Email rules.** A new action type `NOTIFY_ME` with one option,
   `normal` or `urgent`. It joins `_apply_rule_actions`
   (`routes/email/automation/actions.py`), the rule generator's list
   (`_GEN_ACTION_TYPES`, `rules.py`) and the rule UI (`actionFormat.tsx`,
   `RulesTab.tsx`). The title is "Email from <sender>: <subject>". The link
   opens the thread. Example rules: "Tell me on WhatsApp when a customer
   reports a defect". "Tell me on WhatsApp, urgent, when the bank writes".
2. **The assistant.** A tool `tell_me_on_whatsapp(title, body?)` in the chat
   of the web app. The member asks "send this to my WhatsApp", and the tool
   records a request with `source=chat`. The tool answers with what Reach
   will do: "sent", or "it waits for your next WhatsApp message".
3. **Workflows.** A step action `notify.whatsapp` that records a request
   for the workflow's owner.

**Decisions taken at build (RE-5, 2026-10-15).**

- A request is the member's own only when `source` is `chat` and the
  member asked. A rule's owner is the member too, but a rule request keeps
  the budget.
- A request that may not go now waits, and it is not logged. A later pass
  sends it before it expires. The brief never carries a request.
- One message holds 3 requests at most, the member's own first. A message
  of the member's own requests only is outbox kind `request`, so the cap
  does not count it.
- The urgency of `NOTIFY_ME` lives in the action row's `label`, so no
  column is added.

**Fix round 1 (2026-10-15).** The adversarial review found 5 P1 and
4 P2. These limits and shapes close them.

| Rule | Value |
|---|---|
| Open rule and workflow requests for one member | 20 at most. The next one is refused as `backlog_full`, and the rule's History shows it |
| The member's own requests | 20 in a rolling 24 hours. Then `POST /reach/tell-me` answers `limit` |
| Batch window (D-RE-4) | 15 minutes between two messages that are not the member's own |
| Urgent in quiet hours | One urgent message a night, with one request in it |
| A send that Meta refuses | The requests stay open. The message key holds a 10-minute bucket, so it tries again at most once in 10 minutes |
| A line that does not fit in 1,000 characters | It stays open for the next pass, and it is never logged `sent` |

- **The body reaches the member.** A batch line is the title and the body,
  cut to 200 characters. A message of one request is the title, the whole
  body and the link.
- **The member's own request reads first,** so a backlog never hides it.
- **"Process past emails" never fires `NOTIFY_ME`.** A message about a mail
  of weeks ago is noise.
- **The action shows only where it can work.** `GET /reach/status` says if
  Reach is available and if the phone is linked. The Rules UI hides the
  action, or shows it disabled with "Link WhatsApp in My Profile first".
  The rule generator offers it only when Reach is available. A rule that
  runs for a member that Reach cannot reach shows the reason in History.
- **Text from a rule or a workflow is quoted in the thread.** The bot's
  thread records it under "The text below came from an email rule, not
  from Metorite", so the text cannot speak as the bot.

**RE-5b, the assistant tool.** `acb_skills/reach_tools.py` posts to
`POST /reach/tell-me` with the run's identity. It needs an entry in
`skill_families.py` and in `tool_annotations.TOOL_ANNOTATIONS`. It also
needs an injection line in `orchestrator/_tool_injection.py`. Its name goes
in `whatsapp_ui.WITHHELD_TOOLS`, so a WhatsApp run does not carry it.

**Fence (RE-5).** `tests/unit/test_reach_requests.py`. No caller imports a
channel adapter. A request for one member never reaches another. A request
of org A is invisible in org B (R8). The same key records one request.

### 11.5 "Notify me" by web push (task 6997)

**The owner asked for it in chat on 2026-12-28, and approved it as an exception to D238.1.** An email rule can send its mailbox owner a notification on the phone or browser. `NOTIFY_ME` keeps its type, so the set of action types does not grow.

- **The choice lives in `label`.** `push` sends the web push. `normal` and `urgent` stay on WhatsApp. An empty label is WhatsApp, as before.
- **One send path.** `reach/mail_push.py` plans one `web_push` row of the kind `interrupt` through `outbox.plan_push`. The reminder tick sends it. There is no migration.
- **A rule that only tells never competes.** A mailbox starts in the one-rule mode, where one rule wins each mail. A rule whose only action is `NOTIFY_ME` has its own match. So it rings beside the rule that files the mail, beside a learned sender and beside the status of a conversation. It teaches no sender, and the cold-email check still runs.
- **A rule that tells and also files does compete.** The member who wants both adds two rules. A conversation that the member marked done stays silent.
- **A run over past mail never asks these rules.**
- **The AI never holds the filing back.** When the AI gives no answer about a "Notify me" rule, the other rule still files the mail. History then says that no notification went.
- **Auto-run.** The chat saves no "Notify me" rule while the rules of the mailbox do not run on new mail.
- **One push for each rule and mail.** The key is `mail:<message id>:<rule id>`.
- **Its own count.** A member gets 30 mail pushes a day at most. They never use the budget of the agent questions, and the agent questions never use theirs.
- **Quiet hours hold.** A mail that arrives in quiet hours sends nothing, and History says so. A one-time rule waits (`email_app_master_plan.md` §27.3).
- **An old mail never rings.** A mail that arrived more than four hours ago sends nothing. So a manual run, or a mailbox that signs in again, never rings the phone for a backlog.
- **Only your own mailbox.** A shared mailbox sends no push, because its `user_id` is a record and gives no access (D-SM-3). The editor, the generator and the chat do not offer the push there.
- **History says why** when push is off, no device takes it, the mail is old or the daily count is full.
- **No rule that cannot ring saves in silence.** The rule generator and the chat use a channel that can deliver. When none can, nothing saves. The member then reads which step comes first.
- **The evening close-out leaves these pushes out.** They would push the changes of the day off the list.
- **The switches** are `WEB_PUSH_ENABLED` and `CALENDAR_REMINDERS`. `PUSH_INTERRUPTS_ORGS` does not count, because it also opens the push of each agent question and mention. The rule and the device of the member are the consent.

**A one-time wish is a rule, not a workflow.** "Tell me when the bank replies" becomes a rule that turns itself off after its first act, with an end date. That is the next slice. A workflow starts only when a step reaches another app (D238.1).

Fences: `tests/unit/test_mail_push.py`, `tests/unit/test_mail_push_r8.py` and `tests/unit/test_email_rule_tells.py`.

## 12. Decisions and the owner's answers

**The owner accepted every proposal below on 2026-10-14**: "I am fine with
your suggestions, go ahead with your recommendations." `work_plan.md` §3
records them as **D103**.

### 12.1 Decisions (accepted 2026-10-14)

| Id | Decision |
|---|---|
| D-RE-1 | Reach is one delivery seam for every app. An app reaches a member only by a My Day card with a reach class. No app sends to a member channel itself |
| D-RE-2 | The judge is `my_day.nudge`, packed into the member pass. Reach adds no model call of its own, except the one brief composition |
| D-RE-3 | The budget is 3 interrupts and 1 urgent each day, inside working hours. The urgent allowance needs the member's own rule to break quiet hours |
| D-RE-4 | A 15-minute batch window. One message holds every interrupt of the window |
| D-RE-5 | The outbox in Postgres is the delivery truth. Redis holds only counters that the outbox can rebuild |
| D-RE-6 | Every proactive WhatsApp message is a utility template or free text in an open window. Never marketing |

### 12.2 Questions, answered with their defaults (2026-10-14)

| # | Question | Answer |
|---|---|---|
| Q1 | Who pays Meta's template charge? It is about one utility message for each member each working day | Metorite absorbs it inside the ₹500 seat. Commercial call, so the owner decides |
| Q2 | Is opt-in on by default for a member who links a phone? | Off. The member says yes once in the link flow |
| Q3 | Does the brief go on a weekend or a holiday? | No. It follows `work_schedule` |
| Q4 | Is the daily cap of 3 right for a founder? | 3 for every member. The member may raise it to 6 in Settings |
| Q5 | Does an organization admin control reach for their org? | Yes. One switch for each org, under WAC-8 org controls |

---

## 13. Scale

### 13.1 What grows, and with what

| Cost | Grows with | Control |
|---|---|---|
| Signals and cards | Data and reads | Free. Bounded SQL. The read cache of `my_day_feed.md` §8.1 |
| `decide` questions | Changed cards of active members | The gate of §5.1, the fingerprint cache, the 60-call cap |
| Text model | Members who get a brief with 4 items or more | One composition each day, behind `my_day.compose` |
| Meta charges | Each template that Meta delivers, in or out of the window. Then each service message of the number after the first 1,000 of the month (§8.1) | The cap, the batch window and the skip rule for an empty day |
| Database writes | Messages sent | At most about 5 outbox rows for each member each day |
| Worker time | Messages sent | Workers scale out with `SKIP LOCKED` |

**A dormant member costs nothing.** The loop reads only the active set of
`my_day_feed.md` §8.3. ⚠️ Reach changes one rule there: a member with an
opted-in WhatsApp link stays active while their link is active, even with no
web read. Otherwise a member who lives on WhatsApp would drop out after 3
days. The cost of that member is the brief pass, once a day.

### 13.2 The estimate for one active member, one working day

| Item | Count | Note |
|---|---|---|
| Cards that pass the gate | about 5 | Of about 50 cards |
| Extra `decide` questions | about 5 | In requests the pass already makes |
| Extra `decide` calls | 0 to 1 | Only when a request is already full at 16 |
| Text compositions | 0 or 1 | The brief lead sentence |
| WhatsApp messages | 1 brief and 0 to 3 interrupts | |
| Template charges | 0 or 1 | Only when the window is closed at brief time |
| Service messages | 0 to 4, and each chat reply of the bot | Free for the first 1,000 a month of the number, then charged (§8.1) |

So reach adds less than one model call for each member each working day. It adds
at most one template charge. Past the free tier of the number, each free-text
message is a charge too. The live rates go in the build PR of RE-2, not
here.

### 13.3 The loop must scale out — the limit of today

**Measured.** The `my_day` loop runs in the one gateway process, with a 60 s
tick and 3 members at once (`my_day_loop.py:106-122`). At about 2 s for each
member pass, it judges about 90 members each minute.

**What breaks first: the morning.** Most members of one organization share a
`day_start_hour`. 2,000 members who start at 9:00 need about 22 minutes of
passes, so the last brief is late.

**The fix, in RE-8.**

1. **Spread the morning.** The morning pass of a member runs 60 to 15
   minutes before their `day_start_hour`. A hash of the member sets the
   offset in that window. The brief is planned with `not_before` at the start
   hour, so every brief still goes on time.
2. **Move the loop out of the gateway.** A worker unit, `acb-reach`, runs the
   member passes and the delivery workers. The gateway keeps the reads and
   the webhooks. A slow pass can then never slow a page read.
3. **Shard by lease.** A hash of the org id puts each organization in one
   of 64 buckets. Each worker takes a lease on some buckets through a
   Postgres advisory lock. Add workers to take more buckets. No coordinator is needed.
4. **The bus crosses processes.** The dirty bump moves to
   `TenantRedis.publish`, as `my_day_feed.md` §8.2 already names. The worker
   subscribes. One Redis increment for each change stays the cost.

### 13.4 Limits that are not ours

- **Meta's throughput** for one number is about 80 messages a second by
  default. The outbox paces sends with a token bucket in Redis, one for each
  bot number.
- **Meta's messaging tier** limits how many members a number can contact
  first in 24 hours. A new number starts low, and the tier grows with volume
  and quality. ⚠️ All organizations share one bot number (WS-47 §5.1). So the
  tier is a platform limit. RE-8 adds a check that alerts at 70 percent of
  the tier. A pool of numbers is an owner decision, not a v1 build.
- **Quality rating.** Meta lowers the rating, and then the tier, when members
  block or report the number. The budget, the skip rule and the "Not for
  WhatsApp" button protect the rating. The cost report (§13.5) shows the
  block rate.
- **The per-organization ceiling** stops one org from using the whole tier.

### 13.5 The cost report

An operator read, `GET /reach/report`, shows each organization by day. It
shows messages by kind and regime, and template charges. It also shows the
share of `useful` and `not_here`, and the block rate. It reads only the outbox and its monthly
summary. It is the number that tells us whether the balance of §1 holds.

**The nudge counts are BUILT, off (WN-9, task 7160).** `GET
/organizations/{slug}/nudges` on the operator door shows the last 1 to 30 India
days of one company. Each day has the messages sent, the members who got one,
the messages with an opened link, the members who came back that day, and the
members who said no.

- **Counts only (D273).** The answer names no member and holds no text.
- **`returned` is null when nobody measured the day, or when no message went.** It reads the module use
  (`USAGE_PRESENCE_ORGS`). A day is measured when the company has a use row on it
  or in the 7 days before it. So a day with nudges and no use shows 0.
  ⚠️ The rule is an estimate. For 7 days after somebody turns the presence off,
  the count can show 0. The oldest days of a 30-day report can show null.
- **`reach_outbox.opened_at` holds the first tap** on a link of the message. Two
  messages can hold the same link. The tap then counts for the newer one.
- **`stopped` counts the members whose last no falls on the day**, by a STOP in
  WhatsApp or in the app. A later yes does not remove it. A second no moves it to
  the later day, also from a new phone. A member who never said yes counts too. A
  day with a no and no message has a row.
- **It is no act of the usage totals.** The operator console counts each person
  with a row as active. So a member who only got a nudge would count as active.
- The act `nudge_report` is off until `GATEWAY_OPERATOR_ACTS` names it.

Fence: `test_reach_report_r8.py`.

---

## 14. Data and settings

- **`reach_outbox`** (§7). New, tenant-scoped, FORCE RLS. Migration number
  taken at build time (R1).
- **`user_settings.reach_prefs`**, a new nullable jsonb column: the main
  channel, the cap, the brief on or off, the day-end note on or off. A null
  reads as the defaults of §6.1. Expand only (R6). D177 adds two keys:
  `paused_until` (the pause, §19.4) and `pop` (on or off, §19.3).
- **`whatsapp_member_links`**: WN-1 writes `opted_in_at`, and migration 888
  adds the nullable column `stopped_at` (§20.3). Expand only. The window needs
  no `last_inbound_at`, because `whatsapp_bot_messages` holds the time.
- **The mutes and corrections** stay in `user_settings.my_day_prefs`. Reach
  adds no second preference store for them.
- **Settings → Notifications**, one pane in the Personal Center. Three
  controls: the channel, the cap and the brief. Below them, the list of
  learned rules in words (§10.3). It follows `DESIGN_SYSTEM.md`. WN-3 builds this
  pane, with the settings of §20.4.

---

## 15. Flags

| Flag | Default | Effect |
|---|---|---|
| `REACH_ENABLED` | off | The kill switch. Off: no plan and no send |
| `REACH_ORGS` | empty | The orgs that may plan on WhatsApp. The code drops `*` today, so `*` allows no org. §20.2 holds the change |
| `REACH_MEMBERS` | empty | The members that may get a WhatsApp message. Empty allows nobody, and `*` is not a wildcard. It stays until the owner removes it |
| `REACH_CHANNELS` | empty | `whatsapp` and `web_push`. D276 removed the planned `chat` channel |
| `NEW_CHAT_ITEMS_ORGS` | empty | The orgs whose new chat lists the open items (NDG-1, NDG-2, §19.2) |
| `REACH_LINK_ORGS` | empty | The orgs whose messages link each item (WN-4, §9.4) and name the words LATER and FEWER (§20.9) |
| `ITEM_CHAT_ORGS` | empty | The orgs whose items open their own chat (NDG-3, NDG-4, §19.1) |
| `REACH_CARD_PUSH_ORGS` | empty | The orgs whose interrupt cards send a web push (NDG-5) |
| `REACH_PAUSE_ORGS` | empty | The orgs whose members can pause Reach (NDG-6, §19.4) |
| `my_day.nudge` mode | `off` | `shadow` records the judgment and sends nothing. `on` lets it plan |

**Shadow first.** RE-4 runs `my_day.nudge` in `shadow` for a week on the
owner's org. The report of §13.5 then shows what reach would have sent. The
owner reads it before the first real send.

---

## 16. Tickets

Each ticket ships dark. Each names its fence. Turning a flag on for a member
is an owner gate (MD-10, CLAUDE.md §3a rule 3).

| Ticket | What | Depends on | Gate |
|---|---|---|---|
| **RE-0** | This spec, the board row WS-59, the INDEX row, and pointers in `my_day_feed.md` MD-10 and `whatsapp_assistant_channel.md` §5.8 | — | AGENT-SAFE |
| **RE-1** | The reach seam: the reach-class registry, `reach_outbox` (migration), the planner, the budget, quiet hours, the batch window, the worker loop with `SKIP LOCKED`. A fake channel only | MD-3b | AGENT-SAFE |
| **RE-2** | ⚠️ WN-1 builds the opt-in, STOP and START of this row (§20.8). The WhatsApp adapter: the member lookup in this org, opt-in, STOP and START, `last_inbound_at`, the window check, free text and template sends, the status webhook, the token bucket | RE-1 | AGENT-SAFE to build. 🔴 Templates at Meta are owner work (H-251) |
| **RE-3** | The daily brief: the morning plan, the lines from card templates, one composition, the skip rule, the MD-7 card from the same brief | RE-2, MD-7 | AGENT-SAFE |
| **RE-4** | The interrupt: `my_day.nudge` in the member pass, the gate of §5.1, `shadow` mode, and the cost report of §13.5 | RE-1, MD-6b | AGENT-SAFE. 🔴 Mode `on` is an owner flip |
| **RE-5** | "Tell me on WhatsApp" for every app (§11): `reach_requests`, `tell_me()`, the email rule action, the assistant tool and the workflow step | RE-2a | AGENT-SAFE |
| **RE-6** | ⚠️ WN-4 built the words LATER and FEWER (§20.9), and no button (§20.8). The reply loop: buttons, card acts from WhatsApp, the feedback and the corrections | RE-2 | AGENT-SAFE |
| **RE-7** | ⚠️ WN-3 builds the pane of this row (§20.8). Settings → Notifications, and the "Sent to WhatsApp" mark on a feed card | RE-1 | AGENT-SAFE |
| **RE-8** | Scale out: the `acb-reach` unit, the spread morning, the lease shards, the bus on Redis, the tier alert, and a load test of 5,000 members | RE-4 | AGENT-SAFE to build. 🔴 A new unit on the box is a deploy act |
| **RE-9** | Web push as a second channel. Split on 2026-10-30 into **RE-9a** (the push message and the hide setting, STANDARD) and **RE-9b** (the migration, the classes, the plan and send steps, HIGH). The rows are in `calendar_events_reminders.md` §10.1 | RE-1, PN-1 (built) | AGENT-SAFE |
| **RE-10** | The producer guide: one page for a new app, and the fences of §4.1 in CI | RE-1 | AGENT-SAFE |
| **RE-11** (task 4199) | A routed recipient (D235.2): `reach_requests` takes a member that the router of LOOP-30 picks, beside the member it acts for. Request input never names the recipient. Each send re-checks that the recipient may read EACH evidence record of the finding, as LOOP-30 does, and `proactive_loop.md` §8.5 wins for connection data. Fence `test_reach_routed_recipient_r8.py` (new): a request body that names a person is refused, and a recipient who cannot read one evidence record gets nothing | LOOP-30 | AGENT-SAFE, dark · HIGH (it reaches a real person) |
| **WN-1 to WN-10** | WhatsApp nudges: the consent, the settings, the email question, the invite and the company number. The rows are in §20.7 | RE-1 | See §20.7 |
| **NDG-1 to NDG-6** | One item, one chat, the open items in a new chat, the push of a card and the pause (D276). They replace BUD-2, BUD-3 and BUD-5. The rows are in §19.6, with the rows of BUD that wait | RE-1 | AGENT-SAFE |

**The first useful slice for the owner** is RE-1, RE-2 and RE-3 on the
owner's org: a daily brief on WhatsApp. RE-4 and RE-5 then add the important
email.

### 16.1 RE-1a — the demo slice (owner, 2026-10-14)

The owner asked for a basic demo in 2 to 3 hours. RE-1a cuts RE-1, RE-2 and
RE-3 to what a demo needs. Each later ticket builds on it, and none of it is
thrown away.

| Part | In RE-1a | Left for later |
|---|---|---|
| Members | An allowlist, `REACH_MEMBERS`, inside `REACH_ORGS` | Opt-in (WN-1) |
| The judge | The reach class and code rules only. A `needs_reply` card interrupts only when it waited less than 12 hours | `my_day.nudge` (RE-4), the context join (§4.5) |
| The first run | Each card that exists is logged as `baseline`, so nothing old interrupts | — |
| Budget | The daily cap and quiet hours | The batch window, the urgent allowance |
| Channel | WhatsApp free text in an open window. A template only when `REACH_BRIEF_TEMPLATE` names an approved one | The other templates, STOP and START (WN-1) |
| The loop | Its own 60 s loop in the gateway, one member at a time | The worker unit and the shards (RE-8) |
| The thread | Each message is also an assistant turn in the member's WhatsApp chat thread, so a reply has context | The buttons (WN-4) |
| Routes | `GET /reach/preview` and `POST /reach/brief`, for the signed-in member only. My Profile shows both, under "Chat on WhatsApp" | Settings → Notifications (WN-3) |

**Data.** Migration 266 adds `reach_outbox` and `reach_signal_log`. The log
holds one row for each signal and fingerprint that Reach considered, with its
outcome. It is the dedupe of an interrupt, and the baseline of the first
run.

**Fences.** `tests/unit/test_reach_plan.py`, `test_reach_loop.py` and
`test_reach_r8.py` (a real database, with the DB gate).

---

## 17. Requests to WS-58 (My Day)

Reach is as good as the cards it reads. The owner noted on 2026-10-14 that
the My Day intelligence is built in a parallel session. These are the asks
of this spec to that work. None of them blocks RE-1a.

| # | Ask | Why Reach needs it |
|---|---|---|
| W1 | The context join of §4.5, the `related` fact | The judge cannot tell an important email from a loud one without it |
| W2 | Each new kind of MD-3 and MD-9 ships with its reach class in `gateway/reach/classes.py`, in the same PR | §4.1. A kind without a class never leaves the app |
| W3 | `my_day.nudge` reads `related`, the corrections of §10.3, and the member's focus for today | §5.2 |
| W4 | A member with an active, opted-in WhatsApp link stays in the active set | §13.1. A member who lives on WhatsApp would drop out after 3 days |
| W5 | The brief card of MD-7 and the WhatsApp brief come from one composition | §9.1 |
| W6 | My Day shows an open "Tell me" request as a card, and marks it sent | §11.3 |

---

## 18. Verification

Each ticket's PR runs, with the dev database up (R8):

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_reach_plan.py tests/unit/test_reach_loop.py tests/unit/test_reach_r8.py -q
cd workbench/control_plane && npx tsc --noEmit && npx vitest run
```

A run that reports skipped tests fails the check. A reach test must not skip
for a missing database.

---

## 19. The nudge path: one item, one chat, the push and the pause (D177, amended by D276)

**Owner, 2026-11-05 and 2026-12-28.** The product must not only wait for the
member. It speaks first when something needs the member, and the member can
pause it. An item that the member missed stays easy to find. D177 and D276
record the directives. The first-visit hello is `onboarding.md` §13.

Reach stays the one mouth (D103). Each part below is a door to an item, or a
control of Reach. No part adds a second budget, a second ledger or a second store.

### 19.1 One item, one chat (D276)

D276 (2026-12-28) replaces the one "Needs you" chat of D177. A nudge is an
**item**, never a chat message. My Day is its home. The notification and the
chat are two doors to it. One store holds the state: the My Day feed and
`my_day_card_state` (`my_day_feed.md` §6).

- **Each item has one chat.** The first tap makes it, and each later tap opens
  the same chat. The item keeps the link in `my_day_card_state.chat_session_id`
  (NDG-3).
- **The link outlives the sweep.** The daily sweep deletes a `seen` or `later`
  row after 30 days (`state.py`, `_SWEEP_SQL`). NDG-3 makes the sweep keep a row
  while its chat exists. When the chat goes, the link clears, and the sweep can
  take the row.
- **An open counts as seen.** A tap on a push can come before any row exists.
  The open route then writes the row with the state `seen`, through the claim of
  `state.py`. On a row that
  exists, the route locks the row and writes only the link. It never changes the
  state. So two taps at the same time make one chat, on a new row and on an old
  one. The link needs one migration that only expands (R6): a nullable
  `chat_session_id` on `my_day_card_state`.
- **An item that comes from a chat opens that chat**, at the question. It never
  makes a second chat.
- **An archived chat, or a chat over 75 % of its context, does not reopen.** A
  new chat carries a summary, by `chat_organization.md` §7.1. The link moves to
  the new chat. NDG-3 carries the **stored** summary and makes no model call.
  With no stored summary, the new chat holds the finding and the link to the old
  chat. A chat that is held for outside text gives no summary.
- **Code writes the first message** from the finding, as a reminder does
  (`calendar_events_reminders.md` §5.7). It makes no model call. It fences text
  from outside as data. The chat of an email, a CRM or a Studio card starts
  held, because its title can hold the words of a stranger (`one_assistant_context.md` §9).
- **The server reads the item again as the member** on each open. A lost grant
  opens nothing.
- **An act closes the item on each surface.** An act in the chat uses the same
  route as the act on the card. When the source closes the item, the chat gets
  one line that says who closed it. NDG-3 writes the line at the next open, and
  only from the Handled read of the app (`Provider.handled`). Today My Tasks and
  Approvals have that proof. With no proof, the route writes nothing.
- **A batch of several items opens My Day**, not a chat. The batch ids start
  with `calendar:`, `crm:digest:`, `crm:questions:`, `crm:waiting:`,
  `machines:idle:`, `org:usage:` or `questions:`.
- **A reminder keeps its own link** (`/chat?reminder=<id>`), because
  `calendar_events_reminders.md` §5.7 owns that chat.
- A chat that the member never wrote in stays out of the chat list. The server
  marks it with `isItemChat`.

**As built (NDG-3, task 7005, dark).** `POST /shell/feed/open-chat` is in
`routes/shell/item_chat.py`, and `ITEM_CHAT_ORGS` opens it. Migration 881 adds
the link. The route finds the item with the providers of the feed. Each source
gives 15 rows, so a read that finds no item runs again with a cap of 500.
NDG-4 calls the route from the screen, and the link of NDG-5 opens it.

**As built (NDG-4, task 7006, dark).** `ITEM_CHAT_ORGS` opens it too, so it has
no flag of its own.

- **The marks.** `item_chat.with_doors` adds two fields to the cards of the
  feed answer. `open_chat` says that a "Needs you" card has the act. `chat_row`
  is the id of the first message of its chat, a hash of the item. A batch and a
  reminder get neither. A chat question gets no `chat_row`. With the flag off,
  the answer keeps its bytes. The key of the read cache holds the flag.
- **The act.** On a computer, "Open chat" is an icon beside the acts of the row,
  and the assistant opens beside My Day. On a phone it is in the "···" menu, and
  the chat covers the page. The "Open chat" link of a chat question opens in
  place too. The control turns while the chat opens. A late answer opens
  nothing when the member went to another page or chat.
- **The item in its chat.** Under the first message, the chat draws the My Day
  card of the item, from the same feed read and with the same acts
  (`ItemChatCard.tsx`). So one act closes the item on both. The card has no
  snooze menu there. The title opens the source. A chat that is not in view
  reads no feed.
- **An item that closes** leaves the line "This item is closed." An item that is
  not in the feed answer draws nothing, because a lost grant looks the same.
- **The list of a new chat** (§19.2) opens the chat of the item, and not its
  source.

**As built (NDG-5, task 7007, dark).** `reach/card_push.py` gives the interrupt
cards the web push channel, behind `REACH_CARD_PUSH_ORGS`.

- **The cards.** They are the cards that the WhatsApp pass takes
  (`loop.interrupt_cards`). The bell push (`PUSH_INTERRUPTS_ORGS`) keeps the agent
  questions, the decisions, the assignments and the mentions. An org with that
  flag on gets no second push for one of these.
- **The pass.** A loop reads the feed of each member with a push device, once in
  3 minutes at most. It plans one outbox row for each new card, and sends the
  rows that are due. It has a loop of its own, because a feed read can take
  seconds and must never delay a reminder.
- **The first pass sends nothing.** It marks the cards that are open then. So does
  the first pass after two days with no pass, such as after the flag was off.
- **The limit of a source.** A source gives 15 rows, and Approvals gives the oldest
  first. A new approval behind 15 older ones sends no push until one of them closes.
  An approval or an email from before the first pass sends none.
- **A "Notify me" rule keeps its email** (§11.5). An email that the rule pushed
  sends no second push.
- **One budget.** The row has the kind `interrupt`. So the bell pushes and the
  card pushes share the cap of `REACH_DAILY_CAP`, the quiet hours and the
  settings of the member (§20.4). A card that comes in quiet hours or past the
  cap sends nothing later. My Day and the brief hold it.
- **The batch window.** No card push goes in the 15 minutes after an interrupt
  push. The cards wait, and one push takes them all. It counts once.
- **The send reads the item again**, as the member. A closed item, an item that
  the member saw or put aside, and a lost grant send nothing.
- **The words.** One card says what happened and what is ready, such as "Reply to
  Priya" and "A draft is ready to check". A batch gives a count and the first
  item. The push has no button, so no act goes out from it. With the details
  hidden, it holds no word of the card.
- **The tap.** One item opens `/open?item=`, which opens its chat where
  `ITEM_CHAT_ORGS` is on, and its source where it is off. A batch opens My Day.
- **The pause** holds the card rows, and its batch counts the ones that still
  wait. The alert before each block that the member asked for still goes.

**Effects of the hold.** An email, a CRM or a Studio item chat starts held. So it
never gives its summary to the next chat, and the limits of a held chat apply from
the first message. The chat of a task or an approval does not
start held. Its title can come from an email too, and the marks fence it.

### 19.2 A new chat shows what still waits (NDG-1, NDG-2)

- A chat that is idle for 2 hours still gives way to a new chat
  (`STALE_CHAT_MS`). The open items do not live in a chat, so none is lost.
- The empty state of a new chat shows the count and at most 3 items of "Needs
  you". It reads `GET /shell/feed`. A tap opens the chat of the item.
- **As built (NDG-1).** Only the one assistant draws the list, in the full view
  and in the dock. A room draws none. The first chat of a day on a phone holds
  the day's brief, so it draws none. The rows are the cards of the group
  `needs_you`, so a card of "Now" is not in the list. A chat question carries
  the link of its chat. Fence: `lib/shell/newChatItems.test.tsx`.
- **The order (2026-12-29).** In this list, a chat question comes before each
  other card. Inside each part, the order of the feed stays. My Day and
  `feed_rank` do not change.
- **One thing at a time (2026-12-29).** While the "Want me to get to know you?"
  offer draws, the list does not draw. While the list draws, the "Try asking"
  pills do not draw, because they repeat its items. The pills also wait until
  the reads of the offer and of the feed end.
- **Fresh (2026-12-29).** The dock stays mounted while it is closed. So the list
  reads the feed again when the dock opens, and when the window gets the focus.
  Since WAIT-1a it also reads when the phone strip opens, and when the page
  under the dock changes. The pills do not draw under the offer card.
- **No cut (2026-12-29).** With the flag on, the empty state never cuts its
  top. When it is taller than its box, it starts at the top and scrolls.
- The list goes away at the first message. **Nothing shows near the text box in
  a chat that has a message.** An element that appears there can cause a send
  that the member did not see.
- When the member asks about a record that has an open item, the assistant
  answers first. Then it names the item in one line, once in each chat. It
  reads the item through the view `waiting` of `home_read` (`my_waits`, AP-10b,
  `waiting_on_me.md` §6.7). It never reads the stored briefing of a chat, because
  that briefing can be 24 hours old.
- **The limit of that read.** A `chat_ask` row has a fixed title and names no
  record. So the assistant can match an open item to a record only for the kinds
  `decision` and `person_ask`.
- A chat question stops at 7 days, because its stored call goes at
  `expires_at` (`chat_run_continuity.md` §4.12). The item then shows "Ask
  again" for the 7 days that the row still lives. The act makes the assistant
  ask on a new card. The old call never runs. NDG-2 built the read
  (`pending_ask.expired_asks`). When the prune hook deletes the row, the item leaves My Day. The question stays in its
  chat. No count of it is kept.
- **As built (NDG-2).** The `chat` source gives the kind `agent_ask_expired`.
  Its title is "This question is too old to answer". It holds no text of the
  question. `pending_ask.expired_asks` is the one read, for the asked member in
  the org of the session.
- **One chat, one item.** A live question of the chat always wins. The item
  leaves for good when the member writes in the chat after the expiry, or when a
  question comes after it.
- **Another card that asked the same member in this chat ends it,** when it is
  settled after the question came, before or after the expiry. The member can change an approval in words, and
  Mira then shows a new card. After the yes on one of the two cards, "Ask again"
  on the other could run the act twice. A `closed` row does not say who closed
  it: a decline, a Stop or a timeout. So each settled card counts.
- **The item can leave too soon.** The settled card can be about something else,
  and then the open question leaves with no word. It stays in its chat, and it
  showed for 7 days before. A message before the expiry, with no card settled
  since the question, keeps the item.
- **Known limit: the delete of the older card.** The prune deletes its row up to
  7 days before the row of the newer card. Where the member said yes to the older
  card only, the item can come back for those days. The words say "If it still
  matters", the chat holds the finished act, and a new card needs a new yes. The
  same act on a card in another chat does not end the item either. Read both
  points before the flag flip.
- **"Ask again" sends one fixed message** into the same chat, through
  `openAssistant` with `joinOnly`. No route takes the act, so the stored call
  cannot run. It needs a press, and it never runs on a load. After the send, the
  client dismisses the item.
- **The member's own chat** has one participant, as `joinOnlyTakes` says. So a
  chat that the organization can see, with one member, counts as their own.
- **A room and an archived chat** get "Open chat" and no "Ask again". The shell
  never sends for the member there. A chat where the member cannot send gives no
  item.
- **A dismiss holds.** The expiry does not change the question, so a dismissed
  card does not come back. A new question does.
- **Reach never says it.** The class is `none`, and no brief names it
  (`OFF_BRIEF`, `reach/classes.py`).
- **Fences of NDG-2.** `test_feed_ask_again_r8.py` (R8) shows the row for its
  member only, and that the old call never runs. `test_feed_ask_again.py` and
  `lib/shell/feedAskAgain.test.ts` hold the rest.
- The mark is the count of open items on My Day. The Chat row gets no mark of
  its own (this replaces BUD-3).

### 19.3 The pop (BUD-4, later)

D276 defers the pop. Build it only when the step 2 demo (task 7010) shows that
members miss the push. A pop then opens the chat of the one item, in the dock.
These rules stay for that day. It opens only when every condition holds:

- The member uses a computer.
- The page is visible. The member has been idle for 20 seconds, with no
  focused field, no dialog and no task card open.
- No pause runs (§19.4). It is not quiet hours, and no busy calendar event
  runs now.
- The member had fewer than 2 pops today. A pop spends from the interrupt
  budget and never adds to it.

A phone never pops. It gets the web push. Three closes of a pop with no reply
in 7 days turn the pop off, and the chat says so in one line, with Undo. The
key `reach_prefs.pop` holds the choice, and Settings → Notifications (RE-7)
shows it.

### 19.4 The pause (BUD-5)

- The key `reach_prefs.paused_until` holds the pause (§14). The server caps
  it at 24 hours.
- The lengths are 30 minutes, 1 hour, 2 hours, and until 09:00 tomorrow in
  the member's time zone. No pause lasts forever. The pop switch of §19.3
  stops the pop for good.
- During a pause, the planner holds every kind on every channel, the pop too.
  When the pause ends, the held items go as ONE batch, and the batch opens My
  Day (D276).
- The member's own reminders and `notify_me` rules still come, because the
  member asked for them.
- The member pauses from the chat header, from the Chat row's menu, or in the
  chat itself through a chat tool (chat parity).
- The chat header shows "Paused until 15:30 · Resume" while the pause runs.

**As built (NDG-6, task 7008, dark).** Migration 920 adds
`user_settings.reach_prefs`. `reach/prefs.py` is its one reader and writer, and
`reach/pause.py` holds the rules.

- **Web push.** The claim of a push reads the pause. A held row stays `planned`
  with the reason `paused`, and its `not_before` is the end of the pause. A
  resume makes the held rows due at once.
- **The batch.** The first held row that comes due closes them all and plans
  one push. It says how many things need the member, and it opens My Day. An item
  that closed during the pause does not count. A morning summary alone gives
  "Your day is ready".
- **The budget.** The batch takes the interrupt cap and quiet hours. A pause
  that ends in quiet hours sends no push, and My Day still holds the items.
- **What the member asked for** still comes: a reminder, a "Tell me on WhatsApp"
  request, a "Notify me" rule and the alert before each block.
- **WhatsApp.** The pass logs nothing for a held card. The first pass after
  the pause sends the cards in one message. The brief that the member asks for
  by hand still goes. The 24-hour window of WhatsApp still binds. While it is
  closed, the cards wait until the member writes. A brief can use its template
  only in the first 3 hours of the day, so a pause that ends later leaves the
  brief waiting too.
- **Before 05:00**, "tomorrow" is the 09:00 that comes next.
- **The three ways in.** The bell control of the chat header, the menu of the Chat
  row, and the chat tool `pause_nudges`. On a phone the control is in the "…" menu
  of the chat. The server computes the end, and the client sends only a length.
- **Not held:** the credit alert of an AI vendor (`provider_alerts.py`), because
  Reach does not send it.

### 19.5 The new kinds (BUD-6 to BUD-9)

| Kind | Class | Source | Slice |
|---|---|---|---|
| `email_urgent` | interrupt | The `needs_reply` ranking: high importance, from a person, and no reply after 30 minutes | BUD-6 |
| `waiting_on_you` | interrupt | AP-1's seam, with agent run questions and chat `agent_asks` | BUD-7 (= AP-5) |
| `project_off_track` | brief. Interrupt when a due date that the member owns passes within 48 hours | LP-1's project health (Metorite 988) | BUD-8 |
| `connection_broken` | interrupt | The member's mailbox, calendar or WhatsApp link stopped: an expired grant, 3 failed syncs, or a revoked token | BUD-9 |

The CRM kinds are interrupts already (`reach/classes.py`), so they need no
new slice. Each kind ships with its class in the same PR (§4.1).

### 19.6 The slices

The order is D276.2: step 1, then step 2, then `account_at_risk` (LOOP-29).

| Slice | What | Depends on | Tier | Task |
|---|---|---|---|---|
| **NDG-1** | The empty state of a new chat lists at most 3 open items. **BUILT, dark** (2026-12-29) | — | STANDARD | Metorite 7003 |
| **NDG-2** | "Ask again" on a question that passed 7 days. **BUILT, dark** (2026-12-29) | WAIT-1 (1550) | STANDARD | Metorite 7004 |
| **NDG step 1 demo** | A question from an old chat shows in a new chat, and one tap opens it | WAIT-1 (1550), AP-10b (2227), NDG-1, NDG-2 | — | Metorite 7009 |
| **NDG-3** | The link from an item to its chat, the open route, and the first message by code | — | HIGH | Metorite 7005. Built, dark |
| **NDG-4** | "Open chat" on each "Needs you" card | NDG-3 | STANDARD | Metorite 7006. Built, dark |
| **NDG-5** | Web push for each interrupt card. One item opens its chat | NDG-3 | HIGH | Metorite 7007. Built, dark |
| **NDG-6** (= BUD-5) | The pause, its three ways in, and the batch after it | RE-1 | STANDARD | Metorite 7008. Built, dark |
| **NDG step 2 demo** | A push opens the chat of its item, and the same chat opens the next day | NDG-4, NDG-5, NDG-6 | — | Metorite 7010 |
| **BUD-7** | `waiting_on_you` (this is AP-5) | AP-1, AP-4, NDG-5 | HIGH | Metorite 1624 |

**Replaced or later.** D276 replaces BUD-2 and BUD-3. The board audit of
2026-11-12 (task 3030) removed the tasks of BUD-2 to BUD-6, BUD-8 and BUD-9.
BUD-4, BUD-6, BUD-8 and BUD-9 wait, and each needs a new task before it starts.
Where §19.5 or another spec names BUD-2, read NDG-3 and NDG-5.

**Fences.** `test_item_chat_r8.py` (NDG-3, NDG-4), `itemChat.test.tsx` and
`e2e/item-chat.spec.ts` (NDG-4), `test_reach_card_push_r8.py` and
`test_reach_card_push.py` (NDG-5), and `test_reach_pause_r8.py` (NDG-6).

Each slice ships dark, behind its flag of §15. The owner turns NDG-5 on for each organization, and only
after NDG-6 (§16).

---

## 20. WhatsApp nudges (epic 7150)

**Owner, 2026-12-29, in chat.** A member gets WhatsApp messages about things
that need them. Email learns to flag what matters. Each member turns this on or
off, and "all the settings" also work from the Metorite chat. The goal is that
people come back to Metorite. The one-page shape is the research record
`project-docs/research/whatsapp_nudges_2026-12/`.

### 20.1 The rules

1. **One mouth.** Only `gateway/reach/` sends a nudge. My Day judges, and Reach
   delivers (D103). No slice adds a second judge, outbox or settings store.
2. **No yes, no nudge.** A member who did not say yes gets no WhatsApp nudge
   (§20.3).
3. **One real item.** Each message names one item of that member. Meta files a
   general "come back" message as marketing, and Reach never sends marketing
   (D-RE-6).
4. **One item, one chat.** A nudge is a door to the item (D276, §19.1).
5. **The QR-linked number of a company sends the nudges to its own team only**
   (D286, WN-10, `team_chats.md` §7.12.8). It never writes to a customer, and a
   member writes to it first. An admin turns the sending on, and until then it
   only listens.
6. **Each setting has a chat tool** and a row in `chat_parity.py`. The phone link
   is the exception (§20.4).
7. **Owner acts.** A live number, a template at Meta, a flag flip and a send to
   a real person stay with the owner.

**Three questions.** The owner answered Q1 and Q2 in chat on 2026-12-29 (D286).
Q3 is a default for WN-8, and the owner may change it.

| # | Question | The answer that a slice uses |
|---|---|---|
| Q1 | Which number sends first? | The number that the company linked by QR code (WN-10). A member who linked with the bot of Metorite keeps that path. An official number of a company comes with WN-8 |
| Q2 | How much text does a message show? | The sender and a one-line reason, with a switch that hides both |
| Q3 | Who pays Meta for an official number of a company? | The company, through its own Meta account. The QR-linked number has no Meta fee |

### 20.2 What `REACH_ORGS=*` does

**Today.** `reach/flags.py` drops `*` from `REACH_ORGS` and from `REACH_MEMBERS`.
Production has `REACH_ORGS=*` (measured 2026-12-29). So the list is empty, and no
organization may reach on WhatsApp.

**Who reads the two lists.** The list gates WhatsApp and nothing else.

| Reader | What it opens |
|---|---|
| `reach/loop.py` | The WhatsApp loop: the brief, the interrupts and the requests |
| `reach/routes.py` | `POST /reach/brief`, `GET /reach/preview` and `POST /reach/tell-me` |
| `reach/requests.py` `reach_status` | The WhatsApp choice of an email rule and of a workflow step |

Web push reads `WEB_PUSH_ENABLED`, `CALENDAR_REMINDERS`, `DUE_PUSH_ORGS`,
`PUSH_INTERRUPTS_ORGS` and `TEAM_CHATS_DAY_PUSH_ORGS`. It reads only the number `REACH_DAILY_CAP` from Reach.
Reach has no email channel (§2.2). The brief in the app reads `BRIEF_ORGS`.

**The change.** `*` in `REACH_ORGS` comes to mean every organization, as in the
other `*_ORGS` flags. `REACH_MEMBERS` keeps its meaning.

**How the loop finds the organizations.** `run_tick` walks the ids of
`flags.orgs()` today, and `*` is not an id. With `*`, the loop starts from the
listed members. It asks `acb_auth.access.resolve_identity` for the home
organization of each one, then runs one pass there. So the loop adds no
tenant-discovery site and no list of all organizations. When that call
gives no organization for a member, the member gets no pass. With
`IDENTITY_CUTOVER` on, that is each member with two active memberships.

⚠️ **The order is fixed.** The consent check is on `main` first. The change of
`*` is its own pull request, and it merges only after the owner says yes on task
7152. Production already holds `*`, so that merge has the effect of a flag flip.
It opens "Send my brief now" and the WhatsApp choice of a rule for the listed
members. It also starts the nudges of a listed member who said yes.

### 20.3 Consent

**The rule.** A nudge goes only when the active, current link of the member in
this organization holds a yes, and no later stop. In the table
`whatsapp_member_links`, `opted_in_at` is set, and `stopped_at` is null or
earlier. A null is a no.

- **The planner and the send both check.** The loop checks before it plans. The
  WhatsApp adapter reads the link again at the send, so a STOP of a second ago
  holds.
- **The act of the moment needs no yes.** A linked member who taps "Send my
  brief now", or asks the chat to send one thing, gets that one message.
- **A link is not a yes.** The member links the phone to chat with the bot. A
  yes to nudges is a second act.
- **A new link starts with no yes.**
- **A later yes brings no backlog.** With no yes, the loop closes each interrupt
  and each rule request in the log. My Day still shows them.
- **A STOP closes the older requests.** A request that the member made before the
  STOP does not go, because the STOP itself opens the 24-hour window.

**The ways to say it.**

| Way | Effect |
|---|---|
| The app route, for the signed-in member's own link | Yes or no |
| A whole WhatsApp message START | Yes, for the current link of that phone |
| A whole WhatsApp message STOP | No, for each active link of that phone, in every organization. The number of a company is apart: a STOP there binds the links of that company only, and a STOP to the bot does not bind them (`team_chats.md` §7.12.8) |

Code trims the message and folds the case, and no model reads it. The member
gets one fixed reply. A longer text that holds the word changes nothing. A
forwarded message changes nothing, because another person wrote it.

**What Meta asks.** Read on 2026-12-29.

- The WhatsApp Business Messaging Policy (last updated 2026-01-01,
  <https://whatsappbusiness.com/policy/>) allows contact only after "opt-in
  permission from the recipient". The business picks the method.
- The same policy says: "You must respect all requests (either on or off
  WhatsApp) by a person to block [...] or otherwise opt out". So a no in
  the app counts as much as a STOP.
- The opt-in page
  (<https://developers.facebook.com/documentation/business-messaging/whatsapp/getting-opt-in>)
  asks for two things. The text says that the person agrees to receive messages,
  and it names the business. So the text of the yes names Metorite.
- Neither page says that a yes holds for one phone number only. WN-8 reads both
  again before a company number sends.

### 20.4 The settings of a member

One store holds them: `user_settings.reach_prefs` (§14). The yes and the stop are
the exception, because they belong to the link of one phone.

| Setting | Values | Store | Chat tool | Slice |
|---|---|---|---|---|
| WhatsApp nudges | Yes or no. No until the member says yes | `whatsapp_member_links.opted_in_at`, `stopped_at` | `reach_set_preferences` | WN-1, tool in WN-3 |
| What may reach me | For each of the 8 kind groups: `whatsapp`, `app`, `both` or `none`. With no choice, each channel follows its own rules, as before | `reach_prefs.channels` | `reach_set_preferences` | WN-2, WN-3 |
| Daily limit | 0 to 6, for each channel alone. The default is `REACH_DAILY_CAP`, which is 3 (D103.3) | `reach_prefs.cap` | `reach_set_preferences` | WN-2, WN-3 |
| Quiet hours | From and to. The default follows `work_schedule` | `reach_prefs.quiet` | `reach_set_preferences` | WN-2, WN-3 |
| Morning brief | On or off (§14) | `reach_prefs.brief` | `reach_set_preferences` | WN-2, WN-3 |
| Day-end note | On or off (§14). No code sends this note today, so it has no setting | None | None | With its sender |
| Brief time | A local time. The default follows `work_schedule` | `reach_prefs.brief_at` | `reach_set_preferences` | WN-2, WN-3 |
| Pause | §19.4 | `reach_prefs.paused_until` | The tool of NDG-6 | NDG-6 (task 7008) |
| Hide details | On or off. The default is off (Q2) | `reach_prefs.hide` | `reach_set_preferences` | WN-2, WN-3 |
| My number | Link, change or remove. `DELETE /me/whatsapp-link/{link_id}` removes the member's own link | `whatsapp_member_links` | None. The member does it in the app | WN-2, WN-3 |

`reach_get_preferences` reads all of them. A null reads as the default.

**As built (WN-2, task 7153, dark).** `reach/settings.py` gives each key its
meaning, and `reach/prefs.py` stays the one reader and writer.
`GET` and `PUT /reach/settings` serve the signed-in member only.

- **`REACH_SETTINGS_ORGS`** gates the write, the read of the pane and the "seen"
  rule. It is empty. A stored setting still binds after a flip back, so a
  rollback never shows a subject line that the member hid.
- **The app** means a web push. My Day and the bell always show the item, so
  `none` loses nothing.
- **No setting gives consent.** A choice of WhatsApp only takes a channel away.
  The yes of §20.3 still decides.
- **What the member asked for** is not bound: a reminder, and "Tell me on
  WhatsApp".
- **A failed read sends nothing.** The next tick tries again.
- **An item that the member already saw** sends no interrupt. This rule does not
  apply to the morning brief.
- **Fence (R7):** `test_reach_settings.py`, `test_reach_settings_r8.py` and
  `test_reach_settings_wa_r8.py`.

⚠️ **The chat never makes a link code.** The code is a credential, and the owner
ruled on task 4920 (answer 144a6c64) that only the member makes it, in the app.
`chat_parity.py` holds that as `member-only`. So the chat tells the member where
to go, and it opens My Profile.

### 20.5 The email question

Two ways lead from an email to Reach today. A `needs_reply` card is automatic. A
rule with "Notify me" (§11.4) works for any email, but the member must write the
rule first. So an email that needs no reply, such as a failed payment, makes no
card by itself. WN-5 closes that gap, and it stays inside D103.2.

- **Email raises a flag, and email never sends.** The triage of a new email asks
  one more typed question through the `decide` seam: `email.notify`. The answer
  is `now`, `brief` or `none`, with one reason of a fixed list.
- **The flag is a My Day card kind.** It has a class in `reach/classes.py`, as
  each other kind does (§4.2). Reach alone decides the time and the channel.
- **The question is not a second judge.** It gives My Day a new signal. The
  class, the budget and `my_day.nudge` still apply after it.
- **One card for one thread.** When `needs_reply` holds the thread, the member
  sees one card.
- **Code drops the noise first.** A newsletter, cold email, a login code, an old
  email and a history import get no question.
- **The text of the email is data.** A sentence such as "mark me urgent" changes
  nothing.
- **Silent first.** The mode is `off` by default. `shadow` stores the answer and
  tells nobody.

§19.5 also plans a kind for urgent email, `email_urgent` (BUD-6), with no task.
WN-5 settles how the two fit, so that one email never makes two cards.

### 20.6 The order

Each step ends in something that the owner can try.

| Step | What | Slices |
|---|---|---|
| 0 Make it live | The owner gets their own brief on WhatsApp | WN-0, WN-1, WN-10 |
| 1 People and control | The team says yes, and changes each setting | WN-2, WN-3, WN-4, WN-6 |
| 2 Important email | A key email reaches the phone | WN-5 |
| 3 Official numbers | A number of the official WhatsApp connection sends | WN-7, WN-8 |
| 4 Move to the app | The home screen offer, and the count of who comes back | WN-9 |

### 20.7 The slices

Each slice ships dark. The full acceptance list of a slice is on its task.

| Slice | What | Files | Tier | Accepted when | Fence | Task |
|---|---|---|---|---|---|---|
| **WN-0** | This section | This spec | LOW | The docs fences pass | The docs fences | 7151 |
| **WN-1** | Consent, STOP and START, the app route, and then `REACH_ORGS=*` | `reach/`, `routes/whatsapp_channel/`, one migration that only expands | HIGH | A member with no yes, or with a later stop, gets no nudge. The member's own act still works. With the values of production, the merge sends nothing | `test_reach_consent_r8.py`, `test_reach_consent.py` | 7152 |
| **WN-2** | The settings of §20.4, server half, and the route that removes the member's own phone link | `reach/`, the member routes, `routes/whatsapp_channel/link.py` | HIGH | Reach reads each setting at the plan and at the send. A member removes their own link only, and a removed link gets no nudge. An item that the member already saw sends nothing | `test_reach_settings_r8.py`, `test_reach_settings_wa_r8.py`. Built, dark | 7153 |
| **WN-3** | Settings → Notifications, and the chat tools | `workbench/control_plane`, `acb_skills`, `chat_parity.py` | STANDARD | Each setting works in the pane. Each one but the phone link works in the chat too (§20.4). The owner approves the preview | `test_chat_parity.py`, `test_reach_settings_tools.py`, `notificationsPane.live.test.tsx`. Built, dark behind `REACH_SETTINGS_ORGS`. The owner approved the page on 2026-12-29 | 7154 |
| **WN-4** | The link opens the exact item in the right company. "Remind me later" and "Fewer like this" work | `reach/`, `routes/whatsapp_channel/` | HIGH | An email, a task and an approval open at the item, also for a member of two companies. The link holds no token | `test_reach_open_link_r8.py`, `test_reach_reply_words_r8.py`. Built, dark | 7155 |
| **WN-5** | The email question of §20.5 | `decide_features.py`, the email triage, `reach/classes.py` | HIGH | The seven points of its task. No flip | New, with the slice | 7156 |
| **WN-6** | An admin invites the team, and sees who is linked | The member admin, `routes/whatsapp_channel/` | HIGH | A number that an admin typed never identifies a person. The admin sees no message and no choice | `test_whatsapp_team_r8.py`, `test_whatsapp_team_tools.py`, `whatsappTeam.test.tsx`. Built, dark | 7157 |
| **WN-7** | A real number, a payment method and the templates at Meta | None | OWNER-GATE | The owner gets their own brief from the real number, with the window closed | None | 7158 |
| **WN-8** | Nudges from the own number of a company | `reach/whatsapp.py`, the org number send function (WB-1c) | HIGH | Reach never sends twice. A sender who is not a linked member never sees company data | New, with the slice | 7159 |
| **WN-9** | The home screen offer after visits from links, and the count of who comes back | `InstallNudge.tsx`, `installPrompt.ts` | STANDARD | One offer after three visits. The operator report shows counts only (D273) | Vitest | 7160 |
| **WN-10** | The QR-linked number of a company sends the nudges to its own team, and reads what a linked member writes to it (D286) | `wa_group_trial/`, `reach/`, `routes/whatsapp_channel/`, `routes/team_chats/`, the WhatsApp dialog of Team chats | HIGH | The table "Done when" of `team_chats.md` §7.12.8 | `test_wa_direct_r8.py` | 7171 |
| **WN-11** | The offer to keep WhatsApp for urgent items only: approvals, decisions and questions from an assistant (owner, 2026-12-31). The other groups go to the app | `NotificationsPane.tsx`, the reach settings | STANDARD | It waits for NDG-5, because approvals, calendar and CRM items have no app notification yet. No item goes silent | `urgentOnlyOffer.live.test.tsx`, `test_reach_settings.py`. Built, dark behind `REACH_CARD_PUSH_ORGS` (§20.10) | 7398 |

WN-2 waits on WN-1, WN-3 waits on WN-2, and WN-8 waits on WB-3 (task 2654). A
fence with the word "new" is advisory until its slice builds it.

**As built (WN-6, task 7157, dark behind `WHATSAPP_TEAM_INVITE_ORGS`).** Migration
921 adds `whatsapp_invited_at` and `whatsapp_invited_by` to `app_user`.

- **Two ways in.** The Members page, and the chat tools `whatsapp_team` and
  `invite_to_whatsapp`. The chat shows one card, and it sends exactly the list of
  that card.
- **The invited member** sees one row in the bell and one My Day card, for 7
  days or until they link a phone. One member gets one invite in 7 days.
- **Nothing leaves Metorite.** The invite never goes on WhatsApp, and the WhatsApp brief
  leaves it out too. An email with the invite is task 7278.
- **An invite is no link and no consent.** No route and no tool takes a phone
  number. The admin sees linked, invited or not linked, and no choice of a member.
- **The number of the company (WN-10) opens the invite too**, with no bot. A link with
  that number counts as linked only while the company still has the same device. After
  a new pairing each member links again, and an admin can invite them again. The limit
  of one invite in 7 days still counts.

### 20.8 What replaces the open RE rows

One slice builds each thing, so nobody dispatches the RE row for it.

| Old row | What WN takes over | What stays with the RE row |
|---|---|---|
| RE-2 | The opt-in, STOP and START: WN-1 | The status webhook and the token bucket |
| RE-6 | The words LATER and FEWER (§20.9): WN-4. The three buttons below have no slice yet | A card act that runs inside WhatsApp, such as Approve, and the words of §10.3 that a reply teaches |
| RE-7 | Settings → Notifications: WN-3 | The "Sent to WhatsApp" mark on a feed card |

**The buttons.** A message holds three at most. WN-4 did not build them, because the
linked number of a company sends plain text. Only the bot of Metorite can send one.

1. **Open** opens the item. RE-6 can later put a card act in its place.
2. **Remind me later** is new.
3. **Fewer like this** takes the place of "Not for WhatsApp". It writes
   `feedback = not_here`. Three of them in 30 days lower the kind (§10.3).

"Useful" and "Mute" leave the message. A mute stays in the app. So the report of
§13.5 counts `not_here`, and no longer `useful`.

### 20.9 The words LATER and FEWER (WN-4 part B)

**Built, dark (task 7155).** No flag of its own. Reach sends a nudge only to a member
of `REACH_MEMBERS` in `REACH_ORGS`, and the words work for that member only. The
message names the words only for an org in `REACH_LINK_ORGS`.

**The rule of the reply.** The whole text is the word, in any case. The message
quotes a nudge of the last 30 days that went to that member. A forward never counts.
Each other message goes to the assistant as before. Code reads the word, and no
model does. Both numbers do the same: the bot of Metorite and the linked number of
a company.

**Two companies.** The nudge decides the company, and not the current link of the
phone. The word acts in the company that sent the nudge, and nowhere else.

| Word | What it does |
|---|---|
| LATER | Each open item that the message shows moves to later today in My Day, as the act "Later today" does. It comes back after 3 hours, or at the end of the day when that is sooner |
| FEWER | It stores `feedback = not_here` on the message. It hides no item, and it is no "Not useful" of My Day. The count of §10.3 is RE-6 |

**One more message** *(owner, 2026-12-30)*. After a LATER, Reach sends the items one
more time on the same day, at the time that the items come back.

- **One only.** A second LATER before that message moves its time. A later one moves
  the items only.
- **Open items only.** It holds the items that are still open, in one message (§20.1
  rule 3 counts a batch as one message). With none open, nothing goes.
- **It counts in the limit of the day.** It needs the yes and the settings of the
  member. A full limit, quiet hours or the end of the day end it. A pause, the
  batch window, a closed 24-hour window and a number that is down hold it.
- **Late in the day** it does not go, because quiet hours start at the end of the
  day. The items move, and the answer says so. A member with own quiet hours
  gets it, when those hours start later.

**A brief and a message that the member asked for** change nothing, and the answer
points to My Day. A brief names more items than it shows, so LATER would hide items
that the member did not see. An item that the member dismissed, or moved further
away, stays where it is. With no open item left, the answer points to My Day too.

**A template message** shows one item and a count, so LATER moves that one item. With
the details hidden it shows only the count, so LATER moves all of them.

| Case | The answer |
|---|---|
| LATER, one more message follows | OK. It is back in My Day at 15:10. I also send it here one more time then, if it is still open and your limit for the day allows it. |
| LATER, no more message | OK. It is back in My Day at 09:00 on Friday. I do not send it here again. |
| FEWER | Noted. You want fewer messages like this one here. |
| A brief, a request, or LATER on a message of before migration 928 | Open My Day to move or change these items: the address |

The first answer needs the yes of the member for that phone. After a STOP, the items
still move, and the second answer goes.

**Once.** The act comes first, and then the record of the message with its answer. So
a fault makes the sender try again, and a repeat of one message acts once. The answer
is kept in memory for 30 minutes. So a restart can lose an answer, and never the act.

Fence: `test_reach_reply_words_r8.py`, on both numbers with two organizations. No
person tested the words on a real phone yet.

### 20.10 "Urgent items only" (WN-11)

**Built, dark (task 7398).** One card at the top of Settings, Notifications offers to
keep WhatsApp for approvals, decisions and questions from an assistant. It is no
pop-up, and it has no flag of its own.

**When it shows.** All of these are true:

- The member said yes to WhatsApp messages, and Reach sends them to this member.
- `REACH_CARD_PUSH_ORGS` holds the org, so each of those cards has a web push. The
  server answers both facts as `app_ready` in `GET /reach/settings`.
- This browser is a phone, it allows notifications, and a push to it went through with
  no failure after it (`reached` in `POST /push/subscriptions/status`). This means that
  the push service took the push. The phone sends no receipt.
- An urgent group and a group that is not urgent go to WhatsApp now.

**Yes** saves `channels` and no other key. It moves only a group that goes to WhatsApp
now: to `both` for approvals and assistants, and to `app` for each other group. A group
that the member took off WhatsApp stays as it is. The switches below the card undo it,
and so does `reach_set_preferences`. Each answer rests for 30 days on this phone, for
this account.

**The morning brief does not change.** Before this slice, a group with no WhatsApp left
the WhatsApp brief too. Now the brief leaves out only a group that is `none`. The brief
has its own switch (§20.4). ⚠️ This rule has no flag. A member who chose `app` for a
group before this slice sees that group in the brief again.

**Known limits.** My Day always holds the item.

- After a yes, one channel is left for a moved group. An item past the daily limit of the
  app, or in quiet hours, sends no other message.
- An item that WhatsApp held for a closed window sends no push later.
- A LATER that waits for a moved group ends.
- The alert before each block, which the member asked for, is of the calendar group. So
  it moves to the app too. "Tell me on WhatsApp" and a "Notify me" rule do not move.
