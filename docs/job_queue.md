# The shared job queue

**Status:** BR-1a is BUILT and dark (WS-BRIEF, Metorite #582, epic #479).
BR-1b-a is BUILT and dark (Metorite #642): the detached mode, `jobs.prune` and
the timeout label. Its review round 1 added the settle clock, `give_up`, one
try for a detached kind, and the cap and belt of the prune.

BR-2a-1 (Metorite #583) adds the seed hooks of section 5c, the one recurring
seam, and the first two detached kinds: `brief.plan` and `brief.run`
(`core_brief.md` §4). It is built and dark.

AUTO-2 (Metorite #814) adds the ledger of unattended runs in section 9. It is
BUILT and dark, and its switch `UNATTENDED_LEDGER` is OFF.

AUTO-8a (task 1392) adds the detached kind `auto.turn` in section 10, the
capped headless turn. It is BUILT and dark. It registers only with
`JOB_QUEUE` on, and no code enqueues it.

The first producer is the brief. The seed hook of section 5c enqueues
`brief.plan`, and `brief.plan` enqueues `brief.run`. The switch `JOB_QUEUE`
is OFF. The rest of BR-1b moves the reminder loop, send-later and the
agent-run sweeps onto the queue.

This page is the engineering reference of the queue. It is not a product
spec, so `project-docs/INDEX.md` does not list it.

## 1. What it is

The queue holds background work in Postgres, in the table `jobs`. A job is one
row of one organization. It has a kind, a JSON payload, a state and a next run
time. The state is in Postgres only, so a job survives a restart.

| Part | Path |
|---|---|
| The table | `infra/postgres/312_jobs.sql` (the number can change at merge, R1) |
| The SQL: enqueue, claim, hold, settle | `apps/services/gateway/gateway/jobs/queue.py` |
| The registry and the loop | `apps/services/gateway/gateway/jobs/worker.py` |
| The start and the stop | `apps/services/gateway/gateway/main.py`, next to the reminder loop |
| The fence | `tests/unit/test_job_queue.py` (R8) |

## 2. How a job moves

1. A producer calls `queue.enqueue(db, kind, payload)` inside its own
   `tenant_session(org)`. The row starts `queued`.
2. The worker ticks every 15 seconds. It lists the orgs with the one discovery
   read, `email_ingestion.scheduler._list_organizations`. For each org it opens
   `tenant_session(org)`.
3. The claim takes the oldest due row with `FOR UPDATE SKIP LOCKED`. It sets
   `running`, adds 1 to `attempts`, writes a new fence token in `locked_by`
   and sets `lease_until`. Then it commits.
4. The run opens a second `tenant_session(org)`. `queue.hold` locks the row
   and checks the token. The handler runs in a SAVEPOINT on that session.
5. The settle runs in the same transaction. A pass sets `done`. A failure sets
   `queued` with a backoff, or `failed` at the last try. `last_error`
   keeps the error.
6. The settle reads the clock again after the handler returns. So the
   backoff of a slow try starts at the end of the try. So a try of 240
   seconds does not come back in the same tick. The other orgs do not wait.

The writes of a handler and `done` commit together, or neither commits.

## 3. The rules

- **The org is never an argument.** `enqueue` writes no `organization_id`. The
  column DEFAULT reads the bound tenant. A session with no tenant fails the
  NOT NULL. A session of another tenant fails the WITH CHECK (R5).
- **The worker never reads an org from a payload.** RLS binds each statement.
  A claimed row of another org is refused.
- **A handler must not call `commit()`.** A commit ends `SET LOCAL` and the row
  lock.
- **A handler must use only the session that it receives.** A second session
  is a second transaction. Its writes commit when the try fails, and its
  locks can wait on the row lock of the run.
- **A handler runs with no person present (AUTO-7a).** The worker marks each
  handler in both modes (`acb_common.no_person`). A marked handler cannot
  approve, reject, resume or answer anything, and each card denies.
- **A `session` handler runs while a session is open.** Do not call a model
  or a provider inside it. Use the `detached` mode for that work.
- **A `detached` handler runs with no session open.** Register it with
  `worker.register(kind, handler, mode="detached")`. The handler is
  `async handler(org, payload, claim)`. The worker commits the claim, and
  then calls the handler with no session and no pooled connection. The
  handler opens its own short `tenant_session(org)` for each step. In the
  last one, it runs `hold`, writes the result and runs `complete`. Section 5a
  gives the steps.
- **A detached handler must settle its job.** After the handler returns, the
  worker reads the row. A row that is still `running` with the token of the
  claim fails the try with `Unsettled: the handler returned without
  settling`. A handler that raises fails the try in a new session.
- **A detached kind gets one try, unless you say otherwise.** The default is
  `idempotent=False`. Then the worker gives up the claim of try 2 or later
  before the handler runs. The job is then `failed`, and `last_error` holds
  `worker.NOT_IDEMPOTENT`. Register with `idempotent=True` only when a
  second try is safe. An example is a handler that reads an intent mark
  first. ⚠️ This guard needs `max_attempts` above 1. A job with
  `max_attempts=1` never reaches a claim of try 2. After a lost lease, the
  next claim sets it `failed` with `lease expired` (section 4). The worker
  does not call its handler again.
- **A detached handler must await all of its work.** It must not start a
  task with `create_task`, and it must not leave work to run after it
  returns. The time limit cancels the current task only, so a task that the
  handler starts runs on past the limit and past the settle.
- **A handler that must not try again calls `queue.give_up`.**
  `queue.give_up(db, claim, error, now=...)` sets `failed` for good, with
  tries left or not. The fence token guards it, as for `fail`. It answers
  False when the claim is gone. It logs `jobs.failed` at error. Name the
  reason before the first colon of `error`, because the log line holds that
  part only.
- **A handler runs for at most `worker.HANDLER_TIMEOUT` (240 seconds).** At the
  limit the worker cancels the handler, and the try fails as an error
  does. `last_error` then says `HandlerTimeout: the handler timed out`. The
  label stays when the limit cancels a database call and the session then
  breaks. A test fences the order `HANDLER_TIMEOUT` < `queue.LEASE` (5 minutes) < the
  600 second `idle_in_transaction_session_timeout` of `acb_common.db`.
- **A lost settle rolls back.** When `complete` changes no row after `hold`
  passed, the worker raises inside the session. The writes of the handler do
  not commit, and the outcome is `lost`.
- **The worker claims only the kinds that it has a handler for.** A job of an
  unknown kind waits. A worker that does not know the kind never fails it.
- **The payload is a JSON object of at most 64 KiB.** `enqueue` refuses NaN,
  Infinity and a NUL character before it writes.
- **One live job for each dedupe key.** A key is unique for each org and kind
  among the `queued` and `running` rows. A second `enqueue` answers the live
  job with `created=False`.

## 4. A killed worker, and the retry

- A worker that dies drops its connection, so its row lock goes. The row stays
  `running` until `lease_until` passes. Then the next claim takes it, and the
  claim counts as a try.
- A live worker holds the row lock for the whole run. A second worker skips
  the row, also after `lease_until`.
- A lost lease at the last try sets `failed` with `lease expired`.
- The wait after failed try n is 30 seconds times 2 to the power n minus 1.
  The wait is at most 1 hour. `max_attempts` is 5 by default, 25 at most.
- A worker that lost its lease changes nothing. The settle matches the fence
  token, so it changes 0 rows.

## 4a. The signals

| Event | Level | When |
|---|---|---|
| `jobs.attempt_failed` | warning | A try failed, and the queue retries it |
| `jobs.failed` | error | The last try failed, or a handler or the worker gave the job up (`outcome="given_up"`). The job is `failed` for good |
| `jobs.lease_expired` | warning | A lost lease with tries left. The claim takes the row again |
| `jobs.lease_expired` | error | A lost lease at the last try. The job is `failed` |
| `jobs.complete_lost` | warning | `complete` changed no row. The worker rolled back the writes of the handler |
| `jobs.lease_lost` | info | Another claim holds the row. The worker settles nothing |
| `jobs.run_failed` | warning | The session of a run broke. The worker settles the try in a new session |
| `jobs.claim_failed` | warning | A run raised out of `run_one`. The worker stops the batch of that org |
| `jobs.prune_seed_failed` | warning | The daily seed of `jobs.prune` failed. The next tick tries again |
| `jobs.pruned` | info | The prune job deleted rows, with the count |
| `jobs.seed_hook_failed` | warning | A seed hook of section 5c raised, with its name. The next tick tries it again |
| `jobs.tick` | info | One line for each tick that ran a job, with the counts |

No log line holds a payload or an error text. A line holds the error type
only. For a give-up, the line holds the text before the first colon of the
error, which is its name.

## 5. How to add a kind (BR-1b)

```python
from gateway.jobs import queue, worker

async def send_later(db, payload: dict) -> None:
    ...  # the work, on the tenant session db

worker.register("email.send_later", send_later)

# The producer, inside its own tenant_session(org):
await queue.enqueue(db, "email.send_later", {"draft_id": draft_id},
                    run_at=when, dedupe_key=f"draft:{draft_id}")
```

A kind matches `[a-z][a-z0-9_.]{0,63}`.

**State the effect (BR-7a).** `register` takes `effect`: `read`, `own_rows`,
`send` or `write`. A `send` or `write` kind also names its `policy`, and
`register` refuses it without one. `tests/unit/test_job_effects_fence.py`
fails on a kind with no effect, on a `register` call in `gateway/` with no
`effect=`, and on a send seam in the `gateway/brief/` imports.

**A producer on a member's write.** `align/trigger.py::enqueue_check` (WS-ALN
ALN-1) enqueues `align.check` on the session of a task write, inside
`db.begin_nested()`. So the write and the job commit together, and a failed
enqueue rolls back the savepoint only. Without the savepoint, a Postgres error
aborts the member's write. The gate needs the worker on and the org in
`ALIGN_JOBS_ORGS`, because `prune` deletes no queued row. Copy this form for a
new producer on a request path. `project_alignment.md` §5 holds the design, and
`test_align_trigger.py` is the fence.

**A producer on a public write.** `routes/crm/public_form.py::_queue_retry`
(CRM-FORMS UX-1b) enqueues `crm.form_retry` at the public form door, when a
lead or deal write fails. It runs in its own savepoint of the door
transaction, only when `worker.worker_enabled()` is true. The payload holds
the submission id only, and the dedupe key is `form_retry:<id>`.

The handler,
`routes/crm/form_retry.py`, is a detached kind with `idempotent=True`. It
runs `hold`, the write and `complete` in one session, so a lost lease writes
nothing. It puts a fixed reason or an error class in `last_error`, never the
text of an error, because that text can hold a visitor answer.
`crm_conversational.md` "UX-1b build notes" holds the design, and
`test_crm_public_form_retry_r8.py` is the fence.

**A producer in the sync cycle.** `routes/email/transport/attachment_texts.py::queue_new_mail`
(WS-MIQ MIQ-2) enqueues `email.attachment_text`, one job for each new mail with
a file that has no stored text. It is a post-sync hook. It reads
`EMAIL_ATTACHMENT_TEXT_ORGS` and `worker.worker_enabled()` before it opens a
session. The payload holds the message id only, and the dedupe key is that id.

The handler is a detached kind with `idempotent=True` and `effect="own_rows"`.
It opens no session across a provider call or a parse. A busy reader, a rate
limit or a sign-in fault goes to `queue.fail`, so the backoff of the queue
spaces the calls. A run that is short of time completes, and the next cycle
enqueues the mail for the files that are left. An error becomes `StoreFailed`
with the error class only, so `last_error` holds no text of a file.
`mail_intelligence.md` §5.1 holds the design, and
`test_email_attachment_texts_r8.py` is the fence.

## 5a. The detached mode (BR-1b-a, built)

The adversarial review of BR-1a recorded this contract. BR-1b-a built it.

1. **Work that touches only the database** may use the `session` handler of
   section 5.
2. **A call to a provider, a model or a send** must use the `detached` mode.
3. The handler first reads its domain row. When it holds an intent mark and
   no result, the call possibly ran. Then the handler does not call again.
4. Otherwise the handler commits an intent mark on the domain row, in its own
   short session.
5. Then it calls the provider with no session open. Where the provider takes
   an idempotency key, it sends the job id.
6. Then it opens a new session. It runs `hold`, writes the result and runs
   `complete`. When `hold` answers False, another claim took the row, and the
   handler writes nothing.
7. When step 3 finds a mark with no result, the handler calls `give_up` with
   a named error. The job is then `failed`, and `jobs.failed` tells a person.
   Never settle an uncertain send as `done`. That loses it with no signal.
8. A kind that follows steps 3 and 7 registers with `idempotent=True`. A kind
   that does not keeps the default, so the worker gives it one try only.

**The intent mark is a column on the domain row.** No helper and no shared
table exist for it. The owner of the domain table adds the column, for
example `phrasing_at` on a brief run. The mark commits before the call. A
test proves the pattern with a plain table:
`test_r8_an_intent_mark_stops_a_second_provider_call`.

```python
async def send(org: str, payload: dict, claim: queue.Claim) -> None:
    async with tenant_session(org) as db:
        row = await read_draft(db, payload["draft_id"])
    if row.sent_mark is not None:                # the call possibly ran
        async with tenant_session(org) as db:
            await queue.give_up(db, claim, "UncertainSend: the provider "
                                "call possibly ran, so no second call", now=now())
        return
    async with tenant_session(org) as db:
        await mark_sent_intent(db, row.id)       # commits on exit
    result = await provider.send(row, idempotency_key=claim.id)
    async with tenant_session(org) as db:
        if not await queue.hold(db, claim):
            return
        await write_result(db, row.id, result)
        await queue.complete(db, claim, now=now())

worker.register("email.send_later", send, mode="detached", idempotent=True)
```

## 5b. Retention: `jobs.prune` (BR-1b-a, built)

- **What it deletes.** The `done` and `failed` rows of the bound org that
  finished more than 30 days ago (`queue.RETENTION`). It deletes 500 rows in
  each statement (`queue.PRUNE_BATCH`), and 10 statements in one run at most
  (`queue.PRUNE_MAX_BATCHES`). So one run takes at most 5000 rows, and the
  next day takes the rest of a backlog. A `queued` or `running` row stays, at
  any age.
- **Two binds.** RLS binds each DELETE to the org, as for every statement
  of the queue. The DELETE also names the bound tenant
  (`organization_id = queue._BOUND_ORG`). So a session that bypasses RLS,
  such as the owner role, still deletes the rows of the bound org only. With
  no tenant bound, it deletes nothing.
- **Where it runs.** `worker.py` registers `jobs.prune` at import, as a
  `session` handler. So it runs only when `JOB_QUEUE` is on.
- **The schedule.** `worker.run_org` seeds one job for each org and each UTC
  day, with the dedupe key `prune:<day>` and `max_attempts=3`. A cache in
  memory holds the seeded day of each org. So only the first tick of a day
  writes. Every later tick of that day costs no statement for the seed. Two
  workers with two caches still give one live job, because of the dedupe
  key.
- **One live prune job for each org and day.** A restart empties the cache.
  When the job of the day is already `done`, the dedupe key does not match
  it. So the next tick can seed a second job for that day. That job is
  harmless: it finds no old rows, or only a few.
- **Why a daily seed, and not a job that queues the next one.** A chain of
  jobs breaks for good when one link fails. A seed on each day starts again
  on the next day.
- **A hook for another table.** `worker.prune_hooks` is a list of
  `async hook(db, today)` callables. The prune job runs each one after its
  own delete, on the same session. A hook that raises fails the try, and the
  whole prune rolls back. BR-2a-1 added the retention of the brief runs
  here, with its 90 day cut-off (`core_brief.md` §3.4, `brief/run.py`).
  WS-STU I8b-1a added the asks of a connection, with a 30 day cut-off
  (`connections/attention.py`). Task 3435 added the waiting chat cards
  (`orchestrator/pending_ask.py`, `chat_run_continuity.md` §4.12.4 item 1).
  An expired card loses its stored call, and the card goes 7 days after it
  expires. These two hooks run in a savepoint and never raise. WS-TOF TOF-2e
  added the failure rows (`failures/sync.py`, `tool_failure_log.md` §5.4),
  in a savepoint too. WS-39 LOG-8 added the change log of projects, with a
  365 day cut-off (`change_log_prune.py`, `project_management_app.md`
  §3.8a.11), in a savepoint too. It writes the line `change_log.pruned`
  before the prune job commits. So check that the `jobs.prune` row is `done`
  as well, before you trust the count.

## 5c. Seed hooks: a job every 15 minutes (BR-2a-1, built)

- **What it is.** `worker.seed_hooks` is a list of `async hook(org, now)`
  callables. `run_org` runs each one once for each org and each 15-minute
  bucket of the UTC clock (`worker.SEED_BUCKET`, `worker.seed_bucket`). It
  is the ONE recurring seam of the queue. A consumer that needs a job on a
  clock adds a hook here, and starts no second loop. One recorded exception: the thank-you mail job of CRM-FORMS S13c is its own loop on the `send_later` pattern (`crm_conversational.md`, note N1).
- **What a hook does.** It reads its own switch, and it returns when the
  switch or the org is off. Then it opens `tenant_session(org)` and calls
  `enqueue` with a dedupe key of the bucket, for example
  `plan:2026-10-29T07:30`. So two workers with two caches still give one
  live job.
- **The cache.** A map in memory holds the bucket that each hook last ran
  for, by org. A later tick of the same bucket costs no call. A hook that
  raises is logged as `jobs.seed_hook_failed` and stays unseeded for the
  bucket, so the next tick tries it again. A restart empties the cache, and
  the dedupe key keeps one live job.
- **The first consumer.** `brief/planner.py` seeds `brief.plan` for each org
  that `BRIEF_ENABLED` and `BRIEF_ORGS` admit. `brief/run.py` adds the hook
  at import, and `main.py` imports it before the worker starts.
- **The second consumer (WS-63 PZ-33b, built dark).**
  `assistant_summaries.seed` enqueues the detached kind
  `assistant.chat_summary` for each idle private chat. It runs only for an
  org that `ASSISTANT_CHAT_SUMMARY_ORGS` admits, and only with the Router
  on. Its dedupe key is `summary:<session_id>:<through>`, so one chat and
  one newest row give one live job. `chat_summary_job.py` adds the hook at
  import, and `main.py` imports it. `personalization.md` §15.3 and §15.9
  hold the design.
- **The third consumer (BR-2d, built dark).** `brief/monitor.py` seeds the
  session kind `brief.slo` once each hour and org, with the dedupe key
  `slo:<hour>`. It logs `brief.slo_missed` at error when the org is under
  99% on time over 7 days. `core_brief.md` §7 holds the rules.
- **The fourth consumer (WS-KG KG-4, built dark).**
  `kb_entities/graph.seed` seeds the session kind `graph.sweep` once each
  UTC night and org, from 20:00 UTC, with the dedupe key
  `graph_sweep:<day>`. It runs only for an org that `GRAPH_SWEEP_ORGS`
  names. The job writes the structural edges of `knowledge_graph.md` §4.1,
  with no model.
- **The fifth consumer (AO-2, built dark).** `provider_alerts.seed` seeds
  the detached kind `provider_alerts.check` once in each bucket, with the
  dedupe key `provider_alerts:<bucket>`. It runs only for an org that
  `PROVIDER_ALERT_ORGS` names. The job reads the AI vendor alerts of the
  Console and tells the admins of that org (`customer_console.md` §6A.17b).
  Its effect is `send`, and it gets one try.

- **The sixth consumer (WS-TOF TOF-2e, built dark).**
  `failures/sync.seed` seeds the detached kind `failure.sync` once in each
  bucket, with the dedupe key `failure_sync:<bucket>`. It runs only in the
  org that `TOOL_FAILURE_ORG_ID` names, and only with `TOOL_FAILURE_TASKS`
  on. The job makes or moves one task for each fingerprint of the failure
  store. `tool_failure_log.md` §7 holds the rules. The module also adds a
  prune hook (section 5b) for the failure rows of each org.
- **The seventh consumer (WS-SEM SEM-13e-3, built dark).**
  `connections/profile_job.seed_week` seeds the detached kind
  `connection.profile` once in each ISO week for each connected `mcp:` org
  row. The slot of a row is the SHA-256 of its id, modulo 672 quarters of an
  hour. The dedupe key is `profile:<id>:<YYYY-Www>`. `queue.seen_key` stops
  a second job in the week after a restart. It runs only for an org that
  `CONNECTION_MODEL_ORGS` names.

  The kind is not idempotent, and each enqueue sets `max_attempts=1`. So
  after a lost lease, the next claim sets the job `failed` with
  `lease expired` (section 4), not with `worker.NOT_IDEMPOTENT`. The job
  runs the profiler of `semantic_model.md` §10.10, and its effect is
  `own_rows`. Three member routes queue the same kind after their write
  commits. A settle queues at most one follow-up job, never a retry of the
  same job.

  `CONNECTION_MODEL_ORGS` can turn on for an org in the middle of a week.
  Then the next tick of the seed queues a job due now for each connected
  row whose slot passed. The worker runs at most `worker.BATCH` (20) jobs of
  the org in a tick, and the rest in the next ticks.
- **The eighth consumer (DIG-2, built dark).** `mail_health.seed` seeds the
  detached kind `mail_health.check` once in each UTC hour, with the dedupe key
  `mail_health:<YYYY-MM-DDTHH>`. `queue.seen_key` stops a second job in the
  same hour, because the seed runs in each 15-minute bucket. It runs only for
  an org that `MAIL_HEALTH_ORGS` names. The job reads the mail invariants of
  `email_app_master_plan.md` §24.2 and files one task for each finding in the
  operator project. Its effect is `write`. Since DIG-6a (task 5257), the job
  serves each synced store of `mail_health.STORES`. The seed also runs for an
  org that `CRM_HEALTH_ORGS` names, and the job then reads the CRM invariants
  of §24.2a. `CALENDAR_HEALTH_ORGS` does the same for the Calendar invariants
  of §24.2b, `SALESFORCE_HEALTH_ORGS` for the Salesforce invariants of
  §24.2c, and `ZOHO_BOOKS_HEALTH_ORGS` for the Zoho Books invariants of
  §24.2d. A store adds an entry there, never a second kind or seed hook.
- **The ninth consumer (TC-5a, built dark).** `team_chat_insights_job.seed`
  seeds the detached kind `team_chats.insights` for each group that has new
  messages. The dedupe key is the id of the group, so a group has one live job.
  An import of a group queues the same kind after it commits. It runs only for
  an org that `TEAM_CHATS_ORGS` names, with the Router on. The payload is the
  id of the group. Its effect is `own_rows`. `team_chats.md` §6.2 holds the
  rules. A group linked from Connect WhatsApp has no import, and the member
  who linked it pays (D-TCH-11a, §7.13.1).
- **The tenth consumer (WS-MIQ MIQ-9a, built dark).**
  `routes/email/automation/thread_counterparts.seed` seeds the session kind
  `email.thread_counterparts` once each UTC night for each mailbox, from 22:00
  UTC. That is after `graph.sweep` and the pass of KG-20. The dedupe key is
  `thread_counterparts:<mailbox id>:<day>`, and `queue.seen_key` stops a second
  job in the night. It runs only for an org that
  `EMAIL_THREAD_COUNTERPARTS_ORGS` names. One statement resolves the whole
  mailbox and writes only the rows that differ, so a second run changes
  nothing. Its effect is `own_rows`. A failure becomes `ResolveFailed` with the
  error class only, so `last_error` holds no address. `mail_intelligence.md`
  §6.2 holds the rules.
- **Fence.** `test_r8_run_org_runs_each_seed_hook_once_for_each_org_and_bucket`
  in `test_job_queue.py`.

## 6. The switch

`JOB_QUEUE` (setting `job_queue`) is default OFF. With it off,
`start_job_worker()` starts no task and `run_tick()` does nothing. The one
reader is `worker.worker_enabled()`. A flip on a box is the gate
`enforcement-flip`. `env_guard` refuses the key from a tenant.

**The load with the switch ON.** `jobs.prune` is registered at import, so
the worker always has a kind to claim. Each tick of 15 seconds costs these
statements:

- One discovery read of the orgs.
- For each org, one claim session. A tick with no due job costs only that
  session for the org.
- For each org, one more session on the first tick of each UTC day, for the
  seed of the prune job. Then the prune job runs once for each org and day.

## 7. Acceptance of BR-1a

Each item is an R8 test in `tests/unit/test_job_queue.py`. Without the ladder
database every test SKIPS, and the run reads green.

| Item | Test |
|---|---|
| a. A job queued before a restart runs once after it | `test_r8_a_job_queued_before_a_restart_runs_once_after_it` |
| b. Retry with a backoff, then `failed` with `last_error` kept, and `done` on try N | `test_r8_a_failing_job_retries_with_backoff_then_fails_with_its_error` |
| c. A lost lease is claimed again and runs | `test_r8_a_running_job_with_a_lost_lease_is_claimed_again_and_runs` |
| d. Two workers never run one job twice | `test_r8_two_workers_never_run_one_job_twice` |
| e. Org A cannot claim, settle or read a job of org B | `test_r8_org_a_cannot_claim_settle_or_read_a_job_of_org_b` |
| f. NaN, Infinity and a large payload are refused | `test_r8_a_bad_payload_is_refused_at_enqueue_and_writes_nothing` |
| g. A frozen clock, no sleeps | every test passes `now` |

The review round adds these tests:

| Rule | Test |
|---|---|
| The order of the three time limits | `test_the_handler_timeout_is_below_the_lease_and_the_idle_timeout` |
| A hung handler fails its try, and the next org runs | `test_r8_a_hung_handler_times_out_and_the_next_org_still_runs` |
| `jobs.failed` logs once, at the last try only | `test_r8_a_job_that_fails_for_good_logs_jobs_failed_once` |
| One summary line for a tick | `test_a_tick_that_ran_a_job_logs_one_summary_line` |
| The worker reads the clock for each job | `test_r8_the_worker_reads_the_clock_for_each_job` |
| A lost settle rolls back the handler | `test_r8_a_complete_that_changes_no_row_rolls_back_the_handler` |

BR-1b-a adds these tests:

| Rule | Test |
|---|---|
| A detached handler runs with no session and no pooled connection | `test_r8_a_detached_handler_runs_with_no_session_open` |
| A detached handler that lost its lease settles nothing | `test_r8_a_detached_handler_that_lost_its_lease_settles_nothing` |
| An intent mark stops a second provider call | `test_r8_an_intent_mark_stops_a_second_provider_call` |
| A detached handler must settle its job | `test_r8_a_detached_handler_must_settle_its_job` |
| A detached handler that hangs fails as `HandlerTimeout` | `test_r8_a_detached_handler_that_hangs_times_out` |
| A hang in the database keeps the `HandlerTimeout` label | `test_r8_a_handler_that_hangs_in_the_database_fails_as_a_timeout` |
| Prune deletes only the old terminal rows of the bound org | `test_r8_prune_deletes_only_old_terminal_rows_of_the_bound_org` |
| One prune job for each org and day, and no statement after the seed | `test_r8_run_org_seeds_one_prune_job_for_each_org_and_day` |
| No prune job with no prune handler | `test_r8_no_prune_job_is_seeded_with_no_prune_handler` |
| The register modes, and the prune kind at import | `test_register_takes_a_mode_and_refuses_another`, `test_the_prune_kind_is_registered_at_import` |

The review round 1 of BR-1b-a adds these tests:

| Rule | Test |
|---|---|
| The backoff of a slow try starts at its end | `test_r8_a_slow_try_takes_its_backoff_from_its_end` |
| An uncertain send fails with a named error and `jobs.failed` | `test_r8_an_intent_mark_stops_a_second_provider_call` |
| A detached kind that is not idempotent gets one try | `test_r8_a_detached_kind_that_is_not_idempotent_gets_one_try` |
| One prune run takes a capped number of rows | `test_r8_one_prune_run_takes_a_capped_number_of_rows` |
| A prune that bypasses RLS takes the bound org only | `test_r8_a_prune_on_a_session_that_bypasses_rls_takes_the_bound_org_only` |

## 8. Out of scope of BR-1a and BR-1b-a

- The rest of BR-1b: move the reminder loop, send-later and the agent-run
  sweeps onto the queue. No producer of provider work exists yet.
- A heartbeat that extends the lease of a long detached handler.
- AUTO-2: at-most-once unattended runs. Section 9 has it.
- The 18:30 close-out, the phrase step and the delivery of the brief. BR-2a-1
  built the planner and the gather (`core_brief.md` §10).
- Any change to the apscheduler uses, any producer and any UI.
- A production deploy and the flip of `JOB_QUEUE`.

## 9. The ledger of unattended runs (AUTO-2)

A run with nobody watching must happen at most once for each slot. A brief
that a crash cut must not go to the member a second time. The ledger gives
that rule. AUTO-2 is the first slice (Metorite #814).

| Part | Path |
|---|---|
| The tables | `infra/postgres/313_unattended_ledger.sql` (the number can change at merge, R1) |
| The one writer | `apps/services/gateway/gateway/jobs/unattended.py` |
| The first user | `apps/services/gateway/gateway/reach/loop.py`, the brief send |
| The fence | `tests/unit/test_unattended_ledger.py` (R8 and a fake clock) |

### 9.1 The tables

- `unattended_runs` holds one row for each job, slot and org. The unique key
  is `(organization_id, job, slot)`. The state is `started`, `ok`, `failed`,
  `unknown` or `stalled`. The row keeps the error class and the incident.
- `unattended_incidents` holds the failures of one job and one error class.
  One `open` row stays for each pair, with a count and `last_seen`. A
  partial unique index holds this rule.

Both tables are tenant-scoped with FORCE RLS. No statement names an org. The
column DEFAULT writes the bound tenant (R5).

### 9.2 How a run moves

1. `begin(org, job, slot)` inserts the row. Its session commits BEFORE the
   work starts.
2. When another run holds the slot, `begin` answers `fresh=False` with the state of
   the earlier run. The caller does not run the job.
3. The caller does the work. Then `finish(org, run, state=...)` ends the
   row. A state other than `ok` counts a failure in its incident.
4. A send that possibly reached the provider ends `unknown`. Nobody retries
   it.
5. Work that surely reached no provider calls `release(org, run)`. The
   started row goes, so a later `begin` of the slot is fresh.

**The rule: a slot is taken only once a send may have run.** An empty
brief, or an error before the send, did not reach the provider, so it gives
the slot back. An error after the send began keeps the row, and nobody
retries it. `release` deletes only a `started` row, so a run that ended
keeps its row.

`once(org, job, slot, work)` joins the four steps. Work that raises
`OutcomeUnknown` ends `unknown`. Another error ends `failed`, and `once`
raises it again.

### 9.3 A run with no end

A `started` row is an orphan in two cases:

- Another process began it. Each process has its own `RUNNER` token, so a
  restart reads the rows of the earlier process as orphans.
- Its `progress_at` is older than 10 minutes (`STALL_AFTER`).

`recover` and `begin` mark an orphan `unknown`, and nothing runs it again.
Call `recover` before any other check that can skip the slot. A crash after
the intent mark of a send leaves the domain row half done. The other check
skips that row, so only `recover` can mark the run.

### 9.4 The stall guard

`run_guarded(org, run, work)` gives the work a `StallGuard`. The work calls
`guard.progress()` as it moves. When no progress comes for 10 minutes, the
guard cancels the work and the row turns `stalled`. A poll that saw
progress writes `progress_at`.

### 9.5 Incidents and the signals

`record_failure(org, job, error)` adds 1 to the open incident of the job and
the error class. The error class is an exception type name or a short
reason. The text of a failure never reaches a row.

| Event | Level | When |
|---|---|---|
| `unattended.incident_opened` | error | The first failure of a job and an error class. One line for each incident |
| `unattended.incident_repeat` | debug | A later failure of an open incident |
| `unattended.run_unknown` | warning | An orphan turned `unknown` |
| `unattended.run_stalled` | warning | The stall guard stopped a run |
| `unattended.finish_lost` | warning | `finish` changed no row, because the run already ended |
| `unattended.slot_taken` | info | `begin` found the slot taken |
| `unattended.slot_released` | info | `release` gave a slot back |

Until alert delivery exists, `unattended.incident_opened` is the one alert
of an incident. Nothing closes an incident yet.

### 9.6 Reach

With `UNATTENDED_LEDGER` on, the Reach loop uses the ledger in two places:

- **The brief send.** The free text brief, the template brief and the full
  brief each commit a run of job `reach.brief` before the send. The slot is
  the outbox key of the brief (`plan.brief_key`), so the ledger key and the
  outbox key agree.
- **The member pass.** A pass that times out or fails counts in an incident
  of job `reach.member`. A pass writes no run row, because it runs each
  minute.

Reach sets a mark just before `channel.deliver`. A brief send with no mark
gives its slot back. Examples are an empty brief, a duplicate, and an error
before the outbox row, such as a failed read of the name. Then a later pass sends
the brief when cards arrive. An error after the mark ends `failed`, and
nobody retries it.

A brief send that ends `failed:send_unsure` is `unknown`. Then the full
brief does not follow it as a retry. A brief run that is still `started`
blocks the full brief too, because its end is not known yet. Reach does not
run on the queue in this slice.

### 9.7 How to use it from a job

A job that sends must run at most once. Enqueue it with `max_attempts=1`,
so a lost lease fails the job and does not run it again. The handler that
calls a provider needs the detached mode of section 5a (BR-1b). The ledger
row is its intent mark:

```python
from acb_common.db import current_tenant
from gateway.jobs import unattended

async def send_brief(db, payload: dict) -> None:
    org = current_tenant()  # run_org binds the org of the job
    run = await unattended.begin(org, "brief.send", payload["slot"])
    if not run.fresh:
        return  # the slot ran, or its outcome is unknown
    ...  # the send, with no session open (section 5a, detached mode)
    await unattended.finish(org, run, state="ok")

# The producer, inside its own tenant_session(org):
await queue.enqueue(db, "brief.send", {"slot": slot}, max_attempts=1,
                    dedupe_key=slot)
```

Work that touches only the database needs no ledger. The queue commits its
writes and `done` together.

### 9.8 The switch

`UNATTENDED_LEDGER` (setting `unattended_ledger`) is default OFF. With it
off, `begin` answers a run with no id and writes nothing, and each other
function does nothing. Reach behaves as before. The one reader is
`unattended.ledger_enabled()`. A flip on a box is the gate
`enforcement-flip`. `env_guard` refuses the key from a tenant.

### 9.9 Acceptance of AUTO-2

| Item | Test |
|---|---|
| 1. A run killed after `begin` does not run again, and one row stays | `test_r8_1_a_run_killed_after_begin_does_not_run_again` |
| 2. A send killed after the intent mark is `unknown`, and sends no more | `test_r8_2_a_send_killed_after_the_intent_mark_is_unknown` |
| 3. Five failures give one incident with count 5, and another org sees none | `test_r8_3_failures_group_into_one_incident_for_each_class` |
| 4. No progress for 10 minutes is `stalled`, and progress is not | `test_4_no_progress_for_10_minutes_is_stalled`, `test_4_a_run_that_calls_progress_is_not_stalled`, `test_r8_4_a_run_with_no_progress_is_stopped_and_stalled` |
| 5. A Reach brief on one day gives one ledger row | `test_r8_5_a_reach_brief_on_one_day_gives_one_ledger_row` |
| 6. With the switch off, no write, and Reach as before | `test_r8_6_with_the_switch_off_reach_writes_no_ledger_row`, `test_the_ledger_is_dark_by_default`, and `tests/unit/test_reach_loop.py` |

### 9.10 Out of scope of AUTO-2

- The delivery of an alert to an admin, and the bell. These stay owner-only.
- A UI, a retry of a send, a new queue, and a change to `reach_outbox`.
- The workflows scheduler (after H4), My Day and the BR-2a brief wiring.
- A production deploy and the flip of `UNATTENDED_LEDGER`.

## 10. The headless turn (AUTO-8a)

One job of kind `auto.turn` runs one capped turn of the assistant for one
goal, with no person present. `proactive_agent.md` §4.4 holds the design.

| Part | Path |
|---|---|
| The handler | `apps/services/gateway/gateway/jobs/headless_turn.py` |
| The goal and the cap rule | `packages/acb_common/acb_common/goal_store.py` |
| The switch | `HEADLESS_TURN_ORGS`, default empty. The one reader is `headless_turn.headless_allowed` |
| The fences | `tests/unit/test_headless_turn.py`, and `tests/unit/test_headless_turn_r8.py` (R8) |

- **The kind.** `auto.turn` uses the detached mode, and it is not
  idempotent. So the worker gives each job one try. `register_jobs` registers it only when `JOB_QUEUE`
  is on. No production code enqueues it.
- **The payload** is `{goal_id, candidate}`, with no other key. Another key
  gives up with `BadPayload`. The member comes from the goal row, never from
  the payload.
- **The ledger.** The turn runs inside `unattended.once`, and the slot is
  the job id. At the cap the ledger row ends `ok`, because `cap_reached`
  lives on the goal row.
- **The time limit.** A turn has 120 seconds, and 180 seconds at most. The
  clock starts in `run()`, before `unattended.recover`. That bound and a
  settle margin of 60 seconds stay at or below `HANDLER_TIMEOUT`. The meter
  and the record of a round each get a share of the margin, and the share
  grows with the time left before the deadline (`_share`).
  `test_the_caps_are_bounded` fences the order.
- **The mark of a call (AUTO-8b-2a).** Before each call, the turn writes a
  mark on the goal (`goal_records.job_id`). The record of the round clears
  the mark in the same write. A mark that stays means a lost round: the next
  turn of that goal charges the rest of the budget, blocks with `cap_reached`
  and makes no call. A mark that cannot be written makes no call, and the job
  gives up with `MarkFailed`.
- **The meter (AUTO-8b-2d).** The default meter reads the spend of the run
  of a round at the Console door `POST /registry/usage/run`. A door error
  before the first call makes no call: the job gives up with
  `CostReadFailed`, and `headless_turn.cost_read_failed` logs at error. A
  meter that does not answer in time gives up with `NoCostReader`. A door
  error after a call charges the rest of the budget. A round that the time
  cap cut, or whose call raised, reads no meter and charges the rest too,
  because the Console can write the row of that call after a read.

| Event | Level | When |
|---|---|---|
| `headless_turn.skipped` | info | The job made no model call: the switch is off, the goal takes no round, the member left, or no candidate exists. The line names the reason |
| `headless_turn.ended` | info | A turn ended, with its outcome and its count of rounds |
| `headless_turn.cap_reached` | info | A round moved the goal to its cap. One line for each goal |
| `headless_turn.no_cost_reader` | error | The meter did not answer in time, or answered no number, before the first call. So the turn made no model call |
| `headless_turn.cost_read_failed` | error | The Console spend door failed before the first call: no proven member, no wiring, no answer, a refusal or a bad answer. The line names the code and `status_class` (`4xx`, `5xx` or `none`), never the body. The turn made no model call, and the job gives up with `CostReadFailed` |
| `headless_turn.round_cut` | warning | The time cap cut the call of a round (`TimeCap`), or the call raised. The round read no meter and counts as the rest of the budget |
| `headless_turn.cost_unknown` | error | The meter failed or timed out (`MeterTimeout`) after a call, so the round counts as the rest of the budget |
| `headless_turn.round_unrecorded` | warning | The turn did not record a round, because the goal changed twice or is not active now |
| `headless_turn.round_unrecorded` | error | The record of a round timed out (`RecordTimeout`). The cost of that round does not reach the goal, and the job gives up with `TurnFailed`. The mark stays on the goal, so the next turn blocks |
| `headless_turn.lost_round` | error | A goal holds a mark from a turn that died. The turn charges the rest of the budget and blocks the goal. The job can give up with `LostRound` |
| `headless_turn.mark_failed` | error | The mark could not be written, so the turn made no model call. The job gives up with `MarkFailed` |
| `headless_turn.meter_failed` | error | The meter failed after an earlier call in the same turn. The job gives up with `MeterFailed` |
