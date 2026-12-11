# Calendar — events, meetings and reminders

> **Booking (D205.2, D206.2).** §13 is the booking section, written by BK-0 (task 2676) on 2026-11-30. §13.10 holds the rows BK-1 to BK-8 and BK-1a, each with its gate.

> **Meetings from Metorite (owner, 2026-12-10, epic 5914).** §8.5 holds the send of a meeting with a Google Meet or Teams link, and the rows MEET-1 to MEET-6 (tasks 5915 to 5922). MEET-1 is BUILT, 2026-12-10, dark behind `CALENDAR_SEND_INVITES_ORGS` (migration 699).

<!-- ste-tier: strict -->

- **Status:** **Events (§3, §4, §8) are DECIDED, 2026-10-29 (D138).** **CE-10e (§8.1a point 6, task 5839) is BUILT, 2026-12-09, behind `CALENDAR_SYNC_READ`. It reads each calendar that the member owns or may edit (migration 669).** **CE-10i (D267, owner, 2026-12-10) gives one member several Google and Outlook accounts (§8.1a point 5). CE-10i-1, the expand, is BUILT, 2026-12-10 (migration 681). CE-10i-2, the contract and the backend, is BUILT, 2026-12-11, dark behind `CALENDAR_MULTI_ACCOUNT_ORGS` (migration 712). CE-10i-3 (dark, the same flag) and CE-10i-4 are BUILT, 2026-12-11.** **§8.4, invites from a connected inbox (CE-16 to CE-19, tasks 3771 to 3775, docs task 3776): CE-17, CE-16a and CE-16b are BUILT, 2026-12-03, and CE-16c is BUILT, 2026-12-04, dark behind `CALENDAR_INVITES_ORGS`. CE-17 is the match. CE-16a is the parser and the writer. CE-16b feeds it from Gmail, and CE-16c from Outlook. CE-18, my answer from the provider, is BUILT, 2026-12-03, dark. CE-19, my answer to an Outlook meeting from Metorite, is BUILT, 2026-12-03, dark. CE-16d is BUILT, 2026-12-04, with a read-only "New invites" list. CE-19b, my answer to a mailed invite, is BUILT, 2026-12-04, dark. CE-19c is not built. The owner answers Q11 to Q13.** **Reminders
  (§5) are DECIDED, 2026-10-25 (D114).** **PN-1 (the web push platform) is
  BUILT, 2026-10-25, dark behind `WEB_PUSH_ENABLED`** (migration 306,
  `gateway/push/`, `public/sw.js`). **RM-1 (the reminder store and API) is
  BUILT, 2026-10-25, dark behind `CALENDAR_REMINDERS`** (migration 307,
  `routes/projects/reminders.py`). **RM-2 (the loop and the smart slot) is
  BUILT, 2026-10-26, dark** (`gateway/reminders/`). **RM-3 (the chat tools) is BUILT,
  2026-10-26, dark**: the tools refuse before a card while
  `CALENDAR_REMINDERS` is off. **RM-4 (a tap opens the chat) is BUILT,
  2026-10-29, dark** (`routes/chat_reminder.py`, `reminders/context.py`,
  `lib/shell/reminderOpen.ts`). **RM-5 (the Calendar UI and the New reminder form) is
  BUILT, 2026-10-30** (`app/calendar/lib/reminders.ts`,
  `components/RemindersPanel.tsx`, `components/ReminderFormModal.tsx`). It is not
  dark. It draws wherever `CALENDAR_REMINDERS` is on, and production has it on.
  The client has no flag of its own (§9). The owner
  moved RM-5 ahead of RE-9b on 2026-10-30 and added the form. RM-5b (the bell glyph
  on Tasks and Projects) is split out and not built. RM-6 to RM-10 are not built. Verified
  against code on 2026-10-25 (`origin/main` `894ddad27`): no `reminders`
  table and no `remind_at` existed then.
  **RM-2b (the reminder bell) is BUILT, 2026-10-30, dark** (`routes/shell/needs.py`
  holds the one `reminders` source). **RE-9 (the reminder push) is SPECIFIED,
  2026-10-30.** RE-9 splits into RE-9a and RE-9b. See §5.6 and §10.1.
  **RE-9a (the push message builder and the "Hide details on the lock
  screen" setting) is BUILT, 2026-10-30, dark.** It sends nothing.
  **RX-2 (a reminder write in chat acts at once, with an Undo and a reminder
  receipt card) and RX-6 (the other doors: the `set-reminder` job, the Tasks
  quick capture and "Remind me" on a task) are BUILT 2026-11-02**, behind
  `CALENDAR_REMINDERS`. A chat that read outside mail keeps the one card
  (`egress.write_must_show_card`).
  **RE-9b (a due reminder sends a real web push) is BUILT 2026-10-31.** It is
  not dark. It sends wherever `WEB_PUSH_ENABLED` and `CALENDAR_REMINDERS`
  are on, and production has both on. Its code is in migration 318 and in
  `reach/push_channel.py`, and its rules are the rulings a to k of §5.6.
  Repair round 1 (2026-10-31) added the rulings i to k to that list.
  Repair round 2 widened ruling k on the same day.
  **OB-8 (the chat asks a phone member to turn on notifications) is
  BUILT, 2026-10-30, dark** behind `PUSH_PROMPT_ORGS` (§10.4). No box
  has the flag on.
  **PUSH-ASK (task 4960) is BUILT, 2026-12-04, dark** behind
  `PUSH_INTERRUPTS_ORGS` (§10.5). An agent question then sends a web push.
  No box has the flag on.
  **CE-4 (the event store) is BUILT, 2026-10-31, dark** behind
  `CALENDAR_EVENTS` (migration 331, `routes/tasks/entries.py`, the
  `entries` key of `GET /projects/my/calendar`). No box has the flag on.
  **CE-5a (Google and Outlook events on the grid, read only) is BUILT,
  2026-11-12, dark** behind `NEXT_PUBLIC_CALENDAR_EVENTS`. The Event kind
  of CE-5 is task 2616. The rest of CE-5 to CE-12 is not built.
  **CE-15 (the chat reads the events) is BUILT, 2026-11-16, dark.** The read
  tool `my_tasks_list_events` is in the `calendar-day` pack (task 3463). It
  reads the `entries` key, so it shows events only where `CALENDAR_EVENTS` is
  on. The planner reads no event, so the pack rules tell the model to check
  each proposed block against the events.

  **The mark of CE-15 is DECIDED by the owner, 2026-11-16 06:36 UTC (task
  3463).** The code sets `EVENTS_MARK_UNTRUSTED = True`: a read that shows an
  event marks the chat. In a marked chat, each egress tool,
  such as `fetch_page`, asks for the member's card, for up to 400 days. The
  twelve `calendar-day` writes leave that chat only where
  `HELD_CARD_WRITES_ORGS` names the org, and that list is empty by default.

  Without the mark, `fetch_page` would run with no card after the chat reads
  a hostile title. The owner did not choose that. None of the twelve writes
  asks for a platform card.

  **RX-3 (a reminder looks and acts like a reminder in My Day) and RX-4
  (the push has buttons) are BUILT, 2026-11-02**, under epic task 1402. They
  are not dark. They draw wherever `CALENDAR_REMINDERS` and the My Day feed
  are on. See §5.6 "Settled 2026-11-02 (RX-3)" and §5.9 "Settled 2026-11-02
  (RX-4)".
  **RX-5 (a due date is a day, and the morning summary push) is BUILT,
  2026-11-02.** The day rule is not dark: it binds wherever the code ships
  (§5.11). The push is dark behind `DUE_PUSH_ORGS` (migration 330,
  `reach/due_push.py`). Repair round 1 (2026-11-02) sent the Tasks date
  picks and `capture_intake` through the day rule. It also added the shell's
  zone save and the plan phase of the reminder tick. Repair round 2
  (2026-11-02) sent a bulk edit, a mail capture and the email date pick through
  the day rule, and gave the digest the one overdue rule. It also made a
  replaced push alert (`renotify`), gave a summary a share of the send phase,
  moved the plan over a long list, and added working days.
- **Board row:** **WS-CAL**. WS-66 for reminders and web push sits under
  it.
- **Asked by:** the owner, 2026-10-15. The Calendar must hold more than
  tasks. Add events, meetings and reminders, and fit them into the app.
- **Reads:** D12, D49, D52, D53, D54, D89, D96, D99, D101, D102, D103.
- **Owns:** the event store, the reminder rules, the Calendar composer, and the booking engine (§13).
- **Does not own:** the task store (`project_management_app.md` §12), the
  cards (`my_day_feed.md`), delivery (`proactive_reach.md`), the shell
  (`navigation_shell.md`), or timeboxing behaviour (WS-21).

## 0. The answer

Add one new table, `calendar_entries`, for time that is not a to-do. It
holds events, meetings and read-only copies of Google and Outlook events.
Tasks stay the one to-do store, and a task block stays on `pm_task_personal`.
The Calendar then reads one list from two sources.

**A reminder has its own private store, `reminders` (D114).** It is a nudge,
not work, so it stays out of the task store. "Make it a task" promotes one
when it is work. Every reminder reaches the member only as a My Day card with
a reach class, so Reach (D103) stays the one way out. A reminder stays open
until the member closes it, and a tap on it opens the chat (§5).

The new table amends D54.5, and a meeting with colleagues amends D54.4. Both
are the owner's call in CE-0. CE-1 (lead time) and CE-3 (the composer) need
no decision change and can start now. WS-66 (§10.1) replaces CE-2 and CE-7a.

## 1. What exists today (measured 2026-10-15)

| Part | State | Where |
|---|---|---|
| A task block | One block per task per member, with `flexible` and `is_hard_date` | `pm_task_personal`, migration `187_projects_personal_timeboxing.sql`. The key is `(task_id, member_email)` |
| The read | `GET /projects/my/calendar?start&end` | `routes/projects/personal.py`, `my_calendar` |
| The grid | Day, Week and Month. Drag and resize a block | `src/app/calendar/CalendarView.tsx`, `components/TimeGrid.tsx`, `components/MonthGrid.tsx` |
| A tap on an empty slot | Opens `ScheduleSheet`, the Gap Filler. It picks a task that exists | `components/ScheduleSheet.tsx` |
| A new entry from the grid | None. No drag to draw, no free-form entry | — |
| A meeting | A pinned task block (`flexible = false`) | — |
| External sync | Not built. `/calendar/accounts` returns `[]`. `/calendar/sync` returns 501 | `routes/tasks/calendar.py` |
| Reminders | Four feed cards: `block_soon` at a fixed 30 minutes, `block_overlap`, `day_overbooked`, `no_plan_yet`. `block_soon` has reach class `interrupt`, the others `brief` | `routes/shell/feed.py` (`SOON`), `gateway/reach/classes.py` (`REACH_CLASS`) |
| "Remind me to…" | Becomes a plain task. The capture job removes the words | `routes/shell/intent.py`, job `capture` |
| WhatsApp | WAC-4b (branch `wa-calendar-blocks`): `create_personal_task` takes `block_start` and `block_end`, and `set_my_overlay` is a WhatsApp act | `acb_skills/whatsapp_acts.py`, `ALLOWED_ACTS` |
| Notes meetings | The `meeting` table holds a time that a member types | `infra/postgres/95_note_taker.sql`, `note_taker_app.md` §7.1 |

`calendar_focus_os.md` §5 sketches `gtd_time_blocks` with a nullable item and
the kinds `task`, `batch`, `break`, `ritual` and `external`. That table does
not exist. The table of §3.3 is that sketch with a name that is not `gtd_`.
It is the same design, so it is not a second seam.

## 2. Three things, and how they differ

| Thing | What it is | Has a to-do | Store |
|---|---|---|---|
| **Task block** | Time that a member gives to a task | Yes. Check it off | `pm_task_personal` (exists) |
| **Event** | A time with no to-do: a meeting, a call, a visit, a holiday, an all-day entry | No | `calendar_entries` (new) |
| **Reminder** | A moment when the member wants to hear about something | No. It may point at a task | `reminders` (new, D114) |

**An event** may have attendees, a location, a call link and a repeat rule.
It may link to a task, a CRM deal, a CRM contact or a Notes meeting. A link
does not make it a task. A member does not complete an event. The event
ends.

**A reminder** has three forms:

1. **On an object.** "Remind me about this on Friday at 9." It is a
   `reminders` row that points at one object. The object is a task, an
   email thread, a contact, a WhatsApp chat or a project.
2. **On an event, as a lead time.** "Tell me 10 minutes before." It is
   `lead_minutes` on my attendee row of the event. A lead time is not a
   `reminders` row, because it moves with the event.
3. **Standalone.** "Remind me at 5 to call Ravi." It is a `reminders` row
   with no link.

⚠️ **D114 changed forms 1 and 3 on 2026-10-25, before either was built.**
They were `pm_task_personal.remind_at` and a private task. The owner chose an
own store, because a reminder is not work.

## 3. Where the data lives

### 3.1 The options

| Option | Shape | Decision it touches | For | Against |
|---|---|---|---|---|
| **A. Everything stays a task** | An event is a pinned private task | None | No migration | A meeting shows in Tasks and Projects, counts in reports, and can be "done". A sync writes hundreds of task rows. A task has no attendee or RSVP |
| **B. A separate event store** | An `events` table and an `external_events` table, each with its own read | D54.5 | Clean events | Two new stores, two reads, two conflict checks. The Calendar merges three sources |
| **C. One entry table of kinds (recommended)** | `calendar_entries` with `kind` `event` or `external`. A task block stays on the overlay | D54.5 | One shape for every non-task time. One conflict check. Room for the WS-21 kinds later | One new store. The read joins two sources |

### 3.2 The recommendation

**Take C.** D54.5 says the Calendar has no store of its own and is a third
lens on the same rows. That stays true for tasks. C adds rows that are not
tasks, and no task lens reads them. The owner must amend D54.5
to allow it. This spec does not assume the amendment.

**A task block does not move in this spec.** A later decision may move the
block into `calendar_entries` as kind `task`, for several blocks per task.
The nullable `task_id` keeps that door open. That move is expand and
contract (R6) and is out of scope here.

### 3.3 The table sketch

`calendar_entries`. Tenant-scoped, FORCE ROW LEVEL SECURITY at the
`get_db()` seam (R5). Every column is nullable or has a default (R6), except
`owner_email` and `title`. The one writer always fills those two, as for
`reminders`. Migration 331 (CE-4) builds it.

| Column | Meaning |
|---|---|
| `id`, `organization_id` | The row and the tenant. `organization_id` defaults to `app.tenant_id` |
| `owner_email` | The member who owns the entry, lower case. For `external`, the member whose account it came from |
| `kind` | `event` or `external`. A CHECK holds the list |
| `title`, `notes`, `location` | Text. A title has 1 to 200 characters |
| `starts_at`, `ends_at` | TIMESTAMPTZ. NULL for an all-day entry |
| `start_date`, `end_date` | DATE, for an all-day entry only. A date never moves with a time zone. ⚠️ **`end_date` is EXCLUSIVE.** A one-day entry on 8 March has `start_date` 2026-03-08 and `end_date` 2026-03-09. Google and Outlook send an all-day end that way, so CE-10 copies it with no change |
| `tz` | The IANA zone of the entry. A repeat rule expands in this zone |
| `recurrence` | An RFC 5545 RRULE, or NULL |
| `series_id`, `original_start` | One changed or cancelled instance of a series. `series_id` names the Metorite master |
| `original_start_date` | The all-day instance that a changed instance replaces. `original_start` is an instant, so it cannot name it |
| `external_series_id` | The master at the provider: Google `recurringEventId`, Outlook `seriesMasterId` |
| `status` | `confirmed`, `tentative` or `cancelled`. Google `status=cancelled` and a Graph `@removed` set `cancelled` |
| `busy` | Default true. False for a holiday, or for an entry that blocks no time. Google `transparency=transparent` and Graph `showAs=free` set false |
| `conference_url` | The join link of a call |
| `task_id`, `crm_deal_id`, `crm_contact_id`, `meeting_id` | Links. All nullable, with no foreign key yet. A later release adds the keys (expand, then contract) |
| `source` | `metorite`, `google` or `outlook` |
| `connection_id`, `external_id`, `etag`, `external_url` | The account, the provider id, the version and the provider link of an entry. `connection_id` names the `integration_connections` row |
| `push_to_provider` | `google`, `outlook` or NULL. The provider that CE-11 writes this event to. NULL means the switch is off |
| `provider_sync_state`, `provider_sync_error` | `pending`, `sent` or `failed`, and the last error (500 characters at most, no token). NULL means that the member wants no write-out. A failed write keeps the row, so the event is never lost |
| `created_at`, `updated_at` | Times |

The CHECKs of migration 331:

- Exactly one time pair: a timed pair with `ends_at >= starts_at`, or an
  all-day pair with `end_date > start_date`.
- An `external` entry has source `google` or `outlook`, a `connection_id`
  and an `external_id`. An `event` has source `metorite`.
- ⚠️ **An event made in Metorite may carry `connection_id` and
  `external_id`.** CE-11 writes the provider id into the SAME row (§8.2).
- `connection_id` and `external_id` are both set or both NULL.
- A write-out state needs `push_to_provider`. `sent` needs an
  `external_id`. An `external` entry has no write-out state.

**The unique key of a provider event.** `calendar_entries_external_uq` is
UNIQUE on `(organization_id, connection_id, external_id)` where both are
set. It covers EVERY source and every kind. So a sync that runs again adds
no row, and a written-out SINGLE event gets no `external` twin. ⚠️ The key
does not cover a written-out SERIES. With `singleEvents=true` the provider
sends each instance of the master with its own id, so CE-10 must skip such
an instance (§8.1 item 5).

**The keys hold the org.** `calendar_entries_connection_fk` is
`(organization_id, connection_id)` to `integration_connections
(organization_id, id)`, with NO ACTION. The attendee key is
`(organization_id, entry_id)` to `calendar_entries (organization_id, id)`,
with ON DELETE CASCADE. So a row of one org never names a row of another
org, and a delete of an org never fails on a row of another org. A partial
index on `(organization_id, connection_id)` serves the check of a
connection delete.

**The sync cursor has no column here.** It lives on the connection row, in
`integration_connections.provider_meta`.

`calendar_entry_attendees`. One row for each person on an entry. A UNIQUE
index on `(entry_id, COALESCE(member_email, email))` keeps one row for each
person.

| Column | Meaning |
|---|---|
| `id`, `entry_id`, `organization_id` | The row, the entry and the tenant. A delete of the entry deletes its rows |
| `member_email` | Set when the person is a member of this organization, lower case. NULL for a guest |
| `email`, `display_name` | The guest's address and name |
| `role` | `organizer` or `attendee`. The owner has an `organizer` row |
| `rsvp` | `needs_action`, `accepted`, `tentative` or `declined`. The default is `needs_action` |
| `lead_minutes` | This member's own lead time, 0 or more. NULL reads the member default |
| `created_at` | Time |

A CHECK needs `member_email` or `email`. ⚠️ Only `member_email` gives a
member the entry. A guest row with a member's address gives nobody the
entry.

The lead time is on the attendee row for the reason that migration 187 put
the block on the overlay. Two people at one meeting want two lead times.

### 3.4 The read

`GET /projects/my/calendar` stays the one read. With `CALENDAR_EVENTS` on and
`feature:tasks`, it adds an `entries` key. The key holds the entries in the
window that I own or attend, each with `kind`. The entries never go into
`rows`, because the client maps each row to a task, and the chat pages
`rows`. With the flag off, the read runs no entry query, and the body has no
`entries` key. It is the body of today. The client draws by `kind`. No lens
other than the Calendar reads `calendar_entries` by SQL.

The chat reads the same `entries` key through this one read. Its tool (CE-15,
§6.7) adds no query.

The read returns a cancelled entry with its `status`, and CE-8 hides it.
It compares an all-day entry by date, on the UTC window with one day of
slack on each side, as `projects/calendar.py` does. The client places it.

⚠️ The read needs `feature:projects`, from its router. The Calendar pane
needs `feature:tasks` (D138 Q10). A member who holds `feature:tasks` and not
`feature:projects` cannot reach the read at all. That gap is older than
CE-4, and CE-4 does not widen the router gate.

## 4. Meetings with invitees

### 4.1 Colleagues

D54.4 sets the Calendar scope to personal. A meeting with colleagues puts
one entry on several calendars, so the owner must decide this (CE-0, Q2).

**The proposed rule, after D12's private level:** the owner and each
attendee with a `member_email` see the entry. Nobody else sees it. There is
no free and busy view of a colleague, and no team calendar. Those stay out
of scope until the owner takes the team decision that D54.4 names.

A colleague whom the owner adds gets an `event_invite` card in My Day.
**Accept**, **Maybe** and **Decline** act in place (D101) and write my
`rsvp`. After I decline, the grid mutes the entry until I hide it.

### 4.2 Guests outside the organization

Metorite sends no mail to a guest itself (CLAUDE.md §3a rule 3, and Reach
sends only to the member, D103). A guest gets an invite only through the
member's own Google or Outlook calendar, after CE-11. The provider sends the
invite, from the member's own account.

Before CE-11, a guest is a name and an address on the entry, and Metorite
sends nothing. The composer says so, and offers "Connect Google Calendar".
After CE-11, the provider reports each guest's RSVP, and the sync of CE-10
writes it to the attendee row.

### 4.3 Notes meetings and the meeting bot

`note_taker_app.md` §7.1 lists four needs from the Calendar. This spec meets
each one:

| Need of the Note Taker | Answer here |
|---|---|
| Upcoming events with attendees and join links | `calendar_entries` with `conference_url` and attendee rows |
| A stable event id to a `meeting` link | `calendar_entries.meeting_id` |
| A change or a cancel | `status` and the sync of CE-10 |
| A "has a video link" signal | `conference_url IS NOT NULL` |

The event sheet offers **Prepare notes**, which makes or opens the linked
`meeting` row. It offers **Send notetaker** for a call link, through the
on-demand join that exists. Auto-join stays deferred and needs consent
(Note Taker D10). This spec does not change that.

## 5. Reminders (D114, decided 2026-10-25)

**Board: WS-66.** This section owns the reminder store, its states, the
loop that fires and checks back, the smart reschedule, the open-in-chat flow
and the reminder tools. It does not own the push transport
(`chat_run_continuity.md` §S7), the cards (`my_day_feed.md`) or delivery
(`proactive_reach.md`). §5.10 says what each of those docs gains.

### 5.0 The research record (2026-10-25)

The owner asked for product research first. These findings set the design.

| Finding | Source products | What we take |
|---|---|---|
| **No assistant checks back and reschedules.** ChatGPT Tasks, Gemini, Siri and Google Tasks fire once and forget | ChatGPT Tasks, Gemini Scheduled Actions, Apple Reminders | The loop of §5.4 is the gap in the market |
| **Nag apps repeat on a fixed timer**, from every minute to every hour, and never reschedule with judgement | Due, TickTick, Alexa follow-up reminders, Medisafe | Reschedule, do not repeat. Stop after a known limit |
| **Volume kills response.** Acceptance fell about 30% with each extra reminder in one clinical encounter | BMC Med Inform, PMC5387195 | One check-back a day. Batch the rest into the brief |
| **Give up openly.** Due stops after 5 repeats. Alexa never stops. Duolingo's give-up message reads as a guilt trip | Due, Alexa, Duolingo | A neutral "I stopped checking" with three exits |
| **A reminder in a task store loses its shape.** Google moved Assistant reminders into Google Tasks and lost the time of day and the location triggers | Google Tasks | An own store (D114.1) |
| **When, deadline and reminder are three fields.** Apps that blur them confuse users | Things 3, Planify | A reminder is not a due date and not a block |
| **A reminder stored in a chat thread breaks with the thread**, and a regenerated reply duplicates it | ChatGPT Tasks | The row lives in `reminders`. The chat only points at it |
| **Time zones break reminders.** Slack keeps the old zone after travel. Teams ignores working hours | Slack, Microsoft Teams | Store UTC and the zone. Fire in the member's current zone. Respect quiet hours |
| **Conditional follow-ups that cancel themselves** exist only for email | Superhuman, Boomerang | RM-7, across email, WhatsApp, the CRM and tasks |
| **Fake confirmation.** Early Gemini said "done" and saved nothing | Gemini | The reply quotes the saved row: its time and its zone |

### 5.1 What a reminder is

A reminder is a private nudge to one member. It has a time, one line of
text, a kind, and an optional link to one object. It holds no work of its
own.

- **Kind `action`.** "Get a haircut", "call the bank". It needs the member to
  confirm. The model picks the kind from the verb. The member can change it.
- **Kind `notice`.** "The office closes early today", "Priya's birthday". It
  closes when the member opens it.
- **The link.** `subject_kind` is `task`, `email_thread`, `crm_contact`,
  `wa_chat` or `project`, with `subject_id`. A link is a pointer. It copies
  nothing from the object, and the object's own visibility still binds when
  the chat reads it.
- **Private.** Only the member who owns it reads or writes it. A colleague
  on a linked task never sees it. An admin does not see it either.

### 5.2 The tables

Take the migration number at build time and check it again at merge (R1).
Both tables are tenant-scoped under FORCE ROW LEVEL SECURITY at the
`get_db()` seam, and `organization_id` defaults to `app.tenant_id` (R5).
As built (migration 307), five columns are NOT NULL with no default:
`member_email`, `title` and `fire_at` of `reminders`, and `reminder_id` and
`event` of `reminder_events`. R6 binds a column added to a live table, and
no running code wrote these new tables, so this is safe. Migrations 290 and
296 use the same shape.

`reminders`

| Column | Meaning |
|---|---|
| `id`, `organization_id`, `member_email` | The row, the tenant and the owner |
| `title`, `notes` | The text. `title` is at most 200 characters |
| `kind` | `action` or `notice`. Default `action` |
| `subject_kind`, `subject_id` | The optional link of §5.1 |
| `fire_at` | TIMESTAMPTZ. The next time the reminder fires |
| `tz` | The IANA zone that the member was in when the time was set |
| `state` | §5.3. A CHECK holds the list. Default `scheduled` |
| `next_check_at` | TIMESTAMPTZ. When the loop next looks at a `due` row |
| `first_fired_at` | The first fire. The 72-hour limit counts from it |
| `cycles`, `snoozes` | Counts. A reschedule that Metorite makes adds to `cycles`. A snooze that the member asks for adds to `snoozes` |
| `estimate_minutes` | The model's guess of how long the act takes. It sizes the grace of §5.4 |
| `important` | Default false. True gives the tighter ladder of §5.4 |
| `resolution` | `done`, `dropped`, `evidence`, `promoted` or `gave_up` |
| `resolved_at`, `promoted_task_id` | The end, and the task that a promotion made |
| `source` | `chat`, `app`, `whatsapp` or `api` |
| `source_session_id` | The chat session that made it, for the open-in-chat flow. The reminder does not depend on it |
| `created_at`, `updated_at` | Times |

`reminder_events` is the ledger. One row for each change and each delivery.

| Column | Meaning |
|---|---|
| `id`, `organization_id`, `reminder_id` | The row, the tenant, the reminder |
| `at` | TIMESTAMPTZ, default `now()` |
| `event` | 16 values: `created`, `fired`, `check_back`, `briefed`, `rescheduled`, `snoozed`, `opened`, `done`, `dropped`, `promoted`, `gave_up`, `evidence`, `delivered`, `failed`, `edited` and `reopened` |
| `channel` | `feed`, `push`, `chat` or `whatsapp`, for a delivery |
| `detail` | JSONB. For example the old and the new `fire_at`, or `from_state` |

- **`edited`** (added in review, 2026-10-25). A PATCH of any field except
  `fire_at` writes one `edited` row. Its `detail` names the changed fields,
  never their values. A PATCH of `fire_at` writes `rescheduled`. A field
  sent with its stored value is not a change, so a PATCH with no real change
  writes nothing.
- **`reopened`** (added in review, 2026-10-25). It records the Undo of
  §5.3.

Index `reminders (organization_id, state, fire_at)` and
`reminders (organization_id, state, next_check_at)` for the loop, and
`reminders (organization_id, member_email, state)` for the lists. As built,
a fourth index `reminder_events (reminder_id, at)` serves the ledger read and
the cascade.

### 5.3 The states

```
scheduled ──fire──▶ due ──answer──▶ done | dropped
    ▲                │
    │                ├─check back (once)─▶ due (next_check_at = the brief)
    └──reschedule────┤
                     └─limit reached───▶ unconfirmed ──answer──▶ done | dropped | scheduled
```

A promote is an answer. It ends in state `done` with `resolution` set to
`promoted`. So the state CHECK holds six values: `scheduled`, `due`,
`unconfirmed`, `done`, `dropped` and `cancelled`.

| State | Meaning | Open? |
|---|---|---|
| `scheduled` | Waits for `fire_at` | Yes |
| `due` | Fired, and waits for the member | Yes |
| `unconfirmed` | Metorite stopped chasing it. It shows in the Unconfirmed list | Yes |
| `done`, `dropped` | The member closed it, or evidence did. `resolution` says which: `done`, `evidence` or `promoted` for state `done`, and `dropped` for state `dropped` | No |
| `cancelled` | The condition of a conditional reminder cleared (RM-7) | No |

A `notice` reminder goes from `due` to `done` when the member opens it. Every
change writes one `reminder_events` row in the same transaction.

**Undo of an answer (reopen).** A reminder in state `done` with resolution
`done`, or in state `dropped`, can reopen. It goes back to the state that it
had before the answer, which the `done` or `dropped` ledger row records as
`from_state`. A reopen writes `reopened`. A promote cannot reopen, because it
made a task.

### 5.4 The loop: fire, check back, reschedule, give up

**The worker.** Copy `routes/email/automation/send_later.py`. It has a
60-second tick and the one tenant-discovery read for the orgs. Then it opens
`tenant_session(org)` for each org and claims with `FOR UPDATE SKIP LOCKED`.
Do not copy the
workflows scheduler, which is still on the unbound `get_db()`. The loop
claims two sets of rows:

- `state = 'scheduled' AND fire_at <= now()`: fire.
- `state = 'due' AND next_check_at <= now()`: the next step of the ladder.

**The ladder for an `action` reminder.**

| Step | When | What the member gets | Reach class |
|---|---|---|---|
| 1. Fire | `fire_at`, the time the member asked for | The card `reminder_due`: "Get a haircut · 15:00" | `urgent` (D114.3) |
| 2. Check back | `fire_at` plus the grace | The card turns to `reminder_check`: "Did you get the haircut?" | `interrupt` |
| 3. The brief | The next `day_start_hour` | One line in the morning brief, under "Still open from yesterday" | `brief` |
| 4. Reschedule | Right after the brief, when the member did not answer | Metorite picks a slot (§5.5), sets `fire_at`, adds 1 to `cycles`, and says so in the brief line: "Moved to Sat 10:00" | — |
| 5. Give up | `cycles` reaches 2, or 72 hours pass after `first_fired_at` | State `unconfirmed`. One brief line: "I stopped checking on 'haircut'. Make it a task, pick a time, or drop it?" Then nothing more | `brief` |

**The defaults.**

| Parameter | Default | Why |
|---|---|---|
| Grace before the check-back | `estimate_minutes` plus 30 minutes, kept between 30 minutes and 3 hours. 60 minutes when there is no estimate | A check-back before the act can end reads as nagging. Habitify checks at +30 minutes, Medisafe at +1 hour |
| Check-backs in one day | 1 for each reminder. No second ping that day | The clinical data on volume |
| Quiet hours | Outside `day_start_hour` to `day_end_hour`, in the member's `user_settings.timezone`. This is the Reach rule (`reach.plan.in_quiet_hours`). Reach and the loop read the same function (decision of 2026-10-25) | Steps 2 to 5 never land there. A step that would land there waits for the next `day_start_hour` |
| Weekends | No weekend rule in RM-2. The work and personal rule moves to RM-2c (decision of 2026-10-25) | Work and personal time |
| The member's snoozes | They do not count toward the limit. After 3 snoozes, the chat offers "Make it a task, or drop it?" once | The member is engaged, but the item keeps moving |
| `important` | Check back after 15 minutes, then every hour, at most 4 times, inside the cap | For the few items that need it |
| Escalating to another person | Off. Not in WS-66 | It reaches a real person (CLAUDE.md §3a rule 3) |

A `notice` reminder has step 1 only.

**The member's answer, at any step.** Done ends the reminder. Drop ends it.
"Not yet" with no time reschedules it with §5.5 and says the new time.

"Later" or a named time snoozes it to that time. It adds 1 to `snoozes`.
"Make it a task" makes a private task in the member's personal project. It
sets `promoted_task_id`, and ends the reminder in state `done` with
`resolution` `promoted`.

**Who counts what.** Every move that the member asks for adds 1 to
`snoozes`: a snooze, a named time and "Not yet". Only a move that Metorite
makes with no answer adds 1 to `cycles`. The give-up limit reads `cycles`.

**Every member move restarts the 72-hour window** (decision of
2026-10-26). A snooze, a named time, "Not yet" and a PATCH of `fire_at`
each clear `first_fired_at`, so the limit counts from the next fire. A move
out of `unconfirmed` also sets `cycles` to 0. A move that Metorite makes
keeps both. The ledger row of the move records the old `first_fired_at`.

**Two rules for RM-2, decided in the RM-1 review (2026-10-25).**

- **A member move out of `unconfirmed` is a fresh start.** It sets `cycles`
  to 0 and clears `first_fired_at`, because the member is engaged again.
  Otherwise the give-up limit trips again at once.
- **The loop skips a member who is not active in the org.** A removed member
  who is not purged keeps their rows, but no step fires and no push goes.

**As built (RM-2, 2026-10-25).** The worker is `gateway/reminders/loop.py`.
`gateway/main.py` starts it beside the send-later job, and it starts no task
while `CALENDAR_REMINDERS` is off.

- **One transaction for each step.** The loop claims one row by its id and
  its due predicate, with `FOR UPDATE SKIP LOCKED`. In the same transaction
  it moves the row and writes the ledger row. So two workers never fire one
  row twice.
- **Step 1** sets `first_fired_at` on the first fire only. The fire time is
  the tick, so a late tick does not move the check-back into the past.
- **Step 2.** The check time is the fire plus the grace. A check time in
  quiet hours moves to the next `day_start_hour`. A step that comes due in
  quiet hours writes nothing and waits.
- **Steps 3 and 4 are one transaction.** At the next `day_start_hour` after
  the check-back, the loop writes `briefed`. Then it calls `next_slot`, sets
  the new `fire_at`, adds 1 to `cycles`, and writes `rescheduled` with
  `{"by": "metorite"}`. The brief line says the new time, so the two rows
  belong together.
- **Step 5.** At the brief, a reminder that Metorite moved twice gives up. At
  any step of the ladder, a reminder that first fired 72 hours ago or more
  gives up. The `gave_up` row names the reason, `cycles` or `72h`. A member
  move clears `first_fired_at`, so the 72 hours start again at the next fire.
- **`important`.** The loop checks back after 15 minutes, then every hour, 4
  times in all. The brief comes after the fourth check-back.
- **The member check** is `my_day_loop.departed`, read once for each member
  in a tick. A failed read skips the member for that tick only.
- **The member's day** is `tasks.settings.member_settings`, the read of
  `GET /tasks/settings` with an address in any case, through
  `state.settings_day`, the rule of the feed. The loop has the lower-case
  address of the row, and the settings row has the spelling of the session.

**Words.** The check-back names the thing and gives every exit in one line.
Each try uses different words. No guilt, and no "you missed".

### 5.5 The smart slot

`reminders/slot.py` holds one function, `next_slot(member, reminder, now)`.
It is code, with no model call, so a test can hold it. It picks, in order:

1. A time that the member named.
2. The same time of day on the next suitable day.
3. The next free gap in the member's calendar that is long enough for
   `estimate_minutes`. The read holds task blocks today, and busy events
   after CE-4.

It never returns a time in quiet hours. The chat may propose another slot,
and the member's answer wins.

**Moved to RM-2c (decision of 2026-10-25).** The rules for work, personal
time, weekends and pinned blocks wait for RM-2c. RM-2 treats every reminder
the same.

The RM-2c rules are these. For a reminder linked to work, the slot keeps
inside working hours and skips the weekend. For a personal reminder, it
prefers time outside working hours. An errand never lands inside a block that
the member pinned.

**As built (RM-2, 2026-10-25).** `gateway/reminders/slot.py` is pure. The
caller gives the member's day, the busy blocks and `now`.

- **The order.** A named time wins when it is after now, outside quiet hours
  and outside every busy block. Then the time of day of `fire_at` on the
  first later day that is free at that time, up to 14 days. Then the first
  free gap of the member's day hours that is long enough for
  `estimate_minutes`, or for 15 minutes with no estimate. The gaps come from
  `tasks.calendar._free_intervals`, the rule of the planner.
- **Never now.** A gap that opens at now, such as a day start, gives the
  next quarter of an hour.
- **The last resort.** With no gap in 14 days, the slot is the next day
  start after them, moved past each busy block that covers it.
- **One zone.** The slot reads the member's current zone in
  `user_settings.timezone`, for the time of day and for quiet hours.
- **The busy blocks** are the member's task blocks, from
  `planning.LENS_SOURCE.busy_window`, the read of a window of the planner. It
  covers the days after now and the days after the reminder's own time. CE-4
  adds busy events. `my_calendar` is a route with a session, so the loop
  cannot call it.
- **`/reschedule` takes `"smart"`** as its `fire_at` (RM-2). It is a member
  move, so it adds 1 to `snoozes`, and its `rescheduled` row holds
  `{"slot": "smart", "by": "member"}`. A snooze and a PATCH still refuse
  `smart` with a 422.

### 5.6 Delivery

A reminder sends nothing itself (D103.1). The loop changes the row, and the
row makes a card. Reach plans the card like any other.

| Card kind | When | Reach class | Actions in place (D101) |
|---|---|---|---|
| `reminder_due` | Step 1 | `urgent`, outside the daily cap, at most 10 each day, may break quiet hours (D114.3) | Done · Later · Open |
| `reminder_check` | Step 2 | `interrupt`, inside the cap, never in quiet hours. An overflow goes to the brief | Done · Not yet · Drop · Open |
| `reminder_unconfirmed` | Step 5 | `brief` | Make it a task · Pick a time · Drop |

The Reach class column is the target of RE-9. In RM-2 each of the three
kinds had the class `none` in `reach/classes.py` (decision B1 of
2026-10-25). **Since RE-9b (2026-10-31) the three kinds are `urgent`,
`interrupt` and `brief`**, and they reach the member by web push only
(`reach/push_channel.py`). The Reach loop still sends only on WhatsApp, to
members on its allowlist, and D114.7 keeps reminders off WhatsApp. The
D114.3 exception is the own cap of `reminder_due` on web push.

**A class does not keep a card out of the WhatsApp brief** (review of
RM-2, 2026-10-26). The class gates an interrupt only, and the brief takes
every open card of Now and Needs you. So `reach/classes.NOT_ON_WHATSAPP`
holds the three kinds, and `reach/plan.on_whatsapp` keeps them out of each
WhatsApp brief, its template parameters, each interrupt and the preview.
The brief in the chat still shows them, because D114.7 allows the chat.
RM-9 lifts the rule.

- **The bell does not show reminders yet** (decision B2 of 2026-10-25). That
  is ticket RM-2b. The bell reads `/api/shell/needs`, so RM-2b needs a needs
  provider and a `KIND_ORDER` row for each kind. The paragraph "Settled
  2026-10-30 (RM-2b)" below holds the decisions.
- **The feed in RM-2.** Steps 1, 2 and 5 each give their card. Steps 3 and 4
  write their ledger rows, and the feed keeps the card until step 4 moves the
  row (decision B4 of 2026-10-25). The words of a Reach brief line belong to
  RE-9.
- **Web push.** Reach sends the card through RE-9 on the S7 transport. The
  payload holds the title and the time (D114.4), unless the member turned on
  "Hide details on the lock screen". Then it reads "Metorite: a reminder".
  The `url` is `/chat?reminder=<id>`. The paragraph "Settled 2026-10-30
  (RE-9)" below holds the decisions.
- **On the minute.** A reminder must go at its minute, not at the next
  member pass. RE-9 owns the test that accepts a push within 90 seconds of
  `fire_at`. If Reach is slower, RE-9 adds the `not_before` of the old ask to
  WS-59. `proactive_reach.md` owns how.
- **Closed before it goes.** Reach reads the row again at send time. A
  reminder that is done, dropped or moved sends nothing.

**Settled 2026-10-30 (RM-2b).** The supervisor settled these five points
after two spec audits. The one bell is the shell bell: `ShellBell.tsx` reads
`/api/shell/needs`. `NotificationBell.tsx` in Projects stays as it is.

1. **One source, one seam (option A).** `reminders` becomes ONE ungated needs
   provider in `routes/shell/needs.py`, with its feed `signals` thunk. It
   registers before `approvals`, so approvals still runs last. The feed-only
   registration at `routes/shell/feed.py:1218-1219` goes. A second source id
   is a second seam, and D87 to D89 ban it. The registry rules are at
   `needs.py:970-978`: a needs provider may not be gated, and it registers
   before every feed-only one. The feed runs the needs providers first, with
   no gate (`feed.py:1739-1740`).
2. **The flag off.** With `CALENDAR_REMINDERS` off, the provider raises
   `SourceAbsent`. Then `sources.reminders` reads `absent`. The pinned
   needs-source set in `test_shell_feed.py` gains the `reminders` key. The pins
   are the registry list (`:350-353`), the needs subset (`:360-363`) and the
   sources (`:394`). The MD-3b golden fixture gains that key too. The RM-2b
   PR updates both.
3. **The flags.** The bell row AND the My Day card need `CALENDAR_REMINDERS`
   only. `MY_DAY_PROVIDERS` no longer gates reminders. A `reminders` entry
   that stays in `MY_DAY_PROVIDERS` does no harm.
4. **The order.** The three kinds go at the END of `needs.KIND_ORDER`
   (`needs.py:204-205`). They sit below every existing needs kind and above
   every feed-only kind, in the order `reminder_due`, `reminder_check`,
   `reminder_unconfirmed`. Their `feed_rank.BASE` ranks rise to sit just below
   the lowest needs kind, so the rule of `test_feed_rank.py:62` holds
   unchanged. No whole number sits between `needs_reply` (44) and
   `agent_asks` (43). So the PR shifts the five needs bases up by k = 3.
   `overdue`, `approval`, `due_today`, `notification` and `needs_reply`
   become 63, 59, 55, 51 and 47 (`feed_rank.py:60-64`). `reminder_due`,
   `reminder_check` and `reminder_unconfirmed` become 46, 45 and 44, above
   `agent_asks` (43). The PR updates `test_feed_rank.py`: the `BASE` literal
   (`:41-58`), the score sum (`:148`) and the seed expectations (`:312-319`).
   The fence line: the three reminder bases sit between `agent_asks` and the
   lowest shifted needs base.
   `NEWEST_FIRST` (`needs.py:210`) needs a key for each kind, because
   `needs.py:1062` reads it. The three keys are `False`: the oldest reminder
   shows first, like `overdue`.
   The three reminder kinds share one signal id in
   `test_feed_fold_fingerprint.py`. Their pairs leave `FEED_ONLY_PAIRS`
   (`:185`), because the folded kind is now in `KIND_ORDER`. They land in
   `test_only_these_folds_carry_a_needs_kind` (`:206`). The PR adds the three
   pairs to that set. The comment says that a real reminder row yields one
   kind and never folds. The check `len(FEED_ONLY_PAIRS) > 40` (`:198`) still holds.
   The count goes from 53 to 50.
5. **The row is a link only.** The `href` is `reminder_href(id)`
   (`feed.py:1161`), which gives `/chat?do=new-chat&reminder=<id>`. The gate
   is `feature:projects`. The client gets the app `calendar` in `NeedsApp`,
   `NEEDS_APP_HREF.calendar = "/calendar"` and the three kinds in `NeedsKind`
   and `KIND_ORDER` (`src/lib/shell/needs.ts:26-27, 85, 174`). Done, Later
   and Open acts on the bell row wait (D101). RM-2b shows NO Calendar count in
   the sidebar. The server keys `sources` and `totals` by the source id
   `reminders`, and the client reads them by `NeedsApp`. The bell rows still
   show, because they filter on `item.app`. A Calendar count waits for a later
   ticket.
   **Changed 2026-11-03 (owner).** The Calendar row of the sidebar counts the
   reminders that need the member: `reminder_due`, `reminder_check` and
   `reminder_unconfirmed`. The client maps the source `reminders` to the app
   `calendar` through `NEEDS_SOURCE_APP`, and that map closes the key gap. A
   `scheduled` reminder is not a needs row, so it has no count until it
   fires. Fence: `src/lib/shell/needs.test.ts`.
6. **The code moves.** `_reminder_signal`, `reminder_href` and
   `REMINDER_KINDS` move from `feed.py` into `needs.py`, because `feed.py`
   imports `needs.py`. `feed.py` does not re-export them. The PR updates the
   importers: `test_reminder_loop.py` (`:236-240`, and the calls to
   `feed._reminders` at `:527, :707, :749`), `test_feed_fold_fingerprint.py`
   (`:144, :150`) and `test_reach_loop.py` (`:1162, :1263`). The check at
   `test_reminder_loop.py:236-240` now asserts `needs` True and `gated` False.
7. **Member-visible changes (intended).**
   - My Day reminder cards rank above the MD-3 feed-only cards.
   - A feed "drop" from `decide` on a reminder card moves it to Later,
     because `feed_decide.is_needs_card` reads `KIND_ORDER`
     (`feed_decide.py:122, 201-204`). It does not delete or resolve the
     reminder. The resolve of the reminder is the way to close it.
   - The bell poll runs one more provider.
   - `sources` in the needs answer gains `reminders`.

**Settled 2026-10-30 (RE-9).** The supervisor settled these six points. The
sender is `push.sender.send_to_member` (`push/sender.py:189`) with
`PushMessage` (`push/sender.py:73`). No code outside `push/` calls it today,
except `POST /push/test`. WS-51 S7 (H-289) reuses the same send step later.

1. **The gate.** The push channel runs when `WEB_PUSH_ENABLED` and
   `CALENDAR_REMINDERS` are on. It does NOT need `REACH_ENABLED`,
   `REACH_ORGS` or `REACH_MEMBERS` (`reach/flags.py`). Those flags gate
   WhatsApp only, and D115 keeps WhatsApp off. This is how the approval of
   both push flags for every org (D114.8) takes effect. D-RE-1 still holds:
   the reminder reaches the member as a card kind with a reach class, built
   in `gateway/reach/`.
2. **The trigger and the send.**
   - **One transaction.** `_fire`, `_check_back` and `_give_up` in
     `reminders/loop.py` (`:240, :271, :259`) each call ONE function in
     `gateway/reach/`, for example `reach.push_channel.plan_reminder_push(db,
     ...)`. It takes the own session `db` of the reminder loop. It writes the
     `reach_outbox` row on that session, through a new SQL helper in
     `reach/outbox.py` that takes a session. `outbox.plan` opens its own
     `tenant_session`, and the loop does NOT use it. RE-9b adds no new
     `tenant_session` or `get_db` site (R5). The function picks the card kind
     and the class, and it plans one row with the channel `web_push`.
   - **The dedupe key.** The key is `reminder:<reminder id>:<reminder_events
     id>`. The event row is the ledger row that the step wrote: `fired`,
     `check_back` or `gave_up`. So each step of each cycle gets its own key.
     The ledger helper `routes/projects/reminders.py:405` returns nothing
     today, and RE-9b makes it return the id of the row.
   - **The send step.** A function in `gateway/reach/` sends each planned
     `web_push` row through `send_to_member`. `run_org` in
     `reminders/loop.py:340` calls it after the commit of the steps. (Ruling
     k moves this call to one send phase of `run_tick`.) It needs
     no `REACH_*` flag, and `reach/loop.py` never runs it. It marks the row
     `sent` or `failed`. It writes the `reminder_events` row `delivered` or
     `failed` (migration 307 allows both, and the channel `push`). The loop
     never calls the sender itself.
   - **The retry.** A crash leaves a planned row, and the next tick retries
     it, so delivery is at least once. The push `tag` is the reminder id, so
     a duplicate replaces the first on the device. At send time, the step
     reads the reminder row again. A done, dropped or moved reminder sends
     nothing. The claim of `reminders/loop.py:149-152` (`FOR UPDATE SKIP
     LOCKED`) stops two workers from firing one row.
   - **The body.** The outbox `body` of a `web_push` row holds the fixed text
     "reminder", and never the title. The send step builds the payload from
     the reminder row with the RE-9a builder.
3. **The classes.** `reach/classes.py:73-75` changes the three kinds from
   `none`. `reminder_due` is `urgent`. It is outside the WhatsApp and
   interrupt cap. It sends at most 10 each day for each member, and it may
   break quiet hours. `reminder_check` is `interrupt`. It is inside its cap
   and never in quiet hours. An overflow sends nothing, and the card stays in
   My Day. `reminder_unconfirmed` is `brief`, so it sends no push in quiet
   hours. `reach.plan.in_quiet_hours` (`reach/plan.py:137`) decides quiet
   hours. `NOT_ON_WHATSAPP` (`reach/classes.py:88`) stays.

   **The caps.** Each cap counts for one member and one member local date.
   It counts outbox rows with the state `sent` on the channel `web_push`
   only. `reminder_due` has its own counter, with a limit of 10. The eleventh
   sends nothing. `reminder_check` uses the interrupt daily cap of Reach: the
   setting `reach_daily_cap` (`packages/acb_common/acb_common/settings.py:560`,
   default 3), read by `flags.daily_cap()` (`reach/flags.py:64`). It counts
   `web_push` rows of kind `reminder_check` only. As built, `_SENT_SINCE_SQL`
   and `_URGENT_SINCE_SQL` (`reach/outbox.py`) count `channel = 'whatsapp'`
   only, so a push row never counts in the WhatsApp cap.
4. **The setting.** The key `hide_push_details` joins `PREF_KEYS`
   (`routes/shell/prefs.py:62`) in `user_settings.my_day_prefs`. The existing
   prefs route writes it. The route needs four code points, not only
   `PREF_KEYS`. Widen `PrefPut.key` (`:135`). Add a boolean arm to `_CLEAN`
   (`:127`). Add the key to `stored_prefs` (`:144`). `stored_prefs` drops
   unknown keys, so without it the toggle never reads back. The toggle sits in
   `NotificationsSection.tsx` (`src/app/people/components/`). With the key on,
   the payload title reads "Metorite: a reminder". No title or time text is in
   the payload. When one device holds several accounts, the payload names the
   org. The org name goes in `body`, because `sw.js` reads only `title`,
   `body`, `url` and `tag`. With the key on, `body` holds the org name and no
   reminder text.
5. **The migration.** It takes the next free number at build time. RE-9b
   took 318 on 2026-10-31 (`infra/postgres/318_reach_outbox_web_push.sql`).
   Check it again at merge (R1). It widens
   `reach_outbox_channel_known` to add `web_push`, and `reach_outbox_kind_known`
   to add the three reminder kinds (migration 266, `:51-52`). It is expand
   only (R6). `outbox._PLAN_SQL` fixes the channel `whatsapp`
   (`reach/outbox.py:40`). Before RE-9b, `_SENT_SINCE_SQL` counted interrupt
   rows of any channel. As built, `_SENT_SINCE_SQL` and `_URGENT_SINCE_SQL`
   count `channel = 'whatsapp'` only. So the budget reads count by channel,
   and `reminder_due` has its own counter. `proactive_reach.md` §7.1 states
   the same.
6. **The 90 seconds.** The acceptance measures from `fire_at` to the
   `send_to_member` call, with a frozen clock. Delivery to the device is the
   owner's device check, the PN-1 HANDOFF item.

**Rulings of RE-9b, 2026-10-31.**

Rulings a to d come from the spec-auditor, e to g from the builder, and h
from the supervisor. Rulings i to k come from repair round 1 (2026-10-31),
after the review of the Opus reviewer and the verifier. The code is
`gateway/reach/push_channel.py` and the push helpers of
`gateway/reach/outbox.py`. The fence is `tests/unit/test_reach_push.py`.

- **a. The gate.** The plan step and the send step run only while
  `push.flags.enabled()` and `reminders_enabled()` are both true. With push
  off, the plan step writes no row. So a later flip sends no burst of old
  pushes.
- **b. The bound of a retry.** A planned row older than the TTL of its kind
  becomes `skipped`, reason `expired`. The TTLs are 3,600 s, 14,400 s and
  43,200 s (`push_message.ttl_of`). Missing VAPID keys keep the row
  `planned`, reason `no_keys`. A later tick tries it again, never past the
  TTL.
- **c. No device.** A member with no device gives `skipped`, reason
  `no_device`, and no ledger row. One device or more that took the push
  gives `sent` and a `delivered` ledger row. Every device failing gives
  `failed` and a `failed` ledger row. Both ledger rows have the channel
  `push`.
- **d. The caps at send time.** The send step counts each cap again just
  before each send, and it sends the rows of one member in order. The count
  holds the `sent` rows and each row that another send step holds now. A
  transaction advisory lock on the org and the member serialises two claims
  of one member, so a second worker cannot pass the cap. A cap counts the
  member's own date (`Day.feed_day` in the zone of the member), never the
  UTC date. Each rule has an R8 fence. In the first, two claims wait for
  each other after the count. In the second, a member in Kolkata has two
  local dates on one UTC date, and the tick reads a UTC clock.
- **e. The claim.** A send step claims a planned row before it sends: it sets
  `reason = 'sending'` and `sent_at` to the claim time. The claim holds for
  `outbox.PUSH_LEASE_S` (120 s). No session stays open during the send. A
  second worker skips a row under a live claim. The claim of a step that
  crashed runs out, and a later tick sends the row again. Migration 318 adds no column for
  this.
- **f. A stale row.** The send step reads the reminder again. The state must
  still be `due` (for `reminder_due` and `reminder_check`) or `unconfirmed`.
  No newer step may be in the ledger: `fired`, `check_back`, `briefed`,
  `rescheduled`, `snoozed`, `done`, `dropped`, `promoted`, `gave_up` or
  `reopened`. Otherwise the row becomes `skipped`, reason `closed` or
  `moved`. A retry of a `reminder_check` or `reminder_unconfirmed` row in
  quiet hours becomes `skipped`, reason `quiet`.
- **g. A failed plan.** The plan insert runs in a SAVEPOINT. An error logs
  `reach.push.plan_failed` and plans nothing. The step and its ledger row
  stand, so the card stays in My Day.
- **h. Staging.** Staging sends no reminder push to a copied device: the
  export and the staging refresh both remove push_subscriptions.
  (`infra/staging/minimise.sql` and `scripts/staging_refresh.sh`. Fences:
  `tests/unit/test_staging_export.py` and `tests/unit/test_staging_box.py`.)
  The rows on staging at merge time are deleted once by hand at merge, and
  the refresh deletes them each night after that.
- **i. The hide setting reads every spelling.** A `user_settings` row keys
  on the spelling of the session that wrote it, for example
  `Ravi.K@acme.com`. The send step knows only the lower case of
  `reminders.member_email`. So `prefs.hide_push_details` reads the key over
  every spelling of the address, and one `true` hides the details. A
  lower-case row with no key never outvotes it. The read fails closed, as
  the agent switch of EA-6i does.
- **j. A late step sends no push.** A step that runs more than the TTL of
  its kind after its due time plans no push. An outage or a flag flip must
  not send a burst of old reminders, and `reminder_due` may break quiet
  hours. The fire, its ledger row and the My Day card stay as they are. The
  plan step writes no row, so the step uses no slot of a cap.
  - **The due time.** `reminder_due` counts from `fire_at`.
    `reminder_check` and `reminder_unconfirmed` count from `next_check_at`,
    the time that their step came due. A check-back that waited for quiet
    hours counts as late too.
  - **At the send.** The send step also ends a `reminder_due` row more than
    its TTL after `fire_at` (`skipped`, reason `expired`). The other two
    kinds keep the TTL from the plan time of ruling b.
- **k. Fires first, then one send phase.** `run_tick` takes the steps of
  every org first, and a step makes no network call. Then one send phase
  sends the planned pushes of each org, under one deadline for the whole
  tick: no row starts after `loop.SEND_PHASE_S` (30 s). A row that started
  runs to its end, inside `push.sender.SEND_BUDGET_S` (20 s). A row that did
  not start stays `planned`, and the next tick sends it.
  - **The clock.** The quiet hours of a row read the clock at the start of
    that row, not the start of the tick.
  - **No cancel.** No `asyncio.wait_for` cancels a send. A cancel in the
    middle of `send_to_member` would leave its device sends running and its
    row claimed.
  - **An error.** A send that raises an error other than `RuntimeError`
    releases its row at once, with the reason `error`. An error in the send
    phase never stops the loop.
  - **No org starves** (repair round 2). Each tick starts the send phase at
    the next org (`loop._send_turn`). In the first round, each org starts
    rows only in its fair share of the time left. The share is that time
    over the count of orgs still to go, and the first row of each org
    always starts. A second round gives the time still left to the orgs
    that still hold rows. So each org goes first once in N ticks, for N
    orgs, and no org waits longer than that. An org that fills the phase
    on every tick can delay the next org by up to N - 1 ticks.
  - **A stop.** A stop of the loop ends the send phase after the row in
    progress. The rows left stay `planned`.
  - **The 90 s.** A fire comes within one tick of `fire_at`: `TICK_SECONDS`
    (60 s), plus the short work of the tick before. Its `send_to_member`
    call starts inside the send phase of that tick, so at most
    `SEND_PHASE_S` (30 s) after the phase starts. A healthy push service
    sends each row in well under a second, so the call starts a few
    seconds after the fire, inside the 90 s.
  - **The morning summary (RX-5).** A summary shares the tick, so §5.11 caps
    it: no summary row starts after `SUMMARY_SEND_S` (8 s) of the send phase.
    The worst wait of a fire is one plan phase, that share, one tick and one
    plan phase: 10 + 8 + 60 + 10 = 88 s.

**As built (RM-2, 2026-10-25).** The cards come from the feed source
`reminders` in `routes/shell/feed.py`. Code computes each card from the row
when the feed reads it, and nothing stores a card.

- **The kind.** A `due` row gives `reminder_due` until its check-back, and
  `reminder_check` after it. An `unconfirmed` row gives
  `reminder_unconfirmed`. A `scheduled` row gives no card.
- **The read.** `reminders.my_open_cards` reads the member's rows and the
  last ladder step of each, in one tenant session. The source needs
  `feature:projects`. With `CALENDAR_REMINDERS` off, the source is `absent`
  before any read.
- **The cut.** The read puts `due` rows first, then the newest step. So old
  `unconfirmed` cards never push out a reminder that just fired.
- **The gate of the feed.** In RM-2 the source ran only while
  `MY_DAY_PROVIDERS` listed `reminders`, as each feed source since MD-3b
  does. **RM-2b changes this** (decision 3 above). `reminders` becomes a
  needs provider, and a needs provider has no gate. So the bell row AND the
  My Day card need `CALENDAR_REMINDERS` only, and the flip of reminders sets
  that one flag. `MY_DAY_PROVIDERS` no longer gates reminders. A `reminders`
  entry that stays in it does no harm. The MD-3b golden fixture gains the key
  `sources.reminders` (decision 2).
- **The card.** The app is the Calendar, and the client calls the three kinds
  "Reminder", "Check-back" and "Unconfirmed". The actions in place of the
  table wait for the client (D101).
- **The link.** The one act opens `/chat?do=new-chat&reminder=<id>`. Before
  RM-4 the chat reads only `do`, so the link opens a new chat in the one
  assistant. A bare `/chat?reminder=<id>` would open the chat that was open
  last. RM-4 makes the chat read `reminder` and write the first message
  (§5.7).
- **The order.** `reminder_due` is in the group `now`. The other two are in
  `needs_you`. The ranks in `feed_rank.BASE` are 31, 29 and 25, below every
  needs kind. `reminder_unconfirmed` sits just above `digest_ready` (24).
- **The refresh.** After each write, the loop bumps the member's My Day
  version (`cache.bump_member_safe`). After its commit, each answer and each
  move of the member does the same, with the session's org. The next
  `fire_at` or `next_check_at` is the edge of the read cache.

**Settled 2026-11-02 (RX-3).** The owner said that a reminder shows up
differently than a due task in My Day. A reminder is a moment of the day, not
a chore. These rules follow.

1. **A Reminders band.** My Day draws a band above the groups of the feed. It
   holds the reminders that fired and wait on the member, in strong rows.
   Then it holds today's scheduled reminders in quiet rows. It hides when it
   has no row. A row shows a Bell glyph and not the Calendar icon. It shows
   the exact time, the title and the linked object in one line. A
   check-back row asks "Did you do it?". A quiet row says "Later today" with
   its time. The band shows five rows, then "Show all". The fired rows come
   first, so they are never cut by a quiet row.
2. **Done and Snooze in place.** Each row has both acts. They write the
   reminder row through `/resolve` and `/snooze`, never the card state. Snooze
   offers In 1 hour, This evening and Tomorrow morning. A toast offers Undo.
   The Undo of a done is `/reopen`. The Undo of a snooze is `/reschedule`. A
   quiet row goes back to its old time. A reminder that waited comes back one
   minute later, because a past time would fire at once.
3. **No double listing.** The groups of the feed leave out the three reminder
   kinds. The card still counts in "N things need you", because a fired
   reminder needs the member. A quiet row is never a card, a needs row or a
   count.
4. **One feed.** The upcoming rows ride in the feed answer as
   `reminders_ahead`, with `reminder_subjects` for the linked objects. The
   feed reads them once, beside the state join, in `my_day_band`
   (`routes/projects/reminders.py`). The read runs only when the `reminders`
   source answered `ok`. A failed read gives an empty band, and the answer is
   served and not stored. The bell never runs it.
5. **The bell.** A fired reminder (`reminder_due`, `reminder_check`) sorts first
   in the bell, and its row has Done and Snooze too. Before "Show all" the
   bell shows three reminder rows at most, so the other rows stay in the
   seven. The server order of `KIND_ORDER` does not change. Only the client
   groups the kinds first.

Fences: `reminderBand.test.ts`, `reminderActions.test.ts`,
`remindersBand.test.ts` and `test_shell_feed.py` (`TestTheReminderCards`).
The real-database cases are in `test_reminder_loop.py` (`test_r8_the_band_*`).

#### RX-7 (2026-11-02)

RX-7 closes the findings that the reviews of RX-2, RX-3 and RX-5 left open. It is built on branch `rx7-follow`.

1. **Snooze zone.** "This evening" and "Tomorrow morning" read the saved zone, not the browser zone. The one reader is `snoozeZone` in `reminderBand.ts`. The chat "Later" presets use it too. The receipt "Change time" already read the zone of the reminder.
2. **The bell cut.** `needs.KIND_ORDER` now puts `reminder_due` and `reminder_check` first. This replaces the sentence above that said the server order does not change. The cut to 30 rows keeps a fired reminder. `feed_rank.BASE` keeps its values. The test of the needs order names the two kinds as the one exception.
3. **A repeat.** `lib/reminderWrite.ts` reads `already`, and `createdWords` says that the reminder already exists, with its time.
4. **A shared chat.** The receipt shows no Undo, Change time or See in Calendar when `ranByViewer` is false (`runMemberEmail` of the message).
5. **The agent.** `agent-projects/instructions.md` says not to set a reminder that already exists.
6. **The zone control.** The Calendar settings have a Time zone select. `taskStore.hydrate` and `CalendarView` write the browser zone only through `zoneToSave`, and only after the settings were read.
7. **East of UTC+12.** The date inputs read a due instant through `dueDayOf`.
8. **A member with no `feature:tasks`.** The new route `GET` and `PUT /auth/me/zone` (BFF `/api/auth/me/zone`) needs a signed-in member only. It writes through `write_member_settings`, the one write of the settings row. `saveZone.ts` uses it.
9. **The create lock.** `create_lock_key` holds the tenant, and `test_reminder_create_lock_key.py` fences it.

Fences: `reminderBand.test.ts`, `reminderWrite.test.ts`, `ReminderReceiptCard.test.ts`, `saveZone.test.ts`, `quickAdd.test.ts`, `test_shell_needs.py`, `test_feed_rank.py`, `test_auth_me_zone.py` and `test_auth_me_zone_r8.py`.

### 5.7 A tap opens the chat

The owner's words: "When I open the reminder on mobile, it should open the
chat interface and remind me what the reminder is about. I then chat with the
AI about what to do next."

1. **One link for every surface.** The push, the bell card, the feed card
   and the Calendar pin all open `/chat?reminder=<id>`. In the installed web
   app on a phone, the chat opens full screen. On a desktop, the one
   assistant opens in the top bar (D99).
2. **Code builds the first message.** It makes no model call, so it is
   instant and free. An example: "Reminder · Get a haircut · 15:00 today.
   Did you do it?" It shows the linked object in one line. For a task, that
   is the title and the status. For an email thread, it is the subject and
   the last sender.
3. **The chips.** Done · Not yet · Later · Drop · Make it a task. Done, Not
   yet, Later and Drop act at once with Undo (D-CF-5), because each is a
   reversible write on the member's own record. The Undo of Done and Drop is
   the reopen of §5.3. "Make it a task" makes a task, so it cannot reopen, and
   it asks one confirm. The chat says the result: "Moved to Sat 10:00".
4. **A typed answer.** It goes to the model with a `reminder` context block.
   The block holds the row and its ledger. It also holds a summary of the
   linked object, when the member can read that object. The tools of §5.8 are in scope. The model can then help
   with the act itself, for example draft the follow-up email. A draft that
   sends still asks a confirm.
5. **The open counts.** It writes an `opened` ledger row. A `notice`
   reminder closes on open. An `action` reminder stays `due`.
6. **No answer after the open.** The ladder of §5.4 goes on. An open is not
   an answer.

**As built (RM-4, 2026-10-29).** Dark behind `CALENDAR_REMINDERS`. The
server builds every word, and no model runs.

- **The link.** `ChatFullView` reads `?reminder=<id>` and opens a fresh
  chat. `/chat?reminder=<id>` and `/chat?do=new-chat&reminder=<id>` both
  work. The page takes only a UUID. The old page (`ChatPageInner`, the
  `NEXT_PUBLIC_SHELL_CHAT` flag off) does not read the link.
- **One call.** The dock waits for the fresh chat, then calls
  `POST /chat/sessions/{id}/reminder-open` once, with `{reminder_id}`. It
  holds the chat as for the brief, with the same 4 s cap. A reminder's chat
  gets no brief.
- **The route** is `routes/chat_reminder.py`. The flag off gives 404 before
  the body is read. The member needs `feature:projects`. The route keeps
  each session check of `post_brief`. A room shared with a second person
  gets 204, with no row and no ledger write.
- **The ONE open** is `reminders.open_reminder`. It loads the member's own
  row, or answers 404. When the reminder is open, it writes one `opened`
  row. A `notice` in state `due` then closes as `done`. Its `done` row
  records `from_state` and `via: open`, so `/reopen` undoes it. An `action`
  reminder stays `due`. A closed reminder writes nothing and answers with
  its state, not 409.
- **The first row** goes in through the brief's mint path
  (`chat_brief._post_row`). Its id is `reminder-<id>`, so the same chat never
  gets a second row and never writes a second `opened` row. A new tap opens
  a new chat and writes one more `opened` row.
- **The words** come from `gateway/reminders/context.py`. The time is in the
  row's `tz`, else the member's saved zone. A task shows its title and its
  status, and a project its name, through the member's own visible read. An
  object that the member cannot open shows its kind only. RM-4 reads no
  email thread, CRM contact or WhatsApp chat.
- **The context block** is a list of facts. The dock publishes them while
  that chat is on screen. Each title, note and status sits in «marks». The
  facts name the reminder id and carry at most 8 ledger rows. They leave when
  the member opens another chat, or when a chip closes the reminder. Undo
  brings them back. A typed answer goes to the model with them (item 4), and
  the run path did not change.
- **The chips** are the `reminderCard` template, drawn with the brief's pill
  row. Done and Drop call `/resolve`. Not yet calls `/reschedule` with
  `smart` and says the new time, for example "Moved to Sat 10:00". Later
  sends "Snooze this reminder" to the model, which asks for a time. Make it
  a task sends "Make it a task", so the model shows the one confirm of
  `promote_reminder`. No chip calls `/promote`.
- **Undo** (decision of 2026-10-29). After Done or Drop, the card offers one
  Undo chip, which calls `/reopen`. `UndoToast.tsx` binds the task store, so
  it does not fit. The chip is the pill row that the card already draws. A
  reminder that arrived closed, such as a `notice` that the open closed,
  offers no chip.
- **Not in RM-4.** Not yet and Later have no Undo, and Later has no time
  picker. After a reload, the card draws the state of its row and reads no
  newer state. RE-9 sends the real push that a member taps.
- **Fences.** `tests/unit/test_reminder_context.py`,
  `tests/unit/test_reminders_r8.py` (the open cases) and
  `src/app/chat/reminderOpen.test.ts`. The vitest config runs
  `*.test.ts` only, so the fence is not the `.tsx` file of §10.1.

### 5.8 The chat tools

**The routes** live in a new module, `routes/projects/reminders.py`, under
`/projects/my/reminders`. The Calendar already reads `/projects/my/calendar`,
and the promote helpers are in `routes/projects/personal.py`. The
`/projects` router gives the gate, `feature:projects`, as it does for the
Calendar read. No second gate applies.

The tools go into `skill_projects` beside `create_personal_task`.
`test_projects_chat_coverage.py` walks the `/projects` router, so each new
route needs a manifest row in `acb_common/app_manifests/projects.py` in the PR that
adds the route. RM-1 added each row as a planned tool. RM-3 made it real.

| Tool | Does | Confirm |
|---|---|---|
| `set_reminder` | Makes a reminder: `title`, `at` or `in_minutes`, `kind`, `subject_kind` and `subject_id`, `estimate_minutes`, `important` | Acts at once, with an Undo (RX-2). One card in a chat that read outside mail |
| `list_reminders` | Lists my reminders by state and window | A read |
| `update_reminder` | Changes the text, the time, the kind, the link, the estimate or `important` (PATCH) | Acts at once, with an Undo for the title, the kind and the time (RX-2). One card in a chat that read outside mail |
| `resolve_reminder` | Done or drop | Acts at once (RX-2). Its Undo is `reopen_reminder`. One card in a chat that read outside mail |
| `reopen_reminder` | The Undo of a done or a drop (§5.3) | Acts at once (RX-2). One card in a chat that read outside mail |
| `promote_reminder` | Makes a private task in my personal project, and ends the reminder | One card. It cannot reopen |
| `reschedule_reminder` | A snooze, a named time, or `smart` (§5.5) | Acts at once, with an Undo (RX-2). One card in a chat that read outside mail |

**As built (RM-3, 2026-10-25).** RM-1 built eight routes, and RM-3 built
the seven tools over them. `reschedule_reminder` reaches two routes:
`/snooze` with `snooze=yes`, and `/reschedule` for a named time. The read is
in `reads.py`, the five class B writes are in `writes.py`, and
`promote_reminder` is class C in `guarded.py`. Each request field is now in
`SENDS`, so RM-3 closes gap G24 of `projects_agent_parity.md` §3.3. The fence
is `tests/unit/test_reminder_tools.py`.

- **Confirm.** A reminder is private and reaches nobody else. Undo reverses
  it. So **RX-2 (owner, 2026-11-01)** made set, update, resolve, reopen and
  reschedule act at once in a chat that read no outside mail. The receipt is
  the reminder (see "The receipt" below).
- **A chat that read outside mail keeps the card.** This is the owner rule. A
  top-level chat binds `no_egress=False`, also after it read mail, because the
  mark lives on the session. So `no_egress` alone is not enough.
  `egress.write_must_show_card` is the one reader. It reads
  `no_egress_for_this_run`, then the mark through `run_holds_mail`. The card
  shows for a held run, a run with no context, and a run that cannot ask the
  member. It shows for a delegated run, and for a run with no session or no
  tenant. A marked session, an unknown mark and a Redis fault show it too. The
  card goes through `writes._confirm`, the one door.
  `writes._reminder_acts_at_once` is the only caller. It is not a general CF-6
  seam. Only these five tools read it.
- **One reminder for one ask.** With no card, a model retry, a double tool
  call or a double click reaches `POST /my/reminders` twice. So the route takes
  a transaction-level advisory lock on the member. It then looks for an open
  reminder of that member with the same normalised title and the same link,
  within one minute of `fire_at`. It answers that row with 200 and
  `already: true`, and it writes no row and no ledger row. The window is one
  minute because `in_minutes` reads the clock on each call, so a retry names a
  later instant. A different link is a different reminder. The chat receipt
  says "Reminder already set" and shows no Undo, and the pack rule tells the
  model not to set it again. The fence is `tests/unit/test_reminders_r8.py`.
- **A shared chat.** The reminder belongs to the member whose message started
  the run. `X-User-Email` comes from the run binding. `_confirm` binds no
  responder, so any member who can send in the room could approve the card.
  So acting at once loses no authority. `reminder_events` keeps the record
  (`created`, with `source` `chat`). A plain card wrote no row of its own. The
  other member sees the receipt, and Undo and Change time answer 404 for that
  member, so the card says "private".
- **The promote keeps its card.** `promote_reminder` stays class C. It makes a
  task and cannot reopen. The five other tools stay class B in the manifest.
  The fence is `tests/unit/test_reminder_acts_at_once.py`. The pins in
  `test_projects_agent_writes.py` bind a held run to the five tools.
- **The receipt (RX-2).** A due date is a day. A reminder is a moment. So the
  receipt of `set_reminder`, `update_reminder` and `reschedule_reminder` is a
  card of its own (`ReminderReceiptCard.tsx`), not a plain result row. The
  card shows a Bell, the title, the exact time ("Today, 5:00 PM IST"), the
  relative time ("in 2 hours") and the linked task.
- **Three acts on the receipt.** **Undo** puts the write back. **Change time**
  opens the presets of "Later" and a date and a time, and calls `/reschedule`.
  **See in Calendar** opens `/calendar?reminder=<id>`. That link opens the
  Reminders panel and marks the row.
- **What Undo does.** The card reads machine lines of the receipt:
  `fire_at`, `zone`, `task_id`, `undo` and `was_*`. Undo drops a new reminder.
  It moves a move back. It restores the title, the kind and the time of an
  update. A change of notes, link, estimate or `important` shows no Undo.
  Undo acts on the member's own reminder only, and any other member gets 404.
  A fired reminder is still open, so Undo still drops it. A closed reminder
  answers 409, and the card shows those words.
- **A task receipt says it is a task.** `create_personal_task` and
  `create_task` print "Private task captured" and "Task created". A "Make it a
  reminder" act on a task receipt is deferred.
- **Later acts at once (RX-2).** The chip "Later" of a fired reminder no
  longer sends "Snooze this reminder" to the model. It shows three presets:
  1 hour, This evening and Tomorrow morning. A pick calls `/snooze`. "Make it
  a task" still sends its words to the model.
- **Two gates before the card** (review round 1). Each write asks
  `writes._reminder_gate` first. With `CALENDAR_REMINDERS` off, the routes
  answer 404, so the tool refuses and says that reminders are not on. A
  WhatsApp run, or any run with no card channel, cannot confirm a reminder
  until RM-9 adds the acts to `whatsapp_acts.ALLOWED_ACTS`. So the tool
  refuses there too. Both refusals tell the member plainly, and the tool
  tells the model to make no task in place of a reminder (owner, 2026-11-01,
  task 1228). `list_reminders` says the same when the flag is off.
- **Time.** The tool resolves the time itself. `at` is ISO 8601 with an
  offset, or a wall time with no offset, such as `2026-10-31 17:00`. The tool
  reads a wall time in the member's saved zone, `user_settings.timezone`,
  through `GET /projects/my/today`. `in_minutes` sets a time from now.
- **A time that does not exist.** A date or an hour that does not exist,
  such as `2099-02-30 09:00` or `24:00`, gets a refusal and no card. A wall
  time in a gap of the clock, such as 02:30 on the morning the clock jumps to
  03:00, becomes the real time. The card and the receipt then show the same
  time.
- **A saved zone of UTC.** `user_settings.timezone` defaults to UTC, so a
  member who never chose a zone looks like a UTC member. When the saved zone
  is UTC, the card shows one more line: "Your saved time zone is UTC. If that is
  wrong, change it in Calendar settings." The tool still saves.
- **No zone, no guess.** When the member has no saved zone, or the saved
  zone is not valid, the tool refuses a wall time and says why. It never
  reads a wall time as UTC. A time with an offset still saves, and the
  reply then shows UTC and says that the member has no saved zone.
- **The route still refuses a time with no offset.** The tool attaches the
  zone before it calls the route. So "remind me at 5" saves one row at
  17:00 in the member's zone.
- **A time in the past.** The tool refuses it, and the refusal states the
  member's time now. The model then takes the next day and says so.
- **The context of the model.** The executor gives the model the date only
  (`today_line`). RM-3 did not change the executor. `list_reminders` and
  each time refusal state the member's time now and the zone.
- **"Tomorrow morning"** reads `day_start_hour`. Since review round 1,
  `GET /projects/my/today` sends `day_start_hour` by the rule of
  `personal.member_day`, with 7 when the member saved no hour. The model passes
  `at="YYYY-MM-DD morning"`, and the tool takes that hour. "Later today"
  reads 3 hours on, inside working hours.
- **`smart`.** `reschedule_reminder` sends `smart` to `/reschedule` only.
  The create, the PATCH and the snooze refuse it, so the tool refuses it
  for each of them before the card. RM-2 adds the slot to the route. Until
  then the route answers 422, and the reply says that nothing moved.
- **A snooze is at most 366 days.** The tool checks the bound of the route
  (`SNOOZE_MAX`) before the card.
- **An end date includes its whole day.** For `list_reminders`, a date
  alone as `end` is the midnight that starts the next day, as the `calendar`
  tool reads it. So a start and an end of one date read that one day.
- **Answer first.** On an unclear time, the model saves the best guess, and
  the reply states it with one correction: "09:00 tomorrow, or did you mean
  tonight?" (the CRM rule of answering first). Each tool description says
  this.
- **The reply quotes the saved row.** It states the absolute time and the
  zone, for example "Fri 31 Oct, 09:00 IST". `reads.saved_when` reads the
  route's `fire_at` and `tz`, and never the argument of the tool. A reply
  with no reminder id tells the model not to say that the reminder is
  saved.
- **A line for the model only.** Guidance for the model, such as "quote this
  time exactly" or "reopen_reminder undoes this answer", goes on a line that
  starts with the data legend (`reads.for_the_model`). The receipt card of
  the member drops that line, as it drops the legend of a read.
- **A reminder is not a task.** Each tool description says so, and
  `create_personal_task` sends "remind me to" to `set_reminder`. A reminder
  row prints `reminder_id:`, never `full_id:`, because a `full_id:` line opens
  a task in the chat cards. Only the promote prints a `full_id:`, the one of
  the task that it made.
- **"Remind me to…" in the command bar (RX-6, built).** The `capture` job
  stopped taking the words "remind" and "reminder". The `set-reminder` job,
  "New reminder", opens `/calendar?do=new-reminder`, and the Calendar opens its
  New reminder form. The job saves nothing when it opens. It needs
  `feature:projects`, because the routes answer 403 to a member with `tasks`
  alone. The Calendar pane takes `tasks`, so `bar_feature` gates the job in the
  command bar too. The composer of CE-3 is not built, so the job fills the
  title only.
- **The other doors (RX-6, built).** The Tasks quick capture, kind "Remind",
  now makes a real reminder at a date and a time through the create route.
  It no longer sets `defer_until`, and it makes no task. The task detail has a
  **Remind me** act. It sets a reminder linked to the task
  (`subject_kind=task`). The due date stays a day.
- **Not built yet.** The WhatsApp acts (RM-9), the "Make it a reminder" act on
  a task receipt, the composer of CE-3, and the held-chat slice RX-1.

### 5.9 Web push on iOS and Android

The transport is S7's. WS-66 builds it as PN-1, because the reminders need
it first. The rules here add to S7 and change only its item 4 (the events)
and its item 5 (for reminder pushes, D114.4).

- **iOS.** Push works only in a web app on the Home Screen, on iOS 16.4 or
  later. In a Safari tab, Settings shows no toggle. It shows the three steps
  to add Metorite to the Home Screen. The permission prompt shows only after
  the member taps the toggle (S7 item 3). iOS shows no action buttons on a
  web notification. So the tap that opens the chat is the one path.
- **Android.** Push works in Chrome and in the installed app. A notification
  may carry two actions, Done and Later, as a shortcut. The tap still opens
  the chat. RX-4 builds the actions, and they read "Done" and "In 1 hour".
- **Desktop.** Chrome, Edge, Firefox and Safari, from the same toggle.
- **The service worker.** One file, `public/sw.js`, registered at scope `/`.
  On `push` it shows the notification with a `tag` of the reminder id, so a
  check-back replaces the first notification and does not stack. By the
  Notifications standard, a replacement makes no sound unless `renotify` is
  true. So each reminder push and the morning summary carry the `renotify`
  flag, and the worker passes it on (RX-5, repair round 2). A rare duplicate of
  a retry then alerts twice, and that is the better fault. A push with no tag
  never sets it, because `showNotification` throws on `renotify` with no tag. On
  `notificationclick` it focuses an open Metorite window and navigates it,
  or opens a new one at the payload's `url`.
- **Every notification.** Push is the channel for every card that Reach
  delivers (RE-9), and for S7's two chat events.
- **Where the member turns it on.** A Notifications section on My Profile
  (`/people/me`), beside the Reach section. It adds no pane and no nav
  entry. RE-7 later adds the choice of the main channel to that section.
  On a phone, the web chat also asks once, with snooze and "Don't ask
  again" (OB-8, §10.4).
- **One browser, several accounts.** The account switcher lets one browser
  hold several accounts, and all of them share one push subscription. PN-1
  settles the device rows: each account has its own row for the endpoint. A
  sign-out or a toggle-off deletes that account's row only. The browser
  unsubscribes only when no other account stays. A failed read of the
  account list keeps the subscription.
- **What RE-9 still settles.** A reminder title of account A can show while
  account B is in use. The default: the payload names the org, and "Hide
  details" covers a shared device. Settled 2026-10-30: RE-9 decision 4 of
  §5.6 holds the rule, and RE-9a builds it.

**Settled 2026-11-02 (RX-4).** The notification has buttons. These rules
follow.

1. **The payload.** `PushMessage` gains `reminder_id` and `kind`. They hold
   an id and a card kind, and no text of the reminder. So `hide_push_details`
   still hides the title, and the payload stays under 600 bytes.
2. **The buttons.** For `reminder_due` and `reminder_check`, `public/sw.js`
   adds "Done" and "In 1 hour". A device that allows fewer than two buttons
   gets none. iOS shows none, and the tap path covers it.
3. **The click.** A button sends one same-origin `POST` with the session
   cookie. The path is `/api/projects/my/reminders/<id>/resolve` or
   `/snooze`. The BFF has no origin check. The session cookie is
   `SameSite=Lax`, and the request is same-site. A good answer or a 409 ends
   it. Any other answer opens `/chat?reminder=<id>`, so nothing is lost. This
   covers a 401 for a signed out session. It covers a 404 for a reminder of
   another account of the device.
4. **A plain tap** opens the chat card, as before. The worker has no
   `fetch` handler. The file changes, so a browser installs it at its next
   check, and `skipWaiting` makes it live. The repo has no worker version
   rule.

Fences: `src/lib/pushButtons.test.ts` and `tests/unit/test_reach_push_message.py`.

### 5.10 What the other docs gain

| Doc | Gains |
|---|---|
| `chat_run_continuity.md` §S7 | A note: built under WS-66 PN-1. Item 4 grows to every Reach card. Item 5 has the reminder exception of D114.4 |
| `proactive_reach.md` | `reminder_due`, `reminder_check` and `reminder_unconfirmed` in §4. The D114.3 exception in the budget. RE-9 points at PN-1 |
| `my_day_feed.md` | The three card kinds |

### 5.11 Due tasks and the morning summary (RX-5)

Owner directive, 2026-11-01. **A due date is a day. A reminder is a moment.**
A task does not fire at an hour, so a due task gets one morning push and no
other. This section replaces D-PM-22 of `project_management_app.md`.

**The rule.** A task is overdue when its local due date is before the member's
local today. A task due today stays due today until that day ends in the
member's zone, whatever instant the row holds.

- `pm_tasks.due_at` stays one TIMESTAMPTZ. The instant only carries the day.
- `routes/projects/due_day.py` holds the rule. `is_overdue` is the Python form.
  `overdue_sql` is the SQL form, `due_at < :day_start`. The two forms are the
  same test, and `:day_start` is the instant that the reader's today started.
- A shared count uses the zone of the member who reads it, so a card, a filter
  and a count agree for that member.
- The client half is `isOverdue` in `src/lib/taskCard.ts`. It compares the same
  two local dates. The zone is the browser's, and the browser stores that zone
  in `user_settings.timezone`.

**The words.** No line names a clock.

- The My Day line reads `Due today.` or `Due tomorrow.` A late task reads
  `Due yesterday. 1 day late.`
- A task chip and the WhatsApp views say the day too (`dueLabel`).
- The source line of a card due today leaves out the state, so the row does
  not say the words twice.
- A bell row due today shows no time, because its group heading says the day.

**The group.** A task due today sits in Needs you. It has no `urgent_at`, so
state rule 4 does not lift it into Now, and it gains no points by the clock. An
overdue task keeps its `urgent_at`, so it keeps the points of a passed time.
The order of the needs kinds stays: overdue, approval, due today, notification,
reply.

**A date with no time.** `personal.stored_due` is the one seam. A date-only
value becomes noon of that date in the zone of the member who writes. A value
with a time and an offset stays as it came. So an MCP `due_at` with a time keeps
it.

A date picker sends the same noon, through `dueInstantForDay`. Quick capture
sends 09:00 of the picked local day, which is the same day.
`app/tasks/lib/duePick.test.ts` walks all of `src/`. It refuses a picker that
parses a date input as midnight UTC. It also refuses a picked value in a due
key that goes out as it came. The email task pick uses `dueInstantForDay` too, and `dueDayOf`
reads the instant back into the date input.

`create_task`, `create_tasks`, `update_task`, `create_personal_task`,
`capture_intake`, `bulk_update` and a mail capture all reach the seam. Their
routes are `POST /projects/tasks`, `PATCH /projects/tasks/{id}`,
`POST /projects/my/tasks`, `POST /projects/intake`, organize,
`POST /projects/tasks/bulk` and `POST /tasks/capture/from-email`.
`capture_email._draft_due` calls the seam before the parse, so both mail paths
and a model's date keep the day. `bulk_edit` calls it once, before the first
task, and it passes the instant to `apply_task_patch`.

The other writers of `pm_tasks.due_at` keep a value that already holds the day:

- A merge takes the earliest instant, and a revert restores an old instant.
- A recurring successor steps from the old instant, and keeps its hour.
- A plan from the Tasks planner stores now plus N days, which is the local day
  of the member who applies it.
- The importer stores local noon at the offset of the file (`due_instant`).
- A calendar or timeline drag keeps the local hour of the task.

**The zone.** The member's day needs a saved zone. The shell saves the browser's
zone once, for a member whose saved zone is the default
(`lib/shell/saveZone.ts`). So a member who stays on My Day does not stay on UTC.
"UTC" is the column default, and it is also the answer for a member with no row.
Any other saved zone stays.

A write that makes the member's row carries the People seed
(`put_user_settings`, D-PC-16), so the save does not move their day hours. The
route needs `feature:tasks`, so a member who does not hold it stays on the
default.

⚠️ That save makes the settings row, and a member with a row no longer follows
the People seed (D-PC-16). So an HR change of that member's schedule after the
save does not reach their day hours. The save stays as it is
(`saveZone.ts`), because a member with no saved zone reads as UTC.

**Where the rule binds.**

- The My Day needs and cards, and the WhatsApp due views.
- The Overdue filter of the list, the calendar, the export and the dataset.
- The summaries of a space, a node and "mine".
- Load, Stuck, Capacity, the dependency conflicts, the candidates and the plan
  preview.
- The People dashboard.
- The client's card, list, detail and Waiting For lines.
- The email digest and the `promise_due` card. A commitment is a `pm_tasks`
  row. So `digest._overdue` reads it in the zone of the mailbox owner. The date
  in the digest is that owner's date.
- The next occurrence of a recurring task. `next_occurrence` takes the start of
  the closer's today, so a task closed at 15:00 keeps a successor due that day.

**What stays as it is, and why.**

| Read | Why it stays |
|---|---|
| `core._URG` and `priority.ts` `isUrgent` | The D78 urgency window of 48 hours. It says "soon", and it does not say late |
| `item_lens` upcoming hard dates | A hard date is a fixed appointment of the Calendar, so it is a moment |
| `analytics_pulse` focus and waiting lines | The report states one UTC day, and its text says so |
| The UTC day of `analytics_conflicts` and the capacity arithmetic | They place work on a calendar. They do not say that a task is late |
| `automation.apply_task_patch` for a workflow step | A workflow step has no member, so no member zone exists. A date-only value stays as it came. A member reaches this function only through `bulk_edit`, which calls the seam first |
| The `legend` of the chat reads (`skill_projects/reads.py`) | It gives the UTC date, because the member's zone costs one more call for each tool. A count in the answer is the member's own, from the server |
| Rows that chat or a Tasks date picker stored before RX-5 | A row at midnight UTC can be a real time. No backfill guesses. West of UTC such a row reads a day early until somebody edits it |
| The "Defer until" picks of the Tasks app | A defer date says when a task comes back, so no overdue rule reads it. It stays at midnight UTC |
| CRM activities, CRM stage limits, Knowledge review dates and Calendar blocks | Each is another object with its own rule |

**The morning summary.** `reach/due_push.py` plans one web push row of the kind
`due_summary` (migration 330). It says "3 due today, 1 overdue", with the first
title. A tap opens My Day.

1. **When.** The first tick at or after the member's day start
   (`day_start_hour`, in the member's zone). A day start missed by more than
   the TTL of 4 hours plans nothing (`too_late`).
2. **One for each day.** The key is `due_summary:<member>:<local date>`, under
   the UNIQUE of `(organization_id, dedupe_key)`, so a retry and a second
   process plan one row.
3. **Nothing due.** No row and no push. A Redis mark records the empty read, so
   a task that lands later that day sends nothing. The mark is a saving and
   the quiet rule. The key guards a duplicate, also with Redis down.
   **A working day.** No summary on a day that is not a working day of the
   member. That is a day off their week (`work_schedule.works_on`). It is also
   a company holiday of the policy, or a day on leave (`absences.away_rows`,
   kinds `away` and `holiday`). A `partial` day still counts as work. The next working day's
   summary lists what is overdue, so nothing is lost. One read serves the whole
   batch, and a mark quiets the rest of that day. A failed read plans nothing,
   and a later tick tries again.
4. **What it reads.** `personal.my_due_rows`, the body of `my_due_tasks`, and
   `needs.due_kind`, the split of My Day. So the push and My Day agree. A card
   that the member dismissed on My Day still counts, because the task is due.
5. **The words.** The title gives the counts. The body gives the first title,
   then "and 2 more". With `hide_push_details` on, the body is the org name.
   The outbox holds the fixed text `due_summary`. The send step reads the tasks
   again, so a task closed since the plan drops out.
6. **The send.** `send_planned`, `claim_push`, `finish_push` and `push.sender`,
   with no second path and no ledger row. A member with no device ends as
   `skipped`, reason `no_device`. The tag `due-summary` never changes, so each
   day's summary replaces yesterday's on the device. It sets `renotify`, so it
   still alerts (§5.9).
7. **Quiet hours.** A row that reaches the send in quiet hours ends as
   `skipped`, reason `quiet`. It does not wait, so no push goes for that day.
   Each kind that is not `urgent` follows this rule.
8. **The order.** The read of planned rows sorts `due_summary` after each
   reminder kind. So an exact-time reminder never waits behind a summary.
   **The share.** No summary row starts after `SUMMARY_SEND_S` (8 s) of the send
   phase, in any org. A row that did not start stays planned, and a later tick
   sends it. So a morning of 300 members never fills the send phase, and a
   reminder keeps its 90 s (§5.6). Each tick gives the share to the next org.
9. **The caps.** It counts against no other cap. The key gives at most one a
   day.
10. **The plan phase.** `run_tick` runs the reminder steps of every org first.
    One plan phase and then the send phase follow. So a morning of summaries
    never delays a reminder step of another org. `PLAN_PHASE_S` (10 s) bounds
    the phase, and each tick starts it at the next org. A member with no turn
    waits for the next tick.
    **A long list.** One tick plans `PLAN_BATCH` (100) members of an org, and
    the next tick starts where that batch ended. With Redis down, no read leaves
    a mark, so the same members come back. Then a tick plans `FAULT_BATCH` (20)
    members and writes no mark, so each member gets a turn and the phase keeps
    its time.
11. **The cost.** A quiet tick costs a few statements: one read of the members,
    one set read of the People seed and one read of the keys.
12. **Who.** Each active member who holds `feature:projects`. The org comes from
    the loop and the member from `app_user`, never from input.
13. **The flag.** `DUE_PUSH_ORGS`, a comma list of org ids or `*`, default empty.
    `WEB_PUSH_ENABLED` and `CALENDAR_REMINDERS` must be on too. A SIGHUP reload
    applies a change. A flip in production reaches real people, so it is the
    owner's.

Fences:

- `tests/unit/test_due_day.py` holds the rule. It refuses a new `due_at`
  compare with the clock in the gateway, in any spelling. It also refuses a
  Python compare of a value named `due` with `at` or `now`.
- The same file holds the share of a summary and a list that one member never
  reaches. It names each caller of `apply_task_patch`.
- `tests/unit/test_due_push_r8.py` runs the planner and the SQL on a real
  Postgres. One test ties two routes to the reader's zone.
- `tests/unit/test_email_digest.py` holds the digest's rule.
- `tests/unit/test_projects_recurrence.py` holds the next occurrence.
- `src/lib/taskCard.test.ts` holds the client half.
- `src/app/tasks/lib/duePick.test.ts` holds the date picks.
- `src/lib/pushButtons.test.ts` holds `renotify`.
- `src/lib/shell/saveZone.test.ts` holds the zone save.

## 6. UI and UX

Everything here is inside the one look (`DESIGN_SYSTEM.md`). Colour comes
from the `--cat-1…12` ramp, `src/lib/categorical.ts` and
`src/lib/statusAccent.ts`. No raw palette class.

### 6.1 One composer

- **Drag on an empty slot** draws a range and opens the composer. A drag
  shorter than 15 minutes snaps to 15.
- **A tap on an empty slot** still opens the Gap Filler. It gains one row on
  top, **New at 14:30**, which opens the composer.
- **New** in the app's title bar opens it at the next free half hour.
- The composer is a `Modal.tsx` dialog. A switch at the top reads
  **Task · Event · Reminder**.

| Kind | Fields | Defaults |
|---|---|---|
| Task | Title, project, block, flexible, due date | My personal project, private. The block is the drawn range. Flexible on |
| Event | Title, all day, start and end, repeat, people, location or call link, link to a task, deal or contact, lead time, busy, notes | The drawn range. Busy on. My event lead time |
| Reminder | Title, time, kind, link | The time is the start of the range. Kind `action`. No link makes a standalone reminder (§5.1) |

**Smart defaults.**

- A typed time sets the range.
- A colleague's name, or "with", "meet" or "call", switches to Event and
  adds the person. "Remind" switches to Reminder.
- After the member touches the switch, the text never moves it.
- The title stays when the kind changes.
- The first kind is the kind the member used last. For a new member it is
  Task (Q5).

### 6.2 How each kind looks on the grid

| Kind | Look | What the member can do |
|---|---|---|
| Task block | Filled, with the `--cat-n` of its context, as today | Drag, resize, check off |
| Event | Outlined. A border in the `--cat-n` of its link, or the accent. A surface fill. A people glyph when it has attendees | Drag and resize when I own it. Opens the event sheet |
| External | Hatched. A stripe token on a muted surface, and the provider glyph. No handles | Read only. Opens the sheet with **Open in Google** or **Open in Outlook** |
| Reminder | A pin. A 2 px line across the day column at its minute, and a bell glyph in the gutter. No height. A `due` reminder has the accent. An `unconfirmed` one is muted | Drag moves the time. A click opens the chat with the reminder (§5.7) |

A tentative event has a dashed border. The grid mutes a declined event and
strikes its title. **Amended 2026-11-18 (§8.4 rule 5):** an entry that I have
not accepted (`needs_action` or `tentative`) draws light, with a dashed border
and a light fill. A declined entry hides until "Show declined" is on. The stripe token is new, so it goes into `src/app/globals.css`
and its mirror `lib/theme/themes.ts`, and `themes.test.ts` holds the two.
Look at each kind in light mode, at compact density, under a changed
accent, and beside the Tasks app (CLAUDE.md §4).

### 6.3 The event sheet

- **Fields:** the title, the time and zone, the repeat rule, the people with
  their RSVP, and my RSVP buttons.
- **More fields:** the location, and the call link with **Join**. The links
  to a task, a deal, a contact and the notes. My lead time, busy, and notes.
- **The source line,** for example "From Google Calendar, read only".
- **Actions:** **Prepare notes**, **Send notetaker**, **Make a task from
  this** (it sets `task_id` on the entry), and **Delete** for the owner.
- A change to the guests asks a confirm when the provider will send mail.

### 6.4 The all-day row and Month

- **All-day row.** A strip above the time grid. It holds all-day events,
  holidays from a provider, and a span of days as one bar. More than 2 in a
  day fold to "+3". Task due dates stay as the deadline markers of today.
- **Month.** A day lists its chips: all-day first, then by start. An event
  chip has an outline, a task chip a fill, an external chip a hatch. A
  reminder chip is a bell, a time and a title. "+4 more" opens the Day view.

### 6.5 The other lenses

- **An event never shows in Tasks or Projects.** It is not a task.
- **A task that an open reminder points at** shows a bell glyph and the
  time. It shows in Tasks, and on the Projects card for the member who set
  it. Only that member sees it, because the reminder is private.
- **A task that an event links to** shows a calendar glyph and the event
  time.
- **A standalone reminder** is not a task, so Tasks and Projects do not list
  it. The Calendar lists it, in the grid and in its Reminders panel (RM-5).

### 6.6 The command bar

The bar (D88, D102) picks a job and fills its fields. A job never writes when
it opens (`navigation_shell.md` §5.1).

| Job | Opens | Fields |
|---|---|---|
| `new-event` (new) | `/calendar?do=new-event` | `title`, `start`, `end`, `people` |
| `set-reminder` (built, RX-6) | `/calendar?do=new-reminder` | `title` now. `at` and `task` wait for CE-3 |
| `capture` (exists) | `/tasks?do=capture` | Its description stops at tasks (RX-6). "Reminder" moved to `set-reminder` |

"Meet Sharath 8:30-10:30 tomorrow" picks `new-event` with the title "Meet
Sharath", the times and the person. The composer opens filled. The member
presses **Save**. Both job lists change in one PR:
`routes/shell/intent.py` and `src/lib/shell/registry.ts`.

### 6.7 The web chat and WhatsApp

One assistant (D99), and one tool for each act:

| Tool | Does | Confirm |
|---|---|---|
| `create_event` | Makes an event, with people and links | A web card. On WhatsApp, the WAC-4 buttons |
| `update_event` | Moves, renames or changes the people of an event I own | Same |
| `set_reminder` | Makes a `reminders` row (§5.8). A lead time on an event is `update_event` | §5.8: acts at once, with Undo |
| `my_tasks_list_events` (CE-15) | Reads the events of my calendars in a window: the synced Google and Outlook events and my own events. Read only | None |

**The read tool of CE-15 (task 3463).** `my_tasks_list_events(from_iso, to_iso,
offset, limit)` sits in `skill_my_tasks` beside `my_tasks_list_schedule`. It
joins the `calendar-day` pack. It calls `GET /projects/my/calendar` and reads
the `entries` key. It adds no SQL, no route and no flag.

Since CE-16e (task 5050), the first page also calls `GET /tasks/calendar/invites/new` when the events are on. It lists the invites of unknown senders in a frame of their own, with the host of a call link only.

The member comes from the run binding. The tool takes no member, org or email
argument (R5).

With no `entries` key, the tool answers with one fixed line. The key is absent
when `CALENDAR_EVENTS` is off or the member lacks `feature:tasks`. The line
says that calendar events are not on.

The tool pages with `paged()`, and it refuses a window above the cap. Each
entry names its provider and its `status`. A cancelled entry shows as
cancelled. An all-day entry shows on its one day. A free entry shows as free.

**The text of a stranger (CE-15).** Anyone can send an invite, and the sync
copies its title, place and notes. So the tool returns the title and the
place only, each cut to a set length, inside one `UntrustedFrame` block with
its note first. It never returns notes, the join link or the provider link. A
line that looks like the end of the block inside a title cannot close it. The
tool is `read_only`, `idempotent` and not `open_world`.

**Ruling DECIDED by the owner, 2026-11-16 06:36 UTC (task 3463): mark.** The
read marks the chat as one that holds untrusted input
(`egress.mark_untrusted_answer`). With the mark, each tool that sends data
out asks for the member's card in that chat, for up to 400 days. The twelve
`calendar-day` writes leave the chat only when `HELD_CARD_WRITES_ORGS` is on,
and it is off by default. Without the mark, `fetch_page` runs with no card
after a read of a hostile title. None of the twelve writes asks for a platform card. The day rules and
the calendar settings use a propose-and-confirm step in the chat, and that
step is not a card.

The choice sits in one constant, `EVENTS_MARK_UNTRUSTED`, set to True. `CALENDAR_EVENTS` is one flag for the whole calendar
grid, so its flip waits for this ruling.

`create_personal_task` (with `block_start` and `block_end`) and
`set_my_overlay` stay the tools for a task block. The new tools go into
`skill_projects` beside them, so `test_projects_chat_coverage.py` maps each
route. Each joins `ALLOWED_ACTS` for WhatsApp. A delete stays in the web
app (D-WAC-4). A confirm for an event with guests shows the guest list.

## 7. Shell manifest (R9)

| Field | Value |
|---|---|
| `team` | `personal` |
| `blurb` | "Your time: tasks, events and reminders" |
| `jobs` | `plan-day` (exists), `new-event`, `set-reminder`, `book-appointment` (§13) |
| `search` | None in v1. Later: event titles, as a `calendar` provider |
| `needs` | The calendar kinds of §5.2, and `appointments_today` of §13.8, through the one feed. A refund card and a booking task of §13.5 use the waiting seam and the task store |
| `cards` | None new. Home keeps what it shows |
| `agent` | None. The one assistant serves it (D99) |
| Its own palette, bell, rail or ⌘K handler | None. `src/lib/shell/seams.test.ts` holds this |
| `feature` | `feature:tasks`, as today (D54.1) |

## 8. External calendars

The owner said on 2026-10-13 that Metorite will read Google and Outlook
calendars (`my_day_feed.md` Q3). D54.6 keeps the OAuth credentials an owner
gate.

### 8.1 Read first (CE-10)

1. **Connect in the Calendar app.** `CalendarSettings.tsx` gains **Connect
   Google Calendar** and **Connect Outlook**. The Integrations console lists
   the row and links back (D96.1).
2. **One click for the customer.** Metorite owns the OAuth app. The member
   presses Connect, consents, and is done. No customer configures an app or
   a key.
3. **The row.** `integration_connections` with `owning_app = 'calendar'`,
   `scope_kind = 'member'` and `member_email`. The token is in
   `credentials_encrypted`, never in the environment (D96.3). The email
   app's row stays its own, so a disconnect in one app breaks nothing in
   the other.

   ⚠️ **`calendar_entries.connection_id` has NO cascade** (migration 331,
   the default NO ACTION). A Metorite event that CE-11 wrote out names the
   connection too, so a cascade would delete the member's own events. So
   the disconnect does three steps in one transaction:
   1. Delete the `external` rows of the connection.
   2. On the `metorite` rows of the connection, clear `connection_id`,
      `external_id`, `push_to_provider`, `provider_sync_state` and
      `provider_sync_error`.
   3. Only then delete the connection row, if the disconnect deletes it.

   A delete of a connection that an entry still names fails. An
   organization delete cascades through both tables in one statement, so
   it works. The member purge deletes the entries of the member before it
   deletes any connection. CE-10 must add the calendar connection to the
   purge, after the entries.
4. **The loop.** A 60-second tick with a due check and a lock, after
   `gateway/crm_sync/scheduler.py`. Google uses a sync token. Outlook uses a
   Graph delta query. The window is 30 days back and 180 days ahead.
5. **The rows.** Each instance is an `external` entry, read only. A
   provider's "free" entry has `busy = false`. A cancel sets `status`.
   ⚠️ **Skip an instance whose `recurringEventId` is the `external_id` of a
   `metorite` row on the same connection.** That instance comes from a
   series that Metorite wrote out (CE-11). The unique key of §3.3 does not
   catch it, because the provider gives each instance its own id.
6. **Conflicts.** `block_overlap` and MD-11's `meeting_overlap` read the busy
   external entries. The day planner treats them as fixed.
   BUILT for the planner (CE-20, task 6085): a free, cancelled, declined or
   all-day entry takes no time. Fence: `tests/unit/test_calendar_plan_meetings_r8.py`.
   `block_overlap` reads no entry yet (CE-6).

### 8.1a The build decisions (D215, 2026-11-12)

The owner asked on 2026-11-12 for Google and Outlook sync in both
directions, with the least work for the member. These points bind CE-10,
CE-11 and CE-13.

1. **Scopes (one consent for read and write).** Google asks
   `https://www.googleapis.com/auth/calendar.readonly` and
   `https://www.googleapis.com/auth/calendar.app.created`. The first reads
   every calendar. The second lets Metorite make the calendar "Metorite" and
   write events only into calendars that Metorite made. So Metorite can
   never change the member's own events (CE-11 will need `calendar.events`,
   a later consent). Microsoft asks `Calendars.ReadWrite` and
   `offline_access`. Graph has no narrower write scope, so the Metorite
   code writes only to the "Metorite" calendar. The one exception is CE-19:
   the member's own answer to a meeting. `User.Read` is already in
   `GRAPH_SCOPES`. Never ask a mail scope in the calendar leg.
2. **Incremental consent.** Google: send `include_granted_scopes=true`. The
   calendar grant adds to the Gmail grant. Microsoft: the new grant lists the
   calendar scopes only. The refresh token covers the union.
3. **One redirect URI.** The calendar flow reuses
   `_build_redirect_uri(provider)` in `routes/email/transport/oauth.py`,
   that is `<workbench>/api/email/oauth/{provider}/callback`. The owner
   adds no URI in either console. The state carries its own purpose,
   `calendar.connect`, through the caller-purpose MAC of `signing.py`
   (the precedent is `crm.zoho.connect`). The email callback verifies the
   email state first. When that fails, it verifies the calendar state and
   hands over to the calendar module. It never writes a mailbox for a
   calendar state. The email functions stay unchanged.
4. **A scope check.** The calendar callback refuses a grant that lacks the
   calendar scope, or that has no refresh token. It then redirects with
   `error=scope_missing`.
5. **The connection row.** `integration_connections`, `owning_app =
   'calendar'`, `scope_kind = 'member'`. One row for each member and
   provider. A reconnect updates the row. The sync cursor and the chosen
   calendars live in `provider_meta`.
   **Amended by D267 (owner, 2026-12-10: "yes, allow several Google and
   Outlook calendars per person").** One row for each member, provider and
   ACCOUNT. `account_key` is a generated column. For a calendar row it is
   `provider_meta.account_id`: the Google address, or the Graph user id. For
   every other app it is ''. The unique key adds it (migration 681). The rules:
   - **The cap.** At most 5 accounts for each provider. A row in
     `connected` or `needs_reconnect` counts. A `disconnected` row does not.
   - **Connect.** A consent for a new account adds a row and never
     disconnects another account. A consent for an account that has a row
     refreshes that row. The connect lock key stays
     `calendar.connect:{org}:{member}:{provider}`, so the cap and the first
     account are safe from a race.
   - **Reconnect.** Reconnect on a row sends the row's own address as
     `login_hint`. When the member picks another account there, Metorite
     adds it, and the return URL names the account that still needs a
     reconnect (`calendar_reconnect=<address>`).
   - **Task blocks out.** `push_tasks` is on for the first calendar account
     of a member, over both providers, and off for each later account. A
     row that exists keeps its value.
   - **Duplicates.** One meeting in two or three accounts shows once
     (`_NOT_SECOND_COPY`), on every reader, with or without
     `CALENDAR_INVITES_ORGS`. When the copy that shows goes, the next copy
     shows.
   - **Answers.** Accept and Decline go through the Outlook copy that holds
     the member's attendee seat.
   - **The flag.** `CALENDAR_MULTI_ACCOUNT_ORGS`, default off. Off keeps
     the switch of today: a second account replaces the first.
   The build has four slices, CE-10i-1 to CE-10i-4 (§10). CE-10i-1 adds the
   column and the 6-part index BESIDE the old index, because the code before
   it names the 5-part key in each `ON CONFLICT` (R6). CE-10i-2 drops the
   old index in a later release (migration 712).
   **As built (CE-10i-2).** The address decides a 409 and an offer. The
   account id decides the row of a consent. A flip of the flag to off keeps
   every account. After that, a new account replaces the oldest live one.
   **As built (CE-10i-4).** Of two equal copies, an Outlook copy shows before
   a Google copy, because Metorite can answer it. An answer looks for my seat
   in each Outlook copy of one UID, one instance, one start and one
   organizer. A copy on screen that holds my seat always takes the answer.
   Two invitations to two of my addresses stay two questions: a decline of
   one shows the other.
   `GET /tasks/calendar/connections` answers `multi_account` and
   `account_limit`, so the settings read the cap from the server.
6. **Which calendars.** After consent, Metorite reads every calendar that
   the member owns or may edit, except holiday and birthday calendars and
   the calendar "Metorite". The member may untick a calendar in settings.
   The first sync reads the primary calendar first, so events show fast.
   BUILT (CE-10e): one cursor for each calendar in `provider_meta.sync_cursors`.
   Each synced row names its calendar in `calendar_entries.external_calendar_id`.
   The tick list is "Calendars to show". Fence:
   `tests/unit/test_calendar_all_calendars.py`.
7. **The calendar "Metorite".** At connect, Metorite makes one calendar
   named "Metorite" in the member's Google or Outlook account, when
   `CALENDAR_SYNC_WRITE` is on. Otherwise the loop makes it on the first
   tick after the flip. Its id lives in `provider_meta.metorite_calendar_id`
   of the connection row. The member can hide or remove it in one click, and
   the primary calendar stays clean. The read loop never imports events of
   this calendar as `external` entries. An event that the member makes by
   hand in it is ignored.
8. **Task blocks out (CE-13) and where the provider id lives.** A task with a
   timed block on `pm_task_personal` writes one event into the calendar
   "Metorite". The provider event id lives in a new small table,
   `calendar_task_links`, tenant-scoped (R5), with the key `(organization_id,
   task_id, member_email, connection_id)` and the columns `external_id`,
   `etag`, `provider_updated` and `synced_block_hash`. It is NOT a column of
   `pm_task_personal`, because a member with Google and Outlook has two
   events for one block. It is NOT in `calendar_entries`: a task block is not
   an entry (§0). A new migration adds it (R6, taken at build time). The
   read loop skips an event whose `(connection_id, external_id)` is in this
   table, and routes it to the block instead.
   A move or a resize at the provider moves the block. The newer time wins:
   the provider's `updated` against the block's `updated_at`. An `etag` equal
   to the stored one is our own echo and changes nothing. A done task, or a
   cleared block, deletes the provider event. A delete at the provider
   unschedules the block and keeps the task. Metorite never deletes a task
   because of a provider change.
9. **Defaults of the connect flow.** Connect is a button in the Calendar
   settings and on a first-run card. The write switch (CE-11) is on by
   default for task blocks: one switch, "Show my timed tasks in Google
   Calendar" (or Outlook), on at connect. Connect asks for read and write
   in one consent, so there is no second step. The first sync starts at
   once and shows "Syncing…" until it ends.
   A revoked token shows "Reconnect" and stops the loop for that row.
10. **The guide.** `docs/calendar_connect.md` holds the member steps and the
    admin steps (CE-14). The panel "How to connect" shows the same steps.

11. **Private events (CE-10g, task 5841).** A synced copy (`external`) is
    the owner's alone. No other member sees it, even with a seat on it. The
    attendee arm of `_visible_ids` never matches an `external` row. Fence:
    `tests/unit/test_calendar_private_events_r8.py`. The sync does not read
    Google `visibility` or Outlook `sensitivity` yet. A later lens that
    shows the time of one member to another must read them, and must show
    "Busy" for a private or confidential event.
12. **Reminders of synced events (CE-10g).** A synced event gets no Metorite
    reminder by default. Google and Outlook already remind the member, and a
    second default doubles the alert. A lead time that the member sets by
    hand on the copy (`lead_minutes`, §2) fires through CE-6 `event_soon`,
    when CE-6 ships.
13. **One offer line (CE-10h, task 5908).** The mail sidebar shows one line, "Sync your calendars · Later". The Calendar page says it in its one line of notices (CAL-UX-3). Later is kept in the member pref `calendar_offer_later`. Calendar settings and the mailbox menu keep each offer. Fence: `AlsoSyncCalendar.test.tsx`.

### 8.2 Write with read (CE-11)

D138 (2026-10-29): CE-11 ships beside CE-10, and both providers ship
together. The owner gates of §8.3 still bind the live flips.

- An event made in Metorite, with a connected account, has the switch
  **Also in Google Calendar**. It is on by default when connected.
- Metorite writes the event to the provider. The provider sends the invites.
  The connection goes into `connection_id`, and the provider's id goes into
  `external_id`, on the SAME row. The row keeps `source = 'metorite'`.
  `push_to_provider` names the provider, and `provider_sync_state` records
  `pending`, `sent` or `failed`.
- The sync of CE-10 finds that row by the unique key
  `(organization_id, connection_id, external_id)` of §3.3, and updates it.
  It never inserts an `external` copy of a single event. For a series, the
  rule of §8.1 item 5 skips each instance of the master.
- Task blocks go out as events of the calendar "Metorite" (Q9, D215), not as
  `calendar_entries` rows. §8.1a points 7 and 8 hold the rule.

### 8.3 Owner gates

| Gate | Who | Why |
|---|---|---|
| Add `calendar.readonly` and `calendar.app.created` to the Google consent screen, add the test users, and pass Google's review of the sensitive scope | Owner | Our OAuth app, and our name on the review. Task 3036 holds the steps. In Testing status a refresh token lasts 7 days |
| Add the delegated permission `Calendars.ReadWrite` to the Azure app | Owner | Same. No new redirect URI in either console |
| Enable the Google Calendar API in the Google Cloud project | Owner | Without it every call answers 403 |
| Put the client secrets on the box with `scripts/secrets.sh` | Owner | Live credentials. They exist for mail already |
| Turn `CALENDAR_SYNC_READ` on for a real member | Owner | D54.6 |
| Turn `CALENDAR_SYNC_WRITE` on | Owner | The provider sends mail to real people (CLAUDE.md §3a rule 3) |
| Turn `CALENDAR_RSVP_ORGS` on | Owner | An answer from Metorite sends a reply to a real person, through Microsoft or from the member's mailbox |

### 8.4 Invites in a connected inbox (owner, 2026-11-18)

The owner asked for this on 2026-11-18, in chat. The words are the owner's, so they sit in a block that the linter does not read.

```text
ability for the two way sync, if any of the connected email inboxes shows an
invite for an online call or an event, etc., that should also show up in the
calender, unless that is already synced from an external calendar.

In case it's an event that I have not accepted yet, it should show up as
probably some grayed-out or light UI/UX. That will make the user understand
that that is an event that is not confirmed yet.
```

**What the code does on 2026-11-18.**

- No code reads an invite in a mailbox. No code reads a `text/calendar` part, an `.ics` attachment or a `METHOD` line. The Gmail and Outlook ingestion keep the mail only.
- `calendar_entries` takes the kinds `event` and `external`, and the sources `metorite`, `google` and `outlook` (migration 331, the checks `calendar_entries_kind` and `calendar_entries_source`). So an entry from a mail needs an expand migration.
- No entry keeps the iCalendar UID. The Google provider does not map `iCalUID`, and the Graph provider does not map `iCalUId`. So nothing can match a mailed invite to the same event from a synced calendar.
- The member's own answer to a synced event is not stored. CE-10 maps only the `tentative` status of the event. `calendar_entry_attendees.rsvp` exists (`needs_action`, `accepted`, `tentative`, `declined`), and only CE-9 plans to write it.
- A tentative external entry has a dashed border (`externalLook.ts:16`) and the note "Not confirmed yet." It has no lighter fill.

**The rules.**

1. **Which invites.** The ingestion reads the `text/calendar` part or the `.ics` attachment of a mail in a connected mailbox of the member. It takes `METHOD:REQUEST` (a new or changed invite) and `METHOD:CANCEL`. It takes an invite only when an `ATTENDEE` of it is an address of the member's own mailbox. A shared mailbox adds no event to the calendar of any member.
2. **One private entry.** The invite makes one entry of the member, with the new kind `invite` and the source `email`. The entry keeps the id of the mail, and the member's own attendee row with `rsvp = 'needs_action'`. It keeps the title, the time and zone, the organizer and the place. It keeps the call link (Zoom, Meet or Teams) in `conference_url`. The member cannot move it, because the organizer owns the time.
3. **One event, not two.** Each entry keeps the iCalendar UID. For one instance of a series, it also keeps the `RECURRENCE-ID`. CE-10 writes both from the provider too. For one member, one UID gives one entry on the grid. The synced copy wins, because the provider holds the live state. When the synced copy arrives, it takes the place of the mailed entry and keeps the link to the mail.
4. **Changes and cancels.** A later invite with the same UID and a higher `SEQUENCE` changes the entry. A `CANCEL` marks it cancelled. The grid shows a cancelled entry struck for 24 hours, and then hides it.
5. **Not accepted yet.** An entry whose own answer is `needs_action` or `tentative` draws light: a dashed border and a light fill. The sheet says "You have not accepted this yet." This holds for a mailed invite and for a synced event. An accepted entry draws as normal. A declined entry hides by default, and "Show declined" shows it muted and struck (§6.2).
6. **The answer from the provider.** CE-10 also reads the member's own answer from the provider into the member's attendee row. Google gives it in `attendees[].self` and `responseStatus`, and Graph gives it in `responseStatus.response`. So an accept in Gmail or Outlook draws the entry solid at the next sync.
7. **Accept or decline in Metorite (CE-19).** The sheet has Accept, Maybe and Decline for a synced Outlook meeting. The answer goes through the API of Microsoft. A synced Google meeting links to Google Calendar, because no scope of ours changes an answer there (owner, task 3774, 2026-12-03). That path is task 4998. With no synced calendar, the answer goes later as an iTIP `REPLY` from the member's own mailbox, after one confirm (task 4997). Each path reaches a real person, so the live flip is the owner's.
8. **Invites from strangers.** Anyone can send an invite, and calendar spam is a known attack. Some senders are strangers: not in the org, not in the contacts, and never mailed by the member. Their invites go to a "New invites" list, not onto the grid. Its call link shows its host, and it opens only after a click on **Open link**. The title, the place and the notes are untrusted text. The chat reads them framed (§6.7), and they never become an instruction.
9. **Two-way sync stays as planned.** CE-10 reads Google and Outlook, CE-13 writes task blocks out, and CE-11 writes events out. The owner gates of §8.3 bind each live flip.

**My answer (CE-18, built 2026-12-03).** The sync stores my answer on my attendee row of the synced copy. Google gives it on the attendee with `self`. Graph gives it in `responseStatus.response`. An event that asks me for no answer has no row.

The grid draws an open or a "maybe" answer dashed with the `--external-pending` fill. A button above the grid shows the declined events. It draws only when the window holds one.

- Google sends only my own guest row (`maxAttendees=1`), so a big meeting does not break a read. This is from the Google documents, not from a live account.
- When Google and Outlook both hold one meeting, the copy that I answered best shows. This applies with the invite match on.
- A copy that was stored before CE-18 gets its answer when the provider changes the event.
- The button does not keep its state after a reload.
- The chat read of the calendar does not treat a declined event as free time.
- The owner preview gates the flip of `CALENDAR_SYNC_READ` for this look (D218).

**My answer from Metorite (CE-19, built 2026-12-03).** The chat has no tool for it yet (parity debt of wave P-1, task 5000). `POST /tasks/calendar/entries/{id}/rsvp` answers one synced Outlook meeting of the member.

- The route reads the live event first. A meeting that the member organizes, a cancelled one and a whole series get no reply. The same answer again sends nothing.
- Microsoft sends the reply to the organizer only when the organizer asked for one. The answer covers one date of a series.
- The answer is stored only after Microsoft takes it. A call with no known result stores nothing, and Metorite never sends it again. The words then say to check Outlook.
- A grant with no `Calendars.ReadWrite` asks for a new connection. `CALENDAR_SYNC_WRITE` is not needed.
- Each failure with no reply from Microsoft counts as not known, also a refusal of the network guard before the send.
- A double press in one worker sends one reply. Two gateway workers can each send one.
- The route waits 8 seconds for the read that follows. A read that was already in flight can show the old answer until the next read.
- Outlook usually removes a declined meeting, so the next sync takes it off the grid. No live account has proved this yet.
- A meeting that was stored before CE-18 has no answer row, so it shows no button until Outlook changes it.
- With the invite match on, a Google copy and an Outlook copy with equal answers show the Google one, which has the link only.
- Before the flip: check one live reply and one live decline of an instance.

**My answer to a mailed invite (CE-19b, built 2026-12-04, dark).** `POST /tasks/calendar/invites/{id}/reply` sends one iTIP `REPLY` from the mailbox that received the invite.

- It needs `CALENDAR_RSVP_ORGS` and `CALENDAR_INVITES_ORGS`. It needs no synced calendar. A dispatched run gets 404.
- The reply goes only to the organizer, and only when the organizer also mailed the invite. A mail that names another organizer takes no answer. The address is ASCII only.
- The sheet asks for a confirm that names the address. The request carries that address, and a different stored one sends nothing.
- It answers only my invite on my grid, from a mailbox of mine that is not shared, with no synced copy, and not cancelled. A series invite answers all dates.
- The answer is stored after the mail server takes the mail. A send with no known result stores nothing, and Metorite never sends it again.
- A new `SEQUENCE` of the meeting opens my answer again.
- Two gateway workers can each send one reply, as in CE-19.
- A sent reply that the mailbox keeps in Sent puts the organizer on the list of addresses that the member wrote to (rule 8). The IMAP path saves no copy of its own.
- An invite with no usable `ORGANIZER` line stores its sender as the organizer, so the reply goes to the sender.
- A sender can forge a From line, and Metorite reads no `Authentication-Results`. The flip waits for that question too.
- The reply has no signature. Outlook can drop the `method` of the calendar part. No live mail server has proved any of the three providers.
- Before the flip: send one live reply from each provider to an organizer that the owner controls.
- The chat has no tool for it (parity debt of wave P-1, task 5000).

**How the match works (CE-17, built 2026-12-03).** `acb_common.ical` holds the one normal form of a UID and of a `RECURRENCE-ID`. The match is a rule of the read, and it deletes nothing.

- A single event matches a single event. An instance matches only its instance. An instance whose original start is unknown matches nothing.
- An invite for a whole series hides when the member has any synced copy with its UID.
- A cancelled synced copy hides the invite too. A disconnect brings the invite back.
- A delete at the provider marks the matched invite `cancelled`, when no other synced copy is left. A series invite ends when no copy with its UID is left. A disconnect and the prune of a full read cancel nothing.
- When Google and Outlook both hold one meeting, one copy shows, when the two start together. A live copy wins over a cancelled one. After that the order is fixed. When the starts differ, both show.
- On Outlook, Exchange wraps the UID of a Google or Zoom meeting in its own id. `acb_common.ical` takes it out. No live Graph reply has proved that form yet, so check one before the Outlook flip.

**What CE-16a builds (2026-12-03).** The writer and its read rules.

- `acb_common.invite` reads an `.ics` file or a `text/calendar` part. It is bounded, and it never raises. `gateway.calendar_sync.invites.apply_invite` writes the entry.
- A call link is `https` on Zoom, Meet or Teams only. A named conference property follows the same rule.
- The owner, the address and the shared mark come from the mailbox row. Mail in `SENT`, `DRAFTS`, `TRASH`, `JUNK` or `SPAM` makes no invite.
- A higher `SEQUENCE` wins. In one `SEQUENCE`, a newer `DTSTAMP` wins. A cancel of a whole series takes each date.
- An entry belongs to the address that sent it (`invite_sender`). Only that sender changes or cancels it. Another sender with the same UID makes a second entry, so it never blocks the first. A change that a delegate sends makes a second entry too.
- **One row shows (CE-16k, task 5806, 2026-12-09).** When two trusted senders mail one meeting, the read shows one of my invite rows with one UID, one instance and one organizer. A meeting of another organizer with the same UID shows beside it. The order: a trusted row, then the row that the organizer mailed, then a checked sender (`sender_auth = 'pass'`), then the higher SEQUENCE, then the newer DTSTAMP, then the id. Only a trusted row on the grid hides another. A row of "New invites" that I did not add, a dismissed row and a failed sender never hide one. A cancelled row still hides its twins, so a struck meeting never gives way to a live copy of another sender. The rule is a read rule, and it deletes nothing. A hidden twin cannot be answered, and my answer goes on each hidden twin with no higher SEQUENCE. Fence: `tests/unit/test_calendar_mail_invites.py`.
- The match with a synced copy uses the `ORGANIZER` of the invite. An invite in the list `new` matches only when its organizer mailed it.
- A known address is a member of the org, a contact that a person added, or an address that the member wrote to. When the sender or the organizer is not known, the entry goes to the list `new`. The `entries` key leaves it out.
- A synced copy hides, links or cancels an invite only when both name the same organizer, under that rule. So a stranger's copy with a known UID shows beside the invite, and it changes nothing.
- No `GET /tasks/calendar/entries/{id}` route exists. `PATCH` and `DELETE` answer 404 for an invite.

**What CE-16b builds (2026-12-03).** Gmail mail reaches the writer.

- The sync marks a new mail row that holds a `text/calendar` part, an `application/ics` part or an `.ics` file (migration 609, `email_messages.invite_tries`). A part inside an attached mail does not count.
- After the sync, `email_ingestion.mail_invites` reads the part and calls the writer through the post-sync registry. A cycle reads 20 mails at most, with 2 requests for each. CE-16h changes the order: see below. "Load older" marks its mails too.
- The mark goes only in the transaction that wrote the entry. So a failed write is read again, also after the provider cursor moved. A rate limit counts no try. After 100 failed reads a mail waits.
- A part over 256 KiB, a part that is no invite and a mail that is gone clear the mark.
- An import takes only future events. The mail path makes no new row for a request of one meeting that is over, with one day of margin for an all-day date. A series stays. An old cancel with no stored row keeps a row that no screen draws, so an older request cannot bring the meeting back. A change or a cancel of a stored row still applies.
- A mail in spam, junk, trash or drafts waits. When it leaves that folder, the next cycle reads it.
- With the flag off for the org, no mail is marked and no request goes out. A shared mailbox costs no read. CE-16h reads the mail that arrived before the flip of 2026-12-09, one time.

**What CE-16c builds (2026-12-04).** Outlook mail reaches the same writer.

- The Outlook parse marks a mail that Graph types as `eventMessage` or `eventMessageRequest`. The answer of a guest (`eventMessageResponse`) is not marked.
- The step of CE-16b reads the raw mail with `GET /me/messages/{id}/$value`, one request for each mail. It takes the `text/calendar` part, then an `.ics` part. It does not open an attached mail.
- A raw mail over 2 MiB, or a calendar part over 256 KiB, makes no invite. A rate limit counts no try.
- The tests use recorded replies. Fence: `tests/unit/test_calendar_mail_invites_outlook.py`.

**What CE-16h builds (2026-12-09, task 5781).** The one-time read of the invites that arrived while the flag was off. The owner flipped `CALENDAR_INVITES_ORGS=*` on 2026-12-09 at 06:02 UTC.

- The post-sync step marks the old invite mail of a mailbox one time, under the lock of the mailbox. It takes mail of the last 60 days, received before the flip, with a stored `.ics`, `text/calendar` or `application/ics` file. A shared mailbox and a mailbox made after the flip get no marks. The step sends no request.
- `email_accounts.invite_backfill_at` (migration 661) records the run in the same transaction as the marks. So a second run marks nothing. A mark that waits keeps its count of failed reads.
- The marks go through the same queue and the same writer. So rule 8 holds, and a meeting that is over makes no row.
- The queue reads a fresh mail that was not tried first: 48 hours or newer, the newest first. Then it reads the other marks by failed reads, the newest first. So a fresh invite never waits behind the marks of an import.
- A cancel with no time that finds no row writes nothing, and the writer answers `unmatched`. When an older mail of the mailbox still waits, the step counts one try and keeps the mark. The cancel then sorts after the older mail, which can hold its request.
- The log gives the org, the mailbox and the count of marks. It gives no subject, address or title.
- **Not found by the one-time read.** It finds an invite only by a stored file row. Gmail stores a file only when the part has a name, so a `text/calendar` part with no name (Exchange sends one) is not found. The Graph message list stores no files, so most Outlook invites are not found. CE-16h2 closes the Outlook case. Outlook puts a meeting request on the Outlook calendar, and a calendar connection syncs it. New mail is not affected: the sync marks it from the provider data.

**What CE-16h2 builds (2026-12-09, task 5807).** The one-time Outlook read. The read of CE-16h marks no Outlook mail, because Graph keeps the calendar data of a meeting mail out of the attachments.

- A provider with `list_invite_ids` (Outlook) gets a second one-time read. Its record is `email_accounts.invite_graph_backfill_at` (migration 665). The record of CE-16h stays, so no Gmail mail is marked twice.
- The first transaction only asks whether the read is due. One Graph list then runs with no session open: `/me/messages` in the 60 days before the flip, `$select=id`, at most 40 pages of 500. The `@odata.type` of each item decides, as in the sync.
- A second transaction marks the stored rows with those ids, under the rules of CE-16h: no Sent, Drafts, Junk or Trash mail, no shared mailbox, no row that already waits. It writes the record in the same transaction.
- A 429 or a failure that can pass writes no record, so the next cycle lists again. A 400, 403 or 404 writes the record.
- The log line `sync.invite_backfill ... source=graph listed=N marked=M` gives counts only.
- Fence: `tests/unit/test_calendar_invite_backfill_outlook.py`.

**Open before any flip of `CALENDAR_INVITES_ORGS`.**

- Check one real Graph invite. No test proves that Graph sends `@odata.type` on the message list and on the delta, or that `$value` holds the calendar part (CE-16c).
- A plain mail with an `.ics` file that Exchange did not turn into a meeting mail is not read by Outlook.
- A meeting mail with a file that takes it over 2 MiB makes no invite.
- ~~The parse of a raw mail runs on the loop of the sync. A hostile 2 MiB mail costs about 0.5 s of that loop~~. Closed by CE-16i: the parse runs in a worker thread.
- A move of an Outlook mail changes its id. The sweep gives the same row the new id, and the mark stays. A read of the old id answers 404, which counts one try. A move after the read does not read the mail again.
- A mail that is gone keeps its mark, and it is read 100 times at most.

- A cancel with no time and no row of its own date leaves no memory. So an old mail can bring that date back. A replay of an old cancel of that kind can also strike a date that a newer request restored.
- A cancel from a second sender makes its own cancelled entry. CE-16d decides how the screen draws it.
- A mail service that is not known, and that mails for a host, goes to `new` and matches no synced copy.
- A synced copy that a read stored before CE-16a has no organizer, so its invite shows beside it. A full read of the connection repairs it.
- ~~A sender can forge a From line. Metorite reads no `Authentication-Results` yet~~. CE-16i closes it. A mail that fails the check is a stranger's. A forged mail with no check at all (`none`) still follows the other rules.
- A stranger who copies the UID, the organizer and the start of a meeting can still put a copy that passes the match.
- The demo asks for 2 minutes, and the mail poll is 300 seconds.
- What a disconnect of the mailbox does to its invites.
- The chat has no tool for **Add to calendar** or **Dismiss** (CE-16g, task 5071).
- ~~An added invite of a stranger reaches the calendar read of the chat. Check its framing (§6.7) before the flip~~. Checked by CE-16i: the events read frames the title and the place, and it gives no link.
- An added invite keeps its place when the stranger changes the title or the link. After the Undo toast goes, no act takes it back.
- A dismissed invite stays dismissed when the sender changes it or one date of it. After the Undo toast goes, no act brings it back.
- The chat reads the "New invites" list in `my_tasks_list_events` (CE-16e, task 5050): framed text, and the host of a call link only. A dispatched run reads nothing.
- The list holds 50 invites at most, by start time. Many invites of strangers can push a later one off it.
- A repeating invite shows only its first start until CE-8.
- ~~No index serves `upper(folder)` in the known-address read. So each invite from a stranger can read all the mail of the owner~~. Closed by CE-16i: the read uses `idx_email_messages_account_folder`.
- A title keeps the escape and the right-to-left override characters in the database. CE-16d cleans them on the screen.
- The Outlook sync stores the folder names `junk` and `trash`, which are in the list above. A user folder keeps its own name.
- The mail poll is 300 seconds, so an invite can miss the 2 minutes of the demo.
- ~~A first import or "Load older" can mark more than 1,000 mails. The read takes the oldest first, so a new invite can wait some hours.~~ Closed by CE-16h: fresh mail goes first.
- A mail purge that reads a mailbox again marks its mails again. The writer answers `unchanged`, and the entry can then name a mail row that is gone.

**What CE-16i builds (2026-12-09, task 5782).** The open items of the flip, after the owner flipped the flag for all orgs.

- **The sender check.** The read of a mail keeps its first `Authentication-Results` header. The receiving service writes that header on top, so a header of the sender is never the first one. `email_ingestion.sender_auth` gives one word for the From domain: `pass`, `fail` or `none`. `calendar_entries.sender_auth` keeps it (migration 662).
- `pass`: DMARC passed for the From domain. With no DMARC result, DKIM or SPF passed for a domain that aligns with it.
- `fail`: no aligned pass, and a check says fail, softfail or permerror, or a check passed for another domain. Microsoft `compauth=fail` counts too. The invite is then a stranger's: it goes to "New invites", and the match with a synced copy does not trust it. It never changes or cancels a row of a checked mail, and a forged cancel writes nothing. A checked mail of the same sender takes the row of a forged mail over, whatever the numbers of the forged mail say.
- `none`: no header, or only results that are neither a pass nor a fail. Mail inside one organization often has no check, so the other rules apply.
- The parse drops quoted strings and comments first, because a receiver can echo text of the sender in them. A quote or a comment with no end gives `fail`. A DMARC fail wins over a DMARC pass.
- A Google Workspace with no DKIM key of its own signs with `<domain with dashes>.<date>.gappssmtp.com`. It aligns with the From domain, so a Google Calendar invite of a colleague in such an org gets `pass`. Nobody has verified that Google signs with it only for that domain. The map is not one to one: `a.co.in` and `a-co.in` both give `a-co-in`. So a twin domain can pass when the victim has no DMARC record (owner question on task 5782). A forged mail never takes the choice that I made on another date of the same invite.
- **Speed.** The parse of the raw Outlook mail runs in a worker thread. So do the decode of the Gmail part and the parse of the invite. The bounds stay the same.
- **Order.** CE-16h built it (#4120): fresh mail goes before the marks of an import.
- **The chat.** The events read of the chat frames the title and the place of an added invite, and it gives no link. The "New invites" block gives the host of a call link only (CE-16e).
- **The known-address read** joins the mail by `folder IN ('sent', 'SENT', 'Sent')`. The equality of text is leakproof, so the index serves it under FORCE row level security.
- **Still open.** A check of one real Graph invite. The 50 rows of "New invites". The replay of an old cancel with no time. A forged mail gets `none` only when no check of the receiver passed or failed. Then its known sender still puts it on the grid. Alignment takes any parent domain, not the domain from the public suffix list. A neutral SPF result for the domain of an attacker, with no DKIM and no DMARC, gives `none` at Gmail (owner question on task 5782).

**What CE-16d builds (2026-12-04).** The screen of rules 4 and 8.

- The grid draws a mailed invite. It is light until I accept it, and struck when the organizer cancels it.
- A button "New invites" opens the invites of strangers, from `GET /tasks/calendar/invites/new`. The list is read only. A call link shows its host, and **Open link** opens it.
- The screen removes control and direction characters from a title, a place and a sender.
- Fences: `newInvites.test.ts` and `test_calendar_mail_invites.py`.

**What CE-16f builds (2026-12-04).** The two actions of the list (owner, answer e06980fa on task 4993).

- **Add to calendar** puts the invite on the grid. **Dismiss** removes it from the list and the grid. Neither sends anything to the sender.
- The choice is a new column, `member_choice` (migration 613). `invite_list` stays `new`, so an added stranger still matches no synced copy.
- One route, `POST /tasks/calendar/invites/{id}/choice`, on my own row only. **Undo** on the toast sends `waiting`, and each date of the series waits again.
- Fences: `test_calendar_mail_invites.py` and `newInvites.test.ts`.

**The demo of this rung (task 3775).** A member gets a Zoom invite by mail. It shows on the calendar, light, within 2 minutes, with **Join**. The member accepts it in Gmail. At the next sync it draws solid, and it shows once. The demo needs CE-10 live, so the owner gates of §8.3 come first.

### 8.5 Meetings from Metorite (owner, 2026-12-10, epic 5914)

The owner asked for this on 2026-12-10, in chat. The words are the owner's, so they sit in a block that the linter does not read.

```text
build out the ability to create calendar invites via Metorite as well. Where
either Teams or Google Meet can be done via Metorite so that we don't have to
go to Google or Outlook to actually do that. Figure out what is needed for
doing this and plan that out as well.
```

**What it is.** This is CE-11 of §8.2 for a meeting with guests. The member makes the meeting in Metorite. Metorite writes it to the member's own Google or Outlook calendar. Google or Microsoft makes the call link and sends the invite, from the member's own address. Metorite sends no mail itself (§4.2, D205.2).

**What exists on 2026-12-10.** The event table has `conference_url`, `push_to_provider` and the write-out state (migration 331). The sync reads Meet and Teams links. The writer of task blocks (`task_out.py`) creates a provider event with a safe retry. No route takes guests, no window makes a meeting, and no chat tool makes one.

**The rules.**

1. **The flag.** `CALENDAR_SEND_INVITES_ORGS` is a list of organization ids, or `*`. It is empty by default. A send also needs `CALENDAR_EVENTS`, and `CALENDAR_SYNC_READ` for the member, because only the read flag gives a connection. It does not need `CALENDAR_SYNC_WRITE`, which writes task blocks. With the flag off, `POST /tasks/calendar/entries` refuses `guests`, `connection_id` and a call with 422, and sends no request. 🔴 The flip is the owner's, because an invite reaches a real person.
2. **The body.** `POST /tasks/calendar/entries` takes `guests` (an address and a name, at most 100), `connection_id` and `call`. `call` is `meet`, `teams`, `link` or `none`. `meet` needs a Google account, `teams` needs an Outlook account, and `link` needs `conference_url`. `connection_id` must name a connected calendar account of the caller in the caller's org. Any other id is a 422 with the same text, so the answer does not tell that the row exists. A guest list or a call needs `connection_id`. The caller is always the organizer.
3. **The guests.** Each guest is one attendee row with `role = 'attendee'`, `rsvp = 'needs_action'`, the address in `email` and `member_email` NULL. So a guest row gives nobody the entry (§3.3). An address of a colleague is a guest row too. A colleague view of the entry stays with CE-9. The address of the account that sends is not a guest.
4. **Who presses Send.** A guest comes from the member's own press. Some sessions are not a person: an outside agent, a sandbox or a dispatched run (`agent`, `sandbox` or `run_agent`). Such a request answers 403 when it names a guest, an account or a call. The chat sends a meeting only through a card that the member presses (MEET-4).
5. **The limit.** A member sends at most 50 meetings in 24 hours. The next one answers 429, and nothing is saved.
6. **Save first, then send once.** The route saves the row and its attendee rows with `provider_sync_state = 'pending'`, `push_to_provider`, `push_connection_id` and `call_kind`, and commits. Then it makes ONE provider create, with no database session open. The send reads the token of the `push_connection_id` row by its id. Any other row of the member gives `failed` with `not_connected`. The answer puts `connection_id`, `external_id`, `etag`, `external_url` and the link in `conference_url` on the SAME row, with `sent`. A failure puts `failed` and a short code in `provider_sync_error`, and keeps the event. The answer of the route says `invite_state` and `invite_error`.
   - **The write-back.** In one transaction, it first deletes an `external` row with the same connection and `external_id`. A sync that ran between the create and the write-back can make such a row. Then it updates the row, and only `WHERE push_connection_id` is the same account and the state is still `pending`. When no row matches, it logs `meeting_row_moved` and sends nothing again.
   - **Until MEET-3.** A `PATCH` or a `DELETE` of a row with `push_connection_id` answers 409. Otherwise a delete during the send would leave a live invite that Metorite does not track.
7. **Never two invites.** The client id is a hash of the entry id and the connection id. Google takes it as the event id. Outlook takes it as the `transactionId`, and a repeat answers with the event that the first create made. **Try again** (`POST /tasks/calendar/entries/{id}/send`) takes a `failed` row, or a `pending` row older than 2 minutes, under the row lock. For Google it first reads the event with the client id, and adopts it when it exists. A 409 on a Google create also adopts the event. So a lost answer never sends a second invite.
   - Google keeps the id of a deleted event as a cancelled event. The send never adopts it, and writes `failed` with `deleted_at_provider`.
   - Try again answers 404 when the flag is off or the row is not mine, and 403 for an outside agent, a sandbox or a dispatched run. It does not count toward the limit of rule 5.
8. **Google.** The connect asks `calendar.events.owned` too, but only for an org that the flag names. The event goes to the calendar `primary` of the account, never to the calendar "Metorite". The create sends `conferenceDataVersion=1` and `sendUpdates=all`. For Meet it also sends `conferenceData.createRequest` of type `hangoutsMeet`. A Meet link can come a moment later. The send reads the event again, at most 3 times, 1 second apart. The next sync fills an empty `conference_url`. A grant without the scope answers `needs_permission` before any request. The window then offers one press to connect again.
9. **Outlook.** The event goes to the default calendar (`/me/events`), never to "Metorite". A Teams call sends `isOnlineMeeting = true` and `onlineMeetingProvider = teamsForBusiness`. The send first reads `allowedOnlineMeetingProviders` of the default calendar. An account with no Teams answers `no_teams` before any invite goes. `Calendars.ReadWrite` is already in the grant, so Outlook needs no new consent.
10. **No second copy.** The sync finds the sent row by the unique key of §3.3 and makes no `external` copy. It keeps the fields of the row, and fills only an empty `conference_url`. A series follows §8.1 item 5.
11. **What an account can do.** `GET /tasks/calendar/connections/{id}/send-options` answers `calls` (`meet` or `teams`), `needs_permission` and `no_teams`, for the window. It answers 404 with the flag off, and for an account of another member.
12. **A disconnect.** Step 2 of §8.1 item 3 also finds a row by `push_connection_id`, because a waiting row has no `connection_id`. It clears `push_connection_id` and `call_kind`. So the delete of a connection never fails on a meeting.

**Change or cancel (MEET-3, task 5917).** These rules replace the 409 of rule 6 for a sent meeting. Each one holds only with the flag on for the org, and only for a person (rule 4). The spec-auditor's eight fixes of 2026-12-10 are in this text.

13. **What a change is.** A `PATCH` of my meeting (a row with `push_connection_id`) can change the title, the time, the place, the notes and `guests`. `guests` is the whole new list, with the checks of rules 2 and 3. A `PATCH` that names `connection_id`, `call`, `status`, `recurrence` or `series_id` answers 422. A change to a meeting that never left (rule 6, `NOTHING_SENT`) or that the provider cancelled stays a plain change of the row, as in MEET-1. **With the flag off**, a `PATCH` or a `DELETE` of a row with `push_connection_id` answers 409, as rule 6 says, and nothing changes.
14. **Save first, then send once.** The route saves the change under the row lock, sets `provider_sync_state = 'pending'` and `updated_at = now()`, and commits. Then it makes the send, with no database session open. **A route starts a send only when it moved the row from a state that is not `pending`.** A send that was already `pending` when the change came finds the change at its write-back (rule 15).
15. **One send, and the last change wins.** The send reads the row and picks the act. No `external_id` is a create, `cancelled` is a cancel, and any other row is an update. **A row with an `external_id` never creates.** Each write-back stores the new `etag`, and sets `sent` only `WHERE updated_at` is still the value that the send read. The write that sets `sent` moves `updated_at`. Only the `etag` write of a moved row keeps it. The write-back of a create (MEET-1 `_SENT_SQL`) also matches `updated_at`. When the row moved, the send reads the row again and makes the next act, at most 3 rounds. After the third round the row stays `pending`, and Try again takes it after 2 minutes. So two fast changes end on the last one, in order.
16. **The etag.** An update sends the stored `etag` as `If-Match`. Google answers 412 when the event changed at the provider. Graph answers 412, or 409 `ErrorIrresolvableConflict`, and both mean the same. On either, the send reads the event again and compares **the fields**: the title, the start and the end (instants in UTC, or dates), the place, and the set of guest addresses in lower case without the sender's address. The notes are not a field, because Graph cuts them and a Teams meeting adds join text.
   - The provider fields and the **full hash** equal those of the row. The send stores the new `etag`, sets `sent`, and sends nothing. That is the retry after a lost answer. The full hash covers the fields, the notes and the member's own link. A second private property holds it (`metoriteSent`). When only the notes or the link differ, the send sends once more.
   - The provider event carries the hash of the fields that Metorite sent last (a private extended property: Google `extendedProperties.private`, Graph a single-value extended property), and that hash equals the hash of the provider fields. Only a guest's answer changed. The send sends once more with the new `etag`.
   - Any other result: the provider wins. The send writes the provider fields to the row (the title through `clean_title`, and the other time pair cleared), and sets `failed` with `changed_at_provider`. It never overwrites in silence.
   - A known limit (review of 2026-12-10, P2). A sync that read a cut guest list keeps the old `etag` (rule 20). So the first edit in Metorite after a change at Google gets `changed_at_provider` once, and the member makes the edit again. The second edit goes. MEET-6 can store the provider's hash on the row to remove this step.
   - Each create and update writes that hash. The Google read (`EVENT_FIELDS` and `parse_event`) now reads `attendees(email)` and the private property, because `RemoteEvent` has no guests today.
   - An update that gets 404 or 410 writes `cancelled` and `sent`, as `_CANCEL_SENT_SQL` does.
   - A Try again reads the event first. When the provider still holds the `etag` of the row, nothing changed there. The update then goes with that `etag`, and the send makes no compare.
   - After `changed_at_provider`, the row holds the provider fields and the provider `etag`. The next change of the member sends with `If-Match` and makes no read first. So the old hash at the provider does not win again.
17. **The mail.** The update and the delete go to the event on `primary` (Google, `MEETING_CALENDAR`) or `/me/events/{id}` (Graph), never through `upsert_event` or `delete_event`, which send `sendUpdates=none`. Google gets `sendUpdates=all`. Graph sends the update to each attendee by itself. The provider tells a removed guest. Metorite sends no mail.
18. **A cancel.** A `DELETE` of my sent meeting sets `status = 'cancelled'`, `provider_sync_state = 'pending'` and `updated_at = now()`, and commits. The send then makes ONE cancel, with no `If-Match`: Google `DELETE` with `sendUpdates=all`, Graph `DELETE /me/events/{id}`, which sends the cancel to each attendee. A 404 or 410 means that it is already gone. On success the send deletes the row, in a new session, only `WHERE updated_at` matches. When the cancel fails, the row stays, `cancelled` and `failed`, so the member sees **Try again**. The read draws a cancelled meeting struck while its cancel waits or failed, as CE-16d does.
   - A meeting that the provider cancelled (`sent`) is not drawn.
   - A row with no provider id comes here only when its create can have landed. The route deletes a send that never left (`NOTHING_SENT`) as a plain event. Google then always finds the event by its client id, and cancels it.
   - Graph has no read by client id. The row stays `cancelled` and `failed` with `cancel_at_provider`. The window says "Cancel this meeting in Outlook too. Metorite could not find it there." A `DELETE` of that row then removes it.
19. **Try again.** `POST /tasks/calendar/entries/{id}/send` (rule 7) takes a failed or stuck change or cancel too. It runs the send of rule 15 on the state of the row now.
20. **The sync wins by its etag.** A sent meeting with `provider_sync_state = 'sent'` and an `etag` that differs from the provider's takes the provider fields of rule 16, and the provider's `etag`. It does not copy the notes. **A row with `push_connection_id` that is `pending` or `failed` keeps its fields, its `etag` and its `updated_at`: the sync skips it**, and the `If-Match` of its send decides. Rule 10 still holds for a new copy.
   - **A cut guest list.** The Google sync reads with `maxAttendees`, so the answer can omit the guests (`attendeesOmitted`). A sent meeting then takes the title, the time and the place, but keeps its guests and its OLD `etag`. Its next update gets 412 and reads the whole event, so the provider wins a guest change. A row with no changed field is not written again.
   - **A read older than the row.** The sync skips a sent meeting that changed after the read started. The compare has no slack. A read that started after the write holds a real change, and the next incremental read does not list it again.
   - Both cases still take a new link and a cancel at the provider.
21. **The confirm.** The window says who gets mail before anything goes. A change reads "Tell 3 people about the new time?" (or "the change"), with **Send update** and **Keep as it was**. A cancel reads **Cancel and tell 3 people**. The number counts the guests before and after the change, each once. A drag of a meeting on the grid asks the same confirm, and goes back on **Keep as it was**. The edit opens the New event window of MEET-2 with the values in it. The account and the call show as plain text there.
22. **Carried from the MEET-1 review.** A prune by a full read of the provider also cancels a sent meeting that the provider no longer has (the same `_CANCEL_SENT_SQL`), and never deletes it.

**Known gaps after MEET-3 (reviewer notes, for MEET-6).**

- Graph `update_meeting` sends the notes in the body when they are not empty. A new body can drop the Teams join block from the update mail. MEET-3 stops an empty body. To send the body only when the notes changed needs the notes of the last send: MEET-6 does it.
- A date edit of a multi-day all-day meeting makes it one day. The edit window takes one date. MEET-6 keeps the span.

**Not in MEET-1.** A change or a cancel (MEET-3). A meeting that repeats: the route answers 422. A colleague view of the meeting (CE-9). The guests' answers (MEET-6). The chat (MEET-4). A window (MEET-2).

**The code.** `routes/tasks/entries.py` (the body, the checks, Try again), `routes/tasks/meeting_send.py` (rule 11), `calendar_sync/meetings.py` (the send), `calendar_sync/{google,outlook,outlook_graph,provider,connections,writer,flags}.py`, and migration 699.

**Verify.** `bash scripts/dev_db.sh`, then `eval "$(bash scripts/dev_db.sh --export)"`, then `uv run pytest tests/unit/test_calendar_sync_write.py tests/unit/test_calendar_entries_r8.py tests/unit/test_calendar_sync_read.py tests/unit/test_calendar_sync_read_outlook.py tests/unit/test_calendar_sync_tasks.py tests/unit/test_calendar_sync_google_out.py tests/unit/test_calendar_sync_outlook_out.py`.

**The owner's steps before the demo.** Add `calendar.events.owned` to the Google consent screen, and pass Google's review of this sensitive scope. Press Connect once more on each Google calendar. Approve the flag flip at the demo (MEET-D1, task 5918).

**The rows.** Each row ships dark behind `CALENDAR_SEND_INVITES_ORGS`.

| Row | Task | Gate | Scope | Accept | Fence (R7) |
|---|---|---|---|---|---|
| **MEET-1** The send | 5915 | HIGH, dark. Migration 699 (R1, R6) | Rules 1 to 12, server only | With recorded answers, one create gives one provider event and one row. A retry after a lost answer gives no second event. Another member's `connection_id` is a 422. The flag off sends no request and takes no guests | `tests/unit/test_calendar_sync_write.py` (new, with R8) |
| **MEET-2** The New event window — ✅ **BUILT 2026-12-10, dark** | 5916 | STANDARD UI, owner preview | The Event part of the composer of §6.1: title, time, guests, call, and the account to send from | Vitest for each state. The keyboard alone makes a meeting | Vitest in `src/app/calendar`, and a visual review |
| **MEET-3** Change or cancel — ✅ **BUILT 2026-12-10, dark** | 5917 | HIGH, dark. After MEET-1 and MEET-2 | Rules 13 to 22: a move, a new title, a guest added or removed, and a cancel, after one confirm that names who gets mail | One change sends one update. Two fast changes end on the last one. A cancel hides the event and its provider copy. A guest's answer does not lose an edit. Only the owner changes it. The flag off sends nothing | `tests/unit/test_calendar_sync_write.py` (R8): with the fix round, `test_r8_after_the_provider_won_the_next_change_sends_once`, `test_r8_a_notes_only_change_after_an_answer_still_goes`, `test_r8_a_guest_change_behind_a_cut_list_is_never_overwritten`, `test_r8_a_read_older_than_the_last_write_changes_nothing`, `test_r8_a_cancel_during_a_lost_create_finds_the_event_and_cancels_it` and `test_r8_an_outlook_cancel_with_no_provider_id_keeps_the_row_and_says_so`, `test_r8_a_move_in_google_behind_a_cut_list_shows_and_keeps_the_old_etag` and `test_r8_a_read_soon_after_a_send_still_takes_a_real_change`. Vitest in `src/app/calendar` (`lib/meetingChange.test.ts`) |
| **MEET-D1** Rung 1 demo | 5918 | 🔴 Owner | One Google Meet and one Teams meeting from Metorite on production | A guest joins each | — |
| **MEET-4** The chat sets up a meeting | 5919 | HIGH, dark. After MEET-D1 | One card, and one press sends | The chat sends nothing without the press | To be named in its PR |
| **MEET-5** Schedule a meeting from an email, a contact, a deal or a task | 5920 | STANDARD UI | The window opens with the people filled in | Vitest | Vitest |
| **MEET-D2** Rung 2 demo | 5921 | 🔴 Owner | The chat and an email make a meeting on production | — | — |
| **MEET-6** Who said yes, and a free time | 5922 | STANDARD | Guests' answers on the meeting, Accept for Google (task 4998), and free slots from my own calendars | To be named in its row | To be named in its PR |

## 9. Flags

Every flag is OFF by default. Off gives today's behaviour.

| Flag | Where | Ticket | Off means |
|---|---|---|---|
| `CALENDAR_LEAD_TIME` | Gateway | CE-1, CE-6 | The fixed 30 minutes |
| `CALENDAR_REMINDERS` | Gateway. As for web push, the client has no flag of its own: RM-5 draws reminders only when the reminder routes answer | RM-1 to RM-5 | The reminder routes answer 404. No loop, no cards, no tools, no pins. `/version` carries `calendar_reminders` |
| `WEB_PUSH_ENABLED` | Gateway. The client has no flag of its own: the Notifications section shows only when `/push/public-key` answers | PN-1, RE-9 | Every `/push` route answers 404, so the section draws nothing, and nothing registers or sends. ✅ ON for every org is approved (D114.8) |
| `DUE_PUSH_ORGS` | Gateway, a per-org list, or `*` | RX-5 (§5.11) | No morning summary of due tasks. 🔴 A production flip is the owner's |
| `PUSH_PROMPT_ORGS` | Gateway, a per-org list. The client reads `prompt` in the `/push/public-key` answer | OB-8 (§10.4) | The chat shows no sheet that asks a phone member to turn on notifications |
| `PUSH_INTERRUPTS_ORGS` | Gateway, a per-org list, or `*`. The client reads `interrupts` in the `/push/public-key` answer | PUSH-ASK (§10.5) | An agent question, a decision, an assignment and a mention make only a bell row and a Needs-you item. The desktop chat shows no card, and the account menu shows no push column. 🔴 A production flip is the owner's: it reaches a real person |
| `NEXT_PUBLIC_CALENDAR_COMPOSER` | Control plane | CE-3 | No drag to draw. The Gap Filler as today |
| `CALENDAR_EVENTS` and `NEXT_PUBLIC_CALENDAR_EVENTS` | Both. `events_enabled()` in `routes/tasks/entries.py` is the one reader of the gateway flag. CE-5 reads the client flag | CE-4 to CE-9, CE-12 | No events. Each `/tasks/calendar/entries` route answers 404, and the read has no `entries` key. `/version` carries `calendar_events` |
| `CALENDAR_SYNC_READ` | Gateway | CE-10 | No sync. 🔴 Owner flip |
| `CALENDAR_SYNC_WRITE` | Gateway | CE-11 | No write-out. 🔴 Owner flip |
| `CALENDAR_INVITES_ORGS` | Gateway, a per-org list, or `*` | CE-16, CE-17 | No invite is read from a mailbox, and no UID match runs |
| `CALENDAR_RSVP_ORGS` | Gateway, a per-org list. A synced meeting also needs `CALENDAR_SYNC_READ`. A mailed invite also needs `CALENDAR_INVITES_ORGS` | CE-19, CE-19b | The sheet shows no Accept, Maybe or Decline, and the routes answer 404. 🔴 Owner flip: a reply reaches a real person |
| `CALENDAR_MULTI_ACCOUNT_ORGS` | Gateway, a per-org list, or `*`. It also needs `CALENDAR_SYNC_READ` | CE-10i-2 to CE-10i-4 (§8.1a point 5) | A second Google or Outlook account replaces the first. 🔴 Owner flip |
| `CALENDAR_SEND_INVITES_ORGS` | Gateway, a per-org list, or `*`. A send also needs `CALENDAR_EVENTS` and `CALENDAR_SYNC_READ` | MEET-1 to MEET-6 (§8.5) | The entry routes refuse guests, an account and a call, and no invite goes. The connect asks no new Google scope. 🔴 Owner flip: an invite reaches a real person |

**The UID needs no invites flag (CE-17).** The sync of CE-10 stores the UID and
the `RECURRENCE-ID` of each copy under `CALENDAR_SYNC_READ`. Nothing that a
member sees changes. A copy that was left empty would miss the match at the
flip. The match, the link to the mail and the cancel of a deleted invite need
`CALENDAR_INVITES_ORGS`.

## 10. Tickets

Take each migration number at build time and check it again at merge (R1).
Each ticket ships dark behind its flag (§9). "No change" means the ticket
needs no decision change.

| Ticket | Gate and order | Scope | Accept | Fence (R7) |
|---|---|---|---|---|
| **CE-0** The owner's decisions — ✅ **DECIDED 2026-10-29 (D138)** | 🔴 OWNER | Answer Q1 to Q10 of §11. Mint the board row. Record the amendments the owner accepts | `work_plan.md` §3 holds the decision | — |
| **CE-1** Lead time on a task block | AGENT-SAFE. No change | `pm_task_personal.lead_minutes`. `user_settings.block_lead_minutes` and `event_lead_minutes`. `feed.py` reads the lead, not `SOON`. The block menu sets it | A lead of 10 gives `block_soon` 10 minutes before the start. No lead gives 30. The flag off gives 30 for every block | `tests/unit/test_calendar_lead_time.py` (R8, new) and `test_shell_feed.py` |
| ~~**CE-2**~~ | **REPLACED by WS-66 (§10.1), D114** | — | — | — |
| **CE-3** The composer and drag to draw | AGENT-SAFE. No change | The composer of §6.1 with Task and Reminder. Event shows only with `NEXT_PUBLIC_CALENDAR_EVENTS`. Drag to draw in `TimeGrid.tsx`. The **New at…** row in the Gap Filler | A drag from 14:00 to 15:00 makes a private task with that block in one save. Esc saves nothing. The keyboard alone can do it | `components/Composer.test.tsx` (new), the conformance suite, `src/lib/shell/seams.test.ts`, and a visual review |
| **CE-4** The event store — ✅ **BUILT 2026-10-31, dark** (migration 331) | AGENT-SAFE after CE-0 Q1 | The two tables of §3.3. `POST`, `PATCH` and `DELETE` on `/tasks/calendar/entries` (`routes/tasks/entries.py`, under the `feature:tasks` router). The `entries` key of the read of §3.4. The member purge deletes the member's entries and seats. CE-4 writes ONE attendee row: the organizer row of the owner. The body takes no attendees. Attendee input, invite cards and RSVP belong to CE-9 | I see my entries. A colleague who is not an attendee sees none. Org B sees no row of org A. The flag off gives today's read. A PATCH or a DELETE of another member's entry, or of an `external` entry, answers 404 and changes nothing. A naive time is 422. A purged member leaves no entry. An all-day entry returns the same dates in every `tz` | `tests/unit/test_calendar_entries_r8.py` (R8, two orgs, M1 to M7), `test_admin_member_purge.py`, `test_tenant_coverage.py`, `test_tenancy_boundary.py` and `test_db_engine_seam.py` |
| **CE-5** Events in the UI | AGENT-SAFE after CE-3, CE-4 | The Event kind, the looks of §6.2, the sheet of §6.3, the all-day row and Month of §6.4 | No event shows in Tasks or Projects. An all-day event keeps its date in every zone | Vitest for the composer, `MonthGrid` and the all-day row, and `themes.test.ts` |
| **CE-6** Event lead time and conflicts | AGENT-SAFE after CE-1, CE-4 | `event_soon` with class `interrupt`. `block_overlap` reads busy entries | A lead of 10 gives `event_soon` 10 minutes before. A free entry gives no overlap | `test_calendar_lead_time.py` and `test_shell_feed_r8.py` |
| ~~**CE-7a**~~ | **REPLACED by RM-3 and RM-9 (§10.1), D114** | — | — | — |
| **CE-7b** The event tools and job | AGENT-SAFE after CE-4 | `create_event`, `update_event`, `set_reminder` on an event. The `new-event` job | "Meet Sharath 8:30-10:30 tomorrow" opens a filled composer. The chat makes the event after one confirm | The three tests of CE-7a |
| **CE-8** Repeat rules | AGENT-SAFE after CE-4 | `recurrence`, `series_id`, `original_start`, expanded in the window. "This event" or "all events" on a change | A weekly 09:00 event in `Asia/Kolkata` stays at 09:00 in that zone. A cancelled instance does not show | `tests/unit/test_calendar_recurrence.py` (new), with a zone that changes its clock |
| **CE-9** Colleagues on an event | AGENT-SAFE after CE-0 Q2, CE-4 | Attendee input: the rows with `member_email` and the guest rows. CE-4 writes only the organizer row, and its read already applies the rule of §4.1. `event_invite` with RSVP in place (D101) | An attendee sees the event. A colleague who is not one does not. Decline writes `rsvp` and mutes the entry | `test_calendar_entries_r8.py`, the visibility cases |
| **CE-10** Read Google and Outlook | 🔴 OWNER-GATE for §8.3. The code is AGENT-SAFE after CE-0 Q1, Q6, CE-4 | §8.1, and the provider of MD-11 | With recorded replies, a sync writes each instance once, and a second sync adds nothing. A disconnect deletes the rows of that connection | `tests/unit/test_calendar_sync_read.py` (R8, new) and the loop in `test_db_engine_seam.py` |
| **CE-10a** Google read, and the shared sync core | 🔴 OWNER-GATE for the live flip (§8.3). The code is AGENT-SAFE | §8.1 and §8.1a: the connect leg, the calendar row, the 60-second loop, the row writer and the Google provider | With recorded replies, a sync writes each instance once, and a second sync adds nothing. A disconnect removes the rows of that connection. A calendar state never writes a mailbox | `tests/unit/test_calendar_sync_read.py` (R8, new) and the loop in `test_db_engine_seam.py` |
| **CE-10b** Outlook read | As CE-10a. After the core of CE-10a | The Graph provider on the same core: a delta query for each calendar | As CE-10a, with recorded Graph replies, and an `@removed` item sets `cancelled` | `test_calendar_sync_read.py` |
| **CE-10c** The connect UI and the help panel | AGENT-SAFE, dark | **Connect Google Calendar** and **Connect Outlook** in `CalendarSettings.tsx`, the states "Syncing…" and "Reconnect", the calendar ticks, and the panel "How to connect" that links `docs/calendar_connect.md` | A member connects from the settings in one click. A revoked token shows "Reconnect". The panel shows the member steps | Vitest for the settings and the panel, and a visual review |
| **CE-10i-1** The account key, the expand (task 5910) | HIGH, no visible change. A migration on a shared credentials table (R1, R6) | Migration 681: the generated column `account_key` and the index `integration_connections_account_live_idx` beside the old index. The three `ON CONFLICT` targets of `connections/store.py` name the 6 parts. The callback writes a consent into the row that exists, by id (`store.save_credential_by_id`) | As the NOBYPASSRLS role: the upsert of the code before 681 still runs. The key is the account for a calendar row and '' for each other app. Another app keeps one row. A second calendar row is still refused. A consent for another account keeps one row with its id. Org A reads no key of org B | `tests/unit/test_calendar_account_key_r8.py` (R8, new) and `test_calendar_push_tasks.py` |
| **CE-10i-2** The contract and the backend (task 5924) — ✅ **BUILT 2026-12-11, dark** (migration 712) | HIGH, dark behind `CALENDAR_MULTI_ACCOUNT_ORGS`. 🔴 OWNER-GATE for the flip. Merge only when CE-10i-1 serves on production and on Aroh | A migration drops `integration_connections_one_live_idx` (never edit 245). `_KEY_WHERE` adds `account_key`. The token read, the purge and the disconnect go by id. Connect adds or refreshes by account, under the lock, with the cap. `push_tasks` off for a later account. The 409 `already_connected` per address. Offers per address | Two Outlook rows of one member. Another app still refuses two. Connecting B leaves the events, the cursors and the token of A unchanged. Disconnecting B deletes only the events of B. Org and colleague isolation holds. The code of CE-10i-1 runs on the new schema | `test_calendar_multi_account_r8.py`, `test_calendar_account_key_r8.py`, `test_calendar_mailbox_offers.py`, `test_crm_connection_r8.py` and a ladder fence: no `one_live_idx` after the last migration |
| **CE-10i-3** The settings UI for several accounts (task 5925) — ✅ **BUILT 2026-12-11, dark** | STANDARD UI, one app, owner preview. After CE-10i-2 | `CalendarConnections.tsx`: one row for each address, the items "Another Google calendar" and "Another Outlook calendar" of the menu "Add a calendar" under the cap (that press sends no `login_hint`, so the provider asks which account), a Disconnect confirm that names the address, Reconnect with the row's address as `login_hint`, and the notice for `calendar_reconnect`. `CalendarConnectionsGroup.tsx` shows the address | A member with two Outlook accounts sees two rows by address. At 5 accounts the add button goes. The confirm names the address | Vitest for the four states, and a visual review |
| **CE-10i-4** One meeting in several accounts, and the answer path (task 5926) — ✅ **BUILT 2026-12-11** | STANDARD. After CE-10i-2 | `_NOT_SECOND_COPY` on every reader, with or without `CALENDAR_INVITES_ORGS`. `_answer` uses the Outlook copy that holds the member's seat | One meeting in two Outlook accounts, and in three accounts, shows once. When that copy goes, the next copy shows. Accept goes through the account of the seat | `test_calendar_uid_match_r8.py` and `test_calendar_rsvp_reply.py` |
| **CE-5a** External entries on the grid | AGENT-SAFE, dark | The read-only look of an `external` entry on the grid (§6.2) | An external entry shows in its time, locked, with the provider mark. A busy one counts in the overlap | Vitest for the grid, and a visual review |
| **CE-13** Tasks out, two ways | 🔴 OWNER-GATE for the live flip (§8.3). After CE-10a | §8.1a points 7 and 8: the calendar "Metorite", the table `calendar_task_links`, the writer, and the return path | A scheduled task block makes one provider event in "Metorite". A move at the provider moves the block. A delete at the provider unschedules the block and keeps the task. A done task deletes the event. The flag off sends no request | `tests/unit/test_calendar_sync_tasks.py` (R8, new) |
| **CE-14** The setup guide | AGENT-SAFE | `docs/calendar_connect.md` (§8.1a point 10) | A member can connect each of the four account types from the text alone | `ste-lint` on the file |
| **CE-11** Write events to the provider | 🔴 OWNER-GATE (§8.3). After CE-10 | §8.2 | The flag off sends no request. One event makes one provider event, and the next sync makes no copy | `tests/unit/test_calendar_sync_write.py` (new) |
| **CE-12** Notes meetings | AGENT-SAFE after CE-4 | `meeting_id`. **Prepare notes** and **Send notetaker**. The "Coming up" band reads entries | Prepare notes twice opens one `meeting` row. A moved event moves the band | `tests/unit/test_calendar_meeting_link.py` (new) |
| **CE-15** The chat reads the events (task 3463, CHAT-REACH-1) | AGENT-SAFE to build, dark. The live effect needs `CALENDAR_EVENTS` and `feature:tasks`, an enforcement-flip, and D218 adds the owner preview. The untrusted-text ruling is decided: the read marks the chat | §6.7: one read tool `my_tasks_list_events` in `skill_my_tasks`, in the `calendar-day` pack. It reads the `entries` key of `GET /projects/my/calendar`. No SQL, no route, no flag | "What is on my calendar" lists the synced Google and Outlook events with the provider of each. With no `entries` key the tool gives one fixed line and sends one request. The titles and places sit in one `UntrustedFrame` block, and notes and links never show. The tool has no identity argument. The tool refuses a window above the cap. The pack holds 17 tools (20 since P-1a, task 3112). P-1c (task 3923) adds no tool to it | `tests/unit/test_calendar_day_pack.py`, `test_calendar_day_held.py`, `test_pack_requests.py`, `test_studio_split_matrix.py`, `test_connector_chat_reach.py`, `test_read_tool_paging.py`, and a new `tests/unit/test_calendar_events_tool.py` |
| **CE-16** Invites from a connected inbox (task 3772) | AGENT-SAFE, dark. After CE-4 and CE-17 | §8.4 rules 1, 2, 4 and 8: read the `text/calendar` part or the `.ics` attachment in the Gmail and Outlook ingestion. Write the `invite` entry with the source `email`. Change it by `SEQUENCE`, cancel it, and put a stranger's invite in "New invites" | A mailed invite to the member shows on the grid within 2 minutes, with its call link. A later change moves it, and a cancel strikes it. An invite in a shared mailbox adds nothing. A stranger's invite shows only in "New invites". A long or hostile field is cut and framed | `tests/unit/test_calendar_mail_invites.py` (R8, new), with recorded Gmail and Graph mails |
| **CE-16a** The invite parser, the writer and the read rules (task 3772) | HIGH, dark. A migration (R1, R6): the organizer, the sequence, the stamp, the list, the cancel time and the mailbox of an invite, and one unique index | §8.4 rules 1, 2, 4 and 8, with no mail caller | A request that names my mailbox makes one private entry with its call link, and a replay adds none. A higher sequence moves it. A cancel strikes it, and it hides after 24 hours. A shared mailbox, or an invite that does not name me, adds nothing. A stranger's invite is not in `entries`. A stranger's synced copy with the same UID hides and cancels nothing. Another sender changes and blocks nothing. Org B sees nothing of org A. With the flag off, the writer writes nothing | `tests/unit/test_calendar_mail_invites.py` (R8) |
| **CE-16b** Gmail invites into the writer (task 4991) | HIGH, dark. After CE-16a. ✅ **BUILT 2026-12-03, dark.** Migration 609 | The text/calendar part or the `.ics` in the Gmail ingestion, with a post-sync hook | A recorded Gmail invite makes one entry, a replay adds none, and a failed write is not lost | `tests/unit/test_calendar_mail_invites_gmail.py` |
| **CE-16c** Outlook invites into the writer (task 4992) | HIGH, dark. After CE-16b. ✅ **BUILT 2026-12-04, dark** | The calendar part of an `eventMessage` in the Outlook ingestion | A recorded Outlook invite makes one entry, and its UID matches the synced copy | `tests/unit/test_calendar_mail_invites_outlook.py` (new) |
| **CE-16d** Invites on the grid and the "New invites" list (task 4993) | STANDARD UI, owner preview. After CE-16a. ✅ **BUILT 2026-12-04, dark** | Rules 4 and 8 on the screen | A mailed invite shows on the grid, a cancelled one shows struck, and a stranger's invite shows only in "New invites" | `vitest` in `src/app/calendar` and the visual review |
| **CE-17** One event across sources (the UID) (task 3771) | AGENT-SAFE, dark. A migration (R1, R6): `ical_uid` and `recurrence_id` on `calendar_entries`, the kind `invite` and the source `email` in the two checks, and one index for the match. The other checks of migration 331 do not change | §8.4 rule 3: CE-10 writes the UID from the provider, and the match rule lets the synced copy win | The same meeting from the mail and from Google shows once. The synced copy keeps the link to the mail. A UID of org A never matches in org B | `tests/unit/test_calendar_uid_match_r8.py` (R8, new) |
| **CE-18** My answer, and the "not accepted" look (task 3773) — ✅ **BUILT 2026-12-03, dark** | AGENT-SAFE, dark. After CE-5a and CE-10a. The provider half rides `CALENDAR_SYNC_READ` | §8.4 rules 5 and 6: CE-10 writes my answer from the provider. A light fill token in `src/app/globals.css` and `lib/theme/themes.ts`. "Show declined" | An event that I have not answered draws dashed and light. An accept at the provider draws it solid at the next sync. A declined event hides by default | Vitest for `externalLook.ts`, `themes.test.ts`, `test_calendar_my_answer.py` (R8), and a visual review in four contexts |
| **CE-19** Accept or decline an Outlook meeting in Metorite (task 3774). ✅ **BUILT 2026-12-03, dark** | 🔴 OWNER-GATE for the live flip, because a reply reaches a real person. The code is AGENT-SAFE, dark. After CE-18. It needs no CE-11 | §8.4 rule 7, the Outlook path | Accept sends one reply through Microsoft and stores my answer, and sends no mail of ours. A Google meeting links to Google Calendar. The flag off sends nothing | `tests/unit/test_calendar_rsvp_reply.py` (R8), `ExternalSheet.test.tsx` |
| **CE-19b** Answer a mailed invite by iTIP (task 4997). ✅ **BUILT 2026-12-04, dark** | HIGH, dark. After CE-16b and CE-16d | §8.4 rule 7, the mail path | One `REPLY` goes from my mailbox after one confirm. The flag off sends nothing | `tests/unit/test_calendar_rsvp_itip.py` (new) |
| **CE-19c** Answer a Google meeting in Metorite (task 4998) | 🔴 OWNER-GATE: a new Google scope and a console step | §8.4 rule 7 | An Accept changes my answer at Google | `tests/unit/test_calendar_rsvp_reply.py`, widened |
| **MEET-1 to MEET-6** Meetings from Metorite (epic 5914, tasks 5915 to 5922) | §8.5 holds the rows and their gates | §8.5 | §8.5 | §8.5 |

**The order.** CE-1 and CE-3 now. CE-0 is decided (D138). Then CE-4, CE-5,
CE-6, CE-7b, CE-8, CE-9 and CE-12. Then CE-10 and CE-11 together, for Google
and Outlook at once (D138).

**Carried from the review of CE-4 (2026-11-01).** Each item belongs to the
ticket that names it:

- **CE-12:** CE-4 stores `task_id`, `crm_deal_id`, `crm_contact_id` and
  `meeting_id` with no access check. CE-12 must check the access of the
  member when it reads a link, or check it on the write.
- **CE-9:** each attendee row keeps the org of its entry, because the
  attendee key is `(organization_id, entry_id)`.
- **CE-9:** the member purge must also take the guest rows that hold the
  address (`email` is the address and `member_email` is NULL).
- **CE-10:** give a title to a provider event that has none, and shorten a
  title past 200 characters, before the insert.
- **CE-5:** `PURGE_LABELS` in `OrganizationAdmin.tsx` needs a label for
  `calendar_entries` and for `calendar_attendances`.

### 10.1 WS-66 — reminders and web push (D114)

Every ticket is AGENT-SAFE and ships dark (§9). The owner approved both flags
ON for every org in production on 2026-10-25 (D114.8). An agent turns each one
on after its slice passes on dev.metorite.com. Each R8 suite needs `pytestmark =
_DB_GATE`, because `deploy.yml` has no ladder database.

| Ticket | Order | Scope | Done when | Fence (R7) |
|---|---|---|---|---|
| **RM-0** The spec, D114 and the board row | First | This section, §5, D114, WS-66, INDEX | The spec-auditor gives GO for PN-1 and RM-1 | — |
| **PN-1** The push platform (S7's transport) — ✅ **BUILT 2026-10-25, dark** (migration 306) | Now, beside RM-1 | §10.2 | The agent proves: no prompt shows without a tap, org B reads no subscription of org A, a 410 deletes the row, and a sign-out deletes the row of that device. 🔴 The owner checks, through a HANDOFF entry on dev.metorite.com: a test push reaches an installed iPhone app and Android Chrome | `tests/unit/test_push_subscriptions.py` (R8, two orgs), `src/lib/push.test.ts`, `src/proxy.test.ts` |
| **RM-1** The store and the API — ✅ **BUILT 2026-10-25, dark** (migration 307) | Now, beside PN-1 | §10.3 | Member B never reads, changes or counts a reminder of member A. Org B reads no row of org A. A promote makes one private task and ends the reminder | `tests/unit/test_reminders_r8.py` (R8, two orgs, two members), `test_projects_chat_coverage.py` |
| **RM-2** The loop and the smart slot — ✅ **BUILT 2026-10-26, dark** | After RM-1 | §5.4 and §5.5. The three card kinds in `feed.py` and in `REACH_CLASS`. The D114.3 exception in the Reach budget | A reminder for 15:00 fires at 15:00, and its check-back comes at 16:00. No answer moves it to the brief, then to one new slot. After 2 cycles it is `unconfirmed`. No step 2 to 5 lands in quiet hours. Two workers never fire one row twice | `tests/unit/test_reminder_loop.py` (R8, frozen clock), `tests/unit/test_reminder_slot.py`, `test_reach_plan.py` |
| **RM-3** The chat tools — ✅ **BUILT 2026-10-26, dark** | After RM-1 | §5.8 in `skill_projects`: seven tools on the one confirm card, until CF-6. The `set-reminder` command-bar job and the `capture` change wait for CE-3 and RM-5 (§5.8) | "Remind me at 5 to get a haircut" saves one row at 17:00 in my zone, and the reply quotes that time and zone. A time with no offset is refused | `test_projects_chat_coverage.py`, `tests/unit/test_reminder_tools.py`, `test_projects_agent_writes.py`, `test_wac_writes.py` |
| **RM-2b** The reminder bell (Metorite task 443) — **BUILT 2026-10-30, dark** — AGENT-SAFE, tier MEDIUM, ships dark | After RM-2 | §5.6 "Settled 2026-10-30 (RM-2b)". Move `reminders` to one ungated needs provider in `routes/shell/needs.py` with its feed `signals` thunk, and remove the feed-only registration. Add the three kinds to `KIND_ORDER`, `NEWEST_FIRST` and `feed_rank.BASE`. Client: `NeedsApp`, `NeedsKind`, `KIND_ORDER` and `NEEDS_APP_HREF.calendar` in `src/lib/shell/needs.ts`. The row is a link to `reminder_href(id)`. Shift the five needs bases of `feed_rank.BASE` up by 3 (63, 59, 55, 51, 47), and give the reminder kinds 46, 45 and 44. Move `_reminder_signal`, `reminder_href` and `REMINDER_KINDS` into `needs.py`, with no re-export from `feed.py`, and update every importer (§5.6 RM-2b decision 6). The UI gate of `DESIGN_SYSTEM.md` §11 applies. **Non-goals:** a second bell, a second source id, any change to `NotificationBell.tsx` in Projects, Done, Later or Open acts on the row (D101), a Calendar count in the sidebar (the server keys `sources` and `totals` by `reminders`, and the client reads them by `NeedsApp`), and the push (RE-9) | With the flag on and a due reminder, `GET /shell/needs` returns one item of kind `reminder_due`, app `calendar`, with the href `/chat?do=new-chat&reminder=<id>`. A check-back row gives `reminder_check`. An unconfirmed row gives `reminder_unconfirmed`. A scheduled row gives none. Member B and org B never see the reminder of member A (R8). With the flag off, no reminder item shows and `sources.reminders` reads `absent`. The feed still gives one card for each reminder, with no duplicate. The shell bell draws the row with the one look, and no second bell exists. My Day reminder cards rank above the MD-3 feed-only cards. A feed `drop` from `decide` on a reminder card moves it to Later, and does not delete or resolve the reminder | New cases in `tests/unit/test_shell_needs.py` and `tests/unit/test_shell_needs_r8.py` (`pytestmark = _DB_GATE`). The updated pins in `test_shell_feed.py`, `test_feed_rank.py` (a new line: the three reminder bases sit between `agent_asks` and the lowest shifted needs base) and `test_feed_fold_fingerprint.py`. A new case in `tests/unit/test_feed_decide.py`: a `drop` of a reminder card gives Later. A client case in `src/lib/shell/needs.test.ts`. **Verify:** `uv run pytest tests/unit/test_shell_needs.py tests/unit/test_shell_needs_r8.py tests/unit/test_shell_feed.py tests/unit/test_feed_rank.py tests/unit/test_feed_fold_fingerprint.py tests/unit/test_reminder_loop.py tests/unit/test_reminders_r8.py tests/unit/test_reach_loop.py tests/unit/test_feed_decide.py tests/unit/test_feed_task_kinds.py tests/unit/test_crm_digest.py`, then in `workbench/control_plane`: `npx tsc --noEmit && npx vitest run src/lib/shell/needs.test.ts src/lib/shell/shellBell.test.ts src/lib/shell/seams.test.ts` |
| **RE-9a** The push message and the hide setting (Metorite task 431) — ✅ **BUILT 2026-10-30, dark** (AGENT-SAFE, tier STANDARD) | After PN-1, RM-2 | §5.6 "Settled 2026-10-30 (RE-9)", decision 4. A pure `PushMessage` builder in `gateway/reach/` for the three reminder kinds. The key `hide_push_details` in `PREF_KEYS` (`routes/shell/prefs.py:62`), and its toggle in `NotificationsSection.tsx`. The prefs route needs four code points: `PREF_KEYS`, `PrefPut.key` (`:135`), a boolean arm in `_CLEAN` (`:127`) and `stored_prefs` (`:144`). Without the last, the toggle never reads back. The org name goes in the payload `body`, because `sw.js` reads only `title`, `body`, `url` and `tag`. The UI gate applies. **Non-goals:** no send, no trigger, no migration, no class change | The builder gives the title and time with the url `/chat?reminder=<id>` and the tag of the reminder id. With `hide_push_details` on, the title is "Metorite: a reminder", and no title or time text is in the payload. The `body` holds the org name and no reminder text. The prefs route writes the key, and org B and member B read nothing of it (R8) | New cases in `tests/unit/test_reach_push_message.py` (new), `tests/unit/test_my_day_prefs.py` and `tests/unit/test_my_day_prefs_r8.py`, and a client case for the toggle. **Verify:** `uv run pytest tests/unit/test_reach_push_message.py tests/unit/test_my_day_prefs.py tests/unit/test_my_day_prefs_r8.py tests/unit/test_reach_plan.py`, then `npx tsc --noEmit && npx vitest run src/app/people` in `workbench/control_plane` |
| **RE-9b** A due reminder sends a real web push — ✅ **BUILT 2026-10-31. Not dark: it sends wherever `WEB_PUSH_ENABLED` and `CALENDAR_REMINDERS` are on (production: both on)** (AGENT-SAFE, tier HIGH: a migration, and a send to real devices) | After RE-9a and RM-2. It does not wait for RM-2b | §5.6 "Settled 2026-10-30 (RE-9)", decisions 1 to 3, 5 and 6, and the rulings a to k of RE-9b. The migration (`infra/postgres/318_reach_outbox_web_push.sql`, the next free number on 2026-10-31), the classes in `apps/services/gateway/gateway/reach/classes.py`, the plan step and the send step in `apps/services/gateway/gateway/reach/push_channel.py`, the calls from `_fire`, `_check_back` and `_give_up` in `reminders/loop.py`, the per-channel budget, and the R8 acceptance. The plan step takes the session `db` of the loop and writes the row through a new helper in `reach/outbox.py`, with no new `tenant_session` or `get_db` site (R5). The dedupe key is `reminder:<reminder id>:<reminder_events id>`. The send phase of `run_tick` calls the send step after the steps of every org, with no `REACH_*` flag (ruling k). The margin of the 90 s is one tick (`TICK_SECONDS` = 60) plus the send phase (`SEND_PHASE_S` = 30, ruling k). The outbox `body` holds the fixed text "reminder". The caps count `sent` rows on `web_push` for one member and one local date: 10 for `reminder_due`, and `reach_daily_cap` (default 3) for `reminder_check`. **Non-goals:** WhatsApp (D115), the S7 chat events, a new channel setting (RE-7), and any new flag | A frozen-clock R8 test fires a `reminder_due` row and sends one push through a faked `outbound_guard.request_https` within 90 s of `fire_at`. The decrypted payload holds the url `/chat?reminder=<id>`. A hidden-details member gets no title. A replay of the same tick sends once, and two workers send once. The push of the second cycle is sent, because each ledger row gives its own key. The push is sent with `REACH_ENABLED`, `REACH_ORGS` and `REACH_MEMBERS` all off. A done, dropped or moved reminder sends nothing. `reminder_check` and `reminder_unconfirmed` send nothing in quiet hours. The eleventh `reminder_due` of a day sends nothing. A `reminder_check` over the interrupt cap sends nothing, and its card stays in My Day. Push rows do not count in the WhatsApp cap, and `_SENT_SINCE_SQL` counts by channel. The Reach loop and `whatsapp.deliver` never touch a `web_push` row. `plan.on_whatsapp` still removes the three reminder kinds after their class changes. Org B reads nothing of org A | `tests/unit/test_reach_push.py` (new, `pytestmark = _DB_GATE`), `tests/unit/test_reach_plan.py` and `tests/unit/test_reach_loop.py` (the WhatsApp fence). **Verify:** `bash scripts/dev_db.sh`, then `uv run pytest tests/unit/test_reach_push.py tests/unit/test_reach_plan.py tests/unit/test_reach_loop.py tests/unit/test_reach_r8.py tests/unit/test_reminder_loop.py tests/unit/test_reminders_r8.py tests/unit/test_push_subscriptions.py tests/unit/test_reach_push_message.py tests/unit/test_tenancy_boundary.py`. The production flip needs no new owner act (D114.8): an agent flips both flags once each slice passes on dev.metorite.com. The owner checks a real device through the PN-1 HANDOFF item |
| **RM-4** A tap opens the chat — ✅ **BUILT 2026-10-29, dark** (AGENT-SAFE) | After RM-3 | §5.7: `/chat?reminder=<id>`, the code-built first message, the chips, the `reminder` context block. As built: §5.7 | A tap on a push opens the chat with the reminder message and no model call. Done from a chip ends the reminder and offers Undo | `src/app/chat/reminderOpen.test.ts` (new, `.ts` because vitest runs `*.test.ts` only), `tests/unit/test_reminder_context.py` and `tests/unit/test_reminders_r8.py` |
| **RM-5** The Calendar UI and the New reminder form — ✅ **BUILT 2026-10-30. It draws wherever `CALENDAR_REMINDERS` is on (production: on). The client has no flag of its own (§9)** (AGENT-SAFE) | After RM-1 | The pin and the Month chip of §6.2. The Reminders panel: Upcoming, Waiting on you, Unconfirmed. **The New reminder form** (owner decision, 2026-10-30, no D-number): a member makes a reminder in the Calendar with no chat. A button in the title bar tools and a button in the panel header open one `Modal` (`src/components/ui/Modal.tsx`) with a title (200 characters at most), a date and a time (the next half hour by default), and a kind (action or notice). The form makes a standalone reminder and sends no subject. The time is read in the browser zone, which is the zone of the grid, and goes out as ISO with the offset beside `tz`. The form does not read `user_settings.timezone`, because it holds "UTC" until the settings load. The form refuses a time at or before now, under its field. A drag of a pin, or Alt+ArrowUp and Alt+ArrowDown (15 minutes of real time), calls `/reschedule` once. The Calendar refuses a drag or a key move to a time at or before now, and a toast says why. A move of a scheduled reminder offers Undo. A "Move to…" item opens the same date and time controls. A move starts the reminder again, so an unconfirmed pin goes back to cycle 0. A tap on a pin or a panel row opens `/chat?do=new-chat&reminder=<id>`. The panel shows in every mode, and a phone opens it as a sheet from the title bar. With the routes at 404 or 403 the Calendar draws no pin, chip, panel or button and shows no error. | A reminder draws as a line with no height and takes no capacity. Drag moves `fire_at`. With the flag off the Calendar draws nothing. The form sends `fire_at` with an offset and `tz`, and the pin shows at that minute. A reminder changes no `leverageStats` | `reminders.test.ts` beside `lib/reminders.ts` (zone to ISO across a clock change, the split by state, the pin, the absent state on a 404, the one-call `/reschedule`), the conformance suite, `uiGates.test.ts`, and a visual review. Non-goals: events, the full Task, Event and Reminder composer (CE-3), the link picker, the `set-reminder` and `new-event` jobs, push (RE-9b), and the bell glyph (RM-5b) |
| **RX-5** A due date is a day, and the morning summary — ✅ **BUILT 2026-11-02. The rule is live with the code, and the push is dark behind `DUE_PUSH_ORGS`** (migration 330) | Owner directive, 2026-11-01 | §5.11 | A task due today at noon reads Due today at 18:00 local. One push for each member and local day, and none when nothing is due | `test_due_day.py`, `test_due_push_r8.py`, `taskCard.test.ts` |
| **RM-5b** The bell glyph on Tasks and Projects | After RM-5 | The bell glyph of §6.5 on a Tasks or Projects card, for the member who set the reminder. Split from RM-5 on 2026-10-30 | A linked card shows the glyph to its own member only | A vitest for the card chip, and the conformance suite |
| **RM-6** Closed by evidence | Later | The linked task goes to done, or the member sends an email on the linked thread. The reminder closes and says so | A done task closes its reminder, with an `evidence` ledger row | `test_reminder_evidence.py` |
| **RM-7** Conditional follow-ups | Later | "Remind me if Ravi has not replied by Friday". A reply cancels it | An inbound reply before Friday cancels the reminder | `test_reminder_conditions.py` |
| **RM-8** Repeats | Later | An RRULE on a reminder, in its own zone | A daily 09:00 reminder stays at 09:00 across a clock change | `test_reminder_repeat.py` |
| **RM-9** WhatsApp | Later | Reminder acts in `ALLOWED_ACTS`, and the reminder as a Reach WhatsApp card | — | `test_wac_writes.py` |
| **RM-10** Learning | Later | Ask once to stop check-backs for one kind. Learn the times that the member acts on | — | — |

**Verification commands.** Start the database first:
`bash scripts/dev_db.sh`, then `eval "$(bash scripts/dev_db.sh --export)"`.

```
uv run pytest tests/unit/test_push_subscriptions.py tests/unit/test_reminders_r8.py tests/unit/test_reminder_loop.py tests/unit/test_reminder_slot.py tests/unit/test_reminder_tools.py tests/unit/test_tenant_coverage.py tests/unit/test_db_engine_seam.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/push.test.ts src/app/manifest.test.ts src/proxy.test.ts src/lib/publicFlags.test.ts
```

Add `test_tenancy_boundary.py`, `test_migration_prefixes.py`,
`test_secrets_drop.py` and `test_projects_chat_coverage.py` to the pytest
line for the ticket that touches each.

**Migration numbers (R1).** PN-1 and RM-1 each add one migration. Take the
next free number at build time and scan the origin branches again before
merge. The second ticket to merge renumbers. A test finds its migration by
content, as `test_email_send_later.py` does. The fence is
`test_migration_prefixes.py`.

### 10.2 PN-1 scope (narrowed by the spec-auditor, 2026-10-25)

1. **The migration.** `push_subscriptions` with the W3C fields: `endpoint`,
   `p256dh`, `auth`, `expiration_time`, plus `member_email`, `user_agent`,
   `created_at` and `last_success_at`. Copy the RLS block of
   `290_email_scheduled_sends.sql`. The unique key is `(organization_id,
   member_email, endpoint)`. Never key on `endpoint` alone, because an
   insert in org B then fails on a row that org B cannot see. Regenerate
   `infra/postgres/generated/` with `scripts/gen_tenant_migration.py`, and add
   the table to `test_tenant_coverage.py`.
2. **The settings.** `web_push_enabled`, `vapid_public_key`,
   `vapid_private_key` and `vapid_subject` in
   `packages/acb_common/acb_common/settings.py`. One module reads them, as
   `gateway/reach/flags.py` does. `/version` carries `web_push`.
3. **The router.** `/push`, gated on `feature:chat`, as `/reach` is. The
   routes are `GET /push/public-key`, `POST` and `DELETE /push/subscriptions`
   and `POST /push/test`. The member and the org come from the session only.
   With the flag off, each route answers 404.
4. **The sender.** One module on `pywebpush`, which is a new dependency. Its
   send blocks, so it runs in `asyncio.to_thread`. On a 404 or a 410, it
   deletes the row in the same tenant session. The test payload holds a
   fixed title and no content (S7 item 5).
   - **As built (review, 2026-10-25).** The sender encrypts and signs with
     pywebpush, and sends only through `outbound_guard.request_https`, after
     the push-service allowlist of `push/endpoints.py`. So push adds no
     second outbound seam. `/push/test` sends to every device at once, under
     a budget of 20 s.
   - **The cap.** A member holds at most 10 devices. A new device first
     evicts the stale ones (expired, or 5 failures), then the oldest by its
     last success. It never refuses a device.
   - **The purge.** The admin member purge deletes the member's devices.
5. **The service worker.** `public/sw.js` at scope `/` (§5.9). Add `/sw.js`
   to `PUBLIC_PAGES` in `src/proxy.ts`, with a `proxy.test.ts` case.
   Otherwise a signed-out update fetch of the script gets a redirect.
6. **The BFF.** `src/app/api/push/[...path]/route.ts`, a copy of
   `api/tasks/[...path]/route.ts` with `refuseUnsafePath`.
7. **The UI.** `src/lib/push.ts` and a `NotificationsSection` on
   `app/people/me/page.tsx`, beside `ReachSection`. The prompt shows only
   after a tap on the toggle. In a Safari tab on iOS, the section shows the
   three Home Screen steps.
8. **Sign-out.** Delete the row before the session ends, on all six paths:
   `signOutThis` and `signOutAll` in `lib/accountSwitch.ts`,
   `components/Sidebar.tsx`, `app/signup/SignUpForm.tsx`, "Remove from this
   browser", and a stash that overwrites a full slot. The last two delete as
   the account that leaves, through its slot session. The browser
   unsubscribes only when no other account stays (§5.9). A read
   `POST /push/subscriptions/status` tells whether this member has a row for
   this endpoint, so the toggle shows the member's own state.
9. **The keys.** The agent makes one P-256 pair. Add `VAPID_*` to
   `app-env.allowed_keys` in `deploy/secrets/manifest.json`. Push to staging
   first (`metorite-dev`), and report the act with its evidence (CLAUDE.md
   §3a rule 2).
10. **Out of scope.** The device check (the owner's HANDOFF entry), the
    production flip, S7's two chat events, and RE-9.

### 10.3 RM-1 scope (narrowed by the spec-auditor, 2026-10-25)

1. **The migration.** `reminders` and `reminder_events` of §5.2, with the
   CHECK lists of §5.2 and §5.3 and the three indexes. Copy the RLS block of
   migration 290, and regenerate `generated/`.
2. **The module.** `routes/projects/reminders.py`, mounted at
   `/projects/my/reminders` (§5.8). The routes are `GET` (the list, by state,
   which also serves Unconfirmed), `POST`, `PATCH /{id}`, `POST
   /{id}/resolve` (done, drop), `POST /{id}/promote`, `POST /{id}/reopen`,
   `POST /{id}/snooze` and `POST /{id}/reschedule`. As built, a snooze
   target must be after now and within 366 days.
3. **The member.** `member_email` comes from `actor(user).lower()`, as in
   `routes/projects/core.py`. Every query also filters on `member_email`,
   because RLS covers the org only.
4. **One transaction.** Each change writes its ledger row in the same
   `async with _tenant_session() as db:` block.
5. **Time.** Refuse a time with no offset. `/reschedule` takes a named time
   only. The `smart` slot is RM-2.
6. **Promote.** Call `ensure_personal_project`, `load_default_status` and
   `create_personal_task` from `personal.py` in that one session. The
   `capture` route is the model, so after the commit a promote also calls
   `link_from_text`.
7. **The manifest.** One row for each new route in
   `skill_projects/manifest.py`, as a planned tool, in this PR.
8. **The flag.** With `CALENDAR_REMINDERS` off, each route answers 404.
   `/version` carries `calendar_reminders`.

### 10.4 OB-8 — the chat asks a phone member to turn on notifications

Metorite task 600, workstream WS-OB. Owner requests, 2026-10-27 (the task
rules) and 2026-10-30 ("a chat should also prompt the user"). No D-number.
Tier STANDARD: product UI and one key of the member's own prefs. No
migration. It ships dark behind `PUSH_PROMPT_ORGS` (§9).

**BUILT, 2026-10-30, dark.** The sheet is `components/PushPromptSheet.tsx`.
The show rule is `lib/pushPrompt.ts`.

`lib/push.ts` holds `isPhone` and `prompt`.
`components/AgentChat.tsx` holds one mount. `routes/shell/prefs.py` holds the
`push_prompt` key. `push/flags.py` and `push/routes.py` hold `PUSH_PROMPT_ORGS`.

**The build is AGENT-SAFE. The flag flip is OWNER-GATE**, or an agent act under a dated
`enforcement-flip` grant. Staging comes first, and the act names the flag
and the box.

**Why.** The morning brief, reminders and proactive messages reach a phone
only through web push. Today a member turns push on only in My Profile, and
few members find it.

1. **Where.** The web chat of the member's own assistant
   (`components/AgentChat.tsx`, above the message box, by the `notice` block).
   That block already docks a note there. The guard is
   `isOrchestrator && !isRoom`. It is one inline sheet, docked above the
   composer. It is not a modal. It never
   covers the messages and never blocks the composer. It never shows in a
   room, in an app agent's chat, on the sign-in page, or on WhatsApp.
2. **A phone.** One pure helper, `isPhone(facts)` in `src/lib/push.ts`. It
   is true for an iOS or Android device, and for a coarse pointer under
   768 px. A desktop never shows the sheet.
3. **When it shows.** Every rule must hold:
   - The flag holds for the org. `GET /push/public-key` answers
     `prompt: true` (item 7).
   - `pushSupport()` gives `supported`. In a Safari tab on iOS it gives
     `ios-tab`, and the sheet does not show (item 6).
   - The permission is not `granted`, or this device has no row for this
     member (`registeredHere`).
   - The chat holds one message or more, and no run streams. So the sheet
     never shows in the first-run chat, and never shows beside the
     interview offer, which shows only in an empty chat.
   - The stored state allows it (item 5): no `never`, no `snoozed_until`
     in the future, and no `last_shown_at` in the last 24 hours.
4. **The three choices.**
   - **Turn on.** The tap handler calls `enablePush()` first, before any
     other await, because a browser refuses a permission request that no
     tap started. On success, the sheet says "Notifications are on" and
     closes. On `denied`, the sheet shows the phone-settings steps (item 6).
   - **Remind me later.** It writes `snoozed_until` = now + 7 days, and
     closes the sheet.
   - **Don't ask again.** It writes `never: true`, and closes the sheet.
     A toast offers Undo and names the way back: My Profile → Notifications.
   - The close button and Escape close the sheet. The 24-hour rule then
     holds it back until tomorrow.
5. **The state.** One key, `push_prompt`, in `PREF_KEYS` of
   `routes/shell/prefs.py`, stored in `user_settings.my_day_prefs`. Add it at
   the four code points that RE-9a names: `PREF_KEYS`, `PrefPut.key`, an arm
   in `_CLEAN` and `stored_prefs`. Its value is an object:
   `snoozed_until`, `last_shown_at` and `denied_seen_at` (ISO times with an
   offset), and `never` (a boolean). `_CLEAN` drops an unknown field,
   refuses a time with no offset, and refuses a `snoozed_until` more than
   366 days ahead. The state is per member and org, so every phone of the
   member obeys it. The client writes `last_shown_at` once each time the
   sheet shows. `_CLEAN` holds list and boolean arms only, so this key
   needs a new object validator and an object arm in `stored_prefs`. The
   client reuses `loadFeedPrefs` and `saveFeedPref` of `lib/shell/feed.ts`.
   A PUT replaces the whole value of one key, so the client reads, merges,
   then writes.
6. **iPhone and a refused permission.**
   - In a Safari tab (`ios-tab`), push works only from the Home Screen app.
     OB-8 shows nothing there. `InstallNudge` owns the Home Screen ask.
     OB-8 asks once the member opens Metorite from the Home Screen.
   - When the permission is `denied`, a browser allows no second request.
     The sheet shows how to turn notifications on in the phone's settings,
     once. It then writes `denied_seen_at` and does not show again while
     the permission stays `denied`.
7. **The flag.** `PUSH_PROMPT_ORGS`, a per-org list on the existing `*_ORGS`
   seam, with the reload rule of that seam. `*` opens every org. The field
   `push_prompt_orgs` goes in `settings.py` beside `web_push_enabled`, and
   the reader goes in `gateway/push/flags.py`. It reads the settings at call
   time, never at import (`test_flag_reload.py`). Add the prefix
   `PUSH_PROMPT_` to `env_guard.py`, as `BRIEF_` is, so that a tenant env
   cannot open the flag. The staging flag tool (`acb-staging-flag`) does not
   take this name, because its `HELD_RE` holds every `PUSH` key off on
   staging. An agent with a dated `env-write` grant sets it in the staging
   `.env` instead, and reports the act. `GET /push/public-key` adds `prompt`, true only when the flag
   holds for the session's org. With the
   flag off, the chat draws no sheet and writes nothing. The Notifications
   section of My Profile does not change.
8. **The copy.** Title "Get notified on this phone". Body: "Turn on
   notifications so reminders, your morning brief and replies that need you
   reach this phone, even when Metorite is closed." It never names the model
   or a tool.
9. **The UI gate.** `DESIGN_SYSTEM.md` §11 applies: the one look, the four
   captures, a 390 px check, Tab reaches each button, Escape closes, and the
   sheet is a labelled region.

**Non-goals.** A desktop chat that says no phone gets notifications. A
prompt on WhatsApp. Any change to `enablePush`, the service worker or the
sender. A new table or migration.

**Done when.** On a phone with the flag on and push off, the chat shows the
sheet once. Each choice does what it says. With the flag off, nothing
shows. Member B and org B read no `push_prompt` of member A (R8).

**Fence (R7).** `src/lib/pushPrompt.test.ts` (new) pins the show rule: the
flag, each support state, the permission, an empty chat, a stream, the
snooze, `never`, the 24 hours and `denied_seen_at`. A component test pins
the three buttons and Escape. New cases in `tests/unit/test_my_day_prefs.py`
and `tests/unit/test_my_day_prefs_r8.py` (`pytestmark = _DB_GATE`) pin
`_CLEAN` and the tenant read. A case in `tests/unit/test_push_subscriptions.py`
pins `prompt` and the flag.

**Verify.** `bash scripts/dev_db.sh`, then
`uv run pytest tests/unit/test_my_day_prefs.py tests/unit/test_my_day_prefs_r8.py tests/unit/test_push_subscriptions.py`,
then in `workbench/control_plane`:
`npx tsc --noEmit && npx vitest run src/lib/push.test.ts src/lib/pushPrompt.test.ts src/components src/app/people`.

### 10.5 PUSH-ASK — a question that needs me reaches my devices

Metorite task 4960. Owner ask, 2026-12-02: an agent question
(`ask_on_task`) makes only a bell row and a Needs-you item, so no web push
arrives. No D-number. Tier STANDARD: it edits the reach and push seams and
the account switcher. No migration. It ships dark behind
`PUSH_INTERRUPTS_ORGS` (§9).

**BUILT, 2026-12-04, dark.** The build is AGENT-SAFE. The flag flip is
OWNER-GATE, because a push reaches a real person.

1. **The push of an interrupt bell row.** `notify()` in
   `routes/projects/notifications.py` calls
   `reach/interrupt_push.plan_bell_push` for each bell row of the kinds
   `agent_question`, `decision`, `assigned` and `mention`. It plans ONE
   `web_push` row through `outbox.plan_push`, in the caller's transaction.
   The key is `interrupt:<pm_notifications id>`. The send phase of the
   reminder tick sends it through `push_channel.send_planned`. The outbox
   kind `interrupt` takes the interrupt cap (`reach.flags.daily_cap()`).
   It never breaks quiet hours, and its TTL is 4 h. The send reads the bell
   row again. A read row, a gone row or a member who lost the task sends
   nothing. The RE-9a builder makes the words: the task title, a fixed
   phrase and the org name. The outbox holds no title.
2. **The desktop chat card.** On a desktop, the own assistant chat shows a
   small card. It has ONE button, Turn on, and the close button. It shows
   only when every rule holds:
   - `interrupts` is true.
   - Push is off for THIS account on THIS browser
     (`POST /push/subscriptions/status`).
   - The permission is not `denied`.
   - The chat holds a message, and no run streams.
   - The member did not stop the asks on the phone sheet (`never`).
   - The card did not ask today. A `localStorage` key for each account
     (`cc-push-desk-ask:<email>`) holds the local date of the last ask.

   The tap runs `enablePush`, the one enable path of OB-8. The OB-8 phone
   sheet does not change. The rule is `shouldShowDeskCard` in `lib/pushPrompt.ts`, and
   the check is `checkDesk` in `components/PushPromptSheet.tsx`.
3. **The push column of the switcher.** The foot menu shows a state for
   each account (`AccountFootMenu`):
   - "Notifications on this browser".
   - "No notifications on this browser", with Turn on.
   - "Notifications blocked in this browser".

   Each state has its own full-width line, so the words never cut. The line
   keeps its space while the read runs. The menu does that only when the
   active account's `GET /push/public-key` says `interrupts`. A blocked
   browser also gets one line of steps (`BLOCKED_STEP`).

   The column draws
   only for an account whose org `PUSH_INTERRUPTS_ORGS` holds. Two actions
   of `/api/accounts` read and save AS the slot account. The proof is the
   slot's own Auth.js session, as for `remove`:
   - `push-status {push_endpoint?}` reads `GET /push/public-key` and
     `POST /push/subscriptions/status` for each account.
   - `push-enable {slot, subscription}` saves this browser's subscription
     for the account in a slot. It refuses the active account, which saves
     as itself.

   No member, org or address comes from the body. `subscriptionOf` keeps
   the fields of `PushSubscription.toJSON()` by name. Turn on for another
   account does not switch the account: `enablePush` takes the save step
   `saveForSlot`. The phone drawer and the classic frame show no column.

**Non-goals.** A WhatsApp send for an interrupt. A change to the service
worker or the sender. A new table or migration.

**Fence (R7).**

| Rule | Fence |
|---|---|
| One push for each bell row, quiet hours, the cap, the TTL and two orgs. A read row, or a row the member cannot see, sends nothing | `tests/unit/test_interrupt_push_r8.py` (R8) |
| With the flag off, a plan runs no statement and `notify` plans nothing | `tests/unit/test_interrupt_push.py` |
| `interrupts` follows the flag, and `PUSH_INTERRUPTS_` is a platform prefix | `tests/unit/test_push_platform.py` |
| The card's show rule and the once-a-day rule for each account | `src/lib/pushPrompt.test.ts` |
| The card's check: hidden with the flag off, hidden with push on, no request after an ask today | `src/components/PushPromptSheet.test.ts` |
| The row rule, the read and the save of a slot account | `src/lib/accountPush.test.ts` |
| The two actions read and save AS the slot account, and drop every other field | `src/app/api/accounts/route.test.ts` |
| The menu draws each state, and Turn on only beside an account that is off | `src/lib/shell/shellAccount.test.ts` |
| Only a tap calls `enablePush` | `src/lib/push.test.ts` |

**Verify.** `METORITE_SCRATCH_SLOT=5 bash scripts/dev_db.sh`, then
`uv run pytest tests/unit/test_interrupt_push.py tests/unit/test_interrupt_push_r8.py tests/unit/test_push_platform.py`,
then in `workbench/control_plane`:
`npx tsc --noEmit && npx vitest run src/lib/pushPrompt.test.ts src/components/PushPromptSheet.test.ts src/lib/accountPush.test.ts src/app/api/accounts src/lib/shell/shellAccount.test.ts src/lib/push.test.ts`.

## 11. Owner questions

✅ **The owner answered on 2026-10-29 (D138).** Q1, Q2, Q4, Q5, Q8 and Q10
take the default. Q6: Google and Outlook ship together. Q7: write-out ships
with read. Q9 keeps the default, because the owner did not answer it
directly.

| # | Question | Default when the owner says nothing |
|---|---|---|
| Q1 | Accept option C, one `calendar_entries` table? It amends D54.5 | Yes. A task block stays on the overlay |
| Q2 | May a colleague see an event when they are an attendee, and nobody else? It amends D54.4 narrowly | Yes. No team calendar, no free and busy view |
| Q3 | May a member's own reminder use class `urgent`, and sit outside the daily budget? It amends D103.3 and D-RE-3 | ✅ **ANSWERED 2026-10-25 (D114.3): yes**, up to 10 reminders a day. It may break quiet hours. A check-back is `interrupt`, inside the cap |
| Q4 | The default lead times | 30 minutes for a task block, as today. 10 minutes for an event |
| Q5 | The first kind in the composer for a new member | Task |
| Q6 | Google or Outlook first? | Google. The Gmail connect already runs on our Google project |
| Q7 | When does write-out start? | After read is live for 2 weeks, and only for events made in Metorite |
| Q8 | A guest with no connected account | Store the name and address. Send nothing. Offer Connect |
| Q9 | Do task blocks go to the provider? | ✅ **DECIDED 2026-11-12 (D215): yes**, as events of the calendar "Metorite", two ways (§8.1a points 7 and 8) |
| Q10 | The gate of the new acts | `feature:tasks`, as D54.1 |
| Q11 | An invite from a stranger: on the grid, or in a "New invites" list? (§8.4 rule 8) | The list. Calendar spam is a known attack |
| Q12 | A declined event: hide it by default? (§8.4 rule 5) | Yes, with "Show declined" |
| Q13 | With no synced calendar, may Accept send an iTIP reply from the member's own mailbox? (§8.4 rule 7) | Yes, after one confirm. The flip of `CALENDAR_RSVP_ORGS` stays the owner's |

## 12. Out of scope

> **Booking is now in scope (D205.2).** A guest sees free slots and never a calendar view. Rooms stay out. Metorite's own sender stays off. Read the booking lines below as superseded. §13 holds booking.

- A team or company calendar, and free and busy of a colleague (D54.4).
- Several blocks for one task, and the WS-21 kinds `break`, `batch` and
  `ritual`. The table leaves room for them (§3.2).
- Room and resource booking.
- Any mail that Metorite sends itself.
- Auto-join of the meeting bot (Note Taker D10).


## 13. Booking (WS-BK, D205.2, D206.2)

> **Status: SPEC, 2026-11-30 (BK-0, task 2676, epic task 2675).** Written for WS-FO as FO-1 (`front_office_apps.md` §10, D241.8). Nothing of §13 is built. §13.10 gives the gate of each row. BK-1, BK-1a, BK-2 to BK-5 and BK-7 build AGENT-SAFE and dark. BK-6 and BK-8 build AGENT-SAFE, and an owner flip opens each one.

**What it is.** A guest books the free time of one member, the host. The guest is a patient of a clinic or a lead of a company. Staff can book for a host. A booking can take a payment first. The booking shows on the host's own Calendar and in My Day. One booking engine serves the clinic and the sales meeting (D205.2, `front_office_apps.md` §1 item 8).

**The doors.** Five doors use ONE booking API. They are the staff form in the Calendar, the public booking page, a signed link, the chat, and a WhatsApp bot. The Studio Bookings block (O11, task 1516) is Studio actions and views over this API. It adds no table, no slot engine and no second API (D205.2, §13.6).

### 13.1 The decisions that bind this section

The owner settled the four conflicts of the epic and BK-Q1 to BK-Q4 on 2026-11-10 and 2026-11-11. So §13 takes no new D-number.

| Item | The answer | Source |
|---|---|---|
| Conflict 1, §12 "free and busy of a colleague" | A guest sees free slots only. A guest never sees a calendar view, an event title or a busy reason | D205.2 |
| Conflict 2, §12 "any mail that Metorite sends itself" | Metorite's own mail sender stays off. The invite goes from the host's connected calendar (CE-11). A message to the guest goes as a WhatsApp template through O9 | D205.2, §4.2 |
| Conflict 3, §12 "room and resource booking" | Rooms stay out. A booking is for a person | D205.2 |
| Conflict 4, D138 Q2 "no team calendar" | A pool of hosts is a list of hosts on one booking type. The slot engine joins their free time. Nobody sees the calendar of a colleague | D205.2, §4.1 |
| BK-Q1, amend §12 | Yes. The note at the top of §12 holds it | D205.2 |
| BK-Q2, host seats | A host is a member with a seat. A guest is free | D206.2 |
| BK-Q3, refund policy | A setting of the org, with a safe default (§13.5) | D206.2 |
| BK-Q4, the payment account | The org's own Razorpay account. Metorite holds no money and takes no cut | D206.2, D174.3 |

### 13.2 The store of record: a booking table, and the calendar entry is its projection

**The decision.** A row of a new table, `bookings`, is the booking of record. The host's `calendar_entries` row is a projection of it. Only the booking engine writes that projection. This amends the Time row of `building_blocks.md` §2 in the same pull request.

**Why.** Three facts on `main` bind the choice (`front_office_apps.md` §10, the brief of FO-1):

1. The member purge deletes the owner's own entries (`routes/admin/members.py`, the `calendar_entries` row of `_PURGE_DELETES`). A clinic keeps its bookings when a doctor leaves (FO-G4). So the record cannot live only in an entry that the host owns.
2. Only the owner changes an entry (the comment on that row, and `MINE_SQL` in `routes/tasks/entries.py`). Staff must book, move and cancel for a host. So staff cannot write the host's entry through the entries API.
3. No lens other than the Calendar reads `calendar_entries` by SQL (§3.4). My Day and the chat need today's bookings. With a booking table, My Day reads `bookings` through the booking module, and the §3.4 rule stays true.

**The rejected option.** A booking as an entry of kind `booking`. It breaks all three facts, and the purge would delete the clinic's records.

**The projection rules.**

- **P1.** A booking in the state `held`, `pending_payment` or `confirmed` has one projection entry, with `owner_email` = the host, kind `event`, `busy` true, `crm_contact_id` = the contact, and `conference_url` = the video link. The new column `calendar_entries.booking_id` names the booking. It is the ONE pointer between the two tables.
- **P2.** A cancel, an expiry or a reschedule ends the old projection. The engine deletes a projection with no `push_to_provider` at once. A projection with `push_to_provider` set gets `status = 'cancelled'` and `provider_sync_state = 'pending'`. The CE-11 write-out deletes the provider copy outside the transaction, and then deletes the row (BK-8). A reschedule writes a new projection for the new booking.
- **P3.** The entries API refuses a PATCH or a DELETE of an entry with a `booking_id` (409, "change the booking"). The host changes it through the booking API. The CE-10 sync never changes a booking: a move at the provider of a projection changes no booking, and the next write-out puts the time back (BK-8).
- **P4.** The purge of a host deletes the projections, and the bookings stay. BK-1 puts `bookings` on the list of tables that the purge keeps, and the purge plan counts the leaver's future `confirmed` bookings, so the admin sees them before the purge. FO-11 only widens the fence.
- **P5.** The projection title is "<type name> · <guest name>". A copy at Google or Outlook (CE-11) carries the type name only, by default. The setting `provider_title_has_guest` turns the guest name on.

Fences: P1 and P3 in `tests/unit/test_booking_store_r8.py` (planned, BK-1). P2 and P3 at the provider, and P5, in `tests/unit/test_calendar_sync_write.py` (planned, CE-11, widened by BK-8). P4 in `tests/unit/test_admin_member_purge.py` (V, widened by BK-1 and FO-11).

### 13.3 The data model

Each table is tenant-scoped, with `organization_id` defaulted from `app.tenant_id` and FORCE ROW LEVEL SECURITY at the `get_db()` seam (R5). Each foreign key holds the org, as `(organization_id, id)`, the pattern of §3.3. BK-1 builds the four tables below and `calendar_entries.booking_id` in ONE migration, with every column that §13 names. BK-7 adds `booking_policies` and the key of `booking_types.policy_id`. The builder takes each migration number at build time (R1).

**The keys and their actions.**

| Key | Action | Why |
|---|---|---|
| `calendar_entries (organization_id, booking_id)` to `bookings` | ON DELETE CASCADE. The column is nullable (R6) | A purge deletes the entry and leaves the booking. A booking goes only with its org, and then its projection goes too |
| `bookings (organization_id, contact_id)` to `crm_contacts` | NO ACTION | A contact delete with a booking fails with an error. It never deletes a booking without notice. The CRM erase path (CRM-M11) deals with the bookings first |
| `bookings (organization_id, type_id)` to `booking_types` | NO ACTION | A type with bookings goes inactive. It is never deleted |
| `booking_slot_claims (organization_id, booking_id)` and `booking_events (organization_id, booking_id)` to `bookings` | ON DELETE CASCADE | For an org delete only. A cancel deletes no booking |
| `booking_types.policy_id` | A plain UUID in BK-1. BK-7 adds the key to `booking_policies` (expand) | `booking_policies` does not exist before BK-7 |

**The 5-minute grain.** A CHECK makes `duration_min`, `step_min`, `buffer_before_min` and `buffer_after_min` multiples of 5. The write refuses a weekly or override time that is not on a 5-minute mark. The claim cells use the same grain.

**`booking_types`.** What a guest can book.

| Column | Meaning |
|---|---|
| `id`, `organization_id` | The row and the tenant |
| `name`, `slug` | The name that a guest sees, and a readable part of the page address. `slug` is UNIQUE in the org. It never selects the org (§13.6) |
| `public_token` | The O1 opaque token of the public page. UNIQUE across all orgs. NULL when the type has no public page |
| `duration_min` | The length of a slot, 5 to 480 |
| `step_min` | The distance between two slot starts. Default = `duration_min` |
| `buffer_before_min`, `buffer_after_min` | Time kept free before and after a booking. Default 0 |
| `min_notice_min` | The shortest time between now and a slot start. Default 240 |
| `horizon_days` | How far ahead a guest can book. Default 30 |
| `daily_cap` | The most bookings of this type for one host on one local day. NULL means no cap |
| `hold_min` | How long a held slot waits for the payment. Default 20 |
| `location_kind`, `location_text` | `video`, `phone` or `place`, and the text that goes with it |
| `product_id` | The catalog product that sets the price (CRX-3a, D205.7). NULL means free |
| `policy_id` | The refund policy (§13.5). NULL reads the org default |
| `managers` | Grant subjects that may book, move and cancel for the hosts of this type. The one validator `normalize_grant_subject` checks each one (D12) |
| `active` | Default true. An inactive type offers no slot |
| `created_by`, `created_at`, `updated_at` | Who and when |

**`booking_type_hosts`.** One row for each host of a type: `type_id`, `member_email`, and the host's schedule.

- **The schedule.** `tz` (IANA), `weekly` (JSON: a list of `{weekday, start, end}` in local time) and `overrides` (JSON: a list of dates, each with its own hours or "off").
- **The seat rule.** A host must be an active member with a seat (D206.2). The write checks it, and a host who loses the seat offers no slot.
- **Blocked time.** The host blocks time with any busy entry on the Calendar: an event made in Metorite, or a synced Google or Outlook event (CE-10). No third blocked-time store exists.
- **The purge.** BK-1 puts `booking_type_hosts` on `_PURGE_DELETES`. A leaver hosts no more, and the bookings stay (P4).

**`bookings`.** The record.

| Column | Meaning |
|---|---|
| `id`, `organization_id` | The row and the tenant |
| `type_id`, `host_email` | The type and the host. `host_email` stays after the host leaves |
| `contact_id` | The guest, a row of `crm_contacts` (O5). NOT NULL. A guest is always a contact before a hold (D174.7, no second contact store) |
| `starts_at`, `ends_at` | TIMESTAMPTZ. The time of the meeting, with no buffers |
| `host_tz`, `guest_tz` | The IANA zones. `guest_tz` comes from the browser or the WhatsApp country code, and staff can change it |
| `status` | `held`, `pending_payment`, `confirmed`, `expired`, `cancelled`, `rescheduled`, `completed` or `no_show`. A CHECK holds the list |
| `hold_expires_at` | Set for `held` and `pending_payment`. A confirm sets it to NULL. A CHECK holds it NULL in every other status |
| `source` | `staff`, `public`, `link`, `chat` or `whatsapp` |
| `booked_by` | The member who booked, or NULL for a guest |
| `rescheduled_from_id` | The booking that this one replaces |
| `free_reschedules_used` | A count, default 0 |
| `amount_minor`, `currency` | The price of the signed link at the moment of the hold (FO-G6). Never from a message (`front_office_apps.md` §2.3) |
| `payment_link_id`, `payment_id`, `payment_state` | The O10 link and payment. `payment_state` is `none`, `open`, `paid`, `paid_unplaced` or `refunded`. `payment_id` is UNIQUE in the org where set |
| `answers` | The answers to the questions of the type. A restricted answer goes to a restricted field (FO-G9), never here |
| `cancel_reason`, `cancelled_by` | Text, and `guest`, `host`, `staff` or `system` |
| `version`, `created_at`, `updated_at` | The version for an optimistic write, and the times |

**`booking_slot_claims`.** No double booking, by a UNIQUE key.

- A live booking (`held`, `pending_payment` or `confirmed`) claims each 5-minute cell from `starts_at - buffer_before` to `ends_at + buffer_after`. The cells round outward in UTC.
- `UNIQUE (organization_id, host_email, cell_start)`. Two guests on one slot give one booking, because the second insert fails.
- The key also covers types of different lengths and buffers, because a cell is the same for each type.
- **The buffer meaning, on purpose.** Each booking claims its own buffers. So two bookings side by side have a gap of `buffer_after` of the first plus `buffer_before` of the second. A doctor who wants 10 minutes between calls sets one buffer of 10 and the other of 0.
- The state change that ends a booking (`expired`, `cancelled`, `rescheduled`) deletes its claims in the same transaction. A `completed` or `no_show` booking keeps them.
- **The rejected option.** An EXCLUDE constraint on a time range needs the `btree_gist` extension. No migration on `main` uses it, so the claim table keeps to plain btree keys.

**`booking_events`.** Append-only. One row for each change of state: `booking_id`, `from_status`, `to_status`, the actor, the reason, the provider event id when there is one, and the time. It is the history on the contact timeline (O19), and the evidence for a chargeback (UC §12).

### 13.4 The rules of a slot

The slot engine computes slots on read. It stores no slot.

1. **Local time first.** The engine expands `weekly` and `overrides` for each local date in the host's `tz`, with `zoneinfo`, from `now + min_notice_min` to `now + horizon_days`. Each slot starts on a `step_min` boundary of the local hours.
2. **Daylight saving.** A local start that does not exist (the clock jumps forward) gives no slot. A local start that exists twice (the clock goes back) gives one slot, at the first time (`fold=0`). The engine computes in UTC after the expansion. IST has no daylight saving, and the guest's zone often has it.
3. **Free means free.** A slot is free when it overlaps no live claim, no busy entry of the host with its buffers, and the daily cap is not reached. A claim of a booking in `held` or `pending_payment` with `hold_expires_at` in the past is not live. The read counts it as free, and the hold of rule 6 clears it. A cancelled projection (P2) is not busy.
4. **The guest sees two times.** Each slot shows in the guest's zone, with the host's zone beside it. For the clinic, that is "IST". The page names both zones, and it shows the date when the two dates differ.
5. **The guest sees nothing else.** The answer holds start times only. It holds no title, no busy reason and no host event (D205.2).
6. **The hold, in one transaction.**
   1. Take `pg_advisory_xact_lock` on (org, host, local date), so two holds on one day go one after the other. The daily cap is then exact.
   2. Move each overlapping booking in `held` or `pending_payment` with `hold_expires_at < now()` to `expired`, and delete its claims and its projection.
   3. Count the bookings of the day against `daily_cap`.
   4. Insert the new booking and its claims. A failed insert rolls back all of it, and the guest sees "This time was just taken".
   5. Write the projection.
7. **A reschedule, in one transaction.** The write takes the lock of rule 6 step 1 for the new date. The read for a reschedule leaves out the claims and the projection of the booking that moves. The write deletes the old claims, inserts the new booking and its claims, and then changes the old state to `rescheduled`. A failure rolls back all of it. So a move of 15 minutes inside the old time works.
8. **A pool** (later, §13.11) offers a slot when one host of the type is free, and the hold picks that host.

Fences: `tests/unit/test_booking_slots_r8.py` (planned, BK-5) with `Europe/London` and `America/New_York` across a clock change, two holds at once on the last place under the cap, and a hold over an expired hold. The reschedule case of rule 7 is in `tests/unit/test_booking_refund_rules.py` (planned, BK-7).

### 13.5 The life cycle and the refund rules

| From | Event | To |
|---|---|---|
| (none) | A hold on a paid type | `held`, then `pending_payment` when the link exists |
| (none) | A hold on a free type, or a staff booking | `confirmed` |
| `pending_payment` | The signed `payment.paid` event that matches the booking, before `hold_expires_at` | `confirmed` |
| `held` or `pending_payment` | `hold_expires_at` passes, or another hold clears it (§13.4 rule 6) | `expired` |
| `expired` | A late matching `payment.paid`, and the cells are still free | `confirmed` |
| `confirmed` | A cancel by the guest, the host, staff or the system | `cancelled` |
| `confirmed` | A reschedule | `rescheduled`, and a new booking in `confirmed` |
| `confirmed` | After the start, a mark by the host or staff | `completed` or `no_show` |

**The six flows.**

| Flow | What happens | The rules |
|---|---|---|
| **Guest books** | The guest opens the public page (O1), picks a slot and gives a name, a phone number and the answers. The engine makes a contact, records consent (O16), and holds the slot | The guest matches an existing contact only after a proof of the phone. The WhatsApp door proves the sender number, and the page can send a one-time code. Else the engine makes a new contact, and O15 suggests a merge to staff. A free type confirms at once. A paid type goes to `pending_payment` |
| **Guest pays** | The engine makes a payment link (O10) with the catalog amount and `expire_by` = `hold_expires_at`. The signed `payment.paid` event (O13) confirms the booking | See "The confirm" below. A message from the guest never confirms |
| **Guest reschedules** | The guest opens a signed link (O4) of purpose `reschedule`. The page shows what the policy gives for this booking, then offers free slots | §13.4 rule 7. A reschedule takes no new payment unless the price differs. A link of a booking in `rescheduled` opens nothing, and the new booking gets its own link |
| **Host cancels** | The host or a manager cancels in the Calendar or the chat. The guest gets an O9 message with a link to a new slot | A paid booking makes a refund card (below). Nothing refunds with no yes |
| **WhatsApp books** | A bot of WS-WB calls the same actions: `booking.list_slots`, `booking.hold`, then the payment link | The bot is an install that acts as its `run_as` member (D205.6, B6). The `run_as` member must be a manager of each type that the bot books (§13.6). It writes no table of its own |
| **No-show** | After the start, the host or staff marks `no_show`. The policy gives the outcome | The default gives one free reschedule |

**The confirm.** BK-6 builds it on the `payment.paid` event of O13.

- The event confirms a booking only when its payment link id equals `bookings.payment_link_id`, and its amount and currency equal `amount_minor` and `currency`. Any other event confirms nothing, and it makes a staff task (below).
- The change runs only `WHERE status = 'pending_payment' AND hold_expires_at > now()`. A replay finds no row, and the UNIQUE `payment_id` stops a second use of one payment.
- **A payment after the hold.** The booking is `expired`, or it is `pending_payment` with `hold_expires_at <= now()`. The engine first moves the second case to `expired`. Then it claims the cells again for the SAME booking, with steps 1 to 3 of §13.4 rule 6. When it can claim them, the booking confirms. When it cannot, `payment_state` becomes `paid_unplaced`, and staff get a task. The change runs only `WHERE payment_state <> 'paid_unplaced'`, so a replay makes no second task. An event that matches no booking makes one task. The O13 replay guard (`ai_studio_rows/O13.md`, "A replay starts none") stops a second one.

**The hold expiry** runs on the wait node of FO-W1 (`front_office_apps.md` §5, FO-58). It adds no second scheduler. Rule 6 of §13.4 clears a stale hold when the wait runs late, and the confirm refuses a payment after `hold_expires_at`.

**Where staff see the work.** Two seams, no third.

- **A refund** is the O10 action `payments.refund`, class C. It waits as a card in "Needs you" (`routes/shell/waiting.py`). Only an admin, or a member that `booking_policies.approvers` names, approves it. `approvers` holds member addresses only, never a group or `org`. A manager sees the card and cannot approve it. Nothing refunds with no yes.
- **A payment with no slot, or a payment that matches no booking,** is a task in the task store for the type's managers. It says "offer another slot, or refund". The refund on it is the same class C card.

**Refund rules as data (FO-G7, D206.2).** `booking_policies` holds a list of windows. Each window has `min_hours_before`, an outcome (`full_refund`, `no_refund` or `difference_only`) and `free_reschedules`. One policy is the org default.

The safe default when the org sets nothing:

| When | The outcome |
|---|---|
| 24 hours or more before the start | A full refund, or a free move to another slot |
| Less than 24 hours before the start | No refund, and one free reschedule. After the free reschedule is used, a change gives no refund and no free move |
| A no-show | One free reschedule |
| The host cancels, or the call fails | A full refund, or a new slot. The host or staff mark that the call failed |
| The meeting took place | No refund |

These rows are the values of `front_office_apps.md` §2.1a for an online consultation. The Clinic preset writes the same rows. The §2.1a row for an in-person visit ("the patient pays only the difference") is out of the pilot (UC §4). The outcome `difference_only` is in the data model for it, and no default row uses it.

Before a guest confirms a change, the page shows the outcome for this booking. Each refund card names the window that gave it. A case in `test_booking_refund_rules.py` proves that a manager who is not an approver cannot approve.

Fence: `tests/unit/test_booking_refund_rules.py` (planned, BK-7), one case for each row of the default table above.

### 13.6 The booking API

The API lives in the Calendar app. The logic lives in one module, `gateway/booking/` (planned): `store.py` for the writes and the claims, `slots.py` for the slot engine, and `policy.py` for the refund rules. Each door calls this module. No door writes a booking table itself.

| Door | Path | Who | Gate |
|---|---|---|---|
| Staff and host | `/tasks/calendar/bookings` and `/tasks/calendar/booking-types` (planned, `routes/tasks/bookings.py`) | The host for their own bookings. A member that a type's `managers` names, for the hosts of that type. An admin | `feature:tasks`, and the flag of §13.9 |
| Public page | Through the O1 door: the `public_token` of the type, a SECURITY DEFINER lookup to the org, then `tenant_session(org)` | Anybody, with the rate limit of O1 | `BOOKING_PUBLIC_ORGS` |
| Signed link | Through O4: one booking, one purpose (`view`, `reschedule`, `cancel`, `pay`), an expiry | The holder of the link | O4 |
| Chat and MCP | Studio actions: `booking.list_slots` (A), `booking.hold` and `booking.book_for` (B), `booking.cancel` and `booking.reschedule` (B), and the refund through `payments.refund` (C) | The member, with the member's own rights, and the manager check below | The action catalog |
| WhatsApp | The same actions, run by a bot install as its `run_as` member | The bot (D205.6), and the manager check below | WS-WB |

**Identity.** No door takes a tenant or a member from the request.

- The public door binds the org from the `public_token` lookup only. A slug never selects an org, because two orgs can own the same slug.
- The engine runs one check on each write that names a host. The actor is that host, a member that the type's `managers` names, or an admin. This binds the staff route, every Studio action and the bot's `run_as` member.
- Fence: `tests/unit/test_booking_store_r8.py` (planned, BK-1), with a second org, a member who is not a manager, and a `run_as` member who is not a manager.

**Who sees a booking.** The host, the members that `managers` names, and an admin. Another member sees no booking (D12). A booking grants no read of the CRM contact. The tap of BK-3 opens the contact card only when the member can read the contact (§13.10).

**O11 (task 1516) is a block over this API.** It adds the `slots` view, the Studio template of the clinic and the bindings for a Studio app. It drops "resources" and its own slot engine and hold (`front_office_apps.md` §11 item 4). `ai_studio_rows/O11.md` carries the rewrite. Fence: advisory until O11 builds. Then `tests/unit/test_no_second_booking_store.py` (planned, O11) fails on a second table with a slot or a hold.

### 13.7 Messages and reminders

- **To the host.** A My Day card for today's appointments (BK-2) and the event reminder of the Calendar (CE-6). Reach sends them, inside its budget. No message cost.
- **To the guest.** The confirmation, one reminder the day before and one before the meeting go as WhatsApp templates through O9 (task 1514). Each one waits on the wait node of the workflow engine. A suppressed contact gets none (CRM-M11).
- **The invite.** When the host has a connected calendar, CE-11 writes the projection to it, and the provider sends the invite from the host's own account. Metorite's own sender stays off (D205.2).

### 13.8 The doctor's day: the Calendar and My Day

- **The Calendar.** The projection draws as an event on the host's grid (CE-5). It shows the type, the guest name and the call link. A tap opens the contact card (BK-3). The host's colleagues see nothing (§4.1).
- **My Day.** A card kind `appointments_today` lists the host's bookings of the day in time order, through the one feed registry (`routes/shell/feed.py`). It reads `bookings` through `gateway/booking/store.py`, not `calendar_entries` (§3.4). `my_day_feed.md` gets the kind in BK-2.
- **The chat.** "Who is coming today?" gives one booking card for each booking of the day. The tool `my_tasks_list_events` (CE-15) reads the `entries` key, and an entry with a `booking_id` draws as a booking card. It adds no query.

### 13.9 Flags

| Flag | Rows | Off means |
|---|---|---|
| `BOOKING_ORGS` | BK-1 to BK-4, BK-7 | Each booking route answers 404. No card, no tool output, no projection |
| `BOOKING_PUBLIC_ORGS` | BK-5, BK-6 | The public page and the public slot read answer a flat 404 |

Both are per-org lists in `packages/acb_common/acb_common/flag_registry.py` (`docs/flag_reload.md`). Off gives today's behaviour. The client draws booking parts only when the booking routes answer.

**`CALENDAR_EVENTS` is a box switch today.** It is one bool (`calendar_events` in `settings.py`), and `events_enabled()` in `routes/tasks/entries.py` takes no org. `NEXT_PUBLIC_CALENDAR_EVENTS` is a client build flag. A flip for the Rung 1 demo would open events for every org on the box. So BK-1a (task 4529) adds a per-org list beside the switch, and the projection shows for the demo org only.

**Who flips.** The `enforcement-flip` grant of `.claude/OWNER_GRANTS.md` ends on 2026-11-30. After that date, each flip of this table and of BK-1a is the owner's. A flip goes first to the Hathi Labs demo org. Making that org on production is an owner act (`front_office_apps.md` §6), and no BK row makes it. A flip for the live org of the pilot clinic waits on `front_office_apps.md` §7.

### 13.10 The rows

The rows replace the list "BK-1 to BK-14" of the epic text. Tasks 2677 to 2690 do not exist (`front_office_apps.md` §11 item 7). Each row has a board task. BK-0 made the task of BK-1a (task 4529). Each row ships dark behind its flag. Each row with a migration books its number with `~/lanes/reserve_migration.sh` at build time (R1).

| Row | Task | Rung | Tier and gate | Scope | Done when | Fence (R7) |
|---|---|---|---|---|---|---|
| **BK-1** The booking store and the staff form | FO-2, task 4426 | FO Rung 1 | HIGH. AGENT-SAFE. After BK-0 and task 2616. One migration | The four tables of §13.3, their keys, and `calendar_entries.booking_id` (nullable, R6). `gateway/booking/store.py`. `routes/tasks/bookings.py` with the type and host writes, and a staff booking for a host and a contact. The projection rules P1, P3 and P4. `booking_type_hosts` on `_PURGE_DELETES`, and the count of future bookings in the purge plan. A "Book" form in the Calendar | Staff book a sample contact for a host. The event shows on the host's calendar only. Two bookings on one slot give one. A member who is not a manager cannot book for the host. A second org reads no row. A PATCH of the projection answers 409. A purge of the host deletes the projection and the host row, and the booking stays | `tests/unit/test_booking_store_r8.py` (new, R8, two orgs), `test_calendar_entries_r8.py`, `test_admin_member_purge.py`, `test_tenant_coverage.py`, `test_tenancy_boundary.py`, `test_db_engine_seam.py` |
| **BK-1a** Calendar events for one org | Task 4529 | FO Rung 1 | STANDARD. AGENT-SAFE build. The flip is the owner's (§13.9) | `calendar_events_orgs` in `flag_registry.py`. `events_enabled(org)` is true when the box switch is on or the org is on the list. The composer and the CE-15 tool read `events_enabled(org)`. `/version` keeps the box switch. The client files that read `NEXT_PUBLIC_CALENDAR_EVENTS` (`src/lib/shell/calendarEventsFlag.ts`, `src/app/tasks/lib/lens.ts`, `src/app/calendar/lib/externalEntries.ts`) draw events when the read has an `entries` key | An org on the list sees its entries. An org off the list gets today's read. The box switch on keeps today's behaviour | `test_calendar_entries_r8.py` (widened), `test_flag_registry.py`, `test_flag_reload.py`, `src/lib/publicFlags.test.ts` |
| **BK-2** My Day: today's appointments | FO-3, task 4427 | FO Rung 1 | STANDARD. AGENT-SAFE. After BK-1 | The card kind `appointments_today` of §13.8 in the one feed registry. The row goes into `my_day_feed.md` | The host's My Day lists today's bookings in time order. Another member sees none. The flag off gives today's feed | `tests/unit/test_shell_feed.py` and `test_shell_feed_r8.py` (V, widened). The pins of `test_feed_rank.py` and `test_feed_fold_fingerprint.py` move for the new kind, as for RM-2b |
| **BK-3** A tap opens the contact card | FO-4, task 4428 | FO Rung 1 | STANDARD. AGENT-SAFE. After BK-1 and FO-5. D145 preview | A tap on a projection opens the one record card of its contact (`one_record_card.md`, which gets the row). With no read of the contact, the sheet shows the booking only: the name, the time and the answers | A tap on a booking opens the card of its contact, with four captures. A member with no CRM read sees the booking sheet and no contact field | `BookingEvent.test.tsx` (new, vitest in `workbench/control_plane`) |
| **BK-4** "Who is coming today?" in chat | FO-6, task 4429 | FO Rung 1 | STANDARD. AGENT-SAFE. After BK-1 | §13.8 "The chat". The booking card in the CE-15 tool. No new query | The question gives one card for each of today's bookings of the host, and none of another host | `tests/unit/test_my_tasks_list_events_bookings.py` (new), `test_calendar_events_tool.py` |
| **BK-5** The slot engine and the public page | FO-24, task 4439 | FO Rung 5 | HIGH. AGENT-SAFE. After BK-1 and O1 (FO-22) | `gateway/booking/slots.py` with the rules of §13.4. The public page on the O1 door by `public_token`, with the guest's zone and the host's zone. A hold for a free type. The contact match of §13.5 "Guest books" | A guest sees only free slots, in local time with IST beside it, right across a clock change. Two guests on one slot give one booking. Two holds at once on the last place under the cap give one. A forged token, and the token of another org, give a flat 404. A guest with an unproven phone makes a new contact | `tests/unit/test_booking_slots_r8.py` (new, R8) |
| **BK-6** A hold across a payment | FO-28, task 4442 | FO Rung 5 | HIGH. AGENT-SAFE build, against the fake provider of O10. OWNER-GATE: the flip of `WORKFLOW_UNATTENDED_ORGS`. After BK-5, O10 (FO-26), O13 (FO-27) and FO-W1 (FO-58) | `pending_payment`, the link with `expire_by`, "The confirm" of §13.5, the expiry on the wait node, the late payment, and the staff task | A hold expires with its link. A matching signed event confirms once, and a replay does nothing. An event with another link, amount or currency confirms nothing. A payment after the expiry, with no second guest and the wait node not yet run, confirms the booking. With the wait node not yet run, a second guest takes the slot, and the first payment then gives `paid_unplaced` and one staff task | `tests/unit/test_booking_hold_payment_r8.py` (new, R8) |
| **BK-7** Refund rules, reschedule and cancel | FO-29, task 4443 | FO Rung 5 | HIGH. AGENT-SAFE. After BK-6 and O4 (FO-23). One migration (`booking_policies`, and the key of `policy_id`) | `gateway/booking/policy.py`, the org setting, the safe default, the outcome shown before a change, reschedule (§13.4 rule 7) and cancel by a signed link, and the refund card | Each row of the default table of §13.5 gives its outcome. A manager who is not an approver cannot approve a refund. A move of 15 minutes inside the old time works. Each refund is a card, and nothing refunds with no yes. A link of a rescheduled booking opens nothing | `tests/unit/test_booking_refund_rules.py` (new) |
| **BK-8** A sales meeting on the same engine | FO-51, task 4453 | FO Rung 9 | STANDARD. AGENT-SAFE build. After BK-5 and CE-11. OWNER-GATE: the flip of `CALENDAR_SYNC_WRITE` (§8.3) | A meeting type for sales hosts. The invite from the host's calendar (CE-11) with rule P5. P2 at the provider, and P3 for a move at the provider. The CRM stage that a booked meeting sets | A lead books a sales meeting from a link. The invite goes from the host's own calendar. The provider copy holds no guest name by default. A cancel deletes the provider copy. A move at the provider changes no booking. The booked meeting moves the deal to its stage | `tests/unit/test_calendar_sync_write.py` (planned, CE-11), widened |

**The purge (FO-11, task 4432)** is not a BK row. `ai_studio.md` and `package_host.md` own it. BK-1 adds `bookings` to the tables that the purge keeps (P4). FO-11 widens the fence `tests/unit/test_admin_member_purge.py` for the clinical records and the bookings.

**Verification commands.** Each R8 suite needs the database: `bash scripts/dev_db.sh`, then `eval "$(bash scripts/dev_db.sh --export)"`. Each R8 suite needs `pytestmark = _DB_GATE`, as §10.1 says.

| Row | Command |
|---|---|
| BK-0 | `timeout 300 uv run pytest tests/unit/test_doc_names_resolve.py tests/unit/test_decision_ids.py tests/unit/test_board_index.py tests/unit/test_index_completeness.py -q`, then `node .claude/hooks/ste-lint.mjs --staged` |
| BK-1 | `timeout 900 uv run pytest tests/unit/test_booking_store_r8.py tests/unit/test_calendar_entries_r8.py tests/unit/test_admin_member_purge.py tests/unit/test_tenant_coverage.py tests/unit/test_tenancy_boundary.py tests/unit/test_db_engine_seam.py -q` |
| BK-1a | `timeout 600 uv run pytest tests/unit/test_calendar_entries_r8.py tests/unit/test_flag_registry.py tests/unit/test_flag_reload.py -q`, then `cd workbench/control_plane && npx tsc --noEmit && npx vitest run publicFlags calendarEventsFlag` |
| BK-2 | `timeout 600 uv run pytest tests/unit/test_shell_feed.py tests/unit/test_shell_feed_r8.py tests/unit/test_feed_rank.py tests/unit/test_feed_fold_fingerprint.py -q` |
| BK-3 | `cd workbench/control_plane && npx tsc --noEmit && npx vitest run BookingEvent` |
| BK-4 | `timeout 600 uv run pytest tests/unit/test_my_tasks_list_events_bookings.py tests/unit/test_calendar_events_tool.py -q` |
| BK-5 | `timeout 600 uv run pytest tests/unit/test_booking_slots_r8.py -q` |
| BK-6 | `timeout 600 uv run pytest tests/unit/test_booking_hold_payment_r8.py -q` |
| BK-7 | `timeout 600 uv run pytest tests/unit/test_booking_refund_rules.py -q` |
| BK-8 | `timeout 600 uv run pytest tests/unit/test_calendar_sync_write.py -q` |

**The demos (R10).** BK-1, BK-1a and BK-2 to BK-4 end in the FO Rung 1 demo, "The doctor's day" (task 4456). BK-5 to BK-7 end in the FO Rung 5 demo, "Book and pay from a public link" (task 4460). BK-8 ends in the FO Rung 9 demo (task 4464). Each demo runs on production with sample data, in the Hathi Labs demo org.

**Shell manifest (R9).** Booking adds no pane. §7 holds the job `book-appointment` and the needs item of a booking. The booking types live in a "Booking" tab of the Calendar settings. The public page is not a pane. It is a surface of the O1 door.

### 13.11 Later, with no row yet

Each item gets a row and a task when the rung before it ends its demo (`orchestration_playbook.md` §6d rule 8).

- A pool of hosts (round robin, or the first free host).
- The questions of a type, with restricted answers through FO-G9.
- The share link, the QR code and the embed.
- The automatic `completed` state after the end.
- A reassign card for the future bookings of a host who leaves. Until it exists, the purge plan shows their count (P4).
- A seat cap for a group booking (one slot, many guests).
- The in-person visit and its `difference_only` row.

### 13.12 Non-goals

- Rooms and resources (D205.2).
- A view of a colleague's calendar, or a team calendar (D205.2, D138 Q2).
- Mail from Metorite's own sender (D205.2).
- A card number or a card form in Metorite. The guest pays on the provider's hosted page (O10).
- A second booking store, slot engine or API, in Studio or in a bot (D205.2).

### 13.13 Research appendix

The facts below come from the public documents of each product. Each build row checks the facts that it uses again, on the day it builds. Cal.com is AGPL, so Metorite takes ideas only and copies no code.

| Product | What it does | What §13 takes |
|---|---|---|
| **Calendly** | Event types with a length, buffers, minimum notice and a date range. Round robin and collective pools. A booking page that shows the guest's zone. Stripe and PayPal payment before the booking. Workflows send reminders | The type fields of §13.3. The guest's zone on the page |
| **Cal.com** | Event types, availability schedules with date overrides, minimum notice, before and after buffers, booking limits for each day, and seats. Round robin and collective. A payments app with "pay before" and "hold". Webhooks such as `BOOKING_CREATED` and `BOOKING_CANCELLED`. Embeds. Its `Booking` table is separate from the calendars. It writes an event to each connected calendar and keeps a reference to it | The booking of record apart from the calendar, with the calendar event as a projection (§13.2). The schedule with overrides. The state names. A webhook for each change is the `booking_events` row plus the E12 events, later |
| **Easy!Appointments** | A self-hosted booking app with services, providers, working plans, breaks and a customer list | Breaks are busy entries on the Calendar. Customers are `crm_contacts` |
| **Rallly** | A poll to find one time for a group. No payment | Out of scope. A group poll is not a booking |
| **Razorpay** | A payment link takes an amount, a currency and `expire_by`. It takes international currencies through the API, and it settles in INR. A webhook carries the header `X-Razorpay-Signature`, an HMAC SHA256 of the body. A refund is full or partial by API, to the source method only | The link with `expire_by` = the hold (§13.5). The signed event of O13. The refund card of O10. BK-6 checks the shortest allowed `expire_by` and test mode from https://razorpay.com/docs/payments/payment-links.md before it builds |
