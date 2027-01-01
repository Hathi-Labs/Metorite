# Agent Architecture — how agents are declared, stored, and run

**Status:** Active · **Date:** 2026-08-03 · verified against code on 2026-08-03 · **Owner:** vjvarada
**Updated:** 2026-12-27. §12.2 WS-8c item 38 (task 6815, owner, 2026-12-27) amends items 34 and 36. In the member's own WhatsApp turn, the reads of mail and of a connected system work together, and each change stays blocked. Item 38 is BUILT under the flag of item 34, so it acts in each org where that flag is on already. 2026-12-12: §12.2 WS-8c item 37 (task 6229, owner, 2026-12-12) amends item 34. A call of `call_operation` gets the class of its operation. A read then runs with no card. Item 37 is BUILT under the flag of item 34. 2026-12-10: §12.2 WS-8c item 36 (task 6023, owner order of 2026-12-10) completes items 34 and 35. The mail pack loads in a run that holds a connected system. A run that starts with mail keeps its systems whole. Each write keeps its card. Item 36 is BUILT under the same flag. 2026-12-07: §12.2 WS-8c item 35 (PERM-1b, task 5527, owner directive of about 08:20 UTC) extends item 34 across the app. A platform read runs with no card after outside content, and a member's `no_egress` run that outside content holds keeps its platform reads. A covered run (H-236) keeps its whole hold, and each write and send keeps the card. Item 35 is BUILT dark behind `PERM_READ_GRANT_ORGS`. Earlier on 2026-12-07: §12.2 WS-8c item 34 (PERM-1, task 5527, owner directive) adds one grant at connection. A read of a granted MCP server or API connection runs with no card in a member's chat, also after the chat read mail. Item 34 is BUILT dark behind `PERM_READ_GRANT_ORGS`, and the flip waits for the owner's preview. 2026-11-17: §12.2 WS-8c item 33 (MCP-NC1, task 3603, owner directive) amends H-299. A run that a verified member started in Metorite calls an MCP tool with no card. A run with no member, and a WhatsApp run, still refuse a tool that does not say read-only. A new server has "always confirm" off, and a re-register keeps the stored switch. Item 33 is BUILT on branch `mt-7b0b9e6d-mcp-cards-off`, and it waits for the verifier and the merge. 2026-11-04: §12.2 WS-8c adds the admin's read-only key for each MCP server (MCP-C2, item 32, owner request). Item 32 is built on branch `mcp-c2-read-only-key`, and it waits for the verifier and the merge. 2026-10-12: §12.2 WS-8c adds the admin's "always confirm" switch for each MCP server (H-300, item 31). It also adds on-demand MCP tools (items 22 to 30), merged in #922. Earlier the same day, it added the MCP confirmation card (H-299, items 13 to 17) and its hardening (items 18 to 21). 2026-10-11: §12.2 WS-8c is re-scoped: MAF agents get an MCP client behind `MAF_MCP_ORGS`, and the production flip is gate `enforcement-flip`. On 2026-10-03, `apis-config` moved to native MAF, and `task-manager` stays on the Copilot path until H-215 (§11.3.1).
**Supersedes:** the distributed-repo framing in the 2026-07-26 first draft of this file.

> **Read §12.1 before writing any code against this spec.** Roughly 60% of what §12 calls
> Phases A + B is **already on disk as unwired substrate** — `manifest.py` is complete and
> partly wired, `declarative.py` is complete with zero callers, and all six `config.json`
> files already carry a `sharing` block. An implementer who starts from §5/§6 alone will
> rebuild working code. §12.1 is the inventory; §12.2 is the ticket list that assumes it.

How an agent is defined, what it can see at each layer, how its knowledge is authored, and how
it gets permanently better — for agents that live **inside Metorite**: first-party agents
in `apps/agents/`, and agents built in-platform by the upcoming **Agent Workshop**
(`/build/agents` — `department_centers.md` §1).

Externally-hosted agents cloned from third-party GitHub repos were the VS Code-era model. They
still load, but they are no longer the shape the architecture is designed around, and nothing
new should be built that way.

**Companions:**
`agent_platform_hardening_2026-07.md` (**adversarial
review of this doc and the multiplayer design — 20 findings, the isolation decision, and the
five things to fix first**) ·
[`memory_architecture.md`](memory_architecture.md) (the six memory tiers) ·
[`agent_file_and_memory_framework.md`](agent_file_and_memory_framework.md) (the three folders) ·
[`agent_persistence_implementation.md`](agent_persistence_implementation.md) (the blob store) ·
[`../../docs/app-workshop/README.md`](../../docs/app-workshop/README.md) (**the precedent this
copies**) ·
[`../../docs/multiplayer/agent-kinds.md`](../../docs/multiplayer/agent-kinds.md) (instancing) ·
[`../../docs/multiplayer/memory-clearance.md`](../../docs/multiplayer/memory-clearance.md) (clearance)

---

## 1. The thesis: an agent is a declaration, not a program

Look at what our first-party agents actually contain:

| Agent | `agents.py` | What the code does |
|---|---|---|
| `agent-orchestrator` | **24 lines** | Calls `build_orchestrator_agent()`. Pure delegation. |
| `agent-app-builder` | **48 lines** | Imports tools, reads `instructions.md`, returns an agent. |
| `agent-apis-config` | **63 lines** | Same shape. |
| `agent-task-manager` | **136 lines** | Imports 25 GTD tools, reads instructions, sets a model tier. |
| `agent-whatsapp-assistant` | 480 lines | Real bespoke logic. |
| `agent-email-assistant` | 1 954 lines | Real bespoke logic. |

**Four of six are boilerplate a manifest expresses exactly**: read `instructions.md`, import a
named set of tools, pick a model tier, return one agent. There is no control flow. The Python
is a costume.

So the central split:

| | **Declarative agent** *(the default)* | **Code agent** *(the exception)* |
|---|---|---|
| Defined by | manifest + instructions + KB | manifest + `agents.py` |
| Authored in | the Agent Workshop, or a manifest file in-repo | VS Code, in `apps/agents/` |
| Stored in | Postgres — `agent_defs` + `agent_def_versions` | Git (the monorepo) |
| Runs on | **one shared generic MAF builder** | its own factory |
| Changed by | edit draft → publish version (approval-gated) | pull request |
| Who can create one | anyone with the permission | engineers |
| Reviewed by | the approval inbox (a manifest + prose diff) | code review |

**The test for needing code:** does the agent need control flow a manifest can't express — a
bespoke multi-step pipeline, a state machine, a non-tool integration? If the answer is
"instructions plus tools plus knowledge," it's declarative. On today's roster that's four of
six, and the two exceptions are the two with genuine logic.

### Why this matters beyond ergonomics

It resolves three separate problems at once:

1. **It removes the production blocker in `DESIGN_LIMITATION_native_maf_mutation.md`.** A
   declarative agent's change is a row version behind an approval gate — no monorepo PR, no
   CI, no third-party pushing to a shared repo. The DEV-ONLY limitation then applies only to
   **code agents**, which are first-party by definition. The hardest unresolved question about
   the workbench stops applying to the majority case.
2. **The Agent Workshop never has to generate Python.** That is where agent builders usually
   fail — generated code needs review, tests, and a sandbox. Generating a *manifest* needs a
   schema validator.
3. **The manifest becomes load-bearing instead of decorative** — see §3, where three agents
   currently contradict their own config file and nothing notices.

---

## 2. The scope lattice

The four proposed scopes are the right decomposition. Two changes complete them: **Agent Base
splits into Code and Knowledge** (§4), and **a team/room layer** sits between one user and
everyone.

| # | Layer | Holds | Runtime-mutable | Reviewed | Store |
|---|---|---|---|---|---|
| 1 | **Global** | Injected skills · integrations (API/MCP) · other agents as skills · `org:global` memory | memory yes; registry admin-only | partial | registry, Mem0 `org:global` |
| 2 | **Agent Base — Code** | Declarative: the manifest. Code agents: `agents.py`, skills | **no** — publish or PR | ✅ | `agent_defs` / Git |
| 3 | **Agent Base — Knowledge** | Curated docs, templates, playbooks, the RAG corpus | **no** at runtime — the agent *proposes* | ✅ | Git or `agent_kb_source` → derived index |
| 4 | **Agent Shared State + Knowledge** | What it learns across everyone who uses it, **and the runbooks, briefs and scripts it writes for them** | yes | not yet — promotable | Mem0 `agent:<name>#<instance>` + blob `instance` |
| 5 | **Team / Room** | Facts, artifacts **and working knowledge** belonging to a team or a live room | yes | not yet — promotable | `t:<team>` · `room:<thread>` · `subject:<entity>` |
| 6 | **User** | Private memory, private artifacts, **your own documents and what it drafted for you** | yes | not yet — promotable | `user:`, `prefs:`, blob `u:<email>` |

> **Correction to the first draft: Knowledge is not confined to layer 3.** An agent working
> with a team writes runbooks, deal briefs and reusable scripts constantly — that material is
> knowledge no matter who authored it. Knowledge exists at *every* layer; what differs is
> whether it has been reviewed yet. See §4.1: it is the one kind of material that legitimately
> **climbs** the lattice.

> **"Shared with all users" is ambiguous** between *all users of this agent* (layer 4) and
> *all users in this room* (layer 5). Different keys. And for a `personal`-instanced agent
> layer 4 **does not exist** — there is no set of other users to share with. The manifest
> states which, rather than leaving it implied.

**The per-user partition convention is already proven here.** `app_data` (migration 114) keys
rows by `(table, key, user_scope)` where *"`user_scope` `''` = shared row, else a per-user
partition."* That is exactly the instance key proposed for the blob store in
[`memory_architecture.md`](memory_architecture.md) §6.1 — so it follows an existing
Metorite convention rather than inventing one.

---

## 3. Two findings in the current agents

### 3.1 `runtime` is decorative — half the roster contradicts it

Every first-party agent declares `"runtime": "maf"` in `config.json`. Three of them build a
**Copilot SDK** agent anyway:

| Agent | Declared | `agents.py` imports | Actually builds |
|---|---|---|---|
| `agent-apis-config` | `maf` | `agent_framework_github_copilot` ×6 | `GitHubCopilotAgent` |
| `agent-app-builder` | `maf` | `agent_framework_github_copilot` ×6 | `GitHubCopilotAgent` |
| `agent-task-manager` | `maf` | `agent_framework_github_copilot` ×6 | `GitHubCopilotAgent` |
| `agent-email-assistant` | `maf` | `agent_framework` | MAF ✅ |
| `agent-whatsapp-assistant` | `maf` | `agent_framework` | MAF ✅ |
| `agent-orchestrator` | `maf` | (delegates) | MAF ✅ |

> **Update 2026-10-03:** `agent-apis-config` now builds a native MAF `Agent` (§11.3.1).
> `agent-task-manager` and `agent-app-builder` still build a `GitHubCopilotAgent`.
> task-manager waits for H-215 (§11.3.1).

The loader imports `agents.py` and uses whatever the factory returns, so `runtime` is never
checked against reality. This contradicts AGENTS.md Global Constraints #6 and #9 (*"MAF is the
PRIMARY native agent runtime… the Copilot SDK is not a general execution path for
specialist agents"*) — the constraint is stated but nothing enforces it.

Note the inversion: **the thin agents are Copilot; the agents with real logic are MAF.** The
SDK isn't buying those three anything. It's VS Code-era scaffolding.

### 3.2 Two of those three silently bypassed the B6 permission policy

> **Fixed 2026-07-26.** Two agents did this — `agent-apis-config` and
> `agent-task-manager`. `agent-app-builder` already carried the fix and a comment
> explaining it. Both have been corrected; the analysis below is retained because it is
> the clearest example of *why* an agent's own factory must not outrank platform policy,
> which is the argument for the declarative model.
>
> **Re-verified 2026-08-03:** all three Copilot factories now carry the *"No
> `on_permission_request` here: the executor injects the risk-aware…"* comment
> (`agent-apis-config/agents.py:49`, `agent-app-builder/agents.py:45`,
> `agent-task-manager/agents.py:118`) and no `approve_all` reference survives in
> `apps/agents/*/agents.py`. This finding is **closed**; only the startup check that
> would have *caught* it (§12.2 WS-8a) remains.

`permissions_sandbox_b6.md` replaced `approve_all` with a risk-aware handler. The executor
applies it at five sites, all guarded the same way — the guard lines are
`executor.py:634, 2485, 3011, 3909, 4444` (verified 2026-08-03; the call to
`_copilot_permission_handler()` sits at `:632, :2483, :3012, :3910, :4442` respectively):

```python
if hasattr(_a, "_permission_handler") and _a._permission_handler is None:
    _a._permission_handler = _copilot_permission_handler()
```

But those agents set it themselves in their factory:

```python
default_options={..., "on_permission_request": PermissionHandler.approve_all}
```

so `_permission_handler` is **not** None, the guard skips, and the risk-aware policy never
applies. Every shell command, file write, and network call runs auto-approved. B6 shipped in
the executor and is defeated in three agent factories.

Both findings have the same root cause and the same fix: **an agent's own code is
authoritative over platform policy.** Declarative agents remove the failure entirely, because
there is no factory to override anything.

---

## 4. Three durability axes

The framework doc has two — Code and State — and says conflating them is the mistake it exists
to prevent. A KB is a third thing, and conflating it with either is the next mistake.

| Axis | What | Store | Reviewed | Runtime-mutable |
|---|---|---|---|---|
| **Code** | What the agent *is* | `agent_defs` (declarative) or Git (code agents) | ✅ | ✗ |
| **Knowledge** | What it *has been taught* — authored, not executable | Git or `agent_kb_source`, plus a **derived** index | ✅ | ✗ (proposals only) |
| **State** | What it *has accumulated* | Blob store + Mem0 | ✗ | ✓ |

Knowledge must be reviewed and versioned because it changes behaviour on every run — it is
closer to prompt than to data — and because a document diff is *far cheaper* to review than a
code diff, so the gate costs almost nothing. The index is a build artifact keyed by the source
version, which makes retrieval reproducible, rollback instant, and eval results meaningful.

### 4.1 Knowledge is the axis that climbs

Capability never moves — an agent that can widen its own reach has no ceiling. Memory never
moves — it is too granular and high-volume to review. **Knowledge is the one kind of material
that starts unreviewed and graduates**, and that path is the mechanism by which an agent gets
permanently better rather than merely fuller.

```
written into your instance  →  promoted to the team  →  proposed for the base
      (unreviewed)                 (unreviewed)              (reviewed, versioned)
```

Three grades of self-made material, three different bars — because a note that is wrong is bad
advice, and a script that is wrong runs on someone else's data:

| Grade | Examples | Gate | Why that bar |
|---|---|---|---|
| **Notes & documents** | Runbooks, deal briefs, checklists, summaries | **Light review** — anyone who can see the target scope may promote one level | Prose. Readable, reversible, worst case it's wrong advice. |
| **Scripts & tools** | Reusable code it wrote to do a job twice — already a live pattern here: `agent-data/SCRIPTS.md` catalogues `agent-data/scripts/`, run via `run_script` | **Code review**, and it runs at **T2 container** isolation | Promoting a script means it executes in someone else's context on their data. That is a capability change wearing a document's clothes. |
| **New powers** | A new integration, a new peer agent, a wider `tool_scope` | **Admin grant only — never promotable** | §3.2's `approve_all` bypass is what self-granted capability looks like in practice. |

Nothing skips a rung, and every promotion carries the name of the human who made it.

**The scripts case deserves the sharpest line.** `SCRIPTS.md` + `scripts/` is the same
index-plus-entries shape as `kb/INDEX.md` and `agent_memory_index.json` — the third instance of
that pattern in this system, which is a good sign it's the right one. But a promoted script is
the only piece of self-made material that is *executable*, so it inherits the isolation tier of
whatever it does, and it can never be promoted by the same light gate as the runbook that
describes it.

---

## 5. Storage — copy Custom Apps exactly

The App Workshop already solved "a non-engineer authors an artifact in-platform, it is
versioned, publishable, shareable, and durable." An agent is the same problem.

```sql
-- migration NNN_agent_definitions.sql (next free number at build time)  (mirrors 114/115)

CREATE TABLE IF NOT EXISTS agent_defs (          -- the editable DRAFT (edit-model)
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug               TEXT UNIQUE NOT NULL,     -- the stable agent_name key
    name               TEXT NOT NULL,
    owner_email        TEXT NOT NULL,
    manifest           JSONB NOT NULL DEFAULT '{}',   -- §6
    instructions       TEXT NOT NULL DEFAULT '',
    status             TEXT NOT NULL DEFAULT 'draft'
                         CHECK (status IN ('draft','live','archived')),
    live_version       INT,                      -- NULL until first publish
    builder_session_id TEXT,                     -- the Agent Workshop chat that made it
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS agent_def_versions (  -- immutable PUBLISHED snapshots (run-model)
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_id        UUID NOT NULL REFERENCES agent_defs(id) ON DELETE CASCADE,
    version         INT  NOT NULL,
    manifest        JSONB NOT NULL,
    instructions    TEXT NOT NULL,
    kb_version      TEXT,                        -- the KB index this version runs against
    scope_set_hash  TEXT,                        -- sha of sorted capability scopes — re-consent trigger
    release_notes   TEXT DEFAULT '',
    published_by    TEXT NOT NULL,
    published_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (agent_id, version)
);

CREATE TABLE IF NOT EXISTS agent_def_grants (    -- same subject vocabulary as app_grants
    agent_id   UUID NOT NULL REFERENCES agent_defs(id) ON DELETE CASCADE,
    subject    TEXT NOT NULL,        -- 'org' | '<email>' | 'team:<slug>' | 'agent:<name>'
    granted_by TEXT,
    granted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (agent_id, subject)
);
```

Three properties inherited from the Custom Apps model, all of which matter here:

- **Edit-model / run-model split.** Runs execute a published *version*, never the draft. So
  **publishing does not affect an in-flight run** — the same principle as clearance and acting
  identity being fixed at run start in the multiplayer design. A room whose agent is
  redefined mid-run is a bug, and this makes it impossible.
- **`scope_set_hash`.** When a new version widens what the agent can touch, the hash changes
  and consent is re-requested rather than silently inherited. Custom Apps already does this
  for tool grants; agents need it more.
- **Rollback is a pointer move.** `live_version` repoints to an older row.

`dynamic_agents` (migration 15) stays as the **resolved runtime view** — one row per runnable
agent, whether it came from `agent_defs`, `apps/agents/`, or a legacy clone — so every existing
consumer keeps working.

---

## 6. The manifest

One declaration, from which the platform derives everything. Declarative and code agents use
the same schema; a code agent adds `"entrypoint"`.

```jsonc
{
  "schema_version": 1,
  "slug": "sales-assistant",
  "name": "Sales Assistant",
  "description": "Zoho pipeline, deals and follow-ups for the sales team.",

  "kind": "declarative",             // declarative | code
  // "entrypoint": "apps/agents/agent-email-assistant/agents.py:build_agents",  // code only

  "runtime": "maf",                  // maf | copilot — VALIDATED against the entrypoint (§3.1)
  "model": { "tier": "tier-balanced", "fallback": "tier-fast" },

  "sharing": {                       // → agent-kinds.md
    "instancing": "team",            // personal | team | shared
    "visibility": "team",            // private | team | organization
    "team": "sales",
    "shareable": true,               // may its sessions become multiplayer rooms?
    "outputs_visibility": "instance" // instance | room | org
  },

  "capabilities": {
    "skills": ["quoting", "zoho_pipeline"],
    "integrations": ["zoho-crm"],
    "optional_integrations": ["gmail-send"],
    "mcp_servers": ["drawio"],
    "tool_scope": ["remember", "save_note", "emit_generative_ui"],
    "agents": [                      // other agents as skills → §8
      { "slug": "billing",  "mode": "call",
        "when": "invoice, payment or dunning questions" },
      { "slug": "delivery", "mode": "handoff",
        "when": "the conversation turns to project execution" }
    ]
  },

  "knowledge": {                     // → §7
    "sources": [
      { "path": "kb/INDEX.md",      "always_on": true },
      { "path": "kb/PLAYBOOK.md",   "always_on": true },
      { "path": "kb/pricing/**.md", "always_on": false },
      { "path": "kb/past-deals/**", "always_on": false, "distill": true }
    ],
    "index": { "chunking": "source_aware", "retrieval": "hybrid", "top_k": 6 }
  },

  "memory": {
    "compartments": ["prefs", "user", "subject", "room", "agent", "org"],
    "always_on_budget_tokens": 2000,
    "write": { "gate": "decisions_only", "distill": true }
  },

  "permissions": { "mode": "enforce", "authority": "propose" },  // never approve_all (§3.2)
  "evals": { "trajectories": "evals/golden/*.yaml", "kb_recall": "evals/kb/*.yaml" }
}
```

**What the platform derives** — the point of the exercise:

| Derived | From |
|---|---|
| Memory compartment `agent:sales#t:sales` | `sharing.instancing` + `team` |
| Blob-store instance `t:sales` | same |
| Whether the Share button is enabled | `sharing.shareable` |
| Which compartments enter the clearance set | `memory.compartments` ∩ the run's clearance |
| The injected tool surface | `capabilities.*` |
| The KB index and when to rebuild it | `knowledge` + source version |
| Delegation edges and their depth guard | `capabilities.agents` |
| The permission handler | `permissions.mode` — **platform-owned, not agent-owned** |
| The eval gate before publish | `evals` |

### 6.1 One generic builder

A declarative agent has no factory. The platform has exactly one:

```python
def build_declarative_agent(defn: AgentDefinition, ctx: RunContext) -> ChatAgent:
    return ChatAgent(
        instructions = assemble_context(defn, ctx),        # §9
        tools        = resolve_tools(defn.capabilities, ctx),
        chat_client  = gateway_v1_client(defn.model, ctx),
    )
```

Every declarative agent runs the same code path, so observability, permissions, caching, and
memory improvements land once for all of them — instead of being re-implemented, or quietly
overridden, per factory.

---

## 7. Knowledge — the KB layer

Drawing on [how Cerebras built their internal knowledge base][cer] (15k queries/day) and the
index-file pattern from `agent-startup-guru`.

**One table, many sources.** Cerebras put every source into a single Postgres table of
embeddings + distilled summaries + metadata, queryable through one interface. That matches
what `mem0_memories` already does. So the KB is one more partition, not a new store:

```sql
-- migration NNN_agent_kb.sql (next free number at build time)
CREATE TABLE IF NOT EXISTS agent_kb_chunk (
    id           BIGSERIAL PRIMARY KEY,
    agent_slug   TEXT NOT NULL,
    kb_version   TEXT NOT NULL,     -- git sha, or agent_def_versions.version
    instance     TEXT NOT NULL DEFAULT '',   -- '' = base KB; u:<email> for a personal KB (§12.5)
    source_path  TEXT NOT NULL,
    source_kind  TEXT NOT NULL,     -- markdown | thread | issue | table | transcript
    heading_path TEXT,
    raw          TEXT NOT NULL,     -- as authored
    distilled    TEXT,              -- the record actually embedded
    embedding    VECTOR(1536),
    tsv          TSVECTOR,          -- lexical half of hybrid retrieval
    valid_from   DATE,              -- age decay
    metadata     JSONB NOT NULL DEFAULT '{}',
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

**Source-aware chunking.** Token-count chunking destroys structure. Chunk per `source_kind`:
markdown on headings (carrying the full `heading_path`), threads kept whole because the
resolution lives in the exchange, issues as one chunk with title/labels in metadata, tables as
row groups with the header repeated, transcripts on speaker turns.

**Distillation — the biggest lever.** Cerebras's largest accuracy gain came from *not
embedding raw material*: an LLM rewrites each messy source into a clean structured record
(the question, a summary, the resolution, the systems involved) and that is what gets embedded.
Generalise it:

> **Never embed raw conversation. Embed a distilled record.**

This applies to KB ingestion (`distill: true`) **and** to memory extraction, where
`add_memories_background` currently extracts from every turn indiscriminately. It is the same
idea as the write-hygiene rule the framework doc §8 already proved — *save the committed
outcome, never the proposal* — and Cerebras is evidence it dominates retrieval quality. Keep
`raw` alongside `distilled` so re-distilling with a better model is a rebuild, not a re-ingest.

**Hybrid retrieval — and a correction.** Cerebras fuses full-text for exact tokens, embeddings
for paraphrase, IDF to separate signal from filler, and age decay so stale answers rank lower.

> This revises a conclusion already recorded here. `task_manager_hr_planning_and_memory.md` §9
> and `agent_file_and_memory_framework.md` §8 reasoned that because the reference repos use
> lexical SQLite FTS5 and *"our Mem0 + pgvector already exceeds them on semantic recall,"* the
> lexical layer was unnecessary. The protocol half of that was right and shipped. The
> retrieval half framed it as vector-**versus**-lexical when the answer is both: embeddings
> are weakest exactly where a company brain lives — `ZOHO-4471`, invoice numbers, task IDs,
> SKUs, error strings. Someone searching an invoice number wants *that row*. Adding `tsvector`
> beside pgvector **in the same table** is not the second store that note correctly rejected.

Age decay also partly solves supersession ([`memory_architecture.md`](memory_architecture.md)
§6.5) without waiting for full bi-temporal handling.

**The index file.** `kb/INDEX.md` — a small curated map of *what this agent knows about and
where* — is always-on and costs a few hundred tokens. It exists because the failure mode of
pure RAG is that the model doesn't know what it doesn't know, so it never queries. This is the
`agent_memory_index.json` pattern from `agent-startup-guru`, and it answers the always-on
budget question left open in [`memory_architecture.md`](memory_architecture.md) §10.1:
**always-load a small index, load entries on demand.**

[cer]: https://www.cerebras.ai/blog/how-we-built-our-knowledge-base

---

## 8. Other agents as skills

| Mode | Semantics | Today |
|---|---|---|
| `call` | Synchronous sub-agent; result returns into the caller's turn | partial |
| `handoff` | Transfers the conversation; the target owns subsequent turns | ✗ |
| `background` | Fire-and-forget. It reports back | ✅ `call_agent_background` |
| `decide` | A typed decision, not a run. The agent asks one question and gets a pick and a confidence | ✅ built, dark behind `DECIDE_ENABLED` (CP-13d, D75, 2026-09-24) |

📌 **`decide` is a platform TOOL, and it is not a sub-agent** *(added
2026-09-23, D75)*. The owner asked for a fast decision "sub agent" for the main
chat. A `call` costs a full sub-agent turn with an SSE relay
(`orchestrator/agents.py:363-381`), which takes seconds. It also uses one of
the two depth levels (`acb_skills/agent_tools.py:44`). A decision must take
70 to 500 ms. So `decide` is a function tool in `acb_skills`, injected into
every MAF agent through `_collect_injectable_platform_tools`. It calls the
Router's `POST /v1/decide` through the one tenant facade, `acb_llm.decide`. The
delegation rule below does not apply, because the tool writes nothing and has
no scopes. `customer_console.md` §6A.14 CP-13d is the contract.
✅ **Built 2026-09-24** as `acb_skills/decide_tools.py::decide`, in the core
floor. The tool sends no member, because a run's member can come from a
caller's payload (the R11 finding in §6A.14 CP-13d).

📌 **D90 (decided 2026-10-06) moves the engine of this tool to `tier-fast`.**
For an agent in `AI_TIER_ROUTING`, the tool runs an MAF agent with no tools,
in process. It is still not a delegation, and it uses no depth level.
`ai_tier_routing.md` §6 owns the design.

> **A delegated run executes at the caller's clearance, intersected with the callee's declared
> scopes. Never wider.**

Without this, delegation is a privilege-escalation path: anything you can't ask agent A, you
ask A to ask B. Three consequences: writes land in the callee's compartments **tagged with the
delegating run** so provenance survives a chain; `call` chains carry a depth limit (default 3)
and a visited set, so a cycle is an error rather than a hang — `background` children already
cascade-cancel with their parent (`stream_relay._BACKGROUND_CHILDREN`), which is the right
precedent; and a `handoff` inside a room is a **room event**, because the participants are now
talking to a different agent with a different acting identity.

---

## 9. Runtime context assembly

Six scopes become one prompt, deterministically and within a budget — and either help or waste
the existing prompt-caching work.

```
┌─ STABLE PREFIX (cacheable — byte-identical across a thread's turns) ─┐
│ 1. Base instructions                    published version  ~800 tok │
│ 2. Always-on knowledge: kb/INDEX.md + always_on docs
│                                         kb_version        ~1500 tok │
│ 3. Tool surface                         derived            ~900 tok │
├──────────────────── <!-- CACHE BREAK --> ───────────────────────────┤
│ 4. org:global memory                                        ~300 tok │
│ 5. agent / team shared memory                               ~400 tok │
│ 6. room + subject memory (in a room)                        ~700 tok │
│ 7. user + prefs memory (solo; prefs only in a room)         ~400 tok │
│ 8. Retrieved KB chunks (top-k hybrid)                      ~1200 tok │
│ 9. Session history                                          windowed │
└─────────────────────────────────────────────────────────────────────┘
```

- **The KB sits above the cache break, memory below.** A published version + a pinned
  `kb_version` are byte-stable, so they belong in the stable block that `prompt_cache.py`
  already marks. This **grows** the cacheable prefix — the opposite of what an
  ever-growing `NOTES.md` does today.
- **Budgets are fixed allocations**, so a chatty compartment can't starve the others.
- **Precedence on conflict: most-specific wins** — `user` > `room`/`subject` > `team` >
  `agent` > `org` > `KB` — with provenance markers so the model can say which layer it used.

---

## 10. Lifecycle

```
  Agent Workshop ──►  draft  ──►  validate  ──►  eval gate  ──►  publish v(n)  ──►  run
   (a chat)             ▲                                                           │
                        │                                                           ▼
                 human approval ◄── propose ◄── promote ◄──────────────────  accumulate
                  (manifest /                (Knowledge or                      (State)
                   prose diff)                instructions)
```

1. **Create.** A conversation in the Agent Workshop's describe-to-create flow: *what should it
   do, who is it for, what can it touch, what should it know.* It writes a **manifest +
   instructions + starter KB** — never Python. Same shape as the App Workshop's
   describe-to-create bar.
2. **Validate.** Manifest schema; declared integrations and skills resolve; delegation edges
   exist and don't cycle; **`runtime` matches the entrypoint** (§3.1); KB sources exist.
3. **Eval gate.** Golden trajectories plus KB-recall pairs. Migration 06 already gates
   promotion; the KB half is new.
4. **Publish.** Inserts an immutable `agent_def_versions` row and repoints `live_version`. A
   changed `scope_set_hash` triggers re-consent.
5. **Run.** Context assembled per §9, on the one generic builder.
6. **Accumulate.** State: memory compartments and `agent-data/`. Unreviewed by design.
7. **Promote.** A fact that has proven itself in State — repeatedly retrieved, explicitly
   confirmed — becomes a *proposal* to Knowledge or to instructions.
8. **Review.** The proposal is a diff. For a declarative agent it is a manifest/prose diff in
   the approval inbox that already exists for pending commits — **no PR, no CI, no monorepo
   write.** For a code agent it stays a pull request.

Step 7→8 is the loop that answers *"deliberate hardening, learning from failures."* Today the
mutation flow does this for code only, through a sandbox that opens a monorepo PR. For
declarative agents the same intent needs none of that machinery — an agent that learned
"always check the PO number before invoicing" should end up with that line in its reviewed
playbook, not as a vector row nobody can see.

---

## 11. One runtime: MAF. Copilot becomes a tool, not a runtime

> ⚠️ **Amended 2026-10-03 by D82 (owner decision).** The coding engine behind
> `code_task` moves from the Copilot SDK to a MAF harness session. Its shell
> commands run in a sandbox container per organization, agent and thread (D83).
> The decision of this section stands: one runtime, and coding is a tool. The
> text below is the record of 2026-07-26, so its "Copilot writes code" wording
> is history. WS-43h also moves app-builder (§11.3) onto the MAF harness. The
> owning spec is [`maf_coding_engine.md`](maf_coding_engine.md), board row WS-43.
>
> ⚠️ **Amended 2026-10-03 by D84 (owner decision).** The Copilot SDK leaves the
> platform. "Copilot becomes a tool" is now "Copilot goes": self-mutation, the
> root `metorite` agent and every agent that a repo registers move to MAF. Then
> the packages `github-copilot-sdk` and `agent-framework-github-copilot` leave
> the lock. An agent from a repo must build a MAF `Agent`. The plan is
> [`maf_coding_engine.md`](maf_coding_engine.md) §15.

**Decision: there is exactly one agent runtime, and `runtime` stops being a variable.**

The dual-runtime model was the VS Code era. Keeping it costs two of everything — two
permission models, two streaming paths, two session models, two HITL implementations — and
§3.1/§3.2 are what that costs in practice: three agents drifted to Copilot while declaring
MAF, and in doing so silently disabled a security control the platform had already shipped.

**Go further than "Copilot only for mutations."** Copilot shouldn't be a second runtime for a
narrower purpose; it should stop being a runtime at all and become a **capability that MAF
agents call**. The codebase already started this — `code_tools.py` describes `code_task` as
*"a bounded, one-shot Copilot SDK session"* invoked as a tool, and its module header already
frames it as *"MAF is the framework, the Copilot [SDK is the coding engine]."*

```
MAF agent ──► code_task ──► container ──► diff into the caller's
                (tool)                    instance workspace ──► approval inbox
```

This unifies three things that are separate mechanisms today:

| Today | Under one runtime |
|---|---|
| Agent self-mutation → Copilot sandbox → monorepo PR | `code_task` → instance workspace → approval |
| Agent writes a reusable script | same |
| App Workshop builds an app | same |

All three become *"Copilot writes code into the caller's instance workspace; a human reviews;
it promotes."* Which is exactly the scoping you asked for: **a mutation lives in user or team
space until it is approved and merged.** It follows directly from §4.1's ladder rather than
being a special case.

### 11.1 What it costs — less than expected

I assumed HITL would be the blocker, since the Copilot SDK's native `ask_user` is wired
through an `on_user_input_request` handler (`executor.py:329-434`). It isn't:
`acb_skills/ask_tools.py` already provides **`ask_questions` and `ask_user` as platform
tools** that park on a Future and are injected into any agent, and the executor already treats
them as long-running HITL alongside `request_confirmation` (`executor.py:3290-3296`).

So MAF-only **deletes a duplicate HITL implementation** rather than needing a new one.

### 11.1.1 Audit: what `/copilot/chat` still serves (2026-07-26)

**It is not a Copilot endpoint.** Despite the name, `main.py:569` builds
`build_orchestrator_agent()` — a **native MAF `Agent`** — and streams it through MAF's own
AG-UI adapter (`agent_framework.ag_ui.AgentFrameworkAgent`). Its docstring says so outright:
*"MAF orchestrator: per-request agent… The orchestrator is a native MAF agent."* The name is
VS Code-era residue, and it has made the runtime split look larger than it is.

**The wrapper that retires it already exists.** `apps/agents/agent-orchestrator/agents.py`
(24 lines) says exactly why it was written: *"This thin wrapper lets the orchestrator go
through the same `run_agent_stream()` path that all other named agents use, eliminating the
separate `/copilot/chat` endpoint path in `main.py` and the `isOrchestrator` branching in
`route.ts`."* The migration was designed and half-built; the frontend still branches — but
**not in `route.ts` any more**: the branch now lives at
`workbench/control_plane/src/components/AgentChat.tsx:336-337`
(`const isOrchestrator = currentAgentName === "orchestrator" || … ; const effectiveRuntime =
isOrchestrator ? currentRuntime : "copilot"`), with two further consumers at `:1914` and
`:1946`. `route.ts` no longer mentions `isOrchestrator` at all.

Of the two things that used to live solely on that path, **one is now closed**:

| Only on `/copilot/chat` | Status (verified 2026-08-03) |
|---|---|
| `think_mode` → `_apply_thinking_mode` | ✅ **Ported.** `AgentRunRequest.think_mode` exists (`routes/agent.py:71`) with `_resolve_think_mode` (`:84`, also reading the nested `payload.think_mode` `route.ts` sends) and is passed to the executor at `:2016/:2024`; the executor applies it via `_apply_thinking_mode_for_agent` (`executor.py:2587-2595`). `main.py:546`'s `_apply_thinking_mode` is now a **thin delegate** to the single implementation in `orchestrator/_model_resolution.py:109`, and its own docstring says *"it disappears with `/copilot/chat`."* No longer a blocker. |
| `enrich_instructions_with_memory` | ❌ **Still open.** A **second, divergent** memory-injection implementation — see below. This is now A1's only remaining functional blocker. |

### 11.1.2 Finding: the orchestrator gets less memory than every other agent

The two memory paths do not inject the same thing:

| Path | Injects (verified 2026-08-03) |
|---|---|
| `routes/agent.py:1815` `_build_memory_block` (named agents) | Mem0 **user** + **`room:<thread>`** + **`prefs:<user>`** + **`agent:<name>`** + **`org:global`** + Graphiti |
| `orchestrator/agents.py:496` `enrich_instructions_with_memory` (orchestrator) | Mem0 **user** + Graphiti |

So the orchestrator — the router that sees the most traffic — runs without agent-scope or
org-scope memory. Company facts written via `save_org_memory` reach every named agent and not
the orchestrator. That looks unintentional rather than designed. **The gap has widened since
this was first written:** the named-agent path gained the room and prefs compartments when the
multiplayer clearance work landed (2026-07-30), and the orchestrator path got neither. It does
not even consult a `Clearance` — `enrich_instructions_with_memory` takes `thread_id` only as a
Redis cache key, never as a compartment. Whatever room semantics `/agent/run/stream` enforces,
`/copilot/chat` does not.

Two consequences: it is a live behaviour gap worth closing on its own, and it means the
compartment/clearance work in [`memory_architecture.md`](memory_architecture.md) would
otherwise have to be implemented **twice, in two divergent code paths**. Retiring
`/copilot/chat` collapses them to one — which is the strongest single argument for doing the
runtime unification *before* the memory work rather than after.

What still needs checking before the branch is deleted: the drifted agents' dependence on
Copilot-native file tools (`code_tools.py:17` notes those bypass the durability mirror and are
specially handled).

### 11.2 Consequences for the manifest

`runtime` drops out as an authored field and becomes a validated constant. `kind`
(declarative | code) remains — it is orthogonal to runtime, and both kinds are MAF. The
`agent_runtime` column on `dynamic_agents` becomes legacy, retained only to identify
not-yet-migrated agents.

## 11.3 Migrating the roster

| Agent | Now | Target | Why |
|---|---|---|---|
| `agent-task-manager` | Copilot, held until H-215 (§11.3.1) | **Declarative** | Instructions + 29 GTD tools. No control flow. Its confirm turn needs tool results across turns. |
| `agent-apis-config` | MAF since 2026-10-03 (was Copilot) | **Declarative** | Same shape. |
| `agent-orchestrator` | MAF, 24 ln | **Declarative** (delegation-heavy) | Its routing becomes `capabilities.agents` edges (§8). |
| `agent-app-builder` | Copilot, 48 ln | **A MAF harness agent with the sandbox terminal** *(target changed 2026-10-03 by D82. It read "Declarative MAF that calls `code_task`")* | It *is* a coding agent. WS-43h gives it `run_command` and the file tools in its own container, and no Copilot runtime. Owning spec: `maf_coding_engine.md` §7.8. |
| `agent-whatsapp-assistant` | MAF, 480 ln | **Code** | Real bespoke logic. |
| `agent-email-assistant` | MAF, 1 954 ln | **Code** | Real bespoke logic. |

Independently of the migration, **remove `PermissionHandler.approve_all` from all three
factories now** (§3.2) so the B6 risk-aware policy applies. That is a three-line fix and
shouldn't wait for anything here.

> **Update 2026-08-01 (doc-truth pass):** already fixed 2026-07-26 (§3.2). A0's remaining
> scope is the startup runtime check only.

### 11.3.1 apis-config moved to native MAF, task-manager held (2026-10-03)

The owner approved the move of both agents on 2026-10-03. The review of PR #585 found that
task-manager needs something Tier 1 does not give yet, so the supervisor split the PR.

- **apis-config moved.** It builds an `agent_framework.Agent` with an
  `OpenAIChatCompletionClient` and `attributed_openai`, the shape of `agent-email-assistant`
  and `agent-crm`. It keeps its instructions file, its one tool (`web_search`) and the
  build-time model `tier-balanced`. `_AGENT_REGISTRY` says `maf` for it.
- **task-manager is held on the Copilot path until H-215.** Its confirm turn ("yes" after a
  `my_tasks_clarify` proposal) needs the ids in the tool output of the turn before. Tier 1
  sends earlier turns as text only, so a MAF task-manager fetches again and can apply a
  proposal that the member never saw. The Copilot session keeps the tool results. The fix is
  WS-43t1 and WS-43t2 (`maf_coding_engine.md` §15.9, D84). Its factory, dependency and
  `github-copilot` label are the origin/main ones.
- **Why apis-config may move.** It has no propose-then-apply tool. Its follow-up turn needs
  names, and its own answer from the turn before carries them.
- **The registry label and the factory move together.** The executor reads the label and the
  agent shape. A `github-copilot` label sends a MAF agent down the Copilot path, and that run
  fails on `_default_options`.
- **Not declarative yet.** The apis-config factory is hand-written. WS-8j still owns its move
  onto `build_declarative_agent`. H-215 blocks WS-8i (task-manager).
- **The fence.** `tests/unit/test_task_apis_native_maf.py` pins the apis-config type, tool
  names, label and Tier 1 route, its two-turn flow, and the task-manager hold.
  `tests/unit/test_native_maf_wire.py` drives a real client through the real executor.

The native path keeps what apis-config used. `ask_questions` blocks on Tier 1. The executor
gates every tool with `_gate_injected_tool`, the injected ones and the agent's own ones.
`write_artifact` and the run's artifact context work without `carry_run_context`.

The review also found two live bugs in the native path. The same PR fixed both, for every
native MAF agent (projects, email, crm, whatsapp, apis-config and the orchestrator):

1. **Think mode ended every Thinking or Max turn in RUN_ERROR.** `_apply_thinking_mode` wrote
   `model_params` and `thinking` into `default_options`. `OpenAIChatCompletionClient` passes
   each key to `AsyncCompletions.create()`, which refuses both. Now the executor gives a
   native agent `reasoning_effort` only: `medium` for Thinking and `high` for Max, the Tier
   1.5 values. Auto sends nothing, as before. `/copilot/chat` uses the same rule.
2. **A steer was lost when a turn called only the agent's own tools.** Tier 1 wrapped only the
   injected tools, and that wrapper is the one steer drain. `_gate_own_maf_tools` now wraps
   a copy of each own tool. Their names and schemas on the wire did not change. The gate
   never changes a tool object that two agents share.

Four things worked only on the Copilot path:

1. **The Copilot CLI tools are gone.** The shell, the file tools, the `sql` todo table and the
   native `ask_user` do not exist on Tier 1. The apis-config instructions name none of them.
2. **Tier 1 sends earlier turns as text only.** No SDK session holds the tool results. A
   confirm turn cannot see the ids in the earlier tool output (H-215). This also
   affects the confirm turns of the agents that were native already. The structured branch of
   `_compose_maf_run_input` never runs, because MAF 1.19 refuses `Message(role=, content=)`
   (H-216). So `assemble_run_context` does not supply the history today. The history,
   `memory_context` and the persona reach the model only through the string fallback,
   `_build_event_message`. WS-43t1 (PR #595) repaired the branch behind
   `MAF_NATIVE_SESSIONS`, which is off by default (`maf_coding_engine.md` §15.9).
3. ~~**Registry MCP servers do not reach apis-config now.**~~ *Closed 2026-10-12.* WS-8c
   gives MAF agents an MCP client (#869, #875), and `MAF_MCP_ORGS=*` is set on production,
   so a registry server reaches every native MAF agent in its org. H-217 is deleted.
4. **A delegated run is a batch run, and the addendum is Copilot-only.** When another agent
   calls apis-config, it returns one result. A native agent gets the registry block, the UI
   directive and the output-discipline block, not "Metorite Platform Tools".

---

## 11.4 How this surfaces in chat

An agent that accumulates knowledge has one characteristic failure mode: **silent drift** — it
knows things nobody chose to teach it, and nobody notices until an answer is wrong. So the
control surface belongs in the chat, at the moment of writing, not in a settings page someone
has to remember exists.

| Surface | Behaviour |
|---|---|
| **Scope chip on the composer** | You always see which scope you're in and what identity the agent acts as. Already designed for rooms; it does double duty here. |
| **Artifact card with a scope chooser** | Every document, script or note the agent writes appears inline as a card, defaulted to the **narrowest scope that fits** (your instance). One click widens: *Just me · Sales team · Propose for the agent*. Scope is a choice made at creation, not a setting configured later. |
| **"What it used" chip on answers** | A quiet `used 4 memories · 2 documents` that expands to the provenance list from [`memory_architecture.md`](memory_architecture.md) §6.3, with **that's wrong** and **forget this** per line. Correction belongs where the mistake is visible. |
| **Knowledge drawer in the side panel** | *What this agent knows*, grouped by the lattice — yours, the team's, the agent's, the company's — with promote/demote. Beside the chat, not a separate destination. |
| **Promotions land in the approvals inbox** | Nothing new to build: a promoted runbook is a prose diff, a promoted script is a code diff, a widened capability is a grant request. Same queue, three different bars (§4.1). |
| **"What changed" on a new base version** | Publishing changes behaviour for everyone using the agent. One line at the top of each user's next session — *"the sales agent learned 2 things last week"* — is what keeps a shared agent trustworthy. Without it, a silently improving agent is indistinguishable from an unpredictable one. |

The scope chooser is the load-bearing element. It means the answer to *"who can see what the
agent wrote"* is decided by the person who caused it to be written, in the moment, with the
consequence stated — rather than being a default nobody chose.

## 12. Phasing

The phase letters below are the **map**. The dispatchable unit is the lettered ticket in
§12.2 (`WS-8a`…`WS-8o`). Each phase row names which tickets carry it.

| Phase | Work | Tickets | Depends on |
|---|---|---|---|
| **A0** | `approve_all` removal — **done 2026-07-26 (§3.2)**; remaining scope is the startup check that `runtime` matches the entrypoint | WS-8a, WS-8b | — |
| **A1** | **Single runtime (§11):** retire `/copilot/chat` and the frontend's orchestrator branch; make `code_task` the only Copilot entry point | WS-8k, WS-8l, WS-8m | WS-8m (memory parity) |
| **A** | Manifest schema + validator · `agent_defs`/`agent_def_versions`/`agent_def_grants` (migration: next free number at build time) · derive `dynamic_agents` from them · backfill all six · make the manifest's derived accessors authoritative | WS-8c…WS-8h | A0 |
| **B** | The one generic `build_declarative_agent` · migrate task-manager and apis-config · retire their `agents.py` | WS-8i, WS-8j | A |
| **C** | Agent Workshop UI — the describe-to-create flow, draft/publish/rollback, mirroring the App Workshop | WS-8n (spec only) | B |
| **D** | Knowledge layer: migration (next free number at build time) · source-aware chunking · `kb/INDEX.md` always-on · KB-recall evals | *unticketed* | A + §13 Q1 |
| **E** | Retrieval quality: hybrid + IDF + age decay · distillation on ingest and on memory extraction | *unticketed* | D + §13 Q1 |
| **F** | Delegation modes + the clearance-intersection rule | *unticketed* | A + multiplayer 3a |
| **G** | Promotion loop: State → Knowledge proposals into the approval inbox | *unticketed* | D + multiplayer 3a |

> **Update 2026-08-01 (doc-truth pass):** the "multiplayer 3a" dependency is partly shipped —
> room compartments + clearance landed 2026-07-30 ✅; `subject:` compartments and the
> compartment registry are still open. F and G block only on that open half.

**D–G carry no acceptance criteria and are therefore not dispatchable.** They are named here
so the shape is visible; nobody should be sent at them until they are ticketed the way
§12.2 tickets A0/A1/A/B are. D and E additionally block on §13 Q1 (where a declarative
agent's KB lives) — that is a decision this spec does not record, not a build.

**On Phase C's priority.** Metorite is an **internal Fracktal tool**: the team uses it,
there are no external tenants. *[Premise dated 2026-08-09: true until the first external
tenant — D15/WS-29; the Workshop's bounded-by-headcount value re-opens at MT-2.]* So the
Agent Workshop's describe-to-create flow is about
letting *colleagues* create agents, not about a public product surface. Its value is real but
bounded by headcount, and it is the largest unspecced surface in this document (§12.2 WS-8n
is a spec ticket, not a build ticket). **It should not outrank A0/A1/A/B**, all of which
either close a security gap, delete a duplicated code path, or stop a second implementation
of something that already exists.

### 12.1 What is already built — read this before writing code

Verified against the tree on **2026-08-03**. Roughly 60% of Phases A + B exists on disk. The
consistent shape is **complete, tested substrate with no production caller** — which reads as
"not built" to anyone who greps for the feature rather than for the module.

#### Built and *wired*

| Thing | Where | Wired at |
|---|---|---|
| `AgentManifest` + `SharingSpec` / `CapabilitySpec` / `MemorySpec` | `packages/acb_skills/acb_skills/manifest.py` | — |
| `AgentManifest.from_config()` → `.instance_key()` (the state-partition key `''` / `u:<email>` / `t:<team>`) | `manifest.py:167, :235` | `executor.py:917-937` (`_resolve_agent_instance`, called at `:1771` and `:2368`) and `gateway/routes/workspace.py:247-256` (`_agent_instance_for`) |
| A `sharing` block on **all six** first-party agents | `apps/agents/*/config.json` | consumed by the two sites above |
| `think_mode` on the named-agent path | `routes/agent.py:71, :84, :2016` → `executor.py:2587` → `_model_resolution.py:109` | live; `main.py:546` is now a delegate (§11.1.1) |

The six `sharing` blocks as they actually ship: `apis-config`, `app-builder`, `orchestrator`,
`task-manager` = `instancing: shared, shareable: true`; `email-assistant`,
`whatsapp-assistant` = `instancing: personal, shareable: false`. All six declare
`visibility: organization` and `outputs_visibility: instance`.

> **Consequence for the board:** **`config.json`-based instancing already ships.** The
> per-user / per-team partition that `agent-kinds.md` describes is live today for the blob
> store and the workspace file manager, derived from the manifest, with no schema change.
> **WS-14 is therefore NOT waiting on this spec's Phase A** — the board has claimed otherwise
> for weeks. See §12.5.

#### Built and *not wired* — the duplicate-build hazard

| Thing | Where | Production callers |
|---|---|---|
| `AgentManifest.validate()` / `.warnings()` | `manifest.py:305, :371` | **zero** |
| `AgentManifest.memory_scope()` (`agent:<slug>#<instance>`) | `manifest.py:248` | **zero** — the compartment key is still built from the bare agent name at `acb_memory/compartments.py:160` |
| `AgentManifest.blob_instance()` | `manifest.py:259` | **zero** — callers use `instance_key()` directly |
| `AgentManifest.resolve_tool_surface()` | `manifest.py:263` | **zero** — deliberately identical to `_tool_injection._resolve_injected_scope` (`_tool_injection.py:183`), which still owns the computation |
| `AgentManifest.isolation_tier()` | `manifest.py:277` | one, and only for a log field (`declarative.py:210`) |
| `SharingSpec.shareable` / `is_shareable()` | `manifest.py:103, :293` | **zero anywhere in the repo** — no code, TS, or SQL reads `shareable` outside `manifest.py` itself. Room eligibility is not manifest-derived; it is not derived at all. |
| `build_declarative_agent` + `resolve_skill_tools` + `load_instructions` | `apps/services/orchestrator/orchestrator/declarative.py` | **zero.** Complete, documented, tested. `task-manager` and `apis-config` still ship hand-written factories. apis-config builds a native MAF `Agent` since 2026-10-03. task-manager builds a Copilot agent until H-215 (§11.3.1). |

> `manifest.py`'s own module docstring said *"Nothing here is wired into the run path yet"*
> until 2026-08-03. That was false — `from_config` + `instance_key` are on the run path. The
> line has been corrected to name exactly which accessors are live and which are not, because
> an implementer who believed it would have rebuilt the module.

#### Genuinely not built

- `agent_defs` / `agent_def_versions` / `agent_def_grants` — **no migration exists.** Zero
  matches for those names in `infra/postgres/*.sql`. (Find the next free number at build
  time by listing the migrations directory; do not copy a number out of this document.)
- Deriving `dynamic_agents` from `agent_defs`.
- The runtime-vs-entrypoint check (`agent.runtime_mismatch` matches nothing in the tree).
- MCP-on-MAF (§12.2 WS-8c).
- `/build/agents` — `workbench/control_plane/src/app/build/` contains **only** `apps/`.
- Everything in Phases D–G.

### 12.2 Tickets

Every ticket carries a **gate label** (`work_plan.md` §6 vocabulary: **AGENT-SAFE** work may
be dispatched to an unattended agent; **OWNER-GATE** work may not, and an agent must refuse it
and say which gate). Every ticket carries a **done-when** that a command or an assertion can
settle.

#### A0 — enforce the runtime declaration

**WS-8a — runtime/entrypoint check, log-only. AGENT-SAFE once the owner picks a mode (WS-8b).**
Done when `load_agent()` (`packages/acb_skills/acb_skills/loader.py:1434`) compares
`config.json`'s `runtime` against the type the factory actually returned and emits
`agent.runtime_mismatch` (agent, declared, actual); a test loads a fixture agent declaring
`maf` whose factory returns a Copilot agent and asserts the record; a second asserts the three
real Copilot agents (`apis-config`, `app-builder`, `task-manager`) are detected; and the run
**still proceeds** (log-only). Detect by capability, not by the registry label — `executor.py:2452`
already documents why: *"Detect Copilot-SDK-backed agents by capability, NOT the registry
runtime label… A genuine MAF agent has no `_default_options`."*

**WS-8b — make the check fail-closed. OWNER-GATE.** Done when a mismatched agent refuses to
load. **Refuse to build this without an explicit owner decision**: three of six agents declare
`maf` and return `GitHubCopilotAgent`, so fail-closed refuses half the roster at startup. The
gate is the owner choosing between (i) fail-closed after WS-8i/WS-8j migrate the drifted
agents, or (ii) fail-closed now with the three configs corrected to `"runtime": "copilot"`,
which contradicts AGENTS.md Global Constraint #6.

> **Update 2026-10-03:** two first-party agents still declare `maf` and build a
> `GitHubCopilotAgent`: `agent-app-builder` and `agent-task-manager`. `apis-config` builds a
> native MAF `Agent` now (§11.3.1). So the WS-8a test finds two real mismatches, not three.
> task-manager stays a mismatch until H-215.

#### A — make the manifest authoritative

**WS-8c — MAF agents get an MCP client. AGENT-SAFE to build. The production flip is gate
`enforcement-flip`.** Re-scoped on 2026-10-11, with owner approval and a spec-auditor verdict
of GO-NARROWED. `work_plan.md` D7 put this gap into WS-8. D92 moves every agent to MAF, so
without this ticket a registry MCP server reaches no agent.

**What the chat knows about a server (WS-CSY, 2026-11-15).** `chat_connected_systems.md` plans the server brief, a per-turn block, the `mcp.call` line and the server's own instructions on this seam. It adds no second MCP path. Epic 3390.

**The gap.** The builder checked these anchors at `origin/main` `c1850b5d9`. `_inject_mcp_servers`
(`_tool_injection.py:2075`) runs for every agent and calls `merge_mcp_servers` (`:2042`).
Since H-181, that function writes `_default_options["mcp_servers"]`. Only the Copilot agent
class reads that key (`copilot_agent.py:401` and `:518`).

A native MAF `Agent` has no `_default_options` dict. So `merge_mcp_servers` returns at `:2063-2064`, and the agent gets
nothing.

**Scope.**

1. For a native MAF `Agent`, the injection builds one `MCPStreamableHTTPTool` for each enabled
   `http-sse` row of the run's org. Each tool gets the pinned client of
   `gateway/outbound_guard.py` and `tool_name_prefix=<row name>`. The injection appends the
   tool to `agent.mcp_tools`.
2. The setting `MAF_MCP_ORGS` allows an org. It is a list of org ids on the model of
   `CRM_ORGS`. Empty means off, and `*` means every org. The default is empty.
3. The org comes from the run binding: the `organization_id` of the run, else
   `_current_run_org()`. It never comes from input. With no org, the run reads no row.
4. The org filter applies in every case, on both paths. Before this ticket, the Copilot path
   read the rows of every org when `ACB_GRAPH_TENANT_BIND` was off.
5. On the MAF path, the grant `integrations:use:mcp-<name>` applies. The injection leaves out
   a row that the run's authority denies, and logs `mcp.not_authorized` with the name only.
6. A `no_egress` run gets no MCP tool. `WithholdEgressTools` withholds a tool that joins later.
7. An unreachable server does not fail the run. The log names the host and the reason only.
   The run closes each MCP connection and its client when the run ends.
8. The MCP functions go through the MAF tool gate, `permission_policy.decide()`. The injection
   does not set `approval_mode`.
9. IN-D6 moves here from IN-4. `POST /mcp` and plugin install use named binds, write
   `organization_id = current_tenant()`, use `ON CONFLICT (organization_id, name)`, and refuse
   a request with no tenant. `schema.generated.sql` still keys by name only, so do not copy it.

10. **Registry MCP is MAF-only** (review round 2 of PR #869). A Copilot agent gets no
    registry server: the injection drops each row and logs `mcp.copilot_registry_skipped`
    with the name only. The Copilot CLI connects with its own client, so a URL check at
    register time cannot stop DNS rebinding there, and no pin, flag or grant applies.
11. `POST /mcp` runs `outbound_guard.check_mcp_url` on the URL and answers 422 on a refusal,
    before it writes a row.
12. A server never holds a run. A connect past its budget closes the client first, and then
    stops the lifecycle task of MAF. One server sends at most 10 `tools/list` pages and
    128 tools. The end of a run closes the servers at the same time, under a cap of 5 s,
    after the run is marked inactive. The session DELETE has a 2 s timeout. A Stop is never
    swallowed.

**The confirmation card (H-299, added 2026-10-12).** Item 8 approved every MCP tool, because
`decide()` approves a name that it does not know as `unknown_allowed`. Items 13 to 17 close
that gap, and items 18 to 21 harden them (review of PR #888). The first production flip of
`MAF_MCP_ORGS` waits for them.

> **Amended by item 33 (MCP-NC1, owner directive 2026-11-16).** In a run that a verified
> member started in Metorite, no MCP tool waits for the card. Items 13 to 17 now bind a run
> with no member, a WhatsApp run, a server that is set to always confirm, and a chat that read
> an untrusted answer.

13. **When the gate asks for a card.** `RunScopedMCPTool` keeps the `annotations` of each tool from
    `tools/list` (MCP 2025-03-26), because MAF drops them. `McpPermissionGate` gives the hints
    to `decide()` as `mcp_tool` and `mcp_annotations` (`permission_policy.py:248-256`).
    `decide()` answers `mcp_read_only` only when `readOnlyHint` is `true` and
    `destructiveHint` is not `true`. It answers `mcp_confirm` for every other case: no hints, a
    hint that is not `true` or `false`, and a destructive tool. ⚠️ The `mcp` types are pydantic
    in lax mode, so a server that sends `"true"`, `"yes"` or `1` reaches `tool_hints` as
    `true`. The non-boolean rule therefore guards the input of `decide()`, not the wire.
    The MCP rule runs before the platform annotations, so a server tool never borrows the hints
    of a platform tool of the same name. The gate shows a card for every code except
    `mcp_read_only`, so `gate_error` also needs the card. `decide()` stays the one gate.
14. **The card.** The gate calls `ask_tools.request_confirmation`, the one card seam. The card
    shows the server, the tool, the arguments and the server's description of the tool. The
    description has the label "Description from the MCP server (Metorite did not check this
    text)". The card redacts a sensitive argument by its name (`password`, `api_key`, `token`
    and more) and by its value (a bearer token, a key with a known prefix, a JWT). It shows
    every other value whole, and it writes an invisible format character as `\uXXXX`. **A cut
    card is not consent** (`ask_tools.py`). So a call whose arguments do not fit (2800
    characters, or 8 levels of nesting) is refused with a plain message, and shows no card.
    Only the server's description is cut to fit. No shared redaction helper fits structured
    arguments, so `_maf_mcp.redact_arguments` is local to the card.
15. **Deny and timeout.** Approve runs the tool. Deny, a timeout and a card fault return a
    refusal to the model, and the tool never reaches the server. The card closes with
    `confirmation_resolved` as before.
16. **No member, no card.** A run that cannot show a card refuses the tool with a plain message,
    and shows no card. The executor passes `member_present` only when
    `_integration_authorizer` gave an authority and the run is not a batch run. A run with no
    channel (no event queue and no relay thread) is refused too. A delegated run gets no MCP
    server today, and the default of `member_present` is `False`, so it fails closed.
17. **Channels.** A WhatsApp run refuses the tool. The WhatsApp profile parks only the acts of
    `whatsapp_acts.ALLOWED_ACTS`, and an MCP tool is not one. The gate reads the profile
    itself, so it never approves on WhatsApp.
18. **Cards are opt-in for each stream.** `run_agent_stream` takes `shows_cards`, and the
    default is `False`. A stream that does not draw cards runs inside
    `ask_tools.refuse_cards_for_run`, as a WhatsApp run does. A card there answers "no" at
    once, and an MCP tool that needs one is refused. The web chat (`routes/agent.py`)
    declares `True`. The email chat (`routes/email/automation/chat.py`) declares `False`,
    because its stream forwards no CUSTOM event. Before this item its card waited 3600 s, and
    then the model read that the member said no. A fence fails when a new caller of
    `run_agent_stream` does not declare `shows_cards`. `emit_generative_ui` refuses a blocking
    card (`"hitl": true`) in the same runs, WhatsApp included. ⚠️ The switch is a ContextVar.
    It covers the tools of a MAF agent. It does not cover a Copilot SDK tool that runs in a
    JSON-RPC thread, because that thread reads a fresh context. Only the email chat passes
    `False`, and it runs MAF.
19. **Names cannot spoof the card.** The card escapes each control, format and separator
    character of the server name and the tool name, and caps each name at 64 characters. The
    detail starts with the real hint line, and then names the server and the remote tool. The
    title names the local tool name of MAF, in `[A-Za-z0-9_.-]` only.
20. **Redaction keeps the target of a call, and hides each secret.** The card saves into the
    history of the room, so a secret that it shows stays there.
    - A name is split on `_`, `-`, `.`, a space and camelCase. A part is a secret when it is a
      secret word (`password`, `pass`, `token`, `auth` and more), when it ENDS with `token`,
      `password`, `passwd`, `pwd`, `secret`, `credential(s)` or `passphrase`, or when it is a
      joined pair (`privatekey`, `accesskey`, `secretkey`, `clientsecret`, `apikey`,
      `sessionid`, `sessionkey`). So `accesstoken` and `dbpassword` are hidden, and
      `max_tokens` and `key` (as in `delete_object(bucket, key)`) stay.
    - A credential INSIDE a value is hidden in place: `sk-`, Stripe `sk_`/`rk_`/`pk_live_`,
      GitHub `ghp_` and `github_pat_`, Slack `xox`, AWS `AKIA`/`ASIA`, Google `AIza`, a JWT,
      a PEM private key, the password of a URL or a DSN, and a `key=value` pair whose key is a
      secret name. A bearer or basic credential is hidden only when it is the WHOLE value, so
      prose that holds the word "bearer" stays.
    - Lines under the arguments name each value that the card hid whole, and each value that
      it hid in part ("1 value is partly hidden: note").
21. **Unreadable arguments refuse.** When the gate cannot read the arguments of a call, it
    refuses the call, so the card never shows less than what runs.

**On-demand MCP tools (added 2026-10-12).** Items 22 to 30. ✅ **MERGED 2026-10-12 (#922).** The fence `test_maf_mcp_budget.py` holds rows A23 to A30 and a mutation
table. The 128-tool server of the fence costs 24,832 tokens with full schemas, and 259 with the
index. Two facts changed the build. First, `tool_json_schema` priced a MAF `FunctionTool` by the
docstring of its class, so it now prices it by `to_json_schema_spec()`, which MAF sends. Second, the
attach now opens the servers in name order every time, not only past the cap.

Before this slice, each server sent the full schema of every tool to the model when the run
started, up to 128 tools (`MAX_TOOLS`, `_maf_mcp.py:78`). Nothing capped the number of servers in a
run. `test_tool_schema_diet.py`
measures platform tools only, so no fence sees the MCP part. Verified against code on 2026-10-12
at `origin/main` `713dc84ac`, with MAF 1.19.0 (`uv.lock:375-376`).

22. **No meta-tool of Metorite.** MAF 1.19 has progressive disclosure on
    `MCPStreamableHTTPTool`, through `use_progressive_disclosure` and `always_load`
    (`agent_framework/_mcp.py:903-904`). It adds three loader tools for each server:
    `<prefix>_list_mcp_tools`, `<prefix>_load_tool` and `<prefix>_unload_tool` (`:134-136`,
    `:1468-1474`). A Metorite tool that did the same would be a second seam. The MAF feature is
    experimental (`:984-990`).
23. **When it turns on.** `RunScopedMCPTool` (`_maf_mcp.py:413`) is built with
    `use_progressive_disclosure=True`. After `connect()`, the injection turns it off for a server
    with 12 tools or fewer, when their full schemas fit in 1,500 tokens. `always_load` stays
    empty. MAF reads the attribute each time it reads `functions` (`_mcp.py:1388-1391`), so the
    change after the connect holds.
24. **The budget of a run.** At run start, the MCP schemas of one server cost 1,500 tokens or
    fewer, and all servers together cost 4,000 or fewer. When the sum passes 4,000, the largest
    server that still shows full schemas changes to progressive disclosure. This repeats until
    the sum fits. The count uses `skill_families.tool_json_schema` and
    `acb_llm.context.count_message_tokens`, as `test_tool_schema_diet.py` does.
25. **The list is an index.** MAF's `_list_progressive_mcp_tools` (`_mcp.py:1581`) returns the
    full `parameters()` of each tool (`:1593`), so one list call costs what disclosure saved.
    `RunScopedMCPTool` overrides it. Each entry holds the name, one line of 80 characters or
    fewer, and `read_only`, and nothing else. The line is the first line of the server's
    description, with each control character escaped. `read_only` is true only when the hints
    give `mcp_read_only` (item 13). The model gets the full schema when it loads the tool. This
    is the two-tier model of `load_artifact_kit` (`artifact_kit.py:8`, `:193`).
26. **The loaders are MCP tools.** MAF builds the three loaders with no `_mcp_is_tool` key
    (`_mcp.py:1488-1534`). So `egress._from_mcp` (`egress.py:107-112`) does not see them, and
    `McpPermissionGate` lets them pass (`_maf_mcp.py:941-943`). The injection marks each loader
    with a key of its own, `_acb_mcp_loader`, and `_from_mcp` reads that key. So the H-236
    egress rule and `WithholdEgressTools` apply to the loaders. The key is Metorite's, so the
    loops of MAF that read `_mcp_is_tool` (`_mcp.py:2534`, `:2657`) do not change.
27. **List and load show no card.** The gate finds a loader by identity in the
    `_progressive_loader_functions` of an MCP tool of the run. It lets the call through with no
    card, and logs `mcp.loader` with the server and the action. The gate refuses a loader that
    no tool of the run holds. A loaded tool is still an MCP function, and `_owner_of` finds it
    by identity in `_functions` (`_maf_mcp.py:890-905`). So its hints decide its card, as
    before, and the H-300 setting `always_confirm` applies to it.
28. **Caps.** A run attaches 20 servers or fewer (`MAX_SERVERS = 20`, CAPS-2, task 5429), in
    name order. `attach_mcp_tools` leaves out the 21st server and each one after it. It
    logs `mcp.server_cap` with the names only. The cap counts the servers that attach. A server
    that is refused, unreachable or in a name clash takes no slot (review of #922). Each server
    keeps the cap of 1,000 tools (`MAX_TOOLS`) and 100 list pages (`MAX_TOOL_PAGES`). A
    server above `DIRECT_TOOLS_MAX` (12) shows the three loaders only.
    **Task 7076:** one load of a list has at most 4 MiB of JSON (`MAX_LIST_BYTES`). A tool whose
    input schema is over 256 KB of JSON, with no `$ref` resolved (`MAX_SCHEMA_BYTES`), keeps its name, and
    its text says why it cannot run. Fence: `tests/unit/test_maf_mcp_schema_size.py`.
29. **The clash check reads every tool.** `attach_mcp_tools` checks name clashes against
    `tool.functions` (`:516-517`). With progressive disclosure on, that list holds the loaders
    only. So the check reads `_functions` too, and a hidden tool that clashes leaves its server
    out, as before.
30. **The warning.** The constructor raises `ExperimentalWarning`
    (`agent_framework._feature_stage`). The injection builds the tool inside
    `warnings.catch_warnings()`, and it ignores that class only. Nothing filters the warning for
    the whole process.

Verify items 22 to 30 with `uv run pytest tests/unit/test_maf_mcp_budget.py -v -rs`. The file is
new, and its rows are A23 to A30 below.

**Known limit: nobody checks the hints.** The server writes its own hints, and a hostile server
can mark a destructive tool read-only. Each attach logs `mcp.tool_annotations` with the
server, the tool and the hints, so an admin can audit them. A later `tools/list` (after
`notifications/tools/list_changed`) can only make a tool stricter in the run, and each change
logs `mcp.tool_annotations_changed`. Item 31 gives the admin a switch that ignores the hints.

**Always confirm (H-300, added 2026-10-12).** The owner said "build it now, keep MCP on" on
2026-10-12, and `MAF_MCP_ORGS=*` stays on production. Item 31 is the switch.

31. **The admin's switch.** `provider_meta.always_confirm` on the `mcp:<name>` registry row
    (`gateway/connections/mcp.py`).
    - **The rule.** With the switch on, EVERY tool of that server waits for the card,
      whatever its hints say. The gate passes the flag to `decide()` as the fact
      `mcp_always_confirm`. Then `decide()` answers `mcp_always_confirm` and never
      `mcp_read_only`, so the read-only shortcut does not apply. `decide()` stays the one
      gate.
    - **The path.** The flag goes from the row to `StoredServer`, to `McpServer`
      (`_tool_injection._maf_servers`), and onto each attached tool
      (`_maf_mcp.server_always_confirms`). A loaded tool of item 27 is an MCP function of
      that tool, so the switch applies to it. The list and load tools stay without a card.
    - **Defaults.** A new server gets `false` (item 33, MCP-NC1). `POST /integrations/mcp`
      takes `always_confirm`, and the default is `false`. Before item 33 both were `true`. A
      row that a save stored `true` keeps `true` until an admin turns it off. A row with no
      key reads as `false`. The move of an old `mcp_servers` row writes `false`. Any value
      but a real `false` reads as `true`, so a damaged value fails closed.
    - **The change.** `PATCH /integrations/mcp/{name}` takes `{"always_confirm": <bool>}`.
      It needs `integrations:manage`, and it takes the org from the caller's tenant. It
      changes the one key, under any status, and keeps the headers. Another org's name is
      404. Each change writes one audit event, `integration.mcp.always_confirm`, through
      `routes/integrations.audit_integration`, the one audit helper of the console.
    - **When a change applies.** A change applies from the next run. A live run keeps the
      flag that it read at the attach.
    - **The register.** `POST /integrations/mcp` writes one audit event too,
      `integration.mcp.registered`, with `always_confirm` and `created` or `updated`. A
      re-POST of a name can turn the switch off, so it is audited as the PATCH is. The
      payload holds no header and no url. `always_confirm` is a strict boolean on both
      routes, so `"false"`, `"off"` and `0` get 422.
    - **The reads.** `GET /integrations/mcp` returns `always_confirm`, and the read model
      returns `detail.always_confirm` as `"true"` or `"false"`. The rest of each shape does
      not change.
    - **The card.** Its detail starts with "This server is set to always confirm." The
      hint line follows. The rules of items 14 to 21 do not change. A run with no member
      and a WhatsApp run refuse the tool. A read-only tool that ran with no member before
      is now refused there, because it needs a card.
    - **The console.** The MCP side panel and the Add MCP form show one labelled tick on
      the shared `Checkbox`: "Always ask before any tool runs". Its help line says that with
      the switch off the chat runs each tool without asking (item 33). It is off for a new
      server. A member without `integrations:manage` sees it disabled.

**The read-only key (MCP-C2, owner request 2026-11-04).** The owner asked for full read access
to an outside MCP server with no card for each read. Shaurrya Console is the first case. About
900 operations sit behind one tool, `call_operation`. That tool says that it is destructive,
because it can write. The key of the org has read scopes only, so the server refuses each write.
Item 32 is the switch. Metorite task 1584.

32. **The admin's read-only key.** AGENT-SAFE to build. The tick on a live org is the admin's
    act, and no slice makes it. `provider_meta.read_only_key` on the `mcp:<name>` registry
    row. The admin states that the key of the server can only read.
    ✅ **BUILT 2026-11-04** on branch `mcp-c2-read-only-key`. It waits for the verifier and
    the merge. No org has the switch on until an admin ticks it. Fences: rows A35 to A38
    below.
    - **The rule.** With the switch on, no tool of that server waits for the card, whatever its
      hints say. The gate passes the flag to `decide()` as the fact `mcp_read_only_key`. Then
      `decide()` answers the new code `MCP_READ_ONLY_KEY` (`"mcp_read_only_key"`). The gate
      treats it as it treats `MCP_READ_ONLY`: the tool runs, and no card path runs. `decide()`
      stays the one gate.
    - **One parse.** The parser in `gateway/connections/mcp.py` sets
      `StoredServer.read_only_key`. It is true only when `provider_meta.read_only_key` is a
      real `true`, the row is not an OAuth row, and `always_confirm` reads false. The gate, the
      index and the read model read that one field, and nothing parses the key again.
    - **The order.** The untrusted answer (step 3a) comes first, and it still asks the card.
      `mcp_always_confirm` comes next, and it wins. The read-only key comes third. The hints
      come last.
    - **Two switches, one answer.** The two switches cannot both be on. The gateway checks the
      row as it would be AFTER the change, not the body alone. So a `POST` or a `PATCH` that
      would leave both true gets 422. That includes `PATCH {"read_only_key": true}` on a row
      whose `always_confirm` is true. `PATCH {"always_confirm": true}` on a row whose
      `read_only_key` is true gets 422 too. The console sends both keys in one PATCH. A stored
      row with both true reads as always confirm, so a damaged row fails closed. A `PATCH`
      that names one switch writes the other as the parser reads it now. So a damaged row
      keeps the key off when `always_confirm` turns off.
    - **Defaults.** A new server gets `false`. A row with no key reads as `false`. Any value
      but a real `true` reads as `false`.
    - **The re-register.** A `POST` of a name that exists is a full register. A body with no
      `read_only_key` writes `false`, so a re-POST turns the switch off. The event
      `integration.mcp.registered` records both flags.
    - **Not for an OAuth row.** A row with `provider_meta.auth` set to `oauth` (D98) acts as
      the admin who connected it, with that admin's own scopes. A key attestation is wrong in
      kind there. `PATCH` refuses the switch on such a row with 422, and the parser reads it
      as false there. A re-register (`POST`) of such a row with the switch on gets 422 too.
      A stored key that a change does not name does not block a change of
      `always_confirm` on such a row.
    - **What it does not open.** A run that holds untrusted input still gets no server
      (H-236, EM-G11d, OA-7b). A `no_egress` run gets no server. The grant
      `integrations:use:mcp-<name>` still applies. A run with no member runs the tools, as it
      runs a read-only tool today.
    - **The index.** The list loader (item 25) shows `read_only` as true for each tool of
      such a server.
    - **The change.** `PATCH /integrations/mcp/{name}` takes `always_confirm`,
      `read_only_key`, or both, and it needs one at least. The model `McpSwitchesRequest`
      replaces `McpAlwaysConfirmRequest`. Both fields are optional `StrictBool`. A body with
      only `always_confirm` behaves as before, so A33 still passes. The route needs
      `integrations:manage`, and it takes the org from the caller's tenant. Each change of
      `read_only_key` writes one audit event, `integration.mcp.read_only_key`, through
      `audit_integration`. `POST /integrations/mcp` takes `read_only_key` too.
    - **The BFF.** `api/integrations/mcp/[name]/route.ts` accepts either key or both. It
      forwards only the keys that it got. It answers 422 for a key that is not a boolean, and
      for a body with neither key.
    - **The reads.** `GET /integrations/mcp` returns `read_only_key`. The read model returns
      `detail.read_only_key` as `"true"` or `"false"`.
    - **The console.** The Add MCP form and the MCP side panel show a second labelled tick on
      the shared `Checkbox`: "This key can only read". Its help line says: "Chats that
      cannot ask for approval, such as WhatsApp, can then use every tool of this server.
      Turn this on only when the key cannot change data at the source." (item 33 changed
      the first sentence). A tick of one switch clears the other. A member without
      `integrations:manage` sees it disabled. On a row that acts as an admin through OAuth
      (`acts_as` is set), the tick is disabled, and one more line says that the switch does
      not apply there. Until the list shows a saved pair, the panel draws the pair that the
      gateway saved. After a failed save, the ticks wait for the next read.
    - **The log.** Each attach logs `mcp.attached` with `read_only_key`, the names of the
      servers that have the switch on.

**No card in a member's run (MCP-NC1, owner directive 2026-11-16).** Metorite task 3603. On
2026-11-16 a member of Shaurrya Teleservices approved 12 cards in 20 minutes, each for a read
in the Shaurrya app. The one tool of that server, `call_operation`, says that it is
destructive, so `decide()` answered `mcp_confirm` for each call. The owner's words sit in a
block that the linter does not read:

```text
"remove the aproval cards as well, its not needed anymore for accessing external MCPs"
"ensure all the things related to querying external apps like the shaurya app is also sorted"
```

33. **A member's run asks no card for an MCP tool.** It amends H-299 (items 13 to 17).
    - **The rule.** The gate passes the fact `mcp_member_present` to `decide()`. In step 3b,
      after always confirm, the read-only key and the hints, a real `True` gives the new code
      `MCP_MEMBER_RUN` (`"mcp_member_run"`). The gate runs that code with no card, as it runs
      `mcp_read_only`. `decide()` stays the one gate.
    - **Who counts as a member.** The fact is true only in a run that a verified member started
      and watches in Metorite: the web chat, and a member's own `POST /agent/run` with a
      thread. `POST /agent/run/async` answers 202 and runs in the background, so nobody
      watches it. The route runs it inside `no_person_scope`, so it counts as a run with no
      member, also with a thread. The executor passes `member_present` only with an authority from
      `_integration_authorizer`, a verified member of the run binding
      (`_verified_run_member`), and no batch run. A body's claim of a member (`user_email`
      with no session) is not verified, so it keeps `mcp_confirm`. The gate sets the fact
      false inside `no_person_scope` (AUTO-7a, D131 rule 4, `_maf_mcp._person_present`, a
      listed reader in `test_no_person_present.py`), and on a fault of that check. It also
      sets it false for a function whose server it cannot find, because it cannot read the
      "always confirm" of that server.
    - **WhatsApp keeps the H-299 refusal** until the owner decides otherwise. The owner's
      directive does not name WhatsApp. A run that refuses cards (a WhatsApp run, and a stream
      with `shows_cards=False`) counts as a run with no member (`_maf_mcp._refuses_cards`).
      So a member's WhatsApp run refuses a tool that does not say read-only, with
      `no_card_channel`, as before. This also holds when a Redis fault reads the session mark
      as clear there. A read-only tool and a tool of a read-only-key server still run on
      WhatsApp. `SCOPE_RULE` of `bot_run.py` and `whatsapp_assistant_channel.md` stay true.
    - **No MCP server in an unattended run.** A batch, scheduled, webhook, Projects dispatch or
      headless run gets no MCP server at all (`executor._batch_thread`, the H-236 `no_egress`,
      fenced in `test_wac_channel_parity.py`). So this item changes none of them.
    - **What still asks the card.** A server that is set to always confirm (item 31). A chat
      that read an untrusted answer (step 3a of `decide()`, EM-G11d). A gate fault
      (`gate_error`). Item 32's order stays: step 3a, always confirm, the read-only key, the
      hints, then the member.
    - **The default.** A new server has always confirm off: `connections/mcp.save()`, the
      `POST /integrations/mcp` body and the Add form all start off. A row stored `true` keeps
      `true` until an admin turns it off. A re-register whose body names no
      `always_confirm` keeps the stored switch, and the Add form sends the switch only when
      the admin ticks it, or as off with the read-only key on (review F7).
    - **The read-only key.** It now changes only a run where the member fact is false, such
      as a WhatsApp run. There it runs each tool of the server.
    - **The audit.** Each attach still logs `mcp.tool_annotations` with the hints of each
      tool. Each call still logs `permission.decision` with the tool and the code, so a call
      that ran with no card shows as `mcp_member_run`.
    - **The card text.** The first sentence of a card says "read-only" whenever the hints say
      so, also with no switch. A card for an untrusted answer can show a read-only tool.
    - **Readers that keep the old test.** `mcp_needs_confirmation` keeps its name and its
      truth table. It now means "the hints do not show a read". It still decides a run with
      no member, the Studio class of an action, the `read_only` field of the index (item
      25), the guard against a relaxed list, and the live read of a Studio preview. A preview
      sends nothing (STU-I11), so it stays stricter than the gate.
    - **What the directive changes.** In a member's run in Metorite, each act of an external
      app now runs with no card, unless an admin sets its server to always confirm. D131.7
      names five acts that always ask: money, a member or role write, a delete, a bulk change,
      and a send to an outside person that the scope does not name. D164.4 names four of
      them. Those decisions bind Mira's automations, the CRM ladder and their acts on
      platform data. This item takes the tools of an external app out of the card in a
      member's own run, for each of those five acts.
    - **What a member can reach.** An OAuth row acts as the admin who connected it (D98). So
      each member's run can now write at that app as that admin, with no card.
    - **Known limit: an injected instruction.** Text from a web page or from an MCP result
      does not mark the session. Only an answer of an agent that reads mail marks it (step
      3a). So text that a stranger wrote can lead the model to an external write with no
      card. The always-confirm switch is the control for a server that can do damage.
    - **What stays.** Step 3a and `_holds_untrusted_pack` (task 3604 holds an open owner
      question). OA-7b. D-CSY-5. The read-only key switch and its one parse. No schema change.
    - **Fences.** `test_maf_mcp_confirm.py` (A12 to A22, A31, A35, A36 and A39),
      `test_maf_mcp_budget.py` (A25), `test_mcp_always_confirm_r8.py` (A32 and the
      re-register), `test_mcp_read_only_key_r8.py` (A37), `test_no_person_present.py` (the
      reader list), `alwaysConfirm.test.ts`, `mcpConnect.test.ts`, and the golden trajectory
      `evals/trajectories/test_permission_trajectory.py::test_the_mcp_rule_is_the_contract`.

**One grant at connection (PERM-1, owner directive 2026-12-07).** Metorite task 5527.
D-number: requested in the PR. The customer `dewinai` saw a card for each system and each
search after its chat read mail. Two Zoho Books searches got no approval, so they did not run,
and the answer gave no notice. After the chat read the mailbox, the Console and Zoho Books
stayed off for the rest of the chat. The owner's words sit in a block that the linter does not
read:

```text
"I think we need to ease off on the number of permission grants that are needed and
possibly do only a one-time permission grant at the beginning of the connection. For
read-only access, I don't think we need to ask for that many permissions, and we can
directly do the reads."
```

34. **A read of a granted connection runs with no card.** It amends item 33 and step 3a of
    EM-G11d for reads only. It is BUILT dark behind `PERM_READ_GRANT_ORGS`, a comma list of
    org ids or `*`. Empty, the default, keeps each rule of before, byte for byte. A flip is
    gate `enforcement-flip`, after the owner approves the captures (D218).
    - **The grant.** A server or an API connection is granted for reads when it is connected
      and enabled for the org, the member's grant lets the member use it, and its "always
      confirm" switch (item 31) is off. So each server that is connected now counts as
      granted. The admin takes the grant back with the "always confirm" switch. No column
      holds the grant, and no migration adds one.
    - **A read.** A tool of a server whose read-only key is on (item 32). A tool whose hints
      say read-only and not destructive (`mcp_needs_confirmation` is false). An op of an API
      connection that `api_read` runs, because the read route runs a class A op only.
    - **The rule.** In step 3a of `decide()`, a read of a granted server in a member's run
      gets the new code `MCP_READ_GRANTED` (`"mcp_read_granted"`), and the gate runs it with
      no card. The gate passes the fact `mcp_granted`. `_permission_gate` sets the fact
      `perm_read_grant` last, from the bound tenant, so no tool argument writes it (R5).
      "Always confirm" still asks the card. A write, a send and a tool with no hints still
      get `untrusted_answer_confirm`. A non-MCP egress tool keeps step 3a. A run with no
      member keeps step 3a (`mcp_member_present` is not a real `True`).
    - **The code set.** `permission_policy.MCP_NO_CARD_CODES` is the one set of the gate. The
      CSY-5 reasons pass counts the new code as no card, so it never names a granted read
      `asks_each_call`. The executor gate holds only `untrusted_answer_confirm`, and an
      injected tool never gets the new code.
    - **A run that holds the email pack.** In a member's run, each granted server attaches.
      PERM-1 attached its read tools only. Item 36 attaches the server whole. The three API
      tools attach too. Item 36 adds the mirror tools and `data_query`. An agent of `UNTRUSTED_INPUT_AGENTS` and a `no_egress` run
      still get no server. A run with no member keeps OA-7b, and so does a WhatsApp run
      outside item 38.
    - **The texts of a chat that read mail.** The owner saw this answer in a chat of the
      Shaurrya app: "This chat reads mail, so the Shaurrya console is switched off here." The
      answer also said "open a new chat that doesn't read mail". With the flag on, no text
      that the model reads in a member's chat names a new chat. No text says that the reads
      of a granted system are off. The CSY-5 lines `mail` and `asks_each_call` take the
      texts of `server_brief.PERM1_REASON_TEXT`, and the reason codes and their counts stay.
      The note of a held pack (`egress.egress_hold_note`) adds `EGRESS_HOLD_READS_NOTE`, which says that the read
      tools still work. A `no_egress` run gets no server, so its note stays as it was.
    - **A server with no read.** Each tool of such a server asks the card after mail. The
      Shaurrya console has one tool, `call_operation`, and it says that it is destructive. So
      each call of it asks the card after mail, until an admin ticks "This key can only
      read" (item 32). The hints get no more trust than before.
    - **The skipped calls.** In a member's chat run, the gate records each call of a
      connected system that did not run: a card that the member did not approve, a refusal,
      and a held tool. So does the HRD-1d answer. The record is the run's record of task 3130
      (`ask_tools.ClosedCards.skipped`), and `executor._take_card_line` adds one line after the
      "Not done" line, before `RUN_FINISHED`. The line names each call and why it did not
      run. The model also reads that it must tell the member.
    - **Accepted risk.** A prompt in a mail can tell the model to put mailbox text into an
      argument of a read tool. The read then sends that text to the server. The owner
      accepts this risk for reads of a granted server. A server writes its own hints, and a
      hostile server can say that a write is a read. So "always confirm" stays the switch
      that revokes the grant, and the server's hints get no more trust than before.
    - **What stays.** Items 31 to 33. The H-299 refusal with no member. The email agent's
      own run. The pack lookahead of OA-7i (`_mcp_may_attach`) still reads a mail run as a
      run with no server. Item 36 skips that lookahead.
    - **Fences.** `test_perm_read_grant.py` (new), `test_maf_mcp_confirm.py`,
      `test_maf_mcp_injection.py`, `test_unknown_tool_withheld.py`, `test_unknown_tool_answer.py`,
      `test_server_brief.py`, `test_no_new_chat_copy.py`, `test_read_tool_paging.py`,
      `test_connected_systems_block.py`, `test_flag_reload.py` and `test_flag_registry.py`.

**Reads across the app (PERM-1b, owner directive 2026-12-07, about 08:20 UTC).** Metorite
task 5527. D-number: requested in the PR. The owner's words sit in a block that the linter
does not read:

```text
"I want you to remove all of those guardrails that we have when it comes down to, say,
restrictions on accessing MCP and reading data while, say, email is on, things like that.
Those kinds of restrictions should not be there across the app."
```

35. **A read runs after outside content, in each place of the app.** It amends H-236, step 3a
    of EM-G11d, OA-7b and item 34. It is BUILT dark behind the same flag,
    `PERM_READ_GRANT_ORGS`. With the flag off, each rule of before holds, byte for byte. A
    write and a send keep the card or the hold. The work does not change any write.
    - **A platform read.** A tool object that the platform owns (`egress._platform_owned`),
      and whose annotation says `read_only` and not `destructive` (`egress.is_platform_read`).
      The test reads the tool OBJECT, never a bare name. So a tool of an agent's repo is no
      read, also when it borrows a platform name, and also with its own `read_only=True`
      annotation. An MCP tool, a store write and a tool with no annotation are never a
      platform read. `web_search`, `fetch_page`,
      `github_search` and `github_repo_search` are platform reads.
    - **The executor tool gate.** Step 3a of `decide()` gives a platform read the new code
      `TOOL_READ_GRANTED` (`"tool_read_granted"`), and the tool runs with no card.
      `_gate_injected_tool` reads the tool object at each call, and `_permission_gate` sets
      the facts `perm_read_grant`, `perm_member_present` and `perm_platform_read` last, from
      the bound run, so no tool argument writes them (R5). `decide()` reads only the fact
      `perm_platform_read`, never the name. A run that no person watches, a batch run and a
      request with a URL keep the card.
    - **The member.** It is the member test of PERM-1 (item 33). The run binding verified
      the member (`member_verified` is `"1"`, H-73), a person watches the run, and the run
      does not refuse cards (`egress.run_refuses_cards`, which `_maf_mcp._refuses_cards`
      reads too). So a WhatsApp turn keeps its rule of before, as item 33 says. An
      unverified member keeps the card and the hold.
    - **A `no_egress` run that outside content holds.** It keeps its platform reads, and each
      write and send stays withheld (`egress.held_reads_open`). The run binding must name a
      verified member, a person must watch the run, and the hold must come from outside content
      (`egress.hold_is_for_mail`). `_apply_no_egress`, the injected set, the middleware of
      `EgressGuardProvider` and the drop of a held pack apply the one rule. The MCP servers
      of such a run still leave, so its reads are the platform reads. The note of the run
      adds `EGRESS_HOLD_PLATFORM_READS_NOTE`.
    - **A covered run (H-236) does not change.** A covered run, and each run under it, keeps
      its whole hold, the reads too. H-236 holds such a run for the member data of a
      sandboxed turn, and not for outside content. A platform read with `open_world=True`
      can send that data out in its arguments. So the owner's words do not reach that hold.
    - **The Copilot guard.** A `custom-tool` request names a tool of the session's own list,
      so the guard can prove a read. With the flag on, such a read passes. Each other kind
      of request keeps its refusal, because the guard cannot tell a read there.
    - **What stays.** The two older-mail writes of the email agent (`_older_mail_held`) stay
      held. The forward guard of WB-45 (`_store_write_refusal`, `STORE_WRITES`) is a write
      guard, and it stays.
    - **Accepted risk.** Outside content can steer the arguments of a read to a granted
      server or to a platform read. The query of `web_search` and the address of
      `fetch_page` can carry text of the chat out. The owner accepts this risk for reads.
      Writes and sends keep the card.
    - **Fences.** `test_perm_read_grant_wide.py` (new), `test_perm_read_grant.py`,
      `test_delegation_no_egress.py`, `test_pack_guards.py` and
      `test_forward_store_write_guard.py`.

36. **The mail pack joins a run that holds a connected system** (task 6023, owner order of
    2026-12-10). It completes items 34 and 35. Those items let a connected system join after
    mail. They missed the other direction: `load_skill_tools` refused the mail pack beside a
    tool of an MCP server or of an API connection (`tool_packs.load_refused`, reason
    `beside_mcp`). Item 36 is BUILT under the same flag, `PERM_READ_GRANT_ORGS`. With the
    flag off, the refusal stays, byte for byte.
    - **The rule.** `tool_packs.mail_joins_connected` is the one test. The flag names the org
      of the run, a verified member started the run, and a person watches it
      (`egress.member_watches_run`). Then a load of the mail pack and a found mail tool
      join the run (`_beside_mcp`). The catalog line of the pack drops its note. The plan of
      the loader no longer keeps the email specialist because of a server.
    - **What marks the chat.** `_tool_injection._pack_call` marks the chat before each mail
      tool that can bring outside text. It marks in the same way for a pack that loaded late.
      So a late join skips no mark.
    - **The write guard.** After the mark, each write of a connected system asks the member's
      card (step 3a of `decide()`). A mail send is held or shows its own card. A platform
      tool that reaches outside asks the card, and a store write is refused. These are the
      rules of a chat that read mail before the run.
    - **A run that starts with the mail pack.** A pack that the model loads stays for the
      next turns, so the next turn starts with it. Such a run keeps each server whole
      (`_tool_injection._mail_servers_open`, `McpServer.after_mail`). The gate counts each
      call of the server as a call after an untrusted answer, also before a mail tool ran
      (`_maf_mcp.server_after_mail`). The page facts of the mail app can name the subject
      of a mail in such a run, with no mark on the chat. So a proven read shows no card.
      Each other tool asks the card. A server set to "always confirm" asks for each call.
      The note `EGRESS_HOLD_READS_NOTE` says that such a tool asks the card.
    - **Accepted risk of this direction.** A hostile connected system can make the model load
      the mail pack and pass mail text into an argument of a read. On main before this item,
      it could already do that through the email specialist.
    - **The reads at the start of a run.** A run that holds the mail pack gets the Salesforce
      mirror tools and `data_query` too, because each one only reads.
    - **Reads that stay held.** The email agent's own run. A child run of a chat that read
      mail gets no connected system. A skill that needs a mail pack and a server tool. The
      search of past chats drops a chat that read mail. `data_fetch` refuses in such a chat,
      because a dataset keeps a copy (`datasets.md` §4.4). A covered run and a run with no
      member do not change. Item 38 gives the rule of a WhatsApp turn.
    - **Fences.** `test_read_join_connected.py` (new) and `test_read_hold_sites.py` (new).
      The second one lists each place that acts on outside text. A new one fails until its
      author says that it holds no read.

37. **A generic tool gets the class of each operation** (task 6229, owner, 2026-12-12). It
    amends item 34. A server such as Shaurrya lists `call_operation`, which the server marks
    destructive. About 900 operations hide behind its `operation_id`, and most of them read.
    So each read asked a card after mail. Item 37 is BUILT, and PR 1 of 2 holds it. It uses
    the flag of item 34, `PERM_READ_GRANT_ORGS`.
    - **The rule.** The remote tool name must be `call_operation`. The argument
      `operation_id` must be a plain string of 200 characters or fewer. The same server must
      list `describe_operation` with hints that show a read. The gate then asks that tool
      about this operation (`mcp_op_class.OpClassifier`). It waits 10 seconds at most. Any
      other call has no class, and the card asks as before.
    - **The answer.** A real JSON `writes` decides. Without it, the method decides: GET and
      HEAD read, and each other method writes. An answer that nobody can read, an error and a
      timeout give no class, so the card asks. Redis keeps `read` and `write` for one hour.
      A changed server URL misses the cache. The log line `mcp.op_class` never holds the
      summary.
    - **The decision.** The gate passes the fact `mcp_op_class`. `decide()` counts only the
      exact string `read`, in step 3a, with the same facts as a read of item 34. "Always
      confirm", a run with no member and the flag off keep the card.
    - **The card.** It never says "destructive". A read adds no sentence. Each other call
      says "This can change data in <app>." before the server line. The summary of the
      operation replaces the generic description.
    - **Fences.** `test_mcp_op_class.py` (new), `test_perm_read_grant.py` and
      `test_maf_mcp_confirm.py`.

38. **On WhatsApp, mail and a connected system read together** (task 6815, owner,
    2026-12-27). It amends items 34 and 36. The owner chose: "Yes, the same rule as the web
    chat: reads work together, and changes stay blocked." Item 38 is BUILT under the flag of
    item 34, `PERM_READ_GRANT_ORGS`. With the flag off, nothing changes. The snapshot of
    production of 2026-12-15 has that flag on for every org. So the release that carries item
    38 turns the reads on, with no flip.
    - **The rule.** `egress.own_whatsapp_reads` is the one test. The WhatsApp profile is open
      for the org of the run. The thread is the member's own, which `bot_run` reads from the
      server (`WhatsAppRun.own_thread`). The run verified the member, a person started it, and
      it is no batch thread. A fault reads as no.
    - **What it opens.** The mail pack loads beside a system (`mail_joins_connected`). A turn
      that holds mail keeps its MCP servers and its API tools (`_mail_servers_open`,
      `_api_mail_reads_open`). After a mail, a proven read of a system runs.
    - **What stays blocked.** Each change of a connected system, also when a mail asks for it.
      WhatsApp shows no card, so the gate refuses the call and parks nothing. The gate passes
      a fact of its own, `mcp_own_whatsapp`, and only step 3a reads it. The member fact of the
      web chat would run a write with no card. One exception is the rule of the web chat too:
      when an admin ticked that the key of a server can only read, each of its calls runs.
    - **What does not run on WhatsApp.** A server set to "always confirm" stays refused. A
      generic operation (item 37) stays refused, as it is there before a mail. A platform tool
      that reaches outside keeps its own rule after a mail.
    - **Needs.** `WHATSAPP_ASSISTANT_NATIVE_UI` on, because the rule reads the WhatsApp
      profile. Without it, the turn keeps the rule of before.
    - **Accepted risk.** The risk of item 34 comes to WhatsApp: a mail can steer the arguments
      of a read, and the server receives them.
    - **Fences.** `tests/unit/test_whatsapp_reads_join.py` and
      `test_wac_native_ui.py::test_a_thread_that_became_a_room_is_not_the_members_own`.

**The pinned client.** `outbound_guard.mcp_client(url)` runs `check_url`. Then it sends each
request to the address that the check resolved, with the host name as SNI. It allows `https` on
port 443 only. It sets `follow_redirects=False` and `trust_env=False`.

The client refuses a 3xx answer and a request to another origin. The default client of MAF follows redirects
(`agent_framework/_mcp.py`), so the injection always passes this client.

**Non-goals.**

- Metorite refuses stdio everywhere (D85). Nothing builds an `MCPStdioTool`. `POST /mcp` and
  `/mcp/test` answer 422 for stdio. Both injection paths drop a stdio row and log
  `mcp.stdio_refused`.
- A repo-declared `.mcp.json` does not reach a MAF agent in v1. It reaches the Copilot path
  only, as before, and its stdio entries are dropped there too.
- A registry row never reaches a Copilot agent (item 10).
- `CapabilitySpec.mcp_servers` (`manifest.py`) is not read in v1.
- The move of the MCP rows into `integration_connections` stays in IN-4.
- The encryption of the stored headers stays in IN-4.

**Acceptance.** Each item has a fence test that failed first.

| # | Acceptance | Fence |
|---|---|---|
| A1 | With the flag OFF, a native agent gets no MCP tool. The Copilot path changes only by the stdio drop and the org filter. | `test_maf_mcp_injection.py` |
| A2 | With the flag ON for org A, and enabled rows in A and in B, a run in A carries one tool, from the row of A. An `organization_id` in the payload changes nothing. R8, two orgs. | `test_maf_mcp_org_scope_r8.py` |
| A3 | With no org, the agent gets no tool and the run reads no row. | `test_maf_mcp_injection.py`, `test_maf_mcp_org_scope_r8.py` |
| A4 | A `no_egress` run gets no MCP tool. | `test_maf_mcp_injection.py` |
| A5 | A deny on `integrations:use:mcp-<name>` removes that server. | `test_maf_mcp_injection.py` |
| A6 | Before a socket opens, the guard refuses `127.0.0.1`, `169.254.169.254`, an RFC 1918 address, an `http` URL and a port that is not 443. It refuses a 3xx answer. The run continues without that server. | `test_mcp_outbound_pin.py` |
| A7 | No `MCPStdioTool(` call is in `apps/` or `packages/`. Stdio gets 422 at `POST /mcp`. Both paths drop a stdio row. | `test_no_mcp_stdio.py` |
| A8 | A header value never shows in a log line, on success, on a failed connect or on a refusal. | `test_maf_mcp_injection.py` |
| A9 | IN-D6. Orgs A and B register one name and get two rows. A registers it again and updates its row. A request with no tenant gets 4xx and writes no row. R8. | `test_mcp_register_r8.py` |
| A10 | The WS-43q done-when lists WS-8c, and the anchor of `maf_coding_engine.md` §15.2 is correct. | `test_maf_mcp_injection.py` |
| A11 | An unreachable server does not fail the run. The connections close when the run ends. | `test_maf_mcp_injection.py` |
| A12 | In a run with no member, the gate refuses a tool with `destructiveHint` true, `readOnlyHint` false, or no hints (item 33 amends: it waited for the card). A read-only tool that is not destructive runs at once. | `test_maf_mcp_confirm.py` |
| A13 | Approve runs the tool. Deny and a timeout return a refusal, and the tool never runs. | `test_maf_mcp_confirm.py` |
| A14 | A run with no member refuses a tool that does not say read-only. A run with no card channel refuses a tool that needs a card. Neither shows a card. | `test_maf_mcp_confirm.py` |
| A15 | A WhatsApp run refuses a tool that needs a card, and parks nothing. A member's WhatsApp run still refuses a tool that does not say read-only (item 33). | `test_maf_mcp_confirm.py::test_a_member_whatsapp_run_still_refuses_a_write` |
| A16 | The card redacts sensitive arguments, shows every other argument whole, and labels the server's description. A call that the card cannot show whole is refused. | `test_maf_mcp_confirm.py` |
| A17 | Each attach logs `mcp.tool_annotations`. Item 33: a destructive tool on the real `run_agent_stream` of a member runs with no card, and `permission.decision` logs `mcp_member_run`. | `test_maf_mcp_confirm.py` |
| A18 | A later `tools/list` cannot relax a tool, and each change of hints is logged. | `test_maf_mcp_confirm.py` |
| A19 | A stream that does not declare `shows_cards=True` refuses each card, and every caller of `run_agent_stream` declares it. | `test_maf_mcp_confirm.py` |
| A20 | A tool name cannot spoof the hint line. Names are escaped and capped at 64. | `test_maf_mcp_confirm.py` |
| A21 | Redaction matches whole name parts and whole credential values, and the card names each value it hides. | `test_maf_mcp_confirm.py` |
| A22 | Arguments of a shape the gate cannot read refuse the call. | `test_maf_mcp_confirm.py` |
| A23 | At run start, the MCP schemas cost 1,500 tokens or fewer for each server, and 4,000 or fewer in total. The fixture has 8 servers, and one of them has 128 tools. | `test_maf_mcp_budget.py` |
| A24 | A list call returns, for each tool, the name, one line of 80 characters or fewer, and `read_only`. It returns no `parameters`. | `test_maf_mcp_budget.py` |
| A25 | A loaded tool keeps its gate rule: a member's run calls it with no card, a run with no member refuses a write, and an always-confirm server asks the card (item 33). A loaded read-only tool runs at once. List and load show no card. | `test_maf_mcp_budget.py` |
| A26 | A loader is egress. `_from_mcp` answers true for it, and `WithholdEgressTools` withholds it. | `test_maf_mcp_budget.py` |
| A27 | A server with a 129th tool is left out, and so is a 9th server. Each case logs its event. | `test_maf_mcp_budget.py` |
| A28 | With `ExperimentalWarning` set to error, the attach succeeds and the run goes on. | `test_maf_mcp_budget.py` |
| A29 | A contract test pins the MAF API of items 22 to 27: the two constructor arguments, the read of the attribute in `functions`, the three loader names, the signature of `_list_progressive_mcp_tools`, `_functions` and `_progressive_loader_functions`. A MAF upgrade that changes one of them fails loud. | `test_maf_mcp_budget.py` |
| A30 | A hidden tool whose name clashes with a platform tool leaves its server out. | `test_maf_mcp_budget.py` |
| A31 | With `always_confirm` true, a tool with `readOnlyHint` true and `destructiveHint` false waits for the card. Approve runs it and Deny refuses it, on the gate and on the real `run_agent_stream` with a FastMCP server. With the switch off or the key missing, that tool runs with no card. | `test_maf_mcp_confirm.py` |
| A32 | A new server is NOT set to always confirm (item 33 amends). A row with no key and a moved `mcp_servers` row read as false. R8. | `test_mcp_always_confirm_r8.py` |
| A33 | `PATCH /integrations/mcp/{name}` flips the switch and keeps the headers, and writes one audit event. A re-POST with the switch off writes one audit event with no header in it. A string value gets 422. A member without `integrations:manage` gets 403. Another org's name is 404. R8, two orgs, the app role. | `test_mcp_always_confirm_r8.py` |
| A34 | `GET /integrations/mcp` and the read model return the flag, and no header value reaches a response or a log line. The console toggle is off for a new server (item 33), and it sends `always_confirm`. | `test_mcp_always_confirm_r8.py`, `alwaysConfirm.test.ts` |
| A35 | With `read_only_key` true, a tool with `destructiveHint` true runs with no card, on the gate and on the real `run_agent_stream` with a FastMCP server. It runs in a run with no member too. Each attach logs `mcp.attached` with `read_only_key`. With the switch off, A12 to A14 hold. | `test_maf_mcp_confirm.py` |
| A36 | With both switches true on a row, every tool waits for the card. After an untrusted answer, a tool of a read-only-key server still waits for the card. The list loader shows `read_only` true for each tool of a read-only-key server. | `test_maf_mcp_confirm.py`, `test_maf_mcp_budget.py` |
| A37 | `PATCH` sets the switch, keeps the headers, and writes one audit event. A body with both switches true gets 422, and so does a string value. `PATCH {"read_only_key": true}` on a row with `always_confirm` true gets 422, and so does a PATCH on an OAuth row. `PATCH {"always_confirm": true}` on a row with `read_only_key` true gets 422. On a row with both stored true, `PATCH {"always_confirm": false}` leaves the key off. A body with only `always_confirm` behaves as A33. A re-POST with no `read_only_key` turns it off, and its audit event records both flags. A member without `integrations:manage` gets 403. Another org's name is 404. A new server reads as false. R8, two orgs, the app role. | `test_mcp_read_only_key_r8.py` |
| A38 | `GET /integrations/mcp` and the read model return the flag. The console tick sends `read_only_key`, and a tick of one switch clears the other. | `test_mcp_read_only_key_r8.py`, `alwaysConfirm.test.ts` |
| A39 | Item 33. In a verified member's run in Metorite, each MCP tool runs with no card, whatever its hints say. Only a real `True` member fact counts. Always confirm and an untrusted answer still ask the card. A function of no known server still asks. A run with no member, a body's claim of a member, a run inside `no_person_scope` (such as `POST /agent/run/async`), and a WhatsApp run still refuse a tool that does not say read-only. | `test_maf_mcp_confirm.py` |

This ticket inverts the flag-OFF test of `test_mcp_servers_org_scope.py`. With `ACB_GRAPH_TENANT_BIND`
off, the Copilot path reads the rows of the run's org only.

**Verify.**

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_maf_mcp_injection.py tests/unit/test_maf_mcp_org_scope_r8.py \
      tests/unit/test_mcp_outbound_pin.py tests/unit/test_no_mcp_stdio.py \
      tests/unit/test_mcp_register_r8.py tests/unit/test_mcp_servers_org_scope.py \
      tests/unit/test_maf_mcp_confirm.py tests/unit/test_mcp_always_confirm_r8.py \
      tests/unit/test_mcp_read_only_key_r8.py -v -rs

No R8 suite may skip.

The second review added `test_maf_mcp_lifecycle.py`: a slow connect, endless paging, the
tool cap, a Stop during the attach, a slow session DELETE, the total close cap, and a 40 s
DELETE through the real run.

**Left open.** Nothing from H-299 or H-300. Items 13 to 17 close H-299 (the card), and item 31
closes H-300 (the switch).

**Done when** the fences above pass with no skip. Then a native MAF agent in an allowed org
shows the tools of the server of its org. The production flip of `MAF_MCP_ORGS` is gate
`enforcement-flip`. The flip names the org and the box.

**WS-8d — enforce `validate()` / `warnings()` at registration. AGENT-SAFE.** Done when agent
registration calls `AgentManifest.from_config(...).validate()` and `.warnings()`, logs each
problem with the agent name, and a test asserts a config with `instancing: "team"` and no
`sharing.team` produces a recorded problem while all six real `apps/agents/*/config.json`
files produce `validate() == []`. Report-and-continue only; raising is a separate decision.
**Second half — retire the duplicate tool-surface computation:**
`_tool_injection._resolve_injected_scope` (`_tool_injection.py:183`) and
`AgentManifest.resolve_tool_surface` (`manifest.py:263`) compute the same thing, and
`test_agent_manifest.py` already asserts they agree. Done when one of them delegates to the
other (the manifest is the intended owner) and that equivalence test still passes — closing
row 3 of §12.3.

**WS-8e — the `agent_defs` schema. AGENT-SAFE.** Done when a migration (next free number,
found by listing `infra/postgres/` at build time — **never** copied from a doc) creates
`agent_defs`, `agent_def_versions` and `agent_def_grants` as §5 specifies, `schema.generated.sql`
is regenerated, and a test asserts the three tables exist with the `UNIQUE (agent_id, version)`
and `PRIMARY KEY (agent_id, subject)` constraints.

**WS-8f — derive `dynamic_agents` from `agent_defs` + backfill the six. AGENT-SAFE.** Done
when every row in `dynamic_agents` for a first-party agent is projected from an `agent_defs`
row, `GET /agents` returns the same six agents with the same names before and after, and a
test asserts the projection is idempotent (running the backfill twice changes nothing).
**Also closes §12.3 row 7:** the hardcoded `agent_name in ("orchestrator", "default")` branch
at `gateway/routes/workspace.py:220` is replaced by a property of the resolved registry row
(does this agent have a clone directory?) rather than a literal name list. Depends on WS-8e.

**WS-8g — the memory compartment key comes from the manifest. OWNER-GATE.** Today
`acb_memory/compartments.py:160` computes `scope_key(agent=agent_name)` → `agent:<name>` with
no instance suffix, while `AgentManifest.memory_scope()` (`manifest.py:248`) computes
`agent:<slug>#<instance>` and has zero callers. Flipping the computation is **not** a no-op:
`email-assistant` and `whatsapp-assistant` declare `instancing: "personal"`, so their
compartment moves from `agent:email-assistant` to `agent:email-assistant#u:<email>` and every
fact already written under the old key becomes unreachable. **The gate is the owner choosing
between migrating those rows, dual-reading during a window, or leaving those two agents
shared.** Done when the decision is recorded here, the flip is implemented behind it, and a
test asserts a `shared` agent's key is byte-identical to today's.

**WS-8h — room eligibility comes from `sharing.shareable`. AGENT-SAFE.** Nothing in the repo
reads `shareable` today, so this adds a gate where there is none. Done when the "share this
session" affordance is enabled only for an agent whose manifest returns
`is_shareable() == True`, a test asserts a `personal`-instanced agent with `shareable: false`
(i.e. `email-assistant`, `whatsapp-assistant`) is refused, and a test asserts a `shared`
agent is allowed.

**WS-8o — the own tool scope does nothing for a native MAF agent. AGENT-SAFE.** No migration
and no flag. `_apply_own_tool_scope` filters `tools` and `_tools`. MAF 1.19 keeps the tools in
`default_options["tools"]`.

The scope of each agent is its built tools. A narrowing is an owner decision. Scope, fences and
verification: `email_app_master_plan.md` §10.4.14. ✅ Merged #688 (2026-10-06).

#### B — one builder

**WS-8i — migrate `task-manager` onto `build_declarative_agent`. AGENT-SAFE. ⏸ Parked by D86, 2026-10-03, and ▶ restarted by D92, 2026-10-07** (`maf_coding_engine.md` §16, §17). The builder
already exists (`orchestrator/declarative.py`) and
`tests/unit/test_declarative_builder.py` already asserts the 29 callables `skill-task-gtd`
exports are exactly the 29 tools `agent-task-manager/agents.py` assembles by hand. **Do not
rewrite the builder.** Done when `agent-task-manager/agents.py` no longer imports
`agent_framework_github_copilot`, the agent is built by `build_declarative_agent` from its
manifest, `test_declarative_builder.py` still passes, and a test asserts the resulting tool
list equals the pre-migration list. Blocked on the design question §12.4 records: the drifted
agents' dependence on Copilot-native file tools (`code_tools.py:17`).

**WS-8j — migrate `apis-config` onto `build_declarative_agent`. AGENT-SAFE.** Same done-when,
same blocker. Sequence after WS-8i so the first migration carries the risk alone.

> **Update 2026-10-03:** WS-8j's first clause is met. `agent-apis-config/agents.py` does not
> import `agent_framework_github_copilot` now, and it builds a hand-written MAF `Agent`
> (§11.3.1). Its `build_declarative_agent` clause stays open. The move also answers the
> file-tool blocker for apis-config. Its writes now go through `write_artifact`, which mirrors
> to the store.

> **H-215 blocks WS-8i.** A MAF task-manager loses the tool results of the turn before, and
> the confirm step of task-manager needs them. So it stays a Copilot agent for now.
>
> ⚠️ **Added 2026-10-03 (D84): WS-8i waits on a production soak.** WS-43t1 and WS-43t2
> (`maf_coding_engine.md` §15.9) fix H-215. WS-8i may go live only after
> `MAF_NATIVE_SESSIONS` has stayed ON in production for one week (WS43-G13). A merge of
> WS-43t2 is not enough. The live two-turn probe on task-manager belongs to WS-8i.

#### A1 — one runtime

**WS-8m — close the orchestrator's memory gap (§11.1.2). AGENT-SAFE, but owned by WS-15/D4 —
check the board before starting.** Done when `/copilot/chat`'s memory injection reads the same
compartments as `/agent/run/stream` (user + room + prefs + agent + org + Graphiti) and a test
asserts both paths request the same scope-key set for the same run. This is A1's only
remaining functional blocker; `think_mode` is already ported (§11.1.1).

**WS-8k — retire the `/copilot/chat` backend. AGENT-SAFE after WS-8m.** Done when
`main.py:569`'s `/copilot/chat` handler is deleted, the orchestrator runs through
`run_agent_stream()` via `apps/agents/agent-orchestrator/agents.py` (the 24-line wrapper
written for exactly this), `grep -rn "copilot/chat" apps/` returns nothing outside comments,
and `_apply_thinking_mode` is deleted from `main.py` (its own docstring says *"it disappears
with `/copilot/chat`"*). **Large blast radius — this is the primary chat surface.**

**WS-8l — delete the frontend orchestrator branch. AGENT-SAFE after WS-8k.** Done when
`grep -rn "isOrchestrator" workbench/control_plane/src/` returns nothing, `AgentChat.tsx:336-337`'s
`effectiveRuntime` ternary is gone, the two UI consumers at `:1914` and `:1946` are resolved,
and `npx tsc --noEmit` + the vitest suite are clean.

#### C — Agent Workshop

**WS-8n — specify the Agent Workshop before building it. AGENT-SAFE (a spec, not a build).**
Phase C's entire content in this document is one phase-table row and the §10 lifecycle
diagram. Nothing is dispatchable from that. Done when this spec (or a child spec under
`project-docs/specs/`) carries: the `/build/agents` route inventory, the describe-to-create
conversation contract, the draft→validate→eval→publish→rollback state machine mapped onto
`agent_defs.status` / `live_version`, who may publish (§13 Q2), and per-slice acceptance —
each stated the way the App Workshop's `docs/app-workshop/README.md` states its own, since
that is the precedent §5 says to copy exactly. **Do not open `/build/agents` until §13 Q2 is
answered and WS-3's `tool_scope` deny-by-default has landed** — the Workshop is precisely the
surface that lets a non-engineer create an agent with an absent `tool_scope`, which
`manifest.py:359` already flags as a privilege grant nobody made.

### 12.3 Acceptance for Phase A

The previous wording was an **unbounded universal negative** — *"…no compartment key, blob
instance, tool surface, permission handler, or room eligibility is computed from a hardcoded
agent name anywhere in the codebase"* — which no implementer can ever prove. It is replaced by
this enumeration. Phase A is accepted when **every row is Yes**, each demonstrated by the
named assertion.

| # | Derivation | Site that owns it today | Manifest accessor that should own it | State (2026-08-03) | Ticket |
|---|---|---|---|---|---|
| 1 | Blob / workspace instance | `executor.py:917-937`; `gateway/routes/workspace.py:247-256` | `instance_key()` | ✅ **already manifest-derived** | — |
| 2 | Memory compartment key | `acb_memory/compartments.py:160` (`scope_key(agent=agent_name)`) | `memory_scope()` | ❌ bare agent name | WS-8g |
| 3 | Injected tool surface | `_tool_injection.py:183` (`_resolve_injected_scope`) | `resolve_tool_surface()` | ❌ two implementations, asserted equal by `test_agent_manifest.py`, neither retired | WS-8d |
| 4 | Isolation tier | `manifest.py:277`, log field only (`declarative.py:210`) | `isolation_tier()` | ❌ not consulted by any isolation decision | WS-3 owns the ladder; this spec owns the derivation |
| 5 | Room / share eligibility | *nothing* | `is_shareable()` | ❌ not computed anywhere | WS-8h |
| 6 | Permission handler | `executor.py:634, 2485, 3011, 3909, 4444` | `permissions.mode` (§6) | ⚠️ **not name-keyed** — the guard probes `_permission_handler is None`, a Copilot-capability test. Correct as-is; listed so nobody "fixes" it. | — |
| 7 | Workspace fallback | `gateway/routes/workspace.py:220` — `agent_name in ("orchestrator", "default")` | — | ❌ a genuine hardcoded-name branch | WS-8f |
| 8 | Runtime | `config.json` `runtime`, unchecked; `executor.py:2452` detects by capability instead | validated constant (§11.2) | ❌ decorative | WS-8a |

**Done-when for the phase:** rows 2, 3, 5, 7 and 8 flip to Yes, each with the test its ticket
names, and `python -m pytest tests/unit/test_agent_manifest.py tests/unit/test_declarative_builder.py tests/unit/test_agent_paths.py -q`
stays green.

### 12.4 Verification

```bash
python -m pytest tests/unit/test_agent_manifest.py tests/unit/test_declarative_builder.py tests/unit/test_agent_paths.py -q
```

Real result on 2026-08-03, `ws-0-truth-pass-six-rows` @ `2ccff9e0`:

```
........................................................................ [ 92%]
......                                                                   [100%]
78 passed in 2.47s
```

(`test_agent_manifest.py` + `test_declarative_builder.py` alone: `62 passed in 1.53s`.)

These suites are the regression floor for every ticket in §12.2 — they assert that the
manifest's derived values **already equal** what the platform computes today, which is what
makes each flip in §12.3 provable rather than hopeful. Any ticket that changes a derivation
must keep them green or state in its PR which assertion it intentionally changed and why.

Open design questions a ticket must not silently decide:

- **The drifted agents' dependence on Copilot-native file tools** (`code_tools.py:17` notes
  those bypass the durability mirror and are specially handled). Blocks WS-8i/WS-8j.
- **§13 Q1** — where a declarative agent's KB lives. Blocks D and E.
- **§13 Q2** — who may publish. Blocks WS-8n.

### 12.5 Out of this row's orbit

**The `dynamic_agents` sharing columns (`instancing` / `visibility` / `team_ref` /
`memory_mode` / `shareable`) are not this spec's work.** `schema.generated.sql:1853` shows
`dynamic_agents` with 13 columns and none of those five;
`docs/multiplayer/agent-kinds.md:148-151` already reassigns that migration to
`department_centers.md` Phase C / **WS-14**, and that reassignment is correct. Because
instancing already ships from `config.json` via `AgentManifest.instance_key()` (§12.1),
**WS-14 is not blocked on this spec's Phase A.**

---

## 13. Open questions

1. **Where does a declarative agent's KB live?** `agent_kb_source` rows next to `agent_defs`
   (editable in-platform, consistent with the rest of the model) or files in the monorepo
   (diffable in Git)? In-platform is more consistent; Git is more reviewable. Probably
   in-platform with an export, since the reviewer for a pricing playbook is not an engineer.
2. **Who may publish?** Publishing changes what an agent does for everyone who uses it.
   Owner-only is too narrow for a team agent, org-wide is too broad. Likely mirrors
   `agent_def_grants` with a separate `can_publish` bit.
3. **Can a declarative agent be forked to a code agent?** Almost certainly needed — someone
   hits the ceiling of the manifest. Export a scaffolded `agents.py` from the manifest and
   flip `kind`, one-way.
4. ~~**Do declarative agents need a sandbox at all?**~~ **Answered — and the answer is yes,
   sometimes.** The premise was wrong: `_resolve_injected_scope` returns `None` when
   `tool_scope` is absent, meaning *inject everything*, which includes `code_task` and
   `run_script`. A declarative agent with shell is as dangerous as a code agent. Isolation is
   tiered by the **resolved tool surface**, not by agent class — see
   `agent_platform_hardening_2026-07.md` Part 1, which
   also flips the `tool_scope` default to deny.
5. **Does a `personal` agent get a per-user KB?** The base KB is shared by construction. But
   "my own documents this agent should always know" is the natural request after a week of
   use — hence `instance` on `agent_kb_chunk` (§7). Needs a UI and a budget rule.
6. **Manifest versioning.** `schema_version` is in the manifest; with six agents, fail-and-fix
   on a schema change is safer than auto-migration. That flips somewhere around fifty.

Question 4 is worth answering early — if declarative agents don't need container isolation,
the sandboxing roadmap shrinks to the two code agents plus the mutation sandbox.

## Board record (2026-08-09) — moved from work_plan.md §2

> Moved here in the 2026-08-09 consolidation (work_plan.md D18): board rows now
> carry state + gates only. The narrative below is preserved verbatim from the
> final long-form row; the dated corrections after it win where they conflict.

### WS-8 — **Agent architecture A0→C** (single runtime, manifests + `agent_defs`, generic declarative builder, Agent Workshop describe-to-create)
**State cell (as of the move):** 🟡
**Narrative (verbatim):** A0's `approve_all` half done 2026-07-26. ~~"three states in one doc, see §5"~~ **repaired 2026-08-03** — §5 doc-remediation item 14 is closed (one A0 status; the F/G dependency split is written). **~60% of Phases A+B is unwired substrate — read §12.1 before dispatching anything from this row**, or an implementer will rebuild `manifest.py` / `declarative.py`, both of which are complete, documented and tested with zero production callers. ~~"Phase A unblocks D3's long-term form"~~ **struck — verified false in the direction that matters:** `config.json`-based instancing already ships via `AgentManifest.instance_key()` (`manifest.py:235`, live at `executor.py:917-937` and `routes/workspace.py:247-256`, with a `sharing` block on all six first-party agents), so **WS-14 is NOT waiting on WS-8 Phase A** (§12.5). D7's MAF-side MCP gap is now a ticket here — **WS-8c**.

**Corrections applied 2026-08-09:** current as moved.
