# Workflows App — Project Plan (deterministic automation over the agent fleet)

> **Product:** Metorite · **Feature:** Workflows app (`/workflows`) · **Updated:** 2026-11-12 · **Version:** 0.3 · **code check of 2026-08-03 is old. The 2026-11-13 check covers only the trigger path in §6 and the F13 note**
> **Status:** 🔄 Slices 1+2 built — data model (migration 132) + gateway API + MAF compiler/engine + `/workflows` visual editor + Module Studio + **Workflow Copilot (F14)** + **keyword capability search (F15; semantic → BO‑22)** + **event triggers (F10)** + **approval node with pause/resume via the Action Broker inbox (F11)** + **workflows as agent tools (F13)** + **run-history drill-in (F9 complete: a history row replays its recorded node results onto the canvas)** + **F1/F6 complete (gallery search + duplicate/delete, version rollback via the status-badge popover)** + **F3's logic vocabulary complete (wait node — inline under a minute, durable pause above it; approval and wait now both in the catalog/palette)**. All five trigger kinds live: manual, api, webhook, schedule, event. Engine semantics are locked by a golden trajectory eval (`evals/trajectories/test_workflow_engine_trajectory.py`, CI-blocking); orphaned `running` rows are swept to `failed` at gateway startup (paused runs survive — resume rebuilds from the pause snapshot). **R2 is mitigated (migration 134):** a published workflow whose unattended runs fail `AUTO_DISABLE_AFTER` times consecutively disables itself with a recorded reason, and `POST /{id}/enable` is the one-click way back.
> **Clean-up pending (2026-11-14, task 3256).** The "agents" thesis of §0 predates D99 and D117. Since WFC-2 the palette offers one AI step, Ask Mira, and the rest of the clean-up is planned. See the WFC rows of `ai_studio.md` §14 and decision D223 (the owner confirmed it on 2026-11-14). This note does not re-verify the rest of this spec.
> **F13 is tenant-bound (2026-10-15).** In production the agent tools saw no workflow. The service read `workflows` without a tenant, and FORCE RLS returned zero rows. Now each tool passes the org of the agent run. The service binds that org for the list, the run row, the pause row and the status read. An approval resumes the run in the approver's org. With no org, a tool refuses. An agent cannot start a workflow with a wait that can pause, because no scan resumes a run with no org. Since H4 slice 6c part (c), the manual, schedule, webhook and event runs bind an org too (HANDOFF H-328). Fence: `tests/unit/test_workflows_tool_rls_r8.py`.
> **H4 slice 6c part (a) is built (2026-11-02, HANDOFF H-328).** A run that carries an org now binds that org in its nodes. `build_node_services(actor, workflow_id, organization_id)` takes the org from the run. The module read, the `pm_task` write, the lifecycle sweep and the `notify.whatsapp` owner read each use it. Fence: `tests/unit/test_workflows_lifecycle_rls_r8.py`.
> **H4 slice 6c part (b) is built (2026-11-03, HANDOFF H-328).** The schedule scan, the wait scan and the startup sweeps loop over the orgs. They bind each org that `WORKFLOW_UNATTENDED_ORGS` lists, and the list ships empty. An empty list starts no run, writes no run row and sends nothing. The flip is OWNER-GATE. Fences: `tests/unit/test_workflows_lifecycle_rls_r8.py` section 9, `tests/unit/test_workflows_unattended_flag.py`, `tests/unit/test_workflows_start_run_org_fence.py`. A workflow with a task node on an untaken branch ran before part (a), and now it refuses. The schedule scan of a listed org refuses a workflow with a task node too, because a schedule has no member to check. The claimed tick leaves a `cancelled` run row with the reason. The wait scan resumes a run with the no-person mark (AUTO-7a), whatever the kind of the run. Part (c) took `triggers.py`, `hooks.py` and the manual Run (below). The F13 long-wait refusal stays.
> **STB-5 R8 evidence of part (c) (2026-11-11, task 2133).** `tests/unit/test_workflows_triggers_r8.py` proves under FORCE RLS that no start door starts a run in another org. Four strict `xfail` cases hold the findings. The event and webhook doors read unbound, and the manual Run cannot write its run row. A webhook replay starts a second run. Part (c) fixed each one and removed the four marks.
> **A signed time on the webhook door is built (2027-01-02, task 7556).** A request with `X-CC-Timestamp` works once. §3.3b holds the two formats.
> **H4 slice 6c part (c) is built (2026-11-12, HANDOFF H-328, task 856).** Each start door passes an org to `start_run`. The hook door loops over the listed orgs and reads the token in `_tenant_session(org)`. A token of an org that is not listed answers 404 "Unknown hook", the same as a bad token. The event door reads `current_tenant()` once. Only a member request that emits binds one, so the webhook receivers start nothing. It never takes the org from the payload. The manual door passes the org of the row that the member read, with no list. It refuses a long wait in an org that is not listed. The hook, event and manual doors refuse a task node, as the scan does. A replayed webhook delivery (`Idempotency-Key`, else `X-CC-Delivery`) starts no second run and answers 202 `duplicate` (`workflow_runs.delivery_key`, migration 420). `WORKFLOW_UNATTENDED_ORGS` still ships empty, and its flip stays OWNER-GATE. Fence: `tests/unit/test_workflows_triggers_r8.py`.
> **Part (a) acceptance.** A module node and a Projects node run to the end under FORCE RLS in the run's org. Org B's run never reads org A's module or task.
> **What part (a) does not do.** It changes no start path. Only the F13 runs and their approval resumes carry an org. A run with no org keeps the old path, so its module, task, sweep and notify nodes fail under FORCE RLS. (Since task 566 S4, 2026-12-25, such a run raises `TenantUnbound`.)
> **The one thing part (a) wakes.** An approver can clear a run that paused before RLS, whatever started that run. The approval door opens the run in the approver's org, and RLS makes that org equal the stored org. The resumed nodes take the org from the run row, so the module and notify nodes of that run now work. A person approved that run, and nothing wakes without one.
> **The member of an agent node.** `_workflow_billing_member` stays a discovery read. A run copies the context of what started it. So the agent node of a run that a chat started acts and bills as the verified member of that chat. A run with no member in its context stays memberless, and the Router refuses its agent node.
> **A task node has no member check.** `pm_task` and `pm_lifecycle` write `pm_tasks` by primary key, and no step asks what the starter of the run can see. So `run_published_workflow` refuses a workflow with such a node, whether its task id is a template or fixed. `resume_run` closes a run as `cancelled` when such a node has not run. Before this part, those nodes failed under RLS, so an agent loses nothing.
> **Still open after part (c).** The refusal above stays until a run checks a verified member. Before a schedule, event or manual run can write a task, the design must say which member's rights apply. The manual Run has the same question, because a person can pick a target through the trigger payload.
> 🔴 **OWNER-GATE, not `[AGENT]`.** Parts (b) and (c) give the other runs an org, behind the guard flag `WORKFLOW_UNATTENDED_ORGS`. Both parts are built. The owner listed 16 organizations (`work_plan.md`, "Unattended workflows are on"). Each new organization on that list needs the owner. Before one goes on it, read two lists for it: its published workflows with an agent node, and its paused waits of a kind other than schedule, webhook and event. A run with no member has no billing member, so an agent node fails, and five failures disable the workflow.
> **Slice 3 re-scoped 2026-08-03 (truth pass, §8.3).** The one-line Slice 3 asked for three things and **one of them is already shipped**: describe→generate→refine full-graph authoring landed as F14 (`39b1e17a`) and is **struck**. "Parallel fan-out" is also shipped (`engine/graph.py:17`; MAF's superstep scheduler routes it) — the unbuilt half is **fan-in/join**, restated as such. What genuinely remains is **fan-in/join (8.3b), loops (8.3c), and a template gallery (8.3a — nothing exists)**. Two owner decisions recorded the same day: Metorite is an **internal Fracktal tool** (§1.4) (re-scoped 2026-08-08, see §1.4 note) and **loops are approved** despite §11 R1 (§8.3c).
> **Parent RFC:** [`docs/workflow-editor/README.md`](../../docs/workflow-editor/README.md) — stack selection (React Flow), the compile-to-MAF-Workflows decision, data model, editor UX, trigger taxonomy. Read it for *how*; this doc is *what, why, and why now*. Interactive mockup: `docs/workflow-editor/mockup.html`.
> **Reference precedents:** [`task_manager_app.md`](task_manager_app.md) (app spec shape) · [`docs/app-workshop/README.md`](../../docs/app-workshop/README.md) §4.0 (the platform contract this app also enforces).
> **Engine uplift backlog — §13 (added 2026-08-06).** A code-verified read of Paca's automation engine (`paca_pm_research_2026-08.md` §4–§6) against this engine, as eight scoped items **U1–U8** with done-whens, plus the `pm.*` binding that already ships and the five Paca features deliberately refused. §13 is **backlog, not built work**. It does not change Slice 3 (§8.3) or Slice 4 (§8.4).
> **§15 added 2026-11-29 (D238.1, task 4350): PLANNED.** Email rules start workflows through `email.rule.matched`, and the rule action `ADD_TASK` adds a task. No slice is built.
> **§16 added 2026-11-30 (D241, task 4440): SPECIFIED.** The parity rows FO-W1 to FO-W4, the host allow list of `http.request`, and the scope of tasks 4403 to 4405. No slice is built.
> **Policy amendment:** ADR-028 (see `system_architecture.md`) amends ADR-014 and `project_plan.md` C-09 / §2 non-goals — see §10.

---

## 0. One-paragraph thesis

Metorite has a fleet of specialist agents, a registry of integrations, and event plumbing (webhooks, schedules, streams) — but the only ways to make them act are a chat prompt or an engineer editing `agent_registry.json`. The Workflows app closes that gap: a visual, no-code builder in the Control Plane where an operations maker composes **deterministic automation graphs** — trigger → agents → integration tools → code modules → approvals — that run without anyone typing a prompt. Agents stay code-authored in Git (the platform philosophy is untouched); workflows are a **new artifact type, DB-persisted configuration** that *orchestrates* those agents as data, compiled at publish time to the Microsoft Agent Framework's native Workflows engine we already run. Where a step needs bespoke logic (clean this CSV, dedupe these CRM rows, reshape this payload), the maker doesn't write code — they describe the task in the **Module Studio** and get a validated, typed, reusable module generated conversationally.

**The one-sentence pitch:** *describe or draw the automation once, and the company's agents, integrations, and custom logic run it on every webhook, schedule, or event — deterministically, observably, and with a human gate on anything that writes out.*

---

## 1. Product definition

### 1.1 Why now (business context)

Fracktal Works runs sales, delivery, support, and finance across Zoho CRM, ClickUp, Gmail/Outlook, WhatsApp, and Odoo. Today, cross-system busywork is handled one of three ways:

1. **A human does it** — copy the lead from the email into Zoho, make the ClickUp task, chase the follow-up. Toil, error-prone, invisible.
2. **A chat prompt does it** — someone asks an agent in `/chat`. Powerful but *on-demand and non-deterministic*: it happens only when asked, and the LLM decides the steps each time.
3. **An engineer hard-wires it** — `webhook_routes` in `agent_registry.json`, the email automation rules engine, a bespoke scheduler loop. Deterministic but *developer-gated*, scattered across four mechanisms, and invisible to the people who own the process.

The missing quadrant is **deterministic + self-serve**: the ops owner defines the process once, the platform runs it every time, and the run history shows exactly what happened. That quadrant is where n8n/Zapier/Make live for generic SaaS — but none of them can invoke *our* agents, *our* integration credentials, *our* approval inbox, or *our* memory. The moat of this feature is that workflow nodes are thin adapters over capabilities Metorite already owns.

### 1.2 Business goals (the "automation goals")

| # | Goal | Measure (v1 target) |
|---|---|---|
| G1 | **Convert manual cross-system toil into governed automation.** | ≥ 5 live production workflows covering real Fracktal processes (lead intake, CRM hygiene, task escalation, report digests) within 30 days of GA. |
| G2 | **Make automation self-serve for non-engineers.** | An ops maker builds and publishes a 5-node workflow, unassisted, in < 30 minutes. Zero Git/IDE involvement. |
| G3 | **Make the agent fleet programmable, not just promptable.** | Every registered agent and every integration action is invocable as a typed workflow node — the same catalog the orchestrator sees. |
| G4 | **Keep outward writes governed.** | 100 % of workflow steps that write to source systems route through the approval / Action Broker path (non-negotiable #4); no workflow bypasses it. |
| G5 | **Consolidate the automation surfaces.** | New automations land in Workflows instead of new bespoke rule engines; the email automation rules engine is the named generalization precedent (RFC §3), and `webhook_routes` bindings become workflow triggers over time. |
| G6 | **Full auditability.** | Every run persists per-node inputs/outputs, status, timing, and cost attribution; run history is first-class UI, and runs surface in `/observability` like agent and app activity. |

### 1.3 Personas / situations to design for

- **The maker** (ops/sales/delivery manager; `workflows` feature grant): owns a business process, knows the systems involved, does not write code. Builds in the canvas, tests with sample payloads, publishes. The whole UX is designed for this person.
- **The approver** (executive or the maker's lead): sees approval-gated steps in the existing approvals inbox; approves/rejects with context (which workflow, which node, what payload).
- **The engineer** (platform team): authors agents and skills in Git exactly as today; adds integrations to the registry; audits generated modules. Never needs to touch the canvas for a workflow to exist — but can, and gets versioned, inspectable JSON artifacts rather than tribal automation.
- **The agent** (yes, an agent): the orchestrator can list and trigger published workflows as tools, so conversational requests ("run the lead-intake flow on this") reuse governed automations instead of improvising.

### 1.4 Explicit non-goals (v1)

- **Not an agent editor.** No editing of `agents.py`, instructions, or skills from the canvas — ADR-014's authoring rule stands for *code* artifacts.
- **Not a second runtime.** No n8n, no LangGraph, no embedded workflow engine — the graph compiles to MAF Workflows (ADR-028). If MAF can't express something, the platform grows; the app never routes around it.
- **Not a general-purpose code platform.** Modules are sandboxed, dependency-free, pure-transform Python; anything bigger belongs in a skill repo via PR (and Module Studio says so — the "builder refuses and redirects" rung of the platform contract ladder).
- **Not multi-tenant marketplace tooling.** Workflows are org-internal; sharing/templates beyond this org are Phase 4+. *(Clarification 2026-08-01: the org-internal template gallery is Slice 3 — this non-goal refers to cross-org marketplace sharing, not in-org templates.)* *(unchanged for now; revisit at MT-2 — `saas_multitenancy.md` §2)*
- **No autonomous outward writes.** Same rule as everywhere else: write-class integration actions require the approval node / Action Broker disposition until BO‑1 lands fully.

**Re-scoped 2026-11-30 (D241, D207, D15).** Metorite is multi-tenant SaaS, and its App Store installs a first-party app into an org (D207). A workflow of a store app installs into that org and runs only there. The non-goal above now means one thing: no workflow is shared between orgs at run time. The "internal Fracktal tool" decision below is history. The storage answers of §8.3a rest on the old "one org" premise, and they are history too.

**OWNER DECISION 2026-08-03 — Metorite is an internal Fracktal tool.** The team uses it; there are no external tenants and none are planned in this app's horizon. Scope is weighed accordingly: features whose only justification is *someone else's org* (template marketplaces, per-tenant template stores, sharing permissions on content) are out, and "one org, engineers in the room, ships with the code" is a legitimate answer to a storage or distribution question — see the §8.3a decision, which is decided on exactly that basis. This does **not** relax the platform contract (§3.2), the approval gates (G4), or capability checks (Q3): internal does not mean unguarded, it means un-multi-tenanted. *[Premise re-scoped 2026-08-08 (D15, WS-29): external tenants are now planned — this decision's storage/distribution answers stand for the internal org today and must be re-visited at MT-2 (module entitlements); 'none are planned' is struck.]*

---

## 2. Feature set (prioritized)

Feature IDs `F1..F15`; Must/Should/Could is for v1 (phases in §8).

| ID | Feature | Priority | Notes |
|---|---|---|---|
| F1 | **Workflow list + CRUD** — gallery at `/workflows` with status (draft/published/disabled), search/filter, create/duplicate/delete | Must | Feature-gated (`workflows` slug), default-deny like all panes |
| F2 | **Visual editor** — three-pane canvas (palette · canvas · inspector) + run console; React Flow; nodes color-coded by category (RFC §5.2) | Must | The priority surface; mockup is the reference |
| F3a | **Typed tool arguments** — each integration action declares its parameters (`type[?][\|description]`); the inspector renders a field per argument, publish refuses a node missing a required one, and the runtime re-checks before dispatching | Must (shipped) | Parsed once server-side (`engine/tool_args.py`) and served pre-parsed, so the browser never re-implements the grammar. `{{refs}}` satisfy required checks and skip type checks — they resolve at run time. A raw-JSON escape hatch remains for arguments a form cannot express. Prior art: n8n's typed node parameters / Sim's `subBlocks` |
| F3 | **Node catalog from the platform** — Agents (from the live registry), Integration actions (from `acb_skills` integrations), Logic (condition, set-variable, human approval, wait), Modules (F7), HTTP request, Output/notify | Must (shipped) | Catalog served by the gateway, not hard-coded in the UI (G3). The **wait** node is durable by design: ≤60s sleeps inline, anything longer pauses the run with a deadline in the pause snapshot and the schedule scanner resumes it — so a "wait 2 days, then follow up" survives a gateway restart without BO‑20 |
| F4 | **`{{…}}` data references** — any node's config can reference the trigger payload and upstream node outputs; picker + design-time validation of unresolved refs | Must | The state bus; RFC §6.4 bridge |
| F5 | **Test run + live node status** — run with sample trigger data; nodes pulse queued→running→ok/err; per-node output in the run console (SSE) | Must | Tightest feedback loop; reuses the SSE relay pattern |
| F6 | **Publish + immutable versions** — publishing compiles the draft to a versioned run-model; in-flight runs pin their version; rollback = republish an old version | Must | Sim's rule #1; editing never breaks live automations |
| F7 | **Module Studio — conversational code modules** — describe a task in chat ("dedupe these CRM rows by email, keep newest"), receive a generated, AST-validated, typed Python module; test it against sample input; save to the org module library; use as a node in any workflow | Must | The differentiator the RFC scoped as "transform (code)" — promoted to a first-class library with a conversational front end (§5) |
| F8 | **Triggers: manual + webhook + schedule** — Run button / `POST /workflows/{id}/run`; per-workflow tokened webhook URL; cron schedule with a scheduler loop | Must | RFC §7; all converge on one entrypoint |
| F9 | **Run history** — list of runs per workflow with status, duration, trigger kind; drill into per-node inputs/outputs | Must | G6 |
| F10 | **Event triggers** — bind a workflow to platform events the way `webhook_routes` binds agents today | Must (shipped) | Fed by `/agent/webhook/{source}` and the ClickUp receiver via the ingestion event-hook registry; empty event_type matches all events from a source; full durability still rides BO‑20 |
| F11 | **Approval node** — pause the run, surface in the approvals inbox, resume on approve / cancel on reject | Must (shipped) | A run whose approval was given and whose resume failed is cancelled too, and it says that no step after the approval ran and that the steps before it did (task 6742, `test_workflows_dead_approval_r8.py`). A scan ends each run whose approval was refused, failed, was lost with its process or got no card, so a list never shows it as paused for long (task 6756). A read of one run ends the first two cases at once. The agent tool names what a paused run waits for. Rides the Action Broker verbatim: the pause files a `workflow.resume_run` proposal into `pending_actions` (the /approvals inbox). Resume replays completed nodes from stored outputs (no repeated side effects) — snapshot-based, no MAF checkpoint storage needed |
| F12 | **Describe → generate → refine** — prompt bar on an empty canvas emits a full graph JSON conforming to the node schema | Should | Superseded by F14, which delivers this conversationally inside the editor |
| F13 | **Workflows as tools** — published workflows callable by every agent through a `list_workflows`/`run_workflow`/`get_workflow_run` tool trio (`orchestrator/workflow_tools.py`, mirroring `app_tools.py`. The tools use the same in-process entrypoints as the Run button, so approval gates bind identically). In a chat, `run_workflow` asks the member for one yes first (task 6820, §16.5 item 9a). MCP exposure comes later | Must (shipped) | Three generic tools, not one per workflow — the catalog scales without bloating agent tool schemas. **Chat parity (checked in the code 2026-11-26):** F13 does not carry the editor acts. HTTP tools of AI Studio carry some of them. `studio_workflow_read` reads a workflow. It is in the pack `studio-more`, which follows `studio`. `studio_workflow_publish` (publish and rollback) and `studio_workflow_live` (enable and disable) are in the pack `studio-workflows`. That pack is dark, and only an owner `TOOL_PACKS` line turns it on. No chat tool arms or disarms one trigger, because `studio_workflow_trigger` is not built. `ai_studio.md` rows E13a, E13b and E13c own these acts (STB-6, task 2134) |
| F14 | **Workflow Copilot** — a chat panel in the editor (Palette \| Copilot tabs): the maker describes a change, the copilot emits the full updated graph; **modules the graph needs that don't exist are generated, AST-validated, and saved automatically** (provenance `auto_created`, `generated_by: workflow-copilot`); graph applies to the canvas with one-click undo, and is never saved server-side without the maker | Must (shipped) | One named-issue repair round against the same validators as publish; the copilot never invents capabilities — it only wires what the catalog serves |
| F15 | **Capability search** — keyword-ranked search over the live catalog (agents/tools/integrations/modules/node types); powers BOTH the palette's search box and the copilot's shortlist, and the palette rolls tools up under their integration with counts | Must (shipped) | **Deliberately keyword-only** (owner decision 2026-07-30): semantic ranking belongs to the platform, not this app — see **BO‑22** (platform semantic-search service, `FOUNDATION_BUILDOUT_CHECKLIST.md`); `search.py` keeps the API shape so BO‑22 swaps in as a ranking backend. The palette and the copilot see the same ranking either way |

---

## 3. Architecture

### 3.1 Placement (what exists vs what's new)

The RFC §3 mapping table is the source of truth; summary of the seams this build reuses rather than reinvents:

- **Agent invocation** — `call_agent` / orchestrator executor (`apps/services/orchestrator/`). The agent node is a thin adapter; agents remain code-authored.
- **Integration actions** — the integrations registry in `packages/acb_skills` (13 registered services today: zoho-crm, clickup, gmail, gmail-send, smtp, google-sheets, apollo, serpapi, apify, instantly, anymailfinder, google-maps, litellm) resolves credentials at run time; nodes never see secrets (D4). Write-class actions dispatch through the Action Broker's handler registry so disposition/approval semantics are the broker's, not the engine's.
- **Trigger plumbing** — gateway webhook receivers, ingestion normalizers, Redis activity feed; the workflows scheduler is the platform's first real cron loop (D6).
- **HITL** — approvals inbox + `workflow_run_pauses` snapshots; Action Broker disposition once BO‑1 wires the write path.
- **Streaming** — run events over the existing SSE relay pattern; runs appear in `/observability`.
- **New**: the `workflow*` tables, the graph→MAF compiler, the node handler set, the module library + generator, and the `/workflows` UI.

**Where the engine lives:** `gateway/routes/workflows/` — the same multi-file route-package shape as tasks/notes/apps (the four comparable apps all chose this), with the engine as a transport-free `engine/` subpackage inside it. Agent nodes call the orchestrator's batch executor (`orchestrator.executor.run_agent`, `source="workflow"`), honoring global constraint #9 (event-driven execution goes through MAF paths). The engine subpackage can move into the orchestrator process unchanged if run isolation later demands it (Q2).

### 3.2 The platform contract for workflow nodes

Mirroring App Workshop §4.0 — a workflow is Metorite-native **by construction**. For every need, there is exactly one way, and no second path:

| Workflow need | The Metorite way | Never |
|---|---|---|
| Call an LLM | An **agent node** (registered agent, gateway-routed `/v1` tiers) | Provider SDKs, embedded keys, raw HTTP to model APIs |
| Touch an external system | An **integration node** resolved through the Integration Registry at run time | Credentials in node config; raw `fetch` to authenticated APIs |
| Custom logic | A **module node** — AST-validated, import-free, time-boxed pure transform (§5) | Arbitrary subprocesses, network, filesystem, `import` |
| Long-running / retry / state | Engine-managed run state, MAF checkpointing | Nodes managing their own persistence |
| Outward write | Approval node upstream; Action Broker disposition (BO‑1) | Autonomous writes from any node |
| Secrets | Referenced by integration name, resolved server-side | Secret material in `workflow.graph`, ever |

Enforcement ladder (each rung independent): (1) the editor and Module Studio **refuse and redirect** — deviations are named and the platform equivalent is built instead; (2) **validation physics** — the module validator and graph validator reject forbidden constructs before anything persists; (3) **publish gate** — compile-time checks (unresolved refs, secret-shaped strings in config, write-class nodes without an approval ancestor) block publish; (4) **runtime gate** — handlers resolve capabilities server-side per call; an unknown agent/integration/module fails the node, is audited, and never falls back to raw access.

### 3.3a Trigger durability (what survives a restart, and what does not)

There is **no OS cron and no scheduler process**. A schedule is a `workflow_triggers` row (`config.cron`, `config.timezone`, `last_fired_at`); the *scanner* is one supervised asyncio loop in the gateway (30s). APScheduler's `CronTrigger` is used purely as an expression **parser** — importing a scheduler daemon would be the "second runtime" this design exists to avoid. Durability therefore comes from the row, not the loop: **the schedule is a database fact, the scanner is a stateless reader of it.**

| Situation | Behaviour |
|---|---|
| Gateway restarts while idle | Next scan re-reads triggers from the DB — nothing to recover |
| Gateway down across one or more ticks | `compute_due_fire` anchors on the most recent tick ≤ now → **one** catch-up fire, never a storm |
| A schedule that has never fired | **Armed, not fired**, on first sight (`_claim_baseline`): a cron says *when*, not *how far back*. This step is load-bearing, not defensive — the maths only looks forward, so without a baseline a new schedule produced no tick, never got a `last_fired_at`, and therefore never ran at all |
| Down > 366 days / absurdly stale | Re-armed from now; no attempt to replay a year |
| Several gateway workers or replicas | CAS on `last_fired_at` — exactly one worker wins each tick, clock skew included |
| The workflow is saved | `last_fired_at` is carried across the trigger rewrite for **unchanged** schedules; editing the cron or timezone deliberately re-arms |
| Tick due but the workflow is at its concurrency cap | Claimed ticks always leave a trace: a `cancelled` run row with the reason (`record_skipped_run`), never silence |
| Tick due but the published version is missing | Same — a `cancelled` run row saying to republish |
| Run in flight | Killed; the startup sweep marks it `failed` ("interrupted by a platform restart") |
| Run in an inline wait (≤60s) | Same as any in-flight run — failed and visible. This is the honest cost of the 60s inline cut-off |
| Run in a long wait (>60s) | **Survives** — durable pause with `resume_at`; the scanner resumes it |
| Run paused at an approval | **Survives** — the snapshot carries everything resume needs |
| Bad cron or unknown timezone | Rejected at save with a 422, never discovered at fire time |

Timezones are IANA wall clocks (`Asia/Kolkata`), not offsets, so a 9am schedule stays 9am across daylight-saving changes.

### 3.3b The inbound webhook URL

An external caller must be given the **gateway's own** origin (`public_api_base_url` + `/workflows/hooks/{token}`), which is what the editor now shows — the gateway names the URL rather than the browser assembling one from its own origin. The control-plane `/api` proxy parses and re-serialises JSON, which changes the bytes and makes any HMAC the sender computed unverifiable, and it drops non-JSON bodies entirely. `/api/workflows/hooks/[token]` exists as a raw-passthrough safety net for a URL someone copied off the control plane: it forwards the body byte-for-byte with the caller's own headers and attaches **no** platform credentials — the token in the path is the whole credential.

**The signature, in two formats** (task 7556, `gateway/signed_webhook.py`). A trigger with a `secret` needs `X-CC-Signature`, an HMAC-SHA256 in hex.

1. **With a time.** The sender puts the time in `X-CC-Timestamp`, in seconds since 1970. It signs `<time>.<raw body>`. The time may be 5 minutes from ours, and each signature works once. A second copy gets 409. With no Redis, the door answers 503 and starts nothing. The signature is used up also when the run does not start, such as after a 429. A sender that tries again signs the event again with a new time, and keeps its `Idempotency-Key`. Then a lost answer gives no second run.
2. **With no time.** The signature covers the raw body only. Each sender from before uses this format, and it works as before. Its request has no `X-CC-Timestamp`. Somebody who captures such a request can send it again.

The trigger setting `needs_time` refuses the second format with 401. It is off until the maker sets it in the trigger panel, and it counts only with a `secret`. In the second format, the door also refuses a body that starts with a time and a point (10 digits or more). Without that rule, a captured request of the first format passes as one of the second. Fence: `tests/unit/test_workflow_hook_time.py`.

The control-plane proxy forwards the signature, the time and the two delivery ids.

### 3.3 Trigger model

RFC §7 verbatim, plus one product rule: **all trigger kinds converge on one entrypoint** (`start_run`) that seeds `variables.trigger` with a typed payload and creates a `workflow_runs` row. Kinds: `manual`, `api`, `webhook` (per-workflow secret token URL), `schedule` (cron expression parsed by APScheduler's `CronTrigger` inside the gateway's supervised asyncio scan loop — **not croniter**, which is not a dependency of this repo; see §3.3a and D6), `event` (bindings against normalized ingestion events — the successor to `agent_registry.json.webhook_routes`). Durable queueing/backoff for high-volume event triggers is BO‑20's scope; v1 executes runs as supervised asyncio tasks in-process and says so honestly in run status.

### 3.4 Code modules — scope and the sandbox line

The v1 module runtime is **restricted-execution, not a sandbox**: AST-allowlisted (no imports, no attribute escapes, no dunder access), builtins-allowlisted, wall-clock-bounded, output-size-bounded, executed in-process. That is safe for its intended class — pure data transforms authored via the platform's own generator with human review — and is *documented as insufficient* for untrusted third-party code. Full process isolation is **BO‑7** (same gate as App Workshop T3); when it lands, module execution moves into it without API changes. Until then, module creation/editing is grantable separately from workflow authoring (`workflows.modules` vs `workflows`), and every saved module records its provenance (conversation, generator model, reviewer).

---

## 4. Data model

Migration `infra/postgres/132_workflows.sql` (next free number after `131_integration_memory_permissions.sql`). **Table names are plural** — corrected 2026-08-03 against `132_workflows.sql:27/45/56/70/94/107`, which is the authority; every singular form previously written here (`workflow`, `workflow_version`, `workflow_trigger`, `workflow_run`, `workflow_run_pause`, `workflow_module`) was wrong and would send a reader to a table that does not exist. The real set is `workflows`, `workflow_versions`, `workflow_triggers`, `workflow_runs` (whose per-node history is the `node_results` JSONB **column**, `:81` — not a table), `workflow_run_pauses` — plus one addition:

```
workflow_modules                 -- the org module library (Module Studio)
  id (uuid, pk)
  name (unique per org), description
  language          text         -- 'python' (only value in v1)
  code              text         -- the module source (validated)
  input_schema      jsonb        -- JSON-Schema-ish typed inputs
  output_schema     jsonb        -- declared outputs → {{…}} autocomplete
  provenance        jsonb        -- prompt, model, generated_at, reviewed_by
  status            enum(draft, ready, disabled)
  created_by / created_at / updated_at
```

`workflows.graph` is React-Flow-native JSON persisted verbatim (edit-model); `workflow_versions.serialized` is the compiled flat DAG (run-model). Node schema and edge `sourceHandle` branching per RFC §4.

Migration `134_workflows_automation_health.sql` adds three columns to `workflows` for the R2 mitigation: `disabled_reason` / `disabled_at` (why it is off — written identically by a human hitting Disable and by the auto-disable policy) and `health_since` (the instant the failure streak is counted from; publish, rollback, and enable all stamp it). The streak itself is deliberately **not** a counter column — it is derived from `workflow_runs` on demand, so it can never drift from the history a human reads, and one success breaks it with no bookkeeping.

---

## 5. Module Studio (conversational programmatic modules)

The user-facing loop:

1. **Describe** — a chat panel ("What should this module do?"): *"Take a list of CRM contact rows, drop rows without an email, dedupe by email keeping the most recently modified, and return the cleaned list plus a count of dropped rows."*
2. **Generate** — the gateway calls the LLM (existing `/v1` tier routing) with a constrained system prompt: emit a single `def run(inputs: dict) -> dict` body plus `input_schema`/`output_schema` JSON. No imports, no I/O — the prompt states the validator's rules so the model writes inside them.
3. **Validate** — the AST validator (rung 2) rejects forbidden constructs mechanically; failures loop back to the model once with the violation named, then to the user.
4. **Test** — the maker pastes/select sample input (e.g. the output of an upstream node from a previous run) and sees the module's output live.
5. **Refine** — follow-up messages patch the module ("also lowercase the emails") — same generate/validate/test loop.
6. **Save** — named, described, schema-typed, provenance-stamped → appears in the node palette under **Modules** for every workflow.

Modules are the "programmatic modules generated via a conversational interface" requirement: ready-to-use, typed, reusable units that slot between CRM reads and writes (or anywhere) — with the platform contract, not in spite of it.

---

## 6. API surface (gateway `routes/workflows/`)

- `GET/POST /workflows` · `GET/PUT/DELETE /workflows/{id}` — CRUD on the edit-model; `POST /workflows/{id}/duplicate` — copy into a fresh draft (graph/variables/triggers travel; the webhook hook token is regenerated — it is a credential, never cloned)
- `POST /workflows/{id}/publish` — compile + snapshot version; `GET /workflows/{id}/versions`; `POST /workflows/{id}/versions/{v}/rollback` — republish version *v* as a NEW version (F6: rollback never mutates history, and never gates on the current catalog — drift is returned as non-blocking `warnings`; the draft edit-model is untouched)
- `POST /workflows/{id}/run` — manual/API trigger (body = trigger payload); `POST /workflows/hooks/{hook_token}` — inbound webhook trigger (unauthenticated route, secret-token-addressed, per-workflow)
- `GET /workflows/{id}/runs` · `GET /workflows/runs/{run_id}` — history + per-node detail; `GET /workflows/runs/{run_id}/stream` — SSE live events
- `GET /workflows/catalog` — the node palette: agents (live registry), integration actions, modules, logic/trigger/output node types
- `GET/POST /workflows/modules` · `GET/PUT/DELETE /workflows/modules/{id}` · `POST /workflows/modules/generate` (conversational generate/refine) · `POST /workflows/modules/{id}/test`
- `GET /workflows/catalog/search?q=&kinds=` — keyword-ranked search over the live capability catalog (palette + copilot shortlist; semantic backend arrives with BO‑22)
- `POST /workflows/{id}/copilot` — chat-to-build: returns `{reply, graph, created_modules, issues, problems}`; generated modules persist, the graph is client-applied
- Triggers ride the workflow document. `PUT /workflows/{id}` writes `workflow_triggers` directly (`crud.py`). The scans and the hook door read `t.enabled AND w.status = 'published'` (`scheduler.py`, `triggers.py`, `hooks.py`). They run only for an org on `WORKFLOW_UNATTENDED_ORGS`. **Owner decision of 2026-11-13, D-number pending:** arming a trigger needs `workflows:publish`. STB-6c (`ai_studio.md` E13c) built two doors that obey it.
  - `POST /workflows/{id}/triggers/{kind}/state` arms or disarms ONE schedule, webhook or event trigger. The body is `{enabled, trigger_id}`. A caller names `trigger_id` only when the workflow holds two or more triggers of the kind. A `manual` or `api` trigger gets 422. The E3 author rule holds for a Studio record trigger. A draft or a disabled workflow takes the flag, and the answer says `live: false`. `live` is true only for a published workflow in a listed org. A schedule that turns on starts from a new baseline, so no catch-up tick fires.
  - **The Save gate.** Without `workflows:publish`, a Save that arms a trigger gets 403 and writes nothing. (1) The rule covers each workflow with a version, published or disabled, because an enable writes only the status. Only a draft that was never published is free of it, and its first publish needs the right. (2) The Save arms each schedule, webhook or event trigger that is on in the Save and was not on before it. So an add, a turn-on and a config change of a trigger that is on each arm. (3) Each copy counts. A Save that arms nothing needs no right.
  - Open: a Save does not check `updated_at`. So an old editor tab can undo an arm or a disarm of the route. Open: a delete takes its locks in the other order, so it can deadlock with the route or a Save.

- `POST /workflows/{id}/disable` · `POST /workflows/{id}/enable` — take a workflow off its triggers / put it back on the version it already has (R2). Enable is not publish: when the auto-disable policy trips on a transient outage the graph is fine, and minting a version would be noise. 409 if the workflow was never published; idempotent when it is already live

All under `require_authenticated` + the `workflows` feature check. The hook route is the one deliberate exemption (token *is* the credential), rate-limited and audited. **Publish, rollback, disable, and enable additionally require the `workflows:publish` capability** (Q3, migration 133).

**The writes also need `feature:studio` (STU-J1-3, `ai_studio.md` §14 J1-3).** A create, a duplicate, an edit, a delete, a Copilot turn and a test run of the draft need `feature:studio` on top of the `workflows` feature. The reads, a run of the published version, the module routes and the four live routes add no Studio right. The gate is dark behind `WORKFLOW_STUDIO_GATE_ORGS`. Until the flag lists an org, everything in the list except the four live routes stays open there to any member holding the feature.

---

## 7. Foundation dependencies

Deferred to `FOUNDATION_BUILDOUT_CHECKLIST.md` per planning rules — not re-described here: **BO‑20** (durable event-bus consumer/job queue — event triggers at volume, retries, dead-letter), **BO‑1** (Action Broker write path — until then write-class nodes are approval-gated or draft-only), **BO‑7** (real sandbox — module runtime graduates into it), **BO‑14** (permission/risk enforcement — node risk annotations), **BO‑6** (migration framework), **BO‑5** (tracing/cost — per-node cost attribution beyond the activity feed), **BO‑22** (platform semantic-search service — the catalog search's future ranking backend; this app deliberately ships keyword-only until it lands).

## 8. Implementation phases

Aligned to RFC §9, resequenced so each slice ships value:

- **Slice 1 (this build):** migration 132 · gateway `routes/workflows/` + `workflows/` engine package (compiler → MAF `WorkflowBuilder`, handlers: trigger/agent/tool/condition/transform-module/set-variable/http/output) · module validator + restricted runner + conversational generator · manual + webhook + schedule triggers (APScheduler `CronTrigger` as an expression parser inside one supervised asyncio scan loop — **not croniter**; `scheduler.py:57-61`, dependency at `apps/services/gateway/pyproject.toml:37`) · `/workflows` UI: gallery, editor (palette/canvas/inspector/console), Module Studio, run history · catalog endpoint · feature slug + nav.
- **Slice 2 (shipped):** event triggers via `/agent/webhook/{source}` + the ClickUp receiver's event-hook sink; approval node via `workflow_run_pauses` snapshots + the Action Broker approvals inbox, with cached-replay resume. Also landed: the publish-gate write-class check (`write_without_approval`) and F13 workflow-as-tool. Remaining: streaming from the raw MAF event stream (engine-level per-node events stream today).
- **Slice 3:** three items — **8.3a templates**, **8.3b fan-in/join**, **8.3c loops**. Fully specified with per-item acceptance, gate labels and verification in **§8.3**; the old one-line version was 16 words and asked for one thing that already shipped. (Workflow-as-tool for the orchestrator shipped early — F13, Slice 2.)
- **Slice 4:** blocked. Named dependencies and the reason in **§8.4** — it is *not* "post-BO‑20" in the vague sense.

**Not a slice: §13 (Paca engine uplift, U1–U8).** Deliberately kept out of the slice sequence — the items are independent of one another and of the slices, and folding them into Slice 3 would repeat the mistake §8.3's truth pass corrected (a one-line slice hiding several unrelated problems). One of them, **U1**, is the near-term one: it is WS-27f's first half and the only item another workstream is waiting on. **U5 is blocked on 8.3b** and must not be started before it.

### 8.3 Slice 3 — specified (truth pass, verified against code 2026-08-03)

**What was struck.** *"Describe→generate→refine full-graph authoring"* is **DONE — delivered by F14 in commit `39b1e17a`** ("feat(workflows): Workflow Copilot + semantic capability search"). `POST /workflows/{id}/copilot` (`copilot.py:1-12`) emits the **FULL updated graph** — the system prompt says so literally at `copilot.py:51` (`"graph": {...} // FULL updated graph, or null if no change`) — with a named-issue repair round against the same validators publish uses, and auto-creates the modules the graph needs. §2 already records this twice (F12 *"Superseded by F14"*, F14 *"Must (shipped)"*). Dispatching it would have sent an implementer to rebuild a live endpoint. **Do not re-open it.**

**What "loops/parallel fan-out" actually meant.** **Fan-out already ships** — `engine/graph.py:17`: *"Fan-out from a node is allowed (parallel branches)"*, and `runner.py:7` records that MAF's superstep scheduler does the routing, fan-out and completion detection. The unbuilt halves are the two things the validator still rejects: **fan-in** (`graph.py:303-311`, `"a node may have only one incoming edge (v1)"`) and **cycles** (`graph.py:326-329`, comment *"loops arrive in a later slice"*). They are split into 8.3b and 8.3c because they are different problems with different risks.

**The acceptance standard for all three items — the F14 lesson, stated once.** F14's acceptance is **mechanical, not vibes**: the emitted graph must pass `validate_graph`, and generated module code must pass `validate_module_code` (`copilot.py:30-31` imports exactly those two). The LLM's output is judged by a deterministic validator, never by an eyeball. Every done-when below is written to the same standard — an assertion a test can make, on a validator or a status code, not a screenshot. **Corollary, and the specific failure mode to design against:** 8.3b and 8.3c both *relax a rejection that is currently pinned by a passing test*. A ticket that adds a join executor or a loop bound but leaves `test_fan_in_rejected_v1` / `test_cycle_rejected` asserting rejection closes **green while delivering nothing**. Each done-when therefore names the test that must **invert**.

**Verification (all three items, and never `tests/unit/` as a directory — the full directory hangs on Windows):**

```
uv run pytest tests/unit/test_workflows_engine.py tests/unit/test_workflows_slice2.py \
  tests/unit/test_workflows_trigger_reliability.py \
  evals/trajectories/test_workflow_engine_trajectory.py -q
```

Baseline on this branch, run 2026-08-03: **`4 failed, 69 passed, 2 warnings in 17.70s`** on Windows. ⚠️ **All four failures are the same known Windows-only defect and are green in CI** — `engine/modules.py:296` passes `preexec_fn=_limit_resources` to the module subprocess, and CPython raises `ValueError: preexec_fn is not supported on Windows platforms`, so every test whose graph contains a **module node** fails locally: `test_workflows_engine.py::test_module_node_runs_generated_code` plus, in the golden eval, `test_high_priority_run_pauses_at_the_gate`, `test_resume_replays_without_repeating_side_effects` and `test_tool_failure_surfaces_the_node_and_skips_downstream`. CI runs `tests/unit/` on `ubuntu-latest` (`pr-check.yml:84,101`) and `evals/trajectories/` on `ubuntu-latest` (`skill-eval.yml:29,47`, triggered by the `apps/services/gateway/gateway/routes/workflows/**` path filter), where `preexec_fn` is supported. **Do not report these four as a regression, and do not "fix" them by removing the rlimits.** On Windows the honest local signal is **69 passed / 4 known-Windows-fail** (73 in CI); a fifth failure is yours.

#### 8.3a — Template gallery ✅ **AGENT-SAFE**

**State: nothing exists.** No `workflow_template` table in migrations `132`/`133`/`134`, and zero `template` matches under `workbench/control_plane/src/app/workflows/`. This is a greenfield item, unlike the rest of Slice 3.

**DECISION (agent-proposed, owner may overrule) — templates are repo JSON fixtures, not a DB table.** A template ships as a versioned file in the gateway route package (proposed home: `apps/services/gateway/gateway/routes/workflows/templates/<slug>.json` + a `templates.py` loader beside `catalog.py`, which is the module that already answers "what can the palette offer"). Rationale, resting directly on the 2026-08-03 owner decision in §1.4: templates are **product content that ships with the code**, not user data. Fixtures are reviewed in the PR that adds them, cannot drift between dev and prod, need no migration, no seeding path and no admin CRUD screen. A table would need all four — plus a migration whose number must be found by listing `infra/postgres/` at build time, never written in advance — to buy one capability nobody has asked for: **in-app "save as template" authoring**, which is also the direction §1.4 rules out as marketplace tooling. *Accepted cost, stated plainly:* adding a template is an engineer's PR, not a maker's button. If the owner wants maker-authored templates, this decision inverts and the table comes back — but then the ticket is a different, larger ticket and should be re-scoped, not stretched.

**DECISION (agent-proposed, owner may overrule) — instantiation is a body field on `POST /workflows`, not a new route.** `WorkflowCreate` (`crud.py:35-37`) today carries only `name` + `description`; the field is `template: str | None = None`. The seam already exists: `duplicate_workflow` (`crud.py:141-202`) is *exactly* "insert a new draft carrying a graph + variables + triggers, regenerating the hook token because it is a credential" — instantiating a template is duplicating from a fixture instead of from a row. A third near-identical INSERT under a new route would be a parallel seam for no gain. Same rule applies: **the hook token is regenerated, never carried in a fixture** — a template file must not contain one, and the loader should refuse a fixture that does.

**Done when:**
1. `POST /workflows` with `{"name": "...", "template": "lead-intake"}` returns **201** with a graph that `validate_graph` accepts with **zero issues**, and `POST /workflows/{id}/publish` on that new workflow **succeeds**.
2. An unknown `template` slug returns **422** naming the slug (not a 500, not a silent empty draft).
3. `POST /workflows` **without** `template` behaves byte-identically to today (the field is additive and optional) — pinned, because `create_workflow` currently has **no covering test at all**.
4. Every shipped fixture passes `validate_graph` in a parametrized test that walks the templates directory — so a broken template is caught at CI time, not at maker time. A fixture containing a `hook_token` fails the same test.
5. All of the above pinned in a new **`tests/unit/test_workflows_templates.py`**.

**Template *content* is an owner input, not an implementer's guess.** Which Fracktal processes deserve a starter graph is a business question; the engineer can ship the mechanism against one throwaway fixture and the real set lands after. ⚠️ **A report/weekly-digest template is NOT this row's artifact** — `work_plan.md` §4 assigns digest workflows to **WS-15** (where they double as this spec's G1 launch metric). Building one here duplicates WS-15's deliverable under a second owner; leave it to WS-15 and consume it.

#### 8.3b — Fan-in / join ✅ **AGENT-SAFE**

**Prescribe the state-bus semantics before an agent touches the compiler.** The engine's shared state bus keys **one slot per node**: `state[node_id] = output` (`runner.py:135` on replay, `:179` on live execution), and `node_results[node_id]` is likewise a single slot that becomes the run's persisted per-node history (`workflow_runs.node_results`, `132_workflows.sql:81`). The message routed along edges, `_Token` (`runner.py:55-59`), carries **only** `branch: str | None` — data never travels on the edge, only the permission to proceed. And the compiler adds one MAF edge per connection (`_build_maf_workflow`, `runner.py:236-246`). Consequence, and the reason this is not a one-line validator change: **wire two edges into one node today and MAF delivers two messages, so the executor body runs twice** — the second pass overwrites both `state[node_id]` and `node_results[node_id]`, and the run history silently shows only the last pass. A join therefore needs a *defined merge shape*, not a relaxed check.

The merge shape must be recorded in the spec (here) before implementation, and must answer all three of:
- **Where merged inputs live.** Proposed: the join node's own slot holds a dict keyed by **incoming source node id** — `state[join_id] = {src_a: out_a, src_b: out_b}` — so existing `{{join.src_a.field}}` reference resolution keeps working unchanged and nothing about `templating.py` has to learn a new shape. (Ordered-list-by-edge is the rejected alternative: edge order is not stable in the edit-model, so refs would silently re-bind when a maker re-draws an edge.)
- **Quorum.** *Which* branches must arrive. "All incoming edges" is **wrong on its face** — a condition sends down exactly one of `true`/`false` (`_branch_condition`, `runner.py:241-244`), so a join downstream of a condition would wait forever on an edge that is structurally dead for that run. The rule must be expressed in terms of branches that can still arrive, and the deadlock case must be a **named run failure with the waiting node id**, never a hang to `RUN_TIMEOUT_SECS`.
- **Interaction with pause/replay.** `_mark_unrun` currently marks never-run nodes `pending` while paused and `skipped` on a finished run (`runner.py:200-202`). A half-arrived join is neither; the resume path (`precomputed`, `runner.py:133-139`) must be able to rebuild a partial merge from the pause snapshot, or approval-under-a-join must be explicitly refused at publish.

**Done when:**
1. **`test_fan_in_rejected_v1` (`tests/unit/test_workflows_engine.py:155`) inverts** — the graph it feeds now validates, and the `fan_in` `GraphIssue` (`graph.py:303-311`) is either deleted or narrowed to the shapes still refused. *An un-inverted pinned test is how this ticket closes green while doing nothing.*
2. A two-branch fan-out→join graph executes and `state[join_id]` contains **both** branch outputs under their source node ids; `node_results` records the join **once**, not twice.
3. A join whose second branch is unreachable (condition false) resolves per the quorum rule and does **not** hang — asserted against a bounded `run_timeout`, so a regression fails fast rather than sleeping 15 minutes.
4. A join that can never satisfy quorum fails the **publish gate** with a named issue, not at run time.
5. The golden eval (`evals/trajectories/test_workflow_engine_trajectory.py`) gains a fan-out→join trajectory; the six existing trajectories stay green unchanged.

#### 8.3c — Loops ✅ **AGENT-SAFE** · **APPROVED BY THE OWNER 2026-08-03**

**Owner decision, recorded against §11 R1.** §11's standing risk R1 warns against *"scope creep toward n8n"*. **The owner has explicitly decided that loops are worth the engine complexity** — real automations iterate ("for each row in this sheet…", "retry until the CRM accepts it"), and an automation platform that cannot iterate pushes makers back to the toil quadrant §1.2 exists to close. **R1 is not a blocker on this item and must not be cited as one.** R1 keeps its original and unchanged meaning: *a node exists only if the Integration Registry has the integration* — it governs the **node catalog**, not the **control-flow vocabulary**. This is a deliberate call, dated, not drift.

**The cost the owner accepted, stated honestly.** Today the engine's simplicity *is* its correctness argument: a DAG with one slot per node terminates by construction, and MAF's completion detection needs no help. Loops give that up. The run model acquires iteration state, run history acquires cardinality, `RUN_TIMEOUT_SECS` stops being the only bound that matters, and the graph validator loses "no cycles" as a cheap universal safety net — every later engine change must now reason about non-terminating graphs. That is real, permanent complexity in the one subsystem that is CI-locked by a golden eval, and it was accepted with open eyes.

**What must be designed, not discovered:**
- **Iteration state.** `state[node_id]` is a single slot overwritten on every pass (`runner.py:179`), and so is `node_results[node_id]` — which *is* the run history a human reads (`132_workflows.sql:81`). Unmodified, a 50-pass loop persists one pass and silently discards 49. The model must say what a node's slot means inside a loop (current pass? accumulated list?), what `{{node.field}}` resolves to for a node inside vs outside the loop body, and what run history records per pass. This is the load-bearing decision of the item.
- **A max-iteration bound.** Mandatory, a **literal in code**, enforced by the engine (not only by the wall clock), and exceeded ⇒ a **named run failure**, not a timeout. Whether it is also per-workflow configurable is secondary; the unconditional ceiling is not.
- **`foreach`-over-a-list vs true cyclic edges — DECISION required, and the two docs currently disagree.** The parent RFC §6 promises MAF handles cycles; `graph.py:326-329` forbids them outright. Both cannot stand. A `foreach` **body-scoped node** (bounded by the list, no cycle in the graph, `validate_graph`'s cycle check survives untouched, the golden eval's termination argument survives) is the smaller change and covers the "for each row" case that motivates the feature; true cyclic edges additionally cover "retry until", at the cost of the validator's cycle rejection and of every termination guarantee resting on the iteration bound alone. **Whichever is chosen, record it here with its rejected alternative before writing code** — and reconcile the RFC §6 sentence in the same change, because leaving it is how the next auditor finds a fourteenth contradiction.

**Done when:**
1. **`test_cycle_rejected` (`tests/unit/test_workflows_engine.py:148`) inverts** for the shape the chosen design admits, and stays red for the shapes still refused. *Same trap as 8.3b: leave it asserting rejection and the ticket closes green having built nothing.*
2. A loop over an N-element list executes the body **exactly N times**, and the run's `node_results` accounts for **all N passes** (not one) in whatever shape the iteration-state model prescribes.
3. Exceeding the max-iteration bound produces a **named** failure (the message identifies the loop node and the bound) — asserted, not inferred from a timeout.
4. Publish refuses an unbounded / non-terminating loop shape with a named `GraphIssue`, so the failure lands at design time.
5. **The golden eval gains a bounded-loop trajectory** — the eval is the engine's semantic lock (`skill-eval.yml`'s path filter fires it on every `routes/workflows/**` edit, blocking, on `ubuntu-latest`), and after this item it is the *only* CI artifact asserting that a workflow with a cycle still terminates. Without that trajectory the termination guarantee is untested; the six existing trajectories must stay green unchanged, proving loops cost nothing on the loop-free path.

### 8.4 Slice 4 — durable queued runs; sandboxed module execution; MCP exposure; retention policies. **BLOCKED — do not absorb any of it into Slice 3.**

Gate labels: the build work is ✅ **AGENT-SAFE**, but Slice 4 cannot be *activated* by an agent — 🔴 **OWNER-GATE** on the `INGESTION_CONSUMER=1` flip (registered in `work_plan.md` §6) that the durable path rides.

The old anchor read "post-BO‑20/BO‑7", which is too vague to sequence against. Precisely, Slice 4 needs:

- **BO‑20b slice 2 → BO‑20c → (BO‑20d, BO‑20e)** — retry via PEL reclaim + an honest `XACK` + DLQ hand-off, a drainable/visible DLQ, per-source rate limiting, bounded concurrency. BO‑20a (the drain loop) and BO‑20f (Gmail/Zoho receiver parity) are built; **BO‑20b slice 1 (the `emit_event` strict mode) is built**; slice 2 and c–e are open. Until BO‑20b lands, **a failed dispatch is `XACK`ed and lost** — BO‑20a's deliberate interim. "Durable queued runs" on that substrate would be a lie in the status field.
- **The consumer is inert everywhere.** `INGESTION_CONSUMER` is unset in every environment, so the drain loop never starts and the receivers still emit inline. Flipping it is an owner gate and is not merely "start a loop": the same flag cuts all three provider receivers over to enqueue-only, so **Redis down = provider events dropped**.
- **BO‑7** — still ☐ (`FOUNDATION_BUILDOUT_CHECKLIST.md:110`). Sandboxed module execution graduates into it; §3.4's restricted-execution runtime is documented as insufficient for untrusted code until then.

Anything in Slice 4 that looks reachable today is reachable only because its dependency is being skipped.

## 9. Key design decisions

- **D1 — Workflows are data, not code.** DB-persisted config orchestrating code-authored agents. This is the ADR-028 reconciliation with the no-in-app-editor philosophy.
- **D2 — Compile to MAF Workflows; never hand-roll a scheduler.** One executor per node *type*; conditional edges for branching; the engine is a compile target (RFC §6/§8.1, validated by spike: conditional-edge routing + shared-state bridge run green on the pinned `agent_framework`).
- **D3 — Edit-model ≠ run-model.** React Flow JSON verbatim for editing; compiled serialized DAG per published version; runs pin versions.
- **D4 — Nodes never hold secrets.** Integration resolution happens server-side at execution; graph JSON is safe to export/share by construction.
- **D5 — Modules are pure transforms.** Import-free, I/O-free, time-boxed; everything bigger is a skill repo. The generator enforces this at authoring time, the validator at save time, the runner at run time.
- **D6 — APScheduler's `CronTrigger` as a parser inside a supervised asyncio loop** (the canonical gateway scheduler shape — no APScheduler *process*). Already in the dependency tree via ingestion; due ticks are CAS-claimed on `last_fired_at` so multiple workers can't double-fire, and downtime collapses to one catch-up fire. Revisit under BO‑20 — **still correct and still unspent as of 2026-08-03**: `scheduler.py:57-61` imports `apscheduler.triggers.cron.CronTrigger` inside `compute_due_fire()` purely as an expression parser, and the one supervised `_scheduler_loop()` (`:270-284`) drives it via `_scan_once()`. The dependency is declared for exactly that and says so: `apps/services/gateway/pyproject.toml:35-37`.
  **The house style now has two independent subsystems.** BO‑20a's ingestion drain (`apps/services/ingestion/ingestion/consumer.py`) shipped the identical shape — a supervised asyncio loop in the gateway lifespan rather than a scheduler/worker *process* — which strengthens D6 rather than dating it. **D6 needs no edit.**
  ⚠️ **ID collision, flagged not resolved:** `work_plan.md` §3 also defines a **D6** — *"The Workflows app won"* (which names this spec as the winner over `multi_agent_orchestration.md` Phases 2–3). Two different live D6s are reachable from this row, so "D6" is ambiguous in any cross-doc sentence. Same class of defect `work_plan.md` §2 **R2** forbids for phase IDs (no ID reuse across docs), applied to decision IDs. Renaming either is a cross-doc edit that touches `work_plan.md` and is **not** in this spec's gift; until an owner picks, always qualify — *"D6 (`workflows_app.md` §9)"* vs *"D6 (`work_plan.md` §3)"*.
- **D7 — The catalog is served, not hard-coded.** The palette's agents/integrations/modules come from the same registries the runtime uses, so the builder can never offer a capability the platform doesn't actually have (G3).

## 10. Policy reconciliation

- **ADR-028** (new, `system_architecture.md`): visual workflow composition as DB-persisted configuration compiled to MAF Workflows — amends **ADR-014** (whose VS-Code-only rule now applies to *code* artifacts: agents, skills, app code) and supersedes the "no visual workflow canvas / no n8n-style second runtime" non-goal as written in `project_plan.md` §2 and **C-09**, which are updated to say what they always meant: **no second runtime engine, no in-app *code* authoring** — both preserved by this design.
- Root `AGENTS.md` constraint #1 and `project-docs/AGENTS.md` non-negotiable #1 gain the same carve-out sentence; #6 ("MAF is the sole runtime — no n8n") is *strengthened* by this feature, not weakened: the graph runs *on MAF*.
- **The stop check (STU-J3c-1, task 4845).** `ai_studio.md` §10 says that the engine does not change. J3c-1 is the one exception. The runner asks the injected `NodeServices.is_stopped()` before each node that it does not replay. The seam reads `workflows.status` and writes nothing. A disabled workflow starts no new node, and the run ends `cancelled` with `workflow_stopped`. `resume_run` also refuses a paused run of a disabled workflow. The engine stays transport-free, MAF still runs the graph, and ADR-028 holds. `WORKFLOW_STOP_ORGS` gates both, empty at ship. Detail: `ai_studio_rows/J3c.md`.

## 11. Risks & open questions

- **Q1** — MAF Workflows API stability at the pinned version: spike passed (build/run/conditional edges/fan-out), but checkpoint-storage backends for pause/resume (F11) need their own spike before Slice 2.
- **Q2** — Engine placement: gateway package now; move into orchestrator process if agent-node fan-out or isolation demands it. Transport-free module boundary keeps the move cheap.
- **Q3 — RESOLVED (implemented), and narrowed by STU-J1-3.** Where `WORKFLOW_STUDIO_GATE_ORGS` lists the org, a draft, an edit, a duplicate, a delete, a Copilot turn and a Test-run also need `feature:studio`. Validate is a read and needs only the `workflows` feature. A run of the published version is use and needs only the `workflows` feature too (`ai_studio.md` §14 J1-3). The rest of this item is the rule before J1-3, and it holds where the flag does not list the org. Any `workflows`-granted member may draft, validate, Test-run, and duplicate. **Publish, rollback, and disable require `workflows:publish`** (an `acb_auth` capability. Migration 133 seeds it to owner/admin/manager — `member`/`guest` drop to draft-and-test, and an admin can hand it back per-user with an override). The line is drawn at *arming*: a draft fires no triggers and its writes are still broker-held, while publishing starts webhooks/cron/events running it unattended. `/auth/me` now returns resolved `capabilities` so the editor greys out Publish with an explanation instead of surfacing a bare 403. Still worth validating against real usage: whether `manager` is the right default tier.
- **Q4** — Event-trigger volume before BO‑20: in-process runs are honest-but-lossy on restart; cap per-workflow concurrency and surface "missed while down" in run history, or hold F10 GA until BO‑20?
- **Q5** — Module review policy: is generator + validator + test-before-save enough, or should `ready` status require a second human (approver) before a module is usable in published workflows? **Sharpened by F14:** copilot-created modules save as `ready` immediately (provenance `auto_created: true` makes them auditable and filterable); if review-before-ready is adopted, the copilot path should queue them as `draft` and say so in its reply.
- **R1** — *Scope creep toward n8n*: the catalog makes it tempting to add generic SaaS nodes. Rule: a node exists only if the Integration Registry has the integration — the registry is the roadmap. **Scope clarified by owner decision 2026-08-03 (§8.3c): R1 governs the node *catalog*, not the control-flow *vocabulary*.** Loops are approved and R1 is not a blocker on them; the engine-complexity cost was stated and accepted in §8.3c. R1 continues to bind unchanged everywhere else — a generic-SaaS node with no registry entry is still refused.
- **R2 — MITIGATED (implemented).** *Silent automation drift*: published workflows keep running while the business changes. All three mitigations are in: run-history visibility (F9 + the gallery's last-run dot), per-workflow `owner_email`, and a **disabled-on-repeated-failure policy** — `AUTO_DISABLE_AFTER` (5) consecutive failed runs from *unattended* triggers (`schedule`/`webhook`/`event`) flips the workflow to `disabled` with the reason recorded. Three narrowings keep it from firing on a working system: manual/api runs never count (a maker debugging must not take production down, and one agent passing bad arguments must not take it from everyone else); the streak is consecutive, derived from run history, so any success breaks it; and only runs after `health_since` count, which is why re-enabling sticks instead of re-disabling on the next failure. Notification is in-product — persisted reason on the card and an editor banner, a `workflows.auto_disabled` warning log, and a `disabled` event on the activity feed (/observability). Outward notification (email the owner) is an outward write and belongs on the Action Broker path, not in the run's `finally` block. **Open:** whether 5 is the right threshold under real webhook volume, and whether a high-volume workflow should get a per-workflow opt-out — dropping events is not obviously better than failing them, and today the policy chooses to stop.

## 12. Success criteria (v1)

1. A maker builds, tests, and publishes the reference workflow — *webhook lead → triage agent classifies → module cleans/normalizes → Zoho contact draft staged for approval → notification* — entirely in the UI, in under 30 minutes, with zero engineering support.
2. The same workflow fires correctly from all three v1 trigger kinds (manual, webhook, schedule) and its runs show per-node inputs/outputs in history.
3. A module generated in Module Studio from a plain-English description passes validation, runs against sample data, and is reused in a second workflow unchanged.
4. Every agent in the live registry and every integration action in the registry appears in the catalog with typed config — nothing hard-coded in the frontend.
5. No workflow can be published with an unresolved `{{ref}}`, a secret-shaped string in node config, or a write-class node without a Human-approval ancestor (`write_without_approval` — enforced at publish/validate/copilot; draft Test runs stay permissive since the runtime broker still holds any real write).
6. All engine/validator/generator logic is covered by unit tests that run without Docker. **Verification is the named four-file command, never `tests/unit/` as a directory** (the whole directory hangs on a Windows dev box and is not a usable signal):

   ```
   uv run pytest tests/unit/test_workflows_engine.py tests/unit/test_workflows_slice2.py \
     tests/unit/test_workflows_trigger_reliability.py \
     evals/trajectories/test_workflow_engine_trajectory.py -q
   ```

   Green means **73 passed** in CI (`ubuntu-latest`). On Windows the honest expectation is **69 passed / 4 failed**, all four being the `preexec_fn` module-sandbox defect catalogued in §8.3 — see that section before reporting a regression. Items 1–5 above are Slice-1/2 criteria and are met; Slice 3's criteria are per-item in §8.3a/b/c, not here.

---

## 13. Paca automation-engine reference — the uplift backlog and the WS-27 binding

> **Added 2026-08-06.** Source: `paca_pm_research_2026-08.md` §4 (automation graph), §5 (agent dispatch), §6 (MCP tool design) — a code-verified read of `Paca-AI/paca` @ v0.11.0, Apache-2.0. **Reference-only:** that file owns no work. This section owns the work it implies for *this* app. Paca's stack (Go/chi + sqlx, Valkey streams, OpenHands sandboxes) does not survive translation — **we take schema shapes and execution discipline, never code.**
>
> **Why this section exists.** WS-27 (`project_management_app.md`) needed automation and, per **D6 (`work_plan.md` §3)** and ADR-028, did not build one — `/workflows` is the only engine, so a Projects-owned rules engine would have been a single-owner violation. WS-27 therefore contributes *events and node types* and files the engine-shaped findings **here**, where the engine is owned. Everything below is backlog with an acceptance standard, not built work. Nothing in §13 is claimed as shipped.
>
> ⚠️ **Two Paca documents will mislead a re-deriver.** Paca's `docs/architecture/repository-structure.md` says "Go + Gin" (the API is **chi v5**), and `docs/architecture/automation-workflows.md` documents the **v0.10 design that was dropped** — migration `000027` `DROP TABLE … CASCADE`d it and replaced it with the graph model described here. Re-derive from `000027_add_automation_graph.sql` and `worker/automation_consumer.go`, **never** from Paca's architecture docs.

### 13.1 The binding that already exists (verified against code, 2026-08-06)

The Projects app is **already wired to this engine**, on the seam the ClickUp receiver uses. No new bus was built, and none should be:

| Link | Where | State |
|---|---|---|
| Projects emits | `routes/projects/core.py:909` `emit()` → `ingestion.event_hooks.emit_event("projects", …)` | **Shipped.** Best-effort by construction — a workflow that cannot run must never fail the task write that triggered it |
| The seam is registered | `gateway/main.py:1122-1125` — `register_event_sink(workflows.triggers.dispatch_event)` at startup | **Shipped** (pre-existing; WS-27 added no transport) |
| The engine listens | `triggers.py::dispatch_event` — one run per **published** workflow whose enabled `kind='event'` trigger matches `(source, event_type)` | **Shipped** |
| The engine can act on tasks | *(nothing)* — the node catalog (`engine/graph.py:35-45`) has `trigger, agent, tool, module, condition, set, approval, wait, output`. **No task-mutation node type exists.** | **U1, below** |

**The eleven `pm.*` topics live on the seam today** (`source="projects"`): `pm.task.created`, `pm.task.updated`, `pm.task.status_changed`, `pm.task.assigned`, `pm.task.moved`, `pm.task.deleted`, `pm.task.comment_added`, `pm.project.created`, `pm.project.updated`, `pm.project.moved`, `pm.project.deleted`. An event trigger with `{"source": "projects"}` and no `event_type` matches all eleven (`event_trigger_matches`, `triggers.py:35`).

So the engine can already **hear** about projects and cannot yet **act on** them. That asymmetry is the whole near-term gap, and it is U1.

**Two caveats on the existing path, both pre-existing and both recorded elsewhere** — restated because a `pm.*` automation inherits them: a workflow fires only when **published** (`triggers.py:57`), and `dispatch_event` **swallows every error** by design, so a failed dispatch is currently invisible (BO‑20b slice 2's scope, §8.4).

### 13.2 What Paca's engine is, in one paragraph

`automations` (`draft|active|archived`) + `automation_nodes(kind ∈ trigger|condition|action, type, config jsonb, pos_x, pos_y)` + `automation_edges(source_handle NULL)` + `automation_runs` + `automation_run_steps` (per-node `input_snapshot` / `output_snapshot` / `error`), plus at-most-once bookkeeping tables for due-date and cron fires and hashed webhook tokens (`pacahk_` prefix; rotation revokes the prior token). **One JSONB `config` per node** serves 9 trigger types, conditions, 3 action types, and unbounded plugin-contributed types with no wide null-column set. The consumer (`worker/automation_consumer.go`, 1602 lines) reads the **ordinary activity stream** — the engine is "a sibling reader, not a special case wired into the HTTP handler" — maps field changes to candidate trigger types (zero candidates ⇒ cheap ack), re-fetches the authoritative task, walks the graph with a `visited` set, records a step row per node, and **mutates through the ordinary task service** so an automation's edit gets identical validation and writes an `automation.applied` activity with a nil actor.

Structurally we already agree with all of that: our graph is DB-persisted config (D1), our node config is JSONB, our runs are rows, and our engine reads the same event seam the receivers write. **The gaps are in the vocabulary and the trace, not the architecture** — which is why this is an uplift backlog and not a rewrite.

### 13.3 The uplift items

Each item states Paca's design, **what this repo actually has today** (cited, verified — not assumed), the gap, and a done-when written to §8.3's standard: *an assertion a test can make, on a validator or a status code, never a screenshot.*

Sequencing note: **U1 is the only item WS-27 is waiting on.** U2–U8 are independent of Projects and can be picked up in any order. None of them is a Slice-3 item — §8.3a/b/c stand unchanged, and U5 in particular is **downstream of 8.3b** and must not be started before it.

#### U1 — A task-mutation action node (`pm_task`) ✅ **BUILT 2026-08-06** · *WS-27f*

**Paca:** three action types only — `update_task`, `trigger_ai_agent`, `call_api`. `update_task` is itself a **consolidation**: it merged five prior single-field actions (`set_status`, `set_assignee`, `set_priority`, …) into one multi-field patch. That consolidation is the lesson, recorded by Paca as an explicit one; a per-field node set is the thing to *not* build.

**Here:** no node type touches an internal app. The `tool` node reaches *external* systems through the Integration Registry; there is no in-platform equivalent, so an automation can currently observe a `pm.*` event and do nothing about the task.

**Design constraints, non-negotiable:**
- **One multi-field node, not one per field** — Paca's consolidation lesson, adopted before we make its mistake.
- **Mutate through the ordinary task service**, never raw SQL. The automation's edit must take the same validation path a human's PATCH takes (status-transition effects, cycle guards, `pm_activities` write) — this is Paca's discipline and it is also how the edit stays auditable.
- **Actor string `system:workflow:<workflow_id>`**, inside the existing `email | agent:<name>` vocabulary (research §2.5 / table row 5). A new actor shape would fork the vocabulary the whole platform reads.
- **"Already in target state" check before writing** (research §9): what makes a crashed walk safe to retry. Skip-because-already-there is a recorded step outcome, not a silent no-op.
- **Write-class?** A `pm.*` mutation is an *internal* write, so it does **not** need the `write_without_approval` publish gate that outward integration writes need (§3.2). State this explicitly in the node's catalog metadata, because the default reading of "write" would gate it and nobody wants an approval on "move the task to Done".

**Done when:**
1. A published workflow triggered by `{"source": "projects", "event_type": "pm.task.status_changed"}` mutates a second task through `pm.update_task`, and the target task carries a `pm_activities` row whose actor is `system:workflow:<id>`.
2. The node validates at publish: unknown field ⇒ named `GraphIssue`; missing task reference ⇒ named `GraphIssue`. Neither reaches run time.
3. Re-running the same node against a task already in the target state records a step outcome (skipped/no-op) and writes **no** activity row — asserted, so idempotency is pinned rather than hoped for.
4. The node appears in `GET /workflows/catalog` (D7 — served, never hard-coded in the UI).
5. An automation edit is **indistinguishable in validation** from a human edit: a transition the API would refuse from a human is refused from the node too, with the same error.

**Built 2026-08-06 — what actually shipped, and the two places it differs from the sketch above.**
The node type is **`pm_task`** (engine node types are bare words; `pm.update_task` was the
Paca-side name). Its config is `{task_id, fields:{…}}` and it writes through
`routes/projects/automation.apply_task_patch`, a transport-free service that reuses
`apply_status_transition`, `update_row` and `record_activity` — so the "mutate through the
ordinary service" rule is structural rather than a convention.

Two design points that were NOT in the sketch and are load-bearing:

- **Status is set by lane NAME, with the semantic category as a fallback** — never by
  `status_id`. Statuses are per-project rows, so a graph carrying one project's status UUID
  could only ever automate that project. An unknown lane fails with the project's actual
  lane names in the message rather than "status not found".
- **`update_task` takes no actor.** The engine says *what* to change; the wiring
  (`build_node_services(actor, workflow_id, organization_id)`) decides *who*, and for an automation that is
  always `system:workflow:<workflow_id>` — never whoever tripped the trigger. Passing an
  actor the implementation would have to ignore is how the two answers start disagreeing.

**The write-class exemption is now pinned by a test.** `write_without_approval`
(`graph.py:216`) only fires for `tool` nodes, so a `pm_task` node is un-gated — correct, and
previously true only by accident. `test_a_task_node_does_NOT_need_an_approval_ancestor`
makes it deliberate.

⚠️ **One engine defect surfaced and fixed while building this, and it is not
`pm_task`-specific in nature.** `templating.resolve_value` keeps an unresolvable `{{ref}}`
**as-is at run time by design** (its docstring says so: "design-time validation is the place
that flags it"), and `{{trigger.missing}}` *passes* `validate_graph` because its **root** is
legal. The `pm_task` node now refuses a task id that still contains `{{`. **Every other node
type has the same exposure** — the `agent` node will happily send a literal `{{…}}` as its
message — so this is worth a general fix; it is recorded here rather than fixed globally
because widening it touches every handler and belongs to its own ticket.

**Extraction note for whoever reads `handlers.py` next:** `execute_node` sat at exactly the
C901 ceiling (15), so adding this branch required paying for it. `_execute_set` was
extracted **unchanged** alongside `_execute_pm_task`; the golden trajectory eval covers both
and stayed green, and the ceiling was not raised.

#### U2 — N-branch switch conditions ✅ **AGENT-SAFE**

**Paca:** a condition is an ordered N-branch switch — first-true-wins, with a **reserved `else` handle**. Each branch is a **flat single comparison** (field × operator); there is deliberately no AND/OR nesting. A `validOperatorsByField` table rejects unimplemented field/operator combos **at validation time** instead of silently evaluating false at run time.

**Here:** the condition node is exactly two handles. `BRANCHING_TYPES = frozenset({"condition"})` (`graph.py:50`) and the edge check refuses any handle that is not `"true"` or `"false"` (`graph.py:275-278`). Evaluation is a single closed-vocabulary comparison — `evaluate_condition(left, op, right)` (`handlers.py:81`), no `eval()`, operators `equals|contains|is_empty|…` and their negations.

**The gap is fan-out of branches, not the comparison.** Our flat-single-comparison choice already matches Paca's; a five-way status router today needs four chained condition nodes, which is unreadable on canvas and quadruples the node count in run history.

Two things to steal beyond the shape: **first-true-wins ordering must be explicit in the serialized run-model** (relying on JSON array order in the edit-model repeats 8.3b's "edge order is not stable" defect), and **`else` must be reserved** — a maker branch literally named `else` has to be rejected at validation.

**Done when:** a condition node with N branches + `else` validates, publishes, and routes down exactly one handle; branch order is explicit in `workflow_versions.serialized` and survives a re-draw of the edges; an unreachable branch (one no comparison can select) is a named non-blocking publish `warning`; and the existing two-handle graphs still validate byte-identically (the change is additive — pinned by the existing engine tests staying green unchanged).

#### U3 — Per-node **input** snapshots in run history ✅ **AGENT-SAFE** · *closes a real G6 gap*

**Paca:** `automation_run_steps` persists **both** `input_snapshot` and `output_snapshot` per node, plus `error`.

**Here:** `workflow_runs.node_results` (`132_workflows.sql:81`) is a JSONB **column**, one slot per node: `{status, output|error, duration_ms}` (`runner.py:44,180`). **The input is not recorded.** F9's drill-in therefore replays what each node *produced*, never what it *received*.

**Why this matters more than it sounds.** §2 F9 and §1.2 G6 both promise "per-node **inputs**/outputs"; the schema does not deliver the first half. When a `{{ref}}` resolves to something unexpected, the run history shows the wrong output and gives no way to see the wrong input that caused it — the single most common debugging question a maker will ask, and today it is unanswerable without re-running.

**Done when:** each entry in `node_results` carries the node's resolved config/input alongside its output; **secret-shaped values are redacted on the way in** (reuse `SECRET_PATTERNS`, `graph.py:52-58` — a resolved integration argument must never be persisted in a run row); the payload is size-bounded like the module output bound; the editor's history drill-in shows input and output side by side; and **old runs without inputs still render** (the field is additive and nullable — asserted against a fixture of the current shape, because a migration that breaks history drill-in for existing runs is worse than the gap).

#### U4 — Task retargeting (`self | parent | children | blocks | …`) ⚠️ **AGENT-SAFE, but sequence it after U1**

**Paca:** a condition *or* an action can aim at `self | parent | children | blocks | is_blocked_by | relates_to | duplicates | other(id)`. Multi-valued targets **fan out** — an action runs per resolved task; a condition combines via all/any.

**Here:** nothing analogous, because U1 does not exist yet. Our data model already supports every one of those targets: `pm_tasks.parent_task_id` (self-FK) and `pm_task_links` with the `blocks|relates_to|duplicates` vocabulary (migration `146_projects.sql`).

**This is what makes automations useful rather than toy-like** — "when every child is Done, move the parent to Done" is the canonical PM automation and needs `children` + an all-combiner. Note it is **not** the same feature as 8.3b's graph-level fan-in: retargeting fans out over *rows*, inside one node; 8.3b fans in over *edges*, between nodes. Do not conflate them, and do not let one ticket claim both.

**Done when:** each target keyword resolves to the right row set with a bounded fan-out cap (a named failure when exceeded, never an unbounded walk); a condition over a multi-valued target combines by an explicit `all`/`any` chosen in config, never an implicit default; a target resolving to **zero** tasks is a recorded no-op step, not an error; and each fanned-out action records its own step outcome so history shows *which* children were touched.

#### U5 — Stateless AND-join (`predecessor_done`) 🚧 **BLOCKED on §8.3b**

**Paca:** the `predecessor_done` trigger is an AND-join over watched tasks that is **stateless** — it re-derives every watched task's live status *category* on each fire rather than keeping a counter, which makes it idempotent under at-least-once redelivery. The **dependency map UI is derived on read** from active `predecessor_done` nodes and never separately maintained.

**Here:** the engine refuses fan-in outright — `"a node may have only one incoming edge (v1)"` (`graph.py:303-311`).

**Why blocked, precisely:** §8.3b must first settle the merge shape, quorum rule, and pause/replay interaction for graph-level joins. A `predecessor_done` trigger built before that decision would either invent a second join semantics or quietly constrain 8.3b's. **Do not start U5 before 8.3b is decided.**

The transferable discipline is the *statelessness*, and it is transferable independently: **re-derive, don't count.** Our `pm_task_statuses.category` CHECK (`backlog|todo|in_progress|done|cancelled`) is exactly the machine-readable semantic Paca's join reads. A counter column would drift under redelivery; a live re-derivation cannot.

**Done when:** 8.3b has landed; the trigger holds no persisted counter (asserted by schema — there is no column to drift); firing the same source event twice produces one downstream effect; and the dependency map is computed on read from active nodes with **no** maintained table.

#### U6 — At-most-once fire bookkeeping for time-based triggers ✅ **AGENT-SAFE**

**Paca:** dedicated bookkeeping tables record due-date and cron fires so a redelivery cannot double-fire.

**Here:** we solve the cron half differently and, on the evidence, **better** — CAS on `workflow_triggers.last_fired_at` means exactly one worker wins each tick, clock skew included, and downtime collapses to one catch-up fire rather than a storm (§3.3a, D6). **No table needed; do not add one.**

**The genuine gap is the other half: there is no due-date trigger at all.** Paca's `due_date_reached` (offset minutes, polled) has no equivalent here, and "ping the assignee 24h before a task is due" is the single most-requested PM automation there is. It belongs to the **schedule scanner** (`scheduler.py`) — the loop that already polls and already CAS-claims — not to the event seam, because no event fires when a due date merely *arrives*.

**Done when:** a `pm.task.due_in(offset_minutes)` trigger fires once per task per offset (asserted across a simulated scanner restart, which is where a naive implementation double-fires); changing a task's due date re-arms rather than double-firing; and the claim rides the existing CAS discipline rather than introducing a second one.

#### U7 — Agent dispatch on assignment ✅ **BUILT 2026-08-06** · *the second half of WS-27f*

**Paca:** `trigger_ai_agent` action → `{message, member_id}` → the assignment consumer writes an `agent_conversations` row and appends to `paca:agent:triggers`; an `agent.session.started` activity lands **on the task** so the handoff is visible in the timeline immediately; the agent then writes back **through the ordinary API under its own identity** (API key + `X-Agent-ID`, permission-checked as its own project member — a stated "Boundary Rule": the AI service never writes to Postgres directly).

**Here:** the `agent` node already dispatches to the orchestrator (`orchestrator.executor.run_agent`, `source="workflow"`). **The gap is task context, not dispatch** — assigning a `pm_tasks` row to `agent:<name>` emits `pm.task.assigned` and stops there.

Two things to carry: the **session must be visible as a task activity** the instant it starts (not only in run history, which nobody browsing a task will open), and the agent's write-back must go through the ordinary gateway API under its own identity. We are stronger than Paca on the second — `EffectiveAccess.intersect()` already narrows an agent by the acting member; Paca has no equivalent — so this is adoption of a *shape* we can enforce harder than the source does.

**Owner constraint, already settled and not re-openable here:** an agent's edit to a ClickUp-linked task is treated **exactly like a human edit** (owner decision, WS-27b). No approval queue for agent pushes.

**Done when:** assigning a task to `agent:<name>` starts an orchestrator run whose session is visible as a `pm_activities` row on the task within the same request; the agent's write-back arrives through the ordinary task API under its own actor string; and a failed dispatch marks the activity failed rather than leaving a session that appears to be running forever.

#### U8 — Agent-facing tool surface: the collapse lesson ✅ **AGENT-SAFE** · *design guidance, not a ticket*

**Paca's MCP server** exposed **16 automation tools**, found it confused calling agents, and deliberately collapsed to **4** (`get/create/update/delete_automation`) taking rich nested payloads with **per-item outcomes** (one bad entry doesn't block its siblings) and **lenient removes** (removing something absent is a no-op) so a partial-failure retry is safe. Also: **internal UUIDs are never agent-facing** — nodes are addressed by task id, transitions by status id, and the tool layer resolves, so the agent never needs a read round-trip before it can write. And `ListTools` is **permission-filtered** — the tool list is computed from the caller's actual permissions.

**Here:** F13 already chose the collapsed shape independently — `list_workflows`/`run_workflow`/`get_workflow_run`, three generic tools rather than one per workflow, explicitly "so the catalog scales without bloating agent tool schemas". Paca's experience is **confirming evidence for a decision already made**, and the reason this item is guidance rather than a ticket.

What is *not* yet adopted, and should bind any future agent-facing tool in this app: per-item outcomes on batch payloads, lenient removes, no internal UUIDs in the agent-facing contract, and permission-filtered tool listing. **Record it here so the next tool surface starts from the collapsed design rather than rediscovering it at 16 tools.**

#### U9 — A Studio write node (`studio_write`) 🔨 **BUILT, dark 2026-11-11** · *`ai_studio.md` row B2c-2d, task 1867*

The node type `studio_write` writes one record of a Studio package. `ai_studio.md` row B2c-2d owns its scope, its refusals and its fence. The node must follow an `approval` node directly, and one approval clears one write. It runs only in a schedule run that the decided scan of AUTO-7b resumed, after a yes of the workflow owner. The editor palette does not offer it yet. Fence: `tests/unit/test_studio_workflow_write_r8.py`.

### 13.4 What is deliberately refused

Not oversights — decisions, so a future reader does not "fix" them:

| Paca feature | Refused because |
|---|---|
| A separate automation engine + its own tables | **ADR-028 / D6 (`work_plan.md` §3)** — `/workflows` is the only engine. Everything above is an uplift *to this app*, never a sibling |
| `call_api` action node | We have integration `tool` nodes resolved through the Registry (§3.2). The tool `http.request` is built and calls a public host with no stored credential. D241.10 keeps it behind a host allow list for each org (§16.6). Paca's own `call_api` stores headers visible to any project reader — a gap its source comments acknowledge. **Do not reproduce it** |
| A worker process consuming an activity stream | D6 (`workflows_app.md` §9): supervised asyncio loops in the gateway, not a worker daemon. BO‑20's durable consumer is the platform's answer, and it already exists in shape |
| WASM plugin runtime contributing node types | ADR-028: no second runtime. App Workshop + the skills registry answer this concern differently and already |
| Tags as a bare JSONB array | Research table row 13 — the weakest part of Paca's model; refused for Projects and equally here |

### 13.5 Where the numbers are

Effort-shaped grouping for whoever picks this up, so the section can be sequenced without re-reading it: **U1 is WS-27f's first half and the only item anything is waiting on. U7 is its second half.** U2 and U3 are self-contained engine work with no cross-app dependency — U3 is the one that closes a promise §1.2 G6 and §2 F9 already make in writing, which arguably ranks it first of the two. U4 waits on U1 by construction. U5 waits on §8.3b by decision. U6 is independent and is the highest-value *new trigger*. U8 is guidance that binds the next tool surface and consumes no ticket.

---

## 14. One-time workflows (WS-OTW, D214, 2026-11-12)

**Status: PLANNED.** Epic task 3010. Planning task 3009 wrote this section. No slice is built.

**The owner's ask (2026-11-12).** Ask a teammate for an update on the quote of a sale. Then update the CRM or the project with the answer. The ask goes out. When that one answer arrives, a workflow runs once for it and updates the right records. Then it retires.

### 14.1 The shape

1. **One engine.** A one-time workflow is a workflow of this engine. "Once" is a property of its trigger. It adds no scheduler, no watcher and no store (`building_blocks.md` §4.6).
2. **The trigger fields.** An expand-only migration adds to `workflow_triggers`: `max_runs` (null means no limit), `runs_started`, `match` (jsonb), `expires_at` and `retired_at`. A one-time trigger has `max_runs` 1.
3. **At most once.** `dispatch_event` starts a run only when the event payload holds every key of `match` with the same value. One conditional update claims the trigger (`runs_started < max_runs` and `retired_at is null`), as the schedule CAS on `last_fired_at` does. Two matching events start one run. A replay starts nothing.
4. **The state.** The state of a one-time workflow is one of these: `waiting`, `ran`, `expired` or `cancelled`. A retired trigger never fires again.
5. **The run proposes, and a person confirms.** The graph is one Mira step, the shape of AUTO-1 (`proactive_agent.md` §3). The step is a capped headless Mira turn for the asker on the durable job queue (AUTO-8a). Mira reads the answer and the records that the asker named. She posts each write as a held card in the asker's "Needs you". The asker approves, and the write runs in the asker's own session, through the one action door. So the run makes no unattended write.
6. **Mira treats the answer as untrusted data.** An instruction inside it changes no other record.

### 14.2 The match, by rung

| Rung | The event | The match |
|---|---|---|
| 1 | `projects` / `decision.answered`: the answer to one person ask (AP-8a), emitted after the commit with its org | The decision id |
| 2 | `email` / `message.received`: one inbound message, with the org, the account, the thread, the sender and the message id, and no body | The thread id and the expected sender |
| Later | Any core-app event of STU-E12 (task 2379) | Any field of the payload |

The rung 1 event starts its run bound to the org of the answer, from the bound session of the answer route. The general fix of every unbound event run stays H-328 part (c) (task 856).

### 14.3 The entry points

- **Chat.** `ask_person` takes an optional `on_answer`: the instruction and the records it names. One card shows the ask, the person, what happens on the answer and the expiry. On Approve, the ask and the trigger commit in one transaction.
- **A mail ask.** Mira drafts the mail. The asker approves the send from their own mailbox, and the trigger arms on the thread and the expected sender. A person outside the org can be the recipient.
- **The app.** The ask form on a task gets "When they answer, …". The workflow list gets a "One-time" filter.
- **The MCP.** A connected agent can arm a one-time workflow for its own ask through the action door. It cannot approve the writes of its own run.

### 14.4 The expiry

The default expiry is the expiry of the ask: the due date of the task plus 7 days, or 14 days with no date. At the expiry the asker gets one card: Chase, Wait 3 more days, or Close. Nothing drops in silence. The card counts in the Reach budget. The general chase is AUTO-9 (task 1393), and OTW-9 reuses it when it exists.

### 14.5 Flags

`ONE_TIME_WORKFLOWS_ORGS`, default empty. A rung 1 demo also needs `WAITING_ORGS` and `DECISIONS_ORGS` for the pilot org, because the person ask uses both flags. A flag flip is the `enforcement-flip` act.

### 14.6 Not in this section

- A "Run once" switch on any trigger in the editor, with a match on any field. It waits for STU-E12.
- Auto-apply of the writes with no card. It waits for STU-E5 action nodes and H-328 part (c), and the member must turn it on for one workflow.
- A quote object on a deal. Quotes come with CRX (D205.4). Until then, a quote update is a deal note and the deal amount.

### 14.7 The slices

| Slice | Task | Rung | What it does | Fence |
|---|---|---|---|---|
| OTW-0 | 3011 | 1 | This section and D214 | `tests/unit/test_doc_names_resolve.py`, `tests/unit/test_decision_ids.py` |
| OTW-1 | 3012 | 1 | The trigger fields, the claim, the retire and the expiry sweep (HIGH, migration) | R8 tests of one run from two events, no run after expiry or cancel |
| OTW-2 | 3013 | 1 | The answer to a person ask is an event, bound to its org (HIGH) | R8 tests of the org and a second org, and the tenancy boundary test |
| OTW-3 | 3014 | 1 | The Mira step proposes and never writes | R8 test of no write before an approval, and an eval case |
| OTW-4 | 3015 | 1 | `ask_person` with `on_answer`, and the app form | Chat parity rows, and an R8 test of one transaction |
| OTW-5 | 3016 | 1 | The "One-time" list, the run view and Cancel | A vitest and the visual review |
| OTW-6 | 3017 | 2 | `email` / `message.received` (HIGH) | R8 tests of one event per message and the org |
| OTW-7 | 3018 | 2 | Ask by email | Chat parity rows, and an R8 test of one transaction |
| OTW-8 | 3019 | 2 | The thread match, and the reply read | R8 tests of the match, and an eval case with a hostile reply |
| OTW-9 | 3020 | 3 | The expiry choice | R8 tests of the three choices |
| OTW-10 | 3021 | 3 | A Waiting kind, chat reads and the MCP door | R8 tests of the kind and the door op |
| OTW-0b | 3026 | 1 | §14.8 and D214 points 9 and 10 | `tests/unit/test_doc_names_resolve.py`, `tests/unit/test_decision_ids.py` |
| OTW-11 | 3027 | 1 | The auto-archive and the Archived view | R8 tests of each end and of no run when archived, a vitest and the visual review |
| OTW-12 | 3028 | 3 | The retention period and the daily delete job (HIGH) | R8 tests of the period, "Keep", the org boundary and the audit row |

The demo tasks are 3022 (rung 1), 3023 (rung 2) and 3024 (rung 3).

### 14.8 Archive and retention (owner, 2026-11-12, D214 points 9 and 10)

The owner asked for three things. A one-time workflow goes to the archive by itself. The archive shows somewhere. A schedule deletes old archived workflows, so that the archive stays small.

1. **The auto-archive.** A one-time workflow archives itself when it ends. The reasons are `ran` (its run finished), `expired` (the asker closed it at the expiry) and `cancelled`. Cards that still wait in "Needs you" stay there, and the archived row says how many wait.
2. **Archive by hand.** Any workflow can be archived. An archived workflow never runs. Its triggers do not fire, and the engine refuses a manual run with one plain sentence.
3. **The Archived view.** The workflow app has an "Archived" view. It follows the read-only archive pattern of Projects (`project_management_app.md` §9b.6). It has a bar on top and no edit, and the run history opens. Each row shows what the workflow waited for, its outcome, its dates and its delete date.
4. **Restore and "Ask again".** Restore brings a normal workflow back as disabled, so that it never runs by surprise. A one-time workflow has "Ask again" instead. It opens a new ask with the same text.
5. **The retention period.** An org setting holds the period: 30, 90, 180 or 365 days, or "Keep". The default is 90 days. An admin changes it in the workflow settings or from chat.
6. **The daily job.** One job for each org runs each day on the durable job queue, bound to that org. The run ledger (`gateway/jobs/unattended.py`) makes it run at most once for each org and day. It deletes each workflow that was archived longer ago than the period, with its versions, triggers, runs and pauses. A workflow that is not archived is never in scope.
7. **An audit record stays.** The job writes one audit row for each delete. The row holds the workflow id, the name, the owner, the outcome and three dates: creation, archive and delete. The record changes of its runs stay, and so do the cards in their own stores.
8. **Delete now.** The owner of a workflow or an admin can delete an archived workflow at once. A confirm step of the design system says that the delete cannot be undone. No browser dialog shows.

Slices: OTW-11 (task 3027, rung 1) and OTW-12 (task 3028, rung 3).

---

## 15. Email rules and workflows (D238.1, D238.2, 2026-11-29)

**Status: PLANNED.** Planning task 4350 wrote this section. No slice is built.

**The owner's example.** "When someone emails XYZ, add the item to my projects." On `main` no automatic path does this. The email rules have no task action and no workflow action (`routes/email/automation/actions.py`). The workflow engine serves only `pm.*` and `people.*` events (`EVENT_TOPICS` in `routes/workflows/catalog.py`). Mail-to-task (`routes/tasks/capture_email.py`) runs only when a member clicks it.

### 15.1 The boundary

1. **A rule matches.** The email rule engine stays the one place that decides which mail matches a rule. It holds the AI match, the learning and the held cards.
2. **A workflow acts across apps.** A step that reaches another app runs on this engine, as G5 of §1.2 asks.
3. **One bridge.** A rule action starts a workflow through an event on the one bus. The rule engine calls no workflow route and keeps no copy of a graph.
4. **One task action.** A rule can put the mail in the task store with no workflow, because that is the most common need.
5. **The freeze.** The rule engine gets no other new action type. A new kind of step is a workflow node.

### 15.2 The event `email.rule.matched`

- **When.** A rule with the action `START_WORKFLOW` applies to one message. One message and one rule emit one event, also when the rule runs again on the same message.
- **Beside `message.received`.** §14.2 plans `email` / `message.received` for one-time workflows: every inbound message, matched by its thread and its sender. `email.rule.matched` is a second topic on the same bus, and it fires only for a rule match. Both come from the one emit site. Neither replaces the other.
- **The emit site.** The one emit site of the core events (`core_events.py`, `EMIT_SITES`), after the commit of the rule result, behind `CORE_EVENTS_ORGS`. It extends STU-E12 (task 2379), and it adds no second bus.
- **The payload.** `organization_id`, `account_id`, `rule_id`, `thread_id`, `message_id`, the sender address and `mailbox_owner`. It holds no subject and no body. A workflow step that needs the text reads it through the email door, as the author of the workflow.
- **The author check.** Mail is private. An event starts a workflow only when the author of the workflow may read that mailbox: its owner, or a member of a shared mailbox (`shared_mailbox.md`). The check runs in the org-bound session of `dispatch_event`, as the record trigger of STU-E3 does. It runs at each event, so an author who loses access to the mailbox starts no run from then on.
- **The match.** A trigger on `email.rule.matched` must name `match.rule_id`. The trigger editor and the publish route refuse a trigger without it. So no workflow hears every mailbox of the org. The match uses the `match` field and the claim of OTW-1 (§14.1 items 2 and 3, task 3012). So ERW-1 waits on OTW-1, and it adds no second match grammar.
- **Who may arm it.** The publish route accepts a trigger on `email.rule.matched` only when its author owns the rule, or is a member of the shared mailbox of the rule. Only the author of a workflow adds or changes its trigger. So a member cannot hang a workflow on the rule of another member.
- **The flag.** An event run is an unattended run. It binds its org only for an org that `WORKFLOW_UNATTENDED_ORGS` lists, and that flip stays the owner's (the header of this spec).

### 15.3 The action `ADD_TASK`

- It calls the mail-to-task seam of `capture_email.py`, for the mailbox owner, through `item_source()`. It writes no SQL of its own.
- It keeps the idempotency of that seam: a second run on the same message returns the open task (`origin->>'email_id'`).
- The option `project_id` names a project that the owner may write. With no option, the task goes in the owner's own inbox.
- The AI draft of the title counts in the daily AI budget of the mailbox (`llm_slot` in `email_ingestion/llm_cap.py`, EM-T4b). With no budget left, the task gets the subject as its title and the run says so.
- An "Undo" on the result card deletes the task, as the other rule results undo.

### 15.4 The chat

- "When mail from Acme arrives, add it to my Sales project" makes one rule card with `ADD_TASK`.
- "... and when it asks for a quote, add a note on the Acme deal" makes one card that holds a rule with `START_WORKFLOW` and a draft workflow with its trigger. The member approves both at once, and both commit in one transaction.
- **A write step proposes.** A workflow run cannot yet write as a verified member (the header of this spec, "Still open after part (c)"). So the deal note is a held card in the author's "Needs you", the shape of §14.1 item 5. The author approves it, and the write runs in the author's own session through the one action door. Auto-apply waits on the same open item.
- The card names the rule and the workflow, and the member sees one automation. The email app shows "Then: start <workflow>" on the rule. The workflow shows "When the mail rule <name> matches" on its trigger. Each links to the other.

### 15.5 The slices

| Slice | Task | What it does | Tier | Fence |
|---|---|---|---|---|
| ERW-0 | 4350 | This section and D238 | LOW | `tests/unit/test_doc_names_resolve.py`, `tests/unit/test_decision_ids.py` |
| ERW-1 | 4352 | The event, its emit site, the author check, the required `match.rule_id` and the arm rule (§15.2). Waits on OTW-1 (task 3012) | HIGH | R8 tests: one event per message and rule, the org of the event, no run for an author who cannot read the mailbox, no run after the author loses access, a trigger with no rule id is refused, a trigger on the rule of another member is refused |
| ERW-2 | 4353 | The action `ADD_TASK` (§15.3) | STANDARD | R8 tests: one task for two runs on one message, a project that the owner cannot write is refused, the budget fallback |
| ERW-3 | 4354 | The freeze: a test pins the set of rule action types | LOW | `tests/unit/test_email_rule_actions_frozen.py` fails when a new type appears, and its message names D238.1 |
| ERW-4 | 4355 | The chat card that makes a rule alone, or a rule and a workflow in one transaction (§15.4) | STANDARD | Chat parity rows, an R8 test of one transaction, and two eval cases |
| ERW-5 | 4356 | The two links in the UI: the rule shows its workflow, and the trigger shows its rule | STANDARD | A vitest and the visual review |

The epic is task 4351 (WS-ERW) in the project My Email. The demo is task 4357. OTW-1 (task 3012) blocks ERW-1. ERW-1 and ERW-2 block ERW-4, and ERW-4 blocks the demo. The demo needs `CORE_EVENTS_ORGS` and `WORKFLOW_UNATTENDED_ORGS` for the pilot org. Each flip is the `enforcement-flip` act.

## 16. Workflow parity with n8n (WS-FO, D241, 2026-11-30)

**Status: SPECIFIED, 2026-11-30 (FO-25, task 4440).** FO-W3 (§16.4) is built. FO-61a (§16.5) and FO-62a (§16.6, dark) are built too. Nothing else of this section is. The plan that orders it is `front_office_apps.md` §5 and its Rungs 5 and 9 (WS-FO, epic task 4425). That plan holds the full parity table against n8n. This section holds the rows that the table names as new, and the scope of tasks 4403, 4404 and 4405.

**Anchor.** `origin/main` at `adddd7cfbb`, read on 2026-11-30. Each path below exists on that commit, unless the text says "planned".

### 16.1 The rule stays

1. **One engine.** The graph compiles to MAF (ADR-028, D6, §1.4). Parity means the same capabilities, not the same product. No n8n, no worker daemon and no second runtime.
2. **One palette.** Each new node type joins the one palette and the one catalog of the gateway. WF-CLEAN (task 3256, PRs 2301 and 2312) and the WFC rows of `ai_studio.md` §14 own that palette. A new node type (FO-W1, tasks 4403 and 4404) lands after WF-CLEAN merges its palette. FO-W2, FO-W3 and FO-W4 add settings to nodes that exist, so they do not wait.
3. **One match.** The event trigger already matches a payload in `event_trigger_matches` (`routes/workflows/triggers.py`, the STU-E3 `filter`). It fails closed, it compares text, and an empty value never matches. FO-W1 and OTW-1 reuse that comparison, and add no second grammar (§16.2 item 4).
4. **One resume path.** `service.resume_run` resumes each paused run, and its conditional update (`status = 'pending'`) is the one claim. A new pause kind extends it, and adds no second claim.
5. **No autonomous outward write** (§1.4). A retry, a test run and an MCP step keep the approval gates of §3.2.

### 16.2 FO-W1: wait for one event, with a deadline (FO-58, task 4472, HIGH)

**The need.** The clinic holds a slot while the patient pays. The run must wait for the event of that one booking, and take another branch when the hold ends (`front_office_apps.md` §2.1a).

1. **The node.** A new node type `wait_event`. Its settings are `source`, `event_type`, `match` and `deadline`. The pair `source` and `event_type` must be a row of `EVENT_TOPICS` (`routes/workflows/catalog.py`). `match` maps payload keys to values, and a value may be a `{{ref}}`. The run resolves each ref when it pauses. A ref that resolves empty fails the node. `deadline` is a duration or a `{{ref}}` to a time, at most `MAX_WAIT_SECONDS` (30 days, `engine/handlers.py`).
2. **Two branches.** The node has two outputs: `event` and `timeout`. The `event` branch gets the payload as `{{<node>.event}}`.
3. **The store.** The pause is a row of `workflow_run_pauses`, which has `organization_id` with FORCE RLS. Its reason is `event`. An expand-only migration widens `workflow_run_pauses_reason_check`, as `427_workflow_pause_task.sql` did. It adds three nullable columns: `event_source_type` (the pair as one text), `match` (JSONB) and `expires_at`. It adds one index on `(reason, status, event_source_type)`. It adds no table.
4. **The match.** FO-58 moves the comparison of `event_trigger_matches` into one function. That function serves the trigger, FO-W1 and OTW-1. A missing key or an empty value is no match. A `wait_event` match takes any payload key. So the function takes the allowed keys as an input. `RECORD_FILTER_KEYS` stays the list for a record trigger.
5. **The resume.** `dispatch_event` (`routes/workflows/triggers.py`) reads the pending event pauses of the bound org for its source and event type. For each pause that matches, it calls `service.resume_run` with the outcome `event` and the payload. `resume_run` gains that outcome, and `_gate_pause` and `execute_workflow` (`engine/runner.py`) gain an event gate. The update of `resume_run` claims the pause, so two matching events resume one run, and a replay resumes nothing.
6. **The checks of a start apply to a resume.** A resume applies `_author_may_hear` (`triggers.py`), as the start path does. It also applies the hold-out of FO-63 (`ai_studio.md` §19.11.8).
7. **The timeout.** `scan_due_waits` (`routes/workflows/scheduler.py`) adds a second query: `reason = 'event'`, `status = 'pending'` and `expires_at <= now()`. For each row, it calls `resume_run` with the outcome `timeout`. A late event finds no pending pause, and it does nothing.
8. **The org.** `dispatch_event` reads only the org that the event binds, through `current_tenant()` (H-328 part (c)). It never takes an org from the payload. The wait scan acts only for an org that `WORKFLOW_UNATTENDED_ORGS` lists. So `_long_wait_nodes` (`service.py`) lists `wait_event` too. The manual door (`runs.py`) and the F13 door then refuse it in an org off the flag.
9. **The payload is untrusted data.** A payload value never picks a run. Only the stored `match` of the run decides.
10. **The topics.** `EVENT_TOPICS` holds the `projects` and `people` topics today. The payment topics come with O10 and O13 (FO-26, FO-27). So the R8 test of FO-58 uses a core event, such as a task status change. The Rung 5 demo needs FO-26 and FO-27, and FO-58 does not.
11. **OTW-1 does not block FO-58.** OTW-1 (task 3012) has no code on `main`. OTW-1 starts a run from a trigger. FO-W1 resumes a paused run. They share only the match function of item 4.

**Done when.** A matching event takes the `event` branch once. A second matching event and a replay do nothing. At the deadline the run takes the `timeout` branch, and a late event does nothing. A missing key and an empty value give no match. An event of org B resumes no pause of org A (R8).

### 16.3 FO-W2: a retry policy for each node (FO-59, task 4473, HIGH)

**The need.** A provider or a message API fails for a moment. Today a failed node fails the run (§13.3).

1. **The setting.** A node may hold `retry`, with three values. `count` is 1 to 5. `backoff` is `fixed` or `exponential`. `base_seconds` is 1 to 60. With no `retry`, nothing changes.
2. **Only a node that is safe to repeat.** At launch, a tool is safe when its `WorkflowToolSpec` reads `read_only=True` (`routes/workflows/tools.py`). A broker write (`propose` and `submit`) is never safe. A second try makes a second proposal. Publish refuses a `retry` on any other node with a 422 that names the node.
3. **Never retried.** An approval, a human step, a wait, a `wait_event` and an agent node.
4. **Inside the node budget.** The loop of tries runs inside the `asyncio.wait_for` of the node (`engine/runner.py`). Publish refuses a policy whose worst case passes the timeout of the node. For example, five exponential tries from 60 seconds pass the 120 seconds of `tool`.
5. **The history.** `node_results` keys on the node id, so the result of the node gains an `attempts` list. Each item holds its number, its error and its time.
6. **No wait for task 4405.** A node in flight fails at a restart today for each node (§3.3a). A retry does not change that.

**Done when.** A read-only tool retries with backoff, up to its count, and the result lists each try. Publish refuses a `retry` on a write and a policy that passes the node timeout.

### 16.4 FO-W3: a timeout for one node (FO-60, task 4474, STANDARD)

**Status: BUILT 2026-12-24.** Fence: `tests/unit/test_workflows_node_timeout.py`.

1. **The setting.** The config of a node may hold `timeout_seconds`, a whole number from 1 to the ceiling of its type. The ceiling is `NODE_TIMEOUTS` of its type, or `DEFAULT_NODE_TIMEOUT` (60 seconds) for a type with no row (`engine/handlers.py`). A module stops itself at 10 seconds (`MODULE_WALL_TIMEOUT_SECS`), so its setting ends there too.
2. **Publish refuses a value above the ceiling** with a 422 that names the ceiling. The check goes in `compile_graph` (`engine/graph.py`), beside the check of the wait maximum.
3. **The run uses it.** The runner takes the setting in place of `NODE_TIMEOUTS.get(...)` (`engine/runner.py`).
4. **At the timeout,** the node fails as a node fails today. When the error path of task 4404 lands, the node takes its error branch.
5. **No migration.** The setting lives in the graph of the version.
6. **The types that take none.** A trigger, a gate node, a `studio_write` and a `channel_post` refuse the setting. A gate does no work. A step that one approval clears uses that approval up when it is cut short.
7. **The form.** The inspector shows the field on an AI step, a tool and a module. `GET /workflows/catalog` serves the ceilings as `step_timeouts`. The Copilot knows the setting too.
8. **A write that is cut short may have happened.** A tool that sends can reach its provider before the timeout. The run then fails, as it does at the ceiling today.

**Done when.** A node stops at its own timeout. Publish refuses a value above the ceiling with a 422 that names the ceiling.

### 16.5 FO-W4: a safe test, a run again and sample data (FO-61, task 4475, HIGH)

**Status: FO-61a BUILT, 2026-12-25.** The server part is PR 5032, and the buttons are the PR after it. **FO-61b BUILT, 2026-12-25** (task 6791). **The chat part BUILT, 2026-12-25** (task 6794, item 9). **The card of a real run in a chat BUILT, 2026-12-25** (task 6820, item 9a). FO-61c is not built.

**The need.** The clinic tests the whole flow before it goes live, with no message and no charge to a real person.

**The safe test (FO-61a)**

1. **The door.** `POST /workflows/{id}/safe-test` runs the stored draft in the run mode `safe`. It has the author gate of a Test of the draft (`check_author`). It is a route of its own. An older gateway ignores an unknown field of `/run`, and it would then run each step for real.
2. **The current Test stays.** "Test" of F5 still runs each step for real (`routes/workflows/runs.py`). The safe test is a second button.
3. **The allow list.** In a safe test, only these step types run: `trigger`, `condition`, `set` and `output`. Each other type does not run, also a type that a later slice adds. Such a step gives an output with the mark `test_stub`. A `module` does not run either. It runs the Python of a member, and its runner is no sandbox, so its code could reach the network. A pin gives its data (FO-61b). The list is `SAFE_RUN_TYPES` (`engine/safe.py`), and it names what runs, never what stops.
4. **The place of the gate.** The gate is in the runner, before the pause check. The run also gets services with no live seam: each one that acts is closed. So a miss in the gate fails the step and sends nothing.
5. **No pause.** An approval passes as "yes", with the mark. A wait passes at once. A human step makes no task. A safe test writes no card, no decision, no pause row and no task. It must never pause, because a resume does not know the mode of the run.
   **A step with no data says so.** A reference to a stand-in finds no value, so a condition on it takes a branch that no data decided. The result of that step then holds `no_data_from`, with the ids of the steps that gave no data. A number test on such a value fails the step, and the mark says why. Sample data (FO-61b) repairs it. The mark is on the step that read the stand-in. A later step that reads `vars` or the output of that step has no mark of its own.
6. **The run mode.** The migration `837_workflow_run_mode.sql` adds the nullable column `run_mode` to `workflow_runs`. A null reads as today's mode. The run list and the run detail return it. The "last run" of the workflow list skips a safe test.
7. **Run again.** The body of the safe test may name `from_run_id`. The server reads the stored `trigger_payload` of that run in the tenant session, and only for the same workflow. Each other id gives a 404. The new run carries no delivery key, no record link and no conversation key. A run again from one step waits for the step inputs of U3 (§13.3).
8. **The buttons.** The editor has "Safe test" beside "Test". A past run has "Run again safely", which sends only `from_run_id`. The console says "Nothing was sent" at the end. It marks each step that did not run, and each step that had no data. The history marks a safe test. The stream does not carry `no_data_from`, so the page reads the run detail at the end.
   **A safe test saves no trigger.** It saves the name and the steps before the run. A saved trigger of a published workflow goes live at once, so a changed trigger waits for Save. The page runs one test at a time, and a late answer of an older test or of the history changes nothing. If the page loses the run or its detail, the console says so. On a phone, the button is in the menu of the workflow. Fence: `e2e/workflow-safe-test.spec.ts`.
9. **The chat (task 6794, BUILT 2026-12-25).** The tool `studio_workflow_run` takes `safe`, and `from_run_id` for "Run again". It sends one `POST /workflows/{id}/safe-test`.
   - **No card.** A safe test sends nothing, uses no model credit and writes only its own run row. A real run and a draft Test keep their card. The route keeps its author gate.
   - **A safe test never becomes a real run.** The tool refuses a wrong value for `safe`, `safe` with `draft`, and a past run with no `safe`. It also refuses an argument that it does not declare, such as `safe_test`. No refusal and no fault of the safe path leads to `/run`. The card of a real run says that the run is real and is not a safe test.
   - **No person present.** Such a run gets a refusal, because no card stops it. The tool keeps `open_world`. So a chat that read outside mail and a `no_egress` run do not get it, for a safe test too.
   - **The read of the run.** `studio_workflow_runs` gives the state `did_not_run` to each step that a safe test does not run, and says if it gave sample data, an automatic yes (an approval) or no data. A step that found no data gets `no_data_from`, with at most 10 steps. The runner writes the mark `stand_in` beside the output, so a run input that holds `test_stub` marks no step. The run result holds the id of a step and not its label, so the chat names the id.
   - **A plain "test" is a safe test.** The usual words of a test load the pack, also with a name between, as in "test the booking workflow". Other words can miss. The run then holds only the older tool `run_workflow`. Its text says that it runs for real and is never a test. It asks the member before each run (item 9a), so a miss starts nothing by itself.
   - Fences: `tests/unit/test_studio_workflow_acts.py`, `tests/unit/test_pack_requests.py` and `tests/unit/test_workflows_safe_test_r8.py`.

9a. **One yes before each run of a chat (task 6820, HIGH, BUILT 2026-12-25). Gate: AGENT-SAFE.** The tool `run_workflow` runs the live version for real. It now asks the member of the run first.
   - **The order.** The tool checks the workflow first (`service.check_published_workflow`), so a refusal shows no card. Then the verified member says yes to one card. Then the run starts by id, in the version of the card.
   - **The card.** It names the workflow, the version and the whole input, one line for each field. A list of contacts shows each field of each contact, as `contacts[1].email`. An input that does not fit shows no card and starts nothing.
   - **A chat that read outside text.** The card of the permission gate is the one card, and the tool does not ask again. That card shows the raw call and no version. Only the member of the run can approve it, as on the card of the tool.
   - **WhatsApp.** The call waits for the Confirm button. With writes off, it starts nothing. One Confirm starts one run. The same call a second time waits for a new Confirm.
   - **No person.** A run that no chat started has nobody to ask, so it starts as before and writes the log line `workflow_tools.run_no_person`. Such a run is a step of a workflow run, or a run with the no-person mark. It is also a batch run, and each run that a batch run delegates to. A state that is not known counts as a chat of a member.

   **Acceptance.**
   1. In a member's web chat, `run_workflow` shows exactly one card before any `workflow_runs` row exists. The card names the workflow, the version and the whole input.
   2. A reject, a chat message, a timeout and another member's answer each start 0 runs. No channel and a fault start 0 runs too. The tool says that nothing ran.
   3. An approve starts exactly one run, of the id and the version on the card. If a publish lands while the card is open, 0 runs start.
   4. An unknown name and a refused workflow show 0 cards and start 0 runs. So do a bad payload and an input that does not fit. In a marked chat, the card of the gate comes first.
   5. A marked chat shows exactly one card in total. A yes there starts one run.
   6. WhatsApp with writes on parks the call, and one Confirm starts one run, in a clear chat and in a marked chat. With writes off, it starts none.
   7. These start as before, with no card, no wait and one log line. An agent step of a manual or a scheduled run. `/agent/run/async` with no chat. A delegated child of a batch run. An agent step of a workflow that a chat approved.
   8. A run in a chat with no verified member is refused.
   9. One test proves 1 and 2 through the real `_gate_injected_tool` in enforce mode, and one with `AGENT_PERMISSION_MODE=approve_all`.

   Fences: `tests/unit/test_run_workflow_card.py` and `tests/unit/test_workflows_tool_rls_r8.py`.

**The sample data (FO-61b, task 6791, STANDARD)**

10. **A pin.** A builder types the output of a step as JSON. The pin is `data.pin` of the node in the draft graph (`workflows.graph`), never inside `config`, and at most 64 KiB. In a safe test, a pinned step does not run, and its pin flows on.
    - **The key decides, never the value.** `null`, `0`, `false` and `""` are pins too.
    - **Only a step that a safe test does not run takes a pin** (`safe.takes_pin`). The catalog serves these types in `sample_data_types`, so the editor holds no list. The other steps make their own data.
    - **The mark is beside the output.** The result of the step holds `sample_data: true`, and the stream carries it. So no key of the member's own data can look like a mark. The console says "did not run in this safe test, and gave its sample data".
    - **A pin is data only.** A `branch` key in a pin steers no edge. A step with a pin has data, so `no_data_from` never names it, also when a reference finds no value in the pin.
    - **A real run ignores a pin.** `compile_graph` never reads it. Only `safe_test.py` calls `graph.add_pins`, and the runner reads a pin only in the mode `safe`.
    - **A Save refuses a bad pin with a 422 in plain words.** The causes are the size, more than 40 levels, NaN, an infinite number, a NUL, half of a character pair, and a step that runs. The size is the compact JSON in UTF-8, and the editor measures the same. `lib/sampleSizes.json` holds the cases that both test files read.
11. **A pin stays in the draft.** Publish, a rollback, Duplicate and the prompt of the Copilot never carry a pin. Neither `workflow_versions.serialized` nor `workflow_versions.graph` holds one.
    - **One helper strips it**, `graph.without_pins`, at each of these doors. The fence lists each function that reads a stored graph, so a new door fails until a person decides. An enable copies no graph.
    - **The answer of the Copilot gets the pins back.** `graph.keep_pins` puts them on each step that keeps its id and its type, after the last prompt. A pin that the model wrote itself is dropped. So a change of the steps in the chat keeps the pins too.
    - **The chat never shows a pin.** The read of a safe test that used sample data hides the output and each error, because they can repeat it. The list of runs hides the error of each safe test, and it points to the read of that run. The tool `get_workflow_run` gives no output and no error of a safe test. It says that the result shows in the workflow editor. The cut is in `service.run_summary`, so each later caller has it.
12. **The editor keeps it.** The form of the step has the box "Sample data for a safe test", with a Clear button. The card of the step says "sample data".
    - **The canvas holds the text of the box and no second copy.** A text that is not JSON stays in the box, also when the member opens another step.
    - **Nothing is saved while a box holds a wrong text.** Save, Validate, Test, Safe test and Publish stop, and the words name the step.
    - **The canvas wins over the answer of the Copilot**, because it can hold a text that is not saved yet. An undo gives back the text of each box, also a wrong text and also for a step that the answer removed.
    - **A refused Save shows its words in full**, on the line under the toolbar. This holds for a 422 and a 413, from each button that saves first.
    - **A whole number above 2^53 is refused in the box.** The browser rounds it, so the words say to put it in quotes.
    - **A known gap.** An editor tab from before the release drops the sample data on Save.

    Fences: `tests/unit/test_workflows_pinned_data.py`, `tests/unit/test_workflows_pinned_data_r8.py`, `lib/sampleData.test.ts`, `components/SampleDataField.test.tsx` and `e2e/workflow-sample-data.spec.ts`.

**Sample data from a run (FO-61c, task 6792, STANDARD)**

13. **It waits.** C9 (FO-8, task 1417) is not built, so a run output can hold a clinic value in clear. Until C9 lands, a pin from a run is refused in an org that has a `clinical` object (`ai_studio.md` §19.11.2). FO-61c also waits for FO-63.

**Done when.** A safe test calls no seam that acts, for each step type that exists. It never pauses. "Run again" uses the stored input of a run of the same workflow only. A builder types sample data on a step, and a safe test gives it to the next step. A published version holds no pin.

### 16.6 FO-62: the host allow list of `http.request` (task 4476, HIGH, Rung 9)

**Status: FO-62a BUILT, dark, 2026-12-25.** It is the server part: the table, the check and the two routes. FO-62b (task 6819), the settings screen, is not built.

**The decision.** D241.10 (Q4): keep `http.request`, and restrict it to an allow list of hosts for each org. An authenticated call goes through an API connection (D228).

1. **Today.** `http.request` (`routes/workflows/tools.py`) calls any public host. `_assert_public_host` refuses a private, loopback, link-local or reserved address. It follows no redirect. The run passes its org to the handler (point 4). An org off the flag has no list check.
2. **The list.** A new table holds the hosts of each org, with FORCE RLS and the tenant DEFAULT (R5). Its columns are `organization_id`, `host`, `added_by` and `added_at`. A host is a lower-case DNS name with no port and no wildcard. An IP address is refused.
3. **Who edits it.** An admin edits the list on a page under `workbench/control_plane/src/app/settings/`. That screen is FO-62b (task 6819). The routes are `GET` and `PUT /workflows/settings/http-hosts`. The read needs `require_admin_user` (`routes/admin/_common.py`). The write also needs `admin:settings:manage`. Both routes also need `feature:workflows`, the gate of the router.
4. **The org reaches the handler.** `_tool_runner` (`service.py`) passes the run's org to `http.request`, as it does for `notify.activity`. A call with no org cannot read a per-org flag, so it is refused once the flag lists any org. Since H-328 part (c), each start door passes an org.
5. **The check.** For an org on the flag, the handler refuses each host off the list. This check comes before the public-host check. The public-host check asks DNS, so it would send a refused name out, and a name can hold company data. A host on the list still gets the public-host check. An empty list refuses every host. The error names the host and says that an admin can add it. The check reads the name that `httpx` puts on the wire.
   **Limits.** A step with a `Host` header is refused, because that header can reach another site on the same server. The port is not checked. The code of a `module` step does not use this tool, so the list does not bind it. An `agent` step can still read the web through its own tools (`fetch_page`, `web_search`), because D241.10 covers only `http.request`.
6. **The flag.** `WORKFLOW_HTTP_ALLOWLIST_ORGS`, a per-org flag in `packages/acb_common/acb_common/flag_registry.py`, default empty. An org off the flag keeps the behaviour of today. The two routes work with the flag off, so an admin fills the list before the flip. A flip is the `enforcement-flip` act.
7. **No stored credential.** The list holds hosts only. §13.4 still refuses a `call_api` node with stored headers.
8. **The contract later.** When the flag is on for every org, a later release removes the flag.

**Done when.** For an org on the flag, a call to a host off the list fails with a reason, and an empty list refuses each host. A host on the list works, with no stored credential. A member with no admin right gets 403 on the write. An org never reads the list of another org (R8).

### 16.7 The scope of tasks 4403, 4404 and 4405

**Task 4403 (WFC-GAP-1), HIGH: an MCP tool step and an API operation step.**

1. **The MCP step.** The builder picks a connected MCP server of the org and one of its tools. The inspector shows the input schema of the tool as typed fields (F3a, `engine/tool_args.py`). A `{{ref}}` works in each field.
2. **The write gate.** A tool without the MCP annotation `readOnlyHint: true` goes through the approval node.
3. **The API operation step.** It runs one reviewed operation of an API connection (`api_connections.md`, D228). The same approval gate applies to an operation that is not a read.
4. **No credential in the graph.** The credential stays in the connection of the org.
5. **Depends on.** B1b-4 (task 3374, in flight). B1b-4 has no row in `ai_studio.md` §14 yet, so 4403 is not dispatchable until that row lands. WF-CLEAN (task 3256) also comes first.
6. **Done when.** A read tool runs in a test run and shows its output. A write tool pauses for approval. Publish refuses a node whose server or connection is gone. The list of servers is the org's only (R8).

**Task 4404 (WFC-GAP-2): five logic nodes, one pull request each, in this order.**

| Node | Tier | Done when |
|---|---|---|
| Switch | STANDARD | The done-when of U2 (§13.3) |
| Loop over items | STANDARD | The done-when of §8.3c. A loop stops at its cap of items and of time |
| Merge | STANDARD | The done-when of the fan-in of §8.3b |
| Sub-workflow step | HIGH | It starts a published workflow of the same org through the F13 entry point, so the approval gates bind the same. A depth over 3 is refused. A child run does not count toward the cap of 2 runs of its parent workflow (`service.py`), so a parent never waits on its own cap. A workflow of another org is refused (R8) |
| Error path | STANDARD | A failed node with an error branch takes it, with `{{error}}`. A failed node with no error branch fails the run as today |

Each node compiles to MAF. If MAF cannot express a node, its pull request says so and grows the platform. Each node waits for WF-CLEAN (task 3256).

**Task 4405 (WFC-GAP-3), HIGH: durable runs. The audit comes first.**

1. **The audit.** Read §8.4 again against the durable job queue of `gateway/jobs/` (`queue.py`, `worker.py`). A resume already replays stored outputs through `precomputed` (`engine/runner.py`), so the audit starts from that path. The audit rewrites §8.4 and §3.3a with its finding. Only the audit is dispatchable now.
2. **The build, after the audit.** A run is a durable job, and each completed node is recorded. A restarted gateway resumes a run from its last completed node, with no repeated side effect. The caps stay (`service.py`, 8 runs at once, 2 for each workflow).
3. **The block.** BO-20b slice 2 and the owner flip of `INGESTION_CONSUMER` (§8.4), unless the audit shows that `gateway/jobs/` suffices.
4. **Not on the demo path.** No WS-FO demo needs 4405.
5. **Done when.** A run killed in the middle resumes after a restart, and does not repeat the write of a completed node. The startup sweep no longer fails a run that can resume (R8).

### 16.8 Slices, rungs and verification

| Row | Rung | Tier | Gate | Task | Verification |
|---|---|---|---|---|---|
| FO-25 (this section) | 5 | LOW | AGENT-SAFE | 4440 | `timeout 300 uv run pytest tests/unit/test_doc_names_resolve.py tests/unit/test_decision_ids.py -q` |
| FO-58 (FO-W1) | 5 | HIGH | AGENT-SAFE. `WORKFLOW_UNATTENDED_ORGS` is owner-only | 4472 | `timeout 600 uv run pytest tests/unit/test_workflows_wait_event_r8.py -q` |
| FO-59 (FO-W2) | 5 | HIGH | AGENT-SAFE | 4473 | `timeout 600 uv run pytest tests/unit/test_workflows_node_retry.py -q` |
| FO-60 (FO-W3) | 5 | STANDARD | AGENT-SAFE | 4474 | `timeout 600 uv run pytest tests/unit/test_workflows_node_timeout.py -q` |
| FO-61a (FO-W4) | 5 | HIGH | AGENT-SAFE | 4475 | `timeout 600 uv run pytest tests/unit/test_workflows_safe_test.py tests/unit/test_workflows_safe_test_r8.py -q` |
| FO-61b (FO-W4) | 5 | STANDARD | AGENT-SAFE, after FO-61a | 6791 | `timeout 600 uv run pytest tests/unit/test_workflows_pinned_data.py tests/unit/test_workflows_pinned_data_r8.py -q` |
| FO-61c (FO-W4) | 5 | STANDARD | AGENT-SAFE, after FO-61b, FO-63 and C9 | 6792 | `timeout 600 uv run pytest tests/unit/test_workflows_pinned_data.py -q` (planned) |
| FO-62 | 9 | HIGH | AGENT-SAFE. The flag flip is `enforcement-flip` | 4476 | `timeout 600 uv run pytest tests/unit/test_workflows_http_allow_list_r8.py -q` |
| WFC-GAP-1 | Later | HIGH | AGENT-SAFE, after B1b-4 has a row | 4403 | `timeout 600 uv run pytest tests/unit/test_workflows_mcp_step_r8.py -q` (planned) |
| WFC-GAP-2 | Later | STANDARD, the sub-workflow step HIGH | AGENT-SAFE | 4404 | `timeout 600 uv run pytest tests/unit/test_workflows_logic_nodes.py -q` (planned), and `tests/unit/test_workflows_subworkflow_r8.py` (planned) for the sub-workflow step |
| WFC-GAP-3 | Later | HIGH | AGENT-SAFE audit and build. `INGESTION_CONSUMER` is OWNER-GATE (§8.4) | 4405 | `timeout 600 uv run pytest tests/unit/test_workflows_durable_runs_r8.py -q` (planned) |

Each R8 file needs the database first: `bash scripts/dev_db.sh`, then `eval "$(bash scripts/dev_db.sh --export)"`. Each build slice also runs `uv run ruff check` and `uv run mypy` on the files it changes.

**The rungs.** The plan puts tasks 4403, 4404 and 4405 on no rung, so this section reads "Later". The ladder of the plan places them.

**The demos (R10).** Rung 5 (task 4460): a test patient holds a slot and pays in test mode. The hold uses FO-W1 on the payment event of FO-26 and FO-27. The clinic tests the flow first with the safe test mode of FO-W4. Rung 9 (task 4464): lead capture calls an outside host only from the allow list of the org.

**Fences (R7).** Each planned file above fails when its rule breaks. The one-engine rule and the one-palette rule stay advisory. The reviewer of each slice checks them.

**Migrations (R6, R1).** FO-58 widens a check and adds three nullable columns and one index. FO-61 adds one nullable column. FO-62 adds one table. Each builder books its number at build time (`~/lanes/reserve_migration.sh`).

**The shell.** This section adds no app and no nav entry. `/workflows` keeps its place.

## Board record (2026-08-09) — moved from work_plan.md §2

> Moved here in the 2026-08-09 consolidation (work_plan.md D18): board rows now
> carry state + gates only. The narrative below is preserved verbatim from the
> final long-form row; the dated corrections after it win where they conflict.

### WS-11 — **Workflows Slice 3** (template gallery, fan-in/join, loops); Slice 4 after WS-4

**State cell (as of the move):** 🟢

**Narrative (verbatim):** Slice 3 = **8.3a** template gallery · **8.3b** fan-in/join · **8.3c** loops (**owner-approved 2026-08-03**, D10 — §11's standing anti-n8n rule R1 governs the node *catalog*, not the control-flow *vocabulary*, and must not be cited as a blocker on loops). All three AGENT-SAFE. **~1/3 of this row was struck:** "describe→generate→refine full-graph authoring" **shipped as F14** (`39b1e17a`) — dispatching it would have sent an implementer to rebuild the live `POST /workflows/{id}/copilot`; "parallel fan-out" also ships (`engine/graph.py:17`, MAF's superstep scheduler routes it), so the real remaining content is fan-**in** plus loops. Templates are greenfield — nothing exists. **8.3b and 8.3c each invert a pinned test** (`test_fan_in_rejected_v1`, `tests/unit/test_workflows_engine.py:155`; `test_cycle_rejected`, `:148`) — leave either asserting rejection and the ticket closes **green having built nothing**. Template *content* is an owner input; the report-digest template is **WS-15's** artifact, not this row's. Slice 4 stays blocked on **BO-20b slice 2 → BO-20c → (BO-20d, BO-20e) + BO-7** (§8.4), and its activation rides the OWNER-GATE `INGESTION_CONSUMER` flip.

**Corrections applied 2026-08-09:**
- Slice 4's bare "BO-7" dependency is restated: sandbox-dependent parts follow MT-0c-2's trigger (D16); the queue chain (BO-20b2→c→d,e) and the `INGESTION_CONSUMER` flip are the operative blockers.
