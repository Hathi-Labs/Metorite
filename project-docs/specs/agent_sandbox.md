# Agent sandbox — build the tool that does not exist yet

<!-- ste-tier: strict -->

- **Status:** ACTIVE, 2026-10-27. Task 6028 (2026-12-10) changed
  `build_tool`: §12.4 decision 17. SBX-12a is merged dark (task 3427, PR
  4158, `3115e58c83`, 2026-12-09, §12.12). SBX-12b1 is merged dark (task
  4888, docs PR 4209 and code PR 4251, `668e5bc84a`, 2026-12-10). The
  setting `user_tool_repair_writes` keeps it off. SBX-12c (task 4889) is
  merged dark (PR 4280, `de5c88c9b1`). The owner answered q1a, q2a, q3a, q4a
  and q5a (2026-12-10, answer `f65387c5`, §12.12). The setting
  `user_tool_repair_others` keeps it off. SBX-12d (task 6010) is built dark
  in its pull request, with no migration. The route
  `DELETE /studio/packages/{id}/pin` lets a member remove their own pin.
  SBX-5c2b is merged dark (task 4567, PR 4175, `851161116d`, 2026-12-10,
  §12.6 decision 9). The owner decided B3 part (b)
  as option b1 (answer 67ded74d, 2026-12-09). The first run of a new write
  tool is dry, and each write asks on a card in `run_tool`. SBX-5c2b has no
  flag of its own. The build of a write tool opens wherever the `build_tool`
  switches are on. So §12.11 decision 7 needs the new card words (O5) first.
  SBX-2d (task 3993) is merged dark (PR 4145, `d53b5a4937`). The owner
  approved its seven decisions (answer `4fc938df`). SBX-2b is split
  (2026-12-11, task 3991, §12.2). SBX-2b-1 reads the member's own mail
  through the four CRM timelines. It is built dark (task 6104, 2026-12-11),
  with no migration and no flag flip. SBX-2b-2
  (the Email rows) is deferred and needs a new owner decision. SBX-2c
  (Calendar) waits for CE-10i-1 to CE-10i-4. The owner answered on 2026-12-11 (answer
  `7fce21c2`).
  Task 5555 (2026-12-08, §0e): SBX-MULTI-1 is built dark on branch
  `sbx-multi-1`, and it is not merged. Behind `SANDBOX_IDLE_EVICT_ORGS`, a
  start removes the idle containers of another org on the remote box.
  Task 5546 (2026-12-08) adds seven packages
  to the image (§6.9) and the route for a missing package (§12.4 decision 12).
  It is built and not merged, and no box holds the new image yet.
  Task 5530 (2026-12-07) adds §12.4 decision
  12: a member's typed build ask gives a gap id. Task 5539 (2026-12-07) changes
  §12.4 decision 6: the host adds the hashes of the lock. It is built on branch
  `sbx-p3`, and it is not merged. Task 5563 (2026-12-07) adds the OSV rule to
  a build round. It is built on branch `sbx-p4`, and it is not merged. The box side of `aroh-sandbox-1` is scripted
  in `scripts/sandbox_box/` (task 5057, 2026-12-04, fence SBX-F34). Task 5399
  (2026-12-06) adds `prove_compute.sh`, the box proof of a `compute` run
  (§4.6). PR 3929 merged as `d4a096fefe`. Nobody has run it on the box yet,
  because no session can reach `aroh-sandbox-1` (read 2026-12-06). **D130** answers every owner call of §14,
  and takes each recommendation. **D187** amends the spec on 2026-11-07
  (§0a): a user tool is an AI Studio package. **D224** sets the order of
  work on 2026-11-15 (§0b): chains of existing actions first, code last.
  **D227** (2026-11-19, §0c) opens SBX-9 to the beta orgs, and rung 6a′ runs compute first.
  SBX-8, SBX-15a, SBX-18 and SBX-19 are built dark (2026-11-19), and SBX-15c
  too (merged 2026-11-26). SBX-1a is built dark and merged (2026-11-26,
  task 3800, `2c3f6ae0c`), behind `user_tool_find_enabled`. SBX-1b is
  built dark and merged (2026-11-26, task 3984, `ab2928139`).
  SBX-2 is built dark and merged (2026-11-26, §12.2, `209884bac`): only tests
  mint, and `SANDBOX_DOOR_ORGS` is empty. SBX-13 is built and merged
  (2026-11-26, §12.3, `0dc23db0f`). SBX-4a (task 3803) is merged dark
  (PR 2862, `527025658`). §12.4
  holds the spec of SBX-4b (task 3986). Parts (a), (b) and (c) of SBX-4b1 are
  built dark and merged (2026-11-27, task 3986, `ae5b37cde`): the door
  refusal counter, `user_tool_runs` (migration 506) and the reserved agent
  names. The step engine of SBX-4b1 is merged dark (2026-11-28, task 3986,
  PR 2961, `c3b6b6141`). SBX-4b2 (task 4049) is merged dark (2026-11-28,
  PR 2972, `c53cf6fde`). §12.6 holds the spec of SBX-5 (task 3804). §12.5 holds the spec of
  SBX-3 (task 3802), with the owner answers of 2026-11-27.
  SBX-3a is merged dark (task 3802, `8b249bbb7`). SBX-3b (task 4084) is
  merged dark (PR 2935, `be49e45e9`). SBX-5a is merged dark (2026-11-29,
  task 3804, PR 2982, `541b395f37`, migration 534). SBX-5b1 to SBX-5b4 are
  merged dark, and SBX-5c1 is merged dark (task 4232, PR 3184, `6077e312b`).
  SBX-5c2 is in two parts (task 4567). SBX-5c2a is merged dark (PR 4140,
  `3b27ebcc79`, 2026-12-09): the dry batch of B3 part (a). SBX-5c2b is merged
  dark (PR 4175, `851161116d`, 2026-12-10): B3 part (b), decided as option b1
  (owner answer 67ded74d). §12.7 holds the
  spec of SBX-6 (task 3805). SBX-6a (task 4799) is merged dark (PR 3380,
  `62d6b53a1`): `tools_enabled` and `user_tool_disabled_orgs`. SBX-6b (task
  4800) is merged dark (PR 3411, `fe4a63e52`). It holds
  `runnable_tool_files` and `user_tool_share_orgs`. SBX-6c (task 4801) is
  merged dark (PR 3502, `7767fe161a`). It holds the refusal
  `approval_required` and `tool_version_for_review`. SBX-6d (task 4802) is
  merged dark (PR 3740, `50354da1b0`, 2026-12-05): the approver screen of a
  tool version, the fence SBX-F14 and `docs/agent_sandbox.md`. The SBX-1
  audit (2026-11-26, §12.1) splits SBX-1 into SBX-1a and SBX-1b.
  **D233** (2026-11-26, §0d) unpauses AI Studio, and adds the build in the same
  chat turn (SBX-20, SBX-21). SBX-20a (task 3981, 2026-12-01) is built,
  with no flag and no migration: a long `build_tool` or `run_tool` call
  sends one hold beat each minute, so the idle watchdog of the native run
  does not stop it. The Tier 2 shim does not cut it either
  (`chat_run_continuity.md` §4.11). The rest of SBX-20 is not built.
  SBX-21a is merged dark (PR 3434), and SBX-21b is merged dark (PR 3673).
  SBX-21c is built dark on a branch (2026-12-04, §12.11).
  Task 5354 is built on branch `sbx-capscrub` (2026-12-05). The output cap
  drops a token-like run at the cut. Each smoke puts `pkg/` back after it.
  `_revoke` retries `revoke_step` once (§6.3, §12.12 decision 4).
  §12.12 holds the spec of SBX-12, in SBX-12a (task 3427), SBX-12b (task
  4888) and SBX-12c (task 4889). SBX-12a and SBX-12b1 are merged dark.
  SBX-12c is merged dark (PR 4280, `de5c88c9b1`). Vijay decided its
  entry and its door 5xx signal in answer `38c0017b` (§12.12 decisions 1
  and 3). No flip on production is recorded (read 2026-11-26).
  SBX-7a (task 3806, §12.9) is built dark and merged (PR 3576). It adds
  Console migration 039 and the two doors of the sandbox meter. No key holds
  `sandbox_meter`, and nobody set a price. SBX-7b is merged dark (PR 3615,
  `97064485e1`). It puts `metered_step` at the three call sites. The setting
  `sandbox_meter_mode` keeps it off. SBX-7c (task 5511) adds the mode
  `included`. It merged dark (PR 3964, `d0e5149597`, 2026-12-07). The owner said that the sandbox is
  part of each subscription, so that mode runs each step with no Console call
  (§12.9 decision 9).
  Task 5399 is built dark and merged (2026-12-06, PR 3932, `231d284d48`). It
  sets the compute caps of the owner table of task 5428 (§12 row SBX-19,
  §4.6). `COMPUTE_RUN_ORGS` keeps it off. **The flip gate:** do not add an
  org to `COMPUTE_RUN_ORGS` until task 5429 merges. The owner can also
  accept the smaller bound of the spill store: 32 results and 8,000,000
  characters for each chat.
- **Verified against code on 2026-10-19** at `main` `daad004f9`. The anchors
  of D187 were read on 2026-11-07 at `main` `f2671c706`. The anchors of
  §12.6 were read on 2026-11-29 at `main` `a34cbfba83`. Re-verify every
  anchor at dispatch.
- **Board row:** **WS-TO**. Metorite task 810 is the umbrella of the SBX
  slices. Epic 3393 (WS-TOF, D224) orders the work with the Studio skill
  slices (§0b). The work extends the
  one sandbox broker of D83, so `maf_coding_engine.md` (WS-43) still owns the
  broker. Metorite task 1962 is SBX-0b, the D187 amendment.
- **Asked by:** the owner, 2026-10-18 and 2026-10-19, in chat. The owner
  asked whether the AI may write code for a function that no tool covers. The
  owner chose **"A full capable sandbox"**, and asked us to check
  `perplexityai/SPACE` for it. On 2026-11-06 the owner asked for repair,
  reuse and platform adoption, and accepted each recommendation on
  2026-11-07 (D187).
- **Owner tasks:** #234 to #242 in the Metorite project. §1 maps each one to
  a section.
- **Reads:** D12, D15, D16, D56, D58, D64, D83, D85, D86, D90, D93, D97,
  D99, D100, D126, D127, D139, D146, D147, D180, D187, D227, D233, R5 to R8.
- **Owns:**
  - tool-gap detection, and the tool lifecycle on the one Studio library
    (D187),
  - the run capability and the sandbox API door,
  - the build, smoke, run and repair steps of a user tool,
  - the review controls of a stored tool,
  - the choice of sandbox backend.
- **Does not own:**
  - the broker, the image, the egress proxy and the host rules
    (`maf_coding_engine.md`),
  - the package store and its versions (`ai_studio.md` A3 and A4, D187),
  - installs, scopes and promotion (`package_host.md`, D187),
  - the tool failure log (Metorite task 1793, `tool_failure_log.md`, D187),
  - the confirmation card (`projects_ai_chat.md` §5),
  - branch 0 and the route allowlists (`external_agent_access.md` §10.1),
  - credit prices (`credit_pricing.md`),
  - the box (`box_hardening.md`).

**Ids in this spec.** Every id carries the `SBX-` prefix (R2). The slices
are `SBX-0`, `SBX-0b` and `SBX-1` to `SBX-17` (D187). The fences are
`SBX-F1` and up, the owner gates `SBX-G1` and up, and the owner calls
`SBX-Q1` and up. The owner's approval records each accepted call as a
numbered entry in `work_plan.md` §3.

---

## 0a. Amendment, 2026-11-07 (D187)

**The owner's request, 2026-11-06, in chat.** The assistant builds a tool
from the chat when no tool exists. It repairs a tool that fails, and uses the
new version. Each created or repaired tool stays reusable in the
organization.

A useful tool can serve all of Metorite. This matters most when a built-in
tool fails, and the fix of one member could fix it for everyone. The owner
accepted each recommendation below on 2026-11-07: "go ahead with your
recommendation". `work_plan.md` §3 records it as D187.

### The five decisions

1. **A sandbox per chat thread, and short-lived (§6.2).** No member gets a
   sandbox of their own. The broker key stays (organization, `user-tool`,
   thread).
   - A tool version is an immutable stored copy. A container never holds a
     tool between runs.
   - Why: a sandbox that lives long gathers data, and an injected prompt
     could leave something behind in it. Idle containers cost CPU. Sharing
     works by a version, not by a machine.
2. **One library: a user tool is an AI Studio package (§7, §8).** Its code
   is a member-authored logic module (`ai_studio.md` B5), and the catalog
   serves it as an action.
   - So a tool gets the scopes of the package host and the promotion of the
     same install (`package_host.md` §6).
   - The tables `user_tools` and `user_tool_versions` go. A version is a row
     of `app_versions`, and its five files live in a new column of that row
     (§7.2).
   - Before any build, `find_tool` asks whether catalog actions can do the
     need with no code (§6.1).
   - A holder of `studio:publish` reads the code and approves one version
     before another member can run it (§8.1).
3. **Repair at three levels (§6.7).** Three signals start a repair, and one
   failed run gets at most 1 repair build.
   - (a) The member's own tool fails. The assistant builds the next version,
     runs it, and keeps it only if that run succeeds.
   - (b) An installed tool of another member fails. The same steps, and the
     new version runs for this member only.
   - (c) A built-in tool fails. The assistant never changes platform code at
     run time. It may build a private workaround, and it files the error to
     the tool failure log (task 1793).
4. **Platform adoption only through reviewed repo code (§6.8).**
   - A tool serves all of Metorite only as first-party code in the
     repository, after a PR and a review. A release then ships it as a
     `system` install.
   - Nobody copies a running tool from one organization into another. The
     source organization must consent, because the code is theirs.
   - Only counts cross tenants: runs, the success rate and the number of
     organizations with the same gap.
5. **Production on a dedicated sandbox box (§4.6).**
   - A separate small VPS runs the Docker backend of the broker under gVisor
     (`runsc`). Only a private network reaches it. The backend value is
     `docker-remote`.
   - Member data stays with the hosting provider that processes it today. No
     new processor joins.
   - The `e2b` backend stays the alternative, after a data processing
     agreement (D130.7). This amends D130.1 for production only. The dev
     stack keeps the local Docker backend.

### Building blocks, speed and order

- **Building blocks (§6.9).** The image holds 24 pinned Python packages, and
  nothing installs at run time. SBX-13 adds one door client to the image.
  The build runs on the one coding harness (D139, CA-14), and the model is a
  setting.
- **Speed (§6.10).** Reuse first, no install at run time, and one warm
  container for each thread.
- **The order (§12).** Phase 1 runs no code: SBX-1 as reshaped, and the
  spec of the tool failure log. Phase 2 builds the door, the build and the
  run on the dev stack. Phase 3 is production on the dedicated box, after
  the owner gates.

### What changes in this spec

The header, §0, §2, §3.1, §3.2, §4.4, §6.1 to §6.5, §7, §8, §9.2, §11, §12,
§13, §14 and §16 change. §4.6 and §6.7 to §6.10 are new. Each changed
paragraph carries "(D187)". Text with no mark stands as D130 left it.

---

## 0b. The order of work: tools on the fly (D224, 2026-11-15)

**The ask.** On 2026-11-15 the owner asked that the chat fix tools, and
build the tools that do not exist from the apps and integrations that it
has. The owner asked that these tools persist for a member and for the org,
and fit the tool loading that exists. Then the owner wrote "Go in the order
that you recommend". D224 records the order. Epic 3393 (WS-TOF) holds the
slices.

**The rule.** A chain of existing actions comes before code. Most missing
tools are a chain of actions that exist: read the CRM, find the contact,
draft the mail. D187 already tries a chain before it writes code (§6.1).
Code adds logic, not reach, because no provider token enters the sandbox
(§5.4). A chain needs no sandbox and no owner hardware gate.

### The ladder

Each rung ends in a demo on production (D211). The column "On main" was
read at `539221a29` on 2026-11-15. Re-verify it at dispatch.

| Rung | The demo (task) | On main | Slices (task) | Owner gate |
|---|---|---|---|---|
| 1. Save and reuse | A member does a three-step job and saves it. A new chat finds it from a plain sentence and runs it (3414) | F3 loads a skill pack. F6a (3160) built the save offer behind a build-time flag. Only Knowledge reaches the catalog: CRM, Projects, Email and Calendar give 0 rows. A skill matches on its exact name only. A skill pack adds rules, not tools | TOF-1a catalog coverage (3404). TOF-1b a skill brings its tools (3411). TOF-1c a match on the member's words (3412). TOF-1d the offer for each org (3413) | The offer flag, the HathiLabs org first |
| 2. The tool failure log | A tool error becomes one task with counts. A fix merges, and the next release closes it (3417) | Nothing. Task 1793 has no spec | TOF-2a the spec (3416), then the build (1793) | None |
| 3. Repair a saved skill | Mira shows why a skill broke, proposes version 2 and tries it with writes held. The member approves, and undo works (3420) | F7 undo exists. F4 tests and §7 step 6 "Improve" of `ai_studio.md` are not built | TOF-3b the F4 tests (3419). TOF-3a the repair (3418) | None |
| 4. Share with the org | A member shares a skill, an admin approves it, and the chat of another member uses it (3422) | `list_loadable` loads an `org` skill. No route sets `visibility`. The J2b slices approve app versions, not skills | TOF-4a share and approve (3421): 🔨 BUILT, dark (2026-11-18), `ai_studio.md` §14 J2c. TOF-4b the chat tool, the Needs row and the purge rule (3765): 🔨 BUILT, dark (2026-11-19), `ai_studio.md` §14 J2d | None |
| 5. Connected systems | A skill uses an approved MCP tool, then a Zoho action (3426) | MCP rows reach the catalog (B1b-2). `action_tool` gives None for an `mcp:` or `integration:` id. B1b-3 is built (migration 455). B1b-4 is in flight. The TOF-5a row is written, and TOF-5a-1 is built, dark (2026-11-18) | TOF-5a MCP actions (3423). TOF-5b integration actions (3424), after IN-3 (3176). TOF-5c a direct provider request (3425) | 3176 is OWNER-GATE. 3425 is a decision. `api_connections.md` D-API-2 asks to replace 3425 with a closed operation list, with no wait for IN-3 |
| 6. Sandbox code tools | The chat builds, runs and keeps a tool that no chain can do | No SBX code | SBX-1 to SBX-11 (umbrella 810). SBX-12 to SBX-17 (3427 to 3432) | SBX-G9 to SBX-G11 for production |

§12 named tasks 1980 to 1985 for SBX-12 to SBX-17. Those tasks never
existed on the board. Tasks 3427 to 3432 replace them.

The spec of the failure store of rung 2 is `tool_failure_log.md` (TOF-2a,
task 3416).

### Persistence and loading

- **Where a tool lives.** A saved skill is a `studio_skills` row with
  immutable `studio_skill_versions` rows, under FORCE RLS. A code tool is an
  `app_versions` row (§7.1). This adds no store.
- **Who can use it.** First the member who saved it. Then the whole org,
  after a holder of `studio:publish` approves one version (TOF-4a, SBX-Q3).
  Every org gets a tool only as first-party code, through a reviewed pull
  request (§6.8). Nothing copies from one org to another.
- **How it loads.** The one chat path: `_apply_tool_packs`, the F3 skill
  packs, then `find_tools` (D222). The chat loads a skill as it loads a
  code pack. This adds no loader.

### Two merges, DECIDED (D225)

The owner approved both on task 3394 on 2026-11-15. `work_plan.md` D225
records them.

1. **One finder.** D187 planned `find_tool` (§6.1). D222 plans `find_tools`
   (`one_assistant_context.md` §4.2.9). The chat has one tool, `find_tools`.
   On no match, it does the rest of §6.1. It checks the library and the
   catalog actions, and asks the one decide question. Then it writes the
   `tool_gaps` row. It says if a chain can do the job, or if a new tool is
   necessary. SBX-1 builds no second finder. The guards SBX-F7, SBX-F18 and
   SBX-F23 bind the no-match path. The SBX-1 audit decided how the path keeps
   the `tool_scope` gate (§12.1 decision 1).
2. **One failure store.** Task 1793 (the tool failure log) and IR-4 (issue
   reports, epic 475) each planned a store. Each grouped errors by
   fingerprint into one task. They have one store and one fingerprint now,
   and both write to it.
   TOF-2a (task 3416) writes its spec with IR-0 (task 555). D126 and SBX-Q8
   bind its consent rules.

### Out of scope

- How the chat sends a turn to an attached MCP server, the description of
  the server, and its `mcp.call` log line. WS-CSY owns them (epic 3390,
  `agent_architecture.md` §12.2).
- The tool search pilot (task 3190). On 2026-11-15 the model called
  `find_tools` on 0 of 3 Studio chats, because it took the pack loader. So
  TOF-1c matches a skill on the server, and rung 1 does not wait for the
  model to search.

---

## 0c. Amendment, 2026-11-19 (D227)

**The ask.** On 2026-11-19 (IST) the owner answered the question "Should I plan the
sandbox build by milestones, including the HathiLabs-only pilot on our own
machine?". The owner wrote:

```text
"Go ahead with your recommendations. Start with all of the accounts since all of our customers are pilots. All of them can test out. I hope you've taken proper consideration of the architecture to be the most robust possible when it comes down to this."
```

The recommendations were three. First, do not lift D85 on the production
gateway box. Second, build the real sandbox of this spec. Third, run an
optional pilot for the HathiLabs org on the home server. The agent reads the
owner's choice as every org in place of the pilot. `work_plan.md` §3 records
it as D227.

**The second ask.** Later on 2026-11-19 (IST), in the same chat, the owner wrote:

```text
"with the orchestrator for the entire CI/CD session running separately, you should prioritize getting the sandbox plan done because it will greatly improve the functionality of the chat, right? Ensure that this is also prioritized in today's build and is finished by morning, and do whatever is needed to get it live and working."
```

The agent reads the second quote as reordering D224 rung 6 ahead of rungs 1
to 5. The agent asks the owner to confirm this on task 3786. The owner's
answer on the gates and on a narrower first version is pending on task 3786.
This spec records no answer to either.

### What production shows

The agent read two facts on production at about 21:50 UTC on 2026-11-18.
`SELF_SERVE_SIGNUP_ENABLED` is `true`. `TOOL_RESULT_SPILL` is `shadow`.
Anyone can sign up, so an org that nobody chose can exist. Because of this,
the entry `*` is not allowed now, for `tools` and for the compute run.

### What changes

1. **SBX-9 and gate SBX-G1 cover the beta orgs.** The owner wrote "all of our
   customers are pilots". The agent reads this as every beta org. The entry
   is an explicit list of today's beta orgs, in place of `tools:<Fracktal>`.
   A new org joins only by an owner act. The entry `*` is allowed only while
   self-serve signup is off. D179 holds the same stance for Studio. The
   owner's words replace ring 1 of `engineering_practice.md` §2 for this
   target (§4.3).
2. **The home-server pilot is withdrawn.** The agent reads the choice of the
   owner as this withdrawal. The reason is D187 decision 5: member data stays
   with the hosting provider that processes it today. The home server is a
   residential PC. It also runs CI and the agent lanes. So no customer code
   and no customer data runs there. The first production run is on the
   dedicated gVisor box of §4.6. The agent asks the owner to confirm this on
   task 3786.
3. **D85 stands.** The gateway box still runs no shared-agent code on the
   host. D227 lifts nothing and opens no owner gate. The owner still does
   SBX-G1, SBX-G6, SBX-G9, SBX-G10, SBX-G11 and SBX-G13. The owner also does
   WS43-G1 to WS43-G5.
4. **What SBX-9 must add for a list.** The parser takes a list and `*`.
   `parse_maf_coding_scope` in `sandbox_broker.py` accepts `<target>:<org>`
   and `<target>:*`. But `tools` is not in `MAF_CODING_TARGETS`
   (`sandbox_broker.py:126`). The parser raises `ValueError` on an unknown
   target, and the check then turns **every** target off. So an early
   `tools:` entry would stop `code_task`, `app_builder` and `projects` on that
   box. SBX-4 adds `tools` to the set. SBX-18 adds `compute` to it.
   Fence SBX-F24 pins the parser. The SBX-9 checklist pins the deployed
   build.
5. **Other per-org flags that SBX-5 and SBX-6 need.** A stored tool is a
   Studio package. So `PACKAGE_HOST_ORGS` and `STUDIO_ORGS` must hold the
   org. `PACKAGE_HOST_ORGS` takes `*` (`package_host/flags.py`). D179 item 2
   names `STUDIO_ORGS=*`, and this slice did not verify its parser. Each flip
   is a separate `enforcement-flip` act. `tool_scope` is a key of an agent
   config file and not a flag.

**The SBX-9 checklist.** SBX-9 does each step, in this order.

1. Read `/version` on the gateway box. Confirm that the deployed SHA holds
   SBX-4, so `tools` is in `MAF_CODING_TARGETS`. Do this before each flip.
2. Confirm the flags of item 5 hold each org of the list.
3. Run the HathiLabs smoke of rung 6f, and read its pass test.
4. Flip `tools:<org>` for each beta org of the list.
5. Use `tools:*` only while self-serve signup is off
   (`SELF_SERVE_SIGNUP_ENABLED`, `routes/signup.py`).
   While signup is on, a new org joins the list only by an owner act.
   Or SBX-6 excludes a trial org. A stranger who signs up gets no code sandbox.
6. Before the SBX-G13 flip, read `/version` too. Confirm that the deployed
   SHA holds SBX-18. An early `compute:` entry turns every target off, as an
   early `tools:` entry does.

### How the design holds when code runs for many orgs

Each layer below exists in this spec. D227 adds none, except the control of
residual risk 1 and the two gaps that follow the list.

- **A separate box, with gVisor `runsc` only.** The box needs no KVM, and the
  broker refuses `runc` in production mode (§4.6, SBX-F21).
- **A private network only.** The daemon of the box has no public address
  (§4.6, SBX-G10).
- **No secret enters the sandbox** (§5.4, SBX-F4).
- **The code acts as the member.** It uses one door, and the member's own
  checks apply (§5.1, §5.2, SBX-F1, SBX-F6).
- **A read runs, and a write waits for a card** (§5.3, SBX-F3).
- **The network stays shut, except a profile** (§5.5, SBX-F5).
- **Prompt injection** gets the rules of §5.7. The same limits bind a
  tool that an injected prompt builds.
- **Limits for each step, and caps** for each org and each box (§5.6). The
  hard cap of D19.3 stops a step for an org with no credits (§10).
- **A short-lived sandbox for each thread, and immutable versions** (D187
  decision 1, §7.2, SBX-F10).
- **Review before another member runs a tool** (§8.1, SBX-F13).
- **Kill switches** (§8.3) and **audit** (§8.4, §9.1, §10).

**Residual risk 1: a gVisor escape across orgs.** No slice closes the escape
itself. The box holds no long-lived secret and no tenant data at rest. Only
a private network reaches it. The egress goes through the proxy of WS-43g.

But one box serves more than one org. Code of org A escapes gVisor while a
step of org B runs on the same box. The code then takes the run capability
of org B (`METORITE_API_TOKEN`, §5.1, valid up to 15 minutes) or the input
data of that step. With that capability, it acts as a member of org B
through the door.

Two controls are possible. Control (a): the egress proxy stamps the source
container, and the door refuses a capability from another container. The
proxy runs on the same box, so a host-level escape can reach it. Control (b):
the box runs one org at a time. The agent recommends (b), because it holds
even when the proxy falls.

**What control (b) is.** SBX-15a builds it as a lock of one org for each
remote box, across every target. The broker counts the org label of the
containers on the remote daemon. A start for a second org waits or answers
"the sandbox is busy". SBX-18 starts compute containers through the same
start path, and `compute_max_total` defaults to 1.

The cost is waiting. An org waits behind the run of another org, for 900 s
at most (§5.6). One box then serves fewer orgs in an hour. More boxes buy
the capacity back, and that is an owner act (SBX-G9).

**What control (b) does not stop.** Control (b) stops an escape that runs at
the same time as the step of another org. It does not stop an escape that
stays on the box after its step ends. Such an escape can wait for the next
org.

The real controls for it are a guest kernel for each sandbox (§4.4, a
microVM) or a clean box between orgs. **This is an OPEN RISK for the
owner.** The owner decides on task 3786. No slice builds either control yet.

**Residual risk 2: the price.** SBX-7 meters each step before SBX-9, so a
runaway org is metered. D130 item 4 takes the recommendation of SBX-Q4. The
credit price itself is the owner's act (SBX-G6). SBX-7 refuses a step when
the `sandbox` price row is missing (SBX-F16). SBX-G6 is a gate of SBX-9.

**Two new gaps for "many orgs at once".** Both come from the text of §6.2
and §8.3.

- **Gap A. No switch turns off one org.** `MAF_CODING_SCOPE` without
  `tools:` stops all orgs at once. A problem in one org needs a flip of the
  whole target. SBX-6 takes it. It adds a setting `user_tool_disabled_orgs`.
  The list wins over the scope, and it takes `*`. One hot switch then stops
  one org or all orgs. The name ends in `_ORGS`, so a SIGHUP reloads it
  (`docs/flag_reload.md`). `MAF_CODING_SCOPE` and `user_tool_runs_enabled`
  need a restart. A restart ends the chat runs in flight.
- **Gap B. The box is first come.** `user_tool_max_total` defaults to 1, and
  at the cap a step answers "the sandbox is busy" (§6.2). With many orgs on,
  one slow run blocks every other org. SBX-15b sets `user_tool_max_total` from
  the measured size of the box, after SBX-8 measures the cost of gVisor. It
  keeps `user_tool_max_per_org` below it. There is one per-org cap, and its
  name is `user_tool_max_per_org` (§5.6, §6.2). The per-org cap that the
  broker adds for the generic path is this cap. No slice adds a second name.

### Rung 6a′: the compute run (owner priority, 2026-11-19)

The owner asked that the chat run code soon. The owner wrote "finished by
morning" and "do whatever is needed to get it live and working". Rung 6a′ is
the smallest path that does this. It sits between 6a and 6b, and the names 6a
to 6f stay as they are. SBX-18 builds the `compute` broker target. SBX-19
builds the `compute_run` chat tool.

**What 6a′ does not do.** It has no door. The code reads and writes nothing in
Metorite. It has no network and holds no secret. It saves no tool. Those stay
in rungs 6b to 6f.

**Robustness.** 6a′ is a strict subset of §5. Rule 4 (no secret) and rule 5
(network closed) hold with no exception. Rules 1 to 3 do not arise, because
the code has no door.

The inputs are `tr_` refs of tool results that the turn already holds. The
model never retypes rows. The output is framed as untrusted text (§5.7).

**The scope seam.** `compute` goes in `MAF_CODING_TARGETS`. The flip is
`compute:<org>` in `MAF_CODING_SCOPE`, the one scope seam. The setting
`COMPUTE_RUN_ORGS` is the hot kill switch only.

`COMPUTE_RUN_ORGS` reloads on SIGHUP, and it stops one org or all orgs. It
opens nothing alone. The flip is gate SBX-G13.

SBX-G13 has the gate id `ws43-sandbox-flip`, which the dev-phase window does not
open (`maf_coding_engine.md` §12). `compute:` and `COMPUTE_RUN_ORGS` take the
explicit list of today's beta orgs. They take `*` only while self-serve
signup is off.

**Residual risk.** Residual risk 1 applies to the in-flight input data of
another org. Control (b) carries it, through SBX-15a. SBX-18 starts compute
containers through the same lock, and `compute_max_total` defaults to 1. The
open risk of an escape that stays on the box applies here too. The owner
decides it on task 3786.

**Production gates.** The flip needs SBX-G9, SBX-G10, SBX-G11, SBX-G13,
WS43-G2 and WS43-G5. It also needs a price answer (SBX-G6). WS43-G1 (BH-3,
the broker's own unit, D127.2, §4.6) is **waived for this rung** (owner, task
3786, §4.6). The owner had two choices. Choice one: build BH-3 before the 6a′
flip.

Choice two: waive BH-3 for rung 6a′ only. This amends §4.6 ("BH-3 still
binds") for that rung. The key to the box then sits in the gateway unit.
The cost is this: a gateway compromise gets root on the sandbox box. 

The box
holds no long-lived secret and no data at rest. The waiver never reaches
past 6a′. BH-3 is unconditional for 6e and SBX-9. The agent does not decide
this.

**The price.** SBX-19 writes a `usage_event` at price 0 through the one meter,
if that is one call. If it is not, SBX-7 does it. Whether beta use is free is
the owner's call on task 3786 (D130 item 4). The recommendation is free,
with the daily cap.

**The input rule.** SBX-19 holds a `KeepForCompute` step. While compute is on
for the org, it keeps a ref for every plain-text tool result of the turn.
The size runs from 1 character to 2 MB. It does not depend on
`TOOL_RESULT_SPILL` or on the threshold of 24,000 characters. Eviction works
for each owner, so one org cannot evict the refs of another.

**The pass test.** The HathiLabs smoke has eight checks. A pandas run with a
CSV and a PNG shows a card. A short tool result (under 24,000 characters)
gives a ref, and the run reads it. A socket probe fails.

`os.environ` shows no secret. A foreign ref answers "not found". A `while
True` loop stops at 30 s. A second org does not see the tool. Emptying the
flag `COMPUTE_RUN_ORGS` stops the next call.

### Rung 6a′ inputs: a dataset handle (DATA-4a, task 5398)

**Status: PROPOSED, not built.** `datasets.md` §8 owns the design. This
section owns the input rule of `compute_run`.

- `inputs` takes a `dset_<32 hex>` handle beside the `tr_` refs. The host reads
  the dataset as the member, through the read check of `datasets.md` §5.3. It
  writes the rows as `inputs/dset_<32 hex>.csv`. The input name pattern of the
  broker (`_COMPUTE_INPUT_NAME`) gains that shape.
- A dataset input gets its own cap. DATA-4a measures it inside the container
  limits (1 CPU, 1 GB, a 192 MB `/workspace` tmpfs and 128 MiB of broker input) before it sets the number. The
  number has one home: the bounds table of `datasets.md` §11.2.
- The rules of 6a′ stay. The code has no network, no secret and no door. The
  daily count stays. The box keeps no data at rest.
- Fence: `tests/unit/test_compute_run.py` (extended).

### The ladder: sub-rungs of rung 6 (D211)

The sub-rungs 6a to 6f split rung 6 of D224. They are not the company
milestones M0 to M4 (D211 item 8). The plan runs backward from SBX-9, as
`orchestration_playbook.md` §6d says. Each rung ends in a demo.

A rung that runs on the dev stack ends in a dev-stack preview for the owner
(D145 step 1). The production rungs are 6a, 6a′ and 6f. SBX-5 depends on
SBX-3 (§12), so SBX-3 sits in 6c. SBX-8 and SBX-15a depend on the broker
only. So 6a′ can reach production before 6b and 6e.

| Rung | The demo | Slices | Gate |
|---|---|---|---|
| **6a. The gap log on production** | The owner opens the gap view on production and sees real counts. No code runs | SBX-1a, SBX-1b | `enforcement-flip` of `user_tool_find_enabled`, under a dated grant |
| **6a′. The compute run** | In the chat, a member asks for a calculation on rows that a tool returned. The chat runs pandas code in a sealed container and shows a CSV or PNG card. This is the first rung that runs code in production | SBX-8, SBX-15a, SBX-18, SBX-19 | SBX-G9 to SBX-G11, SBX-G13, WS43-G1 (BH-3, or the waiver), WS43-G2, WS43-G5, SBX-G6 |
| **6b. The door and a tool (dev-stack preview)** | The chat builds a read-only tool. It reads two pages through the door, and passes its smoke test | SBX-2, SBX-2b-1 (a later door row, dark, §12.2), SBX-13, SBX-4, WS-43g (WS-43g1 merged dark, WS-43g2a merged dark a95d58d09, PR 2924) | None |
| **6c. Keep and reuse, and a write behind a card (dev-stack preview)** | The chat saves the tool, and a new thread reuses it. A tool that writes shows a card first. (D233) On no match, the chat builds and answers in the same turn, with one progress line | SBX-3, SBX-5, SBX-20, SBX-21 (D233) | None |
| **6d. Repair, review and metering (dev-stack preview)** | A failed tool gets one repair. A holder of `studio:publish` approves a version. The owner sees credits fall. A step with no `sandbox` price row is refused | SBX-12, SBX-6, SBX-7 | None |
| **6e. The tools half of the remote backend (dev-stack preview)** | A build, a smoke test and a run of a tool go to a second local daemon under `runsc`. A second org waits while the first holds the box | SBX-15b, BH-3 (unconditional) | The install of BH-3 on the box is WS43-G1 |
| **6f. Production on the dedicated box, the beta orgs** | The HathiLabs org runs a tool on the real box. The same day, `tools:<org>` opens it to each beta org of the list | SBX-9 | SBX-G1, SBX-G6, SBX-G9 to SBX-G11, WS43-G1 to WS43-G5 |

- **The pass test of 6f, before the second flip.** One `tools` run returns
  the right output. The run log shows `runsc`. A run of a second org waits
  or answers "busy" while the HathiLabs run holds the box. Then the owner flips the
  list.
- **The HathiLabs run is verification.** It proves the real box. It is not
  a narrower pilot. The agent reads "the same day" as this order. Both flips
  are owner acts.
- **Rung 6 runs first (the second ask).** Rung 6a does not wait for rungs 1
  to 5. The agent reads the second ask as putting rung 6 ahead of them.
  SBX-1 needs no owner act except the flag flip of 6a.

### The critical path to SBX-9

Statuses were read from `origin/main` at `fe470c832` on 2026-11-19. A gate
that lives on a box is "not verified", because this slice reads no box.
The rows SBX-4, SBX-8, SBX-15a, SBX-15c, SBX-18 and SBX-19 were read again on
2026-11-26 at `4804312a4` (SBX-0f, task 3996). The other rows keep the first
reading.

| Needs | Status | Evidence |
|---|---|---|
| SBX-1 | SBX-1a built dark and merged (2026-11-26, task 3800, `2c3f6ae0c`). SBX-1b built dark and merged (2026-11-26, task 3984, `ab2928139`), behind the 404 of the route | §12 rows SBX-1a and SBX-1b |
| SBX-2 | Built, dark behind `SANDBOX_DOOR_ORGS` (task 3801, merged 2026-11-26, `209884bac`). Migration 503 | `SANDBOX_ROUTES` in `acb_common/app_manifests`. `acb_auth/sandbox_capabilities.py`. `tests/unit/test_sandbox_capability.py` |
| SBX-3 | SBX-3a built dark and merged (task 3802, 2026-11-27, `8b249bbb7`, PR 2926). SBX-3b built dark and merged (task 4084, PR 2935, `be49e45e9`) | `gateway/sandbox_batch.py`. `SANDBOX_WRITE_ROUTES` in `acb_common/app_manifests`. `tests/unit/test_sandbox_door_writes.py` |
| SBX-4 | SBX-4a merged dark (PR 2862, `527025658`). SBX-4b1 parts (a) to (c) merged dark (PR 2896). The step engine of SBX-4b1 merged dark (PR 2961, `c3b6b6141`). SBX-4b2 merged dark (PR 2972, `c53cf6fde`) | `TOOLS_TARGET` and `acquire_tool` in `sandbox_broker.py`. `acb_skills/user_tool_build.py` |
| SBX-5 | SBX-5a merged dark (PR 2982, `541b395f37`, migration 534). SBX-5b1 merged dark (`627c03afb5`, migration 536). SBX-5b2 merged dark (`03945b1727`). SBX-5b3 merged dark (`9622a1a2a0`). SBX-5b4 merged dark (PR 3154, `aae416ce68`): `run_tool`, reuse and the injection. SBX-5c1 merged dark (PR 3184, `6077e312b`, task 4232): the run half of a tool that writes. SBX-5c2a merged dark (PR 4140, `3b27ebcc79`, task 4567, B3 part (a), the dry batch). SBX-5c2b merged dark (PR 4175, `851161116d`, task 4567, B3 part (b), option b1: the build card shows the write scopes, and the first run is dry). §12.6 holds the spec, the split and the done-when 1 to 49 (tasks 3804, 4231, 4232, 4293 to 4295, 4567) | `user_tool_build.py` (the first run, the persist and `run_tool`), `packages_store.persist_tool`, `packages_store.runnable_tool_files` (SBX-6b replaced `live_tool_files`), `acb_auth/sandbox_door_faults.py` |
| SBX-6 | Partly built. SBX-6a (task 4799) is merged dark (PR 3380, `62d6b53a1`). SBX-6b (task 4800) is merged dark (PR 3411, `fe4a63e52`). SBX-6c (task 4801) is merged dark (PR 3502, `7767fe161a`). SBX-6d (task 4802) is merged dark (PR 3740, `50354da1b0`). §12.7 holds the spec, in four slices: SBX-6a to SBX-6d (tasks 4799 to 4802). | Its inputs are partly built, see PKG-11 and J2 below |
| SBX-22 | Built, dark (task 4173). Two distinct built apps for one need set `core_candidate` and `built_count` on each gap row of that need. The Tool gaps view shows the mark | `normalise_need` and `gap_summary` in `studio/tool_gaps.py`, `ToolGaps.tsx`. Fence: `test_tool_gap_detection.py` (R8). The match is a Unicode casefold, one space for each run of white space, and a strip, on `need` only |
| SBX-7 | SBX-7a built dark and merged (PR 3576, task 3806). SBX-7b merged dark (PR 3615). SBX-7c (task 5511), the mode `included`, merged dark (PR 3964, `d0e5149597`, 2026-12-07). The estimate on the build card and SBX-7d are not built | `infra/customer_console/039_sandbox_task.sql`. `POST /sandbox/steps/admit` and `/record` in `customer_console/main.py`. `acb_skills/sandbox_meter.py`. `tests/unit/test_customer_console_sandbox_meter.py` and `tests/unit/test_sandbox_metering.py` (R8) |
| SBX-8 | Built, dark (PR 2625, 2026-11-19). The cost of gVisor is not measured | `RUNTIME_RUNSC` in `sandbox_broker.py` |
| SBX-12 | SBX-12a merged dark (PR 4158, `3115e58c83`, task 3427). SBX-12b1 merged dark (PR 4251, `668e5bc84a`, task 4888). SBX-12c (task 4889) merged dark (PR 4280, `de5c88c9b1`), after the owner answer q1a to q5a (answer `f65387c5`). The setting `user_tool_repair_others` is off. §12.12 holds the spec | Needs SBX-5 |
| SBX-13 | Built, read only (task 3428, merged 2026-11-26, `0dc23db0f`). The image on a box is WS43-G2. The proof with the real door moves to SBX-4b (§12.3, §12.4) | `apps/services/orchestrator/sandbox/metorite_door.py`. `tests/unit/test_sandbox_door_client.py` (SBX-F22) |
| SBX-15a, the remote backend and the org lock | Built, dark (PR 2625, 2026-11-19) | `BACKEND_REMOTE` in `sandbox_broker.py`. `tests/unit/test_sandbox_remote_backend.py` |
| SBX-15c, three follow-ups of 15a | Built, dark (PR 2839, merged 2026-11-26) | Merge `e8b692f04`. Its §12 row |
| SBX-15b, the tools half | Not built | Needs SBX-4 and WS-43g |
| SBX-18, SBX-19, the compute run | Built, dark (PRs 2616 and 2623, 2026-11-19). No production flip. `compute_run` writes no `usage_event` yet | `acb_skills/compute_run.py`, `COMPUTE_TARGET` in `sandbox_broker.py`. Tests `test_compute_run.py` and `test_sandbox_broker_compute.py` |
| BH-3, the broker unit (WS43-G1) | BH-3a, BH-3b and BH-3b2 built dark (tasks 5066, 5067, 5138). BH-3b covers the `tools` target, and BH-3b2 covers `code_task` and `projects`. BH-3c and BH-3d are open. The install on the box is an owner gate, not verified | `orchestrator/sandbox_broker_server.py`, `orchestrator/sandbox_broker_client.py`, `tests/unit/test_sandbox_broker_socket.py`. `git ls-files` lists no `acb-sandbox-broker` unit (BH-3c). `box_hardening.md` §5 BH-3 holds the slices |
| WS43-G2 | Owner gate. Image code built, box build not verified | WS-43b and WS-43y1a are on `main` |
| WS43-G4 | Owner gate. Not verified | `maf_coding_engine.md` line 827 |
| WS43-G5 | Owner gate. Task 3912 installed `runsc` on `aroh-sandbox-1` (2026-11-23). Production use is not verified | `maf_coding_engine.md` line 1677. `docs/gcp_aroh.md` §4a |
| WS-43g, the egress proxy | WS-43g1 merged dark (task 4009, PR 2887, `d2bffe963`, 2026-11-27). WS-43g2a (task 4070) is merged dark a95d58d09, PR 2924. WS-43g2b (task 4092) is built dark, and it is not merged. WS-43g3 is not built. The owner answer (task 4009, answer `b5dbe733`, 2026-11-27): "Approve the merge. Build one network per run in WS-43g2." | `maf_coding_engine.md` §11, WS-43g. `grant_egress()` and `sandbox/egress_proxy.py` are on `main`. The network of each run, the live `request_network_access` and the firewall in CI are not |
| `ai_studio.md` B7 | Built, dark (2026-11-13, task 1414) | `ai_studio.md` line 977 |
| `package_host.md` PKG-11 | Partly built | 11a and 11b-2 built dark. 11b-1 is "not built for now" (path A) |
| `ai_studio.md` J2 | Partly built | J2a, J2b-1, J2b-2, J2b-4a, J2b-5 built dark. J2, J2b, J2b-3, J2b-4, J2b-4b open (`ai_studio.md` lines 1277 to 1288) |
| SBX-G9, buy the box | **Done (D231, 2026-11-23).** The owner approved `aroh-sandbox-1` on GCP on task 3912 | §4.6. `docs/gcp_aroh.md` §4a |
| SBX-G10, the private network | Owner only. Not done | §13 |
| SBX-G11, `sandbox_backend=docker-remote` | Owner only. Not done | §13 |
| SBX-G13, the `compute:` flip | Owner only. Not done | §13. Gate id `ws43-sandbox-flip` |
| SBX-G6, the credit price | Owner only. Not done | §13. No `sandbox` row in `task_catalog` |
| SBX-Q4, the credit price call | Decided: D130 item 4 takes the recommendation | The price itself is SBX-G6 |

### New items

- **SBX-6 adds Gap A.** The setting `user_tool_disabled_orgs`, which takes
  `*`, and a test for it in SBX-F24. SBX-6a builds it dark (task 4799, not
  merged).
- **SBX-15a adds control (b).** `docker-remote` and one org for each remote
  box, across every target.
- **SBX-15b adds Gap B.** `user_tool_max_total` from the measured box, and
  `user_tool_max_per_org` below it.
- **SBX-7 refuses a step** when the `sandbox` price row is missing. SBX-F16
  holds the test.
- **SBX-9 adds** the checklist above. **SBX-F24**
  (`tests/unit/test_sandbox_scope_all_orgs.py`, §11) fails when `tools:*`
  parses to an error, when an org in `user_tool_disabled_orgs` still runs, or
  when `tools` is absent from `MAF_CODING_TARGETS`. It is advisory until
  SBX-6 and SBX-9 build it.

---

## 0d. Amendment, 2026-11-26 (D233)

**Asked by:** the owner, 2026-11-26, in chat to metorite-78. `work_plan.md`
§3 records it as D233. The text below gives the meaning of the four
decisions. It is not a quote.

**Cross-reference (D235, 2026-11-28).** `building_blocks.md` §10 is the
cohesion map. A sandbox-built tool reads a source through the door and the
meaning model, and never keeps what a field means. A core tool comes before
the sandbox. A need that the sandbox fills twice becomes a core-tool
candidate: SBX-22 (task 4173) sets the mark, and LOOP-16 reads it.

### The four decisions

1. **AI Studio is unpaused** for the long tail of use cases. The chat builds
   the tool that it lacks, in the sandbox, and keeps it.
2. **The work is split.** The PC lanes build the sandbox path: rung 6 of this
   spec, with its sub-rungs 6a to 6f (§0b, §0c). Ishaan's lanes build the
   Studio rungs 1 to 5: save, repair, share and connected-system skills. Those
   lanes also land the aging Studio pull requests, and keep chat parity. A PC
   lane takes no task and no pull request of Ishaan's lanes.
3. **Credentials go through the door.** Sandbox code acts as the member
   through the one Metorite door (§5.1 to §5.4). The gateway calls Zoho,
   Outlook and each other connector with the stored credential. No provider
   token and no platform secret enters the sandbox. A read runs. A write waits
   for the card of the member.
4. **The member sees no seam.** While the sandbox builds and tests a tool, the
   member sees one progress line, as for any long turn. The answer arrives as
   usual. A card appears only when the result writes something. The new skill
   is kept, and the chat reuses it silently.

### What changes

- **The order (the reading of the agent).** The split puts rung 6 and rungs 1
  to 5 side by side. It changes the order of the §0b ladder and of "Rung 6
  runs first" in §0c. The owner has not said how the two orders combine.
- **SBX-20 (task 3981), the background build and same-turn hand-back.** It
  starts when the no-match path of `find_tools` answers `no_match` (§6.1,
  D225). A `compose` answer means that a chain covers the ask, so no build
  starts. The build, the smoke test and the first run go to a sandbox sub-run
  inside the same chat turn. The main chat shows one progress line. When the
  smoke test passes, the chat calls the new tool in the same turn and answers.
- **A failure in SBX-20.** The chat answers what it can. It says plainly what
  it could not do. The gap goes to the gap log (SBX-1, task 3800) and to the
  tool failure log (`tool_failure_log.md`, task 1793).
- **The failure row.** TOF-2b built the store, dark
  (`acb_common/failure_log.py`). Its source `sandbox` is for a member report
  through TOF-2g, and that slice is not dispatchable. So the SBX-20 audit
  decides which call and which source write the row.
- **SBX-21 (task 3982), the progress-line contract.** The member sees one
  line. It names no tool, and it does not use the word "sandbox". The line
  lives in the one run status of `chat_run_continuity.md` §4.10. Its words are
  fixed words of the client, as `RUN_PHASE_WORDS` is (`chat_failure_modes.md`,
  CS-3b). The server sends no text for this line.
- **No second line.** A tool call past 6 seconds gets a server line today
  (`chat_run_continuity.md` §4.11, dark). On the SBX-20 path, that would be a
  second line. So the build and run calls of this path send no §4.11 line.
  SBX-21 builds that exception and writes it in §4.11.
- **Member copy.** The busy answer of §6.2 and §0c names "the sandbox". The
  model can read that string, but the member must not see it. SBX-21 gives the
  member copy.
- **Writes.** A write still shows the normal card of §5.3.
- **Keeping.** §6.5 stands: the tool persists only after a successful first
  run. Then the chat reuses it silently.
- **Approval.** §8 stands with no change. The owner of a private tool needs no
  approval (§8.1, D180.2). The first time that a skill is kept for the org, a
  holder of `studio:publish` approves one version. The brief of SBX-0e asked
  for this line.
- **Order.** SBX-20 and SBX-21 belong to rung 6c (keep and reuse). SBX-20
  needs SBX-3 (task 3802) and SBX-5 (task 3804). SBX-21 needs SBX-20. This
  amendment adds neither slice to the dependencies of SBX-9.
- **Tier.** The agent tiers both slices HIGH, because they run code.
- **Dark.** SBX-20 ships behind its own per-org flag, default off. The
  proposed name is `USER_TOOL_INLINE_ORGS`, and the SBX-20 audit confirms it.
  The agent proposes that SBX-21 uses the same flag. The flag must not turn on
  before SBX-21 merges, because the §4.11 exception comes with SBX-21. This
  amendment flips no flag and opens no owner gate of §13.

### The build card: the owner answer, and the defaults of the agent

Decision 4 says that a card appears only when the result writes something.
§6.1, SBX-F8 and the "Build a tool" row of §8.1 ask for an approved build
card before each build.

**The owner answered on task 3981, 2026-11-26** (answer `8c7fc3a3`, option
`safe`): "No build card, but keep the card for outside content". So the SBX-20
path shows no build card in a normal chat. After outside content, the build
card still shows. The silent path gets no web host and no extra package. It
shows no credit estimate, and the cap of the org still binds. The three texts
above stay as they are for each other path. SBX-20 changes the card rule of
SBX-F8 for its path only.

The first four rows below follow from that answer. The question did not name
the last three rows. Those three are defaults of the agent.

| What the card gives today | The rule of the SBX-20 path | Source |
|---|---|---|
| The warning of a marked session (§5.7) | No silent build in a marked session. The build card of §6.1 shows | Owner |
| The approval of a `web:` host (§5.5) | No `web:` profile on the silent path | Owner |
| The estimated credits (§10) | No estimate shows. The metering of SBX-7 and the hard cap of D19.3 still bind | Owner |
| The list of packages | Only packages that the image already holds (§6.9) | Owner |
| What the tool will do | No sentence shows before the build | Agent default |
| The read scopes | Nobody approves them. The access of the member is the ceiling (§5.1), and an approver reads them before a share (§8.1) | Agent default |
| The write scopes | A scope writes nothing alone. Each write waits for the card of §5.3 | Agent default |

The result card of §6.5 has the "This is wrong" control for 24 hours. The
default keeps it as a control on the answer. It asks for no approval.

§6.4 shows each output file as an artifact card. The agent reads this card as
a part of the answer, and it asks for no approval. The default keeps it.

**For the SBX-20 audit.** A build step has up to 600 seconds, and a run step
up to 900 seconds (§5.6). So one chat turn can be long. The audit must show
how the turn survives a lost stream (`chat_run_continuity.md` §4.10), and what
the member sees when the box is busy.

§6.1 refuses a gap id older than 30
minutes (SBX-F8), and the sub-run keeps that rule.

**For the SBX-2 audit.** Decision 3 names Zoho, Outlook and other connectors.
`SANDBOX_ROUTES` comes from the manifest rows with `sandbox=True`, and it
does not start from `MCP_ROUTES` (§12.2 decision 2). The audit lists each other connector route that the door needs. A connector with no
route stays out of reach.

---

## 0e. SBX-MULTI: free the idle containers of another org (2026-12-08)

**Owner decision, 2026-12-08 (task 5555):** "Free idle containers now, add
boxes later." It keeps D227 item 6 and control (b) of §0c. Two orgs never
have containers, secrets or data on one box host at the same time. When
only IDLE containers of org A hold the remote box, a start of org B removes
them, proves the box clean, and then starts. A flag gates it.

No slice adds concurrency. Owner of the section: the sandbox broker
(`apps/services/orchestrator/orchestrator/sandbox_broker.py`).

### The flag

`SANDBOX_IDLE_EVICT_ORGS` (`sandbox_idle_evict_orgs`), default empty. Its one
reader is `idle_evict_enabled`. The flag must name BOTH orgs: the org that
starts and the org whose containers go. So an org that the flag does not name
sees the behaviour of before on both sides. Its warm container never goes for
another org, and it never removes the container of another org.

With the flag empty, a claim raises `ONE_ORG_BUSY` at the same point as before, and
sends no docker call. `docs/flag_reload.md` holds the entry.

### What "idle" means

`_evictable` holds a handle idle only when all of these are true:

- It has no lease, it is not starting, and its start did not fail.
- Its dir lock is free, so no exec, copy, abort sweep or host file call runs.
- It holds no egress grant. A grant lives until its run ends, so the run may
  still need it.
- No tool build holds it (`_tool_builds`).
- It is in the `_live` registry. A `compute` container is never idle,
  because one run holds it from its start to its removal.

Every remote handle of the other org must be idle, or nothing goes.

### What a removal loses

Each exec copies the host dir into `/workspace` first. It copies it back
before it frees the dir lock (§4.6, SBX-15a). So the host dir is the one copy
of record. An idle container holds no member file that the host lacks.

A removal loses `/tmp`, the `HOME` of the container. It also loses the
rest of the writable layer, such as a package installed outside
`/workspace`. A cap eviction of §7.1 rule 8 and a restart lose the same
state today.

The next step of org A then acquires again. While org B holds the box, that
acquire refuses with `ONE_ORG_BUSY`. An exec on the removed handle refuses
with "This sandbox was stopped". When the box is free again, org A gets a
fresh container, and the copy in gives it the files of the host.

### The order of a start that evicts

1. The claim decides under the registry lock, with no await. It drops the
   idle handles of the other org. It registers the new handle as remote, so
   every later claim sees a start in flight.
2. Before the start gate, `_confirm_eviction` removes the containers. It
   flushes the egress networks and the grants file of the proxy. It refuses
   on a remote orphan, a late start or a network orphan. It also refuses on
   a spent network, a stale grants file or a grant of another org. It then
   reads the egress networks on the daemon. It refuses on a network of
   another org, or on a failed read.
3. Under the start gate, `_remote_org_admit` reads the org label of each
   container on the daemon. It stays the last gate before `docker run`. The
   start then checks the broker state once more, with no await before the run.

### Slices

| Slice | Rung and demo | Done when | Fence | Label |
|---|---|---|---|---|
| **SBX-MULTI-1** (task 5555) | Rung 6a′. On the dev stack, org B starts a `code_task`, `tools` or `compute` run after the idle container of org A goes. A busy box still refuses | The six points of task 5555 hold. Each fence fails under its named mutation. 🔨 **BUILT dark** (2026-12-08, branch `sbx-multi-1`), not merged | SBX-F21: the SBX-MULTI tests of `tests/unit/test_sandbox_remote_backend.py`, and `test_sandbox_idle_evict_orgs_reloads_and_its_reader_follows` in `tests/unit/test_flag_reload.py` | AGENT-SAFE. The flip of the flag on production is **OWNER-GATE** (`enforcement-flip`) |
| **SBX-MULTI-2** (task 5672) | The box pool. The broker holds a host list, and assigns each org to one box. Two test daemons run two orgs at once, each on its own box | One org per box still holds on each box. An org never moves to a second box while it has a container on the first | SBX-F21, two fake daemons | AGENT-SAFE to build. A second box is **OWNER-GATE** (SBX-G9) |
| **SBX-MULTI-3** (task 5673) | The owner proof. Two beta orgs take turns on `aroh-sandbox-1`, and the daemon never lists both | The box log shows the removal of org A before the run of org B, for each turn | The box proof script | **OWNER-GATE** (`deploy`, `enforcement-flip`) |
| **SBX-MULTI-4** (task 5674) | The bounded wait. A start of org B waits up to a set time for org A to go idle, then refuses | A wait never holds the start gate, and a cancel leaves no claim | SBX-F21 | AGENT-SAFE |

---

## 0. The answer

**Build the full capable sandbox as a new target of the WS-43 sandbox
broker, not as a second sandbox.** The broker, the image, the safe opener
and the scope setting are built and dark. The egress proxy is specified
(WS-43g). A second sandbox would be a second seam, which CLAUDE.md §4 calls
a defect.

**The code acts as the member who asked, and never as more.** It reaches
Metorite through one door, with a short-lived run capability. The door applies
the member's own permission checks and FORCE RLS (R5). A read runs at once. A
write waits for the member's card. No provider token and no platform key
enters the sandbox.

**A tool is stored only after it worked.** The assistant first checks its
own tools and the registry. It builds a tool only when both come back empty.
A tool that passed its smoke test and its first real run becomes a private
registry row. Another member can use it only after a person approves it.

**(D187) The registry is the Studio library.** A stored tool is a private
AI Studio package, and a version is a row of `app_versions` (§7). Before a
build, the assistant also checks whether Studio can do the need with no
code. A tool that fails gets one repair (§6.7).

**Runtime.** Slice 1 runs on the broker we have, under gVisor where the box
has it, with no spend and no third party. SPACE cannot run on our boxes, and
it is 18 days old. Scale moves user code off the gateway box to hosted
microVMs with an E2B-compatible API. SPACE's E2B wrapper is the exit to a
self-hosted microVM host later, with the same SDK. §4 gives the comparison,
and §14 lists the calls that cost money.

**(D187) Production runs on a dedicated sandbox box first.** A separate
small VPS runs the broker's Docker backend under gVisor (§4.6). Hosted
microVMs stay the alternative.

---

## 1. The owner tasks, mapped

| Task | Title | Where this spec answers it |
|---|---|---|
| #234 | Spec tool-gap detection — decide nothing exists before a sandbox spins up | §6.1, fence SBX-F8 |
| #235 | Design the user-tool registry schema — where and how tools are stored | §7, fences SBX-F9 and SBX-F10 |
| #236 | Provision an on-demand sandbox — isolated execution with limits | §4, §5.6, §6.2, fence SBX-F11 |
| #237 | Build the missing tool in the sandbox — write code, install deps, smoke-test | §6.3, fence SBX-F12 |
| #238 | Run the built tool to finish the user's work | §6.4, §5, fences SBX-F1 to SBX-F6 |
| #239 | Persist the tool on success — store only tools whose run succeeded | §6.5, fence SBX-F9 |
| #240 | Reuse stored tools before rebuilding — look up the registry first | §6.1, §6.6, fence SBX-F8 |
| #241 | Add safety and review controls — permissions, approval gate, versioning, disable | §5, §8, fences SBX-F13 and SBX-F14 |
| #242 | Instrument and document the flow | §9, fence SBX-F15 |

---

## 2. What exists today (measured 2026-10-19)

Read at `main` `daad004f9`. Each row is a seam that this spec reuses. No
row is rebuilt.

| Piece | Where | What it does today | State |
|---|---|---|---|
| The four shell tools | `packages/acb_skills/acb_skills/manifest.py:72`, `SHELL_TOOLS` | `code_task`, `run_script`, `install_dependency` and `run_command`. An agent that holds one is tier T2 (`manifest.py:289`) | Live |
| The D85 withhold | `orchestrator/_tool_injection.py:235`, `_withheld_shell_tools` | A shared agent loses all four tools unless the broker covers it. The log line is `executor.shell_tools_withheld` (`:2128`). Since D129 a personal agent loses them too. Only the root `metorite` agent keeps them | Live (D85, D129) |
| The no-egress rule | `_tool_injection.py:2619`, `_apply_no_egress`, and `acb_skills/egress.py` | A covered run, and each run under it, holds only tools that say `open_world=False`. The log line is `executor.egress_tools_withheld`. `egress.mark_untrusted_session` marks a session that read untrusted content. PERM-1b (task 5527, dark behind `PERM_READ_GRANT_ORGS`): a member's run that outside content holds keeps its platform reads. A covered run keeps its whole hold, and writes do not change (`agent_architecture.md` §12.2 item 35) | Live (H-236) |
| `run_script` on the host | `acb_skills/code_tools.py:204` | `subprocess.run` in the gateway's process tree, with the network and the agent's declared credentials. Its docstring says "process-level hygiene, not a container sandbox" | Live for the root `metorite` agent only (D129) |
| The sandbox broker | `apps/services/orchestrator/orchestrator/sandbox_broker.py` (2330 lines) | The one module that runs `docker`. One container per organization, agent and thread. `--network none`, a read-only root, no capabilities, a non-root uid, CPU, memory and process limits, an image pinned by digest. The registry is in memory, in the gateway process | Built, dark (WS-43c) |
| The scope setting | `acb_common/settings.py:1040`, `maf_coding_scope` | A comma list of `<target>:<org>`. Targets in code: `code_task`, `app_builder` and `projects`. Empty turns every target off | Built. The default is empty |
| `run_command` | `acb_skills/sandbox_tools.py:405` | Runs one command in the broker container. Only `ProjectsSandboxProvider` (`:644`) attaches it, for one run | Built, dark (WS-43d) |
| User-written skills | `agent-data/skills/` through `acb_skills/tenant_file_store.py` | MAF `SkillsProvider` loads them in a covered run. A skill loads only for the member who wrote it (`tests/unit/test_sandbox_skill_privacy.py`) | Built, dark |
| The egress proxy and the grant | `maf_coding_engine.md` §7.3, slice WS-43g | An approved per-host grant, one network for each run (WS-43g2a) and one proxy. `request_network_access` is live behind `sandbox_egress_enabled` from WS-43g2b | **WS-43g1 merged dark** (task 4009, PR 2887, `d2bffe963`). WS-43g2a (task 4070) merged dark (`a95d58d09`, PR 2924). WS-43g2b (task 4092) built dark, not merged. WS-43g3 not built |
| The sandbox image and its CI | `apps/services/orchestrator/Dockerfile.coding-sandbox`, `.github/workflows/sandbox-docker.yml` | A pinned image with pandas, PDF and Office libraries and no secret. The workflow runs `pytest -m sandbox_docker` on each pull request and fails on a skip | Built (WS-43b). Not on any box (WS43-G2) |
| BH-2, the gateway unit sandbox | `deploy/hostinger/acb-gateway.service.d/50-hardening.conf:45` | systemd hardening of the gateway. It makes `/run/docker.sock` inaccessible to the gateway, so the broker cannot be healthy on production | Live (WS-49, #758) |
| BH-3, the broker's own unit | `box_hardening.md` §5 BH-3 | A separate `acb-sandbox-broker.service` with its own user and a local socket | **BH-3a, BH-3b and BH-3b2 built dark (tasks 5066, 5067, 5138). BH-3b covers the `tools` target, and BH-3b2 covers `code_task` and `projects`. BH-3c and BH-3d are open.** Gate WS43-G1 |
| The app sandbox | `workbench/control_plane/src/components/SandboxedHtml.tsx`, `src/lib/theme/sandbox-frame.ts` | A browser iframe with `sandbox="allow-scripts"`, an opaque origin and `connect-src 'none'`. Custom Apps call the API through a parent bridge as the viewer. No server code runs | Live. Not reused here: it runs no server code |
| Self-mutation | `orchestrator/mutation.py:356` | Platform code changes in their own container, first-party org only, with a person's approval before a push | Live for the first-party org. Not reused here: it changes platform code, not tenant tools |
| The confirmation card | `acb_skills/ask_tools.py:845`, `request_confirmation` | One card, many rows if needed, `non_interactive_default="deny"`. It fails closed with no channel. "Not now" is a decline | Live |
| The `via` stamp | `routes/projects/core.py:66`, and `record_activity` at `:3142` | `X-Actor-Via` lands in `meta.via`, and `created_by` stays the member (D-PM-36) | Live |
| The audit seam | `packages/acb_audit/acb_audit/log.py`, table `audit_event` | `AuditEvent(actor, action, target, payload, organization_id)` and `record()` | Live |
| Member identity for outside agents | `acb_auth/deps.py:443` (branch 0), `acb_auth/agent_tokens.py`, `infra/postgres/248_agent_access_tokens.sql` | Opaque tokens stored as SHA-256 in the RLS-exempt `agent_token` table. A signed request names a connection row, and the gateway reads the member from that row. `MCP_ROUTES` and `MCP_WRITE_ROUTES` (`agent_oauth.py:548`, `:567`) are the route allowlists | Live (WS-55, D97) |
| Member identity for in-process skills | `skill-projects/client.py:100` | A skill sends `GATEWAY_INTERNAL_TOKEN` and `X-User-Email` (branch 1a). That bearer can act as any member, so it must never enter a sandbox | Live |
| Credits | `apps/services/customer_console/customer_console/store.py:1112`, `record_usage`, and `credits.py:606`, `decide_spend` | `usage_event` has `task`, `quantity` and `unit`. `task_catalog` is an allowlist with no sandbox task. `POST /usage/record` passes token fields only | Live for AI calls. Sandbox time has no meter |
| The SSRF guard | `apps/services/gateway/gateway/outbound_guard.py` | One `is_global` check with a pinned address, for the gateway's own outbound calls | Live |
| A user-tool registry | — | No `user_tool`, `custom_tool` or per-member tool table exists | **Absent** |
| The Studio package store (D187, read 2026-11-07) | `gateway/studio/packages_store.py`, tables `apps` and `app_versions` | A package is a row of `apps` with `format = 'manifest'`. `publish_version` (`:1001`) and `rollback` (`:1051`) append `app_versions` rows and never change one | Built, dark (`ai_studio.md` A3, A4). The library of D187 |
| Installs and scopes (D187, read 2026-11-07) | `gateway/package_host/store.py`, table `package_install` (`324_package_registry.sql`) | One install of one package at `private`, `group` or `org`. A `system` package is a file and has no row | Built, dark (PKG-4, PKG-5b) |
| The share permission (D187, read 2026-11-07) | `acb_auth/permissions.py:198` | `studio:publish` is a capability. No code names `tools:approve` | Built. No route reads it yet (J1-1) |

**What the table shows.** The sandbox is built and dark, and production
cannot run it yet. Three pieces block a production run: the Docker socket
that BH-2 hides, the egress proxy of WS-43g, and the image on the box
(WS43-G2). This spec adds the lifecycle, the door and the registry. It
waits on those three for production.

---

## 3. Scope and non-goals

### 3.1 In scope

1. Tool-gap detection: the checks that must come back empty before a build
   starts (#234).
2. The user-tool registry: the Studio package store, two tenant tables and
   one lookup table (#235, D187).
3. A sandbox for one build or one run, from the existing broker, with limits
   (#236).
4. The build: code, pinned packages and a smoke test, in the sandbox (#237).
5. The run: the tool does the member's work, as the member (#238).
6. Persist on success, and only on success (#239).
7. Reuse before rebuild (#240).
8. The review controls: approval, versions, pins, disable and revoke (#241).
9. Logs, a per-run row, the tool-gap counter and the member guide (#242).
10. The run capability and the sandbox API door (§5).
11. A backend seam inside the broker, so a run can go to a hosted microVM
    service later (§4.4).
12. Repair of a tool that fails, at three levels (§6.7, D187).
13. The one path from a tool of a tenant to a platform tool (§6.8, D187).
14. The dedicated sandbox box for production (§4.6, D187).

### 3.2 Non-goals

- **A second sandbox, a second proxy or a second confirmation card.** Each
  one exists. This spec extends them.
- **A provider token in the sandbox.** The code reaches Zoho, Gmail and
  Microsoft Graph only through the Metorite routes that front them (§5.4).
- **Code that runs with no person to ask.** A workflow or a background job
  cannot build a tool, and cannot pass a write card. A stored tool may run
  there only for reads, after SBX-Q5.
- **A tool marketplace across organizations (D187).** A running tool never
  leaves its organization, and nobody copies it into another one. A tool
  reaches every organization only as reviewed first-party code in the
  repository, with the consent of the source organization (§6.8). That is a
  `system` install at a release, not a marketplace. The App Store of D207
  (`app_marketplace.md`) copies a reviewed repository bundle into one
  organization, so this rule holds.
- **A sandbox for each member (D187).** A sandbox serves the steps of one
  chat thread and then stops (§6.2).
- **A change to platform code at run time (D187).** A failed built-in tool
  gets a reviewed PR, never a live patch (§6.7, level c).
- **P5-c, P5-d, P5-b.3 and the pooled cutover.** D83 keeps them parked. A
  user-tool run is a T2 container that runs one command set. It is not an
  agent run in a container.
- **A UI to edit tool code by hand.** A member asks the assistant for a new
  version.
- **Delete and grant writes.** D-PM-35 and D-PM-40 stand. The door refuses
  them (§5.3).
- **Self-hosting SPACE now.** §4.3 gives the reason, and §4.5 the trigger to
  look again.

---

## 4. The runtime

### 4.1 The measured fact that decides most of it

Production `srv1914284` and staging `srv1747539` are KVM guests
(`systemd-detect-virt` answers `kvm`). Each has 2 vCPU, about 7 GB of RAM, no
`/dev/kvm`, and no `vmx` or `svm` CPU flag. Measured 2026-10-19.

So no microVM runs on either box. Firecracker needs `/dev/kvm`, and SPACE's
only implemented runtime is Firecracker (SPACE `docs/execution-environments.md`).
A microVM needs a new KVM-capable host, and a new host costs money. Money is
an owner decision (CLAUDE.md §3a rule 3).

### 4.2 The four options

| | (a) SPACE, self-hosted | (b) Hosted, E2B-compatible | (c) gVisor on our boxes | (d) The WS-43 broker as built |
|---|---|---|---|---|
| **What it is** | Firecracker microVMs on a KVM host, run by SPACE on Kubernetes | E2B cloud microVMs (Firecracker), driven by the E2B Python SDK | The same broker, with Docker's `--runtime=runsc` (gVisor, systrap platform) | Docker `runc` containers from `sandbox_broker.py` |
| **Isolation** | Strong. One guest kernel per sandbox | Strong. One guest kernel per sandbox, on someone else's hardware | Medium. gVisor serves the syscalls in user space, so the host kernel sees a small surface | Weakest. One shared host kernel (WS43-S1) |
| **Fits a box with no KVM** | No. It needs a new bare-metal or nested-virt host | Yes. Nothing runs on our box but the SDK call | Yes. systrap needs no KVM | Yes |
| **Where member data goes** | Our host | A third party (E2B) | Our box | Our box |
| **Ops load** | High. Kind, PostgreSQL, S3, about 8 DaemonSets, btrfs, 50 GiB disk floors, a Rust build. Version 0.8.0, no tag, about 100 commits in 4 days | Low. An account and a key | Low. Install `runsc` and register the runtime (WS43-G5) | None more. Built and dark |
| **Shares the gateway's 2 vCPU** | No | No | Yes | Yes |
| **Cash cost (estimate)** | A bare-metal host. A small dedicated server is about EUR 40 to 70 a month. The SPACE EKS reference uses `m5d.metal`, about USD 4,000 a month on demand | Pro is USD 150 a month plus use. Use is USD 0.000014 per vCPU-second and USD 0.0000045 per GiB-second. A 60-second run at 1 vCPU and 1 GiB is about USD 0.0011 | USD 0 | USD 0 |
| **Built here** | Nothing | Nothing | Named as later hardening (WS43-S1, gate WS43-G5) | WS-43b, WS-43c, WS-43d built. WS-43g1 merged dark (task 4009, `d2bffe963`). WS-43g2a, WS-43g2b and WS-43g3 not built |

The SPACE facts come from the repo on 2026-10-19: Apache-2.0, created
2026-10-01, no release, no tag, 10 open issues and 88 open pull requests.
`docs/installation.md` asks for "an apt-based Linux x86_64 host with KVM".
The E2B prices come from `e2b.dev/pricing` on 2026-10-19. Every cash figure
in this table is an estimate. The spec opens no account and spends nothing.

### 4.3 Recommendation for slice 1: the broker we have, under gVisor

**Use option (d) now, and add (c) where the box has `runsc`.** Reasons:

1. **No spend and no third party.** Member data from the CRM and Projects
   stays on our box. A hosted sandbox makes its vendor a processor of that
   data. That is a DPDP question (WS-37), and nobody has answered it.
2. **Everything it needs is built or specified.** The broker, the image, the
   limits, the reaper, the safe opener and the egress proxy design are in
   `maf_coding_engine.md` §7. That spec names their fences, WS43-F1 to
   WS43-F30, and each built slice carries its own.
3. **gVisor closes most of WS43-S1 at no cost.** `sandbox_runtime=runsc`
   is the setting that WS43-S1 already names. The broker keeps `runc` as the
   default, and a box opts in.
4. **It keeps the slice narrow.** The new work is the lifecycle and the door,
   not a platform.

**What it costs.** User code shares 2 vCPU with the gateway. So in slice 1
the `tools` target holds 1 container per organization, and 1 per box
(§6.2). gVisor slows syscall-heavy work such as `pip install`. Nobody has
measured by how much on our box. SBX-8 measures it.

**What blocks production today.** BH-2 makes the Docker socket inaccessible
to the gateway, so the broker cannot start a container on production. The
broker needs its own unit first (BH-3, gate WS43-G1). The egress proxy
(WS-43g) and the image on the box (WS43-G2) also come first.

**Where it runs first.** (D227) The dev stack, then production on the
dedicated box. A run for the HathiLabs org proves the box. Then the owner
flips `tools:<org>` for each beta org (§0c). The owner's words replace ring 1 of
`engineering_practice.md` §2 for this target. Each step is an owner act
(§13).

### 4.4 Recommendation for scale: hosted microVMs through the broker

**At scale, the broker sends a user-tool run to a hosted microVM service with
an E2B-compatible API (option b).** The member, the assistant and the door do
not change. Only the backend changes. Reasons:

1. **A user's code leaves the gateway box.** A runaway build cannot starve
   the gateway. An escape lands in a microVM with the data of one step. It
   does not land on the box that holds every tenant.
2. **A guest kernel per sandbox.** That closes WS43-S1 for this target.
3. **The cost is small next to the floor.** Take 10,000 runs a month, each
   of 60 seconds at 1 vCPU and 1 GiB. At the E2B prices above, that use costs
   about USD 11, plus the USD 150 Pro fee (estimate).
4. **One SDK, two exits.** SPACE ships an E2B compatibility wrapper (ECW,
   `docs/ecw.md`). It is tested with `e2b==2.21.1`. So the same backend code
   can point at a self-hosted SPACE later, with a change of `domain` and key.

**The backend seam.** One new setting, `sandbox_backend`, with the values
`docker` (default) and `e2b`. Only `sandbox_broker.py` imports the `e2b`
package, and WS43-F1 grows to say so (SBX-F11). The broker's interface of
`maf_coding_engine.md` §7.1 stays the same: `acquire`, `exec`, `host_files`,
`grant_egress`, `revoke_egress`, `release` and `sweep`.

**(D187) A third value, `docker-remote`.** It drives the Docker daemon of
the dedicated sandbox box of §4.6, and it is the first choice for
production. `e2b` stays the alternative. The interface above does not
change.

**What the hosted backend changes.**

- The workspace is no longer a bind mount. The broker uploads the inputs and
  downloads `outputs/` through the SDK's file calls. The safe opener still
  guards every host write.
- The door must be reachable from the vendor's network. It gets a public
  name, `sandbox-api.metorite.com`, with TLS. The capability is the only
  credential, and the door trusts no source address (§5.2).
- Egress control moves to the vendor's network policy. ECW maps `allowOut`
  to default-deny. The broker sets the allow list per sandbox from the
  profile of §5.5.

### 4.5 When to look at SPACE again

Look again when all three hold:

1. SPACE has a tagged release at 1.0 or later.
2. A customer contract, or the DPDP work of WS-37, needs member data to stay
   on hardware we control.
3. The owner accepts a KVM host and the ops load of row (a).

Then SBX-11 runs our escape probes and the egress probes of WS43-F5 against
a SPACE host through ECW, before any tenant run goes there.

### 4.6 Production: a dedicated sandbox box (D187)

**The recommendation.** Production runs user tools on a separate small VPS.
That box runs the Docker backend of the broker under gVisor (`runsc`). Only
a private network reaches it. The gateway box runs no member code, which is
the aim of D127.2.

**This amends D130.1 for production only.** The dev stack and the `e2b`
alternative keep D130.1 as it is.

**Why this box comes before E2B.**

1. Member data stays with the hosting provider that already processes it.
   No new processor joins, so no new data processing agreement is due
   (D130.7).
2. The systrap platform of gVisor needs no KVM, so a plain KVM guest runs it
   (§4.1).
3. User code no longer shares the 2 vCPU of the gateway (§4.3).
4. The broker is still one module. Only the place of the daemon changes.

**How the broker drives the box.** One broker, and no second sandbox seam.

- `sandbox_backend=docker-remote` points the `docker` CLI child at the
  daemon of the box. `DOCKER_HOST` is already one of the names that a
  `docker` child gets (`acb_common/child_env.py:169`, `DOCKER_NAMES`).
- The daemon listens on the private network only, through `ssh://` or TLS
  with a client certificate. The key lives with the broker and goes to the
  `docker` child only.
- A remote daemon cannot see a bind mount of the gateway box. The broker
  binds the run-data dir today (`sandbox_broker.py:403`). On this backend it
  moves the inputs in and the outputs out through the daemon, as §4.4 does
  for `e2b`. SBX-15 picks the mechanism, for example `docker cp` into a
  volume. The safe opener still guards each host write.
- The egress proxy of WS-43g runs on the sandbox box. It forwards the door
  name `metorite-api.sandbox` to the gateway over the private network. So
  the door needs no public name.
- The box keeps no tenant data at rest. A run-data dir lives for one run, as
  on the gateway box.
- Production allows `runsc` only on this box (§13). The caps of §5.6 take
  the size of the box in SBX-15.

**BH-3 still binds, with one waiver for the compute-only rung.** The key
that reaches the box lives in the broker's own unit (BH-3, gate WS43-G1), not
in the gateway process. So SBX-9 and rung 6e still wait on WS43-G1.

**The waiver (owner, task 3786, 2026-11-26, confirmed 2026-12-01).** For
rung 6a′ only, the key may sit in the gateway unit. Four rules bound it:

1. The waiver covers the `compute` target only. It never covers the `tools`
   target, a saved tool, or the Metorite door (rung 6e and later).
2. The cost: a gateway compromise gets root on the sandbox box. Every process
   of the gateway unit can read the key.
3. The box holds no long-lived secret and no data at rest. The link from the
   sandbox box to the gateway drops all new traffic.
4. The waiver opens no flip. SBX-G10, SBX-G11, SBX-G13 and WS43-G2 stay owner
   gates. The open gVisor escape risk of §0c is not accepted by this waiver.

**The dev stack** keeps the local Docker backend. SBX-15 tests
`docker-remote` against a second local daemon.

**The alternative.** The `e2b` backend of §4.4 (SBX-10) stays. It runs
tenant data only after a data processing agreement and a region check
(D130.7).

**What it costs.** The owner picked the plan and the place (SBX-G9, D231). This
spec quotes no price.

**Where the box is (task 3912, 2026-11-23).** The owner approved a GCP box
in place of the Hostinger KVM 2 of task 3786. `aroh-sandbox-1` is built in
`aroh-vpc`, with no external IP and no service account. This amends D187
decision 5 and D130.7 for the sandbox box only.

`docs/gcp_aroh.md` §4a holds its settings. SBX-G9 is done. SBX-G10, SBX-G11 and WS43-G1 are still open.

**The route from production is the narrowest path (SBX-G10, owner answer
`bc0016e4`, 2026-12-04).** The broker on the Hostinger gateway reaches
dockerd on the box through WireGuard, then through TLS on
`10.40.32.2:2376`. The box allows 2376 from one tunnel address only.

- WireGuard: two static keys and one UDP port open to one address, with no
  third party in the path.
- Not Tailscale: it puts a control plane of a third party in the production
  path, and the box has no `dev` tag on purpose.
- Not IAP: production then needs a Google credential and a long-running
  tunnel process, and IAP is the path for operator SSH.

**The proof of a compute run (task 5399).** `scripts/sandbox_box/prove_compute.sh`
runs one `compute` container on the box, by the image id, with the flags of
the broker. It proves gVisor, the pandas and duckdb sum, no network, the
read-only root and the compute limits, with one PASS line each.
`docs/gcp_aroh.md` §4a holds the five lines and the order of rung 6a′. The
scripts of SBX-G10 and the proof are built (tasks 5057 and 5399). This spec
records no run on the box or on production (read 2026-12-06).

**The memory of the box for compute (task 5399, 2026-12-06).** A compute
container has fixed limits: 1 CPU, 1 GB and 64 pids. The 64 MB of input and
the `/workspace` tmpfs count inside the 1 GB. `docker exec` streams the tar,
so the box holds no second copy (not measured). The worst sum is
`compute_max_total` (1) x 1 GB, plus `sandbox_max_total` (4) x 1 GB, plus 128
MB for the egress proxy. That is 5.1 GB of container caps, below the 6 GB
`MemoryMax` of `metorite-sandbox.slice`.

The one-org lock lowers the real peak. One box serves one org, so it runs
at most `compute_max_per_org` (1) compute container and `sandbox_max_per_org`
(2) other containers: 3.1 GB. The machine `n2d-standard-2` (2 vCPU, 8 GB)
fits the concurrency that the code allows today. The slice caps (1.8 CPU, 6
GB, 4096 tasks) do not change.

A raise of `compute_max_total` to 4, with 4 other containers, needs 8.1 GB.
That needs `n2d-standard-4` (4 vCPU, 16 GB), with the slice at 3.6 CPU,
`MemoryHigh=11G` and `MemoryMax=12G`. At 8 compute runs it needs
`n2d-standard-8` (8 vCPU, 32 GB). A resize stops and starts
`aroh-sandbox-1` with `gcloud compute instances set-machine-type`. The owner
of the project does it, and the commands go in the runbook
(`docs/gcp_aroh.md` §4a) in that change.

---

## 5. "Full capable" — what the code can reach

**The owner's question:** "Would that code have access to the CRM, the app,
and all endpoints to use as input data?"

**The answer.** Yes, as the member who asked, and through the same checks as
that member's own browser. It reads what the member can read. It writes only
what the member approves on a card. It never sees a provider token or a
platform key. Five rules make that true.

### 5.1 Rule 1 — the code acts as the member

- At the start of each build, smoke or run step, the broker mints one **run
  capability**. It is 32 random bytes. The gateway stores only its SHA-256.
- The capability maps to these values:
  - one organization, one member, one run and one thread,
  - one tool version and one phase,
  - a set of read scopes and a set of write scopes,
  - one expiry.
- The organization and the member come from the run binding
  (`executor._current_run_org()` and the run's member), never from input
  (R5e).
- The expiry is the end of the step or 15 minutes, whichever comes first. The
  end of the step revokes it.
- It is not a session cookie, not `GATEWAY_INTERNAL_TOKEN`, not an MCP OAuth
  token and not a provider token. Outside the door it opens nothing.
- It reaches the container in one environment variable, `METORITE_API_TOKEN`.
  The egress grant token of `maf_coding_engine.md` §7.3 uses the same path
  in its design. WS-43g is not built, so no such token exists in code yet.
- (SBX-4b, §12.4 decision 4) The build phase mints no capability. A door
  call from a build command gets 401. The smoke command gets one, and each
  round of the smoke test mints its own.
- A thief who copies it out of the container gets little. It opens only the
  door, as that member, for the step's scopes, until it expires. Each write
  still waits for that member's card.

**This amends one sentence of D83.** D83 says "the broker gives it no key".
For the `tools` target only, the broker gives the container this one
capability. It is the owner's call (SBX-Q6), and the slices that need it
wait for that call.

### 5.2 Rule 2 — one door, and the member's own checks

- **The door** is a set of gateway routes under `/sandbox/v1/`. The code
  calls it at one fixed name. On the Docker backend, that name is
  `metorite-api.sandbox`, and the egress proxy forwards it to the gateway.
  The proxy adds no header and holds no key. On the hosted backend, the name
  is `sandbox-api.metorite.com`.
- **The identity step** is a sibling of branch 0 of `get_current_user`
  (`external_agent_access.md` §10.1). It reuses branch 0's steps 3 to 7:
  - the route must be on an allowlist,
  - the row must be live,
  - the member comes from the row, never from a header,
  - the resolved organization must equal the row's organization.
- **Its review rule is branch 0's.** Each change needs an adversarial review
  and an independent verification before it merges.
- **The allowlist** is `SANDBOX_ROUTES`, a set of (method, route template)
  pairs. It holds each manifest row with `sandbox=True`, and it does not
  start from `MCP_ROUTES` (§12.2 decision 2). The four CRM timelines that
  hold mail are open since SBX-2b-1 (§12.2). A route that is not on the list answers 404. So "all endpoints" means every
  route that the list names, and a fence makes each new route a choice
  (SBX-F2).
- **The checks** are the route's own. The door calls the same handlers as
  the member's browser. So each permission check, each 404 for a row the
  member cannot see, and FORCE RLS at the `get_db()` seam apply unchanged.
  The door adds no SQL and no second permission model.
- **The stamp.** Each write of a tool carries the stamp
  `sandbox:<tool slug>:v<n>`. This form is decided (§12.5 decision 5,
  2026-11-27). The door takes it from `UserContext.sandbox`, never from a
  header. A Projects write copies it into `meta.via` through
  `record_activity` (D-PM-36). The timeline then reads "by Priya, through
  the tool `quote-pdf` v3". A CRM record write keeps no stamp (§12.5
  decision 5).
- **Limits.** 600 requests per step and 4 MB per response, both new. A page
  holds at most 100 rows, as on the MCP door. Past a limit, the door answers
  429.

### 5.3 Rule 3 — reads run, writes wait for the member

| Route class (`projects_ai_chat.md` §5.2) | What the door does |
|---|---|
| **A**, a read | Runs at once |
| **B**, a write the app can undo | Holds the request. A write reaches the door only as a row of `POST /sandbox/v1/batch`. A direct non-GET answers 403 `sandbox_read_only`. SBX-2d makes one exception: the class A read `POST /connections/api/{name}/read`, which is not a write (§12.2). The member's chat shows the confirmation card. On approval, the gateway runs the request as the member, through the route's own handler. On a refusal or a timeout, the code gets 403 |
| **C**, a write that is hard to undo | As B, one card for each request, with the counts first |
| **X**, excluded | 403 always. Deletes, grants, member and role writes, billing, sign-in, connector connect and disconnect, and admin routes |

- **The card shows the wire, not the model's words.** The door builds the
  card from the request it holds: the method, the route, the target row and
  each changed field. A model cannot describe a write as something else
  ("the card stopped matching the wire", WS-26d-write).
- **A batch.** (Decided 2026-11-27, task 3802, answer `55b542fc`.) Each
  write is a row of `POST /sandbox/v1/batch`. The member sees one card with
  one row for each class B row, through `request_confirmation(rows=…)`. The
  approved rows run one by one, not in one transaction. The card shows a
  result for each row. §12.5 holds the rules.
- **No person, no write.** The card passes `non_interactive_default="deny"`.
  A run with no chat gets 403 for every write.
- **The smoke step writes nothing.** Its capability holds no write scope. A
  write there answers 403 with `sandbox_read_only`, the code of SBX-2. The
  smoke report counts the writes that the code would have made.
- **The card times out** after `sandbox_approval_timeout_seconds` (default
  300). SBX-3a adds that setting, because no code holds it yet. The wait
  counts against the step's time budget (§12.5 decision 6).

### 5.4 Rule 4 — no secret enters the sandbox

- No provider token. Zoho, Gmail, Microsoft Graph and every connector of the
  integrations registry stay in the gateway. The code reads the CRM through
  the Metorite CRM routes, and the gateway calls Zoho with the organization's
  own credential. The same holds for mail and calendar.
- No platform key: no `GATEWAY_INTERNAL_TOKEN`, no Router key, no session
  secret, no signing key and no database URL.
- The broker's existing rule stands: no `--env` that holds a secret, and no
  mount that can hold a key (`maf_coding_engine.md` §7.1 rule 5).
- The token probe of WS43-F12 extends to every provider token of the
  organization and to the five platform secrets above (SBX-F4).

### 5.5 Rule 5 — the network is closed, except what a profile opens

**Egress profiles.** Each step gets one profile. The broker sets it, and the
code cannot change it.

| Profile | Allowed hosts | Used by |
|---|---|---|
| `build` | `pypi.org`, `files.pythonhosted.org`, `registry.npmjs.org`, and the door | The build step |
| `run` | The door, and the package hosts for a reinstall from the tool's own lock with hashes | The smoke and run steps |
| `web:<hosts>` | Each host the member approved on a card, by exact name | A step that needs a third-party host |

- (SBX-4b, §12.4 decision 3) **A step opens one host at a time.** The
  install runs with the two PyPI hosts only. The smoke command, and the run
  command of SBX-5, run with the door only. Decided 2026-11-27 (task 3986,
  answer `fd97a2bd`, SBX-Q2 residual). PyPI publishes its download counts, so
  a package host is a channel while a capability is live.
- **The default is `run`** for a stored tool, and `build` for a build.
  Nothing else is open. A host off the profile answers 403 at the proxy.
- **The proxy rules of WS-43g stand:**
  - no private address and no DNS in the container,
  - one DNS answer for each request,
  - ports 80 and 443 only,
  - one log line for each request.
- **Data or web, not both, by default.** A step whose capability holds a
  read scope gets no `web:` profile. A web host can receive whatever the code
  read, and the proxy cannot see inside TLS. To change this default is an
  owner call (SBX-Q2). If the owner allows both, the card must say "this
  code can read your Metorite data and send it to `<host>`".
- **A marked session gets no web profile.** When `egress.session_is_marked`
  is true (the session read untrusted mail or another untrusted answer), the
  broker refuses a `web:` profile for that run.

**The residual we accept.** A package host can see the names a build asks
for. An attacker cannot read PyPI's or npm's logs, so this is not a channel
back to the attacker. `upload.pypi.org` and every publish route stay off the
list.

### 5.6 Limits

The broker's settings of `maf_coding_engine.md` §7.1 rules 6 to 12 apply.
This spec adds one row for each step and no new mechanism.

| Limit | Build | Smoke | Run | Setting |
|---|---|---|---|---|
| CPU | 1 | 1 | 1 | `sandbox_cpus` |
| Memory | 1 GiB | 1 GiB | 1 GiB | `sandbox_memory` |
| One command | 300 s | 120 s | 300 s | `sandbox_exec_max_timeout_seconds` |
| The whole step | 600 s | 180 s | 900 s | `user_tool_step_seconds_<phase>`, new |
| Workspace disk | 2 GiB | 2 GiB | 2 GiB | `sandbox_workspace_quota_mb` |
| Package cache | 512 MiB | 512 MiB | 512 MiB | `sandbox_local_quota_mb` |
| Processes | 256 | 256 | 256 | `sandbox_pids_limit` |
| Containers of this target | 1 per org, 1 per box | same | same | `user_tool_max_per_org`, `user_tool_max_total`, new |

A step past its time budget is killed. Its run row reads `timeout`.

### 5.7 Prompt injection

Text that an attacker can write reaches this flow in two places. It reaches
the model that writes the code, from an email, a web page, a CRM note, a task
or an attachment. It also reaches the code at run time, as input data.

| Threat | Control |
|---|---|
| Injected text makes the model write hostile code | The code runs only in the sandbox, with the member's access as the ceiling. Every write waits for a card that shows the wire (§5.3). No secret is inside (§5.4) |
| The code sends member data out | No open host while the step can read (§5.5). No DNS. The proxy logs each request. The door limits the volume |
| Injected text tricks the member's card | The door builds the card from the held request, never from the model's text |
| A stored tool is a trojan for the next member | Org sharing needs a person who reads the code and the manifest (§8). A new version is not shared until that person approves it. Each member's run is still that member's access |
| Data the code returns carries new instructions | The tool's output goes back to the model inside the one untrusted frame (`acb_skills/untrusted.py`). The run then counts as marked (`egress.mark_untrusted_session`) |
| A build in a marked session | The build card says that the request came after untrusted content. A marked session gets no web profile |
| The code calls the door as another member or org | The capability row holds the member and the org. The door never reads either from the request. RLS answers zero rows for another org |
| A sandbox escape | gVisor in slice 1, a microVM at scale. With `runc`, the WS43-S1 residual stands, and §13 keeps production on `runsc` only |

**The control that matters most is the card.** The others shrink the blast
radius. Only the card stops a write the member did not mean.

---

## 6. The tool lifecycle

> The build, smoke test and run steps run on the coding harness of `maf_coding_engine.md` §18 (CA-14).

### 6.1 Gap detection and reuse (#234, #240)

> **D225 (2026-11-15).** The finder is the no-match path of `find_tools`
> (D222), not a second tool. The SBX-1 audit of 2026-11-26 fixed the shape
> below, and §12.1 lists its eleven decisions. An older line that says
> `find_tool` means this path.

**The rule.** The assistant may build a tool only when two things hold. One
`find_tools` call in the same run wrote a `tool_gaps` row with the outcome
`no_match`. The member approved the build card.

**Where the path runs (§12.1 decision 1).** The path is the branch of
`tool_packs.FindTools._find` where the rank gave no tool. It needs no
`tool_scope` entry, because `find_tools` never enters `_all_tools`. The gate
of `find_tools` is stricter than a scope entry:

- `executor._start_pack_turn` admits only the agent `orchestrator`, in a run
  that is not delegated. The room is the member's solo room with cards, with
  a thread, a bound org and a verified member.
- `executor._apply_pack_turn` offers the finder only in that run. A WhatsApp
  turn gets no finder.
- `tool_packs.tool_search_on` must name the org (`TOOL_SEARCH_ORGS`).
- SBX-1 adds two more conditions. The setting `user_tool_find_enabled` is on,
  and `_studio_member_open()` is true: `STUDIO_ORGS` names the org, and the
  member holds `feature:studio`.

**The hook (§12.1 decision 2).** `FindTools` takes an optional hook
`on_gap(query, live)`, as it takes the builder and the measure. So
`tool_packs` imports no gateway code. With no hook, the answer stays
`FIND_NONE` byte for byte. The description of `find_tools` does not change,
so the prefix of the cache stays stable. The orchestrator module `tool_gap_path`
makes the hook. It runs these steps in this order:

1. **The gate.** `_studio_member_open()` must be true. The org, the member,
   the thread and the run come from the run context only, never from a tool
   argument. An empty query writes no row.
2. **The compose check (D187, decision 7).** `routes/studio/actions.catalog_rows`
   runs before any session of the hook opens. `package_search.callable_catalog`
   then keeps a `manifest` row only when the member holds the feature of its
   app. It keeps a `logic` row only when the member holds `studio`. It drops
   each `workflow`, `integration`, `mcp` and `tool` row (fail closed). A
   lexical match on the title picks at most 20 rows. The check never calls
   `package_rows`.
3. **The library (D187, decision 6).** `package_search.search_visible` reads
   two sources in one session. The first is the packages that the member owns
   (`packages_store.list_summaries`), live and not archived. The second is
   the installs that reach the member (`resolve.visible_installs`), at a
   version. That read drops a paused, archived or expired install. The text
   of a hit is its name and its description, or the `name` and `purpose` of
   the manifest of an install. Python ranks the hits. A hit must share 2 or
   more content stems with the need, and the search keeps 5 at most.
4. **The run's own tools.** The 5 tools of the live list that share the most
   stems with the need. A tool of an MCP server does not count, because its
   name is not first-party text.
5. **One typed question** (D93, D100, decisions 4 and 5). One
   `decide_tools.ask_typed` call holds two items, with the purpose
   `tools.gap`. The first item picks the answer. The second item picks the
   category: one key of `skill_families.SKILL_FAMILIES`, or `other`. The
   call runs only when `decide_tools.typed_choices_on()` is true, and no
   session is open while it runs. `sure_choice` reads each answer.
6. **The record.** One `tool_gaps` row, through `gateway/studio/tool_gaps.record_gap`,
   in its own session.
7. **The log line.** `sandbox.tool.gap` of §9.1, with no need text.
8. **The answer.** `FIND_NONE`, then one fixed sentence for the outcome.

A fault or a timeout of 8 seconds in the hook gives `FIND_NONE` and no row.
The log line `tool_packs.find_gap_failed` names the error class only.

**What the model sees (decision 8).** The decide context holds the need,
ids and fixed sentences only: `pkg:<uuid>` with a count of shared words, the
first-party names of the live tools, and the catalog action ids. No text that
a member wrote in a package reaches it. The `candidates` column holds ids
only.

**The answers (decision 3).**

| The pick of the first item | `answer` | `outcome` | What the assistant does |
|---|---|---|---|
| `pkg:<app_id>` | `tool` | `reuse`, with `app_id` set | Tells the member about the app. `run_tool` comes with SBX-5 (§6.4) |
| `tool:<name>`, a live tool of the run | `tool` | `existing` | Uses that tool |
| `compose` (D187). The question offers it only with 1 or more callable rows | `compose` | `compose` | Offers a Studio skill or workflow of the action ids. No sandbox starts |
| `none` | `none` | `no_match` | Says that no tool does this yet. SBX-4 may then offer a build |
| `unsure`, no engine, or a pick below the threshold | `unsure` | `unsure` | Tries a candidate first, or asks the member |

SBX-1 returns no gap id. SBX-4 adds the gap id to the answer.

**A failed built-in tool (D187).** When a platform tool failed in this run,
the assistant passes its name as `failed_tool`. The checks skip that tool,
and the gap row names it (§6.7, level c). SBX-14 adds this. SBX-1 writes
`failed_tool` as NULL.

**Who the library search can see (D187).** The library search reads one
organization only. It keeps a package in two cases only: the viewer owns it
live, or an install at a version reaches the viewer. It never runs a bare
query over `apps`. Such a query would leak the private package of another
member into the candidates and the decide context (SBX-F23). A `system`
package is not in the search, because `system_contributions()` holds no name
or description. The `system` case comes back with the first system tool (§6.8).

**The build card.** Before a build, the member sees one card:

- what the tool will do, in one sentence,
- the read scopes and write scopes it asks for,
- the packages it may install,
- the estimated credits (§10),
- and, in a marked session, the line "This request came after content from
  outside your organization."

On a refusal, the gap row reads `declined`, and nothing starts.

(SBX-4b, §12.4 decision 12) The card of SBX-4b shows the `need` of the gap
row and the read scopes. It also shows the line "may download Python
packages from PyPI". It shows no credit estimate, because SBX-7 and the
price are not built.

**Why a fence and not a prompt.** `build_tool` takes the gap id. It refuses a
gap id that is not `no_match`, not from this run, or older than 30 minutes
(SBX-F8). So a model that skips the lookup gets a refusal, not a build.

### 6.2 Provision (#236)

- `build_tool` and `run_tool` call `broker.acquire()` with the new target
  `tools`. `MAF_CODING_SCOPE` takes `tools:<org>` or `tools:*`. An empty
  scope turns the target off. This scope entry is the feature flag.
- The container key is (organization, `user-tool`, thread), as the broker's
  rule 1 says. One thread keeps one container for its steps.
- The broker mounts the run-data dir at `/workspace/.run/` and the thread's
  output folder at `/workspace/outputs/`, as `maf_coding_engine.md` §16.3
  does. It mounts no tenant dir. A tool sees only the inputs of its own step.
- The broker counts this target against `user_tool_max_per_org` and
  `user_tool_max_total` (default 1 and 1) and against the broker's own caps.
  At a cap, the tool answers "the sandbox is busy, try again in a minute".
- **No fallback to the host,** as the broker's rule 14 says.
- (SBX-4b, §12.4 decisions 1 and 2) `build_tool` starts the container through
  `acquire_tool`, not `acquire()`. The mounts come from a sibling of the
  run-data dir, `.run-data/<org slug>/<thread slug>.user-tool/`. Its
  `outputs/` folder is `/workspace/outputs`, not the output folder of the
  thread.

**Short-lived, one for each thread (D187).** No member has a sandbox of
their own. A container serves the steps of one thread: the build, the smoke
test, the run and a repair. The reaper of the broker stops it after
`sandbox_idle_ttl_seconds` (600 s, `settings.py:1544`) with no step. It never
lives past `sandbox_max_lifetime_seconds` (7200 s, `:1545`). The container
never holds a tool between runs, because each run writes the stored version
into a fresh run-data dir (§6.4).

### 6.3 Build and smoke test (#237)

**The build** is a MAF harness session, the same as `code_task` on MAF
(`maf_coding_engine.md` §7.6). It gets `run_command`, the file tools over the
run-data dir, and the `build` profile. It must write one package in the MAF
skill format, so the existing `SkillsProvider` can load it.

(SBX-4b, §12.4 decision 3) The session runs its commands with
`--network none`. The step engine opens the `build` hosts for the install of
each round only.

(D187) The session runs on the one coding harness of CA-14 (D139), with the
profile `tool_builder`. The model is a setting (§6.9). The five files become
the files of one `app_versions` row (§7.2):

| File | What it holds |
|---|---|
| `SKILL.md` | `name` and `description` front matter, and how to call the tool |
| `tool.json` | The input schema, the output schema, the read scopes and the write scopes |
| `main.py` | The entry point. It reads `/workspace/.run/input.json` and writes to `/workspace/outputs/` |
| `requirements.lock` | Each package pinned, with a hash |
| `smoke.json` | One sample input and the checks on its output |

**The smoke test** runs `main.py` with the sample input, under a read-only
capability (§5.3). It passes when all four hold:

1. The exit code is 0.
2. The output matches the output schema.
3. The step stayed inside its limits.
4. No call hit a route outside the tool's declared scopes.

(Task 5354, 2026-12-05) The smoke command holds the token, and it can write
`pkg/`. So the engine keeps a host copy of the package files before the
command, at most the five files, each under `PACKAGE_MAX_BYTES`. After the
command, a `finally` puts back each changed file and removes each new name.
It logs `user_tool_build.smoke_wrote_pkg` with counts only. So each read of
the session file store gives bytes that the model wrote.

(Task 5354) The command can `chmod 555` the package dir. So the restore first
gives the owner `rwx` on `pkg/` and each dir below it, through
`safe_open.make_tree_writable`, and follows no link. The engine sets the
flag `restore_failed` before the restore, and clears it only when the
restore ends with success. So a restore that fails, or a cancel during it,
closes the build.

(Task 5354) A closed build fails the round with `smoke_restore_failed`. The session
file store refuses each read, list and check of a name. The next round
refuses and ends the build.

(Task 5354) A `revoke_step` that fails gets one more try. A second fault
fails the round with `smoke_revoke_failed`, and the next round refuses and
ends the build. A run step reads it as `run_revoke_failed`.

On a failure, the session may fix the code and run the smoke test again. It
has at most 3 rounds, inside the build budget of 600 seconds. Then the build
fails, and the gap row reads `build_failed`. The gateway stores nothing.

### 6.4 Run (#238)

- `run_tool(tool_id, inputs)` writes `inputs` to `/workspace/.run/input.json`,
  mints a capability with the tool's declared scopes, and runs `main.py`
  under the `run` profile.
- A first run after a build uses the package from the run-data dir. A later
  run materialises the stored version into the run-data dir.
- (D187) A `tool_id` is the id of the package, `apps.id`. A later run reads
  the files of the version that the caller runs (§7.2, §8.2). It writes them
  into a fresh run-data dir.
- (Amended 2026-11-27, task 3802, answer `55b542fc`.) The door holds each
  write of the code for a card (§5.3). After the member approves the card,
  the gateway runs each approved row as the member, through the route's own
  handler and checks. The rows run one by one, not in one transaction. The
  card shows a result for each row. This replaces the D187 text that applied
  proposed writes in one transaction (`ai_studio.md` §3.7). §12.5 holds the
  rules.
- The result is the files in `outputs/` and a JSON summary. The chat shows
  the files as artifact cards, as S8 does (`projects_ai_chat.md` §14). The
  summary goes back to the model inside the untrusted frame.
- Each step writes one `user_tool_runs` row (§7).

### 6.5 Persist on success, and only then (#239)

**A tool becomes a registry row only when its first real run succeeds.**
Success means all three:

1. The smoke test passed.
2. The first real run exited 0, and its output matched the schema.
3. No door call answered 5xx, and no write that the member approved failed.

(D187) Then, at the end of that run, the gateway writes the tool into the
one library, in one transaction, through `packages_store.py`:

- a private package (`create_package`), whose manifest names the logic
  module (§7.1),
- version 1 with its five files (`publish_version`, and the files of §7.2).

The owner runs it with no install, as the author of a package does. A share
is an install (§8).

**Before that, nothing is kept.** Until then, the package lives only in the
run-data dir, which the host deletes at the end of the run
(`maf_coding_engine.md` §16.3). So a failed build leaves no row, no file and
no blob. Only its `tool_gaps` row and its `user_tool_runs` rows stay.

**The member has the last word.** The result card shows "This is wrong" for
24 hours. If the member presses it, the gateway deletes the tool, while it
still has one version and no run by another member. The gap row then reads
`build_failed`. (D187) The delete is the delete path of the package store
(`packages_store.py`, A5c-1).

A new version follows the same rule. The member asks for a change, the build
makes a new package, and the new version row lands only after its first real
run succeeds.

### 6.6 Reuse

- `find_tool` puts stored tools first (§6.1 step 1).
- The assistant's system text lists at most 20 of the member's visible tools,
  by last use, with one line each. It does not inject each tool as a
  function, because each function costs context on every turn (WS-23).
- `run_tool` reads the version to run from the pin rule of §8.2.

### 6.7 Repair (D187)

**The rule.** When a tool fails, the assistant reads the error, builds the
next version, runs it, and keeps it only if that run succeeds. The rules of
§6.5 bind each new version. A repair never widens a tool.

**The signals.** Three signals start a repair, and nothing else does:

1. The run exits with a code that is not 0.
2. The output does not match the output schema of `tool.json`.
3. A door call answers 5xx.

§12.12 decision 3 narrows signal 3 for SBX-12a. Vijay chose that
narrowing in answer `38c0017b` (2026-12-02). A refusal is not a signal. A 403 for a declined card, a 404 and a 429 are
answers. A timeout and a limit kill are not signals in this version, and the
assistant reports them to the member. A door 5xx can be a fault of the
route, so the assistant also files it to the failure log (level c).

**The cap.** One failed run gets at most **1** repair build. That build has
the 3 smoke rounds of §6.3, inside the same build budget of 600 seconds. If
the new version fails too, the assistant stops and tells the member what
failed. The setting is `user_tool_repairs_per_run`, default 1 (SBX-F17). It
matches `MAX_MUTATION_ATTEMPTS = 1` of self-mutation
(`orchestrator/mutation.py:47`).

§12.12 holds the buildable form of SBX-12.

**What the repair reads.**

- The error class, the exit code and the last 4 KB of the output. The run
  merges standard error into it (§12.12 decision 4).
- The `user_tool_runs` row of the failed run (§7.3), and the files of the
  version.
- The error text reaches the model inside the untrusted frame
  (`acb_skills/untrusted.py`), because input data can shape it.
- The smoke test of the repair also runs the input of the failed run, with a
  read-only capability (§5.3).

**A repair keeps the contract.** The new version keeps the input schema, the
output schema, the read scopes and the write scopes of the version that it
repairs. A change to any of them is a new version that the owner asks for.
So a repair never needs a new review of its scopes.

**Writes that landed.** A run can write before it fails. The repair build of
the new version makes no write, because its test and its first run are dry.
The repair card and the repair answer name the writes of the failed run that
landed (§12.12 SBX-12b1, D3 and D4). The card of the next run of the new
version does not name them, because no store holds them.

Each write of the new version waits for a new card (§5.3). So the member
reads which writes landed before the member ticks a write again.

**The three levels.**

| Level | What failed | What the assistant does | Who runs the new version |
|---|---|---|---|
| **(a)** | The member's own tool | Builds version N+1 in the sandbox, runs it, and keeps it only on success | The owner. `apps.live_version` moves to N+1 |
| **(b)** | An installed tool of another member | The same steps. Version N+1 lands in the same package, as a repair of this member | This member only, through a private pin (§8.2). Each other member keeps the approved version until a holder of `studio:publish` moves the pin |
| **(c)** | A built-in platform tool | Changes no platform code at run time. May build a private workaround now, through `find_tool` with `failed_tool` (§6.1). Files the error to the tool failure log | This member, until the fix ships |

**Level (b) in the store.** Today `packages_store.py` writes only the
packages of their owner. SBX-12 adds one path: a member who runs an
installed package may add a repair version, for their own use. The
version row names that member in `published_by`. The `live_version` of the
owner and each install keep their version. This path is the one exception to
D180.2, and one function of the store holds it.

**Level (c), the report.** Metorite task 1793 owns the tool failure log.
The spec of the failure store is `tool_failure_log.md`. A report holds:

- The name of the built-in tool, the error class and the run id.
- The gap category, and whether a workaround worked.
- The error text and the workaround code, only with the consent of the
  member. One consent covers one report (SBX-Q8, as D126 does for a chat).

**Level (c), the fix.** A coding agent turns a report into a PR on the
built-in tool, under the D145 loop and its review. The fix reaches every
organization at the next daily release. Then the gateway archives each
workaround install that names the fixed report, through the disposal path
(`package_host.md` §5.3). The member gets a note in the bell.

**Not self-mutation.** `attempt_self_mutation` (`orchestrator/mutation.py:356`)
serves the first-party organization only (`mutation.py:259`). It changes
platform code, and a person approves its push. A tenant run never calls it.
Level (c) uses the failure log and the PR loop.

### 6.8 Platform adoption (D187)

**The rule.** A tool serves all of Metorite only as first-party code in the
repository: a Studio B4 module (`ai_studio.md` §3.7) or a platform tool. It
goes through a PR and the review of its risk tier. A release then ships it
as a `system` install, which is a file of `package_host.md` §3.3.

**What never happens.**

- Nobody copies a running tool from one organization into another.
- No code of a tenant enters the repository without the consent of that
  organization. The code is theirs, and it can hold their business rules.
- No text, code or data of a tenant reaches another tenant or the counts.

**The signals.** Only counts cross tenants. They rank the candidates:

- the runs and the success rate, by gap category,
- the number of organizations with a gap in the same category,
- for a built-in tool, the failures by tool name and error class.

A category is a slug from the fixed list of §7.4, so it carries no tenant
text. The counts sum across organizations and name none.

**Who sees the counts.** A platform admin, in one view of the Operator
Console. The view shows counts only, as §9.2 says (D64.5). SBX-16 builds it
after SBX-5, so it is a later slice.

**The path.**

1. The counts name a candidate category.
2. A Metorite engineer writes the first-party module from the need alone. To
   start from the tool of a tenant, the engineer needs consent first.
3. An owner of the source organization approves one card, for one tool and
   one version (SBX-Q9, SBX-17). The PR names that consent record.
4. The PR follows the D145 loop. The daily release ships the `system`
   install.
5. The tool of the source organization runs until its owner archives it.
   `find_tool` ranks the `system` package first (§6.1).

### 6.9 Building blocks for the model (D187)

**The image.** `apps/services/orchestrator/sandbox/requirements.in` names 31
packages. `requirements.txt` beside it pins each one with a hash.

| Set | Packages |
|---|---|
| Data, spreadsheets, charts and simple PDFs | pandas, numpy, openpyxl, matplotlib, pypdf, fpdf2, markdown, tabulate, pyyaml, python-dateutil, requests |
| Business documents | python-docx, python-pptx, xlsxwriter, reportlab, pdfplumber, pillow |
| Analysis and charts | scipy, seaborn, networkx |
| HTML, XML and templates | beautifulsoup4, lxml, jinja2 |
| The data toolkit | duckdb. Only `sandbox/data_engine.py` imports it |
| Codes, 3D files, math, charts and models (task 5546) | segno, qrcode, python-barcode, trimesh, sympy, plotly, scikit-learn |

**Nothing installs at run time** (`requirements.in:16`). A build may install
any wheel that its lock pins with a hash, through the egress proxy (§5.5,
§12.4 decision 6). SBX-5 owns the package rules of `ai_studio.md` §19.5,
and no tool persists without them. B8 states those rules for Studio. The
proxy is WS-43g1 (task 4009, PR 2887), merged on 2026-11-27 (`d2bffe963`).

**The door client (new).** One small Python module in the image,
`metorite_door`. A tool imports it to call Metorite as the member.

- It reads `METORITE_API_TOKEN` and calls the fixed door name of §5.2.
- It reads a list page by page, at most 100 rows each.
- It handles the answers of §5.3: a held write, a 403 and a 429.
- It uses `requests`, which the image holds, so it adds no package.

So a tool never writes HTTP by hand, and the model has less code to write.
SBX-13 adds it beside `sandbox/data_engine.py`, with the same read-only copy
(`Dockerfile.coding-sandbox:100`).

**The harness and the model.** The build runs on the one coding harness
(D139, CA-14), with the profile `tool_builder`. The model is a setting,
`user_tool_build_model`. It holds a Router tier name, as `mutation_model`
does (`settings.py:1579`). Its default is an Opus or Sonnet class model.

### 6.10 What makes it fast (D187)

1. **Reuse first.** `find_tool` returns a stored tool or a path with no
   code before any build. One decide question serves the checks (§6.1).
2. **No install at run time.** The image holds the 24 packages (§6.9).
3. **One warm container for each thread.** The build, the smoke test, the
   run and a repair use the same container (§6.2).
4. **The door client.** The model has less code to write, so a build needs
   fewer smoke rounds (§6.9).
5. **A repair keeps the contract.** No scope review waits (§6.7).
6. **The image is on the box first.** SBX-15 pulls it by digest when the box
   starts.

---

## 7. The registry schema (#235)

**(D187) One library.** A user tool is a Studio package, so the package
store of `ai_studio.md` A3 and A4 is its registry. This spec drops its own
tables `user_tools` and `user_tool_versions`, and nobody built either. It
keeps three new tables: `user_tool_runs`, `tool_gaps` and
`sandbox_capabilities`. It adds two nullable columns and one trigger to
`app_versions` (§7.2).

Each tenant table follows R5a: `organization_id`, the generated RLS
migration, and `tests/unit/test_tenant_coverage.py`. (D187) Each migration is
expand-only (R6): new tables, nullable columns or columns with defaults, and
no change to an existing row. Its number is the next free number at build
time (R1). Every query runs against a real Postgres as the NOBYPASSRLS app
role before anyone trusts it (R8).

### 7.1 A tool is a Studio package (D187)

A tool is one row of `apps` with `format = 'manifest'`
(`infra/postgres/322_apps_format.sql`). `gateway/studio/packages_store.py` is
its one writer. The manifest names one logic module with `runtime.kind`
`sandbox`, or `packages` for an install at build time (`ai_studio.md` §19.3,
B7). The module entry holds the input schema, the output schema and the
scopes. So the catalog, the validator and the reviewer read them with no
code.

(Amended by §12.6 decision 3.) A sandbox-built tool adds no manifest key.
Its `tool.json` in `app_versions.files` holds the schemas and the scopes,
and the root `runtime` key of B7 holds `kind` and `packages`.

Each column of the dropped `user_tools` table has a home:

| Was in `user_tools` | Now |
|---|---|
| `slug`, `name`, `description`, `owner_email` | The same columns of `apps` |
| `visibility` | The scope of each install: `private`, `group:<slug>`, `org` or `system` (`package_host.md` §6.1) |
| `status` | `apps.status`, and the `state` of each install: `active`, `paused` or `archived` |
| `latest_version` | `apps.live_version`, the pointer of the owner |
| `org_version` | `package_install.version` of the group or org install |
| `approved_by`, `approved_at` | The approval record of `ai_studio.md` J2 and `package_host.md` PKG-11 |
| `disabled_by`, `disabled_at`, `disabled_reason` | An install in `paused`, and its audit row with the reason |
| `last_run_at` | The newest `user_tool_runs` row of the package |
| `search` | (§12.1 decision 6) A rank in Python at query time, over the two reads of `package_search.search_visible`: the live packages that the member owns, and the installs that reach the member. No SQL full text, and no index until a measurement asks for one |

### 7.2 A version and its files (D187)

**A version is a row of `app_versions`** (`infra/postgres/114_custom_apps.sql:42`).
`publish_version` (`packages_store.py:1001`) and `rollback` (`:1051`) write it.
The store never updates or deletes a version row (`:49`).

**The five files live in a new column of that row.** No column of
`app_versions` can hold them today. Its columns are `id`, `app_id`,
`version`, `manifest`, `bundle_html`, `bundle_sha256`, `release_notes`,
`scope_set_hash`, `published_by`, `published_at`, `review_status` and the
generated `organization_id`. A package writes `bundle_html = ''`
(`packages_store.py:182`).

| Column | Type | Notes |
|---|---|---|
| `files` | `jsonb` | Null. Path to text: `main.py`, `tool.json`, `requirements.lock`, `smoke.json` and `SKILL.md`. At most 5242880 bytes of JSON text (STU-CAP-1) |
| `files_sha256` | `text` | Null. The SHA-256 of that JSON text |

**Why a column, and no other place.**

- `app_versions.manifest` holds validated data, and the resolve and the
  catalog read it (`package_host.md` §5.2). Code in it would grow each of
  those reads.
- `bundle_html` holds the HTML entry of an App Workshop app. Two meanings for
  one column is a defect.
- `app_files` (`115_app_files.sql`) mirrors a draft. It has no version, and
  its rows change. A tool keeps no draft: until its first good run, its files
  live only in the run-data dir (§6.5). (D245.8) A Studio build writes a
  module into the draft of a package after a good run (`ai_studio.md` §6.6).
- One row is one version. So the files, the manifest and the hash commit
  together.

**Expand only (R6).** `ADD COLUMN IF NOT EXISTS`, nullable and with no
default, so the ALTER rewrites no row. A CHECK holds the size and the shape
of a JSON object. Each old row passes it, because it holds NULL. A trigger
refuses each change of `files` after the INSERT, as `apps_format_fixed` does
for `apps.format` (`322_apps_format.sql:100`). Old code names no new column.

**SBX-5 adds it.** It adds both columns, the CHECK and the trigger. It also
makes `publish_version` write the files, and `rollback` copy them with the
manifest.

**`tool.json`** also holds the image digest of the build. For a workaround
(§6.7, level c), it names the built-in tool and the id of the report.
(Amended by §12.6 decision 3.) The SBX-F12 rule is now "the lock and
`runtime.packages` agree", because the manifest has no tool entry.

**Who reads the files.** `run_tool` reads the files of the version that the
caller runs (§8.2), and writes them into a fresh run-data dir (§6.4). An
approver reads them on the approval card (§8.1).

### 7.3 `user_tool_runs` — one row for each step

> **SBX-4 adds this table** (§12.1 decision 9). SBX-1 adds `tool_gaps` only,
> because no step runs before SBX-4.

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` | Primary key |
| `organization_id` | `uuid` | Not null. RLS |
| `app_id`, `version` | `uuid`, `int` | (D187) The package and its version. Null for a build that did not persist. No foreign key, so the row stays after a delete |
| `gap_id` | `uuid` | Null |
| `repair_of` | `uuid` | (D187) Null. The failed run that this repair answers (§6.7) |
| `signal` | `text` | (D187) Null. `'exit_code'`, `'schema'` or `'door_5xx'`, the signal of a failed run (§6.7) |
| `member_email`, `run_id` | `text` | The member and the agent run |
| `thread_id` | `text` | Null. The chat thread. It references `chat_session (id)` with ON DELETE SET NULL, so a Delete of the chat keeps the row (§12.4 decision 10) |
| `phase` | `text` | `'build'`, `'smoke'` or `'run'` |
| `backend` | `text` | `'docker-runc'`, `'docker-runsc'`, `'remote-runsc'` (D187) or `'e2b'` |
| `outcome` | `text` | `'succeeded'`, `'failed'`, `'timeout'`, `'refused'` or `'cancelled'` |
| `exit_code` | `int` | Null |
| `wall_ms`, `cpu_ms`, `peak_mem_mb` | `int` | Measured by the broker |
| `api_reads`, `writes_held`, `writes_approved`, `writes_refused` | `int` | Counted by the door |
| `egress_bytes` | `bigint` | From the proxy log |
| `credits` | `numeric` | Null until SBX-7 |
| `error_class` | `text` | Null. A fixed list, never free text |
| `started_at`, `ended_at` | `timestamptz` | |

### 7.4 `tool_gaps` — one row for each no-match call of `find_tools`

| Column | Type | Notes |
|---|---|---|
| `id` | `uuid` | Primary key |
| `organization_id` | `uuid` | Not null. RLS. The column DEFAULT is the bound tenant, so the writer passes no org |
| `member_email` | `text` | Not null, lower case. The verified member of the run |
| `thread_id` | `text` | Not null. It references `chat_session (id)` with ON DELETE CASCADE, as 459 does (§12.1 decision 11). The writer selects the chat under the bound tenant, so a chat of another org, or no chat, gives no row |
| `run_id` | `text` | Not null. The agent run |
| `need` | `text` | 1 to 280 characters, written by the model. It stays in the tenant |
| `category` | `text` | One key of `skill_families.SKILL_FAMILIES`, or `other` (§12.1 decision 4). The CHECK holds the shape `^[a-z0-9-]{1,40}$`, and a Python test pins the set. It carries no tenant text |
| `candidates` | `text[]` | At most 10 ids: `pkg:<uuid>`, a first-party tool name or a catalog action id (decision 8). No id holds a space |
| `answer` | `text` | `'tool'`, `'compose'` (D187), `'none'` or `'unsure'` |
| `outcome` | `text` | `'existing'`, `'reuse'`, `'compose'` (D187), `'no_match'`, `'unsure'`, `'declined'`, `'built'` or `'build_failed'` (decision 3). SBX-1 writes the first five |
| `app_id` | `uuid` | (D187) Null. The package that answered or that the build made. No foreign key |
| `failed_tool` | `text` | (D187) Null. The name of a failed platform tool (§6.7, level c). A platform name, never tenant text. SBX-14 writes it |
| `created_at` | `timestamptz` | |

`gateway/studio/tool_gaps.py` is the one module that runs SQL on the table.
The index `(organization_id, created_at DESC)` serves the gap view. The member
purge (`routes/admin/members.py`) deletes the rows of a leaver, because the
need is text about the member's work. A Delete of the chat deletes its rows
(the cascade).

### 7.5 `sandbox_capabilities` — the capability lookup

The door reads a capability before it knows the tenant. A RLS table cannot
serve that read. So this table goes in `gen_tenant_migration.EXEMPT`, with the
same reason as the token table of `external_agent_access.md` §10.3.

| Column | Type | Notes |
|---|---|---|
| `token_sha256` | `text` | Primary key |
| `organization_id` | `uuid` | Not null |
| `member_email`, `run_id`, `thread_id` | `text` | Not null |
| `app_id`, `version` | `uuid`, `int` | (D187) The package and its version. Null during a build |
| `phase` | `text` | Not null |
| `read_scopes`, `write_scopes` | `text[]` | Not null |
| `expires_at` | `timestamptz` | Not null |
| `revoked_at` | `timestamptz` | Null |

A sweep deletes rows 1 day after `expires_at`. The table never holds the
token itself.

---

## 8. Review controls (#241)

**(D187) Sharing goes through the package host.** A tool is a package, so a
share is an install at a scope of `package_host.md` §6.1. Promotion moves the
same install to a wider scope, and it never copies the package (PKG-11,
`ai_studio.md` J2). This section adds the rules that hold because a tool
runs code.

### 8.1 Who can do what

| Act | Who | Card or check |
|---|---|---|
| Build a tool | (D187) Any member with `feature:studio`, when the scope names the org | The build card (§6.1) |
| Run a private tool | Its owner | Write cards (§5.3). (D187) No approval: D180.2 lets an owner publish for their own use |
| Share a tool with named people, a group or the org (D187) | Its owner asks, and a holder of `studio:publish` approves one version | The approver reads the five files, the scopes, the package list and the last 5 runs |
| Run an installed tool (D187) | Each member that the install reaches | That member's own access and cards. A shared tool shares code, never authority |
| Add a repair version (D187) | A member whose run of an installed tool failed (§6.7, level b) | The rules of §6.7. The version runs for that member only |
| Move the pin of an install (D187, §12.7 decision 8) | The owner of the package, who holds `studio:publish` | Only to an approved version, and another holder approves it (PKG-Q10). One exception (STU-CF-1a, owner "yes go", 2026-12-07): in the org install the owner approves their own version that is not a tool, behind `STUDIO_SELF_INSTALL_ORGS` |
| Disable a tool | Its owner, or a holder of `studio:publish` (D187) | Each install goes to `paused`. Running steps finish, and no new step starts |
| Revoke a tool (§12.7 decision 9) | A holder of `studio:publish` (D187) | Each non-private install is removed (PKG-8e), and the package is paused. SBX-6 builds no archive writer. The no-match path of `find_tools` never returns it again (§12.1 decision 6) |

**(D187) A code package needs the approval at each scope past private.**
`package_host.md` §6.1 lets a member with `feature:studio` install a package
for a group. That fits a declarative package. A package with a `sandbox` or
`packages` module runs code for each viewer. So an install of it for named
people, a group or the org waits for the approval of one version.

**(D187) The approver holds `studio:publish`.** D130.3 named a new
permission, `tools:approve`, and no code holds it. `studio:publish` exists
(`acb_auth/permissions.py:198`), and D180.3 makes it the gate of a share of a
package to others. A tool is now a package, so one object gets one gate. A
second permission for the same act on the same object would be a second
seam. The owner holds it through `*`, and an admin can grant it to one
person (D180.3, D180.4).

### 8.2 Versions and pins (D187)

- A version is immutable (§7.2).
- The owner runs `apps.live_version`.
- Each other member runs the `version` of the widest install that reaches
  them, as the resolve picks it (`package_host.md` §5.2, `resolve.py:126`).
- A repair version of level (b) runs only for its author. The author gets a
  private install of the package at that version. `run_tool` reads the
  private pin of the caller first, with the limit of q1a (§12.12). The menus
  still show the widest install.
- A new version never moves the pin of an install. The pin moves only through
  the PKG-8b route (§12.7 decision 8). One exception exists. A level (b)
  repair moves the private pin of its author, and no other install (§12.12
  SBX-12c).
- A move back to an earlier version waits for a later slice (§12.7
  decision 8).
- `run_tool` refuses a version that the caller may not run, and an install
  that is not `active`.

### 8.3 Kill switches

- `MAF_CODING_SCOPE` without `tools:` stops every build and every run.
- (D227, §12.7 decisions 1, 2 and 10) `user_tool_disabled_orgs` stops one
  org, or every org with `*`. It reloads on SIGHUP. It replaces the unbuilt
  switch `user_tool_runs_enabled`, which no code holds.
- (D187) A holder of `studio:publish` pauses one install, and the disposal
  path removes its contributions at once (`package_host.md` §5.3).
- (D187) `user_tool_repairs_per_run` set to 0 stops each repair and keeps
  the runs.

### 8.4 Audit (D187)

Each act writes one audit row in the transaction of the act, through the
seam that owns the act. A version and a rollback write `app_audit` through
`packages_store.py`. A share, an approval, a pin, a pause and an archive
write the record of J2 and PKG-11. The row holds the actor, the package, the
version and the reason.

Each Projects write that a tool makes carries the stamp
`sandbox:<slug>:v<n>` in `meta.via` (§5.2). This form is decided (§12.5
decision 5, 2026-11-27). A CRM record write keeps no stamp, because its rows
have no `via` field.

---

## 9. Instrumentation and documentation (#242)

### 9.1 Log lines

One JSON line for each event, through `acb_common.get_logger`:

| Event | Fields |
|---|---|
| `sandbox.tool.gap` | org, member, run, category, answer, outcome |
| `sandbox.tool.build` | org, run, gap id, outcome, wall ms, smoke rounds |
| `sandbox.tool.run` | org, run, tool id, version, backend, outcome, wall ms |
| `sandbox.door.call` | org, run, method, route template, status |
| `sandbox.door.write_held` | org, run, route template, class, decision |
| `sandbox.capability` | org, run, phase, minted or revoked |

No line holds input data, output data, a need text or a token.

### 9.2 The tool-gap counter

- **For the organization.** An approver sees the gaps of their own
  organization: the need, the category and the outcome. The route is
  `GET /studio/tool-gaps` (§12.1 decision 10). It gives the counts by outcome
  and by category for 30 days, and the 50 newest rows. SBX-1b shows them on
  `/studio`.
- **For our team.** The Operator Console sees counts by `category` and
  outcome, across organizations, and nothing else. D64.5 lets an operator
  reach the commercial record only, so no `need` text leaves the tenant.
- **What it is for.** A category with many `built` or `build_failed`
  outcomes is a tool we should build properly. The weekly list goes to the
  board as a candidate, never as an automatic build.
- **(D187) The adoption counts.** SBX-16 adds the counts of §6.8 to this
  view. They are the runs and the success rate by category, and the
  organizations for each category. They also count the failures of each
  built-in tool by error class. The view names no organization. A candidate
  becomes a platform tool only through §6.8.

### 9.3 Documentation

- `docs/agent_sandbox.md`, the member guide: what a tool can do, what it can
  never do, and what each card means. It says only what is built.
- A runbook section in the same file. It tells an operator how to disable
  one tool, how to stop every run, and how to read the log lines of §9.1.

---

## 10. Metering

Sandbox time is AI work, so it uses AI credits through the one entitlement
seam and the one usage ledger. It adds no second meter.

- **§12.9 holds the buildable design** (audit of 2026-12-01). Each step writes
  one `usage_event` row, in wall seconds of one container lease. vCPU-seconds
  and GiB-seconds wait for a backend that measures CPU time.
- The gateway cannot call `POST /usage/record`: it takes the Internal token of
  the Router only. Two new Console routes replace it, behind a new capability
  `sandbox_meter`: one admits a step, and one records it. The Console prices
  the step. The gateway sends only seconds. A new row `sandbox` in
  `task_catalog` needs one Console migration.
- The spend gate `credits.decide_spend` is in the Console. The admit route
  calls it before a step starts, and a missing price refuses the step.
- The model tokens of the build session and of `find_tool` meter as they do
  today, through the Router.
- A hard cap stops a build or a run before it starts when the organization
  has no credits (D19.3).
- **The price is the owner's call** (SBX-Q4). The proposal: cost plus the
  per-tier margin of `credit_pricing.md`, priced from the backend's real
  vCPU-second rate. On the Docker backend that rate is near zero, so the
  proposal is a floor of 1 credit for each step.

---

## 11. Fences (R7)

Every fence is a new test. Each one is verified red first. The ones on auth,
tenancy and outward writes also get mutation testing
(`engineering_practice.md` §4).

| # | Test file | What breaks it |
|---|---|---|
| SBX-F1 | `tests/unit/test_sandbox_capability.py` | A capability takes its org or member from input, works after its step ends or after 15 minutes, works for another org, or holds a write scope in the smoke step. (SBX-3) Or it holds a write scope outside `SANDBOX_WRITE_SCOPES`, outside the run phase, or with no package and version. Its R8 half runs on a real database: a door read for a row of another org returns no row |
| SBX-F2 | `tests/unit/test_sandbox_routes_coverage.py` | A route in `SANDBOX_ROUTES` has no class, a class X route is on the list, or a row joins with no `sandbox=True` on its own line (§12.2 decision 11). (SBX-3, §12.5 decision 3) A row of `SANDBOX_WRITE_ROUTES` is not class B or C, is a GET or a DELETE, or is not one of the 29 rows of §12.5. A row joins the write door only with `sandbox_write=True` on its own line |
| SBX-F3 | `tests/unit/test_sandbox_door_writes.py`, and `tests/unit/test_sandbox_held_card.py` (SBX-3b) | A class B or C request runs with no card, a run with no chat gets a write, the card text comes from the model and not from the held request, a refused card lets the write run, or a Projects write lands without `meta.via = sandbox:…`. (SBX-3) A timed-out card lets the write run, an unticked row runs, or a late answer runs a row. Its R8 half runs on a real database (§12.5 done-when 12 and 23) |
| SBX-F4 | `tests/unit/test_sandbox_no_secrets.py` | The container's environment or file system holds a provider token of the org, `GATEWAY_INTERNAL_TOKEN`, the Router key, the session secret, the signing key or a database URL. It has a `sandbox_docker` half |
| SBX-F5 | `tests/unit/test_sandbox_egress_profiles.py` | A host off the profile passes, a step with a read scope gets a `web:` profile while SBX-Q2 has its default, a marked session gets one, or the code changes its own profile |
| SBX-F6 | `tests/unit/test_sandbox_door_identity.py` | The door's identity step skips a branch 0 step, reads the member from a header, falls through to branch 1a, or a refused request leaves a tenant bound. Its source is pinned by digest, as branch 0's is |
| SBX-F7 | `tests/unit/test_user_tool_injection.py` | (§12.1 decision 1) The find half: the no-match hook reaches a run with `user_tool_find_enabled` off, an org off `STUDIO_ORGS` or `TOOL_SEARCH_ORGS`, a member without `feature:studio`, a delegated run, an agent other than `orchestrator` or a WhatsApp turn. `find_tools` or the hook is in `_collect_injectable_platform_tools()`. The hook takes the org, the member, the thread or the run from a tool argument. The build half: `build_tool` or `run_tool` reaches an agent with no `tool_scope`, a run whose org the scope does not name, or a run with no chat for `build_tool` |
| SBX-F8 | `tests/unit/test_tool_gap_detection.py` | The record half (SBX-1): a no-match call writes no row or two rows, a row does not follow the map of §12.1 decision 3, or a ranked call, a refusal, a fault or a timeout writes a row. The build half (SBX-4): `build_tool` runs with no gap id, with a gap id that is not `no_match`, from another run, or older than 30 minutes, or with no approved build card |
| SBX-F9 | `tests/unit/test_user_tool_registry.py` | R8, on a real database as the NOBYPASSRLS role. (D187) A package persists after a failed smoke test or a failed first run. A failed build leaves a file, a blob or a package. RLS shows a package or a `tool_gaps` row to another org. A private tool shows to another member |
| SBX-F10 | `tests/unit/test_user_tool_versions_immutable.py` | (D187) Any code issues an `UPDATE` of `app_versions.files`, or the trigger of §7.2 lets one through on a real database |
| SBX-F11 | WS43-F1, `tests/unit/test_sandbox_broker_seam.py`, extended | A module outside `sandbox_broker.py` imports `e2b` or starts a `docker` process, or the `tools` target falls back to the host |
| SBX-F12 | `tests/unit/test_user_tool_build.py` | A build package lacks a file of §6.3, a lock line lacks a hash, the smoke test runs more than 3 fix rounds, or a build passes the smoke test with a call outside its scopes. (D187) Or the store keeps a version whose `tool.json` and manifest entry differ |
| SBX-F13 | `tests/unit/test_user_tool_review.py` | (D187) A member who is not the owner runs `apps.live_version`, a new version moves the pin of an install, or a member without `studio:publish` approves, moves a pin or revokes. A code package gets an install for named people, a group or the org with no approved version. A paused install starts a step |
| SBX-F14 | `tests/unit/test_user_tool_audit.py` | A share, approval, pin, disable or revoke writes no audit row |
| SBX-F15 | `tests/unit/test_sandbox_log_lines.py` | A log line of §9.1 holds input data, output data, a need text or a token, or the operator view returns a `need` text |
| SBX-F16 | `tests/unit/test_sandbox_metering.py` | A step ends with no usage event, or a step starts for an org at its hard cap. (D227) Or a step starts while the `sandbox` price row is missing |
| SBX-F17 | `tests/unit/test_user_tool_repair.py` | (D187) A repair starts on a signal outside §6.7, or one failed run gets a second repair build. A repair changes a schema or a scope. A level (b) version runs for a member who is not its author, or moves a pin or the `live_version` of another member |
| SBX-F18 | `tests/unit/test_tool_compose_check.py` | (D187) The no-match path writes `no_match` when the decide answer is `compose`, `build_tool` takes a `compose` gap, or the compose check offers a catalog row that the member cannot call. A `workflow`, `integration`, `mcp` or `tool` row reaches the decide context. The hook opens a session while `catalog_rows` runs. It proves done-when 6 and 9 of §12.1 |
| SBX-F19 | `tests/unit/test_no_platform_patch_at_run_time.py` | (D187) A level (c) path writes into the repository or calls `attempt_self_mutation`. A failure report holds error text or code with no consent row of the member |
| SBX-F20 | `tests/unit/test_tool_adoption_counts.py` | (D187) The view of §6.8 returns a value that is not a count, a category slug, a built-in tool name or an error class, or it names an organization |
| SBX-F21 | `tests/unit/test_sandbox_remote_backend.py` | (D187) The `docker-remote` backend binds a mount of the gateway host, runs `runc` in production mode, or gives `DOCKER_HOST` to a child that is not `docker`. (SBX-15b) A remote `tools` copy carries the working dir of the member, or the remote proxy takes a bind mount. It has a `sandbox_docker` half, and `test_sandbox_broker_tools.py` holds done-when 15 of §12.10 |
| SBX-F22 | `tests/unit/test_sandbox_door_client.py` | (D187) The door client reads an env value other than `METORITE_API_TOKEN`, calls a host other than the door name, or the image lacks it |
| SBX-F23 | `tests/unit/test_user_tool_registry.py`, R8 half | (D187) The library search reads across organizations, or reads `apps` with no owner filter. A private package of another member reaches `candidates`, the decide context or the gap row. A paused or archived install still comes back. A draft with no live version comes back. It proves done-when 5 and 7 of §12.1 |
| SBX-F24 | `tests/unit/test_sandbox_scope_all_orgs.py` | (D227) `tools:*` parses to an error, an org in `user_tool_disabled_orgs` still runs, a module puts `TOOLS_TARGET` in its own scope call, or `tools` is absent from `MAF_CODING_TARGETS`. SBX-6a builds the deny list and the caller scan. The SBX-9 half stays advisory |
| SBX-F25 | `tests/unit/test_compute_run.py` | (D227) `compute_run` takes an input that is not a `tr_` ref of its own org, member and thread, or a foreign ref does not answer "not found". A short tool result gets no ref while compute is on. One org evicts the refs of another. The output text is not framed as untrusted. A run passes the daily cap of 1,000 for an org or 300 for a member, or a 65th ref or more than 64 MB of input runs (task 5399). A log line holds code or output text. An org outside the scope runs |
| SBX-F26 | `tests/unit/test_sandbox_broker_compute.py` | (D227) The `compute` argv holds a mount, a network, or limits other than 1 CPU, 1g and pids 64. The tar reader accepts a link, a nested name, a type outside csv, png, json, txt and xlsx, more than 5 files, a file over 1 MB or more than 3 MB in total. `compute` is absent from `MAF_CODING_TARGETS`, or `compute:*` does not parse, or an unknown target no longer raises `ValueError`. Production runs without `docker-remote` and `runsc`. A start skips the org lock |
| SBX-F27 | `tests/unit/test_user_tool_inline_build.py` | (D233) With the flag off, a build starts in a turn without the build card. A silent build runs in a marked session, installs a package that the image lacks, gets a `web:` profile, or starts on an answer that is not `no_match`. A failed smoke test or a failed first run persists a tool, or leaves no gap row or no failure row. Advisory until SBX-20 builds it |
| SBX-F33 | `tests/unit/test_sandbox_remote_backend.py`, the SBX-15b2 tests | (§12.10 D3, D4) The admit skips a container that is not the one proxy. A remote `code_task` gets a grant. A grant opens when its push to the remote proxy fails. A revoke whose push fails leaves the proxy up. A remote egress network that leaked is never removed |
| SBX-F34 | `tests/unit/test_sandbox_box_scripts.py` | (task 5057) A step of `scripts/sandbox_box` changes the sandbox box with no `SANDBOX_BOX_GATE_OK` that names its gate. The egress firewall lets the proxy reach a private range, the metadata server on a port other than 53, or a public door. `daemon.json` gets a TCP host with no TLS, on every address, on 2375 or on a public address. Docker TLS opens 2376 to a wide or public source, or prints a key. A prune can remove a live object. A `--check` passes a box with a rule missing |
| SBX-F28 | `tests/unit/test_user_tool_progress_line.py`, with a `vitest` half | (D233) The member sees a second progress line, the §4.11 line included, a tool name or the word "sandbox" for a build in the turn. The client draws a server string. A write runs with no card. Advisory until SBX-21 builds it |

**Where the Docker halves run.** On `.github/workflows/sandbox-docker.yml`,
with the `sandbox_docker` marker, as WS43-F4 does. A skip fails that
workflow.

---

## 12. Slices

Each slice is one PR, ships dark, and ends at the next free migration number
at build time (R1). The `tools` target stays out of `MAF_CODING_SCOPE` on
every box until SBX-9.

**The order (D187).** The owner asked for speed. Three phases, in this
order:

1. **Phase 1, no code runs.** SBX-1 as reshaped, and the spec of the tool
   failure log (task 1793). Both cost nothing, and SBX-1 gives real gap
   counts.
2. **Phase 2, on the dev stack.** The door (SBX-2, SBX-3), the door client
   (SBX-13), the build (SBX-4), the run and the library (SBX-5), and repair
   (SBX-12). Then the review controls (SBX-6), metering (SBX-7), gVisor
   (SBX-8), the remote backend (SBX-15) and level (c) (SBX-14).
3. **Phase 3, production.** The owner buys the box and sets up its network
   (SBX-G9, SBX-G10). Then SBX-9 turns on `tools:<org>` on that box, for each beta org (D227).
   SBX-16 and SBX-17 come after real use.

SBX-5 also needs `ai_studio.md` B7, the `runtime` key of a logic module in
the A2 model.

| Slice | Work | Depends on | Gate |
|---|---|---|---|
| **SBX-0** | ✅ Done 2026-10-27. D130 answers §14, and the board row is WS-TO | Nothing | Done |
| **SBX-0b** (task 1962) | (D187) This amendment, 2026-11-07, Metorite task 1962. Docs only: §0a, D187 in `work_plan.md` §3, and one line each in `ai_studio.md` and `package_host.md` | SBX-0 | AGENT-SAFE. Docs |
| **SBX-0d** (task 3786) | (D227) This amendment, 2026-11-19. Docs only: §0c, D227 in `work_plan.md` §3, and the SBX-9 and SBX-G1 rows. SBX-9 and SBX-G1 cover the beta orgs, and rung 6a′ adds the compute run | SBX-0b | AGENT-SAFE. Docs |
| **SBX-0e** (task 3980) | (D233) This amendment, 2026-11-26. Docs only: §0d, D233 in `work_plan.md` §3, and the rows SBX-20 and SBX-21 | SBX-0d | AGENT-SAFE. Docs |
| **SBX-1a** (task 3800) | (D187) (D225) `tool_gaps` (§7.4). The no-match path of `find_tools` with the library check and the compose check (§6.1), not a second tool. The gap log line of §9.1, and the route `GET /studio/tool-gaps` for an approver. No code runs anywhere. §12.1 holds the full slice and the eleven audit decisions. `user_tool_runs` moved to SBX-4 (decision 9) | SBX-0b | AGENT-SAFE. HIGH tier: a FORCE RLS table and the chat tool seam. Dark behind `user_tool_find_enabled`. 🔨 **BUILT dark** (2026-11-26, branch `mt-8f625471-sbx1-tool-gaps`): migration 504, the hook, the store, the library search and the route. The flip is the `enforcement-flip` of rung 6a |
| **SBX-1b** (task 3984) | A read-only "Tool gaps" section on `/studio`, for a holder of `studio:publish`. It reads `GET /studio/tool-gaps` through the `/api/studio/[[...path]]` proxy. It shows the counts by outcome and by category, and the newest rows. Frontend only, with no new route | SBX-1a | AGENT-SAFE. STANDARD. Dark. 🔨 **BUILT dark** (2026-11-26, branch `sbx1b-gap-view`): `app/studio/components/ToolGaps.tsx`. A 404 or a 403 draws nothing. The panel draws a skeleton or an error line only in a browser that saw a 200 before, so a dark org never sees it |
| **SBX-2** (task 3801) | The run capability (§5.1), the door with reads only (§5.2), `SANDBOX_ROUTES` and its coverage fence. 🔨 **BUILT dark** (2026-11-26, branch `mt-37f6b3b8-sbx2-door`, §12.2): migration 503, `acb_auth/sandbox_capabilities.py`, the sibling of branch 0, `gateway/sandbox_door.py` and the 68 rows. Fences SBX-F1, SBX-F2, SBX-F6 and SBX-F29. The digest pin names the Opus diff-reviewer review and the independent verification of `external_agent_access.md` §10.1 (2026-11-26). §12.2 holds the full slice | SBX-1, SBX-Q6 | AGENT-SAFE. Dark |
| **SBX-3** (task 3802) | (2026-11-27) SBX-3a is built dark and merged (`8b249bbb7`, PR 2926). SBX-3b (task 4084, rung 6c) is merged dark (PR 2935, `be49e45e9`). Writes held for a card (§5.3), the batch card, `meta.via`. **§12.5 holds the full slice** and the owner answers of 2026-11-27. Two PRs. **SBX-3a (task 3802), the write door:** the rule of `Route.sandbox_write` and the 29 write rows, the write scopes of `mint`, the held store in tenant Redis, `POST /sandbox/v1/batch` that holds and answers each row, the one-use ticket, the stamp and `sandbox_approval_timeout_seconds`. Tests only, no demo. **SBX-3b (task 4084), the card:** the batch card through the held-card seam, approve, refuse and timeout, and card text from the held wire only. HIGH. **Done when:** the list of §12.5 | SBX-2. SBX-3b needs SBX-3a | AGENT-SAFE. Dark |
| **SBX-4a** (task 3803) | (D227) **The `tools` target, inert** (§0c item 4). `TOOLS_TARGET` and the broker agent name `user-tool` join `MAF_CODING_TARGETS`, so a `tools:` entry of `MAF_CODING_SCOPE` parses and every other target stays on. `acquire()` refuses the target, and `docker-remote` refuses it too, because `REMOTE_TARGETS` still holds `code_task` only. A `tools` agent is never covered, so the D85 seam keeps its host shell withheld. 🔨 **Merged dark** (PR 2862, `527025658`, 2026-11-26). **Done when:** SBX-F24 (part) in `tests/unit/test_sandbox_scope_all_orgs.py`, `tests/unit/test_sandbox_broker_tools.py`, and the SBX-F11 test `test_the_tools_target_never_falls_back_to_the_host` pass, and each fails before the change | None | AGENT-SAFE. Dark |
| **SBX-4b** (tasks 3986 and 4049) | `build_tool`, the build session and the smoke test (§6.2, §6.3), on the Docker backend. (§12.1 decision 9) The table `user_tool_runs` (§7.3). The gap id in the answer of the no-match path. The reserved agent names `user-tool` and `compute`. **§12.4 holds the full slice.** Two PRs: SBX-4b1 (task 3986), the step engine with a fixture package, and SBX-4b2 (task 4049), the chat tool and the build session. SBX-4a merged (PR 2862, `527025658`). WS-43g2a (task 4070) is merged dark a95d58d09, PR 2924. PR 2887 merged (`d2bffe963`). HIGH. **Done when:** the list of §12.4. 🔨 **Parts (a), (b) and (c) BUILT dark** (2026-11-26, task 3986, branch `mt-d0a57ed5-sbx4b1-abc`): the door refusal counter and `door_counts`, `user_tool_runs` (migration 506) with its store, and the reserved names. Done-when 1 to 7 pass. Merged 2026-11-27 (`ae5b37cde`, PR 2896). ✅ **The step engine MERGED dark** (2026-11-28, task 3986, PR 2961, `c3b6b6141`): decisions 1 to 8, done-when 8 to 27, 8b, 14b and 18b. No production module calls it until SBX-4b2 | SBX-4a, SBX-1a (a gap id, SBX-F8), SBX-2, SBX-13 (D187), WS-43g1 (task 4009, PR 2887, merged `d2bffe963`) for the proxy and the door name, WS-43g2a (task 4070, merged dark a95d58d09, PR 2924) for the network of each run | AGENT-SAFE. Dark. No production container (task 3786) |
| **SBX-5** (task 3804) | **§12.6 holds the full slice, in three PRs: SBX-5a, SBX-5b and SBX-5c.** (D187) `run_tool`, persist on success as a Studio package, and reuse (§6.4 to §6.6). The `app_versions.files` columns, the CHECK and the trigger (§7.2). `publish_version` writes the files, and `rollback` copies them. (SBX-4b) SBX-5 is the single owner of the package rules of `ai_studio.md` §19.5 (age, advisory, licence and layer), and it closes the residual of §12.4 decision 9. (SBX-Q2, decided 2026-11-27, task 3986, answer `fd97a2bd`) The run step opens one host at a time, as the smoke round does: a reinstall runs with the package hosts only, and the run command runs with the door host only. (§12.5) `run_tool` mints the write scopes of `tool.json` and runs the held-card watcher of SBX-3b beside the run command. (§12.6 decision 6) A run command has the shared clamp of 300 s, and the run step has 900 s. **Done when** (part): a tool whose lock breaks a §19.5 rule does not persist, and a test proves it | SBX-3, SBX-4, `ai_studio.md` B7 | AGENT-SAFE. Dark |
| **SBX-22** (task 4173) | (cohesion rule 3, owner request 2026-11-28, task 4163) A need that the sandbox fills twice becomes a core-tool candidate. When two sandbox-built tools that SBX-5 persisted answer gaps of the same need, the gap rows get a core-tool candidate mark. The Tool gaps view of SBX-1b (`ToolGaps.tsx`, `GET /api/studio/tool-gaps`) shows the mark and the count. The signal goes to the core-tool path (for example `make_document` and `make_spreadsheet`, task 4144), and it never builds a core tool by itself. "The same need" is matched on the `need` of the gap row only, never on the words of the model. A sandbox tool never stores what a field means: that belongs to `connection_semantic_models` (WS-SEM, cohesion rule 1). The view stays read-only and tenant-scoped (R5). **Built (task 4173, dark):** the key of a need is `normalise_need` (Unicode casefold, one space for each run of white space, a strip). It reads no model, no embedding and no `category`. The count is the number of distinct `app_id` of `built` rows in the 30-day window of the bound org, and the threshold is `CORE_CANDIDATE_MIN = 2`. **Fence:** `tests/unit/test_tool_gap_detection.py::test_a_need_filled_twice_is_a_core_tool_candidate`: two persisted builds for one need set the mark, one build does not, and the builds of another org never count (R8). **Done when** that test passes with zero skips | SBX-5, SBX-1b | AGENT-SAFE. Dark |
| **SBX-6** (task 3805) | (D187) (D227) The setting `user_tool_disabled_orgs`, which takes `*` (§0c, Gap A). The review controls through the package host: share, approve with `studio:publish`, pin, pause, archive and audit (§8). **§12.7 holds the full slice**, in four PRs: SBX-6a to SBX-6d (tasks 4799 to 4802) | SBX-5, `package_host.md` PKG-11, `ai_studio.md` J2 | AGENT-SAFE. Dark |
| **SBX-7** (task 3806) | Metering (§10). **§12.9 holds the full slice**, in slices 7a (the Console half) and 7b (the gateway half), and §10 now follows it. (D227) A step is refused when the `sandbox` price row is missing (SBX-F16) | SBX-5, SBX-Q4 | AGENT-SAFE. Dark |
| **SBX-8** (task 3807) | `sandbox_runtime=runsc` in the broker, and a measured cost of gVisor on a local stack. 🔨 **BUILT dark** (2026-11-19, branch `mt-97db21a4-sbx15-remote-runsc`): the setting `sandbox_runtime`, default `runc`. `runsc` adds `--runtime=runsc` to `docker run`, and an unknown value refuses each start. Fences: WS43-F2 and SBX-F21. **Not measured:** no local daemon has `runsc`, so the cost of gVisor waits for a box with it | the broker (D227), not SBX-4 | AGENT-SAFE. The install on a box is WS43-G5, **OWNER-GATE** |
| **SBX-9** (task 3808) | (D187) (D227) Turn it on: `tools:<org>` on production for each beta org of an explicit list, not Fracktal only, on the dedicated box of §4.6. The checklist of §0c binds it: the deployed SHA holds SBX-4, and `*` is allowed only while self-serve signup is off. D144 retired staging, so the local staging gate of D145 comes first. The production host list of SBX-G8 also names `pypi.org` and `api.osv.dev` for the host package checks (§12.6 decision 7) | SBX-1 to SBX-8, SBX-12, SBX-13, SBX-15a, SBX-15b, WS43-G1, WS43-G2, WS43-G4, WS43-G5, BH-3, SBX-G6 (D227), SBX-G9, SBX-G10, SBX-G11 | **OWNER-GATE** |
| **SBX-10** (task 3809) | The `e2b` backend (§4.4) and the public door name. (D187) The alternative to the box of §4.6 | SBX-5, SBX-Q1 | AGENT-SAFE to build on a free test account. The account, the key and the DNS record are **OWNER-GATE** |
| **SBX-11** (task 3810) | The SPACE check through ECW (§4.5) | SBX-10, the three triggers of §4.5 | **OWNER-GATE**. A new host costs money |
| **SBX-12** (task 3427) | (D187) **Repair, levels (a) and (b)** (§6.7). **§12.12 holds the full slice**, in three PRs. SBX-12a (task 3427): level (a) for a read-only tool, with the three signals, the cap of 1 and the contract check. Its entry asks with the build card (§12.12 decision 1, answer `38c0017b`). SBX-12b1 (task 4888): level (a) for a tool that writes, with the card that names the writes that landed. SBX-12c (task 4889): level (b), the repair version of the store with its private pin (§8.2). **Done when:** the numbered list of §12.12 | SBX-12a: SBX-5 (merged). SBX-12b1: merged (PR 4251). SBX-12c: SBX-12a, SBX-12b1 and SBX-6b (all merged). The owner answered Q1 to Q5 (q1a to q5a, answer `f65387c5`) | AGENT-SAFE. HIGH. Dark |
| **SBX-13** (task 3428) | (D187) **The door client** `metorite_door` in the sandbox image (§6.9). **Done when:** the list of §12.3 replaces this cell. The proof with the real door moves to SBX-4. Built 2026-11-26 | SBX-2 spec (§12.2) | AGENT-SAFE. The image on a box is WS43-G2 |
| **SBX-14** (task 3429) | (D187) **Repair, level (c)** (§6.7): `find_tool` with `failed_tool`, the private workaround, the report to the failure log with its consent rule, and the archive of a workaround when its fix ships. **Done when:** a fixture failure of a built-in tool files one report with no error text before consent. The workaround runs for this member only. A release that marks the report fixed archives the workaround install | SBX-5, the spec and the store of the tool failure log (task 1793), SBX-Q8 | AGENT-SAFE. Dark |
| **SBX-15a** (task 3430) | (D187) (D227) **The `docker-remote` backend and the org lock** (§4.6, §0c): the broker drives a second Docker daemon over `DOCKER_HOST`, moves the files in and out with no bind mount, and runs `runsc` only. The lock is one org for each remote box across every target, counted by the broker's org label on the remote daemon. **Done when:** on the dev stack, a run goes to a second local daemon and the outputs come back through the safe opener. A second org waits while the first holds the box. In production mode the broker refuses a `runc` run on that backend. 🔨 **BUILT dark** (2026-11-19, branch `mt-97db21a4-sbx15-remote-runsc`). The settings are `sandbox_backend` (default `docker`), `sandbox_docker_host` (default empty), `sandbox_docker_cert_path` (default empty) and `sandbox_remote_workspace_mb` (default 512).<br>• Only the broker's own `docker` child gets `DOCKER_HOST`. A log line shows the scheme and the host only. Outside dev a loopback host refuses, and `tcp://` needs TLS with a client certificate.<br>• A container on the remote box has no mount. Its `/workspace` is a tmpfs. Before each command the broker sends the working dir as a tar on the stdin of `docker exec -i`. After the command it reads `/workspace` back as a tar on the stdout of `docker exec`. Both tars use the GNU format. `docker cp` cannot write a `--read-only` root or read a tmpfs.<br>• The copy out takes regular files only, and writes each file in chunks through the safe opener. The copy never sends or deletes a name with a backslash or a byte that is not UTF-8. The model hears which names stayed behind.<br>• Outside dev (`acb_env`) the backend refuses `runc`. Of the mounted targets it runs `code_task` only, and refuses `projects` and `app_builder`. The `compute` target of SBX-18 runs there too.<br>• The org lock: every start of every target awaits `_remote_org_admit` inside one start gate, until `docker run` returns. The admit reads every registry and the org labels on the daemon. The reaper removes only a container whose removal failed. `sandbox_max_per_org` is the one cap of an org, and a start refuses when it is above `sandbox_max_total`.<br>• The end of a run removes its remote container.<br>• Fence SBX-F21. **Done when: met** for `code_task`. A run went to a second local daemon (`docker:dind`) under `runc`, and the outputs came back through the safe opener. A second org waits (`SandboxBusy`) while the first holds the box | The broker (WS-43c), SBX-8 | AGENT-SAFE to build and test on the dev stack. The box, its network and its DNS are **OWNER-GATE** (SBX-G9, SBX-G10) |
| **SBX-15b** (task 3817) | (D227) 🔨 **SBX-15b1 and SBX-15b2 BUILT dark** (PR 3418, and task 4851 on 2026-12-04). SBX-15b3 is a lane step. **§12.10 holds the full slice**, in SBX-15b1 (task 4850, files, limits and the production guard) and SBX-15b2 (task 4851, egress and cleanup). **The tools half of the remote backend:** a build, a smoke test and a run of a tool go to the remote daemon. It sets `user_tool_max_total` from the measured box and keeps `user_tool_max_per_org` below it (§0c, Gap B) | SBX-4, WS-43g, SBX-15a | AGENT-SAFE. Dark |
| **SBX-15c** (task 3819) | Three follow-ups of the SBX-15a review, before SBX-G13. 1. `DockerCLI.collect` scrubs its stderr through `_scrub`, because `run_compute` gives that stderr to the model. `_scrub` cuts the daemon address to its scheme and host, and removes the cert dir, the home dir of the gateway and each credential shape of `acb_common.secret_shapes`. On the path to the model it also removes the host of the sandbox box and each port. 2. When the `rm -f` of the startup sweep fails, each id goes to the orphan record, and the reaper removes it. 3. When `docker run` times out or a cancel stops it, its start label goes to the orphan record. The reaper looks it up on each tick for 600 s, so a container that the daemon makes late does not stay. The fence of SBX-F21 also checks that the admit is a statement before the run in the start gate. 🔨 **BUILT dark** (2026-11-25). **Done when:** each fix has a test in `test_sandbox_remote_backend.py` that fails before the fix, and the `sandbox_docker` half passes on a local daemon | SBX-15a, SBX-18 | AGENT-SAFE. Dark |
| **SBX-16** (task 3431) | (D187) **The platform counts view** (§6.8, §9.2) in the Operator Console. A later slice. **Done when:** a platform admin sees counts by category and by built-in tool, and no tenant text. A tenant session gets 404 | SBX-1, SBX-5, SBX-14 | AGENT-SAFE |
| **SBX-17** (task 3432) | (D187) **The adoption consent** (§6.8): the consent card for an owner of the source organization, and the consent record that a PR names. **Done when:** no path reads the files of a tool of a tenant for adoption without a consent row. A consent row names one tool, one version and one person of the source organization | SBX-16, SBX-6, SBX-Q9 | AGENT-SAFE to build. Each adoption is **OWNER-GATE** (SBX-G12) |
| **SBX-18** (task 3815) | (D227) 🔨 **BUILT dark** (2026-11-19, PR 2616). **The `compute` broker target** (§0c, rung 6a′): no mount, a `--tmpfs /workspace` workdir and `--network none`. Files go in and out as tar over `docker exec`, parsed in memory. It takes regular files only, with flat names, no links, the types csv, png, json, txt and xlsx (SBX-CX2), at most 5 files, 1 MB each and 3 MB in total. Limits: 1 CPU, 1g and pids 64. Its own caps are `compute_max_per_org=1` and `compute_max_total`, default 1. It starts containers through the org lock of SBX-15a. `compute` is in `MAF_CODING_TARGETS`. The flip is `compute:<org>` in `MAF_CODING_SCOPE` (SBX-G13). `COMPUTE_RUN_ORGS` reloads on SIGHUP and is the hot kill switch only, for one org or all orgs. A reaper stops the containers of a de-listed org. A production guard refuses unless the backend is `docker-remote` with `runsc`. **Done when:** SBX-F26 passes | SBX-8 and SBX-15a (tasks 3807, 3430), for the production guard and the lock | AGENT-SAFE. Dark. The flip is **OWNER-GATE** (SBX-G9 to SBX-G11, SBX-G13, WS43-G2, WS43-G5, SBX-G6). WS43-G1 (BH-3) binds it too (D127.2, §4.6). The owner decides on task 3786 to build BH-3 or waive it for rung 6a′ only. The waiver amends §4.6, and a gateway compromise then gets root on the sandbox box |
| **SBX-19** (task 3816) | (D227) 🔨 **BUILT dark** (2026-11-19, PR 2623). **The `compute_run(code, inputs, timeout_s)` chat tool** for the main chat agent `orchestrator`. The inputs are `tr_` refs of tool results that the turn holds, from the one spill store `tool_result_spill`, keyed by org, member and thread. A `KeepForCompute` step keeps a ref for every plain-text tool result of the turn, from 1 character to 2 MB, while compute is on for the org. It does not depend on `TOOL_RESULT_SPILL` or on the 24,000-character threshold. Eviction works for each owner. The output is framed as untrusted. Files reach the chat as artifacts through the `write_artifact` seam. A daily cap goes through `tenant_redis`. Log lines hold no code and no output text. A run writes a `usage_event` at price 0 through the one meter if that is one call, and if not, SBX-7 does it. **Done when:** SBX-F25 passes.<br>• **The caps (task 5399, built dark 2026-12-06, the owner table of task 5428).** A day holds 1,000 runs for an org and 300 for a member. A run takes 64 refs and 64 MB of input text at most. Until task 5429 merges, the spill store keeps only 32 results and 8,000,000 characters for each chat. So a call takes at most `min(MAX_REFS, MAX_OWNER_ENTRIES)` refs (32 today), and the tool text names both spill bounds. A call with more refs gets its own refusal, which never says "call the tool again". **The flip gate:** `COMPUTE_RUN_ORGS` names no org until task 5429 merges, or until the owner accepts the smaller bound. Each of stdout and stderr keeps 32 KB, as head and tail. The broker bound `COMPUTE_MAX_INPUT_BYTES` is 128 MB, twice the tool bound. The `/workspace` tmpfs is 192 MB, so it holds the inputs. Its pages count against the 1 GB of the container.<br>• **The wire.** The broker socket reads a `compute_run` frame up to `COMPUTE_REQUEST_MAX_BYTES`: base64 of 128 MB, plus 1 MB. Each other verb keeps 12 MB. The fence is `tests/unit/test_sandbox_broker_socket.py`. The copy of the inputs into the container has 30 s (`_SMALL_TIMEOUT_SECONDS`). At 100 Mbit/s, 64 MB needs about 5 s on the link to the box. Nobody measured the link.<br>• **The input memory.** The gateway builds the whole input in memory more than once. In process, it holds the input bytes, the tar and the pipe buffer of `communicate`: about 192 MB at 64 MB of input. On the socket path, the peak is about 405 MB for each call, while it makes the base64 text and the frame. The client drops the base64 text and the frame after the send, so a running call then holds only its 64 MB of input bytes. **The gate (task 5399 fix round 1):** one `asyncio.Semaphore` of `compute_max_total` places (default 1) in `compute_run` bounds this. Both paths go through `compute_run`, so one gate covers both. A call takes a place before it copies its input, and it waits at most 30 s (`GATE_WAIT_S`). A call that waits longer gives its daily slot back and gets the fixed text `GATE_BUSY`. **The worst resident set in the gateway is `compute_max_total` x about 405 MB**, 405 MB today.<br>• **Open limits of the input memory.** The broker server holds about 3 copies of the frame while it parses it, about 256 MB at 64 MB of input, and it takes 12 connections. The gate of the gateway sends at most `compute_max_total` compute frames at once. `build_compute_tar` still runs before `_compute_claim`. A move puts the startup sweep and a claim release on each refusal path, so it is not a small change. A streamed tar fixes the copies, and it is not a small change either. The server reads a frame up to the compute cap before it knows the verb. Only the gateway uid reaches the socket, so the fix waits for a later task.<br>• **pandas in 1 GB (measured 2026-12-06, outside gVisor).** A 64 MB CSV of 1.49 million rows, with 2 number columns and 3 text columns, peaks at 358 MB of RSS. Its frame is 269 MB. The 2 number columns alone peak at 105 MB. With the 64 MB tmpfs copy and Python, one such frame fits with room for one more copy. A CSV with many text columns can pass 600 MB, and a merge or a copy then reaches 1 GB. The kernel then stops the run with rc 137. The model reads `exit_code` null, `ok` false and `timed_out` false. Since task 5399 the stderr frame then holds the fixed note `STOPPED`: the run was stopped, probably at the 1 GB memory limit. The daily slot stays spent.<br>• **The outputs (open limits).** An output file over 1 MB is skipped with no note. When the `out/` tar is over 4 MB, the broker drops ALL files, and the model reads `files: []`. Inputs of 64 MB make a large output more likely. A note needs a new field on the wire of `ComputeResult`, so it is not in this slice.<br>• **The prompt.** Each call can put 64,000 characters of stdout and stderr into the prompt (2 x 32 KB). With `TOOL_RESULT_SPILL` on, the spill threshold applies to the result as to any tool result.<br>• **The reaper.** A working run holds its container for at most 135 s: 30 s put, 60 s script, 15 s grace and 30 s collect. The reaper takes a compute container at `COMPUTE_STALE_AFTER_S` (150 s), from those constants. It was 120 s before.<br>• **The walk handle contract.** `compute_run` resolves each input through `tool_result_spill.peek_entry` only, and only for a `tr_<8 hex>` ref. A handle that is not such a ref answers the ONE `NOT_FOUND` text and reads no store. The API-walk handle of task 5396 needs no change here when the walk keeps its result through `tool_result_spill` and gives back a `tr_` ref. The entry then has the same owner binding (org, member, thread), the same not-found text, and the same `total` (partial) and `untrusted` flags. A walk handle with another prefix needs 3 small changes: `_REF` of `compute_run`, the resolver in `tool_result_spill`, and `_COMPUTE_INPUT_NAME` of the broker. No second store and no second resolver. The raised spill bounds of task 5429 need no change here. `compute_run` reads `MAX_OWNER_ENTRIES`, `MAX_OWNER_CHARS` and `TTL_S` from `tool_result_spill` for its ref bound, its tool text and its `NOT_FOUND` text. | SBX-18 | AGENT-SAFE. Dark |
| **SBX-20** (task 3981) | (D233) **The background build and same-turn hand-back** (§0d, rung 6c). **§12.8 holds the full slice**, in two PRs: SBX-20a (the liveness beat, merged dark, PR 3381) and SBX-20b (the inline build). On `no_match`, the build, the smoke test and the first run go to a sandbox sub-run inside the same chat turn. The chat shows one progress line. On a smoke pass it calls the new tool in the same turn and answers. On a failure it answers what it can and says what it could not do. The gap goes to the gap log and the tool failure log. HIGH. **Done when:** on the dev stack, one turn builds, calls and answers. A failed build gives a plain answer and both log rows. With the flag off, nothing changes. Fence SBX-F27 | SBX-3, SBX-5 | AGENT-SAFE. Dark |
| **SBX-21** (task 3982) | (D233) **§12.11 holds the full slice**, in SBX-21a to SBX-21d. **The progress-line contract** (§0d, rung 6c): one line in the run status, with fixed client words, no tool name and no "sandbox". A write still shows the card of §5.3. The kept skill is reused silently. The build and run calls of the SBX-20 path send no §4.11 line. The SBX-20 flag stays off until this slice merges. The approval of §8 does not change. HIGH. **Done when:** a test fails on a second progress line, on a tool name or on "sandbox" in member copy. Fence SBX-F28 | SBX-20 | AGENT-SAFE. Dark |

### 12.1 SBX-1a — the first dispatchable slice

**Scope.** The table of §7.4, with RLS. The no-match path of `find_tools`
with the checks of §6.1. The `sandbox.tool.gap` log line. The read route
`GET /studio/tool-gaps` for an approver.

No container starts, no capability exists, and no code runs.

**Not in SBX-1a.** No column of `app_versions` changes, because SBX-5 adds
the files (§7.2). `sandbox_capabilities` comes with SBX-2, and
`user_tool_runs` with SBX-4. The library check finds no tool module until
SBX-5, so it finds packages of every kind. SBX-1b draws the gap view.

**Why first.** It answers #234 and the counter half of #242. It costs
nothing, needs no owner act except the flag flip, and gives the team real gap
counts before anyone spends on a runtime. (D187) The compose check sends a
need to Studio before any sandbox exists.

**The flag.** `user_tool_find_enabled`, default off. A change needs a
restart. Off, `_make_finder` passes no hook, so the no-match answer is
`FIND_NONE` byte for byte. Off, nothing writes a row, asks the decide engine
or reads the catalog. The flip on production is the `enforcement-flip` of
rung 6a (§0c).

**The audit decisions (2026-11-26).** The SBX-1 audit fixed these eleven
points. The text of §6.1, §7 and §11 follows them.

1. **The gate holds by construction.** `find_tools` never enters
   `_all_tools`, so a `tool_scope` entry would only log
   `executor.tool_scope_unknown_entry`. The gate of `find_tools` is
   stricter (§6.1). SBX-1a adds `user_tool_find_enabled` and
   `_studio_member_open()`. They take the place of the 404 of `STUDIO_ORGS`
   and the feature gate, which an in-process call of `catalog_rows` skips.
2. **The one no-match site** is `if not ranked:` in `FindTools._find`. The
   hook comes in as the builder and the measure do, so `tool_packs` imports
   no gateway code. With no hook, the answer is `FIND_NONE` byte for byte.
   `_FIND_DESCRIPTION` and `find_tool()` do not change.
3. **The map of an answer.** `pkg:<app_id>` gives `tool` and `reuse`, with
   `app_id`. `tool:<name>`, a live tool of the run, gives `tool` and
   `existing`. `compose` gives `compose` and `compose`. The question offers
   it only with 1 or more callable rows. `none` gives `none` and `no_match`.
   `unsure`, no engine or a pick below the threshold gives `unsure` and
   `unsure`. The `outcome` CHECK holds all eight values. SBX-1a returns no
   gap id.
4. **The category.** A second item of the same question picks one key of
   `skill_families.SKILL_FAMILIES`, or `other`. No answer gives `other`.
   The CHECK holds the shape only, and a Python test pins the set.
5. **The engine.** `decide_tools.ask_typed(context, [answer, category],
   purpose="tools.gap")`, only when `decide_tools.typed_choices_on()` is
   true. `sure_choice` reads each answer. SBX-1a adds no entry to
   `gateway/decide_features.py`.
6. **The library check** reads `packages_store.list_summaries` and
   `resolve.visible_installs` only. It keeps an owned package that is live
   and not archived, and an install at a version. Python ranks by the count
   of shared content stems, keeps 2 or more, and keeps 5 at most. A
   `system` package leaves the check.
7. **The compose check** calls `catalog_rows()` before any session of the
   hook opens. `callable_catalog(features, rows)` keeps a `manifest` row when
   `in_app_path.member_features()` holds the feature of its app, and a
   `logic` row when it holds `studio`. It drops every other row. At most 20
   rows, by a lexical match on the title. It never calls `package_rows`.
8. **The model sees ids and fixed sentences only.** No text that a member
   wrote in a package. `candidates` holds ids only.
9. **`user_tool_runs` moves to SBX-4.**
10. **The route** `GET /studio/tool-gaps` lives in `routes/studio/`, not in
    a new `routes/user_tools.py`. The `/api/studio/[[...path]]` proxy of the
    Control Plane forwards it.
11. **`thread_id` references `chat_session (id)`** with ON DELETE CASCADE,
    as 459 does.

**Files.**

- New: `infra/postgres/504_tool_gaps.sql`. The lane booked the number for
  this task (R1). Check it again at merge.
- New: `apps/services/gateway/gateway/studio/tool_gaps.py`, the one writer
  and reader: `record_gap` and `gap_summary`.
- New: `apps/services/gateway/gateway/studio/package_search.py`:
  `search_visible(db, *, viewer, query, limit=5)` and
  `callable_catalog(features, rows)`.
- New: `apps/services/gateway/gateway/routes/studio/tool_gaps.py`, the route.
- New: `apps/services/orchestrator/orchestrator/tool_gap_path.py`:
  `make_gap_hook()` and the hook.
- Changed: `packages/acb_skills/acb_skills/tool_packs.py` (`FindTools`
  takes `on_gap`), `packages/acb_skills/acb_skills/tool_search.py` (the pure
  helper `shared_stems`), `apps/services/orchestrator/orchestrator/_tool_injection.py`
  (`_make_finder` passes the hook), `packages/acb_common/acb_common/settings.py`
  (the flag), `apps/services/gateway/gateway/routes/admin/members.py` (the
  purge) and the generated tenancy phases.

**Done when.**

1. The migration applies on a fresh dev database and on a copy of the
   current schema, and `test_tenant_coverage.py` passes.
2. As the NOBYPASSRLS role, org A cannot read a `tool_gaps` row of org B.
3. With the flag off, the finder gets no hook. The no-match answer equals
   `FIND_NONE` byte for byte. No row, no decide call and no catalog read.
4. With the flag on, each no-match call of `find_tools` writes one row,
   mapped by decision 3. A call that ranked a tool writes none. A call that
   a cap, the budget, the MCP rule or "unavailable" stopped writes none.
5. (D187) A published Studio package of the member that matches the need
   comes back as `reuse`, with `app_id`. The test makes it with
   `create_package`, then `publish_version`. A draft with no live version
   never comes back.
6. (D187) A need that two callable catalog rows cover gives a `compose`
   row, never `no_match`.
7. (D187) As member B, a private package of member A with no install that
   reaches B never comes back. It is not in `candidates`, in the decide
   context or in the row. An org install of A's package does come back. A
   paused install does not.
8. The `sandbox.tool.gap` line holds no need text.
9. (D187) A catalog row whose feature the member lacks never reaches the
   decide context. No session of the hook is open while `catalog_rows` runs.
10. No row for a delegated run, an agent other than `orchestrator`, a
    WhatsApp turn, an org off `TOOL_SEARCH_ORGS` or `STUDIO_ORGS`, or a
    member without `feature:studio`. Neither `find_tools` nor the hook is in
    `_collect_injectable_platform_tools()`. The org, the member, the thread
    and the run come from the run context only.
11. No engine answer, or a pick below the threshold, gives `unsure`,
    `unsure` and `other`. The category is always a key of
    `SKILL_FAMILIES` or `other`.
12. The route answers 404 for an org off `STUDIO_ORGS` or with the flag
    off, and 403 without `studio:publish`. The 200 holds the counts by
    outcome and by category for 30 days, and the 50 newest rows with the
    need, the category, the outcome and `created_at` only. Rows of org B
    never show.
13. A fault, or a timeout after 8 seconds, in the hook gives `FIND_NONE` and
    no row. The log line names the error class only.

**Fences.** SBX-F7 (the find half), `test_user_tool_injection.py`. SBX-F8
(the record half), `test_tool_gap_detection.py`. SBX-F9 (the RLS half) and
SBX-F23, `test_user_tool_registry.py` (R8, in the must-run list). SBX-F15
(the gap half), `test_sandbox_log_lines.py`. SBX-F18,
`test_tool_compose_check.py`.

**Verification commands.**

```bash
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_tool_gap_detection.py tests/unit/test_tool_compose_check.py tests/unit/test_user_tool_registry.py tests/unit/test_user_tool_injection.py tests/unit/test_sandbox_log_lines.py tests/unit/test_tenant_coverage.py -q -rs
```

A run with any skipped test in the six files fails the slice. R8 needs the
database.

### 12.2 SBX-2 — the run capability and the read-only door

**Board.** Metorite task 3801. Risk tier HIGH: it adds an identity path to
`get_current_user`, an RLS-exempt table and a migration. The anchors below
were read on 2026-11-26 at `main` `20f974917`. Re-verify each anchor at
dispatch.

**Depends on.** SBX-Q6, which D130 answers. SBX-2 uses no code of SBX-1. It
writes no `tool_gaps` row and no `user_tool_runs` row. The §12 row names
SBX-1 for the phase order of D187 only, and Metorite holds that order. The
orchestrator confirmed on 2026-11-26 that Metorite orders SBX-2 now.

**Scope.**

- The table `sandbox_capabilities` (§7.5) and one module that mints,
  revokes, sweeps and looks up a capability.
- The door identity step: a sibling of branch 0 in `get_current_user`.
- `SANDBOX_ROUTES`: GET reads of CRM and Projects only.
- The flag `SANDBOX_DOOR_ORGS`, the call cap, the page cap, the size cap and
  the log lines `sandbox.capability` and `sandbox.door.call`.

Only tests mint a capability. No container starts, and no tool code runs.

**Not in SBX-2.**

- No write. Each method other than GET gets 403. SBX-3 holds a write for a
  card, and builds `POST /sandbox/v1/batch`.
- No mint by the broker. SBX-4 mints a capability for each step.
- No Email, Calendar or API connection read, and no mail in a CRM timeline.
  SBX-2b-1 takes the mail of the four CRM timelines. SBX-2b-2 (the Email
  rows) and SBX-2c (Calendar) are deferred. SBX-2d took the API connection.
  All of them are below.
- No `user_tool_runs` row. The counts go in the door log line, and SBX-4
  copies them into the row.
- No `meta.via` stamp. SBX-3 owns it (decision 12).
- No change to branch 0, to `MCP_ROUTES`, to the edge or to the app door.

#### The decisions

**1. The door calls the existing routes.** The code sends `GET /crm/leads`,
as the browser and the MCP edge do. §5.2 says that the door calls the same
handlers as the browser. A copy of each read under `/sandbox/v1/` is a
second route for each handler, and so a second seam. So SBX-2 adds no
route. `/sandbox/v1/` keeps one reserved path, `POST /sandbox/v1/batch`, for
SBX-3. This replaces the first sentence of §5.2 for reads.

**2. `SANDBOX_ROUTES` comes from the app manifests.** AD-3 and D136 say that
an allowlist comes from the manifests, never from a hand list.

- `Route` (`acb_common/app_manifests/base.py:172`) gets one new field,
  `sandbox: bool = False`. `__post_init__` (`:213`) refuses `sandbox=True`
  on a row that is not class A, or not GET.
- `SANDBOX_ROUTES` is the set of `(method, path)` of each row with
  `sandbox=True` in `CRM` (`crm.py:86`) and `PROJECTS_DOOR` (`projects.py`).
  `SANDBOX_APPS` names these two apps, and no other app.
- **The default is off.** A new row, and each row that this slice does not
  name, stays off the door. A row joins only by an edit to its own line.
- The class alone is not enough. Some class A GET rows write, call a model
  or return a file (the lists below). So each row is a choice.
- §5.2 said "it starts from `MCP_ROUTES`". SBX-2 does not do that.
  `MCP_ROUTES` holds pairs of the `/agent-access` surface of outside agents,
  and the write pairs live beside them in `MCP_WRITE_ROUTES`. A pair joins
  `SANDBOX_ROUTES` only through its manifest row.

**The CRM rows that SBX-2, SBX-2b-1 and CRX 5f open (40).** Each reads the local
tables. It writes nothing, calls no model and returns JSON. The count was
30 (68 in all) until SBX-2b-1 added the four timelines. It was 34 (72 in
all) until CRX 5f added six reads (`crm_complete.md` §7a).

| Family | Rows |
|---|---|
| Records | `GET /crm/<kind>` and `GET /crm/<kind>/{record_id}` for `leads`, `deals`, `contacts` and `organizations` (8 rows) |
| Modules | `GET /crm/modules`, `GET /crm/modules/{module}/records`, `GET /crm/modules/{module}/records/{record_id}` and its `/timeline` |
| Reports | `GET /crm/reports/pipeline`, `/funnel`, `/win-loss` and `/owners` |
| Pipeline | `GET /crm/pipeline`, `GET /crm/pipelines` and `GET /crm/aggregate/stage-dwell` |
| Shape | `GET /crm/fields/{entity}`, `GET /crm/fields-search`, `GET /crm/catalogue`, `GET /crm/statuses/{kind}`, `GET /crm/lost-reasons` and `GET /crm/mode` |
| Other | `GET /crm/owners`, `GET /crm/activities/{activity_id}`, `GET /crm/change-history`, `GET /crm/deals/{deal_id}/contacts` and `GET /crm/views` |
| Timelines with mail (SBX-2b-1) | `GET /crm/<kind>/{record_id}/timeline` for `leads`, `deals`, `contacts` and `organizations` (4 rows). Each also returns the subject and the snippet of the member's own mail. The door counts each 200 of these rows, and a run that read one shows the build card (§12.2, SBX-2b-1) |
| For the scripts of the chat (CRX 5f) | `GET /crm/reports/funnel/v2` and its `/dropped`, `GET /crm/reports/lead-pipelines`, `GET /crm/<kind>/{record_id}/journey` for `leads` and `deals`, and `GET /crm/aggregate`. Each keeps its own flag. A door call of the aggregate writes no alias fact and takes no long read (`aggregate.py`, `_AT_THE_DOOR`) |

**The CRM class A GET rows that stay off, and why.**

| Rows | Why |
|---|---|
| `GET /crm/terms/resolve` (`terms.py:122`), `GET /crm/mapping/plans` (`mapping_plans.py:1240`) | Each one can write a row (`terms.py:165`, `mapping_plans.py:1245`) |
| `GET /crm/notes/search` (`note_search.py:163`) | It embeds the query through the Router (`note_search.py:182`). That is a model call, and it costs money |
| `GET /crm/questions` and `GET /crm/questions/ask` | Each writes the evidence cache (`questions.py:1586`) |
| `GET /crm/export/<kind>.csv` (4 rows) | A file download. The record rows give the same data |
| `GET /crm/connection`, `GET /crm/sync/status`, `GET /crm/sync/health`, `GET /crm/cutover/status` | Connection and sync state. A tool needs none of it |
| The 15 admin rows: `field-rules`, `conversion-mapping`, `analysis/status`, `cutover/preview`, `mapping/plans/{version}`, `pipelines/preview`, `source-profile`, `questions/{question_id}/sum-check`, `settings`, `settings/counts`, `mapping/suggestions`, and the four above that are admin too | The setup of the CRM, for an admin in CRM settings (§19.9) |
| `GET /crm/questions/mine`, `GET /crm/rules`, `GET /crm/digests`, `GET /crm/verified-queries/{key}`, `GET /crm/sync/short-reads`, `GET /crm/sync/mirror-age` | The questions, the rules and the digests of the CRM assistant, and sync counts. They are not record data. A later slice may open one with a reason |
| `POST /crm/mapping/preview`, `POST /crm/verified-queries/match` | Class A, but not GET. SBX-2 opens GET only |

**The Projects rows that SBX-2 opens (38).** Each one reads through the
visibility seam of Projects, writes nothing, calls no model and returns
JSON. 17 of them are in `MCP_ROUTES` today, so outside agents already read
them. Each path below starts with `/projects`.

| Family | Rows |
|---|---|
| In `MCP_ROUTES` (17) | `/tree`, `/nodes/{project_id}`, `/nodes/{project_id}/updates`, `/tasks`, `/tasks/stats`, `/tasks/{task_id}`, `/tasks/{task_id}/timeline`, `/tasks/{task_id}/attachments`, `/tasks/{task_id}/relations`, `/assignable-members`, `/nodes/{project_id}/statuses`, `/nodes/{project_id}/types`, `/nodes/{project_id}/fields`, `/nodes/{project_id}/tags`, `/plan/order`, `/plan/analysis`, `/search` |
| Summaries and views (5) | `/summary`, `/nodes/{project_id}/summary`, `/nodes/{project_id}/views`, `/calendar`, `/intake` |
| The member's own (6) | `/my/project`, `/my/contexts`, `/my/areas`, `/my/reminders`, `/my/today`, `/notifications` |
| Analytics (4) | `/analytics/stuck`, `/throughput`, `/finished` and `/load` |
| Reports (5) | `/reports`, `/reports/templates`, `/reports/subjects`, `/reports/{report_id}` and `/reports/{report_id}/render` |
| Recurrence (1) | `/tasks/{task_id}/recurrence` |

- `/tasks/{task_id}/attachments` returns metadata only (`attachments.py:404`).
  The bytes route `GET /projects/attachments/{attachment_id}/{filename}` is
  class X, so it stays off.
- The analytics and report rows filter their own answer by the reader's
  permissions. That is the route's own check, and the door keeps it.

**The Projects class A GET rows that stay off (38), and why.**

| Rows | Why |
|---|---|
| `/tasks/{task_id}/refs` (`refs.py:498`) | Its default `refresh=true` calls GitHub and can write a task, its activities and its runs (`refs.py:404`) |
| `/nodes/{project_id}/grants`, `/audience`, `/authorities` | Grant data (§19.11, D-PM-40) |
| `/nodes/{project_id}/status-set` | It names projects with no visibility check (`admin.py:908`) |
| `/assigned-to-me`, `/my/inbox`, `/my/tasks/{task_id}`, `/my/tasks/{task_id}/lanes`, `/my/calendar`, `/my/led` | These read by assignment or lead, with no call of the visibility seam (`MY_TASKS_FROM`, `personal.py:1284`). No door reads them today. A later slice opens one after a review |
| `/assignees` (`assignees.py:184`) | It gives the skills and `away_today` of each person to every member (`assignees.py:228`, `:270`) |
| `/decisions`, `/people/names`, `/people/reach`, `/tasks/{task_id}/candidates`, `/candidates`, `/reports/{report_id}/recipients`, `/tasks/{task_id}/watchers`, `/nodes/{project_id}/watchers`, `/templates` | Each one names other people, their absences or their skills, or an item of a hidden project |
| `/analytics/capacity`, `/analytics/outlook`, `/analytics/conflicts`, `/analytics/rebalance`, `/analytics/dataset` | Each gives HR data (absences, hours, load of people) to a reader who holds `admin:members:read`. A later slice may open one, with its own review |
| `/nodes/{project_id}/cycles`, `/cycles/{cycle_id}`, `/nodes/{project_id}/vocabulary/reach` | Each counts items that the member cannot see. No door reads them today |
| `/tasks/{task_id}/agent-runs`, `/agent-runs`, `/agent-runs/{run_id}`, `/{project_id}/agent-summary`, `/agents/overview`, `/agents/{agent_key}/runs`, `/needs-attention`, `/agent-questions` | The surface of agent runs and questions. `/agent-runs/{run_id}` can write `read_at` (`agent_runs.py:3138`) |
| `/export/tasks.csv` | A file download |
| `POST /projects/reports/preview` | Class A, but not GET |

**3. The trigger and the order of the checks.**

- **The header.** `X-Sandbox-Capability: msbx_<token>`. The token is
  `secrets.token_urlsafe(32)`, 43 characters, so the value matches
  `^msbx_[A-Za-z0-9_-]{43}$`. The header is not `Authorization`, because
  branch 1 reads that header. A separate name keeps the trigger a test of a
  header name, as branch 0's `X-Agent-` prefix is.
- **The trigger.** Any header whose name starts with `x-sandbox-`, in any
  case. A second header cannot hide the first, as `_is_agent_request`
  (`deps.py:410`) does it.
- **The place.** The sibling runs FIRST in `get_current_user`
  (`deps.py:1145`), before branch 0 at `:1176`. The sibling decides each
  request that triggers it. It NEVER falls through to branch 0, 1a, 1b or 2.
- **One credential only.** The sibling refuses with 401 a request that
  also carries `Authorization` (any value, a valid internal bearer too),
  `X-User-Email`, `X-User-Role`, `X-Actor-Via`, any `X-Agent-` header, a
  second `X-Sandbox-Capability`, or another `X-Sandbox-` header. So
  `X-User-Email` never reaches branch 1a.

The steps, in the order that the code runs them:

1. `SANDBOX_DOOR_ORGS` is not empty. Else 401, with no database read and no
   Redis call.
2. The header shape and the one-credential rule. Else 401.
3. The lookup (decision 6) finds a live row: not revoked, and before
   `expires_at`. Else 401. A database outage answers the one 503 of
   `_identity_unavailable` (`deps.py:261`), with `Retry-After: 2`. Any other
   failed read is a 401, as step 4 of branch 0 says.
4. `SANDBOX_DOOR_ORGS` names the row's organization, or it is `*`. Else 401.
5. The method is GET. Else 403 `sandbox_read_only`.
6. The pair of the method and `_matched_template(request)` (`deps.py:1426`)
   is in `SANDBOX_ROUTES`. A class X row of `SANDBOX_APPS` gets 403
   `sandbox_route_excluded`. Any other pair gets 404 `sandbox_route_unknown`.
7. The row's `read_scopes` hold the read scope of the pair's app (decision
   7). Else 403 `sandbox_scope`.
8. The query parses, with no repeated key, through `agent_signing.query_pairs`.
   Else 422 `sandbox_bad_query`. Then the page cap. A value of `limit`,
   `page_size` or `per_lane` passes only when it matches `^[0-9]{1,3}$` and
   is 100 or less. Any other value of these keys gets 422 `sandbox_page_cap`.
9. The call cap (decision 9). Else 429. A Redis outage gives 503.
10. `_with_resolved_access` (`deps.py:244`) resolves the member of the ROW.
    The resolved organization must equal the row's, and the access must be
    active. Else `clear_tenant()` and 401, or the 503 of an outage, as step
    7 of branch 0 does.
11. The sibling returns the member's `UserContext` with a new field
    `sandbox: SandboxScope | None` (`acb_auth/roles.py:81`). It holds the
    run, the thread, the phase, the app id, the version and the read scopes.
    It never holds the token or its hash. `agent` stays `None`, because a
    capability has no pins and no personal switch.

No step before step 10 binds a tenant. So a refused request leaves no tenant
bound.

**Each refusal raises.** The sibling raises an `HTTPException` for each
refusal. It never returns the anonymous context. Branch 0 returns that
context, but `require_authenticated` (`deps.py:1481`) lets an anonymous
context through on a template of its `public` list. So a request with a
capability never reaches a public route. A WebSocket route gets no
`Request`, so the sibling does not run there. Such a request is then
anonymous, and that route's own check refuses it.

The sibling does not call `_bind_session_member`, because no row of
`SANDBOX_ROUTES` calls a model (decision 2).

**The log level.** A refusal before step 4 logs at info, because anybody on
the network can cause it. That includes step 3: an unknown, expired or
revoked token. A refusal at step 4 or later logs at warning, as
`_UNSIGNED_REFUSALS` (`deps.py:436`) splits branch 0.

**The digest.** The two new functions that see the request,
`_is_sandbox_request` and `_sandbox_user`, join `_BRANCH_ZERO`
(`tests/unit/test_tenant_request_binding.py:238`). The helpers that do not
see the request join `_BRANCH_ZERO_HELPERS`. So the scan, the tripwire and
the ONE digest pin (`_BRANCH_ZERO_DIGESTS`, `:1210`) cover the sibling.

- Why not a second pin: the scan already refuses a request handed to a
  function outside `_BRANCH_ZERO`. A second pin for the same boundary would
  be a second fence that drifts.
- The sibling gets its own header set in the scan: `x-sandbox-capability`,
  and the header names that it reads only to refuse: `authorization`,
  `x-user-email` and `x-user-role` (`x-actor-via` is in the shared set
  already). Only `_is_sandbox_request` and `_sandbox_user` may name them, so
  the scan still refuses such a read in `_agent_user`. The tripwire allows
  them only while the sibling runs. The sibling reads the `x-agent-` prefix
  through the header names, as branch 0 does.
- `_TRIGGER_PREFIX` (`test_tenant_request_binding.py:360`) becomes a tuple:
  `("x-agent-", "x-sandbox-")`.
- The ContextVar of decision 9 stays. The scan allows only
  `request.scope.get` on the scope, so the sibling cannot write the scope.
- The pin changes in one commit. That commit carries the diff-reviewer
  review and the independent verification of `external_agent_access.md`
  §10.1.
- `acb_auth/sandbox_capabilities.py` is outside that digest, as
  `agent_tokens.read_live_connection` is. SBX-F6 pins its own digest in
  `tests/unit/test_sandbox_door_identity.py`.

**4. The flag: `SANDBOX_DOOR_ORGS`.**

- A `Settings` field `sandbox_door_orgs: str = ""`, beside
  `compute_run_orgs` (`settings.py:2568`). A comma list of organization ids,
  or `*`. The default is empty, so the door is off.
- Its one reader parses it as `api_connections_flag.py:22` does: split on
  commas, trim, lower case.
- The name ends in `_ORGS`, so a SIGHUP reloads it
  (`gateway/flag_reload.py:60`). A flip ends no chat run.
- **The org is not known before the lookup.** An empty flag refuses every
  request at step 1, with no read. A flag with a value lets the lookup run,
  and step 4 checks the row's organization.
- **Why not the `tools:` entry.** `tools` is not in `MAF_CODING_TARGETS`
  (`sandbox_broker.py:125`). `parse_maf_coding_scope` raises `ValueError`
  on an unknown target, and the check then turns every target off (§0c
  item 4). Also, the gateway does not read `MAF_CODING_SCOPE`. SBX-4 adds
  `tools`, and `tools:<org>` stays the feature flag of a run (§6.2).
  `SANDBOX_DOOR_ORGS` is the hot kill switch of the door.
- `*` follows §0c: allowed only while self-serve signup is off. The code
  holds the rule. `door_orgs()` reads `*` as empty while
  `SELF_SERVE_SIGNUP_ENABLED` is on, as `compute_enabled` does
  (`sandbox_broker.py:805`).
- SBX-2 flips nothing. The production value joins the SBX-9 checklist, and
  each flip there is an owner act (SBX-G1).
- **SBX-2d adds `SANDBOX_DOOR_API_ORGS`**, default empty, in the same
  grammar. The door answers 404 for `POST /connections/api/{name}/read`
  unless this flag and `SANDBOX_DOOR_ORGS` both hold the org of the row. Its
  one reader is `acb_common.api_connections_flag.sandbox_door_api_allowed`.
  A flip is OWNER-GATE (`enforcement-flip`).
- **A note for the SBX-9 checklist.** The Caddy block of the public host
  strips each `X-Sandbox-` header, so the door answers on the private
  network only. That is a `deploy/` change, and an owner act.
- The builder adds one paragraph to `docs/flag_reload.md`, under "The flags
  that reload", in alphabetical order:

```text
`SANDBOX_DOOR_ORGS` opens the sandbox door (`agent_sandbox.md` §12.2,
SBX-2). Empty, each request with a capability gets 401 before any read. `*`
lists every org, and it is allowed only while self-serve signup is off. Its
one reader is `acb_auth.sandbox_capabilities.door_orgs`. A reload applies a
change. The flip stays OWNER-GATE (`enforcement-flip`).
```

**5. A new exempt table, not a new `kind` of `agent_token`.**

- `agent_token` has `connection_id NOT NULL` with a foreign key to
  `agent_connection`, and a CHECK of three kinds
  (`248_agent_access_tokens.sql:151`, `:169`, `:177`). A capability has no
  connection. It has a run, a thread, a phase and two scope sets.
- A new kind would relax a NOT NULL and a CHECK on a live auth table. It
  would also give its columns a second meaning. §7.2 calls that a defect.
- So SBX-2 adds `sandbox_capabilities`. It costs one exempt entry.
  `test_tenant_coverage.py:89` raises the cap from 19 to 20. A new test there
  pins the entry and its reason.

The reason in `gen_tenant_migration.EXEMPT` (`scripts/gen_tenant_migration.py:70`):

```text
"sandbox_capabilities": "looked up by token hash before the tenant is known; returns organization_id so the door can bind it"
```

The columns are those of §7.5, with these rules:

| Column | Rule |
|---|---|
| `token_sha256` | Primary key. `CHECK (token_sha256 ~ '^[0-9a-f]{64}$')` |
| `organization_id` | Not null. Foreign key to `organization (id)`, `ON DELETE CASCADE` |
| `member_email`, `run_id`, `thread_id` | Not null |
| `app_id`, `version` | Null |
| `phase` | Not null. `CHECK (phase IN ('build', 'smoke', 'run'))` |
| `read_scopes`, `write_scopes` | Not null, default `'{}'`. `CHECK (phase <> 'smoke' OR cardinality(write_scopes) = 0)` |
| `created_at` | Not null, default `now()`. New beside §7.5, for the next rule |
| `expires_at` | Not null. `CHECK (expires_at <= created_at + interval '15 minutes')` |
| `revoked_at` | Null |

- Two indexes: `(organization_id, run_id)` for the revoke of a step, and
  `(expires_at)` for the sweep.
- **Grants.** No RLS policy, because the table is exempt. The file revokes
  every privilege from `PUBLIC` and from `anon`, `authenticated` and
  `service_role`, in the loop of `222_chat_session_exists.sql:96`. It grants
  `SELECT, INSERT, UPDATE, DELETE` to `acb_app` in a guarded block. The
  default privileges give the same, and the explicit grant makes the
  intent readable.
- **The number (R1).** Take the next free number at build time. `main`
  holds 498, and the production ledger holds up to 501. So take a number
  above both, and run `bash scripts/premerge.sh` before the merge.
- **Expand only (R6).** A new table with `CREATE TABLE IF NOT EXISTS`. It
  changes no table that exists, and old code names nothing new.

**6. The capability API.** One module,
`packages/acb_auth/acb_auth/sandbox_capabilities.py`. `acb_auth` holds it,
because `deps.py` imports it and `acb_auth` cannot import the gateway.

```python
TOKEN_PREFIX = "msbx_"
MAX_TTL_S = 900
PHASES = ("build", "smoke", "run")

async def mint(*, org: str, member: str, run_id: str, thread_id: str,
               phase: str, read_scopes: Iterable[str],
               write_scopes: Iterable[str] = (), app_id: str | None = None,
               version: int | None = None, ttl_s: int = MAX_TTL_S) -> Minted
async def revoke(token_sha256: str) -> bool
async def revoke_step(*, org: str, run_id: str, phase: str) -> int
async def sweep() -> int
async def lookup(raw: str) -> Capability | None
def door_orgs() -> frozenset[str]
```

- **`mint`** writes one row and returns `Minted(token, expires_at)`. The raw
  token leaves the module once, in that value.
- **One clock.** `mint` computes `expires_at` in the INSERT as `now() +
  make_interval(secs => :ttl_s)`, and reads it back with `RETURNING`. The app
  clock never sets `expires_at` or `created_at`. So the CHECK of decision 5
  holds at `ttl_s=900` when the two clocks differ.
- `mint` raises `ValueError` for each of these:
  - `ttl_s` below 1 or above 900. The ceiling is 15 minutes (§5.1).
  - A phase outside `PHASES`.
  - A read scope outside `SANDBOX_READ_SCOPES` (decision 7).
  - Any write scope. In SBX-2 `write_scopes` is always empty. SBX-3 opens it
    for `run` only (§12.5 decision 6).
  - An `org` that is not a UUID, or an empty `member`, `run_id` or
    `thread_id`.
- **R5e.** `org` and `member` come from the run binding, never from tool
  input or a request: `executor._current_run_org()` (`executor.py:514`) and
  the run's member. The ONE caller is the broker step of SBX-4. Until SBX-4,
  only tests call `mint`. SBX-F1 scans the source and fails when a module
  outside `tests/` calls `mint`. SBX-4 names its one caller in that scan.
- **`revoke`** sets `revoked_at` on one live row. **`revoke_step`** sets it
  on each live row of one run and phase. The end of a step calls it.
- **`sweep`** deletes each row 1 day after `expires_at` (§7.5). SBX-2 has no
  caller of it, because only tests mint. SBX-4 schedules it with the first
  real mint.
- **`lookup`** copies `agent_tokens.lookup_token` (`agent_tokens.py:1942`).
  It rejects a value with the wrong shape before any read. It hashes the
  whole header value, the prefix `msbx_` included, with
  `agent_tokens.hash_token` (`:206`). `mint` hashes the same string. One point read by the key
  `token_sha256`, in an UNBOUND session (`agent_tokens._session`, `:699`), with
  `expires_at > now() AND revoked_at IS NULL` in the WHERE. It binds no
  tenant.
- **One capability for each step.** SBX-4 needs this, because the build,
  the smoke test and the run each have their own phase and scopes. The
  broker passes the environment only at `docker run`
  (`sandbox_broker.py:1292`), and `exec()` takes no environment (`:3488`).
  So SBX-4 must deliver a fresh token for each step. Two ways exist: `docker
  exec -e`, or a file in the run-data dir. That choice is SBX-4's work. The
  API already allows any number of rows for one run.

**7. The scopes.** The read scopes use the `<app>:read` words of
`agent_oauth.py:79` and `App.read_scope` of the manifests.

- `SANDBOX_READ_SCOPES` is the read scope of each app in `SANDBOX_APPS`:
  `crm:read` and `projects:read`.
- Each pair of `SANDBOX_ROUTES` comes from exactly one app. So it needs
  exactly one scope: `read_scope` of that app.
- Step 7 checks it with `agent_oauth.scope_holds` (`agent_oauth.py:120`),
  the one cover rule.
- A capability for a tool holds the scopes of its `tool.json` (SBX-4). In
  SBX-2 a test passes them to `mint`.

**8. The answers.** Each refusal has a fixed code. A route's own answer
passes unchanged.

| Case | Status | Code |
|---|---|---|
| The flag is empty | 401 | none |
| No live row: unknown, expired or revoked | 401 | none |
| The flag does not name the row's org | 401 | none |
| A bad header shape, or a second credential | 401 | none |
| A method other than GET | 403 | `sandbox_read_only` |
| A class X row of `SANDBOX_APPS` | 403 | `sandbox_route_excluded` |
| Any other pair off the list, or no matched route | 404 | `sandbox_route_unknown` |
| The row lacks the app's read scope | 403 | `sandbox_scope` |
| A repeated query key, or a query that does not parse | 422 | `sandbox_bad_query` |
| A page larger than 100 | 422 | `sandbox_page_cap` |
| More than 600 calls in the step | 429 with `Retry-After` | `sandbox_call_cap` |
| An answer larger than 4 MB | 422 | `sandbox_response_too_large` |
| The member is no longer active, or in another org | 401 | none |
| The route refuses the member | The route's own 403 or 404 | The route's own |
| A database or Redis outage | 503 with `Retry-After: 2` | none |

The 401 cases are alike on purpose, so a stranger learns nothing. §5.2 said
429 past each limit. SBX-2 keeps 429 for the call count only. The page and
the size get 422, because the same request fails again. A retry after a
wait would not help.

**9. The limits.**

- **Calls: 600 for each capability**, so for each step. A counter in
  `tenant_redis`, in `organization_scope` of the ROW's organization, under
  the namespace `sandbox_door_calls` and the key of the token hash. Its TTL
  is the time to `expires_at` plus 60 s. It copies `_claim_door_read`
  (`deps.py:694`). A refused call before step 9 does not count.
- **Redis down: fail closed.** The door answers 503, as `_claim_door_read`
  does (`deps.py:715`). The door is reachable from the network of the box,
  so an open count is not safe.
- **The page: 100 rows.** The MCP door clamps its pages in the edge
  (`agent_edge/tools.py:1439`, `LIST_LIMIT_MAX = 100`). The sandbox door has
  no edge. So step 8 refuses a query value above 100 for the keys `limit`,
  `page_size` and `per_lane`. The CRM lists already cap `page_size` at 100
  (`routes/crm/core.py:159`). `GET /projects/tasks` takes `page_size` up to
  500 with `compact` (`tasks.py:586`), and the door refuses each value above
  100 there too.
- **What the page cap does not hold.** A route that takes no size key uses
  its own size. `GET /crm/owners` returns up to 500 rows. The 4 MB cap of the
  answer is the backstop for each such route.
- **The answer: 4 MB.** A pure ASGI middleware, `SandboxDoorLimits` in
  `apps/services/gateway/gateway/sandbox_door.py`, acts only on a request
  that the sibling admitted. It reads a ContextVar that the sibling sets at
  step 11. It buffers the answer up to 4,194,304 bytes. A larger answer
  becomes the 422 of decision 8, and no byte of it leaves. The builder proves
  with a test that the ContextVar reaches the middleware.
- **The log line.** The sibling writes `sandbox.door.call` for each refusal.
  The middleware writes it for each admitted call, after the answer
  (decision 13).

**10. Connector reads.** The owner decided on 2026-11-26, in chat:

```text
"sandbox code acts as the member through the one Metorite door; the gateway calls Zoho, Outlook and other connectors with the stored credential; no provider token or platform secret enters the sandbox; reads run, writes wait for the member's card."
```

- **CRM and Zoho, measured.** Each CRM row of SBX-2 reads the local tables.
  `GET /crm/leads` reads `crm_leads` (`routes/crm/core.py:1714`).
  `GET /crm/modules/{module}/records` reads `crm_module_records`
  (`modules.py:683`). No class A GET calls Zoho at request time. Only the
  sync engine and the connection test call `fresh_zoho_credential`
  (`connection.py:659`). So in Mirror mode a tool reads the mirror, as old as
  its last sync. The tool gets no live Zoho read, and no Zoho credential.
- **API connections are the exception (SBX-2d).** By the owner decision
  above, the gateway calls a connector with the stored credential. So
  `POST /connections/api/{name}/read` gives a tool a live read of an API
  connection, such as Zoho Books. The tool still gets no credential.
- **Deferred by name.** Each is a slice of its own. The dispatcher makes
  each task and writes its number.

| Slice | Scope | It needs |
|---|---|---|
| **SBX-2b-1** (task 3991, build task 6104) | The four CRM timelines that hold the member's own mail. **The slice below holds the spec.** 🔨 **BUILT dark** (2026-12-11, task 6104). No flag flip, no migration | The owner answer of 2026-12-11 (answer `7fce21c2`, Q1 and Q3). No new route, no migration and no `email.py` |
| **SBX-2b-2** (task 3991) | The Email rows `GET /email/messages` and `GET /email/search`. **DEFERRED.** The owner answer (Q2) keeps them off, and the door gets no query-pin seam | A new owner decision, then `email.py` of MCP-P2a (`external_agent_access.md` §19.10, task 866, WS-MCP) with the pins P-1 and P-2 of §19.10a.2 |
| **SBX-2c** (task 3992) | Calendar reads through the door. **A decision record, NO-GO today** (below) | CE-10i-1 to CE-10i-4 (`calendar_events_reminders.md` §10), and a Calendar manifest that no slice owns yet |
| **SBX-2d** (task 3993) | `POST /connections/api/{name}/read` (`read_operation` in `routes/api_connections.py`). **The slice below holds the spec.** It stays dark behind the new flag `SANDBOX_DOOR_API_ORGS`, because production holds `API_CONNECTIONS_ORGS=*`. 🔨 **BUILT dark** (2026-12-09), and **merged** (PR 4145, `d53b5a4937`). The door side only. The door client is a later slice (decision 6) | A rule for a class A POST on the door, a body cap, and no write of member data. The owner approved the decisions (answer `4fc938df`) |

**SBX-2b-1 — the member's own mail in the four CRM timelines (task 3991).**
Audit of 2026-12-11 (Opus, task 3991). Risk tier HIGH, because mail text
reaches member code. It is AGENT-SAFE to build dark.

The flag flip of `SANDBOX_DOOR_ORGS` is an OWNER-GATE act
(`enforcement-flip`). SBX-9 is an owner gate too. The dispatcher writes the
build task and puts its number in the SBX-2b-1 row above. The anchors below
were read on `a7d4345dd6`. Read them again at dispatch.

**The owner answer.** Answer `7fce21c2-6821-4bfd-9d35-eaf7725b921d`, Vijay
(`vjvarada@hathilabs.com`), 2026-12-11, on task 3991 (question seq 33011). He
took the recommended set.

| Q | Answer | What it fixes |
|---|---|---|
| Q1 | YES | Sandbox code reads the subject and the snippet of the member's own mail. It reads them only in the four CRM record timelines. Each entry also carries the thread id, the account id, the message id, the folder, the sender name, the sender email, the time received and the thread status (`activities.py:469` to `:478` on `b89066a361`) |
| Q2 | The Email rows stay off | `GET /email/messages` and `GET /email/search` get no `sandbox=True`. The door gets no new seam that pins a query. This defers SBX-2b-2 |
| Q3 | YES | A tool that read mail counts as outside content for the build card of D233.6 |
| Q4 | Calendar waits for CE-10i-1 to CE-10i-4 | Decision record SBX-2c below |
| Q5 | No shared mailbox | The scope is the own mailbox (`user_id`) only, as the timeline has it today |

**The anchors.** The audit read them on `a7d4345dd6`. The build read them
again on `b89066a361` (task 6104), and each line number below is of that
commit.

- The four routes are `lead_timeline`, `deal_timeline`, `contact_timeline` and
  `organization_timeline`, at `routes/crm/activities.py:518`, `:528`, `:539`
  and `:549`. Each calls `_timeline` (`:152`) with the caller.
- The mail join is `_record_addresses` (`:350`) and `_email_entries` (`:399`).
  Spec text before 2026-12-11 cited `:397`.
- The mail scope is `_email_account_scope` at `:324` (the text at `:342`). Its text is
  `em.account_id IN (SELECT id FROM email_accounts WHERE user_id = :uid)`.
  `_email_entries` binds `:uid` to the email of the caller, never to a
  request value.
- The read is a plain `SELECT`. It reads `email_messages` and left-joins
  `email_thread_status`. It writes nothing, and it calls no model. It returns
  the subject, the snippet, the folder and the sender of the newest message
  in each thread.
- The manifest rows are in `app_manifests/crm.py` at `:187` (leads), `:204`
  (deals), `:222` (contacts) and `:240` (organizations). Each has class A and
  `off_door=_DOOR_READ`. Before the build, none had `sandbox=True`.
- Before the build, the fence `tests/unit/test_sandbox_routes_coverage.py`
  listed the four paths in `KEPT_OFF`, under the comment "CRM: the
  timelines that hold mail (SBX-2b)". The build moved them to `CRM_OPEN`,
  under "Timelines with mail (4, SBX-2b-1)" (`:56`).
- The module timeline `GET /crm/modules/{module}/records/{record_id}/timeline`
  (`crm.py:375`, `modules.py:958`) already has `sandbox=True`. It holds no mail.
- `SANDBOX_DOOR_ORGS` exists and is empty on main.
- `run_tool` (`acb_skills/user_tool_build.py:3618`) is on `RUN_CLEAR_TOOLS`
  (`acb_skills/egress.py:972`), so a call of it does not mark the run.
  `mark_run_outside_text` is at `egress.py:1031`. The run mark is a map of the
  orchestrator process (`egress.py:958`, "No Redis holds it"). `build_tool`
  reads it at `user_tool_build.py:2874`, and the repair gate reads it at
  `:4135`. The door runs in the gateway process, so a call of
  `mark_run_outside_text()` in the process of the door marks nothing.
- The door already counts per capability token. `gateway/sandbox_door.py`
  (`_count_fault`, `_count_answer`) calls `sandbox_door_faults.count_fault`
  and `count_answer`. The orchestrator reads them with `_read_faults`
  (`user_tool_build.py:807`).

**Scope.**

- `sandbox=True` on the four timeline rows of `crm.py`. The four paths leave
  `KEPT_OFF` in the fence test.
- **The mail record (Q3).** The door counts a mail read for each token, as it
  counts a 5xx. `sandbox_door_faults.py` gets a new namespace, `count_mail_read`
  and `door_mail_reads`. The middleware calls `count_mail_read` once for each
  request. It counts only a 200 answer of the four timeline templates. The key
  has the life of the 5xx count. A lost count sets the mark
  `refusal_count_lost`, as `_mark_lost` does today.
- **The mark in the orchestrator: the readers.** Two steps of `ToolBuild`
  read the record after each command: the smoke round (`_smoke`) and the run
  step (`_run_step`). The helper is `_mark_mail_read`
  (`user_tool_build.py:831`). The run step covers the first run of
  `build_tool`, each `run_tool` (through `stored_run` and `_stored_steps`)
  and the first run of the SBX-12a repair. The persist gate
  (`_persist_refusal`, `:2605`, with its mark read at `:2619`) reads the
  token only after a pass, so it cannot be the only reader.

  **The fault path.** A timeout or a sandbox fault after the mint skips the
  read in the `try`. Then the `finally` of each step reads the record after
  the revoke, under `asyncio.shield`. The fences are
  `test_a_smoke_fault_after_a_mail_read_marks_the_run` and
  `test_a_run_fault_after_a_mail_read_marks_the_run`.

  **The correction.** The text of 2026-12-11 named three readers: the smoke
  round, the persist and the repair. It missed the first run of
  `build_tool` and of the repair, and the build corrects it.

  **The rule of the mark.** Each read calls `egress.mark_run_outside_text()`
  in its own process when one of two things holds. The first is a mail
  count above 0 from `door_mail_reads`. The second is
  `sandbox_capabilities.refusal_marked(org, run_id)` returning True, or a
  failed read of either one. The second case closes the lost count. After a
  failed INCR, `_mark_lost` (`sandbox_door_faults.py:179`) sets
  `refusal_count_lost` on the row. Then `door_mail_reads` returns 0 and
  raises nothing.
- **The order in `run_tool`.** The run step marks the run before it
  returns. This comes before `_failed_answer` and the repair call (`:3733`),
  because the repair gate reads `run_read_outside_text` (`:4135`).
  `_failed_answer` always calls `_repair`. The refusal happens inside
  `_repair`: `_repair_gates` gives `marked`, and the log line of the repair
  has the outcome `refused_marked`. So a failed run that read mail gets no
  repair card and no repair build. The next `build_tool` of the same run
  shows the build card (D233.6, §12.12).
- **The residual that stays.** `_mark_lost` catches every error and only logs.
  So a failed mark leaves the run clear. SBX-2b-1 accepts this residual. It is
  the same gap as a lost 5xx count whose mark fails today, and the code gives
  no way to close it. An over-mark is safe, because `refusal_marked` is also True for a
  lost refusal count.
- The session mark and any `web:` profile refusal belong to the slice that
  adds web profiles. No slice owns it yet. SBX-2b-1 claims no more than the
  run mark.
- No migration, no new route, no `email.py`, no new flag.

**Not in SBX-2b-1.**

- No Email row, and no query-pin seam (Q2).
- No Calendar read (Q4) and no shared mailbox (Q5).
- No attachment, no HTML body, no send and no draft.
- No `tool_failure` report text. SBX-14 and the consent rule of
  `tool_failure_log.md` keep error text away before the member consents, so
  mail text in an error never reaches the log.
- No change to the module timeline, to branch 0 or to `MCP_ROUTES`.

**The rules that bind mail text in the sandbox.** Each one still holds.
SBX-2b-1 changes none of them. It narrows the one case that §12.2 kept off.

The mail text does reach three model paths. The line numbers are of
`user_tool_build.py` on `b89066a361`.

1. `run_tool` returns the result to the chat model (`:3707` and `:3709`).
   The Q3 run mark covers this path.
2. The repair of SBX-12a sends up to 4 KiB of failed output to a model
   (`REPAIR_OUTPUT_MAX`, `:3817`). The Q3 run mark covers this path too,
   because the repair gate reads it first.
3. In a build session, a smoke round can fail after `main.py` prints a
   timeline subject. Then `_session_smoke` (`:4903`) sends `result.output`
   to the model of the build session. It sends it through `_session_reply`
   (`:4918`, defined at `:4980`). The smoke round sets the run mark before
   that reply. But no reader of the mark gates the build model inside that
   build. So the run mark does not protect this path. The frame protects
   it. `_session_reply` scrubs the output (`scrub_for_model`), keeps the
   tail, and frames it as untrusted text (`untrusted.frame_untrusted`,
   `:4995`). The owner answer `7fce21c2` covers this path as it stands. The
   build adds no new reach.

Vijay (`vjvarada@hathilabs.com`) confirmed all three paths on 2026-12-11.
Answer `11d3f23b-465a-4f86-8c43-5e263df02d11`, on task 6108, chose "Yes: all
three paths as built". The three paths are the marked run, the framed text and
no repair of a marked run. This answer covers the `run_tool` result, the SBX-12a repair and the build-session smoke output.
It does not flip `SANDBOX_DOOR_ORGS`. The flip waits for the owner preview
and a dated grant (task 6108).

| Rule | Date | What it says | How SBX-2b-1 keeps it |
|---|---|---|---|
| §12.2 decision 2 | 2026-11-26 | The timelines that hold mail stay off the door until a slice opens them | The owner answer opens the four rows, and no other row |
| AD-11 and D-EA-7 (`external_agent_access.md`) | 2026-10-30 | No model call through a door, and no AI credits. The pins P-1 (`mark_read=false`) and P-2 (`hybrid=false`) of §19.10a.2 keep the Email reads clear | The timeline read marks nothing read and embeds nothing. The Email rows, which need P-1 and P-2, stay off (Q2) |
| §19.10 (`external_agent_access.md`) | 2026-10-29 | Mail is text only | The rows return the fields of the Q1 row. They return no attachment, no body and no HTML |
| D130.7 | 2026-10-27 | No tenant data on `e2b` before a data processing agreement | The `e2b` backend stays off. The mail text reaches the sandbox box under D231.2, as the next row says |
| D231.2 (`work_plan.md` §3) | 2026-11-23 | "This amends D187 decision 5 and D130.7 for the sandbox box only. Production stays on Hostinger, so member data that a sandbox run reads also goes to Google." | Mail text that a run reads goes to Google (`aroh-sandbox-1`). The owner answer 7fce21c2 and D231.2 together cover it. No new owner question |
| D233.3 | 2026-11-26 | No provider token enters the sandbox. The gateway acts with the stored credential | The code gets no mail credential. The gateway runs the timeline handler as the member |
| D233.6 | 2026-11-26 | No build card, except after outside content | Q3 makes a tool that read mail outside content, so the card shows |

**Done when.** The owner flip of `SANDBOX_DOOR_ORGS` is not part of it.
Two files hold the fence. The new file
`tests/unit/test_sandbox_door_timeline_mail_r8.py` runs on a real database
with a `NOBYPASSRLS` role (R8). The file
`tests/unit/test_sandbox_routes_coverage.py` holds the route fence.

1. Member A calls each timeline through the door. The answer holds threads of the mailboxes of A
   only. It holds no thread of member B in the same org. It holds
   no row of org B.
2. After each call, `email_messages.is_read` has no change. The table
   `email_thread_status` has no change either.
3. A tripwire sits on the model client and on the embed call. It shows that
   no call reaches either one during a call of the four rows.
4. With `SANDBOX_DOOR_ORGS` empty, the door answers 401 for each of the four
   rows, as it does today. An org outside the flag gets the same answer.
5. `test_sandbox_routes_coverage.py` stays red on a wrong set. No other
   class A GET row of CRM or Projects reads mail, so the fence is the exact
   hand lists. No Email manifest and no `/email` Route row exists, and
   `SANDBOX_APPS` is `crm`, `projects` and `connections`. So the Q2 guard is
   `test_every_sandbox_app_is_crm_projects_or_connections_and_none_is_on_the_mcp_door`
   and the new `test_no_email_pair_and_no_email_app_on_the_door`. An `/email`
   row with `sandbox=True` added to a sandbox app turns the new test and the
   exact-set test red. A drop of `sandbox=True` from one timeline row turns
   the exact-set test red.
   `test_each_pair_is_a_get_row_of_class_a_of_crm_or_projects` walks only
   `SANDBOX_ROUTES`, so it does not go red on a dropped row. The text of
   2026-12-11 named that test for both mutations. The build corrects it.
6. The counts move from 68 to 72 rows, and CRM moves from 30 to 34. The
   build edits `test_sandbox_routes_coverage.py` at `:6`, `:146`,
   `:151` to `:155` and `:470` (line numbers of `b89066a361`). The test at
   `:151` is `test_sandbox_routes_is_exactly_the_72_rows_of_decision_2`. It
   was `..._68_rows_...` before the build. The build adds
   the note "68 until SBX-2b-1" to decision 2. The done-when 11 of §12.2
   already has it.
7. A run whose code read one of the four rows leaves a door count above 0.
   Then `egress.run_read_outside_text()` reads True in the orchestrator.
   It reads True after `run_tool`, after the smoke step of `build_tool` and
   after the repair of SBX-12a. So `build_tool` shows the card (Q3, D233.6).
   A run that read only a CRM record row stays clear. The fence is
   `tests/unit/test_user_tool_inline_build.py`, which holds the run-mark
   fence.
8. A lost mail count leaves the run marked. The test makes the INCR fail,
   and the mark of the row is set. Then `refusal_marked` is True, and the run
   reads True. A failed read of the count or of the mark marks the run too.
   The same file holds this test.
9. A failed run that read mail gets no repair, and it shows the card. The test
   runs `run_tool` on a tool that exits 1 after a mail read. It shows that
   the mark is set before `_failed_answer`, and that no repair card and no
   `_repair_build` follow. The repair logs `refused_marked`. The next
   `build_tool` of the run shows the build card. `_failed_answer` always
   calls `_repair`, and the refusal is inside it (`_repair_gates`). The
   same file holds this test.
10. The door side counts only the right calls. A 200 on each of the four
   templates adds 1 to the count of the token. A 200 on a record row adds
   nothing. A 4xx or a 5xx on a timeline adds nothing. The model is
   `test_user_tool_repair.py::test_the_door_counts_its_answers`. The new test
   goes in `tests/unit/test_user_tool_repair.py`, beside it.
11. The module timeline of `crm.py:375` and `modules.py:958` keeps its row and
   its tests, with no change.

**Verify.** Run the commands in this order. Each named file exists on this
checkout. The new file is the only addition.

```
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest -q -rs tests/unit/test_sandbox_routes_coverage.py tests/unit/test_sandbox_capability.py tests/unit/test_sandbox_door_api_r8.py tests/unit/test_sandbox_door_identity.py tests/unit/test_user_tool_inline_build.py tests/unit/test_user_tool_repair.py tests/unit/test_sandbox_door_timeline_mail_r8.py
```

**SBX-2b-2 — the Email rows (DEFERRED).** The owner answer (Q2) keeps
`GET /email/messages` and `GET /email/search` off. The dispatcher builds
nothing for it. A new owner decision comes first. Then the slice needs
`email.py` of MCP-P2a (task 866, WS-MCP), and it needs both pins of §19.10a.2:
P-1 (`mark_read=false`) and P-2 (`hybrid=false`). The door has no seam that
pins a query value, and Q2 says that none is added.

**SBX-2c — Calendar (a decision record, NO-GO).** The owner answered Q4 on
2026-12-11. Calendar waits for the four slices CE-10i-1 to CE-10i-4
(`calendar_events_reminders.md` §10). PR 4374 holds CE-10i-2 only. After
CE-10i, class A holds only the member's own event reads. RSVP, sync and
connect stay off.

No build starts until a Calendar manifest exists. `external_agent_access.md`
§19.1 (near `:4082`) says that Calendar joins only with its own manifest.
No slice owns that manifest yet. MCP-P4 (near `:4624`) is the coverage fence
and builds no manifest. ONE-5 supersedes MCP-P5 (near `:4625`). The
dispatcher makes a build task only after the four CE-10i slices have merged
and a slice owns the manifest.

**SBX-2d — API-connection reads through the door (task 3993).** Audit of
2026-12-09 (Opus, task 3993). Risk tier HIGH. It edits the Route type, the
door gate in `acb_auth/deps.py` and the branch-0 digest pin. Re-verify each
anchor at dispatch, because the audit read `main` at `f48ea96dc7`.

No migration. The owner approved the seven decisions on 2026-12-09 (answer
`4fc938df`). The build of 2026-12-09 read `main` at `2706d4054c`.

*What the build made.*

- `Route.sandbox_post_read` in `app_manifests/base.py`. The app
  `CONNECTIONS_DOOR` in `app_manifests/connections.py`. The hand-held set
  `SANDBOX_POST_READ_PAIRS` in `app_manifests/__init__.py`.
  `SANDBOX_ROUTES` keeps the 68 GET rows only.
- Step 5 of `_sandbox_gate` in `acb_auth/deps.py`. The body cap in
  `gateway/sandbox_door.py`. It reads the body before the app runs, so the
  422 comes before any dependency.
- The walk refusal in `read_operation`: 403 `sandbox_walk_refused`.
- Fences: `test_sandbox_door_api.py`, `test_sandbox_door_api_r8.py` (R8),
  `test_sandbox_routes_coverage.py` and the digest pin.
- The scope is `connections:read`, not `connections_door:read`.
  `APP_ID_PATTERN` (`[a-z]{1,32}`) refuses the underscore, and the scope of
  an app is `<id>:read`. So the app id is `connections`, as the id of
  `PROJECTS_DOOR` is `projects`.

*Facts, from the code.*

- The route exists: `read_operation` in `routes/api_connections.py`. It calls
  `read_for` with the body of the request. It reads upstream with the stored
  credential, and it returns `{connection, op, status, data}`.
- No manifest row and no App covers `/connections/api`.
- A POST read cannot pass the door today. `Route.__post_init__` allows
  `sandbox=True` only on a class A GET. Step 5 of `_sandbox_gate` refuses
  each non-GET with 403 `sandbox_read_only`.
- The route reads `await request.body()` with no cap. The batch route caps
  its stream at 512 KiB.
- `API_CONNECTIONS_ORGS` is `*` on production (owner, 2026-12-01). That flag
  does not keep the door dark. Only `SANDBOX_DOOR_ORGS` does, and it also
  opens the CRM and Projects reads.

*Scope.*

- A Route marker for a POST read of class A: `sandbox_post_read=True`.
  `__post_init__` allows it only on a POST of class A with no `sends`.
- A new App `CONNECTIONS_DOOR`, with the app id `connections`, and one row
  for `POST /connections/api/{name}/read`. Its read scope is
  `connections:read`, because `APP_ID_PATTERN` refuses an underscore.
  Decision 2 changed in name only.
- Step 5 of `_sandbox_gate` admits a non-GET with no ticket only for the pair
  set of that marker. Every other non-GET still gets 403.
- A new flag `SANDBOX_DOOR_API_ORGS`, default empty. The route answers 404
  unless both `SANDBOX_DOOR_ORGS` and `SANDBOX_DOOR_API_ORGS` hold the org.
- The body cap of 64 KiB in `SandboxDoorLimits`. A larger body gets 422 with
  the fixed code `sandbox_body_too_large`, before the route runs.

*Not in SBX-2d.*

- No write. The route reads upstream with GET only (the template validator
  forces it). "No write" means no upstream non-GET and no write of member
  data. The Redis counters and the token refresh of `fresh_credential` are
  allowed.
- No `GET /connections/api/{name}/ops` (decision 5), and no `total` or
  `summary` walk (decision 4), unless the owner says so.
- No change of the door client and no new box image (decision 6).

*Decisions.* The owner approved each one on task 3993 (answer `4fc938df`).

1. **The flag.** Use `SANDBOX_DOOR_API_ORGS`, default empty, next to
   `SANDBOX_DOOR_ORGS`. `API_CONNECTIONS_ORGS` stays the flag of the route.
2. **The App and the scope.** App `CONNECTIONS_DOOR`, scope
   `connections:read` (the build changed the name, see above). A capability
   names no single connection. The
   member grant `integrations:use:api-<name>` still decides each call.
3. **The body cap.** 64 KiB, in `SandboxDoorLimits`, code
   `sandbox_body_too_large`.
4. **Walks.** The door refuses `total` and `summary` at first. One door call
   can cost many upstream calls and up to `WALK_SECONDS`.
5. **The ops route.** `GET /connections/api/{name}/ops` stays off the door.
6. **The door client.** The client keeps GET only. A POST read in the client
   changes SBX-F22 and needs a new box image, which is an owner act. So SBX-2d
   builds the door side only, and a later slice adds the client.
7. **The budget.** A door call spends the same member limiter and the same
   daily budget as chat. A door read then cannot spend more than the member
   can spend in chat.

*Done when.*

1. T1. The pair set of the marker is exactly
   `{("POST", "/connections/api/{name}/read")}`, a constant that a person
   holds by hand. The marker on a GET, on class B, C or X, or with `sends`
   raises. `Route(method="POST", cls="A", sandbox=True)` without the marker
   still raises.
2. T2. Through the real door, a POST to `/connections/api/{name}/write`,
   `/crm/leads` and `/crm/mapping/preview` still gets 403
   `sandbox_read_only`.
3. T3. A body over the cap gets 422 before the route runs. A spy shows that
   no `request.body()` runs and no upstream call goes.
4. T4. A capability without the scope gets 403 `sandbox_scope`.
5. T5. With the flag off for the org, the door gives 404, with no row read
   and no upstream call.
6. T6 (R8, a real database, the NOBYPASSRLS role). Org A and org B each hold
   a connection with the same name. A capability of org A reads the row of
   org A only, against a fake upstream. The credential of org B never loads.
   A member of org A without `integrations:use:api-<name>` gets 404.
7. T7. The door answer and the `sandbox.door.call` line hold no form of
   the access token, refresh token or client secret.
8. T8. The new digest pin of `_sandbox_gate` in
   `tests/unit/test_tenant_request_binding.py`, with the Opus review in the
   commit that moves it.

*Verify with.* `bash scripts/dev_db.sh`, then `timeout 900 uv run pytest`
on `test_sandbox_routes_coverage.py`, `test_sandbox_door_identity.py`,
`test_sandbox_door_writes.py`, `test_sandbox_capability.py`,
`test_sandbox_door_log_lines.py`, `test_tenant_request_binding.py`,
`test_sandbox_door_client.py`, `test_api_call_egress.py`,
`test_api_call_limits.py`, `test_api_connections_r8.py`,
`test_api_chat_tools.py` and `test_api_no_env_credentials.py`, with
`-n 2 -q -rs`. Then the new fences.

*Amendments the build makes.* §5.3 ("A direct non-GET answers 403
`sandbox_read_only`") names the one POST read. §12.2 decision 10 ("The tool
gets no live Zoho read") says that an API connection read is the exception,
by the owner decision of 2026-11-26. The flag table of §12.2 gets
`SANDBOX_DOOR_API_ORGS`. Gate: AGENT-SAFE to build. Each flag flip is
OWNER-GATE (`enforcement-flip`).

**11. SBX-F2 is deny by default.** No route reaches the door unless its
manifest row says `sandbox=True`. So a new gateway route needs no entry in
an exclusion list. The coverage fences of each app already force a row with
a class for each route: `tests/unit/test_crm_ui_actions.py` and
`tests/unit/test_projects_door_coverage.py`. An exhaustive exclusion list
would make each lane that adds a route edit a sandbox file. That list would
also open a forgotten route by default. This replaces the last clause of the
SBX-F2 row of §11 ("neither on the list nor in its exclusion list").

**12. The stamp `X-Actor-Via`.** The stamp of §5.2, `sandbox:<slug>@v<n>`,
holds `@`. `ACTOR_VIA_PATTERN` (`agent_oauth.py:983`,
`^[a-z0-9][a-z0-9:_.-]{0,63}$`) refuses `@`. So `capture_actor_via`
(`routes/projects/core.py:88`) would store an empty stamp.

- SBX-2 reads only, so no route records a stamp.
- SBX-2 refuses a request that carries its own `X-Actor-Via`, with 401
  (decision 3).
- **SBX-3 owns the fix.** The recommendation: change the stamp to
  `sandbox:<slug>:v<n>`, which the pattern accepts. Do not widen the
  pattern, because the MCP stamps and the timeline share it. SBX-3 also takes
  the stamp from `UserContext.sandbox`, never from a header. The same change
  applies to §8.4.

**13. The log lines.** Through `acb_common.get_logger`, as §9.1 says.

- `sandbox.capability`: org, run, thread, phase, event (`minted`, `revoked`,
  `revoked_step` or `swept`), `expires_at` and the count of read scopes.
- `sandbox.door.call`: org, run, phase, method, route template, status, the
  refusal code or `allowed`, `call_n` (the counter after the call) and the
  answer bytes. A refusal before step 4 has no org and no run.
- No line holds the token, its hash, a header value, a query value or an
  answer body. SBX-4 copies `call_n` and the bytes into `user_tool_runs`.
- SBX-2 writes no audit row for a read. §8.4 names the acts that write one.

#### Files (re-verify at dispatch)

- New: `packages/acb_auth/acb_auth/sandbox_capabilities.py` (decision 6).
- Changed: `packages/acb_auth/acb_auth/deps.py`. `_is_sandbox_request` and
  `_sandbox_user` beside `_is_agent_request` (`:410`) and `_agent_user`
  (`:952`). One line in `get_current_user` (`:1145`), before `:1176`.
- Changed: `packages/acb_auth/acb_auth/roles.py`. `SandboxScope`, and the
  field `sandbox` on `UserContext` (`:81`), default `None`.
- Changed: `packages/acb_common/acb_common/app_manifests/base.py`. The field
  `Route.sandbox` (`:172`) and its rule in `__post_init__` (`:213`).
- Changed: `app_manifests/crm.py` and `app_manifests/projects.py`.
  `sandbox=True` on each row of decision 2.
- Changed: `app_manifests/__init__.py`. `SANDBOX_APPS`, `SANDBOX_ROUTES`
  and `SANDBOX_READ_SCOPES`.
- Changed: `packages/acb_common/acb_common/settings.py`. `sandbox_door_orgs`.
- New: `apps/services/gateway/gateway/sandbox_door.py`, the middleware.
  Changed: `gateway/main.py`, which installs it.
- Changed: `scripts/gen_tenant_migration.py` `EXEMPT` (`:70`), and the
  regenerated files under `infra/postgres/generated/`.
- New: the migration `infra/postgres/<n>_sandbox_capabilities.sql` (decision
  5).
- Changed: `docs/flag_reload.md`, one paragraph (decision 4).
- Changed tests: `tests/unit/test_tenant_request_binding.py` (the lists, the
  header set and the digest), `tests/unit/test_tenant_coverage.py` (the cap
  and the new test).
- New tests: the four fence files below.

#### Done when

1. With `SANDBOX_DOOR_ORGS` empty, a request with a well-formed capability
   gets 401. A spy on the session factory and on `tenant_redis` records no
   call.
2. R8, on a real database as the NOBYPASSRLS app role: a test mints a
   capability for member M of org A with `crm:read` and `projects:read`.
   `GET /crm/leads` and `GET /projects/tasks` answer 200 with M's rows. No
   row of org B is in either answer, and org B has rows of both kinds.
3. The same capability gets 401 after `revoke` and after `revoke_step`. A
   test moves `created_at` and `expires_at` of the row back by 15 minutes
   and 1 second with an UPDATE. Then the capability gets 401. `mint` with
   `ttl_s=901` raises `ValueError`.
4. A POST with a live capability gets 403 `sandbox_read_only`. A class X
   pair (`GET /crm/export/all.zip`) gets 403 `sandbox_route_excluded`. A
   class A row off the list (`GET /crm/terms/resolve`) gets 404
   `sandbox_route_unknown`. A capability that the flag refuses gets 401 on a
   template of the `public` list of `require_authenticated` too, and that
   route does not run. Each answer leaves no tenant bound.
5. A capability with `projects:read` only gets 403 `sandbox_scope` on
   `GET /crm/leads`.
6. The member and the org come only from the row. A request that adds
   `X-User-Email` of another member, a valid internal bearer, an
   `X-Agent-` header or its own `X-Actor-Via` gets 401. A spy on branch 1a
   records no call.
7. A member whose seat is no longer active gets 401, and no tenant stays
   bound.
8. `mint(phase="smoke", write_scopes=("crm:write",))` raises `ValueError`.
   A direct INSERT of such a row fails on the CHECK. In SBX-2, `mint` with
   any write scope raises `ValueError`.
9. The 601st call of one capability gets 429 with `Retry-After`. With Redis
   down, a call gets 503.
10. A query `page_size=101`, `page_size=0100` or `page_size=1e2` gets 422
    `sandbox_page_cap`. A query with
    `page_size` twice gets 422 `sandbox_bad_query`. An answer of 4 MB plus 1
    byte gets 422 `sandbox_response_too_large`, and none of its bytes leave.
11. SBX-F2 passes: each pair of `SANDBOX_ROUTES` is a GET row of class A of
    CRM or Projects that the live router serves. No pair is class B, C or
    X, under `/agent-access` or a download, or one of the rows that decision
    2 keeps off. `SANDBOX_ROUTES` holds exactly the 78 rows of decision 2:
    40 of CRM and 38 of Projects. (68 until SBX-2b-1, task 6104, which made
    it 72. CRX 5f made it 78.)
12. The digest pin of `test_tenant_request_binding.py` changed in a commit
    that names the diff-reviewer review and the independent verification.
13. The lines `sandbox.capability` and `sandbox.door.call` hold no token,
    no hash and no answer text. A test captures each line and searches it
    for the raw token and its hash.
14. `test_tenant_coverage.py` passes with the cap at 20, and its new test
    pins the entry of `sandbox_capabilities` and its reason.
15. With `SANDBOX_DOOR_ORGS` set to org B only, a live capability of org A
    gets 401. With `*` and `SELF_SERVE_SIGNUP_ENABLED=true`, a request gets
    401, and a spy on the session factory records no read. A request with
    another `X-Sandbox-` header, or with two `X-Sandbox-Capability` headers,
    gets 401.

#### Verification commands

```bash
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest tests/unit/test_sandbox_capability.py tests/unit/test_sandbox_routes_coverage.py tests/unit/test_sandbox_door_identity.py tests/unit/test_sandbox_door_log_lines.py tests/unit/test_tenant_request_binding.py tests/unit/test_tenant_coverage.py tests/unit/test_crm_ui_actions.py tests/unit/test_projects_door_coverage.py tests/unit/test_flag_doc_sorted.py -q -rs
uv run ruff check packages/acb_auth packages/acb_common apps/services/gateway/gateway/sandbox_door.py
uv run mypy packages/acb_auth/acb_auth/sandbox_capabilities.py packages/acb_auth/acb_auth/deps.py apps/services/gateway/gateway/sandbox_door.py
```

A run with any skipped test fails the slice. R8 needs the database.

#### Fences

| # | Test file | What it holds in SBX-2 |
|---|---|---|
| SBX-F1 | `tests/unit/test_sandbox_capability.py` | Done when 1, 3, 8 and 9, the R8 half of done when 2, and the source scan of the callers of `mint` |
| SBX-F2 | `tests/unit/test_sandbox_routes_coverage.py` | Done when 11, and the rule of `Route.sandbox` in `__post_init__` |
| SBX-F6 | `tests/unit/test_sandbox_door_identity.py` | Done when 4 to 7, 10 and 15, and the digest of `sandbox_capabilities.py` |
| SBX-F29 | `tests/unit/test_sandbox_door_log_lines.py` | Done when 13. It is a new file, because SBX-1 makes `test_sandbox_log_lines.py` |
| — | `tests/unit/test_tenant_request_binding.py` | Done when 12: the scan, the tripwire and the one digest |
| — | `tests/unit/test_tenant_coverage.py` | Done when 14 |

The builder sees each new fence fail first. They are on auth and tenancy, so they
also get mutation testing (`engineering_practice.md` §4).

### 12.3 SBX-13 — the door client `metorite_door`

**Board.** Metorite task 3428. Risk tier STANDARD: one module in the image,
and no gateway change. Its end-to-end proof needs SBX-2. It may merge
before SBX-2.

**Scope.** One module that a tool imports to read Metorite as the member,
through the door of §12.2. It goes in the sandbox image, read-only. It uses
`requests` only.

**Not in SBX-13.**

- No write, and no held write. SBX-3 builds the hold, and a later slice
  adds the write calls to the client.
- No hosted name. `sandbox-api.metorite.com` waits for SBX-10.
- No egress proxy and no network change. The real path waits for SBX-4 and
  the proxy (see "The end-to-end proof").

#### The decisions

**1. Where the module lives.** `apps/services/orchestrator/sandbox/metorite_door.py`,
beside `data_engine.py`.

- The image copies it to the site-packages of the image's Python:
  `/usr/local/lib/python3.12/site-packages/metorite_door.py`, root-owned,
  mode 0444. Use one `COPY --chmod=0444` line, after the `pip install` RUN
  of `Dockerfile.coding-sandbox:86-88`.
- Why not `/opt/sandbox`: no line puts `/opt/sandbox` on `sys.path`, and the
  image has no `PYTHONPATH`. `data_engine.py` runs with `python3 -I`
  (`sandbox/data_engine.py:2734`), and `-I` leaves the script's directory
  off `sys.path`. Site-packages stays on `sys.path` under `-I`.
- Why not a `.pth` file: a `.pth` runs at each start of Python, and it adds
  a second way to find code. A plain module in site-packages needs neither.
- **Not in `SANDBOX_MODULES`.** That map (`acb_common/studio_runtime.py:41`)
  must equal the pip list of `requirements.in`
  (`tests/unit/test_coding_sandbox_packages.py:114`), and `metorite_door` is
  not a pip package. So the old row of SBX-13 ("the image test (WS43-F25)
  lists the module") changes. SBX-F22 pins the `COPY` line, as
  `tests/unit/test_data_engine.py:1565` pins the line of `data_engine.py`.
  Its Docker half imports the module under `-I`.

**2. The door name.**

- `DOOR_URL = "http://metorite-api.sandbox"`, port 80. The proxy of WS-43g
  allows ports 80 and 443 only. The name is a constant of the module. The
  client takes no host from input or from the environment.
- HTTP, not HTTPS, on this hop. The hop is the org's own internal network
  on the box, and the proxy forwards the name to the gateway. With HTTPS,
  the image would need a certificate for a private name.
- The hosted name `https://sandbox-api.metorite.com` is SBX-10's work. SBX-10
  adds it as a second constant, picked by the backend, never by input.

**3. The environment.** SBX-F22 says that the client reads no env value
except `METORITE_API_TOKEN`. The precise rule:

- The module's own code reads `os.environ` for `METORITE_API_TOKEN` only.
  A missing value raises `DoorError("no_capability")` before any call.
- WS-43g sets `HTTP_PROXY` and `HTTPS_PROXY` in the container, with the
  grant token in the URL (`maf_coding_engine.md` §7.3). The client never
  reads them itself. It leaves `requests.Session.trust_env` at its default,
  `True`, so `requests` reads the proxy settings inside the library.
- The client never sets `trust_env = False`, and never passes `proxies=`.
  It never prints or logs an env value.
- SBX-F22 scans the module's source. It fails on a read of `os.environ`,
  `os.getenv` or `os.environb` with a key other than `METORITE_API_TOKEN`.
  It also fails on `trust_env`, `proxies=`, or a URL that does not start
  with `DOOR_URL`. A read of the proxy settings inside `requests` does not
  count.

**4. The calls.**

```python
class Door:
    def __init__(self, timeout_s: float = 30.0) -> None
    def get(self, path: str, params: dict | None = None) -> dict | list
    def pages(self, path: str, params: dict | None = None,
              page_size: int = 100, max_pages: int = 50) -> Iterator[dict]
```

- `get` sends one GET to `DOOR_URL + path`, with the header
  `X-Sandbox-Capability`. It sends no other auth header. `path` must start
  with `/` and hold no scheme, no host and no `..`.
- `get` sends `allow_redirects=False`. A 3xx answer raises `DoorError` with
  the code `redirect`.
- **The paging contract.** `pages` reads a list route page by page. It
  sends `page` and `page_size` for a CRM list, and `limit` and `offset` for a
  route that takes them. A table in the module maps each paged route of
  `SANDBOX_ROUTES` to three keys: its size key, its page or offset key, and
  the key of the answer that holds the rows. The builder reads them from the
  route. `page_size` is at most 100, the door cap.
- SBX-F22 fails when a path of that table is not in `SANDBOX_ROUTES`. The
  test imports `acb_common.app_manifests.SANDBOX_ROUTES` when it exists.
  SBX-13 may merge first. Then SBX-2 adds the check that each path of
  `PAGED_ROUTES` of `metorite_door` is in `SANDBOX_ROUTES`. When SBX-2 merges
  first, the test of SBX-13 makes the check, and a skip is not allowed.
- It stops on an empty page, on a page shorter than `page_size`, or after
  `max_pages`. It yields each row. It never asks for a page above the door
  cap.

**5. The errors.** Each failed call raises `DoorError`, with `status`,
`code` and `retry_after`. Each `code` comes from the answer, or the client
sets a fixed one.

| Answer | `DoorError.code` | What the client does |
|---|---|---|
| 401 | `not_allowed` | Raises at once. The capability is dead, or the door is off |
| 403 | The door code, such as `sandbox_read_only` or `sandbox_scope`, or `forbidden` for a route's own 403 | Raises at once |
| 404 | `sandbox_route_unknown`, or `not_found` for a route's own 404 | Raises at once |
| 3xx | `redirect` | Raises at once. It never follows a redirect |
| 422 | `sandbox_bad_query`, `sandbox_page_cap`, `sandbox_response_too_large` or `bad_input` | Raises at once |
| 429 | `sandbox_call_cap` | Raises with `retry_after`. It never sleeps and retries, because the cap holds for the whole step |
| 503 | `unavailable` | Retries once after `Retry-After`, then raises. It waits 5 s at most, whatever `Retry-After` says |

The text of `DoorError` holds the status, the code and the path. It never
holds the token or the body of the answer.

**6. Held writes are out.** A write method is not in the client. SBX-3 adds
the hold, and a later slice adds the write calls with the held answer of
§5.3.

#### The end-to-end proof

Before WS-43g exists, the broker runs each container with `--network none`.
So no tool can reach a real door yet.

- **SBX-13's own `sandbox_docker` test** builds a test-only Docker network
  outside the broker. On it, a stub door container answers to the alias
  `metorite-api.sandbox` and binds port 80. The stub checks the header and
  serves two pages.
  The tool container joins the same network, imports `metorite_door`, and
  reads both pages with the capability. The broker is not in the test.
- **The real proof moves to SBX-4, with WS-43g.** A tool in a broker
  container reads two pages through the proxy and the real door. This is
  the "two pages through the door" of the old done-when.
- **The forward is not in WS-43g's scope today.** The scope of WS-43g
  (`maf_coding_engine.md` §11, WS-43g, and §7.3) has no forward of
  `metorite-api.sandbox` to the gateway, and no `run` profile. Its done-when
  8 even drops each packet from a sandbox to the host. CA-4 (task 1032) is
  WS-43g. This spec gives the forward and the `run` profile to the slice
  that builds WS-43g. Its lane must add them to its scope. The forward
  passes only a request that carries `X-Sandbox-Capability`.

#### Files (re-verify at dispatch)

- New: `apps/services/orchestrator/sandbox/metorite_door.py`.
- Changed: `apps/services/orchestrator/Dockerfile.coding-sandbox`, one
  `COPY --chmod=0444` line after `:86-88`.
- New: `tests/unit/test_sandbox_door_client.py` (SBX-F22), with a
  `sandbox_docker` half.

#### Done when

This list replaces the done-when cell of the SBX-13 row in the §12 table.
The proof with the real door moves to SBX-4.

1. SBX-F22 passes: the source scan of decision 3, and no host but
   `DOOR_URL`.
2. A unit test with a fake transport reads 250 rows in three pages of 100,
   100 and 50. No request asks for more than 100 rows.
3. A unit test maps 3xx, 401, 403, 404, 422, 429 and 503 to the
   `DoorError` codes of decision 5. The client does not retry a 429. It
   retries a 503 once, and waits 5 s at most.
4. With `METORITE_API_TOKEN` unset, the first call raises `no_capability`,
   and the fake transport records no request.
5. The `sandbox_docker` test of "The end-to-end proof" reads two pages from
   the stub door.
6. The Dockerfile holds the one `COPY --chmod=0444` line. In the image, as
   uid 1000, `python3 -I -c "import metorite_door"` exits 0, and the file is
   mode 0444 and owned by root.

#### Verification commands

```bash
timeout 900 uv run pytest tests/unit/test_sandbox_door_client.py -q -rs
timeout 900 uv run pytest tests/unit/test_sandbox_door_client.py -q -rs -m sandbox_docker
uv run ruff check apps/services/orchestrator/sandbox/metorite_door.py
uv run mypy apps/services/orchestrator/sandbox/metorite_door.py
```

A skip fails the slice. The `sandbox_docker` half runs on
`.github/workflows/sandbox-docker.yml`, as §11 says.

#### Fences

| # | Test file | What it holds |
|---|---|---|
| SBX-F22 | `tests/unit/test_sandbox_door_client.py` | Done when 1 to 6. Its `sandbox_docker` half holds 5 and 6 |

### 12.4 SBX-4b — build_tool, the build session and the smoke test

**Board.** SBX-4b1 is Metorite task 3986. SBX-4b2 is Metorite task 4049.
Risk tier HIGH. Code runs in a container that holds a live read capability.
The slice also adds a FORCE RLS table, a migration and a chat tool.

The anchors below were read again on 2026-11-27 at `main` `89559b19e`, with
the step engine in place. PR 2862 (SBX-4a), PR 2887 (WS-43g1) and PR 2935
(SBX-3b) are on `main`. Re-verify each anchor at dispatch.

**The split.** SBX-4b is two pull requests, because one Opus builder cannot
hold all of it in one round. Each half has its own proof.

- **SBX-4b1 (task 3986), the step engine.** The start path, the mounts, the
  grants, the capability, the package check, the install, the smoke test and
  the round cap (decisions 1 to 8). Also three parts with no open PR below
  them: (a) the door refusal counter, (b) `user_tool_runs`, and (c) the
  reserved agent names. A fixture package stands in for the model.
- **SBX-4b2 (task 4049), the chat half.** `build_tool`, the build card, the
  gap id in the answer of the no-match path, and the build session on the
  one harness. Also the outcome of the gap row and the line
  `sandbox.tool.build`.

**Status.** Parts (a), (b) and (c) of SBX-4b1 are built dark and merged
(2026-11-27, task 3986, PR 2896, `ae5b37cde`). Done-when 1 to 7 pass. The
merge commit names the Opus diff-reviewer review of the store digest.

- Part (c) now reads `USER_TOOL_AGENT`, as it promised.
- ✅ The step engine (decisions 1 to 8) is merged dark (2026-11-28, task
  3986, PR 2961, `c3b6b6141`). Done-when 8 to 27, 8b, 14b and 18b pass. Only
  tests call it: a source scan holds it dark until SBX-4b2 lifts the scan
  with its card.
- ✅ SBX-4b2 (task 4049) is merged dark (2026-11-28, PR 2972, `c53cf6fde`).
  Done-when 28 to 36 and 36a to 36g pass. The owner preview of rung 6b is
  task 4230, and its P3 follow-ups are task 4222.
- 🔨 Task 5539 (SBX-6f-P3, 2026-12-07) is built on branch `sbx-p3`, and it is
  not merged. It changes decisions 5 and 6: the host adds the hashes of the
  lock. A build round applies the licence and age rules at the resolve. A
  failed round names a plain reason. The card of a marked chat names the
  install from PyPI only when the call can install, and it keeps the mail
  warning. Fence: `tests/unit/test_user_tool_lock_resolve.py`.
- 🔨 Task 5563 (SBX-6f-P4, 2026-12-07) is built on branch `sbx-p4`, and it is
  not merged. A build round asks OSV at the resolve, before the grant.
  `STUDIO_FAILED` and `RUN_FAILED` name a plain reason, as `FAILED` does.
  Fence: `tests/unit/test_user_tool_lock_resolve.py`.

**Depends on.**

- **SBX-4a** (task 3803, PR 2862, merged dark `527025658`): `TOOLS_TARGET`,
  `USER_TOOL_AGENT` and the refusal in `acquire()`.
- **WS-43g1** (task 4009, PR 2887, merged dark `d2bffe963`): `grant_egress`,
  `revoke_egress`, `check_grant_hosts`, the forward of `DOOR_HOST` and
  `sandbox_egress_door_upstream`. pip needs it to reach PyPI. `metorite_door`
  needs it to reach the door name.
- **WS-43g2a** (task 4070, merged dark a95d58d09, PR 2924): one egress network for each run
  (decision 3), and the door read timeout of the proxy.
  `maf_coding_engine.md` §7.3 and §11 own it.
- **Not WS-43g2b** (task 4092). It holds the live `request_network_access`
  and the network card. SBX-4b needs neither. SBX-3b (task 4084, merged dark,
  PR 2935, `be49e45e9`) owns the `timeout_s` parameter of
  `request_confirmation`, and WS-43g2b uses it.
- **SBX-1a, SBX-2 and SBX-13**, on `main`: the gap row, the capability and
  the door, and the door client.
- **Not SBX-3.** SBX-4b holds no write. The smoke capability holds no write
  scope. The package check refuses a `tool.json` with a write scope. (The
  owner picked the SBX-3 design on 2026-11-27, §12.5. The smoke step still
  writes nothing.)

**Why not a half with no network.** A half with image packages only and no
door misses the demo of rung 6b. That demo reads two pages through the door
(§0c), and SBX-13 moved its real-door proof here (§12.3). Such a half also
needs a second start path, which WS-43g1 replaces at once. So SBX-4b waits
for WS-43g1, and no slice takes the half with no network.

**Scope.** SBX-4b1 and SBX-4b2 as above, on the Docker backend, on the dev
stack, dark. No production box gets `tools:<org>` in `MAF_CODING_SCOPE`
before SBX-9.

**Not in SBX-4b.**

- No `run_tool`, no persist, no reuse and no `app_versions.files`. SBX-5
  owns them. A pass of the smoke test keeps nothing (§6.5).
- No write and no held write (SBX-3).
- No `usage_event` and no credit check. Task 3806 asks the owner which
  credential writes the sandbox usage row. SBX-7 owns the meter. The column
  `user_tool_runs.credits` stays NULL (§7.3). The build card shows no
  estimate.
- No `docker-remote` and no `runsc` start of the target. SBX-15b owns them.
  `REMOTE_TARGETS` keeps `code_task` only (PR 2862).
- No production container and no flip. Task 3786 (BH-3, the escape risk) is
  open. SBX-4b runs in `sandbox_docker` tests and on the dev stack only.
- No `web:` profile, and no `registry.npmjs.org`. A tool is Python only.
- No age check, no advisory check, no licence check and no layer. These are
  the package rules of `ai_studio.md` §19.5. SBX-5 is their single owner,
  and no tool persists without them (the SBX-5 row).
- No silent build. SBX-20 owns the path with no card (§0d).
- No change to `deps.py`, so the branch-0 digest stays.

#### The decisions

**1. The start path.** `acquire()` keeps its refusal of `tools` (PR 2862).
SBX-4b1 adds one way in, as `run_compute` does for `compute` (main).

- `read_tool_binding()` sits beside `read_compute_binding()`
  (`sandbox_broker.py:945`). It sets the agent to `USER_TOOL_AGENT`
  (`:150`).
  So the container key is (org, `user-tool`, thread), as §6.2 says.
- The org, the member and the thread come from the run binding only (R5).
- `SandboxBroker.acquire_tool()` (`:3560`) starts or reuses that container.
  It refuses unless `maf_coding_scope_allows(TOOLS_TARGET, org)` is true.
  `acquire()` keeps its refusal (`:3297`).
- Two new settings cap it: `user_tool_max_per_org` and
  `user_tool_max_total`, each with the default 1 (§5.6). At a cap it raises
  `SandboxBusy`.
- One build runs at a time in a thread. `acquire_tool()` takes a lock of
  (org, thread), and `release_tool()` frees it at the end of the build. A
  second build in the thread gets "busy".
- A `tools` container also counts against the broker's own caps (§6.2).
  At a cap, the oldest idle `tools` container stops. With none idle, the
  build gets "busy" (`_make_tool_room`, `:3523`).
- Only the step engine calls `acquire_tool()`. A source scan in SBX-F11
  fails on a second caller.
- **Dark until SBX-4b2.** The step engine grants egress with no card. So a
  second source scan (`test_user_tool_build.py`) fails when any production
  module imports the engine or calls `start_build`. SBX-4b2 lifts that scan
  in the same change as its card.

**2. The mounts.** `mount_list` (`sandbox_broker.py:1280`) gets a `tools`
branch, `tools_mounts` (`:1253`). It mounts no working dir of an agent and no
tenant dir.

`projects_mounts` mounts the run-data dir of the same thread read-write
(`sandbox_broker.py:1171`). A folder inside that dir is still inside
that mount. So the `tools` branch mounts a sibling dir outside it:
`.run-data/<org slug>/<thread slug>.user-tool/`, called `<tool-data>` below.

| Host source | Container target | Mode |
|---|---|---|
| `<tool-data>/` | `/workspace/.run` | Read-write |
| `<tool-data>/outputs/` | `/workspace/outputs` | Read-write |

- `RunBinding` gains `tool_data_rel` (`:721`), beside `run_data_rel`. It
  derives from `agent_paths.run_data_rel`, and `agent_paths.py` does not
  change. A thread slug ends in 8 hex digits, so `<thread slug>.user-tool`
  is never the slug of another thread.
- `RunBinding.mount_root` is `<tool-data>` for a `tools` binding. The lock
  of the handle, the sandbox-dir list and `writes_refused` follow it, so a
  `tools` container never marks the working dir of the agent.

- The package lives in `/workspace/.run/pkg/`. The lock installs into
  `/workspace/.run/site/`. The smoke input is `/workspace/.run/input.json`.
- `/workspace/outputs` is not the `outputs/` folder of the member. So a build
  or a smoke test never writes a member file. SBX-5 decides the outputs of a
  real run.
- Each build starts with an empty `pkg/`.
- Each round first deletes every top-level name in `<tool-data>` except
  `pkg/` and `outputs/`, and it empties `outputs/`. So `site/`, `input.json`
  and any file that an earlier smoke command wrote (a dead token) are gone.
- The run end deletes `<tool-data>` too. `_note_run_data` (`:3764`) records
  the rel of `<tool-data>` for the thread. `end_run` (`:3822`) removes it with
  `_remove_run_data`, as it removes the run-data dir (`maf_coding_engine.md`
  §16.3). The startup sweep `remove_all_run_data` removes the whole
  `.run-data` dir, so it covers `<tool-data>` with no change.
- Today the map of `_note_run_data` holds ONE rel for each (workspace,
  thread) key. The step engine changes it to hold a set of rels for each
  key, and a `tools` binding adds `tool_data_rel`. Without the change, two
  bindings of one key overwrite each other's rel.

**3. The grants of a round.** The build card is the approval of the member.
The build session runs its commands with `--network none`. Each round of the
smoke test then moves through two grants:

1. `grant_egress` with `pypi.org` and `files.pythonhosted.org`. The install
   of decision 6 runs.
2. `grant_egress` again with `metorite-api.sandbox` only. The smoke command
   runs.
3. `revoke_egress`. The container goes back to `--network none`. This step
   also runs on a failure and on a cancel.

- **Decided 2026-11-27 (task 3986, answer `fd97a2bd`, SBX-Q2 residual).**
  Only the door is reachable while a capability is live. The install runs
  first, and then the door host only, for each smoke round and each run.
  PyPI publishes its download counts as a public dataset. So a package name
  that the code asks for can carry data out. SBX-4b builds the narrow grant
  of step 2.
- `EGRESS_TARGETS` (`:299`) gains `TOOLS_TARGET`. `projects` and `compute`
  stay out.
- `check_grant_hosts` refuses the door name while
  `sandbox_egress_door_upstream` is empty. So a stack with no door upstream
  refuses the build before any start. `start_build` and `acquire_tool` both
  ask it.
- **Two networks for each round.** The code gives one network to each
  grant, not to each run: `egress_network_name(org, container, key)`, where
  the key is the hash of the token of the grant. So the install grant and
  the smoke grant of one round each make their own network. The second
  grant removes the network of the first.

**This edits the seam of PR 2887.** `_grant_inputs` (`:4440`) compares the
name of `read_run_binding()` with the name of the handle.
A `tools` handle has the key (org, `user-tool`, thread), so that check
refuses it. SBX-4b1 changes `_grant_inputs`: for a `tools` handle it compares
with `read_tool_binding()`. The org and the member still come from the run
binding.

**The network: one for each run (decided 2026-11-27, task 4009, answer
`b5dbe733`).** WS-43g1 puts each org on one egress network, and
inter-container traffic (ICC) is on. So a `tools` container on that network
sits next to the `code_task` containers of other members of the org.

The owner chose one egress network for each run. WS-43g1 merged as it is
(`d2bffe963`), and WS-43g2a (task 4070, merged) builds it. The code names the
network from the grant key, so each grant of a run gets its own network, and
no network holds two runs. The `tools` container uses the network of its
own grant.

**4. The capability reaches the smoke command only.**

- The build phase mints no capability. A door call from a build command gets
  401 (§5.1). The session gets the list of `SANDBOX_ROUTES` and their read
  scopes as text.
- Each round mints one capability: `phase="smoke"`, the read scopes of
  `tool.json`, no write scope and `ttl_s=180` (`sandbox_capabilities.mint`,
  `sandbox_capabilities.py:255`, and `PHASES`, `:81`).
- `SandboxBroker.exec` (`:4665`) gains `env_file`. The broker writes the
  token to a file of mode 0600 in a folder of mode 0700
  (`write_exec_env_file`, `:1575`). Only the name `METORITE_API_TOKEN`
  passes (`EXEC_ENV_NAMES`).
- The broker passes that file with `docker exec --env-file`, and deletes it
  when the command ends. This is the path of the grant token of PR 2887. No
  process list shows the token.
- **No build process lives at the smoke command.** The grant of step 2
  recreates the container through `_restart` (`:4074`). So each process of
  the build ends before the token arrives. No build process can read
  `/proc/<pid>/environ` of the smoke command.
- The round ends with `revoke_step(org=…, run_id=…, phase="smoke")`. This
  also runs on a failure or a cancel.

**5. The package check.** `check_package(pkg_dir, approved_scopes)` runs on
the host, in a new module `acb_skills/user_tool_build.py`. It reads through
the safe opener and follows no link. It refuses a package when:

- the package lacks one of the five files of §6.3,
- the package holds a sixth top-level name or a file that is not regular,
- the package holds more than 262144 bytes (the cap of §7.2),
- `tool.json` is not one JSON object with `input_schema`, `output_schema`,
  `read_scopes` and `write_scopes`,
- a read scope is not in `SANDBOX_READ_SCOPES` (main),
- a read scope is not in the set that the member approved on the card,
- `write_scopes` is not empty,
- `smoke.json` holds no `input` that is valid under `input_schema`,
- `SKILL.md` has no `name` and `description` front matter,
- a lock line is not `<name>==<version>`, with no, one or more
  `--hash=sha256:<64 hex>` options (task 5539),
- the lock has more than 20 lines.

An empty lock is valid: the tool then uses the image packages only. Each
refusal has one fixed code, and the model hears that code only.

**6. The install.** The step engine runs pip, never the model. The command is
`pip install --require-hashes --only-binary :all: --no-deps --target
/workspace/.run/site -r /workspace/.run/install.lock`.

**The host adds the hashes (task 5539, 2026-12-07).** A model in a sandbox
with no network cannot know the SHA-256 of a wheel. So it left the lock
empty, or it wrote a hash that it made up. Proof 3 on production showed the
first case: no grant, no install, and a smoke run that failed on `import`.

- The model writes one `<name>==<version>` line for each package, and one
  for each indirect package, because of `--no-deps`.
- Before the grant, the host reads the lock of the checked copy, never
  `pkg/` again. It asks the JSON API of PyPI for each pin, through
  `user_tool_pkgcheck.resolve_lock`. That module is the ONE PyPI client,
  with its limits, its hosts and its stub in the tests.
- The host keeps each `bdist_wheel` file of that exact release that is not
  yanked. It writes the SHA-256 of each one as a `--hash=sha256:` option of
  the line. pip then takes the wheel that fits the platform. The lock that
  pip reads stays fully hashed.
- **A hash of the model.** A line with a hash stays valid. The host keeps
  that hash only when PyPI lists it as such a wheel of the release. Any
  other hash refuses the round with `lock_resolve_hash_unknown`.
- **Fail closed.** These fail the round: a yanked release, a release with no
  wheel, and a release with more than 200 wheels. A bad name, a name twice
  and each fault of PyPI fail it too. The code is `lock_resolve_<reason>`, with no grant and no pip.
  The build model reads a fixed hint, and the chat reads a plain reason.
- **The rules of a build round (fix round 2).** A build round applies the
  licence and age rules of the persist check at the resolve, before the
  grant. They read the same JSON answer of PyPI. Task 5563 adds the OSV rule.
  `resolve_lock(rules=True)` does this.
  - The licence rule is `_check_licence`, the one rule of the persist check.
    A release outside the list fails the round with
    `lock_resolve_licence_outside` or `lock_resolve_licence_missing`. The
    list is MIT, MIT-CMU, BSD-2-Clause, BSD-3-Clause, Apache-2.0, ISC and
    MPL-2.0. The owner added MIT-CMU on 2026-12-08 (`ai_studio.md` §19.5).
    The build model reads the package name and that list, so it can choose
    another package. The chat reads a fixed reason with no package name.
    Proof 3 showed the need: `qrcode` (a proprietary classifier) and
    `pillow` (`MIT-CMU`) passed a full install and smoke run, and then the
    persist refused them. `pillow` 11.0 and later now passes the licence
    rule. `qrcode` still refuses.
  - The age rule keeps only the wheels that are at least 14 days old. A
    release with no such wheel fails the round with `lock_resolve_young`.
    So the stored set passes the persist check, and a new package never
    runs in the smoke step.
  - **The OSV rule (task 5563).** After the age rule, each line asks OSV
    through `_check_osv`, the one OSV call of the persist check. It uses
    the same client, limits and deadline, and the normalised name.
    `api.osv.dev` is a gateway egress host already (SBX-G8). An advisory
    refuses the round with `lock_resolve_advisory_high`,
    `lock_resolve_advisory_no_severity` or `lock_resolve_advisory_unscored`.
    Each other OSV refusal fails the round with `lock_resolve_osv_fault`.
    The build model reads the package name and a fixed hint. The chat reads
    a fixed reason with no package name. So an advisory never waits for a
    full install and smoke run. A stored run asks no OSV.
  - The five files with the resolved lock must pass the files check of the
    store (`packages_store.check_files`, 5 MiB). A package that fits only
    with the model's pins fails the round with
    `lock_resolve_files_too_large`, before the install.
  - `_LOCK_RULE` names the allowed licences and the age rule. It tells the
    model to prefer a pure-Python package with few dependencies.
- **The path.** The host writes `<tool-data>/install.lock` through the safe
  opener under `host_files`. It writes it after the grant, because the grant
  restarts the container and so ends each process of the session. A later
  session command revokes the grant first. `pkg/` keeps its five files, and
  the clean of the next round deletes `install.lock`.
- **The stored tool.** The checked copy keeps the lock that pip read
  (`CheckedCopy.installed_lock`). The persist and the Studio merge store it
  as `requirements.lock` (`files_to_keep`). The package check of the host
  reads each hash of each line, so each wheel must pass the age rule. The
  persist check does not change.
- **A stored run** confirms each stored hash with PyPI again, and installs
  that same set. It applies no licence rule and no age rule at the resolve
  (`rules=False`). So a stored tool keeps working when PyPI adds a wheel to
  the release later, because the run never takes that wheel.
- The resolved lock holds at most 64 KiB, so a version fits the 5 MiB of
  `app_versions.files`. A larger lock fails with `lock_resolve_too_large`.
- An inline build (§12.8 decision 4) still refuses a lock with any line, and
  it never resolves.

- `--no-deps` makes the lock hold each indirect package too (§19.5 of
  `ai_studio.md`).
- The install has 180 s, the limit of §19.5.
- `site/` must hold 300 MiB or less after the install, the layer cap of
  §19.5. Above it the round fails with `install_too_large`.
- The broker's workspace quota (`sandbox_workspace_quota_mb`) bounds each
  download on the disk. `measure_workspace` (`:3204`) gets a `tools` branch
  for this: it measures `<tool-data>`, the one dir that the container
  mounts. Before the branch it measured the working dir only, and no quota
  bounded `<tool-data>`.

**7. The smoke test.** `run_smoke(handle, pkg)` runs one round:

1. The package check (decision 5), and the install with grant 1.
2. It writes the `input` of `smoke.json` to `/workspace/.run/input.json`.
3. It moves to grant 2, and mints the capability (decision 4).
4. It runs `python3 /workspace/.run/pkg/main.py` with a timeout of 120 s.
   The env holds `PYTHONPATH=/workspace/.run/site` and `PYTHONNOUSERSITE=1`.
5. It reads the door counts (decision 9), and revokes the capability.

The round passes when the four conditions of §6.3 hold:

| Condition | The test of SBX-4b |
|---|---|
| 1. The exit code is 0 | `ExecResult` exit code 0 |
| 2. The output matches the output schema | `/workspace/outputs/result.json` is one JSON value, valid under `output_schema`. The check uses `jsonschema`, a new direct dependency of `acb_skills`. Today `uv.lock` holds it only as an indirect package |
| 3. The step stayed inside its limits | No timeout, no exit code 137, a call count of 600 or less, and the broker's quota check passed |
| 4. No call hit a route outside the declared scopes | The refusal count of the token is 0 (decision 9). A read error of the count fails the round |

A smoke test in SBX-4b writes nothing. A plain write gets 403
`sandbox_read_only` from the door of SBX-2 (`acb_auth/deps.py:1266`), in any
phase. A POST to `SANDBOX_BATCH_PAIR` gets 403 `sandbox_read_only` because the
capability is of the `smoke` phase: SBX-3a chose that code
(`sandbox_batch.py:333`). Each refusal counts under condition 4.

**8. The round cap and the time.**

- A round is one call of `run_smoke` for one build. A build has at most 3
  rounds. The step engine holds the count, not the model.
- The fourth call raises `SmokeRoundsExhausted` before any command, and the
  build fails.
- The whole build has 600 s (`user_tool_step_seconds_build`, new, §5.6).
  The session, the installs and the rounds all count against it.
- Each round has the smoke budget of §5.6, 180 s, for steps 2 to 5. The
  install of step 1 counts against the build budget only.
- Past a budget the broker kills the step, and its row reads `timeout`.

**9. The door refusal counter.** Condition 4 needs a count that the code
cannot hide. A tool can catch a `DoorError` and still exit 0.

- `sandbox_capabilities.lookup` (main) notes the token hash and the org of a
  live row on the open `DoorCall` record.
- `sandbox_capabilities.log_door_call` (main) marks that record as refused
  for one of four codes. The codes are `sandbox_read_only`,
  `sandbox_route_excluded`, `sandbox_route_unknown` and `sandbox_scope`.
- `SandboxDoorLimits` (`gateway/sandbox_door.py`, main) then adds 1 to the
  Redis key `sandbox_door_refusals` of the token hash. It uses the tenant
  Redis wrapper of the row's org, with the life of the call counter.
- **The pass-through path changes.** Today a request that the door did not
  admit passes through byte for byte. Now the middleware makes the INCR
  before it forwards `http.response.start` of a refused request.
- `sandbox_capabilities.door_counts(org, token_sha256)` (`:653`) reads the
  call count (`CALLS_NAMESPACE`) and the refusal count. Each round has its own
  token, so no round sees the count of another round.
- `deps.py` does not change, so the branch-0 digest of
  `test_tenant_request_binding.py` stays. The store digest of
  `test_sandbox_door_identity.py` changes. Its commit names the Opus
  diff-reviewer review and the independent verification, as SBX-2 did.
- **Residual, open until SBX-5.** A Redis failure at the INCR loses one
  count. The refused call returned no data. SBX-5 must close this residual
  before it persists a tool.

**10. `user_tool_runs`.** SBX-4b1 adds the table of §7.3 in the next free
migration (R1). Book the number with `~/lanes/reserve_migration.sh` first.

- FORCE RLS through the generated migration, and an entry in
  `test_tenant_coverage.py`.
- `thread_id` is nullable, and references `chat_session (id)` with ON DELETE
  SET NULL. A run row is the record of a step that ran code, and SBX-7 adds
  its credits. A Delete of the chat must not delete that record. The writer
  still selects the chat under the bound tenant, so a chat of another org
  gives no row.
- One module, `gateway/studio/user_tool_runs.py`, runs the SQL
  (`record_run`, `:148`). The step engine opens one `tenant_session()` for
  each row.
- It writes one `build` row for each build, and one `smoke` row for each
  round. SBX-4b writes no `run` row.
- A refusal of `check_package` writes a `smoke` row with the outcome
  `refused`, and `error_class` holds the fixed code of decision 5.
- `backend` is `docker-runc` on the dev stack (§7.3).
- SBX-4b fills `api_reads`, `wall_ms`, `outcome`, `exit_code` and
  `error_class`. It writes the three write counts as 0. `cpu_ms`,
  `peak_mem_mb`, `egress_bytes` and `credits` stay NULL.
- The member purge (`routes/admin/members.py`, `_PersonRows`, main) deletes
  the rows of a leaver, as it does for `tool_gaps`. SBX-7 reviews this rule
  when credits land.
- The row writes no `usage_event`. SBX-7 adds the meter after task 3806.

**11. The reserved names.** The broker names `user-tool` and `compute` are
reserved at agent registration.

- `acb_skills/agent_paths.py` (main) gains `BROKER_AGENT_NAMES =
  frozenset({"user-tool", "compute"})`.
- Both names pass `AGENT_NAME_RE` (`agent_paths.py:131`, main). So the
  regex alone does not stop them.
- `register_agent` (`routes/agent.py:2250`, main) adds the set to its
  `reserved` set (`:2275`). A request for either name gets 409.
- A test pins the set to `COMPUTE_AGENT` (`sandbox_broker.py:169`) and to
  `USER_TOOL_AGENT` (`:150`).
- The reason: a real agent with either name shares the container key of a
  broker step (§6.2).

**12. `build_tool` (SBX-4b2).** One chat tool,
`build_tool(gap_id, read_scopes, brief)`, for the agent `orchestrator`, in
`acb_skills/user_tool_build.py`.

- **Offered** only when four things hold. `MAF_CODING_SCOPE` names
  `tools:<org>`. `user_tool_find_enabled` is on. `SANDBOX_DOOR_ORGS` names
  the org. `sandbox_egress_enabled` is on.
- A `_build_tool_withheld()` step in `_tool_injection.py` follows
  `_compute_withheld()` (`_tool_injection.py:2067`). It holds the rules of
  SBX-F7.
- **SBX-F7, the gate (audit B1).** The run gets `build_tool` only when all
  of these hold:
  - the agent is `orchestrator`,
  - the run is not delegated,
  - the turn is a pack turn of `_start_pack_turn`, in a chat with a member,
  - `MAF_CODING_SCOPE` names `tools:<org>` for the org of the binding.
- A WhatsApp turn, a delegated run, a run with no chat and every other agent
  do not get the tool. A custom agent that lists `build_tool` in its
  `tool_scope` does not get it either. An agent `tool_scope` is a list of
  tool names and names no org, so it is never the gate.
  `apps/agents/agent-orchestrator/config.json` does not change.
- The WhatsApp pack turn of `_start_pack_turn` (`whatsapp=True`) does not
  get the tool. A chat turn with no pack (an org off `TOOL_PACKS_ORGS` or
  `TOOL_SEARCH_ORGS`) does not get it either. That turn cannot call
  `find_tools`, so it writes no `no_match` row to build from.
- **The cap of 110 tools (audit B2).** `build_tool` lives only in pack turns
  (`TOOL_SEARCH_ORGS`). It gets its own reserved room beside `_COMPUTE_ROOM`,
  and `_pack_base_count` leaves it out, as it leaves out `compute_run`
  (`_BUILD_ROOM` at `_tool_injection.py:2090`, and `_pack_base_count` at `:4471`).
- **The gap id.** The tool reads the row through `gateway/studio/tool_gaps.py`
  (main) under the bound tenant. It refuses a row whose outcome is not
  `no_match`, or whose `run_id` is not this run (SBX-F8).
- It also refuses a row older than 30 minutes, or a row that already has a
  `build` row in `user_tool_runs` (SBX-F8).
- **The card.** `request_confirmation` (`acb_skills/ask_tools.py:3033`)
  shows the card of §6.1 with `non_interactive_default="deny"`,
  `fenced=True`, `responder=<the run's member>` and
  `timeout_s=sandbox_approval_timeout_seconds` (300 s by default, audit B3).
  The default wait of 3,600 s is never used here.
- **The checks run again after the approval (audit B3).** After the card
  says yes, the tool reads the gap row again. It refuses, and starts
  nothing, when the row is no longer `no_match`, is older than 30 minutes,
  or has a `build` row.
- **One call for each gap at a time (fix round P3-2, P3-3).** The tool takes
  a marker of (org, gap id) in its process before the card. The check and
  the add have no `await` between them. The marker holds through the whole
  build, and it clears on each exit path.
- A second call for the same gap gets the refusal `in_work`. It shows no
  card and starts nothing. So a decline of a second card cannot close a gap
  that a build holds.
- The marker covers one process only. A second build of the gap in another
  process can start only when the write of the `build` row failed. It still
  needs a second approval of the member.
- A fault after the entry of `start_build` sets `build_failed` (fix round
  P3-1). Only a refusal of the entry answers "not started".
- A run with no agent name is not the orchestrator. The tool refuses it
  (fix round P3-4).
- The card shows the `need` of the gap row, never the words of the model. It
  shows the read scopes of the call and the line "may download Python
  packages from PyPI".
- It shows the line of a marked session when `egress.session_is_marked` is
  true. It shows no credit estimate.
- A refusal sets the gap to `declined`, and nothing starts. An approval
  fixes the approved read scopes, and `check_package` holds the package to
  them.
- `brief` goes to the build session only. It never reaches the card.
- **The answer of the no-match path.** `tool_gap_path.sentence` (main) adds
  the gap id to the `no_match` sentence, so the model can pass it. SBX-1a
  returned no gap id (§6.1).
- **The member's build ask (task 5530, 2026-12-07).** Two asks on production
  got no gap id, so `build_tool` never ran. These rules apply only when
  `build_tool` is in the request, so an org without the four switches sees
  no change.
  - The gap hook turns an `unsure` pick into `no_match` when the member's
    typed words of the turn ask to build a tool. Only
    `assistant_profile.typed_words` counts. The query, a tool result and
    `member_message` never count. A sure pick of the engine stays.
  - A `compute_run` of the same run that failed for a missing module counts
    too, but only `ModuleNotFoundError`. Its answer gets the fixed line
    `compute_run.MISSING_PACKAGE`.
  - `FindTools` runs the hook BEFORE its rank, once in a run, when the
    typed ask says yes and the decide engine is on. So loosely related tools
    cannot hide the gap. With no sentence, the rank runs as before. The
    `compute` reason acts only after an empty rank.
  - When that early call gives a gap id, a timeout or a fault, a later empty
    rank gives `FIND_NONE` and runs no second hook call.
  - When it gives another sentence or none, a later empty rank runs the hook
    as before.
  - With no decide engine, nothing changes.
  - Each `no_match` of a typed ask shows the card, from an `unsure` pick or a
    sure `none` pick. It is never an inline build.
  - The hook records each such gap by org, run and gap id, from the run
    binding (`user_tool_build.mark_asked_gap`). `build_tool` reads the record
    and then shows the card. A fault of the read also shows the card.
  - **A missing package (task 5546, 2026-12-08).** The text of `compute_run`
    names each module of the image, from `studio_runtime.SANDBOX_MODULES`.
    For another package, it tells the model to run the code and to follow the
    `next` field. `MISSING_PACKAGE` names the build only when `build_tool` is
    in the tools. The model calls `find_tools` with the module name only, and
    then `build_tool` with the gap id and `pypi` true. **Open limit:** a
    query that ranks a tool gives no gap id, because the `compute` reason acts
    only after an empty rank.
  - With `build_tool` in the request and no inline build, the `no_match`
    sentence is `SAY_BUILD_CARD`. It names `build_tool`, the card and `pypi`. Each
    `no_match` sentence ends with `SAY_PLAIN`: the member never reads an id,
    and the model sends the member to no other agent.
  - An inline build uses the packages of the image only. A call with `pypi`
    true always shows the card, which grants the PyPI hosts.
  - Fence: `tests/unit/test_tool_gap_build_ask.py`, and
    `test_user_tool_inline_build.py::test_a_pypi_build_shows_the_card_with_the_flag_on`.

**13. The build session (SBX-4b2).** It runs on `coding_harness_agent`
(`code_session.py:365`, main), the one harness of CA-14, with the profile
`tool_builder` (§6.3, §6.9).

- Its tools are the file tools over `/workspace/.run/pkg`, `run_command`
  and `smoke_test`.
- This `run_command` is a wrapper of the step engine on the handle of
  `acquire_tool`. It is not `sandbox_tools.run_command`.
- `smoke_test` calls `run_smoke`.
- A tool pin like `_session_tool_pin` (`code_session.py:397`, main)
  withholds and refuses each other tool.
- The model is the setting `user_tool_build_model` (§6.9). Its default is
  `tier-balanced`, as for `code_task`.
- The session ends when a round passes, when the cap of decision 8 stops
  it, or at 600 s.
- **The session `run_command` (audit B4).** It is a new exec into the
  `tools` container. It runs with no egress grant, no `env_file` and no
  `METORITE_API_TOKEN`, and each command has its own timeout inside the
  build budget. Only `smoke_test` gets the token, through the step engine.
- **The fence after the lift (audit B5).** SBX-4b2 removes the scan
  `test_no_production_module_calls_the_step_engine`. A new scan takes its
  place: only `build_tool` calls `start_build`, and only after
  `request_confirmation` returns an approval. `_tool_injection.py` imports
  `build_tool` and nothing else of `user_tool_build.py`.

**14. The outcome of the gap row (SBX-4b2).** A new store call
`set_gap_outcome` in `tool_gaps.py` moves a row from `no_match` to
`declined` or `build_failed`, and from no other outcome. A smoke pass leaves
`no_match`. SBX-5 writes `built` after the first good run (§6.5). The
`build` row of `user_tool_runs` stops a second build of the same gap.

**15. The log line.** `sandbox.tool.build` of §9.1: org, run, gap id,
outcome, wall ms and smoke rounds. No need text, no code and no token. It is
the line of the chat tool, and it sits beside the engine line
`user_tool_build.build`, which stays (audit B6).

**16. The settings of the dev-stack demo.** The demo of rung 6b needs all of
these on the dev stack. None of them is set on a production box.

- `MAF_CODING_SCOPE` holds `tools:<org>`.
- `SANDBOX_DOOR_ORGS` names the org.
- `sandbox_egress_enabled` is on.
- `sandbox_egress_door_upstream` holds the address of the dev gateway.
- `user_tool_find_enabled` is on, with `STUDIO_ORGS` and `TOOL_SEARCH_ORGS`.
- **How the dev stack sets them (audit B7).** `dev_up.sh` cannot set them
  today: `flag_env` drops `MAF_CODING_SCOPE` and
  `SANDBOX_EGRESS_DOOR_UPSTREAM`, and `DEV_UP_ORGS_ON` covers only
  `SANDBOX_DOOR_ORGS` and `TOOL_SEARCH_ORGS`. SBX-4b2 adds one opt-in switch
  to `scripts/dev_up.sh`, `DEV_UP_TOOL_BUILD=1`. It sets the settings of the
  five bullets above for the seeded demo org of the dev stack only. No
  owner-gated flip is needed.
- **The fence of the switch (audit B7).** Off by default, the switch sets
  nothing. With `--data prod` there is no seeded org, so the switch refuses
  to start, and `dev_up.sh` exits with an error. `dev_up.sh` runs under
  `env -i` on the local machine only, and no box runs it.
- **The proxy on the dev stack.** The broker starts the egress proxy of
  WS-43g1 for each grant, as it does on a box. So the dev stack needs no
  separate proxy start. `SANDBOX_EGRESS_DOOR_UPSTREAM` names the local
  gateway at an address that the proxy network can reach.
- **The demo.** On the dev stack the owner asks in chat for a tool that does
  not exist. The card shows the gap need, the read scopes and the PyPI line.
  The owner clicks Approve, and the chat shows the smoke pass, which reads
  two pages through the door.

**17. The fixes of task 6028 (Rung 0, 2026-12-10).** On production,
`build_tool` made 0 tools in 9 tries. Task 6028 changes the five rules
below, and the last bullet states the limit of the fence of rule 5.

- **A tool that reads no data sends no read scope.** The code refused an
  empty `read_scopes`. A QR code maker has no scope to name, so six calls
  refused. Now `read_scopes` holds 0 to 8 scopes. The model must send it, and
  `[]` means no read. No value still refuses, and the refusal names `[]`. The
  description of the tool says so. An empty set is no read. No default scope,
  no wildcard and no fall back to the grants of the member apply. The package
  check then refuses each read scope in `tool.json`. Each capability of the
  build holds `read_scopes = '{}'`, so the door answers 403 `sandbox_scope`
  to each read. The tenant of the capability is the org of the run binding,
  as before (R5). The card shows the line "none, the tool reads no data of
  your organization". Fences: `test_user_tool_build.py::test_t6028_an_empty_read_scopes_mints_no_read`
  and `test_sandbox_capability.py::TestTask6028NoReadScope` (R8).
- **A model that ends its turn after a failed round gets another turn.**
  The session ended when the model answered in text, so two builds ended
  after round 1. The model already read the tail of the output, scrubbed and
  cut to 8,000 characters. Now `_build_session` sends a fixed text in the same
  session and asks for a repair. At most `SESSION_TURNS_MAX` (3) turns run.
  The cap of decision 8 and the budget of 600 s still bind. A pass, the round
  cap, a closed build or a fault of the model ends the session. The chat model
  still gets the plain reason of task 5539, and never the sandbox output.
  A repair session (`_repair`, which calls `_build_session` with `task=`)
  also gets up to 3 turns.
  Fence: `test_user_tool_build.py::test_t6028_the_turns_stop_at_the_round_cap`.
- **A container that does not settle gets one more probe.** The broker
  probes the same container again after `SETTLE_RETRY_S` (1 s). After a
  second failure, it refuses as before and removes the container. A probe
  that timed out gets no second probe, because it held the start gate of a
  remote box for its whole timeout. Fence: `test_sandbox_broker_tools.py`,
  the tests named `t6028`.
- **A start that fails gives one fixed answer.** A busy box and a container
  that did not settle answer `NOT_STARTED`, with one more try. A refusal of
  the broker, a bad value and a refusal before the card (`member_mismatch`,
  `no_run_bound`) come back each time. They answer `NOT_STARTED_FINAL`: tell
  the member, and do not call `build_tool` again. The Studio form has the
  same two answers. An inline build uses the same rule. A busy box and a
  container that did not settle answer `NOT_STARTED_INLINE`, and each other
  class answers `REFUSED_INLINE`. No raw error of the broker reaches the model.
- **Each refusal names the next step.** Each refusal text of `build_tool`
  tells the model what to send or do next. Fence:
  `test_user_tool_build.py::test_t6028_each_refusal_of_build_tool_names_a_next_step`.
  It reads the source of `user_tool_build.py`, and it checks three forms.
  - It checks each `return` of a literal, an f-string or a text constant.
    It also reads a `+` join and a `.format` on a literal or a constant.
    It reads each function that `build_tool` reaches by name.
  - It checks each text constant that the answer functions of `build_tool` name.
  - It checks each literal `why` of the three templates that carry one.
- **The limit of the fence.** It does not read a text that a function puts
  in a local name and then returns. It also does not read a `%` format, a
  `.join`, a `str(...)` call or a subscript. No refusal uses these forms
  today. Some functions on the path return no answer to the model, such as a
  card. The test lists each of them with its reason.

#### Files (re-verify at dispatch)

SBX-4b1, the step engine:

- Changed: `apps/services/orchestrator/orchestrator/sandbox_broker.py`.
  - `read_tool_binding`, and `tool_data_rel` and `mount_root` on `RunBinding`.
  - `acquire_tool` and `release_tool`, with the two caps and the lock of
    (org, thread).
  - The `tools` branch of `mount_list` and of `measure_workspace`.
  - The set of rels in `_note_run_data` and `end_run`.
  - `env_file` on `exec`, `TOOLS_TARGET` in `EGRESS_TARGETS`, and the tools
    case in `_grant_inputs`.
- Changed: `packages/acb_common/acb_common/settings.py`.
  `user_tool_max_per_org`, `user_tool_max_total` and
  `user_tool_step_seconds_build`.
- New: `packages/acb_skills/acb_skills/user_tool_build.py`. `check_package`,
  `start_build`, `ToolBuild.run_smoke`, the round cap and the build budget.
  Changed: `packages/acb_skills/pyproject.toml`, with `jsonschema`, and
  `uv.lock`.
- No migration: `user_tool_runs` exists (migration 506).

SBX-4b1, parts (a) to (c), merged in PR 2896:

- Part (a): `sandbox_capabilities.py` and `gateway/sandbox_door.py`.
- Part (b): `gateway/studio/user_tool_runs.py`, migration 506 and
  `routes/admin/members.py`.
- Part (c): `agent_paths.py` and `routes/agent.py`.

SBX-4b2:

- Changed: `packages/acb_skills/acb_skills/user_tool_build.py`, for
  `build_tool` and the build session.
- Changed: `apps/services/orchestrator/orchestrator/_tool_injection.py`
  (`_build_tool_withheld`).
- Changed: `apps/services/orchestrator/orchestrator/tool_gap_path.py` (the
  gap id) and `apps/services/gateway/gateway/studio/tool_gaps.py`
  (`set_gap_outcome`).
- Changed: `packages/acb_common/acb_common/settings.py`, for
  `user_tool_build_model`.
- Changed: `apps/services/gateway/gateway/studio/user_tool_runs.py`
  (`has_build_row`).
- Changed: `scripts/dev_up.sh` (`DEV_UP_TOOL_BUILD`, decision 16).
- Changed: `tests/unit/test_user_tool_build.py` (the scan of decision 13
  replaces the dark scan).

#### Done when

Each item names its test. The builder sees each test fail first.

SBX-4b1, part (a), the door refusal counter:

1. The door counts a refusal for each of the four codes of decision 9. It
   counts none for an admitted call or a 422. The line `sandbox.door.call`
   of a refusal holds no token and no token hash.
   `test_sandbox_door_identity.py::test_the_door_counts_each_scope_refusal`.
2. The count exists before the client reads the status of the refusal.
   `test_sandbox_door_identity.py::test_the_refusal_count_lands_before_the_answer`.
3. The store digest changes in a commit that names the review:
   `tests/unit/test_sandbox_door_identity.py::test_the_digest_of_the_capability_store_is_pinned`.
   The branch-0 digest does not change:
   `tests/unit/test_tenant_request_binding.py::test_branch_zero_digest_is_pinned`.

SBX-4b1, part (b), `user_tool_runs`:

4. R8, on a real database as the NOBYPASSRLS role: org B cannot see a row
   of org A. `tests/unit/test_user_tool_registry.py::test_user_tool_runs_rls`.
5. R8: a Delete of the chat sets `thread_id` to NULL and keeps the row. A
   chat of another org gives no row.
   `test_user_tool_registry.py::test_a_chat_delete_keeps_the_run_row`.
6. The member purge deletes the rows of a leaver.
   `test_user_tool_registry.py::test_the_member_purge_deletes_run_rows`.

SBX-4b1, part (c), the reserved names:

7. `register_agent` answers 409 for `user-tool` and `compute`.
   `test_user_tool_build.py::test_the_broker_agent_names_are_reserved_at_registration`.

SBX-4b1, the step engine:

8. A `sandbox_docker` test builds a fixture tool through the step engine,
   with a fixed package in place of the model.
   `test_user_tool_build.py::test_a_fixture_tool_builds_and_passes_its_smoke_test`.
8b. The `sandbox_docker` job has no Postgres
   (`.github/workflows/sandbox-docker.yml`). So done-when 8 puts stand-ins
   for `mint`, `revoke_step`, `lookup` and `record_run`. It serves the door
   kit on a real port behind the proxy, as
   `test_sandbox_network_grant.py` does with its door stub. Done-when 19 and
   27 stay R8 on a real database.
9. In that test, the package has the five files of §6.3. Its lock pins one
   small wheel that the image lacks, with its hash. The install reaches a
   stub package index on a real port through the proxy. The host of the
   stub is on the test allowlist. SBX-4b1 owns this proof. The path to the
   real PyPI stays with WS-43g3 (`maf_coding_engine.md` §11).
10. In that test, the fixture reads two pages through `metorite_door`, the
    proxy and the door kit (`tests/unit/_sandbox_door_kit.py`). Smoke
    conditions 1 to 4 pass. This is the real-door proof of §12.3.
11. `check_package` refuses a package that lacks each one of the five files,
    and a lock line with no hash. `test_user_tool_build.py::test_a_package_without_each_file_is_refused`
    and `::test_a_lock_line_without_a_hash_is_refused`.
12. The fourth `run_smoke` of one build raises `SmokeRoundsExhausted`, and
    no command runs. `test_user_tool_build.py::test_a_fourth_smoke_round_is_refused`.
13. A fixture tool with `projects:read` only calls `GET /crm/leads`, catches
    the `DoorError` and exits 0. The round fails on condition 4.
    `test_user_tool_build.py::test_a_call_outside_the_declared_scopes_fails_the_smoke_test`.
14. A fixture tool that sends a POST fails condition 4. The door answers 403
    `sandbox_read_only`. `test_user_tool_build.py::test_a_write_in_the_smoke_test_fails_it`.
14b. The step engine calls `mint` with `phase="smoke"`, no write scope and
    `ttl_s=180`. A POST to `SANDBOX_BATCH_PAIR` gets 403 `sandbox_read_only`
    and counts under condition 4. A plain POST gets `sandbox_read_only` in
    any phase, so done-when 14 alone does not prove the phase.
    `test_user_tool_build.py::test_a_good_round_passes_with_a_smoke_capability`
    and `::test_a_write_in_the_smoke_test_fails_it`.
15. `check_package` refuses a write scope, and a read scope outside the
    approved set. `test_user_tool_build.py::test_a_scope_outside_the_approval_is_refused`.
16. Each condition fails alone: exit 1, a `result.json` off the schema, a
    timeout, and one refusal.
    `test_user_tool_build.py::test_each_smoke_condition_fails_alone`.
17. A round deletes every top-level name of `<tool-data>` except `pkg/` first, and a build
    starts with an empty `pkg/`.
    `test_user_tool_build.py::test_each_round_starts_clean`.
18. An install past 180 s, or a `site/` over 300 MiB, fails the round. A
    second build in the same thread gets "busy".
    `test_user_tool_build.py::test_the_install_and_the_thread_limits` and
    `::test_a_second_build_in_the_thread_gets_busy`.
18b. A smoke command that fills `<tool-data>` past
    `sandbox_workspace_quota_mb` fails condition 3.
    `test_user_tool_build.py::test_a_full_tool_data_fails_the_smoke_test`
    (`sandbox_docker`) and `::test_a_full_tool_data_fails_condition_3`.
19. R8: the step engine revokes the capability after each round, also after
    a failure. `test_sandbox_capability.py::test_the_smoke_round_revokes_its_capability`.
20. The token never shows in the `docker exec` argv, and the env file is
    gone after the command.
    `test_sandbox_broker_tools.py::test_the_smoke_token_reaches_the_command_by_env_file_only`.
21. A background process that a build command starts does not live at the
    smoke command. A `sandbox_docker` test reads `/proc` in the smoke command.
    `tests/unit/test_sandbox_no_secrets.py::test_no_build_process_lives_at_the_smoke_command`.
22. The env of the smoke command holds `METORITE_API_TOKEN` and no platform
    secret of §5.4. A build command holds no `METORITE_API_TOKEN`.
    `test_sandbox_no_secrets.py::test_the_tools_container_holds_no_secret`
    (SBX-F4, first part, with a `sandbox_docker` half).
23. The `tools` container mounts the two dirs of decision 2 and nothing
    else. No source of it lies inside a source of `projects_mounts` for the
    same thread, and no source of `projects_mounts` lies inside one of it.
    `end_run` removes `<tool-data>`.
    `test_sandbox_broker_tools.py::test_the_tools_mounts_do_not_overlap_projects`.
24. The install runs with the two PyPI hosts only. The smoke command runs
    with the door name only. The step revokes on a pass and on a failure.
    `tests/unit/test_sandbox_egress_profiles.py::test_the_round_grants_are_narrow`
    (SBX-F5, first part).
25. With `sandbox_egress_door_upstream` empty, the build refuses before any
    start. A `tools` handle passes `_grant_inputs`, and a handle of another
    run fails it. `test_sandbox_egress_profiles.py::test_the_tools_grant_takes_the_tool_binding`.
26. `acquire()` still refuses `tools`, and a source scan finds no caller of
    `acquire_tool` outside the step engine.
    `test_sandbox_broker_seam.py::test_only_the_step_engine_starts_a_tool_container`.
27. Each step writes its row: one `build` row, one `smoke` row for each
    round, and `refused` for a failed package check.
    `test_user_tool_build.py::test_each_step_writes_one_run_row`.

SBX-4b2:

28. `build_tool` refuses a gap that is not `no_match`, from another run,
    older than 30 minutes, or with a build row. It refuses with no approved
    card. `tests/unit/test_tool_gap_detection.py::test_build_tool_refuses_each_bad_gap`
    (SBX-F8, build half).
29. `build_tool` does not reach a run with one of the switches of decision
    12 off, a run whose org `tools:<org>` does not name, or an org off
    `SANDBOX_DOOR_ORGS`. A `tool_scope` is never the gate (decision 12).
    `tests/unit/test_user_tool_injection.py::test_build_tool_reaches_only_the_gated_run`
    (SBX-F7, build half).
30. In the same test, a delegated run, a WhatsApp turn (the WhatsApp pack
    turn of `_start_pack_turn` by name), a chat turn with no pack and a run
    with no chat do not get the tool.
31. The card shows the `need` of the gap row and the read scopes. The
    `brief` of the model is not on the card.
    `test_user_tool_build.py::test_the_card_shows_the_gap_need_and_the_scopes`.
32. The `no_match` answer holds the gap id, and the other answers do not.
    `test_tool_gap_detection.py::test_the_no_match_answer_holds_the_gap_id`.
33. A refused card sets `declined`. A failed build sets `build_failed`. A
    pass leaves `no_match`. `set_gap_outcome` refuses each other move.
    `test_tool_gap_detection.py::test_the_build_moves_the_gap_outcome`.
34. The line `sandbox.tool.build` holds no need text, no code and no token.
    `tests/unit/test_sandbox_log_lines.py::test_the_build_line_holds_no_text`.
35. The session pin refuses a tool outside the session tools.
    `test_user_tool_build.py::test_the_build_session_holds_its_own_tools_only`.
36a. A custom agent that lists `build_tool` in its `tool_scope` does not
    get the tool. Only the agent `orchestrator`, not delegated, in a pack
    turn, gets it. `build_tool` has its own room under the cap of 110 tools.
    `test_user_tool_injection.py::test_build_tool_reaches_only_the_orchestrator`
    and `::test_build_tool_has_its_own_room_under_the_cap`. (Amended by
    SBX-5b4, §12.6 decision 15.) The room rule is now done-when 34 of §12.6,
    `::test_run_and_build_keep_their_places_at_the_cap`, which replaces the
    second test.
36b. The card waits `sandbox_approval_timeout_seconds`, and the gap checks
    run again after the approval.
    `test_user_tool_build.py::test_the_card_waits_the_setting_and_checks_again`.
36c. The session `run_command` runs with no egress grant, no `env_file` and
    no `METORITE_API_TOKEN`, and with its own timeout.
    `test_user_tool_build.py::test_the_session_command_holds_no_grant_and_no_token`.
36d. Only `build_tool` calls `start_build`, and only after an approval.
    `_tool_injection.py` imports only `build_tool` from `user_tool_build.py`.
    `test_user_tool_build.py::test_only_build_tool_starts_a_build_after_the_card`.
36e. `DEV_UP_TOOL_BUILD` is off by default and sets nothing. On, it sets
    the settings of decision 16 for the demo org only. It refuses
    `--data prod`. `tests/unit/test_dev_up.py::test_the_tool_build_switch_is_opt_in`.
    An error of the switch stops the start of the gateway.
    `tests/unit/test_dev_up.py::test_a_failed_env_function_stops_the_launch`.
36f. Two calls for one gap give one card and one build. The marker of the
    gap clears on a pass, a decline, a refusal, a busy start, a fault and a
    cancel. `test_user_tool_build.py::test_one_build_for_each_gap_at_a_time`
    and `::test_the_gap_marker_clears_on_each_exit_path`.
36g. A fault after the entry of `start_build` sets `build_failed`. In
    `test_tool_gap_detection.py::test_the_build_moves_the_gap_outcome`, the
    case `value_fault`.
36. A scripted `sandbox_docker` test runs the chat path end to end with a
    stub model. The model calls `build_tool`, writes the package and calls
    `smoke_test`. The tool reads two pages through the door and passes.
    `test_user_tool_build.py::test_the_chat_builds_a_read_only_tool_end_to_end`.

The owner preview of rung 6b on the dev stack is a separate D145 step. It
uses the settings of decision 16. It is not a test.

#### Verification commands

SBX-4b1:

```bash
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest tests/unit/test_user_tool_build.py tests/unit/test_sandbox_broker_tools.py tests/unit/test_sandbox_broker_seam.py tests/unit/test_sandbox_no_secrets.py tests/unit/test_sandbox_egress_profiles.py tests/unit/test_sandbox_capability.py tests/unit/test_sandbox_door_identity.py tests/unit/test_sandbox_door_log_lines.py tests/unit/test_tenant_request_binding.py tests/unit/test_user_tool_registry.py tests/unit/test_spawn_hardening.py -q -rs
timeout 1800 uv run pytest tests/unit/test_user_tool_build.py tests/unit/test_sandbox_no_secrets.py -q -rs -m sandbox_docker
uv run ruff check packages/acb_skills/acb_skills/user_tool_build.py packages/acb_skills/acb_skills/agent_paths.py packages/acb_auth apps/services/gateway/gateway/sandbox_door.py apps/services/gateway/gateway/studio apps/services/gateway/gateway/routes/agent.py apps/services/orchestrator/orchestrator/sandbox_broker.py
uv run mypy packages/acb_skills/acb_skills/user_tool_build.py packages/acb_auth/acb_auth/sandbox_capabilities.py apps/services/orchestrator/orchestrator/sandbox_broker.py apps/services/gateway/gateway/studio/user_tool_runs.py
bash scripts/premerge.sh
```

SBX-4b2:

```bash
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest tests/unit/test_tool_gap_detection.py tests/unit/test_user_tool_injection.py tests/unit/test_sandbox_log_lines.py tests/unit/test_user_tool_build.py -q -rs
timeout 1800 uv run pytest tests/unit/test_user_tool_build.py -q -rs -m sandbox_docker
uv run ruff check packages/acb_skills/acb_skills/user_tool_build.py apps/services/orchestrator/orchestrator/_tool_injection.py apps/services/orchestrator/orchestrator/tool_gap_path.py apps/services/gateway/gateway/studio/tool_gaps.py
uv run mypy packages/acb_skills/acb_skills/user_tool_build.py apps/services/orchestrator/orchestrator/tool_gap_path.py apps/services/gateway/gateway/studio/tool_gaps.py
bash scripts/premerge.sh
```

A run with any skipped test fails the slice. R8 needs the database. The
`sandbox_docker` half runs on `.github/workflows/sandbox-docker.yml`, as §11
says. The step engine adds no table, so `test_tenant_coverage.py` is not on
its list. Its two checks of the live catalog fail on the open backlog of
WS-29. Part (b) keeps the entry of `user_tool_runs`.

#### Fences

| # | Test file | What it holds in SBX-4b |
|---|---|---|
| SBX-F12 | `tests/unit/test_user_tool_build.py` | Done when 7 to 18, 27, 31, 35 and 36, and 8b, 14b and 18b. The scan that holds the step engine dark until SBX-4b2. Its R8 case is in the `must_run` list of `tests/fences.json` |
| SBX-F11 | `tests/unit/test_sandbox_broker_seam.py`, extended | Done when 26 |
| SBX-F4 | `tests/unit/test_sandbox_no_secrets.py` | Done when 21 and 22, the first part. New file, with a `sandbox_docker` half |
| SBX-F5 | `tests/unit/test_sandbox_egress_profiles.py` | Done when 24 and 25, the first part. New file |
| SBX-F1 | `tests/unit/test_sandbox_capability.py` | Done when 19 |
| SBX-F6 | `tests/unit/test_sandbox_door_identity.py` | Done when 1 to 3, and the new store digest |
| SBX-F9 | `tests/unit/test_user_tool_registry.py`, R8 half | Done when 4 to 6 |
| SBX-F8 | `tests/unit/test_tool_gap_detection.py` | Done when 28, 32 and 33, the build half |
| SBX-F7 | `tests/unit/test_user_tool_injection.py` | Done when 29 and 30, the build half |
| SBX-F15 | `tests/unit/test_sandbox_log_lines.py` | Done when 34 |
| — | `tests/unit/test_sandbox_broker_tools.py` (PR 2862) | Done when 20 and 23, the two caps, the lock of (org, thread) and the quota of `<tool-data>` |
| — | `tests/unit/test_tenant_coverage.py` | The entry of `user_tool_runs` |

These fences are on tenancy, a capability and code that runs. So they also
get mutation testing (`engineering_practice.md` §4).

### 12.5 SBX-3 — writes held for a card

**Status (2026-11-27).** SBX-3a is merged dark (task 3802, `8b249bbb7`, PR
2926). The pins of the two digests changed. The Opus diff-reviewer approved
them at 8f89b8ca57. The independent verification passed at 44d12c5cb0.

`SANDBOX_DOOR_ORGS` stays empty. SBX-3b (task 4084) is built dark on the
branch `mt-b8fbec0f-sbx3b-card`, and it is not merged. Its audit
(2026-11-27) added rules to decisions 7 and 8. They cover the answer record,
the open card, the owner check, the results and the door client.

**Board.** SBX-3a is Metorite task 3802. SBX-3b: task 4084. Risk tier HIGH.
The slice changes the identity step of `get_current_user`, opens writes to
code that a model wrote, and runs those writes as the member.

The anchors below were read on 2026-11-27 at `main` `98d393683`. Re-verify
each anchor at dispatch. The Opus spec-auditor gave NO-GO on 2026-11-26, and
asked for decisions B1 to B8. The owner answered B1 and B2. This section
decides B3 to B8.

**The owner answers (2026-11-27, binding).**

| Id | Task, answer | The decision |
|---|---|---|
| B1 | Task 3802, answer `55b542fc` | §5.3 holds. The door holds each HTTP write. After the member approves the card, the gateway runs it as the member, through the route's own handler and checks. The approved rows run one by one, not in one transaction. The card shows a result for each row. §6.4 and `ai_studio.md` §3.7 follow it |
| B2 | Task 3802, answer `55b542fc` | Reuse the held-send card seam of email (`routes/email/automation/held_card.py`). The gateway mints a 32-hex `request_id`, and `request_confirmation(request_id=…)` (`acb_skills/ask_tools.py`) raises the card. The held rows live in Redis through the tenant prefix wrapper, with the TTL `sandbox_approval_timeout_seconds` (default 300). No migration |
| SBX-Q2 residual | Task 3986, answer `fd97a2bd` | Only the door is reachable while a capability is live. The install runs first, and then the door host only, for each smoke round and each run (§5.5, §12.4 decision 3, the SBX-5 row) |
| WS-43g network | Task 4009, answer `b5dbe733` | WS-43g1 merges. WS-43g2 (task 4070) builds one egress network for each run. The `tools` container uses that network (§12.4 decision 3) |

**The split.** Two pull requests. Each has its own proof.

- **SBX-3a (task 3802), the write door.** Decisions 3 to 6. They are the
  manifest rule and the write rows, the write scopes of `mint` and the held
  store. They are also the batch route, the ticket, the stamp and the
  timeout setting. A
  store function decides a card in the tests. Tests only, with no demo.
- **SBX-3b (task 4084), the card.** Decisions 7 and 8: the card of a held
  batch through the held-card seam, the approve, the refusal and the
  timeout. The card text comes from the held wire only.

**Can the gateway raise a card by itself? No.** `request_confirmation`
draws the card through the event emitter of the running chat turn. It then
waits on a future in the orchestrator process (`_pending_user_input`). The
email assistant raises the held-send card from its own tool call, with the
id that the gateway minted. So only a tool call of the turn can raise a card.

- SBX-3b builds the watcher that the tool call runs. Its first caller with
  a write scope is `run_tool` of SBX-5. The smoke step of SBX-4b writes
  nothing.
- So SBX-3b proves the card with tests and a fake emitter. The owner sees a
  write card on the dev stack in the demo of rung 6c, after SBX-5.

**Depends on.** SBX-2 (merged, `209884bac`). SBX-3b depends on SBX-3a. SBX-3
needs no part of SBX-4b. SBX-5 depends on SBX-3.

**Scope.** As the split says, on the dev stack, dark. No flag flips. Only
tests mint a capability.

**Not in SBX-3.**

- No `usage_event`, no credit check and no price. Task 3806 asks the owner
  which credential writes the sandbox usage row. SBX-3 touches neither the
  question nor the meter.
- No broker mint. The one caller of `mint` stays the step engine of SBX-4
  (SBX-F1 scans it). Task 3786 (BH-3 and the escape risk) stays open, and
  SBX-3 changes nothing that it covers.
- No flip. `SANDBOX_DOOR_ORGS` stays empty on every box.
- No migration. The held rows live in tenant Redis. The CHECK of
  `sandbox_capabilities` already refuses a write scope in the smoke phase.
- No DELETE through the door, no grant, no setting of an app and no send to
  a person (decision 3).
- No `run_tool`. SBX-5 runs the watcher of SBX-3b beside the run command.
- No email, calendar or connector write. SBX-2b-1, SBX-2b-2, SBX-2c and
  SBX-2d own the reads first.

#### The decisions

**3. The write rows (B3).** `Route` (`app_manifests/base.py:172`) gets a
second field, `sandbox_write: bool = False`. `Route.sandbox` stays the read
field, and its rule at `base.py:223` does not change.

- `__post_init__` refuses `sandbox_write=True` on these rows:
  - a row of class A or X,
  - a GET or a DELETE,
  - a row with `sends=True`. No row of decision 3 sets it, so this rule
    guards a later row with a door op,
  - a row that also sets `sandbox=True`.
- `SANDBOX_WRITE_ROUTES` (`app_manifests/__init__.py`) maps each
  `(method, path)` with `sandbox_write=True` in `SANDBOX_APPS` to its class.
- `SANDBOX_WRITE_SCOPES` is the write scope of each app of `SANDBOX_APPS`:
  `crm:write` and `projects:write`.
- **The default is off.** A row joins only by an edit to its own line, as
  for reads. A DELETE never joins, because §5.3 puts deletes in class X for
  the door, also where the manifest says class C.
- Class X stays 403 `sandbox_route_excluded`.

**The CRM rows that SBX-3 opens (16).** Each changes one record of the
member's CRM, with the route's own checks.

| Family | Rows | Class |
|---|---|---|
| Create | `POST /crm/leads`, `/crm/deals`, `/crm/contacts`, `/crm/organizations` | B |
| Change | `PATCH /crm/<kind>/{record_id}` for the four kinds | B |
| Log an activity | `POST /crm/<kind>/{record_id}/activities` for the four kinds | B |
| Activities | `PATCH /crm/activities/{activity_id}` | B |
| Modules | `PATCH /crm/modules/{module}/records/{record_id}` | B |
| Deal contacts | `POST /crm/deals/{deal_id}/contacts` | B |
| Convert | `POST /crm/leads/{lead_id}/convert` | C |

**The Projects rows that SBX-3 opens (13).** Each changes a task or a
project update, through the visibility seam of Projects. Each path starts
with `/projects`.

| Rows | Class |
|---|---|
| `POST /tasks`, `PATCH /tasks/{task_id}`, `POST /tasks/{task_id}/move`, `PUT /tasks/{task_id}/assignees` | B |
| `POST /tasks/{task_id}/comments`, `POST /tasks/{task_id}/complete`, `POST /tasks/{task_id}/defer` | B |
| `POST /tasks/{task_id}/links`, `PUT /tasks/{task_id}/recurrence`, `POST /nodes/{project_id}/updates` | B |
| `POST /my/tasks`, `PATCH /tasks/{task_id}/personal` | B |
| `POST /tasks/{task_id}/archive` | C |

**The class B and C rows that stay off, and why.**

| Rows | Why |
|---|---|
| Each DELETE of CRM and Projects | §5.3 puts deletes in class X for the door |
| `POST /projects/tasks/bulk` | Its action can be `delete` (`BULK_ACTIONS`, `routes/projects/bulk.py:103`) |
| Grants, authorities, statuses, types, fields, tags, views, cycles and templates of Projects | The shape and the access of a project. A person changes them in the app |
| `statuses`, `lost-reasons`, `fields`, `field-sections`, `field-layout`, `field-rules`, `catalogue`, `settings`, `views`, `pipelines` and `conversion-mapping` of CRM | The setup of the CRM, for an admin. Statuses, lost reasons, settings and pipelines write `crm_change_log`, and its `via` has no sandbox value |
| `connection/disconnect`, `cutover`, `import/zoho`, `sync`, `reset`, `mapping`, `analysis/rerun` of CRM | Connection and sync acts. A tool needs none of them |
| `questions`, `rules` and `mapping/suggestions` of CRM | The state of the CRM assistant, not record data |
| `agent-runs`, `archive-request`, `asks`, `nudge`, `decisions`, `watch`, `intake`, `notifications/read` and `my/reminders` of Projects | Agent runs, a message to a person, or the member's own inbox. A later slice may open one with a reason |
| `reports` and their recipients and schedule, and `attachments` of Projects | A report can mail a person. An attachment is a file upload |
| `POST /projects/tasks/move/preview`, `POST /projects/plan/preview`, and each GET of class B or C | A preview or a GET. They are not writes of the door |
| `POST /crm/change-history/{change_id}/undo`, `POST /projects/activities/{activity_id}/revert`, `POST /projects/tasks/{task_id}/merge` | An undo, a revert or a merge acts on other rows. A person does it in the app |
| Each other class B or C row, for example `unarchive`, `claim`, `check-result`, `epic-contract`, `POST /projects/tasks/move`, `PATCH /projects/comments/{activity_id}`, `refs` and `my/areas` of Projects | Each one stays off until a later slice opens it with a reason |

**4. The batch (B4).** Each write of the code is a row of
`POST /sandbox/v1/batch`. That is the one path in.

- A direct write is a non-GET on a route of an app. It keeps 403
  `sandbox_read_only`, the code of SBX-2, in every phase. The answer is
  403 `{"detail": "sandbox_read_only"}`, a fixed code (SBX-2 decision 8).
  The door client sends writes only through `POST /sandbox/v1/batch`.
- So step 5 of the door (`deps.py`, `_sandbox_gate`) keeps its rule. It
  admits two more cases: the batch pair, and a row with a live ticket.

**The body.**

```json
{"rows": [
  {"method": "PATCH", "path": "/projects/tasks/7f3c…", "query": {}, "body": {"status": "done"}},
  {"method": "POST", "path": "/crm/leads", "query": {}, "body": {"last_name": "Rao"}}
]}
```

- 1 to 25 rows. Each row has exactly the four keys. Any other key gets 422
  `sandbox_bad_batch`, so the model can put no label on the card.
- `method` is POST, PUT or PATCH. `path` is the path of one route, with no
  query and no empty, `.` or `..` segment. The URL that the in-process
  client builds must keep the same path, so the handler runs the row that
  it checked. Else 422 `sandbox_bad_batch`. `query` is a flat object
  of strings. `body` is a JSON object.
- Each row is at most 64 KiB as JSON, and the body is at most 512 KiB. Past
  a cap, the answer is 422 `sandbox_batch_cap`.
- **No agent assignee.** An assignee `agent:<name>` starts an agent run
  (`routes/projects/agent_dispatch.py`, after `pm.task.assigned` at
  `routes/projects/tasks.py:1303` and `:2863`). So any row whose body names
  an `agent:` assignee gets 422 `sandbox_bad_batch`, and nothing is held.
  Three rows have an assignee field (`assignees`): `POST /projects/tasks`,
  `POST /projects/tasks/{task_id}/move` and
  `PUT /projects/tasks/{task_id}/assignees`. `AGENT_ASSIGNEE_FIELDS` in
  `gateway/sandbox_batch.py` lists them. Fence:
  `test_sandbox_door_writes.py::test_every_assignee_field_of_a_write_row_is_scanned`.
  It walks the body model of each write row on the live router.
- **No Check.** An agent runs the Check of a task (`check_text`) as a shell
  command. So any row whose body holds `check_text` gets 422
  `sandbox_bad_batch`, whatever the value, and nothing is held. Two rows
  have the field: `POST /projects/tasks` and
  `PATCH /projects/tasks/{task_id}`. `REFUSED_FIELDS` in
  `gateway/sandbox_batch.py` lists them. Fence:
  `test_sandbox_door_writes.py::test_every_check_field_of_a_write_row_is_refused`.
- **One open batch for each capability.** The handler writes
  `tenant_redis.key("sandbox_batch_open", <token hash>)` with `SET NX`
  before it holds a card, and deletes it when the batch ends. A second
  batch of the same capability while one is open gets 429
  `sandbox_batch_busy`, and nothing is held.

**The checks, before anything is held.** The batch is all or nothing here.
The first failed row refuses the whole batch, and the answer names its
index.

1. The capability is not in the `smoke` phase. Else 403 `sandbox_read_only`.
2. The capability holds a write scope. Else 403 `sandbox_scope`.
3. The gateway router matches the path of each row to one template, as
   `_matched_template` (`deps.py:1704`) does for a request.
4. Each pair is in `SANDBOX_WRITE_ROUTES`. A class X pair gets 403
   `sandbox_route_excluded`. Any other pair gets 404 `sandbox_route_unknown`.
5. The write scopes hold the write scope of the pair's app. Else 403
   `sandbox_scope`.

**The cards.** The class B rows of one batch share one card, with one row
each. Each class C row gets a card of its own, with the counts first
(`projects_ai_chat.md` §5.2). The cards keep the order of the rows.

**The wait.** The batch call stays open until each card has an answer or
times out (decision 6). One open call is simpler for the code than a poll.
All the cards of one batch share one deadline. The route takes no
`get_db` and no `tenant_session` dependency. Fence:
`test_sandbox_door_writes.py::test_the_wait_holds_no_database_session`.

- **The proxy cuts a held batch at 60 seconds today.** On `main` the egress
  proxy reads with `FORWARD_TIMEOUT_S = 60.0` (`sandbox/egress_proxy.py:110`).
- WS-43g2a (task 4070) owns the fix. The broker passes
  `--door-read-timeout` with `sandbox_approval_timeout_seconds` plus 30, and
  the proxy uses it for the door host only. `maf_coding_engine.md` §7.3, "The
  door wait", holds it. A held batch through the proxy waits for WS-43g2a.
- **One owner for each part.** SBX-3a (task 3802) owns
  `sandbox_approval_timeout_seconds` (decision 6). SBX-3b (task 4084) owns
  the `timeout_s` parameter of `request_confirmation` (done-when 22).
  WS-43g2b (task 4092) uses both, for the network card.

**No database session for the wait.** The batch route takes no
`Depends(get_db)`. It reads `apps.slug` in a short session, and closes that
session before the wait. So a held batch holds no database connection.

**The answer.** 200, with one entry for each row, in the order of the rows:

```json
{"rows": [
  {"i": 0, "status": 200, "body": {"id": "7f3c…", "status": "done"}},
  {"i": 1, "status": 403, "code": "sandbox_write_refused"}
]}
```

| Case of one row | `status` | `code` |
|---|---|---|
| Approved, and the route answered | The route's own status | The route's own body in `body` |
| Not ticked, or the card refused | 403 | `sandbox_write_refused` |
| The card timed out | 403 | `sandbox_approval_timeout` |
| The capability expired or was revoked before the row ran | 401 | `sandbox_not_run` |

- **One by one (B1).** The rows run only after every card of the batch has
  a decision. Then the approved rows run in row order, each in its own
  request, under the one deadline of the batch. A failed row does not stop
  the next one. No row sees another
  row's answer. A row that needs the id of a new record goes in a later
  batch.
- The answer of the batch obeys the 4 MB cap of SBX-2. The batch call and
  each row that runs count against the call cap of 600.

**How a row runs as the member (B1).** The batch handler holds the
capability header of its own request. For each approved row, it sends one
request to the gateway app in the same process
(`httpx.ASGITransport(app=request.app)`).

- That request carries the same `X-Sandbox-Capability` and one new header,
  `X-Sandbox-Ticket: <32 hex>`. The sibling of branch 0 runs every step
  again. So the flag, the live row, the member's access, the route's own
  checks and FORCE RLS all apply.
- **The ticket.** The batch handler mints it after the approval, one for
  each approved row. It lives in tenant Redis, under the namespace
  `sandbox_ticket`, for 30 seconds. It holds the token hash, the method, the
  path, the query, the SHA-256 of the body, the stamp and the held id.
- **The body hash.** The sibling reads the body through `_signed_body`
  (`deps.py:936`), the one body reader. It reads no body in a second way.
- **The sibling takes the ticket once** (`GETDEL`), after step 4, in the
  scope of the row's organization. It compares each value with the request.
  A miss, a second use, another capability or another wire gets 403
  `sandbox_ticket`, and no tenant stays bound.
- With a ticket, step 5 admits the non-GET. Step 6 checks the pair in
  `SANDBOX_WRITE_ROUTES`. Step 7 checks the write scope.
- **The batch pair skips steps 6 to 8 of `_sandbox_gate`.** It is not a
  route of an app, so the batch handler makes the checks of its rows. Step
  9 (the call cap) still counts it.
- The one-credential rule of §12.2 decision 3 allows exactly one
  `X-Sandbox-Ticket` beside the capability. Each other `X-Sandbox-` header
  still gets 401.
- Each row runs in its own task, with a copy of the context. So the inner
  request cannot clear the tenant of the batch request.
- The code never sees a ticket. The answer of the batch holds none.
- `_is_sandbox_request`, `_sandbox_user` and `_sandbox_gate` change, and
  all three are in the digest. So the one digest pin of
  `test_tenant_request_binding.py` changes. The commit names the Opus
  diff-reviewer review and the independent verification
  (`external_agent_access.md` §10.1).
- `test_tenant_request_binding.py` adds `x-sandbox-ticket` to
  `_SANDBOX_HEADERS`. It allows the body read through `_signed_body` for
  the sandbox functions only.

**The held store (B2).** One module,
`apps/services/gateway/gateway/sandbox_batch.py`, copies the record calls of
`held_card.py` (`write_record` at `:623`, `take_record` at `:650`).

- One record for each card, under the namespace `sandbox_held`. The key is
  `tenant_redis.key("sandbox_held", card_id)`, inside `organization_scope`
  of the capability row's organization. The card id is `uuid4().hex`, 32
  hex digits, so `request_confirmation` takes it as `request_id`.
- The record holds the member, the run, the thread, the token hash, the
  held id of the batch, the class, the stamp and the rows. Each row holds
  its index, the method, the path, the template, the query and the body.
  It never holds the raw token.
- A list under `tenant_redis.key("sandbox_held_run", run_id)` in the same
  scope names the open cards of a run, for the watcher of SBX-3b.
- **The decision key.** `tenant_redis.key("sandbox_held_decision",
  card_id)`, written once with `SET NX`. Its value is `approved` with the ticked ids, `refused` or
  `expired`. The first writer wins. So an answer after the timeout runs
  nothing, and a timeout after an answer changes nothing.
- The batch handler reads the decision key every 0.5 seconds. At the
  timeout it writes `expired` with `SET NX`, and reads the key once more.
- SBX-3a adds the store function `decide(card_id, ticked)`. The act of
  SBX-3b calls it, and the SBX-3a tests call it.
- The TTL of each key is the wait of decision 6 plus 60 seconds.
- A Redis fault answers 503, as `write_record` does. Nothing is held, and
  nothing runs.

**5. The stamp (B5).** The form is `sandbox:<slug>:v<n>`. It matches
`ACTOR_VIA_PATTERN` (`agent_oauth.py:1049`). This replaces the
recommendation of §12.2 decision 12.

- **Where it comes from.** The batch handler runs with the member's tenant
  bound. It reads `apps.slug` for `UserContext.sandbox.app_id` under RLS,
  and builds the stamp with the version. It keeps the stamp in the held
  record and in each ticket.
- When the stamp does not match the pattern, for a long slug, the handler
  uses `sandbox:app-<first 8 hex of the app id>:v<n>`.
- `SandboxScope` (`acb_auth/roles.py:81`) gains `write_scopes` and `stamp:
  str = ""`. The sibling sets `stamp` only from a live ticket. A header
  never sets it.
- **Projects.** `capture_actor_via` (`routes/projects/core.py:88`) reads only
  the header today. It gains the cached `get_current_user` dependency. When
  `user.sandbox` is set, it binds `user.sandbox.stamp`, and it ignores the
  header. Each other request keeps the header rule. `record_activity` then
  copies the stamp into `meta.via`, with no change.
- **CRM.** `change_log.via_of` (`routes/crm/change_log.py:224`) returns
  `chat` only for a `chat:` stamp with the internal bearer. The CHECK of
  `crm_change_log.via` (`341_crm_change_log.sql:106`) allows no sandbox
  value. None of the 16 CRM rows of decision 3 writes `crm_change_log`. So a
  CRM row records the member as its actor, and no stamp. SBX-3 does not
  change `via_of`.
- **The provenance of a CRM write** is the log line `sandbox.door.write` and
  the audit line of the act. A CRM row that writes `crm_change_log` joins
  the door only with a later migration that adds a sandbox `via`.

**6. The mint, the smoke rule and the timeout (B6).**

- `mint` (`acb_auth/sandbox_capabilities.py:220`) takes write scopes in the
  `run` phase only. `mint` raises `ValueError` for each of these:
  - a write scope outside `SANDBOX_WRITE_SCOPES`,
  - a write scope in the `build` or `smoke` phase,
  - a write scope with no `app_id` or no `version`.
- This narrows §12.2 decision 6, which named build and run. §12.4 decision 4
  mints no capability in the build phase, so only the run step of SBX-5
  writes.
- **The smoke rule.** A smoke capability holds no write scope (the CHECK of
  migration 503 and `mint`). A direct write answers 403 `sandbox_read_only`
  in every phase. The batch route answers 403 `sandbox_read_only` to a
  smoke capability. No new code name: SBX-3 does not add
  `smoke_is_read_only`.
- **The setting.** `sandbox_approval_timeout_seconds: int = 300` in
  `settings.py`. The flag `sandbox_door_orgs` lives in `flag_registry.py`.
- **The wait and the step budget.** The wait of a batch is the setting, or
  the time left on the capability less 30 seconds, whichever is less. So the
  batch always answers before the step ends. The wait counts against the
  step's time budget (§5.6). The step engine does not stop its clock.
- **No time left.** When the wait is 0 seconds or less, each row answers 403
  `sandbox_approval_timeout` at once. Nothing is held.
- One command of the run step has 300 seconds (§5.6), the same as the
  default wait. This is an open decision of SBX-5 (its §12 row).

**7. The card (SBX-3b).** Three internal routes in `gateway/sandbox_batch.py`.
Each takes `Depends(require_internal_auth)` (`acb_auth/deps.py:1610`) and
`Depends(get_current_user)`, as the skills call the gateway.
`get_current_user` alone refuses no caller, so the internal bearer check is
the gate.

The door never reaches the three routes, because they are not in
`SANDBOX_ROUTES`. A browser session gets 401 or 404. A sandbox capability
gets 403 `sandbox_read_only` from step 5 of `_sandbox_gate`, before the
route runs (done-when 26).

- **The gate of a route.** Each route answers 404 when the org of the session
  is not in `door_orgs()` (`sandbox_capabilities.py:505`). This is the one
  reader of `SANDBOX_DOOR_ORGS`.
- **An open card.** A card is open when all four are true:
  - its held record exists,
  - it has no decision key,
  - `owner` of the record is the member of the session,
  - `run` of the record is the run id of the call.

  The held
  records of a batch stay until every card of the batch has a decision
  (`_drop` in `_hold_and_run`). So a card that has a decision is not open,
  even while its record stays.
- `POST /sandbox/held/card` takes a run id. It returns the next open card
  of that run of the member, in the order of the run list. The answer holds
  the card id, `title`, `detail`, `context`, `rows` and `seconds_left`. It reads only the
  held record and the decision key. It writes nothing.
- `POST /sandbox/held/act` takes the card id, the answer and the card
  thread. It copies `held_card_act` (`held_card.py:1873`):
  1. It reads the held record with `GET`, not `GETDEL`, because `decide`
     needs the record. A missing record runs nothing (409). When `owner` is
     not the member of the session, or `thread` is not the card thread of
     the call, it runs nothing (409). `decide` alone checks only the TTL.
  2. It takes the answer once with `reply_card.take_reply_answer`. A miss, a
     second answer, another member or another thread runs nothing (409).
  3. It checks the ticked ids against the RECORDED ids with
     `ask_tools.ticked_rows`. A forged id runs nothing (409).
  4. It calls `decide(card_id, ticked)`.
- A refusal needs no answer record. `POST /sandbox/held/act` with `refused`
  makes the check of step 1, then calls `decide(card_id, None)`. A refusal
  can only stop a write.
- **The answer record (A).** `reply_card.record_reply_answer` records a
  send answer (`APPROVE {"rows": […]}`) today only while
  `EMAIL_HELD_CARD_SEND` is on (`_recordable`, `reply_card.py:841`).
  SBX-3b adds a second case: it also records a send answer when the org of
  the call is in `door_orgs()`. `_recordable` takes the org for this.
  `EMAIL_HELD_CARD_SEND` keeps its own meaning, and the email act route
  keeps its own flag check. With `SANDBOX_DOOR_ORGS` empty, nothing
  changes (done-when 27).
- **The card text comes from the wire.** The gateway builds the title, the
  detail and each row label from the held method, template, target id and
  body keys. One pure function in `sandbox_batch.py` does this. A body value shows
  as a fenced value («…», `fenced=True`). The batch has no free-text field,
  so no model text frames the card.
- **Code text is fenced too.** Sandbox code chooses the body keys and the
  target id in the path (up to 511 characters of `[A-Za-z0-9._~:@/-]`). So
  a body key and the target id each show fenced, as a body value does.
  Only the method, the template and the fixed words of the gateway show
  unfenced.
- `context` is 4,000 characters or fewer, with the warning line first, as
  `projects_ai_chat.md` §5.3 says. A class C card starts with the counts,
  for example "1 lead converts" for `POST /crm/leads/{lead_id}/convert`.
- **Each line stays under its own row (review P1).** The gateway does not
  use `card_body`, because `card_body` moves the long text of every row to
  the end. After the header of each row come the lines of that row only.
  Each query line and each field line starts with `row N:`. Nothing is cut.
  A context over 4,000 characters raises `CardWontFit`, so no card shows and
  the batch expires with nothing run. Fence:
  `test_sandbox_held_card.py::test_each_field_line_stays_under_its_own_row`.

**8. The watcher (SBX-3b).** A new module,
`packages/acb_skills/acb_skills/sandbox_held.py`, with
`watch_held(run_id, thread_id)`. A tool call of the turn runs it beside the
command. The org and the member come from the run binding (R5).

- **The poll.** It asks `POST /sandbox/held/card` for the next open card
  every 1 second.
- **The stop.** It stops when the run command ends. It then finishes the
  card that it shows, and asks for no new card.
- It calls `request_confirmation(title, detail, context, rows=…,
  request_id=card_id, with_answer=True, non_interactive_default="deny",
  fenced=True, responder=<the run's member>, timeout_s=<seconds_left>)`.
  `responder` follows WS-63 PZ-32, as the other callers of a card do.
- `POST /sandbox/held/card` returns `seconds_left`, the time to the
  deadline of the batch. The watcher passes that value as `timeout_s`, not
  the full wait.
- A `RowsAnswer` goes to `POST /sandbox/held/act` unchanged. A refusal or
  `None` goes as `refused`.
- **A failed act (review P2).** When the act answers 409 or 503, the
  watcher does not show that card again, and it waits one poll step. The
  card then expires with nothing run. Fence:
  `test_sandbox_held_card.py::test_a_failed_act_shows_the_card_once`.
- **Open for SBX-5 (review P3, fails closed).** `POST /sandbox/held/card`
  gives the first open card. So after a failed act on card 1, card 2 of the
  same batch does not show, and both cards expire. SBX-5, which adds the
  caller of `watch_held`, decides whether the route skips a failed card.
  SBX-5 also passes the thread of the capability to `watch_held`.
- **No chat, no write.** With no channel, `request_confirmation` gives
  `None` (`"deny"`). The watcher sends `refused`, and each row answers 403
  `sandbox_write_refused`.
- **The timeout.** `request_confirmation` already waits 3,600 seconds
  (`wait_user_future(_fut, 3600)`, `ask_tools.py:3253`). Its `TIMEOUT`
  branch records the outcome `CARD_TIMED_OUT` ("timed out",
  `ask_tools.py:1534`).
  - SBX-3b extends that seam with an optional `timeout_s` parameter. The
    default stays 3,600. SBX-3b does not use `asyncio.wait_for`.
  - The watcher passes the wait of decision 6. On "timed out" it sends
    `refused`. A late Approve then finds the decision key set, and runs
    nothing.
- **A result for each row (B1).** The batch handler writes the answer of
  each row under `tenant_redis.key("sandbox_held_result", card_id)`.
  - This changes `_hold_and_run` of SBX-3a. It writes the results after the
    rows run, with the same `owner` and `run` as the held record. The TTL is
    the deadline of the batch plus 90 seconds, so the watcher can read it
    for 30 seconds after the deadline.
  - `POST /sandbox/held/results` spends each result once with `GETDEL`. It
    returns a result only when its `owner` is the member of the session and
    its `run` is the run id of the call. It writes back nothing else.
  - **The act does not wait.** It returns right after `decide`. The rows run
    only after every card of the batch has a decision, and the watcher shows
    one card at a time. So an act that waited would block the next card.
  - A third route, `POST /sandbox/held/results`, takes a run id. It returns
    the results of each card of that run that has them, and spends each
    result once.
  - The watcher reads it on each poll. After the run command ends, it keeps
    polling for results until the deadline of the batch plus 30 seconds.
  - For each card with results, the watcher sends one new event, `confirmation_row_results`, keyed by
    the card's `request_id`. It carries the status of each row, and no body.
  - A new `publish_card_rows` in `ask_tools.py` sends it. It copies
    `publish_card_undo` (`ask_tools.py:791`) and `confirmation_not_done`
    (`ask_tools.py:1639`).
  - The client hides the event from the chat stream by name. It joins
    `HITL_CONTROL_EVENTS` (`src/hooks/useAgentChat.ts:102`) and
    `PANEL_HIDDEN_EVENTS` (`src/components/GenerativeUIPanel.tsx:98`).
  - The client shows the results through the one receipt seam:
    `ConfirmationReceipts.tsx` and `receiptText` in
    `src/lib/confirmationQueue.ts` (UXD-3). `ConfirmationCard.tsx` gets no
    new line. `AgentChat.tsx` reads the event, as it reads
    `confirmation_not_done`.
- `metorite_door` (`apps/services/orchestrator/sandbox/metorite_door.py`)
  gains `batch(rows)`. It posts to the door name only (SBX-F22), to the one
  path `/sandbox/v1/batch`.
  - Its timeout is `sandbox_approval_timeout_seconds` plus 60 seconds. A
    batch waits up to 300 seconds by default, and `Door(timeout_s=30.0)`
    (`metorite_door.py:210`) is too short for it.
  - The image cannot read the settings. So the timeout is the constant 360
    seconds, and a test pins it to the default of the setting plus 60. A box
    that changes the setting must change this constant too.
  - The module rule "It reads only" becomes "It reads, plus the one batch
    POST". The GET-only fence
    (`test_sandbox_door_client.py::test_the_client_has_one_host_and_sends_get_only`)
    changes to allow GET and that one POST, and nothing else.

**9. The log lines.** Through `acb_common.get_logger`.

- `sandbox.door.write`: org, run, phase, the held id and the count of rows
  by class. It also holds the event (`held`, `approved`, `refused` or
  `expired`) and the count of rows that ran, by status. It holds no body, no
  path value, no token and no hash.
- The act writes one audit line of counts, as `_audit` of `held_card.py`
  does.

#### Files (re-verify at dispatch)

SBX-3a:

- Changed: `packages/acb_common/acb_common/app_manifests/base.py`.
  `Route.sandbox_write` and its rule in `__post_init__`.
- Changed: `app_manifests/crm.py` and `app_manifests/projects.py`.
  `sandbox_write=True` on the 29 rows of decision 3.
- Changed: `app_manifests/__init__.py`. `SANDBOX_WRITE_ROUTES`,
  `SANDBOX_WRITE_SCOPES` and the batch pair.
- Changed: `packages/acb_auth/acb_auth/sandbox_capabilities.py`. The write
  scope rules of `mint`, and the codes of decision 4.
- Changed: `packages/acb_auth/acb_auth/roles.py`. `SandboxScope.write_scopes`
  and `SandboxScope.stamp`.
- Changed: `packages/acb_auth/acb_auth/deps.py`. The batch pair and the
  ticket in `_sandbox_user` and `_sandbox_gate`. The ticket body hash reads
  the body through `_signed_body`.
- New: `apps/services/gateway/gateway/sandbox_batch.py`. The batch route,
  the held store, `decide` and the run of each row. Changed:
  `gateway/main.py`, which installs its router.
- Changed: `apps/services/gateway/gateway/routes/projects/core.py`.
  `capture_actor_via`.
- Changed: `packages/acb_common/acb_common/settings.py`.
  `sandbox_approval_timeout_seconds`.
- Changed tests: `tests/unit/test_tenant_request_binding.py` (the digest,
  `x-sandbox-ticket` in `_SANDBOX_HEADERS`, and the body read of the sandbox
  functions),
  `tests/unit/test_sandbox_routes_coverage.py`,
  `tests/unit/test_sandbox_capability.py`,
  `tests/unit/test_sandbox_door_identity.py`,
  `tests/unit/test_sandbox_door_log_lines.py` and
  `tests/unit/test_projects_actor_via.py`. New:
  `tests/unit/test_sandbox_door_writes.py`.

SBX-3b:

- Changed: `apps/services/gateway/gateway/sandbox_batch.py`. The two routes
  of decision 7, the card text function, and `POST /sandbox/held/results` of
  decision 8. `_hold_and_run` writes the results (decision 8).
- Changed: `packages/acb_skills/acb_skills/reply_card.py`. `_recordable`
  takes the org, for the second case of decision 7.
- New: `packages/acb_skills/acb_skills/sandbox_held.py`. `watch_held`.
- Changed: `apps/services/orchestrator/sandbox/metorite_door.py`. `batch`.
- Changed: `packages/acb_skills/acb_skills/ask_tools.py`. The `timeout_s`
  parameter of `request_confirmation`, and `publish_card_rows` with the
  event `confirmation_row_results`.
- Changed: `workbench/control_plane/src/lib/confirmationQueue.ts`
  (`receiptText`) and `src/components/AgentChat.tsx`. The result of each row
  on the receipt. `src/components/ConfirmationReceipts.tsx` does not change,
  because it already draws `receiptText`.
- Changed: `workbench/control_plane/src/hooks/useAgentChat.ts`
  (`HITL_CONTROL_EVENTS`) and `src/components/GenerativeUIPanel.tsx`
  (`PANEL_HIDDEN_EVENTS`). Each hides `confirmation_row_results`.
- New: `tests/unit/test_sandbox_held_card.py`. Changed:
  `tests/unit/test_held_send_card_record.py`,
  `tests/unit/test_sandbox_door_client.py`,
  `tests/unit/test_confirmation_rows.py` and
  `workbench/control_plane/src/lib/confirmationReceipts.test.ts`.

#### Done when

Each item names its test. The builder sees each test fail first.

SBX-3a:

1. `Route(sandbox_write=True)` raises `ValueError` on class A or X, on a GET
   or a DELETE, with `sends=True`, or with `sandbox=True`.
   `test_sandbox_routes_coverage.py::test_a_write_row_is_class_b_or_c_and_no_delete`.
2. `SANDBOX_WRITE_ROUTES` holds exactly the 29 rows of decision 3, 16 of
   CRM and 13 of Projects. `POST /projects/tasks/bulk` is not one of them.
   The live router serves each one, and its class is the class of the
   manifest.
   `test_sandbox_routes_coverage.py::test_the_write_rows_are_the_29_of_sbx3`.
3. A direct POST to `/projects/tasks` with a live run capability that holds
   `projects:write` gets 403 `sandbox_read_only`. A spy shows that the route
   did not run. (SBX-F3: no write runs with no card.)
   `test_sandbox_door_writes.py::test_a_direct_write_never_runs`.
4. `mint` raises `ValueError` for four write scopes. They are one in the
   smoke phase, one in the build phase, `knowledge:write`, and one with no
   `app_id` or `version`.
   `test_sandbox_capability.py::test_mint_refuses_a_bad_write_scope`.
5. The batch route refuses each case below before it holds anything. The
   held store stays empty.
   - A smoke capability: 403 `sandbox_read_only`.
   - No write scope: 403 `sandbox_scope`.
   - A row off the list: 404 `sandbox_route_unknown`, with its index.
   - A class X row: 403 `sandbox_route_excluded`.
   - 26 rows, or a row of 65 KiB: 422 `sandbox_batch_cap`.
   - A DELETE row, or a fifth key in a row: 422 `sandbox_bad_batch`.
   - Any row whose body names an `agent:` assignee (create, move or set
     assignees): 422 `sandbox_bad_batch`, and no agent run starts.
   `test_sandbox_door_writes.py::test_the_batch_refuses_before_it_holds`.
6. A batch of two class B rows and one class C row writes two held records.
   Each card id is 32 hex digits.
   `test_sandbox_door_writes.py::test_class_b_shares_a_card_and_class_c_gets_its_own`.
7. With no decision, each row answers 403 `sandbox_approval_timeout` after
   the wait, and no route runs. A `decide` after the timeout runs nothing.
   (SBX-F3: a timed-out card.)
   `test_sandbox_door_writes.py::test_a_held_batch_times_out_and_lands_nothing`.
8. `decide(card_id, None)` makes each row answer 403
   `sandbox_write_refused`, and no route runs. (SBX-F3: a refused card.)
   `test_sandbox_door_writes.py::test_a_refused_card_runs_nothing`.
9. With two of three rows ticked, the two rows run in card order, and the
   third answers 403 `sandbox_write_refused`. A row whose route answers 404
   does not stop the next row.
   `test_sandbox_door_writes.py::test_the_ticked_rows_run_one_by_one`.
10. The held record and the ticket live under the prefix of the row's org.
    In the scope of org B, a read finds neither.
    `test_sandbox_door_writes.py::test_the_held_rows_are_tenant_scoped`.
11. A ticket admits one write once. A second use, a ticket of another
    capability, another body, or a ticket with no capability gets 403
    `sandbox_ticket` or 401, and no tenant stays bound. A second
    `X-Sandbox-Ticket` gets 401.
    `test_sandbox_door_identity.py::test_a_ticket_admits_one_write_once`.
12. R8, on a real database as the NOBYPASSRLS role: a capability of member
    M of org A holds `projects:write` and `crm:write`. The CRM of org A is
    native, so no Zoho call runs. A batch that `decide` approves changes a
    task and a lead. The task row and the lead row change, with M
    as the actor. The task activity holds `meta.via =
    sandbox:<slug>:v1`. Org B has no new row. A refused, a timed-out and an
    unticked row each change nothing.
    `test_sandbox_door_writes.py::test_r8_an_approved_write_lands_as_the_member`.
13. `capture_actor_via` binds `user.sandbox.stamp` for a request with a
    sandbox scope, and the header rule for each other request.
    `test_projects_actor_via.py::test_a_sandbox_write_stamps_from_the_scope`.
14. The stamp matches `ACTOR_VIA_PATTERN`. A slug that makes it too long
    gives the `app-<8 hex>` form.
    `test_sandbox_door_writes.py::test_the_stamp_form`.
15. `sandbox_approval_timeout_seconds` is 300 by default. A capability with
    100 seconds left waits 70 seconds. A capability with 20 seconds left
    holds nothing, and each row answers 403 `sandbox_approval_timeout` at
    once.
    `test_sandbox_door_writes.py::test_the_wait_ends_before_the_step`.
16. The line `sandbox.door.write` holds no body, no path value, no token and
    no hash. `test_sandbox_door_log_lines.py::test_the_write_line_holds_no_body`.
17. The branch-0 digest changes in a commit that names the review:
    `test_tenant_request_binding.py::test_branch_zero_digest_is_pinned`.

SBX-3b:

18. The card text holds only what the held record holds. A body whose value
    is an instruction shows it as a fenced value. A body key and a target id
    that hold an instruction each show fenced too. (SBX-F3: the card text
    does not come from the model.)
    `test_sandbox_held_card.py::test_the_card_text_comes_from_the_wire`.
19. A class C card starts with its counts.
    `test_sandbox_held_card.py::test_a_class_c_card_leads_with_the_counts`.
20. With no channel, the watcher sends `refused`, and nothing lands.
    (SBX-F3: a run with no chat gets no write.)
    `test_sandbox_held_card.py::test_a_run_with_no_chat_writes_nothing`.
21. The act takes the answer once. A forged row id, a second act, another
    member or another thread runs nothing (409). An act on a card whose
    held record names another `owner` or another `thread` runs nothing
    (409), for an approval and for a refusal.
    `test_sandbox_held_card.py::test_the_act_takes_the_answer_once`.
22. With `timeout_s` set, `request_confirmation` gives the outcome "timed
    out" (`CARD_TIMED_OUT`) at that time, and the watcher sends `refused`.
    A late Approve after that runs nothing. The default wait stays 3,600
    seconds. `test_sandbox_held_card.py::test_a_late_answer_runs_nothing`
    and `test_confirmation_rows.py::test_timeout_s_gives_timed_out`.
23. R8, end to end with a fake emitter: the watcher raises the card, the
    member ticks one of two rows, and only that row lands as member M of org
    A, with `meta.via` set. Org B has no new row.
    `test_sandbox_held_card.py::test_r8_the_card_runs_only_the_ticked_row`.
23b. A batch with one class B card and one class C card shows both cards.
    The member approves both, and both rows land. Each card gets its
    results. The act of the first card returns before the second card
    shows. After its decision, the first card is not open, so
    `POST /sandbox/held/card` returns the second card and never the first.
    `test_sandbox_held_card.py::test_two_cards_of_one_batch_both_show_and_land`.
24. The receipt shows a result for each row, through `receiptText`.
    `src/lib/confirmationReceipts.test.ts` (vitest), and
    `test_sandbox_held_card.py::test_the_card_gets_a_result_for_each_row`.
    The event `confirmation_row_results` carries no body:
    `test_confirmation_rows.py::test_row_results_carry_no_body`.
25. `metorite_door.batch` posts to the door name only, to the one path
    `/sandbox/v1/batch`, with a timeout of the setting plus 60 seconds. The
    client sends GET and that one POST, and nothing else.
    `test_sandbox_door_client.py::test_batch_posts_to_the_door_only` and the
    changed
    `test_sandbox_door_client.py::test_the_client_has_one_host_and_sends_get_only`.
26. Each of the three held routes refuses a browser session (401 or 404)
    and a sandbox capability (403 `sandbox_read_only`). Each answers 404 for an org that is not in
    `SANDBOX_DOOR_ORGS`. A result of another member or another run is not
    returned, and a result is returned once.
    `test_sandbox_held_card.py::test_the_held_routes_are_internal_only` and
    `test_sandbox_held_card.py::test_results_go_to_the_owner_once`.
27. A send answer is recorded for an org in `SANDBOX_DOOR_ORGS` while
    `EMAIL_HELD_CARD_SEND` is off. It is not recorded for another org. With
    `SANDBOX_DOOR_ORGS` empty, the record rule is as before.
    `test_held_send_card_record.py::test_a_sandbox_org_records_a_send_answer`.

The owner preview of a write card is part of the demo of rung 6c, after
SBX-5. It is not a test.

#### Verification commands

SBX-3a:

```bash
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest tests/unit/test_sandbox_door_writes.py tests/unit/test_sandbox_capability.py tests/unit/test_sandbox_routes_coverage.py tests/unit/test_sandbox_door_identity.py tests/unit/test_sandbox_door_log_lines.py tests/unit/test_projects_actor_via.py tests/unit/test_tenant_request_binding.py tests/unit/test_crm_ui_actions.py tests/unit/test_projects_door_coverage.py -q -rs
uv run ruff check packages/acb_auth packages/acb_common/acb_common/app_manifests apps/services/gateway/gateway/sandbox_batch.py apps/services/gateway/gateway/routes/projects/core.py
uv run mypy packages/acb_auth/acb_auth/sandbox_capabilities.py packages/acb_auth/acb_auth/deps.py apps/services/gateway/gateway/sandbox_batch.py
bash scripts/premerge.sh
```

SBX-3b:

```bash
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest tests/unit/test_sandbox_held_card.py tests/unit/test_sandbox_door_writes.py tests/unit/test_sandbox_door_client.py tests/unit/test_confirmation_rows.py tests/unit/test_held_send_card_record.py -q -rs
cd workbench/control_plane && timeout 600 npx vitest run src/lib/confirmationReceipts.test.ts && cd ../..
uv run ruff check packages/acb_skills/acb_skills/sandbox_held.py packages/acb_skills/acb_skills/ask_tools.py apps/services/gateway/gateway/sandbox_batch.py apps/services/orchestrator/sandbox/metorite_door.py
uv run mypy packages/acb_skills/acb_skills/sandbox_held.py apps/services/gateway/gateway/sandbox_batch.py
bash scripts/premerge.sh
```

A run with any skipped test fails the slice. R8 needs the database.

#### Fences

| # | Test file | What it holds in SBX-3 |
|---|---|---|
| SBX-F3 | `tests/unit/test_sandbox_door_writes.py` (new) and `tests/unit/test_sandbox_held_card.py` (new, SBX-3b) | Done when 3, 5 to 10, 12, 14, 15, 18 to 23, 23b and 26 |
| — | `tests/unit/test_held_send_card_record.py` | Done when 27 |
| — | `tests/unit/test_confirmation_rows.py` and `src/lib/confirmationReceipts.test.ts` | Done when 22 and 24 |
| SBX-F2 | `tests/unit/test_sandbox_routes_coverage.py` | Done when 1 and 2 |
| SBX-F1 | `tests/unit/test_sandbox_capability.py` | Done when 4 |
| SBX-F6 | `tests/unit/test_sandbox_door_identity.py` | Done when 11 |
| SBX-F29 | `tests/unit/test_sandbox_door_log_lines.py` | Done when 16 |
| SBX-F22 | `tests/unit/test_sandbox_door_client.py` | Done when 25 |
| — | `tests/unit/test_projects_actor_via.py` | Done when 13 |
| — | `tests/unit/test_tenant_request_binding.py` | Done when 17 |

These fences are on auth, tenancy and outward writes. So they also get
mutation testing (`engineering_practice.md` §4).

---

### 12.6 SBX-5 — run a tool, keep it, and use it again

**Status (2026-11-30).** Each slice of SBX-5 is dark. No flag, route or
box act turns one on.

| Slice | Task | State | Done-when |
|---|---|---|---|
| SBX-5a | 3804 | Merged (PR 2982, `541b395f37`, migration 534) | 1 to 6 pass |
| SBX-5b1 | 4231 | Merged (`627c03afb5`, migration 536) | 18 (the mark), 19, 21, 22 pass |
| SBX-5b2 | 4293 | Merged (`03945b1727`) | 16, 17 pass |
| SBX-5b3 | 4294 | Merged (`9622a1a2a0`) | 7 to 11, 18, 20, 23, 31 to 33 pass |
| SBX-5b4 | 4295 | Merged (PR 3154, `aae416ce68`) | 12 to 15, 24, 34, 35 pass. 25 is open |
| SBX-5c1 | 4232 | Merged dark (PR 3184, `6077e312b`) | 28 to 30 and 36 to 39 |
| SBX-5c2a | 4567 | Merged dark (PR 4140, `3b27ebcc79`, 2026-12-09). B3 part (a), option a1 | 43 to 45, 46, 46b |
| SBX-5c2b | 4567 | Merged dark (PR 4175, `851161116d`, 2026-12-10). B3 part (b), option b1 (owner answer 67ded74d) | 26, 27, 40 to 42, 47 to 49 |

The pre-work of SBX-5b (task 4231) wrote the done-when 7 to 30. It closed
the gaps G1, G4, G6, G7 and G8 (decisions 10 to 15).

SBX-5b1 adds migration 536, the mark and its reader, the refused publish
and the fence of decision 13. The Opus diff-reviewer approved the re-pin of
the store digest at a8c1a070f6, and the independent verifier recomputed it
(§12.4 decision 9).

SBX-5b2 adds `user_tool_pkgcheck.py`, the host package check of decision
19. SBX-5b3 adds the call from persist.

SBX-5b3 adds the first run as its own step, the checked copy and `inputs`.
It adds the 5xx count of the door (`acb_auth/sandbox_door_faults.py`),
`packages_store.persist_tool` and the move to `built`. The catalog loader
moved to `gateway/studio/catalog.py`. The docker half of 7, 8 and 32 runs
in the `sandbox-docker` job. Done-when 23 tests `stored_files`, the hash
check that `run_tool` calls. `sandbox_capabilities.py` and its digest do
not change.

SBX-5b4 adds `run_tool`, `start_run`,
`packages_store.live_tool_files`, the reuse sentence `SAY_RUN` and the
count of the two tools in the base. It adds no flag, no route and no
migration. `sandbox_capabilities.py` and its digest do not change.

- `run_tool` has the gate of `build_tool` and no card. The member
  approved the scopes on the build card, and `tool.json` holds them.
- A run persists nothing. So it reads no mark, no 5xx count and no
  package check. Those gate a persist only (decisions 8, 10, 19 and 20).
- The run step and the end of `start_run` each revoke the `run` phase.
- The reuse sentence names `run_tool` only when `run_tool` is in the
  request. The package must be of the member, not paused, not archived,
  and its live version must have files. The path reads the package after the gap row, in
  its own session. A fault of that read gives `SAY_REUSE`.
- The `input_schema` of a stored tool appears in one place only: the answer
  of `run_tool` when it refuses inputs on the schema. That answer fences
  it as data and cuts it to 2000 characters. The reuse sentence and the
  decide context never hold it, because it is text of the package
  (§12.1 decision 8).
- The `run` row of a stored run sets `app_id` and `version` (§7.3).
- With the gate open, the two tools count in the base before the first
  choice. When the always-on base leaves no two places, neither goes in,
  because the cap of 110 wins.

Done-when 12 to 15, 24, 34 and 35 pass. The docker half of 12 and 14
passed on the home box (2026-11-30), and it runs in the `sandbox-docker`
job. The R8 half of 24 is
`test_app_versions_files_r8.py::test_the_run_reads_only_the_live_files_of_the_member`.
Done-when 25, the demo on the dev stack, is open. Task 4230 blocks it,
because the dev stack has no model key. Its captures go on task 4231, the
task that done-when 25 names.

SBX-5c1 is the run half of a tool that writes (decision 9). It adds no flag,
no route and no migration. `sandbox_capabilities.py`, its digest and
`deps.py` do not change.

- `_stored_tool` takes a write scope only from the hash-checked stored
  `tool.json`, and only a scope of `SANDBOX_WRITE_SCOPES`. Any other write
  scope refuses the run with no mint. The build path refuses each write
  scope that its card did not show (SBX-5c2b).
- A stored run mints the write scopes of that copy, with the `app_id` and
  the `version` of `start_run`. The first run of a build mints no write
  scope.
- A stored run with a write scope runs `watch_held` beside `broker.exec`.
  The run id and the thread come from the run binding. The run step stops
  and awaits the watcher on each path.
- After the first act that the gateway does not take, the watcher asks for
  no further card of the run (done-when 30).

The audit of 2026-11-30 (Opus) gave NO-GO for SBX-5c as written. It gave
GO-NARROWED for the run half, after the edits B1, B2 and B4 of this
section. The build half is SBX-5c2 (task 4567). **B3 on SBX-5c2** is a
design decision of the build half. The slice audit of 2026-12-09 decided
part (a) as option a1 (SBX-5c2a). The owner decided part (b) as option b1
on 2026-12-09 (answer 67ded74d, SBX-5c2b).

The audit of 2026-11-28 (Opus) gave NO-GO for SBX-5 as one slice. It found nine gaps (D1 to D9). This section
closes them and splits SBX-5 into three pull requests.

**Board.** SBX-5a is Metorite task 3804. SBX-5b is task 4231. SBX-5c1 is
task 4232, and SBX-5c2 is task 4567. Risk tier HIGH: a migration, a capability with write scopes, and
a stored package that runs again.

**The split.**

- **SBX-5a, the store.** Migration 534 adds `files` and `files_sha256` to
  `app_versions`. `publish_version` takes the files, and `rollback` copies
  them. No tool runs.
- **SBX-5b, run and keep a read-only tool.** It adds `run_tool` and the
  first run inside the build. A good run persists the tool and writes
  `built` on the gap row. A new thread reuses version 1. The tool holds read
  scopes only.
- **SBX-5c, a tool that writes.** This is the write card of rung 6c. The
  audit of 2026-11-30 split it into two pull requests.
  - **SBX-5c1 (task 4232), the run half.** The run of a stored tool mints
    the write scopes of its stored `tool.json`, and `watch_held` runs
    beside the run command (SBX-3b). Done-when 28 to 30 and 36 to 39.
  - **SBX-5c2 (task 4567), the build half.** The build card shows the
    write scopes. `check_package` takes the approved write scopes, with the
    `build_tool` arguments, the session text and the counts of the smoke
    round and the first run. Done-when 26, 27 and 40 to 42. Its first step
    is the open question B3.

**Depends on.** SBX-3 (merged), SBX-4b (merged), `ai_studio.md` B7 (built
dark, task 1414). SBX-5b depends on SBX-5a. SBX-5c1 depends on SBX-5b4.
SBX-5c2 depends on SBX-5c1 and on the answer to B3.

**Not in SBX-5 (audit D8).**

- No `usage_event` and no credit. `credits` stays NULL. SBX-7 (task 3806)
  owns metering, and its owner question is open.
- No production container. The open owner question of task 3786 (BH-3)
  binds every box act.
- A tool never stores what a field means. That belongs to
  `connection_semantic_models` (WS-SEM). `tool.json` holds schemas and scopes
  only (`building_blocks.md` §10, D235, D236).
- A tool never copies a core tool. A frequent need goes to a core tool, and
  SBX-22 (task 4173) owns that signal.
- No review control: share, approve, pin, pause and archive are SBX-6.
- No flag flip and no box act.

#### The decisions

**1. The migration (SBX-5a).** Migration 534 on `app_versions`
(`114_custom_apps.sql:42`). It is expand-only (R6).

- `ADD COLUMN IF NOT EXISTS files jsonb NULL` and
  `ADD COLUMN IF NOT EXISTS files_sha256 text NULL`, with no default.
- A CHECK: `files IS NULL OR (jsonb_typeof(files) = 'object' AND
  octet_length(files::text) <= 262144 AND files_sha256 ~ '^[0-9a-f]{64}$')`,
  and `(files IS NULL) = (files_sha256 IS NULL)`. A hash with no files, or
  files with no hash, fails.
- A BEFORE UPDATE trigger refuses a change of `files` or `files_sha256`. A
  stored version never changes. A new version is a new row.
- The table is not new. Its RLS through the generated `organization_id`
  stays, and an old row with NULL passes.
- `publish_version` (`packages_store.py:1001`) takes `files=None` and writes
  both columns. `rollback` (`:1051`) copies both.

**2. The first run (audit D3).** `build_tool` runs the first run of the
member's request in the same build, before it frees the tool directory.
So the first run uses the package of the run-data dir, as §6.4 says. This
is the shape of SBX-20, which runs build, smoke and run in one sub-run.

(Added 2026-11-29, audit of the pre-work, blocker 2.) The first run is its
own step, after the smoke round, in the same build session.

- The build deadline (`user_tool_step_seconds_build`, 600 s) ends with the
  smoke round. The first run has its own budget of 900 s, counted from its
  start. The session keeps the tool dir until the run step ends.
- It mints a capability of the phase `run`. The scopes come from the
  checked `tool.json` of decision 16, never from the call. Its TTL is
  900 s.
- `revoke_step(phase="run")` and `revoke_egress` run in its own `finally`,
  on every path. The `finally` of `start_build` revokes the `smoke` phase
  only, and it does not change.

**3. Persist (SBX-5b).** A version is stored only after a smoke pass and a
good first run (§6.5).

- The stored files are the five files of the package. `files_sha256` is the
  hash of their canonical JSON.
- The manifest has no new key (audit D4). Six open pull requests edit
  `studio_manifest.py`. SBX-5b writes the root `runtime` key of B7
  (`sandbox`, `packages`) and keeps `tool.json` in `files`.
- The SBX-F12 rule "the lock and `runtime.packages` agree" replaces the
  rule "tool.json and the manifest entry differ".
- `set_gap_outcome` gains the move from `no_match` to `built` (audit D9).
  SBX-5b writes it after the first good run.

**4. Reuse (SBX-5b).** A new thread with the same need finds the stored
version through `find_tools` (D222), the `pkg:` choice of
`tool_gap_path.py:75`. It runs version 1 with no build. §6.6 named
`find_tool`, and D222 replaced it with `find_tools`.

**5. The run capability (audit D7).** `run_tool` mints a capability of the
phase `run` (`sandbox_capabilities.py:255`, `WRITE_PHASE="run"`, `:91`).

- Its scopes come from the stored `tool.json`, never from the call.
- Its TTL is the run step budget, 900 seconds (`MAX_TTL_S`).
- `revoke_step(phase="run")` and `revoke_egress` run in a `finally` on every
  path, as the smoke round does.
- The reinstall runs with the package hosts only. The run command runs with
  the door host only (SBX-Q2, decided 2026-11-27, answer `fd97a2bd`).

**6. The time of a run command.** The lane decides this. (Amended
2026-11-29, audit of the pre-work, blocker 1.) A run command has 300
seconds, the shared `sandbox_exec_max_timeout_seconds`. The run step stays
at 900 seconds.

`broker.exec` clamps each timeout to that value (`sandbox_broker.py:3252`,
`_clamp_timeout`), and WS-43 owns the broker. So SBX-5 adds no setting and
does not edit the broker.

The batch wait of SBX-3 stays the smaller of 300 and the time left less 30.
A longer run command needs a per-call ceiling in `broker.exec`. That is a
WS-43 change, and a later slice asks for it.

**7. The package rules of `ai_studio.md` §19.5 (audit D5).**

- **Age and advisory.** The host reads the PyPI JSON API and OSV for each
  locked package, before persist. This is egress of the host, not of the
  sandbox. A version younger than 14 days, or one with a high or critical
  advisory, stops the persist, as §19.5 says.
- **No answer.** When PyPI or OSV does not answer, the persist refuses. It
  fails closed (audit G2).
- **Licence.** SBX-6 has no reviewer yet. So, until SBX-6, a licence outside
  the allowed list of §19.5 refuses the persist. §19.5 records this interim
  rule.
- **Layer.** The layer rule needs a layer store. It stays with
  `ai_studio.md` B8 (row 2 of its rule table, "New with B8").
- **The hosts.** `pypi.org` (the JSON API) and `api.osv.dev` join the host
  list of SBX-G8 and the checklist of SBX-9. The owner approves them once,
  at the flip. On the dev stack no gate applies.

**8. The residual of §12.4 decision 9 (audit D6).** When the door cannot
count a refusal (the INCR fails), it marks the capability row of the
token. Persist refuses a run whose capability carries the mark.

**9. A tool that writes (SBX-5c, audit D2).** Today `check_package` refuses
each write scope, in `_check_tool_json` of `user_tool_build.py`. SBX-5c
lifts that refusal for the approved write scopes only. Two pull requests do it.

SBX-5c2 (task 4567), the build half:

- The build card shows the write scopes beside the read scopes, fenced.
  `build_tool` takes them in its argument `write_scopes`, and the card
  shows them before the build starts (SBX-5c2b, done-when 26 and 40). A
  tool with a write scope never builds inline, because the member approves
  a write scope on the card.
- `check_package` takes a write scope only when the card showed it
  (`writable`, SBX-5c2b, done-when 27). `ToolBuild.approved` stays the read
  scopes, and `ToolBuild.approved_writes` holds the write scopes of the card.
- **B3 part (a), decided by the slice audit (2026-12-09): option a1.** A
  batch from a capability with no write scope is a dry batch. This covers
  the smoke round and a run with `write_scopes=()`. The gateway reads the
  body and checks each row as for a write scope. It holds nothing, issues
  no ticket and runs no row. Each row that passes gets 403
  `sandbox_read_only` and adds 1 to the count of its write scope. Each row
  that fails a check keeps its code and adds 1 to the dry refusal count.
  The counts live in `acb_auth/sandbox_dry_writes.py`, outside the digest
  of the capability store. A lost count answers 503, so the round fails
  closed. In SBX-5c2a any dry count fails the round with
  `smoke_scope_refusal`, as today.
- **B3 part (b), decided by the owner (answer 67ded74d, 2026-12-09):
  option b1.** The first run of a new write tool is DRY. It counts the
  writes, as the smoke round does, and makes none. The tool persists when
  each counted write scope is one that the build card showed. The saved
  answer (`SAVED_WRITES`) then tells the model to call `run_tool`, and each
  write asks on its own card (SBX-5c1). No write lands before its card.
  Option b2 (persist first, then write in the build) is not built.
  `mint` and the capability digest (`sandbox_capabilities.py`) do not
  change.
- **The rule of `_judge` under b1 (SBX-5c2b, done-when 42).** The round
  reads the dry counts of its token. A dry write passes only when its scope
  is in the approved write scopes of the card AND in the `write_scopes` of
  `tool.json`. It counts in `RoundResult.dry_writes`. A dry write of any
  other scope, and each dry refusal, fail the round with
  `smoke_scope_refusal` (`run_scope_refusal` for the first run). A count
  that cannot be read fails the round with `counts_unreadable`. A
  `tool.json` that names a write scope that the card did not show fails the
  package check (`package_write_scope`) before any capability. A build with
  no approved write scope fails on each dry write, as in SBX-5c2a.
- **The session text (done-when 41).** The first message of the build
  session lists the approved write scopes and the routes of a write. The
  rules say that a write goes through `md.Door().batch(rows)`. The test and
  the first run get 403 `sandbox_read_only` for each row, and `main.py`
  must not stop on that answer. A build with no approved write scope keeps
  the old rule: `write_scopes` is `[]`.
- **The read scopes of a write tool.** `_clean_scopes` keeps its rule of 1
  to 8 read scopes (SBX-5c2b choice). A tool that only writes sends one read
  scope, as the refusal already tells the model. The write path needs no change
  here.

SBX-5c1 (task 4232), the run half:

- The run mints the write scopes of the stored `tool.json`. Each write goes
  through the batch and its card (SBX-3). `_stored_tool` takes a write
  scope only from the hash-checked copy, and only a scope of
  `SANDBOX_WRITE_SCOPES`. It refuses any other write scope with no mint.
- A read-only tool mints `write_scopes=()`. The first run of a build mints
  `write_scopes=()` too, also after SBX-5c2b (option b1: the first run is
  dry).
- `run_tool` runs `watch_held` beside the run command. It passes the run
  id and the thread of the run binding, through the `ToolBuild` of
  `start_run`, never a model argument. The run step sets `stop` when the
  command ends. It stops and awaits the watcher on each path (ok, fail,
  cancel), so no task leaks. A cancel of the run step during that wait
  goes on up.
- **The cap on the wait.** After the command ends, the run step waits for
  the watcher until the latest deadline of a card that it showed, plus
  `RESULTS_GRACE_S` (30 s). At the cap it cancels the watcher. A card
  waits at most the approval timeout (300 s by default), so the wait is
  at most about 330 s after the command ends. After `stop`, the watcher
  shows no new card. This includes a card that an ask in flight gives
  back, because its deadline is not in the cap
  (`test_sandbox_held_card.py::test_no_card_from_an_ask_that_ends_after_the_stop`).
- **Accepted: the run stays open during that wait.** The run capability
  and the door grant stay live until the run step revokes them, after the
  watcher ends. So for up to the cap, a process that the tool left in the
  container could call the door. But the broker kills each stray process
  after the exec ends, and it restarts the container when one survives
  (`SURVIVOR_MESSAGE`, WS43-F4). So a stray process can call the door only
  in the short time before that kill. The door still checks each scope, the
  capability TTL of 900 s still binds, and the watcher shows no new card
  after `stop`. So a new write of such a process waits for a card that never
  shows, and gets 403. The wait lets the results of the cards that the
  member answered reach the chat.
- **Accepted: a second cancel during the wait.** A second cancel of the run
  step during `await watcher` in `ToolBuild._drain` raises before the
  watcher unwinds. The revoke of the `run` phase after it runs under a
  shield, and the broker stops each stray process. So the capability does not outlive
  the run step, and no card shows after `stop`. `_drain` gets no
  shield.
- **A failed act (the P3 of §12.5).** The gateway can refuse an act with
  any answer that is not 200, or give no answer. After the first such act,
  the watcher shows no further card for that run. It still delivers results. Each
  held row then gets 403 at its deadline, and the chat shows one line. The
  route does not skip a card.
- **The line (B2).** The fixed line is "An approval of this tool could not
  be recorded, so it asks for no more approvals in this run." A refusal
  can lose the race to the gateway's expired write, and then nothing was
  written. So the line does not say that a write failed. It is the constant
  `ACT_FAILED_LINE` of `sandbox_held.py`. `publish_card_rows` carries only
  the id, the status and the code of a row, so it cannot carry a plain
  line. So the line goes in the answer of `run_tool`, and the model reads
  it to the member.

#### Files (re-verify at dispatch)

SBX-5a:

- New: `infra/postgres/534_app_versions_files.sql`. It was 520 at build,
  and it moved above main's 531 (R1).
- Changed: `apps/services/gateway/gateway/studio/packages_store.py`
  (`publish_version`, `rollback`).
- New: `tests/unit/test_app_versions_files_r8.py`. Changed:
  `tests/unit/test_studio_packages_store.py`.

SBX-5b and SBX-5c change these files:

- `user_tool_build.py`: `run_tool`, the first run and persist.
- `tool_gaps.py`: the move to `built`.
- `packages/acb_auth/acb_auth/sandbox_capabilities.py` (`count_refusal`
  :621, `door_counts` :653): the mark of decisions 8 and 10. A new
  migration adds its column, with a number booked at build.
- `tests/unit/test_sandbox_door_identity.py` (:781-820): the re-pin of the
  digest, under the review rule of §12.4 decision 9.
- `packages/acb_skills/acb_skills/user_tool_pkgcheck.py` (new): the host
  check of decisions 7 and 19.
- `apps/services/gateway/gateway/studio/packages_store.py`: the refusal of
  decision 12 in `publish_version`, `persist_tool` (decision 18), and the
  read of the live files for `run_tool`.
- `routes/studio/packages.py`: the 409 of decision 12, and the move of
  `_catalog` (:622) to the new `gateway/studio/catalog.py`.
- `tool_gap_path.py` (:95): the reuse sentence of decision 17.
- `apps/services/orchestrator/orchestrator/_tool_injection.py` (:2090): the
  room of decision 15.

SBX-5c2 also changes `check_package` and the build card. SBX-5c1 edits
`watch_held` in `packages/acb_skills/acb_skills/sandbox_held.py` for
done-when 30. No open PR edits it (2026-11-30).

SBX-5b and SBX-5c get their numbered done-when below. The pre-work of
SBX-5b (task 4231, 2026-11-29) wrote them and closed the gaps G1, G4, G6,
G7 and G8 of the delta audit. The Opus audit of that pre-work (2026-11-29)
gave GO-NARROWED, with 15 blockers. Decisions 2, 6, 10 and 15 and the new
decisions 16 to 20 close them, and SBX-5b splits into four pull requests. G2 is decision 7 ("No answer"). G3 and G5
closed in the audit (decisions 2 and 7).

#### The split of SBX-5b (audit of the pre-work, 2026-11-29)

| PR | Scope | Done-when |
|---|---|---|
| SBX-5b1 (task 4231) | Decision 10, the write half: the mark migration, the mark in `count_refusal`, and a reader of the mark. Decision 12, the refused publish, in `publish_version` under the row lock. Decision 13, the fence | 18 (the mark only), 19, 21, 22 |
| SBX-5b2 (task 4293) | Decision 19, the host package check, as a pure module that nothing calls yet | 16, 17 |
| SBX-5b3 (task 4294) | Decisions 2, 3, 11, 16, 18 and 20: the first run, the checked copy, `inputs`, persist and `built` | 7 to 11, 18 (persist refuses), 20, 23, 31, 32, 33 |
| SBX-5b4 (task 4295) | Decisions 4, 5, 6, 14, 15 and 17: `run_tool`, reuse, the injection and `SAY_REUSE` | 12 to 15, 24, 25, 34, 35 |

Each is HIGH tier and dark. Each has a spec-auditor, an Opus builder, an
independent verifier and an Opus diff-reviewer.

#### The closed gaps (pre-work of SBX-5b, 2026-11-29)

**10. The mark of decision 8 (G1).** SBX-5b adds a second migration, with
its own number booked at build time (R1). It is expand-only (R6).

- `ALTER TABLE sandbox_capabilities ADD COLUMN IF NOT EXISTS
  refusal_count_lost boolean NOT NULL DEFAULT false`. Migration 503 made
  the table. A constant default rewrites no row.
- `count_refusal` (`sandbox_capabilities.py:621`) catches the Redis fault
  today and logs it. In that branch it also sets `refusal_count_lost = true`
  on the row of the token, keyed on the token hash and the token's org.
- When that UPDATE also fails, the log line names both faults. Persist then
  refuses through the next rule.
- Persist refuses a run when the row carries the mark, and when
  `door_counts` raises.
- The write uses `agent_tokens._run`, as `revoke` does. It is keyed on
  `token_sha256` and `holder.token_org`. The table is RLS-exempt (migration
  503), and the door middleware has no `get_db` dependency.
- The UPDATE has a timeout of 2 s, and the code catches every exception. A
  raise inside `capped_send` would turn a 403 into a 500. The extra wait
  happens only after a Redis fault.
- The edit changes the digest of `sandbox_capabilities.py` that
  `test_sandbox_door_identity.py` pins. The re-pin follows §12.4 decision 9:
  an Opus diff-reviewer and an independent verifier, both named in the
  commit.
- **Accepted residual (blocker 12).** The INCR fails, the mark UPDATE also
  fails, and Redis recovers before `door_counts`. Then that refusal has no
  count and no mark, and persist can pass. The log line
  `sandbox.door_refusal_mark_failed` names the org and the two error
  classes. It names no token hash, because no line of the module logs one
  (`test_sandbox_door_log_lines.py`). Two stores must fail in the same call for this to happen.

**11. The member inputs (G4).** `build_tool(gap_id, read_scopes, brief,
inputs)` takes a fourth argument.

- `inputs` is a JSON object of at most 16,384 bytes in the canonical form
  of G8. Any other value answers `REFUSED_INPUT` before the acquire.
- The engine writes it as `input.json` in the run-data dir. It never goes
  into the environment, the scopes, the org or the thread.
- After the smoke pass, the engine checks `inputs` against the
  `input_schema` of `tool.json`. A mismatch stops the build before the
  first run. The gap moves to `build_failed`, and nothing persists.
- `run_tool(package_id, inputs)` uses the same rule and the same cap.

**12. A plain Studio publish of a stored tool (G6).** The route refuses it.

- When the live version of a package has `files`, `publish_version`
  raises `ToolPublishRefused` under the row lock and writes no version. The
  route (`routes/studio/packages.py`, `_store_errors`) maps it to 409 with
  the code `sandbox_tool_publish_refused`. So every caller gets the rule.
- A copy of the live files was the other choice. It would let a manifest
  change go out with no smoke test and no package check, so it is not
  taken.
- A new version of a stored tool comes from a build only (SBX-12 repairs
  later). `rollback` still copies both columns (SBX-5a).

**13. Delete and insert of a version row (G7).** A fence holds it, and no
trigger is added.

- The only delete of an `app_versions` row is the cascade of
  `DELETE FROM apps` (`packages_store.py`, `_DELETE_SQL`, and
  `routes/apps/lifecycle.py`).
  A trigger on DELETE would block that cascade.
- `create_package` takes the id from `_new_id()` only. So a deleted package
  id never comes back, and a deleted version never comes back with other
  files.
- `run_tool` also checks the hash of decision 14 before each run.

**14. The hash rule, and its reader (G8).** `files_sha256` is the sha256 of
`json.dumps(files, sort_keys=True, separators=(",", ":"),
ensure_ascii=False)` in UTF-8. The keys are in code-point order, with no
ASCII escape. It is not the hash of `files::text`.

- `packages_store.files_text` is the one writer of that form.
- `run_tool` computes the hash of the stored `files` again before it
  writes them to the run-data dir. A mismatch refuses the run and logs
  `user_tool.files_hash_mismatch`, with no file text in the line.

**15. The gate of `run_tool`.** It joins the chat with the same gate as
`build_tool`: `build_tool_open(org)`, the orchestrator agent, a pack turn
that is not WhatsApp, and `tools:<org>` in `MAF_CODING_SCOPE`. It shares
the room of `build_tool` under the cap of 110 tools (`_tool_injection.py`).

- `package_id` comes from the `pkg:` choice of `find_tools`
  (`tool_gap_path.py:75`). It is model input. (Blocker 4.) So in SBX-5b,
  `run_tool` runs only a package that the member of the run binding owns
  (`get_package` filters on `owner_email`). An install of another member
  waits for SBX-6.
- A paused or archived package refuses (§8.3, `pause_package`).
- A package with no `files` in its live version is not a sandbox tool. It
  answers `REFUSED_INPUT`.
- (Blocker 11.) `run_tool` and `build_tool` each count one place under the
  cap of 110. `_BUILD_ROOM` (`_tool_injection.py:2090`) keeps room for both.
  At the cap, the turn drops the lowest-ranked other tool, never one of the
  two.

**16. The checked copy (blocker 3).** The container can write `pkg/`. So
the smoke command or the first run could rewrite `tool.json` or `main.py`
after `check_package`.

- Right after `check_package`, the host reads the five files through the
  safe opener and takes their hash in the form of decision 14.
- Persist stores that copy only. When the hash of `pkg/` after the first
  run differs from the copy, persist refuses and logs
  `user_tool.package_changed`.
- The scopes of the run capability come from that copy.

**17. Reuse in the chat (blocker 5).** `SAY_REUSE` (`tool_gap_path.py:95`)
sends the member to AI Studio. For a package whose live version has
`files`, the path gives a new sentence. It tells the model to call
`run_tool` with the `pkg:` id and the inputs of the member.

**18. How persist calls the store (blocker 6).**

- A new store function `packages_store.persist_tool` runs
  `create_package`, `publish_version(files=...)` and the move of the gap,
  in one transaction of one tenant session. A fault rolls back all three.
- The catalog loader `_catalog` moves from `routes/studio/packages.py:622`
  to `gateway/studio/catalog.py`, as a pure move. The route imports it from
  there, and `persist_tool` takes the catalog as an argument. A store never
  imports a route.
- The manifest `id` is `tool-` and the first 12 hex digits of the gap id.
  The `name` is the `need` of the gap row, cut to 80 characters. The
  `purpose` is the brief, cut to 280 characters. The owner is the member of
  the run binding.
- The move to `built` sets `tool_gaps.app_id` to the new package id
  (migration 504, column `app_id`).

**19. The host package check (blocker 9).** The new module
`user_tool_pkgcheck.py` in `acb_skills` holds it. It is pure, and the
persist step calls it.

- Each call to PyPI or OSV has a connect timeout of 5 seconds and a total
  of 10 seconds. The whole check has 30 seconds. A timeout refuses.
- The age of a version is the upload time of the locked file, matched by
  its sha256. No matching file refuses. Younger than 14 days refuses.
- An OSV advisory with the severity HIGH or CRITICAL, or a CVSS score of
  7.0 or more, refuses. An advisory with no severity also refuses.
- The licence comes from `license_expression`, then from the
  `License ::` classifiers. A licence outside the allowed list of
  `ai_studio.md` §19.5, or no licence, refuses.

SBX-5b2 (task 4293) settles these points of decision 19:

- The lock gives a version and a sha256 for each name, as the lock line
  has them. A hash that is not 64 lower-case hex digits refuses before any
  call. A version with no file of that hash refuses with `hash_unknown`.
- The check reads no free text `info.license`. The allowed SPDX ids are
  `MIT`, `MIT-CMU`, `BSD-2-Clause`, `BSD-3-Clause`, `Apache-2.0`, `ISC` and
  `MPL-2.0`. The owner added `MIT-CMU` on 2026-12-08.
  `0BSD`, the other BSD forms, a `+`, a `WITH` exception or a
  `LicenseRef-` refuses.
- In an SPDX expression, AND needs each term on the list. OR needs one
  term on the list, because the user can take that licence.
- The classifiers do not say AND or OR. So each `License ::` classifier
  must be on the list.
- A CVSS v3 or v2 vector gets its base score from the published formula.
  The module cannot score a CVSS v4 vector. It ignores a v4 vector when the
  advisory has another usable severity: a v3 or v2 score, a number or a
  known label. An advisory whose only severity is a CVSS v4 vector
  refuses. A part vector or an unknown label refuses. This fails closed.
  Accepted residual: the check does not see a v4 score that is higher
  than the v3 score or the label of the same advisory. GHSA sets its label
  from the v4 score, so the label carries the v4 band in practice.
- OSV pages are read to the end, up to 5 pages. A sixth page refuses.
- A name or a version that fails the strict pattern refuses before any
  call. The name takes its PEP 503 form. A version with a local part
  refuses.
- An answer above 8 MiB, a redirect or a time in the future refuses. Each
  call sets no redirect, also on a client that the caller gives. An answer
  from another host refuses.
- The client of the check reads no proxy from the environment
  (`trust_env=False`). If production egress needs a proxy later, SBX-G8
  adds it.
- Bad JSON refuses. A body with too many nested levels also refuses. Any
  other fault in the check of one package refuses with `internal`. A task group holds the
  calls, so no call outlives the client.
- A `now` with no time zone is a fault of the caller. The check raises
  `ValueError` before any call.
- The check runs 4 packages at a time. Its verdict names the first refused
  package in name order. At the deadline, it names the first package
  with no verdict.

**20. A door call that answered 5xx (blocker 10).** §6.5 condition 3 says
"No door call answered 5xx". SBX-5b3 counts a 5xx answer of the door under
its own key, beside the refusal counter, with the same life. Persist
refuses a run with a count above 0, and when the count cannot be read.

SBX-5b3 (task 4294) settles where the engine reads each count.

- The key of a token lives as long as the refusal counter, the life of
  the capability plus 60 seconds. So the key of a smoke token ends 240
  seconds after its mint, and it can end before the persist.
- The smoke round reads the count of its own token at its end, beside
  `door_counts`. A count above 0 fails the round with `smoke_door_5xx`. A
  read fault fails the round too. Then no first run starts.
- Persist reads the count of the token of the first run only. That key
  lives 900 + 60 s.
- A lost count (the INCR fails) sets the mark of decision 10 on the row of
  the token. A failed mark logs `sandbox.door_fault_mark_failed`.

**Accepted residual.** The door counts no 5xx that comes before the
lookup notes a capability row, such as the 503 of `deps` when the database
is down. The key needs the org of the row, and the record holds no row
yet. A database fault at the lookup also stops the persist transaction in
most cases. The call count of the token shows the gap.

No rule refuses a run with zero calls.

#### Done when

SBX-5a (merged dark 2026-11-29, PR 2982, `541b395f37`, migration 534):

1. An UPDATE of `files` or `files_sha256` raises.
   `tests/unit/test_app_versions_files_r8.py::test_files_never_change`.
2. An object of 262,145 bytes fails the CHECK, and a JSON array fails.
   `::test_the_check_holds_size_and_shape`.
3. An old row with NULL passes, and a new row with both columns passes.
   `::test_null_and_full_rows_pass`.
4. `rollback` copies both columns.
   `::test_rollback_copies_the_files`.
5. A session of another org reads no files (R8, NOBYPASSRLS).
   `::test_another_org_reads_no_files`.
6. `publish_version` writes both columns, and the SQL names both.
   `tests/unit/test_studio_packages_store.py::test_publish_writes_the_files`.

SBX-5b (task 4231). The tests are in `tests/unit/test_user_tool_build.py`
unless a line names another file. A test marked (docker) has a
`sandbox_docker` half. A test marked (R8) runs on a real database.

7. A smoke pass and a good first run persist version 1, with the five
   files and their hash.
   `::test_a_good_first_run_persists_version_1` (docker).
8. A failed smoke test, or a failed first run, persists nothing. The gap
   moves to `build_failed`.
   `::test_a_failed_first_run_persists_nothing` (docker).
9. The first run uses the package of the build, before the engine frees the
   tool dir (decision 2).
   `::test_the_first_run_uses_the_build_package`.
10. The gap moves from `no_match` to `built` after the persist, and only
    then (decision 3, D9).
    `tests/unit/test_user_tool_registry.py::test_a_persisted_build_moves_the_gap_to_built` (R8).
11. The stored manifest has no new key. `runtime.kind` is `packages` when
    the lock has lines, else `sandbox`. `runtime.packages` equals the lock,
    name to version (decision 3, SBX-F12, `RuntimeDef` at
    `studio_manifest.py:581`).
    `::test_the_manifest_runtime_agrees_with_the_lock`.
12. A new thread finds version 1 through the `pkg:` choice of `find_tools`
    and runs it with no build (decision 4).
    `::test_a_new_thread_reuses_version_1` (docker).
13. The run capability has the phase `run`, the scopes of the stored
    `tool.json` and a TTL of 900 s. It is revoked on each path, a cancel
    included (decision 5).
    `::test_the_run_capability_comes_from_tool_json[ok|fail|cancel]`.
14. The reinstall has the package hosts only, and the run command has the
    door host only (decision 5, SBX-Q2).
    `::test_the_run_opens_one_host_at_a_time` (docker).
15. A run command stops at the shared clamp of 300 s, and the run step
    stays at 900 s (decision 6).
    `::test_the_run_command_has_its_own_limit`.
16. A locked package younger than 14 days, or with a high or critical
    advisory, stops the persist. A PyPI or OSV fault stops it too
    (decision 7).
    `::test_the_host_package_check_fails_closed[young|advisory|no_answer]`.
17. A licence outside the allowed list of `ai_studio.md` §19.5 stops the
    persist (decision 7).
    `::test_a_licence_outside_the_list_stops_the_persist`.
18. A Redis fault in `count_refusal` sets `refusal_count_lost`, and persist
    refuses that run. A fault of `door_counts` also refuses it (decisions 8
    and 10).
    `tests/unit/test_sandbox_capability.py::test_a_lost_refusal_count_marks_the_capability` (R8).
19. The mark migration adds the column with its default, and a second run
    of it changes nothing (decision 10).
    `tests/unit/test_sandbox_capability.py::test_the_mark_migration_runs_twice` (R8).
20. `inputs` that are not an object, or are above 16,384 bytes, refuse
    before the acquire. Inputs that fail the `input_schema` stop the build
    before the first run (decision 11).
    `::test_the_inputs_rule[not_object|too_large|schema]`.
21. A plain Studio publish of a package whose live version has files
    answers 409 and writes no version (decision 12).
    `tests/unit/test_studio_packages_store.py::test_a_plain_publish_of_a_stored_tool_refuses`.
22. No code deletes an `app_versions` row except the cascade of
    `DELETE FROM apps`, and `create_package` takes its id from `_new_id()`
    only (decision 13).
    `tests/unit/test_studio_packages_store.py::test_no_code_deletes_a_version_row`.
23. A stored `files` whose hash differs refuses the run (decision 14).
    `::test_a_files_hash_mismatch_refuses_the_run`.
24. `run_tool` is offered only where `build_tool` is offered. A package of
    another org, of another member, a paused one, or one with no files,
    refuses (decision 15).
    `tests/unit/test_user_tool_injection.py::test_run_tool_has_the_gate_of_build_tool`.
25. On the dev stack, with `DEV_UP_TOOL_BUILD=1`, a member asks for a
    read-only tool in the chat. The tool builds, runs, persists, and runs
    again in a new thread. The captures go on task 4231.

Added by the audit of the pre-work (SBX-5b3 and SBX-5b4):

31. The first run has the phase `run`, the scopes of the checked copy, a
    TTL of 900 s and its own budget. Its `finally` revokes the `run` phase
    on each path (decision 2).
    `::test_the_first_run_has_its_own_capability[ok|fail|cancel]`.
32. A smoke command or a first run that rewrites `tool.json` or `main.py`
    stops the persist. The stored files are the checked copy (decision 16).
    `::test_a_package_changed_after_the_check_does_not_persist` (docker).
33. A door call that answered 5xx stops the persist, and so does a count
    that cannot be read (decision 20).
    `::test_a_door_5xx_stops_the_persist`.
34. At the cap of 110 tools, a turn keeps both `run_tool` and `build_tool`
    (decision 15).
    `tests/unit/test_user_tool_injection.py::test_run_and_build_keep_their_places_at_the_cap`.
35. For a package whose live version has `files`, the reuse sentence names
    `run_tool` and the `pkg:` id (decision 17).
    `tests/unit/test_tool_gap_detection.py::test_reuse_of_a_stored_tool_names_run_tool`.

SBX-5c (tasks 4232 and 4567). Each line names its pull request.

26. (SBX-5c2b) The build card shows the write scopes beside the read
    scopes, fenced (decision 9). The sandbox line of that card does not say
    that the test and the run "can only read".
    `::test_the_build_card_shows_the_write_scopes`.
27. (SBX-5c2b) `check_package` takes a write scope only when the card
    showed it, and refuses each other write scope.
    `::test_check_package_takes_only_the_approved_write_scopes`.
28. (SBX-5c1) The run mints the write scopes of the stored `tool.json`.
    Each write goes through the batch and its card (SBX-3).
    `::test_a_tool_write_goes_through_the_card` (docker).
29. (SBX-5c1) `watch_held` runs beside the run command with the thread of
    the run binding, never a model argument.
    `::test_the_watcher_takes_the_run_binding_thread`.
30. (SBX-5c1) After an act that the gateway does not take (a 409, a 503
    or any other), no further card shows for that run. Each held row gets 403 at its deadline, and the chat shows
    the line of decision 9.
    `::test_a_failed_act_stops_the_cards_of_the_run` and
    `tests/unit/test_sandbox_held_card.py::test_no_card_after_a_failed_act_of_the_run`.

Added by the audit of 2026-11-30 (SBX-5c1):

36. (SBX-5c1) A stored tool takes only the write scopes of the door
    (`SANDBOX_WRITE_SCOPES`), from its hash-checked `tool.json`. Any other
    write scope refuses the run with no mint.
    `::test_a_stored_tool_takes_only_door_write_scopes`.
37. (SBX-5c1) A read-only stored tool, and the first run of a build, mint
    no write scope, and run no watcher.
    `::test_a_read_only_tool_mints_no_write_scope`.
38. (SBX-5c1) The run step stops and awaits the watcher on each path, a
    cancel included. The watcher ends before the revoke of the `run`
    phase. No task leaks. A cancel during the wait goes on up, and the wait
    has the cap of decision 9.
    `::test_the_watcher_ends_with_the_run[ok|fail|cancel]`,
    `::test_a_cancel_during_the_watcher_wait_goes_on_up` and
    `::test_the_watcher_wait_has_a_hard_cap`.
39. (SBX-5c1) Only `packages_store.persist_tool` writes `files` of a
    version, and no path of `run_tool` reaches it. The scan counts a
    `files=` keyword, a fifth positional argument, `*args` and `**kwargs`.
    Raw SQL that writes `files` or `files_sha256` of `app_versions` is
    allowed only in the named statements of the store, the rollback copy
    `_VERSION_COPY_SQL` included.
    `tests/unit/test_studio_packages_store.py::test_only_persist_tool_writes_files`.

SBX-5c2 (task 4567). The audit named these three. SBX-5c2b wrote their
tests after the owner decided B3 part (b) as option b1:

40. (SBX-5c2b) `build_tool` takes the write scopes as an argument, and the
    card shows them before the build. A tool with a write scope never
    builds inline. A bad `write_scopes` refuses before the card, and a Studio
    build takes none.
    `::test_the_build_card_shows_the_write_scopes`,
    `::test_a_bad_write_scopes_argument_refuses_before_the_card`,
    `::test_a_build_takes_only_door_write_scopes`,
    `::test_a_write_tool_never_builds_inline` and
    `tests/unit/test_user_tool_inline_build.py::test_only_an_unmarked_inline_build_skips_the_card`.
41. (SBX-5c2b) The session text of the build tells the model which write
    scopes it may put in `tool.json`.
    `::test_the_session_text_names_the_approved_write_scopes`.
42. (SBX-5c2b) The smoke round and the first run count the writes of the
    tool, and make none. A dry write of a scope that the card showed and
    that `tool.json` names passes. A write of any other scope, a dry
    refusal and a count that cannot be read fail the round. A write scope
    that the card did not show fails the package check.
    `::test_the_dry_round_counts_the_writes_of_the_tool`,
    `::test_the_first_run_counts_the_writes_of_the_tool` and
    `::test_a_write_tool_with_no_approval_is_refused_in_each_round`.

SBX-5c2a (task 4567, B3 part (a), option a1). Added by the slice audit of
2026-12-09:

43. (SBX-5c2a) A dry batch holds nothing. It answers 200, and each row
    gets 403 `sandbox_read_only`. The write scope of each row is counted.
    No hold key, no ticket and no inner request exist.
    `tests/unit/test_sandbox_door_writes.py::test_a_dry_batch_holds_nothing`.
44. (SBX-5c2a) A dry row that fails a check (a 422, a 404 or a 403
    `route_excluded`) adds 1 to the dry refusal count. A dry batch that
    fails as a whole (bad JSON, too many rows, too large) adds 1 too.
    `_judge` fails the round on each count.
    `tests/unit/test_sandbox_door_writes.py::test_a_dry_row_refusal_is_counted`.
45. (SBX-5c2a) When the INCR of a dry count fails, the batch answers 503,
    and the round fails with `smoke_door_5xx`.
    `tests/unit/test_sandbox_door_writes.py::test_a_lost_dry_count_answers_503`.
46. (SBX-5c2a) A stored read-only tool that posts a batch still fails its
    run. `::test_a_stored_read_only_run_that_posts_a_batch_fails`.
46b. (SBX-5c2a) The run step mints write scopes only for a stored version.
    A Studio build has an app id and no version, so its first run mints no
    write scope. `::test_a_studio_build_first_run_mints_no_write_scope`.

SBX-5c2b (task 4567, B3 part (b), option b1, owner answer 67ded74d). Added
by the build of 2026-12-09:

47. (SBX-5c2b) The saved answer of a tool that writes tells the model that
    no write was made yet, gives the count of the dry writes, and tells it
    to call `run_tool` with the `pkg:` id. The test and the first run mint
    no write scope and run no watcher. A tool that fails a dry count is not
    saved.
    `::test_the_saved_answer_tells_the_model_to_call_run_tool` and
    `::test_a_write_tool_that_fails_the_dry_count_is_not_saved`.
48. (SBX-5c2b) The first stored run of a saved write tool mints the write
    scopes of its stored `tool.json`, with the package and the version, and
    runs the watcher of the cards (SBX-5c1). The test feeds the files that
    the persist stored back through `run_tool`. The write itself is done-when
    28 (docker).
    `::test_a_saved_write_tool_mints_its_write_scopes_on_its_first_stored_run`.
49. (SBX-5c2b) A read-only tool stays as it was: the same card, the same
    session text, the answer `SAVED`, no write scope in any mint, and a dry
    count above 0 still fails it.
    `::test_a_read_only_tool_is_unchanged`.

Follow-ups of the review of SBX-5c1 (P3), built with SBX-5c2b:

- `watch_held` checks `stop` again after `_next_card`. A hermetic pin joins
  the test of the door (done-when 30 and 38).
  `tests/unit/test_sandbox_held_card.py::test_watch_held_checks_the_stop_again_after_the_next_card`.
- The scan of done-when 39 reads the callers of the allowed SQL names too.
  Only `_append_version` uses them, and only three functions call it. Only
  `rollback` passes `copy_from`.
  `tests/unit/test_studio_packages_store.py::test_only_the_named_callers_reach_the_files_sql`.

#### Verification commands

SBX-5a:

```bash
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest tests/unit/test_app_versions_files_r8.py tests/unit/test_studio_packages_store.py -q -rs
uv run ruff check apps/services/gateway/gateway/studio/packages_store.py tests/unit/test_app_versions_files_r8.py
uv run mypy apps/services/gateway/gateway/studio/packages_store.py
bash scripts/premerge.sh
```

A run with any skipped test fails the slice. `test_app_versions_files_r8.py`
joins the `must_run` list of `tests/fences.json`.

SBX-5b and SBX-5c (one R8 file at a time on the box, by the disk rule):

```bash
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest tests/unit/test_user_tool_build.py tests/unit/test_user_tool_injection.py -q -rs
timeout 900 uv run pytest tests/unit/test_tool_gap_detection.py tests/unit/test_user_tool_registry.py -q -rs
timeout 900 uv run pytest tests/unit/test_sandbox_capability.py -q -rs
timeout 900 uv run pytest tests/unit/test_studio_packages_store.py -q -rs
timeout 1800 uv run pytest -m sandbox_docker tests/unit/test_user_tool_build.py -q -rs
timeout 900 uv run pytest tests/unit/test_sandbox_door_writes.py tests/unit/test_sandbox_held_card.py tests/unit/test_sandbox_door_identity.py -q -rs
uv run ruff check packages/acb_skills/acb_skills/user_tool_build.py packages/acb_skills/acb_skills/sandbox_held.py tests/unit/test_user_tool_build.py tests/unit/test_sandbox_held_card.py tests/unit/test_studio_packages_store.py
uv run mypy packages/acb_skills/acb_skills/user_tool_build.py packages/acb_skills/acb_skills/sandbox_held.py packages/acb_auth/acb_auth/sandbox_dry_writes.py apps/services/gateway/gateway/sandbox_batch.py
bash scripts/premerge.sh
```

The `sandbox_docker` half also runs in the `sandbox-docker` workflow on
GitHub, and a skip there fails it. Done-when 25 runs on the dev stack
(`scripts/dev_up.sh` with `DEV_UP_TOOL_BUILD=1`).

#### Fences

| # | Test file | What it holds |
|---|---|---|
| SBX-F30 | `tests/unit/test_app_versions_files_r8.py` | Done when 1 to 5 of SBX-5a |
| — | `tests/unit/test_studio_packages_store.py` | Done when 6 of SBX-5a |
| SBX-F31 | `tests/unit/test_user_tool_build.py` | Done when 7 to 9, 11 to 17, 20, 23 and 31 to 33 of SBX-5b, 28 to 30 and 36 to 38 of SBX-5c1, 46 and 46b of SBX-5c2a, and 26, 27, 40 to 42 and 47 to 49 of SBX-5c2b |
| — | `tests/unit/test_sandbox_door_writes.py` | Done when 43 to 45 of SBX-5c2a: the dry batch |
| — | `tests/unit/test_sandbox_held_card.py` | Done when 30 of SBX-5c1: no card after a failed act |
| SBX-F32 | `tests/unit/test_sandbox_capability.py` | Done when 18 and 19 of SBX-5b (R8) |
| — | `tests/unit/test_user_tool_registry.py` | Done when 10 of SBX-5b (R8, in `must_run`) |
| — | `tests/unit/test_studio_packages_store.py` | Done when 21 and 22 of SBX-5b, and 39 of SBX-5c1 |
| — | `tests/unit/test_user_tool_injection.py` | Done when 24 and 34 of SBX-5b |
| SBX-F30 | `tests/unit/test_app_versions_files_r8.py` | The R8 half of done when 24 of SBX-5b: the store read of `run_tool` |
| — | `tests/unit/test_tool_gap_detection.py` | Done when 35 of SBX-5b |

---

### 12.7 SBX-6 — the review controls and the off switch of an org

**Status:** SBX-6a (task 4799) is merged dark (PR 3380, `62d6b53a1`).
SBX-6b (task 4800) is merged dark (PR 3411, `fe4a63e52`). It holds the one
run read `packages_store.runnable_tool_files`. It also holds the allow list
`user_tool_share_orgs`, which stays empty (SBX-G7).

SBX-6c (task 4801) is merged dark (PR 3502, `7767fe161a`). It adds the refusal
`approval_required` of the group install and the share with people. It
also adds the approver's read `tool_version_for_review`, behind `GET /studio/approvals/{id}/versions/{n}`.
It adds no migration and no flag.

SBX-6d (task 4802) is merged dark (PR 3740, `50354da1b0`, 2026-12-05).
It was built on a branch on 2026-12-04, read at `14090d3c24`. `/studio/approvals` reads the code of the selected version
through the SBX-6c route. It shows the files, the scopes, the packages and
the last runs, and Approve waits for that read. The files of a (package,
version) row never change, so the approver approves the files on screen. The
approve also sends their `files_sha256`. The store compares it for a version
of screen or module files only (CE-4a). The share and the unshare
audit rows now name the live version, so each act of done-when 20 writes the
version. SBX-F14 binds (`test_user_tool_audit.py`). `docs/agent_sandbox.md`
holds the runbook. It adds no migration and no flag. The chat parity debt of
`studio` goes from 10 to 11 for the new read, paid by task 3115.

The spec audit of 2026-12-01 (task 3805, Opus spec-auditor, `774fb29e2`)
wrote this section. It ships dark. Tier HIGH: a read across members, the
sandbox gate and a run of code of another member.

SBX-6 owns these rules:

- the off switch of an org, and the `*` rule of D227 item 9,
- which version a member runs, and the repair pin as a read,
- the approval of a code package at each scope past private,
- the read of a tool version by the approver,
- the fences SBX-F13, SBX-F14 and SBX-F24.

**Non-goals.** Each item has another owner:

- The pause and resume routes belong to J3.
- The approval writer and its routes belong to J2 and PKG-11b-2. SBX-6 calls
  them and copies nothing.
- The org install route belongs to PKG-8b. SBX-6 adds one refusal only.
- Repair versions and repair pins belong to SBX-12.
- Metering belongs to SBX-7. Each flip belongs to the owner.
- SBX-6 adds no migration and no new audit writer.

#### The decisions

1. **One gate.** `tools_enabled(org)` goes in `sandbox_broker.py`, beside
   `compute_enabled`. It is true only when all of these hold:
   - the scope allows `tools` for the org,
   - the org is not in `user_tool_disabled_orgs`, and `*` is not in that list,
   - decision 3 holds.

   Both sides compare in lower case. A fault reads as off. The three sites of
   today (`acquire_tool`, `build_tool_open` and `_build_gate_open`) call it.
   No module outside the broker names `TOOLS_TARGET` in a scope call.
2. **The list.** The setting `user_tool_disabled_orgs: str = ""` goes in
   `flag_registry.py`. Empty disables nothing, and `*` disables all. The name
   ends in `_orgs`, so a SIGHUP reloads it. It is a deny list and opens
   nothing. A change on a box is an enforcement flip.
3. **D227 item 9 has no trial-org classifier.** While
   `self_serve_signup_enabled` is true, a `tools:*` scope entry reads as off,
   as `compute_enabled` and `door_orgs` do. A new org then joins only by an
   owner act. This is fail-closed. The owner may overrule it.
4. **A disabled org.** A running step finishes (§8.1). `acquire_tool` refuses
   each new build and each new run. `reap_once` also removes an idle `tools`
   handle (no lease, lock free) when `tools_enabled` refuses its org. It does
   the same for compute.
5. **Which version runs.** The store read
   `packages_store.runnable_tool_files(db, member, package_id)` runs in one
   tenant session, in this order:
   1. The owner runs `apps.live_version`, as today.
   2. A member who is not the owner and who has their own active private
      install of the package (the repair pin) runs that version. The version
      needs `published_by` = the member, or `review_status` = `approved`.
      Owner answer q1a (SBX-12c, answer `f65387c5`, 2026-12-10): the pin
      then runs only while another active install still reaches the member,
      and only while its version is above that install's version. With no
      other install the pin reads as `not_found`. With an approved install
      at the same or a newer version, that install runs. The build notes of
      §12.12 hold the reading of "that install".
   3. Otherwise the widest active install that reaches the member
      (`resolve.read_installs` and `widest_per_app`). Its version must be
      `approved`. A share with people counts here.
   4. Anything else reads as `not_found`.

   A paused or archived package, and an install that is not active, give
   `paused` or `archived`. An unapproved version gives `not_approved`. The
   capability stays minted for the caller: a share shares code, never
   authority.
6. **The share switch (SBX-G7).** The setting `user_tool_share_orgs` is an
   allow list. A `*` entry is off while signup is on. Branches 2 and 3 of
   decision 5 need it. With the list empty, only the owner runs a tool, as
   today. The flip is SBX-G7, and the owner holds it.
7. **The approval at each scope.** A package whose live version holds `files`
   is a code package. For it, the group branch of
   `POST /packages/{id}/install` refuses a version that is not `approved` (409
   `approval_required`), and so does `POST /packages/{id}/share`. The org
   branch already needs an approved version. The read side of decision 5 is
   the real fence. The write side is for the member's screen.
8. **The pin** of an org or group install moves only through one route. It is
   the PKG-8b route, and the owner of the package uses it with
   `studio:publish`. For a code package the pin moves only to an approved
   version. Another holder approves it (PKG-Q10). That is the two-person rule.
   A move back to an earlier version waits for a later slice. `rollback` makes
   a new version, and an install stays on its approved one.
   **Amended 2026-12-07** (STU-CF-1a, owner "yes go" on epic 5541). The
   two-person rule has one exception. In the org install, the owner approves
   their own version, while `STUDIO_SELF_INSTALL_ORGS` holds the org. A tool
   version keeps the rule. A code version needs the same code flags as an
   approve by another holder. Then the group install and the share with
   people pass too, because the version is `approved`. A share outside the
   org still needs a second holder. `package_host.md` §6.2 holds the risk.
9. **Disable and revoke.** Disable is the J3 pause route over
   `pause_package`. SBX-6 fences only that a paused package or install refuses
   a step. Revoke is the PKG-8e uninstall of each non-private install, plus the
   pause. SBX-6 builds no archive writer.
10. **No second switch.** The unbuilt `user_tool_runs_enabled` of §8.3 is
    dropped. `user_tool_disabled_orgs=*` is the hot form of the same switch.
11. **What the approver reads.** The store read
    `tool_version_for_review(db, package_id, version, can_publish)` gives the
    five files, the scopes of `tool.json`, the `runtime.packages` and the last
    5 rows of `user_tool_runs` of the package. Only a `pending` version shows,
    and only `can_publish is True` passes. It adds no index: 5 rows are few, so
    measure first, as §12.1 decision 6 did.
12. **Audit.** Each act already writes `app_audit` through its own seam:
    publish, rollback, the review moves, install, share, unshare, pause,
    resume and uninstall. A run by a member who is not the owner writes its
    `user_tool_runs` row with the caller, `app_id` and version. SBX-6 adds
    only the fence SBX-F14.

#### The slices and their done-when

**SBX-6a (task 4799), the off switch.** Decisions 1 to 4. It edits a shared
seam, so the builder is Opus. Demo on the dev stack: list the org, send
SIGHUP, and the next `build_tool` answers off. An idle tools container goes at
the next reap.

1. `tools:*` parses, and an org in `user_tool_disabled_orgs` gets
   `tools_enabled` False. A `*` in the list disables a listed org. Test:
   `test_sandbox_scope_all_orgs.py::test_a_disabled_org_is_off`.
2. While signup is true, `tools:*` reads as off, and an explicit `tools:<org>`
   stays on. Test:
   `test_sandbox_scope_all_orgs.py::test_a_wildcard_is_off_while_signup_is_on`.
3. `acquire_tool` raises `SandboxRefused` for a disabled org before any docker
   call. Test:
   `test_sandbox_broker_tools.py::test_acquire_tool_refuses_a_disabled_org`.
4. `build_tool_open` and `_build_gate_open` are False for a disabled org.
   Tests in `test_user_tool_injection.py` and `test_user_tool_build.py`.
5. A source scan finds no scope call with `TOOLS_TARGET` outside
   `tools_enabled`. Test:
   `test_sandbox_scope_all_orgs.py::test_every_tools_caller_uses_the_one_gate`.
   This is the caller half of SBX-F24.
6. `reap_once` removes an idle tools handle of a disabled org, and keeps a
   locked one. Test:
   `test_sandbox_broker_tools.py::test_reap_drops_an_idle_tool_of_a_disabled_org`.
7. The setting reloads. `test_flag_reload.py` gets a row for its reader, and
   `test_flag_registry.py` stays green. `docs/flag_reload.md` names it.

**SBX-6b (task 4800), the run read seam.** Decisions 5 and 6. HIGH. SBX-12
level (b) waits for this seam. SBX-12 writes the repair version and the
private install, never SBX-6. The owner answered q1a (answer `f65387c5`,
2026-12-10), so SBX-12c changes the pin branch of this reader (§12.12
SBX-12c, D7). The change is built.

8. The owner runs `live_version`.
9. A member reached by an org or group install, or by a share, runs the
   installed version. It runs only when that version is `approved`. Otherwise
   the answer is `not_approved`.
10. A paused package or a paused install gives `paused`, and an archived
    package gives `archived`.
11. A member with their own private install of a package of another member
    runs that version, when `published_by` is that member.
12. A member that no install reaches, and a member of org B, get `not_found`.
13. With `user_tool_share_orgs` empty, branches 2 and 3 give `not_found`.
14. `_stored_tool` and `runnable_tool` call only `runnable_tool_files`, and
    `live_tool_files` has no caller left (a source scan).
15. The run row names the caller, and the capability names the caller.

Tests 8 to 13 are in `tests/unit/test_user_tool_review_r8.py`. Tests 14 and
15 are in `tests/unit/test_user_tool_review.py` (SBX-F13).

**SBX-6c (task 4801), the approval at each scope.** Decisions 7, 8 and 11.
HIGH.

16. A group install or a share with people of a code package with an
    unapproved live version gets 409 `approval_required`. It writes no install,
    no grant and no audit row.
17. A declarative package keeps the behaviour of today.
18. `tool_version_for_review` gives the files, the scopes, the packages and at
    most 5 runs of a `pending` version, to a holder only. Any other version,
    and a caller who is not a holder, get nothing (403 or 404 on the route).

Tests are in `test_user_tool_review.py`, and in `test_user_tool_review_r8.py`
for 16 and 18. `test_studio_package_install_r8.py` and
`test_package_promotion_r8.py` stay green.

**SBX-6d (task 4802), the approver screen and the audit fence.** The owner
sees the preview before the merge (D145).

19. `/studio/approvals` shows the five files, the scopes, the packages and the
    last runs of a pending tool version. Tests: `ApprovalDetail.test.ts` and
    `approvalsModel.test.ts`.
20. Each act on a tool package writes exactly one `app_audit` row with the
    actor, the package, the version and the op. The acts are request, approve,
    reject, install, share, unshare, pause, resume and uninstall. Test:
    `tests/unit/test_user_tool_audit.py` (SBX-F14, R8).

SBX-6d also writes `docs/agent_sandbox.md` (§9.3): how to turn one org off,
and how to read the log lines.

#### Files (re-verify at dispatch)

| Slice | Files |
|---|---|
| 6a | `sandbox_broker.py`, `acb_skills/user_tool_build.py`, `orchestrator/_tool_injection.py`, `acb_common/flag_registry.py`, `docs/flag_reload.md`, and the four test files of 1 to 7 |
| 6b | `gateway/studio/packages_store.py`, `acb_skills/user_tool_build.py`, `orchestrator/tool_gap_path.py`, `flag_registry.py`, `docs/flag_reload.md`, the two review tests |
| 6c | `gateway/routes/studio/packages.py` (the install and share branches, and one GET under `/approvals`), `packages_store.py`, `gateway/studio/user_tool_runs.py` |
| 6d | the `/studio/approvals` screen, `test_user_tool_audit.py`, `docs/agent_sandbox.md` |

#### Verification commands

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 1200 uv run pytest tests/unit/test_sandbox_scope_all_orgs.py \
  tests/unit/test_sandbox_broker_tools.py tests/unit/test_sandbox_broker_seam.py \
  tests/unit/test_user_tool_injection.py tests/unit/test_user_tool_build.py \
  tests/unit/test_flag_reload.py tests/unit/test_flag_registry.py -q
# SBX-6b and later. The R8 files report no skip.
timeout 1200 uv run pytest tests/unit/test_user_tool_review.py \
  tests/unit/test_user_tool_review_r8.py tests/unit/test_app_versions_files_r8.py \
  tests/unit/test_studio_package_approval_r8.py \
  tests/unit/test_studio_package_install_r8.py \
  tests/unit/test_package_promotion_r8.py tests/unit/test_studio_package_pause_r8.py \
  tests/unit/test_user_tool_audit.py -q
timeout 2400 uv run python scripts/affected_tests.py --run
# SBX-6d, in workbench/control_plane
npx tsc --noEmit && npx vitest run src/app/studio/approvals src/lib/studio
```

#### Fences

SBX-F24 is complete after 6a: the parser, the list, the wildcard and the
caller half. SBX-F13 binds after 6b and 6c. SBX-F14 binds after 6d. The new R8
files join the `--must-run` lists of `tests/fences.json`. A hermetic file stays out
of them: `test_deploy_pipeline.py` fails when a guard names a file that no R8
shard runs.

**Tenancy (R5, R6, R8).** Each read runs in `tenant_session(org)` with the org
and the member of the run binding, never a tool argument. The read across
members stays inside the bound org through RLS and the `organization_id`
filter of each table. No slice adds a migration, a table or a column.
Decisions 5, 7 and 11 each have an R8 test with two orgs and two members. An
index on `user_tool_runs (organization_id, app_id)` waits for a measurement.

---

### 12.8 SBX-20 — the build in the same turn, and its liveness

**Status:** 20a is built dark and merged (PR 3381, `ec133f690`, task 3981). 20b is built dark and merged (PR 3415, `30d9cb510`, task 3981). Its done-when 20 waits for task 4230. 20c is built dark on branch `sbx20c` (task 3981, owner call O4 answered 2026-12-02), not merged. The
spec audit of 2026-12-01 (Opus, task 3981) wrote this section. Each part ships
dark at Tier HIGH.

**Not in SBX-20:** repair (SBX-12), write scopes (SBX-5c2), metering (SBX-7),
the progress line and the member copy (SBX-21), any flip, any broker or
capability change, any migration.

#### The decisions

1. **The model starts the build.** The model calls `build_tool`. The hook of
   the no-match path cannot start it, because it has 8 s
   (`tool_packs.FIND_GAP_TIMEOUT_S`). With the inline flag on and `build_tool`
   in the request (a new `build_tool_in(live)`, as `run_tool_in`), the no-match
   sentence becomes `SAY_BUILD`. It tells the model to call `build_tool` now
   with the gap id, the read scopes, a brief and the inputs, and not to ask the
   member first. With the flag off, `SAY_NO_MATCH` stays as it is, byte for
   byte.
2. **The sub-run is the `build_tool` call.** It is not a delegated run and not
   a background task. `_chat_turn` refuses a delegated run. A delegated run has
   a cap of 900 s. Its `sub_agent_*` events add a step row that names an agent,
   which breaks D233 point 4. A new tool would take a place under the cap of
   110 tools.
3. **The card rule.** Inline means `inline_on(org)` is true and
   `session_is_marked()` is false. Inline: no `request_confirmation`. The
   cleaned scopes of the call are the approved set, and `check_package` holds
   the package to them. A marked session, or the flag off: the card of §12.4
   decision 12, unchanged. `no_egress` does not cover a marked session, because
   the gate does not read the mark and a top-level turn binds `no_egress=False`.
   So `build_tool` reads the mark itself, and SBX-F27 scans that gate.
4. **Image only.** `start_build(..., image_only=False)` and a field of
   `ToolBuild`. With `image_only`, `_check_files` refuses a lock that is not
   empty, with the fixed code `package_lock_not_empty`. So the PyPI grant never
   happens, and no path grants a `web:` host. The session text takes a
   parameter ("leave requirements.lock empty") and does not fork.
5. **Liveness (20a).** `_is_hold_beat` takes a closed set:
   `answer_check.held` and `user_tool.held`. `progress_notice.hold_alive(max_s)`
   puts one beat each 60 s while `build_tool` or `run_tool` runs. It stops on
   every exit path, and after `max_s`: the step budgets plus 120 s. So a stuck
   await trips the idle watchdog again. Both tools join the long-running list
   of the Tier 2 shim, and their own deadlines bound them.
6. **The failure row (20b).** It is written in inline mode only, at each
   `build_failed` end: start fault, rounds, first run, persist refusal. The
   call is `record_tool_failure(exc, source="chat_tool",
   error_code="exception", tool="build_tool", kind="user_tool",
   surface="chat", ...)`. `exc` is a new `UserToolBuildFailed`, raised and
   caught inside `build_tool`. It needs no migration and no new code in
   `ERROR_CODES`. `chat_tool` is the source, because `tool_failure_log.md`
   keeps `sandbox` for the reports of TOF-2g. The reason stays in
   `user_tool_runs.error_class` and in the gap row. A busy box, a refusal and
   a Stop write no failure row. `TOOL_FAILURE_LOG_ORGS` still gates the write.
7. **Model texts (inline only).** `SAVED_INLINE`: answer from the result, and
   do not describe the build. `FAILED_INLINE`: answer the parts you can, and
   say plainly which part you could not do. `NOT_STARTED_INLINE`: the same, for
   a busy box. The member copy and the ban on the word "sandbox" belong to
   SBX-21.
8. **One inline build for each run.** The key is (org, run) in a bounded process
   set (4096 keys, oldest first), as `_OPEN_GAPS`. It holds for the life of the
   process. A busy box gives the build back, and a second call gets
   `INLINE_USED`. This bounds the spend that nothing meters until SBX-7.
9. **The flag.** `USER_TOOL_INLINE_ORGS` (`user_tool_inline_orgs`, default
   empty) has one reader, `user_tool_build.inline_on(org)`. It reads the bound
   tenant only, reloads on SIGHUP and fails closed. It opens nothing alone:
   `build_tool_open` still needs its switches, and `tools_enabled` (§12.7)
   still decides. The flag must not turn on before SBX-21 merges. SBX-21 uses
   the same flag. `DEV_UP_TOOL_BUILD=1` sets it for the demo org.
10. **A lost stream and a busy box.** The run is detached, and the client
    attaches again (`chat_run_continuity.md` §4.10). The real risk is the timers
    of the server, which decision 5 closes. A busy box raises `SandboxBusy`.
    `NOT_STARTED_INLINE` goes out, and the gap stays `no_match`.
11. **Unchanged:** the 30-minute gap rule, persist after the first good run
    (§6.5), the approval of §8, and a Stop that moves the gap to `build_failed`.
12. **Writes.** SBX-20 is read-only. Since SBX-5c2b, a call that asks for a write
    scope takes the card path, even with the flag on.

**Owner decisions that do not block the dark build:** (O1) at the flip, must
SBX-7 metering or a daily cap land first? A silent build spends model tokens and
shows no estimate. (O2) With B3 of SBX-5c2: may an inline build take write
scopes with no card? The recommendation is no, and SBX-5c2b builds it: the
rule of `inline` holds `not writes`. (O3) Confirm the three agent
defaults of §0d.

#### The slices and their done-when

**SBX-20a (task 3981, merged dark, PR 3381, `ec133f690`).** The tests are in
`tests/unit/test_long_tool_liveness.py`.

1. `test_beats_keep_a_long_tool_alive`: a quiet `build_tool` call past the idle
   limit does not trip the watchdog.
2. `test_a_beat_is_never_relayed_or_kept`. `test_crm_answer_check_executor.py`
   still passes.
3. `test_the_beat_stops_with_the_call[ok|fail|cancel]` for both tools.
4. `test_the_shim_does_not_cut_a_user_tool_call`.
5. `test_the_beat_stops_at_its_ceiling`, and the ceiling covers the budgets.

**SBX-20b (merged dark, PR 3415).** Tests are in `tests/unit/test_user_tool_inline_build.py`
(SBX-F27) unless a file is named.

6. Flag off: the build shows its card (`test_flag_off_changes_nothing`). With
   `build_tool` in the request, the no-match answer is `SAY_BUILD_CARD`, which
   names `build_tool` and the card. Without `build_tool`, it is `SAY_NO_MATCH`.
   Task 5530 set both texts (§12.4 decision 12). The SBX-F8 cases of
   `test_tool_gap_detection.py` still pass.
7. `test_inline_build_shows_no_card`.
8. `test_a_marked_session_shows_the_build_card`.
9. `test_inline_refuses_a_package_lock`.
10. `test_inline_build_grants_only_the_door`, with a `sandbox_docker` half.
11. `test_inline_keeps_the_gap_rules`.
12. `test_inline_build_answers_in_the_same_call`, with a docker half.
13. `test_inline_failure_writes_both_rows[smoke|first_run|persist]`, and the R8
    case `test_failure_store_r8.py::test_an_inline_build_failure_lands_under_the_tenant`.
14. `test_inline_busy_leaves_the_gap_open`.
15. `test_one_inline_build_per_run`.
16. `test_a_stop_during_an_inline_build`.
17. `test_inline_flag_reader`, and the entry in `test_flag_reload.py`.
18. `test_dev_up.py`: the switch sets the flag for the demo org only.
19. `test_user_tool_injection.py::test_the_cap_keeps_both_tools_with_seamless_on`.
    It guards code that already exists, and it fails if the tool cap drops to
    110.
20. The demo on the dev stack, with captures on task 3981. It waits for task
    4230 (a model key on a dev stack).

**SBX-20c (built dark, branch `sbx20c`), owner call O4.** The review of SBX-20b found a gap in
"keep the card for outside content" (answer `8c7fc3a3`). The session mark covers
the answers of the email assistant, notes, people and some tools. It does not
cover a web page (`fetch_page` frames its text) or an MCP result (`_maf_mcp`
frames it). So a chat that read an injected page can still build with no card.
The build gives no new read access, because the door reads as the member, but
the model code that an injection steered is kept as a private tool. The
recommended fix, which the owner confirms on task 3981: a run-scoped mark, set
by `fetch_page`, by the framing of MCP results and by an untrusted spill page,
and read by the inline gate beside the session mark. Do not hook
`UntrustedFrame.wrap`, because the CRM, people and home tools frame member data
too, and inline would turn off for most CRM turns. The flag
`USER_TOOL_INLINE_ORGS` must not turn on before SBX-20c (or the owner's other
answer) and SBX-21 (§12.11).

**The owner answer (2026-12-02 05:31 UTC, answer `cf77359e`, `run_flag`):**
"Mark the run when it reads outside text". SBX-20c builds that option only.

- **The store.** `egress.mark_run_outside_text()` and
  `egress.run_read_outside_text()`. The key is the bound tenant and the bound
  `run_id` of the artifact context, never an argument (R5). The store is
  `egress._RunMarks`, a process map of at most `RUN_MARK_MAX` (65536) runs.
  No Redis stands behind it. A mark older than `RUN_MARK_TTL_S` (24 hours)
  goes first, because its run ended. An eviction of a younger mark reads
  each unknown run as marked until that mark ages out. A read fault reads as
  marked. The risk that stays is availability, not safety. After such an
  eviction, no inline build in that process skips the card for up to 24
  hours. That needs 65536 marked runs in one process in one day.
- **ONE seam, fail closed (repair round 2).** The first two rounds marked
  the run route by route, and each verify found more routes. So no route
  marks the run now. `_tool_injection._apply_run_mark` runs in
  `_inject_agent_tools` after the dry-run step, on each run path (stream,
  batch and sub-run). It puts `egress.MarkRunOnToolCall` first in the `middleware` list of a
  per-run copy of each native agent. Each tool call of the run passes it.
  It marks the run before the call runs, unless `egress.run_clear_call` is
  true. That is true only when all three hold:
  - The tool name is on the clear list below.
  - The tool object is the platform's own (`egress._platform_owned`). So a
    tool of another repo that borrows the name marks.
  - The tool is no MCP tool, and the live tool list holds no MCP tool.
  A new tool is not on the list, so its call marks the run. A fault in the
  check marks the run.
- **The clear tools.** Each answers with the platform's fixed text or the
  organization's own records, and nothing else. A tool that a reviewer is
  not sure of stays off. `test_the_clear_list_is_the_spec_list` fails when
  `egress.RUN_CLEAR_TOOLS` and this list differ.
  - `find_tools`: the catalog and the pack rules come from `tool_packs`.
    The gap text is fixed. A `pkg:` line names a saved tool of the member.
    A found MCP tool joins the live list, so the next call marks.
  - `load_skill_tools`: the catalog and the rules of a pack, from
    `tool_packs`. A loaded MCP tool marks the next call, as above.
  - `build_tool`: fixed texts and the result of the new tool. The tool runs
    with no network and reads `crm:read` and `projects:read` only.
  - `run_tool`: the result of a saved tool of the member, with the same
    sandbox and the same two read scopes.
  - `load_design_system`: the file `design.md` of the platform.
  - `load_artifact_kit`: the file `artifact_kit.json` of the platform.
- **The text with no tool call.** The model reads an MCP server's
  instructions and tool descriptions, and the text of an API template that
  is not T1, in its context. `_maf_mcp.attach_mcp_tools` and
  `api_tools.attach` call `egress.flag_outside_text`. That sets `outside` on
  the seam of the run, so each call of that run marks. An agent that holds
  an MCP server when the seam attaches gets `outside` too. The flag goes on
  the seam, because the run id is not bound yet when these steps run.
- **The reader fails closed.** `run_read_outside_text` reads True on a
  frame that the seam did not vouch for (`egress._seam_vouched`). That is a
  Copilot agent, an agent where the seam did not attach, or a direct call.
  So `build_tool` there shows the card.
- **The reader.** `build_tool` reads
  `marked = egress.run_read_outside_text() or await egress.session_is_marked()`.
  A marked run gets the card of decision 12.
- **What the seam costs.** An inline build skips the card only in a run
  whose earlier calls were all clear tools. A turn that reads the CRM, a
  project, the web, mail or a delegated agent before `build_tool` shows the
  card. The inline path stays open for the build flow itself: `find_tools`
  gives the gap, then `build_tool` builds, and `run_tool` runs it later.
  A run with an MCP server, or an API connection that is not T1, always
  shows the card. A Copilot agent always shows the card.
- **Limits that stay.** `call_agent_background` gives its answer to a later
  run. A later turn is a new run, so the history of a turn that read a page
  does not mark it. That follows the owner answer `run_flag`, which keys the
  mark on the run. A pasted part of the member's message reaches the model
  with no tool call, so it does not mark the run. A resumed card runs its
  stored call outside the seam, and only a first-party write can be that call
  (`is_card_write_tool`).
- **The card text does not change.** The line "This request came after content
  from outside your organization" shows for a marked session only. The run mark
  picks card or inline, and nothing else. Done-when 30:
  `test_the_run_mark_adds_no_line_to_the_card`.
- **No migration, no flag, no table.** The mark is read only by the inline
  gate, so with `USER_TOOL_INLINE_ORGS` empty no answer and no card change.
  The seam has no flag of its own. With the flag empty it still runs on each
  native run, and it still keeps each marked run in the process map. Each
  move of the closed window logs `egress.run_mark_store_closed`, with the
  bound and the seconds that the inline path stays closed.

**SBX-20c done-when.** The tests are in `tests/unit/test_user_tool_inline_build.py`
(SBX-F27) unless a file is named.

21. `test_a_tool_call_marks_the_run_unless_the_tool_is_clear`: a real MAF
    turn calls one tool, then the real `build_tool`. The routes of the
    verify (`search_company`, `github_search`, `github_repo_search`,
    `run_workflow`, `get_workflow_run`), `web_search`, `fetch_page`, a CRM
    read and a new tool show the card. `find_tools` and
    `load_design_system` do not.
22. `test_the_run_mark_holds_for_its_own_run_only`: another run, another
    tenant and a frame with no run leave the run clear.
23. `test_a_member_data_frame_does_not_mark_the_run`: `UntrustedFrame.wrap`
    is not hooked.
24. `test_the_run_mark_read_fails_closed`,
    `test_a_call_that_no_seam_saw_shows_the_card` and
    `test_a_fault_in_the_clear_check_marks_the_run`. The scan
    `test_only_an_unmarked_inline_build_skips_the_card` reads both marks.
25. `test_a_clear_name_needs_the_platform_object`.
26. `test_server_text_in_the_context_marks_the_run[live_mcp|flag|own_mcp]`,
    `test_an_api_template_that_is_not_t1_flags_the_seam` and
    `test_a_real_mcp_server_attach_flags_the_seam`.
27. `test_the_clear_list_is_the_spec_list`.
28. `test_user_tool_injection.py::test_the_real_run_carries_the_seam_and_its_clear_tools_are_owned`:
    the real pack step and injection of the orchestrator put the seam first,
    and each clear tool of the run is the platform's own object.
29. `test_an_eviction_of_a_live_run_mark_fails_closed`.

#### Files, order and seams

- 20b edits `user_tool_build.py`, `tool_gap_path.py`, `flag_registry.py`,
  `docs/flag_reload.md`, `scripts/dev_up.sh` and the tests above. It also
  edits `test_user_tool_build.py`: the engine scan SBX-F12 lets
  `tool_gap_path.py` import `inline_on` and nothing else. `env_guard.py` needs
  no edit, because the prefix `USER_TOOL_` covers the flag. The new test file
  stays out of `tests/fences.json`, which lists R8 suites only. It touches no migration, no broker, no capability and no door.
- **Order:** SBX-20a, SBX-20b, SBX-21, the owner flip. Then SBX-5c2, after B3
  and rebased on 20b: both edit `build_tool`, `_card` and `check_package`.
  SBX-21 and STL-7 both edit the step rows, so they must not run together.
- **Seams that the Studio coding engine shares (task 4790):** `start_build`
  gets `image_only=False`. `_check_files` gets the lock rule, under
  `image_only` only. `_SESSION_INSTRUCTIONS` gets a parameter, not a copy. The
  beat of `executor.py` works for any long tool. A slice of the engine that
  edits the session text or `check_package` cites decisions 3 and 4.

#### Verification commands

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest tests/unit/test_user_tool_inline_build.py \
  tests/unit/test_long_tool_liveness.py tests/unit/test_user_tool_build.py \
  tests/unit/test_tool_gap_detection.py tests/unit/test_user_tool_injection.py \
  tests/unit/test_progress_notice.py tests/unit/test_crm_answer_check_executor.py \
  tests/unit/test_failure_store_r8.py tests/unit/test_flag_reload.py \
  tests/unit/test_dev_up.py -q -rs
timeout 1800 uv run pytest tests/unit/test_user_tool_inline_build.py \
  tests/unit/test_user_tool_build.py -q -rs -m sandbox_docker
```

**Tenancy (R5, R6, R8).** No table, no migration, no connection site. The org,
the member, the thread and the run come from the binding. The flag reader takes
the bound tenant. The failure row takes `current_tenant()`.

---

### 12.9 SBX-7 — the metering of sandbox time

**Status:** SBX-7a is built dark and merged (PR 3576, task 3806). SBX-7b is
merged dark (PR 3615, `97064485e1`). SBX-7c (task 5511) adds the mode
`included`: decision 9 as the owner amended it. It merged dark (PR 3964,
`d0e5149597`, 2026-12-07). The estimate on the build card and SBX-7d are
not built.

The spec audit of 2026-12-01
(Opus, task 3806) wrote this section. The owner confirmed decision 1 (the
credential) and decision 8 (the admit always checks the cap) on 2026-12-02
(answer `bcbb9df8`, "confirm_both"). The build ships dark and sets no price.
Tier HIGH: money and credits.

**Why §10 changes.** `POST /usage/record` takes only the Internal token of the
Router, and `customer_console/auth.py` says the metered party must not report
its own usage. The spend gate `credits.decide_spend` is in the Console, and the
gateway has no door to it. So two new Console routes replace the plan of §10.

**Owner acts that the build never does.** O-a: set the price (SBX-G6) with a
row in `tier_rate_card`. Beta "free" is a row with `pricing_mode='absorbed'`,
and the owner inserts it. O-b: mint the production key with the capability
`sandbox_meter` only. O-c: put the secret in the `.env` of the gateway box
(`env-write`). O-d: confirm decision 8.

#### The decisions

1. **The credential.** A new capability `SANDBOX_METER_CAPABILITY =
   "sandbox_meter"` in `auth.py`, enforced by `deployment_or_operator`. It goes
   on its own deployment key. The Internal token and the `serve` key do not
   serve: a sandbox must not spend tokens. The gateway setting is
   `customer_console_sandbox_key`, default empty.
2. **Two routes in the Console.** `POST /sandbox/steps/admit` takes the member,
   the proof of the member, `kind` (`build`, `run` or `compute`), `run_id` and
   `budget_s`. The Console derives the org as
   `organization_from_key_or_deployment` does, reads the card
   `(tier-sandbox, sandbox)`, checks the balance with `decide_spend`, places a
   hold, and returns `request_id`, `organization_id` and the hold.
   `POST /sandbox/steps/record` takes `request_id`, the member, `kind`,
   `seconds` (an integer, 0 or more, clamped to `budget_s` plus 60) and
   `outcome`. The Console prices the step from the card, calls
   `store.record_usage` with `task='sandbox'` and `unit='seconds'`, and returns
   `billed_credits`. The gateway sends no credits. It compares the returned org
   with its bound org, and refuses the step on a mismatch. ⚠️ The Console org
   id is NOT the tenant org id. The Console `organization_id` is a UUID of the
   Console database, and the tenant database never stores it. So the gateway
   compares `organization_slug`, the join key of the two planes (CP-2b, tenant
   migration 177). 🔴 The `sandbox_meter` key stays in the gateway process.
   It must never reach a sandbox container or the broker (slice 7b). A step
   that could read the key could admit and record its own steps.
3. **A missing price fails closed.** With no card in effect, or a card that is
   `unpriced`, the admit answers 409 `sandbox_unpriced`. It places no hold and
   writes no row. An `absorbed` card admits the step and bills 0. A `priced`
   card draws credits. No agent writes a rate row, and that includes 0.
4. **The unit** is the wall seconds of one container lease, rounded up. Each
   target has fixed limits. No backend measures CPU time, so vCPU-seconds wait
   for slice 7d.
5. **One step is one lease, and one helper writes the rows.**
   `packages/acb_skills/acb_skills/sandbox_meter.py` has
   `async with metered_step(kind, budget_s)`. It admits before the acquire. It
   records in a `finally` after the release, also on a cancel. Its call sites
   are `start_build` (one row for the whole build), `start_run` and
   `compute_run` (one row for each call). The broker holds no Console call.
6. **Idempotency.** The gateway makes `request_id = "sbx-<kind>-<uuid4>"` once,
   at the admit. A record tries 3 times, and a retry reuses the id, so
   `ON CONFLICT` draws once. A lost record leaves the hold, and
   `sweep_orphan_holds` repairs it. `billed_credits` goes into
   `user_tool_runs.credits` through a new parameter of `record_run`.
7. **The chat text** is fixed and never comes from the model. Cap: "The sandbox
   did not start. Your organization has no AI credits left. An admin can add
   credits in Billing." No price: "The sandbox is not priced yet, so nothing
   ran." Console down or no key: "The sandbox could not check credits, so
   nothing ran. Try again later."
   **Amended by task 6028 (2026-12-11):** each text says what happened and
   what to do next. A short fault says "Try once more in a minute. If it fails
   again, an admin can contact support." An unset key, the mode `off` and a
   refusal of the Console say that another try gives the same answer. A run
   with no signed-in member says so. The gateway reads the slug once more
   after a database fault. It asks the admit once more only when no connection
   opened, so one step never holds credits twice.
8. **The hard cap** (owner confirmation due). The recommendation: the admit
   checks the balance and the run ceiling always, with `decide_spend` and
   `decide_run_ceiling`, also while `CUSTOMER_CONSOLE_SPEND_GATE` is off. The
   path is new and dark, so no live customer loses service.
9. **Dark and fail closed.** The setting `sandbox_meter_mode` is `off`, `on`
   or `included`, default `off`. Any other value reads as `off`. With `on`, no
   answer, no key and a 5xx refuse the step. In production, `off` refuses every
   step, as `_compute_production_guard` does.
   **Amended by the owner on 2026-12-06 (task 5511):** "sandbox is part of
   everyones subscription. only the AI usage is mirrored". So the third mode
   `included` runs each step in every env. It calls no Console, does no admit
   and no record, and needs no `customer_console_sandbox_key`. Each step writes
   one log line `sandbox.meter.included`, with the org, the kind, the seconds
   and the outcome, also on a fault or a cancel. The old rule "production
   never runs an unmetered step" holds only for the modes `off` and `on`.
   The local caps bind in `included`:
   - `compute` keeps its daily caps in tenant Redis: 1,000 runs for each org
     and 300 for each member (`compute_run.DAILY_ORG_CAP`,
     `DAILY_MEMBER_CAP`). `COMPUTE_RUN_ORGS` and the box caps
     `compute_max_per_org` and `compute_max_total` also bind.
   - `build` and `run` have no daily cap. They stay dark behind their own
     gates: `tools:<org>` in `MAF_CODING_SCOPE` (`tools_enabled`),
     `user_tool_disabled_orgs` and `SANDBOX_EGRESS_ENABLED`. When open, the
     concurrent caps bind: `user_tool_max_per_org` (1) and
     `user_tool_max_total` (1), inside `sandbox_max_per_org` (2) and
     `sandbox_max_total` (4). Each build has at most `MAX_ROUNDS` (3) smoke
     rounds and `user_tool_step_seconds_build` (600 s). Each run has
     `RUN_BUDGET_S` (900 s). An inline build happens once for each chat run.
10. **One Console migration,** `039_sandbox_task.sql`, expand only, with
    `ON CONFLICT DO NOTHING`. It inserts the task `sandbox` (unit `seconds`) and
    the hidden tier `tier-sandbox`. It inserts no rate row, as `033_decide_task`
    did. It also creates the table `sandbox_step`, one row for each admitted
    step (review of 2026-12-04). The next free number is taken at build time (R1). The tenant database
    needs no migration, because `user_tool_runs.credits` exists. Slice 7a checks
    that `unbound_capabilities` and `unserved_bindings` do not flag `sandbox`.
11. **Refusal rows.** A cap refusal writes a `usage_event` with
    `refusal_reason='insufficient_credits'` and billed 0. An unpriced refusal
    writes only the log line. So no CHECK changes.
12. **Log lines (§9.1):** `sandbox.meter.admit`, `sandbox.meter.record` and
    `sandbox.meter.refused`, with the org, the kind, the seconds, the outcome and
    the reason. They hold no code, no output and no token.

#### The slices and their done-when

**SBX-7a (the Console half, first).** Migration 039, the capability, the two
routes, the pricing and the refusals. It sets no price. Tests are in
`tests/unit/test_customer_console_sandbox_meter.py` (R8, real database).

**What the SBX-7a build decided (2026-12-02).** The decisions above did not
say these points. The build read each one from the code.

- **The org id.** The Console `organization_id` is a UUID of the Console
  database. The tenant database never stores it, and the join key of the two
  planes is the slug (CP-2b, tenant migration 177). So the two ids are not
  equal, and decision 2's check cannot compare them. Both doors also return
  `organization_slug`. SBX-7b compares the slug with its bound org.
- **The member and the proof** are the headers `X-CC-Member` and
  `X-CC-Member-Proven`, as on the Router door. One helper,
  `auth._caller_for_member`, holds the derivation for the admit and the
  Router door. The record takes the org from the hold.
- **The Console mints `request_id`** at the admit, as `sbx-<kind>-<uuid4>`.
  The record takes only that shape back, and its `kind` must match.
- **The hold** is the price of `budget_s` plus 60 seconds. The record keeps
  no copy of `budget_s`. It caps the bill at the hold of the same
  `request_id`, and that is the clamp of decision 2. An absorbed card holds
  zero and writes no ledger row.
- **The step row decides the record** (review of 2026-12-04). The admit
  writes one `sandbox_step` row in the transaction of the hold: the
  `request_id` (the primary key), the org, the box of the key, the proven
  member, the run, the kind and `budget_s`. The record reads the org, the run
  and the member from that row (`store.sandbox_step`). It applies no
  lifecycle gate and no app seat gate again. So a suspend after the admit
  cannot make the step free. A member who moves to another org still bills
  the org of the admit.
- **A record is refused unless the step row matches.** With no row, with a
  key of another box, or with a member who is not the admit's member, the
  record answers 409 `sandbox_no_admit` and writes nothing. The three cases
  share one answer, so it reads out nothing about another box. Reason for
  the no-row case: decision 5 admits each step before its lease, so a record
  with no admit is a fault or a forged id. It has no org to bill, and no cap
  check stands behind it, so a bill would break D19.3.
- **The hold lives as long as the step** (D19.3, review of 2026-12-04). The
  sweeper frees a Router hold after 1,800 seconds. A sandbox hold (ref
  `sbx-<kind>-`) waits `SANDBOX_HOLD_SWEEP_OLDER_THAN_SECONDS`: the queue
  limit (1,800 s), the budget limit (3,600 s), the slack (60 s) and 600 s for
  the record's retries. 🔴 The queue limit is a contract for slice 7b:
  `metered_step` stops the wait for a container after
  `SANDBOX_MAX_QUEUE_S`, and records the step with 0 seconds.
- **A late record never overdraws.** The record gives the hold back itself,
  before the draw. `store.release_hold` answers zero when an earlier release
  closed the hold. The unique index on the release makes a concurrent sweep
  wait or win cleanly, so the record never acts on a stale read. When the
  sweeper won, the bill is no more than the balance, read under the lock of
  the org row. The line `sandbox.meter.late_record` reports it.
- **The log lines carry their fields in the text,** as `key=value`. The
  Console sets no log handler, so Python prints a WARNING line as its bare
  message. `sandbox.meter.refused`, `sandbox.meter.late_record` and
  `sandbox.meter.unpriced_record` are WARNING and reach the journal.
  `sandbox.meter.admit` and `sandbox.meter.record` are INFO. Under plain
  uvicorn they reach no journal, as every INFO line of the Console. The step
  row and the usage row are the durable record of each admit and record.
- **`budget_s`** is a strict integer from 1 to 3,600. `seconds` is a strict
  integer from 0 to 3,660. A value outside the range is 422.
- **`run_id`** is optional on the admit, and the record body has no
  `run_id`. The record writes the admit's run to the usage row, so a step
  counts toward the run ceiling of the run that the admit checked.
- **`outcome`** is a short lower-case word. It goes to the log line only,
  because `usage_event` has no column for it.
- **The refusal rows.** Three refusals write one refusal row each: the 402 of
  the balance gate, the 402 of the hold and the 403 of the run ceiling. They
  go through `_raise_spend_refusal`, as on the Router.
- **An absorbed card still checks the cap** (decision 8). So the admit
  refuses a trial org with no credits, also with a free beta card. The owner
  must know this before O-a.
- **A card in a unit other than `seconds`** counts as unpriced, so the admit
  answers 409.
- **A price withdrawn after the admit** bills 0 at the record, with the log
  line `sandbox.meter.unpriced_record`.

1. The admit answers 409 with no card, or an `unpriced` card. It places no hold
   and writes no row.
2. With an `absorbed` card, the record writes one `usage_event` (task
   `sandbox`, unit `seconds`, billed 0) and draws no credits.
3. With a `priced` card, billed equals `floor_charge(ceil(s) × rate)`. One
   ledger draw happens, and the hold goes in the same transaction. A replay of
   the same `request_id` draws nothing.
4. A negative or oversize `seconds` answers 422. A key without `sandbox_meter`
   answers 403. The Internal token and an org key answer 401. A member with no
   org answers 403.
5. A balance below the grace answers 402, with a refusal row.
6. Migration 039 seeds the task and a hidden tier, and no rate row
   (`test_customer_console_sql.py`).

**SBX-7b (the gateway half).** The setting and client, `metered_step` at the
three call sites, the `credits` column, the texts, the mode and its production
guard. Tests: `tests/unit/test_sandbox_metering.py` (SBX-F16).

7. With the meter on and no price, `start_build`, `start_run` and `compute_run`
   never call `acquire_tool` or `run_compute`. An org at its cap is refused.
   Each step end posts one record, also on a cancel or a fault. An unset key or a
   Console fault refuses. An org mismatch refuses. In production, mode `off`
   refuses. A source scan proves that every call of `acquire_tool` and
   `run_compute` is inside `metered_step`.
8. `user_tool_runs.credits` holds the billed value on the build and run rows
   (`test_user_tool_build.py`, `test_user_tool_registry.py`, R8).

**What the SBX-7b build decided (2026-12-04).** The decisions above did not
say these points. The build read each one from the code and from the doors
of SBX-7a.

- **The client** is two functions in `acb_auth/console_resolve.py`:
  `sandbox_admit_on_console` and `sandbox_record_on_console`. They use the
  one transport `_post_deployment_door`. That transport now takes a key,
  the member headers and a timeout of 10 s. The setting
  `customer_console_sandbox_key` has one reader, `sandbox_meter_credential`.
- **The member** is the proven member of the run
  (`write_artifact._verified_member`). An unproven member refuses the step
  with no request. The meter checks it, and the client checks it again.
- **The bound slug** comes from the tenant `organization` row, through
  `tenant_session`. A slug that the step cannot read refuses the step.
- **The admit answers.** A 402 gives the cap text. A 409
  `sandbox_unpriced` gives the no-price text. Each other answer gives the
  third text. Examples are a 403 of the run ceiling, a 409 for a member of
  two orgs, and a 422. The admit has no retry, because a retry places a
  second hold.
- **The record** tries 3 times on a 5xx or a transport fault, with one
  `request_id`. A 409 `sandbox_no_admit` or a 422 stops at once. A record
  that fails leaves the hold, and the Console sweeper frees it.
- **An org mismatch** posts a record of 0 seconds with the outcome
  `org_mismatch`, then refuses. So the hold of the other org goes back at
  once.
- **The lease.** For a build and a run, the clock starts when
  `acquire_tool` returns, and stops after `release_tool`. The wait for the
  container is not billed. The wait stops after 1,800 s and records 0
  seconds. The chat then gets a fourth fixed text: "The sandbox did not
  start in time, so nothing ran. Try again later." For `compute_run`, the
  whole `run_compute` call is the lease. A refusal of the broker records 0
  seconds.
- **The budgets.** A build holds `user_tool_step_seconds_build`, plus 30 s
  of held-card grace, plus the first run of 900 s. That is 1,530 s by
  default. A run holds 900 s. A compute call holds its timeout plus 30 s.
  The meter rounds the seconds up. They never pass the budget plus 60 s.
- **The outcome word** is `ok`, `fault`, `cancelled`, `refused`,
  `queue_timeout` or `org_mismatch`.
- **The rows.** With the meter on, the build row is written after the
  record, with the credits. The `run` row of a stored run waits
  (`ToolBuild.hold_rows`), and is written after the record. The first run
  inside a build keeps `credits` NULL, because the build row holds the bill
  of the whole lease. With the meter off, the rows and their order do not
  change.
- **The tests.** The suite runs as production. So the autouse fixture
  `_the_sandbox_meter_reads_dev` in `tests/conftest.py` lets the older
  sandbox tests run with the meter off. A test that proves the production
  refusal carries the marker `sandbox_meter_guard`.

**The estimate on the build card** waits for O-a. This section first
named it SBX-7c. The board now gives that id to task 5511, the mode
`included`. **SBX-7d**
(vCPU-seconds) waits for a backend that measures CPU time.

#### Files and verification

- Console: `customer_console/auth.py`, `customer_console/main.py`, a helper in
  `customer_console/credits.py` if needed, `infra/customer_console/039_sandbox_task.sql`.
  `customer_console.md` owns the two routes.
- Gateway and skills: `acb_common/settings.py`, `acb_skills/sandbox_meter.py`,
  `user_tool_build.py`, `compute_run.py`, `gateway/studio/user_tool_runs.py`.

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest tests/unit/test_customer_console_sandbox_meter.py \
  tests/unit/test_sandbox_metering.py tests/unit/test_customer_console_credits.py \
  tests/unit/test_customer_console_router.py tests/unit/test_customer_console_sql.py \
  tests/unit/test_user_tool_build.py tests/unit/test_compute_run.py -q
```

**Tenancy (R5, R6, R8).** The Console tables are global, and each row carries
`organization_id`, as `usage_event` does. The gateway takes the org from the run
binding only. The migration is expand only. Each fence is red before the change.

---

### 12.10 SBX-15b — the tools target on the remote Docker backend

**Status:** 🔨 SBX-15b1 BUILT dark (task 4850, PR 3418, 2026-12-02). SBX-15b2
BUILT dark (task 4851, 2026-12-04, branch `sbx15b2`): D3 and D4, done-when 10
to 15, fence SBX-F33. The door step of done-when 15 is not proven on the build
PC. Its firewall drops the bridge to the host, and `main` fails the same way.
SBX-15b3 is a lane step.

The spec audit of 2026-12-01 (Opus, task 3817) wrote this section. The build crosses no gate: it runs against a second local daemon.
Tier HIGH (isolation). SBX-15b starts after SBX-6a (PR 3380) merges, because
both edit `acquire_tool` in `sandbox_broker.py`.

**Scope:** the build, the smoke test and the run of the `tools` target on
`docker-remote`, under the org lock, dark. **Non-goals:** egress for
`code_task` and `app_builder` on the remote backend (the card of WS-43g2b keeps
its refusal), the firewall in CI (WS-43g3), e2b (SBX-10), any box act, and any
production value of a cap. SBX-15b owns "egress on docker-remote" for the tools
target only, and `maf_coding_engine.md` names it as the owner.

**Owner and lane steps that no agent does:** SBX-G10 (the private link, and one
port from the box to the door of the gateway), SBX-G11, WS43-G1 (BH-3, which
binds rung 6e with no waiver, §4.6), WS43-G2 (the image on the box), WS43-G4 and
WS43-G5, and SBX-G1 (the tools flip).

#### What breaks if a builder only adds `tools` to `REMOTE_TARGETS`

- **F1, data exposure.** `_push` and `_pull` copy `handle.workspace`, the
  working dir of the member. A remote tools container would get it, and that
  breaks §12.4 decision 2.
- **F2.** The layout differs. Tools see `/workspace/.run` and `/workspace/outputs`.
- **F3.** Egress is refused on the remote backend in three places (`_check_run_inputs`,
  `_start`, `grant_egress`). A tools smoke test needs the door grant.
- **F4.** The proxy has two host bind mounts, and a remote daemon cannot see them.
- **F5.** The proxy has no org label. `_remote_org_admit` reads it as another org
  and refuses every start.
- **F6.** `acquire_tool` calls `_reusable` and `_claim` with no `remote=` flag, so
  each acquire restarts the idle container.
- **F7.** `_preflight` checks the working dir and not `tool_data`.
- **F8.** Tools have no production guard. A local `runc` backend would run tools
  on the gateway box, and only the scope would stop it.
- **F9.** Egress networks that leak on the remote daemon are never reaped.
- **F10.** Each grant and each revoke restarts the container, so its tmpfs
  dies. `site/` (up to 300 MB) must go to the host and back.

#### The decisions

- **D1, how files travel.** One copy seam. A fixed layout table, in code and per
  target, goes into `write_push_archive` and `apply_pull_archive`. The `code_task`
  entry is the identity map. The tools entry maps `tool_data` to `.run/` and
  `outputs/` to `outputs/`. The host `tool_data` stays the one copy of record. The
  broker pushes before each exec and pulls after it, through `_exec_locked`. A
  pull drops any name outside the layout and names it in the note. A named volume
  on the box is rejected: it keeps data at rest on the box. The log holds bytes
  and ms, and no names (SBX-F15).
- **D2, what stays on the gateway:** the step engine, the build session and its
  file store, `check_and_copy`, `_site_bytes`, `_read_result`, the persist, the
  capability mint and revoke, `watch_held`, the gap rows and the logs. The box
  holds only the container and its tmpfs copy, the network of each grant, the
  proxy and the file of grant digests. The run token reaches the box only through
  `docker exec --env-file`, which the CLI reads on the gateway.
- **D3, egress for tools on the remote backend.** `egress_proxy.py` is baked into
  the image at `/opt/mtr-egress`. The grants dir is a tmpfs owned by uid 65534.
  After each change `_write_grants` pushes the file with `docker exec -i` and a
  rename inside the container. A grant whose push fails raises, and no grant
  opens. A revoke whose push fails removes the proxy, so a dead token never stays
  live. The admit ignores only the container with the name `mtr-egress-proxy` and
  the label `metorite.egress=proxy`. Every other container with no org label still
  blocks.
- **D4, cleanup.** `end_run` already removes remote handles, and tools handles
  join that path. A network removal that fails goes to a network orphan record,
  and the reaper retries it. The startup sweep on the remote backend removes the
  networks labelled `metorite.egress=1`. One broker serves one box (§4.6).
- **D5, limits.** For tools on the remote backend, the preflight refuses unless
  the tmpfs holds `SITE_MAX_BYTES` plus 64 MB, and the tmpfs is below
  `sandbox_memory`. It also refuses when `user_tool_max_per_org` is above
  `user_tool_max_total`. The defaults stay 1, and the value for the box is a lane
  step after the box is measured.
- **D6, a production guard for tools,** as for compute. Outside dev,
  `acquire_tool` refuses unless the backend is `docker-remote` with `runsc`, and
  `_start` checks the tools argv again.
- **D7.** `acquire_tool` passes `remote=` to `_reusable` and to `_claim`.

#### The slices and their done-when

**SBX-15b1 (task, first).** D1, D2, D5, D6, D7. It closes F1, F2, F6, F7 and F8.
Tests are in `tests/unit/test_sandbox_remote_backend.py` and
`tests/unit/test_sandbox_broker_tools.py`.

1. `test_remote_tools_push_sends_tool_data_never_workspace`.
2. `test_remote_tools_pull_maps_layout_and_names_strays`.
3. `test_remote_tools_preflight_measures_tool_data`.
4. `test_acquire_tool_remote_reuses_held_container`.
5. `test_tools_production_guard`: local refuses, remote with `runc` refuses,
   remote with `runsc` admits.
6. `test_tool_caps_settings_agree`.
7. `test_remote_tools_workspace_fits_site`.
8. `test_end_run_removes_remote_tools_container`.
9. `test_remote_run_token_never_in_argv`.

**SBX-15b2 (task, second).** D3 and D4. It closes F3, F4, F5, F9 and F10 and gives
the rung 6e preview.

10. `test_remote_admit_ignores_only_the_proxy`.
11. `test_remote_grant_push_fails_closed`, with the proxy removed on a failed
    revoke push.
12. `test_remote_proxy_has_no_bind_mount`.
13. `test_code_task_remote_egress_still_refused`.
14. `test_remote_egress_network_orphan_reaped`.
15. The `sandbox_docker` half, `test_remote_tools_build_smoke_run_on_second_daemon`:
    an install through the proxy from a stub index, a smoke test that reaches a
    stub door, a run that returns `result.json`, and a second org that gets
    `SandboxBusy`. The runtime comes from `SANDBOX_REMOTE_TEST_RUNTIME`.

**SBX-15b3** sets the caps for the box after the measure. It is a lane step.

#### Files, verification and proof

- `sandbox_broker.py`, `sandbox/egress_proxy.py` (paths only), the image
  Dockerfile of WS-43b, the comments in `settings.py`, and the three test files
  above plus `test_sandbox_network_grant.py`. SBX-15b edits no line of
  `user_tool_build.py`: the broker hides the backend.

```bash
timeout 900 uv run pytest tests/unit/test_sandbox_remote_backend.py \
  tests/unit/test_sandbox_broker_tools.py tests/unit/test_sandbox_network_grant.py \
  tests/unit/test_sandbox_egress_proxy.py tests/unit/test_sandbox_broker_compute.py \
  tests/unit/test_user_tool_build.py tests/unit/test_sandbox_scope_all_orgs.py -q
SANDBOX_REMOTE_TEST_DOCKER_HOST=<second daemon> timeout 1200 uv run pytest \
  -m sandbox_docker tests/unit/test_sandbox_remote_backend.py \
  tests/unit/test_sandbox_broker_tools.py -q
```

A second local daemon proves the copy layout, the proxy with no mount, the grants
push, the door mapping to a stub upstream, pip from a stub index, the org lock,
the cleanup and the token out of the argv. It proves `runsc` only if that daemon
has it. Only the real box proves the cost of gVisor and the value of
`user_tool_max_total`, the transfer time, the door rule (SBX-G10), PyPI through
the NAT, the bridge firewall, the image (WS43-G2) and BH-3 (WS43-G1).

**Fences (R7):** extend SBX-F21, and add one fence for egress on the remote
backend and the admit. Check the next free id at merge. **Tenancy:** no table and
no migration. The org comes only from `read_tool_binding` (R5). Each container and
each network carries the org label.

**Seams that the Studio coding engine shares (task 4792, CE-3):** CE-3 reads
`tool_data` through `host_files` after the smoke test. D1 keeps the host as the
copy of record, so CE-3 works the same on both backends.

---

### 12.11 SBX-21 — the progress-line contract

**Status:** SBX-21a is merged dark (PR 3434). SBX-21b is merged dark (PR
3673). The executor filter `_quiet_pack_calls` takes its names from
`_quiet_names`. It covers the native, Copilot and Tier 2 paths. SBX-21c is
built dark on a branch (2026-12-04, task 3982, branch `sbx21c`). The run row
shows `QUIET_STEP_WORDS` while `quietStep` is set, and the fence is
`src/lib/quietStep.test.ts`. SBX-21d is not built. The spec audit of 2026-12-02 (Opus, task
3982) wrote this section. Tier HIGH. Every part ships dark behind `USER_TOOL_INLINE_ORGS`
(§12.8 decision 9), and SBX-21 adds no flag. §12.12 and later are free for
SBX-12.

**Today the member sees tool names.** With the flag on and no change, an inline
`build_tool` shows the row "Using build tool" (`toolSteps.ts` has no label for
it), the arguments (the brief, the inputs, the gap id) and the model text
`SAVED_INLINE`. The BFF (`route.ts`) saves the raw tool name of each
`TOOL_CALL_START`. So the flag must not turn on before SBX-21.

**Not in SBX-21:** call O4 (it is SBX-20c in §12.8), write scopes (SBX-5c2),
metering (SBX-7), any flip, any migration, and the `find_tools` rows of an org
that is on seamless and off inline (STL-7 owns those).

#### The decisions

1. **One flag.** `user_tool_build.inline_on(org)` gates each change. With the
   flag off, each stream, text and saved message stays the same, byte for byte.
2. **The rows leave the stream, on the server.** With `inline_on`, the executor
   drops each `TOOL_CALL_*` frame of `build_tool`, `run_tool` and `find_tools`.
   This extends the filter of STL-7 (`_quiet_pack_calls`) into one filter, and it
   adds no second one. The watchdog still counts each frame. The filter covers
   the native loop, the Copilot path and the relay or Tier 2 path. The result:
   no row, no argument detail, no model text in a detail, no raw name in
   `progressLines`, and nothing saved. Labels in `toolSteps.ts` alone are
   rejected, because the detail would still show the brief and the inputs.
3. **One line, in client words.** One new closed CUSTOM event, `quiet_step`,
   with the value `{"on": true|false}` and no other key. One writer:
   `progress_notice.quiet_step()`, an async context manager that puts the event
   on the run's own queue. `build_tool` and `run_tool` wrap their inline body in
   it, outside `hold_alive`, and it sends "off" on each exit path. The event
   marks the run: the first overlapping step sends "on", and the last one sends
   "off". The client keeps `QUIET_STEP_WORDS` in `runStep.ts` and `quietStep` in `runStatus.ts`.
   While a run works, the label is the fixed words when `quietStep` is on. The
   client ignores each other key and never draws a server string. **Member
   copy:** "Working on your request. This can take a few minutes." An open card
   shows `WAITING_LABEL` first, and a terminal event or a Stop clears the line.
   **No second line in the trail (SBX-21c verify, 2026-12-04).** While a
   quiet step runs, the header of the thinking trail says only "Thinking…".
   It shows no step label, no reasoning tail and no phase words. The flag is
   `ChatMessage.quietStep`, live only and never saved. The trail starts
   closed, so the member sees no body without a click. With no quiet step,
   the header does not change. The status row keeps the spec words. At
   390 px it cuts them, with the full words in its `title`. A wrap would
   change the shared row, so this slice leaves it.
4. **No second line.** Inside `quiet_step`, the §4.11 timer of the call stops,
   as `member_wait` does. The quiet call takes the "showing" slot and sends no
   event, so a parallel slow call gets its line only after "off". The PR writes
   this in `chat_run_continuity.md` §4.11.
5. **Model texts on the inline path** name no tool, no `pkg:` id, no gap id, no
   version and no "sandbox". `INLINE_USED` loses its "build_tool refused:"
   prefix. With the flag on, `run_tool` answers with new `RAN_INLINE` and
   `RUN_FAILED_INLINE` (the words of `SAVED_INLINE` and `FAILED_INLINE`),
   `NOT_STARTED_INLINE` for a busy box, and `REFUSED_INLINE` for each refusal
   except the schema one, which the model needs to try again. The sentences that
   tell the model which tool to call (`SAY_BUILD`, `SAY_RUN`, `REFUSED_GAP`)
   stay.
6. **Silent reuse.** With the flag on, a `SAY_RUN` pick calls `run_tool` with a
   hidden row, the quiet line and `RAN_INLINE`. No card shows unless the run
   holds a write.
7. **A write keeps the card.** `confirmation_requested` passes the filter, and
   the row reads `WAITING_LABEL` while the card is open. The card words of
   `sandbox_batch.py` say "sandbox app" and show the stamp. The recommended
   words are "Let {name} make {changes}?" with the fenced display name of the
   package. This changes the card on every path, so it is owner call O5, and
   it must land before SBX-5c2 flips. The SBX-21 flip does not need it.
8. **The build card of a marked session** keeps its words, `CARD_SANDBOX`
   included. It is the consent card that the owner kept (answer `8c7fc3a3`). The
   fence scans the silent path only. O5 asks the owner to confirm this.
9. **No change** to the stored name and description of a kept tool (Studio shows
   them, not the chat), to `user_tool_runs` (admin only) or to the build session
   text (a shared seam, task 4790).

#### The slices and their done-when

All slices are rung 6c. The demo: a no-match ask on the dev stack answers in the
same turn, with one line and no tool row. SBX-F28 is
`tests/unit/test_user_tool_progress_line.py` and `src/lib/quietStep.test.ts`.

**SBX-21a, backend (first, Opus).** Decisions 3 (the writer), 4, 5 and 6, and the
fold. It does not touch the step filter, so it runs beside STL-7.

1. `test_flag_off_sends_no_quiet_step`: events and texts stay the same.
2. `test_one_quiet_step_on_and_off[ok|fail|busy|refused|cancel]` for both tools.
3. `test_quiet_step_holds_no_text`: the value keys are exactly `{"on"}`.
4. `test_no_progress_line_during_quiet_step`: an inline call past 6 s sends no
   `progress` event, and a parallel slow read gets its line only after "off".
5. `test_inline_texts_name_no_tool`: a regex over `INLINE_TEXTS` for `sandbox`,
   `build_tool`, `run_tool`, `find_tools`, `pkg:` and the format fields.
6. `test_inline_run_tool_texts[ran|failed|busy|refused|schema]` and
   `test_flag_off_run_tool_texts_unchanged`.
7. `test_fold_drops_quiet_step`, and `_is_answer_event` is False for it.
8. `test_build_session_puts_nothing_on_the_run_queue`.

**SBX-21b, the executor filter (Opus).** Decision 2. It starts after STL-7 merges
(PR 3314).

9. `test_inline_hides_the_gap_rows[native|copilot|relay]`.
10. `test_flag_off_shows_the_rows` and `test_seamless_and_inline_compose`.
11. `test_one_step_filter`: a scan finds one `TOOL_CALL` filter in `executor.py`.
12. `test_write_card_passes_the_filter`.

**SBX-21c, frontend (Opus, shared run-status reducer).** Decision 3, client half,
with the owner preview of D145.

13. With quiet on, the row shows the fixed words. With quiet off, it shows the
    step again.
14. A value with any text key still draws only the fixed words.
15. A card shows `WAITING_LABEL`. When it closes and quiet is on, the fixed words
    return.
16. The attach replay ends in the true state.
17. Neither `withCustomEvent` nor the BFF keeps the event.
18. The `toolSteps` labels of `build_tool` and `run_tool` hold no tool name and no
    "sandbox".

**SBX-21d, the card words (behind O5).** Decision 7.

19. The card title and detail hold no "sandbox", and the name is fenced.

**Flip prerequisite:** 20. the dev-stack demo with captures on task 3982. It waits
for task 4230 (a model key on a dev stack).

#### Files and verification

`progress_notice.py`, `user_tool_build.py`, `gateway/chat_fold.py`,
`chat_run_continuity.md` §4.11 and the new test file (21a). `executor.py`,
`test_seamless_tools.py` (21b). `lib/runStep.ts`, `lib/runStatus.ts`,
`hooks/useAgentChat.ts`, `lib/chatStream.ts`, `app/api/agent/chat/route.ts`,
`lib/toolSteps.ts`, `lib/chatStore.ts`, `components/ThinkingContainer.tsx`,
`components/MarkdownMessage.tsx`, `components/MessageBubble.tsx` and
`src/lib/quietStep.test.ts` (21c). `sandbox_batch.py` and
`test_sandbox_held_card.py` (21d).

```bash
timeout 900 uv run pytest tests/unit/test_user_tool_progress_line.py \
  tests/unit/test_progress_notice.py tests/unit/test_user_tool_inline_build.py \
  tests/unit/test_long_tool_liveness.py tests/unit/test_user_tool_build.py \
  tests/unit/test_seamless_tools.py tests/unit/test_crm_answer_check_executor.py \
  tests/unit/test_flag_reload.py -q -rs
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/quietStep.test.ts
```

**Tenancy (R5, R6, R8).** No table, migration, connection site or Redis key. The
event goes on the run's own queue, and the flag reader takes the bound tenant.

**Owner calls:** O5 (the card words, and that the marked-session build card
keeps its words). The flip of `USER_TOOL_INLINE_ORGS` stays owner-only: the
dev-phase grant of `enforcement-flip` is past, and `work_plan.md` §6 D4 should
name the flag.

---

### 12.12 SBX-12 — repair a tool that failed

**Status (2026-12-10):** SBX-12a is merged dark (task 3427, PR 4158,
`3115e58c83`, 2026-12-09). "The build notes (SBX-12a)" below name each place
where the build differs from this text.

SBX-12b is audited: GO-NARROWED (task 4888, 2026-12-10). "SBX-12b1" below
holds the narrowed slice. The owner answered Q1 and Q4 on 2026-12-10 (answer
`877bcb0c`): q1a and q4a. So its rows D1 to D9 are final. SBX-12b1 is
merged dark (docs PR 4209, code PR 4251, `668e5bc84a`, 2026-12-10). The
setting `user_tool_repair_writes` is off by default.

SBX-12c (task 4889) merged dark (PR 4280, `de5c88c9b1`).
The owner answered Q1 to Q5 on
2026-12-10 (question `b9061c92`, answer `f65387c5`): q1a, q2a, q3a, q4a and
q5a. "SBX-12c" below holds its rows D1 to D13, and all of them are final.

**Status (2026-12-02):** Not built. The Opus spec audit of 2026-12-02
(task 3427, read only, `main` `7a0b2d1fa`) gave NO-GO for code until this
section. This section closes its four gaps. Its anchors were read again at
`main` `cadc3c32c`. Open PR 3399 holds §12.8 to §12.11, so this section
takes 12.12. Task 4890 landed `scrub_for_model` on 2026-12-05, and SBX-12a
reuses it (decision 4).

Task 5354 (built 2026-12-05, branch `sbx-capscrub`) closes the two limits
of decision 4 and the revoke gap.

**Decided (Vijay, answer `38c0017b` on task 3427, 2026-12-02).** Decision 1
is option (ii): a repair always asks with the build card. Decision 3 is
option (a): the narrowing of signal 3. Decisions 2 to 10 merged with PR 3436
(`1d48faafb`). SBX-12a merged on 2026-12-09, after SBX-5c2a.

#### The split

| Slice | Task | Work | Depends on | Tier | Rung and demo |
|---|---|---|---|---|---|
| SBX-12a | 3427 | Level (a) for a read-only tool: the signals, the cap, the contract check and version N+1 of the owner | SBX-5 (merged) | HIGH | Merged. Demo: done-when 18 on task 3427 |
| SBX-12b | 4888 | Level (a) for a tool that writes. The repair card and the repair answer name the writes of the failed run that landed (§6.7). SBX-12b1 below holds the narrowed spec. 12b1 is merged dark (PR 4251) | SBX-12a and SBX-5c2 (both merged). The owner answered Q1 and Q4 (q1a, q4a) on 2026-12-10 | HIGH | Merged. Demo: a write tool repair on the dev stack, on task 4888 |
| SBX-12c | 4889 | Level (b): a repair version of a member who is not the owner, and its private pin (§8.2) | SBX-12a, SBX-12b1 and SBX-6b (all merged). The owner answer to Q1 to Q5 | HIGH | The rung of the share demo of SBX-6. The planner names the number. Demo: D12 of SBX-12c |
| SBX-12d | 6010 | A member removes their own repair pin and runs the version of their installs again | SBX-12c (merged). The owner answer to Q1 and Q2 (done, `58b1795d`) | HIGH | The rung of the share demo of SBX-6. Demo: D10 of SBX-12d |

SBX-12 does not need SBX-9 or BH-3. Each slice ships dark. Each slice
gets its own spec audit before code. SBX-12b1 merged after its audit. The
audit of SBX-12c is in §12.12 SBX-12c, and the audit of SBX-12d is in §12.12 SBX-12d.

**Why 12a holds read-only tools only.** `_check_tool_json`
(`user_tool_build.py:572`) refuses each write scope that the build card did
not show (SBX-5c2b). A repair build starts with no approved write scope. So
a repair build cannot keep the write scopes of a tool that writes. SBX-12b1
closes this gap.

**Why 12c came last.** SBX-6b merged the reader `runnable_tool_files`
(`packages_store.py:2650`). Its field `via` tells how the member reaches
the version: as the owner, by a pin or by an install. SBX-12a repairs only
a version that the member reaches as the owner (`VIA_OWNER`). SBX-12c
adds the pin and the install. Its audit found a gap in the reader, and the
owner answered Q1 to Q5 (answer `f65387c5`).

**Not in SBX-12a.**

- No repair of a tool with a write scope (SBX-12b).
- No repair for a member who is not the owner (SBX-12c).
- No level (c) report (SBX-14).
- No metering. SBX-7 owns the credits of a repair build. The tokens of the
  repair session meter through the Router, as for a build.
- No new chat tool, no route, no screen, no flag and no migration. The
  repair card of decision 1 uses the seam of the build card.

**The overlap with SBX-5c2 (HIGH).** SBX-5c2 (task 4567) edits
`_check_tool_json`, `check_package`, `start_build`, `_judge`,
`_session_task` and `test_user_tool_build.py`. Its done-when 41 and 42
will also edit `ToolBuild._run_step`, which `first_run` calls (`:1043`), and
the `_session_task` call in `_build_session` (`:2546`). SBX-12a changes
`run_tool`, `ToolBuild._record` and that same call in `_build_session`, and
it adds new functions. Its tests go in new files.

**The order.** SBX-12a merged on 2026-12-09 (PR 4158), after SBX-5c2a and
before SBX-5c2b (PR 4175, 2026-12-10). So `main` now holds both. SBX-12b1
reads the anchors of this section again before it starts.

#### The decisions (Vijay decided 1 and 3 in answer `38c0017b`)

1. **Entry. Decided: option (ii), Vijay's answer `38c0017b`
   (2026-12-02).** The repair starts inside `run_tool`, in the same call as
   the failed run. No new chat tool exists. The repair always asks with the
   build card.

   **Why the earlier proposal does not hold.** It cited the owner answer
   `8c7fc3a3` (task 3981) for a repair with no card. That answer covers the
   SBX-20 path only, behind `inline_on(org)`
   (`user_tool_build.py:1940`). The owner preview of D218 gates that flag.
   The answer also says "keep the card for outside content".

   A tool can read
   outside-sender text through the door, because `SANDBOX_APPS` serves
   `/crm/modules/{m}/records/{id}/timeline` and `/projects/intake`. The tool
   can print that text and exit 1. The session holds no mark, because only
   `mark_untrusted_session` sets one, for `UNTRUSTED_INPUT_AGENTS`. So that
   text steers a repair that goes live with no card.

   **Option (i), not chosen. Automatic, no card.** The repair runs only when
   `inline_on(org)` is true, and only when the failed run read no outside
   content. The code cannot know the second condition. The door counts
   calls, and it does not record whether an answer held outside-sender
   text.

   The input of the run comes from the chat. The mark of §5.7 records
   outside content for `UNTRUSTED_INPUT_AGENTS` only. The one test that the code can make is "the door counted 0 calls". That
   test proves nothing about the input, and it excludes each tool that reads
   through the door.

   **Option (ii), chosen. The repair always asks with a card.** The repair raises
   the build card of §6.1 (the shape of SBX-F8) in the same `run_tool`
   call. It uses `request_confirmation`, as the card of `build_tool` does
   (`user_tool_build.py:1949`). The card names the tool, version N, the
   error class and the read scopes of version N. It waits
   `sandbox_approval_timeout_seconds` (`settings.py:898`). The input of the
   failed run stays in memory while it waits, and no store holds it.

   The call passes `responder=member`, `fenced=True` and
   `non_interactive_default="deny"`, as the card of `build_tool` does
   (`:1951` to `:1954`). The member comes from the run binding. With
   `responder=None`, `request_confirmation` binds no member
   (`ask_tools.py:3035`, the `responder` parameter at `:3044`). With the member, an answer from another member
   of the session is a reject.

   A decline or a timeout of the card starts no claim and no build. The
   repair also needs `inline_on(org)`, so the D218 flag preview gates it as
   well. After the answer, `_repair` checks each gate again (decision 6
   step 3), because a gate can change while the card waits.

   A note, not a blocker: two `run_tool` calls that fail in one turn each
   show a card. The second approval gets the busy answer while the first
   repair holds the sandbox.

   **Why option (ii).** The code cannot prove the condition of
   option (i), so option (i) breaks the owner condition on outside content.
   Option (ii) keeps that condition on each path. It costs one approval for
   each repair.

   Three cases start no repair under each option. A marked session (§5.7)
   gets none. A version with a write scope gets none (12b). A caller who is
   not the owner gets none (12c). A repair is not a `build_tool` call, so it
   needs no gap row. SBX-F17 fences the repair path.
2. **The cap: a claim on the row of the failed run.** The store
   `user_tool_runs.py` gets a new function, `claim_repair`. It takes the
   member, the run id, the failed run id, the package, the version and the
   signal. It runs one UPDATE in the bound org:

   ```sql
   UPDATE user_tool_runs r SET signal = :signal
    WHERE r.id = CAST(:failed AS uuid) AND r.phase = 'run'
      AND r.outcome = 'failed' AND r.signal IS NULL
      AND r.member_email = :member AND r.app_id = CAST(:app AS uuid)
      AND r.version = :version
      AND NOT EXISTS (SELECT 1 FROM user_tool_runs o
                       WHERE o.run_id = :run AND o.app_id = r.app_id
                         AND o.signal IS NOT NULL)
   RETURNING CAST(r.id AS text)
   ```

   One row back means that this process owns the one repair. No row means
   that another process claimed it, or that the row is not a failed run.
   Postgres locks the row and checks the WHERE again after the lock, so two
   processes cannot both get it. The `signal` column already exists
   (migration 506, `506_user_tool_runs.sql:68` to `:70`, CHECK at `:110`).
   Only `claim_repair` writes it.

   - **One repair for each tool in one agent run.** The NOT EXISTS clause
     stops a loop of run, fail and repair inside one turn. The one-row
     UPDATE under RLS is the cap. The broker does not hold the thread
     between the end of `start_run` and the claim, so the cap does not
     depend on the broker.
   - **The claim runs inside the build block.** `_repair` claims after
     `start_build` acquired the sandbox, and before any session (decision
     6). So a `SandboxBusy` from `acquire_tool` uses up no claim, also with
     `user_tool_max_per_org=1` (`settings.py:1528`). When the claim gets no
     row, `_repair` sets `ToolBuild.unclaimed` and leaves the block. Then
     `_record` writes no row for that build.
   - **The setting.** `user_tool_repairs_per_run: int = 1` goes in
     `settings.py`, beside `user_tool_max_per_org` (`:1528`). The value 0
     stops each repair. A value above 1 reads as 1, because D187.3 caps a
     failed run at 1 repair. A negative value or a fault reads as 0.
   - **Why no unique index.** `start_build` writes the `build` row at the
     end of the build. An index on that row lets two builds run, and it
     refuses only the second row. The claim stops the second build before
     it starts. So the cap needs **no migration**.

   A repair version needs the id of the failed run. `ToolBuild._record`
   keeps the id that `record_run` gives (`self.row_id`). With no id, no
   repair starts. Each row of the repair build names the failed run in
   `repair_of`. `record_run` and `_INSERT_SQL` (`user_tool_runs.py:157`
   and `:63`) take `repair_of` as a new optional argument.
3. **Signal 3, and the answers that start nothing.** Today a stored run
   calls `_judge(copy.package, ran, counts)` (`user_tool_build.py:1194`),
   so `faults` stays 0. `_read_faults` runs only in the smoke round
   (`:947`) and in the persist (`:1757`).
   - **A stored run keeps its result.** By the narrowing below,
     `_run_step` and `_judge` do not change. A tool that retried a
     503 and returned a valid result still passes, also when repairs are on.
   - **The repair path reads the counts.** For a failed stored run only,
     the new function `_repair_signal` reads three counts of the run token
     after the `start_run` block ends. They are `door_counts`,
     `_read_faults` and `door_answers`. It reads them before the claim.
   - **An unreadable count stops the repair.** `_judge` sets `refusals` to
     0 when `counts` is None (`:964`). It returns `run_exit_code` (`:979`)
     before its unreadable check (`:986`). So the error class alone cannot
     show an unreadable count. `_repair_signal` reads the counts again, and
     a None or a read error of any of the three starts no repair.
   - **The signal.** A failed run with `run_exit_code` or
     `run_output_schema` and a 5xx count above 0 gets the signal
     `door_5xx`. With a 5xx count of 0, it gets `exit_code` or `schema`.
   - **The answers.** The door counts each 403, 404 and 429 answer of a
     call with a live capability, beside the 5xx count. The new functions
     `sandbox_door_faults.count_answer` and `door_answers` use the namespace
     `sandbox_door_answers`, with the key life of the 5xx count. A lost
     count sets the mark `refusal_count_lost`, as a lost 5xx count does.
     The status hook of `gateway/sandbox_door.py` calls `count_answer`.
   - A repair starts only when the door counted no refusal, no answer and
     no mark for the run token. So a tool that gets a 404 and then exits 1
     starts no repair.
   - **The dry counts (SBX-5c2a).** A read-only tool that posts a batch
     gets dry counts: the rows by write scope and the dry refusals
     (`sandbox_dry_writes`). `_repair_signal` reads them with `_read_dry`.
     A dry count above 0, or a read that fails, starts no repair. A tool
     that tried to write is not a tool that SBX-12a repairs.

   **The narrowing of signal 3. Decided: option (a), Vijay's answer
   `38c0017b` (2026-12-02).** D187.3
   (`work_plan.md` §3) and §6.7 item 3 list "a door call answers 5xx" as a
   signal of its own. SBX-12a narrows it. A door 5xx starts a repair only
   on a run that already failed, by its exit code or by the output schema.
   The reason: a tool that retried a 503 and returned a valid result must
   keep that result.

   For a run that exited 0, a 5xx starts a repair only when the output
   fails the schema. The table below holds this rule.

   This section does not edit D187 and adds no D-number.

   | Error class of the run | Counts of `_repair_signal` | Signal | Repair |
   |---|---|---|---|
   | `run_exit_code` | Readable, 5xx count 0 | `exit_code` | Yes |
   | `run_output_schema` | Readable, 5xx count 0 | `schema` | Yes |
   | `run_exit_code` or `run_output_schema` | Readable, 5xx count above 0 | `door_5xx` | Yes |
   | Any class | One count unreadable, a refusal, an answer or a mark | None | No |
   | Any class | A dry count above 0, or dry counts that cannot be read (SBX-5c2a) | None | No |
   | `run_timeout`, `run_killed`, `run_call_cap`, `run_quota`, `run_scope_refusal`, `run_counts_unreadable`, `run_missing_module`, `run_fault`, `sandbox_failed`, a refusal before the run | Not read | None | No |
4. **The error text of the repair.** The run step merges standard error
   into standard output (`ran.output`). The repair takes the last 4 KB of
   that one stream from the result of the failed run.
   - It passes the text through the scrub of SBX-15c.
     Task 4890 landed the one public name, `scrub_for_model(text)`, in
     `sandbox_broker.py`. It calls `_scrub(text, model=True)`. SBX-12
     reuses it. No second scrubber exists.
   - Then it puts the text inside the untrusted frame
     (`untrusted.frame_untrusted`), because input data can shape it.
   - The session text holds the five files of version N, the error class,
     the exit code and that framed text. It holds no value of the input.
   - No row, log line or audit row holds the error text.

   This replaces "the last 4 KB of standard error" in §6.7. The run gives
   one merged stream, not two.

   **The dir of the failed run.** The scrub, the cap and the rule of no
   input value bind the first message only. The session can read more.
   `start_build` joins the dir of the failed run, because the broker keys
   that dir by the org and the thread (`sandbox_broker.py:736`).
   `_reset_package` (`user_tool_build.py:1297`) clears `pkg/` only.

   `_clean_round` (`:787`) runs at the start of a smoke round or a run
   step, never after a run ends. The repair session starts before its first
   smoke round. `_session_command` (`:2441`) gives the raw output of each
   command to the model. So `cat /workspace/.run/input.json` would show the
   input of the failed run.

   So `_repair` calls `build._clean_round()` inside the build block, after
   the claim and before `_seed_package`. It deletes `input.json`, `site/`
   and each other top-level name but `pkg/`, and the content of `outputs/`.

   **`/tmp` of the failed run.** `_clean_round` does not touch `/tmp`. The
   container mounts `/tmp` as a tmpfs (`sandbox_broker.py:1771`), and
   only a new container empties it. The run step calls `grant_egress`
   before the command (`user_tool_build.py:1283`). Its `finally` calls
   `_revoke` (`:1319`, defined at `:932`), and `_revoke` calls
   `revoke_egress` (`:954`). Task 5354 read these anchors on 2026-12-05.

   `revoke_egress` (`sandbox_broker.py:4640`) recreates the container
   through `_restart` (`:4123`), which removes it (`:4133`) and starts a
   new one (`:4135`). The new container has a new, empty `/tmp`. When the
   start fails, `_restart` drops the handle (`:4138`), and `acquire_tool`
   of the repair starts a new container. A grant fault stops the run before
   the command, and that run gives no signal (decision 3). The remote
   backend refuses the egress grant (`sandbox_broker.py:4572`), so no
   remote run gets to the command. So the session of the repair never sees
   the `/tmp` of the failed run.

   On the local backend, the restart keeps the `/workspace` mount. So
   `_clean_round` is still necessary.

   No file of the failed run is left when the session starts.
   Done-when 13 probes `/workspace/.run`, and checks the order of calls that empties `/tmp`.

   **Task 4890 (landed 2026-12-05).** The build session sent the smoke
   output to its model with no scrub. Now `_session_reply` of
   `user_tool_build.py` builds each answer of `run_command` and
   `smoke_test`. The state line comes first, outside the frame. Then
   `scrub_for_model` scrubs the whole output, and the cut keeps the last
   `SESSION_OUTPUT_MAX` characters. Then `untrusted.frame_untrusted` frames
   it with the label `SANDBOX OUTPUT`, and the note goes before the block.

   `REDACTION_SHAPES` now holds the `msbx_` shape of a sandbox capability.
   The repair session inherits the fix. SBX-12a reuses `scrub_for_model`
   and does not add a second scrubber.

   Task 4890 left two limits open. Task 5354 (2026-12-05) closes both, and
   the revoke gap:
   - The file tool of the harness reads `pkg/` through `PackageFileStore.read`,
     and that read gives the raw bytes of the file. Now `_smoke` puts
     `pkg/` back after each smoke command (§6.3). So each byte that a file
     read gives came from the model, and never from a command that held the
     token. A restore that fails ends the build with `smoke_restore_failed`,
     and the file store then refuses each read.
   - The broker cuts the output in `CappedOutput` before the scrub. Now a
     truncated output drops the token-like run (`[A-Za-z0-9_\-.+/=~]+`) at
     the end of the head and at the start of the tail. The marker names
     the count of dropped characters. An untruncated output keeps each
     byte. The leased path (`exec_from_wire`) reads the same text, so it
     needs no change.
   - The engine logged a `revoke_step` fault, and the build went on. Now `_revoke`
     tries once more. A second fault fails the round with
     `smoke_revoke_failed`, or the run step with `run_revoke_failed`. The
     next round refuses, and the build ends with that class.

   Task 5376 closed the limit of the raw compute stdout. `run_compute_bound`
   now gives the stdout through `scrub_for_model`, on the local and the
   remote broker. Two cuts can split a token, and both drop the token-like
   run at the edge (`_drop_cut_edge`):
   - The cap cut. `CollectResult` names the cut stream in `stdout_truncated`
     and `stderr_truncated`.
   - The kill cut. A run that ends on a signal (an rc above 128 or below
     0), on a timeout or with no rc can stop a stream mid-token, because
     Python buffers a pipe. Then the stdout and the stderr each drop their
     edge.

   Task 5381 closed the PEM body and the `password=` pair (2026-12-06).
   `REDACTION_SHAPES` now has a PEM private key row, an SSH2 private key
   row and a password row.
   - The PEM row takes the BEGIN line, up to 8 armor header lines, the
     body and the END line. The PGP form (`PRIVATE KEY BLOCK`) counts too.
     The SSH2 row takes the form `---- BEGIN SSH2 ENCRYPTED PRIVATE KEY ----`
     in the same way. A header line has the form `Name: text` or
     `Name:text`. The name holds letters, digits, `_` and `-`. The text
     can hold any character, as in `Comment: Alice <a@x.com>`. A line can
     end with a new line or with the JSON escape `\n`, so a block inside
     JSON goes too. A block that the cap cut has no END line, so the row
     takes it to the end of the text. The row never takes text after an
     END line.
   - The password row takes the value of a pair whose key ends with
     `password` or `passwd`, and the key and the separator stay. Text may
     stand before the key word, so `PGPASSWORD=x` and `mypassword=x` lose
     the value. `password_hash` and `passwords=3` stay, because the
     separator must follow the key. One space or one tab may stand before
     the separator.
   - The separator is `=`, `=>` or `:`. After `=` or `=>`, each value goes
     except code (`os.environ[...]`, `getpass()`). After `:`, a quoted
     value goes. An unquoted value goes only when it holds a digit or a
     symbol. So `password: required` and `Enter your password:` stay.
   - A quoted value runs to its closing quote and skips an escaped quote.
     A triple quote (`"""x"""` or `'''x'''`) runs to its triple quote. A
     value that was encoded more than once (`\"x\"` or `\'x\'`, up to 32
     backslashes) runs to a quote with the same count of backslashes. An
     unquoted value can hold a quote after its first character.
   - A value that is a whole marker of a consumer stays, so a second pass
     changes nothing. The markers are `(secret)`, `[redacted]`, `{secret}`,
     `<secret removed>`, `<link removed>`, `<address removed>`,
     `<path removed>`, `<redacted>` and `<secret>`. A bare marker is whole
     when white space, `&`, `,`, `;` or the end of the text follows it. A
     quote after a bare marker is no end, because the value opened no
     quote. A quoted marker is whole only when the same quote, with the
     same count of backslashes, closes it.
   - A marker with text after it goes, with the text. A key row can run
     first and leave `password=(secret)!tail9`, and the row then takes
     `(secret)!tail9`. A value that starts with `<` and is no marker goes,
     so `password=<hunter2>` gives `password=(secret)`.
   - A value that starts with `$`, `%`, `*`, `=`, `>` or `|` stays, so
     `${DB_PASS}` and `****` stay. Bare text in brackets that is no marker
     stays too, as in `password: (required)`.
   - The SECRET_SHAPES row "named secret with a value" skips only a whole
     `<` marker, bare or in quotes. So `looks_like_secret` flags
     `password=<hunter2>` and `password=<redacted>hunter2`, and
     `api_key="<secret removed>"` stays whole. The row takes a quoted value
     with a marker as one unit, so `token = "sk-abcdef!tail9"` gives one
     `<secret removed>`. `agent_registry_tools._scrub` writes one clean
     `<secret removed>` marker, and `_scrub_line` keeps a marker only when
     it is the whole value by the same rule.
   - Closed in the fourth round: an armor header in a block inside JSON,
     a header name with a digit or `_`, and `Comment:x` with no space.
     Before, each of them left the body.

   These limits stay open:
   - After `:`, a value of letters alone stays, as in YAML
     `password: letmein`. A YAML block (`password: >-` or `|`) stays, and
     its lines stay too.
   - Two or more spaces before the separator stop the match. `pwd=` and
     `MYSQL_PWD` are not keys of the row.
   - The row knows a key quote with 0, 1 or 3 backslashes. A key in JSON
     that a writer encoded four times or more is not a key of the row, so
     its value stays.
   - An unquoted value stops at `&`, `,` or `;`. A password that holds one
     of them keeps its tail, as in `password=ab,cd`.
   - The row also takes some prose and code, for example
     `password: 8 characters` and `password = self.pw`. That is the safe
     direction.
   - A PEM body longer than 16384 characters keeps its tail.
   - Some headers stop the row: more than 8 header lines, a header line
     longer than 512 characters, a header that goes on to a second line
     (the `\` of RFC 4716), a space before the colon, and a dotted header
     name. Each stops the row only when the header text holds a character
     outside the body class, such as `<`. Then the body stays.
   - A block in JSON that a writer encoded twice keeps its body, when a
     header holds a character outside the body class.
   - `looks_like_secret` flags less than main for a whole marker, such as
     `token=<secret>`. It flags more than main for a marker with a tail,
     such as `token=<link removed>x`. That is by design.
   - `agent_registry_tools._scrub` also runs the SECRET_SHAPES rows. So it
     turns `password=[redacted]`, `password={secret}` and
     `password: (required)` into a bare `<secret removed>`. The model scrub
     keeps all three.
   - A second pass reads a bare marker before `}` or `)` as a marker with
     a tail. So `{"password":(secret)}` loses its `}`. No secret stays.
   - The PEM body stops at a character outside its class. An HTML tag, the
     `> ` of a quoted mail or a `#` prefix stops it, and the lines after
     that character stay.
   - `scripts/home_server/orch_watch.py` runs SECRET_SHAPES first. Its
     header row takes the BEGIN line, so the PEM row does not match there.
     That is not a regression, because the text is a lane log.

   The one list also changes member text that matches a shape, for example
   `pk_order_id`. That is by design of the one list.
5. **A repair keeps the contract.** Only `main.py` and `SKILL.md` may
   change. `tool.json`, `smoke.json` and `requirements.lock` stay equal to
   version N, byte for byte. A change to one of them refuses version N+1,
   and the live version does not change. So the schemas, the scopes and the packages
   stay as the member approved them. `smoke.json` never takes data of the
   member, because a share shows the five files to an approver (§8.1).
6. **The repair build.** The new function `_repair` runs after the
   `start_run` block of the failed run ends. `_repair` runs inside
   `progress_notice.hold_alive` with the build ceiling (SBX-20a). In order:
   1. `_repair_signal` gives the signal (decision 3). With no signal, no
      repair starts.
   2. `_repair_gates` runs. Then the card of decision 1 asks the member.
   3. `_repair_gates` runs again after the approval. The
      card can wait up to `sandbox_approval_timeout_seconds`. In that time
      an admin can pause the package (J3a), or a SIGHUP reload can take the
      org out of `USER_TOOL_INLINE_ORGS`. `build_tool` checks again after
      its card for the same reason (audit B3, `user_tool_build.py:1963`).
   4. `start_build` with the read scopes of version N and no gap id.
      `ToolBuild.repair_of` holds the id of the failed run.
   5. Inside the block, it claims the repair (decision 2). With no row, it
      leaves the block, and nothing more runs.
   6. `build._clean_round()` deletes each file of the failed run (decision
      4).
   7. `_seed_package` writes the five files of version N into `pkg/`.
   8. `_build_session(..., task=_repair_task(...))`. `_build_session` takes
      a new keyword `task`, which replaces the text of `_session_task`. The
      3 smoke rounds and the 600 s budget of §6.3 bind it.
   9. After a smoke pass, `_repair_gates` runs again, because the build
      session can last 600 s. Then `first_run` runs the input of the failed
      run. Its capability is read only (§12.6 done-when 37).
   10. `package_unchanged`, the contract check of decision 5,
       `_persist_refusal` and `_package_refusal` run, in that order.
   11. `packages_store.persist_repair` stores version N+1 (decision 7). It
       checks the pause and the gates again under the row lock.

   **`_repair_gates`.** One function holds the checks of steps 2, 3 and 9.
   It refuses when any of these is false:

   - `build_tool_open(org)`. It holds the tools gate
     `sandbox_broker.tools_enabled`, which `acquire_tool` reads too.
   - `inline_on(org)`. It reads the settings on each call, so a reload
     applies.
   - `_repairs_on()`, the setting `user_tool_repairs_per_run` (decision 2).
   - The session holds no mark (§5.7), and the run read no outside text
     (SBX-20c, `egress.run_read_outside_text`).
   - The package of version N, read again with `runnable_tool_files` in one
     `tenant_session(org)`. The member reaches it as the owner (`via` is
     `VIA_OWNER`). It is not paused and not archived. Its
     `live_version` is still N, and its `files_sha256` is still the base
     hash. `_stored_tool` refuses a paused package (`:2164`), and
     `acquire_tool` reads only `tools_enabled`. So no other step catches a
     pause.

   A refusal of `_repair_gates` before the claim writes no row. A refusal
   inside the build block ends the build as a failed repair, and the
   failed run keeps its claim.

   A refusal at any step keeps version N, and nothing persists. A failure of
   N+1 stops the repair, and the member reads what failed. No second build
   starts.

   **A busy sandbox.** When `start_build` raises `SandboxBusy`, no claim
   exists. The failed run keeps no signal. So the next failed run of the
   tool can start a repair.
   An inline answer is `NOT_STARTED_INLINE` (§12.11 decision 5), and only another answer adds `REPAIR_BUSY`.
7. **The store.** `packages_store.py` gets a new function,
   `persist_repair`. It takes `db`, the member, the package, the base
   version, the base files hash, the files, the catalog and `gates`.
   `_repair` opens one `tenant_session(org)` and passes it, as `_persist`
   does for `persist_tool` (`user_tool_build.py:1811`). The org and the
   member come from the run binding. Each refusal raises
   `ToolPersistRefused` and writes nothing.
   - **It does not call `publish_version`.** `publish_version` publishes
     the draft `apps.manifest`, not the manifest of version N
     (`packages_store.py:1265`). If the owner edited the draft after
     version N, a repair through it would make that edit live with no
     publish act.
   - **It does not call `get_version`.** `_VERSION_GET_SQL`
     (`packages_store.py:367`) does not select `files_sha256`, and
     `PackageVersion` (`:1120`) has no such field. This slice does not
     widen `PackageVersion`, because many callers share it.
   - First, `check_files(files)` (`:1202`) validates the files before any
     statement. It gives the tuple of the JSON text and its hash.
     `_append_version` takes that tuple, not the raw files (`:1235`).
   - Then the new locked SELECT `_REPAIR_BASE_SQL` reads the package row
     and version N in one statement:

     ```sql
     SELECT a.paused_at IS NOT NULL, a.status, a.live_version,
            v.manifest, v.files_sha256
       FROM apps a JOIN app_versions v ON v.app_id = a.id
        AND v.version = :v AND v.organization_id = {_BOUND_ORG}
      WHERE a.organization_id = {_BOUND_ORG} AND a.format = 'manifest'
        AND a.owner_email = :m AND a.id = CAST(:id AS uuid)
        FOR UPDATE OF a
     ```

     It locks the `apps` row, as a pause does (`_STOP_ROW_SQL`, `:1715`).
     So a pause and a repair wait for each other.
   - Under that lock it refuses each of these: no row, which is a package of
     another member or org. A paused package. An archived package. A
     `live_version` that is not the base version, so two repairs of one
     version keep only the first. A `files_sha256` of version N that is not
     the base files hash. The base files hash is `CheckedCopy.sha256`,
     which `run_tool` read.
   - Still under the lock, it calls `gates()`. `_repair` passes a callable
     that checks `build_tool_open(org)`, `inline_on(org)` and
     `_repairs_on()`. The store does not import `acb_skills`, so it gets
     the check as an argument. A false answer refuses.
   - Then it runs `_check_publishable` on the manifest of version N. It
     calls `_append_version` with that manifest, the notes `REPAIR_NOTES`
     and the tuple of `check_files`. It moves `live_version` with
     `_PUBLISH_POINT_SQL`, and it writes the `app_audit` row of kind
     `publish`, with `repair_of` in the detail. One transaction holds each
     write. `apps.manifest` stays as it is.

   The fence `test_only_persist_tool_writes_files` (done-when 39 of
   §12.6) refuses a second writer of `files`. SBX-12a amends it in the same
   PR (done-when 14 below).
8. **Dark.** SBX-12a adds no flag. `run_tool` is already dark behind
   `build_tool_open`: the scope `tools:<org>` through `tools_enabled`,
   `user_tool_find_enabled`, `SANDBOX_DOOR_ORGS` and egress. The repair
   checks the same gate again before it claims. It also needs
   `inline_on(org)` (`USER_TOOL_INLINE_ORGS`), so the D218 flag preview of
   SBX-20 gates it. The setting
   `user_tool_repairs_per_run` is the off switch of §8.3. A change needs a
   restart, because the name does not end in `_orgs`.
9. **The Studio skill repair (TOF-3a F12c).** F12c repairs a Studio skill,
   which holds no code. It writes a `proposal` row of `studio_skill_runs`
   through `skill_runs.record_proposal` (`skill_runs.py:623`), and the
   member approves it on a card. SBX-12 repairs a code tool, a version of
   `app_versions.files`, and writes `user_tool_runs` rows. The two share no
   table, tool, pack or flag, and neither calls the other. They share one
   rule only: one repair for each failed run. Each store holds that rule on
   its own rows. A failed tool step inside a skill run is not a signal of
   SBX-12, because SBX-12 starts only in `run_tool`.
10. **The log line.** `_repair` logs `user_tool.repair` once, with the org,
    the run, the package, the base version, the signal, the outcome and
    `wall_ms` only (§9.1).

#### Done when (SBX-12a)

1. Only the three signals of decision 3 start a repair. Each other row of
   its table starts no claim and no build. Test:
   `test_user_tool_repair.py::test_only_the_three_signals_start_a_repair`.
2. A door answer of 403, 404 or 429 stops the repair, also when the tool
   then exits 1. A timeout and a kill (exit code 137) start no
   repair. A run that exits 1 with one unreadable count gets no claim and
   no build. That count is the door count, the 5xx count or `door_answers`.
   Test:
   `test_user_tool_repair.py::test_no_repair_after_an_answer_or_a_kill`.
2b. A run of a read-only tool can have a dry count above 0, or dry
   counts that cannot be read. That run gets no claim and no build, also
   when it exits 1. `_judge` keeps its verdict. Test:
   `test_user_tool_repair.py::test_no_repair_after_a_dry_count`.
3. The door counts each 403, 404 and 429 of a live capability under
   `sandbox_door_answers`. A lost count sets the mark. A refusal that the
   door counted gets no answer count. So a door call gives one count and
   at most one mark. Tests:
   `test_user_tool_repair.py::test_the_door_counts_its_answers` and
   `test_user_tool_repair.py::test_one_count_and_one_mark_for_each_door_call`.
4. A failed stored run whose door answered 5xx gets the signal
   `door_5xx`. By decision 3, `_run_step` and `_judge`
   keep their behaviour. That holds for a stored run and for a first run.
   A valid run that exits 0 after a door 5xx keeps its result. It starts no
   repair. Test:
   `test_user_tool_repair.py::test_a_failed_run_reads_its_door_5xx`.
5. A fixture tool at version 1 exits 1. It gets one repair, version 2 runs
   the input of the failed run and passes, and `live_version` moves to 2.
   The answer of `run_tool` holds the result of version 2. Test:
   `test_user_tool_repair.py::test_a_failed_tool_gets_one_repair`.
6. When version N+1 fails too, the repair stops, `live_version` stays N,
   and no second build starts. Test:
   `test_user_tool_repair.py::test_a_failed_repair_stops`.
7. Two claims of one failed run in two sessions give one row to one claim.
   A second failed run of the same tool in the same agent run gets no
   claim. A lost claim writes no `build` row. Test (R8):
   `test_user_tool_repair_r8.py::test_one_claim_for_each_failed_run`.
7b. With `user_tool_max_per_org=1` and the sandbox busy, `start_build`
   raises `SandboxBusy` before the claim. The failed run keeps no signal,
   and the inline answer is `NOT_STARTED_INLINE`. Test:
   `test_user_tool_repair.py::test_a_busy_sandbox_uses_no_claim`.
8. The failed run row holds its `signal`. Each row of the repair build
   holds `repair_of` = the id of the failed run. Test (R8):
   `test_user_tool_repair_r8.py::test_the_rows_of_a_repair`.
9. A change to `tool.json`, `smoke.json` or `requirements.lock` refuses
   version N+1, and `live_version` stays N. Test:
   `test_user_tool_repair.py::test_a_contract_change_refuses_the_new_version`.
10. The repair runs the input of the failed run with a read-only
    capability, and it persists only when that run passes. Test:
    `test_user_tool_repair.py::test_the_repair_runs_the_failed_input`.
11. `user_tool_repairs_per_run=0` stops each repair, and the runs go on. A
    fault or a negative value reads as 0, and 5 reads as 1. With repairs on
    and with repairs off, a tool that retried a 503 and returned a valid
    result still returns its result. Test:
    `test_user_tool_repair.py::test_repairs_per_run_zero_stops_each_repair`.
12. A version with a write scope, a caller who is not the owner, a marked
    session and an org that `inline_on` does not name get no repair. Test:
    `test_user_tool_repair.py::test_no_repair_for_writes_others_or_a_marked_session`.
13. The session text holds at most 4 KB of the output, after
    `scrub_for_model`, inside the untrusted frame, and no input value. No
    log line and no row holds it. A probe of the repair session runs
    `run_command` with `cat /workspace/.run/input.json`, and then
    `ls /workspace/.run/outputs`. No answer holds anything of the failed
    run. For `/tmp`, a test with the real broker over `FakeDocker`
    (`_sandbox_broker_fakes.py:42`) asserts the order of the calls. First
    `revoke_egress` of the failed run, then the `rm` of its container, then
    the `run` of a new container. Only then comes the first command of the
    repair session. A build that drops `revoke_egress` fails this test. Test:
    `test_user_tool_repair.py::test_the_error_text_is_scrubbed_and_framed`.
14. Done-when 39 of §12.6 is amended. Only `persist_tool` passes `files`
    to `publish_version`. Only `publish_version` and `persist_repair` pass
    `files` to `_append_version`. Only `_persist` calls `persist_tool`, and
    only `_repair` calls `persist_repair`. Test:
    `test_studio_packages_store.py::test_only_persist_tool_writes_files`.
15. `persist_repair` refuses a package of another member, a package of
    org B, a `live_version` that moved, and a version N whose files hash
    is not the base hash. It also refuses a package that an admin paused,
    and a `gates` callable that answers false. Each refusal writes no
    version and no audit row, and `live_version` stays N. Test (R8):
    `test_user_tool_repair_r8.py::test_persist_repair_owner_and_version`.
15c. An admin pauses the package after the first run of version N+1
    passes, and before `persist_repair` takes the row lock. No version
    N+1 persists, and the package stays paused at version N. Test (R8):
    `test_user_tool_repair_r8.py::test_a_pause_stops_the_persist`.
15b. The owner edits the draft after version N, and then a repair writes
    version N+1. Version N+1 holds the manifest of version N, and
    `apps.manifest` still holds the edit. No version holds the edit. Test
    (R8): `test_user_tool_repair_r8.py::test_a_repair_does_not_publish_the_draft`.
16. Only `claim_repair` writes `signal` of `user_tool_runs` (a source scan).
    Test: `test_user_tool_repair.py::test_only_the_claim_writes_signal`.
17. An org that `tools_enabled` refuses between the run and the repair gets
    no claim and no build. Test:
    `test_user_tool_repair.py::test_the_repair_checks_the_gate_again`.
17b. The entry follows decision 1 (option (ii)). A decline or a timeout
    of the card starts no claim and no build. Test:
    `test_user_tool_repair.py::test_the_entry_follows_decision_1`.
17c. The test answers the card only after one change
    to the gates. In case 1 an admin pauses the package. In case 2 a
    reload takes the org out of `USER_TOOL_INLINE_ORGS`. In each case the
    member then approves. No claim, no build and no run of version N+1
    follow, and no version N+1 persists. A pause during the build session
    stops the repair before `first_run`, with the same result. Test:
    `test_user_tool_repair.py::test_the_repair_checks_the_gates_after_the_card`.
17d. An answer to the card from another member of the
    session is a reject. No claim and no build follow. Test:
    `test_user_tool_repair.py::test_only_the_member_answers_the_repair_card`.
18. The demo on the dev stack: a fixture tool fails, and the next answer
    shows version 2 and its result. The captures go on task 3427.

#### Files (re-verify at dispatch)

| File | What changes |
|---|---|
| `packages/acb_skills/acb_skills/user_tool_build.py` | `run_tool` calls `_repair`. New: `_repair`, `_repair_signal`, `_repair_gates`, `_repairs_on`, `_seed_package`, `_repair_task`, `_same_contract` and `REPAIR_BUSY`. `ToolBuild` gets `repair_of`, `row_id` and `unclaimed`. `_record` passes `repair_of`, keeps the id, and writes no row for an unclaimed build. By decision 3, `_run_step` and `_judge` do not change. `_build_session` takes `task` |
| `apps/services/gateway/gateway/studio/user_tool_runs.py` | `check_row`, `record_run` and `_INSERT_SQL` take `repair_of`. New: `claim_repair`, `_CLAIM_SQL`, and the read `repair_claimed` with `_CLAIMED_SQL` |
| `apps/services/gateway/gateway/studio/packages_store.py` | New: `persist_repair`, `REPAIR_NOTES` and the locked SELECT `_REPAIR_BASE_SQL`. `publish_version`, `get_version`, `_VERSION_GET_SQL` and `PackageVersion` do not change |
| `packages/acb_auth/acb_auth/sandbox_door_faults.py` | New: `count_answer`, `door_answers` and the namespace `sandbox_door_answers` |
| `apps/services/gateway/gateway/sandbox_door.py` | The status hook calls `count_answer` for 403, 404 and 429 |
| `apps/services/orchestrator/orchestrator/sandbox_broker.py` | None. Task 4890 added `scrub_for_model` |
| `packages/acb_common/acb_common/settings.py` | `user_tool_repairs_per_run: int = 1` |
| `tests/unit/test_user_tool_repair.py` (new) | SBX-F17, done-when 1 to 4, 5, 6, 7b, 9 to 13, 16, 17, 17b, 17c and 17d |
| `tests/unit/test_user_tool_repair_r8.py` (new) | Done-when 7, 8, 15, 15b and 15c |
| `tests/unit/test_studio_packages_store.py` | Done-when 14 |
| `tests/fences.json` | The R8 file joins the `--must-run` lists |

`acb_auth/sandbox_capabilities.py` does not change, so the digest of
`test_sandbox_door_identity.py` stays.

#### Verification commands

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 1200 uv run pytest tests/unit/test_user_tool_repair.py \
  tests/unit/test_user_tool_repair_r8.py tests/unit/test_studio_packages_store.py \
  tests/unit/test_user_tool_build.py tests/unit/test_app_versions_files_r8.py \
  tests/unit/test_sandbox_door_identity.py tests/unit/test_sandbox_door_log_lines.py \
  tests/unit/test_tenant_coverage.py -q -rs
timeout 2400 uv run python scripts/affected_tests.py --run
uv run ruff check packages/acb_skills/acb_skills/user_tool_build.py \
  apps/services/gateway/gateway/studio/user_tool_runs.py \
  apps/services/gateway/gateway/studio/packages_store.py \
  packages/acb_auth/acb_auth/sandbox_door_faults.py \
  apps/services/gateway/gateway/sandbox_door.py \
  apps/services/orchestrator/orchestrator/sandbox_broker.py
uv run mypy packages/acb_skills/acb_skills/user_tool_build.py \
  apps/services/gateway/gateway/studio/user_tool_runs.py \
  packages/acb_auth/acb_auth/sandbox_door_faults.py
bash scripts/premerge.sh
```

A run with any skipped R8 test fails the slice.

#### Fences

SBX-F17 (`test_user_tool_repair.py`) binds after 12a for level (a). Its
level (b) half binds after 12c. Done-when 39 of §12.6 stays the one fence
on the writers of `files`, and 12a amends it.

**Tenancy (R5, R6, R8).** The claim, the rows and the store write each run
in `tenant_session(org)`. The org and the member come from the run binding,
never from a tool argument. The claim and `persist_repair` filter on the
member. 12a adds no table and no column, so it adds no migration. The R8
tests use two orgs and two members.

#### The build notes (SBX-12a, 2026-12-09)

The build follows this section, with these changes. Each one is in the
code, and a test of `test_user_tool_repair.py` holds it.

- The gates read `runnable_tool_files`, because `live_tool_files` is gone.
  A version that the member reaches by a pin or an install gets no repair
  (`not_owner`). SBX-12c (task 4889) changed this for a version with no
  write scope, while `user_tool_repair_others` is on.
- The mark gate also reads `egress.run_read_outside_text()` (SBX-20c). A
  run that read outside text gets no repair. This is stricter than
  decision 6.
- `run_missing_module` (task 5539) came after the table of decision 3. It
  gives no signal.
- `_repair_persist` calls `persist_repair`, and only `_repair` calls
  `_repair_persist`. Done-when 14 checks both names.
- `test_only_build_tool_starts_a_build_after_the_card` of
  `test_user_tool_build.py` now accepts two starts, `build_tool` and
  `_repair`. Each one must start after its own card.
- The frame label of the output is `SANDBOX OUTPUT`. A label that is not
  in `untrusted.FRAME_LABELS` takes the generic label (task 3849).
- `progress_notice.hold_alive` holds the build part only, not the wait of
  the card. `build_tool` does the same.
- `_repair` reads `_repairs_on()` and `inline_on(org)` before it reads the
  counts of the run.
- A repair build gives no package id to `start_build`, so its session gets
  no Studio tools. Its rows hold `repair_of`, and their `app_id` is empty.
- A start fault after the acquire writes a `build` row with `repair_of` and
  no claim. Done-when 7 binds a lost claim only.
- Before the card, `_repair_gates` also reads `repair_claimed`. After one
  claimed repair in an agent run, a second failure of the tool shows no
  card and takes no sandbox. The claim UPDATE stays the cap, and only the
  claim writes `signal` (done-when 16).
- The repair build is one quiet step (`progress_notice.quiet_step`), as
  the inline build of `build_tool` is.
- Two claims of two failed runs of one tool in one agent run do not race.
  The lock of (org, thread) in `start_build` raises `SandboxBusy` for the
  second build before its claim.
- `user_tool_repairs_per_run` is a platform setting (prefix `USER_TOOL_`),
  not a flag of an org. So `flag_registry` does not list it.

#### SBX-12b1 (task 4888): repair a tool that writes

**Audit (Opus, 2026-12-10): GO-NARROWED.** The outline of SBX-12b was too thin
to build from. This section is the narrowed slice, SBX-12b1. The code anchors
below were read at `main` `bbb4c38d00`. The rows D1 to D9 belong to SBX-12b1.
They are not the gaps D1 to D9 of §12.6.

**State of the rows.** All rows D1 to D9 are final. The rows D1, D2, D5 and
D8 never depended on the open questions. The rows D3, D4, D6, D7 and D9
followed the owner answer to question `323714c1` on task 4888. The owner
chose q1a and q4a on 2026-12-10 (answer `877bcb0c`).

The build of SBX-12b1 does not ship D1 and D2 alone. The repair card of D3 is
the place where the member reads that the tool writes.

**What a failed run of a write tool leaves, and where it lives.** The
failed run of version N can have made writes before it exited 1. Each
write that landed is a row in a target table of the door. Three records of the
gateway describe the held cards of that run:

- The held record (`HELD_NAMESPACE`). `_hold_and_run`
  (`sandbox_batch.py:764`) deletes it with `_drop`: the call is at
  `sandbox_batch.py:776`, and `_drop` is defined at `:421`. The delete comes
  after the decisions and before the approved rows run.
- The decision key. It stays until its TTL.
- The result key (`RESULT_NAMESPACE`). `_write_results` (`:809`) writes one key
  for each card. It keeps only `{id, i, status, code}` for each row, and no
  label and no body. Its TTL is the batch deadline plus `RESULT_GRACE_S`
  (90 s).

`POST /sandbox/held/results` (`sandbox_held_results`, `:1259`) reads a result
and spends it with GETDEL. So a result comes back once.

`sandbox_held.WatchReport` (`sandbox_held.py:77`) holds counts and card ids
only: `shown`, `approved`, `refused`, `act_failed`, `results`, `cards`,
`done`, `cards_stopped` and `last_deadline`. It does not hold the writes that
landed.

The labels of the rows are in `card["rows"]`, which `_show` (`:182`) reads.
The statuses of the rows are in the results, which `_deliver_results` (`:155`)
reads. So the watcher is the only place that can join a label with a status.
It does that in memory, inside the same `run_tool` call. The chat receipt of
each card already shows each row result (`publish_card_rows`).

**Scope.**

1. A failed run of a write tool can get one repair. Decisions 1 to 8 and the
   signals of decision 3 apply.
2. The repair build keeps the write scopes of version N, and no other
   (D1).
3. The smoke rounds and the first run of version N+1 are dry (D2).
4. A write that did not land cleanly in the failed run stops the repair
   before the claim (D5).
5. Version N+1 stores the `tool.json` of version N (D8).
6. Owner answer q1a: the repair card and the repair answer name the landed
   writes (D3, D4, D7, D9).
7. Owner answer q4a: a platform setting gates the repair of a write tool (D6).

**Not in SBX-12b1.**

- No change to `sandbox_batch.py`, `sandbox_dry_writes.py`,
  `packages_store.py` and `sandbox_capabilities.py`. So the digest of
  `test_sandbox_door_identity.py` stays.
- No migration, no table and no new route. The owner chose q1a, so the
  landed writes live in memory only. Option q1b would need a later slice
  (SBX-12b2) with one tenant table and one migration. That slice is not
  planned.
- No write by version N+1 during the repair. Each write of N+1 asks on its own
  card in the next `run_tool` call.
- No undo of a write that landed, and no automatic dedupe (Q3 below).
- No repair for a member who is not the owner (SBX-12c), and no level (c)
  report.
- No new chat tool, no screen and no flag.

**What the code does today for a write tool (the failure modes).** Line
numbers are of `packages/acb_skills/acb_skills/user_tool_build.py`.

1. `_repair` (`:3970`) returns early when `copy.package.write_scopes` is not
   empty (`:3993`). So a write tool gets no repair today.
2. `_repair` starts the build with `start_build(copy.package.read_scopes,
   repair_of=...)` (`:4023`) and no `approved_writes`. So `_check_tool_json`
   (`:572`) refuses a `tool.json` that keeps a write scope. The code is
   `package_write_scope` (`WRITE_SCOPE`, `:195`).
3. `_repair_card` (`:3817`) shows the read scopes only. `REPAIR_CARD_SANDBOX`
   (`:3670`) says that the read scopes of the tool do not change. Neither text
   names a write.
4. `_failed_answer` (`:3573`) gives `RAN` or `RAN_INLINE` for the result of
   N+1 (`:3585` to `:3588`). That result is a dry run for a write tool, so the
   text misleads the model.
5. `_repair_signal` (`:3716`) does not read the watch report. A run where the
   member refused a write card and then exited 1 gets a repair signal.
   The batch answers 200 and puts a status on each row (`_hold_and_run`,
   `sandbox_batch.py:764`). So the counts that `_repair_signal` reads do not
   hold a refused row.
6. `_repair_task` (`:3847`) lists no write scope. The session text of a build
   with approved write scopes (`_WRITE_RULE`, `:4290`) says that the first
   message lists them.
7. The comment of `ToolBuild.approved_writes` (`:841`) says that the field is
   empty for a repair.

**Q3, idempotency. Decided in this section.** The repair makes no automatic
dedupe. Version N+1 never writes during the repair. In the next `run_tool`
call, each write of N+1 asks on its own card. So no write repeats unless the
member ticks it again.

**Open questions (question `323714c1` to Vijay on task 4888).**

| # | Question | Option a (recommended) | Option b |
|---|---|---|---|
| Q1 | Where does the member read the writes that landed? | q1a: on the repair card and in the repair answer, from memory. No store holds them. **Chosen (Vijay, 2026-12-10, answer `877bcb0c`)** | q1b: on the card of the next run of N+1. It needs a new tenant store and a migration (SBX-12b2) |
| Q4 | Does a platform setting gate the repair of a write tool? | q4a: yes. `user_tool_repair_writes: bool = False`, beside `user_tool_repairs_per_run` (`settings.py:1592`). **Chosen (Vijay, 2026-12-10, answer `877bcb0c`)** | q4b: no. `user_tool_repairs_per_run` gates both |

**Files (re-verify at dispatch).**

| File | What changes |
|---|---|
| `packages/acb_skills/acb_skills/user_tool_build.py` | `_repair` drops the early return of a write tool and passes `approved_writes` (D1). A check of the watch report runs before the claim (D5). `_repair_task` lists the approved write scopes. The comment of `ToolBuild.approved_writes` changes. `_repair_card` and the fixed answer `REPAIRED_WRITES` name the landed writes (D3, D4). `_repair_writes_on`, `_repair_gates` and the persist gate read the setting (D6) |
| `packages/acb_skills/acb_skills/sandbox_held.py` | `WatchReport` keeps one `RowResult` for each delivered row (D5), with its label (D7), and the `landed` list |
| `packages/acb_common/acb_common/settings.py` | `user_tool_repair_writes`, default False (D6) |
| `tests/unit/test_user_tool_repair.py` | D1 to D6 |
| `tests/unit/test_user_tool_repair_r8.py` | D8, and the persist gate of D6 |
| `tests/unit/test_sandbox_held_card.py` | D5 (the row statuses) and D7 |

**Verification commands.** Name each file. Run at most two workers.

```bash
free -g; uptime
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 1200 uv run pytest -n 2 tests/unit/test_user_tool_repair.py \
  tests/unit/test_user_tool_build.py tests/unit/test_user_tool_inline_build.py \
  tests/unit/test_sandbox_held_card.py tests/unit/test_sandbox_door_writes.py \
  tests/unit/test_sandbox_door_identity.py tests/unit/test_sandbox_door_log_lines.py \
  tests/unit/test_tenant_coverage.py -q -rs
~/lanes/r8run timeout 900 uv run pytest -q -rs tests/unit/test_user_tool_repair_r8.py \
  tests/unit/test_studio_packages_store.py tests/unit/test_app_versions_files_r8.py
uv run ruff check packages/acb_skills/acb_skills/user_tool_build.py \
  packages/acb_skills/acb_skills/sandbox_held.py packages/acb_common/acb_common/settings.py
uv run mypy packages/acb_skills/acb_skills/user_tool_build.py \
  packages/acb_skills/acb_skills/sandbox_held.py
bash scripts/premerge.sh
```

A run with any skipped R8 test fails the slice. D4 leaves `INLINE_TEXTS` as it
is, so `test_user_tool_progress_line.py` stays out of the list.

**Done when (SBX-12b1).** Tests are in `tests/unit/test_user_tool_repair.py`
unless a row names another file.

D1. Version N+1 keeps exactly the write scopes of version N.
   - The repair build gets `approved_writes`. They are the stored write scopes
     of N, from the hash-checked copy of `_stored_tool`.
   - A `tool.json` that adds a write scope fails the smoke round. The code is
     `package_write_scope`.
   - A `tool.json` that drops a write scope fails the repair. The code is
     `repair_contract_changed`.
   - In both cases version N stays live.
   - `_repair_task` lists the approved scopes.

   Test 1: `test_a_write_repair_keeps_the_write_scopes`. Test 2:
   `test_a_write_repair_cannot_widen_or_narrow`.

D2. The smoke rounds and the first run of N+1 are dry. No held record exists,
   no card shows, and no ticket is issued. The dry writes count in
   `dry_writes`. `start_build` sets no version, so `_run_step` mints no write
   scope (§12.6 done-when 46b). Test:
   `test_a_write_repair_makes_no_write`.

D5. A write tool gets no repair and no claim when any of these is true:
   - A write card was refused or expired.
   - `act_failed` is above 0, or `cards_stopped` is true.
   - A row has a status that is not 2xx. This includes a row that the member
     did not tick (`sandbox_write_refused`) and a row that timed out
     (`sandbox_approval_timeout`).
   - A shown card has no result in `done`.
   - The result rows of a shown card are not exactly the rows that the card
     offered. This includes a missing row, a repeated row, a row that the card
     did not offer and a card with no row.
   - The watch report is None.

   The check fails closed, and it runs before the claim. A run that shows no
   card, or whose rows are all 2xx, can get a repair. `WatchReport` keeps the
   id, the status and the code of each delivered row for this check. Tests:
   `test_no_write_repair_after_a_refused_or_unknown_write` (parametrized over
   each case above) and
   `tests/unit/test_sandbox_held_card.py::test_the_report_keeps_the_row_statuses`.

D8 (R8). A repair of a write tool persists N+1 with the `tool.json` of N,
   byte for byte. `live_version` moves to N+1, and `runnable_tool_files` gives
   the same write scopes for N+1. Test:
   `tests/unit/test_user_tool_repair_r8.py::test_a_write_repair_persists_the_same_contract`.

The rows below follow the owner answer q1a and q4a (2026-12-10).

D3. The repair card of a write tool shows the read scopes and the write
   scopes, fenced. It also names the writes of the failed run that landed,
   each with its label, fenced. A write tool gets its own text,
   `REPAIR_CARD_SANDBOX_WRITES`. It says that the write scopes do not change
   and that version N+1 makes no write during the repair.

   A read-only tool keeps `REPAIR_CARD_SANDBOX`. The card names at most
   `REPAIR_LANDED_MAX` writes and counts the rest.

   Tests: `test_the_write_repair_card_names_the_landed_writes` and
   `test_the_write_repair_card_with_no_landed_write_and_many`.

D4. The answer after a repair of a write tool is a new fixed text,
   `REPAIRED_WRITES`. It names version N+1 and says that no write was made. It
   tells the model to tell the member about the writes that landed, and it
   names them, or says that none landed. That instruction comes first. Then it
   tells the model to call `run_tool` with the `pkg:` id.

   It says that a new run writes again, because the card of that run does not
   name the landed writes. A read-only tool keeps `RAN` and `RAN_INLINE`.

   The text stays out of `INLINE_TEXTS`, as `SAY_RUN` stays out. Fence SBX-F28
   scans each inline text with `TOOL_TALK`, and it refuses a text that names a
   tool, a `pkg:` id or a version. The same file counts 7 texts. A test of its
   own pins the count.

   Tests: `test_a_write_repair_answer_says_no_write_was_made` and
   `test_a_write_repair_answer_with_no_landed_write`.

D6. With `user_tool_repair_writes` off, a write tool gets no repair. The
   default is False, and only the value True reads as on. With it on, D1 to
   D5 apply. Three places read it: `_repair`, `_repair_gates` (before the card
   and after it) and the persist gate of `_repair_persist`.

   A change of the setting needs a restart, as for `user_tool_repairs_per_run`.
   The reads after the card matter inside one process only.

   The test of decision 12 keeps its write case for the setting off:
   `test_no_repair_for_writes_others_or_a_marked_session`.

   Tests: `test_the_write_repair_setting_reads_as_off_unless_true`,
   `test_a_write_repair_follows_the_setting` and, on R8,
   `test_a_write_repair_persist_follows_the_setting`.

D7. The watcher keeps one `RowResult` for each delivered row: the card id, the
   row id, the status, the code and the label. It joins the label of `_show`
   with the status of `_deliver_results`, in memory. `WatchReport.landed`
   lists the rows with a 2xx status. Tests:
   `tests/unit/test_sandbox_held_card.py::test_the_report_keeps_the_landed_rows`
   and `test_a_result_row_with_no_integer_status_never_lands`.

D9. §6.7, "Writes that landed", says that the repair card and the repair
   answer name the landed writes. It says that the card of the next run does
   not. The same PR changed that sentence. A source scan of this spec is not a
   test, so the review of the PR reads the sentence.

**Build notes (SBX-12b1).** The build differs from the text above in four
places.

- The new fixed texts are the constants `REPAIR_CARD_SANDBOX_WRITES`,
  `REPAIRED_WRITES`, `REPAIR_LANDED` and `REPAIR_LANDED_NONE`. `INLINE_TEXTS`
  keeps its 7 texts.
- `_repair_gates` and the persist gate read the setting too. A change of the
  setting needs a restart. Inside one process, a change while the card waits
  stops the repair before the claim.
- `_repair_signal` gets the argument `writes`. The check of the report is the
  function `_writes_settled`, and it fails closed.
- `_session_task` and `_repair_task` share the helper `_write_lines`.

**Fences and tenancy.** SBX-F17 (`test_user_tool_repair.py`) binds the rows
D1, D2 and D5. The org, the member, the run and the thread come from the run
binding, and no argument of the model reaches the repair (R5). SBX-12b1 adds
no table and no migration. It adds no DB connection and no Redis site.

#### SBX-12c (task 4889): repair a tool of another member (level (b))

**Audit (Opus, 2026-12-10): NO-GO for code until this section and the owner answer. The docs PR 4269 and the owner answer opened the build.** The audit read the code anchors at `main` `d313502a82`. The rows D1 to D13 belong to SBX-12c. The code is merged dark (PR 4280, `de5c88c9b1`).

**State of the rows.** All rows D1 to D13 are final. The owner answered Q1 to Q5 on task 4889 on 2026-12-10 (answer `f65387c5`): q1a, q2a, q3a, q4a and q5a. The rows D1, D4, D7, D9 and D12 follow that answer.

**Questions (question `b9061c92` to Vijay on task 4889). Owner answer q1a q2a q3a q4a q5a, 2026-12-10, answer `f65387c5`. The owner chose option a for each question.**

| # | Question | Option a (chosen, 2026-12-10) | Option b (not chosen) |
|---|---|---|---|
| Q1 | When does the repair pin of a member stop running? | q1a: the pin runs only while another active install still reaches the member, and only while its version is above that install's version. It edits the pin branch of `runnable_tool_files` and amends §12.7 decision 5 | q1b: the pin runs until a package delete or a member purge removes it. A revoke does not stop it, and a newer approved version never replaces it |
| Q2 | Who can read version N+1, which the repair session of the member wrote? | q2a: the owner and the approvers can read it. The repair card tells the member that the owner of the tool can read the new version | q2b: hide N+1 from the owner until the member asks. It needs a new read rule, in a later slice |
| Q3 | Does the member repair get a switch of its own? | q3a: yes. `user_tool_repair_others: bool = False`, beside `user_tool_repair_writes` | q3b: no. `user_tool_share_orgs` (SBX-G7) and `user_tool_repairs_per_run` gate it |
| Q4 | Does level (b) cover a tool that writes? | q4a: no, not in SBX-12c. The code is `not_owner_writes` | q4b: yes, with the rules of SBX-12b1 |
| Q5 | Can the member go back to the shared version? | q5a: not in SBX-12c. Q1 retires the pin when a newer approved version reaches the member. A dated follow-up task adds "use the shared version again" | q5b: yes, in SBX-12c, as a new route that removes the pin |

**What the code does today (the failure modes).** The lines are those of `main` `d313502a82`.

1. `_repair_gates` (`user_tool_build.py:3885`) refuses each caller whose `via` is not `VIA_OWNER`. The check is at `:3932`, and the code `not_owner` is at `:3933`.
2. `persist_repair` (`packages_store.py:2434`) locks the package with `_REPAIR_BASE_SQL` (`:2423`). That statement filters on `owner_email`, so a package of another member gives `not_found`.
3. `persist_repair` moves `live_version` with `_PUBLISH_POINT_SQL` (`:635`). A level (b) repair must never run that statement.
4. `_VERSION_INSERT_SQL` (`:499` to `:516`) has no owner filter. It writes `published_by` as the member that it gets. So the new function must lock the `apps` row first.
5. The pin branch of `runnable_tool_files` (`:2682` to `:2693`) runs a pin with no other check. A pin outlives a revoke, and a newer approved version never replaces it (Q1). After the build, the widest install ends the pin when it is approved and at or above the pin version. A pin with no other reaching install reads as `not_found`.
6. `package_install_scope_key` (`infra/postgres/324_package_registry.sql:125`) allows one install for each package and scope. So a second repair moves the pin with `set_version` (`package_host/store.py:1731`). It never inserts a second row.
7. `set_version` keeps the state and the end date of an install. A paused pin stays paused, and its new version does not run.
8. `install_at_scope` (`package_host/store.py:1020`) answers the id, the version, the installer and the end date. It gives no state. The run read gives only an active install, so a paused or ended pin does not show there.
9. The uninstall route (`routes/studio/packages.py`, the PKG-8e block) takes an org or group scope only. No route removes the pin of a member.
10. `test_user_tool_audit.py` (`ACTS`, `:91`) requires exactly one audit row for each act on a tool package.

**Scope.**

1. A member who reaches version N by an install (`VIA_INSTALL`) or by their own pin (`VIA_PIN`) can get one repair. §12.12 decisions 1 to 6 apply. The store function below replaces decision 7 for a member repair. Q3 replaces decision 8.
2. Version N+1 goes into the package of the owner. `published_by` is the member, and `review_status` is `auto`. It holds the manifest of version N.
3. The member gets a private install of the package at version N+1, the repair pin. A repair of a pinned version moves the same pin.
4. The `live_version` of the owner does not move. No other install moves.
5. One new function of the store, `persist_member_repair`, holds this path. It is the one exception to D180.2 (D187.3(b)).
6. The owner answer to Q1 to Q5 sets the rules of D1, D4, D7, D9 and D12.

**Not in SBX-12c.**

- No repair of a tool with a write scope by a member who is not the owner (Q4). The code is `not_owner_writes`.
- No way for the member to go back to the shared version (Q5). No route and no screen list or remove a pin. A dated follow-up task adds it. SBX-12d (task 6010) adds the removal.
- No move of an org pin or a group pin. Only the PKG-8b route moves them (§12.7 decision 8).
- No garbage collection. A version is immutable. The package delete and the member purge remove the pin.
- No share of a repair pin. Only the package owner shares (`_owned_private_install`), and a grantee never runs version N+1.
- No migration, no table, no column, no route and no chat tool. Level (c) stays in SBX-14.

**The store function.** `packages_store.persist_member_repair(db, member, package_id, *, base_version, base_sha256, base_via, files, catalog, gates, repair_of)` does these steps in one transaction, in this order:

1. It calls `check_files(files)` before any statement.
2. It runs `_MEMBER_REPAIR_BASE_SQL`. That statement is `_REPAIR_BASE_SQL` with no owner filter, and it adds `a.owner_email`. It locks the `apps` row `FOR UPDATE OF a`.
3. It refuses an owner caller with `owner_path`. The owner keeps `persist_repair`.
4. It calls `install_store.install_at_scope` with `app_id`, `scope_kind="private"` and `scope_subject` = the member. The module imports `install_store` as `_move_installs` does (`from gateway.package_host import store as install_store`). The call takes the org lock of `package_install`.
5. It reads `runnable_tool_files(db, member, package_id)` again, under both locks.
6. It refuses in each of these cases, and writes nothing:
   - No row.
   - A paused or archived package.
   - A refusal from the read.
   - A version that is not `base_version`.
   - A files hash that is not `base_sha256`.
   - A `via` that is not `base_via`.
   - A pin row that is not active (`pin_not_active`). No route lets a member make a pin paused, archived or ended. The state is unreachable on main today, and the check stays as a second layer. A pin that a newer approved install retired is active, so it does not refuse. The repair moves it to N+1. N+1 is above each install, so the pin runs again.
   - A version N or new files with a write scope (`not_owner_writes`, Q4).
   - `gates()` that does not answer True.
7. It calls `_check_publishable` on the manifest of version N with the catalog. Then it calls `_append_version` with the member as `m`, that manifest, `MEMBER_REPAIR_NOTES` and the files.
8. With no pin row, it calls `install_store.install` at version N+1 for the member. The scope is `private`, `installed_by` is the member, `ends_at=None`, and it has no contributions. With a pin row, it calls `install_store.set_version` at version N+1 with no contributions.
9. It writes one `app_audit` row. The row has `user_email` = the member, `app_version` = N+1, kind `publish`, and the detail op `package.repair_pin`. The detail also holds `base_version`, `repair_of` and `via`.

The org and the member come from the run binding (R5). The function never calls `_PUBLISH_POINT_SQL` or `publish_version`.

**The changes in `user_tool_build.py`.**

- `_repair_gates` gives the `via` that it read. It also refuses a member with a paused, archived or ended pin (`pin_not_active`) before the card. That state is unreachable on main today, and the check stays as a second layer.
- A caller with `VIA_PIN` or `VIA_INSTALL` passes only when `user_tool_repair_others` is on (Q3) and the version has no write scope (Q4).
- `_repair_persist` calls `persist_member_repair` for a member who is not the owner. It passes the `via` of the first gate read.
- The card of a member repair uses `REPAIR_CARD_SANDBOX_MEMBER`. It says that the tool belongs to another member and that version N+1 runs for this member only. It also says that the owner of the tool can read the new version (Q2).
- The `gates` callable of `_repair_persist` also needs `user_tool_repair_others` for a member repair, so a flip to off during the build stops the persist.
- The answer is `REPAIRED_FOR_MEMBER`. It names version N+1 and says that the other members keep their version.

**Files (re-verify at dispatch).**

| File | What changes |
|---|---|
| `apps/services/gateway/gateway/studio/packages_store.py` | New: `persist_member_repair`, `_MEMBER_REPAIR_BASE_SQL` and `MEMBER_REPAIR_NOTES`. The pin branch of `runnable_tool_files` follows Q1 |
| `packages/acb_skills/acb_skills/user_tool_build.py` | `_repair_gates`, `_switch_refusal`, `_repair`, `_repair_persist` and `run_tool`. New: `_repair_others_on`, `REPAIR_CARD_SANDBOX_MEMBER` and `REPAIRED_FOR_MEMBER` |
| `packages/acb_common/acb_common/settings.py` | `user_tool_repair_others: bool = False` (Q3), beside `user_tool_repair_writes` (`:1599`) |
| `tests/unit/test_user_tool_repair.py` | D1, D9 and D10 |
| `tests/unit/test_user_tool_repair_r8.py` | D2, D3, D5, D6 and D11 |
| `tests/unit/test_user_tool_review_r8.py` | D4 and D7 |
| `tests/unit/test_user_tool_audit.py` | D8 |
| `tests/unit/test_studio_packages_store.py` | D10 |

`package_host/store.py`, `resolve.py` and `sharing.py` do not change.

**Done when (SBX-12c).** Tests are in `tests/unit/test_user_tool_repair.py` unless a row names another file. Each R8 test uses org A, org B, the owner, the author and a third member.

D1. (Final: owner answer q3a and q4a, 2026-12-10, answer `f65387c5`) A member who reaches version N by an install or a pin gets a repair. The setting `user_tool_repair_others` must be True, and it is False by default. A version with a write scope gets no member repair (`not_owner_writes`). Tests: `test_a_member_repair_follows_the_setting` and `test_no_member_repair_of_a_write_tool`.

D2 (R8). A member repair writes version N+1 with `published_by` = the author and `review_status` = `auto`. N+1 holds the manifest of version N. The `apps` row keeps `live_version`, `manifest` and `status`. Each other install keeps its version and its state. Test: `test_user_tool_repair_r8.py::test_a_member_repair_moves_no_pin_of_another_member`.

D3 (R8). The pin is one private install of the author, with `installed_by` = the author, version N+1, state `active` and no contribution rows. A repair of the pinned version moves the same row. No second row exists. Test: `test_user_tool_repair_r8.py::test_the_member_repair_pins_the_author_only`.

D4 (R8, SBX-F17 level (b), final: owner answer q1a, 2026-12-10, answer `f65387c5`). After the repair, the author runs N+1 by `VIA_PIN`. The owner runs `live_version`. The third member runs the approved version N by `VIA_INSTALL`. The menus of the author and of the third member show the widest install. Test: `test_user_tool_review_r8.py::test_version_n_plus_1_runs_for_its_author_only`.

D5 (R8). `persist_member_repair` refuses each case of step 6. It also refuses a package of org B, an owner caller and a bad member address (`bad_member`). A pin in the state paused, archived or ended gives `pin_not_active`, set by a superuser statement in the test. A retired pin does not refuse, and the repair moves it. Test: `test_user_tool_repair_r8.py::test_a_member_repairs_again_after_a_newer_install_retired_the_pin`.

Each refusal writes no version, no install and no audit row. Tests: `test_user_tool_repair_r8.py::test_persist_member_repair_refusals` and, for the read of the pin row that the gate uses, `test_user_tool_repair_r8.py::test_the_pin_row_read_is_proven_on_a_database`.

D6 (R8). An uninstall of the install that reached the author commits before the persist. The persist then refuses, and nothing is written. A publish of the owner during the persist does not deadlock. Test: `test_user_tool_repair_r8.py::test_a_revoke_during_the_repair_stops_the_persist`.

D7 (R8, final: owner answer q1a, 2026-12-10, answer `f65387c5`). With no other active install that reaches the author, the pin reads as `not_found`. The widest install that reaches the author is the install that runs. It ends the pin only when it is approved and at or above the pin version. An install that is not approved never ends the pin, and a narrower install at a newer version does not end it.

Tests: `test_user_tool_review_r8.py::test_a_pin_with_no_other_reach_does_not_run`, `test_a_newer_approved_install_wins_over_the_pin` and `test_only_the_install_that_runs_ends_the_pin`.

D8 (R8). A member repair writes exactly one `app_audit` row, with op `package.repair_pin` and the author as `user_email`. `ACTS` gets the act `member_repair`. Test: `test_user_tool_audit.py::test_each_act_on_a_tool_package_writes_exactly_one_audit_row`.

D9 (final: owner answer q2a, 2026-12-10, answer `f65387c5`). The card names the tool, version N, the error class and the read scopes. It says that version N+1 runs for this member only and that the owner of the tool can read it. The answer names version N+1 and says that the other members keep their version. Test: `test_the_member_repair_card_and_answer`.

The owner reads N+1 in `list_versions`. An approver reads it only after the owner requests a review, as today. The card names the owner only.

D10. Done-when 14 of SBX-12a is amended. Only `persist_tool` passes `files` to `publish_version`. Only `publish_version`, `persist_repair` and `persist_member_repair` pass `files` to `_append_version`. Only `_repair_persist` calls `persist_member_repair`. Tests: `test_studio_packages_store.py::test_only_persist_tool_writes_files` and `test_only_repair_persist_calls_the_member_store`.

D11 (R8). Two claims of one failed run of an installed tool give one row to one claim. A lost claim writes no version and no pin. Test: `test_user_tool_repair_r8.py::test_one_claim_for_a_member_repair`.

D12. (Final: owner answer q1a q2a q3a q4a q5a, 2026-12-10, answer `f65387c5`) The demo on the dev stack shows the text of the chosen options. The owner shares a tool, and a second member runs it, and the run fails. The second member approves the card and runs version 2. The owner and a third member still run version 1. The captures go on task 4889.

D13 (R8, SBX-F17). The `POST /packages/{id}/share` of the author answers 404, and it writes no `app_grants` row. The route calls `_owned_private_install`, and `lock_for_install` gives None for a package of another member. A share row that a superuser writes with `granted_by` = the author gives the grantee version N by an install, or `not_approved`, and never N+1. Test: `test_user_tool_review_r8.py::test_a_share_never_gives_version_n_plus_1`.

**Verification commands.** Name each file. Run at most two workers.

```bash
free -g; uptime
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
timeout 1200 uv run pytest -n 2 tests/unit/test_user_tool_repair.py \
  tests/unit/test_user_tool_build.py tests/unit/test_user_tool_review.py \
  tests/unit/test_package_host_store.py tests/unit/test_tenant_coverage.py -q -rs
~/lanes/r8run timeout 900 uv run pytest -q -rs tests/unit/test_user_tool_repair_r8.py \
  tests/unit/test_user_tool_review_r8.py tests/unit/test_user_tool_audit.py \
  tests/unit/test_studio_packages_store.py tests/unit/test_app_versions_files_r8.py
uv run ruff check packages/acb_skills/acb_skills/user_tool_build.py \
  apps/services/gateway/gateway/studio/packages_store.py packages/acb_common/acb_common/settings.py
uv run mypy packages/acb_skills/acb_skills/user_tool_build.py \
  apps/services/gateway/gateway/studio/packages_store.py
bash scripts/premerge.sh
```

A run with any skipped R8 test fails the slice.

**Gates.** The code is AGENT-SAFE, HIGH and dark. Level (b) reads only while `user_tool_share_orgs` holds the org. That flip is SBX-G7, and the owner holds it. A flip of `user_tool_repair_others` waits for the owner preview (D218).

**Fences and tenancy.** SBX-F17 binds D1. Its tests in `test_user_tool_review_r8.py` bind D4, D7 and D13. Each statement runs in `tenant_session(org)` with the org and the member of the run binding (R5). SBX-12c adds no table, no migration, no DB connection and no Redis site.

#### The build notes (SBX-12c, 2026-12-10)

The build follows this section, with these changes. Each one is in the
code, and a test names it.

- `_repair_gates` answers a pair: the code, and the `via` that the read
  gave. A new helper, `_live_refusal`, holds the checks of the read. It
  holds the checks of a member too: `not_owner_writes` and `not_owner`.
  The `via` is known only after the read, so `_switch_refusal` did not
  change. The gates after the card and after the build pass `expect_via`, so a
  change of the way gives `via_moved`.
- The reading of q1a, "its version is above that install's version". In
  the pin branch of `runnable_tool_files`, "that install" is the install
  that runs for the member. It is the widest one that reaches them, and the
  menus show it. The pin ends only when that install is approved and at or
  above the pin version. An approved install at a lower version does not end
  the pin. A narrower install at a newer version does not end it, because
  it does not run. A pin with no other reaching install still reads as
  `not_found`.
- This narrows the words of the owner for one case, and the owner should
  confirm it. An install that is not approved never ends a working pin. The
  words "above that install's version" alone would end the pin. Then the
  member would read `not_approved` and could not run the tool. A pin at the
  same version as an approved install also ends, as the old rule did.
- A pin row of the member with the state paused, archived or ended gives
  `pin_not_active`. That state is unreachable on main today. The gate of the
  build refuses it before the card, and the store refuses it again as a
  second layer. A pin that a newer approved install retired
  is active. The repair of the version that the member runs by the
  install moves the pin to N+1, and the pin runs again.
  No path leaves a pin paused, archived or ended while its package runs. A
  pause of the package pauses the pin, and a resume makes it active again.
  SBX-12d lets the member remove the pin and repair again.
- The store checks the write scope again: a version N or new files with a
  write scope give `not_owner_writes`. The gate of the build gives the same
  code. The write check of the store is a second layer.
- `RunnableToolFiles` has a new field, `pin_version`. It holds the version
  of the active pin of the member, also when the pin does not run. The new
  read `packages_store.member_pin_row_exists` tells a dormant pin from no
  pin.
- The check of the locked row for a paused or archived package is a
  second layer. `runnable_tool_files` gives the same refusal.
- The store codes of a refusal are `not_found`, `owner_path`, `paused`,
  `archived`, `not_approved`, `version_moved`, `files_hash_mismatch`,
  `via_changed`, `pin_not_active` and `gates_off`. The op of the audit row
  is the constant `REPAIR_PIN_OP`.
- The old test `test_with_the_share_list_empty_only_the_owner_runs` read a
  pin at version 1 beside an org install at version 1. Under q1a the
  install runs, so the test now expects `VIA_INSTALL` for that member.
- D12 (the demo on the dev stack) is not part of the code PR. The captures
  go on task 4889 before the flip of `user_tool_repair_others`.

#### SBX-12d (task 6010): use the shared version again

**Audit (Opus, 2026-12-10): NO-GO for code until this section and the owner answer. The docs PR and the owner answer (`58b1795d`) open the build.**

Code waits for this section to merge. The owner answered Q1 and Q2 (answer `58b1795d`).

The audit read the anchors at `main` `de5c88c9b1`. SBX-12c merged dark in PR 4280 (`de5c88c9b1`). A builder re-reads each line number first.

| Slice | Task | Work | Depends on | Tier | Rung and demo |
|---|---|---|---|---|---|
| SBX-12d | 6010 | A member removes their own repair pin and runs the version of their installs again | SBX-12c (merged). The owner answer to Q1 and Q2 (done, `58b1795d`) | HIGH | The rung of the share demo of SBX-6. Demo: D10 |

**Questions (to Vijay on task 6010). Owner answer q1a and q2b, 2026-12-10, answer `58b1795d`. The owner chose the recommended option for each question.**

| # | Question | Option a | Option b |
|---|---|---|---|
| Q1 | Where does a member remove the pin? | q1a (final: owner answer, 2026-12-10, answer `58b1795d`): the route `DELETE /studio/packages/{id}/pin`. The Studio router needs `feature:studio`, so a member without it gets 403 (`Forbidden: missing permission 'feature:studio'`). A member who runs a shared tool but lacks `feature:studio` cannot remove the pin until a chat entry exists. A later task adds a chat entry | q1b: a new chat tool beside `run_tool`. Each member in chat reaches it. It adds a chat tool, which decision 1 of SBX-12a avoided |
| Q2 | Does the removal need `user_tool_repair_others`? | q2a: yes. The route answers 404 while the setting is off | q2b (final: owner answer, 2026-12-10, answer `58b1795d`): no. A pin keeps running after the setting goes off. A member must always be able to drop their own pin. No pin exists before the first flip, so the route stays dark |

**What the code does today (the failure modes).**

1. `uninstall_package` (`routes/studio/packages.py:2799`) takes an org or group scope only. `_require_owned` (`:859`) refuses each caller but the owner. No route removes the pin of a member.
2. Keep, Restore and unshare call `_owned_private_install` (`:3250`). Its lock `_INSTALL_LOCK_SQL` (`packages_store.py:4574`) filters on `owner_email`. A member who is not the owner cannot use it.
3. `remove_install` (`package_host/store.py:966`) checks no right. For a private install it also deletes the share rows (`_UNSHARE_SQL`, `:411`). The owner's own private install has the shape of a pin. So the removal must refuse the owner.
4. `persist_member_repair` (`packages_store.py:2608`) takes the `apps` row FOR UPDATE, then the org lock (`install_at_scope`, `:2678`). `pause_package` (`:4756`) and `delete_package` (`:5136`) take the same order.
5. A pin has no end date (`:2698`). `pause_package` moves the pin with the package (`_move_installs`, `:4744`), and `resume_package` makes it active again. A paused package refuses a repair first. So `pin_not_active` (`:2579`, `user_tool_build.py:4017`) has no path on main today.
6. `test_user_tool_audit.py` (`ACTS`, `:94`) requires one audit row for each act.

**Scope.**

1. A member removes their own repair pin of one package. The org and the member come from the session (R5).
2. After the removal, `runnable_tool_files` gives the version of the widest install that reaches the member. §12.7 decision 5 applies. An install version that is not approved gives `not_approved`.
3. A member with a pin in any state can remove it. Then the member can repair again, and the repair makes a new pin.

**Not in SBX-12d.**

- No change to `persist_member_repair`. It still refuses a pin that is not active (`pin_not_active`). It never makes a paused pin active, because that undoes the pause of the package.
- No move of an org pin or a group pin (§12.7 decision 8).
- No change to who approves a version (PKG-Q10).
- No delete of version N+1. A version is immutable. The owner still reads it.
- No new cap. The cap of one repair for each run stays.
- No chat tool, no screen, no migration, no table and no column. The chat entry is a later task (Q1).

**The store function.** `packages_store.remove_member_pin(db, member, package_id)` does these steps in one transaction, in this order:

1. It checks the member and the id with `_member` and `_package_id`.
2. It runs `_MEMBER_PIN_LOCK_SQL`. The statement reads `lower(owner_email)` of the package in the bound org, with `FOR KEY SHARE`. It has no status filter, so the member can also remove a pin of a paused or archived package.
3. No row gives `not_found`. An owner caller gives `owner_path`.
4. It calls `install_store.install_at_scope` with `scope_kind="private"` and `scope_subject` = the member. The call takes the org lock. No row gives `not_found`.
5. It refuses a row whose `installed_by` is not the member (`not_found`). This is a second layer under the CHECK of migration 324.
6. It calls `install_store.remove_install` with the id of the pin.
7. It writes one `app_audit` row. The row has kind `action`, `user_email` = the member, `app_version` = the pin version, and the detail op `REPAIR_PIN_REMOVE_OP` (`package.repair_pin_remove`).
8. It answers the version of the pin that it removed.

Each refusal raises `ToolPersistRefused` and writes nothing.

The call to `remove_install` also deletes each grant whose `granted_by` is the pin member. No product path writes such a grant today. A later member reshare must change this step.

**The route.** `DELETE /studio/packages/{id}/pin` takes these steps in this order:

1. It reads `STUDIO_ORGS` (404).
2. It reads `PACKAGE_HOST_ORGS` (404).
3. It does not read `user_tool_repair_others` (owner answer q2b). A member must always be able to drop their own pin.
4. It checks the id.
5. It opens one `_tenant_session()` and calls the store.
6. It answers 404 `Not found` for `not_found` and 409 `owner_path` for the owner.
7. It answers 200 `{package_id, removed: true, version}`, and it writes the log line `studio.packages.pin_removed`.

The route reads no body.

**Done when (SBX-12d).** Each R8 test uses org A, org B, the owner, the author and a third member.

D1 (R8). The author removes the pin at N+1. The pin row is gone. Then the author runs version N by `VIA_INSTALL`, with `pin_version` None. Version N+1 stays in `list_versions` with the same `review_status`. Test: `test_user_tool_repair_r8.py::test_a_member_removes_the_pin_and_runs_the_install_version` (new).

D2 (R8). The author removes only their own pin. The pin of the third member stays. The org install, the group install, and the private install of the owner with its share rows all stay. An owner caller gets `owner_path` and nothing changes. Test: `test_user_tool_repair_r8.py::test_a_member_cannot_remove_the_pin_of_another_member` (new).

D3 (R8). A session of org B gets `not_found` for a package of org A, and writes nothing. A member with no pin gets `not_found`, and the store writes no audit row. Test: `test_user_tool_repair_r8.py::test_the_pin_removal_refusals` (new).

D4 (R8). The author removes a pin that a newer approved install retired. The author also removes a pin that a superuser statement set to paused. After that removal, `persist_member_repair` makes a new pin at N+2. Test: `test_user_tool_repair_r8.py::test_a_member_repairs_again_after_the_pin_is_removed` (new). A second new test, `test_a_member_removes_a_pin_of_a_paused_or_archived_package`, removes the pin of a paused package and of an archived package.

D5 (R8). Case A: the run used the active pin at N+1, and the removal commits first. The persist gives `version_moved` and writes nothing. A persist that commits first moves the pin to N+2, and the removal then removes the pin at N+2.

D5 case B: the run used the install because a newer approved install retired the pin. The version and the `via` do not change, so the persist succeeds and makes a new pin.

D5 case C: a removal and a package delete at the same time end under a deadline of 10 seconds with no deadlock. Tests: `test_user_tool_repair_r8.py::test_a_removal_before_the_persist_gives_version_moved` (new), `test_a_removal_of_a_retired_pin_does_not_stop_the_persist` (new) and `test_the_pin_removal_and_a_package_delete_do_not_deadlock` (new).

D6 (R8). The menus of the author show the same install before and after the removal. Test: `test_user_tool_review_r8.py::test_the_menus_do_not_change_when_the_pin_goes` (new).

D7 (R8). A removal writes exactly one `app_audit` row with op `package.repair_pin_remove`, and the author is `user_email`. `ACTS` gets the act `pin_remove`. Test: `test_user_tool_audit.py::test_each_act_on_a_tool_package_writes_exactly_one_audit_row`.

D8. The route reads the switch first. A key such as `organization_id` or `email` in the body or the query changes nothing. The route does not read `user_tool_repair_others` (answer q2b). Tests: `test_studio_package_routes.py::test_each_handler_checks_the_switch_first` and `test_the_pin_removal_route_takes_the_member_from_the_session` (new).

D9. The pair `("DELETE", "/studio/packages/{package_id}/pin")` is in `NEVER_ON_THE_EDGE`. Only the route calls `remove_member_pin`. Tests: `test_mcp_edge_coverage.py::test_the_plain_delete_and_the_switch_write_stay_off_the_edge` and `test_studio_packages_store.py::test_only_the_pin_route_calls_remove_member_pin` (new).

D10. The demo on the dev stack: a second member repairs a shared tool and runs version 2. The member removes the pin, then runs version 1 again. The captures go on task 6010 before the flip.

**Gates.** The code is AGENT-SAFE, HIGH and dark. A flip of `user_tool_repair_others` waits for the owner preview (D218). SBX-G7 stays with the owner.

**Fences and tenancy.** Each statement runs in `tenant_session(org)` with the org and the member of the session (R5). SBX-12d adds no table, no migration, no DB connection and no Redis site.

---

## 13. Owner gates

An agent refuses each of these by name. `maf_coding_engine.md` §12 says the
dev-phase window does not open the WS-43 gates, and the same holds here.

| # | Act |
|---|---|
| SBX-G1 | Add `tools:<org>` to `MAF_CODING_SCOPE` on production (it is WS43-G3 for this target). (D187) D144 retired staging. (D227) The entry is `tools:<org>` for each beta org of an explicit list. The entry `*` is allowed only while self-serve signup is off. A first flip for the HathiLabs org proves the real box, and a second flip opens the list. Each flip is an owner act |
| SBX-G2 | Install `runsc` on a box (WS43-G5) |
| SBX-G3 | Open an account with a sandbox vendor, or put its key on a box |
| SBX-G4 | Create the DNS record `sandbox-api.metorite.com`, or its Caddy block |
| SBX-G5 | Buy or rent a host for SPACE |
| SBX-G6 | Set a credit price for sandbox time |
| SBX-G7 | Turn on org sharing of tools |
| SBX-G8 | Set the `web:` profile policy on production, or the production package-host list (WS43-G4). The list also names `pypi.org` (the JSON API) and `api.osv.dev` for the host package checks of §12.6 decision 7 |
| SBX-G9 | (D187) Buy or rent the dedicated sandbox box of §4.6, and pick its plan. **Done** (D231, task 3912): `aroh-sandbox-1` on GCP |
| SBX-G10 | (D187) Set up the private network between the gateway box and the sandbox box, and each DNS record or firewall rule of either box |
| SBX-G11 | (D187) Set `sandbox_backend=docker-remote` on production, or put the key that reaches the sandbox box on a box |
| SBX-G12 | (D187) Read the code of a tool of a tenant for platform adoption (§6.8). It needs the consent record of the source organization. With no record, refuse it always |
| SBX-G13 | (D227) Add an org to `compute:` in `MAF_CODING_SCOPE`, or to `COMPUTE_RUN_ORGS`, on production. Gate id `ws43-sandbox-flip`. The dev-phase window does not open it (`maf_coding_engine.md` §12) |

**Production stays on `runsc`.** SBX-9 turns on the `tools` target on
production only on a box where `sandbox_runtime=runsc` works. On `runc`, the
target stays off there. (D187) On the dedicated box, the `docker-remote`
backend runs `runsc` only.

---

## 14. Owner calls

**Answered 2026-10-27.** D130 takes the recommendation of each call below.
It also sets a cap of USD 200 a month on the `e2b` backend. The owner still
does each act of §13.

**(D187) Amended 2026-11-07.** D187 amends SBX-Q1 for production: the
dedicated box of §4.6 comes first, and `e2b` stays the alternative. D187
names `studio:publish` as the approver of SBX-Q3, in place of
`tools:approve` (§8.1). SBX-Q8 and SBX-Q9 are new. **The owner accepted both
recommendations on 2026-11-07**, in chat ("all approved go ahead"). Task 1962
records the answer, and SBX-0c (task 2188) writes it here.

Every call has a default. A slice that needs a call waits for it, and the
default never ships to production by itself.

| # | Call | The recommendation | Default until the owner answers |
|---|---|---|---|
| **SBX-Q1** | The runtime, and its spend | Slice 1 on the broker we have, under gVisor, at USD 0. At scale, a hosted E2B-compatible service, about USD 150 a month plus use (estimate). SPACE later, through ECW, when §4.5 holds | Docker backend only. No account, no new host |
| **SBX-Q2** | The default egress policy | `build` and `run` profiles only. A `web:` host by member approval, and never in a step that can read Metorite data | As recommended |
| **SBX-Q3** | May a stored tool be shared org-wide? | Yes, after a person with `tools:approve` reads the code and approves one version | No. Every tool stays private |
| **SBX-Q4** | The credit price of sandbox time | Cost plus the tier margin, with a floor of 1 credit for each step | No charge in staging. No production run until answered |
| **SBX-Q5** | May a stored tool run with no chat, in a workflow? | Reads only, and only an org-approved version | No |
| **SBX-Q6** | Accept the run capability inside the container. This amends one line of D83 for the `tools` target | Yes. It is short-lived, opens only the door, and has the member's access as its ceiling | No. SBX-2 and later wait |
| **SBX-Q7** | May member data go to a hosted vendor? This is a DPDP question for WS-37 | Yes only after a data processing agreement and a region check | No. The `e2b` backend runs no tenant data |
| **SBX-Q8** | (D187) May a failure report carry the error text and the workaround code of a member to the Metorite team (§6.7, level c)? | Only with the consent of the member, one report at a time, as D126 does for a chat | **Decided 2026-11-07: the recommendation.** Without a consent, a report holds the counts, the tool name and the error class only |
| **SBX-Q9** | (D187) Who in the source organization consents to a platform adoption (§6.8)? | A person with the `owner` role, on one card for one tool and one version | **Decided 2026-11-07: the recommendation.** Without a consent, no adoption from the code of a tenant. An engineer may still build from the counts alone |

---

## 15. Side findings

The survey for §2 found three things outside this spec. None is fixed
here, and each needs its own check before anyone acts on it.

1. **A docstring and its code disagree.** The docstrings of
   `_tool_injection._withheld_shell_tools` name three tools. The code
   withholds all four of `SHELL_TOOLS`, `run_command` included. The code is
   the safer half.
2. **Two texts disagree on the permission mode.** The docstring of
   `acb_skills/sandbox_tools.py` says production runs `audit`. D85 measured
   `enforce` on 2026-10-03.
3. **Not verified: the mutation approve route.** The survey saw no admin
   role check in `POST /agent/mutations/pending/{commit_id}/approve`
   (`routes/agent.py:4128`). The route needs `require_internal_auth`. A
   reviewer must read the whole call path before this counts as a defect.

---

## 16. Changelog

- 2026-12-11: CRX 5f built (`crm_complete.md` §7a), with no migration, no new
  route and no flag flip. Six CRM reads join the door, so `SANDBOX_ROUTES`
  holds 78 rows (40 of CRM). A door call of the aggregate writes nothing.
  New R8 file: `test_crm_door_reads_r8.py`.

- 2026-12-11: SBX-2b-1 built dark (task 6104), with no migration, no new
  route and no flag flip. The four CRM record timelines have
  `sandbox=True`, so `SANDBOX_ROUTES` holds 72 rows (34 of CRM). The door
  counts each 200 of a timeline under `sandbox_door_mail_reads`
  (`sandbox_door_faults.count_mail_read`). The smoke round and the run step
  read that count and the lost-count mark, and mark the run. The build
  corrects three claims of the slice text. They are the `/email` mutation
  of done-when 5, the `_repair` call of done-when 9, and the readers. New R8 file: `test_sandbox_door_timeline_mail_r8.py`.

- 2026-12-11: SBX-2b is split, with no code (task 3991). The owner answered
  Q1 to Q5 (answer `7fce21c2`, the recommended set). SBX-2b-1 reads the own
  mail of the member in the four CRM timelines, and §12.2 holds its spec.
  SBX-2b-2 (the Email rows) is deferred. SBX-2c (Calendar) is a decision
  record and waits for CE-10i-1 to CE-10i-4. The same change repairs three drifts. PR 4145
  merged SBX-2d (`d53b5a4937`). §0d and §5.2 now say that `SANDBOX_ROUTES`
  comes from the rows with `sandbox=True`. The anchor of `_email_entries` is
  `activities.py:399`. Docs only.

- 2026-12-10: SBX-12d (task 6010) built dark, with no migration. The store
  function `packages_store.remove_member_pin` and the route
  `DELETE /studio/packages/{id}/pin` let a member remove their own repair
  pin. The route does not read `user_tool_repair_others` (answer q2b).
  §12.12 SBX-12d holds the rows D1 to D10.

- 2026-12-10: SBX-12d (task 6010) specified, with no code. The Opus audit gave
  NO-GO until the owner answered Q1 and Q2 (answer `58b1795d`: q1a and q2b). A member
  removes their own repair pin with `DELETE /studio/packages/{id}/pin`. The
  store function `remove_member_pin` holds the path. SBX-12c is merged dark
  (PR 4280, `de5c88c9b1`). §12.12 SBX-12d holds the rows D1 to D10.

- 2026-12-10: SBX-12c (task 4889) built dark, with no migration. The owner
  answered q1a, q2a, q3a, q4a and q5a (answer `f65387c5`). A member who runs a
  tool of another member gets one repair while `user_tool_repair_others` is
  on. `packages_store.persist_member_repair` writes version N+1 into the
  package of the owner and pins it to the member. The pin branch of
  `runnable_tool_files` follows q1a. §12.7 decision 5 and §12.12 hold the
  rows D1 to D13. The setting stays off.

- 2026-12-06: task 5381. `REDACTION_SHAPES` takes a PEM private key block,
  with or without its END line, and the value of a `password` or `passwd`
  pair. A cap cut in a PEM body leaves no body line now. The password rule
  keeps prose, a column name, code and a scrubbed value (§12.12 decision 4).
  The rule changed in a fix round. A key can have text before `password`.
  A quoted value skips an escaped quote, and `=>` is a separator. The PGP
  and SSH2 key forms count. The Agent Registry scrub writes one clean
  marker. In a third round, the two password rules skip only the exact
  markers. The rows of a key block take the armor headers. The password
  row takes `\'`, a triple quote and a value in JSON encoded up to three
  times. In a fourth round, a marker protects only a whole value, and the
  armor headers of a block inside JSON go. §12.12 decision 4 lists the
  limits that stay open. In a fifth round, a quote after a bare marker
  no longer ends the value, and the "named secret" row reads a marker
  in quotes.

- 2026-12-05: task 5376. The compute stdout gets the model scrub in
  `run_compute_bound`, so the remote broker unit gets it too. A stream that
  the cap cut drops the token-like run at its edge. After a signal end, a
  timeout or no rc, the stdout and the stderr drop it too. A PEM body and
  a `password=` pair stay open for task 5381 (§12.12 decision 4).

- 2026-12-05: task 5354. `CappedOutput.text` drops the token-like run on
  each side of the cut, and the marker counts it. `_smoke` puts `pkg/` back
  after each smoke command. `_revoke` tries `revoke_step` once more, and a
  second fault ends the build with `smoke_revoke_failed`. The compute
  stdout scrub stays open (§12.12 decision 4).

- 2026-12-04: task 5057, the route of SBX-G10 (owner answer `bc0016e4`):
  WireGuard from the Hostinger gateway to `aroh-sandbox-1`. The box dials out
  through Cloud NAT. `scripts/sandbox_box/wireguard.sh` is the box end, and
  `deploy/hostinger/sandbox_wireguard.sh` is the gateway end. Docker TLS on
  2376 allows one source, `10.77.0.1`, in on `wg-sbx`. Fence SBX-F34 covers
  both ends.

- 2026-12-04: task 5057 (SBX-BOX). `scripts/sandbox_box/` scripts each change
  to `aroh-sandbox-1`: the egress firewall, the image build, the hardening of
  the daemon, the prune timer and Docker TLS on 2376. Each changing step
  refuses without its gate. Fence SBX-F34. The owner said yes to WS43-G1, G2,
  G4 and G5 and the box half of SBX-G10 for this box (answer `5e02b2bd`).
  The default runtime stays `runc` for the proxy. `docs/gcp_aroh.md` §4a
  holds the steps.

- 2026-12-02: SBX-20c (task 3981) built dark, with no migration and no flag.
  The owner answered call O4 with `run_flag` (answer `cf77359e`). A run that
  reads outside text gets a run mark (`egress.mark_run_outside_text`).
  `build_tool` reads it beside the session mark, so such a run shows the
  build card. Repair round 2 changes the shape to fail closed. ONE seam
  marks the run at each tool call, unless the tool is on a short clear list.
  An eviction fails closed too (§12.8, done-when 21 to 29).

- 2026-12-02: SBX-7a (task 3806) built dark. Console migration 039 seeds the
  task `sandbox` (seconds) and the hidden tier `tier-sandbox`, and no rate
  row. The capability `sandbox_meter` opens `POST /sandbox/steps/admit` and
  `POST /sandbox/steps/record`. A missing price answers 409
  `sandbox_unpriced`. The admit checks the cap also with the spend gate off.
  §12.9 records the points that the build decided. The Console org id is not
  the tenant org id, so both doors return the slug.
- 2026-12-04: SBX-7a repair after review. A sandbox hold stays until the step
  can no longer record. A late record bills no more than the balance. The
  record bills the org of the `sandbox_step` row that the admit wrote, for
  its run, and only for the same box and member (else 409
  `sandbox_no_admit`). Migration 039 now creates that table. The log lines
  carry their fields in the text.
- 2026-12-04: SBX-7b (task 3806) built dark. `acb_skills/sandbox_meter.py`
  holds `metered_step`. `start_build`, `start_run` and `compute_run` admit
  each step at the Console before the lease, and record it after. The
  setting `sandbox_meter_mode` is `off` by default. Off outside dev, each
  step is refused. `user_tool_runs.credits` holds the bill. §12.9 records
  the points that the build decided. No tenant migration.
- 2026-12-06: task 5511 built on branch `sbx-7c`. The owner amended §12.9
  decision 9: "sandbox is part of everyones subscription. only the AI usage
  is mirrored". The mode `included` runs each step in every env, with no
  Console call and no key. It logs `sandbox.meter.included`. The local caps
  bind. No migration and no flag flip.

- 2026-12-02: SBX-6c (task 4801) built dark, with no migration and no flag.
  A code package is a package whose live version holds `files`. Its group
  install and its share with people get 409 `approval_required`. The 409
  holds until another holder approves the live version. The rule is
  `InstallTarget.approval_required`, and `_approval_gate` applies it. The
  lock reads the live version in a second statement, so a publish during
  the wait cannot pass the gate. A TS screen version gets the text
  `SCREEN_REVIEW_WAITS`. `GET /studio/approvals/{id}/versions/{n}` calls
  `tool_version_for_review`. It gives a holder of `studio:publish` one
  pending version: the files, the scopes, the packages and the last 5 runs.
  An archived package shows nothing. The read shows each file of a version
  (G8.md decision 5). The refusal of an approve of a TS version stays.
- 2026-12-07: STU-CF-1a (task 5543) built dark, with no migration. The 409
  of SBX-6c above holds until a holder approves the live version. With
  `STUDIO_SELF_INSTALL_ORGS` on, that holder can be the owner, in the org
  install only (`package_host.md` §6.2). The owner decided it on epic 5541,
  in the words "yes go". A version approved this way opens the group install
  and the share with people inside the org. A tool version gets no self move.
- 2026-12-09: task 3427. §12.12 records the answer `38c0017b` of Vijay
  (2026-12-02). Decision 1 is option (ii), and decision 3 is option (a).
  Option (b) and done-when 4b are gone. The status text marks SBX-6d (PR
  3740) and SBX-7c (task 5511, PR 3964) merged dark.
- 2026-12-02: SBX-21 spec (task 3982). §12.11 holds the full slice from the Opus
  audit of 2026-12-02. §12.8 follows the merged SBX-20b (PR 3415) and adds
  SBX-20c, the owner call O4 about outside content.
- 2026-12-01: specs for SBX-20 (§12.8), SBX-7 (§12.9) and SBX-15b (§12.10), from
  three Opus audits of 2026-12-01 (tasks 3981, 3806, 3817). SBX-6a (PR 3380) and
  SBX-20a (PR 3381) are merged dark.
- 2026-12-02: SBX-6b (task 4800) built dark: the one run read
  `runnable_tool_files` (the owner, the repair pin, the widest approved
  install), the allow list `user_tool_share_orgs` and its reload row.
  `live_tool_files` is gone. `resolve.INSTALL_REACH_SQL` now holds the reach
  rule, and `INSTALLS_SQL` ends with it. No flag is flipped.
- 2026-12-02: SBX-12 spec (task 3427, docs only). §12.12 splits SBX-12
  into SBX-12a, SBX-12b and SBX-12c, from the Opus audit of 2026-12-02. It
  proposes a decision for each of the four gaps, for review by Vijay. §6.7
  and §2 get the anchors `mutation.py:47` and `:356`, and §6.2 gets
  `settings.py:1544` and `:1545`. The review round of 2026-12-02 makes the
  entry a decision for Vijay. It scrubs the dir of the failed run, keeps a
  stored run that passed, and moves the claim into the build block. The
  repair version takes the manifest of version N, not the draft. Review
  round 2 checks the pause and the gates after the card and under the row
  lock. It reads version N through a new locked SELECT, and it binds the
  card to the member. It shows why `/tmp` starts empty, and it marks the
  narrowing of the door 5xx signal for Vijay's decision.
- 2026-12-01: SBX-6a (task 4799) built dark: the one gate `tools_enabled`,
  the deny list `user_tool_disabled_orgs`, its reload row and the reaper
  clause. No flag is flipped.
- 2026-12-01: SBX-6 spec (task 3805). §12.7 holds the full slice in four
  PRs, from the Opus audit of 2026-12-01. §8.1 and §8.3 now match it. §4.6
  records the owner waiver of BH-3 for rung 6a′ only. The header and §0c now
  show SBX-4a and SBX-5c1 as merged.
- 2026-10-19 — Drafted from the owner's choice of "A full capable sandbox"
  and the nine tasks #234 to #242. Nothing built.
- 2026-10-27 — ACTIVE. The owner deferred the calls of §14 to the
  recommendations, and D130 records them. The board row is WS-TO.
- 2026-11-07 — D187 (SBX-0b, task 1962). A user tool is an AI Studio
  package, and a sandbox serves one chat thread for a short time. A tool that
  fails gets one repair, at three levels. A tool reaches all of Metorite only
  as reviewed repo code. Production runs on a dedicated sandbox box. New
  slices SBX-12 to SBX-17. Nothing built.
- 2026-11-19 — D227 (SBX-0d, task 3786). The owner chose the beta orgs for SBX-9 and
  SBX-G1, and put rung 6 ahead of rungs 1 to 5. The home-server pilot is
  withdrawn. D85 stands, and no owner gate opens. §0c holds the sub-rungs 6a
  to 6f, the critical path, the cross-org escape control and two new gaps.
  Nothing built.
- 2026-11-19 — D227, round 3 (SBX-0d). Rung 6a′ adds the compute run, SBX-18
  and SBX-19, as the first production rung. Fences SBX-F25 and SBX-F26. Task
  numbers are in the §12 rows.
- 2026-11-19 — D227, round 4 (SBX-0d). Production shows open signup, so the entry is a list. Control (b)
  is an org lock across every target. The compute target joins the scope seam
  (SBX-G13). SBX-15 splits into 15a and 15b. An escape that stays on the box is
  an open risk for the owner.
- 2026-11-19 — SBX-8 and SBX-15a built dark (tasks 3807 and 3430). The broker
  takes `sandbox_runtime` and the `docker-remote` backend. The org lock binds
  every target, the compute target of SBX-18 too. Fence SBX-F21.
- 2026-11-25 — SBX-15c built dark (task 3819). The broker scrubs the compute stderr.
  A failed sweep removal and a timed-out `docker run` go to the orphan record.
- 2026-11-26 — D233 (SBX-0e, task 3980). AI Studio is unpaused. PC lanes
  take rung 6, and Ishaan's lanes take rungs 1 to 5. New slices SBX-20 and
  SBX-21: the build in the same turn, with one progress line. §0d holds the
  open points of the build card. Nothing built.
- 2026-11-26 — SBX-0f (task 3996). Status refresh only: the header, five rows
  of the §0c critical path, one line anchor, the §12 rows of SBX-18 and SBX-19,
  and the INDEX row. No rule changes.
- 2026-11-26 — SBX-0g (task 4000). The owner answered the build card question
  of SBX-20 on task 3981 (answer `8c7fc3a3`). §0d, SBX-F27 and D233 record it.
- 2026-11-26 — SBX-13 built (task 3428). The door client `metorite_door` is in
  the sandbox image, read only. Fence SBX-F22. The §0c row of SBX-13 says so.
- 2026-11-26 — SBX-2 built dark (task 3801). Migration 503 adds
  `sandbox_capabilities`. The sibling of branch 0 reads `X-Sandbox-Capability`,
  and `SANDBOX_ROUTES` opens 68 GET rows. The flag `SANDBOX_DOOR_ORGS` stays
  off. The member purge deletes her capabilities. SBX-F22 now reads the real set.
- 2026-11-26 — The SBX-1 audit (task 3800). §6.1, the `search` row of §7.1,
  §7.4, the Revoke row of §8.1, the rows SBX-F7, SBX-F8, SBX-F18 and SBX-F23,
  and §12.1 follow its eleven decisions. SBX-1 splits into SBX-1a (the store,
  the path and the route) and SBX-1b (the gap view on `/studio`, task 3984).
  `user_tool_runs` moves to SBX-4. The header and the critical path of §0c
  now say that SBX-18 and SBX-19 are built dark.
- 2026-11-26 — SBX-1a built dark (task 3800). Migration 504 adds `tool_gaps`.
  `FindTools` takes the hook `on_gap`, and `orchestrator/tool_gap_path.py` is
  the no-match path. `gateway/studio/tool_gaps.py` writes and reads the rows,
  and `GET /studio/tool-gaps` serves an approver. The flag
  `user_tool_find_enabled` stays off.
- 2026-11-26 — SBX-1b built dark (task 3984). The Studio page shows a read-only
  Tool gaps section. It draws nothing while the route answers 404 or 403. A
  failed first read in a browser that never saw a 200 draws nothing too.
- 2026-11-26 — SBX-4b spec (task 3986). §12.4 specifies `build_tool`, the
  build session and the smoke test. SBX-4b1 (task 3986) is the step engine,
  and SBX-4b2 (task 4049) is the chat half. SBX-4b waits for WS-43g1 (PR
  2887). No slice takes a half with no network. The §12 table gets the rows
  SBX-4a and SBX-4b. The header and three rows of §0c name the merges of
  SBX-1a, SBX-1b, SBX-2 and SBX-13. §5.2 and §8.4 show the stamp form of
  §12.2 decision 12, which SBX-3 confirms.
- 2026-11-26 — SBX-4b audit fixes (tasks 3986 and 4049). The round opens one
  host at a time, and the owner confirms it (SBX-Q2 residual). The `tools`
  mounts use their own subfolder. The door counts a refusal by token. The
  run rows keep a deleted chat as NULL. §5.1, §5.5, §6.1, §6.2, §6.9 and the
  SBX-5 row follow §12.4.
- 2026-11-26 — SBX-4b1 parts (a), (b) and (c) built dark (task 3986, branch
  `mt-d0a57ed5-sbx4b1-abc`). The door counts each of the four refusals by
  token hash before it sends the status, and `door_counts` reads the counts.
  Migration 506 adds `user_tool_runs` with FORCE RLS, its one store and its
  member purge entry. `register_agent` refuses `user-tool` and `compute`. The
  store digest changed, and its pin waits for a named Opus review.
- 2026-11-27 — SBX-3 spec (task 3802). §12.5 specifies the writes held for a
  card. It records four owner answers. B1 and B2 are task 3802, answer
  `55b542fc`. The SBX-Q2 residual is task 3986, answer `fd97a2bd`. The
  network of each run is task 4009, answer `b5dbe733`. It decides B3 to B8.
  SBX-3 splits into SBX-3a (task 3802) and SBX-3b (task 4084). §5.2, §5.3,
  §5.5, §6.4, §8.4, §11 and §12.4 follow. The header, the §0c row and the
  rows SBX-3, SBX-4b and SBX-5 follow too. `ai_studio.md` §3.7 follows B1.
  No code.
- 2026-11-27 — SBX-3 audit fixes (tasks 3802 and 4084). `POST /projects/tasks/bulk`
  leaves the write rows, so 29 rows open. A batch refuses an `agent:`
  assignee. Only the run phase may hold a write scope. The proxy cut of 60
  seconds goes to WS-43g2 (task 4070). The card uses the `timeout_s` of
  `request_confirmation` and the one receipt seam. §12.4 names the merge of
  PR 2896 and WS-43g2. `ai_studio.md` §19.3 follows the door batch.
- 2026-11-27 — SBX-3 delta audit fixes (task 4084). The act returns after
  `decide`, and `POST /sandbox/held/results` gives the results of each card
  later. So a batch with two cards shows both. The card waits only the time
  left to the deadline of the batch. The client hides the new event.
- 2026-11-27 — WS-43g2 spec (tasks 4070 and 4092). WS-43g1 merged dark
  (`d2bffe963`, PR 2887). WS-43g2 splits in two. WS-43g2a (task 4070) is
  the network of each run and the door read timeout. WS-43g2b (task 4092)
  is the live tool and the card. SBX-3a owns `sandbox_approval_timeout_seconds`,
  and SBX-3b owns `timeout_s`. WS-43g2b uses both. §0c, §2, §4.2, §6.9, §12.4,
  §12.5 and the SBX-4b row follow. No code.
- 2026-11-27 — WS-43g2a built dark (task 4070, branch `mt-8d60758e-ws43g2a`).
  Each grant gets its own egress network, and a revoke removes only its own
  network. A full address pool refuses the grant. The proxy reads the door
  for the card wait plus 30 s. The SBX-4b rows follow. It is not merged.
- 2026-11-27 — SBX-3a built dark on its branch (task 3802). It is not
  merged. The pins of the two digests change, and the Opus review and the
  independent verification are owed. The setting
  `sandbox_approval_timeout_seconds` is in `settings.py`. The flag
  `sandbox_door_orgs` is in `flag_registry.py`, not beside it. The ticket
  functions are in `sandbox_capabilities.py`, because the door reads them.
- 2026-11-27 — SBX-3a fix (task 3802). The batch refuses an `agent:`
  assignee in any assignee field of a write row. The move row joins the
  create and the set-assignees rows, and a fence walks each body model.
- 2026-11-27 — SBX-3a review fixes (task 3802). The batch refuses a row path
  with a `.` or an empty segment. One batch is open for each capability. The
  batch refuses a row that sets `check_text`. A fence holds the rule of no database
  session for the wait. The answer of a direct write is the fixed code.
- 2026-11-27 — SBX-3a: the commit after 44d12c5cb0 names the Opus review
  and the independent verification of the two digest pins (done-when 17).
- 2026-11-27 — SBX-3a merged (`8b249bbb7`, PR 2926). The audit of SBX-3b
  (task 4084) gave GO-NARROWED with six spec defects. Decisions 7 and 8 now
  hold the fixes:
  - the answer record for an org of `SANDBOX_DOOR_ORGS`
  - the meaning of an open card, and the owner and thread check of the act
  - the results and their TTL
  - the timeout of `metorite_door.batch` and its fence
  - the internal bearer of the held routes, and a fence for code text on the card

  Done-when 26 and 27 are new.
- 2026-11-27 — SBX-3b built dark (task 4084, branch `mt-b8fbec0f-sbx3b-card`).
  It is not merged. Done-when 26 now names 403 `sandbox_read_only` for a
  capability, because the pinned gate answers first. The batch timeout of the
  door client is the constant 360 seconds.
- 2026-11-27 — SBX-4b1 step engine built dark (task 3986, branch
  `mt-d0a57ed5-sbx4b1-engine`). It is not merged. Decisions 1 to 8 are in
  `sandbox_broker.py` and `acb_skills/user_tool_build.py`. Done-when 8 to 27,
  8b, 14b and 18b pass. The audit fixes of §12.4 land with it:
  - SBX-4a and SBX-3b are recorded as merged, and the anchors are new.
  - Decision 3 names one network for each grant, so a round makes two.
  - Decision 6 adds the `tools` branch of `measure_workspace`.
  - Decision 7 names the code that SBX-3a chose for a smoke write.
  - Done-when 9 gives the pip proof through the proxy to SBX-4b1, on a stub
    index. The real PyPI path stays with WS-43g3.
  - A source scan holds the engine dark until SBX-4b2 lifts it with its card.
- 2026-11-28 — SBX-4b1 merged dark (`c3b6b6141`, PR 2961). The audit of
  SBX-4b2 (task 4049) gave GO-NARROWED. Part A (the gap store and the gap
  id) is cleared. The edits B1 to B8 clear part B. The gate is the agent
  `orchestrator` in a pack turn, not a `tool_scope`. The card waits the
  setting and checks the gap again. The session command holds no grant and
  no token. A new scan replaces the dark scan. `dev_up.sh` gains one opt-in
  switch for the demo. Done-when 36a to 36d are new.
- 2026-11-28 — SBX-22 (task 4173) is a new row after SBX-5. A need that the
  sandbox fills twice becomes a core-tool candidate (cohesion rule 3, task
  4163). SBX-4b2: the anchors of decision 12 and the text of done-when
  29 follow the verify.
- 2026-11-28 — §12.6 holds SBX-5 (task 3804). Its audit gave NO-GO as one
  slice. §12.6 closes D1 to D9. It splits SBX-5 into SBX-5a (migration 520),
  SBX-5b (a read-only tool) and SBX-5c (a tool that writes). The lane decided the time of a run command (600 s), the host
  package checks, the licence refusal and the layer rule's move to B8.
- 2026-11-28 — §12.6 follows the delta audit. Decision 7 keeps the rules of
  `ai_studio.md` §19.5 and adds the fail-closed rule. The interim licence
  refusal is recorded in §19.5. The two package-check hosts join SBX-G8 and
  SBX-9. Gaps G1 and G4 go to the SBX-5b pre-work.
- 2026-11-29 — SBX-5a merged dark (PR 2982, `541b395f37`, migration 534).
  The pre-work of SBX-5b (task 4231) closed the gaps G1, G4, G6, G7 and G8
  in §12.6 decisions 10 to 15. It wrote the done-when 7 to 25 of SBX-5b and
  26 to 30 of SBX-5c. Each has one named test. The fences are SBX-F31 and
  SBX-F32. Docs only.
- 2026-11-29 — The Opus audit of the SBX-5b pre-work gave GO-NARROWED, with
  15 blockers. §12.6 closes them. A run command keeps the shared clamp of
  300 s, so the broker does not change. The first run gets its own
  capability and budget. Persist stores the checked copy only. `run_tool`
  runs only a package of its own member. SBX-5b splits into SBX-5b1 to
  SBX-5b4. §7.1, §7.2 and `ai_studio.md` §19.5 carry the amendments. Docs
  only.
- 2026-11-30 — The Opus audit of SBX-5c gave NO-GO as written, and
  GO-NARROWED for the run half. §12.6 splits SBX-5c into SBX-5c1 (task
  4232, the run half) and SBX-5c2 (task 4567, the build half, with B3
  open). SBX-5c1 edits `watch_held` (B1). Decision 9 names the line of
  done-when 30 and its seam (B2). The status header agrees with the body
  (B4). Done-when 36 to 42 are new.
- 2026-12-09 — The slice audit of SBX-5c2 decided B3 part (a) as option
  a1, the dry batch. SBX-5c2a (task 4567) is built dark on branch
  `sbx5c2-mt-8aee071e`, with done-when 43 to 45, 46 and 46b. B3 part (b)
  waits for the answer of Vijay on task 4567.
- 2026-12-09 — The owner decided B3 part (b) as option b1 (answer 67ded74d,
  task 4567): the first run of a new write tool is dry. Then `run_tool` makes
  each write behind a card. SBX-5c2b is built dark on branch
  `sbx5c2b-mt-8aee071e`. The build card shows the write scopes, the package
  check takes only those scopes, and `_judge` counts the dry writes of the
  approved scopes. Done-when 26, 27, 40 to 42 and 47 to 49 have tests. The
  P3 notes of decision 9 changed: the stray process and the second cancel.
- 2026-12-10 — The Opus spec audit of SBX-12b (task 4888) gave GO-NARROWED.
  The outline of §12.12 was too thin to build from. §12.12 now holds SBX-12b1.
  It holds the scope, the non-goals, the files, the commands, the failure
  modes of the code and the done-when rows D1 to D9. The rows D1,
  D2, D5 and D8 are final. The rows D3, D4, D6, D7 and D9 wait for the owner
  answer to Q1 and Q4. The same change repairs the status drift. SBX-12a
  merged (PR 4158, `3115e58c83`) and SBX-5c2b merged (PR 4175,
  `851161116d`). The cite of `_check_tool_json` moved to `:572`. Docs only.
- 2026-12-10 — The Opus spec audit of SBX-12c (task 4889) gave NO-GO for
  code until this change and the owner answer. §12.12 now holds the rows D1
  to D13, the store function `persist_member_repair`, the files and the
  commands. The rows D1, D4, D7, D9 and D12 wait for the owner answer to Q1
  to Q5 (question `b9061c92`). The same change repairs the status drift.
  SBX-12b1 merged (docs PR 4209, code PR 4251, `668e5bc84a`). §8.2 names
  the one exception for the pin of an author. Docs only.
