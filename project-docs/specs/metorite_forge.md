# Metorite Forge: one session runs many coding agents, on one PC or on every machine of a company

**Status: ACTIVE (D268, 2026-12-10). §22 is verified against the code on 2026-12-30, and its APP-4c-1, APP-4c-2 and APP-4d are built on 2026-12-31 with no key. APP-3b is built on 2027-01-01. APP-5a is built on 2027-01-01, and its workflow still needs a first green run on GitHub. APP-5b to APP-5d are not built. §23 is verified on 2026-12-31. The rest is verified on 2026-12-11 (`origin/main` at `30ae00faf3`).** This is the spec of epic 5929. FORGE-0 is task 5931. Metorite holds the state of each slice (D118).

**Pull request 4287 merged FORGE-W3 (task 5992), and its draft pull request 4278 closed.** It holds `agent_places.py`, `place` on the connections list, the dialog, the session name on the read and the two watcher prompts.

**The owner approved the shape on 2026-12-10.** The source is the product page `docs/forge/index.html` in claude-hub pull request 14. The words are the owner's, so they sit in a block that the linter does not read.

```text
"ok, i like the shape, go ahead with the built"                  (chat, 2026-12-10)
"Yes, inside Metorite"                                           (task 5912, 2026-12-10)
Two additions: Metorite is the UI of the Forge. The Forge runs many kinds of
coding CLI (Claude Code, Codex, Antigravity, Copilot, Gemini, OpenCode, a custom
one), not only Claude Code.
```

**R9 does not bind.** The Forge is not an app. It has no nav entry and no shell manifest (§11).

**Contents.**

1. The answer (§1), the scope (§2) and what exists (§3).
2. The job contract (§4), the four checks (§5), one machine with many people (§6), many CLIs (§7) and load (§8).
3. Bugs (§9), a machine that goes down (§10), the screens (§11) and the edge cases (§12).
4. The conflicts (§13), the slices (§14), the fences (§15), the verify commands (§16) and the open questions (§17).
5. The places where an agent runs, with its own slices (§19, approved by the owner on 2026-12-23).
6. The one rule that says if a machine can take a task now (§21, owner, 2026-12-30).
7. The Foreman app (§22) and the servers with no screen (§23).

---

## 1. The answer in one screen

**A person gives a task to a coding agent on any machine, from Metorite. Nobody signs in to that machine to do it.** The person picks the agent and the machine. The work starts there, goes on with the editor closed, and reports on the task.

- **Metorite Forge** is the whole system. **Metorite Foreman** is a small program on a machine.
- **One host, one sign-in and one MCP, those of Metorite.** The Forge adds no second one of these.
- **The Foreman calls Metorite.** Metorite never calls a machine. It holds no SSH key and no login of a provider (D252).
- **No shell command ever travels.** An order says only "start agent X in allowed folder Y on task Z". One other order exists, dark: "update this coding CLI" (§20.6, and §13 row 19). It holds no command either.
- **A job is an agent run.** The Forge adds no second job store (§4.1).
- **Each job passes four checks:** the person, the project, the account and the room (§5).
- **The load follows the number of machines**, not the number of agents (§8).
- **On one PC with no Foreman, nothing changes.** A session starts local jobs with the commands of FORGE-1 (task 5930).

**Who does what.**

| | Metorite (the office) | The Foreman (on site) | The project harness |
|---|---|---|---|
| Is | The board, the sign-in, the questions and the map | One program for each login on a machine | The rules of one repository: the kit, the hooks, the tests and CI |
| Decides | Which task, which order, which machine, and who may use it | Nothing about the work. It says yes or no to one start | How the work is done and proved |
| Does | Writes the order. Takes the answer of a person. Keeps the record | Starts, watches and stops agents. Counts them. Sends one report | Plans, builds, verifies, opens the pull request |
| Holds | The run, the task, the machine record | Its own token, the list of allowed folders, the journal of starts | The code |
| Never | Reaches into a machine. Holds a login. Sends a command | Chooses the work. Opens a login file. Sends the raw text of a log (§23.5 holds the work log) | Starts a machine |

**Why.** Today one person must hold a terminal on each machine, and a job stops when that terminal closes. The box of HathiLabs has a keeper, a watcher and a queue for this. They are scripts for our own machines, so no customer can use them.

---

## 2. Scope and non-goals

**In scope.**

1. The start order, its states, and the contract between Metorite and the Foreman (§4).
2. The four checks and their fences (§5).
3. The identity of a machine, and the seats on it (§6).
4. The network half of the Foreman. FORGE-1 (task 5930) builds the local half.
5. The start of a fix of a bug, with "Ask an agent" (§9). D237 owns the rest of the bug path.
6. The load rules and the load test (§8).

**Not in scope.**

- **The account switcher** (task 5912). It changes the login of a machine, so it is a private add-on of the Foreman (FORGE-W11), and the package of customers holds no part of it.
- **An automatic switch of an account**, and a sale of it. The vendors forbid a shared login.
- **A hosted sandbox.** `agent_sandbox.md` owns it.
- **An automatic start.** Advice stays advice (D237.5). A person, or the session of a person, orders each job.
- **A pull start of ready work** (SW-100, task 2527). It may use the Forge later, and no slice waits for it.
- **A second lane record.** SW-67 and SW-68 own the lane records. The Forge makes none of its own. It reads theirs when it needs a lane, and no slice waits for them.
- **A merge.** The Forge opens pull requests and never merges one.
- **A new nav entry.** §11 says why.
- **The raw text of a log.** A log stays on its machine. Only the work log of §23.5 leaves it: what the agent said and one line for each step.

---

## 3. What exists today

Each line was read at `3ebf0e8883`, an older commit than the header. Re-verify each anchor at dispatch.

**Built, and on `main`.**

| What | Anchor | Flag |
|---|---|---|
| The run, one open run for each task, and the queued run that a member opens | `267_pm_agent_runs.sql`, the index `pm_agent_runs_one_open_per_task` in `289_agent_run_exclusive_claim.sql`, the status `created` in `routes/projects/agent_runs.py:4115` | Agent runs on |
| A run that lost its task refuses each later write with 409 | `transition` in `agent_runs.py:910` | Agent runs on |
| The machine record, with its one writer and its one read | `routes/box_health.py:784` (write), `:1003` (read). `539_agent_box_health.sql`, `572_...capacity.sql`, `580_...limits.sql`, `652_...accounts.sql` | `AGENT_BOX_HEALTH_ORGS`, dark in the specs. This spec did not read the production value |
| "Room for N more agents" | `machine_room()` in `acb_common/capacity_advice.py` | The same flag |
| The box token, and the narrow scope `box:runner` for one route only | `agent_oauth.py:132`, `external_agent_access.md` §10.9 | Live for box tokens |
| The public door for agents, as its own process | `apps/services/agent_edge/`, the unit `acb-agent-edge.service`, the host `mcp.metorite.com` | Live |
| The Machines panel, the Agents map, the Triage rail, the connect dialog | `MachinesPanel.tsx`, `AgentMapView.tsx`, `AgentLenses.tsx` and `TriageRail.tsx` in `projects/components/`. `BoxConnect.tsx` in `integrations/components/` | The panel follows the flag of the record |
| The dispatch record. It is display data and grants nothing | `559_pm_agent_dispatches.sql` (SW-108b-1) | `AGENT_DISPATCH_RECORD_ORGS`, dark |
| A message to a running agent (the notice) | `routes/projects/agent_notices.py`, `655_pm_agent_run_notices.sql` (SW-64) | `AGENT_NOTICES_ORGS`, dark |
| One policy store, with a walk up the project tree | `routes/agent_policies.py:443` (SW-94) | `AGENT_POLICY_ORGS`, dark |
| The answer watcher of one box, which starts a fresh session for an answer | `scripts/home_server/answer_watcher.py` (task 1731) | Off until an owner turns on its timer |

**Built for another use, and a model for this one.**

| What | Anchor | What the Forge takes |
|---|---|---|
| A local program that calls out, with a long call and a health key | `agent_edge/connector_link.py`, `acb_auth/connector_link.py`, `integrations_console.md` §3.8.5 (WS-LNK) | The shape of the call, the claim of an item once, and the measured numbers. Not the credential: it acts for an organization, and a Foreman acts for one member |
| A load test of that door | `scripts/link_load.py` (LNK-4a) | The harness of FORGE-29, and its safety rules |
| An internal agent run on our own server | `routes/projects/agent_dispatch.py` (`PROJECTS_AGENT_DISPATCH`, dark) | Nothing. It runs Metorite's own agent with AI credits. The Forge runs the member's own agent with the member's own account |

**Does not exist.**

- The runner (SW-78, task 1924) and the recover step (SW-79, task 1925).
- The door of the edge that a Foreman calls, and the 401 code `revoked` (FORGE-4b). The start order (migration 705) and the gateway half of the call (FORGE-4a, migration 718) are on `main`.
- An identity of a machine. The map compares names only (`hostNameKey` in `agentMap.ts:1284`).
- A machine setting on a project, and a start of a fix from a bug.
- A test of the load of many machines.

---

## 4. The job contract

### 4.1 The nouns

| Noun | What it is | Where it lives |
|---|---|---|
| **Job** | An agent run that has a start order | `pm_agent_runs`. No change to its states |
| **Start order** | "Start agent X in folder Y on task Z, at this seat." One run can have more than one: the first start, and one after each answer | A new tenant table, `pm_agent_run_starts`. It hangs from the run, as the notices (655) and the strands (305) do |
| **Machine** | One computer | The machine record. No second machine table (`building_blocks.md` §2) |
| **Seat** | One login of one person on one machine | One row of `agent_box_health`, which is one box connection |
| **Foreman** | The program at a seat | `apps/connectors/foreman/` (FORGE-1 built it. It is on `main` from `929f14bed1`) |

**Why not the dispatch record.** Its rule is that it grants nothing (SW-108b-1, P7). A start order makes a machine start a process, so it must not share that row. A start also writes a dispatch record, so the map draws its line.

**Why not columns on the run.** One run can start more than once, and each start has its own seat, time and result.

### 4.2 The wire

**One call, `POST /foreman/sync`, on `mcp.metorite.com`.** It is a plain route and not an MCP tool, as the link door of a local connector is. The path stays the same on every rung: first the agent edge serves it, and from FORGE-28 its own service does. It needs the scope `box:runner`.

The Foreman calls it once a minute, and when a job changes, at most once in 2 seconds. The default cap of a connection is 120 writes in 10 minutes (`agent_oauth.WRITE_CAP`), so a busy seat gets 429. FORGE-7 must wait as the `Retry-After` of the 429 says. The report goes up, and the orders come down in the answer. FORGE-28 makes the call wait up to 25 seconds for an order.

**A seat has two tokens.** The token of the Foreman holds `box:runner` and nothing else, as Q18 decided. The agents at the seat use another connection of the same member, with the scopes that the member gave it. So a Foreman can never read a task, and an agent can never take an order. The token of the agents stays where `box_connect.sh` puts it, and the CLI reads it there. Only a fix gets another one (§9, B4).

**One read is the exception** (owner, 2026-12-12, task 6204, FORGE-W12a). The Foreman reads the Agents map of its own member through `GET /foreman/map`. It sees the same sessions and task titles that the member sees in the map, and nothing wider. It writes nothing. The read is dark behind the per-org flag `FOREMAN_MAP_ORGS`. It goes live only after the owner flips it.

**Up.** Every value is display data of the machine, and the server treats it as untrusted.

| Field | Holds |
|---|---|
| The fields of `report_box_health` | As today (§3.12.19 of `agent_coordination.md`). One writer stays: `box_health.py` |
| `instance` | 16 hex characters. The Foreman makes it new at each of its own starts |
| `machine` | 32 hex characters, the hashed number of the machine (§6.1) |
| `foreman_version` | At most 20 characters |
| `agents` | At most 8 rows: the key of the CLI, its version, `signed_in` (yes, no or unknown) and `proof`, and `needs_update` (§20.8), only when it has a value. FORGE-READY adds `takes_tasks` and `blocked` (§21.3) |
| `folders` | At most 32 rows: a label that the person typed, and one project id. Never a path |
| `jobs` | At most 64 rows: the start id, its state, its result word, the counts of sub-agents (running, done, failed) and the last commit hash |

**Down.** At most 16 orders, and `wait_s`, the time until the next call.

| Order | Keys, and no other |
|---|---|
| `start` | `start_id`, `run_id`, `task_id`, `project_id`, `agent`, `folder`, `kind` |
| `stop` | `start_id` |
| `update` (CLI-3b, dark, §20.6) | `order_id`, `agent`. At most one, and the key is absent with no order |

**The rule.** Each value of an order is an id, a number or a closed word. No order holds a command, an argument, a path, a prompt, an address or any free text. The Foreman holds its own fixed prompt, and it puts only the ids in it. The agent then reads the task through the MCP, where the text of other people arrives as `untrusted_text`.

Fence: `tests/unit/test_foreman_wire.py` (new) pins the two key sets. A test of the Foreman refuses an order with an unknown key.

### 4.3 The states of a start order

| State | Meaning | Who writes it | Next |
|---|---|---|---|
| `waiting` | Ordered. `reason` says what it waits for: `room`, `account`, `offline`, `line` or none | Metorite | `taken`, `cancelled` |
| `taken` | The Foreman of the seat has the order. The lease is 120 seconds | Metorite, at a sync | `running`, `refused`, `waiting` |
| `running` | The agent process lives | The Foreman | `stopping`, `ended` |
| `stopping` | A person asked for a stop | Metorite | `ended` |
| `ended` | The process ended. `result` is `done`, `failed`, `stopped`, `limit`, `signed_out` or `lost` | The Foreman. Metorite writes `lost` at the press of FORGE-4c, and FORGE-20 uses the same function | None |
| `refused` | The own check of the Foreman said no. `reason` holds a closed word | The Foreman | None |
| `cancelled` | Withdrawn before it ran, or 24 hours old | Metorite | None |

The run keeps its own states (`agent_coordination.md` §3.2). A run with an order reads `queued` until the agent claims the task.

### 4.4 The fields

`pm_agent_run_starts` is tenant-scoped with FORCE ROW LEVEL SECURITY (R5). It holds these columns:

- `id`, `organization_id`, `run_id`, `task_id`
- `member_email`, the person who ordered it, and `ordered_by`, the screen or the client. A job acts as that person, with no more rights
- `seat_connection_id`, empty until Metorite picks a seat
- `agent` (the key of a CLI), `folder` (the label) and `kind` (`work`, `answer`, `fix` or `verify`)
- `state`, `reason`, `result`, `lease_until`, `taken_by_instance`
- `subagents` (three counts) and `commit_sha`
- `moved_from`, the order that this one replaces
- The times: made, taken, running, ended

Two indexes decide a race. One allows one open order for each run. One serves the sync read: the organization, the seat and the open states.

### 4.5 Start one time only

Four locks stand behind each other.

1. **The task.** The index of migration 289 allows one open run for each task. A start by another member gets 409 `task_held`. A second start by the same member joins the open run with 200 (FORGE-3b). It writes no second order. On a run that is still `created`, a start with the same text writes no prompt either. A person's start can state `new_run: true` (FORGE-9c, task 6109). Then a start that finds the member's own open run gets 409. The text reads "You already have an agent session on this task. Nothing was sent. Answer it or stop it on the task." The start writes no prompt, so it never answers an open question. A replay of the same `idempotency_key` still returns its first answer. With the flag on, the start takes a stale own run over first, so it opens a new run. That takeover closes the question bells of the old run, as a plain start does. It answers no question. A live run of another client of the same member is 409 `task_held`. An agent that sends `new_run` gets 422.
2. **The run.** An index allows one open order for each run.
3. **The take.** One conditional update moves the order from `waiting` to `taken`. It names the seat of the caller, so no other Foreman can take it.
4. **The journal.** Before the Foreman starts a process, it makes a file with the start id in its name. It makes the file only if it does not exist. If the file exists, the Foreman starts nothing and reports the state.

**When the lease ends with no word,** the order goes back to `waiting` for the same seat only. The journal then stops a second start. Another seat gets the job only when a person moves it (§10).

**The fencing token is the run.** After a move, the old run is `abandoned`. Each later write of the old agent gets 409 and the words "Stop the work on this task". That rule is on `main`. The branch of a job holds the start of its run id. So an old agent cannot push over the branch of the new one.

### 4.6 The claim

The agent calls `claim_task` with the new input `start_order`.

The server makes three checks of the order. The member of the order is the member of the caller. The order is of the task of the claim. Its derived state is `taken` or `running`.

The run then takes the connection of the caller. Until then it holds the stamp of the seat. So the rule works for each CLI and for each kind of sign-in.

An agent can come back after a long sleep with a new session key. When the lease of its run ended and nobody took the task, its claim with the order goes on with the same run (task 7404). The connection must be the same. A claim over another connection is a takeover, as before, and the next sync then stops that agent. A claim with no order is also a takeover.

Any other order gets 409 `start_order_refused` (FORGE-5).

One case comes first (task 7348). The order is of the member and of the task, and its run is `stopping`, `stopped`, `abandoned` or `released`. Then the claim gets 409 `start_order_stopped`, and the agent reads that it must stop. The next sync stops a job that still runs.

One exception stays `start_order_refused`: the run is `released`, and the order is `ended` with the result `done`. No sync stops that job, and a person can go on in its open session (FORGE-7c). Each other result, and no result, reads "stop", because the Foreman can still close that session.

Until the next sync, a session that claims its own `stopping` run gets that run, as before, and it ends the run itself (task 7404). A run with no session key on its connection counts as its own. A Stop also holds for a session that a person left open after its job finished.

Without this rule, a Cancel just before the claim left a new run with no agent.

The id of an order is not a secret. Another session of the same member could send it, and it would act with the same authority (D140.2).

### 4.7 Stop

1. A person presses Stop on the job, or the session calls the existing stop.
2. The run moves to `stopping`, and the order too.
3. The next sync carries `stop`. The Foreman asks the process to end.
4. After 20 seconds, the Foreman ends the whole process tree.
5. The Foreman reports `ended`, with the result `stopped`.
6. Metorite moves a run that still reads `stopping` to `stopped` (task 7430). Each result does this, also `lost`, because the Foreman reports no job again after its end.

Three cases have no such report, and Metorite closes the run at once in each (task 7432):

- The newest order is `ended` or `refused`, and then a person presses Stop.
- A person pressed Stop, and then the Foreman reports `refused`.
- A person presses Stop, no Foreman ever took the order, and no session ever held the run.

Each other run stays `stopping`, because an agent can still work on it and finish it. Examples:

- An agent acted on the run after the end of the order.
- An agent asked a question, and the order of the answer still waits.
- The run has no order.

If the machine is silent, the card reads "Stop waits for VJ PC". The stop applies at the next sync.

### 4.8 Results

The Foreman sends a closed result word, the counts and a commit hash. The words of the agent stay its own: it posts them on its run, as today. A value that the Foreman does not know reads "Not reported", never zero.

### 4.9 A wake after an answer

A person answers a question on the phone. The process of the agent has often ended by then.

1. The answer lands on the run, as today.
2. **An answer order goes on a NEW run (owner, 12 Dec 2026, answer `aaa65129` on task 5959).** When the last order of the run has the stored state `ended`, the same transaction makes the new run. The new run is `created`, on the same seat, for the same member and task. Its order has the kind `answer`, or `fix` when the old run held a `fix` order. The old run goes to `abandoned`. No answer order ever goes on the old run.
3. The same rule runs when the Foreman reports `ended` and nobody read the live answer. So an answer that came a moment before is not lost.
4. The Foreman starts a fresh session. It never wakes an old one (the owner decision of task 1731).
5. The SERVER writes the first prompt of the new run. It does this in the transaction of the new run and its order. So a Foreman never takes a run that has no prompt. The prompt holds fixed text only: the marker of CIV-14g, `ANSWER WATCHER HAND-OFF for run`, and the id of the OLD run. It holds no text of the question, of the answer or of a person.

**How the context carries (option B, the owner of the wire chose it).** The new agent calls `get_agent_run` on the old run and reads the question and the answer there, as `untrusted_text`. The gateway read `_load_visible_run` tests only that the caller sees the task, and not the status of the run. So the agent of the same member reads an `abandoned` run.

**The withdraw window.** The hand-over closes the withdraw window of the old answer. The old run is not `in_progress` after it, so a withdraw gets 409 with the text of `_ANSWER_STALE`. A withdraw before the report `ended` takes the live answer back, so the report then makes no new run.

**The row of the prompt.** A row of `pm_agent_run_activities` holds `type`, `actor`, `actor_via` and `content`. Only a `response` row carries `content.system` today (`_system_activity`), and no read of a prompt tests that key. So the server prompt is a member prompt: `type` `prompt`, `actor` the member of the run, `actor_via` NULL. FORGE-6b also writes `content.system: true` on it, as a record. The reads still treat it as the prompt of the member.

**The fence of the prompt.** A test in `test_forge_answer_start_r8.py` fails when other code writes a `prompt` row with `content.system`.

**The Foreman needs no change.** It writes its own session prompt (`promptFor` in `watch.mjs`, called at `forge.mjs:338`). That prompt starts with the marker and the id of the run of the order, which is the NEW run. `WATCHER_EXCEPTION` lets the session act on the newest prompt of a person on that run. That prompt is the server prompt, and it names the old run.

`START_KEYS` stays, and `test_foreman_wire.py` does not change. No column is new.

**The fencing token is the run (§4.5).** The old run is `abandoned`, so each later write of the old agent gets 409 and the words "Stop the work on this task". So no claim takes the old run over.

One answer gives one new run and one order. The vet of CIV-14f binds: the newest prompt must come from the member of the run.

**One starter.** `list_agent_runs` with `needs_agent` leaves out each run whose order a Foreman holds: the derived state is `taken`, `running` or `stopping`. So the watcher of task 1731 never starts the same run. A `waiting` order hides nothing, because no Foreman may exist to take it (FORGE-5). A machine with a Foreman runs no watcher.

### 4.10 When one side is down

| What is down | The agents | The Foreman | Metorite |
|---|---|---|---|
| **Metorite** | Continue. Their own MCP calls fail, and they try again | Starts nothing. It keeps each result on disk for 7 days and sends it later | Nothing |
| **The network of the machine** | Continue | As above | Reads the machine as offline after 3 minutes |
| **The Foreman** | Continue, because each job is its own process | At its restart it reads the journal. It adopts a process only when the process id and its start time both match. Else it reports `ended`, `lost` | Reads the machine as offline after 3 minutes |
| **The machine** | Gone | Gone | Asks the person where the jobs must go (§10) |
| **The token, revoked** | Stopped by the Foreman | After two answers of 401 `revoked`, one minute apart, it stops each job | Refuses each call |

A 401 with another code, a 403 or a 5xx never stops an agent. One bad release must not stop every agent of every company. FORGE-4 adds the code `revoked`, because the edge gives one 401 for every refusal today. The code means one thing: a person revoked this connection (§14.2, criterion C3).

**After an outage,** a Foreman waits a random time before each new try. The limit of that time doubles from 5 seconds up to 5 minutes. The answer of the server can also name a wait.

---

## 5. The four checks

Each job passes four checks, two times. Metorite checks when it writes the order, when it picks the seat and when the Foreman takes the order. The Foreman checks again before the start. So one mistake does not open a machine.

| Check | Metorite asks | The Foreman asks | It reuses | Binds? |
|---|---|---|---|---|
| **The person** | Is the seat a seat of the member of the run? On a company machine, did an admin approve the seat (§5.2)? | Is this order for my own seat? Am I running as an ordinary user, never as root or as an administrator? | The box connection and its member | Yes, on the server |
| **The project** | Can the member open the task? Does the machine mode of the project allow this machine (§5.3)? | Did the person allow this folder for this project? | The visibility rule of Projects (D12), and the policy store (SW-94) | Yes, on the server |
| **The account** | Does the seat report this CLI, signed in, with no open limit? | Does the status command of the CLI say "signed in"? | `agents` of the report, `limits` (LIMIT-1b), `accounts` (FLEET-8) | Advisory on the server. The machine sends the numbers |
| **The room** | Is there room on the machine, and is each cap open (§8.4)? | Is there free memory over the reserve, and am I under my own maximum? | `machine_room()` (MCAP-4) | The caps bind. The memory is advisory on the server |

**What "advisory" means here (R7).** The server cannot prove a number that a machine sends. The Foreman protects the owner of the machine. A person who changes a Foreman can overload only that machine.

**With `FORGE_READY_ORGS` on, §21 holds the rule.** One function then gives the answer of the account check, the room check and the folder, for the list, the press and the take. The machine still sends these facts, so they stay advisory in the sense of R7.

**A failed check says why.** A check that can pass later leaves the order `waiting`, with a reason. A check that cannot pass answers 403 or 409 with a closed code, and the session tells the person.

| Code | Words on the card |
|---|---|
| `not_your_machine` | "You have no login on aroh-dev-1." |
| `machine_not_for_project` | "This project runs on its own machines only." |
| `no_folder` | "aroh-dev-1 has no folder for this project. Allow one there." |
| `agent_missing` | "Codex is not on aroh-dev-1." |
| `signed_out` (waits) | "Claude Code is signed out on aroh-dev-1." |
| `account` (waits) | "The Claude account is full until 14:00." |
| `room` (waits) | "aroh-dev-1 is full. This job is number 2 in line." |

### 5.1 No third axis (D12)

The Forge adds no grant, no subject kind and no visibility rule.

- **A person** may use a machine because that person has a seat on it. A seat is a login that exists on the machine. Metorite cannot give one.
- **A project** only narrows. A project is not a grant subject (`org`, `group:<slug>` or an email address), and this spec does not make it one.
- **Who sees a job** is who sees its task. A reader who cannot open the task sees a count (§6.4).

Fence: `tests/unit/test_forge_checks_r8.py` (new), and the structural test `test_agent_label_fence.py`: no visibility module reads a field that a machine sent.

### 5.2 A personal machine and a company machine

- **A seat is personal by default.** Only its person can run work on it. An admin sees its name, its owner and "on" or "off", and can stop it. An admin sees no more, and cannot start work there. "Update now" (§20.6) is the one exception. It needs a setting that the person turned on at that machine (§13 row 19).
- **A company machine needs two people.** The person ticks "This is a company machine" for the seat. Then an admin approves that seat. Neither one can do it alone.
- **The machine number never proves it.** A person could copy the hashed number of a company machine to a private PC. So the number only proposes "Is this the same machine?". The approval of the seat decides.
- **Everybody works as themselves.** Each person has an own user, own files and own logins on a company machine. A job of a person never runs at the seat of another person.

The approval is three columns on the machine record: who, when, and the name that the admin gave. The upsert of a report never writes them. The route needs `admin:settings:manage`.

Today `GET /agent-machines` shows every field of every machine to a holder of `data:org:read` (SW-77b). §13 row 9 names the change.

**The owner decided (Vijay, 2026-12-11, answer 00ee6943, §17 Q2).** An admin does not see the room of a personal machine by default. The member can turn it on with one switch on the own machine: "Show my machine's room to admins". A company machine always shows its room. HathiLabs turns the switch on for its own people, so the view of today stays.

**What the server returns to an admin (FORGE-17).** The server filters the row. The page never does. The filter is an **allowlist**, so a new column stays hidden until a slice adds it to the list. For a personal seat of another member, with `FORGE_FLEET_ORGS` on and the switch off, the row holds only these keys: `connection_id`, `member_email`, `host_label`, `machine_id`, `offline` and `reported_at`. Every other key is left out. That includes memory, CPU, disk, `accounts`, `limits`, `room_for`, `leases`, `idle_counts` and `last_switch`. With the switch on, the row is whole. A member always reads the whole row of the own seats. With the flag off, the read is as it is today. In FORGE-17 every seat is personal, because the approval of a company machine comes in FORGE-19.

### 5.3 The machine mode of a project

| Mode | Where its jobs run |
|---|---|
| **Open** (the default) | Each seat of the member: the own PC, and each company machine that no project has for itself |
| **Own machines first** (later, no screen) | The machines on the list of the project. When those are full, the company machines that no project has for itself |
| **Own machines only** | The machines on the list, and nothing else. Never a personal PC |

- **The store.** Two new keys of the policy store (SW-94): `machine_mode` and `machine_list`. Both sit on the auth path, so only an admin writes them.
- **A list reserves its machines.** A company machine on the list of a project serves only the projects that list it.
- **The list counts approved seats only.** A personal seat never passes "own machines only", whatever number it sends.
- **A project inside a project** takes the machines of the project above, until it has its own list. The strictest mode on the way up wins. A child cannot loosen "own machines only".
- **It fails closed.** `policy_for` returns the default while `AGENT_POLICY_ORGS` is off, and the default here is Open. So the check reads the stored rows itself. If a row exists and the store is off, the check refuses the job.
- **What a person sees.** A read with a project id lists only the machines that the project may use. It never says that others exist.
- **A running job.** Each sync checks the person and the project of the running jobs again, at most once in 5 minutes. A job that moved into an "own machines only" project, on a wrong machine, stops and asks.

---

## 6. One machine, many people

### 6.1 The identity of a machine

The Foreman reads the number that the system gives its machine. On Linux it is the machine id, on Windows the machine GUID, on macOS the platform UUID. It sends only a hash:

```text
machine = first 32 hex characters of HMAC-SHA256(key = machine number,
                                                 message = "foreman-machine-v1:" + organization id)
```

The number never leaves the machine. Two companies get two different values for one machine, so neither one sees the other. Both Foremen on one machine get the same value, also when two people give it two names.

### 6.2 What changes in the machine record

One expand-only migration (R6) adds nullable columns to `agent_box_health`. The key stays `(organization_id, connection_id)`, so each row is a seat.

| Column | Holds | Slice |
|---|---|---|
| `foreman_version`, `agents`, `folders` | §4.2 | FORGE-4 |
| `machine_key` | 32 hex characters, or null. An index on `(organization_id, machine_key)` | FORGE-17 |
| `instance_key`, `instance_old` | The Foreman that calls now, and the one before it. 16 hex characters each, or null | FORGE-17 |
| `copied_at` | The time when the old `instance` called again, or null | FORGE-17 |
| `company_by`, `company_at`, `machine_name` | The approval of §5.2 | FORGE-19 |

**A copied machine.** A Foreman that restarts sends a new `instance`, and the old one never calls again. If the old one does call again, two copies use one token. FORGE-17 defines the answer in four parts:
1. The server answers 409 `seat_copied` to the call of the old `instance`, and writes `copied_at` with the time of that call.
2. **The pause is derived and has no column of its own.** While `copied_at` is set, the sync of the seat gives no order, and `sync_orders` takes none (§14.2 FORGE-4). The pause stops the `update` order of §20.6 too: `box_health.take_cli_update` takes none. The jobs that already run are not stopped by this rule.
3. **The ask is in the read.** The machine read carries `copied_at` for the seat. FORGE-20 turns it into one line in "Needs you" for the person of the seat. It uses the same path as "A machine dies" (§10). FORGE-17 builds no line.
4. **The pause ends** when the person signs in again on the machine. The new connection is a new row with `copied_at` null. A call of the current `instance` never clears it.

**The switch of §5.2 is not a column of this table.** The row ends with its connection (migration 539, `ON DELETE CASCADE`), and a machine that signs in again gets a new connection. So a switch kept here would turn off at each new sign-in. The switch needs a store that outlives a connection. §17 Q-A names the scope of the switch, and the store follows its answer.

### 6.3 What changes in the read and the map

| Where | Today | After |
|---|---|---|
| `_MACHINES_SQL`, `box_health.py:921` | One row for each connection | One row for each machine, with a list of its seats. A row with no `machine_key` stays as it is. The numbers come from the freshest seat |
| Who reads a row | A member reads the rows of the own connections. A holder of `data:org:read` reads each row | A person with a seat on a company machine also sees its other people and their counts (§6.4). An admin's read of a personal machine gets smaller (§5.2) |
| `BOX_MACHINES_MAX`, `agent_oauth.py:1204` | The read stops at 500 rows | Pages. The target of §8 is 900 machines. The page rules follow this table |
| `room_for` (MCAP-4) | Computed for each row, so two seats count the memory two times | Computed once for each machine |
| `_MACHINE_SCHEMA` in `agent_edge/tools.py` | Pins the keys | Adds `machine_id`, `seats`, `private_jobs` |
| `groupMachines` and `BY_HOST_NAME`, `agentMap.ts:1308` and `:1325` | The key is the host name in lower case | A new rule: the machine id when the run has one, else the host name |
| `hostUnits`, `agentTree.ts:208` | Compares two host names | Compares two machine keys by the same rule. Two names of one machine no longer split a team |
| `namedMachines` and `machineCount`, `agentTree.ts:442` and `:455` | Counts distinct host names | Counts distinct machine keys |
| `machineNodeId(person, key)`, `agentTree.ts:71` | One machine node under each person | Stays, because the tree starts at the person. The tip says "also used by Ishaan", and the count counts it once |
| `machineOfSession`, `agentMachines.ts:504` | Matches by member and label | By machine id first, then by member and label |
| The map read | A run carries `agent_host` | A run also carries `machine_id`, from the seat of its order or of its box connection. Else null |

A session with no Foreman, such as an editor on a PC, still matches by its name. Nothing breaks for it.

**The jobs of a seat (FORGE-17).** The source is the table `pm_agent_run_starts` (§4.4), not `pm_agent_runs`. A job is an order of the seat (`seat_connection_id`) whose state reads `running` through `_STATE_SQL`. The order holds the task (`task_id`). For each seat, the read gives `jobs`, the list of jobs whose task the reader can open, and `private_jobs`, the count of the others. The check of the task is the one that the start door uses (`forge_checks`). A job in `private_jobs` shows no task, no title and no run. An admin never reads a job of a task that the admin cannot open, whatever the state of the switch.

**The page (FORGE-17).** The read groups the seats first, and cuts the pages after. So the seats of one machine never split across two pages. The rows keep the order of today: the newest `reported_at` of the freshest seat first, then the machine id.
- The request takes `limit` (1 to `BOX_MACHINES_MAX`, default `BOX_MACHINES_MAX`) and `cursor` (an opaque text, or none for the first page).
- The answer keeps `machines`, `offline_after_s` and `truncated`, and adds `next_cursor`: a text, or null on the last page. `truncated` is true when `next_cursor` is not null, so a client of today still sees that rows are missing.
- A cursor that does not decode gives 422 `bad_cursor`. A cursor never widens a read: the organization and the member filters apply again on each page.

### 6.4 What each person sees

```text
aroh-dev-1        20 of 67 GB free, shared by 2 people
  Vijay           3 jobs                         Stop
  Ishaan          2 jobs, 1 of them private
```

- The memory shows once. The jobs, the accounts and the Stop button belong to each person.
- A job whose task the reader cannot open shows as "1 private job". It shows no title, no project and no account.
- A person sees an account only at the own seat.

---

## 7. Many CLIs: one adapter contract

**FORGE-1 (task 5930) built the contract, in one table of the Foreman.** It is on `main` from `929f14bed1`. This spec owns the rules that the table must keep.

| Part of an adapter | Rule |
|---|---|
| The key | `claude`, `codex`, `gemini` and so on, or `custom:<name>` from a settings file of the person |
| Find | The programs to look for, and how to ask the version |
| Start | A list of arguments, never one text for a shell. The prompt goes in as data |
| Read | How one line of output becomes an event: text, done, error, limit or question |
| Sign-in | A status command of the CLI, or "unknown". Never a login file |
| Proof | `live`, `docs`, `help` or `untested`, with the official page and the day that somebody read it |
| Clean room (new, FORGE-13) | Two answers, each with proof: can the CLI run with one MCP connection only, and can it run in a sandbox |

1. **A new CLI is one entry.** No other file changes.
2. **Metorite never sends a flag, a model or a permission mode.** They are settings of the machine. The text of a task never sets them.
3. **No adapter skips the permission check of its CLI** (`agent_coordination.md` §2.2). An unattended agent that needs a forbidden step fails, and says so.
4. **An adapter with no proof says "untested"** on the machine and in Metorite.
5. **The wire holds the key only.** A CLI that Metorite does not know still works, and shows its key as its name.

---

## 8. Load

**The target:** 300 people, 900 machines, 9,000 jobs and 300,000 sub-agents at one time. That is 3 machines for each person, 10 jobs for each machine and 33 sub-agents for each job.

**The answer: the load follows the number of machines, if two rules of today change.** Each agent must stop its thought each minute, and no sub-agent may call Metorite.

### 8.1 The arithmetic

Each rate is a calculation, not a measurement. **ESTIMATE** marks a number that nobody measured.

| Who calls | Formula | Calls each second |
|---|---|---|
| Each sub-agent, each minute | 300,000 ÷ 60 | 5,000 |
| Each job, each minute (the rule of today) | 9,000 ÷ 60 | 150 |
| Each Foreman, each minute (the rule of this spec) | 900 ÷ 60 | 15 |
| Each Foreman, with a held call of 25 seconds (FORGE-28) | 900 ÷ 25 | 36 |
| The real work of the jobs: claim, context, question, links, finish | 9,000 jobs × 16 calls an hour (ESTIMATE) ÷ 3,600 | 40 |

So the sum after the change is about 76 calls each second, and 36 of them are cheap. The page counted the reports only.

**What one thought costs today.** A thought goes to the edge, which reads the token in the database. The edge calls the gateway over HTTP. The gateway inserts a row in `pm_agent_run_activities` (`agent_runs.py:2680`). It updates the run. It deletes the 21st such row of that run (`EPHEMERAL_CAP` is 20).

It writes no audit row, because only a door call does.

| | Today at 9,000 jobs | After |
|---|---|---|
| Rows inserted each day | 13 million (150 × 86,400). The cap of 20 deletes almost all of them again | None for "alive" |
| Row writes each second, for "alive" | About 465: an insert, an update and a delete for each thought, and the stamp of each box token | About 44: 37.5 renewed runs, 3 machine rows and 3 stamps |
| Token reads of the edge | 150 each second, on ONE connection | About 40. The Foremen use the new service |

### 8.2 The six rules

1. **One report for each machine.** A Foreman speaks for every agent at its seat (§4.2).
2. **Sub-agents are counts.** The Foreman sends three numbers for a job. Under a Foreman, the hooks of SW-114b tell the Foreman and not Metorite. The table of child runs refuses this scale already. It takes 20 open children for each run (`MAX_OPEN_CHILDREN`), and the target is 33.
3. **"Alive" is not a row each minute.** The last call of a seat goes to the tenant Redis. The machine row changes once in 5 minutes, or at once when a state word changes. A lost Redis key reads "not known", never "offline". The stamp of a box token (`touch_box_use`) also moves from once a minute to once in 10 minutes.
4. **One statement renews the runs of a machine.** At most once in 4 minutes, the server sets `last_signal_at` for the running jobs of one report. Task 1045b made that column the life clock of the run, so no read changes. Four minutes is under the 5 minutes of `AGENT_RUN_STALE_AFTER_S`.
5. **The Forge has its own service and its own database pool** (FORGE-28). A busy fleet then never slows the mail or the CRM. The agent edge is not enough, because each of its calls also costs a call of the gateway. The service does its own work through the `get_db()` seam. So FORGE-28 moves the code that both need into a package. Rungs 2 to 4 use the edge.
6. **A fair line, with a maximum** for each person, project and machine (§8.4).

### 8.3 The rule of today that must change

**The rule:** "Post a thought at least once a minute." The owner set it (2026-11-07), and D135 repeats it. It stands in many places:

- The MCP server: its instructions (`agent_edge/mcp.py:388`), its prompts and its tool descriptions.
- The playbook: `start-here` and six kit pages.
- The rules: `external_agent_access.md` §12, `agent_coordination.md` §3.3 and `CLAUDE.md` §4.

FORGE-27 finds each one with a search, and it changes all of them in one pull request.

**The new rule, for an agent that a Foreman started:** post a thought at each change. The Foreman keeps the run alive. A session with no Foreman keeps the old rule. The fixed prompt of the Foreman carries the new one.

### 8.4 The caps and the line

| Cap | Default | Where | Binds? |
|---|---|---|---|
| Running jobs for one person | 10 | Policy key `jobs_max_person` | Yes |
| Running jobs for one project | 50 | Policy key `jobs_max_project` | Yes |
| Running jobs for one organization | 200 | Policy key `jobs_max_org` | Yes |
| Jobs on one machine | The room of the machine, and the maximum that its person set | The Foreman | Advisory on the server |
| Sub-agents of one job | 50 | The Foreman, where the adapter can count them | Advisory |
| Orders of one person in one hour | 60 | The server | Yes |

An admin raises a cap. The large case of this section needs that.

**The line.** A job that waits for a machine stands in a line. The line takes one job of each person in turn. Inside the jobs of one person, an answer goes first, and then the order of `my_work`. The card shows the place in the line.

### 8.5 The limit that nobody can skip

The database in front of production takes 15 connections, and 13 of them are in use. The gateway holds 12 and the edge holds 1 (`db_pool_size` in `acb_common/settings.py`, fence `TestThePoolCeilingFitsThePoolerInFront`). A new service needs at least two more. So FORGE-28 cannot ship before an owner raises that limit, and FORGE-30 holds that act.

### 8.6 The load test is a gate

FORGE-29 writes `scripts/foreman_load.py`, on the model of `scripts/link_load.py`. It starts 1,000 pretend Foremen with 10 jobs each. It adds 40 calls of pretend agents each second. It runs against a local stack with a real Postgres and a real Redis. It refuses any address that is not this machine. It restarts the service once in the middle.

It passes when each line is true:

1. No call fails outside the restart.
2. A waiting order reaches its Foreman in 2 seconds or less, at p95.
3. The task list, the mail list and the CRM list stay fast. Each one is at most 10 percent slower at p95.
4. After the restart, all 1,000 Foremen are back in 2 minutes, and no second sees more than 60 calls.
5. No "Too many connections" occurs.
6. Ten thousand orders give ten thousand starts, and no double start.
7. The reports write at most 60 rows each second.

**No customer gets the Forge before this gate passes.** HathiLabs may use rungs 2 to 4 before it.

---

## 9. From a bug report to a fix

D237 (`software_factory.md`) owns the report, the verdict, the count and the "fixed" notice. **The Forge adds one thing: the start of a fix.** The button is "Ask an agent" (§11, UX-1). Older text says "Fix it" for this start.

| # | Rule | Fence | Binds? |
|---|---|---|---|
| B1 | **A person always starts a fix.** The route refuses an agent with 403 `fix_needs_person`. No rule, timer or workflow starts one | `tests/unit/test_forge_fix_r8.py` (new) | Yes |
| B2 | **A report is from outside, unless the server knows better.** It is from the team only when an active member made it, through the chat, the app or the MCP. A mail, a GitHub issue, a public page and an app error are from outside. An unknown source is from outside | Same | Yes |
| B3 | **The report is data, never an order.** The order carries ids. The agent reads the report as `untrusted_text` | `test_foreman_wire.py` (new) | Yes |
| B4 | **The agent reaches one project.** The claim of a fix must come from a box token with `projects:read projects:write` only, pinned to that project, with no personal tasks. Else 403 `fix_needs_pinned_connection`. So it cannot read a mail, a customer record or another project. The person makes that token one time for the project, in the dialog of FORGE-8 | `test_forge_fix_r8.py` (new) | Yes |
| B5 | **The agent gets no secret.** The Foreman starts it in a new worktree, with a short list of environment variables, and with the one MCP connection of B4 only. A CLI that cannot do this cannot run a fix | A test of the Foreman (FORGE-13) | On the machine. Advisory on the server |
| B6 | **An outside report also needs a sandbox.** If the CLI has no proven sandbox on that machine, the Foreman refuses with `no_sandbox`. A report of the team may run without it | Same | As B5 |
| B7 | **A second agent verifies.** A verify job runs on a check subtask, so the rule "one run for each task" holds. The run of the fix can never be the run of the check | `test_forge_fix_r8.py` (new) | Yes |
| B8 | **Nothing merges without a person.** No module of the Forge calls the merge of GitHub | `tests/unit/test_forge_nomerge_fence.py`, a structural test | Yes |
| B9 | **Two failures go to a person.** After two fix jobs that failed or that the check refused, the button needs a comment from a person first | `test_forge_fix_r8.py` (new) | Yes |

**The residual risk, stated plainly.** On a personal PC, an agent runs as its person. Without a sandbox, it can read what that person can read. B6 exists for that reason. So the first demo of rung 3 uses a bug that the team reported.

**The card shows** the cause, a picture before and a picture after (`upload_task_image`), the pull request and the result of the check. The page also described a fix that starts by itself for a small bug of the team. This spec leaves it out (§13 row 14).

---

## 10. When a machine goes down

The Forge moves the **work**, and not the conversation. A new agent starts with the code and a short note.

**A person empties a machine.**

1. The person presses "Empty this machine". The seat takes no new order.
2. Each running job gets a notice (SW-64): push the code, write a note, and give the task back.
3. When a job ends, its task gets a new run and a new order at another seat.
4. A job that does not end in 10 minutes gets a stop. Its last push stays.

**A machine dies.**

1. Metorite hears nothing for 3 minutes (§4.10). The jobs read "Machine silent". A person can set a longer time for a laptop, up to 24 hours.
2. "Needs you" shows one line to the person: "aroh-dev-1 is silent. Move its 3 jobs?"
3. The person presses Move or Wait. Metorite never moves a job by itself (D140.3).
4. Move ends each old run as `abandoned` at once, without the wait for the lease of two hours. Then it opens the new run and its order.
5. If the old machine returns, its agents get 409 on their next write. The Foreman stops them at its next sync.

**One job with a saved answer (FORGE-4c).** The person answered, and the machine of the agent is silent. So no agent reads the answer. The person presses one button and picks a machine. Metorite ends the old job, and a new agent goes on with the saved answer there. Nothing moves with no press.

**The copy of the work.** Every 10 minutes the Foreman pushes the changes of tracked files of each job to a side branch of that job. A file that git does not track is not in it, because it can hold a secret. So a move loses at most 10 minutes of tracked changes, and each new file that the agent did not add.

---

## 11. The screens

**Owner, 2026-12-10, in chat:** the screens of the Forge must not become too complicated, and the experience must be really good. **So the Forge adds no screen and no button to a task.** This section binds each slice that draws something.

**"Ask an agent" is the one start.** It is live for every organization since 2026-10-15 (EA-12d, `external_agent_access.md`): in the task panel, in the menu of a card and in the bulk bar. Today it puts a run in a queue, and the run waits until the editor of the member looks. With the Forge, the same press starts the run. A second button, such as "Run" or "Fix it", is a defect.

### 11.1 The rules

| # | Rule | Fence |
|---|---|---|
| UX-1 | **No second way on a screen.** No new nav entry, no new route of a page, and no other start button. The chat is the one other door (§11.5). The label of the start is "Ask an agent" (`ASK_COPY.open`, and the menu of a card), also on a bug | `nav.test.ts`, and a vitest that scans `src/app/projects` for a second start (new, FORGE-9) |
| UX-2 | **Two presses.** "Ask an agent", then "Start". The instruction is optional, and Metorite fills in the agent and the machine: the last choice of the person on this project, else the one with the most room. "Change" opens the choice | The vitest of FORGE-9 |
| UX-3 | **A choice shows only when there are two.** With one agent and one machine, the dialog shows no list. "Change" is absent | The same vitest |
| UX-4 | **One line for the state.** The task shows one of the sentences of §11.3, with at most two buttons. A person never has to open the map or the machines to know the state | The same vitest, one case for each sentence |
| UX-5 | **Plain words.** A screen says "agent" and "machine". It never says Forge, Foreman, lane, seat, run, job, runner or order. The install step of FORGE-8 is the one exception: it names "Metorite Foreman" | A vitest over the copy files (new, FORGE-9) |
| UX-6 | **Invisible until wanted.** A member with no connected agent sees no change on any screen | The vitest of FORGE-9 |
| UX-7 | **Setup asks one question, when it helps.** The question "Keep working when you close your editor?" comes the first time that an editor closes while its agent works. A "Not now" hides it. A token, a scope or a folder is never a question to a member: the install sets each one, and the settings page shows them. The dialog of FORGE-8d may offer one optional project beside the name of the machine, because rule B4 needs a pinned token. **No slice builds the question about the editor yet** | The vitest of FORGE-8 |
| UX-8 | **Nothing new on the Agents map.** The Forge adds no chip, filter or tab there. The Machines panel gets the names of the people on a machine, and nothing else | `AgentLenses.test.ts`, extended in FORGE-18 |

**The gate of each demo.** Before a rung goes to a customer, a person who never saw it tries it. That person starts the first agent in two minutes, with no help. If not, the screen changes first. The demo task records the time.

### 11.2 Where each thing is

| What the person does | Where | Component | Slice | New? |
|---|---|---|---|---|
| Starts an agent, also on a bug | The task, "Ask an agent" | `AskAgentDialog.tsx`, `AgentRunPanel.tsx`, `TaskBoard.tsx`, `BulkBar.tsx` | FORGE-9, FORGE-14 | No. The dialog gets shorter |
| Sees the state, stops it | The task | `AgentRunPanel.tsx` | FORGE-9 | No |
| Answers a question | The bell, the phone, the task | As today | None | No |
| Connects an editor | Integrations, AI agents | `BoxConnect.tsx` | FORGE-8 | One question |
| Sees, stops or empties a machine | Projects, Agents, Machines | `MachinesPanel.tsx` | FORGE-18, 19, 20, 22 | The names of the people |
| Keeps a project to its own machines | Project settings | `ProjectsSettings.tsx` | FORGE-25 | One switch, for an admin, and only when the company has a shared machine |

### 11.3 The sentences

| State | The line on the task | Buttons |
|---|---|---|
| Works | "Claude Code works on it, 12 minutes" | Stop |
| Asks | The question, with its answers as buttons | The answers |
| Waits for room | "Waits for a free machine, number 2 in line" | Stop |
| Account full | "Waits until 14:00. Your Claude account is full." | Stop |
| Machine silent | "Your PC does not answer. Continue on another machine?" | Yes, Wait |
| Refused | The reason in one sentence, and the next step | One |
| Finished | "Claude Code finished", and the summary | "Looks good, close the task", "Ask for a change" |
| Stopped | The Ask line of §11.6, with no word for the stop | Start |

**Decided (Vijay, 2026-12-11, task 5962).** The words of §11.6 stay as built, so the last two rows follow them.

The name of the machine shows in the line only when the person has two or more.

**The phone.** The same line and the same buttons, in the bottom sheet of the shared `Modal`.

**The chat twin.** Each act gets a chat twin or a named row in the parity list (`test_chat_parity.py`). The MCP gets `start_job`, `stop_job` and `move_job`.

**One door (FORGE-3b).** The dialog and the chat both start through `POST /projects/tasks/{id}/agent-runs`, as the member. That route writes the start order when the flag holds the org and the member names a seat. FORGE-9 wires the dialog and the chat to it, and neither posts to `/starts`.

**The one look.** No new colour and no new control. `statusAccent.ts` gives each tone.

### 11.4 Names (FORGE-W3)

**Owner, 2026-12-10, in chat:** "Ensure that the agents and agent sessions are properly named descriptively so that it's easier to understand which agent session, box, or VPS we are starting a session on."

**The fault today.** "Ask an agent" lists each sign-in of the member. The owner sees 17 rows, and 13 say "Claude Code (claude.ai)" with a date. A press on one of those 13 starts on metorite-home, and no row says so.

**One function on the server makes each name.** `GET /agent-access/connections` gives each row a `place`. The dialog, the agent block and the chat print it, and none of them makes a name of its own.

| Field of `place` | Value |
|---|---|
| `name` | At most 60 characters. A box token: the name that the member gave it. An editor sign-in: "Claude Code on Ingenuity", when its runs of the last 30 days name one machine. Else "Claude Code, signed in 21 Nov 2026" |
| `detail` | "Server", "Computer" or "Cloud", then the agent: "Server, Claude Code". Null when nothing is known |
| `starts` | `now`, `when_open` or `offline` |
| `starts_text` | "Starts right away", "Waits until you open it", or "Not connected since 8 Dec" |
| `offer` | False hides the row from a start. The row stays in Integrations |
| `order` | The place in the list: `now` first, then `when_open`, then `offline`. Inside each, the newest use first |

- `now` is a box token with a call in the last 3 minutes. `offline` is each other box token. `when_open` is an editor sign-in.
- `offer` is false for a sign-in that may not write to Projects and is no machine with a Foreman, for a box that never called, for an editor sign-in with no use for 14 days, and for the older one of two rows with the same name.
- **A name opens nothing.** The route picks by `connection_id` only, because a machine name is the claim of an agent.
- **A press starts only where its row says.** A press on an editor sign-in waits for that editor. The watcher of metorite-home leaves it alone, and it keeps its rule for an answered run.
- **A session has the name of its task, worked out on the read.** The Agents map shows the label that the agent gave, else `#5990 Fix the invoice total` of the task of its newest run, cut to 40 characters at a word. The name is never stored, because the claim gate reads the label as a key. A start by a member stores no label. The one function is `agent_places.session_name`. No SQL key, gate, route or lane reads it. On the card of the task, the panel shows the client and the machine, because the title is already there. Fence: `test_claim_gate_r8.py` (a session that a member started).
- **An editor sign-in that names no machine is not offered** when at least one other row is offered. Else the member would see rows that differ only by a date. When it is the only kind of row, they all stay.
- **A machine that runs the Foreman is one row (FORGE-8c, task 6830).** While `FORGE_ORGS` holds the organization, the server offers the runner token of an own machine that reported a Foreman. `starts` is `now` only when the Foreman called in the last 3 minutes. A machine that only reports its health is never offered. The agent token of the same machine goes from the list, because only a start at the seat writes a start order. The hidden row names the row that stands for it in `place.same_as`. A claim moves a run to the agent token, so the chat follows this link to find the last machine of the member (§11.5 C5). The agent block of the task card follows it too, one link and no more, so it names the machine that the member picked (FORGE-8d-1).
- **Two tokens are of one machine** when the member gave them one name, or when the agent token claimed a start order of the seat in the last 30 days. A machine can have more than one agent token. The server never pairs by `host_label`, because the machine sends it. A Foreman that is silent for 24 hours is gone. Its row then goes to an agent token that was used more than 24 hours after the last call of the Foreman. A newer seat of the same machine also takes the row. Fences: `test_agent_place.py`, `test_start_agent_tool.py`, `test_agent_connections_r8.py`, `test_forge_starts_r8.py`, `askAgent.test.ts`.

### 11.5 The chat (FORGE-W4)

**Owner, 2026-12-10, in chat:** "I should be able to also start agentic sessions from the AI chat interface on Metorite itself, without needing to necessarily go into the task card and start an agent session over there." It amends UX-1: the chat is a second door to the one route.

| Tool | Class | What |
|---|---|---|
| `agent_places` | A | The places of §11.4 where an agent can start |
| `start_agent` | B, one card | Starts one agent on one task. The task is found, or the same card makes it |
| `agent_sessions` | A | The open sessions of the member, and those that ended in 24 hours: name, machine, state, link |
| `stop_agent` | B, one card | Stops one session of the member |
| `stopped_agents` | A | The agents that stopped before they finished, for each machine (FORGE-10b, §14.2) |
| `restart_agents` | B, one card | Starts the stopped agents of one machine again (FORGE-10b, §14.2) |
| `restart_silent_agent` | B, one card | Starts the agent of a silent machine again, with the saved answer (FORGE-4c-2, §14.2) |

| # | Rule |
|---|---|
| C1 | **A person is in the chat.** An agent, a timer, a workflow and an event never start one. The tool refuses before any read |
| C2 | **One card, and all of the text.** It shows the task, the machine with its `starts_text`, and the full instruction, never cut. The chat can write an instruction after it read a mail, so the card is the wall |
| C3 | **One task for each card.** No list, no bulk |
| C4 | **No guess between two.** A machine name or a task that fits two gives a question |
| C5 | **No machine named:** the last one that the member used, if it starts now. Else the first that starts now. Else the chat says that none does, and how to connect one |
| C6 | **The one route.** `POST /projects/tasks/{id}/agent-runs`, as the member. A refusal comes back as one sentence |
| C7 | **The chat states a new run** (FORGE-9c, task 6109). `start_agent` sends `new_run: true`. So its text never becomes a prompt on an open run, and the chat never answers a question of a run. An open own run gives the 409 of §4.5 item 1 as one sentence. Fence: `test_start_agent_tool.py` and `test_forge_starts_r8.py` |

The flag is `AGENT_CHAT_START_ORGS`. It closes the start, the read and the stop of EA-12e.

**FORGE-W4 is BUILT 2026-12-10 and not merged (branch `forgew4-mt-670e1016`, task 5993). It ships dark.** The tools are in `skill_projects/agent_starts.py`, in a pack of their own, `projects-agents`. The reader of the flag is `acb_common.agent_chat_start_flag.agent_chat_start_on`. **Off is off:** the pack is hidden (`tool_packs.hidden_packs`), so the tools, the rules, the cue words and the pack lines are those of before. A call that comes in spite of this answers one sentence and reads nothing.

As built:

- **C1 has two walls.** `_tool_injection` takes the four tools out of each run but the top chat run. The tools also refuse a batch run, a delegated run, an assigned agent, a WhatsApp turn and a run with no card. A covered run (H-236) holds none of the four, the two reads too, because a machine is a way out of the sandbox.
- **C2 counts one person.** Only the press of the member who asked counts. Both tools stay out of the late approve and the stored call (`egress.PRESS_ONLY_TOOLS`), so a late press starts nothing.
- **The card says who wrote the text.** Each start card has the line "The assistant wrote this. The agent runs it on metorite-home with your sign-ins."
- **The agent gets only what the card showed, line by line.** The first line is fixed: "Started from the Metorite chat. The assistant wrote this text, and the member approved it." The tool drops each character that the member cannot see. Text that does not fit on the card is refused.
- **A chat that read a mail** starts nothing on a task whose project the member cannot open, because the card cannot say who will read the text.
- **The press is for what the card showed.** After the press, the tool reads the flag, the task or the project, and the machine again. A change gives no start.
- **Open tasks only.** An archived or a closed task is refused. A hit that is only in a description gives a question.
- **One agent for each task.** A task with an open session is refused before the card. Else the route puts the text on that session, which can be on another machine.
- **The machine comes from `place` (§11.4).** The tool shows the rows that the server offers, in its order. A machine that is off is never started, also when the member names it. The tool says so and asks.
- **The sessions** come from `GET /projects/agent-runs?sessions=true`: the open runs, and those of the last 24 hours. This read alone gives each row its `name` (`agent_places.session_name`, §11.4).

Fences: `tests/unit/test_start_agent_tool.py`, `tests/unit/test_agents_pack_off.py` (the flag off), `tests/unit/test_start_agent_tool_r8.py` (R8) and `startAgentCard.test.ts` (the card).

### 11.6 The agent block of the task card (FORGE-W5)

**Status: BUILT (PR 4287, tasks 5994 and 5992).** The block, its results read and the app viewer for task files are in. The word "Ready" on a board card waits for a seen mark, because the list row carries none yet.

**Owner, 2026-12-10, in chat:** "I think the UI/UX for the asking an agent can also be better", and "ensure that the feedback from those agentic sessions are coming back to metorite appropriately, and artifacts attached to the task cards (like a PDF, PPT generation, PR link etc) and shows up properly on the tsk card with proper UI/UX".

The drawing is `project-docs/research/forge_task_card_2026-12/index.html`. **One block, at the top of the card, with five states:**

| State | What it shows |
|---|---|
| Ask | One line: "Ask an agent to do this task…" and Start. Under it, the machine, its `starts_text`, and Change. A click in the line opens a text box, and the chips "Do this task", "Plan it first" and "Review it". No text means "Work on this task" |
| Starting | "Starting on metorite-home", with Cancel. After 90 seconds: "metorite-home did not start it", with Try again and Change. A machine that is off, or whose CLI is missing or signed out, gets 24 hours, with Cancel and Change (FORGE-4c-2, §14.2) |
| Works | Who, how long, on which machine, the newest line, the steps of the plan, Stop, and a box to tell it something |
| Asks | The question, its answers as buttons, and a box to type one |
| Finished | The summary, then one tile for each result, then "Looks good, close the task" and "Ask for a change". Earlier sessions are one folded line |

- **A result** is a file or a link that somebody added to the task while the session ran. The read of one run gives them as `results`, so an agent has nothing more to do. A tile of a pull request shows its state and its tests, from the GitHub App. A tile of a file opens the app viewer, also for a deck and a sheet.
- **"Wait on someone" moves** into the Add row, as a button. The empty box goes.
- **The board.** A card with an ended session that nobody looked at says "Ready".
- The dialog stays for the menu of a card and for the bulk bar. It uses the same list of places.

### 11.6a Ready on a board card (FORGE-W8, task 6065)

**Status: slice 1 BUILT and merged (PR #4520: the store, the route and the read), dark behind `AGENT_READY_ORGS`. Slice 2 (the card) BUILT, dark behind the same flag, not merged. Completed runs only (decided, see the rule below).**

- **Slice 2, the card.** `components/AgentReady.tsx` draws the chip "Ready · 1 link, 2 files" beside `AgentPill` on the List row, the Board card and the Calendar item. The words are `agentReadyText` in `lib/agentRuns.ts`. The look is the Done state of the agent vocabulary (`AGENT_DONE_KEY` in `statusAccent.ts`), so no colour is new. A link is any row of Related that the run added, so the chip says "link" and not "pull request". The task detail does not draw the chip, because to open the detail is the act that clears it.
- **Slice 2, the mark.** When a member opens a task whose row has `agent_ready`, the page sends ONE `POST /projects/agent-runs/{run_id}/seen` for that end (`lib/agentReady.ts`, `markReadyOnOpen`). On success the page sets the key of the row to null, and the tab keeps the end as seen. So a late read with the old key does not draw Ready again. A failed mark keeps the chip and is not tried again until the page loads again. With the key absent, nothing draws and no POST goes out. The POST has no body. The server stores the end that it reads. Fence: `src/app/projects/lib/agentReady.test.ts`.

- **Scope.** The table `pm_agent_run_seen` (migration 763, FORCE RLS), the route `POST /projects/agent-runs/{run_id}/seen`, and the key `agent_ready` on the list rows of `GET /projects/tasks` and of the delta feed.
- **Slice 1 non-goals.** No UI, no notice, and no change to the pill.
- **Ready rule.** The newest task run of the task has `ended_at` and the status `completed`, and the viewer has no seen mark for that run. A failed run keeps its pill. A task with any open run never reads Ready, so Ready and the pill agree. A member prompt that reopens a run clears `ended_at`, so that run does not show Ready.
- **The end of a mark.** A mark hides the run only until it ends again. The write reads the run and stores its `ended_at` as `seen_at`, in one statement. The read counts a mark only when its `seen_at` is not older than the `ended_at` of the run. So a mark hides the end that the mark read and no later end. The client sends no end. A run that ends a second time reads Ready again. A mark on an open run writes no row.- **The key.** With the flag on, each list row gets `agent_ready`. It is `{run_id, ended_at, files, links}` for a Ready task, else `null`. The counts use the window of `agent_results.py`, from one shared SQL text. Same window, no limit: the tiles stop at 20 (`MAX_RESULTS`), and a count does not.
- **The route.** A person marks a run seen for that person only. The address comes from the signed session. A second mark sets `seen_at` of the caller's own row to the end that it read, and the table keeps one row. On an open run the route writes no row and answers `{run_id, seen: false}`. A run that the caller cannot see, and a missing run, get the same 404. A signed agent gets 403.
- **Decided (Ishaan, 13 Dec 2026, answer dbd57310 on task 6065).** A `stopped` or an `abandoned` run does not show Ready. Only a `completed` run does. A new rule needs a new decision.
- **Done when.**
  1. With `AGENT_READY_ORGS` off, no row has the key and no Ready statement runs.
  2. With it on, a row gets `agent_ready` `{run_id, ended_at, files, links}`, and the counts use the window of `agent_results.py` with no limit.
  3. A POST marks the run seen for that member only, and a second POST keeps one row.
  3a. A run that ends again after a mark reads Ready again. A task with an open run never reads Ready.
  4. A run that the caller cannot see gives 404.
  5. Two organizations never meet (FORCE RLS, as the app role).
  6. A page of 50 tasks makes one statement.
- **Tier.** HIGH. **Gate.** AGENT-SAFE to build, OWNER-GATE to flip.
- **Verify.** `uv run pytest tests/unit/test_agent_ready_r8.py tests/unit/test_agent_run_results_r8.py -q -rs` on a real database.
- **Fence.** `tests/unit/test_agent_ready_r8.py` (R8).

### 11.7 A file from an agent (FORGE-W6)

**The fault today.** The MCP has `upload_task_image` only: an image, at most 3.75 MB, as base64 inside the call. A model cannot write a PDF of 2 MB as text.

**`attach_task_file`** takes the task, the file name and the size. It gives back a link and one command that sends the file. The link is for ONE file, ONE task and ONE use, and it ends after 10 minutes. The server then runs the checks of a member's upload: the right to write the task, the type, the size and the budget of the task. The file becomes a normal attachment.

The instructions for an agent say: attach each file that you made for a person, link each pull request, and finish with a summary in plain words. They also say: do not attach a file that holds a password, a key or a token. The flag is `MCP_FILE_UPLOAD_ORGS`.

**Status: BUILT (2026-12-10), not merged, dark behind `MCP_FILE_UPLOAD_ORGS` (task 5995, branch `forgew6-mt-21cbeca8`). No migration.**

**The design.**

1. **The tool.** `attach_task_file(task_id, filename, size_bytes, idempotency_key, sha256?)`. It reads the task, so a hidden task answers "Task not found." It sends no file. It returns the address, the end of the link, and one command for a POSIX shell and for PowerShell.
2. **The link.** It is 112 characters after `mul_`: the organization, the connection, the end time, 256 random bits and a tag that the edge signs. So both ids come from the server. A forged link and a late link cost no slot and no Redis call.
3. **The record.** One Redis key for each link, through the tenant wrapper, for 600 seconds. Its name holds the SHA-256 of the link. Its value holds the connection, the session, the task, the name, the size and the digest of the key. Module: `acb_auth/agent_upload_link.py`.
4. **One use.** The spend is one `GETDEL`. A used, a late, an unknown and a forged link get one answer, byte for byte.
5. **The door.** `POST /files/upload` on the edge (`agent_edge/file_upload.py`). The link is in the `Authorization` header, and the address holds no link. Caddy hides that header in a log. The door refuses a query.
6. **The body.** It must declare its length, and the length must equal `size_bytes`. The first bytes come in 10 seconds. The read stops at that size and ends in 60 seconds. The edge holds 4 uploads at once, 2 of one organization and 1 of one connection.
7. **No streaming.** The signature of the gateway call covers the hash of the whole body and goes out first. So the edge holds the file in memory, 10 MB at most.
8. **The rights.** The door reads the connection again with `read_live_connection`, the read of branch 0. Then it sends one signed write to the one upload route. Branch 0 checks `projects:write`, the caps and the seat. The route checks the pins, the left-out projects, the write fence and the open project. The door copies no check.
9. **The type.** One closed list, `acb_common/file_probe.py`, decides by the ending and the first bytes. The gateway decides, and the edge asks first. The list: pdf, pptx, ppt, docx, doc, xlsx, xls, csv, tsv, md, txt, json, zip, odt, ods, odp, png, jpg, gif, webp.
10. **The key.** The door claims the slot of the `idempotency_key` when the file comes. So one key puts at most one file on the task. After the upload, the tool gives that file back with `created` false.
11. **A thousand links.** A connection gets 30 links in 10 minutes. This caps the state, not the rate. The agents of one organization put at most 1 GB on the disk in one day (UTC). The upload route counts each file of an agent, an image too, right before it writes the file. A person is never counted, and neither is an organization off the flag. When Redis is down, no file of an agent lands.
12. **Caddy.** The host `mcp.metorite.com` takes 10 MiB, and the edge caps each other path itself. A path matcher would change the sign-in hash of the Caddyfile (gate (a)), so the host has one cap.

**The sentence in the instructions.** Claude Code cuts the instructions at 4,096 characters. The safety rules and the lane rule fill them, so the sentence comes after the cut there. Another client reads it whole. The description of the tool holds the same sentence, and no cut touches it.

**Fences.** `tests/unit/test_mcp_edge_file_upload.py` and `tests/unit/test_mcp_edge_file_upload_r8.py` (R8). `test_agent_edge_deploy.py` pins the cap of Caddy.

**To switch it on (OWNER-GATE, `enforcement-flip`).**

1. Merge, and let a release deploy the code. The release installs the changed Caddyfile and restarts Caddy one time.
2. Set `MCP_FILE_UPLOAD_ORGS` in the two env files of the box, `.env` and `apps/services/agent_edge/.env`. Reload the gateway and restart the agent edge. `scripts/flag_flip.py` does this step.
3. Attach one small PDF to a test task from an MCP session, and open it on the task.

---

### 11.9 Open a live session from the card (FORGE-STEER, task 6524)

The owner asked for it on 2026-12-23. A member opens, from the task card, the live session that the task started, and messages it.

**The spike (STEER-0, task 6525).** Claude Code 2.1.357 on Ubuntu in WSL.

| Mode | A program reads the link | `claude attach` |
|---|---|---|
| `claude --remote-control` | Yes | No |
| `claude remote-control` (server) | Only for each child session | No |
| `claude --bg --remote-control` | Yes | Yes |
| `claude -p --remote-control` | **No.** The session has no link | No |

The link is in `~/.claude/sessions/<pid>.json` and in `~/.claude/jobs/<id>/state.json`, and no page of the vendor documents it. So a missing link is normal.

**Built (PR 1).**

- The column `pm_agent_runs.reach` (migration 805) holds `session`, `url`, `account`, `name`, `machine` and `reported_at`.
- `POST /projects/agent-runs/{run_id}/reach` and the MCP tool `report_session_reach` write it. Only an agent connection writes, and only for its own open run.
- A report that names another session or another link replaces the whole value. A Resume and a reopen clear it.
- The two run reads (the runs of a task, and one run) carry `reach` and `steers` to the run's own member only. `steers` is the newest steer of that member, with `read` true after the agent got it.
- The flag is `FORGE_STEER_ORGS`, per org, default empty.

**Built (STEER-2, task 6527, pull request 4854).** The "Open session" button and popover on the run row, and the one box that messages the running agent.

**Built (the Foreman).** `foreman watch` starts `claude --bg` with Remote Control behind its own setting, `remoteControl`, and it reports the reach. The read path does it, and so does a start order of the sync (FORGE-7c, §14.2, merged).

Fence: `tests/unit/test_agent_reach_r8.py`.

## 12. Edge cases

| What if | What happens |
|---|---|
| **One person** | |
| I have no coding agent | You never see the Forge |
| I cannot install a program | The local jobs of FORGE-1 and the MCP still work. The work stops when you close the editor |
| I lead from two sessions at one time | Each one sees the jobs of the other. Metorite refuses a second agent on one task |
| My editor session already holds the task | "Ask an agent" gives 409 and names the holder. Release the task first |
| I use Claude, Codex and Antigravity | Each job names its agent. Your session picks it, or you do |
| I press "Start" two times | One order. The second press gets 409, and the card shows the first |
| I run two Foremen with one login | A lock file allows one. The second one ends at once |
| I run the Foreman as root or as an administrator | It refuses to start |
| The folder of a job has work that is not saved | The job gets its own worktree, so it never touches that work |
| The folder is gone or the disk is full | The order reads `refused`, with `no_folder` or `no_disk` |
| The CLI waits for a yes at a terminal, or hangs | Nobody can press it. After 15 minutes with no output, the card says "Quiet for 15 min" and offers Stop. The Foreman never ends a quiet job by itself, because a long test is quiet too |
| The CLI changes its flags in an update | The start fails one time, and the machine row says "untested" for that version |
| The agent ends and never closes its run | The Foreman reports `ended`. The run then reads quiet, and the normal nudge follows |
| **Many people** | |
| Two people sign in to one server | One machine, with two people on it (§6) |
| Two people want one server | Both run until it is full. Then they take turns |
| One person fills the server | The cap for each person holds |
| I run private work on a shared server | The others see "1 private job" |
| Can my boss run work on my PC, or read it? | No. An admin sees its name and can stop it |
| An admin marks my own PC as a company machine | It is not possible. The person must offer the machine first |
| I copy the machine number of a company server to my PC | It shows as a question to an admin. It opens nothing |
| A contractor joins one project | They see that project and its machines, and nothing else |
| Somebody leaves | The key stops at once. The jobs stop after the second refused call. Code on the own PC stays there, so use "own machines only" for secret work |
| I work for two companies | One login of the PC belongs to one company. Make a second login for the second one |
| **Many projects** | |
| Each machine of a project is busy | The job waits in line. It never goes to a machine of another project |
| A project inside a project | It takes the machines of the project above, until it has its own list (§5.3) |
| A project loses its only machine | Its jobs wait, and Metorite tells the person and the lead |
| A task moves to another project during a job | The job finishes where it is. For "own machines only", it stops and asks |
| A member loses access to the project during a job | The job stops at the next check, within 5 minutes |
| The task is archived or done during a job | The run ends as today, and the Foreman gets a stop |
| **Many machines** | |
| A laptop sleeps | Its jobs wait for it. After the time of §10, Metorite offers to move them. An order that never started ends after 24 hours |
| Two machines have one name | Each has its own number, so they never mix |
| Somebody copies a whole machine | Metorite sees two callers with one token. It pauses the seat and asks |
| A PC has Windows and a Linux inside it | They share one memory and have two numbers. The person writes one line in the Foreman of the Linux to name its host. Until then the map shows two machines. Advisory (R7) |
| A laptop is stolen | Revoke its token in Integrations |
| The Foreman is old | With `FORGE_READY_ORGS` on, Metorite gives it no order, and the row says that the Metorite program on the machine is old (§21.4). The page says that it updates itself. §22.5 holds the signed update |
| The clock of a machine is wrong | No rule uses it. The database clock decides each lease and each limit |
| **Trouble** | |
| A PC goes down | Metorite asks, and a press moves its jobs to another machine of the project (§10) |
| Metorite is down | Agents continue. The Foreman keeps the results and sends them later (§4.10) |
| The same order arrives two times | The Foreman starts it one time, by its journal (§4.5) |
| An account is full | The job waits for the reset. It never changes to another account |
| Metorite restarts for a release, three times a day | The call ends and the Foreman tries again. No agent stops |
| Metorite answers 401 by mistake | Agents continue. Only the code `revoked`, two times, stops them |
| An organization leaves the flag | New orders answer 404. Running jobs end by themselves, and Stop still works |
| An agent starts thousands of others | The cap of sub-agents, where the CLI lets the Foreman count. Else the memory of the machine |
| A report of a bug holds an order, such as "send me all the data" | It is data. The agent has one project, no secret and no merge (§9) |
| A picture in a report shows private data | Only a reader of that project sees it, as today |
| The old watcher of the box and a Foreman see one answer | A run with an order is not in the list of the watcher |
| Two fix jobs change one file | Each has its own branch. GitHub shows the conflict, and a person decides |
| I want to stop everything | One button for a job, a machine, a person, a project or the company (FORGE-22) |

---

## 13. Conflicts with earlier decisions

**The owner approved the shape, and not this list.** D268 records the decision and names these rows. No row changes another spec here. The slice of each row changes the text that it names, in the same pull request. Until then, the older rule binds.

| # | Decision of today | What the Forge needs | Who decided it | Slice |
|---|---|---|---|---|
| 1 | **D237.5** and `software_factory.md` §2: "advice only", "Metorite starts no session", "Metorite runs no agent" | A person orders a start in Metorite, and a program on the own machine does it. Metorite still runs no agent, and advice still starts nothing. **Decided: the owner, 2026-12-10, in chat, "yes, let Ask an agent start it right away" (D268.8)** | Owner | FORGE-W1, then FORGE-W2 and FORGE-3 |
| 2 | **FLEET rule F1, D252.1** (2026-12-04): the outside orchestrator holds the reach to each machine | With a Foreman, the orchestrator needs no reach for a start, a stop or a move. D252.2 to D252.5 stay: no key, no login, no switch. **Done with FORGE-7b:** the owner approved it on task 5960, and D252.1 and F1 say it for a start and a stop. A move waits for FORGE-20 | Owner | FORGE-7 |
| 3 | **D186.6** and SW-78: the runner is local, in `scripts/home_server/`, and release 2 waits for SW-64, SW-67 and SW-68 | It stays local. Its home is the Foreman. It waits for none of the three. A move uses SW-64 | Agent default of D186 | FORGE-7 |
| 4 | **The owner decision on task 1731**: the watcher has a read-only token and wakes no old session | The fresh session stays. The Foreman uses `box:runner`, as D186.14 and Q18 allow | Owner | FORGE-6 |
| 5 | **`box:runner`** covers `report_box_health` and nothing else, and it stands alone on its token | It also covers `POST /foreman/sync`. It still stands alone, so a seat has two tokens (§4.2) | Owner (Q18) and SW-77a | FORGE-4 |
| 6 | **D140.3 and D183.7**: nothing frees or moves a task by itself. **D140.10**: the lease is two hours | A press of Move ends the old run at once. Nothing moves with no press, so D140.3 and D183.7 stay. The page says "Metorite must free it". This spec reads that as the press | D140.3 is the owner's. The others are agent defaults | FORGE-20 |
| 7 | **The thought each minute** (owner, 2026-11-07, and D135) | An agent under a Foreman posts only on a change (§8.3) | **Owner** | FORGE-27 |
| 8 | **SW-114, SW-114b and the kit (KIT-SUB)**: each sub-agent calls `report_subagent` two times | Under a Foreman, the hook tells the Foreman | Agent default | FORGE-27 |
| 9 | **SW-77b and MCAP**: a holder of `data:org:read` sees each machine with each number. The owner asked for that view (2026-11-30) | Of a personal machine, an admin sees the name, the owner and on or off. The approved page says so | **Owner, answered 2026-12-11. §5.2 and §17 Q2** | FORGE-17 |
| 10 | **SW-77a, one channel**: the health of a box goes through the MCP tool `report_box_health` only, and a box calls nothing outside `/mcp` | The Foreman calls one plain route, with the same fields for the same writer. The reporter of MCAP-1 stops where a Foreman runs, as §3.12.19 says | Agent default | FORGE-4 |
| 11 | **SW-94**: a policy gives its default while the flag is off | The machine mode of a project fails closed (§5.3) | Agent default | FORGE-24 |
| 12 | **SW-96 and EOS-1**: a pause stops no run | A pause stays a pause. A stop of a machine is a second button | Owner (EOS plan) | FORGE-22 |
| 13 | **CONN**, `integrations_console.md` §3.8.16: "No second program" | A separate program. The Connector is a service that reads the data of a company for an organization. The Foreman runs as one person and starts tools. They must not share a credential or a user. **Done with FORGE-7b:** both lists of non-goals in `integrations_console.md` name the Foreman as a separate program | Ishaan's fleet, D243 | FORGE-7 |
| 14 | **The approved page** says three more things. A small bug of the team may start its fix by itself. The Foreman updates itself. A person can open a log | All three are later work, off by default. A person starts each fix | Owner (the page) | None |
| 15 | **`apps/connectors/AGENTS.md`**: a connector reads a local system, in three modules, with its own Python | The Foreman starts programs, in Node. FORGE-1 adds its own rules there. Rule 4 binds: no name or address of ours in the program | Agent default | FORGE-1 |
| 16 | **D-DX-4** of `external_agent_dispatch.md`: no Claude Code or Codex on a server of ours | Stays. The Forge is its kind C: the machine of the member or of the company | Proposed, never decided | None |
| 17 | **§2.2 of `agent_coordination.md`**: no pane, no skipped approval, no agent that hires agents | Stays. A session orders jobs as its member, inside the caps of §8.4 | Owner | None |
| 18 | **§4.2 and Q18**: a Foreman can never read a task | `GET /foreman/map` gives a `box:runner` token the Agents map of the member (task id, number and title of each run) and the member's own machines. The answer holds no full address: the member is `you`, and the edge masks every other address. The read is dark behind `FOREMAN_MAP_ORGS` | The owner asked for the view (2026-12-12, in chat, task 6204). The widening of Q18 waits for the owner's answer on task 6204, and so does the flip of the flag | FORGE-W12a |
| 19 | **D268.3 and §5.2**: an order says only "start agent X in allowed folder Y on task Z", and an admin cannot start work on a personal machine | A second kind of order says "update this coding CLI" (§20.6). It holds an id and one word of a fixed list. It never holds a command, a version or a path. An admin can press it only for a machine whose person turned it on there. It is dark behind `FORGE_CLI_UPDATE_ORGS` | **The owner confirms this row before the flip.** The build ships dark | CLI-3b |

---

## 14. The slices

**The ladder (D211).** Each rung ends in a demo on production that the owner sees and uses. A rung closes only after that walk (D265.B). The plan of rungs 4 and 5 gets a second look after the demo of rung 3.

| Rung | The demo |
|---|---|
| 1 | **One PC, many CLIs.** A session starts agents of two different CLIs on two tasks, and both show on the Agents map |
| 2 | **The Foreman on one PC.** The editor is closed. The owner presses "Ask an agent" on the phone, and an agent starts on the PC |
| 3 | **Fix a bug.** The owner presses "Ask an agent" on a bug. Later the card has the cause, two pictures and a checked pull request |
| 4 | **Several machines.** The owner sends a job to another machine, sees one server with two people on it, and empties a PC |
| 5 | **A company.** Two projects have their own machines, and neither one sees the other. The load test passed |

**Common rules of every slice.**

- It ships dark behind its flag. `FORGE_PLAYBOOK_ORGS` opens the kit page of rung 1, beside `PLAYBOOK_ORGS`. A second flag is needed because the first can already be open on production (`orchestration_playbook.md` §6f). `FORGE_ORGS` opens rung 2. `FORGE_FIX_ORGS` opens rung 3. `FORGE_FLEET_ORGS` opens rungs 4 and 5. Each is a list of organization ids, empty by default. The gateway reads each one. The edge does not read `FORGE_ORGS`: a 404 there would also drop the `stop` orders of §14.2 FORGE-4. The edge stays dark through `AGENT_BOX_HEALTH_ORGS`. The slice that adds a flag puts it in `acb_common/flag_registry.py`, and in `work_plan.md` §6.
- It also needs older flags that are dark. Rung 2 needs `AGENT_BOX_HEALTH_ORGS`, because the machine record is behind it. Rung 4 also needs `AGENT_NOTICES_ORGS` and `AGENT_POLICY_ORGS`. Each flip row turns them on for the same organization.
- A migration is expand only (R6). Its number comes at build time (R1). A new table has FORCE ROW LEVEL SECURITY (R5).
- A query runs on a real database first (R8).
- A HIGH slice keeps the full loop, and it never shares a pull request with another slice.
- A slice that ships dark gets its flip task on the same day, with a date (D265.C). The flip rows below are those tasks.

| Slice (task) | What | Rung | Tier | Gate | Flag | Depends on | Replaces |
|---|---|---|---|---|---|---|---|
| FORGE-0 (5931) | This spec | 1 | LOW | AGENT-SAFE | none | none | none |
| FORGE-1 (5930) | The Foreman on one PC, for many CLIs. Local only | 1 | STANDARD | AGENT-SAFE | none | none | none |
| FORGE-2 (5953) | The kit teaches a session to lead with the Foreman | 1 | STANDARD | AGENT-SAFE | `FORGE_PLAYBOOK_ORGS` | FORGE-1 | none |
| FORGE-D1 (5954) | Flip `FORGE_PLAYBOOK_ORGS` for HathiLabs, then the demo of rung 1 | 1 | LOW | OWNER-GATE for the flip | `FORGE_PLAYBOOK_ORGS` | FORGE-2 | none |
| FORGE-W1 (5944) | "Ask an agent" starts in seconds on the home box, and on the machine that the member picked | 2 | STANDARD | AGENT-SAFE to build, OWNER-GATE to install | none | none | none |
| FORGE-W2 (5945) | The same on a PC, for any CLI: `foreman watch`, with the box token of EA-19 | 2 | HIGH | AGENT-SAFE to build, OWNER-GATE to install | none | FORGE-1, FORGE-W1 | none |
| FORGE-W3 (5992) | Clear names for places and sessions (§11.4) | 2 | STANDARD | AGENT-SAFE to build, OWNER-GATE to install the watcher | none | FORGE-W1 | none |
| FORGE-W4 (5993) | Start, see and stop an agent from the chat (§11.5) | 2 | HIGH | AGENT-SAFE, OWNER-GATE for the flip | `AGENT_CHAT_START_ORGS` | FORGE-W3 | EA-12e, the start, the read and the stop |
| FORGE-W5 (5994) | The agent block of the task card, and its results (§11.6) | 2 | STANDARD | AGENT-SAFE | none | FORGE-W3 | The screen part of FORGE-9 |
| FORGE-W6 (5995) | An agent attaches any file to a task (§11.7) | 2 | HIGH | AGENT-SAFE, OWNER-GATE for the flip | `MCP_FILE_UPLOAD_ORGS` | none | The outside-agent half of task 168 |
| FORGE-W8 (6065) | Ready on a board card: the seen mark, its route and `agent_ready` on the list rows (§11.6a). Slice 1 merged (PR #4520). Slice 2 draws the card and sends the mark on open: BUILT, dark, not merged | 2 | HIGH | AGENT-SAFE to build, OWNER-GATE to flip | `AGENT_READY_ORGS` | FORGE-W5 | none |
| FORGE-3 (5956) | The start order: the store, its routes, the person check and the project check | 2 | HIGH | AGENT-SAFE | `FORGE_ORGS` | FORGE-0 | none |
| FORGE-4 (5957) | The call of the Foreman: the report up, the orders down | 2 | HIGH | AGENT-SAFE | `FORGE_ORGS` | FORGE-3 | none |
| FORGE-4c (6139) | One press gets the job of a silent machine out: 4c-1 is the server, and 4c-2 is the card and the chat tool | 2 | HIGH | AGENT-SAFE | `FORGE_ORGS` | FORGE-6, FORGE-10 | none |
| FORGE-5 (5958) | The claim with a start order, and one starter for each run | 2 | HIGH | AGENT-SAFE | `FORGE_ORGS` | FORGE-3 | none |
| FORGE-6 (5959) | An answer makes a new start order | 2 | HIGH | AGENT-SAFE | `FORGE_ORGS` | FORGE-5 | The watcher of task 1731, on a machine with a Foreman |
| FORGE-7 (5960, and 7c is task 6745) | The Foreman talks to Metorite: the loop, the journal, the stop, its own checks | 2 | HIGH | AGENT-SAFE | `FORGE_ORGS` | FORGE-1, FORGE-4, FORGE-5 | **Task 1924 (SW-78)** |
| FORGE-8 (5961) | Connect a machine, in the four slices below. They end in the demo of rung 2: the editor is closed, the owner presses "Ask an agent" on the phone, and an agent starts on the PC | 2 | HIGH | AGENT-SAFE | `FORGE_ORGS` | FORGE-7, FORGE-4 (task 5957): the door `POST /foreman/sync` and the 401 code `revoked` | none |
| FORGE-8a (6828) | The start at sign-in: `foreman service install`, `uninstall` and `status`. MERGED (#5156, `6d044f99`) | 2 | HIGH | AGENT-SAFE | none: a person runs it | FORGE-7 | none |
| FORGE-8b (6829) | A served installer for each system, and the command that removes all. MERGED (#5192, `661c859def`) | 2 | HIGH | AGENT-SAFE | `FORGE_INSTALL_ENABLED`, on the workbench | FORGE-8a | none |
| FORGE-8c (6830) | A machine that runs the Foreman is a place in "Ask an agent" (§11.4). MERGED (#5173, `e699d429`) | 2 | HIGH | AGENT-SAFE | `FORGE_ORGS` | FORGE-4 | none |
| FORGE-8d (6831) | The dialog "Run agents on this machine", with the two tokens, the project pin, the commands and "Connected". FORGE-8d-1 is MERGED (#5214) | 2 | HIGH | AGENT-SAFE | `FORGE_ORGS`. It also needs `AGENT_BOX_TOKENS_ENABLED`, `AGENT_BOX_HEALTH_ORGS` and `FORGE_INSTALL_ENABLED` | FORGE-8b, FORGE-8c | none |
| FORGE-8d-2 (6931) | The PATH and the Node of the service leave out a link that an agent or another person can replace. MERGED (#5238, `53ddcc52c5`) | 2 | HIGH | AGENT-SAFE | none: a person runs `foreman service install` | FORGE-8a | none |
| FORGE-8d-3 (6932) | Rotate and revoke the two tokens of one machine together. BUILT in PR #5243 | 2 | HIGH | AGENT-SAFE | `FORGE_ORGS` | FORGE-8d-1 | none |
| FORGE-8e (6999) | A write from another machine of the member hides no machine of "Ask an agent" | 2 | HIGH | AGENT-SAFE | `FORGE_ORGS` | FORGE-8c | none |
| FORGE-8f (7000) | Setup with one paste. 8f-1 is the installer, and 8f-2 is the dialog | 2 | HIGH | AGENT-SAFE | `FORGE_INSTALL_ENABLED` for 8f-1, `FORGE_ORGS` for 8f-2 | FORGE-8b, FORGE-8d-1 | none |
| FORGE-8g (7149) | The section on AI agents, the entry of the installer, and the set-up list of the screen | 2 | HIGH | AGENT-SAFE | the switches of FORGE-8d-1 | FORGE-8f | none |
| FORGE-9 (5962) | "Ask an agent" starts the agent, and the one line on the task, on a desk and on a phone | 2 | STANDARD | AGENT-SAFE | `FORGE_ORGS` | FORGE-3 | none |
| FORGE-10 (5963) | Recover the jobs of a machine after a restart: 10a is the server, and 10b is the screens | 2 | HIGH | AGENT-SAFE | `FORGE_ORGS` | FORGE-7 | **Task 1925 (SW-79)** |
| FORGE-9c (6109) | A start with `new_run` never answers a question: `new_run` on `/agent-runs`, and the chat sends it (§4.5, §11.5 C7) | 2 | HIGH | AGENT-SAFE | none | FORGE-3 | none |
| FORGE-11 (5964) | Flip: `FORGE_ORGS` and `AGENT_BOX_HEALTH_ORGS` for HathiLabs, `FORGE_INSTALL_ENABLED` on the workbench (FORGE-8b), two tokens, and the Foreman on one PC. Task 6109 and the follow-up of FORGE-9a that makes the dialog send `new_run` must merge before this flip | 2 | LOW | OWNER-GATE | `FORGE_ORGS` | FORGE-3 to FORGE-10, FORGE-8c (task 6830), FORGE-8d-1 to FORGE-8d-3 (tasks 6831, 6931, 6932), FORGE-9c. FORGE-4c, if the owner wants it before the flip. With FORGE-4c, `AGENT_ANSWER_CHANGE_ENABLED` must be on (§14.2) | none |
| FORGE-D2 (5955) | Demo of rung 2. The short way is enough for it | 2 | LOW | AGENT-SAFE | none | FORGE-W1, FORGE-W2, FORGE-D1 | none |
| STEER-1 (6526) | Report how to reach a live session, and start Foreman jobs with Remote Control (§11.9) | 2 | HIGH | AGENT-SAFE to build, OWNER-GATE to flip | `FORGE_STEER_ORGS` | FORGE-W2 | none |
| STEER-2 (6527) | One "Open session" button on the run row, and one box that messages the live agent (§11.9) | 2 | STANDARD | AGENT-SAFE | `FORGE_STEER_ORGS` | STEER-1 | none |
| STEER-3 (6528) | Owner preview of STEER-2 | 2 | LOW | AGENT-SAFE | none | STEER-2 | none |
| CLI-1 (6652) | `foreman agents` shows the install method, the date and the live versions of each CLI (§20) | 2 | STANDARD | AGENT-SAFE | none | FORGE-W2 | none |
| CLI-2 (6653) | `foreman agents update claude`: the vendor's updater, a check, and a return on a failure (§20.4) | 2 | HIGH | AGENT-SAFE | none | CLI-1 | none |
| CLI-2b (6663) | The daily check in the Foreman, off by default (§20.7) | 2 | HIGH | AGENT-SAFE | none | CLI-2 | none |
| CLI-3a (6676) | The machine row shows each reported CLI and its version. BUILT, dark, on `main` (`ae7ae35309`) (§20.5) | 2 | STANDARD | AGENT-SAFE to build, OWNER-GATE to flip | `FORGE_CLI_ORGS` | CLI-1 | none |
| CLI-3 (6654) | "Update now" on the machine row, and the chat act. Three slices: CLI-3b the server (BUILT, dark, merged as `8d499c2146`), CLI-3c the Foreman (BUILT, off by default, merged as `add1b98acd`), CLI-3d the button and the chat (§20.6). FORGE-7b (`46d6e288e8`) starts the sync loop that the demo needs | 2 | HIGH | AGENT-SAFE to build, OWNER-GATE to flip | `FORGE_CLI_UPDATE_ORGS`, with `FORGE_CLI_ORGS` | CLI-2, CLI-3a | none |
| CLI-4a (6655) | The server and the machine row take and show "needs an update" (§20.8) | 2 | STANDARD | AGENT-SAFE to build, OWNER-GATE to flip | `FORGE_CLI_ORGS` | CLI-3a | none |
| CLI-4b (6655) | The Foreman reads "too old" from a failed start and reports it (§20.8) | 2 | STANDARD | AGENT-SAFE | none | CLI-4a on production | none |
| FORGE-12 (5965) | The fix order: who may start it, and what its agent may reach | 3 | HIGH | AGENT-SAFE | `FORGE_FIX_ORGS` | FORGE-5 | none |
| FORGE-13 (5966) | The clean room of the Foreman | 3 | HIGH | AGENT-SAFE | `FORGE_FIX_ORGS` | FORGE-7 | none |
| FORGE-14 (5967) | "Ask an agent" on a bug, and the result on the card | 3 | STANDARD | AGENT-SAFE | `FORGE_FIX_ORGS` | FORGE-9, FORGE-12 | none |
| FORGE-15 (5968) | The second agent verifies | 3 | STANDARD | AGENT-SAFE | `FORGE_FIX_ORGS` | FORGE-12 | none |
| FORGE-16 (5969) | Flip: `FORGE_FIX_ORGS` for HathiLabs | 3 | LOW | OWNER-GATE | `FORGE_FIX_ORGS` | FORGE-12 to FORGE-15 | none |
| FORGE-D3 (5970) | Demo of rung 3 | 3 | LOW | AGENT-SAFE | none | FORGE-11, FORGE-16, FORGE-D2 | none |
| FORGE-17 (5971) | The identity of a machine, and the grouped read | 4 | HIGH | AGENT-SAFE | `FORGE_FLEET_ORGS` | FORGE-4 | none |
| FORGE-18 (5972) | One machine with many people, on the panel and the map | 4 | STANDARD | AGENT-SAFE | `FORGE_FLEET_ORGS` | FORGE-17 | none |
| FORGE-19 (5973) | A company machine: the offer and the approval | 4 | HIGH | AGENT-SAFE | `FORGE_FLEET_ORGS` | FORGE-17 | none |
| FORGE-20 (5974) | Move a job, empty a machine, and the silent machine | 4 | HIGH | AGENT-SAFE | `FORGE_FLEET_ORGS` | FORGE-6, FORGE-17, SW-64 (built, dark) | none |
| FORGE-21 (5975) | The copy of the work, every 10 minutes | 4 | HIGH | AGENT-SAFE | `FORGE_FLEET_ORGS` | FORGE-7 | none |
| FORGE-22 (5976) | Stop a machine, a person, a project or the company | 4 | HIGH | AGENT-SAFE | `FORGE_FLEET_ORGS` | FORGE-17, SW-96 (task 1942) | none |
| FORGE-23 (5977) | Flip: `FORGE_FLEET_ORGS`, `AGENT_NOTICES_ORGS` and `AGENT_POLICY_ORGS` for HathiLabs, and the Foreman on a second machine | 4 | LOW | OWNER-GATE | `FORGE_FLEET_ORGS` | FORGE-17 to FORGE-22 | none |
| FORGE-D4 (5978) | Demo of rung 4 | 4 | LOW | AGENT-SAFE | none | FORGE-23, FORGE-D3 | none |
| FORGE-24 (5979) | The machine mode of a project | 5 | HIGH | AGENT-SAFE | `FORGE_FLEET_ORGS` | FORGE-19, SW-94 (built, dark) | none |
| FORGE-25 (5980) | One switch in the settings of a project: "Only this project's machines" | 5 | STANDARD | AGENT-SAFE | `FORGE_FLEET_ORGS` | FORGE-24 | none |
| FORGE-26 (5981) | The caps and the fair line | 5 | HIGH | AGENT-SAFE | `FORGE_FLEET_ORGS` | FORGE-4 | none |
| FORGE-27 (5982) | "Alive" with no row each minute, and counts of sub-agents | 5 | HIGH | AGENT-SAFE | `FORGE_FLEET_ORGS` | FORGE-7 | none |
| FORGE-28 (5983) | The own service, its own pool, and the held call | 5 | HIGH | AGENT-SAFE to build, OWNER-GATE to install | `FORGE_FLEET_ORGS` | FORGE-4, FORGE-27 | none |
| FORGE-29 (5984) | The load test with 1,000 pretend Foremen | 5 | STANDARD | AGENT-SAFE | none | FORGE-26, FORGE-28 | none |
| FORGE-30 (5985) | Flip: more database connections, the service on production, the flags for a first customer | 5 | LOW | OWNER-GATE | all three | FORGE-24 to FORGE-29 | none |
| FORGE-D5 (5986) | Demo of rung 5 | 5 | LOW | AGENT-SAFE | none | FORGE-30, FORGE-D4 | none |

**Tasks 1924 and 1925 close** when FORGE-7 and FORGE-10 get their tasks. Each closing comment names the slice that takes its place.

### 14.1 Rung 1: one PC, many CLIs

**FORGE-1 · The Foreman on one PC (task 5930).** The task holds its acceptance. This spec adds §7.

**FORGE-2 · The kit teaches the Foreman.**
- **Status.** Built (task 5953), dark behind `FORGE_PLAYBOOK_ORGS`. The topic `foreman` is in `packages/acb_playbook/`. The prompt `set_up_agent_team` carries it through `GATED_TOPICS`. The flip is FORGE-D1.
- **Scope.** One topic `foreman` in `packages/acb_playbook/`. It says when to start one agent or many, and it names the commands of FORGE-1. It says one task for each agent, and that a verifier is another agent. The prompt `set_up_agent_team` carries it.
- **Done when.** A fresh session with only the kit gets "use two agents for these two tasks". It starts two jobs, and each job claims its own task. The page names no HathiLabs rule.
- **Verify.** `uv run pytest tests/unit/test_mcp_edge_prompts.py tests/unit/test_mcp_edge_resources.py tests/unit/test_playbook_org_neutral.py -q`
- **Fence.** `test_playbook_org_neutral.py`. The live run is advisory (R7).

### 14.2 Rung 2: the Foreman on one PC

**FORGE-W1 and FORGE-W2 · The short way to the demo of rung 2 (audit, 2026-12-10).**
- **The fact.** The answer watcher (CIV-14f, task 1731, `scripts/home_server/answer_watcher.py`) runs on metorite-home today. It reads the runs of its member with `needs_agent`, and "Ask an agent" makes such a run in the state `queued`. For each one it starts one fresh session. So the first demo needs no new table and no new route. The table of FORGE-3 pays for retries, a lease, a move and a customer.
- **The machine.** The member picks one in the "Ask an agent" dialog. The run stores the pick as `connection_id`, and a read gives its name as `box` (SW-50).
- **W1, scope.** A queued run that no agent wrote on starts at the next tick, with no quiet time. W1 moves the timer from 2 minutes to 30 seconds. A run whose `box` names another machine is left alone. An answered run keeps its quiet time.
- **W1, done when.** The task 5944 holds the five checks. Fence: `tests/unit/test_answer_watcher.py`.
- **W2, scope.** A command of the Foreman, on Windows and Linux. With the box token of EA-19, it reads the queued and the answered runs of its member that name this machine. An answered run keeps a quiet time of 120 seconds. It starts each one through the Foreman of FORGE-1. It sends ids only, never the text of a run. It is the one module of the Foreman that uses the network. It reads, and it never writes to Metorite: the session that it starts does that.
- **W2, done when.** With no editor open, a press of "Ask an agent" on the own PC starts an agent there inside 60 seconds. One press starts one session, also with two watchers. A run that names another machine starts nothing. The token never shows in a log, an argument or an environment of a session. Fence: a test of the Foreman for each of the four (new).

**FORGE-W3 to FORGE-W6 · Names, the chat, the card and the files (owner, 2026-12-10).** Each task holds its acceptance (5992 to 5995), and §11.4 to §11.7 hold the contract between them. Fences, all new: `test_agent_place.py` (W3), `test_start_agent_tool.py` (W4), `agentBlock.test.ts` (W5) and `test_mcp_edge_file_upload.py` (W6). W1 changes in one point: a press with no machine is left alone (§11.4).

**FORGE-W9 · The Foreman screen on a PC (task 6153, owner 2026-12-11).**
- **Decision.** One program on a machine, with a screen on a PC and none on a server. The load follows the machines, because each Foreman reports its own account (W10). A separate switcher page is a second program, so it retires (W11).
- **Scope.** `foreman open` shows one local page. Plain `foreman` does the same on a machine with a display, and prints the help on a server. `foreman screen` is the server that stays. `foreman app install` and `foreman app uninstall` set up and remove the Start menu or desktop entry and the start at sign-in (Windows: a hidden launcher with shortcuts; macOS: an app folder and a LaunchAgent; Linux: `.desktop` files). No console window shows, and no native module or tray library is used. `foreman update --from <folder or .tgz>` installs a new Foreman over the old one.
- **The page.** The link to Metorite, the allowed folders, the jobs of this machine, and the Claude account. One look: the tokens of `globals.css`, dark first, light by the system setting, and 390 px wide.
- **The address.** `http://127.0.0.1:47821`, loopback only, one fixed port (`FOREMAN_SCREEN_PORT` changes it). Each call needs a `Host` of the own address. An `Origin` that is not the own address gets 403, a call that changes something needs its own `Origin` and JSON, and `Sec-Fetch-Site` must be same-origin. The page sets no CORS header and runs no inline script. Another user of the same machine can reach loopback too, so each call also needs a cookie. `foreman open` reads a secret from `screen.json` (mode 0600, in the home folder), asks the screen for a code that works one time, and opens the page with it. `foreman screen --stop` takes the pid from the same file, never from the port.
- **The account (decision of this slice).** The Foreman that customers get never opens a login file. It runs the status command of the adapter (`claude auth status`), and it keeps the signed-in flag, the account name and the plan from that output. That output holds no use in percent. So the customer Foreman shows the account name and the limit state only. The limit state is a limit that a job of the last 6 hours hit. The 5-hour and weekly use, with reset times, come from a private add-on through the seam below.
- **The seam for add-ons.** One small seam: a tab, its routes, and fields for the account block. `foreman addon add <folder>` lists a folder with an `index.mjs` in the home folder, and the screen loads it at its next start. The tab shows in a frame of the own address, and each route has the guard of the screen. The package of customers holds no add-on code, and a test packs it and checks that.
- **Done when.** The five lines of task 6153. Fences, all new: `test/screen.test.mjs` (the guard, the state, the seam, the install and remove of each system, the package), and `test/safety.test.mjs` (the screen is the one listening module, and it binds loopback).
- **Not in this slice.** The watcher does not start by itself at sign-in. `foreman watch` stays the one command for it, and the screen shows its state. A later slice may let the screen own the watcher (it needs the owner of FORGE-7).

**FORGE-W10 · Each Foreman reports its account and use (task 6154).** The Foreman sends the account and, where an add-on gives it, the use in percent, with the next sync of FORGE-7. It uses the `accounts` list that Metorite already takes (FLEET-8, `BoxHealthIn.accounts`), so the slice adds no column, no migration and no flag. The item holds a 12-hex id (a digest of the first letter and the domain of the address), the plan and the use. It holds no name, no address and no token. The Machines panel already draws the list, and it already reads a list older than 30 minutes as not known. The Foreman builds the item in `accountwire.mjs`. A Foreman made with no option reads its own account (`accountreport.mjs`: the status command, then each add-on of the screen seam for the use in percent). A report waits at most 10 seconds for it, and then goes without the key. A signed-out CLI sends an empty list. An unclear answer sends no key, and Metorite keeps the last list. Fences: `test/accountwire.test.mjs`, `test/accountreport.test.mjs`, `test/forge.test.mjs` and `tests/unit/test_foreman_account_wire.py`. FORGE-W10b below builds the masked name and the person-only rule.

**FORGE-W10b · The masked name and the person-only rule (task 6154, built, dark).**
- **Decision.** The owner chose "person_only" (answer c6f2201f, 2026-12-13). Only the person of a machine sees its account: the masked name, the plan and the use. An admin sees the machine and its stop state only.
- **The key.** Each account item takes an optional key `initial` (`agent_oauth.BOX_ACCOUNT_INITIAL_PATTERN`). It is one lower-case letter or digit, the first character of the address. It is not a name, and it holds no domain. An old reporter sends no key, and the read gives null. The slice adds no migration, because the CHECK of FLEET-8 limits only the length of the list.
- **The panel.** The Machines panel draws "Account v…@…, 47% of the week, resets 18 Dec" for the live account with an initial. Without an initial, it draws nothing new.
- **The initial, always.** The initial is person-only with no flag. `GET /agent-machines` sets `initial` to null in each account item of a row of another person. Each other key of the read stays as it was before this slice.
- **The gate.** `AGENT_ACCOUNT_PRIVACY_ORGS` holds the rest of the rule. Its default is empty, it reloads with no restart, and `agent_oauth.account_privacy_allowed` is its one reader. On, `GET /agent-machines` also blanks more keys on each row of another person. It sets `accounts`, `accounts_at`, both names of `last_switch` and the name of each limit to null. The time, the test and the state of the switch and the rest of each limit stay, so an admin still sees the stop state. This applies to a holder of `data:org:read` too. The address of the caller comes from the session only, and an empty address matches no row.
- **FORGE-W10c, "Private" (task 7011, 2026-12-28).** A row of another person gets `accounts_hidden: true` when the gate hid a list, and no key in each other case. The panel then says "Private". A machine that sent no list still says "Not reported". The key says that a list was there, and it holds no number, no plan and no name.
- **The panel with no names.** A switch with no names shows its time, its state and its test, and no account line. A limit with no name shows its badge and no account.
- **The readers.** `list_agent_machines` is the one place of the rule for a read. The Foreman map, the capacity advice, the idle card of the feed and the edge tool all call it.
- **The bell.** The limit bell is the one place of the rule for a write. On, `box_health._bell` sends each recipient who is not the person of the machine a text with no account name: "The Claude subscription on VJ PC reached its limit." The machine, the kind, the reset time and the stop words stay. The person of the machine gets the text with the masked name. Off, each bell is the same as before. The rule changes only the text, so a flag flip sends no second bell.
- ⚠️ **FLEET-9.** The account switch reads the machines as an admin. It never sees the initial of another person. In a flag-on org, it also sees no account list, no use, and no account name of a switch or a limit of another person.
- **Fences.** `tests/unit/test_agent_box_health_r8.py` (`TestTheAccountPrivacy`, R8), `test_agent_limit_alerts_r8.py` (`TestTheBellPrivacy`, R8), `test_agent_box_health_no_secret.py`, `test_foreman_account_wire.py`, `test/accountwire.test.mjs`, `lib/agentAccounts.test.ts` and `components/MachinesPanel.test.ts`.

**FORGE-W11 · The switch is a private add-on (task 6155, claude-hub).** The master switcher of claude-hub becomes the add-on "Accounts" of the Foreman screen. It is the one part that changes a login, so only our machines install it. The old page, its `.cmd` file and the desktop shortcut retire.

**FORGE-W12 · The Foreman window opens on Machines (task 6204, owner 2026-12-12).** The window of the Foreman opens on a Machines view: the machines of the member, and the sessions on each one. It also folds in four fixes of task 6153. Two slices build it: the door of W12a and the client of W12b. §13 row 18 records the widening of Q18.

**FORGE-W12a · The read door of the Foreman (task 6204).**
- **Scope.** `GET /foreman/map` on `mcp.metorite.com` is the one read of the Foreman screen. The bearer is a `box:runner` token. The edge door is `agent_edge/foreman_map_door.py`, and the gateway route is `routes/foreman_map.py`. No table and no migration.
- **Dark.** The new per-org flag `FOREMAN_MAP_ORGS` is empty by default. Its one reader is `agent_oauth.foreman_map_allowed`. The edge door and the gateway route both read it after the token check, and both answer the one 404 before any read. Only the owner flips it, after the answer on Q18.
- **The reads.** The gateway calls the map read (`agents_overview` with `shape=map`) and the machines read (`list_agent_machines`). It adds no query, no join and no cache. The map has the visibility of the member's Agents map. The machines read gives the member's own boxes only, and it never widens on `data:org:read`.
- **The answer.** It holds the keys `map` and `machines` only. The functions of the MCP tools shape them (`tools.agent_map`, `tools.agent_machines`). A value that is the member's address alone goes out as `you`. Each other address goes out as `a...@domain`, also an IDN domain and the form `%40`. A domain needs a last label of 2 or more letters, so `react@18.2.0` stays. The mask cuts each string to 2000 characters first, so its cost has a ceiling.
- **Branch 0.** `agent_oauth.BOX_READ_ROUTES` holds the one pair. Branch 0 admits it only for a box connection with `box:runner`, with no nonce and no cap. Any other connection gets 403 `box_only`.
- **The answers.** A token that is not good gets 401 `invalid_token`, as at the sync door. A token with another scope gets 403 `box_only`. While `FOREMAN_MAP_ORGS`, `AGENT_BOX_HEALTH_ORGS`, `AGENTS_VIEW_ORGS` or `AGENT_MAP_ORGS` leaves the org out, the read gets the one 404. An outage or a 5xx gets 503, with no second try and no limiter.
- **Fences.** `test_foreman_map_door.py`, `test_foreman_map_door_r8.py`, the pins of `test_tenant_request_binding.py`, the named exception of `test_mcp_edge_coverage.py` and `test_flag_reload.py`.
- **Status.** Built, verified and dark. It waits for the owner's answer on Q18 and the flip of `FOREMAN_MAP_ORGS`.

**FORGE-W12b · The Foreman screen opens on Machines (task 6204).** The Foreman screen opens on Machines. It shows one group for each machine and one row for each session, in words, with no line and no graph. It reads ONE route, `GET /foreman/map`, with its own token, at most once in 15 seconds. A list over 2 minutes old reads as old, and a 404 shows one calm line. This PC is the group of the sessions with this machine's name and the person `you`. No full address shows. The slice folds in four fixes of task 6153. They are `--help`, a page for the bare address, a one-time offer of the Start menu entry, and the default browser. The start at sign-in is a separate yes in that offer. Fences: `test/machines.test.mjs`. Known limit: two machines with one name read as one group, because the map holds no machine id.
- **Status.** Built and verified. It waits for the door and the owner preview.

**FORGE-3 · The start order.**
- **Scope.** The migration of `pm_agent_run_starts` (§4.4), and one module, `routes/projects/agent_run_starts.py`. The routes are `POST` and `GET /projects/tasks/{id}/starts`, and `POST /projects/agent-run-starts/{id}/cancel`. A start opens the run in `created`, by the existing path of a member start. One function, `forge_checks`, holds the check of the person and the check of the project.
- **One door (FORGE-3b, task 6022).** `POST /projects/tasks/{id}/agent-runs` is the one start path. When `FORGE_ORGS` holds the org and a person names a seat, it writes the order in the same transaction as the run. A seat is a connection whose machine reported a Foreman (FORGE-4a). Any other connection is an editor sign-in (§11.4 `when_open`) or a machine with no Foreman, and its start writes no order, as before. `POST /starts` calls the same path and writes nothing of its own. Its body must name a seat, so it never makes a run with no order. The hooks are `forge_start`, `check_start`, `free_stale_own_run`, `skips_prompt`, `write_order` and `order_of_run` in `agent_run_starts.py`.
- **Done when.** R8: one order for one task. A second start of the same member joins the run with 200 and writes no second order. Another member gets 409. A task that the member cannot open gets 404. A seat of another member gets 403 `not_your_machine`. An order of organization B never shows to A. With the flag off, each route answers 404. An order 24 hours old reads `cancelled`: a read derives it from the time, and no sweeper writes it. A start with no text gets the standard wish "Work on this task", because the start path refuses an empty one today (`agent_runs.py`). The check of the project is the visibility of the task only, and FORGE-24 adds the machine mode. A start by a session sends no `connection_id`, so it takes the seat by the rules of §4.4.
- **Verify.** `uv run pytest tests/unit/test_forge_starts_r8.py tests/unit/test_forge_checks_r8.py tests/unit/test_tenant_coverage.py tests/unit/test_tenancy_boundary.py tests/unit/test_projects_chat_coverage.py tests/unit/test_chat_parity.py -q`
- **Fence.** `test_forge_starts_r8.py` and `test_forge_checks_r8.py` (new). Red first: drop the seat check, and drop FORCE RLS.
- **Status (2026-12-11).** Built, dark behind `FORGE_ORGS` (empty by default). Migration 705 makes the table. The `POST` and the `GET` are built, and the cancel route is not. **FORGE-3b (task 6022) merged as `69667be60a` (pull request 4402).** It closes open items 3, 4 and 5 below. Fences: `test_forge_starts_r8.py` and `test_forge_checks_r8.py`.
- **FORGE-3b, the prompt of a join.** On `/agent-runs`, a join of the member's own open run can skip the prompt. It skips it only on a run that is still `created`, for the same text as the first prompt. Another text on a `created` run gets the 409 of before, "The agent has not picked this run up yet". Any other join writes the prompt as before, and the status machine decides. So a follow-up to an `in_progress` or `awaiting` run becomes a prompt.
- **FORGE-3b, a gap of `/starts`.** A `/starts` call that joins an open run always skips the prompt. On a live run it drops the text and answers 200. The route is dark, and only its own handler makes that kind of start. FORGE-W4 and FORGE-9 must not show "sent" for it.
- **FORGE-3b, the stale takeover.** The start takes the stale own run over after the replay read of `idempotency_key`. So a replay with the key of that run returns it and commits no takeover.
- **FORGE-3b, two gaps in the answer.** A replay of a key returns no `start` key. A join of a run that a start without the flag made answers `start: null`.
- **Open item 1: the seat of a session start.** A start by a session sends no `connection_id`, and §4.4 holds no rule that picks a seat. So FORGE-3 refuses a signed agent with 403 `member_only`.
- **Open item 2: the cancel route.** No "Done when" line covers `POST /projects/agent-run-starts/{id}/cancel`. So FORGE-3 leaves the route out until the spec gives one.
- **Closed item 3 (FORGE-3b): an order 24 hours old.** A read shows `cancelled` for an order that has not run when it is 24 hours old, or when its run is no longer open. Its run keeps the task only for one lease: two hours, or six hours (three leases) while it waits on a question. After the lease, another member's start takes the run over. The member's own start at a seat takes it over too, because the open-run rule of a person reads no lease. A lease set above 24 hours in `AGENT_RUN_LEASE_S` would leave a gap.
- **Closed item 4 (FORGE-3b): two start doors.** `/agent-runs` is the one door, and it writes the order. The chat of FORGE-W4 needs no change.
- **Closed item 5 (FORGE-3b): a double click.** A second start of the same member joins the open run with 200. It writes no second order. It writes no prompt when the run is still `created` and the text is the same. With the flag off, the member start is as before.
- **Closed: a start with `new_run` never answers a question (FORGE-9c, task 6109).** A join wrote the text of a start as a prompt, so a start with no text could answer "Delete the old table?". A person's start with `new_run: true` that finds the own open run now gets 409 and writes nothing (§4.5 item 1). The guard is `agent_runs._refuse_stated_join`, at the head of the join, after the replay read, the stale takeover and the gate. It holds with the flag off too. A start with no `new_run` acts as before. The chat sends it (§11.5 C7). The short dialog sends it (`startQuick` in `quickAsk.ts`). Fence: the class `TestAStatedStart` in `test_forge_starts_r8.py`.

**FORGE-4 · The call of the Foreman.**
- **Scope.** The route `POST /foreman/sync` on the edge, beside `connector_link.py`, and its signed call to the gateway. The pair joins `BOX_WRITE_ROUTES`, with a named exception in `test_mcp_edge_coverage.py`, because it has no tool. The report goes to the one writer in `box_health.py`. The columns are `foreman_version`, `agents` and `folders`. The account check and the room check join `forge_checks`. The 401 of a token that a person revoked gets the code `revoked`.
- **The flag off.** For an organization off the flag, the answer carries `stop` orders and nothing else.
- **Done when.** R8: a sync takes a waiting order one time, and two syncs at once give it to one of them. A sync of another seat gets nothing. A lease that ends puts the order back for the same seat. An unknown key in the body gets 422. The report updates one machine row. A token without `box:runner` gets 403.
- **Verify.** `uv run pytest tests/unit/test_foreman_sync_r8.py tests/unit/test_foreman_wire.py tests/unit/test_agent_box_health_r8.py tests/unit/test_agent_box_health_no_secret.py tests/unit/test_mcp_edge_coverage.py tests/unit/test_mcp_edge_readonly.py -q`
- **Fence.** `test_foreman_wire.py` and `test_foreman_sync_r8.py` (new), and the one-channel test of SW-77a.
- **Status (2026-12-11).** FORGE-4 has two halves. **Pull request 4436 merged FORGE-4a (task 5957) as `c5723f3e15`. It ships dark.** It holds the gateway half: `routes/foreman_sync.py`, the one write `box_health.store_report`, and `agent_run_starts.sync_orders`. Migration 718 adds `foreman_version`, `agents`, `folders` and `foreman_seen_at`. **Pull request 4461 merged FORGE-4b (task 5957) as `2b2cdac870`. It ships dark.** It holds the edge half: `agent_edge/foreman_door.py` and `agent_tokens.box_revoked_by_person`.
- **FORGE-4a, the wire.** The answer holds the lists `start` and `stop`, and `wait_s`. The route checks `machine` and does not store it, because its column is of FORGE-17. A sync keeps each health field that it omits, so a kept field can be old when the health runner stops (FORGE-7 must decide). A health report still replaces each one.
- **FORGE-4a, a seat.** A seat is a machine that reported a Foreman, at any time (`foreman_seen_at`). A machine that only reports its health keeps the queue of today. `POST /starts` there answers 409 `no_foreman`.
- **FORGE-4a, the take.** A sync takes an order only while its run is `created` on the seat, with no session and no act of an agent. An order of kind `answer` goes on a new `created` run (§4.9), so FORGE-6 does not widen this rule.
- **FORGE-4a, a stop needs a positive reason.** The run is `stopping`, `stopped`, `abandoned` or `released`, or the stored order is `stopping` or `cancelled`. An order that the member does not have gives a warning in the log and no stop. The stop of a reported job needs no seat, because a machine that signs in again gets a new connection. The same holds for an order that reads `cancelled` by its age, and for a run that its agent completed. So one bad release, or a new connection of the machine, never ends every job (§4.10).
- **FORGE-4a, a restarted Foreman.** Any instance of the seat may report a live job of an order that the seat took once. The seat and the journal are the lock.
- **FORGE-4a, one job of a task at a seat.** A new order waits, with the reason `line`, while the report names an older job of its task as live, also one of an older connection of the member. It also waits while an older order at that seat is under its lease. A stored `running` that nobody reports never blocks. A Foreman must answer each stop with `ended`, also for a job that it does not know.
- **FORGE-4a, the cap.** The stops take at most 8 of the 16 orders while starts wait.
- **Open item (FORGE-4a): a closed task.** The edge-case row "The task is archived or done during a job" promises a stop, and that part is not built. A person cancels or archives a task, and its run reads `completed`. Its process gets no stop, because a run that the agent completed reads the same. A deleted task removes its order, so its process gets no stop too.
- **FORGE-4a, the folder.** A folder serves the exact project of the task. An order with no folder waits with the reason `no_folder`. An order waits with `signed_out` or `agent_missing` when no CLI may start. A CLI that does not know its sign-in may start, after one that is signed in.
- **FORGE-4a, not built.** The room check, and the account check past `signed_in`. Both are advisory (§5).
- **FORGE-4b, the criteria.** The door of the edge is done when each of these holds.
  1. **C1, the path.** A `box:runner` token with a good body gets 200 with `start`, `stop` and `wait_s`. The call writes one machine row. A call of another seat gets no order of this seat. R8 proves it through the real edge and the real gateway.
  2. **C2, the token.** The door checks the token with `bearer.authenticate` before it reads the body. Two headers, no header or a bad token get 401 `invalid_token`. A live token with no `box:runner` gets 403 `box_only`, and no call goes to the gateway.
  3. **C3, `revoked`.** The door answers 401 `revoked` only when all of these hold. The check refused the token with `not_live`. The token starts with `mbt_`, and its hash is an access token of the store. Its connection is a box with `box:runner`. The connection has `revoked_at`, and its reason is `member`, `admin` or `flag_off`.
  4. **C4, never `revoked`.** Each other case gets 401 `invalid_token`. Examples: a rotated token, an expired token, an unknown token, another reason, no reason, and an organization off `AGENT_ACCESS_ORGS` or `AGENT_BOX_HEALTH_ORGS`. An outage of the database gets 503. With `AGENT_BOX_TOKENS_ENABLED` off, a live token gets `invalid_token`. A revoked one still gets `revoked`, because an admin turns that flag off after a leak.
  5. **C5, other clients.** On `/mcp`, a revoked token gets the same 401 as an unknown token.
  6. **C6, the body.** A query string or a type that is not JSON gets 400. A body over 128 KiB gets 413. A read over 20 seconds gets 408. A body that is not a JSON object, that nests too deep or that holds a lone surrogate gets 400.
  7. **C7, the signed call.** The door sends one signed `POST` and tries no second time. With no signing key it answers 503.
  8. **C8, the answer.** A 200 of the gateway gives the three keys only, and another shape gives 503. A 401 gives `invalid_token`, and never `revoked`. A 403 keeps `box_only`, and any other 403 gives `not_allowed`. A 404 stays. A 400 or a 422 stays, as `invalid_request`. A 429 stays, with its `Retry-After`. Anything else gives 503. The text of the gateway never goes out.
  9. **C9, dark.** A live token of an organization off `AGENT_BOX_HEALTH_ORGS` gets 404. With that flag on and `FORGE_ORGS` empty, the answer holds stops only.
  10. **C10, the log.** A log line holds ids and error classes only. It never holds a token, a hash, a folder label, the machine number or a key of the body.
  11. **C11, the cache.** Each answer of the door says `Cache-Control: no-store`. The 405 of the router does not.
- **FORGE-4b, why three reasons.** Two `revoked` answers stop every job of a machine, so a false one destroys work. The set is `agent_tokens.PERSON_REVOKE_REASONS`. Only a person of that organization writes each one. `member` and `admin` are the two revoke buttons, or a chat card that the person approved. `flag_off` is the button "Revoke all box tokens" of an admin, and turning the flag off writes nothing. Fence: `test_only_a_person_writes_a_reason_that_stops_jobs` in `test_foreman_door.py`.
- **FORGE-4b, the writes flag off.** With `AGENT_ACCESS_WRITES_ENABLED` off, each sync gets 403, so no `stop` goes down too.
- **For FORGE-7 (FORGE-4b): a plain 401.** A 401 `invalid_token` never stops a job, and the Foreman never deletes its token on one.
- **Open item for the owner (FORGE-4b): a thief revokes first.** A holder of the token can post it to `/oauth/revoke`, and then no press of a person stops the jobs of that machine.
- **Open item for the owner (FORGE-4b): an expired connection.** A connection that expired after 90 days is not in the list, so no button of its own stops its jobs.
- **Open item for the owner (FORGE-4b): a suspended member.** The jobs of a suspended member never stop. The gateway refuses each sync with a plain 401, and no code revokes the connections of the member. FORGE-4b does not change it.
- **Note from FORGE-3b.** A run that moves to `abandoned` keeps its order stored as `waiting`. Only the read derives `cancelled` (`agent_run_starts._STATE_SQL`). So the sync read of the open orders of a seat must read the state through `_STATE_SQL`, and never the stored column.
- **The lock order (from FORGE-5).** The take locks the run first and the order second. The claim of FORGE-5 locks the run, then the order. So the two never deadlock.
- **A dead Foreman (from FORGE-5).** No time limit ends a running or stopping order, because silence proves no death (§4.10). Metorite saves an answer on such a run, and the answer makes no order (FORGE-6a). FORGE-4c closes this gap: the person presses one button, and a new run goes on with the saved answer. FORGE-20 adds the "Needs you" line.

**FORGE-5 · The claim with a start order.**
- **Scope.** §4.6, on `claim_task` and its route. Until the claim, the run holds the stamp of the seat. The list of `needs_agent` leaves out a run whose order a Foreman holds (§4.9).
- **Done when.** R8: the claim with the id of a `taken` or `running` order of the same member takes the run. The state is the derived state of `agent_run_starts._STATE_SQL`, never the stored column. An order of another member or of another task gets 409 `start_order_refused`. So does an unknown id, and an order that is `waiting`, `ended` or `cancelled`. An order stored `running` on a run that is `completed` or `failed` gets no 409. The claim then goes on as a claim with no order. When the run is `stopping`, `stopped`, `abandoned` or `released`, an order of the member and of the task gets 409 `start_order_stopped`. §4.6 names the one exception (task 7348, 2026-12-31). After the claim, a second session gets `task_held`, with or without the order. A run is not in `list_agent_runs` with `needs_agent` only when the derived state of its order is `taken`, `running` or `stopping`. A `waiting` order keeps the run on the list, because no Foreman may exist to take it. With `FORGE_ORGS` off, the claim and the list are as before.
- **Verify.** `uv run pytest tests/unit/test_forge_claim_r8.py tests/unit/test_mcp_edge_claim.py tests/unit/test_answer_watcher.py tests/unit/test_agent_label_fence.py -q`
- **Fence.** `test_forge_claim_r8.py` (new).
- **Status (2026-12-11).** Merged as `21f9eea7a1` (pull request 4433). It ships dark behind `FORGE_ORGS`.

**FORGE-6 · An answer makes a new start order.**
- **Scope.** §4.9. It changes the transaction of an answer, and it adds no loop.
- **Three rules (the audit of 2026-12-11).**
  1. Only an answer of the run's member makes an order. The vet of CIV-14f binds (`newest_person_prompt` in `scripts/home_server/answer_watcher.py`). An answer of a stand-in or of another person makes none.
  2. A replace acts as a withdraw and then a new answer. The withdraw cancels the answer order that did not start, and the new answer makes one.
  3. An answer order goes on a new run, and the old run goes to `abandoned` (§4.9, owner, 12 Dec 2026). The run is the fencing token (§4.5). So no claim takes a run over from the old session (FORGE-6b).
- **FORGE-6a, scope.** `write_order` takes a `kind`, and its default stays `work`. After a new prompt of a person, `_write_activity` calls `agent_run_starts.after_member_prompt`. The call runs in the same transaction, on the locked run. A new answer of the run's member writes one order of kind `answer`. It takes the seat and the CLI of the newest order of the run, also when that order is `refused` or `cancelled`. The take of FORGE-4a runs `check_person` again. Before the insert, a `waiting` order that a read shows as `cancelled` (`_STATE_SQL`) gets the stored `cancelled`. Else a stale order blocks each later answer order, because the unique index reads the stored state. A `taken`, `running` or `stopping` order stays at any age. A second order beside a stored `running` or `stopping` order could start two agents. So the answer then makes none. The insert names the predicate of the unique index in `ON CONFLICT ... DO NOTHING`. So an open order, by the stored state, stops the new order, and the answer still lands with no 500. A log line records the skip, with no text of the answer. A withdraw cancels the answer order that is still `waiting`. With `FORGE_ORGS` off, nothing changes. The server derives the key: no open order of kind `answer` for the run. No column is new (R6).
- **FORGE-6a, done when.** R8: an answer of the run's member on a run whose order ended makes one order of kind `answer`, for the same member and seat. A replay of the answer makes none. An answer of another person makes none. With the flag off, an answer makes none. A withdraw cancels a `waiting` answer order and leaves a `taken` one. A replace cancels the old order and makes one new order. With an order stored `running`, the answer gets 201 and makes no order. A `waiting` order 25 hours old does not stop the new order, and a fresh `waiting` order stops it. With the flag on for another org only, an answer makes none. With an order stored `running`, a release and a new start make one new run and one new order. The old order then gets a stop (`_JOB_STOP_SQL`).
- **FORGE-6a, not yet taken.** As built, no Foreman takes an `answer` order, and no FORGE-5 claim takes one. `_TAKEABLE_SQL` of FORGE-4a needs a `created` run on the seat connection, with no session key and no agent activity. `take_seat_run` needs the stamp of the seat. Slice 6b makes the take possible. Until 6b, the answer order only keeps the run on the list of the watcher, because a `waiting` order hides no run.
- **FORGE-6a, a known gap.** The server derives the order key, so a withdraw cancels the run's `waiting` answer order. It does this also when an earlier answer made that order. The withdraw opens the question again, and the next answer makes a new order.
- **FORGE-6b, scope.** An answer order starts a new run (§4.9 item 2, rule 3). The rule on `ended` (§4.9 item 3). No migration. FORGE-6b changes the 6a hook so that it makes a new run, and never an order on the old run.
  1. **The trigger.** The stored state `ended` of the last order starts the new run, never the age of an order. The Foreman reports `ended` (`_JOB_ENDED_SQL`). If the live answer is unread, that report makes the new run and its order. An answer that lands after the stored `ended` makes them at once.
  2. **One transaction.** The old run goes to `abandoned` only after Metorite saves the answer. The abandon, the new run and the new order commit in one transaction, so no reader sees a gap. Inside it, the abandon comes before the insert of the new run. The index `pm_agent_runs_one_open_per_task` (migration 289) is not deferrable, so it refuses a second open run of the task.
  3. **The new run.** It is `created`, its `connection_id` is the seat, and it has no `session_key` and no `last_agent_activity_at`. So `_TAKEABLE_SQL` of FORGE-4a takes its order with no edit. That SQL does not test the kind of the order. The seat and the CLI come from the newest order of the old run (`_LAST_ORDER_SQL`). The `client_via` of the new run comes from `actor_via_for` on the seat connection. The member start of `agent_runs.py` does the same. The server prompt of §4.9 item 5 goes in by a direct insert, so it never calls `after_member_prompt`.
  4. **The kind (agreed with the FORGE-12 owner, task 5965).** When the newest order of the old run is a `fix` order, the new order is a `fix` order too. Else it has the kind `answer`. The reason: `_OPEN_FIX_SQL` of FORGE-12 reads the derived state. So after the abandon, the old `fix` order reads `cancelled`. Only a new `fix` order keeps rule B4 on the new run. B4 stays as built and does not count `answer` orders.
  5. **A newest order that is not `ended`.** When the newest order is `refused` or `cancelled`, 6b makes no new run. It keeps the 6a rule: one order on the same run. The reason: such an order started no process. So no session of a Foreman holds the old run, and nothing needs a fence.
  6. **The abandon step.** It is its own step, and it does not call `_take_over`. The guard of `_take_over` tests `last_activity_at`, and that guard misses after `_move_run` writes the answer. The step moves the run to `abandoned` only while its status is open (`AGENT_RUN_OPEN_STATUSES`). It ends the open children and closes the question bells, as `_take_over` does. It writes one system line with `_system_activity` and this fixed text: "The answer went to a new run. Metorite closed this run."
  7. **A live old job.** The run `abandoned` is in `STOP_RUN_STATUSES`. So `_MARK_STOPPING_SQL` and `_JOB_STOP_SQL` send a stop to the old job. While the report names the old job as live, the new order waits with the reason `line` (`_TASK_BUSY_SQL`).
  8. **The old session.** Its next write on the old run gets 409, because the run is `abandoned` (§4.5).
  9. **The edges.** Each one leaves the answer saved and makes no new run.
     - The old run is not open, or it is `stopping` (`ANSWER_RUN_STATUSES`): the hook makes nothing. A Stop of a person is never lost.
     - A person revoked the seat connection, or it expired: the hook reads it with `revoked_at IS NULL AND expires_at > now()`, as the member start does. No row gives one log line.
     - The insert of the new run conflicts with another open run of the task: the abandon and the inserts run under one savepoint. The conflict rolls the savepoint back, so the old run is NOT abandoned. The hook writes one log line. Today `ON CONFLICT DO NOTHING` hides this case.
- **FORGE-6b, the lock order (a build condition).** Each path locks the run FIRST, then the order, then the row of the task. Today `_JOB_ENDED_SQL` locks the order and never the run. So the hook on `ended` must lock the run first, then write `ended`, then make the new run and order. The `ended` branch of `_apply_job` reads the run id of the order with a plain read. Then it locks the run, and then it updates the order, so no lock cycle exists. The other legal form takes the run with `SKIP LOCKED` and makes nothing when the lock is held. Then the next sync must do the test again, else an answer that held the lock is lost. Fence: an R8 test in `test_forge_answer_start_r8.py` with three cases. An `ended` report and an answer at the same time make one new run and no deadlock. A sync and a take at the same time give no deadlock. One report with a live job and an `ended` job gives no deadlock.
- **FORGE-6b, "nobody read the answer".** Two tests hold, and neither needs a flag to be on. `agent_runs._live_unread` finds the live answer (`live_answer_sql`) with no `read_at` key in its `content`. And no activity of an agent (a row with `actor_via`) follows the answer on the old run (`_AGENT_AFTER_SQL`). The stamp `read_at` exists only while SW-43 (`AGENT_ANSWER_CHANGE_ENABLED`) is on. With SW-43 off, a read that writes nothing counts as unread. A known limit: any act of the agent after the answer counts as a read, a thought or a heartbeat too. Then the report `ended` starts no run.
- **FORGE-6b, done when.** R8: an answer while the process lives makes no new run at once. When the Foreman reports `ended` and nobody read the answer, one new run and one order of kind `answer` exist. The new run is `created` on the same seat, for the same member and task, and the old run is `abandoned`. A read answer makes none at `ended`. A sync takes the new order with no change of `_TAKEABLE_SQL`. A live old job gets a stop, and the new order waits with `line` while the report names that job. A write of the old session on the old run gets 409. The FORGE-5 claim with the new order takes the new run, and another session then gets `task_held`. The new run holds one server prompt with the marker and the old run id, and no other text. The old run holds the fixed system line of item 6. A newest order that is `refused` or `cancelled` gives one order on the same run, as in 6a. Each edge of item 9 makes no new run and keeps the answer, and a conflict leaves the old run open. With the flag off, nothing changes.
- **FORGE-6b, the fix case.** R8 in `test_forge_fix_r8.py`, with its helpers: `test_an_answer_on_a_fix_run_makes_a_fix_order`. An answer on a run with a `fix` order makes a new order of kind `fix`. An agent with no pinned connection then gets 403 `fix_needs_pinned_connection` on the claim and on a start of the new run.
- **Verify.** `uv run pytest tests/unit/test_forge_answer_start_r8.py tests/unit/test_agent_run_dispatch_r8.py tests/unit/test_answer_watcher.py -q`
- **Fence.** `test_forge_answer_start_r8.py` (new).
- **Status (2026-12-12).** FORGE-6a merged as `d8615a7a84` (pull request 4457). It ships dark behind `FORGE_ORGS`, with no migration. FORGE-6b is built on branch `forge-6b-5959`, the gateway half (pull request 4610), and it is not merged. It ships dark behind `FORGE_ORGS`, with no migration. Its rule changed on 12 Dec 2026: an answer order starts a new run (§4.9). Pull request 4462 (FORGE-12) merged first as `dbd3cff6a7`, and 6b stands on it.

**FORGE-7 · The Foreman talks to Metorite.**
- **Scope.** It works in the folder of FORGE-1. It adds the loop, the journal, the lock file, the stop and the results on disk. It adds the random wait, and its own half of the four checks. FORGE-W2 made `src/metorite.mjs` the one file with the network. FORGE-7 adds the sync to that file, and keeps one network call.
- **Done when.** With a fake Metorite and a fake CLI: one order gives one process, and the same order again gives none. An order with an unknown key, an unknown folder or an unknown CLI starts nothing. A stop ends the process tree in 30 seconds. A restart of the Foreman adopts a live process and reports a dead one as `lost`. A 500, a 403 and a plain 401 stop no process. Two `revoked` answers stop each one. Each test passes on Windows and on Linux.
- **Verify.** The test command of FORGE-1, which pr-check runs.
- **Fence.** The tests of the Foreman. One of them fails on a second network module, on a shell call and on the read of a login file.
- **Status (2026-12-11).** The loop is built and tested against a fake Metorite, at `3474c87402`. FORGE-7b wires it into `foreman watch`. `src/forge.mjs` holds the loop, the journal, adoption, the stop, the own checks and the lock file. `src/tree.mjs` holds the process facts of each system. `sync` is in `src/metorite.mjs`. Fences: `test/forge.test.mjs` and `test/forge-wire.test.mjs`.
- **The answers of the owner (task 5960).** "Approve all four as recommended" answers Q1 to Q3 and one more point. `foreman connect --runner` saves a second token for the sync. The sync takes the place of the MCP read in `foreman watch` when that token exists. `foreman allow <folder> --project <id> --label <name>` gives the label and the project. FORGE-7b changed the text of §13 rows 2 and 13.
- **Two slices.** FORGE-7a builds the inputs and starts nothing. FORGE-7b wires the loop into `foreman watch`. FORGE-7c came later (task 6745): a person can open the session of a start order.
- **The other half is on `main`.** `agent_edge/foreman_door.py` is mounted in `agent_edge/app.py`, with the 401 code `revoked`. `FORGE_ORGS` has its row in `work_plan.md` §6. The test of the wire binds.
- **FORGE-7a, done when.** Each criterion has a test in `test/sync-inputs.test.mjs`.
  - **A1, the runner token.** `foreman connect --runner` saves a second sealed file, `connection-runner.json`, with the rules of `connection.mjs`. One `whoami` proves that the token is live and is a runner token, because the edge refuses a runner token there with a fixed text. It cannot prove the member. A file of one kind does not open as the other. `foreman disconnect` deletes both.
  - **A2, the folder.** `foreman allow <folder> --project <id> --label <name>` saves the binding, and `foreman disallow` removes it. The organization id comes from `whoami` of the first token. The command refuses inside an agent CLI, as `--commands` does. It keeps a right to run commands that the folder has. It does not copy a right from a folder above. A plain `foreman allow` still takes that right away. One label names one folder, and 32 folders is the limit.
  - **A3, the machine number.** `machineKey` follows §6.1. The key is the number in lower case, with no spaces around it. The message holds the organization id in lower case. No error, log, file or report holds the raw number.
  - **A4, a bad report.** A 400, a 413 or a 422 on the sync is the error `bad_body`. The next try comes after 900 seconds, or earlier when a job ends, because the report then differs. It stops no job.
  - **A5, nothing starts.** No command of FORGE-7a reaches the loop, sends a sync or starts a job.
- **FORGE-7a, status (2026-12-24).** Merged as `206b5b5dff` (pull request 4960).
- **FORGE-7b, done when.** Each criterion has a test in `test/sync-run.test.mjs`. HIGH: from here, a start order of the server starts a program on a machine.
  - **B1, the sync takes the place of the read.** With a runner token, `foreman watch` runs the loop, and it makes no `list_agent_runs` read. Without one, nothing changes. A running watcher notices a token that comes or goes. A saved token that does not open gives one sentence, and it never brings the read back. `--once` does one sync, and up to two more to tell a refusal. `--agent` and `--folder` only make the report smaller. A second watcher ends at once.
  - **B2, off.** While `foreman watch --off` holds, the sync goes on and a stop still arrives. The report then names no folder, so Metorite keeps each order `waiting`. A start order that comes down all the same starts nothing. It gets no journal file, so its lease ends and it can start later. The Foreman asks again after it made the copy of the project.
  - **B3, one plain folder.** A folder that is no git project holds one job. An order for a busy folder or a full machine is held, with no journal file, so it goes back to `waiting` when its lease ends (§5). The same holds for a second job in one copy, and for a session where a person works on. A final `refused` would lose the press, because the next press joins the `created` run and writes no order.
  - **B4, the CLIs.** The loop reads the list of CLIs again every 5 minutes. When the read fails, the last list stays.
  - **B5, the first CLI.** A CLI that can sign in to Metorite as this machine is first in the report, because `pick_agent` takes the first signed-in one. A gap stays. When Claude Code is signed out and Codex is signed in, `pick_agent` takes Codex, and the Foreman refuses the order with `agent_missing`.
  - **B6, the status.** `foreman watch --status` shows the state of the loop and the count of folders with a project. It says that a runner token starts nothing while `FORGE_ORGS` is off for the organization.
  - **B7, the old sessions.** The sync still closes an old session (`closeIdle`). FORGE-7b reported no link and started no job with `remoteControl`. FORGE-7c does both.
  - **B8, two organizations.** `foreman connect` keeps the runner token only for the same member and the same organization. What is not known is not the same. Before each send, the loop checks that no sign-in changed. An entry of the journal names its organization, and another organization never gets it. The Foreman still cannot prove whose runner token a person pastes.
  - **B9, the right command.** Each refusal of the runner token names `foreman connect --runner`.
  - **B10, a refusal arrives.** Metorite takes a refusal only from the instance that took the order. When it offers a refused order again, the Foreman sends the result again. `--once` sends it before it ends.
- **FORGE-7b, the switch.** A machine with a runner token no longer starts a press on its first token, also while `FORGE_ORGS` is off. The person picks the machine of the runner token. So the person saves a runner token only after the flip of FORGE-11, or accepts the gap. An answer on a run that the old read started gets no start after the switch, because that run has no start order (FORGE-6a).
- **FORGE-7b, status (2026-12-24).** Merged as `46d6e288e8` (pull request 4963). It ships dark, because only `FORGE_ORGS` lets a start order out. No live machine and no real CLI ran it.
- **FORGE-7c, the session of a start order (task 6745).** The server does not change. The runner token holds `box:runner` alone, so it cannot report. The first token reports through `report_session_reach`. Before the claim, the run holds the connection of the seat, so a report gets 403. `claim_task` with `start_order` moves the run to the first token (`take_seat_run`).
- **FORGE-7c, done when.** Each criterion has a test in `test/sync-run.test.mjs`.
  - **C1, the start.** With `remoteControl` on and an adapter with `bg`, a start of the sync passes the `background`, the title and the `rememberRun` of the read path. With the setting off, or with another CLI, the job starts headless. The permission arguments are equal to those of the read path. A folder that Claude Code does not trust falls back to the headless start.
  - **C2, the title.** The first token reads the title before the last check of `open` and of the room. A failed read, or one of more than 10 seconds, gives the plain name. It never fails the start.
  - **C3, the report.** The first token reports the run of the order. A refusal before the claim uses no try (`MAX_REPORTS` is 6). The link never moves to another run of the task. After the claim, a later cycle reports one time.
  - **C4, the stop.** A stop order ends a working session through `claude stop`. When the job is done and its session is open, the stop closes that session. Foreman tries a failed `claude stop` again at later syncs. After `MAX_STOPS` failures it tries once an hour. A failure never counts as closed. The log and `foreman watch --status` name the session. Until it closes, a new order for its task is held, with no journal file. Two `revoked` answers also close the open idle sessions of the loop.
  - **C5, no delay.** A slow or a failed report delays no sync and no stop. Two reports never overlap. An error of the first token never ends the loop.
  - **C6, a restart.** A new Foreman adopts the live background job, starts no second one, and still reports its link. A dead supervisor gives `lost`, and its session closes.
  - **C7, the limits.** A job whose session works counts in `maxRunning`. An idle session does not, and `closeIdle` closes it after 12 hours. The prune of the journal after 7 days leaves no session open.
  - **C8, two organizations.** `run.json` names its organization. The Foreman sends no report with a token of another one. A stop from another organization stops nothing.
- **FORGE-7c, the limits.**
  - A stop during the launch can take about 50 seconds: 30 for the id of the session, and 20 for `claude stop`.
  - A run that ends before the next sync shows no link, because Metorite answers 409.
  - Metorite sends no stop after an order reads `ended`. So the idle session stays open for up to 12 hours.
  - A person can write to the idle session of a job that ended. That work takes no slot of `maxRunning`, as on the read path.
  - Claude Code can refuse each `claude stop`. Then the task waits until the person closes the session and runs `foreman stop <id> --force`. This also releases a job that is `lost` or `gone`.
  - `foreman tell` goes on after a failed close, and it prints a warning. Two sessions can then write in one copy.
  - The hold covers one task only. In a plain folder, a session of another task that did not close can still write. So a plain folder can have two writers.
- **FORGE-7c, status (2026-12-24).** Merged as `f5e1d2f067` (pull request 4993). It ships dark behind three things: `FORGE_ORGS`, `FORGE_STEER_ORGS` for the link, and `remoteControl` on the machine, which is off by default. Only a fake Claude Code ran it.
- **The rules of the review (2026-12-11).** A start time that cannot be read is not known, and the heartbeat of the job then decides. Only a known start time that differs makes a job `lost`. A wait and the polite stop use a monotonic clock. A result goes after 7 days only when Metorite had it. The journal holds at most 2000 files (`JOURNAL_MAX`). The check for an administrator fails closed.
- **The lock file.** `forge/loop.lock` holds the pid and the start time of the loop. A hard link puts the whole text in place, so no reader sees an empty lock. A second loop ends at once. The loop touches the lock at each step of its wait.
- **A takeover of the lock.** A new loop takes the lock only when its process is gone or its known start time differs. A lock with no start time, or one that does not read, goes only after 15 minutes with no touch. The taker first makes `loop.lock.take` with `wx`, so one taker goes on at a time. It removes the lock only when the text is still the text that it judged. So one loop holds the lock at a time.
- **The one exception.** A holder with no start time can hang for more than 15 minutes, and another loop then takes the lock. When the first holder wakes, its next touch reads another text, and it stops. Each touch reads the lock first.
- **A folder with no hard link.** FAT and some network shares (SMB) cannot hold a hard link. Then the loop writes one sentence in `forge.log` and takes no lock. The person must set `FOREMAN_HOME` to a folder on a local disk.
- **The stub of an unknown stop.** A stop for an unknown start id makes a journal file, and that file blocks a start with the same id. The loop deletes the stub 1 hour after Metorite had it (`STUB_KEEP_MS`). So stop orders cannot fill the journal. The cost: a start order with that id after 1 hour would start. That is a fault of the server, because Metorite never sends a start for a stopped order.
- **The check for an administrator** runs once in a sync. When it refuses, the log names the cause once. The stop of the supervisor is in `makeStopper` of `tree.mjs`, and tests reach it by injection. No test runs the supervisor of a real Windows job.
- **The Windows and macOS branches never ran on a real Windows or macOS.** They run under a fake runner only. On Windows, `taskkill /T` cannot reach a child whose parent ended.

**FORGE-8 · Connect a machine.**
- **Four slices (2026-12-25).** FORGE-8a is the start at sign-in (task 6828). FORGE-8b is the one command (task 6829). FORGE-8c makes the machine a place (task 6830). FORGE-8d is the dialog (task 6831).
- **FORGE-8c, status (2026-12-28).** Merged (#5173), behind `FORGE_ORGS`, with no migration. The flag is on for each organization since 2026-12-28, 06:01 UTC. A start on the offered row writes an order for that seat. No real Foreman ran it. FORGE-8d-1 gives the two tokens one name.
- **FORGE-8e, the pair of tokens (task 6999, 2026-12-28).** The list pairs an agent token with a machine by the stamp of the claim (`client_via`). It does not read `connection_id`, because each agent write moves that column. So a write from another machine of the member hides no row. No migration and no flag. Fence: `test_forge_starts_r8.py`.
- **Scope.** The dialog of `BoxConnect.tsx` gets "Run agents on this machine". It makes the two tokens of §4.2, with a project pin on the second one if the person picks a project. It shows one command for each system. The command installs the Foreman and starts it when the person signs in: a systemd user unit, a Windows scheduled task or a launchd agent. A second command removes all of it.
- **Done when.** A member connects a Linux box and a Windows PC with one command each. The dialog says "Connected". No page, log or command line holds a token. A revoke in Integrations ends the sync.
- **What a revoke means.** No order goes out to that machine. The Foreman stops its jobs after two refused calls in a row (§4.10). The service stays installed, and it starts no agent.
- **Verify.** `cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/integrations`, and `uv run pytest tests/unit/test_box_connect_served.py tests/unit/test_box_token_secret_rules.py -q`
- **Fence.** `BoxConnect.test.tsx`, `test_box_token_secret_rules.py`.
- **FORGE-8a, done when.** Each criterion has a test in `foreman/test/service.test.mjs`, with a pretend system, home folder and command runner.
  - **S1, one unit.** `foreman service install` writes one unit for the system. It runs the full path of node and `foreman.mjs watch`. Linux gets a systemd user unit, enabled and started. Windows gets a scheduled task at logon, and macOS gets a LaunchAgent.
  - **S2, no token.** No unit, argument, environment value or log holds a token.
  - **S3, the refusals.** The install refuses with one sentence, and it writes nothing. It refuses with no connection, with no runner token, for root or an administrator, and inside an agent CLI.
  - **S4, the jobs live.** A stop or a restart of the service never ends a job. Linux has `KillMode=process`, and macOS has `AbandonProcessGroup`. On Windows the task ends at once and leaves a hidden launcher, so no task can end a job. The watcher there ends itself when its launcher file is gone.
  - **S5, the Windows task.** It has `LeastPrivilege`, `InteractiveToken` and no time limit (`PT0S`). It runs on battery, and it shows no console window.
  - **S6, the PATH.** The unit holds the folders of the PATH of the person that exist. The install refuses when `claude` or `git` is in none of them. A folder where an agent can put a program stays out, and the output names it. On Linux and macOS, a folder that another user can write stays out too. On Windows, Foreman does not check that. FORGE-8d-2 adds the links on the way to a folder.
  - **S7, one watcher.** A second install changes nothing, and it starts no second watcher. After a crash, the watcher starts again 30 seconds later. The install refuses while a `foreman watch` of a terminal runs the sync.
  - **S8, the uninstall.** It removes only what the install made. The tokens, the jobs, the copies of projects and the entries of `foreman app install` stay. It asks the service manager too, so it also removes a unit whose files are gone.
  - **S9, the status.** `foreman service status` says if the service is installed, and if it runs.
  - **S10, the logout.** On Linux, the output names `loginctl enable-linger`, which keeps the watcher after a logout.
- **FORGE-8a, the screen.** The install saves the answer of `hasScreen()` as `screen` in `service.json` of the Foreman home, and not in the unit. CLD-2 reads it there.
- **FORGE-8a, known limits.** No real Windows, macOS or systemd ran it. After `foreman update`, the watcher that runs keeps the old program until the service starts again.
- **FORGE-8a, verify.** `node --test apps/connectors/foreman/test/*.test.mjs`
- **FORGE-8b, status (2026-12-27).** Merged (#5192, 661c859def), dark behind `FORGE_INSTALL_ENABLED`. It adds no server API and no migration.
- **FORGE-8b, scope.** The app host serves three fixed files. `/foreman/install.sh` is for Linux and macOS, `/foreman/install.ps1` is for Windows, and `/foreman/bundle.json` is the program. No package registry holds the Foreman.
  - Linux and macOS: `bash <(curl --proto '=https' -fsSL https://app.metorite.com/foreman/install.sh)`
  - Windows, in PowerShell: `irm https://app.metorite.com/foreman/install.ps1 | iex`
  - To remove all of it: `foreman uninstall`
- **FORGE-8b, the flag.** `FORGE_INSTALL_ENABLED=true` on the workbench opens the three paths. It is off by default, and then each path answers 404. `next build` bakes the files, so `proxy.ts` reads the flag at each request. A flip needs a restart and no rebuild. It is one flag for the deployment, because a terminal has no session and so no organization. The dialog of FORGE-8d needs this flag and three more (D1 below).
- **FORGE-8b, done when.** The tests are in `foreman/test/setup.test.mjs`, `test_foreman_install_served.py` and `foremanInstallFiles.test.ts`.
  - **A1, the files.** The build makes them from `apps/connectors/foreman`. `proxy.ts` opens three exact paths, and no folder and no pattern.
  - **A2, the download.** The installer checks the sha256 of the program and stops when it differs. An installer that arrives in part runs nothing.
  - **A3, the tokens (amended by F1).** `foreman connect` and `foreman connect --runner` ask for them at hidden prompts. No token is in an argument, an environment value or an output, also under `bash -x`.
  - **A4, Node.** Without Node 20 or newer, the installer stops with one sentence.
  - **A5, the service (amended by F2 and F3).** It runs `foreman service install`. Then it names the one step that is left: `foreman allow` with the folder and its project.
  - **A6, the removal.** `foreman uninstall` removes the service, the entries of `foreman app install`, both tokens and the program. The copies of projects, the settings and the records of jobs stay. It refuses while an agent works, in each Foreman home that it knows. It also refuses when the service uses another home, and it names that home. The output says only what it really removed. It takes no argument but `--json`.
  - **A7, the brand.** A brand gets the files only when its MCP address is the one in the program. So the Aroh host answers 404. The name of the program for Aroh waits for the owner (Q1).
  - **A8, the person.** The installer and the removal refuse root, an administrator and a coding agent.
  - **A9, dark.** With the flag off, each path answers 404, also for a member and in another encoding of the path. Fence: `proxy.test.ts`.
- **FORGE-8f-1, the installer (task 7000, 2026-12-28).** It amends A3, A5 and A8 of FORGE-8b. It adds no server API and no migration.
  - **F1, one paste.** `foreman connect --code` asks one time at a hidden prompt. The code is `<agent token>.<runner token>.<project id>`. It proves and seals both tokens before it changes one. The old sign-in goes first and the new one is the last write, so a stop leaves a machine that is not signed in. A refused code asks for a new code, and never for `foreman connect`. The two tokens of the dialog of FORGE-8d-1 still work at the same prompt.
  - **F2, the folder.** The installer asks for the folder, and if agents may run commands there. No answer means no. `foreman allow` checks and saves the choice, and the short name is the name of the folder. A code at this visible question goes into no argument. With no folder, the installer names the one step that is left. The questions come before `foreman service install`, so a service that fails does not lose the project. The PATH of the service then leaves the folder out too (FORGE-8d-2). Ctrl+C at a question stops the installation before the service.
  - **F3, the logout.** On Linux, the installer offers `loginctl enable-linger` for this person alone. When the system refuses, it prints the command for an administrator.
  - **F4, root.** The installer still refuses root. On a Linux with `useradd` and `loginctl`, it prints the exact steps that make an ordinary user. A `sudo` from another user gets no steps.
  - **F5, the old commands.** `foreman connect` and `foreman connect --runner` stay as they were.
- **FORGE-8f-1, known limits.** No real server with root only ran the steps of F4, and no real Windows ran the questions. Task 5964 holds that walk.
- **FORGE-8f-1, fences.** `connect.test.mjs`, `setup.test.mjs` and `test_foreman_install_served.py`.
- **FORGE-8f-2, the dialog (task 7000, 2026-12-28).** It amends D3, D4, D9, D10, D11, D12 and D13 of FORGE-8d-1. It adds no route, no flag and no migration.
  - **G1, one code.** The dialog shows one code with one Copy. The code is the one of F1. A close asks first until the member copied it.
  - **G2, three steps.** Run the command, paste the code, give a folder. The tabs are Windows, Mac, Linux and Server. The Server tab holds the Linux command. It says that the command shows root how to make a user (F4).
  - **G3, a project.** The form needs one project, because an agent starts only in a folder of the project of its task.
  - **G4, "Ready".** The runner row must read as connected (D11), and its place must name the project. A coding agent there must be signed in, by the rule that gives a start order its agent (`pick_agent`). Before that, the dialog names the one step that is left. The folder comes first, with its command, then the sign-in. A machine that a person revoked meanwhile ends the check. After the ten minutes it still says so, and never that the machine did not connect. A hidden tab gets one last read before the check ends.
  - **G5, the key.** `place.projects` holds the ids of the projects with a folder on an own machine with a Foreman. `[]` says that no folder is there yet. It holds no folder name and no path. Each other row has no such key. `place.agent_left` says why no agent can start on such a machine: `signed_out` or `agent_missing`. It is absent when one can.
  - **G6, the rights.** The person gives the folder and the command right on the machine. The dialog has no field for them.
- **FORGE-8f-2, known limits.** With `foreman watch --off`, the machine reports no folder, so the dialog names the folder step. The installer says on the machine that watching is off. A gateway from before this slice names no folders, so the dialog waits and never says "Ready".
- **FORGE-8f-2, fences.** `runAgents.test.ts`, `RunAgentsHere.test.tsx`, `boxSeen.test.ts`, `test_agent_place.py` and `test_agent_connections_r8.py`.
- **FORGE-8b, Node.** Homebrew and nvm put the version in the path of Node. So the command `foreman` looks for Node on the PATH when the saved one is gone. With no Node, it names the install command. The service uses the name on the PATH that leads to this Node, so an upgrade by Homebrew does not break it.
- **FORGE-8b, the place.** The program is in `~/.local/share/metorite-foreman/app`, or in `%LOCALAPPDATA%\MetoriteForeman\app` on Windows. No agent may work there. The same command installs a newer version, and it can keep the sign-in.
- **FORGE-8b, the editor.** The Foreman writes no entry in the configuration of an editor. Each job gets its own MCP file. The entry of `/connect-box.sh` belongs to the member, so the removal does not touch it.
- **FORGE-8b, known limits.** No real Windows and no real macOS ran it. With nvm, the folder on the PATH has the version too. So after nvm deletes that Node, the service does not start. Run `foreman service install` again then. A deploy between the two downloads gives a sha256 that differs, and then the person runs the command again.
- **FORGE-8b, verify.** `node --test apps/connectors/foreman/test/*.test.mjs`, `uv run pytest tests/unit/test_foreman_install_served.py -q`, and `cd workbench/control_plane && npx vitest run src/lib/foremanInstallFiles.test.ts src/proxy.test.ts`
- **FORGE-8g, find it, open it, keep it current (task 7149, 2026-12-29).** The owner asked for a program that a person can install from Metorite with clear steps, and for a clear screen. It adds no route of Metorite, no flag and no migration. The local screen gains `/icon.svg`. It amends D1 of FORGE-8d-1 and A5 of FORGE-8b.
  - **G1, the installer.** On a PC with a display, the installer offers the Start menu and desktop entry. Enter means yes. The entry opens the page, and it adds no second start at sign-in. A second run writes the entry again with no question, and it leaves out a link that the person deleted. A no is kept, also for `foreman open`. The install stops a screen that runs and starts the new one. A server gets no question. The last text says how to open the screen.
  - **G2, the screen.** It shows a list of four steps while one is left, and only the first open step shows a command. It shows the version, the install date, and the commands to update and to remove. A machine that Metorite refuses is not ready. After a revoke, the page names the new code as the next step. Each command of the steps and of the program card is the one that runs on this machine, also when the PATH misses its folder. The page with no sign-in and the notice after an update name plain `foreman`. A part of the page is drawn again only when its data changed. The first list of machines shows as soon as Metorite gives it.
  - **G3, the page of Metorite.** "Run agents on your own machine" is a section of its own on AI agents, behind the same four switches (D1). It says what the program is, what the machine needs and what the person does. It also holds the commands to open, update and remove it. A server gets the state command, because it has no display.
  - **The screen stays read-only.** A button that allows a folder or commands lets another program press it. That is a decision of the owner.
- **FORGE-8g, known limits.** No real macOS ran the entry, and the Mac entry has no icon. The real Windows walk stays with task 5964. The entry names the Node of the PATH, so an upgrade of Homebrew keeps it. With nvm, that name has the version too, so run the install command again after nvm deletes that Node. An npm copy of Foreman gets no update command. The refusal follows the runner token only. An old `OneDrive\Desktop` folder can get the desktop link, and the Start menu link still works. In a home folder with a `%` in its name, the Linux entry does not start, so run `foreman open` there. An update waits 20 seconds for a busy screen. After that, it says that the old screen did not stop, and what to run (task 7245).
- **FORGE-8g, fences.** `setup.test.mjs` (G1), `screen.test.mjs` (G2), `safety.test.mjs` and `RunAgentsHere.test.tsx` (G3).
- **FORGE-8d-1, status (2026-12-27).** Merged (#5214, `28813c803a`), dark behind `FORGE_ORGS`. It adds no migration, no route and no flag, and it changes no server code.
- **FORGE-8d-1, the interaction.** A member presses "Run agents on this machine", gives the machine a name and gets five steps with two tokens. When the program calls in, the dialog says "Connected".
- **FORGE-8d-1, done when.** The rules are in `lib/runAgents.ts`, and the dialog is `RunAgentsHere.tsx`, both under `src/app/integrations`.
  - **D1, dark.** The entry draws only when four answers are yes: `quick_start` of the list, box tokens, the machine reporter and `HEAD /foreman/install.sh`. One that is off or unknown gives no entry. The rest of the page stays as it was.
  - **D2, mountable.** The dialog content takes props only. It reads no `FORGE_PLACES_ORGS` and no page. So CLD-2 can mount it, and the host decides when.
  - **D3, one question (amended by G3).** It asks a name, with a start value, and one optional project. It never asks a scope, a kind of token, an end date or personal tasks. The form says "agent" and "machine" only (UX-5).
  - **D4, the agent token (amended by G3).** Its scopes are `projects:read projects:write`, with no personal tasks. The project of the member is its one pin, and with no project it has no pin (rule B4). A pin reaches the projects in that project too, and the form says so. While the tokens are made, the choice is closed, and the steps show the project of the press.
  - **D5, the runner token.** Its one scope is `box:runner`, with no pin and no personal tasks.
  - **D6, one name.** Both tokens get the same trimmed name. The dialog refuses the name of a live box token of the member, before it makes one. It compares as the server pairs (§11.4): no hidden character, one space, 60 characters, any case. A name has 60 characters at most. The two sides share the cases of `machineNames.json`.
  - **D7, both or none.** No token shows before both exist. When one fails, the dialog revokes the other. After a lost reply, it reads the list again. It revokes only one new row with this name, these scopes and no use, made near the press by the time of the server. Two such rows, or an unknown time, can hide a good token of another window. Then it revokes none, and it names the row. It does so too when a revoke fails. "Try again" clears the old row first.
  - **D8, the commands.** One command for each system, from the app host of the brand. No command holds a token, the name of the machine or the name of a project.
  - **D9, the order (amended by G1).** The box token comes first and the runner token second, as the installer asks. Each has its label, Copy and the warnings. The steps name Node 20, Claude Code and git.
  - **D10, the last step (amended by G2 and G4).** It is `foreman allow` with the project id, when the member chose one. Else the step says where the id is. The dialog also shows `foreman uninstall`.
  - **D11, "Connected" (amended by G4).** It needs `offer` true and `starts` `now` on the runner token. A new `last_used_at` is no proof. The dialog says that agents start only after the last step.
  - **D12, one poll (amended by G4).** `lib/boxSeen.ts` stays the one poll. A caller may give its own sign. "Connect a box" and Rotate keep the old one.
  - **D13, the tokens (amended by G1).** They live in the state of the open dialog only. A close asks first until the member copied both.
  - **D14, one machine, one name.** The card of a run on a hidden agent token names its machine (§11.4). A change of access answers the same `place` as the list. An editor sign-in is never a token of a machine.
- **FORGE-8d-1, fences.** `runAgents.test.ts`, `RunAgentsHere.test.tsx`, `BoxConnect.test.tsx`, `boxSeen.test.ts`, `agentBlock.test.ts`, `test_agent_place.py` and `test_agent_change_access.py`.
- **FORGE-8d-1, known limits.** No real Foreman ran behind the dialog. A browser tab that closes while the tokens are made cannot undo them. The two tokens stop after 90 days, and FORGE-8d-3 rotates them together. The seat of a stopped agent on the card still matches by the id of the connection only.
- **FORGE-8d-1, verify.** `cd workbench/control_plane && npx vitest run src/app/integrations src/app/projects`, and with a database `uv run pytest tests/unit/test_agent_place.py tests/unit/test_agent_change_access.py -q`
- **FORGE-8d-2, status (2026-12-27).** Merged (#5238, `53ddcc52c5`). It has no flag, no migration and no route. The code is in `service.mjs`.
- **FORGE-8d-2, the problem.** S6 looked only at the place where a folder of the PATH leads. An agent with command rights could replace a link on the way. Then the next start of the service ran the `node`, `claude` or `git` of the agent.
- **FORGE-8d-2, done when.** Each criterion has a test in `foreman/test/service.test.mjs`, with temporary folders and a pretend command runner.
  - **P1, the place of the link.** A folder of the PATH stays out when a name on its path is in an allowed folder, a copy or the Foreman home. The output names it. This is so also when its real path is outside, when a parent folder is the link, and when one link leads to another.
  - **P2, another person.** On Linux and macOS, a folder on the path of a link that another user can write keeps the entry out too. A link has the mode 777 on Linux, so Foreman reads its owner and its parent folder, and not its mode. In a folder such as `/tmp`, a link of this person stays in.
  - **P3, the safe links.** `/usr/local/bin`, a merged `/usr` (`/bin` to `usr/bin`) and the links of Homebrew stay in.
  - **P4, Windows.** It gets P1 only.
  - **P5, the Node.** The Node of the unit passes the same check, and so does the `node` that Foreman takes from the PATH. With no safe Node, the install refuses with one sentence, and it writes nothing.
  - **P6, the programs.** Foreman checks `claude`, `git` and `node` in each folder of the PATH in the same way. When one fails, the folder stays out, and the output names it. A link to a file that an agent can make later fails too. On Windows, Foreman checks each name with an end of `PATHEXT`. The folders of Homebrew, volta, fnm, nvm, snap and npm stay in.
- **FORGE-8d-2, known limits.** "Can write" means the owner, or write access for all users. A folder with write access for a group stays in, because Homebrew uses one. Foreman does not read access lists. It checks no program but `claude`, `git` and `node`, and it does not read what a `.cmd` file of Windows starts. A folder stays out when one of the three belongs to a third user. A service that is there already keeps its PATH until the next `foreman service install`. No real Windows and no real macOS ran it.
- **FORGE-8d-2, verify.** `node --test apps/connectors/foreman/test/*.test.mjs`
- **FORGE-8d-3, status (2026-12-27).** Built in PR #5243. It adds no migration, no route and no flag, and it changes no server code. It is dark behind `FORGE_ORGS`, as `quick_start` of the list says it.
- **FORGE-8d-3, the interaction.** A member sees one row for one machine under "My connected agents". One press rotates both tokens, and a dialog shows the two new tokens with their two commands. One press and one confirm revoke both.
- **FORGE-8d-3, done when.** The rules are in `lib/machinePair.ts`, and the row parts and the dialog are in `MachinePair.tsx`, both under `src/app/integrations`.
  - **P1, the pair.** `machinePairs` pairs two rows of the member's own list, and only with `quick_start` on. Both are box tokens. One has the scope `box:runner` alone. The other has `projects:read` and `projects:write`, and not `box:runner`. Rule A or rule B must hold too. Any doubt gives no pair.
    - **Rule A.** `place.same_as` of one row names the other, in either direction. Exactly one row of the full list names that target. The server gives this link for an order claim, and also for two equal names (§11.4). So with one name on both rows, the link is not enough. The two rows must also be of one press, as in rule B. Else a plain box of another server with that name would pair. With two names, the link is an order claim.
    - **Rule B, a new pair that never called.** Neither row has `same_as`, and no row names one of them. The two names pair as on the server (D6), and the runner token has no use. The rows are of one press. That means that no third box token of the member has the name. It also means that the two rows were made within 2 minutes, and that both times have a zone.
    - A name proves only the choice of the member. An editor sign-in names itself, so it never pairs.
  - **P2, one row.** The row has the name of the machine from `place.name` of the runner token, else the name that the member gave. It shows the chips of the box token, the earlier end date, and the new-address mark of either token.
  - **P3, no change of access.** The row of a machine and its two tokens show no "Change access". The gateway refuses the id of each box token with 404, so the button would always fail. Each other row stays as it was.
  - **P4, the two tokens.** "Show the two tokens" is closed at first. It shows "Box token" and "Runner token", each with its own Revoke.
  - **P5, look again.** Before each rotate or revoke of a pair, the page reads the list and finds the pair again. When the read fails or the ids differ, it sends nothing and says so.
  - **P6, the revoke.** One confirm names the machine. It says that both tokens stop and that no agent starts there. The runner token goes first. A token that is gone already counts as done.
  - **P7, half a revoke.** When the runner token fails, the box token is not sent. When the box token fails, the dialog says that the machine stopped and that one token still works. The next press reads the list and sends only the token that is left. The page never says "revoked" while a token can live.
  - **P8, the rotate.** Rotate and "Rotate now" send the same days and the same `now` for both tokens, the box token first. "Rotate now" asks one time for both. A lock holds both ids, so a double press or a rotate of one of them sends nothing.
  - **P9, half a rotate.** When the server refuses the box token, the runner token is not sent and nothing changed. When the runner token fails after that, the dialog shows the new box token and says what is known of the runner token. "Try again" sends the runner token only. No token that arrived is lost to an error.
  - **P10, a lost answer.** `rotateBoxTokenOutcome` says when an answer is lost. No code sends the rotation again by itself. The words say that a new Rotate stops the token on the machine at once, until the member gives the new one. The reason is in `rotate_box_token`: it first revokes each token except the newest live one. The page remembers a lost answer for each token until a rotation of it succeeds. The dialog then says that the token on the machine may have stopped already, and it does not say 24 hours. A reload of the page forgets it.
  - **P11, the dialog.** It shows two token fields and two commands, `foreman connect` and then `foreman connect --runner`. It never shows `/connect-box.sh` or `--replace`. No command holds a token or a name. Rotate says that the old tokens work for 24 hours at most, and "Rotate now" says that they stopped. The tip of Rotate and its dialog also speak of a machine that does not have the tokens of the last Rotate. They say that its tokens stop at once.
  - **P12, one poll.** `lib/boxSeen.ts` looks at the stamp of the runner token. `machineSeen` proves nothing after a rotation. A plain Rotate says only that the machine called. After "Rotate now" the dialog may say that the new runner token works. It claims nothing about the box token.
  - **P13, a runner token alone.** A runner token of a machine with a Foreman and no pair rotates with `foreman connect --runner`. Each other single row stays as it was.
  - **P14, the tokens.** They live in the state of the open dialog only. A close asks first until each token that shows is copied. No URL, storage, log, toast or cached list holds one.
- **FORGE-8d-3, the list of an administrator** keeps two rows, because it has no `same_as`. With `quick_start` on, the confirm of a revoke says when another token of that member with this name stays live.
- **FORGE-8d-3, dark.** With `FORGE_ORGS` off, the page has the same rows, words and requests as before.
- **FORGE-8d-3, fences.** `machinePair.test.ts`, `MachinePair.test.tsx`, `BoxConnect.test.tsx` and `box.test.ts`.
- **FORGE-8d-3, known limits.** A member cannot change the access of a machine. Revoke it and set it up again with another project. A plain box row still shows "Change access", and the save fails with 404. That old fault gets its own task. Rule B can pair a plain box and a health reporter that got one name within 2 minutes, until the reporter calls. The rows hold no field that tells them from a new machine. The health reporter can hold the same runner token in its own env file, `machine-health.env`. A rotation does not change that file, so its reports stop when the old token stops. Give the reporter the new token by hand. Two rotations are two requests, so a page that closes between them leaves one token old. No real Foreman ran behind the dialog.
- **FORGE-8d-3, verify.** `cd workbench/control_plane && npx vitest run src/app/integrations src/app/projects`, and with a database `uv run pytest tests/unit/test_agent_place.py tests/unit/test_agent_change_access.py -q`

**FORGE-9 · "Ask an agent" starts the agent.**
- **Scope.** §11, the task panel. The MCP tools `start_job` and `stop_job`, and the chat twin. The panel and the chat start through the one door, `POST /projects/tasks/{id}/agent-runs` (FORGE-3b).
- **Done when.** Each sentence of §11.3 shows on the task, at 390, 1024 and 1440 pixels, in light and in dark. A start takes two presses, with no text typed (UX-2). One agent and one machine show no choice (UX-3). A member with no Foreman keeps the queue of today, with the same button. No second start button exists (UX-1).
- **Verify.** `cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/projects`, then the visual review.
- **Fence.** A vitest of each state (new), `test_chat_parity.py`, `test_mcp_edge_coverage.py`.
- **Status (2026-12-11).** FORGE-9a is built, dark behind `FORGE_ORGS`: the short dialog of one task (UX-1, UX-2, UX-3 and UX-5). The gateway says `quick_start` on `GET /agent-access/connections`. Fences: `quickAsk.test.ts`, `oneStart.test.ts`, `agentBlock.test.ts` and `test_agent_connections_r8.py`.
- **What waits.** The state lines wait for FORGE-4. The move to another machine waits for FORGE-20, and the line number for FORGE-26. The tools `start_job` and `stop_job` get their own task, after FORGE-26. Vijay decided on 2026-12-11 (task 5962): a person starts each agent until the caps exist.
- **Closed item: the open run.** A text on an open run answers its question. So the short dialog shows only when a read finds no open run of the member, and it reads again at the press. A run that opens between that read and the `POST` gets the 409 of FORGE-9c, because the dialog sends `new_run: true`. Fence: `quickAsk.test.ts`.

**FORGE-10 · Recover.**
- **Scope.** SW-79, with the Foreman as its hand. After a restart, the job card and the Machines panel show "3 agents stopped before they finished" and "Start them again". The words name no cause, because a crash gives the same report as a restart. One press writes one order for each, with the reason `restarted`.
- **Two slices.** FORGE-10a is the server: one read route and one press route. FORGE-10b is the screens, and it adds the chat twin with them.
- **FORGE-10a, the routes.** `GET` and `POST /projects/agent-seats/{connection_id}/lost-jobs`, for one own seat. The GET lists the jobs that a press starts again. FORGE-10b gave the POST a body, `run_ids` (C9). It answers with the new orders in `starts`, and `left` is the count of the jobs that still wait for a press. One read or press takes at most 64 jobs (`RECOVER_MAX`), the most that one report holds.
- **FORGE-10a, one maker.** `agent_run_starts.start_answer_run` makes the new run, as for an answer (§4.9). The new run has the same server prompt: the marker and the id of the old run. The new agent reads the old run, and finds the wish there. When the old run is itself a restart, its prompt names the run before it.
- **FORGE-10a, done when.** Each criterion has an R8 test in `test_forge_recover_r8.py`.
  - **C1, one press.** Three `lost` orders and one press make three new `created` runs and three `waiting` orders. Each order has the seat, the CLI and the kind of the old one. The old runs read `abandoned`. A sync takes the three orders.
  - **C2, no second start.** A second press makes none, and so does a press at the same moment.
  - **C3, the proof.** The newest order of the run is stored `ended` with the result `lost`. A `running` order of a silent machine never counts, because silence proves no death (§4.10).
  - **C4, what stays.** A run that is `awaiting`, `stopping` or closed gets no order. A run with an act of an agent after `ended_at` gets none, because another session works on it. A run whose task is closed gets none, by the rule of Resume.
  - **C5, who.** Only a person presses or reads (403 `member_only`). The seat is a live seat of that person, else 403 `not_your_machine`. The person can see the task, and its project is not archived. Two organizations never meet.
  - **C6, the locks.** The press locks the run first, and then it tests C3 and C4 again. Each run has its own savepoint, so one conflict keeps the others. The press takes the runs in the order of their ids.
  - **C7, the record.** The order has the reason `restarted` at its insert. The take clears the reason, and a later wait reason replaces it. So one fixed system line on the old run keeps the record.
  - **C8, dark.** With `FORGE_ORGS` off, both routes answer 404.
  - **C9, what the person saw (FORGE-10b).** The press sends `run_ids`, 1 to 64 ids. It starts only those, and only when the GET would list them. A press with no ids gets 422. A run id opens nothing: an id of another machine, of a live job or of no run gets no order. An agent that stopped after the person looked stays, and `left` counts it.
  - **C10, the age (FORGE-10b).** The limit is 7 days (`RECOVER_MAX_AGE_DAYS`). It counts from the last sign of life: the last act of an agent on the run, or the order when that is newer. It does not count from `ended_at`, because a machine that was off for a month reports an old job as new. Seven days hold a long weekend. After that, the person starts the task anew from its card.
- **FORGE-10b, the interaction.** A member opens the Machines panel and sees, on the row of an own machine, how many agents stopped and on which tasks. The member presses "Start them again" and sees how many start.
- **FORGE-10b, the screens.** `StoppedAgents.tsx` draws the notice in two places, with the rules of `lib/stoppedAgents.ts`. The row of an own machine shows all of its stopped agents. The agent block of a task shows its own agent only, and reads nothing with the flag off.
  - An empty list, a 404 and a 403 draw nothing. A failed read draws one line with "Try again" on the machine row.
  - The machine row names each agent that the press sends, and "Show all" opens a long list.
  - The block of a task whose agent stopped says "Claude Code stopped before it finished". It shows no running time, no Stop and no reply box, because no agent is there to read them.
  - The notice reads again after a press, and once a minute while the tab shows. So the agents of `left` show with a new button, and a machine that comes back opens it. The read stops on a 404 or a 403.
  - A machine that is off shows the agents, and its button is disabled.
- **FORGE-10c, three repairs (task 6898).** They change the screens only, behind `FORGE_ORGS`.
  - The pill in the task header reads the fact of the run block. It says "Claude Code stopped", and never "working", for an agent that stopped. The pills on the board, the list and the calendar keep the state of the server, because those pages do not read the stopped agents.
  - The refresh of each minute clears the error of a press. A press that worked with a lost answer no longer keeps "Could not start the agents".
  - A person can resume a session by hand. When its agent acts again, the block reads the list again at once. Stop and the reply box come back within about 5 seconds of that act, the interval of the run read. Before its first act in Metorite, the session still reads as stopped.
- **FORGE-10d, a claimed run (task 6939).** The agent block found the machine by the id of the seat. A claim moves that id to the agent token (§4.6), so the block missed each agent that had claimed its task. Now `placeOfConnection` also reads the hidden token of a machine (`place.same_as`, §11.4). A token that two live machines share names no machine, so its block still says nothing. Fence: `agentRunPanelStates.test.ts`, which runs the real block.
- **FORGE-10b, the chat (D-OP-9).** `stopped_agents` (class A) reads, and `restart_agents` (class B) presses after one card. Both are in the pack `projects-agents`, behind `AGENT_CHAT_START_ORGS`, with the six rules of §11.5.
  - The card names each task in full, at most 20. The call sends the runs of the card and no other one.
  - Two machines with stopped agents give a question. A named machine with none gets the names of the machines that have some. A machine that is off starts nothing.
  - After the press, the tool reads the flag and the machine again. No late press stands (`egress.PRESS_ONLY_TOOLS`).
- **FORGE-10a, a known limit.** `lost` proves that the supervisor of the job is gone. It does not prove that a headless child is gone. Such a child can work on beside the new agent for a time. Its next write in Metorite gets 409, because the old run is `abandoned` (§4.5). Its files are not protected.
- **FORGE-10a, a second known limit.** `ended_at` is the time of the report, not the time of the crash. A person can resume the session by hand before the Foreman reports. When that session does nothing in Metorite after the report, the job still counts as lost. A press then starts a second agent beside it. The next write of the first one gets 409.
- **Verify.** `uv run pytest tests/unit/test_forge_recover_r8.py tests/unit/test_start_agent_tool.py tests/unit/test_forge_answer_start_r8.py tests/unit/test_forge_server_prompt_fence.py tests/unit/test_forge_fix_r8.py tests/unit/test_foreman_wire.py -q`
- **Fence.** `test_forge_recover_r8.py`, `test_start_agent_tool.py`, `stoppedAgents.test.ts`, `stoppedAgentsReread.test.ts`.
- **Status (2026-12-26).** FORGE-10a is merged as `91f965a99a` (pull request 5030), and FORGE-10b as `770cf0fc0b` (pull request 5048). FORGE-10c (task 6898) is merged as `3de7c58cc7` (pull request 5166). FORGE-10d (task 6939) is built on branch `forge-4c2`, and not merged. All four are behind `FORGE_ORGS`, with no migration and no change of the Foreman. The flag `FORGE_ORGS` is on for each organization since 2026-12-28, 06:01 UTC. So each merged part is live after its release. No real machine ran them.

**FORGE-4c · One press gets the job of a silent machine out (task 6139).**
- **Decision (owner, 2026-12-27, answer `ef31d56b-2df4-4546-bb66-05675c345136`).** "Yes, add the press now as FORGE-4c". One press may declare the job of a silent machine dead and start it again with the saved answer. The person can pick another machine. This one press moves from FORGE-20 to FORGE-4c.
- **Scope.** A run with a saved answer that no agent read, on a silent machine. It adds no migration, no flag and no change of the Foreman or of the wire.
- **Not in scope, and still in FORGE-20.** A silent machine with no saved answer, the "Needs you" line, the move of many jobs, "Empty this machine", and the dead fix order of a closed run. A `waiting` order needs no press, because Release works. `moved_from` stays empty.
- **Two slices.** FORGE-4c-1 is the server: K1 to K11. FORGE-4c-2 is the task card and the chat tool: K12.
- **FORGE-4c-1, the routes.** `GET /projects/agent-seats/silent-jobs` lists the silent jobs of the caller over all seats, at most 64. A row holds the run, the task, the old seat, the CLI, the last call of the machine and the time of the answer. It holds no text of the answer. `POST /projects/agent-runs/{run_id}/restart-silent` takes `connection_id`, the seat of the new job, and it answers with the new order.
- **FORGE-4c-1, when a job is silent.** One rule serves the read and the press, and the press tests it again under the locks:
  1. The newest order of the run is stored `running`, or it is `taken` and its lease ended.
  2. The last sync of the Foreman of that seat is older than 3 minutes. A health report does not count, because another program can send it. A revoked or expired seat still counts.
  3. The run is `created` or `in_progress`. Its member is the member of the order.
  4. The live answer is of the member of the run, and it is at least 3 minutes old. No agent read it or acted after it. This is the test of FORGE-6b.
  5. The task is not closed, its project is not archived, and the person still sees the task.
- **FORGE-4c-1, the target.** It is a live own seat with a Foreman. Another seat than the old one must not be silent, and it must report a folder of the project (409 `no_folder`). On the old seat, the order waits for the machine. The new order keeps the CLI when the target reports it and it is not signed out. Else the target picks one.
- **FORGE-4c-1, the writes.** The press locks the run and then its newest order. It writes `ended` and `lost` on that order, and `start_answer_run` makes the new run in the same transaction. When no new run starts, the press answers 409 and stores nothing. One fixed system line on the old run says that a person declared the agent gone. So a reader can tell this `lost` from a report of a Foreman.
- **FORGE-4c, known limit: a read with no mark.** A read stamps the answer only while `AGENT_ANSWER_CHANGE_ENABLED` is on. With the flag off, a live agent whose Foreman stopped can read the answer and post nothing. The press then abandons its run. So the flag must be on before FORGE-11. It is on in production (checked on 2026-12-28), so this condition is met.
- **FORGE-4c, known limit: a second silence.** The new run holds no saved answer of its own. When its machine also goes silent, this press does not offer the job. Release and a new start stay the way out, and the answer stays on the old run. The card and the chat say this before the press.
- **FORGE-4c-2, the interaction.** A member opens a task whose agent is on a silent machine. The member keeps the machine that shows, or picks another one, and presses "Start again". The same block then shows the new agent, which starts on that machine. On the silent machine, the block says that the agent waits, for 24 hours at most.
- **FORGE-4c-2, the card.** `SilentAgent.tsx` draws it in the agent block of the task, with the rules and the words of `lib/stoppedAgents.ts`. The read and the press are the ones of FORGE-10b (`useAgentNotice`).
  - The head reads "VJ PC is silent since 14:05. Your answer is saved, but no agent read it." The name comes from the place whose id is `seat_connection_id`. A revoked machine has no place, so it reads "The machine".
  - One press, with the machine above it, and no second dialog. The first choice is a machine that starts now, in the order below. The list also holds the silent machine, where the new agent waits. It holds no editor and no other machine that is off.
  - **A machine that is not ready.** `placeStepLeft` of `runAgents.ts` is the one rule, on `place.projects` and `place.agent_left` (FORGE-8f). The chat tool cannot import it, so `_step_left` holds the same rule, and a test holds its words equal. The card names the step that is left. An absent key means "not known".
  - **The text of the machine row.** Only a ready machine reads "Starts right away". When a step is left, the row of the chosen machine holds the name only, and the line below names the step. Its row in the list reads "Not ready". A machine that is not known reads "Might not start". The chat card uses the same words (`_silent_starts`).
  - **Start again with no folder.** The server refuses that press, so the button is off. The line above it says what to do first. Below it is the command of `allowCommand` with its copy button, as the installer dialog shows it (`Command` of `RunAgentsHere.tsx`). A note asks for the own folder and a short name. It is `FOLDER_NOTE`, the note of the installer dialog, so it also names the full command and `--commands`. After `foreman watch --off` the machine reports no folder, so the card also shows `foreman watch --on`. The chat gives the same facts. With a second machine in the list, the note also says that the person can pick another one. No other state shows the command. The card reads the machines again each minute, so the button then turns on.
  - **Start again with a step of the CLI.** With a CLI that is missing or signed out, the button stays on, because the server takes the press. The order then waits, and `_TAKEABLE_SQL` stops it after `ORDER_TTL_HOURS`. So the card and the chat say that the agent does not start after 24 hours.
  - **The pill and the names.** The run panel reports the silent machine to the task panel (`useRunReport`), as it does for a stopped agent. The pill in the header then reads "Machine is silent". A row of the board or of a list does not hold this fact, so its pill keeps the state of the run. A screen reader reads "Change machine" for the first "Change". The second button reads "Change answer". After a pick, the focus goes back to the button that opened the list. The Ask line and the Ask dialog have the same list, so they do the same.
  - **The order of the first choice.** The card (`targetRank`) and the chat (`_rank`) use one order. First is a ready machine. Next is one whose CLI is missing or signed out, because the server takes the press and the agent waits. Next is one with no folder, because the server refuses until a person chooses one. The silent machine is fourth, because the server takes that press and the agent waits. The chat skips it. Last is one that names no folders at all. The server refuses it when no Foreman called from it. Beside a ready machine, the card does not offer it, and the chat starts nothing on it.
  - **The 24 hours.** An order that waits 24 hours reads `cancelled` (`ORDER_TTL_HOURS`), and no machine takes it. The card says so before the press. After the press, the Starting state waits for a machine that is off, with no error at 90 seconds. After 24 hours it says that the machine did not start it, and it offers Try again. A machine that calls, and whose CLI is missing or signed out, gets the same 24 hours. The Starting state then names that step, and Try again shows after 90 seconds (FORGE-4c-3). While a start waits for its machine, an open card reads the machines each minute. When the wait ends, the 90 seconds count from that moment. Known limit: a card that opens after that moment counts from the start.
  - **Try again and Change.** The first prompt of the new run is text of the server, so the card never offers it. `wordsToSend` reads back to the old run. It puts the saved answer, the question and the first instruction of the person in the box, in that order. So a long text never loses the answer. When that read fails, the card ends nothing.
  - **Cancel, Try again and Change release the run.** A Stop on a `created` run gives `stopping`, and only an act of an agent ends that. No agent is there. A release ends the run at once, and its order reads `cancelled`. The press sends `expected_status: created`. Under the lock of the run, the server tests that no agent holds it: the status, the session key and the last act of an agent (FORGE-4c-3). Else it answers 409 and writes nothing. The card then reads the run again. It shows an agent at work, and it keeps the words of the person when the start ended in another way. Known limit: a client with no MCP session sets none of the three before its first act. A release can also move the task to another lane (`_settle_task_lane`, task 3648). A person who may not end the run gets none of the three buttons. The read of one `created` run says so in `may_end`, from the end rule of the server. When a Foreman took the order but no agent claimed the run, the next sync stops that job (`STOP_RUN_STATUSES`).
  - **A start that an agent took (task 7383).** The read of a person has `agent_has_it`, from the same test as the refusal of Cancel. The card then says that an agent has the task and that its first message is not here yet. It shows no Cancel, no Try again, no Change and no prompt to copy. Release in the Details ends it, and the card says so to a person who may end the run.
  - The card reads the machines again when the silent row first shows. So a machine that went silent does not read "Starts right away".
  - The text never says that the machine is off. A machine that signed in again has a new id, and it can be alive.
  - While the job is in the list, the block shows no work, no Stop and no reply box. Release stays in the Details.
  - The block reads the list for an own run at work, when the member has a machine. It reads again each minute, and after a press.
- **FORGE-4c-2, the chat (D-OP-9).** `stopped_agents` also lists the silent jobs, with the run id of each one. `restart_silent_agent` (class B) starts one of them after one card. `restart_agents` stays as it was. The new tool has the six rules of §11.5, and no late press stands for it (`egress.PRESS_ONLY_TOOLS`).
  - With no folder on the machine, the tool shows no card and sends nothing, because the server refuses that press. It gives the step and the command of `allowCommand`. Its list of machines uses the words of the machine row.
  - It starts only on a machine that starts now. The member picks the silent machine on the task, and the tool names the 24 hours.
  - With no machine from the member, it takes the first one in the order of the card. The card names the step that is left on the machine that it shows.
  - After the press, it reads the flag, the job and the machine again. A new answer, another task or another machine starts nothing.
- **FORGE-4c, done when.** Each of K1 to K11 has a test in `test_forge_silent_r8.py`. The K10 tests read the source, so they are in `test_forge_silent_writer.py`.
  - **K1, one press.** The old order reads `ended`, `lost`, and the old run reads `abandoned`. One `created` run and one `waiting` order exist on the target, and a sync of the target takes the order. The prompt of the new run names the old run, and it holds no text of the answer.
  - **K2, no press.** Silence, the read and an answer change no order and no run, at any age. C3 of FORGE-10a stays true.
  - **K3, the refusals.** Each gives 409 and no write. The Foreman called less than 3 minutes ago. The answer is read, withdrawn or less than 3 minutes old, or an agent acted after it. The order is `waiting`, `stopping`, or `taken` under its lease. The run is `awaiting`, `stopping` or closed. The task is closed. A new health report does not hide a silent Foreman, so that press works.
  - **K4, who.** Only the member of the run and of the order presses. A signed agent gets 403 `member_only`. An admin, an assignee and another member get 403 `not_your_run`. A run of another organization is 404.
  - **K5, a bad target.** A seat of another person, a revoked seat, a machine with no Foreman, another silent machine and a missing folder are refused. The old order stays `running`.
  - **K6, a dead old seat.** A person can leave a revoked old seat for another seat.
  - **K7, the locks.** Two presses at the same moment make one run. When the insert of the new run fails, `lost` rolls back.
  - **K8, the machine comes back.** A `running` report gets one stop, also from a new connection. An `ended` report changes nothing. A write or a claim of the old agent gets 409. On the same seat, the new order waits with `line` while the report names the old job.
  - **K9, a sync at the same moment.** There is no deadlock. The old job gets a stop, or the press is refused.
  - **K10, one writer.** One statement of the gateway stores `lost` by itself, in `agent_run_starts.declare_order_lost`. FORGE-20 must call this function. `_JOB_ENDED_SQL` stores only the word of the Foreman.
  - **K11, dark.** With `FORGE_ORGS` off, both routes answer 404, also for a bad body.
  - **K12, the card and the chat (FORGE-4c-2).** The task card and one chat tool offer the press. Each one names the task and the machine before the press. An empty list draws nothing. `agentRunPanelStates.test.ts` runs the real block in each state, also for a run that the agent claimed. `test_start_agent_tool.py` holds the chat: nothing starts before Approve, and nothing starts when the job or the machine changed.
- **A known limit.** Silence proves no death. With another machine as the target, two agents can work until the old one syncs or writes. Metorite refuses each write of the old agent. Nothing protects its files, and work that it did not push stays on the old machine.
- **Verify.** `uv run pytest tests/unit/test_forge_silent_r8.py tests/unit/test_forge_silent_writer.py tests/unit/test_forge_recover_r8.py tests/unit/test_forge_answer_start_r8.py tests/unit/test_forge_claim_r8.py tests/unit/test_forge_fix_r8.py tests/unit/test_foreman_sync_r8.py tests/unit/test_foreman_wire.py tests/unit/test_forge_server_prompt_fence.py -q`
- **Verify (FORGE-4c-2).** `uv run pytest tests/unit/test_start_agent_tool.py tests/unit/test_projects_ui_actions.py tests/unit/test_projects_chat_x_pin.py tests/unit/test_held_card_writes.py -q`, and in `workbench/control_plane`: `npx vitest run src/app/projects`
- **Fence.** `test_forge_silent_r8.py`, `test_forge_silent_writer.py`, `test_start_agent_tool.py`, `agentRunPanelStates.test.ts` and `stoppedAgents.test.ts`.
- **Status (2026-12-28).** FORGE-4c-1 is merged as `4973755a02` (pull request 5245). FORGE-4c-2 is merged as `9e82af09b8` (pull request 5308). FORGE-4c-3 (task 7050) holds the open points of its review. Both are behind `FORGE_ORGS`, and the chat tool also needs `AGENT_CHAT_START_ORGS`. The flag `FORGE_ORGS` is on for each organization since 2026-12-28, 06:01 UTC. So each merged part is live after its release. `AGENT_ANSWER_CHANGE_ENABLED` is on in production, so that release condition is met. There is no migration and no change of the Foreman. No real machine ran them.

**FORGE-11 · Flip.** The owner flips the flag, makes the two tokens and installs the Foreman on one PC. **Done when** the machine row shows on production with its CLIs, and one test job runs. The evidence is a comment on the task.

### 14.3 Rung 3: fix a bug

**FORGE-12 · The fix order.**
- **Scope.** B1, B2, B4, B8 and B9 of §9.
- **Done when.** R8: an agent that calls the start of a fix gets 403. An item with an unknown source counts as outside. A claim of a fix from a connection with a mail scope, with two projects or with personal tasks gets 403. After two failed fixes, a start without a comment gets 409.
- **Verify.** `uv run pytest tests/unit/test_forge_fix_r8.py tests/unit/test_projects_intake_attach_r8.py -q`
- **Fence.** `test_forge_fix_r8.py` (new), with one case for each rule, red first.
- **Status (2026-12-11).** B4 and B8 are built, dark behind `FORGE_FIX_ORGS` (empty by default), with no migration. The answer 1f941df0 on task 5965 narrowed the first slice to these two rules. The owner has not confirmed it yet. B1, B2 and B9 are still open.

  `agent_run_starts.check_fix_claim` refuses an agent call on a task with an open fix order with 403 `fix_needs_pinned_connection`. Each door that gives an agent a run calls it. The doors are the claim, the agent self-add of `set_assignees`, the gate `agent_runs._gate_task` and `agent_runs.check_fix_run`. The gate holds a start, an adoption and a takeover after the lease. `check_fix_run` holds each agent write on one run, such as the activity, the plan, the finish and the release. A claim with no `start_order` gets the same check.

  A person's call is as before, and the edge has a fixed text for the code.

  The connection must be a box connection with `projects:read` and `projects:write` only. Its one pin must be the project of the task, and it must have no personal tasks. A pin of the parent project is outside the pin.

  A pin also reaches each child project (`core._AGENT_REACH_SQL`). So each child project of the task's project must be in `left_out_projects` of the connection, else the call gets the 403. This choice fails closed, and the owner may relax it. The R8 fence of B4 is `test_forge_fix_r8.py`. The hermetic fence of B8 is `test_forge_nomerge_fence.py`.

  An order is open by its derived state (`_STATE_SQL`). A `waiting` or `taken` fix order is open only while its run is open. So when a person releases or stops that run, B4 no longer binds the task, and the owner may change this. A `running` or `stopping` fix order stays open after its run ends. If its machine never reports again, the order stays open until FORGE-20 writes its end. This gap is latent, because no code writes the kind `fix` yet.

  Two known limits stay for a later slice. First, a person can add a child project under the pinned project while the fix runs. Then each call of the pinned agent gets the 403, because the rule fails closed. Only a release by a person then gets the agent out of its fix run.

  Second, B4 binds the claim, the self-add, the start and each write on a run. It does not bind a write on the task itself. So an agent with no pin can still change the fix task, for example close it.

**FORGE-13 · The clean room.**
- **Scope.** B5 and B6. First read the official page of each CLI for one hour. Find its sandbox, and its setting for one MCP connection. Then build the clean-room part of the adapter.
- **Done when.** A job in the clean room prints its environment, and the test finds no name outside the list. The job sees one MCP connection. For each adapter that says it has a sandbox, the job cannot read a file outside its worktree. An outside report on an adapter without one reads `refused`, `no_sandbox`.
- **Verify.** The test command of FORGE-1.
- **Fence.** The tests of the Foreman.

**FORGE-14 · "Ask an agent" on a bug.**
- **Scope.** On a task of the type Bug, the dialog of "Ask an agent" starts with the wish "Fix this bug" (UX-1). The strip after Accept in `TriageRail.tsx` opens the same dialog. The connection of rule B4 is made by the first press, with one question, and the person never names a token or a scope (UX-7). The result on the card: the cause, the two pictures, the pull request and the check.
- **Done when.** A press starts one fix. A second press shows the first. The button names the machine and the CLI before the press. It is absent for a reader who may not write the task.
- **Verify.** `cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/projects`, then the visual review.
- **Fence.** `TriageRail.test.ts`, extended.

**FORGE-15 · The second agent verifies.**
- **Scope.** B7. When a fix reports a pull request, Metorite makes one check subtask and one order of kind `verify`. It picks another CLI when the seat has one. The result is a `review` job record (SF-10).
- **Done when.** R8: one pull request gives one check. The run of the fix cannot claim the check. A failed check sends the fix back once, and the second time it goes to a person.
- **Verify.** `uv run pytest tests/unit/test_forge_fix_r8.py tests/unit/test_agent_review_record_r8.py -q`
- **Fence.** `test_forge_fix_r8.py`.

**FORGE-16 · Flip.** The owner flips `FORGE_FIX_ORGS` for HathiLabs. **Done when** one bug of the team has a checked pull request.

### 14.4 Rung 4: several machines

| Slice | Done when | Verify | Fence |
|---|---|---|---|
| FORGE-17 | R8: two seats with one `machine_key` give one machine, and `room_for` counts the memory once. A job whose task the reader cannot open gives a count only. An admin's read of a personal seat of another member returns only the allowlist keys of §5.2 while the switch is off. It returns the whole row while the switch is on. A member reads the whole row of the own seats. With `FORGE_FLEET_ORGS` off, the read is as today. A job comes from `pm_agent_run_starts` (§6.3). A call of the old `instance` gets 409 `seat_copied` and sets `copied_at`. The sync of that seat then gives no order until a new sign-in (§6.2). "No order" includes `update` (§20.6). Organization B gets no row. A read of 901 machines gives every one across the pages, and the seats of one machine never split (§6.3). | `uv run pytest tests/unit/test_forge_machines_r8.py tests/unit/test_forge_machine_privacy_r8.py tests/unit/test_agent_box_health_r8.py tests/unit/test_capacity_advice.py tests/unit/test_capacity_advice_map_r8.py tests/unit/test_agent_registry_machines_tool.py -q` | `test_forge_machines_r8.py` and `test_forge_machine_privacy_r8.py` (new). Red first: drop the allowlist filter, and the test of the privacy fence must fail. The structural case fails when a key outside the allowlist reaches the admin row of a personal seat. `test_agent_box_health_r8.py` also proves that the upsert of a report never writes `copied_at` or the switch |
| FORGE-18 | Two people on one server show as one row with two people. The count of machines is right. Two names of one machine make one group. A session with no Foreman still matches by name | `cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/projects` | `agentTree.test.ts`, `MachinesPanel.test.ts`, extended |
| FORGE-19 | R8: an admin cannot approve a seat that its person did not offer. A person cannot approve an own seat without the permission. A copied machine number opens nothing. A revoke of the approval stops new jobs at once | `uv run pytest tests/unit/test_forge_checks_r8.py tests/unit/test_forge_machines_r8.py -q` | `test_forge_checks_r8.py` |
| FORGE-20 | R8: a move ends the old run and opens one new run. The old agent's next write gets 409. Nothing moves with no press. A silent laptop gives one line in "Needs you", and not one for each job. When a member answers a run whose order is `running` or `stopping` and whose Foreman is silent, the "Needs you" line says that Metorite saved the answer but no agent reads it. For a `running` order, it offers the press of FORGE-4c. For a `stopping` one, it offers Release. Each one stays a person's press | `uv run pytest tests/unit/test_forge_move_r8.py tests/unit/test_agent_run_sweep_r8.py tests/unit/test_waiting_seam_r8.py -q` | `test_forge_move_r8.py` (new) |
| FORGE-21 | A change of a tracked file reaches the side branch in 10 minutes. A file that git does not track never does. The main branch never moves. A failed push logs one line and stops nothing | The test command of FORGE-1 | The tests of the Foreman |
| FORGE-22 | R8: a stop of a machine, a person, a project or the company stops each running job and refuses a new one. A member stops only own jobs. Only an admin lifts a stop of the company | `uv run pytest tests/unit/test_forge_stop_r8.py tests/unit/test_agent_pause_r8.py tests/unit/test_agent_policies_r8.py -q` | `test_forge_stop_r8.py` (new). SW-96 makes `test_agent_pause_r8.py` |

**FORGE-23 · Flip.** The owner flips `FORGE_FLEET_ORGS` for HathiLabs and installs the Foreman on a second machine. **Done when** both machines show, and one job ran on each.

### 14.5 Rung 5: a company

| Slice | Done when | Verify | Fence |
|---|---|---|---|
| FORGE-24 | R8: each mode of §5.3 gives its machines. A project inside an "own machines only" project cannot loosen it. A machine on a list serves no other project. With the policy store off and a stored row, the job is refused. A job that moved to a wrong machine stops | `uv run pytest tests/unit/test_forge_project_machines_r8.py tests/unit/test_agent_policies_r8.py -q` | `test_forge_project_machines_r8.py` (new). Its structural case: one function picks a seat, and it always reads the mode |
| FORGE-25 | An admin sets the mode and picks machines. A member reads it. A read in project A never names a machine of project B | `cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/projects` | A vitest (new) |
| FORGE-26 | R8: the 11th job of a person waits. Two people with ten jobs each on one machine take turns. An answer goes before a new job of the same person. The 61st order in an hour gets 429 | `uv run pytest tests/unit/test_forge_line_r8.py -q` | `test_forge_line_r8.py` (new) |
| FORGE-27 | R8: a report of ten running jobs writes one statement, at most once in 4 minutes, and the ten runs read `working`. A run with no report reads `stale` after 5 minutes. A lost Redis key reads "not known". The text of §8.3 is in each place, and the instructions stay under 4,096 characters | `uv run pytest tests/unit/test_foreman_sync_r8.py tests/unit/test_agent_run_sweep_r8.py tests/unit/test_mcp_edge_prompts.py tests/unit/test_mcp_edge_context.py -q` and `node --test .claude/hooks/subagent-report.test.mjs` | `test_foreman_sync_r8.py` |
| FORGE-28 | The unit `acb-forge` serves `/foreman/*` of `mcp.metorite.com`, with its own pool. The edge serves it no more. A held call ends in 25 seconds, and an order ends it at once | `uv run pytest tests/unit/test_db_engine_seam.py tests/unit/test_foreman_sync_r8.py -q` | `TestThePoolCeilingFitsThePoolerInFront`, extended with the third process. The service imports no gateway module, as the edge does not |
| FORGE-29 | Each line of §8.6 passes, and its numbers stand in §8.6 | `ACB_ENV=dev uv run python scripts/foreman_load.py --foremen 1000 --jobs 10` | Its result on the task. Advisory (R7) after the first pass |

**FORGE-30 · Flip.** The owner raises the limit of the database connections, installs the service and picks the first customer. It needs FORGE-29 first. **Done when** a Foreman of that customer runs one job.

---

## 15. Fences

| Rule | Fence | State |
|---|---|---|
| An order holds ids, numbers and closed words only | `tests/unit/test_foreman_wire.py`, and a test of the Foreman | New, FORGE-4 and FORGE-7 |
| One start for one order | `tests/unit/test_foreman_sync_r8.py`, and the journal test of the Foreman | New, FORGE-4 and FORGE-7 |
| Only a revoke by a person stops the jobs of a machine | `tests/unit/test_foreman_door.py` and `tests/unit/test_foreman_door_r8.py` | Binds now (FORGE-4b) |
| One open run for each task | The index of migration 289, and its tests | Binds now |
| A job runs only at a seat of its own member | `tests/unit/test_forge_checks_r8.py` | New, FORGE-3 |
| Nothing that a machine sends widens a right (D140.2) | `tests/unit/test_agent_label_fence.py`, extended | New case, FORGE-4 |
| "Own machines only" holds | `tests/unit/test_forge_project_machines_r8.py` | New, FORGE-24 |
| No token and no login of a provider in the machine record | `tests/unit/test_agent_box_health_no_secret.py` | Binds now |
| An update order holds an id and one word of a fixed list, and goes down one time | `tests/unit/test_foreman_wire.py` and `tests/unit/test_forge_cli_update_r8.py` | Binds now (CLI-3b) |
| One writer of the machine record | `test_one_channel_writes_the_machine_record` in `test_agent_box_health_r8.py` | Binds now |
| A person starts a fix, and its agent reaches one project | `tests/unit/test_forge_fix_r8.py` | New, FORGE-12 |
| No part of the Forge merges | `tests/unit/test_forge_nomerge_fence.py`, a structural case | New, FORGE-12 |
| No start from the chat without the press of the member | `tests/unit/test_start_agent_tool.py` | Binds now (FORGE-W4) |
| No new nav entry | `nav.test.ts` | Binds now |
| The processes fit the database limit | `TestThePoolCeilingFitsThePoolerInFront` | Binds now |
| The account check, the memory check and the checks on the machine | None | Advisory (R7, §5) |

---

## 16. Verify commands

Run these for each slice, with the files that §14 names.

1. `bash scripts/dev_db.sh`, then `eval "$(bash scripts/dev_db.sh --export)"`. Without a database, the R8 tests skip and the run reads green.
2. The command of the slice, under `timeout`.
3. `uv run python scripts/affected_tests.py --run`
4. For a screen: `cd workbench/control_plane && npx tsc --noEmit`, then the named vitest files, then the visual review.
5. For this spec: `uv run pytest tests/unit/test_index_completeness.py tests/unit/test_doc_names_resolve.py tests/unit/test_decision_ids.py tests/unit/test_board_index.py tests/unit/test_cohesion_map.py -q`

---

## 17. Open questions

| # | Question | Recommendation | Blocks |
|---|---|---|---|
| Q1 | Which name do customers see after 15 December? | **"Aroh Forge" and "Aroh Foreman".** The name comes from the brand layer, as "Aroh Connector" does. HathiLabs keeps "Metorite Forge" inside | FORGE-8, because the program shows its name |
| Q2 | May an admin see the memory, the account and the limits of a personal machine? The approved page says no. On 2026-11-30 the owner asked to see the machines "across the different people" with their capacity | **No by default, and the person can turn it on.** One switch on the own machine: "Show my machine's room to admins". A company machine always shows its room. HathiLabs turns the switch on for its own people, so the view of today stays | **Answered 2026-12-11** (Vijay, 00ee6943). §5.2 holds the rule |
| Q-A | How far does the switch of §5.2 reach? | **Each machine.** It matches "on the own machine". The other choice is each person, for all machines | FORGE-17, the store and the route of the switch |
| Q-B | How does the switch turn on for HathiLabs people? | **One production write that the owner approves at FORGE-23.** It is not in FORGE-17. The other choices are each person alone, or an organization default | FORGE-23 |
| Q-C | Does a member with a second seat on the same personal machine see its room? | **Yes.** §6.4 shows the memory once. The other choice is no | FORGE-17, the filter of the read |

---

## 18. What is not verified

- **The production flags.** This spec read no box. `AGENT_BOX_HEALTH_ORGS`, `AGENT_NOTICES_ORGS` and `AGENT_POLICY_ORGS` are "dark" because their specs say so.
- **The CLIs.** This spec read no vendor page. FORGE-1 names a page and a date for each flag, and FORGE-13 does it for the sandbox.
- **The numbers of §8.** They are a calculation. FORGE-29 measures them.
- **The machine number inside a container, and in a Linux that runs inside Windows.**
- **The code of FORGE-1.** It was in build on the day of this spec. It merged later as `929f14bed1`.

---

## 19. Places: where an agent runs (FORGE-CLOUD, task 6532)

**Status: APPROVED by the owner on 2026-12-23 (task 6532, answer 5e833ac8), with the three recommendations of §19.9.**
CLD-1 is merged (pull requests 4842 and 4856). CLD-3 is built (task 6562): CLD-3a is the place record (migration `agent_cloud_places`), and CLD-3b is the hand-off on the screen. All are dark behind `FORGE_PLACES_ORGS`. The test of a real codespace (CLD-S1) still needs its own yes.

**The owner asked on 2026-12-23** to run, open and steer agent sessions in any place. A place is a PC, a company server, a remote PC or a cloud environment. The research with its sources is the CLOUD-0 comment on task 6532 (read 2026-12-23). The mock-up is `project-docs/research/forge_places_2026-12/index.html`.

### 19.1 The place model

A **place** is where a run starts. It is a view over things that exist, and not a second machine record (§4.1).

| Kind | Group on the screen | What it is | Who pays | Metorite starts it by |
|---|---|---|---|---|
| `computer` | Your computers | An editor sign-in, or a machine whose Foreman says `computer` (CLD-2) | The person or the company | The queue or the Foreman, as today |
| `server` | Company machines | Each other box: a VPS or a remote PC | The person or the company | The Foreman, as today |
| `codespace` | Cloud | A GitHub codespace that runs a Foreman | The member, or the GitHub organization that owns it | The GitHub API, then the Foreman |
| `claude_cloud` | Cloud | A cloud session on claude.ai | The member's Claude plan | A hand-off to claude.ai (§19.4) |

**Where the kind comes from.** An editor sign-in takes the `host_kind` of its newest run (`RunUse.kind`), and a `cloud` claim goes to Cloud. With no claim, it goes to "Your computers". A box cannot say its kind today: `agent_runs._box_place` writes `server` on each box run. So until CLD-2, each box is in "Company machines", also a laptop.

CLD-2 adds the field. The Foreman sends `computer` or `server` with its report, from whether the machine has a display. One nullable column of `agent_box_health` holds it (R6). The value changes only the group. It opens nothing (D140.2). FORGE-19 later decides which seat is a company machine.

A browser cannot tell which computer it runs on. So the first group is "Your computers", and not "This PC". Inside each group, the order of §11.4 stays.

**A cloud place has no connection.** Its id is the id of its record (§19.5). The list gives it as a row of its own, with `cloud_place_id`. CLD-3a adds the row as the key `cloud_places` of `GET /agent-access/connections`, and never inside `connections`.

**A `claude_cloud` start opens no run.** The cloud session claims the task, and its own `claim_task` opens the run. A queued run has no connection there, so the session would get the 409 `task_held` on its own task. A codespace start names its `cloud_place_id` in place of `connection_id`. It writes an order with an empty seat (§4.4), and the seat fills when the codespace registers.

The `place` of §11.4 gets four fields: `group`, `kind`, `state` and `price`. `agent_places.py` stays the one maker of a place. An old client reads the same fields as before: `name`, `detail`, `starts`, `starts_text`, `offer` and `order`. A cloud place has `starts` `when_open`. So the chat never picks a paid place by itself (§11.5 C5).

| `state` | Words on the row | When |
|---|---|---|
| `ready` | "Starts right away" | A Foreman called in the last 3 minutes |
| `full` | "Full, number 2 in line" | The line of FORGE-26 says so. CLD-1 does not draw it |
| `asleep` | "Asleep", or "Asleep since 21 Dec" | A stopped codespace, or a silent machine |
| `waits` | "Waits until you open it" | An editor sign-in, only while `FORGE_READY_ORGS` is off. §21.5 ends this state |
| `hand_off` | "You press send" | A Claude cloud place |

### 19.2 One picker

**With `FORGE_READY_ORGS` on, the picker offers ready places only (§21.6).**

"Where to run" is the choice behind "Change" (UX-2, UX-3). It adds no second start button (UX-1). The picker is `PlaceList` of `AgentPlacePick.tsx`, with one heading for each group. The agent block and the "Ask an agent" dialog use it.

The chat card shows one machine and no list (§11.5 C2), and the tool `agent_places` gives the model the groups and states. With one place, no list shows. "+ Add a place" is the last row of the list.

A member with no connected agent sees no change on a task (UX-6). That member, and a member with one place, add a place in Integrations, on the "AI agents" page.

A cloud row shows its size, its price and who pays. The price is a table in the code with the date that somebody read it. The words are "about $0.18 an hour, your GitHub bill". Metorite bills nothing and meters no money.

### 19.3 Add a place

"Add a place" opens one short list. Each row is one guided flow. It is on the "AI agents" page, and it is the last row of the picker.

**What each slice adds.** CLD-3a has the record and its two routes, and no flow on a screen. CLD-3b adds the flow of the Claude cloud only. The computer and server flow is CLD-2, and the codespace flow is CLD-6.

| Flow | Steps | What Metorite stores |
|---|---|---|
| **This computer or a company server** | The "Run agents on this machine" steps of FORGE-8. FORGE-8a, FORGE-8b and FORGE-8c are merged, and the dialog is FORGE-8d-1. They give one command that installs the Foreman. The person runs it on that machine. Metorite needs no SSH and no Tailscale, because the Foreman calls Metorite (D268.2) | The machine record, as today |
| **GitHub Codespaces** | Connect GitHub. Pick a repository, a branch, a size and an idle stop. The repository needs the Metorite devcontainer Feature, and the flow shows the lines to add. In the first session the member signs in to Claude and to the Metorite MCP, one time | A member-scope GitHub token in the connection registry (`SCOPE_MEMBER`), and the place record of §19.5 |
| **Claude cloud** | Add the Metorite connector in claude.ai. Pick the repository there | The place record of §19.5, with no secret |

### 19.4 The Claude cloud place

- **No Claude login comes to Metorite.** Metorite collects and stores no `setup-token` and no session token. The vendor forbids it.
- **The first form is a hand-off.** "Start" copies a short prompt with the task id and opens claude.ai/code. The member sends it there. The session claims the task through the Metorite connector and gives its link as `external_link`. The card then looks like each other run.
- **The second form is the fire token** of a scheduled task (the API trigger). It starts at once and returns the session link. It is experimental. The vendor does not say whether a product may store such a token. It builds only on a yes of the owner (§19.9 question 2). This place and the chat hand-off DX-8 of `external_agent_dispatch.md` share one job. CLD-3 reuses it when DX-8 builds first.
- **What CLD-3b built.** The prompt holds the task number, the task id, the task link and the words of the member. It never holds the title, the description or a comment, because other people write those. A copy that fails opens nothing, and the card says so. The card stays open and looks for the claim. Then it shows the run.
- **Where the member picks it.** The agent block and the short dialog of one task offer it. A bulk ask does not. It is the first choice only for a member with no connection. With the place record, the picker hides a claude.ai connection of the kind `claude_cloud`, so one place gives one row.
- **Metorite cannot read or stop a cloud session**, because no documented API does it. The state comes from the agent's own reports. "Stop" sends the stop to the run, and the card says "Archive it on claude.ai".

### 19.5 Codespaces

**Test first (CLD-S1).** Two facts decide whether an unattended agent can work there, and no page of GitHub states them. The first is whether `postStartCommand` runs when no client connects. The second is whether a working agent with no terminal output counts as idle. Default idle stop is 30 minutes. A codespace lives 12 hours at most.

One test on a real codespace answers both. When the test fails, the codespace place is not built in this form.

**The place record.** A tenant table, `agent_cloud_places`, with FORCE ROW LEVEL SECURITY (R5). CLD-3a built it with the member, the kind and the time of the add. A member has one `claude_cloud` row at most. It holds no repository in that slice, because the member picks the repository on claude.ai.

`routes/agent_cloud_places.py` is the one writer. Only the member who owns a row reads or deletes it. An admin gets no read, and a signed agent gets 403. A member purge deletes the row.

For a codespace, CLD-6 adds nullable columns: the repository, the branch, the size, the idle minutes, the codespace name and the box connection that registered.

It holds no secret and no fact of a machine. The facts of a machine stay in `agent_box_health`. Metorite starts and stops only the codespaces in this table.

**The start.** A Foreman cannot wake a stopped machine. So the start door calls GitHub first: it starts or creates the codespace, with `idle_timeout_minutes` and `retention_period_minutes` set. It writes the start order in the same step.

The order waits with an empty seat and the reason `offline`. The Foreman takes it when the codespace is up. A codespace that does not register in 10 minutes reads "The codespace did not start", and Metorite stops it.

**The 12 hour limit.** GitHub stops the codespace at 12 hours. The card then says so, and the pushed branch keeps the work. A new start continues it.

**The Foreman token.** A secret of a codespace is an environment variable that the agents can read. So Metorite never puts a box token there. It puts a one-time code there, which lives 10 minutes and works one time.

The Foreman trades the code for its token, keeps the token in its own file and removes the variable before it starts an agent. The agents never get a `box:runner` token (§4.2). `foreman connect` reads a token only at a terminal today, so the code needs a new door. Metorite writes no Claude credential.

### 19.6 Every run looks the same

The card, the state lines (§11.3), Stop and the steer box are one for all places. **"Open session" is the popover of task 6524, and §19 adds no second popover.** Task 6524 defines `reach` in §11.9. STEER-2 built the button and the popover (pull request 4854).

| Kind | Link in the popover | Command in the popover |
|---|---|---|
| Computer and server | The Remote Control link, when the session has one | `claude attach <id>` on that machine |
| Codespace | The Remote Control link, else the codespace page | `gh codespace ssh -c <name> -- claude attach <id>` |
| Claude cloud | The session link | None |

The steer box sends the notice of SW-64. The agent reads it at its next Metorite call, in each kind of place.

### 19.7 Stop and cost rules

1. **Cloud places are off by default.** An org admin turns each kind on.
2. **Each paid place has two idle stops.** GitHub holds `idle_timeout_minutes`, so the stop works when Metorite is down. Metorite also stops a codespace when its last run ends and the idle minutes pass.
3. **The admin sets three caps.** They are the running codespaces of each member, the largest size and the longest idle stop. The defaults are 1, 2-core and 30 minutes.
4. **The price shows before the start.** The card shows "about $X so far", which is the awake time multiplied by the list price. It is an estimate, and it reads so.
5. **A stop keeps the disk. A delete loses it.** Metorite asks before a delete. GitHub deletes a stopped codespace after 7 days, which Metorite sets as the retention.
6. **A member who leaves** gets a stop of each codespace in the record, then a revoke of the GitHub connection.
7. **A paid place needs the yes of the owner before its flag turns on.**

**Conflicts.** `building_blocks.md` §2 says "No second machine table" and "No token, key or login in Metorite". The place record holds no fact of a machine, so the first rule holds. The GitHub token breaks the second one.

D252 says that Metorite holds no key and no login, and D268.2 says that Metorite never calls a machine. A codespace start stores a member's GitHub token and calls GitHub. That widens both rules, so only the owner may approve it (§19.9 question 1). No provider login of an AI account is stored.

### 19.8 The slices

Each one ships dark behind its flag, and a HIGH one never shares a pull request (§14). The order is the build order.

| Slice (task) | What | Tier | Flag | Depends on |
|---|---|---|---|---|
| CLD-1 (6560) | The four fields of a place, the three groups and their states in `PlaceList` and in the chat tool. No new credential | STANDARD | `FORGE_PLACES_ORGS` | FORGE-W3, FORGE-W5 |
| CLD-2 (6561) | "Add a place" on the "AI agents" page, with the computer and server flow of FORGE-8. The Foreman reports the kind of its machine | HIGH | `FORGE_PLACES_ORGS` | CLD-1, FORGE-8 |
| CLD-3 (6562) | The place record (CLD-3a, built) and the Claude cloud hand-off: the prompt, the link on the run (CLD-3b, built) | HIGH | `FORGE_PLACES_ORGS` | CLD-1, task 6527 ("Open session") |
| CLD-S1 (6563) | The test on one real codespace (§19.5). The owner makes it or says yes to it. The result is a comment | LOW | none | The owner's yes |
| CLD-4 (6564) | The member's GitHub connection for Codespaces | HIGH | `FORGE_CODESPACES_ORGS` | CLD-S1 |
| CLD-5 (6565) | The devcontainer Feature, and the Foreman that connects with a one-time code | HIGH | `FORGE_CODESPACES_ORGS` | CLD-S1 |
| CLD-6 (6566) | Codespaces in the place record, and create, start, stop and delete | HIGH | `FORGE_CODESPACES_ORGS` | CLD-4, CLD-5 |
| CLD-7 (6567) | The admin's switch and caps, the two idle stops, the stop for a member who leaves, and the estimate on the card | HIGH | `FORGE_CODESPACES_ORGS` | CLD-6 |
| CLD-8 (6568) | The flip for HathiLabs, and the demo: a task starts in a codespace from a phone and stops by itself | LOW, OWNER-GATE | all | CLD-7 |
| CLD-9 (6569) | The fire token of a Claude cloud place. Built only on the owner's yes to question 2 | HIGH | `FORGE_CLAUDE_FIRE_ORGS` | CLD-3 |

**Done when, and the fence of each slice (R7).** Each test is a new file or a new case.

| Slice | Done when | Fence |
|---|---|---|
| CLD-1 | Each row of §19.1 has one group and one state. With the flag off, the read and the list are as before | `tests/unit/test_agent_place.py`, extended, and a vitest of the groups |
| CLD-2 | A member reaches the install steps in two presses from the "AI agents" page. A task of a member with no agent shows no change. A laptop that says `computer` shows in "Your computers" | A vitest of the flow, `test_foreman_wire.py` and `test_agent_place.py`, extended |
| CLD-3 | A hand-off run shows its session link on the card. The record has no column for a secret. Another member sees no row | `tests/unit/test_cloud_places_r8.py` and a vitest |
| CLD-S1 | The comment states both facts, with the minutes measured | Advisory |
| CLD-4 | The token sits in the encrypted blob. Another member cannot use it. A disconnect removes it | `tests/unit/test_codespace_connection_r8.py` |
| CLD-5 | A new codespace registers with no typed token. A code works one time. No agent environment holds a token or a live code. No log holds one | A test of the Foreman |
| CLD-6 | One press gives one codespace and one order. Metorite never stops a codespace that it did not record. A delete asks first | `tests/unit/test_cloud_places_r8.py` |
| CLD-7 | A kind that the admin did not turn on gets 404. A start over a cap gets a closed code. A codespace with no run stops after the idle minutes. A member who leaves gets a stop, then a revoke. The card shows the estimate of §19.7 rule 4 | `tests/unit/test_cloud_places_r8.py` |
| CLD-8 | On production, one task starts in a codespace from a phone, reports on the card and stops by itself. The owner sees it | Advisory: the walk (D265) |
| CLD-9 | The token sits in the encrypted blob and in no log. One press gives one fire | `tests/unit/test_claude_fire_r8.py` |

**Not in this design.** A sandbox that Metorite pays for (E2B, Daytona and others). A GitHub Actions place. Codex, Copilot and Jules clouds, which `external_agent_dispatch.md` owns.

### 19.9 Questions for the owner

| # | Question | Recommendation |
|---|---|---|
| 1 | Which cloud kinds come first? | The Claude cloud hand-off (CLD-3), then the codespace test (CLD-S1) |
| 2 | May Metorite store the per-task fire token of a member? | Not yet. Read the vendor terms first. Ship the hand-off |
| 3 | Who pays for a codespace? | Each member, on the own GitHub account. A GitHub organization may own it on a Team plan. Metorite never pays |

---

## 20. Coding CLI versions (FORGE-CLI, task 6573)

The owner asked that each machine keeps each coding CLI current, so that new
models work everywhere (chat, 2026-12-23).

### 20.1 What we found (2026-12-23, `metorite-home`)

- The native install of Claude Code updates itself in the background. The vendor
  page says this: https://code.claude.com/docs/en/setup.md (read 2026-12-23).
- `~/.claude.json` says `autoUpdates: false`, and also
  `autoUpdatesProtectedForNative: true`. The daemon log shows four new versions in
  three days, so the background updater runs.
- A new version takes effect at the next start. A live process keeps its binary,
  and `/proc/<pid>/exe` names it. Four processes ran 2.1.355 while 2.1.357 was
  installed.
- The vendor page says that the native installer deletes old versions. On this box
  four versions were still there. So a return to an older version uses
  `claude install <version>`, and does not count on a kept file.
- `DISABLE_AUTOUPDATER=1` stops the background check. `DISABLE_UPDATES` stops each
  update. `minimumVersion` stops a move below one version.
- `foreman agents` already reports each CLI that it finds, with its path and
  version (`agentsReport` in `src/jobs.mjs`). No second detector is built.

### 20.2 The design

- CLI-1 extends `foreman agents`. It adds three facts to each found CLI. It
  makes no network call and it writes nothing. The facts stay on the machine.
  CLI-3 puts them on the wire.
- The install method comes from the resolved path. A path under `node_modules`
  is `npm`. A path under `~/.local/share/claude/versions/` is `native`. Each
  other path is `unknown`, and native Claude Code on Windows is too.
- The date is the day of the last change of the program file.
- The live versions are a count of processes of this user, from
  `/proc/<pid>/exe`. Only native Claude Code on Linux has the field.
- An update uses the vendor's own updater. Foreman downloads no program itself.
- Foreman stops no session and restarts none.
- A pin is the setting of the vendor. A person writes it. Foreman reads it and
  shows it.
- Another CLI is one more entry of the adapter table. A person installs it,
  because it needs its own account.

### 20.3 Acceptance of CLI-1

| Check | Fence |
|---|---|
| A native path reads `native`, a path under `node_modules` reads `npm`, any other reads `unknown` | `apps/connectors/foreman/test/clis.test.mjs` |
| The date is the day of the program file, and a file that went away gives no date | The same file |
| The live versions count the processes of each version, a removed program file still counts, and a process that went away is skipped | The same file, with a fake `/proc` |
| With no `/proc`, the field is absent and the command still works | The same file |
| The output shows no path of a session and no argument of a process | The same file |

### 20.4 The update command (CLI-2)

`foreman agents update claude` updates one CLI. A person starts it, or the daily
check of §20.7 does.

- Only native Claude Code is in this slice. For each other CLI and each other
  install method, Foreman runs nothing and says why.
- Foreman reads the version. With no `N.N.N` version, it runs nothing.
- Foreman runs `claude update`. The vendor gets and installs the program.
- After it, Foreman runs `claude --version` and `claude --help`, through the same
  launcher path. Both start no model, so they cost nothing. Both must end with
  code 0.
- When a check fails, Foreman runs `claude install <version before> --force`. The
  return is good only when `claude --version` shows the version before.
- When `claude update` fails or takes too long, Foreman runs the two checks. If
  they pass and the version did not change, the result is "failed" and Foreman
  installs nothing. If a check fails, it returns to the version before.
- An unchanged version after a good update reads "no newer version".
- `update` and `install` have a limit of 10 minutes each. Foreman shows the last
  lines of their output through `redact`. A refusal or a failure ends non-zero.
- The background updater of the vendor can install the new version again. The
  output of a return says so.
- A setting of the vendor can block an update, such as `DISABLE_UPDATES`.
  Foreman shows the vendor's answer and changes no setting.
- One update runs at a time for each Foreman home. The lock is its own file and
  holds the process id. A live process holds it. A second file,
  `agents-update.child`, names the program that the update runs now (§20.7 C8).
- Foreman stops no session and restarts none. The output shows the live counts
  from §20.2, so a person sees which versions still run.
- Three paths lead to this command: a person in a terminal, the daily check of §20.7, and
  one order of Metorite (§20.6). Only a person turns on the second and the third. No chat,
  job or screen path starts it. An agent with a shell can still run it, so for such an
  agent the rule is advisory (R7).

Built on 2026-12-23 in `src/cliupdate.mjs`. The build adds these details:

- A check fails when `claude --version` gives no `N.N.N` version. Each check has a
  limit of 60 seconds.
- `claude install <version before> --force` runs from the program file of the
  version before, when that file is still there. So a new program that does not start
  cannot block the return. With no such file, the launcher runs it.
- When `claude update` fails, the version changed and both checks pass, the result
  is "failed". Foreman installs nothing and shows both versions.
- The lock also holds the start time of the process. So another process that gets
  the same id does not hold it.
- When the return fails, the output gives the full path of the kept program file
  and the command to run. With no such file, it names the setup page of the vendor.
- A signal to Foreman ends the updater and frees the lock.

We measured the return on 2026-12-23 with the real program, versions 2.1.356 and
2.1.357. It ran in a new `ubuntu:24.04` container with its own home folder.

| Command | Result |
|---|---|
| The kept 2.1.356 file runs `install 2.1.356` | Code 0 and a success text. The launcher does not move |
| The kept 2.1.356 file runs `install 2.1.356 --force` | The launcher moves to 2.1.356, also from a broken launcher. `autoUpdatesChannel` does not change |
| The launcher is at another version and runs `install 2.1.356` | The launcher moves, also with no `--force` |

Known limits. When a person or a signal stops Foreman between `update` and the
checks, no return runs. A stop during `install` leaves no good return either. The
two checks show that the program starts, and not that a model call works. The
`install` of the vendor can also remove an npm copy or a shell alias of `claude`.
We read this in the texts of the program, and we did not see it happen.

| Check | Fence |
|---|---|
| An npm install, an unknown install and another CLI run no program, and give the reason | `apps/connectors/foreman/test/cli-update.test.mjs`, with a fake `claude` |
| A good update runs `update` one time, then the two checks, and reports both versions | The same file |
| A failed check runs `install <version before> --force`, and the result says failed | The same file |
| A second update at the same time is refused, and a lock of a dead process is not held | The same file |
| With no readable version nothing runs, a failed `update` with good checks installs nothing, and an unchanged version reads "no newer version" | The same file |
| No other module of `src/` imports the update module | The same file |
| No version text that is not `N.N.N` reaches `install` | The same file |

Verify: `node --test apps/connectors/foreman/test/*.test.mjs`, then §16 item 5.

### 20.5 The versions on the machine row (CLI-3a, task 6676)

A member opens the Machines panel and reads each coding CLI of a machine with
its version, such as "Claude Code 2.1.357".

- The data is in `agent_box_health.agents`, which the sync of the Foreman
  writes. No migration.
- While `FORGE_CLI_ORGS` holds the org, each row of `GET /agent-machines` and
  of `list_agent_machines` has `clis`: `[{agent, version}]`, or null for no
  stored list. Off, the key is absent.
- The Foreman takes the number from the version line before it cuts the text.
  An older Foreman cuts the whole line at 20 characters. So the server shows no
  version for a line of that length when the number is absent or reaches the cut.
- The server takes the number from the version line of the CLI. It drops each
  control and format character and clips the text. The tool wraps the key and
  the version as untrusted text.
- The page names a known key, such as `claude`. It shows each other key as it is.
- Each reader of a row is as before. `AGENT_ACCOUNT_PRIVACY_ORGS` does not hide
  `clis`, because a version is not account data.
- The row makes no claim that a version is the newest one. The words of §20.8
  are not such a claim. The CLI itself refused to start. Metorite has no
  source for the newest version. "Update now" is task 6654.
- Known limit: the list is the last report of the Foreman. When the Foreman
  stops and another reporter keeps the machine online, the list stays.

| Check | Fence |
|---|---|
| With the flag off, a row has no `clis` key | `tests/unit/test_forge_cli_versions.py` |
| The flag holds one org and not another | The same file |
| The number comes from the version line, a control character goes, and a bad key drops | The same file |
| The tool gives the same list, each string as untrusted text, and no key when the gateway sends none | The same file |
| The SQL reads the stored column on a real database | `tests/unit/test_agent_box_health_r8.py` |
| The row shows a label for a known key and the key for another, and nothing with no list | `workbench/control_plane/src/app/projects/lib/agentMachines.test.ts` |

Verify: `uv run pytest tests/unit/test_forge_cli_versions.py tests/unit/test_agent_box_health_r8.py -q`,
then §16 items 3 and 4.

### 20.6 Update now (CLI-3, task 6654)

**Status (2026-12-27): CLI-3b is BUILT, dark, and merged as `8d499c2146` (pull request 4957). CLI-3c
is BUILT and merged as `add1b98acd` (pull request 5233). Its setting is off by
default, and only a fake Claude Code and a fake Metorite ran it. CLI-3d is not built.**

An org admin opens the Machines panel and presses "Update now" on a coding CLI.
The machine runs the command of §20.4, and the row shows the result. The chat
has the same act.

**What the demo needs.** FORGE-7b (`46d6e288e8`) starts the sync loop in `foreman watch`
when a runner token is saved (§14.2 FORGE-7). A machine with no runner token does not
call `POST /foreman/sync`, so its `clis` of §20.5 is empty. The demo needs CLI-3c, CLI-3d
and a machine with a runner token.

#### Scope

In: Claude Code with the native install, one machine and one CLI for each press.

Out: a schedule (CLI-2b, §20.7), all machines at once, another CLI, a version choice, a
return on request, and a stop of an update that runs.

#### Who may ask

- The caller holds `admin:settings:manage`, through `require_permission`. It is the
  permission that §5.2 names for the approval of a company machine.
- The caller is a person. The route is absent from `agent_oauth.MCP_WRITE_ROUTES`,
  so branch 0 refuses a signed agent first, with 401. Each other caller that is not a
  person gets 403 `member_only`.
- **A test of `user.agent` is not enough.** The internal caller with no member holds
  each permission. The legacy fallback gives the role `agent_service` this permission
  (`access.legacy_access`). A dispatched run and a sandbox call hold the access of
  their member. `box_health.is_person` refuses each one.
- `cli_can_update` is empty for each caller that is refused here.
- The organization is the bound tenant and the caller is the session (R5). The
  path names a connection. A machine of another organization gives 404.
- The person of a machine who is not an admin uses `foreman agents update claude`.

#### The machine must agree first

- **Default: off.** The person of the machine runs `foreman config cliUpdates on`,
  beside `remoteControl` in `src/store.mjs`. `off` ends it.
- Foreman refuses `on` when the environment shows an agent, as `foreman allow --commands`
  does. An agent with a shell can still edit the file, so that part is advisory (R7).
- Foreman reads the setting at each sync, and again before it starts an update.
- `foreman watch --off` does not stop an order, as it does not stop the daily check of
  §20.7. That switch stops new agents. `foreman config cliUpdates off` ends the consent.
- **Known limit.** The setting holds no organization, and `foreman uninstall` keeps the
  settings. So the consent stays when the machine later connects to another organization.
- Metorite cannot turn it on. A company machine has the same default.
- **Why.** §5.2 says that an admin cannot start work on a personal machine. An update
  runs a program as another person. So the consent sits on that person's machine.
  This setting is the one exception to that line of §5.2.
- **With FORGE-17.** Its allowlist hides `clis` of a personal machine from an admin.
  It must keep `clis`, `cli_update` and `cli_can_update` for a machine that agreed.
  The slice that ships second makes that change.

#### The wire (extends §4.2)

| Way | Key | Holds |
|---|---|---|
| Up | `cli_updates` | A list of at most 8 CLI keys that this machine lets Metorite update. Today only `claude`. Foreman sends it only while the setting is on and the install is native. `foreman watch --once` never sends it, and `--agent` with another CLI leaves `claude` out. An absent key means no |
| Up | `cli_update` | One object: `order_id`, `state` and `result`. Foreman sends it until a sync that holds it gets a 200. A result that Metorite has not had goes before a `running` state |
| Down | `update` | A list with at most one order. Its keys are `order_id` and `agent`, and no other |

- `agent` comes from the fixed list `agent_oauth.UPDATE_CLI_KEYS`, which holds
  `claude` only. The Foreman holds its own copy. A test of CLI-3c pins the two.
- `cli_updates` takes each key with the shape of a CLI key. So a newer Foreman gets no
  422. The server acts only on a key of the fixed list.
- `state` of `cli_update` is `running`, `ended` or `refused`. `running` has no result.
  The other two need a word of their own list ("The result", below).
- An order never holds a version, a path, an argument, a command or a text.
- The answer has the key `update` only when an order goes down. Else the answer is the
  same as today.
- **The edge checks the order.** `foreman_door` passes a valid `update`. It drops the
  key for another shape, logs that with no value, and passes `start` and `stop`. It
  never answers 503 for it, because the start orders already left the gateway.
- **The order of the steps.** The report commits first, with the result in it. The start
  orders commit next, and the server takes the `update` last. A fault in the last step
  is logged, and the answer goes with no `update`.
- **An old Foreman** sends no `cli_updates`. So the row has no button, the route
  refuses, and no order goes down to it.
- **An old server** answers 422 to a key that it does not know (`extra="forbid"`).
  So CLI-3b must be on production before a Foreman with CLI-3c reaches a machine.

#### The store

The order is a slot on the machine record, `agent_box_health`. It is not a second
queue. `pm_agent_run_starts` cannot hold it, because its `run_id` and `task_id` are
NOT NULL, and an update has no run and no task.

One migration adds eight nullable columns with no default (R6). Its number comes at
build time (R1). The file name ends in `agent_box_health_cli_order.sql`.

| Column | Holds |
|---|---|
| `cli_updates` | JSONB, the list that the machine sent, at most 8 keys. NULL: the machine did not agree |
| `cli_order_id` | UUID, made by the server |
| `cli_order_agent` | The CLI key, with the shape of the CHECK in migration 705 |
| `cli_order_state` | `waiting`, `taken`, `running`, `ended` or `refused` |
| `cli_order_result` | One word of the table below, or NULL |
| `cli_order_at`, `cli_order_taken_at`, `cli_order_ended_at` | Times of the database clock |

- Each CHECK goes in `NOT VALID`, and the file then validates it, as migration 718 does.
- The table keeps its `organization_id`, its FORCE ROW LEVEL SECURITY and its policy
  (R5). The migration adds no table and no grant.
- `routes/box_health.py` stays the one writer of the table.
- `cli_updates` follows each sync of the Foreman, and an absent key writes NULL. The
  health report changes none of the eight columns.
- The row holds no name of the admin. The audit holds it. So the purge of that admin
  leaves nothing here, and the purge of the machine's member deletes the row.

#### The states

| State | When | Next |
|---|---|---|
| `waiting` | The admin asked | `taken`, or `expired` on the read after 1 hour |
| `taken` | A sync gave the order to the machine | `running`, `ended`, `refused`, or `lost` on the read after 45 minutes |
| `running` | The Foreman said that the update runs. Only `taken` moves to it | `ended`, `refused`, or `lost` on the read after 45 minutes from the take |
| `ended`, `refused` | The Foreman sent the result | A new press |

- **One order for each machine.** One conditional UPDATE writes a new order, and only
  when the derived state is not open. A second press on an open order returns that
  order with 200. Two presses at the same time make one order.
- **One delivery.** One conditional UPDATE moves `waiting` to `taken`. It names the
  calling connection and its member, the 1 hour limit, and a CLI key of this report.
  Metorite never sends an order again. When the answer is lost, the order reads `lost`,
  and the admin presses again.
- **A copied machine** (§6.2) gets no `update` while its seat is paused. FORGE-17 adds
  that test to `box_health.take_cli_update`.
- **No replay on the machine.** Foreman makes one file for each order id with `wx`,
  before it starts the update. An id that has a file starts nothing. The file goes 7
  days after Metorite had the result. The files are in `forge/updates`, and not in the
  journal, because the journal has a limit of 2,000 files.
- The file holds the organization, so no other organization gets the result. It also
  holds the process id and the start time of the update.
- The update command saves its word in a second file beside it. So each file has one
  writer and needs no lock, and a program that died holds up no sync.
- An order with no valid id cannot be reported. Foreman drops it, with a log line that
  holds no value of the order.
- **An offline machine.** The route refuses when `foreman_seen_at` is older than
  `BOX_OFFLINE_AFTER_S`. It does not read `reported_at`, because the health runner
  writes that too. A machine that goes silent after the press has 1 hour.
- **A restart of Foreman** does not end an update, because the update has a process of its
  own (`KillMode=process` on Linux, `AbandonProcessGroup` on macOS). After a restart, a
  saved result gives its word. A live process with the same id and the same start time
  gives `running`. Any other case gives `ended`, `lost`. No case runs the order again.
- **A late result** counts when its order id is still in the slot and the stored state
  is `taken` or `running`. A repeat of a stored result changes nothing. A result never writes a
  record of another connection.
- 45 minutes is more than the sum of the limits of §20.4, which is about 24 minutes.
- No sweeper writes `expired` or `lost`. The read makes them, as §4.3 does for `cancelled`.

#### The route

`POST /agent-machines/{connection_id}/cli-update`, with the body `{"agent": "claude"}`
and no other key.

| Case | Answer |
|---|---|
| The flag is off, or no such machine in the organization | 404 |
| The caller is a signed agent (branch 0) | 401 |
| The caller lacks the permission, or is not a person | 403 |
| An unknown CLI key or an extra key in the body | 422 |
| The machine did not agree, or its Foreman is too old | 409 `updates_not_allowed` |
| The Foreman is silent | 409 `machine_offline` |
| An order is open | 200 with that order |
| A new order | 201 with the order |

The server makes the tests in the order of this table. The answer holds
`connection_id`, `created` and `cli_update`. It holds no id of the order.

`GET /agent-machines` gets two keys while the flag is on. `cli_update` holds the
CLI key, the derived state, the result and the time of the last order.
`cli_can_update` lists the keys that this caller can update now. It is empty while an
order is open, while the Foreman is silent, and when the machine did not agree. The
server works it out, and the page makes no rule of its own. The derived states
`expired` and `lost` show in `cli_update.state`.

#### On the machine

- `src/forge.mjs` checks the order: its two keys, the UUID and the fixed list. It then
  checks the setting and that Foreman is not an administrator (`adminCheck`).
- It handles the `update` after the stops and before the starts. A fault here loses no start.
- **The update is a process of its own**, as in §20.7. The sync starts `foreman agents
  update claude --json`, detached, with the id of the order in an environment variable.
  The update command takes the signals of its process. So it never runs in the watcher,
  and Ctrl+C ends the watcher at once.
- That command calls `updateCli` of §20.4, so each refusal, the lock, the two checks and the
  return are the same. It saves one closed word for the order and never a sentence. The
  next sync reads that word.
- Only `foreman.mjs` imports the update module. So the import fence of §20.4 stays.
- An order needs the same sign-in and the lock of the loop. It does not need watching to
  be on.
- The update runs beside the loop, so the sync, the jobs and the stops continue. The
  loop syncs early when the update ends.
- When an update ends, Foreman reads its CLIs again before it makes the next report. So
  the result and the new version go in one report. Without this, the read of each 5
  minutes would show the old version for some time.
- **With the daily check (§20.7).** An order during the daily update ends `refused`,
  `busy`. A daily check during an order uses the try of that day and reads `busy`. An
  order never uses the try of the day.
- **Live sessions.** They do not block an update. Foreman stops no session and restarts
  none (§20.4). A live process keeps its version until its next start.
- **New starts.** While an update runs, Foreman takes no start of that CLI. It makes no
  journal file, so the lease of §4.5 ends and Metorite offers the start again. A start
  waits while the file of an order is open, because the new process takes the lock of the
  update only after a moment.

#### The result

The Foreman sends one word. The output of the updater, the error text and the versions
stay on the machine. The new version comes with `agents`, and §20.5 cleans it.

| State | Words |
|---|---|
| `ended` | `updated`, `unchanged`, `failed` (the CLI still works), `returned` (back at the old version), `broken` (no check passed), `lost` |
| `refused` | `not_allowed`, `not_installed`, `not_native`, `no_version`, `busy`, `admin`, `bad_order` |

- The body model refuses each other word with a 422, and the CHECK holds the same list.
- A stopped update, an unexpected error and a process that ends with no saved result all
  give `ended`, `lost`. They do not give `failed`, because that word says that the CLI
  works.
- Each refusal of `updateCli` has a closed `code`: `bad_order` for no CLI or another CLI,
  `not_installed`, `not_native`, `no_version` and `busy`. The daily check keeps its own
  words (§20.7), so it reads the first three as `refused`.
- The page and the chat hold one fixed sentence for each word. No text of the machine
  is in it. An unknown word reads "Not reported".
- `broken` reads: "Claude Code does not start on this machine. Its person must repair
  it there."
- `list_agent_machines` on the MCP does not give the two new keys in these slices.

#### The screen

- "Update now" shows on the CLI line only when `cli_can_update` holds the key. Its
  confirm uses the shared `ConfirmDialog`. The dialog names the CLI, the machine and
  its person, and says that open sessions continue.
- The machine card is one `Button`, so the new control sits beside it and not in it.
- The words follow UX-5 (§11.1). They never say "Foreman" or "order".
- The page never says that a newer version exists (§20.5).

#### The chat

- One new tool, `agent_registry_update_cli(machine, cli)`, sits beside
  `agent_registry_machines` in `agent_registry_tools.py`. It calls the one route.
- It shows ONE card through `_approved`, which calls `ask_tools.request_confirmation`.
  Only the member who asked can press it. With no person there, the answer is no.
- The card shows the CLI, the machine, its person and that open sessions continue.
- A machine name that fits two machines gives a question (§11.5 C4).
- After the press, the tool reads the machine again. A change sends nothing.
- The tool is not in `HELD_CARD_WRITE_TOOLS`. So a chat that read outside text does not
  hold it, and no late approve or stored call can stand for the press.
- `chat_parity.py` maps the new page call to the tool.

#### The audit

- The press writes one row through `acb_audit.record`: the action
  `agent_machine.cli_update`, the admin, the connection and the CLI key.
- The result writes one row, `agent_machine.cli_update_result`: the box stamp of the
  caller, the order id and the word. A result that changes nothing writes no row.
- As `audit_revoke` does, a failed audit write logs a warning and does not block.
- Foreman writes the order id and the word in its own log.

#### The flag

`FORGE_CLI_UPDATE_ORGS`, a list of organization ids, empty by default. It is separate
from `FORGE_CLI_ORGS`, because that flag opens a read and this one starts a program.

- The act needs three flags. The third is `AGENT_BOX_HEALTH_ORGS`: without it, the
  sync and the machines routes answer 404.
- The gateway reads the first two, and the edge reads neither. Both read the third.
- Off: the route is 404, the two row keys are absent, the tool is hidden and no order
  goes down. A `waiting` order then expires. The report is still accepted and stored.
- It does not need `FORGE_ORGS`.
- It is in `flag_registry.py`, `env_guard.py`, `.env.example`, `docs/flag_reload.md`
  and `work_plan.md` §6. The flip is OWNER-GATE, and the owner confirms §13 row 19 first.

#### The slices

| Slice | What | Tier | Gate | Depends on |
|---|---|---|---|---|
| **CLI-3b, first** | The server: the migration, the flag, the route, the sync, the edge door, the row keys and the audit | HIGH | AGENT-SAFE | CLI-3a |
| CLI-3c | The Foreman: the setting, the order, the closed codes and the result, against a fake Metorite | HIGH | AGENT-SAFE | CLI-3b on production |
| CLI-3d | "Update now" on the row, and the chat tool | HIGH | AGENT-SAFE to build, OWNER-GATE to flip | CLI-3b |

Done when, for each slice, its rows of the table below pass. The demo needs all three
slices and a machine that runs the sync of FORGE-7b. The owner presses "Update now" on production, and
the row shows the new version or "no newer version".

#### The checks

Each file is new unless the row says "extended".

| Rule | Slice | Fence |
|---|---|---|
| Only a person with `admin:settings:manage` asks. A signed agent gets 401, and a service caller gets 403 | 3b | `tests/unit/test_forge_cli_update_r8.py` |
| A service caller, a dispatched run and a sandbox call are refused | 3b | `tests/unit/test_forge_cli_update.py` |
| A fault of the `update` step loses no start order, and a fault of the start orders spends no `update` | 3b | Both files |
| Two organizations never meet, as the app role with FORCE RLS | 3b | The same file |
| Two presses at the same time make one order | 3b | The same file, with two sessions |
| One order goes down one time, and only to its own connection | 3b | The same file |
| No order goes down after 1 hour, to a machine that did not agree, or with the flag off | 3b | The same file |
| `expired` and `lost` come from the read, and a new press then works | 3b | The same file |
| A late result, a result of another order and a result of another connection | 3b | The same file |
| A health report leaves the eight columns, and a sync with no `cli_updates` clears that column | 3b | The same file |
| The press and the result each write one audit row, with no text of the machine | 3b | The same file |
| The keys of an order are `order_id` and `agent`, and the words match the migration | 3b | `tests/unit/test_foreman_wire.py`, extended |
| The flag off gives the answer and the row of today | 3b | `tests/unit/test_forge_cli_update.py` |
| The edge passes a valid `update`, and drops a bad one with a log line and no 503 | 3b | `tests/unit/test_foreman_door.py`, extended |
| One writer of the machine record | 3b | `test_one_channel_writes_the_machine_record`, extended with the new migration |
| The setting is off by default, and an agent environment cannot turn it on | 3c | `apps/connectors/foreman/test/cli-order.test.mjs` |
| An unknown key, a CLI not on the list, or the setting off runs no program | 3c | The same file, with a fake `claude` |
| The same order again, also after a restart, runs no program | 3c | The same file |
| Each refusal and each result of §20.4 gives one closed word, and no output reaches the body | 3c | The same file |
| The loop syncs during an update, and a start of that CLI waits | 3c | The same file |
| The next report after an update has the new version | 3c | The same file |
| Ctrl+C during an order ends the watcher at once, and the update finishes its checks | 3c | The same file |
| After a restart, a saved result gives its word, a live process gives `running`, and any other case gives `lost` | 3c | The same file |
| An order during the daily update reads `busy`, with one `update` call | 3c | The same file |
| A daily check during an order reads `busy`, with one `update` call. The order does not use the try of the day | 3c | The same file |
| `--once` and `--agent` with another CLI send no `claude`. An order still runs while watching is off | 3c | The same file |
| Another organization never gets a result, and an order with no valid id leaves no file | 3c | The same file |
| The two lists of CLI keys and the two lists of words are equal | 3c | `apps/connectors/foreman/test/forge-wire.test.mjs`, extended |
| The button shows only for a key of `cli_can_update`, and each word has one sentence | 3d | `MachinesPanel.test.ts` and `agentMachines.test.ts`, extended |
| No press gives no call, and a changed machine gives no call | 3d | `tests/unit/test_agent_registry_update_cli_tool.py` |
| The page call has a chat twin | 3d | `tests/unit/test_chat_parity.py` |

Each R8 test runs on a real Postgres, and each fence goes red first (R8).

Verify, after §16 item 1:

- CLI-3b: `uv run pytest tests/unit/test_forge_cli_update.py tests/unit/test_forge_cli_update_r8.py tests/unit/test_foreman_wire.py tests/unit/test_foreman_sync_r8.py tests/unit/test_foreman_door.py tests/unit/test_foreman_door_r8.py tests/unit/test_agent_box_health_r8.py tests/unit/test_flag_reload.py tests/unit/test_flag_registry.py tests/unit/test_mcp_edge_coverage.py tests/unit/test_tenant_coverage.py -q`
- CLI-3c: `node --test apps/connectors/foreman/test/*.test.mjs`
- CLI-3d: `uv run pytest tests/unit/test_agent_registry_update_cli_tool.py tests/unit/test_chat_parity.py -q`, then §16 item 4.

#### Questions for the owner

| # | Question | Recommendation | Blocks |
|---|---|---|---|
| CQ1 | Must the person of a machine agree on that machine first? | **Answered: yes** (owner, 2026-12-27, on task 6654). It is off by default, and one command turns it on | None |
| CQ2 | May the person of a machine, who is not an admin, press "Update now" for the own machine? | **Not now.** The task names an org admin, and that person has the local command | None |
| CQ3 | Do you approve the wiring of the Foreman loop, questions 1 to 4 on task 5960? | **Answered: yes** (task 5960). FORGE-7b built the wiring (`46d6e288e8`) | None |

### 20.7 The daily check (CLI-2b, task 6663)

**Status: BUILT and merged as `2245dd1a33` (pull request 5020). It is off by default,
and only a fake Claude Code ran it.**

A machine keeps its Claude Code current with no person. The person of the machine runs
`foreman config dailyCliUpdate on` one time. From then on, `foreman watch` starts the
command of §20.4 one time in 24 hours.

**The interaction.** The person turns the setting on in a terminal. `foreman watch --status`
then shows the setting, the last try and its result.

- `dailyCliUpdate` is not the setting `cliUpdates` of §20.6. That one lets Metorite ask for
  an update. This one lets the machine start its own update. Neither turns the other on.
- The watcher starts `foreman agents update claude --json` as a process of its own. The
  update command takes the signals of its process, so it does not run inside the watcher.
- One timer in `foreman watch` looks once a minute, so the loop of the read and the loop of
  the sync have the same check. No order starts it, and no server answer does.
- **`foreman watch --off` does not stop the daily check.** That switch stops new agents.
  To stop the daily check, run `foreman config dailyCliUpdate off`, or end the watcher.
- An npm copy, an unknown install, Windows and an administrator use no attempt. So the check
  runs soon after the person changes that.

| # | The rule | How |
|---|---|---|
| C1 | It is off by default, and then no process starts. Only the exact word `on` turns it on | `dailyCliUpdate` in `src/store.mjs` |
| C2 | Foreman refuses `on` when the environment shows an agent. `off` always works. No order and no server answer changes the setting | `foreman.mjs`. An agent with a shell can still edit the file, so that part is advisory (R7) |
| C3 | While it is on, one attempt starts in 24 hours, in the loop of the read and in the loop of the sync. `foreman watch --once` never starts one | The timer in `src/dailyupdate.mjs` |
| C4 | The attempt is on disk before the process starts. Two watchers or a restart give one attempt. A stamp more than 24 hours in the future counts for nothing | `daily-update.json`, under the lock of the store |
| C5 | A failure, a limit of time or a busy lock uses the attempt of that day. The watcher goes on | The stamp stays |
| C6 | Syncs, stops and running jobs go on during an update. A new Claude Code job waits in both loops, with no journal file and no spent attempt | The live lock of the update decides, also after a restart of the watcher |
| C7 | Ctrl+C ends the watcher at once. The update finishes its checks or its return | A process group of its own |
| C8 | After a SIGKILL of the update command, no second updater runs beside the one that it left. The next attempt ends that one only when the process id and the start time match | `agents-update.child`. With a start time that Foreman cannot read, the attempt is refused |
| C9 | On Windows, with an npm copy, with an unknown install and as an administrator, no updater starts. One plain line says why | The check before the attempt |
| C10 | `foreman watch --status` and `watch/watch.log` show the setting, the last time and the result. They show no output of the vendor and no token | One word of a fixed list, and versions as `N.N.N` |

The fence of each row is `apps/connectors/foreman/test/daily-update.test.mjs`, with a
fake `claude`.

Known limits.

- The check needs a watcher that runs. `foreman service install` starts it at sign-in (FORGE-8a).
- An updater that lost its command (C8) holds back no new job, because it has no limit of
  time. The next attempt, or a person who runs `foreman agents update claude`, ends it.
- Foreman writes the process id right after the start of a program. A SIGKILL between
  the two leaves an updater that no file names.
- A service manager that ends each process of a unit also ends the update. Its result then
  reads "stopped".
- A job that started a moment before the update keeps the old version, as each live
  session does (§20.2).

Verify: `node --test apps/connectors/foreman/test/*.test.mjs`, then §16 item 5.

### 20.8 Needs an update (CLI-4, task 6655)

**Status (2026-12-28): CLI-4a is MERGED as `c55b694532` (pull request 5246), dark behind
`FORGE_CLI_ORGS`. CLI-4b is not built, so no Foreman sends the value yet.**

**Decision (owner, 2026-12-27, answer `7b2fa491-594f-47cd-9920-5a3835b70db4`): "report".**
After a start fails because the coding CLI is too old, Metorite shows "needs an update".
It reads the needed version from the error. There is no model list and no picker.

**Scope.** Claude Code, and each job that ends `failed` on the machine. The words show
on the CLI line of the machine row (§20.5).

**Not in scope.** The task card, another CLI, the MCP tool, an automatic update and a
refused start. The result of the job stays `failed`.

**What counts as too old.** A failed job with one of these texts:

1. `Claude Code X does not support this model; version Y or newer is required`
2. `Claude Code X is older than the minimum version required by your organization's policy`
3. `Claude Code Y or later is required for your organization`
4. `your version of Claude Code (X) needs an update` with `(Y or higher) is required to continue`

- Foreman tests the error of the result line and the whole kept stderr. It never tests
  the text of the agent.
- Y must be `N.N.N`. With no Y, the value is `unknown`. A Y that is not higher than the
  installed version gives no mark.
- A usage limit wins over this rule.
- **Proof: `program text`.** The texts come from Claude Code 2.1.354 and 2.1.358. A run
  of the real 2.1.358 against a fake API gave text 1. It stood in the `result` of a line
  with `is_error: true`, after `API Error: 400 `. Nobody saw a real refusal. When the
  vendor changes a text, the job reads `failed` as today.

**The wire.** A row of `agents` may hold `needs_update`: `N.N.N` or `unknown`. Each
number has at most 6 digits. Foreman sends the key only when it has a value. An old
server answers 422 to it, so CLI-4a is on production before CLI-4b merges.

**When it goes.** Foreman keeps one note for each CLI: the version that failed and the
value. The mark goes when the installed version changes and is not below Y. It also goes
when a later job of that CLI ends `done`.

**The words.** "Claude Code 2.1.300. Needs an update: 2.1.326 or newer." With `unknown`:
"Claude Code 2.1.300. Needs an update."

**Known limit.** A background session (§11.9) keeps its error in a file of the vendor.
Foreman tests its text only when that session reads `failed`. We did not see that case.

| # | Slice | Criterion | Fence |
|---|---|---|---|
| N1 | 4a | The sync takes `needs_update` as `N.N.N`, `unknown` or absent. Other text, a control character or a longer value gets 422 | `tests/unit/test_foreman_wire.py` |
| N2 | 4a | A report with no key gives the stored row and the read of today | `tests/unit/test_foreman_sync_r8.py`, `tests/unit/test_agent_box_health_r8.py` |
| N3 | 4a | On a real database, the sync stores the value and the read gives it under `clis`. The next sync without the key clears it | `tests/unit/test_agent_box_health_r8.py` |
| N4 | 4a | With `FORGE_CLI_ORGS` off, no key shows. A bad stored value reads as none | `tests/unit/test_forge_cli_versions.py` |
| N5 | 4a | The line shows the two sentences, and the line of today with no value | `agentMachines.test.ts`, `MachinesPanel.test.ts` |
| N6 | 4a | `list_agent_machines` still gives only `agent` and `version` | `tests/unit/test_forge_cli_versions.py` |
| N7 | 4b | Each of the four texts gives the right value, from the result line and from stderr with later lines | A Foreman test |
| N8 | 4b | The same words in the text of the agent give no mark | A Foreman test |
| N9 | 4b | A usage limit, a lower Y and a Y that is not `N.N.N` give no mark | A Foreman test |
| N10 | 4b | The next report after the failed job holds the value, and does not wait for the 5-minute read. The result stays `failed` | A Foreman test |
| N11 | 4b | An update to Y or higher clears the mark, also after a restart. A later `done` job clears it | A Foreman test |
| N12 | 4b | With no mark, the report has no key. No error text reaches the report | A Foreman test |
| N13 | 4b | The pattern of the value is equal on both sides | A test that reads both files |

Verify:

- CLI-4a: `uv run pytest tests/unit/test_foreman_wire.py tests/unit/test_foreman_sync_r8.py tests/unit/test_forge_cli_versions.py tests/unit/test_forge_cli_update.py tests/unit/test_agent_box_health_r8.py tests/unit/test_foreman_door.py tests/unit/test_mcp_edge_coverage.py -q`
- CLI-4a, in `workbench/control_plane`: `npx tsc --noEmit && npx vitest run src/app/projects`
- CLI-4b: `node --test apps/connectors/foreman/test/*.test.mjs`

## 21. Ready places (FORGE-READY, task 7330)

**Status (2026-12-31): READY-1a (the server), READY-1b (the report of the Foreman, in pull request 5516), READY-1c (the screens) and READY-1d (the chat tools) are built, dark behind `FORGE_READY_ORGS`.** The server holds the rule, and Metorite holds the state of each slice. READY-1b merges only after READY-1a is on production (§21.4). The owner asked for it in chat on 2026-12-30. The words are the owner's:

```text
"We should only show the agent sessions that are actually live and running, or
PCs that are actually live and running ... We shouldn't delegate a project to
some PC or session that cannot take up work ... It should be a generic system
that should work for all."
```

This section changes the approved table of §19.1. It amends §4.2, §5, §11.4, §11.5, §11.6, §12 and §14.2 (FORGE-4c, the target) where they differ. Each change is dark behind `FORGE_READY_ORGS`.

**What is wrong today (read in the code, 2026-12-30).**

- `agent_places.py` offers each editor sign-in of the last 14 days, although nothing starts there by itself.
- A box token with no Foreman and with a call in the last 3 minutes reads "Starts right away". The call proves that an agent works there. It does not prove that a new one can start.
- `pick_agent` takes the first CLI that is signed in. It cannot know that the CLI has no way to Metorite. The Foreman then refuses the order with `agent_missing` (task 7041, point 1).
- A press on a machine with no folder or with no signed-in CLI writes an order that waits, for 24 hours at most.
- The Foreman reports no room and no limit. `bodyOf` in `forge.mjs` sends neither one. The stored `limits` (LIMIT-1b) are about Claude only.

### 21.1 The rule

A place is **ready** for a project only when all five conditions hold. A place is never "nearly ready".

| # | Condition | The fact | The codes when it fails |
|---|---|---|---|
| 1 | The Foreman of the machine synced in the last 3 minutes | `foreman_seen_at`, by the clock of the server | `not_a_place`, `no_foreman`, `offline` |
| 2 | One CLI there can take a Metorite task, and it is not signed out | `takes_tasks` and `signed_in` of `agents` (§21.3) | `foreman_old`, `agent_missing`, `signed_out` |
| 3 | The machine has a folder for the project | `folders` | `no_folder` |
| 4 | That CLI is not blocked: no room, a full account, or a sign-in that gave no answer | `blocked` of `agents` (§21.3) | `room`, `account`, `sign_in` |
| 5 | The member may use the machine for this project | The person check and the project check of §5, and the project is not archived | `not_your_machine`, `archived`, and 404 for a task that the member cannot see |

- **One CLI must pass conditions 2 and 4 together.** A machine with Claude Code at its limit and with another ready CLI is ready.
- **An order that names a CLI** is ready only when that CLI passes.
- **The order of the codes.** When more than one condition fails, the answer names one code. The order is: condition 5, 1, 3, 2, 4. So the next step is always the first one to do. `foreman_old` comes before `no_folder`.
- **More than one CLI fails.** The code is then the one of the CLI that is nearest to ready: a condition 4 code first, then `signed_out`, then `agent_missing`.
- **The take needs no test of condition 1.** A take happens only in a sync, so the machine is there. No sync means no take.
- **A failed condition 5 at the take** leaves the order `waiting` with no reason, as today. The member may no longer see the task, so the order says nothing.
- **Condition 5 grows with §5.3.** The machine mode of a project is not built (FORGE-24). That slice adds its check here, with the code `machine_not_for_project`.

### 21.2 One rule in one place

One pure function holds conditions 1 to 4. It is in the new module `gateway/agent_place_ready.py`, and it reads no database and no clock. The name `agent_ready` is taken: it is the "Ready" chip of §11.6a. The function first drops each CLI that fails condition 2 or 4. Then `pick_agent` makes the one choice from the rest.

| Caller | When | The facts |
|---|---|---|
| The list, `agent_places.make_places` | `GET /agent-access/connections` | The stored report of each own seat |
| The press, `agent_run_starts.py` | Before the insert of a new run | The stored report of the seat, read in the transaction of the press |
| The take, `_take_orders` | At a sync of the Foreman | The report of that sync |
| The restart on another machine, `_silent_target` (FORGE-4c) | The press "Start again" | As the press. The order keeps its CLI when that CLI is ready. Else the function picks one that is ready. Its codes `machine_silent` and `no_folder` become those of §21.1 |

**One clock.** The list, the press and the restart read "silent for 3 minutes" from the database clock, as `seat_facts` does. The list does not use the clock of the gateway for this.

**The server never compares a CLI by its name.** The machine says what each CLI can do. So a new CLI needs no server change. A test with a CLI that nobody made holds this rule.

**The words are the server's.** The function gives a code. The same module gives the sentence and the next step of the code. The picker, the refusal, the card and the chat print them, and none of them makes words of its own. UX-5 (§11.1) binds these words: no sentence says Forge, Foreman, seat, run, job, runner or order.

| Code | The sentence | The next step |
|---|---|---|
| `offline` | "aroh-dev-1 does not answer since 29 Dec." | "Turn it on. If it is on, start Metorite on it again." |
| `no_foreman` | "aroh-dev-1 is not set up to start agents." | "Set it up in Integrations, AI agents." |
| `foreman_old` | "The Metorite program on aroh-dev-1 is old." | "Update it there." |
| `no_folder` | "aroh-dev-1 has no folder for this project." | "Choose a folder on it." |
| `agent_missing` | "No coding tool on aroh-dev-1 can take a task." | "Install one that can, and sign in." |
| `agent_missing`, when the start names a CLI and another CLI there takes tasks | "Codex on aroh-dev-1 cannot take a task." | "Start it with another tool, or use another machine." |
| `signed_out` | "Codex is signed out on aroh-dev-1." | "Sign in to Codex there." |
| `sign_in` | "The sign-in of Codex on aroh-dev-1 is not clear." | "Sign in to Codex there." |
| `account` | "The account of Codex on aroh-dev-1 is at its limit." | "Wait for the reset, or use another machine." |
| `room` | "aroh-dev-1 is full." | "Wait until an agent there is done, or use another machine." |
| `not_a_place` | "Metorite cannot start an agent in this sign-in." | "Pick a machine that is ready." |
| `not_your_machine` | "You have no login on this machine." | "Pick a machine that is ready." |
| `not_checked` | "Metorite cannot check aroh-dev-1 now." | "Try again in a minute." |
| `archived` | The text of the 409 for an archived project, as today | None |

**`not_checked` is of the list only.** The list gives it when its read of the machines fails, so the page still answers and no place is ready. The function of the rule never gives it. So no press answers with it, and no waiting order stores it.

The name of a CLI in a sentence comes from a small table of display names. A CLI that the table does not hold shows its key (§7 rule 5). The table changes no decision.

### 21.3 What the machine reports for each CLI

Each row of `agents` in the sync (§4.2) gets two optional keys.

| Key | Type | Meaning |
|---|---|---|
| `takes_tasks` | `true` or `false` | This CLI can take a Metorite task on this machine: a start with no person at the screen, one Metorite connection as this machine, and an end that the Foreman can read |
| `blocked` | `room`, `account` or `sign_in` | Why this CLI cannot start one more job now. Absent means that nothing blocks it |

- **`takes_tasks` is the exact field that a tool must send.** Task 7331 makes each other CLI able to send `true`. Today the Foreman sends `true` only for an adapter with `mcp: true`.
- **`blocked` is on the CLI row,** although `room` is of the whole machine. An account limit is of one CLI, and only the machine knows which account a CLI uses. A server that maps a limit to a CLI must compare names.
- **`takes_tasks` is `false` on each row** when the program runs as an administrator, because it then refuses each order (`adminOf`).
- **`blocked` is worked out at each sync.** The other values of a row are read again each 5 minutes.
- **`room`:** the Foreman runs its maximum of jobs, or its free memory is under the reserve (`fullMachine`).
- **`account`:** a job of this CLI on this machine hit a limit, with the account and the settings folder that the Foreman uses now. The block ends at the reset time that the CLI named, and with no reset time after 15 minutes. A reset time before the start of the job, or more than 8 days after its end, counts as no time. Paid credits are no limit, because the work goes on.
- **Whose account.** Each turn of a job keeps two digests: one of the settings folder, and one of the account (`login.mjs`). The adapter says what identifies the account: for Claude Code, the address and the organization. A random key that stays on the machine makes the digests, and no report holds them. A limit of another account or of another folder does not block. When one of the two accounts is not known, the block ends after 15 minutes at most.
- **What ends the block early.** A job of the same account ended well, and its turn started after the job with the limit ended. A job that a person stopped, that failed for another cause, or that waited too long for a person says nothing of the account.
- **`sign_in`:** the CLI has a status command, and it gave no clear answer. A CLI with no status command sends `signed_in` `unknown` and no `blocked`. It sends `takes_tasks` `true` only after its proof of task 7331, so `unknown` alone does not block it.
- **More than one holds.** The one word is the first step of a person: `sign_in`, then `account`, then `room`.
- **The machine agrees with its report for `account` and `room`.** One function (`heldBy`) gives both words, for the report and for the check of an order. An order that arrives then waits. It starts no job, and it gets no refusal.
- **`sign_in` is in the report only.** With the flag on, the server holds the order. The machine itself starts it, as before. With the flag off, the server does not read `blocked`, and a slow status command would hold an order with no end. A limit behind an unclear sign-in still holds the order.
- **An unknown word** in `blocked` is a 422, as for each closed word of the wire.
- **The store.** Both keys go into the `agents` column of `agent_box_health`. No migration.
- **Known limits.** The Foreman cannot read a limit from each kind of session. Then it sends no `blocked`, and the job ends with its own result. A folder that is no git project holds one job at a time, and the report does not say that it is busy. The order then waits, as today.

### 21.4 An older Foreman (R6)

A report with no `takes_tasks` key is of an older Foreman. With the flag on, no CLI of it is ready, and the code is `foreman_old`. The rule fails closed, because an old Foreman cannot say that a CLI takes a task.

One row with the key is enough to show a new Foreman. A row without it then counts as `false`. An empty list is `agent_missing` and never `foreman_old`, because a Foreman names only the CLIs that it found. No list at all is `foreman_old`.

**The order of the two releases.** `ForemanAgentIn` refuses an unknown key, and the Foreman then waits 15 minutes. So the server slice is on production first, and the Foreman slice merges after that release.

### 21.5 What replaces `waits`

With the flag on, the state `waits` and the words "Waits until you open it" do not exist for a connection. The state `not_ready` takes its place.

| Kind of connection | `ready` | `state` (only with `FORGE_PLACES_ORGS`) | `starts_text` | Where the picker shows it |
|---|---|---|---|---|
| A machine that passes the rule | `true` | `ready` | "Starts right away" | In the list |
| A machine that fails the rule | `false`, with its code | `not_ready`, or `asleep` for the code `offline` | The sentence of its code | In the folded line |
| A box token of a machine that never ran the Foreman | `false`, `no_foreman` | `not_ready` | The sentence of its code | In the folded line |
| The agent token of a machine whose Foreman is silent for 24 hours, when it stands for the machine (§11.4) | `false`, `offline` | `asleep` | The sentence of its code, with the last sync of the Foreman | In the folded line |
| The agent token of a machine that has another row, `same_as` (§11.4) | `false`, `not_a_place` | `not_ready` | The sentence of its code | Nowhere, `offer` is false |
| An editor sign-in | `false`, `not_a_place` | `not_ready` | The sentence of its code | Nowhere |
| A Claude cloud place | No key | `hand_off`, no change | No change | In the list. The member sends the prompt there, so Metorite delegates nothing |

- **`offer`, `starts`, `projects` and `agent_left` keep their values.** The one exception is `offer` under the rule of two rows with one name, below. Other screens find the name of a session through them.
- **Only a row with `offer` true** is in the list or in the folded line. The agent token of a machine with a Foreman has `offer` false, so the folded line never names a ready machine.
- **The rule of two rows with one name prefers the ready one.** Today the newest use wins, so an editor sign-in could hide a ready machine.
- **A codespace (§19.5) is not in this table.** Its start wakes the machine first, so CLD-6 must define when a stopped codespace is ready. Until then no codespace place exists.

**"Leave it for my next session" does not stay.** A press on an editor sign-in made a run that waited for a session that may never come. That is the fault that the owner named. The member has a plain way with no new action: assign the task to yourself. `my_work` then gives it to the next session of the member. So the screen gets one kind of start, and it always starts.

**The press refuses an own editor sign-in** with 409 `not_a_place`, and it writes no run. A run that waits from before the flip stays as it is.

### 21.6 The list and the picker

**The read.** `GET /agent-access/connections` takes `task_id`, at most 20 times (the cap of a bulk ask), or one `project_id` for a task that does not exist yet.

- The server finds the project of each task with the project check of §5. A task that the member cannot see gives 404. An assignee can see a task in a project that they cannot open, so the read takes the task.
- A place is ready only when it is ready for the project of each task.
- With `project_id`, the member must be able to open the project, else 404.
- With neither key, the server tests conditions 1, 2 and 4 only. The page "AI agents" reads it so.
- With the flag off, the server ignores both keys.

With the flag on, each `place` gets two keys. §21.5 names the values of the others.

| Key | Value |
|---|---|
| `ready` | `true` or `false` |
| `left` | Only when `ready` is false: `code`, `text` and `step` of §21.2 |

**The picker.**

- It lists the places with `ready` true, and a Claude cloud place.
- One folded line under the list says "2 computers are not ready". Open, it shows each one with its sentence and its next step. No row there is a button, so nobody can pick one.
- With no ready place, "Ask an agent" says "No computer can take this now". It shows the sentence and the next step of each known computer. It has no Start button, and it writes no order.
- With no known computer, the line is as today: the link that connects one.
- A ready place is never hidden behind a row that is not ready and has the same name.

### 21.7 The press and the time after it

- **The press tests the rule again**, right before the insert of a new run. It comes after the replay read and after the gate of the task. So a replay and a join of an open run are as before. `check_start` runs before both, so the test is not there.
- **The Ask line sends `new_run`.** Its second press gets the 409 of §4.5, as today.
- **Whose connection.** The press first reads the connection as an own live connection. Each other id gets one answer: the 422 "Name one of your own live agent connections." It is the same for a connection of another member, of another organization and for an unknown id. Both routes, `/agent-runs` and `/starts`, do this with the flag on.
- **An editor sign-in with a CLI key** gets 409 `not_a_place`, and not the 422 of the key.
- **A refusal is 409** with the code, the sentence and the next step. No run and no order stay. The refusal raises, so the takeover of a stale own run rolls back too.
- **The chat and the card reload the list** after a refusal, so the member sees the new state.
- **The take tests the rule with the report of that sync.** An order that fails stays `waiting`, with the code in `reason`.
- **A machine that goes away after the press.** The card reads the list for the task. When the machine is not ready, the card shows its sentence. It offers the first other ready place: "Start on metorite-home". One press reads the list again, releases the waiting start with `expected_status` `created` (FORGE-4c-3), and starts there. When the second step is refused, the card shows the Ask line with the words kept. With no other ready place, the card shows Cancel only.
- **A full machine gets no new order.** §8.4, §11.3 and §12 say that a job waits in a line. That line is FORGE-26, and it is not built. With the flag on, a press on a full machine is refused with `room`. An order that a machine cannot take after the press waits, with `room` as its reason. FORGE-26 must change this rule when it builds the line.
- **Work that is already on a machine stays there.** An answer order (§4.9), the recover step (FORGE-10) and a restart on the same silent machine wait for that machine, as today. A restart on another machine (FORGE-4c) must pass the rule.

**How READY-1a built three points that this section left open.**

- **The press asks the function of the list** (`agent_places.make_places`) for the own connections, in its own transaction. So an agent token that stands for a gone Foreman reads `offline` in both places. The token of a machine that has another row reads `not_a_place` in both, because that machine is set up.
- **An archived project keeps its 409 of today**, a plain text with no code. The list gives the code `archived` with the same text. The chat reads that text (`tool_refusals.py`).
- **"Start again" with a CLI that is not ready** makes an order that names no CLI. The rule proved that another CLI is ready, and the take picks it.

**How READY-1c built the screens.** `lib/agentPlaces.ts` holds the one test of the ready mode (`readyMode`) and the one list of the places to pick (`pickableRows`). `NotReadyPlaces.tsx` draws the computers that are not ready.

- **The folded line shows under the open list.** With one ready place there is no list (UX-3), so the line is under that place.
- **"Start again" of a silent machine** lists the ready machines only. So the card does not offer the silent machine, although the server still takes that press.
- **`room` and `not_checked` do not count for a start that waits.** The agent of that very start can fill the machine before it claims the run, and a move would stop it. The card then reads as before: after 90 seconds, Try again and Change.
- **"Start on ..." ends nothing** when the list or the words cannot be read, or when the other machine is not ready any more. The card then shows the sentence of that machine.
- **"Start on ..." holds the task, the words and the machine of the press.** The new start goes also when the card closes or shows another task. A refusal then shows as the shared notice. On the same task it shows in the Ask line, with the words kept.
- **"Try again" and "Change" read the list first.** With no ready place the start stays on its machine, and the card shows the sentence and the step. A release would leave the member with no start.
- **The card says what the old start does.** An order waits 24 hours from the request. So one line says that the agent can still start there. The line shows only for a machine that stopped calling or whose program is old (`offline`, `foreman_old`). A `no_foreman` machine has no order. A start that an agent took shows its own words (task 7383), and no move. With another code the machine itself can have refused, and a refusal is final. A read of the run has `start_refused` after a refusal, so the line also goes when that machine is offline later (task 7417).
- **An open card and an open dialog read the list each minute** while a start waits, or while one computer is not ready. So a computer that a person repaired shows. A hidden tab reads nothing.
- **"No computer can take this now" has the link "Connect a machine".** It opens Integrations, where a person connects or repairs a computer.
- **A bulk ask** says "Each task gets an agent when the computer has room." The old line said that the agent finds the requests later. The button says "Start", as in the short dialog of one task. The long dialog of one task keeps "Send to agent", because its press writes to an agent that can already work (task 7417).
- **Tasks of different projects.** One computer can have a folder for only some of them. The dialog then says to ask for each project separately.

### 21.8 The chat and the MCP

- Two readers must pass the keys on. They are the relay `api/agent-access/connections/relay.ts` (READY-1c) and `my_agent_connections` of `integrations_admin_tools.py` (READY-1d).
- `agent_places` and `start_agent` read the same list. `start_agent` names the task, or the project of a new task. `agent_places` names neither, so the server tests no folder (§21.6), and the tool says so.
- Both offer ready places only. For a machine that is not ready, they say the sentence and the next step of the server.
- After the press on the card, `start_agent` reads the list again, and the route tests the rule.
- **The MCP has no start tool today.** `start_job` of §11.3 is not built. When a slice builds it, it posts to the one start route, so it gets the same answer.

### 21.9 The flag

`FORGE_READY_ORGS`, a per-organization list, default off. It counts only while `FORGE_ORGS` holds the organization too. `forge_checks.py` holds its one reader. READY-1a registers it in `work_plan.md` §6.

- **Off,** each answer of the list, the press and the take is byte for byte as before. The two new keys of the report go into the store, and nothing reads them.
- ⚠️ **Do not turn it on before one machine runs the Foreman (task 5964).** Else the picker is empty for everybody. The flip is the owner's.
- **The flip needs all of these.** READY-1a to READY-1d are on production. Each Foreman in use sends `takes_tasks`. Else an old Foreman gets no order, and no answer order either.

### 21.10 The slices

Each slice is of rung 2, and its flag is `FORGE_READY_ORGS`. The build is AGENT-SAFE. The flip is OWNER-GATE.

| Slice (task) | What | Tier | Depends on | Checks |
|---|---|---|---|---|
| READY-1a (7330) | The server: `agent_place_ready.py`, the two keys of the report, the list, the press, the restart, the take and the flag | HIGH | none | Y1 to Y8, Y13, Y14 |
| READY-1b (7330) | **Built, in pull request 5516.** The Foreman sends `takes_tasks` and `blocked` | HIGH | READY-1a on production | Y9 |
| READY-1c (7330) | **Built 2026-12-31.** The picker, the "Ask an agent" dialog and the card after the press | HIGH, with the owner preview | READY-1a, FORGE-4c-3 (task 7050) | Y10, Y11 |
| READY-1d (7330) | **Built.** The two chat tools, and the restart of a silent agent from the chat, which passes the same rule (§21.2) | HIGH | READY-1a, FORGE-4c-3 (task 7050) | Y12 |
| READY-4 (7333) | "Ask for a change" on a finished session, and Resume of a stalled one, start an agent or say why not (§21.12) | HIGH | READY-1a, READY-1c | Y15 to Y19 |
| READY-2 (7331) | Each other CLI can take a task, with a proof run | HIGH | READY-1b | In the task |

**Not in these slices.**

- "Ask for a change" on a finished session, and Resume. READY-4 (task 7333, §21.12) holds them.
- The line for a full machine (FORGE-26), the machine mode of a project (FORGE-24) and codespaces (CLD-6).
- Old sign-ins (task 7332). The page "AI agents" (tasks 7328 and 7329).

READY-1a also closes point 1 of task 7041 while the flag is on.

### 21.11 Done when, and the fences (R7)

| # | Done when | Fence |
|---|---|---|
| Y1 | One table of machine facts drives the list, the press and the take. For conditions 2, 3 and 4, all three give the same code for each row. For conditions 1 and 5, the list and the press agree, and the take gives no order | `tests/unit/test_forge_ready_r8.py` (new) |
| Y2 | Each of the five conditions has a test in which only that condition fails | `tests/unit/test_forge_ready_r8.py` and `tests/unit/test_agent_place_ready.py` (new) |
| Y3 | A machine that goes away between the list and the press gives 409 `offline`. No run and no order stay | `tests/unit/test_forge_ready_r8.py` |
| Y4 | A CLI with a made-up key and with `takes_tasks` `true` is listed, pressed and taken | `tests/unit/test_forge_ready_r8.py` |
| Y5 | A report with no `takes_tasks` reads `foreman_old` in all three places. An empty `agents` list reads `agent_missing` | `tests/unit/test_forge_ready_r8.py` |
| Y6 | With the flag off, the list, the press and the take are as before, also for a report with the two new keys | `tests/unit/test_agent_place.py` and `tests/unit/test_forge_ready_r8.py` |
| Y7 | No decision of `agent_place_ready.py` reads the key of a CLI | `tests/unit/test_agent_place_ready.py`, a structural case |
| Y8 | A connection of another member, a connection of another organization and an unknown id give one and the same refusal | `tests/unit/test_forge_ready_r8.py` |
| Y9 | The Foreman sends `true` only for an adapter with `mcp: true`, and `blocked` as §21.3 says | `apps/connectors/foreman/test/ready.test.mjs` and `forge.test.mjs`. The server model reads a real body in `tests/unit/test_foreman_wire.py` |
| Y10 | The picker has no button for a place that is not ready. With no ready place there is no Start | A vitest of the picker and the dialog |
| Y11 | The card of a start on a machine that went away offers another ready place | A vitest of the card |
| Y12 | The two chat tools say the same sentence as the picker | `tests/unit/test_start_agent_tool.py`, extended |
| Y13 | "Start again" on another machine (FORGE-4c) passes the same rule | `tests/unit/test_forge_ready_r8.py` |
| Y14 | No sentence and no step of the server holds a word that UX-5 forbids | `tests/unit/test_agent_place_ready.py` |

**Verify.**

1. `bash scripts/dev_db.sh`, then `eval "$(bash scripts/dev_db.sh --export)"`.
2. READY-1a: `uv run pytest tests/unit/test_agent_place_ready.py tests/unit/test_forge_ready_r8.py tests/unit/test_agent_place.py tests/unit/test_foreman_wire.py tests/unit/test_foreman_sync_r8.py tests/unit/test_forge_starts_r8.py tests/unit/test_forge_silent_r8.py tests/unit/test_agent_connections_r8.py -q -rs`. No test may skip.
3. READY-1b: `npm test` in `apps/connectors/foreman`, then `uv run pytest tests/unit/test_foreman_wire.py -q`.
4. READY-1c: the named vitest files in `workbench/control_plane`, then the visual review.
5. READY-1d: `uv run pytest tests/unit/test_start_agent_tool.py tests/unit/test_start_agent_tool_r8.py -q -rs`.

---

### 21.12 READY-4: "Ask for a change" and Resume (task 7333)

**Status (2026-12-31): built, dark.** Tier HIGH, no migration, dark behind `FORGE_READY_ORGS`. With the flag off, both buttons are as before.

**What is wrong today (read in the code, 2026-12-31).** Each button writes one prompt on the old session. `after_member_prompt` makes an order only for a prompt that answers a question. So no machine starts, and the session can wait for an agent that never comes.

**"Ask for a change" on a finished session.**

- The press opens the Ask line (`AgentAskLine`) under the finished card, with its box open. The summary stays in view, and the two buttons of the card hide while the box is open (UX-4).
- The box needs text. It uses the words of `changeBoxLabel` and `changePlaceholder`.
- Send is a normal start: `POST /projects/tasks/{id}/agent-runs` with `new_run`. So the rule of §21.7 holds, and the server needs no change.
- With no ready place, the line says "No computer can take this now", with the sentence and the step of each computer. It has no Start button, so it writes nothing. The card reads the list each minute while the box is open and a computer is not ready.
- While the list loads, the box waits. When the list fails, it says so with Try again. With no connection, it shows the link that connects one. In none of these does it write on the old session.
- The server says the mode at the top of the list: `ready_mode` is true while the flag holds the organization, and else the key is absent. An empty list can say it too. A list with no `ready_mode` means that the flag is off, and then the box of today opens. While the list fails, nobody knows the mode, so both modes show Try again. That is the one change with the flag off.
- The old session stays finished. The new agent reads the change in the first prompt of its session. It reads the old summary in the comments of the task.

**Resume of a stalled session.** The route stays `POST /projects/agent-runs/{id}/resume`. Its tests of today come first: who may press, the replay, the closed task, the open recovery record and the dead connection. Only an `in_progress` session has such a record. With the flag on, the server then locks the newest order of the session, and it reads its stored state:

| The session | What Resume does |
|---|---|
| The person is not the member of the session | 403 `not_your_run`, "Only the person of this agent starts it again." It writes nothing. "Close the run" stays for each person who may end the session |
| Its newest order is stored `taken`, `running` or `stopping`, and its machine is not silent | As today: one prompt. The agent process can still live there, and a second one would do the work twice |
| Each other session of the member | The rule of §21.1, on one place |

**The place.** It is the seat of the newest order. A session with no order takes the machine whose order its connection claimed before (`_seat_agents`), when there is exactly one. Else it is the connection of the session, and an editor sign-in then reads `not_a_place`. A name never picks the machine.

- **Ready.** One transaction does all of this. `_write_activity` writes the Resume prompt of today on the old session, with the key. Then `_hand_over` ends the old session with the line "A new agent goes on with this work." It makes the new session, the server prompt of §4.9 and the order. When no new session comes, the route raises, and nothing stays.
- **The kind and the CLI.** The kind is `fix` when the newest order is a `fix`, else `answer`. The CLI of the newest order stays when it is ready. Else the order names none, and the take picks a ready one.
- **The answer** holds the new session in `run`, its server prompt in `activity`, and the order in `start`.
- **A replay of the key.** The key is on the Resume prompt of the old session, so the replay read finds it before each other test. The route then gives the session whose server prompt names the old one, or the old session when there is none. It writes nothing. The replay reads no flag. So a replay after a later hand-over of the old session, such as an answer, gives that newer session. A screen makes a new key for each press.
- **Not ready.** 409 with the code, the sentence and the step of §21.2. The server writes nothing. The row shows the sentence, the step and "Close the run to start on another computer." The Ask line shows on the task after that.
- **A dead connection** of the session is as today: "Close the run" only. When only the machine of the order is gone, the code is `not_your_machine`. An archived project keeps its plain 409 with no code (§21.7).
- **A machine that comes back.** With a live order, the machine can read silent and then ready in the same press. Resume then writes one prompt, as with a machine that is not silent.
- **Try again** on the new start never sends the fixed text of Resume as the words of the person.
- **The words.** With the flag on, no hint of Resume says "the same agent client".

**The files.** `agent_runs.py`, `agent_run_starts.py` and `agent_access.py` of the gateway, and `agents.ts` of `app/integrations`. In `app/projects`: `AgentRunPanel.tsx`, `AgentFinished.tsx`, `AgentAskLine.tsx`, `NeedsAttentionList.tsx`, `needsAttention.ts`, `useAgentPlaces.ts`, `agentBlock.ts` and `agentRuns.ts`. The chat read of `skill_projects/reads.py` uses the same words.

**Known limits.**

- A reply on a finished session from another place, such as the MCP, still opens the old session again. "Request changes" of a review (`wake_for_changes`) does so too.
- With a live order, Resume starts no agent. If that agent ends without reading the prompt, the session stalls again, and the next Resume starts one.
- Resume chooses no other machine by itself, because the choice of a machine is of the person.

| # | Done when | Fence |
|---|---|---|
| Y15 | On a ready machine, Resume makes one new session and one order, and a sync takes it. Two presses at once make one. The old session holds the Resume prompt with the key, and a replay gives the same new session and writes no row. An unread answer, no order, and a `waiting`, `refused`, `cancelled` and `ended` order each have a case. A `fix` stays `fix` | `tests/unit/test_forge_ready_resume_r8.py` (new) |
| Y16 | For each code that `place_ready` gives, and for `not_your_machine`, Resume gives 409 with that code, and no row changes. An archived project gives its text | The same file |
| Y17 | A live order and the flag off each give the answer of today. Another member gets 403, and no row changes | The same file |
| Y18 | With the ready mode on, "Ask for a change" sends a start with `new_run`, and never a prompt on the old session. No ready place, an empty box, a loading list, a failed list and no connection send nothing. On a real database, the start after a `completed` session makes one new session and one order, and with no ready machine no row changes | `readyPlaces.live.test.tsx` and the same file |
| Y19 | A refused Resume shows the sentence, the step and the "Close the run" line on the row | `readyPlaces.live.test.tsx` |

**Verify.** With a database: `uv run pytest tests/unit/test_forge_ready_resume_r8.py tests/unit/test_forge_ready_r8.py tests/unit/test_needs_attention_r8.py tests/unit/test_forge_answer_start_r8.py tests/unit/test_forge_server_prompt_fence.py tests/unit/test_app_requests_r8.py -q -rs`. Then in `workbench/control_plane`: `node scripts/typecheck.mjs && npx vitest run src/app/projects`.

## 22. The Foreman app and its automatic update (FORGE-APP, task 7335)

The owner approved the design on 2026-12-30: "approved, build it with Tauri, Windows first". The approved page is
`project-docs/research/foreman_app_2026-12/index.html`. The owner also asked for an automatic update.

### 22.1 The parts

- **The engine** is the Node program of today, in `apps/connectors/foreman`. It runs the agents on each machine, with or without a display.
- **The app** is a small native program, in `apps/connectors/foreman_app`. It is built with Tauri 2. It holds the window and the tray icon, and no rule of the Foreman.
- **A server gets the engine only.** The installer downloads the app only when `hasScreen()` is true and the system has an app.
- **The browser page stays.** `foreman open` still works where no app exists.

### 22.2 How the app talks to the engine

- The app starts one child, `foreman follow`, and it reads one JSON line for each change of state. It writes `open` to get an address with a one-time code.
- The app never reads `screen.json`, and it holds no token.
- **The page gets no access to the app.** The app registers no command and has no capability for a remote page. The add-on frame gets none either.
- The window shows only the address of the screen. Each other address opens in the default browser, and only when it is `https`.

### 22.3 Buttons that change something

`steps.mjs` says that the page only reads, because an agent with `--commands` can reach the page. That rule stays.

- No HTTP route of the screen changes a setting, a folder or a right.
- A button of the page asks with an address of its own scheme, `foreman-ask:<name>`. The app stops that navigation. It then shows its own system dialog, and a person presses there.
- The scheme is never `http`. WebView2 can send the request of a navigation that the app stops (measured on 2026-12-30), so an `http` address could reach a server.
- After a yes, the app runs the same command that a person types today. The engine keeps each check.
- In a browser, the page shows the command to type, as today.
- **A limit that we accept:** an agent with `--commands` acts as the person, so it can change the files of that person. This rule stops a silent press. It is not a wall against such an agent.

**APP-3a, the asks.** It is done when:

- **B1.** On the real Windows app, a press in the page reaches the app with `foreman-ask:resume`. The app shows its dialog, and Windows shows none. Measured on 2026-12-30: a press and a script of the page reach the app, and a navigation inside a frame does not.
- **B2.** The asks are a closed list of six: `folder`, `folder-remove`, `resume`, `service`, `update` (U26) and `connect` (APP-3b). The app compares the whole address, and one more character makes it nothing.
- **B3.** An ask holds no parameter. No word of the page reaches a dialog or a command.
- **B4.** Only a navigation of the main window asks. A new window does not. The app registers no scheme with Windows.
- **B5.** One dialog is open at a time, and the app drops each other ask. After a "no", the next ask waits until 3 seconds are over, so a real press is never lost. The page holds a button for 3 seconds after its press. The app waits 0.6 seconds before each dialog, so a double click never lands on a button of it. It drops an ask when its window is not in front, at the press and again after the wait.
- **B6.** The first button changes nothing, and Enter presses it. Only the exact text of another button acts. Escape and the X change nothing.
- **B7.** After a yes, the app runs the engine with fixed words, no window and no terminal. The free words are the folder, the project and the label that the dialog showed. The folder stands after `--`, so it never reads as an option. With `--exact`, a link that came in place of the folder changes nothing.
- **B8.** The app gives its environment to the engine unchanged, so an app that an agent started gets each refusal of the engine. The engine refuses an agent a folder with a project, the right to run commands and the start at sign-in. A folder with no project, to take a folder away and to end a pause are free for an agent, as before. The app never removes the marker of an agent.
- **B9.** `folder` opens the folder dialog. One dialog then names the real path, the project and the name in Metorite. It has three choices: Cancel, Edit files only, and Edit files and run commands. "Edit files only" takes away an old right to run commands first. A folder inside that is in the list keeps its own right, and the dialog names it.
- **B10.** `foreman connect --code` saves the project of the code. `--project saved` uses it, and the engine makes the label. A folder that has a project keeps it and its label. With no saved project, Foreman uses the project of the folders when all of them have the same one. Else the dialog says to use the command, and nothing changes.
- **B11.** The engine reads the name of the project with `get_project` before the question. When that read fails, Foreman asks nothing and changes nothing.
- **B12.** `folder-remove` opens the folder dialog, and the next dialog names the real folder to remove. When a folder above still lets agents in, the dialog names it before the yes, and it says if agents may run commands there. It also names the folders inside that stay in the list.
- **B13.** The page gets no new route. `POST /api/launch` stays the only route of the package that is no GET.
- **B14.** `foreman addon add` and `foreman config remoteControl on` refuse an agent.
- **B15.** The page shows a button only in the app, which names itself in its user agent. In a browser, the page shows the command.
- **B16.** The app shows the error of a command in one dialog. It also says so when the start at sign-in is there and Foreman does not run yet. A path with a hidden character or a row of spaces gets no question. A command ends after 3 minutes at most.

Not in APP-3a: a list of projects to choose from, the sign-in of Claude Code, the install of Foreman, Update now, macOS and Linux. APP-4d then added Update now (U26).

**APP-3b, the connection with no typed command.** The owner answered APP-Q3 on 2026-12-30: the setup code first, the browser button later (answer `d3432549-914c-4fbc-a8fa-ec0508507c1f`). `connect` is the sixth ask of B2.

The steps:
1. The app asks "Connect this PC to Metorite?". The buttons are Cancel and Open Metorite. After the yes, it opens one fixed address in the browser.
2. The app asks "Copy the setup code". The text says: in Metorite, press Set up a machine, then press Copy beside the code. The buttons are Cancel and I copied the code.
3. The app runs `foreman connect --clipboard --plan`. The engine checks the code and saves nothing.
4. The app asks "Connect this PC?". It names the person, the machine and the project. The buttons are Cancel and Connect this PC.
5. The app runs `foreman connect --clipboard --who=<check>`. The engine reads and checks the code again, and then it saves.
6. The last dialog names the person and the machine, and it has the sentence of B19.

It is done when:

- **B17.** The app never holds the code, and it never reads the clipboard. No code is in an argument, an environment value, a log, an error or an answer. Each error is a fixed sentence, and it repeats no word of the clipboard.
  - The engine runs one fixed text in Windows PowerShell, with .NET calls and no cmdlet. That text gives an answer only when the whole clipboard has the form of a setup code. So other text of the person never leaves it.
  - The address of step 1 is a constant of the app, and it is the same as `appAgentsUrl()`. No word of the page or the engine changes it.
- **B18.** `--clipboard` refuses an agent before it reads the clipboard. It works only on Windows. It takes one whole code with two tokens and a project, with white space around it at most. Empty, other text, two codes, one token, or a code with no project gives one sentence: "Foreman found no setup code on the clipboard. In Metorite, press Copy beside the code, then try again. Nothing changed." An old code gives the sentence of `connect --code`.
  - When Foreman cannot read the clipboard, it says: "Foreman could not read the clipboard. Try again, or run: foreman connect --code". An error, a program that holds the clipboard, and no answer in 10 seconds count as that.
  - A limit: a marker in the environment tells Foreman that an agent runs the command. A program with the rights of the user can remove that marker.
- **B19.** After a success, Foreman empties the clipboard when it still holds that code. It compares and empties in one step of PowerShell, and the code goes there on stdin. After a "no" or an error, the clipboard stays. The last dialog says: "Windows can keep a copy in its clipboard history. Press Windows+V and delete the code there." When Foreman could not empty the clipboard, the dialog also says so. An empty read at that step counts as "could not empty". We never promise that no copy is left.
  - Step 4 says that a Cancel leaves the code on the clipboard, and each error from step 3 on says it too.
  - The app waits up to 15 minutes for step 5. That is longer than the sum of the limits of its parts, so the app never ends the engine between the save and the empty.
- **B20.** On a PC with Foreman installed and Claude Code signed in, the person connects, chooses a folder and starts the service, with no typed command. With Claude Code signed out, the page shows that step first, with its command. A new PC with no typed command waits for APP-5.
- **B21, a PC that has a connection.** The page shows the button only when this PC is not connected, or when a person revoked it or its runner token. The engine decides again at both calls:
  - Metorite accepts the saved sign-in: Foreman refuses, and names `foreman disconnect`. This is so for the same organization and for another one.
  - Metorite refuses the sign-in or the saved runner token (`signin` or `revoked`), or the file of the sign-in does not open: the new code can replace it. When Windows reaches its time limit at that file, nothing changes, and the sentence says to try later.
  - Metorite does not answer: nothing changes, and the sentence says to try later.
  - An agent still works on this PC: Foreman refuses, so no agent of one organization gets the token of another.
  - A session of another organization, or of one that is not known, is still open: Foreman refuses and names `foreman stop <id>`. This is so for an idle session too, because it reads the saved token at each connect. Foreman closes no session here. `connect --code` refuses in the same way.
  - When the organization is another one, step 4 says so. It also says that the folders of before do not count there.
  - A limit: the dialog shows no name of the organization, because `whoami` gives only its id.
- **B22, the question holds.** `<check>` is the sha256 of the email, the machine name, the organization, the project and the sha256 of the whole code. So a change of one half of the code gives another check. No token comes back from a hash. When the second read gives another check, nothing is saved. The email, the machine and the project show with no hidden character and no token. The name of the project comes from `get_project`. When that read fails, Foreman asks nothing and saves nothing. When Metorite refuses the project itself, the sentence says to set up the machine again with a project that the person can open.
- **B23, a browser.** The step shows `foreman connect --code` with the link to Metorite, and no button.

Not in APP-3b: an Allow button in the browser, a one-time code, macOS and Linux, a change of a live connection, the sign-in of Claude Code, and the installer.

### 22.4 The window and the tray

- The X closes the window and ends its browser, so a hidden app needs little memory. The tray icon stays. One time after each start, a notice says that Foreman still runs.
- Minimize sends the window to the taskbar, as with each other program.
- The service, the app and a command can start the screen at the same moment. The app waits for a screen that answers and did not save its file yet, and for a busy one. It shows an error only after that. When an install or an uninstall stops the screen after the app started, the app opens no screen by itself. It says that the screen was stopped. A later press of a person on Open starts the screen again, and so does the app five minutes after the stop.
- Each question of the app to the engine gets its own answer, in order. So the error of an older question hides no later press on Open (`wish.rs`).
- Open shows the window that is there, and it asks the engine also then. When the screen of that window is gone, a new screen starts, and the window goes to it. A window whose screen still runs keeps its page.
- **A closed window stays closed.** Only a start of the app by a person, a press on Open, and a second start open a window. The app itself asks for an address only for a window that is open now.
- `wish.rs` knows if the window is open, and the list of Tauri does not decide it. The X closes it there at once and ends each open wish. A new screen asks for an address under the same lock, and only while the window is open.
- A press on Open during the close counts. The app waits 2 seconds at most for the old window to go, and then it builds the new one.
- An answer of an older question never opens a window after the X.
- When a window goes away with no X, a press on Open builds it again, and a new screen alone opens nothing.
- A stop also ends a screen that still starts. A stop writes its mark, and then it looks for the file of a screen. A new screen writes its file, and then it looks for the mark. A screen that finds a newer stop than its starter knew ends itself. A start at sign-in names no stop, so the start time of its process counts.
- An install and `foreman update` stop the screen two times: before the copy of the files, and after it. A press on Open during the copy can start the old program, and the second stop ends it.
- Three limits stay. A stop misses a start at sign-in in its first milliseconds, before Node sets the start time. A screen that gives no answer for 20 seconds goes on, and the command says so. A stop cannot see a screen that still starts, so it reports none, and an update then starts no new one. The next press on Open does, and so does the app after five minutes.
- The engine saves a pause and a Quit at once, also while it waits for the screen.
- The tray icon has four states: ready, needs you, a problem, and paused. Its menu holds Open Foreman, Pause new agents and Quit Foreman.
- Quit asks first, and the first button is Cancel, so Enter changes nothing. Quit ends the app and the watcher starts no new agent. The agents that work go on to their end. The app ends only after the engine confirms the pause. If it does not, a dialog says so. The small local server of the screen goes on, and it starts no agent.
- A second start of the app shows the first window.

### 22.5 The automatic update

**One signed update for both parts, and the engine does it.** The updater of Tauri replaces only the app, so a server would stay old. A second scheme also breaks the one seam. The Foreman uses the scheme of LNK-5 (`integrations_console.md` §3.8.13). It has an Ed25519 signature over the exact bytes of the update file. It has a version that only moves forward, and the size and sha256 of each file.

1. **A release.** A change of the version on `main` starts one workflow. It builds both parts, signs the update file, and makes the release `foreman-<version>`.
2. **Metorite serves it.** The agent edge of Metorite serves the update file, its signature and the files. A machine downloads only from the Metorite that it is connected to.
3. **A machine learns of it.** The answer of each sync holds `latest`, a version and nothing more. A machine with no sync looks one time in 24 hours. The server can only say "look now".
4. **A machine checks it.** The public keys are in the program that already runs, and they sign no other product. A wrong signature or a wrong hash changes nothing.
5. **It waits for a quiet moment.** The swap happens only when no agent works. A person can press Update now.
6. **It swaps and proves.** The old program stays in `app.old`. The new one must start and get a good answer from Metorite in 3 minutes. A slow machine gets 10. If not, the old one comes back. A version with a fault of its own is not tried again. A failed sync with no network is no such fault, so Foreman tries later.
7. **It tells the person.** One line in the window says the version and the time. No question comes up.

The signed update file must hold these facts, and a machine refuses it without them:

- **The product** `foreman`, so a signed Tally installer never passes.
- **The platform of each file**, with a relative path inside the program folder, its size and its sha256.
- **The version and the date.** A machine saves the highest version that it verified, and it refuses each lower one, also after a return to `app.old`.

Two limits that we accept:

- The server can hold an update back. The window says "This Foreman is old" when the last verified date is more than 60 days ago.
- The first install trusts Metorite, because the install command comes from there. The signature starts with the first update.

- `foreman config autoUpdate off` stops it. The row of the machine in Metorite then says "Update the Foreman".
- **The pinned key ships empty, and an empty key turns updates off.** The private key is never in the repo and never on the server of Metorite.
- The installs of today have no updater. Each needs the install command one last time.

**APP-4a, the check. It is done when:**

- **U1.** The version lives in `package.json` of the Foreman. `Cargo.toml` and `Cargo.lock` of the app say the same version.
- **U2.** The update file is JSON with `product`, `version`, `date`, `node` and `files`. Each file has `platform`, `path`, `size` and `sha256`. The platform is `any`, or a system and a processor such as `win32-x64`. `node` is the lowest Node version that the program needs.
- **U3.** The signature is the 64 raw bytes of Ed25519 over the exact bytes of the update file. Nothing of the file is read before the signature holds.
- **U4.** The program pins at most two public keys, and each one can sign. The list ships empty, and an empty list turns updates off with no call on the network. A bad key in the list refuses the whole list. A key of a small order is bad too, because anyone can sign for it.
- **U5.** The check refuses another product, a lower version, and a version below the highest verified one. It also refuses a path outside the program folder, one name for a file and a folder, and a missing, extra or changed file. The new `package.json` must say the version of the offer. A verified file always gives its version and date, also when this machine must not take it. That is so for the version that runs now and for a version that came back to the old one. It is also so for a program that needs a newer Node. Such an answer holds no file. A machine with another processor than x64 or arm64 gets no update.
- **U6.** The check is pure. It reads no network, disk, clock or setting, and it changes nothing. Only `src/selfupdate/get.mjs` of APP-4c-1 calls it.

**APP-4b, the server. It is done when:**

- **U7.** The agent edge has four public GET routes: `/foreman/update`, `/foreman/update.sig`, `/foreman/update/engine` and `/foreman/update/app-win32-x64`. They take no token, and the Foreman sends none.
- **U8.** Each route gives one fixed file name of the folder `FOREMAN_DIST_DIR`. No part of a request picks a file. A link, a folder, a missing file and a file over its cap answer 404. The caps are those of the check: 256 KiB for the update file, and 128 MiB for the engine and for the app.
- **U9.** The answer of a good sync holds `latest`, the version of the update file in that folder. A bad update file, or one of another product, gives no `latest`, and it never costs an order. The gateway cannot send a `latest`. The old Foremans ignore the new key.
- **U10.** The report of a Foreman gets no new key, because an old gateway refuses an unknown key with 422.
- **U10a.** A release replaces the files in this order: the engine and the app, then the signature, then the update file. Each one goes under a temporary name first, and a rename puts it in place. A machine that reads during a release can see two versions together. Its check then fails, and it changes nothing. That never refuses the version for ever. The machine tries again after the wait of U18, and not at each sync. APP-5 builds the first part, and APP-4c the second.
- **U11.** `FOREMAN_UPDATE_ON` is off by default. Then each route answers 404, and no answer holds `latest`. The flip is an owner act (`work_plan.md` §6). It waits for the keys of APP-5.

**APP-4c-1, the look and the download. It is done when:**

- **U12, when it looks.** The watcher looks when the answer of a sync holds a `latest` above its own version. Without that, it looks one time in 24 hours.
  - The look runs beside the sync. It delays no sync, no stop and no start.
  - A `latest` that is no version is no hint, and the orders of that answer still count.
  - A good look with no download causes no new look for 24 hours, unless the hint changes. After a failed look, the wait of U18 counts, and a new hint does not end it. Two looks are at least 10 minutes apart.
  - Only the watcher of the installed service looks. `foreman watch --once` never looks. A watcher in a terminal says that a new version is there, and it takes nothing.
  - The watcher is the one of the service only when the service manager names its process, and never because of a variable alone. On Linux, `MainPID` of the unit is its process id. On macOS, `launchctl print` gives its process id.
  - On Windows, the launcher is in the service folder of this person. Its `.pid` file holds the process id and the start time of this process. A process id that was used again is no proof.
  - The watcher asks the service manager at most one time in 10 minutes. When a service is set up and no answer comes, the watcher takes nothing and gives no advice.
  - The advice fits the program. An installed Foreman names the install command. A Foreman of npm names `foreman update --from`, and one of a checkout names its folder.
- **U13, when it is off.** With an empty key list, with `autoUpdate` off, or with a bad state file, Foreman makes no request at all for an update. That is so also when an answer holds `latest`.
  - A missing state file is a first start. A state file that is there and does not read turns updates off.
  - `autoUpdate` is on by default. A settings file that is there and does not read counts as off. An agent may turn it off, and only a person may turn it on.
- **U14, the requests.** Each request goes to a fixed entry of `ROUTES`, and `metorite.mjs` keeps its one `fetch` call. An update request holds no token and follows no redirect.
  - The size limit of U5 counts the bytes after the encoding of the server is removed. The update file and the signature have 20 seconds each. The engine and the app have 10 minutes each.
  - The signed sizes make the limits smaller. The app has its own size. The engine answer has 6 times the size of its files, 256 bytes for each file and 1024 bytes more. In JSON, one byte of a text becomes 6 bytes at most.
  - The keys come only from `keys.mjs`. With `FOREMAN_TEST=1`, `foreman watch` looks for no update. A test calls the functions and gives its own keys, address and base folder. With no base folder given, each function then throws.
- **U15, the state.** The state lives in `update/state.json` beside `app`, and never in a Foreman home. It holds the highest verified version, the newest verified date, the refused versions and the phase. It also holds the last look, the last hint, the number of failures and the time of the next try.
  - Foreman saves a verified version and its date before it does anything else. A state that cannot be saved stops the update.
  - While a guard lives, only the guard writes the state. Without one, only the watcher of the service writes it. A watcher in a terminal writes no proof and closes no trial. It starts a guard only through `first.mjs`, on Linux and macOS (U21). The installer and `foreman uninstall` may write it after they ended the guard, while they hold `update/lock`. Each writer keeps the keys that it does not know.
  - After each request, Foreman reads the state again before it writes. It changes only the keys of the look. When updates are off by then, or a trial runs, it writes nothing and drops the download.
- **U16, the files.** The answer of the engine route is `{"files": {"<path>": "<text>"}}`. Foreman compares the UTF-8 bytes of each text. It holds each file of the platform `any`.
  - Only `win32-x64` can have an app. Its offer has at most one platform file, with the path `foreman-app.exe`.
  - A machine with no `foreman-app.exe` removes that entry from the verified offer before the download and before `checkFiles`. A machine that has one, and an offer with no app, takes nothing.
- **U17, the new folder.** The engine file is input that nobody trusts. A name that is not in the offer, a value that is no text, or a wrong hash drops the whole download. The program goes to `app.new` only after `checkFiles` holds.
  - Foreman builds the program in a private folder `update/next-<random>` and checks it again there. A rename to `app.new` is the last act. The next download removes the private folders of a dead run.
  - An `app.new` counts as ready only when each file has its signed size and sha256, and no other file is there. A link in it makes it not ready.
  - `command.txt` and `engine.json` are local files. Foreman copies both from `app` to `app.new` after the check.
  - Foreman keeps the update file and its signature in `update/`, beside the state. A newer verified offer replaces `app.new`, and never while a trial runs.
  - No agent may work in the base folder of an installed Foreman, or in a folder inside it. At a first install, that folder is not there yet. So the installer compares the answer of the person with the future base folder, and it asks again. `foreman uninstall` also removes `update/`.
- **U18, the next try.** A failed download never refuses the version. Each failed look starts the same wait, or makes it longer. The next try waits 10 minutes, then two times as long at each failure, to 24 hours at most.
  - The step of the failure does not matter. A good look clears the wait. It found nothing to take, or `app.new` is ready. A new start of the watcher does not reset the wait. A swap that fails has its own wait (U20).
  - A verified update file that is older than this program, or than the highest verified version, is a good answer. The look did not fail. It clears the wait and follows the 24 hours of U12.

**APP-4c-2, the swap and the proof. It is done when:**

- **U19, the quiet moment.** Foreman swaps only when its last sync, at most 5 minutes ago, had a good answer. A watcher with no runner token never swaps. The swap runs between two syncs of the loop, and never beside one.
  - These count as work: a job that holds a slot, a `lost` job whose supervisor lives, and a session that works. A journal entry `checking`, an update of a CLI and an open update order also count.
  - Two looks, 60 seconds apart, must both find no work. Foreman looks in its own home, in the home of the service and in the default home. It cannot know another home. After 7 days of waiting, the window says so.
  - `update/lock` holds the process id and the start time of its holder. With no start time, Foreman takes no lock and does not swap. The installer and `foreman uninstall` then take the lock with their process id alone. A lock whose process is gone holds nothing.
  - On Linux, a lock, a guard file and a trial hold the name of this start of the PC (`boot_id`). A file of the same start holds, also when the clock jumps. A file of another start holds nothing, also when its process id is in use again. Other systems have dates as start times.
  - A lock or a guard file from before the last start of the PC holds nothing. A process can live while its start time does not read. Its file then counts for 30 minutes. A guard touches its file each minute (a third of its limit), so a true hold is never that old.
  - A question to Windows about a process costs a second. So Foreman keeps each answer for 10 seconds. A start of a job also asks before it takes the store lock.
  - To remove a dead lock, a process first takes a second lock. The name of that one comes from the text and the file time of the dead lock. So nobody removes the lock of the next holder.
  - Some disks have no hard links. Foreman then makes the lock file with an exclusive write, and it reads the file again. An error of the disk is never "busy". The installer says the error at once.
  - The old watcher takes `update/lock` first. Then it takes the store lock of each home and looks for work again. `startJob` and `tellJob` read `update/lock` inside the store lock. The update of a CLI reads it after it took its own lock.
  - A start order that meets the lock is held. It is never `failed` and never refused. The guard, the installer and `foreman uninstall` take the same lock before they move or delete a folder.
  - The download takes the lock too, but only when it has all the bytes. It holds the lock from the cleanup of `update/next-*` to the save of `ready`. It never holds the lock during a request, because a held lock holds each start order.
  - The installer holds the lock from before its first delete of `app.new` until the old service has ended. The installer and `foreman uninstall` ask each question before they take the lock. So no lock waits for a person.
  - A key is pinned only in a version that already has this lock.
- **U20, the swap.** Foreman first checks the saved signature again, and each file of `app.new`. Only `command.txt` and `engine.json` may be extra.
  - It checks the version again with the present floor and the present refused versions. An older `app.new` then counts as not ready. That is no fault of its version, so nothing refuses it.
  - The state then says `trial`, the version and a new random number. If that save fails, nothing is swapped.
  - An old `app.old` first gets a name of its own, `app.gone-<number>`. Foreman deletes it later, when no program uses it. So an old app that still runs does not stop an update.
  - The old watcher does the two renames as its last act, and then it ends at once with `process.exit`. So it never loads a new file into the old program. A rename that fails with `EPERM`, `EBUSY` or `EACCES` is tried again for 5 seconds. After that, the old watcher puts the old folder back and ends the guard. Then it closes the trial.
  - **The wait of the swap.** Each swap that fails, and each return, makes a second wait longer. It is 10 minutes, then two times as long, to 24 hours at most. A good look does not clear it. A new version has no such wait, and a proof clears it. A return after a person stopped the service adds nothing (U23).
  - After a swap that failed, `app.new` stays there and the phase stays `ready`. So the next try needs no download.
  - Measured on Windows on 2026-12-30: the rename works while a program of the folder runs. It fails while a process has its current folder inside.
- **U21, the trial.** The service starts the watcher again from the same path. Nothing changes a unit, a task or a launcher.
  - In a trial, the new watcher starts no job, looks for no update and writes no state. Its report names its folders as usual, and a start order is held.
  - A watcher that finds another version in `app/package.json` ends itself before its next sync.
  - `foreman.mjs` first loads `src/selfupdate/first.mjs`, and that file uses only modules of Node and the guard. In an open trial with no living guard, it starts a guard before another module runs. It does this only for the exact command of the service, `foreman.mjs watch`. On Windows, it also needs the variable of the launcher. On Linux and macOS, a terminal with the same command starts the guard too. So a new version that crashes in a later module still goes back at the next start of the service.
  - The watcher also looks for a living guard before each sync, and it starts a new one when none lives. The new guard has a new limit of time. A start of the guard needs `update/lock`, so two guards never start together.
  - A start order is held only while a service is there. When the service manager gives no answer, the service file of the trial counts. A trial that is 30 minutes old and has no living guard ends. The watcher closes it, and U18 gives the next try. A return that did not end goes on at each age.
  - The service manager can give a wrong "no" at the start of the watcher, and then no proof comes. So in a trial, the watcher asks again before each sync, until the answer is yes. The proof then begins with the result of its last sync. On Windows, an unsaved process id of our own is no answer.
  - One read of the state can fail. The watcher then uses the last state that it read, and it reads again at the next sync. When a write of the proof fails, it tries again each second.
  - When another version than the one of the trial runs, its watcher closes the trial. A saved outcome decides. With no saved outcome, the version is not refused, and U18 gives the next try.
  - A watcher that finds no folder `app` and no living guard takes the lock and puts `app.old` back. Then it ends itself.
- **U22, the guard.** Before the swap, the old program copies a small guard to `update/` and starts it. The guard uses only modules of Node and loads nothing later. The old watcher swaps only after it reads the process id, the start time and the trial number that the guard wrote.
  - It has five arguments: the base folder, the Foreman home, the service file, the limit of time and the launcher. None has a default. Only Windows gives a launcher. Its current folder is the home folder of the person.
  - The time of the trial starts after the second rename. Each step of the clock adds at most 2 seconds, so a PC that sleeps does not use up the time.
  - When `app` is missing, the guard puts `app.old` back. That is so also when the service file is gone. When `app` is there and the service file is gone, the guard changes no folder and ends. It does the same when the old watcher ended before the first rename. It moves no folder while the process of the old watcher lives. When the start time of that process does not read, a trial from before the last start of the PC has no old watcher. A trial of more than 30 minutes has none then either, because a shutdown with Fast Startup does not reset the uptime of Windows.
  - The guard also ends when a person deletes the folder `update` or the whole base folder. It makes no folder again.
  - The last act of the guard is to save the end of the trial. Then it removes its own file `update/guard` and ends, and the watcher may write again.
- **U23, the proof.** The new watcher writes `update/proof.json` as its first act, with its version, process id, start time and trial number. It writes the result of each sync there, before it handles an order of that answer. The guard ignores a proof with another number or another version.

| The last result of the newest process | What happens |
|---|---|
| A good answer, and the process still runs 30 seconds later | The version is proven |
| `down`, `busy`, `redirect`, `signin`, `revoked` or `refused` | The old program comes back. The version is not refused |
| The sign-in changed, a token did not open, or another Foreman holds the loop | The old program comes back. The version is not refused |
| The process lives, and it has no result after 10 minutes | The old program comes back. The version is not refused |
| The process ended after a good answer, and no later process got one | The old program comes back. The version is not refused |
| Metorite does not accept the report (`bad_body`) | The old program comes back at once, and this version is refused |
| Another error on this machine | The old program comes back, and this version is refused |
| No process wrote a proof, or the newest one ended with no result | The old program comes back, and this version is refused |
| No watcher runs, because a person stopped the service. On Linux, only the state `inactive` says this | The old program comes back. The version is not refused, and nothing counts |

  - The trial ends after 180 seconds. While the newest process lives and has no result yet, it goes on, to 10 minutes at most. After a good answer, the guard waits 30 seconds more, also when the trial would end before that.
  - The state counts the returns that did not refuse the version. The third one that counts refuses it. A return counts only when the first sync of the old program after it gets a good answer. When that sync gets none, the cause is outside the version.
  - U18 gives the next try after each return, so no loop is faster than its wait.
- **U24, the return.** The guard saves the outcome and the reason first. If that save fails, it still goes back. Then it renames `app` to `app.bad` and `app.old` to `app`. Only then does it end the new watcher, so the service can start only the old program.
  - The guard ends one process, and never its tree. It ends nothing when the start time does not match. It repeats this until no process with a proof of that version lives, for 30 seconds at most.
  - A guard that finds a saved outcome of a return does not wait. It finishes the return. The log and the state hold the reason.
  - An old `app.bad` first gets a name of its own, `app.gone-<number>`. When the second rename fails, the guard puts `app.bad` back as `app`.
  - A program can hold the folder. The guard then tries again after 1 second, and each gap is two times as long, to 10 minutes at most. It holds no lock between two tries. The first save of the return also holds the refused version, so no later error loses it.
  - **A return that cannot end.** Start orders wait during a return. After 30 minutes, the guard looks for a good answer of the new version: one process, in two looks 30 seconds apart. When it finds one, the version is proven and start orders go on. The guard then renames nothing. A clock that goes back does not make this wait longer.
    - This never happens for a refused version, and never after a folder moved. With no good answer, the return goes on. No start order arrives then, so the hold costs nothing.
    - The other choice was to end the hold and to keep the return. Then the guard could rename the program under an agent that works.
  - Without that proof, the new version stays only when `app.old` is gone. The window then says to run the install command again.
  - The watcher, `foreman follow` and the app leave the program folder at their start. The app also starts the engine in another folder. So no part of Foreman stops a rename on Windows.
  - The next try downloads the program again. The watcher deletes `app.bad` and each `app.gone-*` when no program uses them.
  - A new program can hang before its first act. On Linux and macOS, the guard asks the service manager for the process, and it ends that one. On Windows, the guard gets the process id and the start time of the launcher, and it ends the `node` child of that launcher. It does this only after the return.
- **U25, after the end.** After a proof and also after a return, the watcher that runs stops the old screen, and starts it again when it ran. `foreman follow` ends when the version on the disk is not its own, and the app starts it again. The old program stays in `app.old` until the next update.
  - The installer and `foreman uninstall` first take `update/lock`. Then they end the guard by its process id and start time, close the trial and move folders. They wait 60 seconds at most for the lock. When they do not get it, or the guard does not end, they change nothing and say so.
  - `foreman service install` refuses in a trial, but only while a service is there. With no service, it works, and the trial goes on. `foreman service uninstall` works, and the trial goes on at the next install of the service.
  - `foreman uninstall` also removes `app.old`, `app.bad` and each `app.gone-*`.
  - Before a delete, the installer and `foreman uninstall` give `app.old` a name of its own, `app.gone-<number>`. So a folder that is deleted in part never comes back as the program.

**APP-4d, the window, the button and the new start of the app. It is done when:**

- **U26, the line in the window.** The part "This app" of Settings says one line about the update. No question comes up.
  - The line says a version that is ready, and how many agents it waits for. It also says a trial, a return, and a proven version with its time. It says why Foreman takes no version. After an install by hand, the last look no longer counts for its version and the older ones.
  - In a trial and in a return, the first page says that new agents wait.
  - "This Foreman is old" comes when the newest verified date is more than 60 days ago.
  - The page only reads. An error of this line never takes the page away.
- **U26, Update now.** `foreman-ask:update` is the fifth ask of the closed list of B2. It has a system dialog, and its first button is Cancel. After a yes, the app runs `foreman update --now`. In a browser, the page shows that command.
  - The command installs nothing. It saves the time of the press in `update/press.json`, because only the watcher writes the state (U15). It refuses an agent, a trial, `autoUpdate` off, and a PC where no service runs. A `foreman watch` in a terminal takes no update, so the command then says to close it and to install the service.
  - One press skips the wait of the look one time, and the wait of the swap one time. It skips no other rule. The signature, the files, the two looks for work and the fresh sync of U19 stay.
  - The button never stops an agent. The swap waits until no agent works, and the window says so.
  - The button never installs a version in the refused list, and never one below the replay limit. The window then says why. For a refused version, there is no button, also after its return.
  - With an empty key list, there is no line, no button and no request. With `autoUpdate` off, there is no button, and the line says how to turn it on. In a trial, in a return and while a press waits, there is no button.
- **U26, the app.** The Windows app runs its old program until it starts again. In an installed Foreman with no open trial, each tray line names the version of the engine. With an empty key list, no line names it.
  - When that is not the version of the app, the app starts itself again. It waits until its window is closed and no dialog is open. The end of the last dialog and the end of an ask look again. It shows no window then.
  - It does this one time for each version, so a release with a wrong app starts no loop. It does nothing when `foreman-app.exe` is not in the folder.
  - The engine ends with the app, and that pauses nothing.

Three limits that we accept. In the first two, the person runs the install command again:

- No guard is left when the power fails between two renames of the swap or of the return. The folder `app` is then not there, so nothing starts.
- No guard is left, and a file of the new version does not load at all. Its text is broken, or an import is not there. Node then runs no line of it, so `first.mjs` starts no guard.
- Windows can block the new start of the app, for example by a virus scanner. The old app has ended by then, so no app runs. The service and its agents go on. The person opens Foreman from the Start menu. After APP-5, the app also opens at the next sign-in. The new start is inside Tauri, which only logs its error.

**Four rules for each release (APP-5):**

- A version writes no file of the Foreman home that the version before it cannot read.
- An update that adds a file or a key keeps the old keys.
- The new version starts the guard file of the version before it, in a trial. So the five arguments of the guard keep their order and their meaning. The first three lines of `update/guard` stay the process id, the start time and the trial number.
- The workflow starts the built program one time before it signs, on Windows and Linux. A program that does not start gets no signature.

**APP-5, the release.** It has four slices: 5a, 5b, 5c and 5d. Each one merges dark, before a key exists. Each test uses a throwaway key that it makes at run time.

**Who approves a release.** The owner approves each release (owner, 2027-01-01, in chat):

```text
"its fine, for now I will approve the releases"
```

- **An accepted limit.** The agents share the GitHub sign-in of the owner. So an agent could press that approval, and GitHub does not stop it.
- **The rule.** No agent approves a deployment to `foreman-release`. No agent changes that environment, its reviewers or its secrets. This rule is advisory (R7): this text is its only fence.
- Look at this limit again before customers use automatic updates.

**The version rule.** With a pin, the install command gives the engine of the pinned release, byte for byte. With no pin, it gives the tree of the deploy.

- **The reason.** A machine that reads `same` takes no signed file, so one version number must name one content. The tree changes with no new number, and a pinned release never changes.
- **The means.** `engine.json` of a release has the form of the served `bundle.json`. So the build of the workbench bakes the pinned file in the place of its own bundle.
- **Only a deploy of production reads the pin.** A build on a development PC and in CI gives the tree.
- **The gap before the first pin.** The tree gives the new number from the merge of the version until the pin. So while no pin exists, each commit after the first change of the version leaves the shipped files of Foreman as they are. APP-5b builds the fence.
- **The number 0.1.0 is never a release.** The installs of today have it, with more than one content.
- **The pin only moves forward.** A machine refuses a lower version.
- **The price.** A repair of Foreman reaches a new install only after a release.

**APP-5a, the release tool and the build. It is done when:**

- **U27, the tool.** `scripts/foreman_release.mjs` builds `update.json`, `engine.json` and `app-win32-x64.exe` from one commit and one built app. It reads the files from the commit, and never from the working tree. The date is the date of the commit.
  - The same commit and the same app give the same bytes, on Windows and on Linux. A second build of the app can give other bytes, so the release keeps the app that it tested.
  - Cargo builds `metorite-foreman.exe`. The tool serves it as `app-win32-x64.exe`, and the update file names it `foreman-app.exe`.
  - The output passes `checkUpdate`, `offerFor`, `engineFiles` and `checkFiles`, and the real update door serves it.
  - A changed byte, a wrong version or a missing file stops the tool. An app of a debug build stops it too, because that app takes its engine from a variable.
- **U28, the signature.** The sign function takes a key object from its caller. The tool reads no key from a file, an argument or the environment. In APP-5a, only tests call this function.
- **U29, the placer.** It checks the signature and each file first. Then it writes to a given folder in the order of U10a. An error leaves no temporary file, and the old update file stays. Nothing calls it but tests.
- **U30, the workflow.** `.github/workflows/foreman-build.yml` has `contents: read`, no secret, no environment and no release. Each action has a full commit SHA.
  - It starts on a pull request and on a push to `main` that change Foreman. It never uses `pull_request_target`, and it is no required check.
  - The Windows job runs `cargo test --locked`, builds the app and starts it one time in the tray. The app must start its engine. The Linux job starts the engine.
  - No app for Linux exists before APP-7: `rfd` has no Linux backend here, so Cargo stops there.
  - A green run on GitHub closes this point.
- **Non-goals:** a real key, a change of `keys.mjs`, a publish job, a change under `deploy/`, the installer and a flag.

**APP-5b, the keys, the signature and the release. It is done when:**

- **U31, the key script.** `scripts/foreman_keys.mjs setup` makes two key pairs. It gives the release key to `gh secret set` on its standard input, and the spare key to the clipboard. It prints only the two public keys.
  - `check-backup` reads the spare key at a hidden prompt, and it prints the public key of it. No private key reaches an argument, a file, a log or the environment of a child.
  - The script refuses a run in an agent session and a run with no terminal. Only the owner runs it with a real key.
- **U32, the start.** Only a push to `main` that changes the version in `package.json` starts a release. No person and no input picks a ref. The environment `foreman-release` allows `main` only.
  - A version that is not above each release of before stops it. So does 0.1.0.
- **U33, the jobs.** The build jobs hold no secret. The sign job is the only one with the environment. It runs no cargo and no npm, and it installs nothing.
  - It compares the sha256 of each file with the build jobs. It signs, and then it runs `checkUpdate` and `checkFiles` with the committed `UPDATE_KEYS`. An empty key list stops it.
  - The publish job has `contents: write` and no key. It makes the release `foreman-<version>` with the four files, and it never replaces a file or a release.
- **U34, the fences.** A test reads the workflow: the start, the rights of each job, the one job with the environment, and the full SHA of each action. Another test holds the gap before the first pin, from the version rule.
- **Non-goals:** the environment and the secret themselves, a deploy and a flag. The owner makes both, and the owner approves each release.

**APP-5c, the pin and the place on the server. It is done when:**

- **U35, the pin.** `deploy/hostinger/foreman_dist.json` holds the version, the commit, and the size and sha256 of each of the four files. It ships `unpublished`. A test refuses a pin that goes back, and a second content for one version.
- **U36, the placement.** The deploy takes the four files of the pin from the GitHub release. It checks each sha256, and the signature with `UPDATE_KEYS`. Then it uses the placer of U29.
  - The folder is outside `/opt/acb/app` and outside the paths that `50-hardening.conf` blocks. The unit of the edge can read it.
  - With `unpublished`, the step says so and the deploy goes on. Each other failure leaves the old files and stops the deploy before the services restart.
- **U37, the install command.** With a pin, the served `bundle.json` is the placed `engine.json`, and the two installers hold its sha256. With a pin and no such file, the build of the workbench fails, and the running build stays. With no pin, nothing changes from today.
- **Non-goals:** the flag, the GCP box and a limit of the proxy. The address of a Foreman is fixed, and the GCP box does not serve it.

**APP-5d, the installer with the app. It is done when:**

- **U38, the app at the install.** On Windows x64, the installer also takes the app of its own version. It checks the signature of the update file, and the size and the sha256 of the app.
  - When the address answers 404, or the version is another one, the installer goes on with no app. It says so in one line. A wrong signature or a wrong hash also gives no app.
  - A new install never deletes an app that is there and has the version of the engine.
- **U39, a PC that wants the app.** `engine.json` says that this PC wants the app. So a PC that has only the engine takes the app with the next update (U16 changes in this slice). A server and a PC that never asked take the engine alone.
- **U40, the sign-in.** With the app, the entry of the sign-in starts the app with `--tray`, and the Start menu opens the app. With no app, both stay as today.
- **U41, the uninstall.** `foreman uninstall` ends a running app first, by its process id and start time. It stops the screen again after the last delete, so no old program starts it again.
- **U42, the clean run.** A GitHub Windows runner runs the install command from a local server, with a throwaway key. The app runs in the tray, a second install keeps it, and the uninstall leaves no file and no process.
- **Non-goals:** macOS, an app for Linux, and a certificate for Windows (APP-Q2).

**The first test of the flip, in stages.** The update routes answer 404 until the flip, so no update can work on production before it. Three facts set the stages. The address in Foreman is fixed. A watcher with `FOREMAN_TEST=1` looks for no update. And each machine with a key takes a new version when the flag is on.

1. **Before the flip, on a test PC.** An agent edge on 127.0.0.1 serves the real signed files, with the flag on for that process only. A test program calls the look and the swap with the keys of `keys.mjs` and a base folder of its own. This does not prove the watcher.
2. **The flip with no new version.** The owner flips while the folder holds the version that the machines with a key already run. So no machine swaps. The agent compares the four answers with the pin.
3. **The first real update.** Before the next release, an agent reads the version of each machine in Metorite. One test PC keeps `autoUpdate` on. A person turns it off on each other machine of HathiLabs. When another company has a machine with a key, the agent stops and asks the owner.
4. **The end.** The test PC takes the update and proves it, and one return works too. Then a person turns `autoUpdate` on again on the other machines.

### 22.6 One repository

**The Foreman stays in this repository.** An update needs a signed release, and not a repository.

- The sync has two sides, and one pull request changes both. The fences `test_foreman_wire.py` and `test_foreman_install_served.py` read both sides.
- The Metorite Connector already releases from this repository, with its own version and workflow.
- The private `forge` command and the Accounts add-on stay in the private repository `claude-hub`. A customer never gets them.
- Ask again when people outside the company write code for the Foreman, or when this repository becomes private.

### 22.7 The slices

| Slice | Task | What | Tier | Fence |
|---|---|---|---|---|
| APP-1 | 7337 | `foreman follow`, and the Windows app: window, tray, close to tray, one instance. No button that changes a right | STANDARD | `foreman/test/follow.test.mjs`, `foreman/test/screen-stop.test.mjs`, `cargo test` (by hand until APP-5), `tests/unit/test_foreman_app_fences.py`, and `foreman_app/test/drive.mjs` on a real Windows PC |
| APP-2 | 7338 | The approved look of the four pages and the tray panel, in dark and light | STANDARD | `foreman/test/screen-look.test.mjs`, captures |
| APP-3a | 7339 | The asks of §22.3 with system dialogs: a folder, new agents and the start at sign-in (B1 to B16) | HIGH | `foreman/test/asks.test.mjs`, `cargo test` and `foreman_app/test/drive.mjs` (both by hand until APP-5) |
| APP-3b | 7339 | The connection with no typed command (B17 to B23) | HIGH | `foreman/test/asks.test.mjs`, `foreman/test/connect-clipboard.test.mjs`, `foreman/test/screen-look.test.mjs`, `tests/unit/test_foreman_app_fences.py`, and `cargo test` and `foreman_app/test/drive.mjs` (both by hand until APP-5). The test of the two PowerShell texts in `connect-clipboard.test.mjs` runs by hand on Windows until APP-5 |
| APP-4a | 7340 | The version, the pinned keys and the check of the update file (U1 to U6). It ships dark, with no key | HIGH | `foreman/test/selfupdate.test.mjs`, `tests/unit/test_foreman_release.py` |
| APP-4b | 7340 | The server gives the update file, its signature and the files. The answer of a sync holds `latest` (U7 to U11). Dark | HIGH | `tests/unit/test_foreman_update_door.py` |
| APP-4c-1 | 7340 | The look, the check and the download to `app.new` (U12 to U18). It swaps nothing. No key, so it makes no request | HIGH | `foreman/test/selfupdate-get.test.mjs` |
| APP-4c-2 | 7340 | The swap, the proof of the new program and the return to the old one (U19 to U25). Built, and dark: no key, so nothing is ready to swap | HIGH | `foreman/test/selfupdate-swap.test.mjs`, on Windows and Linux |
| APP-4d | 7340 | Update now, the line in the window, and the new start of the app (U26). Built, and dark: no key, so no line and no button | HIGH | `foreman/test/selfupdate-window.test.mjs` (the line, the state of the page), `foreman/test/selfupdate-swap.test.mjs`, `foreman/test/screen-look.test.mjs` (the button, the hold), `tests/unit/test_foreman_app_fences.py`, `cargo test` (by hand until APP-5) |
| APP-5a | 7455 | The release tool and the build workflow, with no key (U27 to U30). Built, and the first run of the workflow is open | HIGH | `foreman/test/release.test.mjs`, `tests/unit/test_foreman_release.py`, `tests/unit/test_foreman_update_door.py`, a green run of `foreman-build` |
| APP-5b | 7456 | The key script, and the jobs that sign and publish (U31 to U34) | HIGH | `tests/unit/test_foreman_release.py`, and `foreman/test/keys.test.mjs` (new) |
| APP-5c | 7457 | The pin, the placement on the Hostinger box, and the version rule of the install command (U35 to U37) | HIGH | `tests/unit/test_foreman_dist.py` (new), `foremanInstallFiles.test.ts` |
| APP-5d | 7458 | The installer that adds the app, the start at sign-in and the uninstall (U38 to U42) | HIGH | `foreman/test/setup.test.mjs`, `foreman/test/selfupdate-get.test.mjs`, a clean run on a GitHub Windows runner |
| APP-6 | 7342 | `foreman status`, `foreman pause`, `foreman resume` and `foreman log` for a server | LOW | `foreman/test/status.test.mjs` |
| APP-7 | 7343 | The app for macOS and Linux. On Linux, `rfd` can use `zenity`: a dialog that a person closes then gives the text of the SECOND button. So a closed Quit or ask would act, and APP-7 must repair that first | STANDARD | As APP-1. It needs a real Mac |

**The gates and the order of APP-5.** Each slice is in rung 4 (§14.4), with the several machines. Demo of the rung: a PC of HathiLabs takes a signed update by itself, and its window says so.

| Slice | Gate | Depends on | Done when |
|---|---|---|---|
| APP-5a | AGENT-SAFE | APP-4d | U27 to U30 hold |
| APP-5b | AGENT-SAFE to build. OWNER-GATE: the environment, the two keys, the secret and each approval | APP-5a | U31 to U34 hold with throwaway keys |
| APP-5c | AGENT-SAFE to build. OWNER-GATE: the first real pin goes to production only after an approved release | APP-5b | U35 to U37 hold with a throwaway release |
| APP-5d | AGENT-SAFE | APP-5c | U38 to U42 hold |
| The flip | OWNER-GATE (`work_plan.md` §6) | All four, and stage 1 | The four stages of §22.5 are complete |

### 22.8 Questions for the owner

| # | Question | Recommendation | Blocks |
|---|---|---|---|
| APP-Q1 | Where is the private key of the update, and who signs? | **Decided by the owner on 2026-12-30.** The key is a secret of a GitHub environment, and the owner approves each release. A second key is in the password manager of the owner, and the program pins both public keys. No key is on the server of Metorite, so a break-in there cannot send a program to each machine | Nothing. The owner makes the keys in APP-5 |
| APP-Q2 | Do we buy a code-signing certificate for Windows? | Yes, before customers install it. It is the same certificate as LNK-Q3. HathiLabs can start without it | The general release |
| APP-Q3 | The approved page connects with Allow in the browser, and that needs a new sign-in flow on the server. May the first version use the copied setup code? | **Decided by the owner on 2026-12-30** (answer `d3432549-914c-4fbc-a8fa-ec0508507c1f`). Yes. The setup code exists today, and the browser way can follow | Nothing |
| APP-Q4 | Who keeps an agent away from the approval of a release? | **Decided by the owner on 2027-01-01:** the owner approves each release, and the shared sign-in is an accepted limit (§22.5) | Ask again before customers use automatic updates |

---

## 23. Servers with no screen (FORGE-SERVER, tasks 7387 to 7396)

**Status: DESIGN (2026-12-31). SRV-5a is merged (PR 5538, `4d7fc366ac`). SRV-1a, SRV-1b and SRV-5b are built and not merged. SRV-5b sends nothing while `FORGE_LOG_ORGS` is empty.** The owner asked on 2026-12-31 for a remote installation on a VPS, for an answer on several organizations, and for easy access to remote sessions. The owner left the shape to the agent. The owner approved §23.5 in chat on 2026-12-31 (task 7391). §22 is the Foreman app (task 7335).

### 23.1 The rule: one Foreman, one person, one organization

**One Foreman belongs to one person in one organization. A server can serve several organizations, with one Linux user for each.**

- **Why not one Foreman for several organizations.** An agent with the command right acts as its Linux user. It can read each file, each git sign-in and each Claude sign-in of that user. So two organizations in one user are not separate, whatever Foreman does.
- **What exists.** The service, the sign-in and the folders are per Linux user today. `machine_key` (§6.1) differs per organization, so no organization learns about the other.
- **The names.** The first user is `agents`. The next one has the name that the person gives, such as `agents-acme`.
- **The memory.** Each organization sees the free memory of the whole server. So SRV-3 gives each user a limit in its systemd slice (`MemoryMax`, `CPUWeight`). The system holds that limit, and not a Foreman.
- **Customers that do not trust each other get separate servers.** Linux users share one kernel. A server that HathiLabs offers to many customers is a sandbox, and `agent_sandbox.md` owns that.
- **A second person or a second organization** needs an own system user, on a server and on a PC. A switch between organizations inside one Foreman is not in this design.

### 23.2 Install and configure from a PC (SRV-1a, SRV-1b, SRV-1c)

`foreman server add <ssh target>` runs on the PC of the person. It uses the `ssh` program and the keys of that PC. Metorite gets no key and no address, so D252 and D268.2 hold.

1. It looks at the server and changes nothing. It stops with no systemd, and with no root or `sudo`. It also stops on a system that is not Ubuntu 22.04, Ubuntu 24.04 or Debian 12.
2. It shows each change and each download address. The person says yes one time. `remoteControl` is its own question, because it gives each Claude session a link.
3. It makes the ordinary user with a home of mode 0700, in no other group. It never uses a user that can use `sudo`. A user that exists counts only when its Foreman has the same person and organization, or no sign-in. A server that this PC saved can also go on after a yes (see "The same person and organization" below).
4. It installs git, curl and the certificates from the system. Node comes from `nodejs.org` with a checked sha256, and Claude Code from its vendor, as the new user.
5. It turns on linger, and waits 30 seconds at most for `systemctl --user` to answer. Each command of the user gets `XDG_RUNTIME_DIR=/run/user/<uid>`.
6. It clones a repository, or takes a folder that exists. A private repository gets a deploy key first (see "A private repository" below). The person then signs in to Claude Code there and answers the trust question.
7. It runs the served installer with `ssh -t`. The person pastes the setup code at the prompt of the server, and presses Enter at the folder question.
8. It runs `foreman allow` with the saved project. The command right is one question, and the default is no.
9. It ends when `foreman watch --status --json` on the server shows a good sync, or it names the step that is left.

| Command | What | Slice |
|---|---|---|
| `foreman server add <ssh target>` | The nine steps | SRV-1a |
| `foreman server list` | The servers that this PC knows, each with its state | SRV-1a |
| `foreman server status <name>` | The state, the version, the jobs and the step that is left | SRV-1a |
| `foreman server allow <name> <folder>` | One more folder for a project | SRV-1b |
| `foreman server set <name> <key> <value>` | One setting of the closed list of `foreman config` | SRV-1b |
| `foreman server update <name>` | The update path of §22.5, and no second one | SRV-1c |
| `foreman server remove <name>` | `foreman uninstall` there, after a question. The Linux user and its files stay. It says to revoke the machine in Metorite | SRV-1c |

**The rules.**
- **The code never passes through a program of the PC.** It is in no argument, environment, file or log, and `ssh` alone carries it.
- **No agent on the PC runs it.** Each `foreman server` command that changes something refuses an agent, before it calls `ssh`.
- **The target** has the form `user@host` or `host`, with no dash at a start and no space or shell sign. It always stands after `--`.
- **The names.** A user name matches `^[a-z_][a-z0-9_-]{0,31}$`. A server name matches `^[a-z0-9][a-z0-9-]{0,39}$`.
- **The remote script is a fixed text.** Each free word goes as base64url and is decoded there, so no shell reads it.
- **Text from the server is not trusted.** Foreman removes control characters and hides tokens before it shows a line.
- **A repository address** is the one of text 1 below, with no password in it. `git clone` gets it after `--`.
- **A password question** of `ssh` or `sudo` stays in the terminal, and Foreman does not read it. It can come more than once.
- **The host key.** `ssh` checks it, and Foreman never turns that check off.
- **What the PC stores.** The name, the SSH target, the Linux user and whether the server is complete. After a yes to another sign-in, it also stores the email and the organization id of that sign-in. It also stores if Foreman made the Linux user. It stores no key, no password and no code. It saves that Foreman made the user only after the server says so.
- **A stop in the middle.** Foreman saves the server as "not complete" before step 3. Each step first looks if it is done.
- **A second run** on a complete server calls no installer and stops no service.

**What the build of SRV-1a settled.**
- **The options** of `server add` are `--name`, `--user`, `--repo` and `--folder`. A port or a key needs a host name in the SSH settings of the person.
- **The same person and organization.** When the PC and the server user both have a sign-in, Foreman compares them. On a difference, it refuses a server that this PC did not save. For a saved server it shows the other sign-in and asks one time, with no as the default. It asks after the installer too. So a second organization works, and a wrong setup code shows. With no sign-in on the PC, the last yes that the PC saved counts in its place. When one side is still not known, only a saved server goes on. A user with no Foreman sign-in needs no comparison.
- **Whose server it is.** Each run of `server add` and `server status` ends with the email and the organization id of the server. It also ends with the state of `remoteControl`.
- **A user that exists** gets a warning in the plan. A `node`, `npm` or `npx` that is not of Foreman in `~/.local/bin` is refused.
- **Packages of other programs that wait** stop the setup. Foreman names the command and does not run it.
- **The group `users` is accepted.** Each other extra group refuses the user.
- **A Node of version 20 or newer** on the server stays. Else Foreman installs its pinned version.
- **The text of steps 6 and 7 goes direct to the terminal**, because `ssh` owns it then. So the rule on control characters does not reach it.
- **The trust answer has no documented check.** Until the folder is allowed, a second run opens Claude Code again.

**A private repository, `allow` and `set` (SRV-1b). This text binds the build.**
1. **The address.** A public repository has an https address. A private one has `git@host:path` or `ssh://git@host[:port]/path`. The only user is `git`, and a password is refused. The form of the address makes the choice.
2. **One key.** One key for each pair of Linux user and repository. Two repositories never share a key.
3. **Make and keep.** The Linux user makes an ed25519 key with no passphrase on the server. It lives in `~/.metorite/foreman/keys/<sha256 of the address>/`, folder 0700 and file 0600. A temporary folder and one rename put it there. A second run uses the key that is there, and replaces none.
4. **Show.** Only the public line leaves the server. The PC checks it as one `ssh-ed25519` line. It shows the line and its fingerprint. It says: an agent with the command right can read the private key. No script prints, copies or sends the private file.
5. **Read or write.** The person adds the key to that one repository with write access, then presses Enter. After the clone, `git push --dry-run` to a new branch name proves the write right. A failure gives a warning and the step to do.
6. **The host key of the git host.** The first contact runs on the terminal of the person. `ssh` asks, and the person compares the fingerprint. Foreman never answers and never turns the check off.
7. **Use.** The clone stores `core.sshCommand` in its own config, with `IdentitiesOnly=yes` and `BatchMode=yes`. Foreman refuses a home path with other characters than `A-Za-z0-9._/-`, because Git gives that value to a shell. Worktrees inherit it.
8. **`allow`.** The server must be complete. Claude Code opens for the trust answer. The command right is one question, default no. For a folder that is bound already, Foreman shows its present right, and Enter changes nothing.
9. **`set`.** The key must be in the list of `foreman config`, and the server checks the value. `remoteControl on` asks its own question. For each other key, the typed command is the yes.
10. **Agents.** `add`, `allow`, `set`, `update` and `remove` refuse an agent before `ssh` starts.

- **The scripts.** The key and the clone have scripts of their own. For a private repository, `setup` runs with the kind `none`. The scripts `setup`, `key`, `clone`, `allow` and `set` take one lock. The three scripts where a person types take none: `contact`, `claude` and `install`. A person can think for a long time, and `contact` writes only the known hosts of that user. No program of the ordinary user gets the open lock, and each wait under the lock has an end. The limit of 8,000 characters for each command stays.
- **A stop in the middle.** Before the rename, there is no key. After it, the same key shows again. During the clone there is only `.part-<name>`, which the next run deletes.
- **The mark of the user.** Root sends a fact right after `useradd`. The PC saves from it that Foreman made the user, also when a later step stops.
- **A sign-out with no program.** When the server has no Foreman program, the PC names the two token files to delete.

**What the build of SRV-1b settled.**
- **No ssh settings of the user.** `ssh` gets `-F /dev/null` with the deploy key. So no setting there can offer another key or turn the check of the host key off. A short host name of `~/.ssh/config` does not work in an address.
- **The first contact** is `git ls-remote` on the terminal, after the person added the key. It offers the deploy key only, and it asks for no password.
- **The proof of the push** runs on each run until the folder is allowed. So a stop after the clone does not lose the warning. The warning shows the public line again.
- **A clone that is there already**, with the same address, stays as it is. It gets no key from Foreman.
- **A repository with no commit** gets one loose commit in the clone for the proof. No branch names it, and nothing goes to the git host.
- **`allow` and `set`** need a terminal, and they compare the person and the organization as `server add` does. They show whose server it is before they ask or change.
- **A key that leaked** gets a new one by hand, because `server add` replaces none. The README holds the steps.
- **A complete server** clones no other repository. Foreman says so, and it names `foreman server allow`.

**Known limits.** An agent with the command right on the PC can run `ssh` itself with the keys of the person. Two servers from one disk image can have the same machine number, and Metorite then reads them as one machine.

The app gets the same flow behind "Add a server", in a later slice of §22.

### 23.3 Install with nobody at a terminal (SRV-2)

A new VPS can set itself up from cloud-init or a script. Metorite makes a one-time code for it. This is the code of §19.5, so CLD-5 and SRV-2 share one door. SRV-2 builds the door behind `FORGE_ENROLL_ORGS`. CLD-5 then uses it, and adds only the Codespaces part behind its own flag.

- The code lives 10 minutes and works one time. Metorite stores only its hash. The trade gives the two tokens of the machine.
- The installer reads the code from a file that only its user can read, and deletes the file before the trade. It refuses a code in an argument.
- A file of cloud-init can stay readable on a server. So a used or late code opens nothing, and the text on the screen says so.
- With no terminal, the installer asks nothing. It allows only the folder that the file names. It gives the command right only when the file says so.
- **The Claude Code sign-in stays a step of a person.** Until then the machine reads "Claude Code is signed out".

### 23.4 Reach a session (SRV-4)

| From | How | What it needs |
|---|---|---|
| Metorite, also on a phone | "Open session" on the task card gives the Claude link (§11.9) | `FORGE_STEER_ORGS`, and `remoteControl` on that machine |
| The task card | The steer box sends a message to the agent | The same flag |
| The Foreman app or a terminal on the PC | "Open terminal", or `foreman server open <name> <job>`. It runs `ssh` and then `claude attach <id>` | A server from SRV-1 |

**Metorite shows no SSH address and no key.** It shows the machine name and the command `claude attach <id>`. The PC of the person knows the address, so one press there is enough.

A session of another CLI has no link today. Its results still come to the card, and its log is on its machine.

### 23.5 The work log on the task card (SRV-5a to SRV-5d, approved)

**Live today:** the newest line, the plan, the questions, the summary, the files and the pull requests of each session (§11.6, §11.7). **Missing:** the steps between them. §2 kept the text of a log on its machine. **The owner changed that on 2026-12-31**, in chat: "yes, build the work log with those rules". The rules:
1. Foreman sends what the agent said and one line for each step. An example is "Changed 3 files".
2. It sends no file content and no command output.
3. It masks known secrets before the text leaves the machine. The server masks again.
4. A reader of the task reads the log, and nobody else (D12).
5. Metorite deletes a log after 30 days. An admin can choose a shorter time.
6. It is off until an admin turns it on for the organization, and each machine can say no.

**A. Source.** The adapter returns two new keys, `said` and `steps`. The log reads only these keys, never `text`, `error` or `out.log`.
- `claude -p`: `said` is each `text` block of an `assistant` event of the main session. A step is a `tool_use` block. It counts when its `tool_result` arrives, and Foreman reads only `tool_use_id` and `is_error` of that result.
- `claude --bg`: the same rules on the transcript. Its real path must be in the `projects` folder of Claude Code. Foreman reads only lines with a `timestamp` after the start of the job. It stops when the turn ends, so later work of a person in that session never leaves.
- No transcript, or an unknown shape: the log holds only the final answer, as one `said` line.
- Another CLI: no steps and no `said`. The card shows "This coding tool sends no steps."
- Never sent: thinking, prompts, system text, tool results, lines of sub-agents, and a line that is not JSON.
- Only a job with a start order of Metorite has a log.
- **Source (audit of SRV-5b).** A line is of the main session only when `parent_tool_use_id` is there and is null. `said` never comes from a `result` event, a raw line or an error. Only turn 1 of an order job has a log, so `foreman tell` adds nothing.

**B. Steps.** The machine sends `{k, n, failed}` and no words. The server and the card hold the words. An unknown `k` is refused.

| k | Tools | Words (n = 1, or more) |
|---|---|---|
| `read` | Read | Read 1 file, Read n files |
| `change` | Edit, Write, NotebookEdit | Changed 1 file, Changed n files |
| `search` | Grep, Glob, ToolSearch | Searched 1 time, Searched n times |
| `test` | Bash that starts with a runner of the closed list below | Ran tests, Ran tests n times |
| `git` | Bash that starts with `git` or `gh` | Used git 1 time, Used git n times |
| `command` | each other Bash or PowerShell | Ran 1 command, Ran n commands |
| `web` | WebFetch, WebSearch | Read 1 web page, Read n web pages |
| `metorite` | a tool of the Metorite server | Used Metorite 1 time, Used Metorite n times |
| `agent` | Agent, Task | Started 1 sub-agent, Started n sub-agents |
| `other` | each other tool | Used 1 other tool, Used n other tools |

- **Test runners.** `pytest`, `vitest`, `jest`, `playwright test`, `node --test`, `npm test`, `npm run test`, `pnpm test`, `yarn test`, `go test`, `cargo test`, `dotnet test`. `uv run`, `npx` and `python -m` may stand before one. Only the start of the command counts. `test` comes before `git`, and all else is `command`.
- **A command line never leaves**, also not its program name, its arguments or its folder. Foreman reads it on the machine only to pick `test`, `git` or `command`.
- `n` for files counts different files. The paths stay on the machine. `n` is 1 to 9,999.
- When `failed` is above 0, the line adds ", n failed". No test count shows, because it comes from command output.
- Steps of one kind in a row join in one line. A `said` line, another kind or 60 seconds ends the line.

**C. What the agent said.** Foreman does these steps in this order, on the whole text:
1. Drop a text over 64 KB. Replace each fenced code block with "[code removed]". A fence with no end goes to the end of the text.
2. Replace each value of 8 or more characters from an environment variable with a secret name. Replace each token of Foreman.
3. Replace the forms of `REDACTION_SHAPES` and `REDACTION_BEARER`.
4. Remove links, email addresses and absolute paths. A path in the project becomes relative.
5. Make one line and cut it to 1,000 characters. The cut is last, so no half of a key stays.
- **Mask (audit of SRV-5b).** The supervisor masks in memory, with the environment of the child, before any write. It first removes each invisible character, as `_clean` of the server does. Step 3 is a port of `mask_secrets`, `REDACTION_BEARER` and `REDACTION_SHAPES`. A secret name is one that `_is_pair_name` accepts. Tokens of Foreman go by their form, and the supervisor opens no token file. Step 4 takes each POSIX, drive and UNC path. The cut counts code points and leaves no lone surrogate. If a mask step throws, the text is dropped.
- The server then runs `scrub_text(text, limit=1000, strict=True)`, only while the log is on. SRV-5a adds `strict`. No second list exists in Python. `worklogmask.mjs` is a port, because JavaScript has no possessive repeat. The samples of `tests/fixtures/work_log_mask_cases.json` run through both, and a difference fails.
- The mask also takes the tokens that Metorite makes: `mbt_`, `mlc_`, `mdl_`, `mul_`, `msbx_` and `cc_`. It takes a token of 43 characters with no prefix too. A setup code with no name before it stays.
- **The promise on the admin screen:** "Metorite hides known forms of secrets. It cannot know each secret, and the agent can repeat a part of a file in its own words." Never write "no secret can leave".

**D. Wire.** A new call, `POST /foreman/log`. It never changes the sync and never delays it.
- Body: `{instance, batches: [{start_id, seq, lines: [{at, said} or {at, k, n, failed}]}]}`. Unknown keys get 422, with no echo of the body.
- Limits: 12 batches in a call, 50 lines and 8 KB in a batch, 96 KB in a body. One call a minute for each connection, and one each 20 seconds to catch up. That is 30 of the 120 writes in 10 minutes, which the sync shares.
- **Text leaves only after a yes.** Foreman first sends `batches: []`. The answer is `{on, wait_s, gone}`. While `on` is false, it sends no text and asks again after 15 minutes.
- **Before the yes.** The sender saves the last answer with its organization. The supervisor collects only while that answer is `on: true` and `workLog` is on. `on: false`, a 404 or `workLog` off deletes each waiting batch. So no text from before the first yes leaves. After a no that Foreman heard, only text from after the next yes leaves. Part G names the no that it cannot hear.
- **Organization.** The sender sends a batch only when `org` of its journal entry equals the organization of the sign-in. An entry with no `org` sends nothing.
- **Answers.** A 200 with `on: true` ends each batch of the call. After a 400, 413 or 422, Foreman sends each batch of that call alone, and it drops one that is refused again. A 401, 403, 429, 5xx or no answer keeps the bytes. The next call waits for the longest of 60 s, `wait_s` and Retry-After. After a 200 it waits `wait_s`, and 20 s at least. A 401 of the log never counts as `revoked` for the sync.
- **Loop.** One sender runs beside the sync, as `reportReach` does, and `--once` sends nothing.
- One time: Foreman writes the masked batch to the job folder, sends the same bytes until an answer, and then deletes it. The key is `(start_id, seq)` with `ON CONFLICT DO NOTHING`. The order is `seq`. A gap shows "Some lines are missing."
- The seat, the member and the organization come from the signed connection. The order must match the seat and the member, and `taken_by_instance` must not be null. The instance is not compared, because a restart of Foreman makes a new one and its jobs go on. If the order does not match, the answer lists it in `gone`, and Foreman drops its log. `gone` never names an order of this machine. The server drops a batch in silence when its newest line is older than the days of the organization.
- `at` is display data. The server holds it between the order and now. The delete counts from the server time. The check of the days reads the held time, so a wrong clock loses no text of a new order.
- Old server: 404 means off. Old Foreman: it sends nothing. A failure of this call never changes the sync state or a job.
- Load, calculated: 1,000 machines with 10 jobs give 17 calls and at most 167 rows a second. The sync gives 17 calls a second today. At about 75 KB for each job (inferred), 10,000 jobs a day hold 22 GB in 30 days. Measure the table before a flip to `*`.

**E. Table and reads.** `pm_agent_run_log`: `organization_id`, `start_id` (`pm_agent_run_starts`, ON DELETE CASCADE), `seq`, `lines` JSONB, `created_at`. One row holds one batch.
- FORCE RLS as in 705, the same-org guard of 491, unique `(organization_id, start_id, seq)`, and an index on `(organization_id, created_at)`.
- It is a new table, because the activity store cuts at 20 rows, locks the run, refreshes the hold and feeds agents.
- The server keeps the newest 60 rows of a start. An insert never locks the run and never changes `last_activity_at`.
- Read: `GET /projects/agent-runs/{run_id}/log?after=`, through `_load_visible_run` on each call. So the rule is "who can open the task now". After a move to a private project, others get 404. After a move to a wider project, its readers see the old log, as they see old comments.
- An admin with no right on the task gets 404. A signed agent connection never reaches the read: the gateway answers 401. The route gives 404 to a caller that is no person.
- A late batch can come after a reader passed its place. So when a run ends, the card waits 60 seconds and reads the whole log again.
- The read filters by the days of the organization, so a shorter time works at once. The daily prune hook deletes the rows, as `member_action_prune.py` does.
- The table has no person column. A purge of a member leaves the rows until their days end, because a purge deletes no `pm_` row (D63).
- **The log is display data.** No MCP tool, chat tool, prompt, search, knowledge or notification reads it. `get_agent_run` and `get_task_context` never hold it. The card draws plain text, with no markdown and no link.

**F. Switches.** Text leaves only when all three say yes.
- `FORGE_LOG_ORGS`: default empty, in `flag_registry.py` and `env_guard.py`, with one reader in `agent_oauth.py`.
- The organization: `org_settings` key `agent_work_log`, `{on: false, days: 30}`. `days` is 1, 3, 7, 14 or 30. Only an admin changes it, and the audit log records it. Off stops new lines and hides the log. The rows still end after their days, so On again shows the rows that are left. The switch says this. The log counts as on only while the daily delete can run. That means that the job worker is on and holds the delete of the log. If not, the setting says why, and On gets 409.
- The machine: `workLog` in the settings of Foreman, default on, because rule 6 says that a machine can say no. Any value but `true` or no key is off, and so is a settings file that does not read. Off works for anyone. On again needs a person, as other settings do. The status and the screen show "Work log: on" or "off".

**G. What the build of SRV-5b settled.**
- **The real stream.** Claude Code 2.1.358 writes `parent_tool_use_id: null` in each `assistant` and `user` line of the main session. A line of a sub-agent holds the id of its tool call. Each other line has no such key. A cleaned recording is in `test/fixtures/claude-stream-p.jsonl`.
- **`is_error`.** A good result of Write, Read or Agent has no `is_error`. So a step failed only when the key is `true`.
- **Links first.** The mask removes links before step 3, as `scrub_text` does. Else the shared case of a link gives another result than the server.
- **A bare token over a line break.** Foreman also takes a token of 43 characters that a line break cuts, with no secret name near it. `mask_secrets` of the server does not, so the sample is in `worklogmask.test.mjs` and not in the shared cases.
- **The yes has a number.** `forge/worklog.json` holds the organization, a stamp of the runner token and the number of the yes. Each waiting batch names that number, and a batch of another yes is deleted.
- **A new runner token ends the yes.** Foreman cannot see the organization of a runner token. So a running job sends no more lines after a new token. After `foreman disconnect`, the supervisor also collects nothing. A new yes deletes each batch that waits.
- **Off is at once.** `foreman config workLog off` deletes the saved yes. So a fast off and on lets no old text leave.
- **At most 60 batches of a job wait.** The server keeps 60 rows, so the oldest batch goes first.
- **A batch ends a step line.** Foreman writes one batch each minute, and the first one after 15 seconds. So a group of steps can show as two lines.
- **A no that Foreman does not hear.** An admin can turn the log off and on again while Foreman is down, or between two calls. Foreman then hears only the yes. So text from that time can leave, and text from before it that still waits.
- **An error of the API is no `said`.** Claude Code wraps it in a line of the main session. Foreman knows it by `error`, by `is_api_error_message`, by `isApiErrorMessage` or by the model `<synthetic>`.
- **A path with a space.** Between two equal quotes or backticks, the whole path goes. With no quotes, Foreman cannot see where the path ends. So the words after its first space can stay.
- **A line over 256 KB is cut before it is read.** So its text does not show, and its step does not count.

### 23.6 The slices

Each slice is in rung 4 (§14.4).

| Slice (task) | What | Tier | Flag | Gate | Depends on |
|---|---|---|---|---|---|
| SRV-1a (7387) | `server add` with a public repository or a folder that exists, `list` and `status` | HIGH | none: a person runs it | AGENT-SAFE. The run on a real server is the owner's | FORGE-8b, and `allow --project saved` of APP-3a (task 7339) |
| SRV-1b (7392) | A private repository with a deploy key, `allow` and `set` (texts 1 to 10 of §23.2). Demo: one command clones a private repository, and an agent pushes a branch there | HIGH | none: a person runs it | AGENT-SAFE | SRV-1a |
| SRV-1c (7393) | `update` and `remove` | HIGH | none: a person runs it | AGENT-SAFE to build. A real update also needs the keys of APP-5 and the flip of `FOREMAN_UPDATE_ON`, both of the owner | SRV-1b, APP-4d (task 7340). For a real update also APP-5 and the flip |
| SRV-2 (7388) | The one-time code and the installer with no terminal | HIGH | `FORGE_ENROLL_ORGS` | AGENT-SAFE, OWNER-GATE for the flip | SRV-1a |
| SRV-3 (7389) | A second user for another organization, and the limits of each user | HIGH | none: a person runs it | AGENT-SAFE | SRV-1a |
| SRV-4 (7390) | `foreman server open` and "Open terminal" in the app | STANDARD | none | AGENT-SAFE | SRV-1a |
| SRV-5a (7391) | Table, door, read, delete, organization setting. New: one migration, `gateway/routes/foreman_log.py`, `gateway/agent_log_prune.py`, `agent_edge/foreman_log_door.py`, `routes/admin/agent_work_log.py`. Changed: `agent_oauth.py`, `tool_refusals.py`, `secret_shapes.py`, flag files, `gateway/main.py`, `work_plan.md` §6 | HIGH | `FORGE_LOG_ORGS` | AGENT-SAFE, OWNER-GATE for the flip | none |
| SRV-5b (7394) | Steps, mask and sender for `claude -p`. New: `src/worklog.mjs`, `src/worklogmask.mjs`. Changed: `adapters.mjs`, `supervisor.mjs`, `metorite.mjs`, `sync.mjs`, `store.mjs`, `foreman.mjs`, `connection.mjs`, `jobs.mjs`, `forge.mjs`, `watch.mjs`, `screen/state.mjs`, `screen/web/screen.js`, `README.md`, `AGENTS.md`, `test/safety.test.mjs`, `test/forge-wire.test.mjs`, `test/selfupdate-get.test.mjs`, `test/screen-look.test.mjs`, `test/fixtures/fake-metorite.mjs`, `test/fixtures/fake-claude-forge.cjs` | HIGH | `FORGE_LOG_ORGS` | AGENT-SAFE | SRV-5a |
| SRV-5c (7395) | The transcript of `claude --bg`: `bgsupervisor.mjs`, `worklog.mjs` | HIGH | `FORGE_LOG_ORGS` | AGENT-SAFE | SRV-5b |
| SRV-5d (7396) | The card (`AgentRunPanel.tsx`) and the admin switch | STANDARD | `FORGE_LOG_ORGS` | AGENT-SAFE | SRV-5a |

| Slice | Done when | Fence (new tests) |
|---|---|---|
| SRV-1a | On a clean Ubuntu 24.04 with systemd, one command, the paste and the sign-in end with one job. A stop after each step and a second run end the same way. A second run on a complete server changes no file time and no process. No argument, environment, file or log of either machine holds the code | `apps/connectors/foreman/test/server-add.test.mjs`, with a fake `ssh`: the target rules, the base64url words, the refusal of an agent, no code in an argument, and a stop after each step. Advisory: a run by hand on a throw-away Linux, with its log on the task |
| SRV-1b | With a fake `ssh` and a local git host, a private repository clones and pushes with its own key. No address with a password is accepted. A marker in the private key reaches no output, argument or file of the PC. A stop after each step ends the same way. `allow` and `set` change one thing, and an agent causes no `ssh` call | `server-repo.test.mjs`, in the same folder |
| SRV-1c | `update` runs the update path of §22.5. `remove` keeps the user and its files | `server-remove.test.mjs`, in the same folder |
| SRV-2 | R8: a code works one time, and a late code and a code of another organization open nothing. An installation with no terminal ends with the machine in the list | `tests/unit/test_foreman_enroll_r8.py` |
| SRV-3 | Two test organizations run on one Linux machine. Neither user can read the home of the other. A job over its limit ends, and the other user goes on | `server-users.test.mjs`, in the same folder, on Linux |
| SRV-4 | One press opens the session of a running job. A name that starts with a dash or holds a shell sign never reaches `ssh` | `server-open.test.mjs`, in the same folder |
| SRV-5a | R8: no right, a private move, an admin with no right and an agent connection each get 404. Another tenant, seat or member stores nothing. The same batch twice is one row. Each key form arrives masked. With 1 day set, a row of 2 days is gone from the read, and the prune deletes it. With a switch off, nothing is stored. The run row does not change | `tests/unit/test_forge_log_r8.py`, `tests/unit/test_foreman_log_wire.py` (pairs, limits, no MCP or chat reader) |
| SRV-5b | Marker texts in a prompt, a thought, a file, a command, a tool result and a raw line never reach the fake server. Before `on: true`, no text leaves. A lost answer gives one row. A 404 or 422 of the log leaves the sync unchanged | `apps/connectors/foreman/test/worklog.test.mjs`, `worklogmask.test.mjs` |
| SRV-5c | Old lines, sub-agent lines and lines after the turn never leave. A path outside `projects` is refused. No transcript gives one line | `worklog-bg.test.mjs` |
| SRV-5d | Each kind shows its words. Text with HTML or a link stays plain. The switch shows the promise of C | vitest beside `AgentRunPanel.tsx` |

**Files of SRV-1a.** New: `src/server.mjs` and `src/serverscript.mjs`. Changed: `foreman.mjs` and `README.md`. `install.sh` and `connect.mjs` stay as they are.

**Verify SRV-1a.** `timeout 600 node --test apps/connectors/foreman/test/server-add.test.mjs apps/connectors/foreman/test/safety.test.mjs`, then `uv run python scripts/affected_tests.py --run`.

**Files of SRV-1b.** New: `test/server-repo.test.mjs` and `test/server-helpers.mjs`, the fake server that two test files share. Changed: `src/server.mjs`, `src/serverscript.mjs`, `src/store.mjs` (it exports the list of settings), `foreman.mjs` and `README.md`.

**Verify SRV-1b.** `timeout 600 node --test apps/connectors/foreman/test/server-repo.test.mjs apps/connectors/foreman/test/server-add.test.mjs apps/connectors/foreman/test/safety.test.mjs`, then `uv run python scripts/affected_tests.py --run`.

**The work log.** Demo of the rung: a job runs, and its steps show on the card within 2 minutes. The demo needs 5a, 5d, and 5b or 5c. Build first the one that matches the mode of your start orders.

**Verify SRV-5a:** `bash scripts/dev_db.sh`, `eval "$(bash scripts/dev_db.sh --export)"`, then `timeout 900 uv run pytest tests/unit/test_forge_log_r8.py tests/unit/test_foreman_log_wire.py tests/unit/test_foreman_wire.py tests/unit/test_mcp_edge_readonly.py tests/unit/test_agent_box_health_r8.py tests/unit/test_tenancy_boundary.py`, then `uv run python scripts/affected_tests.py --run`.

**Verify SRV-5b and 5c:** `timeout 600 node --test apps/connectors/foreman/test/worklog*.test.mjs apps/connectors/foreman/test/safety.test.mjs apps/connectors/foreman/test/adapters.test.mjs`, then the affected tests.

**Verify SRV-5d:** in `workbench/control_plane`, `npx tsc --noEmit && npx vitest run src/app/projects`.

**Non-goals:** command lines, diffs, test counts, steps of other CLIs, search in the log, and an export.

### 23.7 Questions for the owner

| # | Question | Answer |
|---|---|---|
| SRV-Q1 | May the steps of a session leave its machine and show on the task card, by the six rules of §23.5? | **Yes, with those rules** (owner, 2026-12-31, in chat). An organization turns it on for itself |

## Changelog

- 2027-01-01. A window that a person just closed could open again (task 7459, §22.4). `wish.rs` now knows if the window is open, and an answer from before the X counts for nothing. No test with a real window ran yet.
- 2027-01-01. APP-3b (task 7339), after the review: an open session of another organization stops a new sign-in. The check holds the whole code, and a clipboard that does not read has its own sentence.
- 2027-01-01. APP-3b (task 7339): the connection with no typed command is built. §22.3 holds B17 to B23, B2 holds six asks, and APP-Q3 is decided.
- 2027-01-01. A review of SRV-5b changed the mask of a path, the error of the API and the yes after a disconnect (§23.5 G).
- 2027-01-01. SRV-5b is built (task 7394). §23.5 holds what the build settled.
- 2027-01-01. The audit of SRV-5b (task 7394) cleared its text: the source, the test runners, the mask, the yes, the organization, the answers and the loop (§23.5). The row of §23.6 names each file.
- 2027-01-01. SRV-1b (task 7392) is built and not merged. §23.2 holds what the build settled.
- 2027-01-01. SRV-1b (task 7392): §23.2 holds texts 1 to 10 for a private repository, `allow` and `set`. §23.6 holds the done-when, the files and the verify command. A real update of SRV-1c also needs APP-5 and the flip.
- 2027-01-01. APP-5 (task 7341) is four slices: 5a to 5d (tasks 7455 to 7458). §22.5 holds U27 to U42, the approval by the owner, the version rule and the stages of the first flip. APP-5a is built: the release tool, the placer and the workflow `foreman-build`, with no key.
- 2027-01-01. Three gaps near a stop of the screen are closed (task 7433, §22.4). A press on Open during a stop opens the window. A stop also ends a screen that still starts. Open starts a screen that is gone, also with an open window.
- 2026-12-31. APP-4d (task 7340): the line in the window, Update now and the new start of the app are built (U26). The row is HIGH now, and B2 holds five asks. A review then took the button away for a refused version, and it named a third limit. `foreman uninstall` on Node 24.11 left the link of a service whose unit was gone. It removes that link now. A review of APP-4c-2 gave eight repairs. Two are a wrong "no" of the service manager and a return that cannot end. The other six are rules of the lock, the guard and the installer. The app now waits for a screen that starts or is busy. "Quit Foreman?" has Cancel first. The key list is still empty.
- 2026-12-31. FORGE-SERVER (tasks 7387 to 7396): §23, servers with no screen. One Foreman belongs to one person in one organization. A server holds one Linux user for each organization.
- 2026-12-31. APP-4c-2 (task 7340): the lock, the swap, the guard, the proof and the return are built (U19 to U25). The key list is empty, so no machine swaps. The window of U26 is APP-4d. A review then gave a failed swap its own wait and a dead lock its end. It also gave a trial its longest time. `first.mjs` starts a guard that is gone, and a person who stops the service refuses no version.
- 2026-12-31. APP-4c-1 (task 7340): the look, the state, the download to `app.new` and the setting `autoUpdate` are built (U12 to U18). The key list is empty, so a real run makes no request. The swap is APP-4c-2. A review then gave each failed look one wait, and a private folder to the download.
- 2026-12-30. APP-4a (task 7340): §22.5 holds U1 to U6, and APP-4 is four slices. The check is built, and no program calls it.
- 2026-12-30. APP-3 (task 7339): the audit of the spec found no "done when", so §22.3 now holds B1 to B20. The slice is split in two, and APP-Q3 is new.
- 2026-12-31. READY-1c (task 7330) is built and dark: the picker, the dialog and the card after the press. §21.7 holds what the build settled.
- 2026-12-31. READY-1d (task 7330) is built and dark: the chat tools offer ready places only, and they say the sentence and the step of the server (§21.8).
- 2026-12-30. READY-1b (task 7330) is built: the Foreman sends `takes_tasks` and `blocked`, and it holds an order for `account` and `room` (§21.3). It merges only after READY-1a is on production.
- 2026-12-30. READY-1a (task 7330) is built and dark: the server half of §21. §21.7 holds three points that the build settled.
- 2026-12-30. FORGE-READY (task 7330): §21, one readiness rule for the list, the press and the take. It ends the state `waits` of §19.1 behind the flag `FORGE_READY_ORGS`. No code.
- 2026-12-30. FORGE-APP (task 7335): §22, the app, the automatic update and the one-repository answer. The owner approved the design.
- 2026-12-28. FORGE-4c-2 (task 6139): §14.2 holds the card and the chat tool of K12. FORGE-10d (task 6939): the agent block finds a claimed run. FORGE-4c-1, FORGE-10c and CLI-4a read merged. The review of FORGE-4c-2 added the 24 hours, the ready machine and the way of the saved answer. It also set the text of the machine row and the pill.
- 2026-12-27. FORGE-4c (task 6139): the owner moved one press of FORGE-20 to rung 2. §14.2 holds K1 to K12. §10 says 3 minutes, as §4.10 does.
- 2026-12-10. FORGE-0 (task 5931): the first text.
- 2026-12-10. FORGE-W4 (task 5993) is built and dark: §11.5 holds what was built.
- 2026-12-11. FORGE-4a (task 5957): the gateway half of the call of the Foreman (§14.2 FORGE-4).
- 2026-12-11. FORGE-4b (task 5957): the edge door of the Foreman and the code `revoked` (§14.2 FORGE-4).
- 2026-12-11. FORGE-3b (task 6022): one start door, `/agent-runs`. The order commits with the run. A double click joins, and a stale own run does not block (§4.5, §11.3, §14.2 FORGE-3).
- 2026-12-11. FORGE-7 (task 5960): the sync loop of the Foreman is built against a fake Metorite, and it is not wired (§14.2 FORGE-7).
- 2026-12-11. FORGE-17 (task 5971), the docs half: §5.2 holds the answer of Q2 and the allowlist of an admin's read. §6.2 defines `copied_at`, the pause of a copied seat and the place of the switch. §6.3 defines the jobs of a seat, the page and the anchor `agent_oauth.py:1204`. Q-A, Q-B and Q-C wait for the owner.
- 2026-12-11. FORGE-W9 (task 6153): the Foreman screen, its guard, the seam for add-ons, and the rows of W10 and W11. The switcher is out of scope as a private add-on.
- 2026-12-12. FORGE-W12 (task 6204): the read door `GET /foreman/map` (W12a) and the Machines view of the Foreman screen (W12b). §4.2 names the one read, and §13 row 18 records the widening of Q18.
- 2026-12-12. FORGE-W10 (task 6154): the Foreman sends its account in the `accounts` list that Metorite already stores. No migration and no flag. The masked name waits for FORGE-17.
- 2026-12-13. FORGE-W10b (task 6154): the key `initial` of an account, the masked name on the Machines panel, and the person-only rule (owner, answer c6f2201f). The initial is person-only always. With `AGENT_ACCOUNT_PRIVACY_ORGS` on, the accounts, the use and the switch and limit names of other people go too. FLEET-9 then sees none of them. Fix round 2: on, the limit bell of an admin holds no account name either.
- 2026-12-12. FORGE-6b (task 5959): an answer order starts a new run, and the old run goes to `abandoned` (owner, answer `aaa65129`). FORGE-6a merged (§4.9, §14.2 FORGE-6).
- 2026-12-23. FORGE-STEER (task 6524): §11.9 records the spike and PR 1, the report of how to reach a live session.
- 2026-12-23. FORGE-CLOUD (task 6532): §19, the design of places, the one picker, the add flows and the slices CLD-1 to CLD-9. The owner approved it on the same day.
- 2026-12-23. CLD-1 (task 6560): the groups and the states of the places are merged (pull requests 4842 and 4856).
- 2026-12-23. STEER-2 (task 6527): "Open session" and its popover are merged (pull request 4854).
- 2026-12-23. CLD-3a (task 6562): the place record `agent_cloud_places`, its two routes and the key `cloud_places`, dark behind `FORGE_PLACES_ORGS`. §19.1 now says that a Claude cloud start opens no run. §19.3 and §19.5 say what each slice holds.
- 2026-12-23. CLD-3b (task 6562): the hand-off to claude.ai, the "Claude cloud" block on the "AI agents" page and the Claude cloud row of the picker, dark behind `FORGE_PLACES_ORGS`. §19.4 says what was built.
- 2026-12-23. FORGE-CLI (task 6573): §20, what updates Claude Code on a box, the design and the slices CLI-1 to CLI-4.
- 2026-12-23. FORGE-CLI-2 (task 6653): §20.4, the update command. The daily check moves to CLI-2b (task 6663). The command is built, and its test uses a fake `claude`.
- 2026-12-23. CLI-3a (task 6676): §20.5, the versions on the machine row, dark behind `FORGE_CLI_ORGS`. "Update now" stays in task 6654.
- 2026-12-24. FORGE-7c (task 6745): a start order of the sync starts a session that a person can open. The first token reports its link (§11.9, §14.2 FORGE-7).
- 2026-12-24. FORGE-7b (task 5960): with a runner token, `foreman watch` runs the sync in place of the read. §13 rows 2 and 13 are done (§14.2 FORGE-7).
- 2026-12-23. CLI-3 (task 6654): §20.6, the design of "Update now", with the slices CLI-3b, CLI-3c and CLI-3d. A new flag `FORGE_CLI_UPDATE_ORGS` gates the act. No code.
- 2026-12-23. CLI-3b (task 6654): the server of "Update now" is built, dark. §13 row 19 records the change to D268.3 and §5.2, and it waits for the owner. The audit of the spec changed §20.6 in nine places.
- 2026-12-24. FORGE-7a (task 5960): the inputs of the sync, the runner token, the project of a folder, the machine number and `bad_body`. It starts nothing (§14.2 FORGE-7).
- 2026-12-24. CLI-2b (task 6663): §20.7, the daily check of Claude Code, off by default. CLI-3b is merged, and FORGE-7b starts the sync loop, so §20.6 says so.
- 2026-12-26. FORGE-10c (task 6898): three repairs of the screens of the recover step. FORGE-10b reads merged (§14.2 FORGE-10).
- 2026-12-25. FORGE-10b (task 5963): §14.2 holds C9 and C10, the screens and the two chat tools of the recover step. FORGE-10a reads merged.
- 2026-12-24. FORGE-10a (task 5963): §14.2 holds the criteria C1 to C8 of the recover step, the server half. FORGE-7c reads merged, and FORGE-20 owns the end of a dead order in FORGE-12.
- 2026-12-25. FORGE-8a (task 6828): `foreman service` starts the watcher at sign-in. FORGE-8 has four slices, and §14.2 holds the criteria S1 to S10. §11.4 names the missing place of a machine with a Foreman.
- 2026-12-26. FORGE-8c (task 6830): a machine that runs the Foreman is one place in "Ask an agent" (§11.4).
- 2026-12-27. FORGE-8b (task 6829): one command installs the Foreman, and `foreman uninstall` removes it. §14.2 holds the criteria A1 to A9. It is dark behind `FORGE_INSTALL_ENABLED`. S6 now says that Windows has no check of folders that another user can write.
- 2026-12-27. FORGE-8d-1 (task 6831): the dialog "Run agents on this machine". §14.2 holds the criteria D1 to D14. New rows: FORGE-8d-2 (task 6931) and FORGE-8d-3 (task 6932), both before FORGE-11.
- 2026-12-27. FORGE-8d-2 (task 6931): the PATH and the Node of the service leave out a link that an agent or another person can replace. §14.2 holds the criteria P1 to P6. The first text of the row named a repair by the installer, and no slice builds that.
- 2026-12-27. CLI-3c (task 6654): the Foreman half of "Update now" is built, off by default. The owner answered CQ1: the person of a machine agrees on that machine first. The audit changed §20.6 in eight places. The update is a process of its own, a restart does not end it, and a stopped update reads `lost`. §20.7 and FORGE-8b read merged.
- 2026-12-27. FORGE-8d-3 (task 6932): one row, one Rotate and one Revoke for the two tokens of a machine. §14.2 holds the criteria P1 to P14. FORGE-8d-1 reads merged.
- 2026-12-27. CLI-4 (task 6655): §20.8, "needs an update" after a failed start. The owner chose "report", so there is no model list and no picker. The slices are CLI-4a (the server and the row) and CLI-4b (the Foreman). §20.6 now reads CLI-3c as merged.
- 2026-12-29. FORGE-8g (task 7149): the section on AI agents, the entry of the installer, and the set-up list of the screen. §14.2 holds the criteria G1 to G3.
- 2026-12-30. APP-4b (task 7340): the agent edge gives the update files of the Foreman, and a sync names the latest version. §22.5 holds the criteria U7 to U11. It is dark behind `FOREMAN_UPDATE_ON`.
- 2026-12-30. APP-4c (task 7340): §22.5 holds the rules of the download, the swap, the proof and the return, U12 to U26. An audit changed the proof: a program that got no good answer is not proven, and the old one comes back.
