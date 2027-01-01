# Proactive agent — Mira acts for each person without being asked (WS-AUTO)

> **Product:** Metorite · **Feature:** automations, standing watches and the chase, on a trust ladder · **Updated:** 2026-12-09 · **Owner:** vjvarada
> **Status:** 📋 **SPEC, EIGHT SLICES BUILT.** The first slice of AUTO-2 is merged (PR 1442, migration 313, dark): the run ledger, the incidents and the stall guard. The brief is its only caller. AUTO-3 is decided (D131). AUTO-7a is merged (PR 1615). H-328 is merged (parts (a) to (c), and task 566 S4). **AUTO-7b is built, dark behind `AUTO_PARK_ORGS` (task 1411), and waits for review** (§4.2, §9). **AUTO-8a is on main (PR 1878), dark behind `HEADLESS_TURN_ORGS` (task 1392). It has no production caller, and its tests prove it** (§4.4, §9). **AUTO-8b-1 is merged (`b70734959`, PR 1945, 2026-11-08, task 2194).** The settle of a round has a time limit, and each round checks the bound of the goal cap (§4.4). **The owner decided AUTO-8b-2 on 2026-11-08 at 04:50 UTC, on task 2230: "Build all three, dark."** The three are the Console door for the spend of a run, the lower-only ceiling header and the attribution seam. §9 splits them into four slices, 8b-2a to 8b-2d (tasks 3080 to 3083). **AUTO-8b-2a is merged (`9a81e72ec`, PR 2201), dark.** A mark on the goal before each call keeps the cost of a lost round. The slice also repairs the six P2 notes of the AUTO-8b-1 review (§4.4). **AUTO-8b-2d is built, dark, and waits for review (task 3083).** The Console door `POST /registry/usage/run` gives the spend of one run, and the default meter of the turn reads it (§4.4). **AUTO-8b-2b is merged (PR 2206, task 3081, 2026-11-13):** the header `X-CC-Run-Ceiling` can only lower the ceiling of 500. It is inert until the owner turns on `CUSTOMER_CONSOLE_SPEND_GATE`. The board holds the state of 8b-2c. **The owner answered AUTO-Q1 on 2026-11-06** with the recommended option (D192, §12).
> **Verified against code on 2026-11-02 at `ce29836ea`.** Each path in §10 was read on that commit. The AUTO-7b paths were read again on `0591d53b3` (2026-11-04). The AUTO-8a paths were read on `2d2e71978` (2026-11-05). The AUTO-8b-1 paths were read on `6c8d48d81` (2026-11-08), the base of the branch `auto-8b-mt-57b4e62c`. The AUTO-8b-2d paths were read on `ecd99b003` (2026-11-13). The line numbers of Open Instinct come from a read on 2026-11-02, and no code of it ran.
> **Board:** WS-AUTO in `work_plan.md` §2.1. **Decision:** D161, and D192 for the answer of §12. D75, D100, D103, D124, D129, D131, D132, D140, D145 and workflows G5 bind it.
> **Metorite:** project "Automations", epic 807, this spec task 1396. The slices are AUTO-1 (816), AUTO-4 (817), AUTO-5 to AUTO-10 (1389 to 1394). AUTO-8a is task 1392, AUTO-8b-1 is task 2194 and AUTO-8b-2 is task 2230. Its four slices are tasks 3080 to 3083. AUTO-2 is task 814, AUTO-3 is task 815 and AUTO-Q1 is task 1395.

> **Prepared work (D262, 2026-12-09):** §13. Mira prepares the work that arrives, and a person approves each act that leaves the company. Epic "PW · Prepared work" (task 5786) in the project Proactive Intelligence. PW-0 is task 5709. The Company map is §13.10.
> **Company map (2026-12-12): MAP-2 and MAP-3 BUILT. The pane is LIVE in the menu** since 2026-12-12 (owner, task 5811, answer 03d0981d). The sales stretch (enquiries, quotes, orders won) is on `main`, behind `COMPANY_MAP_ORGS` (`*` on production), with the pane `/company-map` as `live` under "Across teams", gated on the feature `crm` (§13.10 "Built: the sales stretch"). MAP-1 (the books) and MAP-4 are not built.

> **Research first:** the comments "Research notes, 2026-11-02 (Open Instinct)" on epic 807, copied into §8, and the Hermes research of 2026-10-27.
> **Gate summary:** every slice is AGENT-SAFE. A flag that spends credits stays the owner's flip. A slice that changes what a member sees follows the D145 loop.

---

## 0. Thesis

Mira acts for each person without being asked, within limits that the person sees. Today Metorite gives insight. The owner wants automated work, and then proactive tasks. The owner said Metorite should feel like more of an agent for every person in the company.

**The workflows engine owns the triggers.** It has cron, event and webhook triggers. There is no second scheduler (workflows G5).

**The job queue owns the capped headless turn.** `jobs/worker.py` with `unattended.run_guarded` runs one Mira turn with no session. It is one queue, not a second loop.

**Reach and My Day are the only mouth.** An unattended turn says nothing, or it makes one `tell_me()` call. It has no other way to reach a person.

**A standing watch is a template.** It is a time watch, an event watch, a digest or a chase. It is never a raw cron prompt.

**The person sees the limits.** Each automation has a trust level, a channel and a cost. The person can list, pause and delete it.

---

## 1. Scope and non-goals

### 1.1 In scope

1. **The trust ladder** (§5): Suggest, Ask each run, Act and report (D131).
2. **Automations from chat** (AUTO-1) on the workflows scheduler, and **one list** of them (AUTO-4).
3. **Standing watches** from chat (AUTO-5), as templates.
4. **Silent by default** (AUTO-6): Reach is the mouth.
5. **A run with no person cannot approve its own action** (AUTO-7).
6. **A headless turn with a credit cap** (AUTO-8).
7. **The chase** (AUTO-9) and **the record of what Mira told me** (AUTO-10).

### 1.2 Non-goals

1. **No per-person VM or desktop.** One VM for each person breaks the cost model. Customer code never runs in our process.
2. **No new channel.** WhatsApp and web push exist. We add no iMessage.
3. **No payments layer.** Money needs the owner.
4. **No third-party agent stack.** Metorite is multi-tenant Postgres with RLS.
5. **No state in files.** State lives in tenant tables.
6. **No raw cron prompt.** Open Instinct's cron has no cap, no ledger and no budget.
7. **No mail to an outside person** from an unattended run (CLAUDE.md §3a rule 3). An outside send stays a D131 act that always asks.
8. **No agent-to-agent work inside one company** now. `agent_asks` and `nudge_task` exist. Revisit after AUTO-5.

---

## 2. What exists today

| Piece | Where | State |
|---|---|---|
| The workflows engine | `apps/services/gateway/gateway/routes/workflows/` (`scheduler.py`, `triggers.py`, `hooks.py`, `service.py`) | Cron scan every 30 seconds (`scheduler.py`, `_scan_once` line 111), event dispatch (`triggers.py`, `dispatch_event` line 46), a webhook route (`hooks.py`, `workflow_hook` line 68) and approval nodes |
| The tenant gap | Same files. `grep "await _get_db()"` finds 12 hits in `routes/workflows/` | Schedule, event, webhook and manual runs bind no tenant. In production FORCE RLS gives such a read zero rows. **H-328 (task 856) closes this, and it blocks any second org** (§6) |
| Workflow publish | `routes/workflows/publish.py` (`POST /{workflow_id}/publish`, line 49) | An HTTP route that needs `PUBLISH_PERMISSION`. **Chat has no tool that saves or publishes a workflow.** The Studio tools draft only |
| The job queue | `gateway/jobs/queue.py`, `worker.py` | `detached` mode for a model call. `idempotent` flag. Dark: `worker_enabled()` reads `job_queue` |
| The run ledger | `gateway/jobs/unattended.py` (`begin` line 202, `run_guarded` line 369), migration `infra/postgres/313_unattended_ledger.sql` | **Built, dark** (`unattended_ledger`). At most once per `(org, job, slot)`, an orphan mark, one incident for each job and error class, and a stall stop after 10 minutes. `brief/run.py` is the only caller |
| What AUTO-2 does not cover | — | The workflows scheduler, Reach and My Day do not call the ledger yet |
| Reach | `gateway/reach/requests.py` (`tell_me` line 208), `reach/classes.py` | A judge, a cap, quiet hours, a 15-minute batch and a dedupe. `SOURCES` is `email.rule`, `chat` and `workflow` (line 44). The limits are `BACKLOG_LIMIT` 20 and `SELF_DAILY_LIMIT` 20 |
| Reach requests table | `infra/postgres/271_reach_requests.sql` | `source` is `TEXT NOT NULL` with **no CHECK**. The allow-list is only the Python set |
| Today's approvals | `gateway/chat_supersede.py`, `routes/email/automation/held_card.py`, `infra/postgres/66_pending_actions.sql` | `request_confirmation` asks the acting member in a chat. `pending_actions` has no approver column. Neither knows a run with no person |
| Nudges and watches in chat | `apps/skills/skill-projects/skill_projects/manifest.py` (lines 304, 313, 487) | `nudge_task`, `set_reminder` and `watch`. `watch` follows one task or project. Nothing holds "keep watching X for me" |
| The goal record | WEB-10 (`web_research.md` §6.1) | **Built dark.** Migration 325 and `acb_common/goal_store.py` hold `goal_records` and `cap_reached`. The dark headless turn of AUTO-8a is the one caller |
| The credit ledger | `apps/services/customer_console/customer_console/credits.py` | `usage_event` rows live here, in the console service |
| The trust ladder | `work_plan.md` §3, D131 | Decided 2026-10-27 |

**⚠️ Two changes since the task text.**

1. **AUTO-8 uses the goal record.** WEB-10 merged on 2026-11-01. `goal_store.record_round` holds the rounds and the cost, and it returns `cap_reached`. AUTO-8 calls it and keeps no counters of its own.
2. **AUTO-6 has no CHECK to widen.** The task says to add `automation` to the allowed `tell_me` sources "with its CHECK". `reach_requests.source` has no CHECK. The change is one word in the Python set `SOURCES`, plus a plan-text word in `reach/plan.py` line 299.

---

## 3. The model

```text
trigger                      candidate check              headless turn              mouth
(workflows: cron, event,  →  (cheap, no model call)  →   (jobs/worker.py +     →    tell_me() → Reach
 webhook; AUTO-5 template)   found nothing = stop         run_guarded, capped)        or silence
```

1. **A trigger fires.** It is a workflows trigger (AUTO-1) or a watch template (AUTO-5). It runs as the member who made it, with that member's access.
2. **A candidate check runs first** (§4.3). No candidate means no model call.
3. **The headless turn runs** (AUTO-8), under a tool list, a round cap, a time cap and a credit cap.
4. **The turn ends in silence or in one `tell_me()` call** (AUTO-6). Reach judges the message and budgets it.
5. **The ledger records the run** (AUTO-2). A repeat of the same slot never runs twice.

---

## 4. The rules

### 4.1 Silent by default (AUTO-6)

A proactive agent that speaks on each run gets muted in a week. So an unattended turn ends in exactly one of two ways: silence, or one `tell_me()` call. It has no other way to reach a person. It cannot call the chat, the bell or email directly. A quiet mode allows side effects only, with no message, for a run that only updates a record.

### 4.2 A run with no person cannot approve its own action (AUTO-7)

The server marks each unattended run `no person present`. The mark never comes from model output or from tool input. A marked run cannot answer a confirmation, cannot answer an elicitation, and cannot settle a `pending_actions` row. Without this rule, a prompt injected into a page or a mail could approve its own write while nobody watches.

**AUTO-7 extends a mark that exists.** `ask_tools._CARDS_REFUSED` (`packages/acb_skills/acb_skills/ask_tools.py` line 57) is set at `executor.py` line 6018 from `shows_cards`. **A caveat:** the Copilot SDK JSON-RPC thread may read a fresh context. So a fence must verify the `carry_run_context` claim, and must not trust it.

- **AUTO-7a.** A second ContextVar `no_person_present`, which only server code sets. It is set in the job worker's handler dispatch, and in `_execute_run` for a trigger in `UNATTENDED_TRIGGERS` (`schedule`, `webhook` and `event`). An `api` run stays unmarked, because a chat starts it and its card can reach that chat. A known gap: an `api` run that a marked run starts loses the mark after a person approves its gate. AUTO-8 must close that gap before it lets an unattended turn write. Refusals sit in `broker.approve` and `reject`, in the workflow resume, and in the elicitation answer. `request_confirmation` returns deny.
- **AUTO-7b (built, dark).** Park and ask, for WORKFLOW runs only. A marked run that reaches an approval gate parks there. With `AUTO_PARK_ORGS` and `DECISIONS_ORGS` on for the run's org, the gate asks ONE person through ONE decision (ALN-2a): the workflow's owner, `workflows.owner_email`. The subject is a private task in the owner's personal project, one for each parked gate. The task sends no `pm.task.created` event, so a parked gate cannot start a workflow that parks again with no end. The task, the decision and the pause row commit in one transaction. In each other case the gate files the broker proposal of AUTO-7a, and it never files both. The wait scan settles a parked gate from the decision row only. A yes of the owner resumes the run once, any other answer ends it, and the DB clock ends an unanswered one after 7 days. The scan tells the owner once, as a comment on the task. After a resume the run keeps its mark, so a second gate parks again. `resume_run` now claims the pause and the run with a compare-and-set. The module is `routes/workflows/park.py`. Two limits hold. First, the wait scan settles a parked gate only for an org on `WORKFLOW_UNATTENDED_ORGS`. If the org leaves that list, a yes resumes nothing and no expiry ends the run. That stays so until the org is on the list again. Second, a webhook run and an event run carry no org today, so their gates always take the broker door. Out of scope: an agent turn and a park inside a model turn (AUTO-8), and the decision card on My Day (ALN-2b).

### 4.3 A candidate check before any model call

Task 469 says it well: use triggers, and do not poll the model. An event, or one daily query, finds a candidate. Only then does the model run. A watch with no candidate costs no model call. The check is code. It reads the same tables the member can read.

### 4.4 A credit cap on each turn (AUTO-8)

Each turn has a tool list (read tools by default), a round cap, a time cap and a credit cap. At the cap, the turn stops and reports that once. The paying member comes from our own tables, through `job_member_scope`. The Router writes a `usage_event` row for each model call of the turn. A kill switch stops all headless turns for an org.

**`cap_reached` lives on the goal row, not on the run row.** `goal_store.record_round` writes it on the `goal_records` row of the turn, in the write that records the round. The table `unattended_runs` holds no cap state, so the ledger row of the turn ends `ok`.

**AUTO-8a (built, dark).** The detached kind `auto.turn` runs one turn for one goal of kind `headless.turn`. The module is `gateway/jobs/headless_turn.py`. The kind registers only with `JOB_QUEUE` on, and no production code enqueues it. The payload is `{goal_id, candidate}` and nothing else. The member is `goal_records.member_email`, read under RLS, and never comes from the payload.

The handler takes these steps in order. A payload of another shape gives up before step 1.

1. It starts the clock of the turn and calls `unattended.recover` for its slot. So the time cap holds the checks below too.
2. It reads `HEADLESS_TURN_ORGS`.
3. It reads the goal as its member. A goal that allows more than 50 credits gives up with `CapTooHigh`.
4. It checks that the member is still in the org.
5. It runs the candidate check. No candidate means no model call, and the goal does not change.
6. It begins the ledger row and runs the rounds under the stall guard.

Before each round, the turn reads the flag and the goal again. So the flag is the kill switch, and an org that leaves the list stops before its next round. Each round checks the bound of 50 credits again. So a goal that another write raises over the bound between two rounds gets no next round.

**A rule for the producer (AUTO-1 and AUTO-5).** The producer must set `dedupe_key` to the goal id, so one goal has at most one live turn in the queue. No producer exists yet, so this rule is ADVISORY (R7) until the producer slice names its fence.

**The caps of AUTO-8a.** A turn runs 5 rounds at most, and 120 seconds for the whole turn. Module constants bound both. The credit cap is the cap of the goal, and a goal that allows more than 50 credits gets no turn. `goal_store.cap_block` is the one cap rule. A round whose cost the meter cannot read counts as the rest of the budget, so the goal blocks.

**The real meter (AUTO-8b-2d, task 3083, built, dark).** The default meter `console_meter` reads the credits of the run of a round at the Console door `POST /registry/usage/run`. It calls `acb_auth.console_resolve.run_spend_on_console` as the payer of the goal. It reads only when `job_member_scope` bound that member VERIFIED on the task. The door is on `BillingReadCaller`, and its body is `{"actor_email", "run_id"}` with `extra: forbid`. The Console derives the org from the deployment key and the member, as the Router did when it metered the call (R11).

A 200 answers `{"credits": "7.5000"}`, the `store.run_spend` sum of `billed_credits`. An unknown run reads `"0.0000"`, and the door writes nothing. The door refuses `org_slug` with 400, and an extra field or a bad UUID with 422. It refuses the operator token, an unknown member and an org with no `can_use_ai` with 403. A member of two orgs gets 409. `RUN_SPEND_DOOR` is not in `BILLING_READ_DOORS`, because each entry there has a browser route.

**A door error.** Before the first call, a door error makes no call. The job gives up with the reason `CostReadFailed` and logs `headless_turn.cost_read_failed` at error. After an earlier call of the turn, the reason is `MeterFailed`. A door error after a call charges the rest of the budget, so the goal blocks with `cap_reached`. A failure never reads as 0.

A door answer that is not a string with 4 places is a door error too (`CostReadFailed`, code `BadAnswer`). A meter that does not answer in time gives up with `NoCostReader`. The log line names the code and the HTTP status class, never the body. So a 403 and an outage read differently.

**A cut call charges the rest.** A round that the time cap cut, or whose call raised, reads NO meter. It charges the rest of the goal's budget, so the goal blocks with `cap_reached`, and it logs `headless_turn.round_cut`. A round whose call raised still gives up with `TurnFailed`.

The reason: the Console route of a call (`chat_completions`) is a sync route in a thread pool, so a cancel does not stop it. It can finish the provider call and write its usage row after a read. A read at the cut would then be low, and a later turn would get room that the goal does not have. The trade-off: a cut turn gives up the rest of that goal's budget. The member who owns the goal can raise its cap.

**The flip waits for all three.** The owner flips `HEADLESS_TURN_ORGS` and `CUSTOMER_CONSOLE_SPEND_GATE` only when 8b-2b (the ceiling header), 8b-2c (the attribution) and 8b-2d (the real meter) are ALL on main. 8b-2b is merged. 8b-2c and 8b-2d are dark, so they may merge in any order.

**No unmetered tool.** The tool `crm_search_notes` embeds its query through a billed Console call that carries no run id. So neither the meter nor the ceiling sees that cost. `headless_tools` drops each tool of `UNMETERED_TOOLS`, and `DEFAULT_TOOLS` no longer holds `crm_search_notes`. A name leaves that set only when its billed call carries the run id of the round. A source scan in `tests/unit/test_headless_turn_meter.py` finds a tool that reaches a billed gateway route or imports a billed client.

**The runner stays non-streaming.** A streamed call writes its usage row after its last frame (`customer_console/router.py`, `relay_stream`). So a read just after a streamed call can be low. `run_worker` calls `run_agent`, the batch path, and that path runs MAF's buffered `agent.run`. The buffered Console path (`chat_completions`) writes the row in `_record_completion`, in its own transaction, before it answers. A source fence holds both halves (`test_headless_turn_meter.py`).

**A lost usage row.** ADVISORY (R7), with no fence. `_record_completion` logs a write fault (`router.metering_failed`) and still answers the call. Then the read of that round is low. The round cap, the time cap and the goal cap of each later round still bound the turn.

**Read tools only.** One round is one `run_agent` run of the internal agent `worker`, with one bound job and `no_egress`. The job holds only tools that the risk registry marks `read_only` and not `open_world`. The pin of the worker refuses every other tool. The runner binds 4 model calls and a tool loop of 90 seconds on the job of each round (`headless_turn.ROUND_CALLS`, `ROUND_LOOP_BUDGET_S`, CAPS-2). AUTO-8a changes no code of `orchestrator/executor.py`.

**The settle of a round (AUTO-8b-1).** After a call, the turn reads the meter and records the round. These two steps have `SETTLE_MARGIN_S` (60 seconds), and each step takes a share of it that grows with the time left (`_share`). The bound of the time cap (180 seconds) plus the margin stays inside `worker.HANDLER_TIMEOUT` (240 seconds). That stays inside the lease of the job (300 seconds). So the worker does not cancel a turn while it records a round.

A meter that does not answer in time charges the rest of the budget: the cap minus the credits used. So the goal blocks with `cap_reached`. A record that does not end in time logs `headless_turn.round_unrecorded` at error, and the job gives up with `TurnFailed`.

The settle catches the timeout of its own scope and the errors of its own step. A plain cancel goes through. A database driver can turn a cancel into an error of its own. Then the meter step charges the rest of the budget, so it fails closed (AUTO-8b-2a).

**The settle after AUTO-8b-2a.** The meter after a call gets `max(part, deadline + part - clock())`. The record gets `max(part, deadline + 2 * part - clock())`. A part is a third of `SETTLE_MARGIN_S`.

An unknown cost charges the rest of the goal version that the record writes. A meter that fails after an earlier call of the turn gives up with `MeterFailed`, not `NoCostReader`. The report has a limit of half a part, and AUTO-6 must keep a limit when the report becomes a Reach message.

**Limits.** ADVISORY (R7), with no fence: no credit stop happens inside one call. The cost of a round is known only at its end, so the last round can go past the goal cap. The goal cap is the cap. The Router's `RunCeiling` is a fixed tripwire of 500 credits for each run, and the Router checks it before each model call. It does not stop a turn at the goal cap.

**The mark of a call (AUTO-8b-2a, task 3080, built, dark).** Three paths lose the cost of a round. They are a record that times out, a stop of the worker during the call, and a stop during the settle. The release stops the worker after 30 seconds (`worker.STOP_GRACE_SECONDS`). So before each call, the turn writes its queue claim id in `goal_records.job_id`. The record of the round clears it in the same UPDATE (`record_round` with `clear_job_id=True`).

A goal that still holds a mark had a call with no record. The next turn charges the rest of the budget, blocks with `cap_reached`, and makes no call. A failed mark write makes no call either. The turn never compares a mark with its own claim id. A later try of the same job reuses the claim id, so its mark is the mark of a try that died.

Fences: `tests/unit/test_headless_turn.py`, `tests/unit/test_headless_turn_r8.py` and `tests/unit/test_goal_record_r8.py` (R8).

**The attribution seam (AUTO-8b-2c, task 3082, built, dark).** Before it, `run_agent` bound the agent name `worker` and the app `chat`, so the usage row did not name `auto.headless`. The rounds now run inside a ContextVar scope `run_attribution_scope(app="auto", agent="auto.headless")` in `acb_common/_log.py`. Only `headless_turn.py` binds it. Inside the scope, `run_agent` binds `auto.headless` and `auto`, and the worker's client sends no fixed `X-CC-Agent`. So the request carries `X-CC-Agent: auto.headless`, `X-CC-Module: auto`, the proven member and the run id of the round.

AUTO-8b-2b (task 3081) adds the header `X-CC-Run-Ceiling`. It can only lower `RunCeiling`. **Built, dark.** These are the rules:

- At the start of each round, the turn sends the cap minus the credits used, with 4 places, rounded down (`headless_turn.round_ceiling`, `acb_llm.attribution.run_ceiling_scope`). Only `headless_turn.py` binds the scope, so a chat call sends no header.
- The gateway forwards the raw value on both hops of `/v1`, and parses nothing.
- The Console parses the value in both auth arms, and `credits.run_ceiling_for` takes min(h, 500). No header gives 500.
- The grammar is ASCII digits, at most 12 before the point and at most 4 after it. Any other value gets HTTP 400 `run_ceiling_invalid`, and the empty string does too. A bad value never falls back to 500.
- A ceiling with no `X-CC-Run` gets 400 too, because a call with no run has nothing to bind.
- The 400 holds with the spend gate off, because the header is a wire contract. A value that parses changes nothing until `CUSTOMER_CONSOLE_SPEND_GATE` is on.
- The 400 comes from the auth dependency, so it writes no meter row and needs no migration.

**Status 2026-11-12: known risks of AUTO-8b-2.**

- The Console `_record_completion` swallows a write fault (`customer_console/main.py`, near line 8686), so a read of the spend can be low.
- A streamed call writes its row after the last frame (`router.py`, near line 1346), so the runner stays non-streaming.
- While the rate card has no prices (A1), `billed_credits` is 0, and only the round cap stops a goal. The owner confirms this before the flip.
- The production deployment key needs `billing_read`. Without it the door answers 403, and the turn fails closed.

### 4.5 A cap on each member (AUTO-Q1, D192)

A member has at most 10 standing watches. A higher plan can raise the number, and WS-PLN owns the plan shape. Over the cap, Mira refuses the next watch with a plain message. The member can list, pause or delete a watch in chat and in the list of AUTO-4. The member purge removes the watches of a leaver.

**Who pays.** A watch spends the member's own AI allowance. The confirm card shows "about X credits a month". When the allowance runs out, the watch pauses and tells the member once.

---

## 5. The trust ladder (D131)

| Level | What Mira does |
|---|---|
| **Suggest** | Mira puts a card in My Day. Nothing changes |
| **Ask each run** | Mira prepares the change. The member approves it with one tap, on a card that shows the exact payload |
| **Act and report** | Mira makes the change inside a scope and a spend cap that the member approved once. Each run reports what changed, with Undo |

**The rules of D131.**

1. An automation that Mira proposes starts at Suggest. An automation that a member makes starts at Ask each run.
2. Only the member moves an automation up. After five approved runs in a row with no edit, Mira may offer the next level once.
3. An Undo, a failed run or a change of scope sets the automation back to Ask each run. Mira tells the member why.
4. **Five acts always ask.** The five acts are:
   - money
   - a member or role write
   - a delete
   - a bulk change
   - a send to an outside person that the scope does not name

   D124.2 asks about each of these acts too.
5. An admin can set the highest level for the organization.

AUTO-7 enforces rule 4 for a run with no person present. D131 gives the levels, and this spec adds no level.

---

## 6. The blocker: H-328

**H-328 (task 856) was the named blocker for any second org. It is done, and task 566 S4 closed its last part. This paragraph tells the state before it.** The workflow run lifecycle outside the agent tools names no tenant. A schedule, event or webhook run reads `workflows` unbound. In production FORCE RLS gives that read zero rows, and a write fails.

One limit stays: an agent cannot start a workflow with a long wait. `run_published_workflow` refuses it.

**What it means for this spec.**

1. No slice that makes a schedule, event or webhook run ships to a second org before H-328 lands. That is AUTO-1 and AUTO-5.
2. Slices may build dark in the meantime, and customer zero is one org.
3. H-328 binds the tenant from a stored fact. A trigger uses the workflow row. A sweep uses the run row. The ambient context is never the source.
4. Its check is `git grep -n "await _get_db()" -- apps/services/gateway/gateway/routes/workflows/`. Since task 566 S4, the only hits are the two tenant-discovery reads.

AUTO-7, AUTO-8 and AUTO-6 do not need H-328. They run on the job queue, which binds the tenant.

---

## 7. Safety

1. **Unattended means untrusted input.** A page, a mail or a task that a watch reads can carry an instruction. The turn gets read tools by default and no write tool without a level above Suggest.
2. **The member is the only authority** (D140). A watch runs as its member, with that member's access. It reads nothing the member cannot read.
3. **A repeat is not a retry.** AUTO-2 never retries a send whose outcome is unknown. A lost message is safer than a duplicate.
4. **Fail closed.** No answerer, no cap left, or no candidate: the run stops.
5. **No money and no outside person** (CLAUDE.md §3a rule 3). Both stay D131 acts that always ask.
6. **A nudge goes to a colleague through Metorite,** never to an outside person. A colleague on leave (`people_absences`) is skipped.
7. **Fences** in §11 make each rule fail a test when broken.

---

## 8. What other apps do

The source is the research comment of 2026-11-02 on epic 807. The owner asked: can we reuse the workflows and schedules module for proactivity, or does Open Instinct use a mechanism worth lifting? **The answer is to do both, and the reuse part is far larger.**

**Open Instinct** (`https://github.com/mariagorskikh/open-instinct`, MIT, TypeScript, created 2026-10-03, 429 stars, status 0.1, third party). Read as text on 2026-11-02. No code ran. It has one proactive mechanism: a cron or one-shot prompt that the agent writes for itself in chat.

| Question | What Open Instinct does | Source line |
|---|---|---|
| What wakes it? | An inbound message or webhook, a schedule polled every 30 seconds, an operator task, or another agent. It has no heartbeat and no poll loop. The agent never decides to start | `packages/inkbox/src/events.ts:350-380`, `packages/core/src/scheduler.ts:355-377` |
| Whether to speak | The code has little. The prompt says to reply with nothing. Event ids dedupe. Refusal notices have a limit. The cap of 3 messages a day is only a requirement | `prompt.ts:230-231`, `runtime.ts:104`, `notifier.ts:49-62`, its requirements document, lines 393-434 |
| On the fly | `schedule_create` is a tool, so the agent makes its own cron job in chat. It has no watch-list type. A watch is a prompt on a timer | `packages/core/src/core-tools.ts:123-148` |
| Safety | A scheduled run has `ownerTurn=false` and cannot settle its own approval. This is its best idea | `core-tools.ts:255-262`, `runtime.ts:607-611` |

**We take four things.**

1. A standing watch that the agent writes in chat, as templates and not raw cron (AUTO-5).
2. Silent by default (AUTO-6).
3. An unattended run cannot approve itself (AUTO-7).
4. The follow-up cadence of 3 days, 3 nudges, then escalate (AUTO-9). The source is a requirement, not code: its requirements document, lines 239-245.

**We do not take.**

| Item | Why not |
|---|---|
| The per-person VM and desktop | One VM for each person breaks the cost model. Customer code never runs in our process |
| iMessage | WhatsApp and web push exist |
| The payments layer | Money needs the owner |
| Maritime, Inkbox, Composio and Pi | Each is a third-party stack. Metorite is multi-tenant Postgres with RLS |
| JSON files for state | We use tenant tables |
| Its cron | It has no cap, no ledger and no budget |
| Agent-to-agent work in one company | A good idea for later. Metorite has `agent_asks` and `nudge_task` today. Revisit after AUTO-5 |

**What Metorite has that Open Instinct only writes as a requirement.** Reach builds a judge, a daily cap, quiet hours, a batch and a dedupe (`proactive_reach.md`). The workflows engine has cron, event and webhook triggers.

**Hermes Agent** (`cron/` in NousResearch/hermes-agent, research of 2026-10-27). A schedule from chat, a run ledger, at-most-once dispatch and one incident for each error. AUTO-2 takes the ledger and the incidents. AUTO-1 takes the tool that makes a schedule from chat.

**Gaps that remain after the workflows module.**

1. Event, schedule and webhook runs bind no tenant (H-328).
2. Chat cannot save a workflow. Studio tools draft, and no chat tool publishes.
3. No headless agent turn has a credit cap (AUTO-8).
4. No cross-app "keep watching" matcher exists. Events carry a source and a type only.

**Not verified.** Production flags for Reach, Studio and the unattended ledger. Whether Reach's loop is live for each org. The README's claim of 837 tests. The `computer` package, `hooks.ts` and the gateway source of Open Instinct.

---

## 9. Slices

**Tier** is the review tier of `next-ticket.md` step 1b. Every slice ships dark. Migration numbers are taken at build time (R1).

### Done

| Id | What | State |
|---|---|---|
| **AUTO-2** (814), first slice | The ledger, the incidents and the stall guard: `jobs/unattended.py`, migration 313 | **Merged 2026-10-29, dark.** Open: the workflows scheduler, Reach and My Day call the ledger |
| **AUTO-3** (815) | The trust ladder | **Decided: D131.** Done 2026-10-27 |

### To build

| Id | What | Done when | Tier | Gate |
|---|---|---|---|---|
| **H-328** (856) | ✅ Bind the tenant in the workflow run lifecycle (§6). Done: task 856 and task 566 S4 | The `git grep` of §6 shows only tenant-discovery reads | HIGH | AGENT-SAFE. Done |
| **AUTO-7a** (1391) | The mark `no person present` and its refusals (§4.2). Needs AUTO-2 | A fence (R7): an unattended turn that tries to approve gets a refusal, and no write happens. The fence verifies the `carry_run_context` claim on the SDK thread. A mutation that drops the mark turns the fence red | HIGH | AGENT-SAFE |
| **AUTO-7b** (1391, task 1411) | Park and ask (§4.2). Needs AUTO-7a, ALN-2a and H-328 part (b). **Built, dark, in review** | A fixture run parks and writes one decision. A yes resumes it once, a no ends it, and an expiry ends it. A fence proves that the run cannot answer its own decision. Advisory, with no fence of its own (R7): the D131 five acts always ask. This holds by construction, because a parked gate resumes only on the owner's yes (F3, F8), and a write node still files its broker proposal. Non-goals: an agent turn (AUTO-8), `schedule_run` (AUTO-1), an act classifier, Reach and `tell_me` (AUTO-6), a new subject kind or a migration, the decision card (ALN-2b) and the flag flip | HIGH | AGENT-SAFE. The flip of `AUTO_PARK_ORGS` waits for ALN-2b. Owner question before merge: one task for each parked gate lands in the owner's inbox |
| **AUTO-8a** (1392) | A headless turn with a credit cap, dark (§4.4). Needs AUTO-2, AUTO-7a. **Built, dark, no production caller, proven by tests** | A turn stops at its cap with `cap_reached` on the goal row and reports once. A run with no candidate makes no model call. R8: the run reads only what its member can read, and org B sees nothing. A kill switch stops all headless turns for an org. With no cost reader, no model call runs | HIGH | AGENT-SAFE. The flip of `HEADLESS_TURN_ORGS` is the owner's, because a turn spends credits |
| **AUTO-8b-1** (2194) | The settle of a round has a time limit, and each round checks the bound of the goal cap (§4.4). Needs AUTO-8a. **Merged (`b70734959`, PR 1945, 2026-11-08)** | A meter that sleeps past `SETTLE_MARGIN_S` ends the round inside the margin. `record_round` runs, and the round charges the cap minus the credits used. A goal that another write raises over 50 credits between rounds gets no next round. R8: in the timeout case the goal of org A blocks with `cap_reached`, org B sees nothing, and the ledger row ends `ok` | HIGH | AGENT-SAFE. It adds no flag. The flip of `HEADLESS_TURN_ORGS` stays the owner's |
| **AUTO-8b-2a** (3080) | The P1 mark and the six P2 findings of the AUTO-8b-1 review (§4.4). **Merged (`9a81e72ec`, PR 2201), dark.** Files: `gateway/jobs/headless_turn.py`, `goal_store.py` (an opt-in argument makes `record_round` clear `goal_records.job_id` in the same UPDATE) and the turn tests. The mark is the queue claim id, written before each call. The six P2: (1) the settle shares follow the deadline (the meter gets max(part, deadline + part - clock()), the record gets max(part, deadline + 2*part - clock())). (2) A separate reason when calls > 0, not `NO_READER`. (3) The rest of an unknown cost comes from the fresh goal in the retry. (4) The clock assert of the hang test asserts an order. (5) The docstring "never catches a cancel" is corrected. (6) `_tell` gets a time limit, or a documented note (AUTO-6) | R8, two orgs: the goal of org A holds a mark and no record, and a new turn gives `cap_reached` with 0 runner calls. The goal of org B stays unchanged. A failed mark write makes no call. Each P2 has its own test. The wall-clock assert becomes an order assert | HIGH | AGENT-SAFE, dark, no migration, no balance write |
| **AUTO-8b-2b** (3081) | **Merged (`1eb8870a8`, PR 2206), dark.** The ceiling header (§4.4). Files: `customer_console/credits.py`, `customer_console/main.py` (`_spend_refusal`), `customer_console/auth.py` (both arms, `Caller.run_ceiling`), `acb_auth/console_resolve.py`, `gateway/routes/v1_compat.py` (both hops), `acb_llm/attribution.py` and `headless_turn.py`. Header `X-CC-Run-Ceiling`. The effective ceiling is min(h, 500), with h a finite decimal >= 0 and at most 4 places. No header gives 500. A value that does not parse answers 400 `run_ceiling_invalid`, never the default. The turn sends h = cap - used at the start of each round | R8, spend gate on, two orgs: the run R of org A stands at 7. Header 5 gets 403 with ceiling "5". Header 900 passes, and the ceiling stays 500. The run of org B with the same id and no header is not affected. A malformed header gets 400. A mutation that puts the header in place of the min turns the test red. The ceiling is inert until `CUSTOMER_CONSOLE_SPEND_GATE` is on | HIGH | AGENT-SAFE, dark, no migration, no balance write. The flip of `CUSTOMER_CONSOLE_SPEND_GATE` (`work_plan.md` §6 A2) is owner-only |
| **AUTO-8b-2c** (3082) | The attribution seam (§4.4). **Built, dark (2026-11-13)**. Files: `acb_common/_log.py` (the scope `run_attribution_scope(app="auto", agent="auto.headless")`), `orchestrator/executor.py` (reads the scope in place of `agent_name` and `config.app` at the four binding sites), `agent-worker/agents.py` (the worker client drops its fixed `X-CC-Agent: worker` while the scope is bound) and `headless_turn.py` (the only place that binds it) | A MockTransport behind `run_agent` sees `X-CC-Agent: auto.headless`, `X-CC-Module: auto`, the proven member and the run id of the round. A chat run keeps `worker` and `chat`. A scan fence finds the scope bound only in `headless_turn.py` | HIGH | AGENT-SAFE, dark, no migration, no balance write |
| **AUTO-8b-2d** (3083). It lets a turn spend, so no flip happens before 8b-2c merges too (8b-2b is merged). It is dark, so it may merge before 8b-2c | The Console door and the real meter (§4.4). **Built, dark, in review (2026-11-13).** The new reason is `CostReadFailed`. A cut or failed call reads no meter and charges the rest. The slice closes the embed gap: `headless_tools` drops `UNMETERED_TOOLS` (`crm_search_notes`). `headless_turn.py` is the fourteenth caller of `console_resolve` (`test_console_dependency_boundary.py`). Files: `customer_console/main.py` (`RunSpendRequest`, `RunSpendView`, the route), `acb_auth/console_resolve.py` (the client `run_spend_on_console(actor_email=, run_id=)` beside a `RUN_SPEND_DOOR` constant, NOT in `BILLING_READ_DOORS`, because each entry there needs a browser route) and `headless_turn.py` (the default meter, and `Meter` takes the member). The door is `POST /registry/usage/run` on `BillingReadCaller`, with the body `{"actor_email","run_id"}` and `extra: forbid`. A 200 answers `{"credits":"7.5000"}`, the `store.run_spend` sum, with the org from the key and the actor (R11). Refusals: org_slug 400, an extra field or a bad uuid 422, the operator token 403, an unknown member 403, two orgs 409, no `can_use_ai` 403 | R8, orgs A and B on one deployment, both with rows for run R: the actor of A reads only the sum of A. An unknown run reads "0.0000". Each refusal holds. A door error before the call makes no call (a new reason). An error after the call charges the rest. A fence proves that the runner stays non-streaming. Fences to update: `tests/unit/test_customer_console_spend_reads.py:151-153` and `tests/unit/test_customer_console_resolve.py:191-199` | HIGH | AGENT-SAFE, dark, no migration, no balance write. The flip of `HEADLESS_TURN_ORGS` (`work_plan.md` §6 D4) is owner-only |

The four AUTO-8b-2 rows share these non-goals: no flip, no browser route, no balance write and no live model call. This table has no rung column (`orchestration_playbook.md` §6d). The slices are dark, so they may merge in any order, and 8b-2b is already on main. The owner flips `HEADLESS_TURN_ORGS` and `CUSTOMER_CONSOLE_SPEND_GATE` only when 8b-2b, 8b-2c and 8b-2d are ALL merged.
| **AUTO-6** (1390) | Silent by default (§4.1). Needs AUTO-2 | A run that finds nothing writes no outbox row and no bell row. Ten runs that find the same thing give one message. Quiet hours hold. The fence goes red under a mutation | STD | AGENT-SAFE |
| **AUTO-1** (816) | "Do this every Monday": a `schedule_run` tool makes a workflow with one Mira step. Needs AUTO-2, AUTO-3, H-328, and a chat way to save a workflow | A request creates one automation, and the confirm card shows the next three run times. It delivers on Monday. It runs as the member who made it | STD | AGENT-SAFE. D145 preview. No second org before H-328 |
| **AUTO-4** (817) | One list of every automation, in My profile. Needs AUTO-1 | A member pauses an automation from the list, and the next run does not happen. An admin sees the org's automations | STD | AGENT-SAFE. D145 preview |
| **AUTO-5** (1389, carried by task 4203 since 2026-11-28) | "Keep watching this for me": a watch from chat (§4.5). Needs AUTO-1, AUTO-6, AUTO-7, AUTO-8, AUTO-Q1, H-328 | "Tell me if any deal over 5 lakh goes quiet for a week" makes one watch. It stays silent while nothing happens, and it speaks once when the condition holds. A second member cannot see the watch. The cap refuses the next watch with a plain message | HIGH | AGENT-SAFE. D145 preview. No second org before H-328 |
| **AUTO-9** (1393) | The chase. Needs AUTO-5 and PZ-36 (task 1134) | A quiet task gets a nudge after the set time. An answer stops the chase. Three unanswered nudges tell the member once. A nudge never reaches someone who cannot open the task | STD | AGENT-SAFE. D145 preview |
| **AUTO-10** (1394) | What Mira already told me: one read tool over the Reach ledger and the run ledger. Needs AUTO-6 | A watch reports a change and not the same fact twice. "What are you watching?" lists the member's watches with their last result, and only the member's own runs | STD | AGENT-SAFE |

**The cap of AUTO-8 is the goal record.** WEB-10 is on main, so AUTO-8 writes its rounds and its credits through `goal_store.record_round`. A time cap stays in the run, because the goal record holds no clock.

### Build order and parallel work

**The order has nine steps.**

1. ✅ H-328, done.
2. AUTO-7a, then AUTO-7b after ALN-2a.
3. AUTO-8a and AUTO-8b-1 (both on main), then AUTO-8b-2a to 8b-2d.
4. AUTO-6.
5. AUTO-1.
6. AUTO-4.
7. AUTO-5.
8. AUTO-9.
9. AUTO-10.

**What can run in parallel.**

1. H-328, AUTO-7a and AUTO-6 need only AUTO-2. They touch different code, so they can run at once.
2. AUTO-8 waits for AUTO-7a, because no turn may write before AUTO-7a.
3. AUTO-1 waits for H-328 and for a chat way to save a workflow.
4. AUTO-4 and AUTO-10 can run in parallel after AUTO-1 and AUTO-6.
5. Keep three or four slices in flight at most (CLAUDE.md §4).

**The first dispatchable slice is AUTO-7a.** It needs only AUTO-2, it is small, and no unattended turn may write before it. H-328 is already in progress in its own session. AUTO-6 is dispatchable at the same time.

---

## 10. Current file paths

Each path was read on `ce29836ea`.

- `apps/services/gateway/gateway/routes/workflows/` (`scheduler.py`, `triggers.py`, `hooks.py`, `service.py`, `publish.py`, `tools.py`, and `park.py` of AUTO-7b)
- `apps/services/gateway/gateway/routes/projects/decisions.py` (`ask_decision`, `answer_decision`) and `personal.py` (`create_personal_task`, `announce=False`)
- The flag `AUTO_PARK_ORGS` (default empty, owner-only, reloads on SIGHUP): `packages/acb_common/acb_common/settings.py`, `env_guard.py` and `.env.example`. Its one reader is `park.park_allowed`, and `DECISIONS_ORGS` must list the org too
- `infra/postgres/132_workflows.sql`, `infra/postgres/313_unattended_ledger.sql`, `infra/postgres/271_reach_requests.sql`, `infra/postgres/66_pending_actions.sql`
- `apps/services/gateway/gateway/jobs/queue.py`, `jobs/worker.py`, `jobs/unattended.py`, and `jobs/headless_turn.py` of AUTO-8a (read on `2d2e71978`) and AUTO-8b-1 (read on `6c8d48d81`)
- `packages/acb_common/acb_common/goal_store.py` (`goal_member`, `get_goal`, `record_round`, `cap_block`) and `packages/acb_skills/acb_skills/subagent_contract.py` (`Job`, `bind_job`, `child_may_hold`, `child_pin`)
- The flag `HEADLESS_TURN_ORGS` (default empty, `*` allowed, owner-only, reloads on SIGHUP): `packages/acb_common/acb_common/settings.py`, `env_guard.py` and `.env.example`. Its one reader is `headless_turn.headless_allowed`
- `apps/services/gateway/gateway/brief/run.py` (the one caller of the ledger)
- `apps/services/gateway/gateway/reach/requests.py` (`tell_me`, `SOURCES`), `reach/classes.py` (`REACH_CLASS`), `reach/plan.py`
- `apps/services/gateway/gateway/decide_features.py`, `routes/shell/needs.py`, `routes/shell/feed_decide.py`
- `apps/services/gateway/gateway/chat_supersede.py`, `routes/email/automation/held_card.py`
- `apps/skills/skill-projects/skill_projects/manifest.py` (`nudge_task`, `set_reminder`, `watch`)
- `apps/services/customer_console/customer_console/credits.py` (`usage_event`)
- `project-docs/specs/workflows_app.md` (G5), `proactive_reach.md`, `core_brief.md`, `web_research.md` §6 (WEB-10), `personalization.md` §15 (PZ-33 to PZ-36), `ai_studio.md` (B2c)

---

## 11. Fences (R7) and verification

| Rule | Fence |
|---|---|
| An unattended run cannot approve its own action | AUTO-7a: `tests/unit/test_no_person_present.py`, `tests/unit/test_no_person_present_r8.py` (R8) and `evals/trajectories/test_no_person_trajectory.py`. A mutation that drops the mark turns it red |
| A parked gate writes one decision and no proposal (F1) | AUTO-7b: `tests/unit/test_auto_park.py`, `test_f1_*` (R8 and hermetic) |
| Off, a refusal, no owner or no org: the broker door of AUTO-7a, byte for byte (F2) | `test_auto_park.py`, `test_f2_*` |
| A run with no person cannot answer, and only the decision row decides (F3) | `test_auto_park.py`, `test_f3_*` (R8 and hermetic) |
| The decider is `workflows.owner_email` (F4) | `test_auto_park.py`, `test_f4_*` (R8 and hermetic) |
| The settle code writes no answer, calls no `answer_decision` and counts no person (F5) | `test_auto_park.py`, `test_f5_*` (source scans) |
| A yes resumes once, under two scans or a scan and the broker door (F6) | `test_auto_park.py`, `test_f6_*` (R8 races) |
| A no ends the run, and an expiry ends it by the DB clock and tells once (F7) | `test_auto_park.py`, `test_f7_*` (R8) |
| After a resume the run keeps its mark, and a second gate parks again (F8) | `test_auto_park.py`, `test_f8_*` (R8) |
| The new module needs no new allow-list entry in `test_no_person_present.py` (F9) | `test_auto_park.py`, `test_f9_*` |
| An unattended path sends only through Reach | New with AUTO-6: a scan in `tests/unit/test_unattended_silent.py` for a direct send, a bell write or a mail call in the new modules |
| A run with no candidate makes no model call | AUTO-8a: `tests/unit/test_headless_turn.py` and `tests/unit/test_headless_turn_r8.py` (R8) |
| A turn stops at its credit cap, writes `cap_reached` on the goal row and reports once | AUTO-8a: same two files. A second delivery reports nothing |
| A turn stops at its round cap and its time cap | AUTO-8a: `tests/unit/test_headless_turn.py` |
| The kill switch stops the next round | AUTO-8a: `tests/unit/test_headless_turn.py` |
| A turn holds read-only tools only | AUTO-8a: `tests/unit/test_headless_turn.py`, and `tests/unit/test_subagent_worker.py` for the pin of the worker |
| With no cost reader, no model call runs | AUTO-8a: `tests/unit/test_headless_turn.py` and `tests/unit/test_headless_turn_r8.py` (R8) |
| The headless handler runs with no person present | AUTO-8a: `tests/unit/test_no_person_present.py` |
| No credit stop inside one call | ADVISORY (R7), no fence. The goal cap is the cap. `RunCeiling` is a fixed tripwire of 500 credits for each run. AUTO-8b-2b adds a ceiling for each turn |
| The settle of a round ends inside `SETTLE_MARGIN_S`, and a meter that does not answer in time charges the rest of the budget | AUTO-8b-1: `tests/unit/test_headless_turn.py` and `tests/unit/test_headless_turn_r8.py` (R8) |
| The clock of the turn starts before `unattended.recover` | AUTO-8b-1: `tests/unit/test_headless_turn.py` |
| Each round checks the bound of the goal cap | AUTO-8b-1: `tests/unit/test_headless_turn.py` |
| A goal that holds a mark and no record blocks with `cap_reached`, and a failed mark write makes no call | AUTO-8b-2a: `tests/unit/test_headless_turn.py`, `tests/unit/test_headless_turn_r8.py` and `tests/unit/test_goal_record_r8.py` (R8) |
| A header can only lower the ceiling, and a malformed header answers 400 | AUTO-8b-2b: `tests/unit/test_customer_console_credits.py` (`TestTheTurnCeiling`) and `tests/unit/test_customer_console_router.py` (`TestTheTurnCeilingHeader`, R8). A mutation that drops the min turns both red. A mutation that serves a bad value at 500 turns both red |
| The turn sends the rest of its budget, only the turn binds the scope, and both hops forward the raw value | AUTO-8b-2b: `tests/unit/test_run_ceiling_header.py` and `tests/unit/test_headless_turn.py` |
| The attribution scope is bound only in `headless_turn.py`, and a chat run keeps `worker` and `chat` | AUTO-8b-2c: `tests/unit/test_usage_attribution.py`, `tests/unit/test_subagent_worker.py` and a source scan |
| The door reads the spend of one run for its own org, each refusal holds, and the door writes nothing | AUTO-8b-2d: `tests/unit/test_customer_console_billing_reads.py` (`TestTheRunSpendDoor`, R8), `test_customer_console_spend_reads.py` and `test_customer_console_resolve.py` (R8). A mutation that drops the org filter of `store.run_spend` turns the R8 case red |
| A door error before the call makes no call (`CostReadFailed`), and an error after it charges the rest | AUTO-8b-2d: `tests/unit/test_headless_turn_meter.py`. A mutation that makes `console_meter` answer 0 on a door error turns it red |
| A round that the time cap cut, or whose call raised, reads no meter and charges the rest | AUTO-8b-2d: `tests/unit/test_headless_turn.py`, `test_headless_turn_meter.py` and `test_headless_turn_r8.py` (R8, the real door). A mutation that reads the meter after a cut turns each red |
| A headless turn holds no tool that bills with no run id | AUTO-8b-2d: `tests/unit/test_headless_turn_meter.py` (a source scan) |
| The runner of the turn stays non-streaming, and the buffered Console path writes its row before it answers | AUTO-8b-2d: `tests/unit/test_headless_turn_meter.py` (source scans) |
| A run happens at most once for a slot | `tests/unit/test_unattended_ledger.py` (exists) |
| No second scheduler | New with AUTO-1: a scan that finds no new cron loop outside `routes/workflows/scheduler.py` |
| A watch reads only what its member reads | New with AUTO-5: an R8 suite with two orgs |
| A new table is tenant-scoped | `tests/unit/test_tenant_coverage.py` |
| No workflow run reads an unbound `workflows` row | H-328: the `git grep` check, and `tests/unit/test_workflows_tool_rls_r8.py` |

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"   # R8 needs a database
uv run python scripts/affected_tests.py --run
uv run pytest tests/unit/test_unattended_ledger.py -q
uv run ruff check apps/services/gateway
bash scripts/ci_local.sh
```

For this spec only: `uv run pytest tests/unit/test_index_completeness.py tests/unit/test_decision_ids.py tests/unit/test_board_index.py -q`.

For AUTO-7b: `uv run pytest tests/unit/test_auto_park.py tests/unit/test_no_person_present.py tests/unit/test_workflows_start_run_org_fence.py -q`, with `TENANT_LADDER_DATABASE_URL` set for the R8 cases.

For AUTO-8a: `uv run pytest tests/unit/test_headless_turn.py tests/unit/test_headless_turn_r8.py tests/unit/test_no_person_present.py -q`, with `TENANT_LADDER_DATABASE_URL` set for the R8 cases.

For AUTO-8b-2 (all four slices):

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_headless_turn.py tests/unit/test_headless_turn_r8.py tests/unit/test_goal_record_r8.py tests/unit/test_no_person_present.py tests/unit/test_job_effects_fence.py tests/unit/test_background_ai_member.py tests/unit/test_usage_attribution.py tests/unit/test_subagent_worker.py tests/unit/test_customer_console_credits.py tests/unit/test_customer_console_router.py tests/unit/test_customer_console_billing_reads.py tests/unit/test_customer_console_spend_reads.py tests/unit/test_customer_console_resolve.py tests/unit/test_billing_proxy_route.py -q
uv run ruff check apps/services packages
uv run python scripts/affected_tests.py --run
bash scripts/ci_local.sh
```

The R8 cases of slices a and c use `TENANT_LADDER_DATABASE_URL`. Slices b and d use `CUSTOMER_CONSOLE_DATABASE_URL`.

For AUTO-8b-1: the AUTO-8a command, plus `tests/unit/test_job_effects_fence.py`, `tests/unit/test_background_ai_member.py`, `tests/unit/test_unattended_ledger.py` and `tests/unit/test_job_queue.py`.

---

## 12. Owner questions

**AUTO-Q1** (task 1395) was the one open question. The owner approved the plan on 2026-11-02 and left it open. **On 2026-11-06 the owner chose the recommended answer** ("go ahead with your recommendations for all the decisions"). D192 records it. The question task is Done, with the answer in a comment.

| Part | Question | The owner's answer (D192) |
|---|---|---|
| 1. The default | Does each member get proactive Mira on day one, or opt in? | **On, at the safest level.** My Day and Reach already speak within their caps. A standing watch exists only when a member asks for one, so nothing new runs by itself |
| 2. The cap | How many standing watches may a member have? | **10 for each member** at first. A higher number on a higher plan. WS-PLN owns the plan shape |
| 3. Who pays | A watch spends AI credits with no person present | **The member's allowance.** The confirm card shows "about X credits a month". Over the cap, the watch pauses and tells the member once |

**What the answer does not change.** Each slice ships dark. Each slice that changes what a member sees needs a D145 preview and the owner's approval. Each flag that spends credits stays the owner's flip. An eval over USD 0.50 still needs the owner's OK.

---

## 13. Prepared work (D262)

**Mira prepares the work that arrives. A person approves each act that leaves the company.** The owner set this rule in chat on 2026-12-09, and D262 records it. This section holds the one shared pattern. Each routine keeps its owning spec, and this section only points to it.

The owner said: "It will have a human in the loop appropriately before executing the final sending or execution." Autonomy may come later, as its own decision.

**The intent page** (D265) is `project-docs/research/prepared_work_2026-12/README.md`. It says what a person gets.

### 13.1 The rule, and the gates that exist

The rule adds no gate. It restates D131 rule 4 and D124.2 for prepared work.

| Act | Gate | Source |
|---|---|---|
| Read mail, books, stock or the CRM, inside the member's grants | None. A read is never held after outside content | Owner, 2026-12-07 |
| Prepare a draft, a quote, a note or a suggested task | None. A draft changes nothing outside | D131 "Suggest", `email_ai_drafts` |
| Make an internal task, a reminder or a label that a person can undo | None at "Act and report". A card at "Ask each run" | D131 |
| Send mail, a WhatsApp message or a quote to an outside person | A person approves each send. The held card shows the recipient rows. It is dark behind `EMAIL_HELD_CARD_SEND` | D124.2, `routes/email/automation/held_card.py` |
| Send to many outside people at once | Each send asks. PW-Q1 asks if one tap may send a reviewed batch | D124.2, D131 rule 4 |
| Move money, or write the books | A person approves each act. Mira posts no voucher | D131 rule 4 |
| Write a member or a role, delete, or change in bulk | Always asks | D131 rule 4 |
| A second sign-off, such as a discount over a limit | A person raises a `pm_decisions` ask, and the named decider answers | ALN-2a, AP-8 |

An unattended run sends nothing to an outside person (§1.2 non-goal 7). So prepared work waits for a person, and the person sends it.

### 13.2 The pattern

Every routine fills the same eight parts. A routine that cannot fill a part is not ready to build.

| Part | What it is | Owner |
|---|---|---|
| 1. Trigger | The event that starts the work: a mail, a due date, a stock level, a stage move | The workflows engine (G5), the mail pipeline, the feed providers |
| 2. Prepared work | The draft, the quote, the note or the suggested task | The app that owns the object |
| 3. Addressee | One member: the owner of the thread, the deal or the task | The owner field of that object |
| 4. Where it shows | My Day "Needs you" or "Ready for you", or the chat when the member asks | `my_day_feed.md` §4.3 |
| 5. Gate | The row of §13.1 | D131 |
| 6. Channel | Mail, WhatsApp, or a phone task | The owner of the channel |
| 7. Follow-up | What happens when no reply comes | Reply Zero, `routes/email/automation/followups.py` |
| 8. Record | The sent item, a task comment or a CRM activity | The app that owns the object |

**The load rule.** My Day shows at most 5 prepared cards of one kind to one member. The rest fold into "Show more". Mira makes one card for one thread, and never a second card for the same thread.

**The draft volume.** The cap counts cards, not drafts. The follow-up job drafts at most 50 threads in one scan, from the last 30 days, and each thread once. So the offer to turn on drafts shows the credit cost.

### 13.3 Access: option (a) now

**A routine that reads the books reaches only the admin who connected the books.** `proactive_loop.md` §8.5 sets this rule. The books grant is the whole server or nothing, so a narrow read needs its own slice.

What option (a) costs:

- The card of a salesperson shows no stock figure, no price from the books and no dues. The card of the admin shows them.
- The check from an enquiry to a quote runs only for the admin who connected the books.
- The routines for debtors and creditors reach only that admin.

An offer to draft a quote needs no books, so §13.11 sends it to the owner of the deal.

Option (b) is a narrow read. A named role sees named figures from the books, such as stock, price and the dues of its own customers. It is a later HIGH slice, and it needs its own decision.

### 13.4 The routines, by function

Each row points to its owner. This section builds none of them.

| Function | Routine | Owner | State on 2026-12-09 |
|---|---|---|---|
| Sales | A sent mail with no reply gets a drafted follow-up | Reply Zero, `followups.py`, PW-1 | Built. Drafts are off by default (migration 81) |
| Sales | An enquiry becomes a draft quote, which a person sends | The CRM quote. D205.7 makes the CRM catalog the owner of price | Not built. The old enquiry classifier in `orchestrator/triage/email.py` has no live caller. The catalog product has no price field (OPM-1b, dark), and the price book CRX-3a (task 2736) is not built |
| Sales | A quiet deal or a passed close date | `my_day_feed.md` kinds `deal_quiet` and `deal_close_passed`, LOOP-28 | Built, not listed on production |
| Finance | Debtor reminders, from the books | `operations_apps.md` OPM-13, the CRM invoice CRX-3c | Not built. Needs PW-Q1. The Tally `outstanding` tool gives party names with no mail address, so each reminder needs a match to a CRM contact |
| Finance | Creditor due dates | OPM-13 | Not built |
| Operations | Stock at or under the reorder point | OPM-2b, kind `ops_reorder` | Spec |
| Operations | Purchase requests and approvals | OPM-3 | Spec |
| Operations | A late task, and who it delays | The chase, AUTO-9 (§9) | Spec |
| Service | A ticket goes to the next free person | `ticket_queues.md` | Spec, proposed on 2026-11-16. Nothing built |
| Phone | A call becomes a CRM activity | The CRM job "Log a call" | Built. Mira cannot start it yet |
| WhatsApp | An enquiry on the company number | `front_office_apps.md` | In build. D115 freezes the personal send |

### 13.5 The ladder

Each rung ends in a demo that the owner uses on production (D211). The tasks of a later rung wait in Backlog until the rung before it passes its demo. Rungs 2 to 4 also grow the Company map (§13.10). §13.11 adds the document offers to rung 3 and later.

1. **Rung 1.** A mail with no reply for 3 business days shows a drafted follow-up in My Day. One tap opens it, and the person sends it. Demo task 5788.
2. **Rung 2.** The admin asks Mira in chat for the debtors over 60 days. Mira drafts one reminder for each, and the admin sends each one. "Review all, one by one" (PW-2) opens the drafts in turn.
3. **Rung 3.** An enquiry by mail gives the admin a draft quote, with the stock checked. The price comes from the catalog when it has one (PW-Q2). The admin edits the quote and sends it.
4. **Rung 4.** Option (b) gives a salesperson the stock and price figures on their own cards. After the cost split is certified, the draft quote shows its margin (PW-3).

### 13.6 The rung 1 slices

| Id | Task | What | Done when | Tier |
|---|---|---|---|---|
| **PW-0** | 5709 | This section, D262, and the removal of the Compass plan | The lint passes. INDEX and `work_plan.md` agree | LOW, docs |
| **LOOP-28** | 4196 | List the built risk kinds in `MY_DAY_PROVIDERS`, `no_answer` included | `test_shell_feed.py` passes. The kind shows on production | LOW. The box change needs `env-write` |
| **PW-1** | 5787 | The `no_answer` card shows the draft through `DraftPreview` (MD-4), with "Review and send". A mailbox with drafts off sees the offer "Draft follow-ups for me" once. My Day shows at most 5 such cards | A fixture thread with a draft gives one card. No send happens without the tap. The offer sets the wait in days and the drafts together, because the wait defaults to 0 and a wait of 0 stops the job. The offer shows the credit cost (§12). Undo clears both. `test_chat_parity.py` passes | STANDARD, UI, D145 preview |
| **Demo** | 5788 | The owner sees a drafted follow-up in My Day on production. One tap opens it, and the owner sends it | The owner says so on the task | — |

### 13.6a Later prepared-work slices

The owner added these designs in chat on 2026-12-09: "put this all into the plan". The design reference is `specs/mockups/aroh_product_direction.html`.

| Id | Task | Rung | What | Done when | Tier |
|---|---|---|---|---|---|
| **PW-2** | 5845 | 2 | "Ready for you" gets one act, "Review all N, one by one". It opens each prepared draft in turn. Each send still asks on its own (D124.2), and PW-Q1 stays open. The summary line of My Day counts the prepared work and names the item that has waited longest. It extends `summaryLine` (MD-7 of `my_day_feed.md`) and adds no second line. Mockup page 7 | A fixture of 7 drafts opens 7 reviews in order, and no send happens without its own tap. `test_chat_parity.py` passes | STANDARD, UI |
| **PW-3** | 5849 | 4 | The facts strip of a draft quote gains a row "Margin", with the minimum margin. The margin comes from FIN-4. The minimum margin is a rule part of the Finance area (`company_model.md` §3.9), and not a new setting. Mockup page 11 | A fixture quote under the minimum shows the row in the warning tone. With no certified cost split, the row is absent. A member who did not connect the books gets no row | STANDARD, UI. Needs FIN-4 (5823) and the rung 3 quote |

### 13.7 Open questions

| Id | Question | Recommendation |
|---|---|---|
| **PW-Q1** | May one tap send a batch of reminders that a person read? D124.2 asks for each send today | Ask for each send in rung 2. Decide before a batch of more than 10 |
| **MAP-Q3** | Which value stands for an enquiry that got no answer? It has no quote yet | **ANSWERED** (owner in chat, 2026-12-10: "go with your recommendation for MAP-Q3"). The median value of a first quote in the same segment over the last 12 months. The admin confirms it once, and the leak then draws dashed with "about". §13.10 holds the decision and the rules that the design adds |
| **PW-Q2** | Where does the pilot keep its prices today? D205.7 makes the CRM catalog the owner, but the catalog product has no price field yet | Rung 3 waits on the price book CRX-3a (task 2736) or on the owner's answer. Until then, a draft leaves the price empty and names the item. The person fills it |
| **Option (b)** | Which roles may read which figures from the books? | A HIGH slice after rung 3, with its own decision |
| **MAP-Q1** | May Aroh spend research credits on the market part of the Company map? | Yes, with a cap for each quarter. Each figure is an estimate with its source, and the owner confirms it |
| **MAP-Q2** | The name. `company_model.md` §3 keeps "map" off the company model, and its model view in AI Studio has a "Map tab" (ONT-1f, task 5317) | Keep "Company map" for this app. It shows records and money. Name the tab of ONT-1f "Types", because it shows one card for each type |

Two tests run by hand in chat, on the admin's own data, before rung 3. Test A asks for the numbers. Test B takes an enquiry to a draft quote, and it stops at the draft. They run only with the owner's OK.

### 13.8 What D262 withdrew

D262 withdraws the Compass plan of 2026-12-08 (WS-DIR, never merged): its spec, its mockup and the slices DIR-1 to DIR-16. Founders do not open an app to set direction. **Direction stays optional.** Mira may say what might be possible when a member asks. Nothing waits on a direction that a person sets. The research stays in `project-docs/research/founder_direction_2026-12.md`.

The value flow of that plan stays, as the read-only Company map (§13.10). It needs no setup and no direction.

### 13.9 Fences (R7)

- `tests/unit/test_decision_ids.py` fails when two D262 entries merge.
- `tests/unit/test_index_completeness.py` fails when a spec file has no INDEX row.
- `.claude/hooks/ste-lint.mjs` checks the words of this section.
- PW-1 adds a test to `tests/unit/test_feed_mail_kinds.py`: a `no_answer` card with a draft carries the draft and no send act. Until PW-1 lands, this rule is advisory.
- `tests/unit/test_chat_parity.py` fails when "Review and send" or the offer has no chat tool and no parity row.
- MAP-2 adds the pane to `src/lib/nav.ts` as `preview`. `nav.test.ts` holds the live set, so the pane cannot reach the live nav by accident.
- MAP-1 adds a test: a member who did not connect the books gets no figure from the map. Until MAP-1 lands, this rule is advisory.
- The panel "Where to look first" of MAP-2 has no books row. MAP-1 adds the first one, and a test: the panel gives no books row to a member who did not connect the books. Until MAP-1 lands, this rule is advisory.
- MAP-4 adds a test: the "not answered" leak has no rupee value before the certify, or in a segment with fewer than 5 deals. Until MAP-4 lands, this rule is advisory.
- PW-2 adds a test: "Review all, one by one" sends nothing without its own tap. Until PW-2 lands, this rule is advisory.
- The colours, hatches and dashes of the map are design rules. No test holds them, so they are advisory. The UI gate captures show them.


### 13.10 The Company map (D262 item 6)

The Company map is a read-only app under "Across teams". It shows how value flows through the company, and how its records connect. The owner chose this home on 2026-12-09. The owner and the admins see it first. Each role sees its own stretch after option (b) (§13.3).

**Option (a) holds on the map.** A stretch from the books shows its figures only to the admin who connected the books. Another admin sees that stretch with no figures, and one line names who can see them. A stretch from the CRM shows each member the deals that they may open.

**The mockups.** `specs/mockups/prepared_work.html` pages 11 to 15 show the map, page 16 shows it on a phone, and pages 5 to 9 show the prepared work. `specs/mockups/aroh_product_direction.html` is the product brochure of 2026-12-09. Its page 9 shows the Flow view and the panel "Where to look first". Page 7 shows My Day with PW-2, and page 11 shows the quote. Where a mockup and this section differ, this section wins. Their company and figures are invented.

**Two views.**

- **Flow.** The stages are the market, enquiries, quotes, orders won, invoiced, cash in and kept. Line width is rupees a year. Each stage also shows the value that waits there now, and its days. Leaks drop out below: not answered, lost, discounts and not collected. A control splits the lines by segment, channel, product line or team.
- **Connections.** It opens at one record and shows a few steps each way. It uses the layout of the Agents map (`agent_coordination.md` §3.12). Line width is the rupees at stake.

**The design of the Flow view** (owner in chat, 2026-12-09: "put this all into the plan").

- **Stage labels.** Each label shows the yearly flow, then "now ₹X · N days". The legend has a key for the line width.
- **Leaks.** Each leak keeps the colours of the segments that it came from. A hatch marks a leak, and an estimate has a dashed edge and the word "about". A row that matches no segment draws in one neutral band, with its count.
- **The panel "Where to look first".** It opens beside the canvas when no stage is picked. It ranks the leaks of the stretch on screen by rupees a year. A leak with a count and no value comes last. Each row has a bar split by segment, one line that says why, and one act.
- **The act opens the prepared work of the viewer only.** Work prepared for another member shows as a count for each owner, with "Ask <owner>".
- **"Kept" by segment.** After a person certifies the cost split (FIN-4), "Kept" divides by segment (MAP-8). Before that, the panel shows "Review the cost split" to the holder of the Finance area only.
- **Segment.** The split by segment reads the CRM account field `industry` (`routes/crm/core.py`), until the company model has a certified type "Market segment". A leak from the books needs a match from the party to a CRM account.
- **The market start.** The market draws as nested squares, to scale by area. Lines carry "what we could win" into each segment and then into the sales won. The part still open draws hatched beside each segment. The owner liked this design on 2026-12-09 (mockup `aroh_product_direction.html` page 8).
- **Option (a) holds in the panel too.** A row from the books, such as money owed or the cost split, shows only to the admin who connected the books.

**One section, two places (D283, 2026-12-29).** The owner agreed in chat that each app shows its own section of the map. This text calls a section a stretch, as above.

1. **The app shows its own stretch, with detail.** The Sales stretch shows inside the CRM, as the view "Sales map". Production shows inside the production app, and After-sales inside the support app, when those apps exist.
2. **The Company map shows all stretches and their joins.** The joins are its own value: an order won that waits for a part, or a fault that delays a payment.
3. **One definition and one component.** Both places call the same read and draw the same component. A second read or a second drawing of a stretch is a defect.
4. **The same access rule in both places.** The rule of the app decides who reads its stretch. The Company map never widens it. Option (a) and MAP-6 stand.
5. **A tap goes to the detail.** A stage on the Company map opens that stretch in its app, with the same filter.
6. **A stretch lives in an app and never in a Center (D49).**
7. **A new app is designed with its stretch.** Its spec names the stages, the measure and the leaks. An app with no flow of work says "no stretch".

**Each stretch has its own measure.** Rule 1 below holds for the money stretches. Rupees a year does not describe a factory or a support desk.

| Stretch | Line width | Label on a stage | Leaks |
|---|---|---|---|
| Sales, Finance | Rupees a year | The value and the days that wait there now | Lost, not answered, discounts, not collected |
| Production | Quantity | The days in the stage against the plan | Waits for a part, rework, scrap, late |
| After-sales | Number of tickets | Open now, and the median days to close | Repeat fault, waits for a spare, reopened |

One drawing never mixes two measures. Where two stretches meet on the Company map, a join shows a count of records, and the width starts again on the other side. The Production and After-sales rows are a default. The spec of each app confirms them against its real records.

**The rules.**

1. One measure sets the line width: rupees a year, on the money stretches. The table above gives the measure of each other stretch. A value that waits now is a label.
2. Code computes each figure, and each figure passes `number_check`. A model never writes a figure.
3. A fact draws solid. An estimate draws dashed, with its source and the person who confirmed it. An enquiry with no answer has no quote value. So its leak shows a count until the admin confirms the value basis of MAP-Q3.
4. The canvas has no act. A side panel opens the prepared work in My Day or in the chat.
5. The map opens at a stage, a stretch or a record, and never at the whole company. The panel "Where to look first" ranks only the leaks of the stretch on screen.
6. The map adds no store. It reads the books, the CRM and the company model.
7. The pane shipped as `preview`. It joined the live nav on 2026-12-12, after the owner approved the preview (D145).

**The value of an enquiry with no answer (MAP-Q3).** The owner decided three things on 2026-12-10. The value is the median first quote of the same segment over the last 12 months. The admin confirms it once. The leak then draws dashed, with "about ₹X".

The design adds these rules. The owner has not ruled on them.

- **The confirm is a certify.** The basis is a measure part of the Sales area of the company model (`company_model.md` §3.2). The admin certifies it in the review of ONT-1g (task 5318), which shows the figure of each segment. A change of the basis needs a new certify. Code computes the figure at each read.
- **Before the confirm,** the leak shows a count, and its enquiries stay out of the rupee sum of the stage. So MAP-3 ships the count, and MAP-4 adds the value. The value is what the customers asked about. It is not a forecast of lost sales.
- **The source of a first quote.** A company on Zoho CRM can have mirrored Quotes in `crm_module_records`, and the first quote of each deal comes from there. In the native CRM, the map reads no quote record, and the CRM keeps no history of a deal amount. There, the amount of the deal stands for its first quote. The review names the source.
- **A floor of 5.** The median reads the deals of the segment that have a quote or an amount from the last 12 months, in one currency. With fewer than 5 of them, the segment keeps its count. So the median does not show a member the value of one deal that they may not open.
- **No segment, no value.** An enquiry that matches no segment stays a count in the neutral band.
- **"Not answered" needs a definition.** The `no_answer` card does not fit. It is about mail that the member sent, in one private mailbox (D-EM-4). The CRM does not record the first answer to an enquiry. So MAP-3 defines "not answered" from CRM records first, and its spec audit checks that definition.

**Built: the sales stretch (MAP-2 and MAP-3, 2026-12-12).** The owner asked on 2026-12-11 for the graphs and screens of the CRM and sales first. So the CRM stretch ships before the books stretch (MAP-1). The route is `GET /crm/reports/company-map` in `routes/crm/company_map.py`, and its module docstring owns each rule. The screen is `/company-map`, and both are dark behind `COMPANY_MAP_ORGS`.

Fences: `test_crm_company_map_r8.py` (R8), `app/company-map/lib/companyMap.test.ts`, `app/company-map/components/CompanyMap.test.tsx` and the kind `valueflow` in `lib/charts/charts.test.ts`.

- **The records** are those of the cohorts report (CRX 5d). They are each lead of the CRM with each of its deals in any pipeline, and each deal with no lead. Each lead, and each deal with no lead, is one enquiry. A lead with two deals is one enquiry with two deals. A lead that converted to a deal that does not name it (an import) is left out, and its deal counts for it. The period is the last 12 months, by the entry day of the funnel. An imported record with no entry day is in no period, and the screen says how many.
- **The stages.** Enquiries, Quotes and Orders won. Enquiries count enquiries. Quotes and Orders won count deals, as the Sources report does, so the money of each deal of a lead counts. The map reads no quote record of the CRM, and the CRM keeps no history of a deal amount. So a deal with an amount above zero is a quote, and its amount stands for its first quote. The answer names the source (`quote_source: deal_amount`). The join to the Quotes of a Zoho mirror is not built, because nothing proved the key from a quote to its deal. A Mirror org gets 409 from these reads.
- **The period adds up on the wire.** Enquiries = went on to a quote + not answered + lost before a quote + waiting. Quotes = Orders won + Quotes lost + open quotes, in records and in money. `went_on`, `waiting_records` and `waiting_value` carry the terms. "Now" is another figure: what waits in a stage now, of any entry day. The screen labels it "now".
- **The leaks.** "Quotes lost", in rupees, by lost reason. "Lost before a quote" and "Enquiries not answered", as counts with no rupee value (MAP-Q3). Discounts do not show, because no history of an amount exists. The answer says so (`discounts_known: false`).
- **"Not answered", a definition for the owner to confirm.** An enquiry is not answered when all of these hold. It is a lead with no deal, and it is not lost. Its stage now is of the type `open`. The stage log holds no move of it, only its `entered` row. No person logged an activity on it. It came in more than 3 days ago. An activity counts as an answer at any time, also 20 minutes after the entry. Only a side effect of the creation of the record does not count. These are a `system` row, a `status_change` row and a web form row (`meta.source = 'form'`). It reads only CRM records, and never the mail of a member (D-EM-4). So two cases read wrong. A reply by mail or a call that nobody logged in the CRM reads as no answer. The import of Zoho brings its Notes and Tasks only, so a Zoho call that no Mirror sync brought is not here. A task that an import or a workflow made at the creation, with no `meta`, reads as an answer. The screen names both cases.
- **The stages of the books.** Invoiced, Cash in and Kept stand grey at the right, with one line: "Comes when the books are connected". They have no figure and no band.
- **Who sees what.** The CRM access rule decides who opens the CRM, and it filters no row (D-CRM-3). So every member that the rule admits sees every deal of the stretch, and an admin sees the same. "Only mine" is a filter: "Only the enquiries you own", with each of their deals. The split "Team" is by the owner of the enquiry, and a deal counts in the part of its enquiry. A deal row in the records of "Quotes lost" shows the owner of the deal.
- **Open owner question: an open task.** Does an open task count as an answer? Today it does, so a task that an import or a workflow made hides the enquiry from "not answered". The build does not change the rule until the owner answers.
- **Open owner question: the account executive.** A lead that one person owns can have a deal that another person owns. Today "Only mine" and "Team" follow the owner of the enquiry. So the account executive who owns the deal does not see it under "Only mine", and the team of the lead gets its money. Should Quotes and Orders won follow the owner of the deal? The build does not change who sees what until the owner answers.
- **Colour.** A part takes its slot from the hash of its key (`hashSlot`), never from its rank. The part with no value and "Other" are grey.
- **Deviation from rule 4: the act.** No prepared work exists for these leaks yet. So the act of a row opens the records behind the leak, in the viewer's own scope. "Ask Mira about this" opens the chat with the leak named. The words wait in the composer, and nothing sends. When prepared work exists for a leak, the act opens it.
- **Deviations from the mockups.** The Enquiries stage has no value of its own. So its width equals the value that went on to Quotes, and its label carries the count. "Not answered" draws as a dashed tick with its count, not as a band "about ₹X". The panel has no "Ask Ravi" rows, because no prepared work exists. The market start (page 8) and Connections wait for MAP-4 and MAP-5.

**What each stretch needs.** Read on 2026-12-08.

| Stretch | Source | State |
|---|---|---|
| Invoice to cash | The books reads: Tally `outstanding` and Zoho Books invoices | Built. The pilot reads are not proven |
| Enquiry to order | CRM deals, stages and lost reasons, as in `routes/crm/reports.py` | Built. `crm_status_changes` records native moves only, so imported deals have few dates |
| The whole flow | The company-model life cycles (ONT rung 1) and the dated states (KG-30) | Planned |
| The market | Research with sources, which the owner confirms | Not built. It waits on MAP-Q1 |
| Connections | Company-model links and `kb_links` behind `search_company` (D128) | Planned |

**One definition for each money figure (D263).** The money measures of the map are those of `company_model.md` §3.9. FIN-2 moves the debtor days of MAP-1 into the company model, and the value does not change. A margin by segment shows only after a person certifies the cost split (FIN-4).

**The slices.** Each slice waits in Backlog until the rung before it passes its demo.

| Id | Task | Rung | What | Done when | Tier |
|---|---|---|---|---|---|
| **MAP-1** | 5810 | 2 | The read of the stretch from invoice to cash, for the admin who connected the books | A fixture ledger gives the figures. A member who did not connect the books gets none | HIGH, books access |
| **MAP-2** | 5811 | 2 | The pane under "Across teams" as `preview`, the Flow view with the design above, the panel "Where to look first", the stage panel, and the stages as a list on a phone | The UI gate passes. `nav.test.ts` and `test_chat_parity.py` pass. The panel gives no books row to a member who did not connect the books | STANDARD, UI, D145 preview |
| **MAP-3** | 5812 | 3 | The stretch from enquiry to order, split by segment and `lead_source`. It defines "not answered", and that leak shows a count | A fixture pipeline gives the figures. A member sees only the deals that they may open. The "not answered" leak has no rupee value | STANDARD |
| **MAP-4** | 5813 | 4 | The whole flow, with the market part as an estimate. The "not answered" leak gets its value by MAP-Q3 | On fixtures, what comes in equals what goes on plus the leaks. Each estimate shows its source. With no certified basis, or under 5 deals in a segment, the leak shows a count | STANDARD. Waits on ONT rung 1, KG-30 and MAP-Q1 |
| **MAP-5** | 5814 | 4 | The Connections view, opened at one record | A fixture late purchase order shows the customer orders that it holds up. A hidden record never shows | STANDARD, UI. Waits on ONT rung 1 |
| **MAP-6** | 5815 | 4 | The stretch of each role, under option (b) | Each role sees only its stretch | HIGH. Needs the option (b) decision |
| **MAP-7** | 5846 | 3 | "Compare with" the last quarter or the last year. Each stage and each leak shows its change | On fixtures, each change equals the difference of two figures. A period with no data says "no earlier data". `crm_status_changes` records native moves only, so imported deals have few dates | STANDARD, UI |
| **MAP-8** | 5847 | 4 | "Kept" divides by segment, from the margin of FIN-4 | The parts add up to "Kept". With no certified split, "Kept" is one band. A member who did not connect the books gets no margin | STANDARD, UI. Needs FIN-4 (5823) and MAP-4 |
| **MAP-9** | 5848 | Later | Connections: "What if it arrives on <date>". Move the date of a late record, and see which orders slip | A fixture date gives the slip of each order. It is a forecast, so it runs in shadow until its hit rate passes ONT-Q1 | STANDARD, UI. Needs ONT-6c (5345) and MAP-5 |
| **MAP-10** | 7112 | 3 | The Sales stretch inside the CRM, as a view of its own, "Sales map" (D283). It is not in Reports, whose flow chart (`FlowScreen.tsx`) stays as it is. The body of `CompanyMap.tsx` becomes one shared component, and both places use it with `getCompanyMap`. A stage on the Company map opens it with the same split and owner filter. `COMPANY_MAP_ORGS` gates it | The CRM and the Company map show the same figures on one fixture. A fence fails on a second read or a second drawing. A member whom the CRM refuses sees neither. Fences: `test_crm_company_map_r8.py`, and a source test in `companyMap.test.ts` | AGENT-SAFE · STANDARD, UI, D145 preview |

The rung demos are tasks 5816 (rung 2), 5817 (rung 3) and 5818 (rung 4). MAP-9 has no demo yet. It joins the ladder after the ONT Rung 6 demo (task 5310).

### 13.11 Offer the document that the moment needs (D284, 2026-12-29)

**Status: ACCEPTED as a direction, 2026-12-29. Nothing is built, and no slice may start.** Each slice needs its own audit after the app that makes its document is in `main`. The owner said in chat: "Once those systems are done and the ability to create those artifacts, proposals, and documents is there, the ontology system should also be proactive in asking whether it should create one of those documents as and when needed."

**The rule.** When the facts show that a document is due and none exists, Mira asks one person: "Shall I draft it?" The person says yes, and the app that owns the document makes the draft. A person sends it (§13.1).

**One list of document types.** The app that owns a document adds one row. No app builds its own offer. A row fills the eight parts of §13.2, and it names these five things. PW-4 writes the full row for the quote.

| Field | Example for a quote |
|---|---|
| The moment | A deal is in a stage that the admin marked "needs a quote", for 1 business day |
| The check | The deal has no quote in any state, a draft included |
| The facts | The customer, the products, the quantity, the price, the tax details |
| The person | The owner of the deal |
| The act | The draft act of the CRM quote (task 7089) |

**The first rows.** Each one waits for the app that makes its document.

| Moment | Mira offers | To | The document comes from | Slice |
|---|---|---|---|---|
| A deal is in a stage that needs a quote, and no quote exists | A quote | The owner of the deal | 7089 | PW-4 |
| A mail asks for a price. No code detects this today | A quote | The member who owns the mailbox. If the mail is private, nobody else learns of it | 7089, and a fact of mail intelligence (`mail_intelligence.md`) | Later, after PW-4 |
| A deal enters the stage that the admin marked for proposals | A proposal | The owner of the deal | 7099 | PW-5 |
| A sent quote has no answer, and its end date is near | A new version of the quote | The owner of the deal | 7089 | PW-5 |
| A part runs short, and no valid supplier price exists | A price request (RFQ) to its known suppliers | The buyer | Not planned yet. `operations_apps.md` §1.2 keeps only the comparison of RFQs out of v1 | PW-6 |
| A part runs short, and a valid supplier price exists | A purchase order | The buyer | OPM-3 (task 2827) | PW-6 |
| A deal is won | The order confirmation | The owner of the deal | OPM-11 | PW-7 |
| An order is delivered and has no invoice | A draft invoice. Mira posts nothing | The person who makes invoices | CRX-3c | PW-7 |
| A warranty or a service contract ends in 30 days | A renewal quote | The owner of the customer | 7089, and the after-sales app | PW-7 |

**Who decides the moment.** Code decides it, from an event of an app or from a finding of the company model (`company_model.md` §11.2, design of task 5332). A model never decides that a document is due. It writes the words of the draft, and code computes each figure.

**What the company model adds.** The simple moments need one app only, so they do not wait for the model. The model adds the moments that cross departments. Example: "The motor for 3 orders runs short on 14 January. No supplier price is valid. Shall I ask your 2 suppliers for a price?"

**How it behaves.**

1. **One item, one chat (D276).** The offer is a signal of its deal, part or customer. The feed folds it into the one card of that entity, so no second card comes. The chat of the item comes with NDG-3.
2. **Four answers.** "Draft it", Snooze, "Not this time" and "Stop offering this". "Stop offering this" holds for this person and this type of document. PW-4 names its store, one new key of `my_day_prefs`.
3. **"Always draft these for me".** D131 point 5 holds: after 5 accepted offers in a row with no edit, Mira offers this once. The draft then waits ready, with no question. It still sends nothing. The choice shows its credit cost, and the person can turn it off. PW-5 builds it.
4. **A missing fact is named.** "I have no price for the 5 kW motor." Mira never fills a gap with a guess. When a source is not connected, the offer gives the setup item (`personalization.md` §18.15).
5. **Access.** The person gets an offer only when they may read each record that caused it, and only when they may make that document. Else the offer goes to the next person of the one router (LOOP-30). A price or a stock figure from the books follows §13.3.
6. **The load.** The cap of 5 cards of one kind holds (§13.2). An offer is not a setup question, so it does not use the budget of the setup coach.
7. **An app that is off gives no offer.** Mira never offers a document that the company cannot make in Metorite today.

**The slices.**

| Id | Task | What | Done when | Fence (R7) | Tier |
|---|---|---|---|---|---|
| **PW-4** | 7124 | The stage mark "needs a quote", which the admin sets and which does not exist today. The list of document types, the offer card with its four answers, and the quote as the first type | A deal in a marked stage with no quote gives one offer after 1 business day. A deal with a draft or a sent quote gives none. A missing price is named. "Draft it" sends nothing. A member who may not open the deal gets no offer | `test_document_offers.py`, `test_document_offers_r8.py` | HIGH, dark behind the new flag `DOCUMENT_OFFERS_ORGS`. Waits for 7089 and NDG-3 |
| **PW-5** | 7125 | The proposal, and the new version of a quote | Each moment gives one offer, and none when the document exists | `test_document_offers.py` | STANDARD. Waits for PW-4 and 7099 |
| **PW-6** | 7126 | The price request and the purchase order | An open purchase order that covers the need gives no offer. The offer names only the orders that this person may open | `test_document_offers_r8.py` | HIGH. Waits for PW-4, OPM-3, ONT-4d and an RFQ document. No spec owns the RFQ document yet |
| **PW-7** | 7127 | The order confirmation, the draft invoice and the renewal quote | Each moment gives one offer to the right person | `test_document_offers.py` | STANDARD. HIGH for the invoice. Waits for PW-4 and the owning apps |

**The rung.** PW-4 is in PW rung 3 (demo 5817), PW-5 follows it, and PW-6 and PW-7 are later. **It amends §13.3 and §13.5:** the offer of a quote needs no books, so it goes to the owner of the deal. The check of stock and dues still runs only for the admin who connected the books.

**Not here:** a send with no person, a price that a model makes, and a comparison of RFQs. Until the slices build, each fence is planned and its rule is advisory.
