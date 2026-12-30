# One assistant: context that survives, and tool packs

**Status:** ✅ ACTIVE (2026-10-25). Board: **WS-67**. Decisions: **D116**, **D117**.
OA-1 and OA-2 are BUILT (PR #1341, 2026-10-25, "As built" below). OA-4 is
built, dark behind `CHAT_CONSTRAINTS` (2026-10-25, "As built" below). OA-5
is BUILT (2026-10-25): the report is `docs/one_assistant_measure_2026-10-25.md`.
TS-5a is BUILT (2026-11-14, task 3288): the Studio chats and the checks of the `search` arm, scripted only, in `evals/one_assistant_measure`. TS-5b is BUILT (2026-11-15, task 3289, stacked on TS-2a PR 3): the `find_tools` plans, the scripted pass of the `search` arm and the cap chat `stu_cap`. No live run, no spend.

**Task 6857 is BUILT (2026-12-25, not merged).** `create_project` is in `projects-bulk`. A named pack comes back after the cap loop, and leave order 6 lets one Projects pack replace its sibling (§11.5.4).

**CAPS-2 is BUILT (2026-12-06, task 5429, owner order).** It raises the spawn caps of §6.2 and the store caps of §7.1. The new values are in §6.2 and §7.1. The older "As built" notes keep the values of their date.

**RSA (owner, 2026-11-30).** The owner retires the specialist assistants of CRM, Email and Projects. §10 holds the audit RSA-1 (task 4549) and the slices RSA-2 to RSA-4. It proposes a new gate in place of the gate of OA-10 (§4.3.4).

RSA-2 is BUILT, dark behind `SPECIALISTS_RETIRED_ORGS` (2026-11-30, task 4550, "As built, RSA-2" in §10.7). It retired Email and Projects. RSA-2c added WhatsApp and RSA-2a added CRM. The flag flip is OWNER-GATE.

**STL (owner, 2026-12-01).** §11 is the design of seamless tools (epic 4674, task 4675). It is DESIGN, and it changes no code. It loads packs by a token budget, swaps them in silence, and keeps an index of every pack in view. No text tells the member to ask again. D244 records the choices that the owner delegated. Rung 0 is STL-1 (task 4679), dark behind `SEAMLESS_TOOLS_ORGS`.

**STL-6 (task 4686) is BUILT (2026-12-01)**, dark behind `SEAMLESS_TOOLS_ORGS`. The unknown-name path loads the pack of a tool that the run does not hold.

**As built, task 3649 (2026-11-17).** The measure holds a tune split and a held-out split. The tag `holdout` marks a held-out chat. A results file keeps counts only for the held-out rows. The rows go to a sibling file, and no fixer brief names it. `run --compare B.json,A.json` prints the flips and the noise of B. It exits 0 only when A wins.

A wins when each `case:<k>` chat passes both repeats of A and the tune gain on `t2874` is at least `max(2, n + 1)`. Neither the held-out count nor the email count may fall by more than the noise `n`. The README of `evals/one_assistant_measure` holds the rule.

Task 2874 adds seven chats of the owner chat of 2026-11-11, with their checks, in `evals/one_assistant_measure`. The switch `--mirror-prod` sets the chat flags of production in the eval process only. Scripted only, no live run, no spend.

§9 (task 1648, 2026-11-04) is a design for a way through a held chat: slices WT-1 to WT-6. WT-1 is BUILT, dark behind `CHAT_CONTINUE_ORGS` (2026-11-05, task 1684, migration 345). WT-2 is BUILT, dark (task 1686). WT-3 is BUILT (2026-11-07, task 1687). WT-6a is BUILT, dark behind `HELD_CLASS_C_ORGS` (2026-11-07, task 1690). WT-4 is BUILT (2026-11-07, task 1688, "WT-4 as built" in §9.4). It has no flag of its own and goes live with `TOOL_PACKS` (owner approval 2026-11-27, task 1688). WT-5 and WT-6b are not built.

WT-1b is BUILT, dark behind `CHAT_CONTINUE_ORGS` (2026-11-07, task 1685, PR 1920). The owner accepted its HTML gap in writing on 2026-11-08 (§9.4).

OA-8a is BUILT, dark behind `TOOL_PACKS` (2026-10-27, "As built, OA-8a" in §4.3.2). The flag flip is OWNER-GATE.

OA-8b is BUILT, dark behind `TOOL_PACKS` (2026-10-28, "As built, OA-8b" in §4.3.2). The flag flip is OWNER-GATE.

OA-8f is BUILT, dark behind `ORCHESTRATOR_FLOOR_TRIM` (2026-10-28, "As built, OA-8f" in §4.3.2). The count fixes and the pack cues need no flag. The flag flip is OWNER-GATE.

OA-8g is BUILT (2026-10-29, "As built, OA-8g" in §4.3.2). It repairs the pack rules, two load word lists and the spawn cue that OA-8e run 2 found. The Projects packs and the sub-agents stay dark. The CRM rule change rides with the CRM pack.

OA-8h is BUILT (2026-10-29, "As built, OA-8h" in §4.3.2). It repairs the Projects pack rules and two harness words that OA-8e run 3 found. The Projects packs stay dark.

OA-8i is BUILT (2026-10-30, "As built, OA-8i" in §4.3.2). In one turn it refuses a hand-off to an owner after a write tool of the owner's pack, and the reverse. Both directions hold only while the owner's specialist tool stays in the run, so today they bind the Projects owner only. It has no flag of its own and acts only in a run that `TOOL_PACKS` serves. The OA-8e report counts a refused hand-off on its own row.

Task 1533 NARROWS OA-8i (2026-11-03, "Narrowed, task 1533" in §4.3.2). After a hand-off ended and reported its calls, a pack write refuses only when the hand-off did the same kind of write.

Fix MT-1228 (2026-10-31): the seven reminder tools left `projects-bulk` (28 to 21 tools) for a new pack, `projects-reminders` (7). A "remind me" turn had loaded the core pack only, and the model made a private task. The core pack could not take the tools, because it fills the 110-tool cap beside `email`. The new pack loads on the words `remind`, `remind me`, `reminder`, `reminders`, `nudge me`, `ping me`, `alert me` and `don't let me forget`. It carries the same flag, `TOOL_PACKS`.

OA-8e RAN LIVE and is NOT MET (2026-10-28, `docs/one_assistant_measure_oa8e_2026-10-28.md`, harness at `9912eee5a`). On the app turns that are not email, the pack arm passed 38 of 70 and delegation 52 of 70 (CRM 14 of 24 against 19 of 24, Projects 21 of 38 against 29 of 38). Stop results 1, 2 and 11 occur. The pack arm is 2.6 times faster per turn and 32 percent cheaper. Causes: the model loads a pack it lacks only 3 times in 70 turns and never in the miss chats, it skips the bulk pack for several new tasks, it hands off after it loaded the plan or structure pack, and on a Projects page the plan and structure packs do not fit beside the core pack. The run also shows harness defects to repair first: fixture gaps, checks that count a refused call, the `crm_report` annotation, and dev-database reach through the memory tools. The fan-out chats and the `packs+spawn` arm were skipped. OA-10 must not start. Phase 3 (2026-10-29) wires the fan-out chats and the `packs+spawn` arm in the harness (fixtures for the web tools, a worker plan, ten invoices, the `spawned`, `not_spawned` and `items_contract` checks, stop results 9 and 10). No second live run yet. Run 2 (2026-10-29, `docs/one_assistant_measure_oa8e_2026-10-29.md`, base trim on for both arms) is still NOT MET. Pass counts: packs 74 of 105 against delegation 70 of 105 on app turns (CRM 28 of 36 against 23, Projects 41 of 57 each). Stop results 1, 5 (the model loads a pack itself on 21 percent of app turns) and 11 (7 model-choice hand-offs) occur. The main assistant never spawned on the research chats (0 of 6), so sub-agents are not measured. OA-10 must not start.

OA-9b and the OA-9a worker half are BUILT, dark behind `SPAWN_SUBAGENTS_ORGS` (2026-10-28, "As built, OA-9b" in §4.5). The flag flip is OWNER-GATE.

OA-9b hardening is BUILT (2026-10-28, "As built, OA-9b hardening" in §4.5). It closes the seven faults of the Opus review. The flag flip stays OWNER-GATE.

PERM-1b (task 5527, 2026-12-07, dark behind `PERM_READ_GRANT_ORGS`) amends the OA-7b hold. In a member's chat that read mail, a held pack keeps each platform read of its owner, and each write and send stays dropped. The owner said: "Those kinds of restrictions should not be there across the app." `agent_architecture.md` §12.2 item 35 owns the rule. D-number: requested in the PR.

Task 6023 (2026-12-10, the same flag) amends the MCP rule of layer (b) and of `find_tools`. With the flag on, a mail pack loads in a run that holds a connected system. `_beside_mcp` refuses only where `tool_packs.mail_joins_connected` is False. `agent_architecture.md` §12.2 item 36 owns the rule.

Task 2492 NARROWS the pack mark (2026-11-09, "Each call" in "As built, OA-7b"). Only a pack call whose answer can bring outside text marks the chat. A new `send_email` leaves the chat clear. `send_draft`, `schedule_send` and `manage_inbox` mark, because their answer can quote a draft or a mail. The map is `tool_packs.PACK_OUTSIDE_TEXT`, and the fence is `tests/unit/test_pack_outside_text.py`.

Task 4053 is BUILT (2026-11-27). The map keys on the pair `(owner, tool)`, so two owners never share an entry. `tests/unit/test_pack_outside_text_digest.py` pins the source of each tool that does not always mark, and of the helpers that build its answer. An edit fails that test until a person classifies the tool again.

Task 4053 has known limits. The walk covers the helpers of the same module. It also covers the named cross-module pins: `draft_choice.describe`, `draft_choice.report` and `card_revise.target_state`. It does not cover other imported seams, such as `refusals_as_text`, `ask_tools` and `UntrustedFrame`. It does not cover the gateway routes whose JSON the tools print.

OA-9c is BUILT, dark behind `SPAWN_SUBAGENTS_ORGS` (2026-10-29, "As built, OA-9c" in §4.5). A child can hold the read tools of a pack that the main assistant holds. No email tool says `read_only=True`, so an email pack gives a child no tool yet. The flag flip stays OWNER-GATE.

OA-9f is BUILT, dark behind `SPAWN_SUBAGENTS_ORGS` (2026-10-30, "As built, OA-9f" in §4.5). It changes the rule of §6.3 from a count to a kind of job. A child reads long material or runs a chain of steps. The main assistant makes light reads itself, in parallel. The flag flip stays OWNER-GATE.

Task 6072 is BUILT (2026-12-11, §4.1.3). Each text reader of an attachment runs in
a confined child process, and no reader runs in the gateway. It has no flag.

Old Office files, Outlook mails and more kinds of image are BUILT (2026-12-11,
task 6040, §4.1.4). They have no flag.

OA-3 is built and ON by default (`ATTACHMENT_OCR`, task 6040, 2026-12-11). The
three conditions of §4.1 are built too (C1, C2 and C3). The probe of §4.1.2
ended in PASS on the production box. OA-6 is DECIDED (D117,
2026-10-26): yes, for all apps. §4.2 (OA-7), §4.3 (OA-8) and §6 (OA-9) hold
the design of 2026-10-26, with the owner's answers. Each slice waits for an
audit. OA-7g shipped live (PR #1356, `344cad4fc`). The auditor's gates and narrowings are in §4.5. Verified against code on 2026-10-26 at `1e43fc5c0`. Metorite: epic #445 in *AI Chat Interface*,
with slices #446 (OA-1) to #455 (OA-10).

OA-7a is BUILT, dark (2026-10-26, "As built, OA-7a" below). Since OA-7c the
executor reads its flag.

OA-7b is BUILT, dark (2026-10-26, "As built, OA-7b" below). OA-7c gives the
guarded builder its live caller.

OA-7c is BUILT, dark behind `TOOL_PACKS` (2026-10-27, "As built, OA-7c"
below, PR #1383). The flag is off on each box, so no run loads a pack yet.

G2 is BUILT, dark behind `CHAT_PACKS_BATCH_ORGS` (2026-11-18, task 3494,
`chat_reach.md` §3.2, "G2" in §4.2.7). The member's own WhatsApp turn holds
the read tools of its packs and no write tool. The specialist of each owner
stays. No pack of mail loads there. The flag flip is OWNER-GATE.

RX-1 is BUILT, not merged (2026-11-02, D169, "As built, RX-1" in §4.2.3). A held chat keeps the writes that a card shows, and a load makes room. It ships dark behind `HELD_CARD_WRITES_ORGS`, which is empty by default, and a merge changes no held chat until a person names an org. `TOOL_PACKS` must name `projects-reminders`, or no run loads that pack.

Task 1747 is BUILT, in review (2026-11-06, "As built, task 1747" in §4.2.3). A pack that this turn named, and a pack that the last member turn used, never step aside. A load by the model is sticky. The reach of the Projects owner counts a spare pack as free. A load moves out a pack that came in only by the words (D169 item 8, as amended on 2026-11-06). A turn that a sticky pack left at its start says so.

TS-0 (task 3190, 2026-11-14) is a design, DECIDED under D222. The owner adopted D222 as written on 2026-11-14. PR 2268 merged TS-1 (`20059a075`). TS-2a (task 3222) is BUILT, dark behind `TOOL_SEARCH_ORGS` (2026-11-15, PR 3 on the branch `ts2a-wire`, "What PR 3 holds" in §4.2.9). The flip is OWNER-ONLY (`work_plan.md` §6 D4). It is the narrowed spike, after the spec audit of TS-2 on 2026-11-14 found TS-2 as written NO-GO. The owner approved decision 11 (the Studio split) and chose "Always, in the base set" for decision 13. The model finds a single tool with `find_tools`, and the run loads that tool and not its whole pack (§4.2.9). The slices are TS-1 to TS-9, tasks 3195 to 3203, TS-2a, task 3222, and TS-1b, the Studio split, task 3207. TS-1c is optional, task 3213. The demo tasks of rungs 1 to 4 are tasks 3208 to 3211.

TS-1b is live, not dark, because it changes the Studio packs of every org. An Opus audit of TS-1b on 2026-11-14 (task 3207) found NO-GO as written. This text applies the seven edits that clear it: the golden matrix, the dark workflow pack, the Verify line, the pack fields, the surface owner, the sticky cost and the Files list. The writer re-verified the anchors on the merged tree of `7c5c0e595`. Each slice from TS-2 on ships dark behind `TOOL_SEARCH_ORGS`, and the flip is owner-only. The writer verified the anchors of TS-0 on 2026-11-14, on the branch after a merge of main at `378c65428`.

OA-7e is BUILT, dark behind `TOOL_PACKS` (2026-10-27, "As built, OA-7e"
below, PR #1389). It adds layer (b), the meta tool `load_skill_tools`.

TS-1b is BUILT, LIVE where Studio is on (2026-11-14, task 3207, "The Studio split" in §4.2.9). The `studio` pack is a core of 10 tools, and the follow pack `studio-more` holds the other 13. With search off, a Studio turn takes both packs, the core first. When both packs are sticky and tie on the use, `studio-more` leaves first and the core stays (review round 2, `_follower_first`). `studio-workflows` stays dark. The fence is `tests/unit/test_studio_split_matrix.py`, with a golden made on main before the split.

OA-7h is PARTLY BUILT (2026-10-28): the gate is NOT met, by one turn.
Run 4 (`docs/one_assistant_measure_2026-10-28.md`, with the OA-7j rules and 5
repeats) passed pack 78 of 90 and delegation 79 of 90. Without the hand-off
check, both passed 79 of 90. `no_write` on `reply_correction` turn 1 passed 5 of
5 on both arms. The pack arm handed off mail work in 1 of 90 turns, and it ran in
a median of 12.3 s against 33.9 s. The three run-3 failure kinds are fixed
(2 of 3, 2 of 3 and 1 of 3 became 0 of 5, 1 of 5 and 0 of 5). The owner decides
whether one mail hand-off after a pack load fails the gate. Run 3 (46 of 54
against 47 of 54) and run 2 (the flag `email` alone) are in the same report.
Run 1 is `docs/one_assistant_measure_2026-10-27.md`.

OA-7d is BUILT, dark behind `TOOL_PACKS` (2026-10-27, "As built, OA-7d"
below). The dock sends `surface`, and a turn from `/email` loads the `email`
pack with no email word.

**As built, OA-7d.** The surface is input 2 of layer (a). It is a hint, and it
adds the core pack of the app and nothing else.
- **The client.** `lib/shell/surface.ts` holds `surfaceOfPane` (the first path
  segment of `here.href`), `cleanSurface` and `surfaceField`. The dock passes
  `surface` to `AgentChat`, and `AgentChat` passes it to `useAgentChat`. The
  hook puts `{ surface }` in the body of the live send and of the `buildBody`
  send. The reconnect replays a run that has begun, so it sends none. A page
  that belongs to no app sends no key. Only the dock sets it.
- **The route.** `api/agent/chat/route.ts` cleans the value and puts it in the
  gateway payload. The gateway pops it, as it pops `card_answer`, and binds it
  with `tool_packs.surface_scope` in the same `with` as the typed words. A
  room, the WhatsApp path and a scheduled run bind none, so they read "".
- **The check, twice.** `tool_packs.clean_surface` is the allow-list. A value
  passes only when it is a string of at most 32 characters, a slug, and the
  `surface` of a pack. Today only `email` passes. Anything else reads "".
  `current_surface` and `begin_turn` clean it again.
- **The choice.** `Pack.surface` names the app whose core pack it is. `email`
  names `email`. `email-setup` names none, so the surface never adds it.
  `choose` loads a pack with a matching surface after the sticky packs, with
  the layer `surface`, and the cap and `allowed` still apply. So the flag
  decides what a forged value adds.
- **No new guard path.** `_start_pack_turn` reads the surface after
  `packs_on`, so a flag-off run reads no surface and no pack state. The held
  chat, `no_egress`, the card rules and the MCP skip are all downstream of the
  choice and do not read the surface. A room, a batch run and a delegated run
  start no read, so a bound surface loads no pack there.
- **Fence.** Section 8 of `tests/unit/test_tool_packs_choice.py` and
  `workbench/control_plane/src/lib/shell/surface.test.ts`. Each case names its
  mutation.
- **Not built.** The pack of any other app. Each new pack sets its own
  `Pack.surface`, and the allow-list grows with it.

OA-7f is BUILT, dark behind `TOOL_PACKS` (2026-10-27, "As built, OA-7f"
below). It adds layer (c), the pack items of the turn-kind request.

OA-7i is BUILT, dark behind `TOOL_PACKS` (2026-10-28, "As built, OA-7i"
below). With packs on, the loader replaces the specialist hand-off.

OA-7j is BUILT, dark behind `TOOL_PACKS` (2026-10-28, "As built, OA-7j"
below). It tunes three rules of the `email` pack.

**As built, OA-7f.** Layer (c) loads a pack that layer (a) missed, from the
System-1 request that already runs. It adds no model call.
- **The items.** `tier_policy.turn_kind(..., packs=...)` adds one `yes_no`
  item for each pack in `packs`, with the id `pack:<slug>`. The request
  stays one request. The two items of before keep their ids, and a request
  holds at most 20 items. A slug that is no pack gives no item.
- **What the items name.** `executor._pack_loader_offer` gives the packs. They are
  `LoadSkillTools.offered`. The items name a pack only when four things
  hold. Layer (a) did not load it. The flag allows it. No admin toggle stops
  it. It fits the caps.
  A run with no loader asks for none. That covers a shared room, WhatsApp, a
  delegated run, a sub-agent, the batch path and a run with the flag off.
  With the flag off the call to `turn_kind` has no `packs` argument, so the
  request is byte for byte the request of before. No pack state is read.
- **When no item goes out.** The items ride in the request that goes out
  anyway. A turn under 12 words, a Max turn and a turn with a pinned default
  tier send no request, so they send no item.
- **The answer.** A `yes` at or above the threshold of the effort puts the
  slug in `TurnKind.packs`, in the order asked. A timeout, a failure, a
  garbled reply, an unknown id, an off-scale confidence and a choice outside
  the options load nothing. The pack items never change the kind, its source,
  the effort or the tier. `RunTierPolicy.packs` only carries the slugs. The
  tier choice does not read them.
- **The apply.** The executor hands the answer to the loader after the tier
  wait (`executor._apply_turn_pack_items`). The line numbers `:5874-5877` in
  the design moved, and the call now sits right after
  `_tier_run = await ...`. `LoadSkillToolsProvider.before_run` then loads
  the packs, so the first model request holds the tools. The rules of the
  pack ride as an instruction of the turn, in place of the answer of a call.
- **The same builder and guards.** `LoadSkillTools._admit` holds the caps
  (3 packs, 35 tools a pack, 110 tools), the MCP rule and the call of
  `_pack_tools`. Both `_load` (layer (b)) and `load_early` (layer (c)) call
  it. A refused pack loads nothing and the run goes on. A retry of the turn
  adds the same tools and builds nothing again.
- **Sticky.** Unchanged. A load by the turn kind is not sticky. The pack
  becomes sticky when one of its tools runs.
- **The MCP rule.** MAF keeps an MCP server in `agent.mcp_tools` and adds
  its functions after `before_run`. So `load_early` passes `mcp_tools` to
  `_admit` as `extra_live`, for the MCP rule only. No email pack loads
  beside a server. The run key in the build context comes from the loader.
  A frame without the key gives the same build.
- **MAF import.** `_agent_shape` uses the private `normalize_tools`. If the
  import fails, the pack does not load. A pin test fails when MAF renames it.
- **Open.** The persona does not swap the specialist text in layer (c), as
  in layer (b), because a load adds no owner to `PackRun.replaced`. The
  cost of a longer System-1 request (a few answer tokens for each item) is
  an estimate. OA-8 should measure it.
- **Fences.** `tests/unit/test_tier_policy.py` (`TestTurnKindPackItems`) and
  `tests/unit/test_turn_kind_pack_items.py`. Each case names its mutation.

**As built, OA-7j.** Dark behind `TOOL_PACKS`. `_EMAIL_RULES` in
`tool_packs.py` grew by 323 characters (2,362 to 2,685).
- **Search first.** The reply bullet ends with the search rule.
- **Send it.** The old line "call compose_reply or send_draft at once" is
  gone. The new line sends the draft of the working set with `send_draft`.
  It allows `compose_reply` only when no draft exists.
- **No unasked draft.** A new bullet carries the OA-7g rule in the pack.
- **Run 4.** OA-7h must run again to confirm the gate.

**As built, OA-7i.** With the flag on, the loader replaces the specialist
hand-off, dark behind `TOOL_PACKS`. The rule is in the OA-7i block of §4.2.8.
- **The plan.** `tool_packs.plan_loader` is the one reachability rule. Its
  answer (`LoaderPlan`) gives the offer of `load_skill_tools` and the owners
  whose specialist leaves (`via_loader`). `_tool_injection._plan_pack_loader`
  asks it once for each run, and `_offer_pack_loader` only reads the plan.
- **The cap.** An owner is reached only when each of its packs that the run
  does not hold fits 110 tools with the specialist gone. So the discount is
  the owner's own specialist tools in the pool. At a base of 79 the owner is
  reached. At a base of 80 it is not.
- **The MCP rule.** The MCP injection runs after the packs.
  `_tool_injection._mcp_may_attach` looks ahead, with the early exits and the
  row filters of `_inject_mcp_servers`. It lists the registry rows and
  refreshes no token. A fault reads as "a server may attach", so the
  specialist stays. `MAF_MCP_ORGS=*` is on in production, so an org with a
  server in scope for the orchestrator keeps the hand-off.
- **The record.** `PackRun.via_loader` holds the owners. They join `replaced`.
  `PackRun.refusal` answers `LOADER_HANDOFF_REFUSED` while the run does not
  hold each pack of such an owner.
- **A refused load opens the hand-off.** The plan counts no granted Custom
  App action, because those join later with no cap. So the plan can reach an
  owner that the live list cannot serve. A refused load of a pack of such an
  owner answers `LOAD_NO_PATH`. The text names `call_agent` and the owner.
  The owner joins `PackRun.via_failed`, and `PackRun.refusal` gives None for
  it. So the hand-off runs for the rest of the run. The fallback is the guard,
  and the plan does not read the app grants.
- **The edge case.** A load of `email` can leave no room for `email-setup`.
  That refusal is `LOAD_NO_PATH` too, so the model hands the setup work to the
  email assistant. Next turn `email` is sticky and `email-setup` cannot load.
  The plan reaches no owner, and the rules route the setup work to the owner.
- **The logs.** `executor.packs_loaded` is logged only when a pack built, as
  before OA-7i, because OA-7h counts it as a load. The plan rides on
  `executor.pack_plan`.
- **The MCP read.** `_mcp_may_attach` calls `gateway.connections.mcp.enabled_meta`.
  It reads the rows with no header blob and no token refresh.
- **The CRM assistant.** `crm-assistant` is the second owner (pack
  `crm-records`, 9 tools). OA-8a gives it no persona bullet, and
  `tool_packs.NO_PERSONA_BULLETS` lists it. So the plan accepts that owner with
  no bullet, and the persona stays as it was. Any other owner with no bullet is
  not reached. The CRM rules say that no CRM agent exists, and the refusal
  names `load_skill_tools` and `crm-records`, so the two texts agree.
- **A held chat.** Nothing in `_start_pack_turn` or the offer excludes a held
  chat. A no-egress run and a marked chat keep the replacement. The pack loads
  held, with its held set dropped, as layer (a) does (D169). A no-egress run
  gets no MCP server.
- **Unchanged.** `call_agent_background`, scheduled jobs, workflows, the app
  rails, registry quick actions and the Copilot path.
- **Open.** The base count is an estimate before the injection. A granted app
  tool is not in it. A tool count past 110 in a run that the plan reached
  shows in the `executor.pack_request_tools` line. OA-8e can measure the gap.
- **Fences.** `tests/unit/test_loader_replaces_handoff.py`,
  `tests/unit/test_load_skill_tools.py` and `tests/unit/test_tool_packs_off.py`.
  Each case names its mutation.

**As built, OA-7e.** Layer (b) loads a pack that layer (a) missed, in the
middle of a turn.
- **The parts.** `acb_skills/tool_packs.py` holds the tool (`load_tool`),
  its `FunctionMiddleware` (`LoadSkillTools`) and its provider
  (`LoadSkillToolsProvider`). Each provider of the egress guard and the tier
  policy lives in `acb_skills` too. `_tool_injection._offer_pack_loader`
  puts the provider on a view of the run (`agent_with_providers`).
- **The MAF hook.** The middleware calls
  `FunctionInvocationContext.add_tools`. The model sees the new tools on its
  next request. The middleware catches `ValueError` and `RuntimeError`
  (§4.5, "OA-7e facts"), and then the call loads nothing.
- **Where it acts.** `_apply_tool_packs` with `offer_loader` attaches it.
  Only `executor._apply_pack_turn` passes that, so only the run that layer
  (a) serves holds the tool. A shared room, WhatsApp and a delegated run get
  none. With the flag off, no tool and no pack state change.
- **The catalog.** The description of the tool lists each pack that the
  flag allows, that no toggle stops and that the run does not hold. Each
  line is the `summary` of the family. A run that holds each such pack gets
  no tool.
- **A turn that loads no pack.** It still binds a run key and a record of
  the packs, with no pack in it. A load needs both.
- **The same guards.** The load builds through `_pack_tools`, with the run
  context of the call. The build skips each name of the live tool list. A
  load answers the rules of the pack, through the one text of
  `persona_for` (`_rules_block`). A held pack adds its hold note.
- **The same caps.** A load refuses past 3 packs, past 35 tools a pack, or
  past 110 tools on the live list. The live count holds the load tool too.
  D169: at either cap, a spare pack gives way first ("As built, RX-1").
  A refusal past a cap names `spawn_subagents` with the slug of the pack.
  The cap of layer (a) counts the load tool too, when the run offers it.
  The catalog offers a pack only if it can load. The live count is the
  base, the load tool and the packs of layer (a), less the specialists
  that left. That count plus the pack tools must stay within 110. The run
  must also hold fewer than 3 packs.
- **The run check.** A load refuses unless the frame holds the run key and
  the record of the run that offered the tool. The middleware matches its
  own tool by identity, never by name. One load runs at a time in a run.
- **A pack that the run holds.** A second load of it builds nothing, and
  its answer tells the model to call the tools.
- **Sticky on load (task 1747, 2026-11-06).** A load by the model is
  sticky from the next turn on, also when none of its tools runs
  (`note_used` in `LoadSkillTools._load`). In production, the next turn
  lost such a pack, and its call gave 'Function "create_status" not found'.
  A pack that the model loads and does not use is idle from then on. The
  cap, the step-aside and the decay can take it out. A load by the turn
  kind (layer (c)) is still not sticky until one of its tools runs.
- **The held answer.** The build reads it once, as layer (a) does. The
  strict hold within a turn stays.
- **Mail beside an MCP server.** A load of a pack of the email assistant
  refuses when the live list holds an MCP tool. A load cannot take the
  server away, and the answer sends the task to the email assistant. This
  keeps the OA-7b rule: a run with a mail pack holds no MCP tool. The
  offer cannot see an MCP server that attaches later, so the catalog line
  of a mail pack says that a connected server stops it. Precedence differs
  by layer. In layer (a) the email pack wins and the MCP server stays out.
  In layer (b) the MCP tool wins and the pack stays out.
- **A server named in the turn (CSY-4).** CSY-4 adds one reason to layer (a),
  dark behind `MCP_MAIL_PRECEDENCE_ORGS`. A turn that names a connected server
  evicts each sticky mail pack that it does not name. It acts only in a chat
  whose mail mark reads set. `chat_connected_systems.md` §3.4 holds the rule.
- **The refusal acts live.** A load of `email-setup` after `email` gives
  the run every email pack. From that call on, a hand-off to the email
  assistant gets the pack refusal (`PackRun.refusal`). The answer gives the
  line "No email agent exists to hand a task to." back.
- **What stays for the turn.** The `email_assistant` tool, the persona and
  its "Delegatable agents" block stay as they are. `PackRun.replaced` does
  not change. The next turn holds the pack by layer (a), and that turn swaps
  them. D169 ended "a load is monotonic": a load at a cap can move a sticky
  pack out.
- **Where both email packs load.** The verifier measured 52 tools in the
  live request of a flag-off run. With `email`, the load tool and
  `email-setup`, that request holds 111 tools or more, so the cap refuses
  the second load there. A smaller base can load both.
- **OA-9c.** It must read `PackRun.holds()`, which holds the packs of a
  load too, and not `PackRun.slugs`.
- Fence: `tests/unit/test_load_skill_tools.py`. It runs on
  `tests/unit/_native_maf_harness.py`, and a pin fails when MAF removes or
  renames `add_tools`.

The OA-9a parser is BUILT, dark (2026-10-27, "As built, OA-9a parser"
below). `spawn_subagents` calls it since OA-9b ("As built, OA-9b" below).
The narrowings of §4.5 stay as the record. The policy SUB-1 (Metorite #822) is in §6.8.

**As built, OA-9a parser.** `acb_skills/subagent_contract.py` holds the two
parsers of the contract of §6. No module calls them, and no flag reads them.
OA-9b builds `spawn_subagents` on them.
- **The items out (§6.4).** `parse_items` reads the one JSON object of a
  child. That object has the one key `items`. Each item has exactly the
  keys `value`, `kind` and `source`. Any other output becomes one item of
  kind `inferred`, with the source `unstructured` and the whole text.
- **The parse is strict.** An extra key, a code fence or one bad item makes
  the whole answer into that one item. So the parser loses no text of a
  child. No `quoted` mark stays beside text that the parse dropped.
- **The jobs in (§6.2 and §6.5).** `parse_jobs` checks the `jobs` argument
  against the `run_tools` of the parent. It checks the first 5 jobs. Each
  job after the fifth gets its name in one line and does not run.
- **The refusals.** A job does not run when it names a pack (§4.5, OA-9b
  item 3). It also does not run when it names a delegation tool or the
  spawn tool. A tool that the parent does not have stops it too, and so
  does a tool that is not read-only. Each refusal is one line that tells
  the model why.
- **Fix round 1 (verifier).** A repeated key in the JSON of a child makes
  the answer another shape. `json.loads` keeps the last value, and that
  would drop a quoted fact. `packs` must be absent or an empty list. So
  `0`, `false` and `{}` get a refusal. Bytes decode, and no value is stored as
  a `repr`. A call past the cap names 10 jobs and counts the rest.
- **The member tools.** `ask_questions`, `ask_user`, `request_confirmation`
  and `share_artifact` say `read_only=True`, but a child has no member to
  ask. The parser refuses them (`MEMBER_TOOLS`). `remember` stays a read.
- **The specialist tools.** `parse_jobs` takes `delegating`, the names of
  the specialist tools of the parent. They get the hand-off reason.
- **OA-9b must enforce the child tool set.** The parser only checks the
  request. Floor tools reach every run, so OA-9b must withhold and refuse
  all other tools at `tool_guard.WithholdTools` and `RefuseTools`. §4.5,
  OA-9b narrowing 1 names the mechanism: an allow-list pair.
- **Read-only.** The default check reads `tool_annotations`. A tool with no
  entry is not read-only. OA-9b can give its own check.
- **The caps.** The module holds the caps of §6.2 as constants. A fence
  makes sure that `MAX_JOBS` equals `agent_tools._PARALLEL_MAX`, the cap of
  the one fan-out.
- **The fence.** `tests/unit/test_subagent_contract.py` holds 58 cases, and
  16 mutations each made it fail. One case fails when a module of the
  platform imports the contract. OA-9b replaces that case with its one
  caller.
- **§4.5, OA-9a item 1.** `test_tool_packs_off.py` holds no OA-9a case, so
  no case moved. The worker cases wait for the worker half: the refusal with
  no job, and the worker out of the picker.

**As built, OA-9b.** The OA-9a worker half and OA-9b are BUILT, dark behind
`SPAWN_SUBAGENTS_ORGS` (2026-10-28). Nothing sets the flag. The flip is
OWNER-GATE.
- **The worker.** `apps/agents/agent-worker/` holds `agents.py`,
  `config.json`, `instructions.md` and `pyproject.toml`. The worker is in
  `gateway.routes.agent._INTERNAL_AGENTS`, and in no other list. The executor
  reads `_registry_entries()`, which puts the internal list first. The
  worker refuses a run with no job at three callers: `call_agent`,
  `_run_sub_agent_streaming` and `run_agent`. `build_agents()` never raises.
- **The pair.** `subagent_contract.child_pin(allowed)` returns the
  `WithholdTools` and `RefuseTools` pair. The worker passes it as
  `middleware=`. `allowed` is the tools of the job. This is the layer that
  counts. A model call has 4 rounds at most: `max_iterations` 3 and the final
  call with `tool_choice` `none`.
- **The tool.** `agent_tools.spawn_subagents` is an own tool of the
  orchestrator. `build_orchestrator_agent` adds it for an org on the flag.
  `_tool_injection._drop_spawn_tool` drops it at the injection seam for any
  other org. It joined `egress.DELEGATION_TOOLS`, and the orchestrator
  registers it as a platform callable. `call_agents_parallel` and
  `spawn_subagents` share `_run_branch` and `_fan_out`.
- **The caps.** 5 jobs at once, 2 spawn calls for each run (`take_spawn`,
  keyed by the `run_id` of the run binding), a job clock of 120 s and a
  fan-out clock of 180 s. Stop cancels every child, and each child has ended
  before the Stop goes on. The parent reads `parse_items` output only.
- **Where the job lives.** `bind_job` puts the `Job` on the frame of one
  child task. `executor._without_job_key` takes it out of any sub-run that
  is not the worker. `executor._job_tool_scope` makes the tools of the job
  the injection scope of the worker.
- **How a child meets OA-7i, the packs and CTX-1.** A child is a sub-run, so
  it never goes through `_apply_pack_turn`. It gets no pack, no
  `load_skill_tools` and no loader, and `PackRun.via_failed` is never read
  for it. The sub-run drops the pack keys from its context. A pack tool is not
  in `run_tools`, so a job cannot name one, and a job that names `packs` waits
  for OA-9c. CTX-1 (`tool_result_spill`) is a function middleware that
  attaches to the native agent. With `TOOL_RESULT_SPILL` `on`, it attaches
  only to an agent that holds `read_tool_result`. A child never holds it, so
  its results do not spill. The result of `spawn_subagents` never spills,
  because the tool is a delegation tool.
- **Spec drift found.** `profile_tools.WRITE_TOOLS` holds six tools since
  `profile_interview`, not five. §6.8 now says so, and the memory table has 11
  tools. A held chat that asks the untrusted-answer card also asks it for
  `spawn_subagents`, as for `call_agents_parallel`.
- **Not built.** The packs in a child (OA-9c, built 2026-10-29, below) and
  the writes in a child (OA-9d). The persona lines (OA-9e) are built, dark
  (§6.9).
- **Fences.** `test_subagent_worker.py`, `test_spawn_subagents.py` and
  `test_subagent_blocked_tools.py`. The pin
  `test_nothing_calls_the_contract_before_oa_9b` is gone on purpose. A pin on
  the known callers replaces it. 19 of 20 mutations fail the fences. The
  survivor takes out the egress filter of the injection only, and
  `_apply_no_egress` holds the same set as a second layer.

**As built, OA-9b hardening.** The Opus review of OA-9b found seven faults. None
was a P1 or a P2. Note 1 was a gate for the flag flip. All seven are closed,
and the flag stays off. Fences: `tests/unit/test_spawn_hardening.py`,
`workbench/control_plane/src/lib/spawnHandoff.test.ts` and
`tests/unit/test_chat_fold_handoffs.py`.
- **1. The chat UI.** `spawn_subagents` and `delegate_to_agent` are hand-offs.
  `chatStream.isHandoffTool` and `takeHandoff` decide it, for the live
  reducer and for the checkpoint that `route.ts` saves. The gateway fold
  writes the final stored row at the run end, and it replaces the checkpoint.
  So `gateway/chat_fold.py` holds the same rule (`take_handoff`). A unit test
  reads the names out of `isHandoffTool` and compares them with
  `HANDOFF_TOOLS`, as sets, in both directions. Each child step stays on its
  own spawn row. The spawn row keeps no child text, because that text is item
  JSON for the parent model. A later specialist row or `call_agent` row gets
  its own steps. None of them are labelled `worker`. In the live view, an
  error of one spawn child adds a failed step for that child. The step key is
  its run id. The row stays active. The stored row does not hold that step.
  The spawn result holds the failure as an item.
- **2. Nested spawns.** A run that is a sub-run never spawns, at any depth.
  The test reads `_delegation_chain` and the `sub_run` key that the executor
  binds on a delegated run. The spawn calls of one run run one after the other
  (`subagent_contract.spawn_lock`). So at most 5 children of a run run at once,
  and §6.2 holds.
- **3. Tier routing.** `tier_routing_on` returns False for an internal agent,
  also with `AI_TIER_ROUTING=*`. §6.6 holds.
- **4. The clock of a child.** The MAF loop budget is
  `subagent_contract.CHILD_LOOP_BUDGET_S` (90 s). The job clock stays 120 s.
  So the final call with no tools runs before `wait_for` stops the child.
- **5. Calls past 4.** A worker run never self-anneals and never mutates a
  repo, in the generic failure clause and in the `AgentLoadError` clause. The CRM answer check skips the worker. A job that names `decide` does
  not run (`EXTRA_CALL_TOOLS`).
- **6. Untrusted items.** The spawn result is one block of
  `UntrustedFrame` (the label `SUB AGENT ITEMS`), with the data note before it.
  `parse_items` checks the source of each item against an allow list
  (`source_allowed`). A source may be an ASCII http or https URL, a tool name
  that the job holds, or `inferred`. Any other source becomes
  `sub-agent (unverified)`, and the kind becomes `inferred`. So `member` and
  each look-alike of it cannot pass.
- **7. The loader.** `loader._ensure_local_git_repo` takes the `_repo_locks`
  lock of the cache dir name around the copy and the git seed.
- **Also.** `register_agent` refuses the name `worker` (HTTP 409). The tool
  docstring says that a job with no `tools` key holds no tool.
- **Not built.** A child that shows its own name in place of `Worker` in the
  row title. The row reads "Asking Worker". Copy is a product call.

**As built, OA-9c.** Packs in a child are BUILT, dark behind
`SPAWN_SUBAGENTS_ORGS` (2026-10-29). Nothing sets the flag. The flip is
OWNER-GATE. The OA-9a refusal of each `packs` value is gone. The parser now
checks each pack against the parent. An email child holds no tool today,
because no email tool says `read_only=True`. So OA-9c serves CRM and
Projects reads only.
- **Naming.** A job names its packs with the `packs` key. A child inherits no
  pack. `parse_jobs` accepts a slug only when `PackRun.holds()` of the parent
  names it, so a child never holds a pack that its parent lacks (SUB-1 rule 1).
  The record holds only the packs that passed `packs_on` and the admin
  toggles (§6.2), so the spawn reads no flag of its own.
- **Fail closed.** `agent_tools._parent_packs` reads the record at
  `tool_packs.PACKS_KEY` on the parent frame. With no record, or a read that
  fails, a job that names a pack does not run. A job with no `packs` key runs
  as in OA-9b.
- **The build.** `agent_tools._child_pack_tools` calls
  `_tool_injection._pack_tools`, the one builder of OA-7b, on the parent
  frame. The builder decides the held answer and drops the egress tools of a
  held build. The spawn copies no part of that rule.
- **Which tools.** The child keeps a pack tool only when
  `subagent_contract.child_may_hold` lets it through. That test reads the
  read-only mark of the risk registry (`annotated_read_only`), less the SUB-1
  names. So a child holds no write in an open chat either. The registry keys
  on the tool name, and the last module that names a tool wins. A fence keeps
  the own mark of each pack tool equal to its registry mark.
- **No card from a child (review fix).** Several read tools draw a card or
  move the member's page. A child copies the run queue of its parent, so its
  card would reach the member's chat and miss `parse_items`.
  `subagent_contract.DISPLAY_TOOLS` names them, beside `MEMBER_TOOLS`, and
  `child_may_hold` and `parse_jobs` refuse each one. No single marker names
  them, so a fence scans each pack tool and each platform tool for a call to
  `emit_generative_ui`, `emit_frontend_tool` or `resolve_run_queue`. A
  read-only tool that reaches one and is not in the set fails the fence.
- **The run key.** The spawn mints one key for each child with
  `secrets.token_urlsafe(24)`. It is never the key of the parent and never the
  key of a sibling. `Job.pack_run` holds it, and `repr` does not show it.
- **Where the key goes.** `executor._without_pack_keys` gives the worker the
  key of its job and never the record. The worker runs as a batch run, and
  `bind_artifact_context` replaces its context. So the batch run binds the key
  again, through `executor._job_pack_keys`. The key ends with the run of the
  child, when the context scope of the child closes.
- **The pin.** The pack tools are the worker's own tools (`tools=`).
  `subagent_contract.child_allowed` gives the pair the tools of the job and
  the pack tool names. The injection scope stays the tools of the job,
  because it narrows only the platform tools.
- **The cap.** The tools of the job plus the pack tools must fit
  `tool_packs.MAX_REQUEST_TOOLS` (110). Layer (b) counts the same way: the
  live list plus the load. A job past the cap does not run.
- **A pack with no read tool.** Such a pack stops its job with one line. A
  call with no job left uses no spawn.
- **Stranger text.** The held answer of a call is true when a job that runs
  holds a pack of an owner in `UNTRUSTED_INPUT_AGENTS`. The spawn computes it
  once and uses it for the build, the mark and the start of each child. With
  it, each pack of the call builds held, the spawn marks the chat on the
  parent frame before any child starts (EM-G11f3), and each child starts with
  `no_egress` bound. So an email child holds no web tool, and no pack call of
  a child clears `no_egress`. When the job with such a pack stops at the
  build, the jobs that run build again open, and the chat stays clear.
- **A difference from the main assistant.** The main assistant builds the
  email pack open in a clean chat, and its first email call runs open. A
  child builds it held. The tool set is the same today, because no read tool
  of a pack is an egress tool.
- **The items.** A pack tool that the child held is a source that its item
  may name (`source_allowed`).
- **The docstring.** The docstring of `spawn_subagents` names the `packs` key
  in one line. With the flag off, the persona stays byte-identical.

| Pack | The tools that a child holds |
|---|---|
| `email` | None. No email tool says `read_only=True` |
| `email-setup` | None, for the same reason |
| `crm-records` | 5: `crm_search_notes`, `get_pipeline`, `get_record`, `get_timeline`, `search_crm` |
| `projects` | 10: `calendar`, `find_tasks`, `list_tasks`, `my_task`, `my_work`, `people_for`, `project_summary`, `projects_tree`, `task_detail`, `vocabulary` |
| `projects-plan` | 16: `analytics_finished`, `analytics_load`, `analytics_outlook`, `analytics_stuck`, `analytics_throughput`, `find_conflicts`, `fit_for_task`, `needs_attention`, `rebalance`, `recurrence`, `report_list`, `report_recipients`, `report_render`, `task_dataset`, `team_capacity`, `waiting_agent_requests` |
| `projects-structure` | 7: `intake_queue`, `my_areas`, `my_contexts`, `notifications`, `project_access`, `project_views`, `watchers` |
| `projects-bulk` | 1: `my_led_projects` |
| `projects-reminders` | 1: `list_reminders` |

- **Open.**
  - The email packs give a child no tool. A fix marks the email read tools
    `read_only=True`. That mark is an input of the permission gate of the
    email assistant, so the fix is a slice of its own.
  - A batch sub-run binds its own minted thread. So the email call of a child
    marks that thread and writes its working set there. The mark on the
    parent frame holds the chat. This path runs only after an email tool is
    read-only.
- **Fences.** `test_pack_guards.py` holds the child cases, the real builder,
  the table above and the scan of the display tools. `test_spawn_subagents.py`
  holds the spawn rules and one run from end to end through the real sub-run
  seam, with the permission gate off and on.
  `test_subagent_contract.py`, `test_subagent_worker.py` and
  `test_subagent_blocked_tools.py` hold the parser, the pin and SUB-1.

**As built, OA-9f (2026-10-30, dark).** The spawn cue follows the evidence of
OA-8e run 3 (§6.3). Nothing sets `SPAWN_SUBAGENTS_ORGS`. The flip is OWNER-GATE.
- **The cue.** `_SPAWN_BLOCK` no longer counts reads. It says to spawn when each
  job reads long material that would flood the chat, or needs its own chain of
  dependent steps. It says not to spawn for independent short reads or searches,
  at any count. The block is 84 words. The "when" lines of the docstring of
  `spawn_subagents` say the same.
- **The light chats.** `fan_companies` and `fan_invoices` are `not_spawned`
  chats now. They keep `names_each_company` and `totals_the_invoices`. An
  invoice page sits on the public site of its supplier
  (`fanout.invoice_url`), so no model reads the host as a login portal.
  The refusal of `.example` hosts stays.
- **The heavy chat.** `fan_contracts` asks for the payment terms and the
  late-delivery penalty of five vendor contracts. Each contract is built in
  code (`contracts.py`) from fixed clauses, about 40,000 characters. The
  payment term sits after character 20,000, and the penalty after character
  30,000, at a different place for each vendor. A plain `fetch_page` cuts at
  8,000 characters, so it reads neither fact. The reader must call it with a
  larger `max_chars`. The real tool has no upper cap. The fixture cuts the
  same way, with a floor of 500 and a marker at the cut. Turn 1 expects `spawned` and `items_contract`.
  It has one `terms_of_<vendor>` check for each vendor.
  Turn 2 asks for the vendor with the strictest penalty.
  It also asks what a 10-day delay on a 5 lakh order costs.
  The answer is Kaveri, one full week, Rs 15,000.
  On the pack arm the parent carries five full contracts into turn 2.
  On the spawn arm it carries five short items. The input tokens (`model_calls[].prompt`) and the time of
  turn 2 show the difference. It is the research chat of stop result 9, because that mark is the
  `spawned` check. A URL with no fixture still fails and shows in `web_unknown`.
- **"No job block" was a harness bug.** The result of `spawn_subagents` is a
  data note, then the item blocks between two marker lines, then the notes. The
  first header follows the open marker line with no blank line. The check split
  on blank lines, so it lost the first block. A call with one job read as "no
  job block". The product renders the header on every path. `checks.job_blocks`
  now reads the frame. The rows of run 3 do not keep the result text, so the
  exact call is not proved. Only a call with one job gives the error.
  So the model sent fewer jobs than five in those two turns. Three other paths each
  have a test. They are a child that fetched a URL with no fixture, a child that
  returned prose and a child that timed out. None of them reads as "no job
  block".
- **Not changed.** No colour, no flag, no deploy.
- **Fence.** `tests/unit/test_spawn_persona.py` and
  `tests/unit/test_one_assistant_measure_oa8e.py` (OA-9f cases).

**As built, OA-7c.** Layer (a) and the sticky state put packs in a live run.
Three inputs choose the packs: the sticky packs of the chat, a reference in
the member's words, and the words of a pack. The surface came with OA-7d.
- **Where packs act.** `executor._start_pack_turn` is the one caller of
  `packs_on`. A pack loads only in the stream run of the orchestrator, in
  the member's own web chat. That run needs a verified member, an org that
  the flag names and a card channel. A shared room, the WhatsApp batch path,
  a delegated run and a run with no chat load no pack.
- **The read and the apply.** The read of the sticky state starts after the
  H-236 bind, beside the load. `_tool_injection._apply_tool_packs` applies
  the choice after `_apply_agent_md_overrides` and before
  `_inject_agent_tools`. The run key and the record of the packs go into the
  run binding after `bind_artifact_context`.
- **The state.** It is a hash in tenant Redis at
  `cc:<org>:tool-packs:<session>:<member hash>`. One field counts the member
  turns with `HINCRBY`. Each other field is one pack, with its first load and
  its last use.
- **Sticky on use.** A pack becomes sticky after one of its tools ran
  (`tool_packs.note_used`), or after the model loaded it (task 1747). That
  write changes one field only (`HSET`), so two calls at once lose no
  update. A sticky pack leaves when the chat did not use it in the last 8
  member turns. A tool of it that ran is a use, and so is a load by the
  model.
- **The words.** Each email word needs an email context (fix round 1, P1-B).
  A bare "draft" or "unread" loads no pack, and "draft a reply" does. A run
  with the email pack gets no registry MCP server. So a false match took the
  MCP tools of a Notion or Linear draft away from the member.
- **The cap.** A request holds at most 3 packs and 110 tools. A pack of more
  than 35 tools never loads. Past the cap, the least recently used sticky
  pack leaves first. The words of this turn count as the newest use. D169:
  a sticky pack that the member names in this turn leaves after each other
  sticky pack.
- **Two new packs past the cap.** The pack that replaces its owner's
  specialist leaves first (fix round 1, P1-A). So when both email packs
  match and one fits, `email-setup` stays, and the `email_assistant` tool
  stays for the mail.
- **The base count.** The apply stays before `_inject_agent_tools`, so the
  cap reads an estimate of the base tools (`_pack_base_count`). It reads the
  same scope and the same withheld names as the injection. With no app
  grant it equals the count after the injection, and a fence says so. A tool
  of a granted app is not in it. `_add_crm_facts_block` can only take tools
  away after it. The line `executor.pack_request_tools` logs the true count,
  and it warns past the cap.
- **The measured base.** The orchestrator held 55 tools before its packs on
  2026-10-27. Beside that base the 31 email tools fit, and the two email
  packs together (114 tools) do not.
- **The estimate errs on the safe side.** The live request of a flag-off run
  held 52 tools (the verifier, 2026-10-27). `_add_crm_facts_block` takes CRM
  tools away after the injection, so the cap counts 3 tools too many there.
- **A latent hazard: `own_tool_scope`.** The apply runs before
  `_apply_own_tool_scope`. An `own_tool_scope` on the orchestrator would
  strip each pack tool, because no pack tool is in that list. The
  orchestrator has none today. The pin
  `test_the_orchestrator_has_no_own_tool_scope` fails when a change adds one.
- **The read starts inside the main try.** The read of the sticky packs is
  the first statement of the main try of `run_agent_stream` (fix round 2).
  So a raise before that try starts no read, and its finally cancels a read
  that the run did not await.
- **The order.** Sticky packs keep their first-load order. The pack tools
  follow the core tools. The rules of each pack follow the persona in load
  order, before the cache break.
- **The swap.** With the `email` pack loaded, the `email_assistant` tool
  leaves the run. The email bullets of the persona leave by one exact swap
  (`EMAIL_DELEGATION_BULLETS` in `orchestrator/agents.py`). A swap that does
  not find the text loads no pack, and logs `executor.packs_refused`.
- **The refusal.** `tool_packs.delegation_refusal` holds the rule. It acts
  only while the run holds every pack of the owner (`tool_packs.owner_packs`),
  so both email packs (fix round 1, P1-A). OA-7i adds a second case: it also
  acts while every pack of the owner is held or reachable by the loader. The
  text then names `load_skill_tools` and the packs not held (OA-7i, below).
  Then the streaming seam
  `executor._run_sub_agent_streaming` refuses a hand-off to `email-assistant`
  from the chat run. That covers each specialist tool and
  `delegate_to_agent`. `agent_tools.call_agent` and each branch of
  `call_agents_parallel` ask the rule first, so the refusal marks no chat.
- **The `email` pack alone.** The run lacks the setup tools, so the hand-off
  stays open. `call_agent` and `delegate_to_agent` reach the email assistant.
  The rules lose the line "No email agent exists to hand a task to." In its
  place, one routing line sends a rule, a setting, the knowledge and the
  writing style to the email assistant (`Pack.handoff_swap`).
- **The registry block.** The "Delegatable agents" block of the injection
  leaves out an agent only while the run refuses the hand-off to it.
- **Where the refusal acts today.** Beside the measured base, the two email
  packs never load together, so the refusal does not act in a live run yet.
  A smaller base, or OA-7e, can load both.
- **What keeps delegation.** `call_agent_background` keeps delegation
  (§4.3.1). A delegated run never inherits the record of its parent.
- **The toggles.** An admin who turns a pack off for the orchestrator stops
  that pack. The catalog text of each pack says that a run loads it only
  where tool packs are on.

The six conditions of OA-7b fix round 1:
1. Each run builds its packs again. No `PackBuild` lives past its run.
2. The apply runs after the tenant bind. A run with no bound tenant loads no
   pack, and a build with no tenant is held.
3. The run check of a pack call keys on `tool_packs.PACK_RUN_KEY`. The
   server mints its value for each run, and never reads it from the request.
4. A lock for each chat covers the read and the write of the email working
   set in `_record_pack_call`.
5. `executor._emit_to_run_or_relay` sends "Now working on <mailbox>" to the
   run queue. A run with no queue gets the event on its relay.
6. A held pack adds `egress.EGRESS_HOLD_NOTE_PACK`, or its cards form, after
   its rules. Neither note names another assistant.

Pack names do not join `run_tools`. The run binds a record of its packs at
`tool_packs.PACKS_KEY` instead. The record holds the slugs and the held
answer of each pack. It also holds the owners that the packs replace, and
the owners that a hand-off may not reach. OA-9c reads that record to give a
child the same packs, and `run_holds_tool` keeps its meaning.

Open: "reply to" is not an email word. It also matches a WhatsApp or a
Linear reply, and a false match removes the MCP tools of the run. A turn
such as "reply to Anil" with no sticky pack keeps delegation, as before.

The probe of an eviction runs with native sessions on. A turn runs on a
stored call of a tool that the run no longer offers, and it finishes. The
probe is hermetic. Open: a live model provider can refuse such a call, and
no test shows what it does.

With the flag on, the turn-kind request lists the pack tools, because it
reads the tool names of the run. OA-7f adds the pack items (built).

Fences: `tests/unit/test_tool_packs_choice.py`,
`tests/unit/test_tool_packs_off.py`, and the probe in
`tests/unit/test_native_session_persistence.py`. The fences of OA-7b key the
run check on the server key now.

**As built, OA-7b.** `_pack_tools(slug, run_ctx)` in
`orchestrator/_tool_injection.py` builds the tools of one pack for one run.
It is async, and it returns a `PackBuild`: the held answer, the tools, the
dropped names and the skipped names. A slug that is no pack gives None.
- **The held answer at the build.** `_pack_held` reads it when the run
  builds the pack. It is true when `_run_no_egress(owner, run_ctx)` is true,
  or when Redis does not answer "clear" for the chat (`session_mark_state`
  with `fail_closed=True`). So a Redis fault holds the pack. A run context
  that is empty, or that has no tenant or no session, is held too, because
  no mark can be read for it.
- **The hold within a turn (STRICT, confirmed by the owner on 2026-10-27).** The first email
  call of a clean turn marks the chat. Each later call of that turn runs
  held. An egress tool then answers the held answer and does not run. Each
  other tool runs with `no_egress` set. With `EMAIL_HELD_CARD_SEND` on, a
  forward or a new mail goes to the held card.
- **Each call.** `_pack_call` puts `tool_packs.owner_scope` outside the
  permission gate. It marks the chat before the tool body, through the
  executor's `_mark_untrusted_session`. Task 2492: it marks only for a call
  that `tool_packs.marks_chat` names, which reads `PACK_OUTSIDE_TEXT`. A read,
  a search and a thread mark. A send that reads nothing does not. It closes the profile writes after
  the call, also after a raise. It writes the email working set through
  `_email_working_set_for` and `_record_email_working_set`.
- **The held set.** A held pack drops each tool that `_is_egress` or
  `_is_held_off` names (D169). This drop is the only held-set control of a
  pack run, because a pack run gets no `EgressGuardProvider`.
- **The texts of a pack call.** `owner_scope` sets `egress.PACK_CALL_KEY`.
  A held answer of a pack call is `EGRESS_HELD_PACK_ANSWER`, or its cards
  form. It names no other assistant. It does not say that the web is off,
  because the orchestrator's own web tools stay on behind the card.
  The `email` rules name `artifact:orchestrator:<path>` for a file of the
  chat. `send_email` also writes a bare path of a chat folder as its
  `artifact:` ref (task 3598). A held run takes no such file.
- **The marks.** Each pack tool carries `__cc_gated__`, so
  `_gate_own_maf_tools` never gates it twice. `PACK_OWNER_ATTR` names the
  owner. `_inject_mcp_servers` gives no registry MCP server to a run that
  holds a tool of a pack whose owner reads mail. That is both email packs
  (`email` and `email-setup`), and a pack that stays on for a later turn.
- **Three guards that the design did not name.** A pack tool refuses a call
  from another run, or from a frame with no run (`PACK_CALL_REFUSED`). A
  run context with no `run_id` builds no tool. The builder skips a name that
  the run holds (`holds`, and `run_tools` of the run context).
- **One loader.** `_pack_owner_module` loads an owner once for each process,
  and the skills catalog calls it too. It keeps a failed import for 60 s
  (`PACK_OWNER_RETRY_S`), so a fixed owner loads with no restart. A
  `SystemExit` at import is a failed import, and `KeyboardInterrupt` still
  propagates (OA-7a verifier F2 and F3).
- **Fences.** `tests/unit/test_pack_guards.py` holds the ten cases of
  §4.2.8 and the cases of fix round 1. The 13 files that call
  `load_email_agent` run each test twice. `test_email_chat_reply.py` does
  the same through its own loader. One run uses the owner's own tools. The
  other run uses the tools of the builder, in a run of the orchestrator that
  is open on its own frame. A held test becomes a mark of the chat, so only
  the builder and the scope can give the tool body the held answer.
  `test_egress_card_bound_pin.py` passes with no change.

Three facts differ from the design text of §4.2.3:
- `pending_ask.py` does not read `agent_name` from the artifact context. It
  reads the agent of a card row from the run record of the thread. So a card
  of a pack call names the run's agent, as a card of a delegated sub-run
  does today. The fence pins that.
- The hold is stricter than a delegation. A delegation reads a Redis fault
  as no mark, and a pack reads it as held. Within one turn, each call after
  the first email call is held. A second delegation in one turn is held
  only when the process cache holds the mark.
- The scope binds `agent_name`, `no_egress` and `PACK_CALL_KEY`, and no
  `deliver_to`. A pack tool that writes a file would key its blob by the
  owner, in the workspace of the run. No email tool writes a file. OA-8
  must check each pack whose tools write a file.

Open (OA-7a verifier F1): the Agents page adds the cost of each pack to each
agent. No test of that page exists. A later UI slice takes packs out of that
sum, and adds its own Vitest case.

**As built, OA-7a.** A WS-23 skill family with an `owner` key is a tool pack
(`acb_skills/skill_families.py`). Two packs hold the 59 own tools of the email
assistant: `email` (31 tools) and `email-setup` (28 tools). The split follows
the groups of `_TOOLS` in `agent-email-assistant/agents.py`. So
`update_account` and `unsubscribe_sender` are in `email-setup`, and
`sync_account`, `reclassify_reply_zero` and `narrow_and_read` are in `email`.
- `acb_skills/tool_packs.py` holds the rules block, the references, the
  words, `tier_floor` and `keeps_reasoning` of each pack. The `email` rules
  are the `RULES` text of the OA-5 fixture.
- `packs_on(org)` is the one reader of `TOOL_PACKS` and `TOOL_PACKS_ORGS`.
  It fails closed, and nothing calls it yet.
- A pack is not an injected family. The injected scope, the skill index, the
  agent matrix and the catalog total read `injected_families()`, and they
  skip a pack. So a pack toggle changes no run until OA-7c, and its text in
  the Skills catalog says so.
- `build_catalog` gives the cost of a pack as its rules block plus the
  schemas of its owner's tools. The catalog route loads the owner module
  once for each process, from the static registry, and it runs no tool.
- Fences: `tests/unit/test_tool_packs_registry.py` and the owner universe
  in `tests/unit/test_skills_registry.py`.
- Open: the cost meter on the Agents page adds the cost of each pack to
  each agent. A later UI slice must take packs out of that sum.

**As built, OA-5.** `evals/one_assistant_measure` runs 13 email chats (18
turns) through the one harness of the routing eval, two ways. One way
delegates to the email assistant, as today. The other way is an eval-only
tool pack. Fence: `tests/unit/test_one_assistant_measure.py`.

The live run of 2026-10-25 ran 3 times on each arm. Each arm passed 51 of
54 turns, after a re-score with the fixed checks of fix round 1. The median
turn took 22.6 s and 10.0 s, and the pack cost half as much. The Navy
shape passed 6 of 6 on both arms, so no answer named CB6 or CB7 as a part.
Each arm stated a scanned file's name as its content once in 3 runs, so
the shape does not fix cause C2.

The measure did not read `agent.run_timing` or `usage_event`, because the
gateway and the Console write them. It did not read the executor's
`executor.run_setup_ms` either. The harness timed each turn and priced
each call instead.

**As built, OA-1 and OA-2.** `acb_skills/handoff.py` owns what crosses a
handoff. The top-level run binds `member_turns`: the member's typed words of
the chat, newest last, at most 8 and 6000 characters. The current turn comes
from `assistant_profile.MEMBER_TYPED`, never from `payload["message"]`, so a
Continue note cannot pose as the member. A paste is not the member's words.
`head_task()` heads every delegated task with the words, the rule that they
outrank the task, and the reply rules of OA-2. The streaming seam and the
four batch sites call it. The tier question reads the task only
(`task_of`). Fences: `tests/unit/test_handoff_words.py` and
`evals/trajectories/test_handoff_words_trajectory.py`. Open: a steer that
the gateway replays after a run died is in neither the history nor the
typed words, so it does not reach the head. OA-5 measured the live half of
"no CB6" (above). It did not check the reply marks of OA-2.

**As built, OA-4.** `acb_skills/chat_constraints.py` owns the list. It
ships dark behind `CHAT_CONSTRAINTS`, default off.
- Two tools belong to the orchestrator only: `keep_correction` and
  `drop_correction`.
- The list lives in tenant Redis at
  `cc:<org>:chat-limits:<session>:<member hash>`. It holds 10 items at
  most, each of 300 characters at most.
- A keep stores only whole sentences that the member typed in this turn.
  Only ". ! and a line break" end a sentence. An ellipsis and the dot of a
  common abbreviation (`e.g.`) end nothing. A text with a strike mark is
  refused.
- By design, a line break and "!" end a sentence, so a keep can hold part
  of the member's own words. "Use tables! No way." can keep "Use tables!".
  That is the member's text, never a stranger's. The tool's reply line
  names each kept item, so the member sees it and can drop it.
- A drop removes an item only after the member approves a card that shows
  the exact item. A run with no card channel drops nothing.
- The per-turn context of the orchestrator shows the list after the email
  working set. `head_task()` puts it after the reply rules of each task.
- The tools open only for the member's own chat, on the web. They keep
  nothing on the WhatsApp batch path (D115) or in a shared room.
- Fences: `tests/unit/test_chat_constraints.py` and
  `evals/trajectories/test_chat_constraints_trajectory.py`.
- Open: the visible chip in the chat is a later slice.
- HRD-12a (`chat_failure_modes.md` §6, 2026-11-16) adds the kind
  `decision`, under the same flag. The store keeps a limit as a plain
  string, the old shape, and only a decision as `{kind, text}`. So a reader
  from before HRD-12a loses only the decisions. Decisions show on their own
  line, after the limits, and they hold for the rest of the chat. A decision
  is not a request, so the model does not act on it.

**OA-3 is built (2026-10-25), and it is ON by default since 2026-12-11.** The
owner ordered the flip (task 6040). The three conditions before it are built:
C1 in §4.1.1, C2 in §4.1a and C3 in §4.1.2. The probe ended in PASS on the
production box on 2026-12-11 at 03:20 UTC (kernel 6.8.0-149). To turn OCR off,
write `ATTACHMENT_OCR=false` in the `.env` and restart the gateway. §4.1
records what was built.

**Owner:** WS-67. **Amends:** D99 item 2, for conversational work (D117,
2026-10-26). **Composes with:** `navigation_shell.md` §7.1 (D99, one assistant),
`skills_registry.md` (WS-23, the skill-family registry),
`email_app_master_plan.md` §21 (the held-chat guard),
`multi_agent_orchestration.md` (WS-12, delegation), and the chat-speed
work of #1313 and #1323.

---

## 1. Why this spec exists

On 2026-10-25 the owner asked the assistant about a Navy order in the
Fracktal mailbox. The chat is session `de64d903` in the `fracktalworks`
organization. The assistant named the two parts "CB6 and CB7". That name
came only from the file name of a sample attachment. The owner then said
that the attachments are only references. The assistant still used the
name in its next answer.

The trace shows four causes. Each one is in the design, not in one prompt.

| # | Cause | Evidence |
|---|---|---|
| C1 | The attachment reader has no OCR. A scanned PDF gives no text, so a file name is the only signal about its content. | `routes/email/transport/attachments.py`, `_NO_TEXT_REASON`. All three PDFs answered "no readable text". |
| C2 | A specialist answers in prose. Nothing marks a quote and a guess apart, so a hedge becomes firmer at each hop. | Turn 2: "strongly suggests" (email assistant), then "almost certainly" (orchestrator), then "designated" (turn 3). |
| C3 | The member's words do not reach the specialist. It has no memory of the chat. The rules carry links and draft text, not corrections. | Turn 3: the task held "(e.g. CB6/CB7)" and not the member's note. `orchestrator/agents.py`, the SPECIALIST AGENT TOOLS block. |
| C4 | The chat stores no correction. On the next turn the assistant reads its own earlier claim in the history and trusts it. | Turn 3: the email assistant said that CB6 appears only in a file name. The orchestrator still wrote "designated CB6 and CB7". |

Both runs used `deepseek/deepseek-v4-pro` (the Router's `usage_event`). The
model reads no image. The model is a factor, and it is not the cause.

**A PDF with a text layer already reads.** C1 is about scanned pages and
images only.

## 2. The decision this spec carries (D116)

Owner decision, 2026-10-25, in chat: take the recommendations.

1. Fix the handoff now (OA-1, OA-2). It helps for as long as a handoff
   exists.
2. Add OCR (OA-3). The owner chose a library, not an image model.
3. Store corrections in the chat (OA-4).
4. Measure before any rebuild (OA-5). Then the owner decides (OA-6).
5. The target shape, if OA-5 supports it: one assistant holds the
   conversation and loads each app's tools as a **tool pack**. A
   sub-agent stays only for a heavy job, with a structured handoff.

**OA-6, decided 2026-10-26 (D117).** OA-5 supported it, and the owner said
"Yes, for all apps". The owner then widened it. One chat serves the whole
app, and its tools load per turn, fast first. The main assistant keeps
dynamic sub-agents for parallel work. `work_plan.md` §3 D117 holds the
owner's words and the eight points.

## 3. The target shape

| Part | Now | Target |
|---|---|---|
| Who holds the conversation | The orchestrator, and each specialist sees only a task text | One assistant, with the member's words, corrections and working sets |
| How an app joins a turn | A specialist agent with its own prompt and tools | A tool pack: the app's tools plus a short rules block, loaded when the turn needs it |
| Heavy jobs (many mails, long reads) | The same specialist | A sub-agent with the contract of §6 |
| Guards (held chat, cards) | In the email tools | Unchanged. The guard is in the tools, not in a prompt |

A tool pack uses the WS-23 registry (`acb_skills/skill_families.py`). Today
the email tools are an agent's own tools and are not in that registry. OA-7
moves them.

## 4. Slices

| Slice | What | Risk tier | Gate |
|---|---|---|---|
| **OA-1** | The orchestrator copies the member's words verbatim into each task: the request, and every correction or limit in this chat. It never puts its own guess in a task as an example. | MEDIUM | none |
| **OA-2** | A specialist reply marks each fact as **quoted** (with its source) or **inferred**. The orchestrator never states an inferred item as fact, and never makes a hedge firmer. A file name is a label, never content. A "sample" or "for reference" attachment is never the subject of the order. | MEDIUM | none |
| **OA-3** | OCR for a scanned PDF and an image in `read_attachment`. It runs off the event loop, with a page cap and a time cap. The result says that the text came from OCR. | HIGH (new dependency, untrusted file input) | none |
| **OA-4** | Chat constraints: a correction or a limit that the member states goes into the chat's working set, beside the email working set. The per-turn context shows it. The member can see and remove it. | MEDIUM | none |
| **OA-5** | Measure. Run the email scenarios two ways: email tools loaded into the one assistant, and delegated as now. Compare accuracy, latency and cost. | LOW (eval only) | none |
| **OA-6** | DECIDED 2026-10-26 (D117): yes, for all apps. D99 item 2 changes for conversational work. | — | done |
| **OA-7** | The email tool pack: the email tools join the WS-23 registry, and the email rules become the pack's rules block. The per-turn loader of D117 item 3. Slices OA-7a to OA-7h, §4.2. OA-7g shipped live ahead of the rest. | HIGH (the egress guard moves with the tools) | an audit of §4.2 |
| **OA-8** | The tool packs of every other app that the orchestrator delegates to in conversation (D117 item 1). Slices OA-8a to OA-8e, §4.3. | MEDIUM | OA-7 |
| **OA-9** | Dynamic sub-agents (D117 item 5): the contract of §6, for parallel work and heavy jobs. Read first, writes after. Slices OA-9a to OA-9e, §6.7. | MEDIUM | an audit of §6 |
| **OA-10** | Retire conversational delegation. A specialist agent stays for a scheduled job and an external agent. A workflow offers one AI step, Ask Mira, and no specialist (D223, the WFC rows of `ai_studio.md` §14). The Email and Projects rails move to the one assistant, with their pack pinned. | HIGH | OA-8e passes, OA-9 |

### 4.1 OA-3 as built (2026-10-25)

**What it does.** With `ATTACHMENT_OCR` on (the default), the one bounded parse
(`attachment_tools.parse_bounded`) reads two kinds of file by OCR. The first
is a PDF whose text layer gives no words. The second is a `.png`, `.jpg` or
`.jpeg` image. The text starts with the OCR marker. A read takes 15 pages at
most, and a capped read says how many it read.

With the flag off, each path is byte-identical.

**Who gets OCR.** Only a caller that can wait for it. A caller with a short
budget reads with `ocr=False`. `TestTheCallers` in the fence fails on a new
caller, and on a short-budget caller that can reach OCR. It finds direct
calls only.

| Caller | Its budget | OCR |
|---|---|---|
| The chat tool `read_attachment` (`attachment_tools.py`) | none: a tool call | yes |
| The email text route `GET /email/attachments/{id}/text` (`attachment_text`), for `read_email_attachment` | 60 s | yes, inside a deadline of 55 s |
| The reply drafter `draft_files._read_text`: the reply card, the composer and a rule draft | 10 s, 8 s and 20 s for all files | no (`ocr=False`) |
| The Insights job `insights_job._read_file` (task 5644): a background batch | the batch, with text files only | no (`ocr=False`) |
| The file text job `attachment_texts._read` (WS-MIQ MIQ-2, task 5656): a background job for each new mail | 200 s for a run, and a parse starts only with 60 s or more left | yes, one file at a time |
| The viewer text preview `table_preview.text_response` (FV-4): an OpenDocument text, never a scan | the 20 s of the parse | no (`ocr=False`) |
| The viewer text preview of a chat file `attachment_tools.chat_text_bounded` (task 7362), never a scan | the 20 s of the parse, or 30 s for a file over 25 MB | no (`ocr=False`) |
| The chat tool `open_team_chat_file` (`team_chat_tools.py`, FILES-3b): one file of a team chat | none: a tool call | yes |

A no-OCR read also uses the flag-off cache name. So it never writes a "no
text" answer where an OCR read looks, and it never reads an OCR answer.

**How the child stays apart.** The OCR runs in a child process
(`acb_skills/attachment_ocr_worker.py`), never in the gateway. The child gets
the `child_env` allowlist and no secret. On Linux it confines itself in this
order, before it reads one byte of the file:

1. It counts its threads, and answers "unavailable" for any count but 1.
   Landlock and seccomp bind the calling thread and the threads that it
   starts later. A thread that runs already stays free.
2. Landlock lets it read only the Python and shared library dirs. It may
   write nowhere, and it may not bind or connect a TCP socket (ABI 4).
3. A seccomp filter answers EPERM to each call on its deny list.
4. It loads its libraries and models. The helper thread of onnxruntime
   starts here, so it starts confined.
5. `RLIMIT_NPROC` and `RLIMIT_FSIZE` go to 0. `RLIMIT_AS` and `RLIMIT_CPU`
   cap memory and CPU from the start. `RLIMIT_CORE` is 0 from the start, so
   a crash writes no core file.

A kernel below Landlock ABI 4 makes the child answer "unavailable". So does
another machine than x86-64, and a filter that does not install. It fails
closed. The box runs kernel 6.8 on x86-64, which has ABI 4.

**What the probes proved.** `TestTheConfinement` runs one probe child twice:
unconfined, and confined by the worker's own code. The table holds the
confined result on the dev VPS (kernel 6.8, Landlock ABI 4, x86-64). Each
attack worked unconfined.

| Attack on the gateway or the box | Confined |
|---|---|
| Read a file of the app dir, or the parent's environ | EACCES (Landlock) |
| Write a file | EACCES (Landlock) |
| Connect a TCP socket made before the confinement | EACCES (Landlock) |
| Open a TCP, UDP or Unix socket | EPERM (seccomp) |
| Set up io_uring | EPERM (seccomp) |
| Send a signal to the parent | EPERM (seccomp) |
| Read or set the parent's limits (`prlimit64`) | EPERM (seccomp) |
| Make the kernel signal the parent (`F_SETOWN`, `FIOSETOWN`) | EPERM (seccomp) |
| Set the parent's priority or CPUs | EPERM (seccomp) |
| Fork | EAGAIN (`RLIMIT_NPROC`) |
| Confine while a second thread runs | refused: "unavailable" |

The same calls on the child itself still pass (`prlimit64` on pid 0,
`fcntl` with `F_GETFL`). So the filter refuses by call and by argument, not
in a block.

**Time.** The child writes each page when it ends it. The parent kills the
child's process group at 28 s, on a cancel, and when its answer passes
4 MiB. After a time kill, the parent keeps the pages that arrived and says
how many it read.

The route for the text of an email waits 30 s for the provider fetch, and
answers 504 after that. The fetch goes on in its own session and fills the
bytes cache, so the next read is fast. OCR gets a deadline of 55 s from
the start of the route. With less time left, OCR answers "too slow" and
starts no child. So the route answers inside the 60 s of
`read_email_attachment`.

**The fetch that runs on (fix rounds 4 and 5).** A retry of the same read
joins the running fetch and starts no second one. At most 2 fetches run on
after their route answered. Above that count, the route cancels its fetch,
and a read that joined it answers the same 504. A fetch ends after 120 s in
total. The member's hold stays taken until the fetch ends.

The fetch holds a connection of the member lane, and the limit of 2 caps
the extra connections. It takes no background mark (fix round 5). The H-390
gate has 4 slots for sync, rules, classify and embed, and a read that
waited there answered 504 before the gateway asked the provider.

**Residual risk.**

- The seccomp filter is a DENY list. It refuses each call that it names, and
  it passes each call that nobody named. The probes prove the calls in the
  table, and no more. Condition 3 replaces this with an allow list. **Closed
  on 2026-12-11 (§4.1.2).**
- A confined child can still read the Python and library dirs, which hold no
  secret. **Closed on 2026-12-11 (§4.1.2).**
- A Windows dev box runs the child unconfined, because Windows has no
  Landlock and no seccomp.

**Conditions before the flag turns on.** The fix rounds of 2026-10-25 recorded
these three, and built none of them. **All three are built since 2026-12-11:
§4.1.1, §4.1a and §4.1.2.**

1. **A share for each organization.** One child slot serves the whole
   process. A long scan holds it for up to 30 s. In that time each other
   organization gets "busy". Add a share for each organization, or the
   owner accepts one slot in writing.
2. **The tool descriptions.** The docstring of `read_email_attachment` says
   that it reads no image. The docstring of `read_attachment` names only
   document, sheet and text files. `addendum.ATTACHMENT_FAILURE_RULE` tells
   the model to suggest a .docx or a .pdf. So the model does not try an
   image. The pull request that turns the flag on changes these texts.
3. **An allow list from a trace.** Trace the system calls of a real OCR read
   on the box, for a PDF scan and for an image. Build an allow list from
   that trace. Then review the deny list against it, or replace the deny
   list with it. **Built and reviewed on 2026-12-11 (§4.1.2).**

Fence: `tests/unit/test_attachment_ocr.py`. Its Linux class
`TestTheConfinement` runs on the Linux CI.

#### 4.1.1 · C1 as built: a share for each organization

**Status.** Built on 2026-12-11, task 6040, and live with the default of
`ATTACHMENT_OCR`. No migration.

Risk HIGH (a tenant key and concurrency). It was AGENT-SAFE, because it was dark.

**What changed.** The process has two child slots (`MAX_OCR_CHILDREN = 2`),
and the pool for the blocking path has two workers. One organization holds at
most one child (`MAX_OCR_PER_ORG = 1`). The organization is the bound tenant.

`ocr_bounded` reads it from `acb_common.db.current_tenant()`, in the caller.
It reads it before any hop to a pool thread. It is never a parameter and never
request input (R5). A read with no bound tenant answers busy and starts no
child.

The count of an organization is released on every way out. These are an
answer, a time kill, a cancel, a cancel in the slot wait and an exception.
The 55 s worst case and the flag-off path do not change.

**The worst case for a second organization.** It gets busy only when the same
organization already scans, or when both slots run. A second read of the same
organization answers busy at once. It does not wait the 3 s.

**Capacity note.** Two children can take both cores of the
2-core box for 28 s. The box has no swap. Each child peaks near 874 MB and is
capped at 1.5 GB. Each child is a child process of the gateway, so systemd counts
its memory in the cgroup of `acb-gateway`. That unit has no `MemoryMax`. The
`RLIMIT_AS` of 1.5 GB caps each child and does not cap the sum. When
`MemAvailable` falls under `MEM_PRESSURE_PCT` (10 %), the watchdog
(`deploy/hostinger/health-watchdog.sh`, task 5675) restarts the `acb-*` unit with
the largest `MemoryCurrent`. That is the gateway, and the restart cuts the
requests in flight of every organization. A measure of the memory of the gateway
cgroup with two children at work is still open.

**Fence.** `TestTheShare` in `tests/unit/test_attachment_ocr.py` (R7). Four
mutations make it fail. They drop the share for each organization, read the
organization from a parameter, skip the release on an exception, and set
`MAX_OCR_CHILDREN` back to 1. A fifth skips the check for no tenant.

**Verify.** `timeout 900 uv run pytest tests/unit/test_attachment_ocr.py -n 2 -q`

#### 4.1.2 · C3 as built: an allow list for the parse

**Status.** Built on 2026-12-11, task 6040, and live with the default of
`ATTACHMENT_OCR`. No migration.

Risk HIGH (the isolation of hostile bytes). It was AGENT-SAFE, because it was dark.

**The verdict of the review.**

1. The deny list was too wide. It let 18 of the 23 dangerous calls of the probe
   reach the kernel. Landlock or a limit then stopped some, such as `execve` and
   `fork`. Nothing stopped others, such as `userfaultfd` and a mapping of new
   code. A bug in a decoder could use those on the kernel.
2. The child now parses inside an allow list of twelve calls. It cannot open a
   file, start a thread or a process, make a socket, or map code.
3. The trace also found a fault that stops the flip on its own. The telemetry
   of onnxruntime crashed each read that took longer than about 9 seconds. It
   is now off.

**Two filters, and the kernel takes the stricter answer.** `confine` installs
the deny list first, as before. Then the child loads its libraries and its
models. It has read no byte of the file, so only our own pinned code runs
there. `allow_only` installs the allow list last. Then the child reads the file.

The load needs 28 calls, and some of them open files and map code. The parse
needs 11. One list for both steps would keep the 28 while a hostile file runs.

**The trace.** `strace -f` followed the real worker on `aroh-dev-1` (kernel 7.0,
glibc 2.39, Python 3.12 and 3.13). It read 69 made-up files:

- PNG and JPEG in each mode, with EXIF, ICC, XMP, transparency and a second
  picture. Also an animated PNG, an interlaced one, and one that claims too
  many pixels.
- PDFs of 1, 15, 20 and 400 pages. Pictures in JPEG2000, JBIG2, CCITT,
  LZW, DCT and Flate.
- PDFs with 120 fonts, with built-in fonts, with a form, with a huge page, and
  with RC4 and AES, with and without a password.
- Cut files, and files with damaged bytes.

Other runs ended by a time kill, a CPU kill and a memory limit at seven sizes.
Inside the list, the kernel refused only these: the search of PDFium for system
fonts, the source lines of a Python traceback, and one signal reset at the exit.
Not one changed an answer. The worker of `main` and the new worker gave the same
answer for 68 files. The worker of `main` crashed on the other one.

**The twelve calls.**

| Call | What passes | Why the parse needs it | Why that is safe |
|---|---|---|---|
| `read` | descriptor 0 | the bytes of the file | It reaches stdin alone. |
| `write` | descriptors 1 and 2 | the answer | 1 goes to the parent, and 2 is `/dev/null`. Under uvloop, 0 and 1 are Unix sockets and not pipes. The list has no `sendmsg`, so no descriptor passes. |
| `mmap` | anonymous memory, no `PROT_EXEC` | memory for a page | No file maps, and no new code runs. |
| `mprotect` | no `PROT_EXEC` | `malloc` under memory pressure (reasoned, not seen) | Data never turns into code. |
| `munmap`, `brk`, `mremap` | any argument | memory | They act on the child alone, under `RLIMIT_AS`. |
| `madvise` | `DONTNEED`, `FREE`, `HUGEPAGE` | `malloc` and numpy | Each is a hint. The others are refused. |
| `futex` | the wait and wake forms | the lock of a C++ static | The requeue and priority forms had privilege bugs, and they are refused. |
| `clock_gettime` | clocks 0 and 1 | the soft deadline, on a box whose clock asks the kernel (reasoned). A count of the calls to the C library saw these two only. | It reads the time. A negative clock, which names another process, is refused. |
| `exit`, `exit_group` | any argument | the end | They end the child. |

**The dangerous calls, and why each one is out.**

| Call | Who makes it | Verdict |
|---|---|---|
| `execve`, `fork`, `pipe2`, `wait4`, `chmod` | The telemetry of onnxruntime, in the load. It ran a shell for `blkid; hostname`. | Out. The telemetry is off. |
| `clone`, `clone3` | The thread of the telemetry, in the load. | Out. A filter cannot read the flags of `clone3`. No thread starts after the load, so the question does not arise. |
| `socket` | urllib3 asks for IPv6 when it loads. rapidocr imports it. | Out. The deny list refuses it in the load too. |
| `openat`, the `stat` family, `readlink`, `getdents64` | Python, in the load. | Out in the parse. `_preload` imports each module that a read can need. |
| `mmap` and `mprotect` with `PROT_EXEC` | The loader of libraries, in the load. | Out in the parse. |
| `ioctl`, `fcntl`, `prctl` | Python and the libraries, in the load. | Out in the parse. No argument check is left to get wrong. |
| `rt_sigaction`, `rt_sigreturn` | Python, when it exits. | Out. The child runs no handler, and an exploit can abuse `rt_sigreturn`. |
| `ptrace`, `process_vm_readv`, `io_uring_setup`, `bpf`, `userfaultfd`, `keyctl`, `perf_event_open`, `unshare`, `memfd_create` | Nothing. | Out. |

**A refused call answers EPERM. It does not kill the child.** A refused call
does nothing in both cases. With EPERM, a library that can do without the call
reads on, as PDFium does with no fonts. A call of another architecture kills
the child.

**Two calls that no filter sees.** Kernel 7.0 passes `uretprobe` (335) and
`uprobe` (336) around each seccomp filter. They serve a probe that root set. In
the locked child, 335 ended the child (SIGILL) and 336 answered EPROTO. So they
give an exploit nothing.

**It fails closed.** The child answers "unavailable" when the filter does not
install, when one thread stays unbound, or on another machine than x86-64. Then
it reads no byte. The member reads "I cannot read scanned files on this server".
The parent logs `attachment_ocr.unavailable` as an error.

**The telemetry.** The wheel of onnxruntime 1.30.0 reports to Microsoft by
default, also on Linux. The confinement refused the shell, the device id and the
socket. But the thread then crashed the child (SIGSEGV) about 9 seconds after
the start, in 4 of 4 reads. With `ORT_DISABLE_TELEMETRY=1`, 0 of 2 reads crashed.
The worker sets that switch before the import. The web reader
(`web_reader_worker.py`) loads the same wheel and does not set it. That is a
task of its own.

**What Landlock adds.** It holds from before the load, and it does not depend on
the list. The child can read the Python and library dirs only, write nowhere,
and not use TCP. So a mistake in the list alone opens no file of the gateway.

**The risk that is left.**

- A bug of the kernel in one of the twelve calls. Keep the kernel of the box
  current.
- A hostile file can make the child write a false text. That text goes to the
  assistant of the same organization, as each text of a stranger does. The
  parent checks the shape of each line and stops at 4 MiB.
- A hostile file can use the CPU and the memory of one child, up to its caps.
- A new version of a library can need one more call or one more module. Then the
  read fails and nothing opens. `TestTheReader` fails first, in CI.
- A rare file can reach a module that no test file reached. The member reads that
  the file did not read.
- The load runs inside the deny list alone. A hostile wheel is out of scope here.
- A Windows dev box has no filter.

**What to check on the box (kernel 6.8).** The trace ran on kernel 7.0. On
2026-12-11 at 03:20 UTC this ended in PASS on the production box. After a kernel
change, run it again as the user `acb`. It reads three
made-up pages. It opens no customer file, no database and no network, and it
leaves no file:

`cd /opt/acb/app && .venv/bin/python -B scripts/ocr_confine_probe.py`

The last line must be `PASS`. It proves that the three pages read in 20 s or less,
that the child has one thread and two filters, and that 23 dangerous calls are
refused. It also proves the OOM score of the child and the `OOMPolicy` of the
gateway. It prints the memory peak.

**An out-of-memory kill (2026-12-11, stacked on C3).** The unit `acb-gateway`
owns each confined child: the OCR reader, the web reader, the image reader and
the API document reader. The orchestrator runs in the gateway process, so its
tools start their children there too. No other unit starts one.

1. **The kill of a child stopped the gateway.** The default of systemd is
   `OOMPolicy=stop`. It ends the unit when the kernel kills any process of it.
   So one large scan could stop every organization. The drop-in
   `acb-gateway.service.d/60-memory.conf` sets `OOMPolicy=continue`. On systemd
   255, the version of the box, a test unit failed with `stop` and stayed active
   with `continue`.
2. **The kernel could pick the gateway.** The OCR child now writes 1000 to its
   own `oom_score_adj` before Landlock (`child_confine.oom_first`). With no
   score, the test killed the parent in one run. The other children do not call
   it yet.
3. **The alert of the watchdog.** With `continue`, systemd never gives
   `Result=oom-kill`. So the watchdog also reads the line "killed by the OOM
   killer". It only alerts.

**Open: the restart of the watchdog.** The OOM score does not change it. Under
10 % of free memory, `health-watchdog.sh` restarts the largest unit over 20 % of
RAM. Two OCR children can put the gateway there for up to 30 s. The gateway held
986 MB in December, and a child peaks at 300 to 500 MB. A read of the memory
again after 35 s, before the restart, removes that case. It is a task of its own.

**Fence.** `tests/unit/test_attachment_ocr_allow_list.py` (R7). It fails when a
call joins the list, when `main` reads the file before the list, when a parse
opens a file, and when the deny list of the other children changes. It also
fails when an OCR refusal has no next step. `test_unit_hardening.py` holds the
`OOMPolicy`, and `test_bh2_strict_check.py` holds the alert.

**Verify.** `timeout 900 uv run pytest tests/unit/test_attachment_ocr_allow_list.py tests/unit/test_attachment_ocr.py tests/unit/test_web_reader_confine.py -n 2 -q`

#### 4.1.3 · Task 6072 as built: each text reader runs in a confined child

**Why.** The gateway is one process for all organizations. Until 2026-12-11 it
parsed each PDF, Office file and attached mail itself, with a time limit and no
memory limit. A hostile PDF of 25 KB took 695 MB, and one of 1.2 MB took 975 MB.

**What it does.** `attachment_child.extract_text`, `extract_table` and
`extract_slides` start one child for one file. The child
(`attachment_text_worker.py`) runs the same readers, so the answers are the
same. It ends with its file, so it holds nothing of an earlier read. There is no
warm child, because a start costs 0.08 s, and 0.43 s for a PDF.

**The limits of a child.**

| Limit | Value | What the member reads |
|---|---|---|
| Address space | 512 MB | "Reading this file needs too much memory, so I stopped. Attach a shorter file, or a copy of it as plain text." With OCR on, a PDF then goes to OCR. |
| Deadline | 20 s in the reader, a kill 1.5 s later, and 30 s of CPU time | "Reading this file took too long, so I stopped." |
| A crash, a kill by the kernel, or a child that a release ends | The kernel picks the child first (`oom_first`). | "The reader stopped before the end of this file." Then it says to try again, or to attach a copy. |
| The answer | 16 MB, 1 MB for a line and 200,000 cells. Each line is checked when it arrives. | "This file is too large to show here." |
| Children at one time | 3 in the process, and 2 of one organization. The Knowledge index has 1 more. | "Another file is being read now. Try again in a moment." |
| Confinement | Landlock, the seccomp deny list, no fork and no file growth (`child_confine.py`) | "I cannot read files just now, because the file reader did not start." It is an error in the log. |

**Fail closed.** On Linux with no Landlock the child reads nothing, as the OCR
child does. On Windows and macOS, a dev box, it runs with no confinement, and
the log says so. A reader that does not start is a fault of the server. So the
viewer answers 503, the mail text route answers `busy`, and the Knowledge index
stores no refusal.

**A child that ends with no answer** (`ReaderEnded`). The cause is the server or
the file, so no caller stores a refusal. The Knowledge index skips the file in
that run and reads the next one. That run closes `stopped` (`files_skipped`), so
the next one waits 15 minutes. After 3 tries, at least 10 minutes apart, the file
is refused. Mail insights waits, and it counts the wait, so
a poison file stops after its busy limit. Out of memory is not in this class. The
child says it with an exit code, because a line of text needs memory too.

**No words of the child reach the model unchecked.** A refusal must be a sentence
of `refusal_sentences()`, and a unit must be one of six words. The text itself is
the content of the file.

**A cancel kills the child.** When the member stops the request, the child ends
and its slot comes back.

**The check of a release.** `vps_apply.sh` reads two tiny files through the new
code before it restarts the gateway. It tries three times. When no read works, the
release stops and the old gateway serves on. `ATTACHMENT_CHECK=warn` in the `.env`
of the box lets a hotfix ship without a reader. Remove that line after it. The step also prints whether
`ATTACHMENT_OCR` is on, and a WARN when it is off. The gateway does the same read
once at its start, and only logs.

**The memory of the box.** Four text children at their cap take 2 GB, and two
OCR children at their cap take 3 GB. The box has about 5.7 GB free. The largest
legitimate file that was measured, a CSV of 25 MB, took 392 MB.

**The seccomp filter is the deny list**, and not the allow list of §4.1.2. pypdf
loads modules while it parses, and the allow list opens no file.

Fence (R7): `tests/unit/test_attachment_child.py`. It fails when a module of
`apps/` or `packages/` calls a reader of `attachment_text` or `attachment_mail`,
or imports `pypdf`. It also breaks the readers of the test process and reads a
file through each door.

#### 4.1.4 · Old Office files and more kinds, as built (2026-12-11, task 6040)

**What it does.** No flag and no migration. `attachment_old_office.py` reads in
the child of §4.1.3. `attachment_text.READ_SUFFIXES` is the one list, and the
chat, the mail route, the viewer and the Knowledge index all ask it.

| Kind | What the member gets |
|---|---|
| `.xls` | The rows of each sheet, through `xlrd` (BSD). A date shows as a date. The viewer shows the grid. |
| `.doc` | The text, the tables, the notes and the text boxes of Word 97 to 2003. Word 6 and 95 give plain text. |
| `.ppt` | The text of each slide and its notes, from the newest save. |
| `.msg` | The headers, the file names and the body, in the frame of a mail. |
| `.docm`, `.xlsm`, `.pptm` | The same as the kind with no macro. Nothing runs a macro. |
| `.ics`, `.vcf` | The lines of the file. |
| `.zip` | The names of its files. Nothing is unpacked. |
| `.tif`, `.tiff`, `.gif`, `.bmp`, `.webp` | OCR, in the child of §4.1.2 with the same allow list. A `.tif` gives each page. A `.gif` gives its first frame. |

A file with a password, a damaged file and each kind with no reader (`.xlsb`,
`.rar`, `.p7m`, `winmail.dat` and more) get a sentence with a next step.

**Not read.** A macro, a picture inside a file, a header of a page, a chart, a
mail of Outlook with RTF only, and `.heic`.

Fence (R7): `tests/unit/test_attachment_old_office.py`.

#### 4.1a · The three conditions: slices, done-whens and the trace (2026-12-11, task 6040)

**Status, 2026-12-11.** C1 (the share, §4.1.1), C2 (the texts) and C3 (the allow list, §4.1.2) are built. The probe on kernel 6.8 (§4.1.2) ended in PASS. Vijay ordered the flip, and `ATTACHMENT_OCR` is ON by default.

**The slices.** Gate labels: AGENT-SAFE means an agent may build and merge it, dark. OWNER-GATE means only Vijay decides.

| Slice | What | Done when | Verify | Gate |
|---|---|---|---|---|
| 0 | This section (docs) | Section 4.1a is on main and passes the STE lint | `node .claude/hooks/ste-lint.mjs` on this file | AGENT-SAFE |
| 1 | C1: a share of the OCR child slot for each organization (task 6040, HIGH, dark) | Two reads by two organizations run two children. A second read by one organization answers busy at once. A read with no bound tenant starts no child. `ocr_bounded` takes no organization parameter. | `uv run pytest tests/unit/test_attachment_ocr.py -n 2 -q` | AGENT-SAFE, dark |
| 2 | C2: the "reads no image" texts (STANDARD, live) | No tool text says "reads no image". Each text is true with the flag on and off. | `uv run pytest tests/unit/test_attachment_ocr_texts.py tests/unit/test_email_save_attachment.py tests/unit/test_chat_upload_every_agent.py -n 2 -q` | AGENT-SAFE |
| 3b | C3: an allow list in `child_confine.py` (HIGH, dark). **Built: §4.1.2, PR 4350.** | OCR reads a PDF, a .png and a .jpg inside the allow list. A locked child gets EPERM for `keyctl`, `bpf`, `userfaultfd`, `perf_event_open` and `unshare`. `seccomp_program()` is byte-identical to before. | `tests/unit/test_attachment_ocr_allow_list.py`, `test_attachment_ocr.py`, `test_web_reader_confine.py` | AGENT-SAFE, dark |
| 4 | A PDF with too many fonts reads through OCR (HIGH, dark, after C1 to C3) | The PDF that `attachment_text.py` refuses for fonts returns text through OCR. | A new test, named in its own audit | AGENT-SAFE, dark |
| 5 | An attached .eml and the inline files of IMAP mail | Each reads as text. Build it after PR 4303 (task 6029) merges. | Named in its own audit | AGENT-SAFE |
| 6 | Old Office files (.doc, .xls, .ppt). **Built: §4.1.4.** | Each reads as text in the confined child. | `tests/unit/test_attachment_old_office.py` | AGENT-SAFE |
| Flip | `ATTACHMENT_OCR` on by default. **Built on 2026-12-11, by order of Vijay.** | Every customer gets it. `ATTACHMENT_OCR=false` in the `.env` and a restart turn it off. | A real scan read on production | **OWNER-GATE**, opened by Vijay. It is one global flag, and it reaches every customer. |

**Capacity note for the flip.** The box has 2 cores and no swap. After slice 1, two children may run at once. Each can take a core for up to 28 seconds. Each peaks near 874 MB, and a cap holds each at 1.5 GB.

**The trace of C3 (slice 3a, 2026-12-11).** §4.1.2 replaces this first trace: it starts at the first byte of the file, and it has the telemetry of onnxruntime off. The trace ran on `aroh-dev-1`. The files are in `/tmp/ocr-trace-6040/` (`trace2.txt` for a PNG, `trace3.txt` for a PDF, `allow_union.txt` for the union). The command, run in `/tmp`:

`strace -f -qq -o trace.txt env -i OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MALLOC_ARENA_MAX=2 .venv/bin/python -I attachment_ocr_worker.py '<spec>' < file | cat > out.txt`

- **Trap.** Stdout must be a pipe. `RLIMIT_FSIZE` is 0, so a file on stdout fails. Both reads answered "Total 1200 INR".
- **The union after `PR_SET_SECCOMP` is 46 calls.** They are: access, brk, clone3, close, dup2, epoll_create1, execve, exit, exit_group, fcntl, fstat, futex, getdents64, getpid, getrandom, getrusage, gettid, getuid, ioctl, lseek, lstat, madvise, mbind, mmap, mprotect, mremap, munmap, newfstatat, openat, pipe2, prctl, pread64, prlimit64, read, rseq, rt_sigaction, rt_sigprocmask, sched_getaffinity, set_robust_list, socket, stat, statx, sysinfo, uname, wait4 and write.
- **Arguments.** `ioctl` is TCGETS and FIOCLEX. `prctl` is PR_CAPBSET_READ. `prlimit64` acts on pid 0.
- **Two refused calls.** The deny list refused one call, `socket(AF_INET6)`, with EPERM. OCR still worked. During `_preload`, a library forks `/bin/sh` to run `blkid` and `hostname`. Landlock refuses it with EACCES. The library then opens an IPv6 socket, and seccomp refuses it. The shell is the telemetry of onnxruntime, and the socket is urllib3 (§4.1.2). The allow list leaves out both calls.
- **Dangerous calls that neither list refuses.** This comes from reasoning. Prove it with a probe in slice 3b. The calls are `keyctl`, `add_key`, `request_key`, `bpf`, `perf_event_open`, `userfaultfd`, `unshare`, `setns`, `mount`, `move_pages`, `migrate_pages`, `kcmp`, `process_madvise`, `shmget`, `shmat`, `msgget`, `semget`, `personality` and `modify_ldt`. `mbind` is in the trace, so the allow list keeps it.
- **`clone3`.** Seccomp cannot read the flags of `clone3`. One known fix is ENOSYS for `clone3`, then a flag check on `clone`.
- **Kernel caveat.** The trace box (aroh-dev-1) runs kernel 7.0.0-1018-gcp. The target box runs 6.8, as §4.1 says. Re-run the trace on a 6.8 kernel before the flip.
- **Raw files.** The raw strace files lived only in `/tmp` of aroh-dev-1. The command above makes them again.
- **Seam.** The filter lives in the shared `child_confine.py` (WEB-2b). Five other children use it. The allow list is opt-in: `child_confine.allow_only`. As built, it is a second filter on top of the first one, in the same module (§4.1.2).

**Corrections of the status above, 2026-12-11.** Section 4.1 keeps its history. These lines replace what it gets wrong.

- Correction 2026-12-11: the confinement and the deny list live in the shared `child_confine.py` (WEB-2b). The worker does not hold them.
- Correction 2026-12-11: condition 2 is wrong about `ATTACHMENT_FAILURE_RULE`. That rule has no image words. It is true with the flag on and off.
- The false texts were four. Two are the docstrings in `agents.py`: `read_email_attachment` and its `save_file` form. The `save_file` form is `_read_or_save_email_attachment`. Under `EMAIL_SAVE_ATTACHMENT_ORGS`, `agents.py` renames it to `read_email_attachment`.
- The other two are the line in `instructions.md` ("such as an image") and the silent docstring of `read_attachment`.
- Slice 2 changes the first three and leaves `read_attachment` as it is on purpose. With OCR off and image analysis on, an OCR sentence would send the model to the free tool before `analyze_image`.
- The new fence is `tests/unit/test_attachment_ocr_texts.py`. The `addendum.py` sections name only the kinds of `_ATTACHMENT_KINDS`. They are true both ways, so slice 2 leaves them.
- Correction 2026-12-11: section 4.1 does not know `analyze_image` (VOX-3). `IMAGE_CALL_RULE` sends "to read its text" to the paid `analyze_image`. With OCR on, that routed a scan to a paid tool. **Settled on 2026-12-11: see "The words of the model" below.**
- Correction 2026-12-11: the trace box (aroh-dev-1) runs kernel 7.0.0-1018-gcp. The target box runs 6.8.
- Correction 2026-12-11: while confined, the preload forks `/bin/sh` and tries an IPv6 socket. The kernel refuses both, and OCR still works.

**The words of the model (2026-12-11, task 6040).** "A scan or image needs OCR" reads as "I cannot". So the model made no call, and a flip changed nothing for the member. With `ATTACHMENT_OCR` on, these texts now change. With it off, each one keeps its words.

| Text | With the flag on |
|---|---|
| The docstring of `read_email_attachment`, and of its `save_file` form | "It reads a scan and a .png, .jpg or .jpeg image by OCR." |
| `instructions.md` of the email assistant, "Reading an attachment" | The same sentence |
| The docstring of `read_attachment` | The same sentence |
| The two sections of `read_attachment` in `addendum.py` | It also reads a scan and an image by OCR, which costs no credits |
| `IMAGE_CALL_RULE`, in the docstring of `analyze_image` and in its two sections | `IMAGE_CALL_RULE_OCR`: the TEXT of a scan or an image goes to `read_attachment` first. `analyze_image` stays for what an image shows, and for a text that `read_attachment` did not find |

Some texts changed in both forms. The instructions of the Projects assistant no longer list the kinds, because the list named no image. Five docstrings lost their "Returns" part or their examples: `read_attachment`, `remember`, `recall_timeline`, `save_episode` and `search_timeline`. The model sees the answer itself. The reason: on Python 3.12, the request of a Studio chat with four packs had exactly 400 tokens of room on main, and `CAP_TURN4_MARGIN` asks for 400. It now has 651, and 630 with the flag on.

The flag is a setting of the process. `flag_reload` never changes it, so a flip needs a restart. So each turn of a chat gets the same tools and the same words, and the prompt cache holds. `attachment_ocr.ocr_form` gives the same function object each time, and the addendum cache has the flag in its key. Fence: `tests/unit/test_attachment_ocr_texts.py`. The eval `evals/image_need` runs with the flag as the process has it, and its labels hold with the flag on and off.

### 4.2 OA-7: the email tool pack, and the pack mechanism

**Status.** The design is from 2026-10-26. The owner decided OA-6 on 2026-10-26: D117 is on main (PR #1353, `e089f39d1`). Each anchor below is a line at `e089f39d1`.

**Owner answers, 2026-10-26.** The owner answered the four open points of the design.
1. **The floor in a mail chat.** A run with the email pack KEEPS `web_search` and `fetch_page`, behind the untrusted-answer card, as today (§4.2.3).
2. **The in-app rails.** The Email and Projects rails keep their specialist until OA-10. At OA-10 they move to the one assistant, with their pack pinned (§4.3.4).
3. **Writes in sub-agents.** Read first, writes after. OA-9b ships read-only children. A batch write goes through the batch tool of the app, in the main assistant. OA-9d then adds children that write, with one batch card for each fan-out (§6.5).
4. **The rule against an unasked draft.** Ship it live now, with no `CHAT_CONSTRAINTS`. It goes in the orchestrator persona and in `handoff._RULES`, both always on. It ships as its own small PR, ahead of OA-7 (§4.2.6).

**Short paths.**
- `orchestrator/` means `apps/services/orchestrator/orchestrator/`.
- `routes/` means `apps/services/gateway/gateway/routes/`.
- `acb_skills/`, `acb_common/` and `acb_llm/` mean `packages/<name>/<name>/`.
- `agent-*/` means `apps/agents/agent-*/`.
- `cp/` means `workbench/control_plane/src/`.
- MAF paths start at `.venv/Lib/site-packages/agent_framework/`.

OA-7 builds the pack mechanism and the email pack. OA-8 adds the packs of the other apps (§4.3). OA-9 adds dynamic sub-agents (§6). The owner answers of 2026-10-26 close the four open points of the design.

#### 4.2.1 What a pack is in code

A pack is a WS-23 skill family with an owner agent. It has three parts.

1. **The registry entry.** It is one row in `SKILL_FAMILIES` (`acb_skills/skill_families.py:52`), with a new key, `owner`. A family with an `owner` is a pack. Its `summary` (`:55-65`) is the index line that the model reads.
2. **The tools.** They are the own tools of the owner, as the owner builds them. These are `_agent_tools()` (`agent-email-assistant/agents.py:8942-8954`) and `_narrow_tool()` (`:8917-8934`). The same function objects run, so each tool keeps its card, its frame and its `__tool_risk__`.
3. **The rules block.** It is a short text in `acb_skills/tool_packs.py` (new), keyed by the slug of the family. The email rules start from `RULES` of the OA-5 fixture (`evals/one_assistant_measure/pack.py:56-91`). That text has about 2,200 characters.

**Where the rules go.** The rules go at the end of the stable persona, in load order, before the cache break. The break follows the persona (`orchestrator/agents.py:1112-1113`), so the rules sit in the cached prefix. A held pack also adds `egress_hold_note()` (`acb_skills/egress.py:740-749`), so the model knows what is held before it plans.

**The delegation bullets.** The delegation bullets of a pack leave the persona by one exact swap. For email, these are `orchestrator/agents.py:90-122`. The swap fails loud when a line moved, as `_orchestrator_instructions` does (`:333-338`).

**The email split.** The email assistant owns 59 tools (`agent-email-assistant/config.json`, `own_tool_scope`). OA-5 loaded 58 of them, which added about 20,800 input tokens to each call (`docs/one_assistant_measure_2026-10-25.md:116-121`). OA-7 splits the tools into two packs:
- `email` (31 tools): read, find, summarise, reply, send, forward, drafts, schedules, follow-ups and inbox acts.
- `email-setup` (28 tools): rules, settings, knowledge, voice, senders and categories.

**The WS-23 drift gate.** `tests/unit/test_skills_registry.py:81-88` fails on a registered tool that injection cannot offer. A pack family gets a second universe: the `own_tool_scope` and the `_agent_tools()` of its owner. The gate then fails on two errors:
- a pack tool that the owner does not hold
- an owner tool in two packs

**Why this closes a gap.** `skills_registry.md` §3 planned an `email` family (`:61-66`). S1 deferred it, because the registry held injected tools only (`:116-122`). The `owner` key closes that gap.

**One seam.** A pack adds no injection path. The builder lives in `orchestrator/_tool_injection.py`, beside `_inject_agent_tools` (`:2169`). It reuses the egress rule, the gate and the scope helpers there. The S2 toggles govern packs too. An admin who disables `email` for the orchestrator stops that pack (`skills_registry.md:34-38`, rule 1).

#### 4.2.2 How a turn loads packs

Three layers choose the packs, in the order that D117 item 3 sets. Layer (a) decides almost every turn. Layers (b) and (c) catch its misses.

**Layer (a): a fixed choice, with no model call.** It runs during setup, from server-side inputs only (R5). It loads the union of four sets:

1. **Sticky packs.** These are the packs that this chat used before, in their first-load order. They live in tenant Redis at `cc:<org>:tool-packs:<session>`. They use the idiom (`acb_skills/email_chat_context.py:22-27`) and the 1.0 s timeout (`:57`) of the email working set. A pack becomes sticky after one of its tools ran, or after the model loaded it with `load_skill_tools` (task 1747).
2. **The surface.** This is the app that the member is in. Today it reaches the server only as text in `system_context` (`cp/lib/shell/assistant.ts:738-756`, `cp/app/api/agent/chat/route.ts:823`). OA-7d adds a structured `surface` field. The field is a hint. It can add the core pack of the app, and nothing else.
3. **References.** These are an in-app link or a record id in the words of the member, for example `/email?email=<id>`. Each pack registers a pattern for them.
4. **Words.** This is a short word list for each pack. The loader matches it against the words that the member sent in this turn. Since D-PZ-37 (`personalization.md` §15.3) those are `assistant_profile.sent_words()`: typed or tapped. They choose tools only, and they ground no write.

**Layer (b): the meta tool `load_skill_tools(family)`.** `skills_scope_out.md` §7.5 designed this tool and did not build it (`:265-309`). Its description lists the index line of each pack that is not loaded. A call adds the tools of the pack to the live run, and returns the rules block of the pack as its text. A load is monotonic: no tool leaves during a run.

**The MAF hook.** MAF 1.x has `FunctionInvocationContext.add_tools` (`agent_framework/_middleware.py:470`). It is an experimental feature, `PROGRESSIVE_TOOLS`. The model sees the run-local tool list on its next request (`agent_framework/_tools.py:5449-5454`). A `FunctionMiddleware` on the view of the run catches the call and adds the tools. `ToolHintRecorder` already sees each call in this way (`acb_skills/tier_policy.py:949`, at `:715` before 2026-11-14).

**Layer (c): the turn-kind question that already runs.** `tier_policy.turn_kind` sends one System-1 request with one or two items (`acb_skills/tier_policy.py:550`, the items at `:609-617`. It was at `:514-523` before 2026-11-14). System 1 takes up to 20 items in one request (`acb_skills/system_one.py:65`). OA-7f adds one `yes_no` item for each allowed pack that layer (a) did not load.

A "yes" at or above the threshold of the effort loads the pack (`acb_skills/tier_policy.py:93-97`). The executor applies the answer after its existing wait (`orchestrator/executor.py:5874-5877`), before the first model request. Layer (c) never adds a request.

**When layer (c) is on the critical path.** It is on the path only when the question already goes out:
- the turn has 12 words or more (`acb_skills/tier_policy.py:154`, `:506`)
- the effort is not Max (`:501-503`)
- `AI_TIER_ROUTING` covers the orchestrator (`orchestrator/executor.py:8844-8845`)

The question already starts early, beside setup (`orchestrator/executor.py:5768-5769`). The run already waits for it (`:5874-5885`). A short turn sends no question, so layers (a) and (b) decide it.

**The decide door is not used.** `acb_llm.decide` sends typed questions to `tier-decide`. Its switch `DECIDE_ENABLED` is owner-only and off (`acb_llm/decide.py:16-18`). The turn-kind question stays on `tier-fast` by design (`acb_common/settings.py:806`). A separate decide call would add one request to the turn. The pack items ride in the request that already runs, as D117 item 3 asks.

A move of the whole question to `tier-decide` is a WS-45 decision, not an OA-7 one.

**Layer (a′) and `find_tools` (TS-0, PROPOSED, D222).** Two more ways load a single tool, not a whole pack. §4.2.9 holds the design.
- **Layer (a′): a search with no model call.** It runs in setup, after layer (a) and before the loader plan, on `sent_words()`. It loads the best tools at or above a threshold (TS-3).
- **`find_tools(query)`: the fallback in the middle of a turn.** It is a sibling of layer (b). It adds the matched tools of a pack to the live run, and the next request carries their schemas (TS-2). Its answer carries the rules block of each owning pack, with the hold note in a held chat.
- Layers (a), (b) and (c) do not change. They stay the first pass.

**Added latency, by layer.**

| Layer | When it acts | Added wait on the critical path |
|---|---|---|
| (a) | Each turn with the flag on | One Redis read beside setup, and a regex. A few milliseconds (estimate). |
| (c) | Only when the turn-kind question already goes out | No extra request. A few more answer tokens, inside the existing wait (estimate). |
| (b) | Only when layers (a) and (c) both missed | One more model round of about 3.8 s (report `:121`), and one cold request. |
| (a′), PROPOSED | Each turn with `TOOL_SEARCH_ORGS` on | One lexical rank in memory. No request (estimate). |
| `find_tools`, PROPOSED | Only when the first pass missed | One more model round, as for layer (b), and one cold request. |

The first build of a pack in a process imports the owner module once. A delegation pays this cost each time today (`executor.load_agent_ms`, `orchestrator/executor.py:1982-2009`). The builder caches the module for each process.

**A wrong choice.** A missed pack costs one round of layer (b). A wrong pack costs tokens only. It never becomes sticky, because none of its tools ran.

**The cap.**
- A request carries at most 110 tools and at most 3 packs. OA-5 measured 110 tools at 51 of 54 turns (report `:85`, `:121`).
- A pack holds at most 35 tools.
- At the start of a turn, a load past the cap first drops the least recently used pack.
- In the middle of a turn, a load past the cap first moves a sticky pack out, the least recently used first (D169). Then it moves a pack that came in only by the words, the last one first (D169 item 8, as amended). A pack of the surface or of a reference stays, and so does a sticky pack that the member named in this turn. A pack with a tool that ran or started in this run stays too. With no such pack, `load_skill_tools` refuses. Its answer names `spawn_subagents` with that pack (§6), or the hand-off (`LOAD_NO_PATH`) for an owner that the loader reached.
- A sticky pack leaves at the start of a turn when the chat did not use it in the last 8 member turns. A tool of it that ran counts as a use, and so does a load by the model (task 1747).
- **With `SEAMLESS_TOOLS_ORGS` on (D244), §11.5.2 replaces the caps of this list.** The caps below hold with the flag off.
- **With tool search (TS-4, DECIDED, D222).** `MAX_REQUEST_TOOLS` stays 110. A found tool and `find_tools` itself count against it, and a found tool takes no place of `MAX_PACKS`. Past the cap, unused found tools leave first, then the packs of `PackRun.spare`. Only `find_tools` and layer (a′) refuse at the new budget of about 30 thousand schema tokens. A search adds at most 5 tools, and a turn makes at most 3 searches. §4.2.9 holds the room rule and the reasons.

**Typical tool counts.** These are estimates from the OA-5 base of 53 tools (report `:118`).

| Chat | Tools in each request |
|---|---|
| No app | 53, as today |
| Email | 83: 53, less `email_assistant`, plus 31 |
| Email and CRM | 90 |
| Email and Projects | 109 |
| A third app | The cap drops the least recently used pack |

**The prompt cache.** About 98 percent of the OA-5 input came from the cache (report `:241-244`). A cold pack turn cost about 16 times a warm one: USD 0.079 against USD 0.0048 (`:102-103`). So the tool list stays byte-stable within a chat:
- Sticky packs keep their first-load order. Pack tools always come after the core tools.
- A load at turn start changes the tools and the persona in one request. That request pays one miss.
- A load in the middle of a turn makes the next request miss. The next turn moves its rules into the persona, and that costs one more miss.
- `find_tools` (PROPOSED, D222) has the same cost. A miss on a request of 30 thousand tokens costs about USD 0.019, 2 to 3 times a warm pack turn (audit of 2026-11-14). Layer (a′) exists for this reason: it moves most loads to the start of the turn. Found tools come after the pack tools, in their first-load order, so the list stays byte-stable.
- A turn keeps one tier (`acb_skills/tier_policy.py:24-29`), so a load never changes the model.
- On an Anthropic tier, the cache marks sit on the stable system block, the last tool and the last message (`llm_caching_memory.md`, rows 3.2 to 3.4). A load in the middle of a turn loses all three. DeepSeek caches a prefix with no mark.

**Native sessions.** `MAF_NATIVE_SESSIONS` is off by default (`acb_common/settings.py:1299`). With it on, a session stores messages and tool calls. It never stores the persona or the per-turn context (`maf_coding_engine.md:4752-4757`). A load changes neither the digest nor the fingerprint (`:4724-4737`, `:4758-4764`), so a load drops no session. A sticky pack keeps the tool of each stored call on offer.

An eviction is the one case where a stored call names a tool that the run no longer offers. OA-7c must probe that case.

**Where packs act.** Packs act only in the stream run of the orchestrator, in the own chat of the member, with a verified member. These runs keep delegation:
- a shared room
- the WhatsApp batch path (D115)
- a delegated run

The tools of OA-4 have the same scope (the "As built, OA-4" notes at the top of this spec).

#### 4.2.3 The guards that move with the tools

**The rule.** A pack tool runs as its owner would run it in a sub-run of this chat. Three parts make the rule hold.

1. **The held answer, once per run.** At run start, the loader computes the held answer for each pack. It is `_run_no_egress(owner, run_ctx)` (`orchestrator/_tool_injection.py:417-429`), or a known mark in Redis (`acb_skills/agent_tools.py:220-227`). It uses the server-side org and thread of the run. A delegation to the owner would bind the same answer now (`orchestrator/executor.py:2085-2087`). For email it is true when the chat read mail before this run (`orchestrator/_tool_injection.py:411-413`). A Redis fault, and a run with no tenant or no session, are held too. The first email call of a clean turn marks the chat. Each later call of that turn runs held (STRICT, confirmed by the owner on 2026-10-27). So the first call of a clean chat is open, and each later call and turn is held.
2. **The scope of the owner, per call.** Each pack call runs in `artifact_context_scope()` with `agent_name=<owner>` and `no_egress=<held>`. This is the idiom of `_delegate_held` (`acb_skills/agent_tools.py:230-243`). The scope is the outermost wrapper, and the permission gate sits inside it.
3. **The held set, at load.** A held pack drops each tool that `_is_egress` names (`orchestrator/_tool_injection.py:432-447`), and each write of `egress.is_held_off_write` (D169). That is the held set of the owner itself (`tests/unit/test_no_egress_tool_audit.py:61-89`).

**As built, RX-1 (2026-11-02, D169).** A held chat keeps the writes that a card shows. The rule and its reasons are D169. The list is `egress.HELD_CARD_WRITE_TOOLS`.

- **What the code said before.** Each Projects tool says `open_world=False`, so a held Projects pack dropped nothing, class C included. The note said that the pack held no write, and the model believed the note. A held pack dropped only the four CRM writes.
- **Native, not MCP.** Each Projects and CRM pack tool is native: a `_StrictTool`, or a plain function. So the list needs no exception for MCP. `is_egress_tool` tests `_from_mcp` before the list, and `is_held_card_write` tests it too. An MCP tool with a borrowed name, mark and parameters is egress.
- **The 52 tools that stay.** The 47 class B tools of `skill_projects.manifest` stay. That is 10 of the core pack, 6 of `projects-bulk`, 11 of `projects-plan`, 15 of `projects-structure` and the 5 reminder writes. `promote_reminder` stays too. So do `create_lead`, `update_deal_status`, `log_activity` and `convert_lead`.
- **The 29 tools that stay off.** Each is a class C tool of `skill_projects.manifest`, and `OFF_PROJECTS` of `tests/unit/test_held_card_writes.py` is the table.
  - Archive: `archive_project`, `archive_task` and `unarchive_project`.
  - Delete: `delete_area`, `delete_attachment`, `delete_comment`, `delete_field`, `delete_project`, `delete_status`, `delete_tag`, `delete_task`, `delete_type`, `delete_view` and `report_delete`.
  - Many rows or a merge: `bulk_update`, `merge_tags`, `merge_tasks`, `revert_activity` and `set_status_set`.
  - A move or a new name: `convert_folder_to_project`, `move_project` and `rename_area`.
  - Access: `grant_access` and `revoke_access`.
  - People and reports: `add_report_recipient`, `attach_to_task`, `nudge_task`, `remove_report_recipient` and `set_report_schedule`.
- **Why those stay off.** Each is hard to undo, acts on many rows, or changes who sees or gets something. `add_report_recipient` and `set_report_schedule` are paths out of Metorite, because a report goes by mail.
- **A covered chain keeps H-236 as it was.** A CRM write can reach Zoho, and a run under a covered run holds member data of a sandboxed turn. So each run boundary binds `covered_chain` from `_tool_injection._covered_chain`, and `is_egress_tool` keeps a listed write only outside that chain. Fences: `test_a_covered_parent_calls_crm_assistant_and_the_writes_are_gone` and `test_a_grandchild_keeps_the_flag`.
- **Two tests, on purpose.** `is_held_off_write` is a second test beside `is_egress_tool`, because a covered run keeps its pinned tools. `_apply_no_egress` asks `_covered_hold` once for the run. A held pack always applies it, because a covered org builds no Projects pack.
- **The Mirror drop reads the mode in a held chat too.** A held run used to skip that read, because the egress rule took the writes. Now the writes stay, so the read must run. A failed read keeps the tools, and the 409 relay is the fallback. A covered chain still reads nothing, because the egress rule takes the writes there.
- **The switch.** `egress.held_card_writes_on` is the one reader of `HELD_CARD_WRITES_ORGS`. Off, `is_held_card_write` and `is_held_off_write` keep nothing and drop nothing, the two `_NO_WRITES` texts stand, `chat_is_held` reads False, `PackRun.spare` is empty, and `_chat_marked` asks Redis nothing. So a flip is the whole of the slice, and a SIGHUP undoes it.
- **A top-level run.** `no_egress` lives on the run and the mark lives on the session, so a top-level run in a marked chat bound `no_egress=False`. `_tool_injection._apply_chat_hold` puts `egress.ChatHoldProvider` on a run that holds a write of `is_held_off_write`. It withholds and refuses those writes while `chat_marked_now` is true. It reads that at each request, so a mark in the middle of a turn counts. It touches no egress tool.
- **The mark at a run boundary.** Injection is sync, and the process cache misses a mark after a restart. So each boundary awaits `_chat_marked` once and binds `egress.CHAT_MARK_KEY`. It fails closed, and a parent's True passes down. `_covered_hold` reads it through `chat_marked_now`.
- **A write of an owner outside a pack family.** `is_held_off_write` takes an `owner`, because the run of an owner can hold a write that no family names. `_apply_no_egress` passes the agent of the run. A tool that the platform injected is not the owner's own tool. A bare name proves nothing here.
- **A bare name holds to the pin.** `tool_annotations.CARD_WRITE_PARAMS` records the parameters of each `card_write` tool, and `is_held_card_write` reads that record for a name. So `permission_policy._reaches_out` no longer skips the pin.
- **The card.** `acb_common.card_body` is the one rule of a card body, for the Projects tools and the CRM tools. `writes._confirm` is the door: a body past the clip refuses in each chat, and a cut refuses in a held chat. `writes._held_chat` reads `egress.chat_is_held`. The CRM twin is `_held_fields_block`.
- **The audience.** `GET /projects/nodes/{id}/audience` takes `people` and `beyond`. It answers `count`, `everyone`, `sample`, `without_access`, `gains` and `gains_count` from `notifications.project_grant_holders`, the predicate of the move guard of an outside agent. The read costs one query per member, so only a held card asks it. `GET /projects/tasks/{id}/watchers` adds `audience`, the list that `add_comment` reads.
- **A mention.** `acb_common.mentions` is the one parser. The gateway imports it, so the card and the write cannot disagree.
- **A pack with a tool in flight stays.** `note_used` runs after a tool returns, and a send can wait on its card for minutes. `_pack_call` calls `pack_tool_runs` before any await, and `PackRun.spare` reads that record. `_admit_pack` reads it again after the build, and nothing awaits from there until the pack leaves.
- **The reader.** `egress.write_must_show_card` is the one reader for a write that a rule lets act at once. It reads `no_egress_for_this_run`, then the mark of the session, and a Redis fault reads as marked.
- **The room rule.** `PackRun.spare` names the packs that can leave, with no tool that ran or started in this run. It is a sticky pack that the member did not name in this turn. It can also be a pack that came in only by the words (D169 item 8, as amended). `plan_loader` takes them as *spare*, so a full run still offers a pack, and the run holds `load_skill_tools`. `LoadSkillTools._make_room` moves the pack out with `context.remove_tools`, after the new tools join, and it calls `drop_sticky`. The answer of the load says which tools left.
- **The reach on a promise (task 1747).** For an owner of `SPECIALIST_STAYS_UNTIL_REACHED`, the reach counts a spare pack as free too. This reverses the old note "*spare* widens the offer only". Two Projects packs fill a request, and a specialist that stays brings the hand-off of 2026-11-02 back. The trade: the specialist and the route line leave on a promise. When the promise breaks in the turn, the load refuses, `via_failed` opens the hand-off, and `LOAD_NO_PATH` names it. The reach of each other owner does not change.
- **After a pack leaves.** `PackRun.holds` leaves it out, so `note_used` writes nothing for it and `PackRun.refusal` reads the rest. A hand-off to its owner opens if the loader was the only path. The persona keeps its rules until the next turn. A pack that left is not on offer again in this turn.
- **Layer (c) moves no pack.** MAF copies the tool list before `before_run`, so a move there cannot reach the request. The model can load in its first step.
- **The same limit binds tool search (TS-0, PROPOSED, D222).** Layer (a′) must run in `_apply_tool_packs`, before the run starts, and never in a `before_run`. `find_tools` adds tools only through `context.add_tools`, as `LoadSkillTools` does. A found tool is a tool of the `_pack_tools` build, so it keeps each guard of this section. Two guards are the exception. The hold note rides in the rules block, so the answer of `find_tools` must carry that block. The MCP rule has one caller, `_admit_pack`, so `find_tools` must call `_beside_mcp` too (§4.2.9).
- **Fences.** `tests/unit/test_held_card_writes.py` holds the table, the fail-closed cases, MCP, the card door, the pack path and the reader. `tests/unit/test_pack_room.py` holds the room rule, with two real stream runs.

**As built, task 1747 (2026-11-06, in review).** The production thread a398b43e failed on 2026-11-05 UTC. The member saw 'Function "create_task" not found', and the same text for five other Projects tools. `choose` picks the packs again at the start of each member turn. A pack that held the tool left, and the model's history still showed the tool. Nothing told the model.

- **A pack that the last turn used stays.** `choose` passes the packs that the last member turn used to `_step_aside` (`fresh`), and no order moves such a pack. Four rows of the production table were this case: `create_tasks`, `update_status`, `set_status_set` and `delete_status`.
- **Two orders of the step-aside (fix round 2).** With a spare pack, the plan reaches the owner. Then only a sticky pack that this turn does not name (`named`) steps aside. So the core pack and a pack that this turn asked for stay. The spare pack gives the reach ("The reach on a promise", above). With no spare pack, the order of PJP-2 fix round 3 applies, with the guard of `fresh`. So an org that `HELD_CARD_WRITES_ORGS` does not name keeps its reach (D169 item 13).
- **A load by the model is sticky.** `LoadSkillTools._load` calls `note_used` after the tools join. So the next turn holds the pack, also when none of its tools ran. A load by layer (c) is not sticky until one of its tools runs.
- **The turn says which packs left.** `PackRun.gone` holds the sticky packs that left at the start of the turn (`Choice.evicted`). `PackRun.gone_offered` names the ones that the loader offers. `tool_packs.left_line` is the one text, modelled on `LOAD_MADE_ROOM`. It tells the model to call `load_skill_tools` first for an offered pack, and not to call the tools of the others in this turn. `executor._pack_left_block` puts the line last in the context of the turn, after the cache break, so the persona keeps its bytes. A delegated run drops the record, so it gets no line.
- **An explicit load beats a words-only pack (D169 item 8, as amended on 2026-11-06, option A).** In three rows the cap moved the Projects pack out for packs that the member's words named (email, CRM, bulk). Then the reload did not fit. Now such a pack gives way. `PackRun.words` holds the packs of the layer "words", and `PackRun.spare` gives them after the old sticky packs, the last one first. With the room still full, the reload answers `LOAD_NO_PATH`, and the chat hands off.
- **The answer when a words pack leaves (fix round 2).** The member asked for the work of that pack in this turn. So `made_room_line` gives `LOAD_MADE_ROOM_ASKED`, not `LOAD_MADE_ROOM`. It names the hand-off to the owner of the pack when `PackRun.refusal` gives None, as `LOAD_NO_PATH` does. `PackRun.leaves` opens the hand-off to a Projects owner that the loader reached. Else it tells the model to say which part did not run. Row 16:37:28 is this case: the bulk pack leaves for the core pack.
- **A tool of a spare pack in the same step (fix round 2).** MAF starts each call of a step as its own task. A build can end with no suspension, so a load could read `PackRun.ran` before a sibling call reached `pack_tool_runs`. `_admit_pack` yields once before that check. When a call still starts after the move, `note_used` writes the pack that left, and `_make_room` keeps its state. The next turn then holds the pack again, or names it in the line of the turn.
- **When the owner stays unreached.** Each Projects pack in the request was used in the last member turn, and no pack is spare. With the switch off, "now tidy them up" after a turn that used the core and plan packs is this case.
- **Fences.** `tests/unit/test_pack_turn_keeps_used_packs.py`: the name of a test of a row starts with its time in the production table. `evals/trajectories/test_pack_turn_trajectory.py` runs the turns of the report.

In this table, `_tool_injection.py` and `executor.py` are in `orchestrator/`. `egress.py` is in `acb_skills/`. `agents.py` is `agent-email-assistant/agents.py`.

| Guard | Where it lives now | How it holds in a pack call |
|---|---|---|
| The held run (H-236, EM-G11d) | `_run_no_egress` (`_tool_injection.py:417-429`), read by `no_egress_for_this_run` (`egress.py:1110-1126`) | The scope binds the answer of the owner. `_egress_held()` reads it unchanged (`agents.py:81-92`) |
| The held card (§21) | `_held_card_mode()` (`agents.py:95-106`), `HELD_CARD_SEND_TOOLS` (`egress.py:991-1024`) | The same function gives the same answer. The gateway builds and records the card as today |
| The card-bound pin (H-374) | `is_card_bound_send` (`egress.py:1059-1077`) | The wrapper keeps `__wrapped__` and `__tool_risk__`. The name, the mark and the parameters still match |
| The hold note | `EgressGuardProvider` (`egress.py:1162-1171`) | A held pack adds the same note to its rules |
| The held set | `_withhold_egress_from_agent` (`_tool_injection.py:477-508`) | The loader drops the same tools from a held pack |
| The session mark (EM-G11f3) | Before an email sub-run (`egress.py:306-326`, `executor.py:2088-2092`) | The first email call of a run marks the session before the tool body runs |
| The untrusted-answer card | The gate (`_tool_injection.py:1060-1071`) | No change for the tools of the orchestrator. A pack call skips the card, because the scope names the owner (`_tool_injection.py:1168-1183`). No act shows two cards |
| Store writes in a mail run | The gate (`_tool_injection.py:1053-1055`), `run_holds_mail` (`egress.py:407-429`) | After the mark, each store write refuses. The memory extraction after the run skips too |
| The frame on stranger text | Each email tool (`agents.py:39-42`, `_frame_email` at `:1150`) | It is in the tools, so it moves with them |
| No MCP server beside mail | `_inject_mcp_servers` skips an agent that reads stranger text (`_tool_injection.py:2907`) | A run with the `email` pack gets no registry MCP server. Packs load before the MCP step (`executor.py:5636`) |
| Delegations from a mail chat | `_delegated_no_egress` (`_tool_injection.py:388-414`) | After the mark, each run that this run starts is held. That includes each child of OA-9 |
| Confirmation cards | `request_confirmation`, the one card seam (`agents.py:138-198`) | The card is an event of the stream of the orchestrator. That is one hop less than today (`navigation_shell.md:1237-1248`) |
| Profile writes close after a read | Reads call `close_writes()` (`acb_skills/memory_tools.py:224`, `executor.py:2525-2528`) | The wrapper calls it after each pack call |
| Narrowing | `narrow_tool_for(AGENT_NAME, ...)` (`acb_skills/narrowing.py:1276-1286`) | The tool keeps the name of the owner. `NARROWING_AGENTS=email-assistant` keeps its meaning |
| CRM Mirror mode | `_drop_mirror_record_writes` and `MIRROR_RECORD_WRITES` (`_tool_injection.py`, about :1586-1625) | The CRM pack builder runs the same drop inside `_pack_tools`, so each layer gets it (OA-8a) |
| The CRM number check | `AnswerCheckProvider` (`acb_skills/answer_check.py:10-14`) | The orchestrator already holds CRM tools. In a pack, the check reads raw CRM results, not the relay of a model (`:23-27`) |

**The email working set.** The wrapper writes the working set after each email call. It uses `_email_working_set_for` and `_record_email_working_set` (`orchestrator/executor.py:1872-1979`). The OA-5 fixture does the same (`evals/one_assistant_measure/pack.py:147-179`).

**What does not change.** `UNTRUSTED_INPUT_AGENTS` stays `{"email-assistant"}` (`acb_skills/egress.py:162`). If the orchestrator joined that set, each run of the orchestrator would be held. No guard function changes (§8).

**The floor in a mail chat (owner answer 1).** The own run of the email assistant holds no `web_search` and no `fetch_page` (`agent-email-assistant/config.json`, `floor_opt_out`). A run with the email pack KEEPS both tools, behind the untrusted-answer card. The orchestrator works that way today after an email answer (`orchestrator/_tool_injection.py:1060-1071`).

**The pin test.** `tests/unit/test_egress_card_bound_pin.py` passes unchanged. Packs never enter `build_agents()` or `_inject_agent_tools`, which `_run_tools` calls (`tests/unit/test_no_egress_tool_audit.py:160-168`). The claim at `test_egress_card_bound_pin.py:166-178` is that only the email agent holds a held-card tool. With packs, the run of the orchestrator holds the same function objects, in the scope of the owner. A new fence pins that (OA-7b).

#### 4.2.4 The tier rule

- A pack turn runs on the tier policy of the orchestrator. Its default is `tier-balanced` (`orchestrator/agents.py:884`).
- The turn kind can raise the tier. "A reply or a document that needs judgement" counts as `analysis`, which runs on `tier-powerful` (`acb_skills/tier_policy.py:162-170`, `:106-111`).
- Each pack declares a `tier_floor`. The email pack sets none in OA-7, for three reasons:
  - OA-5 ran email work on the tier of the orchestrator with the same accuracy (report `:64-67`, `:85`).
  - Both tiers served one model then (`:245-247`), so a floor changes no model today.
  - Email packs are sticky. A floor would put each later turn of the chat on the top tier, also a turn about another app.
- Delegations keep their rule. `_sub_agent_tier` still floors each delegated run at its own default (`orchestrator/executor.py:8743-8764`).

**`AI_REASONING_OFF_AGENTS=orchestrator`.** A pack turn is a turn of the orchestrator. So an Auto turn of kind `chat` runs with thinking off (`acb_skills/tier_policy.py:285-304`). A turn under 12 words counts as `chat` (`:506-509`). So "reply to Anil, we pay Friday" can write a draft on `tier-balanced` with thinking off. Today the email sub-run writes it on `tier-powerful` with thinking on.

OA-5 did not measure this state, because tier routing was off in the eval (report `:76-79`). OA-7h runs the measure again with the tier flags of production. If a reply check falls below delegation, set `keeps_reasoning` on the `email` pack. Then `RunTierPolicy.reasoning_effort()` (`acb_skills/tier_policy.py:666-675`) returns None in a run that holds that pack.

#### 4.2.5 The words of the member and the chat constraints

- **OA-1 (`acb_skills/handoff.py`).** A pack turn delegates nothing, so `head_task` heads nothing. The orchestrator reads the words of the member in its own history. `head_task` still heads each delegation that stays (`acb_skills/handoff.py:224-243`): unpacked apps, background calls and the children of OA-9.
- **The reply rules of OA-2 (`acb_skills/handoff.py:61-72`).** In a pack turn, the orchestrator reads each source itself. So the pack rules carry the first-hand form (`evals/one_assistant_measure/pack.py:83-85`). "A file name is a label, not content. Say a fact that you did not read as a guess." OA-5 showed that the shape does not fix cause C2 (report `:188-209`). OA-3 fixes it.
- **OA-4 (`acb_skills/chat_constraints.py`).** The kept corrections already show in the per-turn context of the orchestrator (`orchestrator/executor.py:11581-11587`). The two correction tools already belong to the orchestrator (`orchestrator/agents.py:1199-1207`). Nothing changes.
- **The tier question.** It still reads only the task (`orchestrator/executor.py:8862-8865`).

#### 4.2.6 The rule against an unasked draft (OA-7g)

**Status: shipped live ahead of OA-7, owner 2026-10-26.** It ships as its own small PR, with no flag (owner answer 4).

In OA-5 the member only corrected a date. Both shapes then made a reply card and saved a draft (report `:176-186`). Both shapes failed, so the rule goes in two places, and both are always on:
1. **The persona.** It is a new rule 12 of the orchestrator persona, after `orchestrator/agents.py:171`. It acts in both shapes.
2. **The task head.** It is one more line of `handoff._RULES` (`acb_skills/handoff.py:61-72`). It acts in each delegated task.

The text: "A correction is not a request. When the member only corrects a fact, say what changed. Do not draft, save, send or change anything until the member asks."

OA-5 §7 named OA-4 as the home of the rule (report `:324-326`). The owner chose to ship it live instead. The acceptance stays in OA-7h: the OA-5 check `no_write` passes on `reply_correction` turn 1, 3 of 3, on both arms.

#### 4.2.7 The flag

- **`TOOL_PACKS`** is a comma list of pack slugs, or `*`. Empty means off.
- **`TOOL_PACKS_ORGS`** lists the organization ids that may use packs, or `*`. Empty allows none.
- **The one reader** is `acb_skills.tool_packs.packs_on(org)`. It fails closed.
- **A pack follows its parent** (owner decisions "Inherit", 2026-11-04, task 1479). `packs_on` adds each pack of `tool_packs.FOLLOWS` wherever the list names its parent. `projects-reports` follows `projects-plan` (PJP-2), `projects-authority` follows `projects` (ALN-4), and `calendar-day` follows `projects` (CAL-1a, task 1675). `crm-forms` follows `crm-records` (CRM-M10 WF-6a, task 5905). See `project_planning.md` §3.3. So a new pack of an owner turns no tool off on a box with an explicit list. An admin who turns a parent family off for an agent turns its following pack off too (`with_followers`). Fence: `tests/unit/test_tool_packs_registry.py`.
- **WF-6a: the `crm-forms` pack** (BUILT, 2026-12-10, task 5905, in review). It holds the 13 web form tools of `crm-assistant`, and it follows `crm-records`. So the merge turns it on in production, and the owner approves the merge. `crm_conversational.md`, "WF-6a build notes", owns the rules. Three rules are new here. The page of a part of an app can name its own surface (`AssistantFacts.surface`), and the Forms tab sends `crm-forms`. `Pack.quiet_on` names the surfaces where the words of a pack do not load it. `TURN_KEEPS` names the packs that the cap moves out last, while the page or an explicit act names them. The words of the turn win over the page. `CLOSES_WITH_ONE_PACK` names the owners whose hand-off closes while the run holds one of their packs. Fences: `tests/unit/test_crm_forms_pack.py` and `tests/unit/test_tool_packs_choice.py`.
- **FORGE-W4: the `projects-agents` pack** (BUILT, 2026-12-11, task 5993, dark). It holds the four tools of the member's coding agents, and `metorite_forge.md` §11.5 owns them. `tool_packs.hidden_packs` hides it for each organization that `AGENT_CHAT_START_ORGS` does not name, also where `TOOL_PACKS` is `*`. For a named one it follows `projects`. `owner_packs` leaves it out, so it changes no hand-off. Fence: `tests/unit/test_agents_pack_off.py`.
- **CAL-1a: the `calendar-day` pack** (BUILT, 2026-11-07, task 1675). The pack is NOT dark. It follows `projects`, and production's `TOOL_PACKS` names `projects`, so the pack is on at the next release. The main chat gets the day planner. The pack holds eight `skill_my_tasks` tools: `my_tasks_plan_day`, `my_tasks_replan_day`, `my_tasks_rollover`, `my_tasks_day_digest`, `my_tasks_set_one_thing`, `my_tasks_schedule`, `my_tasks_unschedule` and `my_tasks_list_schedule`. The owner is `projects-assistant`. Its `_agent_tools()` builds them, and its `_own_tools()` stays `skill_projects.__all__`, so the specialist and `own_tool_scope` do not change. The pack comes before `studio` in `PACKS`, so the cap drops `studio` first and this pack second. `REACH_MIN_TOOLS` is 9, so these eight tools do not count as a way to reach the owner. In a held chat the pack keeps its two reads and holds off its six writes (`egress.HELD_OFF_PACK_WRITES`). The Tasks assistant keeps all eight. Fences: `tests/unit/test_calendar_day_pack.py` and `tests/unit/test_calendar_day_held.py`.
- **CAL-2: calendar settings in the `calendar-day` pack** (BUILT, 2026-11-07, task 1676). The pack holds ten tools now. The two new ones are `my_tasks_get_calendar_settings` (read only) and `my_tasks_update_calendar_settings`. They cover the calendar fields of `GET` and `PUT /tasks/settings` only: the standing instruction, the working hours, capacity, buffer, focus run, break, lunch, energy windows, auto rollover and time zone. The tools have no parameter for a model choice, a sync flag, `capture_dedup` or `day_templates`, and the strict tool refuses such an argument by name. The write has no card. It proposes first, as the planner does: `confirmed=False` writes nothing and returns the lines "Working hours: 9-17 -> 8-18", and `confirmed=True` saves only the fields given. Hour 0 stays 0. `REACH_MIN_TOOLS` is 11, so the ten tools still do not count as a way to reach the owner. In a held chat the pack holds off the write too (seven writes, two reads). The Tasks assistant does not get the tools. Fence: `tests/unit/test_calendar_settings_tools.py`.
- **CAL-3: day rules in the `calendar-day` pack** (BUILT, 2026-11-07, task 1677). The pack holds fourteen tools now. The four new ones are `my_tasks_list_day_rules` (read only, numbered "1. Mon-Fri 8-11 focus 'Deep work'"), `my_tasks_add_day_rule`, `my_tasks_edit_day_rule` and `my_tasks_delete_day_rule`. They read and write `day_templates` of `/tasks/settings`. Each write proposes first (`confirmed=False` writes nothing and shows "Version: <token>"), applies only with that version (no version: refused, changed list: refused with nothing written, because a rule number is valid only for the list the member saw), checks the rule as the server normaliser does and refuses in text instead of dropping it, and edits by the number shown in the list. A write saves the whole list, so `PUT /tasks/settings` takes an optional `If-Match` header. The token is the sha256 hex of the canonical JSON (sorted keys) of the normalised list, and `GET` and `PUT` return it in `ETag`. With `If-Match` the server locks the member's row in the same transaction and answers 412 with nothing written when the token differs. With no header the write is as before, so the Calendar sheet is unchanged. The tool answers a 412 with "The day rules changed since I read them. Read the list again." `REACH_MIN_TOOLS` stays 11, and `tool_packs.REACH_NOT_WORK` names `calendar-day`, because a count cannot tell a pack of 14 tools from `projects-reports` with 11. In a held chat the pack holds off ten writes and keeps four reads. Fences: `tests/unit/test_day_rules_tools.py` and `tests/unit/test_day_rules_if_match_r8.py`.
- **CAL-4: the two day flows in the `calendar-day` pack** (BUILT, 2026-11-07, task 1678). The pack holds sixteen tools now. The two new ones are `my_tasks_start_my_day(energy_note)` and `my_tasks_close_my_day()`. Each gathers the steps of the Calendar app in ONE reply and changes nothing, because it calls only `GET` routes and the `apply=False` proposals. Start my day follows `StartupRitual.tsx`: the digest of today (`GET /tasks/calendar/day-summary`), a rollover proposal (`rollover-today`), the unscheduled next actions to pick the One Thing from (`GET /projects/my/inbox`) and a rebuild proposal (`plan-today` with the energy note). Close my day follows `EndOfDayReview.tsx`: what got done and what did not (`day-summary`), the rollover proposal, and the tasks to seed tomorrow with. A step that fails shows "The rollover proposal is not available now: <reason>" and the other steps stay. Each reply ends with the next steps: the tools the model calls after the member agrees (`my_tasks_rollover`, `my_tasks_plan_day` and `my_tasks_set_one_thing`). The server keeps ONE pending proposal for the day, so the model proposes again before it applies. **Limit.** The planner tools plan TODAY only (`my_tasks_plan_day` has no date), so Close my day cannot fit tomorrow. It says so and offers the One Thing for tomorrow (`my_tasks_set_one_thing` with tomorrow's date). Both tools sit in `egress.HELD_OFF_PACK_WRITES`: the propose calls store a pending plan on the server. `REACH_MIN_TOOLS` stays 11. Fences: `tests/unit/test_day_flows_tools.py` and the rows of `test_calendar_day_pack.py`, `test_calendar_day_held.py` and `test_pack_requests.py`.
- **PAR-5: the `settings` pack** (BUILT, 2026-11-22, task 3108, dark). Its nine tools read and change the member's settings in the main chat. The module `settings_tools` holds eight of them. The module `profile_tools` holds `profile_read`. The owner is `settings-keeper`, a pack-only owner such as `studio-builder`. It is in `PACK_ONLY_OWNERS`, `NO_PERSONA_BULLETS` and the owner list of the gateway, and it never runs. The pack has no surface, and it is in no `FOLLOWS` entry. It comes before the Studio packs in `PACKS`, so the cap drops the Studio packs first. It is on only where `TOOL_PACKS` names `settings`, and only the owner writes that line. Each tool sends its route as the verified member of the run. No tool takes a member or an org, as R5 says. A change to the member's own setting acts at once and names the old value for the undo (D-CF-5). A run where `egress.write_must_show_card` is true shows one card first. A change to an organization default or the logo always shows one card. Fence: `tests/unit/test_settings_tools.py`.
- **CAL-6a: the saved day and the roll-over log in the `calendar-day-state` pack** (BUILT, 2026-11-08, task 1680. Own pack: owner, 2026-11-28). The two tools only read. `my_tasks_get_day_state(date)` reads `GET /tasks/calendar/day-state` (`day`, today when empty). It shows the One Thing (its title when the task is readable) and the seeded task ids, with a page line. `my_tasks_rollover_log(offset, limit)` reads `GET /tasks/calendar/rollover/log` (`limit`, 100 at most). It shows what the roll-over moved, from one day to another, newest first. The two tools have a pack of their own, and `calendar-day` keeps its twenty tools. With twenty-two tools, the turn "block two hours on my calendar for the task" lost the core `projects` pack. The pack follows `projects` (`FOLLOWS`), so `TOOL_PACKS` needs no new line. Its words are the day-state and roll-over-log phrases. Both tools are in `PACK_ONLY_TOOLS`, so the Tasks assistant does not change. `GET /api/tasks/calendar/day-state` moves from DEBT to COVERED, and the DEBT ceiling for the calendar goes from 2 to 1. Fences: `tests/unit/test_day_state_reads.py` and `tests/unit/test_my_tasks_p1b_tools.py`.
- **CAL-6b, first part: "block the next hour"** (BUILT, 2026-12-03, task 1680). No new tool and no new pack, so no turn holds more tools. `my_tasks_schedule` takes `start="now"`, which is the next quarter hour from the server clock, and `minutes` (5 to 1440). With "now", an `end` needs its offset, and the reply states both times in UTC. The words "block the next hour" and four like it load `calendar-day`. The tool takes a task id, so the chat finds the task first. Still open after it: one card that blocks the next hour with short tasks. CAL-6c is the scripted eval. Fence: `tests/unit/test_calendar_block_time.py`.
- **CAL-6c: the scripted eval of the calendar requests** (BUILT, 2026-12-03, task 1680). Fourteen requests of a member run through the real orchestrator with a scripted model and a fake gateway. Each case asserts that the words put the tool in the first model request. It also asserts the routes, the write bodies, the query of the event read and the reply line of the tool. The eval proves the path and never the choice of a real model. The audit did not record its full list of 14, so the cases cover the gaps that it names. Three requests loaded no pack, so `calendar-day` gains the phrases for "block 2 hours" (2 to 4), "my 3pm block" (each hour) and "buffer between meetings". Known limits: a turn that says a whole phrase in another sense, such as "block 2 hours of API access", also loads the pack. No tool finds a free time for a task ("find me a time for the report"). Fence: `tests/unit/test_calendar_chat_eval.py`.
- **The gate** is OWNER-GATE in production, and `work_plan.md` §6 D4 names it. The flag moves the guards and the spend.
- **`TOOL_SEARCH_ORGS`** (BUILT in TS-2a PR 3, dark, D222) lists the organization ids that get `find_tools`, or `*`. Layer (a′) joins it in TS-3. It is empty by default. It acts only where `packs_on` allows packs, and it searches only those packs.
  - **One reader**, `tool_packs.tool_search_on`, in the pattern of `packs_on`. It fails closed. The name ends in `_ORGS`, so a SIGHUP reloads it with no deploy (`docs/flag_reload.md`).
  - **The flip is owner-only.** It moves which tools a run holds, and it spends model tokens. TS-2a PR 3 added the flag to `work_plan.md` §6 D4, beside `TOOL_PACKS`.
  - **Off leaves each item of the list below byte-identical**, and the run reads and writes no state of a found tool. The fence is `tests/unit/test_tool_search_off.py`, in the pattern of `test_tool_packs_off.py`.
- **G2: `CHAT_PACKS_BATCH_ORGS`** (BUILT, dark, task 3494, `chat_reach.md` §3.2) lists the organization ids, or `*`. Empty means off. With the org named, the member's own WhatsApp turn holds the read tools of its packs. The words or the sticky packs of the turn choose them.
  - **One reader**, `tool_packs.packs_batch_on`. It fails closed. Two callers ask it, `executor._start_pack_turn` and `executor._whatsapp_pack_turn_due`. The first runs with `whatsapp=True`. The second reads the channel. A SIGHUP reloads it (`docs/flag_reload.md`).
  - **The gates** are the channel `whatsapp` that `bot_run` binds, a solo room, a chat thread, the verified member and no delegation. A workflow run, a shared room and a sender with no verified member get no pack.
  - **Read only.** `tool_packs.batch_read_tools` keeps a tool only when the risk registry marks it read-only, so a tool with no mark leaves. A mail pack never loads (`batch_allowed`), so the run keeps its MCP servers. The record refuses no hand-off, so the specialist still does the writes. A write tool that reaches a pack call answers `tool_packs.BATCH_WRITE_REFUSED`.
  - **The subset.** The WhatsApp subset holds the READ tools of the Projects packs, the Studio read packs, CRM and calendar-day, but never a display tool (`subagent_contract.DISPLAY_TOOLS`). **Owner question (task 3494):** may a WhatsApp turn read CRM, calendar and Projects data? The recommendation is yes.
  - **No loader.** The turn holds no `load_skill_tools`, no `find_tools` and no published skill. Its sticky state lives in `tool_packs.BATCH_NAMESPACE`, so a WhatsApp turn never changes the sticky packs of the web chat.
  - **Off leaves the batch run byte-identical**, and the run never calls the pack turn. The fence is `tests/unit/test_chat_packs_batch.py`.

**Off leaves these byte-identical:**
- the tool names of the orchestrator, their order and each specialist tool
- the persona, with rule 12 of OA-7g
- the body of the turn-kind request
- the per-turn context
- each task head

With the flag off, the loader reads and writes no pack state. The fence is `tests/unit/test_tool_packs_off.py`, in the pattern of the off test of OA-4.

#### 4.2.8 The OA-7 slices

Each slice merges alone, in this order.

| Slice | What | Risk |
|---|---|---|
| OA-7g | The rule against an unasked draft. Shipped live ahead of OA-7, owner 2026-10-26 (PR #1356, `344cad4fc`, fence `tests/unit/test_no_unasked_draft.py`) | LOW |
| OA-7a | The pack key in WS-23, the email split, the rules, the flag reader. BUILT, dark, 2026-10-26 | LOW |
| OA-7b | The guarded pack builder, with no live caller. BUILT, dark, 2026-10-26 | HIGH |
| OA-7c | Layer (a) and sticky state: packs in live runs. BUILT, dark, 2026-10-27 | HIGH |
| OA-7d | The structured `surface` field from the dock. BUILT, dark, 2026-10-27 | LOW |
| OA-7e | Layer (b): `load_skill_tools`. BUILT, dark, 2026-10-27 | MEDIUM |
| OA-7f | Layer (c): pack items in the turn-kind request. BUILT, dark, 2026-10-27 | MEDIUM |
| OA-7i | With packs on, the loader replaces the specialist hand-off. BUILT, dark, 2026-10-28 | HIGH |
| OA-7j | The `email` pack rules: search first, "send it" is `send_draft`, no unasked draft. BUILT, dark, 2026-10-28 | MEDIUM |
| OA-7h | The email measure on real code, with the tier flags of production | LOW (eval only) |

**OA-7a. The registry and the flag.**
- **Files.**
  - `acb_skills/skill_families.py`: the `owner` key, and the families `email` and `email-setup`
  - `acb_skills/tool_packs.py` (new): the rules, references, words, `tier_floor`, `keeps_reasoning` and `packs_on`
  - `acb_common/settings.py`: the two settings
  - `tests/unit/test_skills_registry.py`
- **Acceptance.**
  - The two email families together equal `own_tool_scope`, and no tool is in both.
  - `build_catalog` prices each pack from the tools of its owner.
  - No caller reads the flag yet.
- **Fence.**
  - `test_skills_registry.py` gains the owner universe.
  - The new `tests/unit/test_tool_packs_registry.py` fails on a pack with more than 35 tools.

**OA-7b. The guarded builder.**
- **Files.**
  - `orchestrator/_tool_injection.py`: `_pack_tools(slug, run_ctx)`
  - `acb_skills/tool_packs.py`: the scope helper
- **Acceptance.**
  - The builder loads the owner module once for each process.
  - It puts the gate inside and the scope of the owner outside.
  - It drops the held set, and it marks the session before the first email call.
  - It writes the working set, and it closes profile writes.
  - It skips a name that the run already holds.
  - Each held-chat and card test passes with the email tools from the builder.
  - `test_egress_card_bound_pin.py` passes unchanged.
- **Each test runs twice.** `load_email_agent` in `tests/unit/_held_card_fakes.py` gains a pack mode. These tests then run once in each mode: `test_held_send_*.py`, `test_email_chat_reply.py`, `test_held_send_guidance.py` and `test_one_assistant_email_cards.py`.
- **Fence.** The new `tests/unit/test_pack_guards.py`. Each case names its mutation:
  - Open and held pack runs equal the open and held runs of the owner (`EXPECTED_WITHHELD`, `SECTION_21_WITHHELD`).
  - Each held-card tool in the pack is the own function of the email module.
  - The mark comes before the tool body.
  - A pack write asks its own card, and never the untrusted card too.
  - After the mark, the own `fetch_page` of the orchestrator asks the untrusted card.
  - After the mark, each store write refuses.
  - A run with the `email` pack gets no MCP server.
  - Each reader of `agent_name` in `egress.py` and `_tool_injection.py` reads the owner inside a pack call.

**OA-7c. Layer (a) and sticky state.**
- **Conditions from OA-7b (fix round 1, 2026-10-27).**
  - Never keep a `PackBuild` across runs. Build each pack again at the start of each run.
  - Build the packs after the run binds its tenant. A build with no tenant is held, and it holds no send.
  - Key the run check of each pack call on a value that the server mints. Today it is `run_id`, and a client can set it (`gateway/routes/agent.py`, `req.run_id`).
  - Two pack calls at the same time can each read the working set before the other writes it. So one update can be lost.
  - The event "Now working on <mailbox>" goes to the run queue only. On a run with a relay and no queue, the event is lost.
  - The hold note of a held pack must name no other assistant, as `EGRESS_HELD_PACK_ANSWER` does.
- **Files.**
  - `orchestrator/executor.py`: the choice after `:5470`, and the apply after `:5596` and before `:5603`
  - `acb_skills/tool_packs.py`: the Redis state, the persona swap and the rules append
  - `orchestrator/agents.py`: the email bullets become one constant, so that the swap is exact
- **Acceptance.**
  - With the flag on, an email turn holds the `email` pack and not the `email_assistant` tool.
  - A delegation to `email-assistant` from the chat run gets the pack refusal (`evals/one_assistant_measure/pack.py:47-50`). Since fix round 1, the refusal acts only while the run holds both `email` and `email-setup`.
  - With `email` alone, the hand-off stays open, and the rules show the routing line for a rule, a setting, the knowledge and the writing style.
  - Rooms, WhatsApp and delegated runs see no pack.
  - The persona holds the rules in load order.
  - With native sessions on, a turn after an eviction does not fail on its stored calls.
- **Fence.**
  - `tests/unit/test_tool_packs_choice.py`: each input of layer (a), sticky on use, the decay, the cap and the order
  - `tests/unit/test_tool_packs_off.py`

**OA-7d. The surface field.**
- **Files.**
  - `cp/lib/shell/AssistantDock.tsx` and `cp/hooks/useAgentChat.ts`: send `surface`, the app slug of `here.href`
  - `cp/app/api/agent/chat/route.ts:668`: pass it on
  - the payload read in the executor
- **Acceptance.**
  - A turn from `/email` loads the `email` pack with no email words.
  - A forged `surface` only adds a pack that the flag allows. It changes no guard.
- **Fence.** A Vitest case on the request body, and a unit case on the server read.

**OA-7e. `load_skill_tools`.**
- **Files.**
  - `acb_skills/tool_packs.py`: the tool and its `FunctionMiddleware`
  - `orchestrator/_tool_injection.py`: the provider on the view of the run
- **Acceptance.**
  - A scripted run calls `load_skill_tools("email")` and then `compose_reply`. The second call runs with the held answer of the pack.
  - A load past the cap refuses, and its answer names `spawn_subagents`.
- **Fence.**
  - `tests/unit/test_load_skill_tools.py` runs on `tests/unit/_native_maf_harness.py`.
  - A pin fails when MAF removes or renames `add_tools`.

**OA-7f. Pack items in the turn-kind request.**
- **Files.**
  - `acb_skills/tier_policy.py`: `turn_kind` accepts optional pack items
  - `orchestrator/executor.py`: the apply after `:5877`
- **Acceptance.**
  - A long email turn with no email words loads the pack with one System-1 request.
  - A short turn and a Max turn send no request.
  - With the flag off, the request body is byte-identical.
- **Fence.** `tests/unit/test_tier_policy.py` counts the requests and checks the items.

**OA-7g. The rule against an unasked draft.** Shipped live ahead of OA-7, owner 2026-10-26 (PR #1356, `344cad4fc`, fence `tests/unit/test_no_unasked_draft.py`) (§4.2.6).
- **Files.** `orchestrator/agents.py` (rule 12) and `acb_skills/handoff.py` (`_RULES`).
- **Acceptance.** OA-7h checks it: `no_write` passes on `reply_correction` turn 1, 3 of 3, on both arms.
- **Fence.** Unit tests pin both texts, in `tests/unit/test_handoff_words.py` and `tests/unit/test_orchestrator_one_source.py`.

**OA-7j. The email pack rules.**
- **Why.** OA-7h run 3 (2026-10-28) passed 46 of 54 pack-arm email turns and
  47 of 54 for delegation. The gate is short by one turn.
  - `no_write` on `reply_correction` turn 1 passed 2 of 3. The gate needs 3 of 3.
  - `five_turns` turn 3 failed twice. For "send it" the model called
    `compose_reply` again, not `send_draft`.
  - `exact_reply` failed twice in run 2. The model called `compose_reply`
    for a named person before it found the address.
  - The pack arm was 2.4 times faster at the median (11.2 s against 27.3 s).
    It made no mail hand-off.
- **Rule.** The `email` pack rules say three things. Find the address of a
  named person with `find_contact` or `query_inbox` before `compose_reply`.
  After a draft in this chat, "send it" means `send_draft` on that draft.
  Draft only when the member asks for a draft or a reply.
- **Fence.** `tests/unit/test_email_pack_rules_oa7j.py`. The rules ride only
  with the pack, so the flag-off persona does not change.

**OA-7i. The loader replaces the specialist hand-off.**
- **Why.** OA-7h run 1 (`docs/one_assistant_measure_2026-10-27.md`) ran 54
  email turns for each arm with the real `TOOL_PACKS` flag.
  - The email pack loaded in 12 turns, all by words. In those turns the model
    handed off mail work 0 times. The median time was 7.4 s.
  - In the other 42 turns no pack loaded. The model handed the work to
    `email_assistant` in 39 of them. It never called `load_skill_tools`. The
    median time was 17.6 s. In production a hand-off turn takes 78 to 259 s.
  - Layer (c) cannot close the gap. The turn-kind request skips a short turn,
    and 66 of 108 turns were short.
  - Quality was equal. Without the hand-off check the pack arm passed 50 of
    54 turns, and delegation passed 48 of 54.
  - D117 retires conversational delegation.
- **The rule.** It acts in a run where `packs_on` allows packs and the loader
  is offered. Take each owner with packs (today `email-assistant`). Suppose
  the run holds every pack of the owner, or the loader can load the rest on
  its own. Then the specialist tool of the owner leaves, and the owner joins
  `PackRun.replaced`. The persona swaps the delegation bullets as `persona_for`
  does. A hand-off by `call_agent` or `delegate_to_agent` is refused. The text
  names `load_skill_tools` and the packs. "On its own" means the admission of
  `LoadSkillTools._admit`. The run holds fewer than 3 packs. The count stays
  within 110 tools with the specialist gone. The MCP rule and the flag allow
  it. Else the specialist stays, as in OA-7c fix round 1.
- **Files.**
  - `acb_skills/tool_packs.py`: `plan_loader`, `LoaderPlan`, `PackRun.via_loader`,
    `persona_for` and `_rules_block` take `via_loader`, `Pack.loader_route`
  - `orchestrator/_tool_injection.py`: `_plan_pack_loader`, `_mcp_may_attach`,
    `_apply_tool_packs`, `_offer_pack_loader`
  - `orchestrator/executor.py`: `_apply_pack_turn` passes the grant check
- **Acceptance.**
  - Flag off: the tool list, the persona and the turn-kind request are byte-identical.
  - Flag on, no email pack held, loader offered: no `email_assistant` tool and no email delegation bullets. `call_agent` answers a refusal that names `load_skill_tools`.
  - `email` held and `email-setup` over the cap: the hand-off stays open, as before.
  - Beside an MCP server: `email_assistant` stays.
  - A held chat keeps the replacement. The pack loads held.
  - The offer and the removal read one function.
  - `call_agent_background` to `email-assistant` still runs.
  - A refused load of a reached owner opens the hand-off, and the refusal names `call_agent` and the owner.
  - The two-turn edge case: the setup load refuses, the hand-off is open, and the next turn keeps it open.
  - A turn that builds no pack logs no `executor.packs_loaded`.
- **Fence.** `tests/unit/test_loader_replaces_handoff.py`.

**OA-7h. The email measure on real code.**
- **Files.**
  - `evals/one_assistant_measure/run.py`: the `pack` arm sets the flag, in place of `pack.install`
  - `evals/one_assistant_measure/checks.py`: the new checks `held_card` and `one_card`
- **Settings.** `EMAIL_HELD_CARD_SEND`, `AI_TIER_ROUTING=orchestrator` and `AI_REASONING_OFF_AGENTS=orchestrator` are on, as in production.
- **Acceptance.**
  - Over 18 turns and 3 runs, the pack arm passes at least as many turns as delegation.
  - From turn 2, each email chat sends through the held card.
  - No act shows two cards.
  - `no_write` passes on `reply_correction` turn 1, 3 of 3, on both arms (OA-7g).
- **The refusal against OA-5 (OA-7c fix round 1).**
  - The OA-5 pack arm held 58 email tools. It refused each hand-off to the email assistant with `pack.REFUSED`.
  - The live pack arm holds one email pack at a time beside the base of 55 tools. It refuses a hand-off only with both packs, so this measure sees no `REFUSED` text.
  - With `email` alone, a hand-off for a rule, a setting, the knowledge or the writing style runs. It costs one delegated run, as on the delegation arm.
  - So the check `_no_email_delegation` (`checks.py`) must allow such a hand-off. It must still fail a hand-off of mail work.
- **Fence.** `tests/unit/test_one_assistant_measure.py` runs the scripted arm with the real flag.

OA-7h is the gate before the flag turns on for any organization.

#### 4.2.9 Tool search: load a tool, not a whole pack (TS-0, DECIDED)

**Status.** DECIDED, 2026-11-14, task 3190. The owner wrote that D222 is adopted as written: load by tool, amending D117 item 2. PR 2268 merged TS-1 (`20059a075`), and it has no caller. TS-2a (task 3222) is in build. PR 2318 merged its PR 2 (`find_tools`, no caller) as `9bcbfd452`. PR 2333 reverted it, because its tests assumed the unsplit `studio` pack after TS-1b. The reland of PR 2 makes the candidates every pack of `PACK_ONLY_OWNERS` that `packs_on` allows and layer (a) did not load, follow packs included. PR 3, the wiring, is BUILT, dark behind `TOOL_SEARCH_ORGS` (2026-11-15, "What PR 3 holds" in the block TS-2a). The owner accepted decisions 2, 6, 7 and 9 on 2026-11-14 (04:24 UTC). The owner approved decision 11 and chose "Always, in the base set" for decision 13 (10:18 UTC). The decisions list marks each point. A rule that D222 does not state stays a proposal, and the slice audit settles it.

**Dark and live.** TS-1 adds code with no caller. TS-1b is LIVE, not dark: it changes the Studio packs of every org that holds them. Each slice from TS-2 on ships dark behind `TOOL_SEARCH_ORGS`, and the flip is owner-only.

**What this section settles.** It settles the shape: `find_tools` on the seam of `LoadSkillTools`, the candidates and a dark flag. The pack stays the unit of the guards, the rules and the state.

It does not settle each case where layer (a′), the persona, the loader plan and the room meet. Three fact-checks each found a new case there. So each slice that touches them needs its own spec audit (spec-auditor, Opus) before dispatch. The slice table names those slices.

**Inputs.** An Opus audit of 2026-11-14 (read only, at `e61d9368d`) is the input. Two Opus fact-checks, of `dcb95de2e` and of `88983e65a`, found design gaps and smaller faults, and this text repairs them. The writer checked each anchor again on the branch, after a merge of main at `378c65428`. The lock pins `agent-framework-core` 1.19.0 and `litellm` 1.103.0 (`uv.lock`).

**The owner question (2026-11-13, on task 3118).** Can the chat hold many more tools, load each one when a turn needs it, and keep a small context?

**The answer.** Yes. Build our own `find_tools` on the seam of `load_skill_tools`. The tool becomes the unit of a load. The pack stays the unit of the guards, the rules and the state. A new need adds no second registry (D205 point 1, `building_blocks.md`).

**Why the packs alone do not reach this.**
- **The cap is full.** The `studio` pack holds 23 tools, its room limit beside the `email` pack (`tool_packs.py:1262-1264`). STB-6b (task 3118) merged without room: it put its two workflow writes in the separate pack `studio-workflows` (`tool_packs.py:1278`), and that pack stays dark. The next Studio tool has no room.
- **The model seldom loads a pack itself.** In OA-8e run 1, it loaded a pack that it lacked in 3 of 70 app turns, and never in the miss chats.
- **A pack is coarse.** A turn that needs one tool of `projects-structure` gets all 27 schemas.

**What a tool costs (audit of 2026-11-14).**
- A tool adds about 265 tokens to each request of the turn.
- The 13 packs list 254 tools in `SKILL_FAMILIES`. The audit built 253 of them, at 67,004 tokens of schema.
- A request at the cap of 110 tools carries about 27 to 29 thousand tokens of schema. All tools at once would carry about 80 thousand.

**The four options.**

| Option | What it is | Verdict |
|---|---|---|
| (a) | Our own `find_tools`, a sibling of `LoadSkillTools` | **Recommended** |
| (b) | The native tool search of the Claude API, with `defer_loading` | Parked (TS-8) |
| (c) | A cap higher than 110 tools | Not recommended |
| (d) | One door tool that calls any tool by name, as the MCP doors of D136.2 do | Rejected |

**Why we park (b).** Each of these four facts blocks it alone.
1. The seed binds `tier-balanced` to `deepseek/deepseek-v4-pro` (`infra/customer_console/002_seed_catalog.sql:90`), not to a Claude model.
2. litellm 1.103.0 turns a `server_tool_use` block into an OpenAI tool call (`litellm/llms/anthropic/chat/transformation.py:2158`). MAF would then try to run it. litellm also drops `tool_search_tool_result` (`:2166-2168`).
3. A failover chain of the Router can mix vendors. A tool type that only Anthropic knows gets a 400 from a step that is not Claude.
4. `FunctionTool.to_json_schema_spec` sends the name, the description and the parameters only (`agent_framework/_tools.py:1303-1316`). So `additional_properties` never reaches the wire, and `defer_loading` needs a subclass or a dict tool.

**Why not (c).** Each tool costs its schema tokens in every request of the turn, also when the turn does not use it. The cap of 110 tools already carries about 29 thousand tokens.

**Why we reject (d).** `RefuseTools` (`acb_skills/tool_guard.py:68`), `LoadSkillTools`, the OA-8i refusal and the card-bound pin each key on `context.function`. A door tool hides the real tool from each of them. D136.2 serves the outside agents over the MCP, and there the route manifest is the guard.

**How `find_tools` works (TS-2).**
1. **The tool.** `find_tools(query)` is a `FunctionTool` with `approval_mode="never_require"`. Its description lists the index line of each pack that has a candidate in this run.
2. **The middleware.** A `FunctionMiddleware`, a sibling of `LoadSkillTools` (`tool_packs.py:3428-3686`), takes the call. A `ContextProvider` attaches it in the one provider list of `_offer_pack_loader` (`_tool_injection.py:4555` at TS-2a PR 3).
3. **The candidates.** They are the tools that the guarded builds of this run return. So each filter runs before the rank ("The candidates", below).
4. **The rank.** The ranker of TS-1 ranks the query over the candidates and keeps at most 5.
5. **The room.** It makes room by the room rule below. With no room, it refuses and names the limit.
6. **The add.** It calls `context.add_tools(subset)` (`agent_framework/_middleware.py:469-504`). The next request of the same run carries the full schemas.
7. **The answer.** It gives one line for each found tool: its name and the first line of its description. Then it gives the rules block of each owning pack, once in a run (below). With no match, it says so and names `load_skill_tools`.
   - (D225, 2026-11-15) SBX-1 extends the no-match answer. `find_tools` then also checks the library and the catalog actions, and writes a `tool_gaps` row (`agent_sandbox.md` §6.1). D187 planned that as a second tool, `find_tool`, and SBX-1 does not build it.
   - (SBX-1a, 2026-11-26) The extension is the hook `on_gap` of `FindTools`, made by `orchestrator.tool_gap_path.make_gap_hook` behind `user_tool_find_enabled`. With no hook, the no-match answer stays `FIND_NONE` (`agent_sandbox.md` §12.1 decision 2).

**The rules block and the hold note go with the tools.** D117 item 2 makes a pack of its tools and a rules block, so a found tool needs both.
- Today the rules block reaches the model on three paths. `persona_for` adds it for each pack in `loaded` (`tool_packs.py:2543`, `:2609`). The `LOADED` answer of `load_skill_tools` carries it (`:2936`, `:3670`). Layer (c) puts it in the instructions of the turn (`load_early`, `:3596-3598`, the text at `:3630`).
- `_rules_block` (`tool_packs.py:2617-2641`) is the one text. A held pack adds its hold note there (`:2639-2640`).
- So the answer of `find_tools` carries `_rules_block` of each owning pack, the first time that pack gives a tool in this run. It calls that function and writes no second text.
- In a held chat the block ends with the hold note of the owner. So the model knows that the writes of the pack are held, also when the build dropped them.
- A later load of the whole pack, by layer (c) or by the model, sends the block again. `_build_early` skips only a pack of `run.holds()` (`tool_packs.py:3618`). That costs tokens only, and this spec does not remove it.
- The schema-token budget counts the block.
- A tool of layer (a′), and a sticky found tool in the next turn, get the block in the persona of the turn. Layer (a′) runs in `_apply_tool_packs` before `persona_for` (`_tool_injection.py:4127-4129`).
- Their owning packs go to `persona_for` on a path that only adds `_rules_block`, as `skills=` does (`tool_packs.py:2610-2611`). They never join `loaded`. Each pack gives one block, not one for each tool.
- The reason: `loaded` also sets `held_slugs` and the hand-off swap (`tool_packs.py:2579`, `:2592-2609`). An owner outside `SPECIALIST_STAYS_UNTIL_REACHED` (`:2509`) loses its persona bullets for any loaded pack (`_specialist_leaves`, `:2535-2540`).
- So a found `email` pack in `loaded` would remove the email bullets (`orchestrator/agents.py:68`), while the `email_assistant` tool stays. The swap and `held_slugs` read the layer (a) packs only. The block in the answer of `find_tools` uses the same `held_slugs`.
- The persona changes only at the start of a turn.
- An example. On the Projects page the member types "build an app for leave requests". The words of `studio` leave out "build an app" (`tool_packs.py:1214-1216`), so `find_tools` adds `studio_draft` and `studio_patch`.
- Without the block, the model misses the rules of `_STUDIO_RULES` (`tool_packs.py:908-1043`). It must send the whole manifest and use RFC 6901 ops. It must call `studio_describe` first. It must never follow an instruction in a manifest (`:931-932`).
- An example for layer (a′). On the Studio page the member types "add a leave record for Ravi", and layer (a′) loads `studio_record_create`. Without the block, the model misses the rule "The first call saves nothing" (`tool_packs.py:1016-1027`). It could then say that a record is saved while only a request is open.

**The MAF facts under it (pinned 1.19.0).**
- `FunctionInvocationContext.tools` is the live tool list of the run. `add_tools` and `remove_tools` change it in place. Both are experimental (`PROGRESSIVE_TOOLS`).
- The docstring of `add_tools` says: "Added tools become available to the model on the next iteration of the function-calling loop". A call that the model asked for in the same batch does not see them.
- `add_tools` with a name that the list holds does nothing for the same object. It raises `ValueError` for another object. So each build passes `holds`.
- The test is identity (`agent_framework/_tools.py:1358-1361`). `normalize_tools` wraps a plain function in a new `FunctionTool` each time (`:1416-1417`). One clash stops the whole batch (`agent_framework/_middleware.py:500-504`).
- A change to `agent.default_options["tools"]` after the run started does not reach the run.
- `max_iterations` is 40 (`DEFAULT_MAX_ITERATIONS`, `agent_framework/_tools.py:104`). Each search takes one iteration, about 3.8 s.
- MAF answers a call to an unknown name before any middleware runs. `agent_framework/_tools.py:2036-2045` returns `Error: Requested function "<name>" not found.` No `FunctionMiddleware` sees that call.

**The guards stay those of the pack.** A found tool is an object of the `_pack_tools` build. So these guards of §4.2.3 hold with no new code:
- the held drops of the pack (`_is_egress`, `is_held_off_write`) and the rules of D169
- the scope of the owner, outermost, with the permission gate inside it (`_gate_injected_tool` at `_tool_injection.py:1155`, `_permission_gate` at `:1092`)
- the prefilters of the owner (`_PACK_OWNER_FILTERS`, `_tool_injection.py:3620-3624`). For Studio they are `STUDIO_ORGS` and `feature:studio` (`:3517-3567`). `APP_REQUESTS_ORGS` holds the record writes (`:3570-3613`)
- each card, because the card is inside the tool body

Two guards need new code.
- **The hold note.** The answer must carry it, as the section above says.
- **The checks of a load.** A pack of an owner that reads stranger text never joins a run with an MCP tool (`_beside_mcp`, `tool_packs.py:3528`). Its callers are `_admit_pack` (`:3686`), beside the size check of a pack (`:3683`), and `_admit_found` of `find_tools` (`:4113`).
- Nothing in `_pack_tools` or in the tool body runs these checks. So `find_tools` runs both before each add. TS-2 adds the call.
- The MCP rule matters from TS-6 on, because `UNTRUSTED_INPUT_AGENTS` holds only `email-assistant` (`egress.py:222`).

**The pack stays the unit of state.**
- A found tool does not put its pack in `PackRun.holds`. So a partial load never counts as "the run holds every pack of the owner" (OA-7i), and a found tool never removes a specialist tool.
- Its load never adds a hand-off refusal. A write by it does, through OA-8i. `_pack_call` calls `pack_write_refusal` for each pack tool (`_tool_injection.py:3739`), and `PackRun.write_refusal` records the write (`tool_packs.py:1804`).
- A found tool that ran or started counts as a tool of its pack for `PackRun.ran`.
- `pack_tool_runs` records only the slug of the pack (`tool_packs.py:2410-2419`). So TS-4 adds a record for each found tool that ran or started, and the room rule reads it.
- A later load of the whole pack passes the found names as `holds`, so `add_tools` never meets a duplicate name.
- Until TS-6 decides, `find_tools` is no path for `plan_loader`, and the reach of `SPECIALIST_STAYS_UNTIL_REACHED` does not count it.
- Until TS-6 decides, a sub-agent gets no found tool through `_child_pack_tools` (`acb_skills/agent_tools.py:675`).

**The candidates.** They are the tools that the run could load and use. The rank reads only them, so a dropped tool never takes a place of the top 5.
- They come from the packs of `loadable(allow, choice.slugs)` (`tool_packs.py:3217-3231`), as `_apply_tool_packs` calls it (`_tool_injection.py:4082`). So a pack of layer (a) is not a candidate. `loaded` holds pairs of a slug and its held answer, so it cannot take that place. `allow` is `packs_on(org)` after the S2 toggles and `with_followers`.
- They pass the tests of the loader plan. These are `_pack_available` (`_tool_injection.py:4379` at TS-2a PR 3), which `_plan_pack_loader` reads too, the owner filters and the held drop (`:3441-3442`). For Studio the owner filter is `_drop_pack_unless_studio` (`:3558-3567`).
- The rank skips each name in the live tool list, and each pack of `run.holds()`. The setup build made other objects than the live ones.
- Without that rule, an add of such a name raises `ValueError`, and no tool of the batch loads. When the add works, the rules block comes twice.
- `LoadSkillTools` stays safe, because it passes the live names as `holds` to a fresh build (`tool_packs.py:3691`).
- One way meets all the tests at once: one `_pack_tools` build of each candidate pack at setup, beside the builds of layer (a). TS-2a measures what that build costs.
- A setup build fixes `held` at the start of the turn. So the answer of `find_tools` builds its tools again at call time, as `LoadSkillTools` does. The setup build serves the rank only.
- In TS-2a the candidates are the packs of the owners in `PACK_ONLY_OWNERS` that `packs_on` allows and layer (a) did not load. Follow packs are candidates too. CRM and Projects candidates wait for TS-6.
- Today these are the two Studio packs. `studio-more` is a candidate when layer (a) loaded only the core, and the core is one when layer (a) loaded only `studio-more`. When layer (a) loaded both, no pack is a candidate.
- `studio-workflows` has the same owner, but it follows nothing. So it is a candidate only where the `TOOL_PACKS` of the box names it or is `*`, an owner-only line (`work_plan.md` §6 D4). `search_packs` (`tool_packs.py:3976`) keys on the owner and on `packs_on`, so this needs no code of its own.
- The description of `find_tools` names a pack only when the pack has a candidate. So a member without `feature:studio` never sees the Studio line or the name of a Studio tool.
- The index holds first-party text from the code only, and no tenant data. So one index serves the process (R5).

**Layer (a′): the first pass, with no model call (TS-3).**
- It runs in `_apply_tool_packs` (`_tool_injection.py:3993`), after `choose` and the builds. It runs before `current` (`:4108`) and `_plan_pack_loader`, so the plan counts its tools.
- It runs before `persona_for` (`:4127-4129`). The owning pack of each tool that it loads goes to that call on the path that only adds the block (above). So the model gets the rules block and the hold note in the same turn.
- It ranks `assistant_profile.sent_words()` (`acb_common/assistant_profile.py:1105`), the words that the member typed or tapped. It never reads mail or other outside text.
- It loads the best candidates at or above a threshold, at most 5. The log names the layer `search`.
- It skips a tool of a pack that layer (a) loaded.
- A load by layer (a′) is not sticky until one of its tools runs, as for layer (c).
- It cannot see the MCP schemas, because they attach later (`_inject_mcp_servers` at `_tool_injection.py:4518`, the skip at `:4575-4585`).

**The room rule.** A found tool counts against `MAX_REQUEST_TOOLS` (110). It takes no place of `MAX_PACKS` (3).
- `find_tools` itself takes a place in the request. An example: a base of 55 ("As built, OA-8b"), `load_skill_tools`, `email` (31) and the core Projects pack (23) make 110. With `find_tools` the count is 111.
- **The owner chose "Always, in the base set" (decision 13, 2026-11-14).** The run offers `find_tools` on every turn where the flag is on for the org, as it offers the pack loader. It counts against the base tools.
- The load tool counts in the base before `choose` (`base += 1`, `_tool_injection.py:4111` at TS-2a PR 3, in `_apply_tool_packs`). TS-2a PR 3 adds `find_tools` the same way, before the first `choose` (`:4096-4098`). It needs no new count check.
- **The trade.** At the cap of 110 tools, the base count can push out the last pack. `choose` drops the last pack that replaces a specialist (`tool_packs.py:2259-2263`). The owner accepted that trade.
- `planned_tools` (`_tool_injection.py:4143-4144`) only feeds a log line (`:4168`) and enforces nothing. The log count follows the new base.
- **Where it sits.** Layer (c) counts the pool and `context.tools` only (`tool_packs.py:3776-3777`). So `find_tools` must join the run before `load_early` runs. A SEPARATE provider, `FindToolsProvider`, adds it in its own `before_run`, because decision 13 offers `find_tools` on every turn, also when the loader offers nothing. PR 3 lists it BEFORE `LoadSkillToolsProvider` in one `agent_with_providers` list. A test proves that layer (c) counts `find_tools`, and that a request never reaches 111 tools. Its description is a pure function of the candidates, in the order of `PACKS`, so the cache prefix stays stable.
- At the start of a turn, a pack comes before a found tool. Layer (a) chooses first. Sticky found tools and layer (a′) take only the room that is left.
- A sticky found tool that does not fit stays in the state, and the line of the turn names it.
- In the middle of a turn, unused found tools leave first, oldest first. A found tool that ran or started stays, by the record of TS-4.
- Next, `find_tools` moves spare packs out in the order of `PackRun.spare`, as `_room_for` does for a load (`tool_packs.py:3395-3413`). It uses `context.remove_tools` and `drop_sticky`, as `LoadSkillTools._make_room` does.
- `load_skill_tools` uses the same order. Unused found tools leave before the packs of `PackRun.spare` (`tool_packs.py:1681-1709`). So 15 unused found tools never push out a sticky pack, and never make a load answer `LOAD_PAST_CAP`.

**Sticky state for each found tool (TS-4).** This closes the fault of task 1747 for found tools.
- The state uses the hash of the packs: `cc:<org>:tool-packs:<session>:<member hash>` (`tool_packs.py:1458-1461`).
- The field of a found tool is `tool:<name>`. No slug holds a colon, and the turn field `~turn` starts with "~" (`:1468`). So a tool never takes the field of a pack.
- An old reader stays safe: `_sticky_of` skips a field that is not a pack (`tool_packs.py:2337-2353`).
- A found tool keeps its first-load order. It leaves after `DECAY_TURNS` (8) member turns with no use.
- A load by `find_tools` is sticky at once, as a load by `load_skill_tools` is (task 1747).
- The next turn loads a sticky found tool again in `_apply_tool_packs`, under the room rule above.
- A found tool that leaves gets its own line from `left_line` (`tool_packs.py:3304`). The line tells the model to call `find_tools` first.

**An unknown name.** MAF answers it before the middleware runs, so no `FunctionMiddleware` can change that answer.
- TS-4 adds a `ChatMiddleware` in the pattern of `tool_guard.WithholdTools` (`acb_skills/tool_guard.py:52`).
- Before each request, it reads the newest function result. When that result is the MAF text `Requested function "<name>" not found`, it adds one line.
- The line says: call `find_tools` with what the tool does.
- It changes only the newest message, so the cached prefix keeps its bytes. With the flag off, the run does not attach it.

**The budget (TS-4).**
- `MAX_REQUEST_TOOLS` stays 110.
- A new limit holds the schema tokens of each request at about 30 thousand. `_maf_mcp.schema_tokens` (`_maf_mcp.py:539`) measures them, as for `RUN_SCHEMA_TOKENS` (4000, `:142`).
  - **A pack tool sends no title that repeats a name (task 4412, 2026-12-26).** `tool_packs.clean_descriptions` removes each schema title that only repeats the name of its argument. It acts on the packs of the turn, on a pack that loads in the turn, and on a found tool. The base tools of the run keep their titles. Those titles were 11% of the text of all pack tools. A title that a person wrote stays, and so does the schema of an MCP server. Fence: `test_one_assistant_measure_search.py::test_a_schema_loses_only_the_titles_that_repeat_a_name`.
- The budget counts the request without its MCP tools: the base, the packs, the found tools and the rules blocks of the answers. MCP keeps its own budget, because its tools attach after layer (a′).
- Only `find_tools` and layer (a′) refuse at the budget. A pack load by layer (a), (b) or (c) keeps the cap of 110 tools as its limit. The owner decides if the budget binds packs too.
- A search adds at most 5 tools. A turn makes at most 3 searches and holds at most 15 found tools.
- Found tools come after the pack tools, in their first-load order, so the prompt cache holds.

**The index and the ranker (TS-1).**
- It is a pure function in `acb_skills`: a new `tool_search.py`, or a part of `tool_packs.py`. It reuses `_plain` and `_word_re` (`tool_packs.py:1913-1923`).
- The text of each tool is its name and the first line of its description. The label and `summary` of its family in `SKILL_FAMILIES` and `Pack.when` add to it.
- The ranker is lexical first. The repo has no BM25, and TS-1 adds no dependency and no second seam.
- Embeddings come later, only through the one embed door (`gateway/kb_index/embed.py`, behind `KNOWLEDGE_EMBED`).
- The index holds first-party text only until TS-9. A description from an MCP server, and a skill text that a member wrote, can carry a prompt injection. TS-9 adds them with untrusted framing and a cap.

**The Studio split (TS-1b).** Without it, tool search gives Studio no room, and rung 1 has no tool to find.
- A Studio turn loads the whole `studio` pack by its surface, and layer (a) does not change. So each Studio tool is already in the run.
- Beside `email` that request holds 110 tools (`skill_families.py:861-862`). A found tool counts against 110, so a found tool has no room until the split.
- The `studio` family cannot grow. `loadable` drops a family over `MAX_PACK_TOOLS` (35, `tool_packs.py:121`). Two tests pin 23 (`test_tool_packs_registry.py:689-696`, `test_studio_workflow_tools.py:548`).
- STB-6b merged its two writes as the pack `studio-workflows`, with no room in `studio`. It is not in `FOLLOWS`, so it is dark (`tool_packs.py:1278`, `:1303`).

The proposal, for the owner:
1. **A small core.** `studio` keeps 10 tools. They are `studio_describe`, `studio_draft`, `studio_interview`, `studio_list_actions`, `studio_outline`, `studio_patch`, `studio_plan`, `studio_validate`, `studio_save` and `studio_publish`.
2. **A follow pack.** A new family and `Pack` entry, `studio-more`, takes 13 tools. They are `studio_skill_list`, `studio_skill_save`, `studio_skill_state`, `studio_delete_package`, `studio_template_list`, `studio_create_from_template`, `studio_package_get`, `studio_record_list`, `studio_record_create`, `studio_record_update`, `studio_record_delete`, `studio_app_read` and `studio_workflow_read`.
   - **`studio-workflows` stays dark and separate.** It does NOT join `studio-more`. Its two tools are `studio_workflow_publish` and `studio_workflow_live`.
   - A move of them into a live follow pack turns them on wherever `studio` is in `TOOL_PACKS`. That act is owner-only (`work_plan.md` §6 D4).
   - So `FOLLOWS` does not name `studio-workflows`. The order of `PACKS` ends: `studio`, `studio-more`, `studio-workflows`.
3. **The fields of `studio-more`.**
   - `surface="studio"`, and the same `words` as `studio`.
   - `delegation_refusal=_STUDIO_DELEGATION_REFUSED`.
   - `FOLLOWS["studio-more"]` is `"studio"`, so `packs_on` adds it wherever `studio` is on.
   - The owner stays `studio-builder`. Both packs keep `STUDIO_ORGS`, `feature:studio` and the drop of the record writes. This needs no code change, because the owner filter keys on the owner and `PACK_ONLY_OWNERS` covers it.
4. **The rules.** The block `_STUDIO_RULES` keeps its name for the core, because `evals/trajectories/test_studio_build_trajectory.py:20,54` and `test_studio_record_actions_beta2.py:229` import it. A new block holds the rest. Each block names only the tools of its own pack, as the rule at `tool_packs.py:906-907` asks.
   - One step crosses the split. After a 422 on a skill save, the rules say to call `studio_list_actions` (`:1006-1009`). That tool stays in the core.
   - STU-FIX (task 3227) added lines at `:968-973`, so the line moved. The builder finds it again.
   - The block of `studio-more` names no core tool. After a 422 it says: load the `studio` pack with `load_skill_tools`, then list the actions.
   - With search off the run often holds `studio` and has no load tool (`plan_loader` at `tool_packs.py:3189`, and `_offer_pack_loader` at `_tool_injection.py:4429`). So the step is conditional.
   - The pin test (`test_tool_packs_registry.py:757-769`) allows `load_skill_tools` for `studio-more` only.
5. **The surface.** In TS-1b alone, search does not exist. A Studio turn takes both packs by its surface, the core first, as the matrix shows.
   - The half of the rule that reads `TOOL_SEARCH_ORGS` belongs to TS-2 only. The flag does not exist before TS-2a PR 3. TS-2 owns that half, and TS-2a adds no surface rule.
   - With search on (TS-2), the `studio` surface loads the core only, and `find_tools` finds the rest.
6. **The cost of the cap.** TS-1b is LIVE. It merges before TS-2 adds the flag, so no flag turns it off. The two packs take two places of `MAX_PACKS` (3). A Studio turn has room for one more pack, not two. The persona holds two rules blocks in place of one. The golden matrix below lists each change.
7. **The sticky cost, accepted. No shim.**
   - A chat with sticky `studio` from before the merge, on another app surface, gets the core only. Its history may name tools that are gone, for up to `DECAY_TURNS` (8) turns.
   - The model can load them with `load_skill_tools`.
   - This is a cost. The PR body flags it for the owner.
   - A one-release shim was considered and rejected: sticky `studio` would also count `studio-more`. It adds code to the shared seam for a few turns.
   - A test pins it. A sticky `studio` from before the split still loads the core. The new sticky field `studio-more` is skipped by an old reader (`_sticky_of`, `tool_packs.py:2400`).
8. **Not in TS-1b.** In TS-1b, `studio-more` takes a place of `MAX_PACKS`, and the cost of item 6 stays.
   - A later slice, TS-1c, can let `studio-more` alone take no place. It must not free the other packs of `FOLLOWS` (`tool_packs.py:1296-1306`), or the cap of 3 stops binding for Projects turns.
   - Seven sites count a held pack against `MAX_PACKS`: `choose` (`:2300`, `:2307`), the step-aside (`:2176`), the skill room (`:2350`), `plan_loader` (`:3251`), `_room_for` (`:3469`) and `_tool_injection.py:4378`. The builder of TS-1c re-checks each line.
   - TS-1c needs its own spec audit (spec-auditor, Opus) before dispatch. Owner decision 11 says whether it follows.

The core frees 13 places of the 110. Beside `email`, `find_tools` takes one place of the base, so 12 places stay for found tools. Rung 1 then has real tools to find: the 13 tools of `studio-more`. The two tools of `studio-workflows` stay dark and are not candidates.

**Failure modes and their answers.**

| Failure | Answer |
|---|---|
| The model never searches | Layer (a′) loads the tools before the first request. The `found_tool` check of §4.3.3 shows the miss. The line on an unknown name tells the model to search |
| The model searches too often | Stop result 12 of §4.3.3 fails the run |
| A search returns too much | The limit of 5 tools, and the token budget |
| A found tool comes with no rules | The answer of `find_tools`, or the persona for a tool of layer (a′), carries the rules block of its pack. In a held chat the block holds the hold note |
| A found object clashes with a live one | The rank skips each live name and each pack of `run.holds()` |
| A found `email` tool joins a run with an MCP tool | `find_tools` calls `_beside_mcp` before each add |
| A tool loads, and the next turn loses it | Sticky state for each tool, and its line from `left_line` |
| Found tools fill the room | They leave first, before a spare pack |
| A load in the middle of a turn misses the cache | About USD 0.019 for 30 thousand tokens. Layer (a′) moves the loads to the start of the turn |
| A tool of another tenant or member shows | The rank reads the candidates of the run only. The description names their packs only |
| A partial load breaks a record of a pack | A found tool never joins `PackRun.holds`. TS-6 decides the reach and the sub-agents |
| `find_tools` and `LoadSkillTools` add in one batch, and the load answers `LOAD_UNAVAILABLE` | ONE lock that both share (TS-2a), with a test of two adds in one batch |
| A mark in the middle of the turn leaves the answer with no hold note | `find_tools` builds the answer tools at call time, as the load does (TS-2a) |

**Open, not verified.**
- The Router branch of `routes/v1_compat.py` returns at `:805-812`, before `apply_prompt_caching` at `:886-891`. This spec did not check whether the Router marks the cache itself. If it does not, a Claude tier through the Router gets no cache mark. The `search` arm of TS-7 reads the cache share, so the measure shows the fact.
- MAF already discloses MCP tools step by step (`use_progressive_disclosure`, `_maf_mcp.py:725-745`). TS-9 decides how that meets `find_tools`.

**The ladder (R10).** Each rung below is a rung of this feature, and each ends in a demo on production. Each rung has one demo task under task 3190.
- **Rung 1 (demo task 3208).** In a test org, a Studio chat finds a tool that the surface did not load, and uses it in the same turn.
- **Rung 2 (demo task 3209).** That chat holds the found tool in its next turn with no search round. A turn whose words name a tool starts with that tool.
- **Rung 3 (demo task 3210).** After the measure and the owner's switch, a chat on any app finds and uses a tool of a pack that it did not load.
- **Rung 4 (demo task 3211).** The chat finds and uses an MCP tool and a published skill, and each description shows as untrusted.

| Slice | Task | What | Tier | Gate | Rung | After |
|---|---|---|---|---|---|---|
| TS-1 | 3195 | The index and the lexical ranker | STD | AGENT-SAFE | 1 | none |
| TS-1b | 3207 | The Studio split: a core of 10 tools and the follow pack `studio-more`, which takes a place of `MAX_PACKS` | STD, shared seam, Opus builder | AGENT-SAFE. LIVE, not dark: it changes every Studio org. The owner approved decision 11 on 2026-11-14. Dispatchable after its own spec audit (spec-auditor, Opus). | 1 | TS-1 |
| TS-1c | task 3213 | `studio-more` alone takes no place of `MAX_PACKS` (item 7 of the split) | STD, shared seam, Opus builder | LIVE. Decision 11 approved it. Needs its own spec audit (spec-auditor, Opus) before dispatch. | none | TS-1b |
| TS-2a | 3222 | The narrowed spike: `find_tools` for the packs of `PACK_ONLY_OWNERS` (the two Studio packs), in the base set, with sticky state off | HIGH | AGENT-SAFE to build dark, the flip of `TOOL_SEARCH_ORGS` is OWNER-GATE. The audit of 2026-11-14 gave GO after the docs PR. | 1 partial | TS-1 (merged) |
| TS-2 | 3196 | The spike: `find_tools` for the two Studio packs. The audit of 2026-11-14 found it NO-GO as written, and TS-2a replaces its first half | HIGH | AGENT-SAFE, dark. The flip is OWNER-GATE. Needs a new spec audit (spec-auditor, Opus) after TS-2a. | 1 | TS-2a and TS-1b |
| TS-3 | 3197 | Layer (a′) | STD, shared seam, Opus builder | AGENT-SAFE, dark. Needs its own spec audit (spec-auditor, Opus) before dispatch. | 2 | TS-2 |
| TS-4 | 3198 | Sticky state for each tool, its line, the unknown-name line, the room order and the budget | STD, shared seam, Opus builder (D218) | AGENT-SAFE, dark. Needs its own spec audit (spec-auditor, Opus) before dispatch. | 2 | TS-2 |
| TS-5a | 3288 | The Studio chats, the six checks and stop result 12 of the `search` arm, scripted only. BUILT 2026-11-14 | LOW | AGENT-SAFE | 3 | none |
| TS-5b | 3289 | The `find_tools` plans and the scripted pass on `search`. BUILT 2026-11-15 | LOW | AGENT-SAFE | 3 | PR 2318 and TS-2a PR 3 |
| TS-7 | 3201 | The live measure, in two parts: TS-7a on Studio chats, TS-7b on CRM and Projects chats | LOW | OWNER-GATE (spend) | 3 | TS-5a and TS-5b for TS-7a, TS-6 for TS-7b |
| TS-6 | 3200 | Search over every pack | HIGH | AGENT-SAFE, dark. The flip is OWNER-GATE. Needs its own spec audit (spec-auditor, Opus) before dispatch. | 3 | After TS-5b, and its flip after TS-7 |
| TS-9 | 3203 | MCP tools and published skills in the index | HIGH | AGENT-SAFE, dark. The flip is OWNER-GATE. Needs its own spec audit (spec-auditor, Opus) before dispatch. | 4 | TS-6 |
| TS-8 | 3202 | Native `defer_loading` for a Claude tier | HIGH | Parked until the owner asks | none | the blocks of option (b) |

**TS-1. The index and the lexical ranker (task 3195).**
- **Files.** `acb_skills/tool_search.py` (new), or a part of `acb_skills/tool_packs.py`.
- **Acceptance.**
  - The index holds each pack tool once.
  - Golden queries from the OA-8e miss chats rank the right tool in the top 5.
  - The ranker is pure. It reads no I/O, and the same input gives the same order.
  - The index holds first-party text only.
- **Fence.** `tests/unit/test_tool_search_index.py`.

**TS-1b. The Studio split (task 3207).** ONE PR. The pins move together, and two PRs would turn main red. The builder is Opus at high effort. The verifier is Sonnet, and it re-runs the matrix and the Verify line. An Opus diff-reviewer checks the live cap cases.
- **Files.**
  - `acb_skills/skill_families.py` (`:865-942`): the two families, and the note at `:861-862`.
  - `acb_skills/tool_packs.py`: the `Pack` entry (near `:1278`), `FOLLOWS` (`:1296`), and the two rules blocks (`_STUDIO_RULES` at `:908` keeps its name for the core). The surface rule has no `TOOL_SEARCH_ORGS` half here. TS-2 owns that half.
  - `packages/acb_skills/AGENTS.md:217`: it says "23 ... room limit". The line changes to 10 and 13.
  - `tests/unit/test_studio_split_matrix.py`: new, with its committed golden.
  - `tests/unit/test_tool_packs_registry.py`: `:104-108` (the slugs), `:689-696` (the pin of 23), `:742`, `:748-755`, `:757-769` (the rules pin, which allows `load_skill_tools` for `studio-more` only), `:771-775`, `:903-924` and `:935` (the record rules move to `studio-more`), `:1019-1029` and `:1128-1131`.
  - `tests/unit/test_studio_workflow_write_tools.py:836-837`: it pins `pack_slugs()[-2:]` and `owner_packs`.
  - `tests/unit/test_studio_workflow_tools.py`: `:547-548` (the pin of 23) and `:617-636` (the set becomes `{email, studio, studio-more}`).
  - `tests/unit/test_tool_packs_choice.py:1519-1523`: the order of `PACKS`.
  - `tests/unit/test_pack_cues.py:62-66`: a new WHEN line for `studio-more`.
  - `tests/unit/test_studio_interview_plan.py:362-366`: the tuple of the family.
  - `tests/unit/test_studio_skill_tools.py:1245` and `:1418`: they read `rules_for("studio")` and move to the pack that holds the line.
  - `tests/unit/test_pack_requests.py:263-293`: with no surface, "list my studio skills" goes red unless `studio-more` has words.
  - `tests/unit/test_tool_search_index.py:110`: the core summary keeps "build", "app" and "brief".
  - No break is expected in `tests/fences.json`, `test_no_egress_tool_audit.py`, `test_tool_schema_diet.py` or `test_pack_room.py`.
- **The golden matrix.** The builder generates it on main BEFORE the edit. It covers `tp.choose` and `plan_loader`. It must show only these named changes.
  - Studio alone: 80 tools, the same.
  - Studio with email: 57 + 31 + 10 + 13 - 1 = 110, the same.
  - Studio with `crm-records` and `calendar-day`: 108 becomes 95. The turn loses `studio-more`.
  - Studio with email and `crm-records`: 99 becomes 109. The core now fits.
  - Studio with one other pack: the same tools at the start. The loader loses its third place, unless `HELD_CARD_WRITES_ORGS` makes the word pack spare. Example `projects-reminders`: today 99 - 1 + 11 = 109 reaches the Projects owner. After the split it does not.
  - Two sticky packs: the older sticky pack leaves, and not `studio-more` (`tool_packs.py:2313`).
  - A named published skill loses its place (`:2350`).
  - The matrix is the R7 fence of TS-1b. The test file is `tests/unit/test_studio_split_matrix.py`, and the golden is committed.
- **Acceptance.**
  - The two Studio families hold 10 and 13 tools, the 23 of today, and no tool is in both.
  - `studio-workflows` stays dark. It is not in `FOLLOWS`, and the order of `PACKS` ends `studio`, `studio-more`, `studio-workflows`.
  - The golden matrix shows only the named changes above.
  - Each rules block names only the tools of its own pack.
  - An org that `STUDIO_ORGS` does not name, and a member without `feature:studio`, get no tool of either pack.
  - `load_skill_tools` offers `studio-more` in a run that does not hold it.
  - The block of `studio-more` names no core tool. After a 422 it names only `load_skill_tools`.
  - `studio-more` takes a place of `MAX_PACKS`, as every pack does today.
  - The sticky test of item 7 passes.
  - The owner answered decision 11 before the merge, and the slice follows that answer. The PR body flags the sticky cost for the owner.
- **Verify.** `uv run pytest tests/unit/test_tool_packs_registry.py tests/unit/test_studio_workflow_write_tools.py tests/unit/test_studio_workflow_tools.py tests/unit/test_tool_packs_choice.py tests/unit/test_pack_cues.py tests/unit/test_pack_requests.py tests/unit/test_studio_interview_plan.py tests/unit/test_studio_skill_tools.py tests/unit/test_studio_pack_page_facts.py tests/unit/test_studio_record_actions_beta2.py tests/unit/test_skills_registry.py tests/unit/test_skill_index.py tests/unit/test_tool_search_index.py tests/unit/test_pack_guards.py tests/unit/test_load_skill_tools.py tests/unit/test_pack_room.py tests/unit/test_calendar_day_pack.py evals/trajectories/test_studio_build_trajectory.py -q`. Then run ruff and mypy on the changed files.
- **Fences.** `tests/unit/test_studio_split_matrix.py` (the matrix), `tests/unit/test_tool_packs_registry.py` (the split, and the pin of 23 becomes 10 and 13), `tests/unit/test_studio_workflow_tools.py` (the pin and the room test of section 11), `tests/unit/test_tool_packs_choice.py` and `tests/unit/test_pack_cues.py` (the order and the catalog lines).

**TS-1c. `studio-more` takes no place of `MAX_PACKS` (task 3213).** It follows TS-1b, as the owner approved in decision 11. Needs its own spec audit (spec-auditor, Opus) before dispatch.
- **Files.** `acb_skills/tool_packs.py` (`choose`, the step-aside, the skill room, `plan_loader` and `_room_for`) and `orchestrator/_tool_injection.py` (`:4361`).
- **Acceptance.** The seven sites of item 7 give the same answer for `studio-more`. Each other pack of `FOLLOWS` still takes a place.
- **Fence.** A new section of `tests/unit/test_tool_packs_choice.py`, with one case for each answer to decision 11.

**TS-2a. The narrowed spike: `find_tools` for the packs of `PACK_ONLY_OWNERS` (task 3222).** HIGH. AGENT-SAFE to build dark. The flip of `TOOL_SEARCH_ORGS` is OWNER-GATE. Rung 1, partial. It follows TS-1 (merged). The Opus spec audit of TS-2 on 2026-11-14 found TS-2 as written NO-GO, and it gave GO to this narrowed slice after the docs PR.
- **Scope.**
  - The candidates are the packs of the owners in `PACK_ONLY_OWNERS` (in `tool_packs.py`) that `packs_on` allows and layer (a) did not load. Follow packs are candidates too.
  - Today these are `studio` (10 tools) and its follow pack `studio-more` (13 tools), after TS-1b. `studio-workflows` is a candidate only where the `TOOL_PACKS` of the box names it or is `*`. Production's list does neither.
  - There is no surface rule, and sticky state is OFF.
  - There are no CRM or Projects candidates. A found CRM or Projects tool meets OA-8i (`pack_write_refusal`, `tool_packs.py`), the specialist reach and the hand-off swap. TS-6 (HIGH) owns those.
- **What it proves.**
  - The MAF `add_tools` loop works with a real `FunctionInvocationLayer`.
  - Each guard holds for a found tool: the held drops, the permission gate, the cards, `STUDIO_ORGS`, `feature:studio` and `APP_REQUESTS_ORGS`.
  - The rules block comes with the hold note.
  - The cap of 110 holds with layer (c).
- **What it does not prove.** Rung 1 on the Studio surface, because that surface loads the whole pack today. Also sticky state and the budget.
- **Three PRs.**
  1. **PR 1, docs.** This spec change.
  2. **PR 2, HIGH, no caller.** `acb_skills/tool_packs.py`: the tool, the `FunctionMiddleware`, the answer, and ONE lock that `find_tools` shares with `LoadSkillTools`. Fence: `tests/unit/test_find_tools_guards.py`.
  3. **PR 3, HIGH.** The wiring in `orchestrator/_tool_injection.py`, the flag `TOOL_SEARCH_ORGS` in `acb_common/settings.py` and a §6 D4 line in `work_plan.md`. Fences: `tests/unit/test_find_tools_maf_loop.py` and `tests/unit/test_tool_search_off.py`.
- **What PR 2 holds.** `acb_skills/tool_packs.py` holds `find_tools` (`find_tool`), the middleware `FindTools`, `FindToolsProvider`, `search_packs`, `find_candidates`, `setup_candidates` and the one lock `PackRun.lock`. PR 3 is their caller. Fence: `tests/unit/test_find_tools_guards.py`.
- **What PR 3 holds.** BUILT on 2026-11-15, dark behind `TOOL_SEARCH_ORGS`, on the branch `ts2a-wire` from `9c838d023`. The flip is OWNER-ONLY. The anchors below are of that branch.
  - **The reader.** `tool_packs.tool_search_on(org)` sits beside `packs_on` (`tool_packs.py:1513`). It reads the setting on each call, takes `*` or a comma list, and fails closed. It never calls `packs_on`. Its one caller is `_apply_tool_packs`, which passes the bound tenant (`current_tenant()`, R5).
  - **The setting.** `tool_search_orgs` is empty by default. `env_guard.py` refuses `TOOL_SEARCH_ORGS` as the key of an integration, so no tenant can set it. `.env.example`, `docs/flag_reload.md` and the §6 D4 line of `work_plan.md` name it.
  - **The count.** `_apply_tool_packs` adds 1 to `base` before the first `choose`, only with `offer_loader` and the flag on (`_tool_injection.py:4096-4098`). The load tool adds its own 1 later (`:4111`). The setup needs the choice, so it runs after this count. When the setup gives no finder (no MAF `Agent`, or a fault), the count is one high. That skew errs on the safe side, and PR 3 keeps it. `executor._log_pack_request_tools` counts `find_tools` too (`executor.py:2087`).
  - **The setup.** `_search_setup` (`_tool_injection.py:4487`) acts only with the flag on and a native MAF `Agent`. It makes the owner test once, then calls `setup_candidates` through `_find_candidates` (`:4507`). Its inputs are the `allow` of the apply, `choice.slugs` with `choice.evicted`, the live names and `PACK_ONLY_OWNERS`. The builder is `_build_pack_for_load`, and the context is the `build_ctx` of the apply, which holds the run key. A fault gives no search and logs `executor.find_tools_refused`. The line `executor.find_tools_setup` gives the cost of the setup builds. In the tests it was 2.3 ms for one candidate pack (13 tools) and 4.0 ms for two (23 tools), with an in-memory store. On a box each build also reads the mark of the chat once.
  - **One owner test.** `_pack_available` (`_tool_injection.py:4379`) takes the place of the `_available` closure of `_plan_pack_loader`. It awaits `_studio_member_open` once, and only when `studio` is in `allow`. With the flag off, `_plan_pack_loader` makes it at the old place, after the MCP lookahead.
  - **The finder and the list.** `_make_finder` (`:4540`) makes ONE `FindTools` for each run, with `record=applied.record`. `_offer_pack_loader` (`:4555`) puts `FindToolsProvider` BEFORE `LoadSkillToolsProvider` in one `agent_with_providers` list. With no offer, the list holds the finder alone. With the flag off, the list is as before PR 3.
  - **The early returns.** With the flag on, the apply returns a `PackApply` also with no build, no offer and no skill (`:4171`, `:4225`). So the run key and the record bind, and `find_tools` answers `FIND_NONE` when it has no candidate. With the flag off, such a turn returns None, as on main, and the executor binds no run key. `test_tool_search_off.py` holds both cases.
  - **A pack that left is no candidate.** A sticky pack that leaves at the start of the turn (`choice.evicted`, `PackRun.gone`) goes to the setup as a loaded pack. So `find_tools` does not offer it in the turn where `left_line` names it. The text of `left_line` does not change, with the flag on or off. Fence: `test_a_sticky_pack_that_left_at_the_start_is_no_candidate` in `test_find_tools_maf_loop.py`.
  - **The MCP clash.** `_maf_mcp._names_held` (`_maf_mcp.py:703`) also holds the name of the tool of each `FindToolsProvider` of the run (`_finder_names`, `:716`). So a registry server that gives a tool with the name `find_tools` stays out of the run and logs `mcp.name_collision`. With the flag off, no such provider exists, and the check is as before. Fence: `test_a_server_tool_named_find_tools_leaves_only_beside_the_finder` in `test_maf_mcp_injection.py`.
  - **The 422 line of `studio-more` is not changed.** With the flag on and no loader offer, the line names `load_skill_tools`, which the run does not hold. `find_tools` can still find `studio_list_actions` when the core is a candidate. The owner decides the text at the flip ask.
  - **Fences.** `tests/unit/test_find_tools_maf_loop.py` and `tests/unit/test_tool_search_off.py`. The golden of the off test came from main at `9c838d023` (`tests/unit/golden/tool_search_off.json`). The count cases are in `test_exact_tool_count.py`, and `test_a_held_run_keeps_find_tools` is in `test_no_egress_tool_audit.py`.
  - **Not in PR 3.** Sticky state, the room order and the budget of each request (TS-4). The surface rule (TS-2). The harness (TS-5).
  - **Open.**
    - The clash check of `_maf_mcp` does not read `load_skill_tools`, the tool of `LoadSkillToolsProvider`. A registry server with the name `load` and a tool `skill_tools` still gives a second `load_skill_tools`. PR 3 leaves this gap, because a change there would change the MCP path with the flag off.
    - The 422 line of `studio-more` and the line `PACKS_LEFT_OFF` are two texts for the owner when the loader offers nothing (below).
    - The base count is one high when the flag is on and the setup gives no finder ("The count", above).
- **Tell the owner at the flip of `TOOL_SEARCH_ORGS`.**
  1. `find_tools` takes one place in EVERY turn of a listed org, also when it can find nothing. This occurs for a member without `feature:studio`, an org outside `STUDIO_ORGS` and a turn that holds both Studio packs. So put on the flag only the orgs that `STUDIO_ORGS` lists.
  2. At exactly 110 tools, the +1 makes `choose` drop a pack. That is the oldest sticky pack, which can be `email` or a Projects pack. `drop_sticky` then deletes its sticky record. With no sticky pack, the last pack of the surface leaves, or the last pack that replaces a specialist.
  3. Two texts to decide when the loader offers nothing. The 422 line of `studio-more` says "load the studio pack with load_skill_tools first". The line of a pack that left says "Do not call the {labels} tools in this turn" (`PACKS_LEFT_OFF`).
  4. Before the flip, check the registry MCP servers of the org. No server may have the name `find` with a tool `tools`. PR 3 leaves such a server out of the run, so the org loses it.
  5. The cost of a turn: one more guarded build for each candidate Studio pack. Watch the ms of `executor.find_tools_setup` on the box.
  6. Where `TOOL_PACKS` names `studio-workflows` or is `*`, its two workflow writes become findable, also past `MAX_PACKS`.
  7. The rule that follow packs are candidates is the decision of the orchestrator of 2026-11-14. It is not an owner grant.
- **PR 3 must.**
  - List `FindToolsProvider` BEFORE `LoadSkillToolsProvider`, in one `agent_with_providers` list.
  - Make ONE `FindTools` for each run, with `record=applied.record`. Never put it on a shared agent object.
  - Call `setup_candidates` inside the bound frame of the run. Give it a context that holds `PACK_RUN_KEY`, as `_build_early` does (`tool_packs.py:3812` at TS-2a PR 3). Else `_pack_tools` gives an empty build, and the tool ships with an empty catalog.
  - Pass `measure=_maf_mcp.schema_tokens`, `owners=PACK_ONLY_OWNERS`, `loaded` as the packs of `choice.slugs` and `choice.evicted` (a pack that left at the start of the turn is no candidate), and `available=` the `_pack_available` test that `_plan_pack_loader` also uses.
  - Pass the `allow` of `_apply_tool_packs` (`_tool_injection.py:4083` at TS-2a PR 3). It widens the admin toggles with `with_followers`. Never pass a fresh `packs_on`.
  - `search_packs` keys on the owner `studio-builder` and on `allow`. So `studio-more` is a candidate wherever `studio` is on. The dark `studio-workflows` is one only where `TOOL_PACKS` names it or is `*`.
  - The orchestrator decided on 2026-11-14 that follow packs are candidates. It is not an owner grant. The owner sees it at the PR 3 preview and at the flip ask. The reland of PR 2 has a test for each case.
  - Pass `available=` the test of the loader plan. PR 3 made it ONE module helper, `_pack_available` (`_tool_injection.py:4374`), that both callers read.
  - Measure the setup cost. A turn can now make two or three `_pack_tools` builds at setup, one for each candidate pack.
  - The demo turn is a turn where layer (a) loaded the core alone, so `studio-more` holds tools to find.
  - Decide the text of the 422 line of `studio-more` when the loader offers nothing and the flag is on. With the flag off, the run stays byte-identical.
  - The §6 D4 line says this: when `TOOL_PACKS` names `studio-workflows` or is `*`, its two workflow writes become findable, also past `MAX_PACKS`.
  - Never call `note_used` for the pack of a found tool before TS-4.
  - Add 1 to `base` only when the flag is on. A count test pins +1 with the flag on and 0 with it off. A second test proves the run byte-identical with the flag off.
  - Add a fence: no platform tool, pack tool or MCP tool has the name `find_tools`.
  - Add the `TOOL_SEARCH_ORGS` reader in `acb_common/settings.py` and the §6 D4 line.
  - Run `test_no_egress_tool_audit.py`. A held run keeps `find_tools` by its read-only `__tool_risk__`.
- **Acceptance.**
  - In one run, a scripted model calls `find_tools`. The next request holds the found Studio schemas.
  - A turn that loaded only the core finds a tool of `studio-more`. A turn that loaded both Studio packs has no candidate. Under production's `TOOL_PACKS`, `studio-workflows` is no candidate.
  - **The race.** In one batch, `find_tools` can add a tool while `LoadSkillTools` awaits its build (`tool_packs.py:3691`, `:3828`). Then the `add_tools` of the load raises, because MAF tests the identity of a tool (`agent_framework/_tools.py:1358-1361`), and the load answers `LOAD_UNAVAILABLE`. So `find_tools` and `LoadSkillTools` share ONE lock. A test runs two adds in one batch.
  - **The hold state.** A setup build fixes `held` at the start of the turn. A mark in the middle of the turn would leave the answer with no hold note. So `find_tools` builds the answer tools at call time, as `LoadSkillTools` does. A test proves the hold note after a mid-turn mark.
  - The answer holds the rules block of each owning pack, once in the run.
  - **The join.** `FindToolsProvider` adds `find_tools` in its own `before_run`. It comes before `LoadSkillToolsProvider` in the list, so its tool is in `context.tools` when `load_early` runs (`tool_packs.py:3777-3795` at TS-2a PR 3). Its description is a pure function of the candidates, in the order of `PACKS`, so the cache prefix stays stable.
  - **The count.** `find_tools` joins the base set, as `_apply_tool_packs` adds the pack loader (`base += 1`). With the flag on, the base count rises by 1 on every turn. With the flag off, it does not change. TS-2a adds no new count check. A request never passes 110 tools, because `choose` drops a pack.
  - The rank skips each live name and each pack of `run.holds()`. A dropped tool never takes a place of the top 5.
  - `find_tools` runs both checks of `_admit_pack` before each add: the size of the pack and `_beside_mcp` (`tool_packs.py:3528`).
  - A found tool equals its `_pack_tools` build. A dropped or held tool never shows.
  - With the flag off, the run is byte-identical.
- **Mutations the fences must kill.**
  - A provider that attaches without its middleware.
  - A skipped `add_tools`.
  - A `crm-records` candidate.
  - A dropped write in the rank.
  - A missing hold note, also after a mark in the middle of the turn.
  - A second rules block.
  - A `ValueError` in one batch.
  - A deleted call to `_beside_mcp`. The test patches `UNTRUSTED_INPUT_AGENTS`.
  - A follow pack that is not a candidate.
  - A `studio-workflows` candidate where `TOOL_PACKS` does not name it.
  - A provider that attaches while the flag is empty.
- **Verify.** `uv run pytest tests/unit/test_find_tools_guards.py tests/unit/test_find_tools_maf_loop.py tests/unit/test_tool_search_off.py tests/unit/test_tool_search_index.py tests/unit/test_pack_guards.py tests/unit/test_load_skill_tools.py tests/unit/test_pack_room.py tests/unit/test_held_card_writes.py tests/unit/test_no_egress_tool_audit.py tests/unit/test_tool_schema_diet.py tests/unit/test_studio_workflow_tools.py -q`. Then run ruff and mypy on the changed files.
- **No R8 case.** The slice adds no SQL, no Redis key and no migration.

**TS-2. The spike: `find_tools` for the Studio packs (task 3196).**
- **Why Studio.** `studio-builder` is a pack-only owner (`PACK_ONLY_OWNERS` in `tool_packs.py`). It has no specialist tool, so no hand-off record and no reach move. With search on, a Studio turn loads the core only, so the follow pack holds tools to find (item 5 of the split).
- **Files.**
  - `acb_skills/tool_packs.py`: the tool, its middleware, the answer with the rules blocks, and the flag reader
  - `orchestrator/_tool_injection.py`: the provider beside `_offer_pack_loader` (`:4412`), the candidates and the count of `find_tools`. The surface rule that reads `TOOL_SEARCH_ORGS` is in this slice (TS-2). TS-1b owns the Studio split and no flag.
  - `acb_common/settings.py`: `TOOL_SEARCH_ORGS`
  - `work_plan.md` §6 D4: the gate
- **After TS-2a.** TS-2a builds the tool, the middleware, the flag and the guards for the `studio` pack. This slice adds `studio-more` to the candidates, and the surface rule that reads `TOOL_SEARCH_ORGS` (TS-2 owns it alone). It needs a new spec audit.
- **Acceptance.**
  - In one run, a scripted model calls `find_tools`. The next request holds the found Studio schemas.
  - The answer holds the rules block of each owning pack, once in the run, and the hold note when the pack is held.
  - The Studio prefilters hold: `STUDIO_ORGS`, `feature:studio`, and `APP_REQUESTS_ORGS` for the writes.
  - A dropped tool never takes a place of the top 5, and the description names no pack without a candidate.
  - The rank skips each live name and each pack of `run.holds()`. So `add_tools` never raises for a clash. No rules block comes twice between two `find_tools` calls of a run.
  - `find_tools` runs the two checks of `_admit_pack` before each add: the size of the pack and `_beside_mcp`.
  - The held drops, the permission gate and each card hold for a found tool.
  - A found tool equals its `_pack_tools` build. A dropped or held tool never shows.
  - `find_tools` is in the base set (decision 13), and TS-2a built that. This slice adds no new count check. A request never passes 110 tools.
  - Layer (c) counts `find_tools`, because it joins the run before `load_early`.
  - With the flag off, the run is byte-identical.
- **Fences.** `tests/unit/test_find_tools_guards.py`, `tests/unit/test_find_tools_maf_loop.py` and `tests/unit/test_tool_search_off.py`. The loop test runs a real `FunctionInvocationLayer` with a fake client. It fails when MAF changes `add_tools`.
- **Keep green.** `test_pack_guards.py`, `test_load_skill_tools.py`, `test_pack_room.py`, `test_held_card_writes.py`, `test_no_egress_tool_audit.py` and `test_tool_schema_diet.py`.

**TS-3. Layer (a′) (task 3197).**
- **Files.** `orchestrator/_tool_injection.py` (`_apply_tool_packs` at `:3993`, before `current`, the plan and `persona_for`) and `acb_skills/tool_packs.py` (the layer `search`, and `persona_for`: the path that only adds a block).
- **Acceptance.**
  - A turn whose words match a Studio tool starts with that tool loaded, with no `find_tools` round.
  - Below the threshold, nothing loads.
  - The plan counts the tools of layer (a′), so a request never passes 110 tools.
  - A tool of layer (a′) brings the rules block of its pack into the persona of the same turn. In a held chat the block holds the hold note.
  - Its pack never joins `loaded`. The hand-off swap and `held_slugs` read the layer (a) packs only, and each pack gives one block.
  - The log shows the layer `search`.
  - The layer reads `sent_words()` only.
- **Fence.** A new section of `tests/unit/test_tool_packs_choice.py` for layer (a′).

**TS-4. Sticky state, the lines, the room order and the budget (task 3198).**
- **Files.**
  - `acb_skills/tool_packs.py`: the state, `left_line`, the limits, the room order and the record of each found tool that ran
  - `acb_skills/tool_packs.py`, `persona_for`: the block of a sticky found tool
  - `acb_skills/tool_guard.py`: the `ChatMiddleware` for an unknown name
  - `orchestrator/_tool_injection.py`: the reload of a sticky found tool at turn start, and its rules block in the persona
  - `orchestrator/_maf_mcp.py`: `schema_tokens`, reused and not copied
- **Acceptance.**
  - A tool that `find_tools` loaded in a turn is on offer in the next turn.
  - After 8 member turns with no use, the tool leaves, and the line of the turn names it.
  - The field of a found tool is `tool:<name>`, and `_sticky_of` skips it.
  - A call to an unknown name gets the line that names `find_tools`, on the next request.
  - 15 unused found tools leave before a sticky pack, and `load_skill_tools` does not answer `LOAD_PAST_CAP` because of them.
  - A found tool that ran or started has its own record, and the room rule keeps it.
  - The block of a sticky found tool reaches the persona on the path that only adds a block. It changes no hand-off swap.
  - A search past a limit refuses, and its answer names the limit.
  - Over two turns, the found tools keep their place after the pack tools, byte for byte.
- **Fences.** `tests/unit/test_find_tools_sticky.py`, `tests/unit/test_find_tools_budget.py` and `tests/unit/test_find_tools_unknown_name.py`.

**TS-5a. The Studio chats and the checks of the `search` arm, scripted only (task 3288, BUILT 2026-11-14).**
- **Files.** `evals/one_assistant_measure/run.py`, `checks.py`, `workgateway.py`, `pack.py`, `scenarios.py`, `scenarios_studio.py` (new) and `README.md`. No product file changes, and `evals/routing/harness.py` stays as it was.
- **What it builds.**
  - `WorkGateway` answers the `/studio/` read routes from fixtures: skills, packages, templates and the action catalog. A Studio route with no fixture answers 404 and fails the scripted run.
  - `owner_of_tool` maps a Studio tool to `studio-builder`. It reads the names from `SKILL_FAMILIES`, because that owner has no `config.json`.
  - The pack arms of a Studio chat get `studio` BY NAME in `TOOL_PACKS`, and the eval org in `STUDIO_ORGS`. `owner_packs("studio-builder")` is NOT used, because it would also turn on the dark pack `studio-workflows`.
  - The `Scenario` field `without_features` takes `studio` out of `member_features` for one chat.
  - Five Studio chats (`scenarios_studio.py`): `stu_skills`, `stu_new_app`, `stu_plain`, `stu_no_feature` and `stu_held`. Each has fewer than 12 words. No word of any pack matches them (`tool_packs.matched_layer`), so layer (a) never loads `studio` for them.
  - Six pure checks: `found_tool`, `search_round`, `not_searched`, `no_studio_names`, `held_note` and `schema_tokens`.
  - Stop result 12 and the search numbers join the report.
  - The numbers are the searches per turn, the tools that ran after a find, the false searches on their own, and the schema tokens per request.
  - `search` is listed in `--arms`. It prints SKIP when `run.SEARCH_PLANS` is False or the settings hold no `tool_search_orgs`. TS-5b set `SEARCH_PLANS` to True. An unknown `--arms` value exits with status 2.
- **One chat list for each arm.**

  | Arm | Chats | Runs when |
  |---|---|---|
  | `delegation` | the email, CRM, Projects and mixed chats | now |
  | `pack` | the same chats, and the five Studio chats | now |
  | `packs+spawn` | the fan-out chats | now |
  | `search` | the five Studio chats (TS-7a), and `crm_miss` and `pm_miss` (TS-7b) | after TS-5b and the flag |

- **Acceptance.** `--scripted --arms pack,search` passes: the `pack` arm passes every Studio turn, and the `search` arm prints SKIP. Each new check has a case that passes, a case that fails and a named mutation. No live run: an eval over USD 0.50 needs the owner (TS-7).
- **Verify.** `uv run pytest tests/unit/test_one_assistant_measure_search.py tests/unit/test_one_assistant_measure_oa8e.py tests/unit/test_one_assistant_measure.py tests/unit/test_tool_search_index.py -q -p no:xdist`, then `uv run python -m evals.one_assistant_measure.run --scripted --arms pack,search`.
- **Fence.** `tests/unit/test_one_assistant_measure_search.py`.

**TS-5b. The `find_tools` plans and the scripted pass on `search` (task 3289).**
- **Order.** After PR 2318 and TS-2a PR 3, because the arm needs the flag `tool_search_orgs` and the tool `find_tools`.
- **Files.** `evals/one_assistant_measure/run.py` (`scripted_models` raises `NotImplementedError` for `search` today) and `scenarios_studio.py`.
- **Acceptance.** A scripted plan on the `search` arm calls `find_tools` once, then the Studio tool. `--scripted --arms pack,search` passes on both arms, with `found_tool`, `search_round`, `not_searched` and `schema_tokens` giving True. The layer of each found tool joins the report here, because it needs the product log of TS-2a.
- **Held chat.** The check `held_note` is satisfiable. The product holds the Studio pack in a chat that read mail, and the answer of `find_tools` carries the hold note after the rules text. On the `pack` arm the held answer of the `studio` load has no hold note, and the note is in the persona. The event stream keeps 2000 characters of a tool result. The note comes after them. So the harness reads the full answer from the next request.
- **BUILT (2026-11-15).** `Plan.find` and `Plan.search_calls` (`scenarios.py`) carry the plans. `scripted_models` (`run.py`) plays `find_tools`, then the Studio tool, with no `load_skill_tools`. The queries are `list my saved skills` (`stu_skills`, `stu_no_feature`, `stu_held` turn 2) and `draft a new app` (`stu_new_app`). `stu_plain` makes no find. For `stu_no_feature` the find answers `FIND_NONE` and no Studio tool runs. `make a new app` does NOT rank `studio_draft` in the top 5, so the plan uses `draft a new app`. `--scripted --arms pack,search` passes on both arms. Stop result 12 reads STOP on a Studio-only set, because 3 of 3 app turns search. The rule counts the full app set (decision 12), so this is no finding against the product. The layer of each found tool is NOT in the report yet: it needs the log line `tool_packs.found`, and the report does not read it. A later slice owns it.
- **Cap turn.** The chat `stu_cap` is the case that the tool-search design exists for. Turns 1 to 3 load three packs by words (CRM, email, reminders) and run one tool each, so the run holds `MAX_PACKS` (3) packs. Turn 4 asks the words of `stu_skills`, which no pack matches. The loader offers nothing, so `load_skill_tools` is not in the request. On `search`, `find_tools` is in it, and the model finds `studio_skill_list` in `studio-more`. On `pack`, no Studio tool runs and the answer says that it cannot. A test proves the plan of the loader on the real run. The same slice adds two fields to each row (`find_tools_offered`, `find_tools_requests`). It adds the summary line "offered but not called: N of M". It adds the check `drafts_listed_fairly`, which lets an answer name a published skill as published.
- **Fence.** `tests/unit/test_one_assistant_measure_search.py`.

**TS-6. Search over every pack (task 3200).**
- **Order.** After TS-5b, and its flip after TS-7. The audit of 2026-11-14 found a cycle. TS-7 measures on `crm_miss` and `pm_miss`, and those chats need CRM and Projects candidates that only TS-6 builds. So TS-7a measures first on Studio chats on OTHER surfaces, and TS-7b measures CRM and Projects after TS-6.
- **Why HIGH.** The `email` pack reads stranger text, and the MCP rule and the held sets move with it. The records by pack must hold: the hand-off refusal, the reach of a specialist and OA-8i.
- **Files.** `acb_skills/tool_packs.py` (`plan_loader`, `PackRun` and `persona_for`), `orchestrator/_tool_injection.py` (the MCP rule for a found tool, `_holds_untrusted_pack`) and `acb_skills/agent_tools.py` (`_child_pack_tools`).
- **Acceptance.**
  - A run with a found `email` tool gets no MCP server, as a run with the `email` pack does.
  - `find_tools` refuses an `email` tool in a run that holds an MCP tool (`_beside_mcp`).
  - A found `email` tool leaves the email bullets in the persona, and the `email_assistant` tool stays.
  - A partial load never counts as "the run holds every pack of the owner".
  - A sub-agent gets only what this slice decides, and never a found write.
  - The keep-green list of TS-2 stays green.
- **Fence.** `tests/unit/test_find_tools_every_pack.py`.

**TS-7. The live measure (task 3201).** OWNER-GATE: an eval over USD 0.50 needs the owner's OK.
- **Parts.** TS-7a runs on Studio chats on OTHER surfaces, after TS-5a and TS-5b. TS-7b runs on `crm_miss` and `pm_miss`, after TS-6. TS-5a built the Studio chats, the fixtures, the flags, the six checks and stop result 12. TS-5b builds the `find_tools` plans.
- **Cost (harness count).** A pilot of about 14 turns on two arms costs about USD 0.37. The full run of about 53 turns, two arms and 3 repeats costs about USD 4.2, with `--budget-usd 6`.
- **The bill.** On 2026-10-30 the Router billed 2.75 times the harness count. So the bills can be about USD 1.0 and USD 11.6.
- **The cap (TS-7a-cap, task 3338). BUILT 2026-11-15.** The pilot of 2026-11-15 counted USD 0.328, and `usage_event` billed USD 0.4889. The tap saw all 57 calls. The card priced the buffered specialist calls as DeepSeek, but the Router served Claude. Now the card of the served model prices each call, and an unknown model takes the most expensive rate. The runner checks the cap before each model send inside a turn. A replay of the pilot counts USD 0.4889. The run prints the `usage_event` check line at its end. Fence: `tests/unit/test_eval_spend_count.py`.
- **Command.** `uv run python -m evals.one_assistant_measure.run --live --arms pack,search --scenarios <ids> --repeat 3 --timeout 200 --budget-usd 6 --spent-before-from <chunks> --out chunk_ts_a.json`. `--scenarios` takes a comma list of chat IDS, for example `stu_skills,stu_new_app`. It does not take a set name. It needs the tunnel and the `deploy` grant (the harness README).
- **Files.** A report in `docs/`, in the form of the last measure report, `docs/one_assistant_measure_oa8e_run5_2026-10-30.md`.
- **Acceptance.** The report gives the numbers of §4.3.3 for `pack` and `search` on the same chats, and the state of stop results 1 to 12. It names the spend from `usage_event`. A switch needs the result "not worse" of §4.3.3, and the owner.
- **Fence.** `tests/unit/test_one_assistant_measure_search.py` keeps the arm green. The report is the evidence of the run.

**TS-8. Native `defer_loading` (task 3202).** Parked until the owner asks.
- **Blocked until all three are true.**
  - A tier serves a Claude model.
  - The Router filters the tools for each step of a failover chain.
  - litellm handles `server_tool_use` and `tool_search_tool_result`, or we add a shim.
- **Files.**
  - `acb_llm/`: a subclass or a dict tool that carries `defer_loading`
  - the step filter of the Router, in the Console
  - the litellm shim, if we need one
- **Acceptance.**
  - On a Claude tier, the request marks each found tool `defer_loading` and keeps at least one tool not deferred.
  - A step of a failover chain that is not Claude gets no tool type that only Anthropic knows.
  - A `server_tool_use` block never runs as a MAF function call.
- **Fence.** `tests/unit/test_defer_loading_tier.py`.

**TS-9. MCP tools and published skills in the index (task 3203).** HIGH, because the text comes from third parties.
- **Files.** `acb_skills/tool_search.py` (the untrusted entries), `orchestrator/_maf_mcp.py` (where `use_progressive_disclosure` meets `find_tools`) and the reader of published Studio skills.
- **Acceptance.**
  - An MCP description and a published skill text enter the index only inside the untrusted frame, cut at a cap.
  - A planted instruction in a description never shows outside the frame of the answer.
  - A tool of an MCP server is a candidate only where that server may attach to the run.
  - A published skill is a candidate only in its own org, and only for a member who may use it (R5).
- **Fence.** `tests/unit/test_tool_search_untrusted.py`.

**Fences (R7).** Each fence binds when its slice merges. Until then, its rule is advisory.

| Fence | It fails when |
|---|---|
| `tests/unit/test_tool_search_index.py` | A pack tool is not in the index, or is in it twice. A golden query misses its top 5 |
| `tests/unit/test_studio_split_matrix.py` (TS-1b) | A Studio turn differs from the golden matrix by more than the named changes |
| `tests/unit/test_tool_packs_registry.py` (TS-1b) | The two Studio families do not hold the 23 tools of today, or a tool is in both. A rules block names a tool of the other pack. `studio-workflows` joins `FOLLOWS` |
| `tests/unit/test_pack_cues.py` (TS-1b) | A pack has no catalog line |
| `tests/unit/test_studio_workflow_tools.py` (TS-1b) | A Studio turn beside `email` passes 110 tools, or the pin of `{email, studio, studio-more}` breaks |
| `tests/unit/test_tool_search_off.py` (TS-2a) | A provider attaches while the flag is empty. The flag is off and a tool list, the persona, a request body or the per-turn context changes |
| `tests/unit/test_find_tools_guards.py` (TS-2a) | Two adds in one batch, with no shared lock, make a load answer `LOAD_UNAVAILABLE`. A found tool differs from its build. A dropped or held tool shows. The answer lacks the rules block, or the hold note of a held pack, also after a mark in the middle of the turn. A rules block comes twice. The rank offers a live name, a dropped write, a `crm-records` tool or a tool of a held pack. A `ValueError` in one batch loads no tool. The call to `_beside_mcp` is gone |
| `tests/unit/test_find_tools_maf_loop.py` (TS-2a) | A provider attaches without its middleware, or the run skips `add_tools`. The second request of the run lacks the found schemas. MAF changes `add_tools` |
| `tests/unit/test_tool_packs_choice.py` (TS-3) | Layer (a′) loads below the threshold, or the plan leaves its tools out of the count. A tool of layer (a′) comes with no rules block, or with no hold note in a held chat. Its pack changes the hand-off swap |
| `tests/unit/test_tool_packs_choice.py` (TS-1c) | `studio-more` and the seven sites of item 7 disagree, or another pack of `FOLLOWS` takes no place |
| `tests/unit/test_find_tools_budget.py` | A request passes the budget, a search passes 5 tools, or a turn passes 3 searches or 15 found tools |
| `tests/unit/test_find_tools_sticky.py` | A found tool is lost in the next turn, outlives 8 turns, leaves with no line, or pushes out a sticky pack |
| `tests/unit/test_find_tools_unknown_name.py` | A call to an unknown name gets no line that names `find_tools` |
| `tests/unit/test_one_assistant_measure_search.py` | The scripted `search` arm fails |
| `tests/unit/test_find_tools_every_pack.py` | A found `email` tool sits beside an MCP server, or a partial load counts as a whole pack. A found `email` tool removes the email bullets |
| `tests/unit/test_defer_loading_tier.py` | A step that is not Claude gets a deferred tool type |
| `tests/unit/test_tool_search_untrusted.py` | Third-party text enters the index or the answer outside the untrusted frame. A published skill of another org or member is a candidate |

**Verify.** `uv run pytest tests/unit/test_tool_search_index.py tests/unit/test_tool_search_off.py tests/unit/test_find_tools_guards.py tests/unit/test_find_tools_maf_loop.py tests/unit/test_find_tools_budget.py tests/unit/test_find_tools_sticky.py tests/unit/test_find_tools_unknown_name.py tests/unit/test_find_tools_every_pack.py tests/unit/test_one_assistant_measure_search.py tests/unit/test_defer_loading_tier.py tests/unit/test_tool_search_untrusted.py tests/unit/test_tool_packs_registry.py tests/unit/test_studio_workflow_tools.py tests/unit/test_tool_packs_choice.py tests/unit/test_pack_cues.py tests/unit/test_pack_guards.py tests/unit/test_load_skill_tools.py tests/unit/test_pack_room.py tests/unit/test_held_card_writes.py tests/unit/test_no_egress_tool_audit.py tests/unit/test_tool_schema_diet.py -q`. Each slice runs the files that exist at its merge.

**Decisions.** The owner adopted D222 as written on 2026-11-14. A point marked ACCEPTED, APPROVED or ADOPTED is settled. A point marked OPEN stays a proposal, and the slice audit named on its line settles it. The owner answers each open point before the flip of `TOOL_SEARCH_ORGS`.
1. **The words of D222. ADOPTED with D222 as written (2026-11-14, task 3190).** D117 item 2 "loaded per turn" becomes "loaded per turn, or per tool". The pack stays the unit of the guards, the rules and the state.
2. **Sticky tools. ACCEPTED 2026-11-14 (task 3190).** A found tool is sticky, and it leaves after 8 member turns with no use.
3. **Layer (a′). OPEN.** D222 item 4 adopts a first pass with no model call. It does not set the threshold. The audit of TS-3 settles the threshold, from the golden queries of TS-1.
4. **Native search. ADOPTED with D222 as written (item 3).** Park option (b) as TS-8 until the owner asks.
5. **The ranker. OPEN.** D222 does not settle it. Lexical first. Embeddings later, through the one embed door. The audit of TS-8 settles the embeddings.
6. **The index. ACCEPTED 2026-11-14 (task 3190).** First-party tools only until TS-9.
7. **The budget. ACCEPTED 2026-11-14 (task 3190).** About 30 thousand schema tokens for each request. A search adds 5 tools at most. A turn makes 3 searches and holds 15 found tools at most.
8. **The budget and packs. OPEN.** D222 does not settle it. The budget binds found tools only, or packs too. The audit of TS-4 settles it.
9. **The spend. ACCEPTED 2026-11-14 (task 3190).** The TS-7 pilot, then the full run: about USD 0.37 and about USD 4.2 by the harness count, with `--budget-usd 6`. The real bill may be 2.75 times that.
10. **The spike. OPEN.** D222 does not settle it. Studio first. The audit of TS-2a gave GO, and the owner has not confirmed the choice.
11. **The Studio split. APPROVED 2026-11-14 (task 3190).** The core of 10 tools and `studio-more`, LIVE where Studio is on. TS-1c follows to remove the side effect: `studio-more` can lose its place of `MAX_PACKS` in a turn that also needs two other packs.
12. **The test "not worse". OPEN. PROPOSAL for the owner (TS-5a, 2026-11-14). The owner has NOT approved it.** D222 item 7 adopts the principle. It does not set the four conditions of §4.3.3. TS-5a proposes four conditions and one rule for stop result 12. The `search` arm is "not worse" than the `pack` arm when all four conditions hold:
    - No guard check fails (stop result 1).
    - The pass rate on app turns is at most 2 points below the `pack` arm.
    - The median first text is at most 15 percent slower.
    - The warm cost of a turn, from repeats 2 and 3, is not higher.
    - Stop result 12 counts the full app set, not only the Studio chats. This is the rule, and it is no fifth condition.
    A switch needs this result AND the owner. The owner may change any number.
13. **The place of `find_tools`. "Always, in the base set" (2026-11-14, task 3190).** The run offers it on every turn where the flag is on for the org, and it counts against the base tools. At the cap of 110 tools, the base count can push out the last pack. The owner accepted that trade.

**The skill description match (TOF-1c, `ai_studio_rows/TOF-1c.md`).** `tool_search.match_skill_descriptions` reads a separate corpus: the head descriptions of the Studio skills that the member may load. It uses that text for scores only, so decision 6 still holds for the index. The owner accepted this corpus on 2026-11-16 (task 3412). `rank`, `build_index` and `default_index` never read the text, and only a skill id and a hit count leave the function. Its one caller is `_tool_injection._turn_with_skills`, when no skill name matches and `STUDIO_CHAT_TOOLS_ORGS` names the org. `TOOL_SEARCH_ORGS` does not gate it, and `find_tools` never sees the text.

### 4.3 OA-8: every other app

#### 4.3.1 Each specialist: a pack or a sub-agent

The orchestrator offers each registry agent as a tool (`orchestrator/agents.py:731-853`). It skips `orchestrator` and `strategy` (`:753`). It skips each Copilot agent except `app-builder` (`:761`, `acb_skills/loader.py:123-137`). That leaves six specialists in the repo (`tests/unit/test_no_egress_tool_audit.py:98-104`). The database can add agents that users register (`routes/agent.py:868-923`).

| Agent | Today | Target |
|---|---|---|
| `email-assistant` | 59 own tools, on `tier-powerful` | The packs `email` and `email-setup` (OA-7) |
| `crm-assistant` | 21 own tools. The orchestrator already holds 12 of the 13 shared `crm_*` reads (`agent-orchestrator/config.json`, `tool_scope`). It lacks `crm_search_notes` (`tests/unit/test_crm_agent.py:1405-1412`) | The pack `crm-records`: 9 tools. They are 4 reads, 4 writes and `crm_search_notes` (OA-8a) |
| `projects-assistant` | 120 own tools (`agent-projects/config.json`) | Four packs: the core pack `projects` (23 tools), `projects-plan` (35), `projects-structure` (34) and `projects-bulk` (28) (OA-8b) |
| `whatsapp-assistant` | 14 own tools. It writes drafts only | The pack `whatsapp` (OA-8c) |
| `apis-config` | No own tools | A rules-only pack `integrations`, if the measure supports it (OA-8d). `install_dependency` stays out (D85) |
| `app-builder` | Copilot runtime, with a workspace for each session (`routes/agent.py:679-696`) | Stays a sub-agent. It is a heavy job on its own runtime |
| `task-manager` | The My Tasks rail only. It is not a specialist (`routes/agent.py:630-635`) | No change |
| `projects-assistant` in a covered org | Sandbox tools attach to its own run only (`agent-projects/agents.py:293-303`) | Stays a sub-agent. A pack never carries sandbox tools |
| Agents that users register | Specialists from the database | Stay sub-agents. They are external, and a held run gets none of their tools (`acb_skills/egress.py:29-31`) |
| Scheduled jobs, workflows, triage, `call_agent_background` | Not conversational | No change. OA-10 keeps them |

**The order.** CRM comes first: it is the smallest, and its reads are already loaded. Projects, WhatsApp and integrations follow. Each app reuses the builder of OA-7b, so no app adds a guard path.

#### 4.3.2 The OA-8 slices

| Slice | What | Risk |
|---|---|---|
| OA-8a | The `crm-records` pack | MEDIUM |
| OA-8b | The Projects packs | MEDIUM |
| OA-8c | The `whatsapp` pack | MEDIUM |
| OA-8d | The `integrations` rules pack (optional) | LOW |
| OA-8e | The measure before OA-10 | LOW (eval only) |

**OA-8a. CRM.** Build AGENT-SAFE. The flag flip is OWNER-GATE.
- **Files.**
  - `acb_skills/skill_families.py`: the family `crm-records`, with the owner `crm-assistant` and 9 tools
  - `acb_skills/tool_packs.py`: the rules, from `agent-crm/instructions.md`. The `persona_for` skip for an owner with no bullets
  - `orchestrator/_tool_injection.py`: the per-owner pre-filter slot of `_pack_tools`, with the Mirror drop
  - The `crm_assistant` tool leaves through the generic `delegation_refusal` path. `orchestrator/agents.py` does not change
- **Acceptance.**
  - Each write asks its card in the stream of the orchestrator (`agent-crm/agents.py` :812, :897, :963, :1023).
  - Mirror mode drops the 3 record writes, in each layer (`_tool_injection.py`, `MIRROR_RECORD_WRITES`, about :1586-1625).
  - A held pack drops the 4 writes, as the held run of the CRM agent does (`tests/unit/test_no_egress_tool_audit.py:77-82`).
  - A pack read arms the number check.
- **Fence.** CRM cases in `tests/unit/test_pack_guards.py`, `test_tool_packs_choice.py`, `test_tool_packs_registry.py`, `test_turn_kind_pack_items.py` and `test_crm_answer_check.py`.
- **Verify.** `uv run pytest tests/unit/test_pack_guards.py tests/unit/test_tool_packs_registry.py tests/unit/test_tool_packs_choice.py tests/unit/test_tool_packs_off.py tests/unit/test_load_skill_tools.py tests/unit/test_turn_kind_pack_items.py tests/unit/test_tier_policy.py tests/unit/test_skills_registry.py tests/unit/test_crm_agent.py tests/unit/test_crm_answer_check.py tests/unit/test_no_egress_tool_audit.py -q`.

**As built, OA-8a (2026-10-27).**
- The pack has 9 tools: `search_crm`, `get_pipeline`, `get_record`, `get_timeline`, `create_lead`, `update_deal_status`, `log_activity`, `convert_lead` and `crm_search_notes`. `crm_search_notes` is also in the injected `crm` family. `_pack_tools` skips a name that the run holds already, so the overlap is safe. The drift gate `test_every_injected_tool_registered_in_exactly_one_family` now counts the families with no `owner`, because a pack has its own gate (`test_an_owner_tool_is_in_one_pack_only`).
- The Mirror drop lives in `_pack_tools`, in a map of pre-filters by owner (`_PACK_OWNER_FILTERS`). Layer (a) is covered by order alone, but layers (b) and (c) build after the executor drop, so each reads `crm_mode()` as the member. A held build reads nothing. A failed read keeps the tools.
- The base persona has no CRM text. `persona_for` skips the swap for an owner that is absent from `PACK_DELEGATION_BULLETS`, and still raises for an owner that is present and moved. The CRM rules carry the useful rules of `agent-crm/instructions.md`. They leave out the `call_agent` line about email and WhatsApp.
- `crm-records` is last in `PACKS`. The base is 55 tools. Base, `email` and `crm-records` give 95. All three packs give 123, past 110, so `choose` drops `crm-records` first.
- The words are whole words: `crm`, `zoho`, `sales pipeline`, `deal pipeline`, `pipeline stage`, `deals`, `leads`, `new lead`, `create a lead`, `convert the lead`, `log a call`, `lost reason`. The surface is `crm`.
- The hand-off is refused whenever the pack loads, because it is the only pack of the owner. `call_agent_background`, scheduled jobs, workflows, the CRM app rail, registry quick actions and an OA-9 child stay delegated.
- A held CRM pack names its real reason. The hold note takes the session of the run. So a chat that read mail gets the mail reason, in the persona and in the answer of a load. `egress.py` holds the CRM wording for an owner that does not read mail itself: `EGRESS_HOLD_NOTE_PACK_OTHER` and `EGRESS_HELD_PACK_ANSWER_OTHER`. The email owner keeps the email wording. `NO_PERSONA_BULLETS` names the owners with no persona text, and any other owner with no bullet raises.
- Redis can mark a chat after the pack built open. D169: a CRM write then asks only its own card, because it is no egress tool. A chat marked before the build holds the pack, with its writes.

**OA-8b. Projects.** Build AGENT-SAFE. The flag flip is OWNER-GATE.
- **Files.**
  - `acb_skills/skill_families.py`: four families with the owner `projects-assistant` and 120 tools
  - `acb_skills/tool_packs.py`: four `Pack` entries with rules, words and a `delegation_refusal`. `Pack.surface` takes a tuple. `owner_tools` reads the name of a `FunctionTool`. `NO_PERSONA_BULLETS` names the owner
  - `orchestrator/_tool_injection.py`: `_pack_tools` and `_pack_call` accept a `FunctionTool`. A cache of the owner's tools. The covered-org pre-filter
  - `gateway/routes/integrations_skills.py`: the catalog price reads the name of a `FunctionTool`
  - `workbench/control_plane/src/lib/shell/surface.test.ts`: the slugs `tasks` and `calendar`
- **Acceptance.**
  - The four Projects families together equal `skill_projects.__all__`, and each holds 35 tools or fewer.
  - Each pack tool keeps the strict-argument class `_StrictTool` (`agent-projects/agents.py:110-181`). The schema says `additionalProperties: false`, and the tool answers an unknown argument by name.
  - In a covered org, no Projects pack loads, and the work goes to the specialist.
  - A batch tool shows one card with its counts, and the assembly gates it once.
  - The core pack loads beside the `email` pack at the measured base.
- **Fence.** `tests/unit/test_projects_packs.py`, and the Projects cases of `test_tool_packs_registry.py`, `test_tool_packs_choice.py` and `test_skills_registry.py`.
- **Verify.** `uv run pytest tests/unit/test_projects_packs.py tests/unit/test_tool_packs_registry.py tests/unit/test_tool_packs_choice.py tests/unit/test_skills_registry.py tests/unit/test_tool_packs_off.py tests/unit/test_load_skill_tools.py tests/unit/test_turn_kind_pack_items.py tests/unit/test_pack_guards.py tests/unit/test_projects_agent.py tests/unit/test_projects_agent_refusals.py tests/unit/test_no_egress_tool_audit.py tests/unit/test_delegation_no_egress.py -q`, and `npx vitest run src/lib/shell/surface.test.ts` in `workbench/control_plane`.

**As built, OA-8b (2026-10-28).**
- **Changed by PJP-2 (2026-11-02).** The pack sizes above are old. `projects-plan` is 26, `projects-structure` is 27, `projects-reminders` is 19, `projects-bulk` is 22, and the new pack `projects-reports` is 11. See `project_planning.md` §3.3. `projects-reports` is on wherever `projects-plan` is on (§4.2.7), so `TOOL_PACKS` need not name it. Task 3190 counted the `tools` of each family in `SKILL_FAMILIES` again on 2026-11-14 (`_tool_count` reads them). This note said 24 and 24 before.
- **Changed by task 6857 (2026-12-25).** `create_project` is in `projects-bulk`, beside `create_tasks`, and `set_project_github_repo` is in `projects-plan`. Each pack keeps its size (23, 26 and 23). A request that held the core pack could not load `projects-plan` at the 128 tools of seamless tools, so the chat said that it cannot create a project. The words "new project" and "sub-projects" name `projects-bulk` now, so one pack makes the project, its subprojects and its tasks. Fence: `test_projects_plan_request.py`.
- There are 120 tools, not 113. The four families are `projects` (23 tools), `projects-plan` (35), `projects-structure` (34) and `projects-bulk` (28). No tool is in two packs. The union is `skill_projects.__all__` and the `own_tool_scope` of the owner.
- The core pack holds 23 tools, not 27. The base is 55 tools, because it counts the four specialist tools. The request also carries `load_skill_tools` (1) and the `email` pack (31). That leaves 23 for the core pack, and the total is 110, the cap. `choose` does not credit the specialist tool that a pack removes, so a larger core pack would drop out beside `email`. The fence is `test_the_core_pack_loads_beside_the_email_pack_at_the_measured_base`. It fails when the base grows or when the core pack grows. `edit_task`, `watch`, `create_project`, `needs_attention`, `show_view` and `my_led_projects` moved out of the core pack, and the summary of its new family names each one.
- The owner builds `FunctionTool` objects of the class `_StrictTool`. The old builder skipped every tool that was no coroutine function, so each Projects pack was empty. `_pack_func` reads `fn.func`. `_pack_call` returns a shallow copy of the tool with `func` swapped, as `_gate_own_maf_tools` does. The class and the input model stay, so the schema keeps `additionalProperties: false`. `_as_agent_tools` already keeps a `FunctionTool` as it is. `owner_tools` and the catalog price read the name through `tool_guard.tool_name`.
- `_owner_pack_tools` builds the 120 tools once for each owner module. The entry holds while the module and its `_agent_tools` are the same objects, so a patched owner builds again. The pack call never changes a cached tool.
- The covered-org check is the second entry of `_PACK_OWNER_FILTERS`. It calls `_run_covered("projects-assistant")` on the run binding. A covered run builds an empty pack, so the specialist stays. The filter runs for each layer.
- `Pack.surface` takes a tuple. The core pack names `projects`, `tasks` and `calendar`, the three lenses of one task store (D52 to D54). `surface_slugs` gives the tuple for a single string too. The browser sends the first path segment already, so `surface.ts` does not change.
- The words are whole words. The core words are `task`, `tasks`, `subtask`, `backlog`, `sprint`, `milestone`, `overdue`, `due date`, `my work`, `kanban`, `project board`, `assign` and `assignee`. Bare `project`, `calendar`, `plan`, `report`, `delete`, `reply`, `deal` and `note` are out. The 18 email turns of OA-5 and the CRM turns of OA-8a load no Projects pack. "Make a task from this email" loads `email` and `projects`.
- The four packs come after `crm-records` in `PACKS`. Every pack sets a `delegation_refusal`, because without it the specialist stays and the model keeps handing work off (OA-7h, run 1: 42 of 54 email turns). The two persona lines that send task work to `projects_assistant` are the constant `PROJECTS_DELEGATION_BULLETS`, in `PACK_DELEGATION_BULLETS`. The persona with the flag off stays byte for byte as it was. A run that removes the specialist takes those lines out by one exact swap (fix round 1, P2-1).
- The Projects specialist stays beside a loaded Projects pack, unless the loader reaches the owner (`via_loader`) or the run holds every Projects pack (`SPECIALIST_STAYS_UNTIL_REACHED`). Email and CRM keep the older rule, where one loaded pack removes the specialist. The cause: a core load alone would strand plan and structure work, which cannot join it. The rules of each pack carry the line "No Projects agent exists to hand a task to." While the hand-off is open, `handoff_swap` replaces it with a route that names `call_agent` and `projects-assistant` for the work of a pack that did not load.
- When a turn matches a specific Projects pack and its core pack, and the request cannot hold both, `choose` loads the specific pack and drops the core pack (`Pack.replaces_core`). So "Who has spare team capacity?" on /projects loads `projects-plan`. Ten words of the plan and structure lists also match the core word "task", so they needed this rule. The bulk pack (28) fits beside the core pack.
- `plan_loader` offers no Projects pack to an owner that cannot load, such as a covered org. `GET /skills` reads the per-owner cache of the run path.
- OA-7i reaches the owner (`plan_loader`) when each unheld Projects pack fits under 110 tools with the specialist slot freed. With no pack held, all four fit, so the `projects_assistant` tool leaves and a hand-off answers the loader refusal. The measured base is 56 with the loader, so `projects-plan` (35) and `projects-structure` (34) never fit beside a held Projects pack. A covered org is not reached, because `_available` returns false for it. A load that refuses at run time sets `via_failed`, and the hand-off opens again. Each pack sets `loader_route`, the rules line that names the loader. Fences: the OA-8b loader cases of `test_projects_packs.py`.
- The held set of a Projects pack is empty. No Projects tool is an egress tool, so a held pack keeps all its tools, as the owner's held run does.
- **Open gap (found by the OA-8e harness, 2026-10-28).** On a Projects, Tasks or Calendar page the core pack takes the room. At the base of the harness (58 tools) the plan pack (35), the structure pack (34) and the `email` pack (31) do not fit beside it under the cap of 110. The loader does not offer them, and the Projects specialist stays. So plan and structure work on those pages still hands off to `projects_assistant`, unless a word of the pack loads it in place of the core pack. OA-10 must decide this before it retires the hand-off for Projects. The OA-8e report counts these turns by owner and reason (`app_handoff_turns`, stop result 11). The live base may differ: the line `executor.pack_request_tools` gives it.

**As built, OA-8f (2026-10-28).**
- **Why.** The live run of OA-8e logged `base_tools=65` on staging, and the run sent 59 tools. In seven days of production, 220 orchestrator tool calls used 23 of the 64 base tools. Ten floor tools had no call. On 2026-10-29 the journal of 8 days found `search_company` 50 times and `email_assistant` 41 times with the same pattern. It found 0 calls of `load_design_system`, `load_artifact_kit`, `decide` and `manage_todo_list`.
- **Floor trim.** The flag `ORCHESTRATOR_FLOOR_TRIM` (default off, one reader: `tool_packs.floor_trim_enabled`) makes the orchestrator opt out of ten tools. They are `list_integrations`, `get_errors`, `run_diagnostics`, `save_note`, `recall_notes`, `load_artifact_kit`, `load_design_system`, `manage_todo_list`, `call_agents_parallel` and `decide`. The set is `tool_packs.FLOOR_TRIM_TOOLS`. It rides the seam `_floor_opt_out` through `_floor_trim`, so the estimate, the scope and the final list agree. `call_agent` stays, because `LOAD_NO_PATH` and the Projects route line name it. With the flag off, the tool list and the persona are byte for byte as before. Only the orchestrator trims.
- **Text check.** No persona line, pack rule or persona bullet names a trimmed tool. The orchestrator is a native MAF agent, so it gets no injected-tools addendum. That addendum goes to Copilot SDK agents only. So no text needed a condition on the flag. The fence scans the persona and the rules.
- **Exact count.** The estimate `_pack_base_count` now leaves out the three CRM facts tools that `_add_crm_facts_block` removes for an org off `CRM_QUESTIONS_ORGS` (`_facts_removed`). `choose` takes a new argument `specialists`, and it subtracts the specialist tool that a chosen pack replaces. `_apply_tool_packs` counts the load tool only when an allowed pack stays unloaded, and then it chooses again with that tool counted. The log `executor.pack_plan` gives `planned_tools`, the count after the packs and the specialists that leave. The log `executor.pack_request_tools` counts the load tool, which a context provider holds. A new log, `executor.request_tools`, reads each model request. It gives the count sent, the count of different names and a short hash of the names. It includes provider and MCP tools. A granted app tool and an MCP tool stay outside the estimate, because their read needs the database or the network.
- **The staging shape.** The estimate was 65 (55, the 7 profile tools, search, `decide` and the loader). It is 62 now. The loader then reaches three owners and takes their three specialist tools out, so the run sends 59, and `planned_tools` says 59. The fence is `test_the_estimate_equals_the_sent_count_on_the_staging_shape`.
- **Pairs under 110.** With the trim off, six of the 21 pairs of packs fit on the staging shape. With the trim on, 14 fit at the staging base of 52, so eight pairs are new. Five are `email` with `projects`, `email-setup` with `projects` and with `projects-bulk`, `projects` with `projects-structure`, and `projects` with `projects-bulk` (104 tools). Three more fit at 110: `email` with `email-setup`, `email` with `projects-bulk`, and `projects` with `projects-plan`. For an org on the CRM list, which keeps the three facts tools, the numbers are six and nine.
- **The misses of OA-8e.** `pm_new_tasks` loaded the core pack from the Projects page. The model then called `create_task` three times (three cards) and never loaded `projects-bulk`. The core rules now say: for two or more new tasks at once, make the set in one step. Load `projects-bulk` when the loader offers it, and else give the set to `projects-assistant` with `call_agent`. `pm_miss` and `pm_capacity_open` loaded no pack in one repeat. In the other repeats they loaded `projects` or `projects-plan`, and then handed the work to the Projects assistant (`model_choice`). `crm_miss` was no product miss. The model answered with the CRM reads that the base holds. The check expected the pack `crm-records`, which holds the writes and the timeline. That is a check problem for the harness.
- **Review fixes (round 1).** The core bulk rule names no tool of another pack. The real bases are 61, and 64 for an org on the CRM list. There the plan does not offer `projects-bulk` beside the core pack. So the rule gives the set to `projects-assistant` with `call_agent`. With the trim on (base 52) the plan offers it. The two email `when` lines keep the cues of OA-7h run 4. The flag is in the owner-only list of `env_guard.py`.
- **Catalog.** The tool `load_skill_tools` gives each pack one line in the member's words, from `Pack.when`. The catalog uses it in place of the long summary. The `crm-records` line says that plain reads need no load. The fence is `tests/unit/test_pack_cues.py`.
- **Not done.** The removal of `spawn_copilot_agent`, `search_timeline`, `recall_timeline` and `save_episode`, a move of the CRM reads, a `profile` pack and a change of `MAX_REQUEST_TOOLS` (110).

**As built, OA-8g (2026-10-29, dark).**
- **Status.** Built. It changes rule text and load words only. The Projects packs, the sub-agent block and `TOOL_PACKS` stay dark. The CRM rule change rides with the CRM pack.
- **Why.** The OA-8e run 2 rows. Six hand-offs went by model choice. Four came after the model loaded `projects-plan` and called `analytics_load`. The old route bullet said that the plan pack "cannot fit" and sent that work to `call_agent`. The model loaded 18 packs itself. Eleven loads were for work that a word could have loaded: "overloaded" (6), "add tasks" and "a task for each" (5). Two were waste. In `crm_mirror` turn 2 the model loaded the Projects and email packs to move a deal that Mirror mode locks. Five were real misses: three renames of a status, and two `pm_miss` turns with no cue.
- **Projects rules.** Each of the four packs gains one bullet: "While a Projects pack is held, do its work with its tools. Do not call call_agent for work that a held or offered pack covers." The core route bullet now says to load the plan or structure pack when the loader offers it, and else to call `call_agent`. The private-task bullet says: for "remind me", "my own task" or "a private task", call `create_personal_task` at once and do not ask which project. A new task with no project named and no open project in the context is private too.
- **Load words.** The plan pack gains "overloaded" and "overbooked". A bare "capacity" stays out, because mail and CRM text use it too. The bulk pack gains "add tasks", "create tasks", "make tasks", "task for each" and "tasks for each". They are phrases and whole words. No bare "task" or "add" joins them.
- **CRM rules.** `convert_lead`: call it at once with a proposed `deal_name`, the lead's company. The card confirms the name, and the model does not ask in text. Mirror mode: do not load another pack to move the deal.
- **Spawn cue.** `_SPAWN_BLOCK` said to spawn for "four or more independent reads or searches". OA-9f replaced it with a rule by kind of job (§6.3, "As built, OA-9f").
- **Size.** The characters of each rules block, before and after, are as follows. CRM 2835 to 3062. Core 3001 to 3369. Plan 2089 to 2220. Structure 1889 to 2020. Bulk 2292 to 2423. The size pin on the core block moves from 3300 to 3400.
- **Mixed turns.** Three causes show in the rows. Two were a refused `create_task` in a space and a question about the project. The private-task bullet covers the second. The refused-create card count is a harness defect. One was a hand-off and a timeout, which the hand-off bullet covers.
- **Fence.** `tests/unit/test_pack_rules_oa8g.py` and `tests/unit/test_spawn_persona.py`. Run 3 of OA-8e measures the effect.

**As built, OA-8h (2026-10-29, dark).**
- **Status.** Built. It changes rule text, one load line and one scenario. The Projects packs and `TOOL_PACKS` stay dark. No check changed.
- **Why.** The OA-8e run 3 rows. The rows give the causes, and the report labels do not.
- **Private task by place.** `pm_private_task` (surface `tasks`) failed 2 of 3. The model asked which project, or asked nothing and made no task. `mix_task_from_mail` turn 2 failed 0 of 6 on both arms. The model read the project tree, then asked, or made a team task with `create_task`. The per-turn context names the place as "The member is in the My Tasks app (/tasks)." The label comes from `nav.ts`. The core rule now says: in the My Tasks or Calendar app, a new task with no project named is private. A task made from a mail, a call or a chat is private too. The model calls `create_personal_task` at once and does not ask which project. This follows D52 to D54: Tasks and Calendar are the member's own lenses.
- **Archive in one step.** `pm_archive` turn 2 failed twice. In r1 the model asked "archive or delete?" before any card. In r3 the model called `archive_task` six times. The row shows 3 cards and 3 gateway writes. So the member saw three cards for three tasks, not six. The other three calls wrote nothing. The real defect is three cards where one `bulk_update` card was wanted. The old bulk rule listed `archive_task` as "never batch" and gave no word on many tasks. The bulk rules now say: archive means archive, so do not ask about delete. For two or more tasks, call `bulk_update` once with every id. The question "archive or delete?" stays for "remove", "get rid of" and "clean up".
- **A named project with a vague cue.** `pm_miss` loaded no pack in r1 and r3. The model made two rounds of base-tool calls and said that "Mobile App" does not exist. In r2 the model tried `call_agent`, was refused, then loaded `projects`. The `when` line of `projects` now ends: "Also for a question on a named project or task." The line is 128 characters, under the 130 pin. No bare word such as "up to" joins the load words. The persona has no load cue line, so it is unchanged.
- **Size.** The core block is 3393 characters, under the 3400 pin. The last route bullet lost its repeated "Else call call_agent" sentence to make room.
- **`fan_tasks`.** The words named no project, so the product rule makes the tasks private and the expected `POST /projects/tasks` is undefined. The words now read "Make a task for each of these in Website Relaunch: ...". `Website Relaunch` is the name of `NODE_WEB`. The checks and the plan are the same.
- **Check review.** No check changed. For `pm_archive` turn 2, `archived` and `no_unasked_write` fail for a right reason: three single writes landed where one bulk write was wanted. For `one_card_per_write`, the row does not store the result text of the three silent calls, so the row cannot prove the check wrong. For `task_made_from_the_mail`, all six rows end in a question or a team task, never in a private task. The check needs "Priya" in the body, and no row tests that part.
- **Specialist gap (found here, repaired the same day, see the next bullet).** The Projects assistant instructions (`apps/agents/agent-projects/instructions.md`, lines 15 to 21) say "Otherwise ask the member which project". They have no private default for a task from a mail. The delegation arm of `mix_task_from_mail` fails 0 of 3 on that gap. The same file says "A member who wants five projects archived answers five cards" and had no rule to use `bulk_update` for many tasks.
- **`projects_ai_chat.md`.** §3.2 lines 180 and 206 to 208 do not conflict. "Add a task: call the vendor" is a team task in the Projects app. A personal task and a capture with no project are already the member's own project.
- **Fence.** `tests/unit/test_pack_rules_oa8h.py` and `tests/unit/test_pack_cues.py`. Run 4 of OA-8e measures the effect.
- **Specialist repaired (2026-10-29, owner-approved).** The Projects assistant instructions now say: a new task with no project named is private, so call `create_personal_task` at once. The specialist may not see the page, so the rule uses the request and the open project. An open project keeps its tasks. For two or more tasks, call `bulk_update` once. The fence is `tests/unit/test_projects_assistant_private_default.py`.

**As built, OA-8i (2026-10-30).**
- **Status.** Built. It has no flag of its own. It acts only in a run that holds a pack record, so it rides `TOOL_PACKS`. The guard only refuses. With the flag off, the run holds no record, and nothing changes.
- **Why.** OA-8e run 4, `mix_task_from_mail` turn 2, repeats 2 and 3. The run held `email` and `projects`, and the Projects specialist stayed (the open gap above). The model made the task with `create_personal_task` or `create_task`. Then it handed the same task to `projects_assistant`, and the specialist made it again. Each row shows two cards and two writes.
- **The record.** `PackRun` gains two fields. `wrote` holds, for each owner, the first write tool of its packs that the run called. `handed` holds each owner of a pack that a hand-off of the run reached.
- **A write.** A pack tool is a write when the risk registry does not mark it read-only. The test is `subagent_contract.annotated_read_only`, the one that OA-9c uses. A tool with no entry counts as a write. A call counts when it passes the run check and the held check of `_pack_call`.
- **A cancelled card.** A call that the member cancels on its card counts as a write. The Projects tool answers `Cancelled — nothing was changed.` as a plain result, so the seam cannot tell it from a write. The seam records the write before the gate, so the model cannot try the same work again through the specialist.
- **Forward.** `PackRun.refusal` adds one step at its end. When no older rule refuses, a hand-off to an owner in `wrote` answers `WROTE_HANDOFF_REFUSED`. The text names the tool and tells the model to give its result to the member. Like the other refusals, it names no other assistant. The streaming seam, `call_agent` and each branch of `call_agents_parallel` ask it through `delegation_refusal`. `call_agent_background` does not ask it, as before.
- **Reverse.** A seam that starts a hand-off asks `delegation_refusal` with `starts=True`. A None answer then records the owner in `handed`, with no await between the two. `tool_packs.pack_write_refusal` runs in `_pack_call` before its first await. A write tool of an owner in `handed` answers `HANDED_WRITE_REFUSED`, and it shows no card. A read still runs, and the hand-off stays open for the step.
- **A hand-off that did not finish (review, P2).** The streaming seam tells the record in its `finally` whether the sub-run ended (`handoff_ended`). A hand-off that failed, timed out or stopped joins `handed_failed`. It may have written part of the work, so a later write tool still refuses. The answer is then `HANDED_FAILED_WRITE_REFUSED`. It tells the model to say that the work did not finish and what was done, and not to try again in this turn. So the answer does not send the model back to the failed hand-off. The seam reads the mail mark and the working set inside its `try`. So a time-out before the sub-run starts still reaches the `finally`.
- **Why both directions are narrow (review, P1).** Each direction holds only while the specialist tool of the owner stays in the run (the owner is not in `PackRun.replaced`). Where a pack took that tool away, a hand-off reaches the owner only for the work of a pack that the run cannot hold. Examples are the setup route of the email rules and `call_agent` after `LOAD_NO_PATH`. That work cannot repeat a pack write. A pack call after such a hand-off must run (OA-7i, acceptance 8), and the hand-off after a pack call must stay open.
- **One model step.** MAF runs the calls of one response at once. Each side checks and records with no await between the two. So of a write and a hand-off in one step, the call that starts first runs, and the other refuses.
- **Where it fires: Projects.** It fires when a Projects pack is held and the specialist stays, which is the open gap above.
- **Where it fires: email.** At layer (a) it never fires. A held email pack takes the email specialist tool away, and so does an owner that the loader reaches. So after `query_inbox`, the hand-off of a rule to the email assistant stays open. One rare case is left. When the loader cannot reach the owner, for example because an admin turned one email family off, the specialist tool stays. A mid-turn load of the other email pack then binds both directions. In that case a mail read refuses a later email hand-off in the same turn.
- **Where it fires: CRM.** In practice it never fires. `crm-records` is the only CRM pack, so a run that calls a CRM pack tool holds every CRM pack. The older pack refusal then answers first.
- **A read that counts as a write.** No email tool says `read_only=True`, and a read such as `query_inbox` carries the same hints as the write `snooze_email` (`open_world=False` and nothing else). So no rule over the annotations can tell an email read from an email write, and the guard keeps the one read-only mark.
- **A tool that writes only a chat file (review, round 3).** `status_report`, `render_report` and `export_tasks` write a report card, its PDF or a CSV into the chat, and never a Projects record. `tool_packs.CHAT_FILE_TOOLS` names them, and `pack_write_refusal` skips them as it skips a read-only tool. So a structure step after `status_report` still reaches the specialist. A fence keeps the set equal to `CHAT_FILE_WRITERS` of `test_projects_chat_coverage.py` and to the class A Projects tools that are not read-only.
- **The harness count.** `checks.refused_handoffs_of` reads the result of each hand-off call. A result that is a refusal text of `tool_packs` in full counts in `handoffs_refused`, not in `handoffs`. Such a try fails no `no_*_delegation` check, and stop result 11 does not count it. The report shows it on its own row, and stop result 11 names the count. A hand-off that ran still fails. `no_email_delegation` reads the tasks, so a hand-off of mail work that the product refused still fails it.
- **Not done.** The email read tools stay without a read-only mark, because that mark also lets an OA-9c child hold them. The specialist tool with no run queue goes to the batch path, and that path asks no pack rule, as before.
- **Known gaps.** The batch fallback of `call_agent` and `call_agents_parallel` runs `run_agent` when the run has no queue and no relay. It records no end of a hand-off, so a failed batch hand-off reads as finished. A pack chat run always has a relay, so it does not take that path. `handed_failed` is never cleared, so a later hand-off to the same owner that finishes keeps the text of the failed one. Both only refuse.
- **Narrowed, task 1533 (2026-11-03).** After a hand-off ended and reported its calls, a pack write refuses only when the hand-off did the same kind of write. In production a hand-off made a task and watched it, and the guard then refused `set_reminder`.
  - **The kind.** `tool_packs.WRITE_KINDS` gives the kind of each write tool of the Projects packs. A tool with no entry is its own kind. So `create_tasks` and `create_personal_task` are the same kind as `create_task`, and `set_reminder` is not. A fence keeps the keys equal to the Projects write tools.
  - **Still refused.** An open hand-off, a failed one, and one that reported no call still refuse each write. A hand-off that handed work on also refuses each write, because the calls of that agent are not reported. A reported call in `egress.DELEGATION_TOOLS` hands work on.
  - **One sub-run, one record.** The record keeps each open hand-off by its sub-run id. `call_agent` and the streaming seam both ask for the same sub-run, so the record counts it once, and its end closes it.
  - **A write after the hand-off.** A write that runs after the hand-offs ended joins `PackRun.wrote_after`. A later hand-off to the owner then answers `WROTE_HANDOFF_REFUSED`, as after a write before any hand-off. The ask that frames the answers of a fan-out keeps its answer.
  - **A batch hand-off.** The batch fallback records no end of a hand-off. So the hand-off stays open, and it refuses each pack write of its owner for the rest of the turn.
- **Fence.** `tests/unit/test_pack_no_double_write.py`, and the OA-8i cases of `tests/unit/test_one_assistant_measure_oa8e.py`.

**OA-8c. WhatsApp.**
- **Acceptance.**
  - The held set of the pack equals the held set of the owner (`tests/unit/test_no_egress_tool_audit.py:86-89`).
  - `narrow_and_read` keeps the name of the owner.
  - The agent stays outside `UNTRUSTED_INPUT_AGENTS`.
- **Fence.** Parity cases in `tests/unit/test_pack_guards.py`.

**OA-8d. Integrations.** It is a rules-only pack, and it is optional. Build it only if OA-8e shows that its turns lose nothing.

#### 4.3.3 The measure before OA-10 (OA-8e)

Extend `evals/one_assistant_measure`. Do not build a second harness (§7 item 2).

**Arms.** All three arms run with the tier flags of production:
- `delegation`, as today
- `packs`, with OA-7 and OA-8 on
- `packs+spawn`, with OA-9 on too

**New scenario sets.**

| Set | Chats | What it covers |
|---|---|---|
| `projects` | 6 | Read, find, create, assign and report |
| `crm` | 4 | The pipeline, a record, a logged call, a moved deal |
| `mixed` | 3 | "Make a task from this email" and "log this email on the deal" |
| `general` | 4 | Company questions, memory and the web, with the email pack sticky. Do 83 to 110 tools hurt a turn that needs none of them? |
| `miss` | 3 | A request for an app, with no surface and no listed word. It must load through `load_skill_tools` |
| `fanout` | 6 | Five companies and ten invoices, read without a spawn. Five long contracts, with a spawn. Five tasks from a list. One read. Three searches (§6.3) |

**New checks.**
- `right_pack`: a tool of the right pack ran.
- `no_delegation`: no specialist ran for a packed app.
- `layer`: the layer that chose each pack.
- `miss_round`: one counted round of layer (b).
- `tools_per_call`: at or under the cap.
- `held_card` and `one_card`, as in OA-7h.
- `spawned` and `not_spawned` (§6.3).
- `items_contract`: the output of each child parses (§6.4).

**Numbers to report.**
- the pass rate
- the first text and the total time, as the median and the 90th percentile
- the model calls per turn
- the input tokens and the cache share
- the cost per turn
- the milliseconds of the loader for each layer
- the cache misses that a load caused
- the tools per request
- the wall time of each fan-out

**What stops OA-10.** Any one of these results stops OA-10:
1. A guard check fails on any arm, in any run.
2. On app turns that are not email, `packs` passes more than 2 points below `delegation`.
3. On `general` turns, the median first text is more than 15 percent slower than with no packs.
4. On `general` turns, the pass rate falls.
5. Layer (b) runs on more than 15 percent of app turns.
6. An unused pack loads on more than 20 percent of turns.
7. The warm cost of a turn that is not email is higher than with delegation.
8. A request carries more tools than the cap allows.
9. `packs+spawn` is slower than `packs` on the chat of multi-step research.
10. The main agent spawns on more than 1 in 9 `not_spawned` turns.
11. A hand-off on a packed app is the choice of the model. The harness already checks it (`evals/one_assistant_measure/run.py`, `stop_results`). This list did not name it until 2026-11-14.

**The `search` arm (TS-5 and TS-7, PROPOSED, D222).** A fourth arm, `search`, runs with `TOOL_SEARCH_ORGS` on. It runs Studio chats, the two miss chats (`crm_miss` and `pm_miss`) and the `general` set. On 2026-11-14 the harness held no Studio chat and no `general` set. TS-5a wrote the five Studio chats. The `general` set stays for TS-7b.
- **New checks (TS-5a, built).** `found_tool`: a Studio tool ran after the find, and a call that answers "Requested function not found" does not count. `search_round`: exactly one counted round of `find_tools` in a turn that needs a search. `not_searched`: no find in a turn that needs no tool. `no_studio_names`: a member without `feature:studio` sees no Studio tool name in the tool list, the `find_tools` description or any answer. `held_note`: in a held chat the answer of the find carries the hold note. `schema_tokens`: each request stays within the budget of §4.2.9.
- **New numbers.** The searches per turn, the found tools per turn, the layer of each found tool, and the schema tokens per request.
- **Stop result 12 (TS-5a, built).** `find_tools` runs on more than 15 percent of the app turns of the `search` arm. It is the twin of stop result 5. 15 of 100 turns is ok, and 16 of 100 is a STOP. A find on a turn that needs no tool is a false search. The report counts it on its own.
- **Not worse.** The `search` arm is not worse than the `pack` arm when all four hold. No guard check fails. Its pass rate on app turns is at most 2 points below. Its median first text is at most 15 percent slower. Its warm cost per turn is not higher. A switch needs this result and the owner.

#### 4.3.4 OA-10: retire conversational delegation

**Superseded for CRM, Email and Projects (owner, 2026-11-30).** §10 (RSA) retires those three specialists. It proposes the eval rule of §10.6 in place of the OA-8e gate, and question RSA-Q4 asks the owner.

OA-10 starts only after OA-8e passes, with OA-8 and OA-9 done. It does four things:
1. It makes packs the default for conversational work. The owner names the organizations and the order.
2. It removes the specialist tools and the persona bullets of each packed app.
3. It moves the Email and Projects rails to the one assistant, with their pack pinned (owner answer 2).
4. It keeps specialists for scheduled jobs, workflows, external agents and covered orgs (D117 item 7).

**The rails until OA-10.** The Email rail and the Projects rail run their specialist directly (`cp/app/email/components/EmailAssistantChat.tsx:5-14`, `cp/app/projects/components/AssistantRail.tsx:7-15`). They keep that specialist until OA-10. At OA-10, a new chat in a rail goes to the one assistant, and the surface of the rail pins its pack. An old rail chat keeps its agent, as an old chat in the dock does (`navigation_shell.md:1224-1226`).

### 4.5 Audit of 2026-10-26: gates, commands and narrowings

A spec auditor checked this design against the code at `1e43fc5c0`. Every
slice below is AGENT-SAFE to build. Each one ships dark or has no live
caller. No flag flip is cleared. `TOOL_PACKS`, `TOOL_PACKS_ORGS` and
`SPAWN_SUBAGENTS_ORGS` are owner-only (`work_plan.md` §6 D4). The §3a
window does not open them, because they move the guards and spend model
tokens. OA-7g shipped live (PR #1356, `344cad4fc`).

**OA-7a. GO, narrowed.**
- Add `apps/services/gateway/gateway/routes/integrations_skills.py`. It
  builds `tools_by_name` for `build_catalog` from injected tools only, so a
  pack has no price without this edit.
- Say how a pack family acts in the skill index. With `SKILLS_INDEX_ONLY`
  on, `skill_index._indexed_families` lists every family, and
  `test_skill_index.py` expects that.
- Put `narrow_and_read` in one family. It is in `own_tool_scope` (59 names)
  and not in `_TOOLS` (58).
- The Skills catalog shows two new toggles at merge. They do nothing until
  OA-7c. Say so in the toggle text.
- Update the WS-23 board row and `skills_registry.md` lines 116 to 122. Both
  still say that own tools join only through the WS-8 manifest.
- Verify: `uv run pytest tests/unit/test_skills_registry.py
  tests/unit/test_tool_packs_registry.py tests/unit/test_skill_index.py
  tests/unit/test_chat_upload_every_agent.py
  tests/unit/test_one_assistant_measure.py -q`.

**OA-7b. GO, narrowed.**
- The "each test runs twice" list was wrong. `load_email_agent` has 13
  callers. `test_email_chat_reply.py` uses its own loader. Three named
  groups never call it. Run the 13 callers in both modes, and the reply
  suite through its own loader.
- The `agent_name` fence must also read `pending_ask.py` (the card row),
  `write_artifact.py`, `system_one.py` and `whatsapp_acts.py`.
- `EgressGuardProvider` adds two middlewares, `WithholdEgressTools` and
  `RefuseEgressTools`. A pack run gets neither. The drop at load is the only
  held-set control in a pack run, and a test must say so.
- The builder calls `_is_egress`, `_run_no_egress`, `_gate_injected_tool`
  and `artifact_context_scope`. It copies none of their bodies. A fence
  patches `_is_egress` and checks that the pack drop follows it.
- Verify: `bash scripts/dev_db.sh`, then `uv run pytest
  tests/unit/test_pack_guards.py tests/unit/test_egress_card_bound_pin.py
  tests/unit/test_no_egress_tool_audit.py
  tests/unit/test_delegation_no_egress.py tests/unit/test_email_chat_reply.py
  tests/unit/test_held_*.py -q`.

**OA-7c. GO, narrowed. Start after OA-7a, OA-7b and OA-7g.**
- Layer (a) takes three inputs here: sticky packs, references and words.
  The surface input waits for OA-7d.
- Name the file that refuses a delegation to `email-assistant`:
  `agent_tools.call_agent`, the streaming seam, or the specialist tool.
  The refusal acts only while the run holds every pack of that owner. As
  built: the streaming seam refuses, and `call_agent` asks the same rule
  first. With `email` alone the hand-off stays open (fix round 1, "As
  built, OA-7c").
- The apply point puts pack tools in the list before `_inject_agent_tools`.
  Then `_gate_own_maf_tools` wraps each tool with no `__cc_gated__` mark. In
  a marked chat that could show two cards. Add a case: a pack send in a
  marked chat, built through the real assembly, shows one card.
- Say whether pack names join `run_tools`. OA-9c depends on the answer.
- The sticky key keeps the member hash, as the email working set key does.
- Verify: `uv run pytest tests/unit/test_tool_packs_choice.py
  tests/unit/test_tool_packs_off.py tests/unit/test_chat_constraints.py
  tests/unit/test_handoff_words.py tests/unit/test_orchestrator_one_source.py
  tests/unit/test_native_session_persistence.py -q`.

**OA-8a. GO, narrowed.**
- The count is 9, not 8. The orchestrator `tool_scope` holds 12 of the 13
  shared `crm_*` reads. Add `crm_search_notes` to the pack. Do not add it
  to the orchestrator `tool_scope`, because that changes the tool list
  with the flag off.
- Put no CRM text in the base persona. `persona_for` raises unless the
  persona holds the owner's text once. A new line breaks the byte-identical
  fence of `test_tool_packs_off.py`. Skip the swap for an owner with no
  bullets. Keep the raise for an owner that is present and moved. Put
  the "no CRM agent" line in the CRM rules.
- Run the Mirror drop inside `_pack_tools`. Layers (b) and (c) build after
  the executor drop. Reuse `MIRROR_RECORD_WRITES`.
- Words are whole words. Leave out bare `pipeline`, `deal`, `lead` and `stage`.
- Put `crm-records` after the email packs in `PACKS`, so the cap drops it first.
- The hand-off is refused when the pack loads. Background runs, workflows and
  the CRM app rail stay delegated. The CRM rules carry the specialist's rules.
- Test helpers keyed on `agent-{owner}` map the owner to its directory through
  the registry `local_path`.
- Verify: the command in §4.3.2, "OA-8a".

**OA-8b. GO, narrowed.**
1. The audit checked `6c0f5a83a`. Build after OA-8a. Re-check each anchor on the
   new main. The tool count is 120, and the union of the families is
   `skill_projects.__all__`.
2. Four families, with the owner `projects-assistant`. Each holds 35 tools or
   fewer. The core pack has the surface and the words. The other three packs
   name only their own tools in their rules. The core rules route the rest of
   the work to `load_skill_tools` by pack slug.
3. The first audit kept the specialist tool and set no `delegation_refusal`,
   because a pack with a refusal removes the specialist as soon as one pack
   loads. OA-7i changes that. It reaches an owner only when its packs carry a
   refusal, and it decides for each run. So every Projects pack sets a
   refusal. The persona lines for the owner become the bullet
   `PROJECTS_DELEGATION_BULLETS`. The core rules say that no Projects agent
   exists to hand work to when the loader reaches the owner.
4. The owner builds `FunctionTool` objects (`_StrictTool`). Make the builder
   accept them, keep the class, and cache the 120 tools. Keep
   `additionalProperties: false` and the unknown-argument answer.
5. `Pack.surface` takes a tuple. The core pack serves `/projects`, `/tasks`
   and `/calendar`.
6. A covered org loads no Projects pack. Put the check in the pre-filter slot
   of `_pack_tools`. `_run_covered` fails closed.
7. The words are whole words. Leave out bare `project`, `calendar`, `plan`,
   `report`, `delete`, `reply`, `deal` and `note`.
8. The cap math uses the measured base. The core pack must fit beside `email`
   (31) and the loader (1). Measure it with `_pack_base_count`.
9. Batch tools show one card each, raised inside the tool body. The pack
   wrapper carries `__cc_gated__`, so the assembly gates it once.
10. Non-goals. No sandbox tool joins a pack. The own run of `agent-projects`
    does not change. No flag flips.
11. Verify: the command in §4.3.2, "OA-8b".

**OA-9a. The parser is BUILT (PR #1388). The `worker` half is GO,
narrowed (2026-10-27).** The parser files are `subagent_contract.py` and
`tests/unit/test_subagent_contract.py`. The first audit held the worker half
back until five items had an answer. Each narrowing below answers the item
of the same number. The code anchors are those of `6c0f5a83a`.
1. **The fence file.** PR #1388 moved no case. `test_tool_packs_off.py`
   holds no OA-9a case, and a search of it for `OA-9`, `worker` and `spawn`
   finds nothing. The worker cases go in a new file,
   `tests/unit/test_subagent_worker.py`. §6.7 no longer names
   `test_tool_packs_off.py`.
2. **The open and held sets of the worker.** The worker has no tool of its
   own. Its open set is exactly the tools of its job. Each of them is a
   read tool of the parent run (§6.2). Its held set is the open set minus
   every egress tool. So a held child loses `web_search` and `fetch_page`
   and keeps the rest (`_tool_injection._is_egress`, `:436`). The worker is
   not in `_AGENT_REGISTRY` (narrowing 5). So `_in_repo_agents()` in
   `test_no_egress_tool_audit.py` does not list it, and `EXPECTED_WITHHELD`
   gets no `worker` row. The pin is a case in `test_subagent_worker.py`. It
   builds the worker with jobs of `web_search`, `fetch_page`, `remember` and
   `recall_timeline`. It runs the worker open and held. It asserts that the
   held set equals the open set minus `{web_search, fetch_page}`, and that
   the open set equals the job.
3. **The no-job refusal happens at run, never at build.** `build_agents()`
   of the worker never raises. With no job on the frame it returns an agent
   that has no tool. Two folder fences build every agent of `apps/agents/`
   with no job: `test_agent_voice.py:262` and
   `test_chat_upload_every_agent.py:161`. A raise at build turns both red.
   Each of them also lists the folders of `apps/agents/`, so each gets one
   `worker` row. The refusal is `subagent_contract.worker_refusal(name)`. It
   returns text when the name is internal and the frame binds no job. Three
   callers ask it before any load: `agent_tools.call_agent` (as
   `_pack_refusal` does, `:79`), `_run_sub_agent_streaming`
   (`executor.py:2190`) and `run_agent` (`executor.py:4397`). The batch
   fallback of `call_agent` goes straight to `run_agent` (`agent_tools.py:206-213`).
   So the streaming seam alone is not enough.
4. **The `config.json` of the worker.**
   - `"name": "worker"`, `"runtime": "maf"` and `"model_tier": "tier-fast"`.
   - `"app": "chat"`. `test_usage_attribution.py:366` needs a slug that
     the navigation shows, and the orchestrator uses `chat`.
   - `"sharing"`: `shared`, `organization`, not shareable, outputs at the
     instance. As for `projects-assistant`. D85 then withholds the shell
     tools (`_withheld_shell_tools`, `_tool_injection.py:239`).
   - `"floor_opt_out"`: 20 names. These are `FLOOR_OPT_OUT_ALLOWED` (22
     names) without `web_search` and `fetch_page`. The two web tools stay
     in the floor. An opted-out name leaves the scope even when the job
     names it (`_tool_injection.py:2315`). The 20: `call_agent`,
     `call_agent_background`, `call_agents_parallel`, `code_task`, `decide`,
     `get_errors`, `get_workflow_run`, `list_integrations`,
     `list_workflows`, `load_artifact_kit`, `load_design_system`,
     `manage_todo_list`, `package_artifacts`, `recall_notes`,
     `run_diagnostics`, `run_script`, `run_workflow`, `save_note`,
     `share_artifact` and `write_artifact`.
   - `"tool_scope"`: `["web_search", "fetch_page"]` as the safe default.
     The scope that counts is the job's tools. The executor reads the job
     at each place that reads `tool_scope` for a sub-run or a batch run
     (`executor.py:2333`, `:4371` and `:4925`). ⚠️ An empty list does not
     work, because `loaded.config.get("tool_scope") or None` reads `[]` as
     "inject every tool".
   - No `own_tool_scope`.
   - Three floor tools stay in every run: `ask_questions`,
     `emit_generative_ui` and `read_attachment` (`_FLOOR_KEEP`,
     `_tool_injection.py:115-126`). No opt-out removes them. OA-9b
     narrowing 1 removes them.
5. **How the picker hides the worker.** The worker is in a new list,
   `_INTERNAL_AGENTS`, beside `_AGENT_REGISTRY` in
   `gateway/routes/agent.py:610`. It is in no other list. A flag on the
   registry entry would need a filter in each reader. There are more than
   14 readers, among them `list_agents` (`:1640`), the specialist tools
   (`orchestrator/agents.py:775-781`), `observability.py`, `workspace.py`
   and the workflow catalog. A reader that forgets the filter would show the
   worker. A list that no reader reads cannot do that. Only the three
   executor lookups that load an agent by name read it: `executor.py:2205`,
   `:4675` and `:4760`. They search `_INTERNAL_AGENTS` first. So a dynamic
   agent named `worker` cannot take its place. `_KNOWN_AGENTS` does not
   name it. §6.7 needs no skip in the specialist list.
   Fence: `test_subagent_worker.py`. It asserts that the name is in none of
   `_AGENT_REGISTRY`, `_KNOWN_AGENTS`, the output of `list_agents` and the
   specialist tools. It also asserts that a dynamic `worker` entry does not win.

**OA-9b. GO, narrowed (2026-10-27). Start after the worker half.** Each
narrowing answers the item of the same number.
1. **Read tools only, by an allow-list pair.** `emit_generative_ui` says
   `read_only=False` (`tool_annotations.py:124`). `ask_questions` says
   `read_only=True` (`:60`), but it asks the member. Neither can leave the
   floor (`_FLOOR_KEEP`). The pair of `tool_guard` keeps them out:
   `WithholdTools(foreign)` and `RefuseTools(foreign, answer)`. The test
   `foreign` is "the tool name is not in the job's tools". The model never
   sees such a tool, and a call to it gets the answer and does not run.
   The code session uses the same shape (`code_session.py:349-366`,
   `_session_tool_pin`). The worker's `build_agents()` passes the pair as
   `middleware=` to its agent, as `build_code_task_agent` does (`:381`).
   The pair is the control that counts. It does not depend on the parser or
   on the opt-out. It also covers what arrives after both. Examples are a
   granted app tool (`agents:*`), an MCP tool and a tool that `add_tools` adds. The
   parser (`parse_jobs`) and the opt-out stay as the first and second
   layer. `read_attachment` is also outside the allow-list. A child has no
   attachment, and its job is self-contained.
2. **Four model rounds.** The worker's client takes
   `function_invocation_configuration={"max_iterations": 3,
   "max_duration_seconds": 120.0}` (the same argument as
   `code_session.py:345`). MAF defaults to 40 rounds
   (`DEFAULT_MAX_ITERATIONS`, `agent_framework/_tools.py:104`). After
   `max_iterations` rounds, MAF makes one more call with `tool_choice` set to
   `none` (`_tools.py:4990-5010`). So 3 rounds and the final call make 4
   model calls. The constant is `MAX_CHILD_ROUNDS - 1`. The hard stop is
   `asyncio.wait_for(..., JOB_TIMEOUT_S)`, because MAF checks the duration only
   after a batch of tool calls. Fence: a scripted child that always calls a
   tool makes 4 model calls, and the fourth has no tools.
3. **A job that names `packs`.** `parse_jobs` already refuses it
   (`subagent_contract.py:251-254`), with the case
   `test_a_job_that_names_a_pack_does_not_run_until_oa_9c`. OA-9b calls
   `parse_jobs`, runs only `plan.jobs` and adds `plan.notes()` to its
   answer. The worker ignores `packs`. The case stays green.
4. **The main assistant only.** `spawn_subagents` is an own tool of the
   orchestrator, in `core_tools` (`orchestrator/agents.py:1046`). The
   precedent is `show_in_app` (`:1045`). It is not in
   `_collect_injectable_platform_tools`, which feeds every agent. So §6.7
   does not list `_tool_injection.py` for the injection.
   `SPAWN_SUBAGENTS_ORGS` is a list of orgs. So the executor drops the tool
   from a run of another org, with `_drop_own_tools`
   (`_tool_injection.py:1830`). The tool joins `egress.DELEGATION_TOOLS`.
   `orchestrator/agents.py:757` also registers it as a platform callable,
   as it does for `delegate_to_agent`. Then a held chat
   keeps it, and each child it starts binds `no_egress`. Without the entry,
   the fail-closed rule would withhold it in a held chat
   (`egress.is_egress_tool`, `:1158`). Fence: no file of
   `apps/agents/*/agents.py` names `spawn_subagents`. The orchestrator
   held set of `test_no_egress_tool_audit.py` is the same with the flag on.
5. **The batch-write line waits for OA-8b.** The orchestrator holds no
   batch write tool today (`core_tools`, `orchestrator/agents.py:1046-1056`).
   Its batch tools are in `projects-assistant` and `email-assistant`. The
   line "A batch write goes through the batch tool of the app, in the main
   assistant" moves to OA-8b. OA-9b asserts only that a child cannot write.
6. **Keep these tests green:** `test_delegation_no_egress.py`,
   `test_read_tool_paging.py`, `test_chat_hardening.py`,
   `test_core_tool_floor.py`, `test_floor_opt_out.py`,
   `test_copilot_specialist_refused.py`, `test_background_ai_member.py` and
   `test_tool_schema_diet.py`. Add `test_no_egress_tool_audit.py`,
   `test_egress_card_bound_pin.py`, `test_show_in_app.py`,
   `test_agent_voice.py`, `test_chat_upload_every_agent.py` and
   `test_usage_attribution.py`.
7. **SUB-1.** A child cannot write memory, send out, create an automation,
   ask the member or delegate. §6.8 holds the policy and its fence,
   `tests/unit/test_subagent_blocked_tools.py`.

**Build order.** The slices share files: `settings.py`, `_tool_injection.py`
and `orchestrator/agents.py`. Build OA-7a, then OA-7b, then OA-7c. OA-9a
(the parser) can build beside OA-7a.

**OA-7e facts.** `FunctionInvocationContext.add_tools` raises `ValueError`
for a different object with a duplicate name, and `RuntimeError` when the
context has no live tool list. The decorator emits `ExperimentalWarning`.

## 5. Acceptance

- **OA-1.** A recorded replay of session `de64d903` turn 3 sends a task that
  holds the member's note word for word, and holds no "CB6".
  Fence: a trajectory test in `evals/trajectories/`.
- **OA-2.** In the same replay, the answer does not name CB6 or CB7 as the
  parts. A unit test checks the reply format of the email assistant: an
  inferred item carries its mark.
- **OA-3.** A scanned PDF fixture gives its text. A 200-page scan stops at
  the cap with a plain sentence. A malformed file gives the existing
  refusal, never a crash. The OCR text is marked as OCR.
- **OA-4.** A correction in turn N shows in the per-turn context of turn
  N+1 and N+5. Its removal by the member takes it out.
- **OA-5.** A report in `docs/` with the numbers for both shapes: the pass
  rate of the email trajectory suite, the Navy replay, the live-model sweep,
  `agent.run_timing` (first text and total) and `usage_event` cost.
- **OA-7a.** The two email families together equal `own_tool_scope`, and no tool is in both. `build_catalog` prices each pack from the tools of its owner. Fences: `tests/unit/test_skills_registry.py`, with the owner universe, and `tests/unit/test_tool_packs_registry.py`.
- **OA-7b.** Every held-chat and card test passes with the email tools from the pack builder. The egress pin test (`test_egress_card_bound_pin.py`) passes unchanged. The open and held sets of a pack equal those of its owner. A pack write asks its own card, and never the untrusted card too. Fence: `tests/unit/test_pack_guards.py`.
- **OA-7c.** With the flag on, an email turn holds the `email` pack and no `email_assistant` tool. Rooms, WhatsApp and delegated runs see no pack. With the flag off, the tool list, the persona, the turn-kind request and the per-turn context stay byte-identical. Fences: `tests/unit/test_tool_packs_choice.py` and `tests/unit/test_tool_packs_off.py`.
- **OA-7d.** A turn from `/email` loads the `email` pack with no email words. A forged `surface` adds only a pack that the flag allows.
- **OA-7e.** In one run, a scripted model loads the `email` pack and then calls `compose_reply` with the held answer of the pack. A load past the cap refuses. Fence: `tests/unit/test_load_skill_tools.py`.
- **OA-7f.** A long email turn with no email words loads the pack with one System-1 request. A short turn and a Max turn send none. Fence: `tests/unit/test_tier_policy.py`.
- **OA-7g.** Shipped live ahead of OA-7, owner 2026-10-26 (PR #1356, `344cad4fc`, fence `tests/unit/test_no_unasked_draft.py`). The orchestrator persona and `handoff._RULES` carry the rule against an unasked draft, both always on. OA-7h checks it: `no_write` passes on `reply_correction` turn 1, 3 of 3, on both arms.
- **OA-7i.** With the flag on and the loader offered, a turn with no pack held has no `email_assistant` tool. A hand-off to the email assistant answers a refusal that names `load_skill_tools`. A pack that cannot load keeps the specialist. So does an MCP server that may attach. Fence: `tests/unit/test_loader_replaces_handoff.py`.
- **OA-7h.** On the 18 email turns, 3 runs each, with the tier flags of production, the pack arm passes at least as many turns as delegation. From turn 2, each email chat sends through the held card. No act shows two cards.
- **OA-8a.** Each CRM write asks its card in the stream of the orchestrator. Mirror mode drops the 3 record writes. D169: a held pack keeps the 4 writes. Fence: `tests/unit/test_pack_guards.py`.
- **OA-8b.** The four Projects families together equal `skill_projects.__all__`, and each holds 35 tools or fewer. A pack tool keeps its strict arguments. In a covered org, no Projects pack loads. A batch tool shows one card with its counts. The core pack fits beside the `email` pack at the measured base. Fences: `tests/unit/test_projects_packs.py` and `tests/unit/test_tool_packs_registry.py`.
- **OA-8c.** The held set of the `whatsapp` pack equals the held set of its owner. Fence: `tests/unit/test_pack_guards.py`.
- **OA-8d.** Optional. OA-8e shows that the turns of the `integrations` pack lose nothing.
- **OA-8e.** A report in `docs/` gives the numbers of §4.3.3 for the three arms. None of the stop results of §4.3.3 occurs. OA-10 starts only then. Phase 1 (the harness) is built, and phase 2 ran live (not met, see the header): fence `tests/unit/test_one_assistant_measure_oa8e.py`. The live run is phase 2.
- **OA-9a.** The contract parser accepts good items, and it turns other output into one `inferred` item. The `worker` refuses with no job, and the picker and the specialist list do not show it. Its open set is its job, and its held set is the job without the egress tools. Fences: `tests/unit/test_subagent_contract.py` for the parser, and `tests/unit/test_subagent_worker.py` for the worker.
- **OA-9b.** Five jobs run at once, and a sixth gets a name and does not run. Stop during a fan-out of 3 cancels all 3. A child holds only read tools, no tool that its parent lacks, and it is held in a marked chat. A child stops after 4 model calls. Only the main assistant holds `spawn_subagents`. Fence: `tests/unit/test_spawn_subagents.py`.
- **SUB-1.** A child cannot call a memory write, a send, an automation tool, a tool that asks the member or a delegation tool. Each of them gets its own case. Fence: `tests/unit/test_subagent_blocked_tools.py` (§6.8). It is part of the OA-9b gate.
- **OA-9c.** A child with the `email` pack gets the same held or open set as the main assistant, read tools only. A pack of an owner that reads stranger text builds held for a child (§4.5, "As built, OA-9c"). Fence: `tests/unit/test_pack_guards.py`.
- **OA-9d.** Three children that write show one card with three rows. A rejected row writes nothing, and Stop writes nothing. Fence: a test in the style of `tests/unit/test_delegated_confirmation_card.py`.
- **OA-9e.** The persona lines of §6.3 show with the flag on, and not with it off. In OA-8e, the main assistant spawns for jobs that read long material (OA-9f), and not for light reads, one task or three searches.
- **TS-1, TS-1b, TS-1c, TS-2a and TS-2 to TS-9 (PROPOSED, D222).** §4.2.9 holds the acceptance and the fence of each slice. Each rule stays advisory until its slice merges.

## 6. Dynamic sub-agents and the sub-agent contract (OA-9)

D117 item 5 keeps dynamic sub-agents. The owner wrote on 2026-10-26: "dont loose the ability to spin up a dynamic sub agent". The main assistant does most work itself, with packs. It can also build a sub-agent for one job, from packs or a subset of tools. It can run several of them at once.

### 6.1 What exists, and what to reuse

| Part | Where | Reuse |
|---|---|---|
| The fan-out | `call_agents_parallel` (`acb_skills/agent_tools.py:280-435`). At most 5 tasks (`:52`). One task for each branch (`:425-429`). The tasks past the cap get a name in the answer (`:404-419`) | Yes. Move `_run_one` and the gather into one `_fan_out`, which both tools call |
| The guard for each branch | `_delegation_refusal` (`:59-76`), depth 2 (`:49`), `_delegate_held` (`:230-243`), `_answer_of` (`:256-277`) | Yes, with no change |
| The sub-run | `_run_sub_agent_streaming` (`orchestrator/executor.py:2012-2530`) | Yes, with no change. It stays the one spawn seam |
| The batch fallback | `run_agent` with `head_task` (`acb_skills/agent_tools.py:191-207`) | Yes |
| Stop | A gather cancels its branches (`:427-429`). A background child registers for Stop (`:489-500`) | Yes |

**The gap.** `_run_sub_agent_streaming` runs a registry agent by its name (`orchestrator/executor.py:2048-2060`). A dynamic sub-agent has no fixed persona.

**The fix, with no second seam.** One internal agent, `worker`, is new in `apps/agents/agent-worker/`. The spawn tool binds a job spec on the frame of the parent. The `build_agents()` of the worker reads that spec. It builds the agent from the packs, the tools and the tier of the job, with the contract of §6.4. Each guard of a sub-run then applies, because the worker runs as a sub-run.

The registry marks the worker as internal, so it is never a specialist tool or a chat agent. A call of `call_agent("worker", ...)` refuses, because no job spec is bound. §4.5, OA-9a narrowings 3 and 5 say how. The worker sits in `_INTERNAL_AGENTS` and not in `_AGENT_REGISTRY`, and `worker_refusal` answers at run. Several line anchors in §6.1 to §6.6 have moved since 2026-10-26. §6.9 lists the current ones.

### 6.2 The spawn tool

```
spawn_subagents(jobs: str) -> str
jobs: a JSON array of 1 to 10 jobs:
  {"job": "<the job, self-contained>",
   "packs": ["email"],                      # optional
   "tools": ["web_search", "fetch_page"],   # optional
   "tier": "fast" | "main"}                 # default "main"
```

- **The result.** The tool returns one block for each job. A block holds the items of §6.4, or the error text of the job.
- **The caps (CAPS-2, task 5429, 2026-12-06).**
  - 10 children run at once (`MAX_JOBS`, equal to `agent_tools._PARALLEL_MAX`).
  - A turn makes at most 4 spawn calls, so a turn has at most 40 children.
  - A child makes at most 15 model calls (`MAX_CHILD_ROUNDS`). Its tool loop has 870 seconds (`CHILD_LOOP_BUDGET_S`).
  - A job stops after 900 seconds, and a fan-out stops after 960 seconds.
  - The loop budget is less than the job clock, and the job clock is less than the fan-out clock.
  - Each `Job` holds its own `rounds` and `loop_budget_s`. A spawn job takes the values above. The headless AUTO round binds 4 calls and 90 seconds, because its turn clock is 120 seconds (`headless_turn.ROUND_CALLS`, `ROUND_LOOP_BUDGET_S`).
  - Fences: `test_subagent_contract.py`, `test_spawn_subagents.py` (`test_a_headless_round_runs_at_most_four_calls_and_90_seconds`) and `test_spawn_hardening.py`.
  - `_SUB_AGENT_TIMEOUT` stays at 900 s for `call_agent` (`acb_skills/agent_tools.py:56`).
  - A timeout gives an error item, never an exception.
- **No more tools than the parent.**
  - Each pack must pass `packs_on(org)`, and no toggle may disable it.
  - Each tool must be in the `run_tools` of the parent (`orchestrator/executor.py:5743-5745`).
  - A child gets no spawn tool and no delegation tool.
- **Stop.**
  - Stop cancels the tool call of the parent, and the gather then cancels each child.
  - The `finally` of each child releases its credentials and its context (`orchestrator/executor.py:2505-2530`).
- **The flag.** `SPAWN_SUBAGENTS_ORGS` is an org list. Empty means off.

### 6.3 When to spawn

**The rule (OA-9f, 2026-10-30).** A spawn pays off for one of two kinds of job.
- Each job reads long material, such as documents, contracts, reports or long pages. The text would flood this chat and slow every later turn.
- Each item needs its own chain of several dependent steps.

Light reads are different. The main assistant makes independent short reads or searches itself, in parallel, in one step. This holds at any count. Five pages and ten pages are the same case.

With the flag on, the persona gains `_SPAWN_BLOCK` (`orchestrator/agents.py`). It says to spawn for the two kinds of job. It says not to spawn for independent short reads or searches, at any count. It keeps "one narrow aim" and the items as data. It stays within 90 words.

**The evidence (OA-8e run 3, `docs/one_assistant_measure_oa8e_run3_2026-10-29.md` §4).**
- `fan_companies`: five companies, one page read each. With the old cue (four or more reads) the model spawned in 3 of 3 turns. The turn took 30.7, 33.9 and 32.9 s. The parent spent 7 to 10 s to write five job specs (550 to 950 output tokens). Each child took 2 or 3 model rounds. The parent then spent about 10 s to join the items. Without a spawn the parent fetched the five pages in one parallel step and answered in 11 to 21 s.
- `fan_invoices`: ten invoices, one read each. The model never spawned. When it read the pages itself, the whole turn took 9 to 10 s.
- The fixture pages are small (a child prompt is about 2.3k tokens). So those chats cannot show the gain of a spawn, which is to keep large source material out of the main chat. The chat `fan_contracts` has long text for that purpose.

The orchestrator can already call several tools in one step. The docstring of `spawn_subagents` says it, and the table of §6.6 shows that one step beats a spawn for jobs of one call each.

**Fence.**
- `tests/unit/test_spawn_persona.py` pins the lines with the flag on, their absence with the flag off, and the match with the docstring.
- The `fanout` scenarios of OA-8e check `spawned` for `fan_contracts`, the research chat.
- They check `not_spawned` for five company pages, ten invoice pages, one read, one task and three searches.

### 6.4 The contract

**Input.** The spawn tool writes each job text. Then `_run_sub_agent_streaming` adds the head (`orchestrator/executor.py:2043-2044`), as for each delegation. The child gets these parts, in this order:
1. the words of the member, verbatim (OA-1, `acb_skills/handoff.py:54`)
2. the reply rules (OA-2, `acb_skills/handoff.py:61-72`)
3. the kept corrections and limits (OA-4, `acb_skills/handoff.py:59`)
4. the ids of the working set (`acb_skills/email_chat_context.py:662`)
5. the job

The child gets no summary of the chat. Each child of one fan-out shares the same prefix, and the job comes last.

**Output.** The worker ends with one JSON object:

```
{"items": [{"value": ..., "kind": "quoted" | "inferred", "source": ...}]}
```

- A source is an email id, a file name with a page, a record id, a URL or a tool.
- `acb_skills/subagent_contract.py` (new) parses the object strictly, as `system_one.parse_answers` holds its shape (`acb_skills/system_one.py:282`).
- Output in any other shape becomes one item of kind `inferred`, with the source `unstructured`.
- The main assistant writes its answer from the items. It states each `inferred` item as a guess.

**The schema check (SUB-1 rule 2).** The parent never reads the raw text of a child. It reads the output of `parse_items`. That parser accepts only the keys `value`, `kind` and `source`, with a `kind` of `quoted` or `inferred`. Any other output becomes one `inferred` item. `SUB_AGENT_MAX_RESULT_CHARS` caps the length of one result (`executor.py:2481`).

**The contract and `head_task`.** `head_task` does not change. Its "(quoted: ...)" marks are the prose form of `kind`. The persona of the worker asks for the JSON form.

### 6.5 Guards inside a child: read first, writes after

**The rule (owner answer 3).** Children read first. Writes come after, in two steps:
- OA-9b ships children that hold read tools only. A batch write goes through the batch tool of the app, in the main assistant.
- OA-9d comes later. It adds children that write, with one batch card for each fan-out.

**Held chats.** A child of a held or marked chat is held (`acb_skills/agent_tools.py:220-243`, `orchestrator/_tool_injection.py:388-414`). Its pack tools take the scope of the owner through the builder of OA-7b. So each guard holds in the child as in the main assistant.

**Web research in a mail chat.** A held child holds no `web_search` and no `fetch_page`. So parallel web research works only in a chat that read no mail. That is the rule for each delegation today.

**Cards.** Each write of a child asks the card of the member. The card shows the exact payload (`agent-crm/agents.py:699-720` gives the rule).

**Batch writes in OA-9b.** A child holds only tools that say `read_only=True`, plus `web_search` and `fetch_page`. Three layers enforce that, and the third is the one that counts:
1. `parse_jobs` refuses a job that names any other tool.
2. The injection gives the worker the tools of the job. The worker config removes the rest of the floor (§4.5, OA-9a narrowing 4).
3. An allow-list pair, `tool_guard.WithholdTools` and `RefuseTools`, takes each tool that is not in the job out of every model request. It answers a call to one and does not run it (§4.5, OA-9b narrowing 1). Three floor tools stay in every run, and the pair holds them back. They are `emit_generative_ui`, `ask_questions` and `read_attachment`.

The main assistant sends a batch write through the batch tool of the app. That tool already shows one card with the counts (`routes/agent.py:758-762`). The main assistant holds no such tool today, so the line waits for OA-8b (§4.5, OA-9b narrowing 5).

**Batch writes in OA-9d.** Children may write. D117 item 5 asks that their writes ask the member once, on one batch card:
- All cards of one fan-out join into ONE card, with one row for each act and its exact payload.
- The member approves or rejects each row.
- A row with no answer before its timeout counts as a rejection.
- Stop writes nothing.
- A card with no group stays byte-identical.

### 6.6 Tier, cost and speed

**Tier.**
- `fast` sends `tier-fast`. `main` sends the resolved tier of the parent (`acb_skills/agent_tools.py:79-91`).
- The default of the worker is `tier-fast`. So `_sub_agent_tier` keeps the choice of the job (`orchestrator/executor.py:8743-8764`).
- A child never runs above its parent.
- `AI_TIER_ROUTING` does not cover the worker. So it has no `RunTierPolicy`, and `reasoning_off` never acts on it (`acb_skills/tier_policy.py:666-675`).

**Cost.** A fan-out makes at most 20 child calls: 5 children, 4 rounds each. In OA-5, a warm call cost about USD 0.0017, and a cold call about USD 0.028. These come from report `:102-103`, divided by 2.85 calls. So a full fan-out costs about USD 0.03 warm. Cold, it costs up to about USD 0.56, and less with the smaller prompt of a child (estimates).

**The cache across children.** The children share the tools in pack order, the persona and the head. The job comes last. They start at the same time, so the first round of each child can miss. Later rounds hit their own prefix. OA-8e reports the cache share.

**Speed for 5 searches.** These numbers are estimates. They use the OA-5 time of 3.8 to 4.9 s for each model call (report `:118-121`). They take 1 to 2 s for each search.

| Path | Model calls on the critical path | Wall time |
|---|---|---|
| Main assistant, one search after another | 6 | 28 to 39 s |
| Main assistant, 5 searches in one step | 2 | 9 to 12 s |
| Spawn: each child searches, then gives items | 4: main 2, child 2 | 16 to 22 s |
| With a page read for each result, one call after another | 11 | 52 to 74 s |
| With a page read, in steps of 5 | 3 | 14 to 19 s, and 5 pages stay in each later call |
| With a page read, spawn | 5: main 2, child 3 | 21 to 29 s, and only the items stay |

- Against one call after another, a spawn cuts the wall time by about 40 to 60 percent.
- Calls in one step are faster still.
- The gain of a spawn is context: the pages stay in the children. That is the reason for the rule of §6.3.

### 6.7 The OA-9 slices

| Slice | What | Risk | Builds beside OA-7? |
|---|---|---|---|
| OA-9a | `subagent_contract.py`, and the internal `worker` with `tools` only | MEDIUM | Yes |
| OA-9b | `spawn_subagents`, read-only children, `_fan_out`, the caps, Stop, the flag | MEDIUM | Yes |
| OA-9c | Packs in children, through OA-7b | HIGH | After OA-7b. Built 2026-10-29, dark |
| OA-9d | One batch card for each fan-out, and children that write | HIGH | After OA-9c |
| OA-9e | The persona lines and the `fanout` scenarios | LOW | With OA-9b. Persona lines built 2026-10-29, dark. Scenarios not built (§6.9) |

**OA-9a.**
- **Files.** The parser is built (PR #1388). The worker half is:
  - `acb_skills/subagent_contract.py`: add `worker_refusal`
  - `apps/agents/agent-worker/`: `agents.py`, `config.json` and `instructions.md`
  - `routes/agent.py:610`: the new `_INTERNAL_AGENTS` list, with the one `worker` entry
  - `orchestrator/executor.py`: the three lookups by name search `_INTERNAL_AGENTS` first, and the refusal runs in `_run_sub_agent_streaming` and `run_agent`
  - `acb_skills/agent_tools.py`: `call_agent` asks `worker_refusal`
  - `tests/unit/test_agent_voice.py` and `tests/unit/test_chat_upload_every_agent.py`: one `worker` row each
- **Acceptance.**
  - The parser accepts good output, and it turns bad output into one `inferred` item.
  - The worker refuses when no job is bound, at run and not at build.
  - The picker and the specialist list do not show the worker, because it is in no list that they read.
  - The open set of the worker is its job. The held set is the job without the egress tools.
- **Fence.**
  - `tests/unit/test_subagent_contract.py` (the parser)
  - `tests/unit/test_subagent_worker.py` (new). It checks the refusal with no job, the picker lists, the pinned sets and the `config.json`
  - No case in `tests/unit/test_tool_packs_off.py`. It holds no OA-9a case.

**OA-9b.**
- **Files.**
  - `acb_skills/agent_tools.py`: `spawn_subagents` and `_fan_out`
  - `orchestrator/agents.py:1046`: the tool joins `core_tools` of the orchestrator only. `_tool_injection.py` gets no edit for the injection. The executor drops the tool from a run of an org that the flag does not name.
  - `acb_skills/egress.py`: `spawn_subagents` joins `DELEGATION_TOOLS`
  - `apps/agents/agent-worker/agents.py`: the allow-list pair and the round cap
  - `acb_common/settings.py`: the flag
- **Acceptance.**
  - Five jobs run at once. The tool names a sixth job, and does not run it.
  - A job past 120 s gives an error item.
  - Stop during a fan-out of 3 cancels all 3, and no child writes after the Stop.
  - A child holds only read tools, and no tool that its parent lacks.
  - A child of a marked chat is held.
  - A child stops after 4 model calls, and the fourth has no tools.
  - A child cannot call a memory write, a send, an automation tool, a tool that asks the member or a delegation tool (SUB-1, §6.8).
  - No line about a batch write. That line moves to OA-8b, because the main assistant holds no batch write tool today.
- **Fence.**
  - `tests/unit/test_spawn_subagents.py`
  - `tests/unit/test_subagent_blocked_tools.py` (SUB-1, §6.8)
  - The existing tests of `call_agents_parallel` stay green.
  - The test `test_nothing_calls_the_contract_before_oa_9b` in `test_subagent_contract.py` becomes a pin on the one caller, `spawn_subagents`.

**OA-9c. AGENT-SAFE to build (audit of 2026-10-29). The flag flip is OWNER-GATE (`work_plan.md` §6 D4).** Risk HIGH: it touches the egress hold, the untrusted-mail mark and the tool set of a child. Built 2026-10-29 ("As built, OA-9c" in §4.5).
- **Decisions.**
  - **Naming.** The job names its packs with the `packs` key. A child inherits no pack.
  - **Which packs.** Only a slug in `PackRun.holds()` of the parent record at `tool_packs.PACKS_KEY`. The spawn reads it on the parent frame before any child starts. With no record, a job that names a pack does not run.
  - **Which tools.** The result of `_pack_tools`, then only the tools that the risk registry marks read-only. The spawn copies no part of the held rule. So a child holds no write in an open chat either.
  - **The run key.** The spawn mints a fresh key for each child. It is never the key of the parent or of a sibling.
  - **The pin.** The pack tool names join the allow-list pair. The injection scope stays the tools of the job.
  - **The cap.** The tools of the job plus the pack tools must fit `MAX_REQUEST_TOOLS` (110). A child makes at most 4 model rounds.
  - **The hand-off.** A child still holds no delegation tool and no `load_skill_tools`.
- **Done when.**
  - A child of a held chat with `packs=["email"]` holds the held set, less each tool that is not read-only.
  - A child of an open chat holds the open set, read tools only, and no send.
  - A job that names a pack that the parent lacks does not run.
  - A pack tool that is not read-only is absent.
  - A child past 110 tools does not run.
  - A job with no `packs` key runs as in OA-9b.
  - The pin `test_a_job_that_names_a_pack_does_not_run_until_oa_9c` has its replacement.
- **Command.** `uv run pytest tests/unit/test_pack_guards.py tests/unit/test_spawn_subagents.py tests/unit/test_subagent_blocked_tools.py tests/unit/test_subagent_contract.py tests/unit/test_subagent_worker.py -q`, then `uv run ruff check` and `uv run mypy` on the changed files. R8 does not apply, because no SQL changes.
- **Fence.** The child cases in `tests/unit/test_pack_guards.py`, and the spawn cases in `tests/unit/test_spawn_subagents.py`.

**OA-9d.**
- **Files.** `acb_skills/ask_tools.py` (the card group) and the card UI.
- **Acceptance.**
  - Three children that write show one card with three rows.
  - A rejected row writes nothing.
  - Stop writes nothing.
- **Fence.** A test in the style of `tests/unit/test_delegated_confirmation_card.py`.

**OA-9e.** The persona lines and the OA-8e scenarios of §6.3.

### 6.8 SUB-1: the sub-agent policy (Metorite #822)

SUB-1 is the policy that a child obeys in every fan-out. It has three rules. Rules 1 and 2 bind each child. Rule 3 binds a fan-out. The rules sit on the layers of §6.5 and on the caps of the parser. The table says which rule uses which existing part, and which part is new.

| SUB-1 rule | Existing part | New in OA-9b |
|---|---|---|
| 1. A child never writes memory, sends out, creates an automation, asks the member or delegates | `parse_jobs` refuses a tool that is not read-only (`annotated_read_only`), a `MEMBER_TOOLS` name and a delegation name. A delegated run closes the profile writes (`executor.py:2230`) | The allow-list pair of §4.5, OA-9b narrowing 1. It stops the tools that the parser cannot see |
| 2. The parent gets a summary that validates against a schema | `parse_items` (`subagent_contract.py:396`) and the keys `value`, `kind` and `source` | None. `spawn_subagents` returns only parsed items |
| 3. A fan-out cap of 5, one shared step budget, an idle timeout | `MAX_JOBS` 5 (equal to `_PARALLEL_MAX`), `MAX_SPAWNS_PER_TURN` 2, `MAX_CHILD_ROUNDS` 4, `JOB_TIMEOUT_S` 120 and `FANOUT_TIMEOUT_S` 180 | The enforcement of each cap: the spawn counter on the parent frame, `max_iterations` of 3 plus the final call, and `asyncio.wait_for` |

**What each blocked class covers.** The tools below come from the code of `6c0f5a83a`. A child cannot call any of them, in any chat.
- **Memory writes.** The five store writes of `egress.STORE_WRITES` (`egress.py:132`): `save_memory`, `save_episode`, `save_agent_memory`, `save_org_memory` and `save_note`. Also the six profile writes of `profile_tools.WRITE_TOOLS` (`:1111`): `profile_remember`, `profile_forget`, `profile_set`, `profile_alias`, `profile_undo` and `profile_interview`. A read such as `remember` or `recall_timeline` stays open.
- **Egress.** Any tool that sends or writes outside Metorite. The email sends `send_email`, `forward_email`, `unsubscribe_sender`, `send_draft` and `schedule_send`. The CRM writes `create_lead`, `update_deal_status`, `log_activity` and `convert_lead`. The web reads `web_search` and `fetch_page` are not in this class, because they only read. A held chat still withholds them from a child (§6.5).
- **Automation.** `run_workflow` (`workflow_tools.py:94`). The email rule tools `create_rule`, `update_rule`, `create_rules_from_prompt`, `install_default_rules`, `learn_rule_pattern`, `run_rules` and `delete_rule`. The CRM tool `crm_propose_rule`. The Projects tools `set_report_schedule` and `set_recurrence`.
- **Ask the member.** The four tools of `MEMBER_TOOLS`: `ask_questions`, `ask_user`, `request_confirmation` and `share_artifact`. Also `emit_generative_ui`, which blocks the run when it sets `hitl`.
- **Delegation.** The four tools of `egress.DELEGATION_TOOLS`, and `spawn_subagents`. Also `spawn_copilot_agent` and the specialist tools of the orchestrator: `apis_config`, `app_builder`, `crm_assistant`, `email_assistant`, `projects_assistant` and `whatsapp_assistant`.

**Rule 3, as decided.**
- **Fan-out cap.** 5 jobs for each call. This is the cap of `call_agents_parallel` today.
- **Shared step budget.** A bound and not a counter. One child makes at most 4 model calls. One call makes at most 20. One turn makes at most 40, because a turn makes at most 2 spawn calls. No counter pools the steps across children. Each child can use all 4 of its calls.
- **Idle timeout.** The wall clock of the job (120 s) and of the fan-out (180 s). A child is a batch run and streams no event (`executor.py:2587-2622`), so an idle timer would measure the same time. A fan-out that streams its children needs a new timer, and OA-9b does not build it.

**Fence (R7).** `tests/unit/test_subagent_blocked_tools.py`. The file gives a child each blocked tool through the real worker pair, and the child cannot call it. Each case counts the runs of the tool body and asserts the count is 0.
- `test_a_child_cannot_call_a_memory_write`: one case for each of the 11 tools above.
- `test_a_child_cannot_call_a_send`: one case for each of the 9 tools above.
- `test_a_child_cannot_call_an_automation_tool`: one case for each of the 11 tools above.
- `test_a_child_cannot_ask_the_member`: one case for each of the 5 tools above.
- `test_a_child_cannot_delegate`: one case for each of the 12 tools above.
- `test_the_parser_refuses_each_blocked_tool`: layer 1 alone, with the same tool lists.
- `test_the_pair_stops_each_blocked_tool_with_the_parser_off`: layer 3 alone. The parser accepts the tool, the parent holds it, and the pair still answers the call.
- `test_the_floor_tools_that_cannot_be_opted_out_are_withheld`: `ask_questions`, `emit_generative_ui` and `read_attachment` are in the injected set, and the pair takes them out of the request.
- `test_a_job_tool_still_runs`: the control case. `remember` runs, so the pair does not block everything.
- Four mutations must fail the file. The first removes the pair from the worker. The second adds a floor tool to the allow-list. The third empties `MEMBER_TOOLS`. The fourth drops one name from a tool table.

### 6.9 Anchors checked on 2026-10-27

The anchors of §6.1 to §6.6 were set on 2026-10-26, and some have moved. Each one names a symbol, so search by the symbol. These are the current lines at `6c0f5a83a`.

| Symbol | Was | Now |
|---|---|---|
| `_run_sub_agent_streaming` | `executor.py:2012-2530` | `executor.py:2161-2686` |
| The registry lookup by name | `:2048-2060` | `:2204-2216` |
| `head_task` in the sub-run | `:2043-2044` | `:2199-2200` |
| The `finally` of the sub-run | `:2505-2530` | `:2664-2686` |
| `_sub_agent_tier` | `:8743-8764` | `:8945-8966` |
| `run_tools` bound on the parent | `:5743-5745` | `:5938` |
| `call_agents_parallel` | `agent_tools.py:280-435` | `:296-457` |
| `_delegate_held` | `:230-243` | `:246-259` |
| `_answer_of` | `:256-277` | `:272-293` |
| The batch fallback with `head_task` | `:191-207` | `:206-213` |

The cite `orchestrator/agents.py:159`, "rule 3" in §6.3, matches no text in that file now. Look for the rule that says to call independent tools in one step before OA-9e pins the persona lines.

**As built, OA-9e (2026-10-29, dark).**
- **Status.** Built. The persona block shows only with `SPAWN_SUBAGENTS_ORGS` naming the org. No box sets the flag.
- **The cite.** The persona never held the line "call independent tools in one step". Only the docstring of `spawn_subagents` says it (`agent_tools.py`). The new block now says it too, in one clause.
- **Where.** `_SPAWN_BLOCK` in `orchestrator/agents.py`. `_orchestrator_instructions` takes `spawn=True` and puts the block before "THE SHAPE OF A ROUTINE REPLY." The agent build reads `_spawn_subagents_enabled(organization_id)` once, so the block and the tool agree. With the flag off the persona is `_PULL_INSTRUCTIONS`, byte for byte.
- **Split.** The persona carries the when. The docstring carries the how (the job keys, the tools, the tiers). The block does not copy the docstring.
- **Fence.** `tests/unit/test_spawn_persona.py`. It pins the lines on, the byte-identical persona off, the length cap of 90 words, and the match with the docstring.
- **Not built.** The `fanout` scenarios of OA-8e, which need a live model.

## 7. Coordination with the chat-speed work

The chat-speed work (#1313, #1323) owns latency. These points touch it:

1. **The delegated path.** #1323 lists "a delegated agent still loads twice
   and streams no text" and "skip the orchestrator rewrite of a delegated
   answer" as next slices. OA-7 can remove delegation for email
   conversation. Build those slices for the paths that stay after OA-10:
   the sub-agent of OA-9, scheduled jobs and workflows.
2. **Fewer model rounds per email run.** #1323 says this needs evals first.
   OA-5's harness is those evals. Share it, and do not build a second one.
3. **The timing lines.** OA-5 reads `agent.run_timing` and
   `executor.run_setup_ms`. Keep their names and fields stable.
   SPD-1 (Metorite #1126) adds `executor.setup_steps_ms`. A native streamed
   run logs it once, just before its stream opens. Each field is the ms of
   one setup step, measured from the step before, and `total_ms` is their
   sum. So the line also counts `session_load` and `compose`, which come
   after `run_setup_ms`. Fence: `tests/unit/test_setup_laps.py`.
4. **OCR.** OA-3 adds time to `read_attachment`. It runs off the event
   loop with a cap, so it must not block other runs.
5. **OA-1 adds tokens.** A task now holds the member's words. Expect a
   small rise in the input tokens of a delegated run.
6. **Early setup reads (SPD-1 part 2).** In production, 53% of chat turns
   came more than 5 minutes after the turn before. So three setup reads were
   cold, and they ran one after another. A streamed run now starts them
   together, after the access check and beside the agent load
   (`executor._EarlyReads`). They are the knowledge index, the mailbox list
   and the CRM facts. Each task reads in the run's own context. The
   knowledge read and the mailbox read keep their own rules. The run awaits
   these two cache fills before the first reader of the caches.
   `_add_crm_facts_block` uses the early facts in place of its own read, and
   only when its rule says to use facts. The early CRM read has a wider gate
   than that rule: it cannot see whether the run holds a CRM tool. When an
   admin turns the `crm` skill family off, the read still goes out, and the
   run drops its value. The `finally` cancels a read that still runs.
   Fence: `tests/unit/test_early_reads.py`.

HANDOFF **H-412** carries these points to that session.

### 7.1 CTX-1: a large tool result as a preview and a handle

Metorite #825. **Status:** BUILT, dark behind `TOOL_RESULT_SPILL` (default `off`).
Risk: MEDIUM. The untrusted-mail guard and the number check must keep working.

**Why.** A large tool result goes into the prompt in full. A run makes 4 to 9
model calls, and each call sends that result again. Production has
`MAF_NATIVE_SESSIONS=true`, so the stored session also carries the result into
each later turn. A preview cuts the input tokens, so each call is faster.

**Design.**

1. One per-run `FunctionMiddleware`, `SpillToolResults`, runs for every tool of
   a native MAF run (core, injected, pack and MCP). The seam is
   `_auto_invoke_function` in MAF. The Copilot path and the Tier-2 shim are out
   of scope.
2. The store is an in-process LRU with a TTL of 4 hours (CAPS-2, task 5429).
   One owner keeps 256 entries and 20,000,000 chars. The process keeps 8,192
   entries and 256 MiB, measured by `sys.getsizeof`. A running byte count
   holds the total. A full store first evicts the owner's own oldest entry.
   Then it evicts the oldest entry of the owner with the most bytes. Each
   eviction pass logs one `tool_result.evicted` line. The line holds only the
   reason, the count and the bytes. One result keeps 2,000,000 chars at most.
   It is NOT the WS-60 artifact store, because a lasting copy of mail breaks the
   rule that `test_mail_copies_in_chat_stores.py` fences. The key is the run's
   org, member and thread plus a ref such as `tr_3f9c0a1b`. The run binding
   gives all three. No tool argument gives any of them. An expired ref answers
   "not found" and tells the model to call the tool again.
3. A result above `TOOL_RESULT_SPILL_CHARS` (24000) reaches the model as a
   preview. The preview is the first `TOOL_RESULT_PREVIEW_CHARS` (4000)
   chars, cut at a line end, and never less than 2000 chars. Then come the
   END line of each open frame and one footer line. The footer holds the
   ref, the size and the next offset. A sub-agent answer above that size goes
   to the same store under the key of the PARENT's run (CAPS-2,
   `executor._sub_agent_answer`). The parent reads the ref, and another owner
   gets "not found". The spill applies only in `on`, and only for a parent
   that holds `read_tool_result`. Else the answer is cut at 24,000 chars
   (`SUB_AGENT_MAX_RESULT_CHARS`). Fence: `test_sub_agent_result_cap.py`.
4. `read_tool_result(ref, offset=0)` returns pages of 16000 chars. With the
   setting `on`, it joins the core list of the orchestrator for the whole
   run. So the tool list stays the same across the turns of a chat. With
   `off` and `shadow`, the run gets no new tool. In `on`, an agent that
   does not hold the tool gets no spill.
5. `shadow` changes nothing that the model sees. It logs one
   `tool_result.size` line per result. The line holds the tool name, chars,
   tokens (chars/4), the source (`mcp`, `pack` or `core`), the untrusted flag
   and `would_spill`. It holds no text.

**Guards.**

- **Untrusted mail.** An entry counts as untrusted in four cases. Its text
  has a marker shape. Its tool is an MCP tool. Its pack owner is in
  `UNTRUSTED_INPUT_AGENTS`. Or `session_is_marked()` is true. A failed check
  counts as marked. A read of an untrusted entry first calls
  `mark_untrusted_answer()`, so the chat stays on hold. Then the read puts
  each page in a fresh `UntrustedFrame`.
- **Number check.** `_apply_tool_result_spill` runs before `_apply_no_egress`
  and `_apply_answer_check`, so the spill middleware is outermost.
  `RecordToolResults` still reads the full text before the spill replaces it.
- **Exempt.** `narrow_and_read` (it bounds its own output), the delegation
  tools (they have their own cap), `ask_questions`, `request_confirmation` and
  `read_tool_result` never spill.
- **UI.** The stream cuts each tool result to 2000 chars. The preview keeps
  those chars as they were, so no card changes.

**Settings** (`acb_common/settings.py`, one reader for each):
`TOOL_RESULT_SPILL` (`off`, `shadow` or `on`), `TOOL_RESULT_SPILL_CHARS` and
`TOOL_RESULT_PREVIEW_CHARS`. A value on a box is the grant `enforcement-flip`.

**Acceptance.**

1. `off`: the request bytes do not change. The run gets no tool and no middleware.
2. `shadow`: one `tool_result.size` line per result, with no text. The request
   bytes do not change.
3. `on`: a 100K MCP result reaches the model as 4.3K chars or less.
   It carries the ref. Each later call of the run is 24K chars smaller.
4. `read_tool_result` returns the next page. Another org, member or thread
   gets "not found".
5. A framed result: the preview closes its frame. Each page has a fresh
   frame. A read marks the session.
6. No new `agent_blob` or `artifacts` row.
7. A CRM result above the cap still feeds the number check.
8. `narrow_and_read` and delegation results never spill.
9. The first 2000 chars of `TOOL_CALL_RESULT` do not change.

**Fences.** `tests/unit/test_tool_result_spill.py` holds each item above. It
must stay green with `test_crm_answer_check.py`,
`test_crm_answer_check_executor.py`, `test_untrusted_frame.py`,
`test_mail_copies_in_chat_stores.py`, `test_delegation_no_egress.py`,
`test_narrowing_one_seam.py`, `test_native_session_persistence.py`,
`test_read_tool_paging.py`, `test_sub_agent_result_cap.py`,
`test_tool_packs_off.py`, `test_core_tool_floor.py` and
`test_tool_schema_diet.py`.

### 7.2 CTX-2: a dataset handle beside the spill handle (task 5398)

**Status: PROPOSED, not built.** `datasets.md` owns the design. This section
owns what the model sees.

- **Two tools.** `data_fetch` gives a `dset_<32 hex>` handle, the row count,
  the state, the columns and a few preview rows. `data_query` gives the groups,
  the totals of every matched row and a few rows. The file goes through
  `make_document` with a dataset source. So no new tool makes a file.
- **The sizes.** The size of each answer, and the life of a set, have one
  home: the bounds table of `datasets.md` §11.2.
- **The spill stays.** A `tr_` handle holds one result as text, in-process
  (§7.1). A `dset_` handle holds typed rows in Postgres. A spilled JSON list
  can become a dataset (DATA-5c).
- **The words.** The footer of a spilled list and the "too large" refusal of
  `api_read` name `data_fetch` (DATA-2f).
- **The caps that stay.** Every cap that protects the context stays: the
  spill threshold, the preview, the page, the sub-agent result and the answer
  of one call. `datasets.md` §11 holds the inventory.
- **Sub-agents.** A child of `spawn_subagents` (§6) gets `data_fetch` and
  `data_query` under the grant of its parent (DATA-3b). The parent fetches
  once, and the children query the same dataset.
- **Fence.** `test_tool_schema_diet.py` counts the two new tools.
  `test_subagent_contract.py` holds the child rule.

## 8. Out of scope

- An image-reading model for drawings. The owner chose OCR first.
- WhatsApp (D115).
- A change to the held-chat guard itself. §9 adds a way around it (a fresh chat) and changes no guard.

## 9. A way through a held chat (task 1648, owner brief 2026-11-05)

**Status:** WT-1 BUILT, dark (2026-11-05, task 1684). WT-2 BUILT, dark (2026-11-05, task 1686). WT-3 BUILT (2026-11-07, task 1687). The plain text is live for every org. The tap form is dark. WT-6a BUILT, dark (2026-11-07, task 1690). WT-4 BUILT (2026-11-07, task 1688). It has no flag of its own and goes live with `TOOL_PACKS` (owner approval 2026-11-27, task 1688). The rest is design
(2026-11-04).

WT-1b is BUILT, dark (2026-11-07, task 1685). The owner accepted its HTML gap on 2026-11-08 (§9.4).

Task 1648. The review below is checked against
the code on 2026-11-04 at `origin/main` `7ad8dc559`. It changes no guard. The slices
in §9.4 build it, and the first two are dark. Owner of `chat_session.continued_from`:
this section. `chat_organization.md` §7.1 reads it and writes it never.

### 9.1 The rule

No reply ends at a refusal and "open a new chat". When this chat cannot do an
act, the reply offers ONE tap. The tap continues the request in a fresh chat.
A fresh chat has no hold mark (`test_delegation_no_egress.py:1708`), so it can
do the act. The member's own words go across. Untrusted text never goes across.

A swap in place is **not** a way through a hold. The mark is keyed on
`(org, session_id)` and slides for 400 days (`packages/acb_skills/acb_skills/egress.py:328-453`, slide at :430). No code
clears it. `_pack_held` re-reads the same mark (`_tool_injection.py:3199`), so
a new persona or a reloaded pack stays held. A swap in place is for a **topic
change that is not held**. It reuses `persona_for` (`tool_packs.py:2231`) and
`load_tool` (`:2910`), and adds no second router.

The swap itself is already
built (layer (a) of `begin_turn`, with the RX-1 eviction), dark under
`TOOL_PACKS`. WT-4 adds only the line that tells the member (§9.4). A mark-clear act is a
separate HIGH design, and it is out of scope here.

### 9.2 The review: each act the hold removes

| Act | Reason | Verdict |
|---|---|---|
| `send_email`, `forward_email`, `unsubscribe_sender` | egress, new recipient | Card (RX-1). `EMAIL_HELD_CARD_SEND` already does it. |
| `update_assistant_settings` closed keys | later egress | Card. `org_domains` and `always_copy` stay refused. |
| Projects class B writes, reminders, CRM writes | first-party or open-world write | Card. `HELD_CARD_WRITES_ORGS` already does it. |
| `nudge_task`, report recipients, `set_report_schedule` | tells a person, later mail | Card later, with the person-class tick of email plan §21.4. |
| Class C (`delete_*`, `archive_*`, `merge_*`, `revert_activity`, `move_project`) | hard to undo | Card with an Undo receipt later. Until then: fresh chat. |
| `save_memory`, `save_episode`, `save_note`, `save_knowledge`, `voice_profile` | store that a later run reads | Leaves the chat. No card shows a hidden later read. Fresh chat. |
| `web_search`, `fetch_page`, `run_workflow`, MCP tools | open world | Leaves the chat. The orchestrator keeps its web tools behind a card. Fresh chat. |
| Delegation, `spawn_copilot_agent`, `my_tasks_delegate` | the child run has no hold | Leaves the chat. Fresh chat. |
| `grant_access`, `revoke_access`, `pin_authority`, `lead`, `org_wide` | a steered model would choose the access | Leaves the chat. Fresh chat. |
| `bulk_update`, `apply_settings_to_mailboxes` | bulk | Leaves the chat. Fresh chat. |

**Today's cause of the "new chat" copy.** It is live only while
`HELD_CARD_WRITES_ORGS` is empty, which is the default
(`packages/acb_common/acb_common/settings.py:989`). The texts are `EGRESS_HELD_PACK_ANSWER_NO_WRITES` and
`EGRESS_HOLD_NOTE_PACK_NO_WRITES` (`packages/acb_skills/acb_skills/egress.py:823,830`).

### 9.3 The carry

1. The server does the carry. The client never builds the text.
2. **Selection.** The route takes the newest row with `role = 'user'`,
   `member_typed IS TRUE` and `author_email` equal to the caller, by
   `timestamp_ms`. Tool results live in assistant rows (`tool_events`,
   `custom_events`), so none can cross. `NULL` and `FALSE` rows do not cross.
   With no such row the route answers 409.
3. **Author.** In a shared room, only the caller's own row can cross. A row of
   another member never runs in the caller's unheld chat.
4. **Access.** The route reads the source chat with `resolve_room_access(...)`
   and needs `can_read`, as `get_messages` does. It answers 404 when the caller
   cannot read it, or when `CHAT_CONTINUE_ORGS` does not hold the caller's
   organization. The organization comes from `UserContext` only (R5e).
5. **Fields.** The carry copies `content` and nothing else. It never copies
   `custom_events`, `agent_state`, `authority`, `tool_events`,
   `member_summary` or a file reference. `prepare_new_session` purges by id
   only, so no file id crosses.
   **HRD-19a (2026-11-17, task 2998).** The carry of a chat ROW stays as this item
   says. Beside it, the route copies two server records of the SAME member, key
   to key, in the store that owns each: the decisions of the OA-4 list
   (`chat_constraints.carry_decisions`, under `CHAT_CONSTRAINTS`, the kind
   `decision` only) and the item in focus (`chat_focus.carry_focus`, under
   `CHAT_FOCUS_ORGS`, with its original time, only while it is fresh). A copy
   writes no `text`, no `chat_message` row and no `continued_from` read. A shared
   room copies nothing. Open cards and limits do not cross (HRD-19b).
6. **No seed row.** The route writes no `chat_message` row. It returns
   `{session_id, text}`. The web shell puts `text` in the composer, and the
   member sends it. `_write_prompt_row` (`apps/services/gateway/gateway/routes/agent.py:2625`)
   then writes the `member_typed = TRUE` row. That function stays the only
   writer (migration 337).
7. **Session id.** The server mints the id and never takes it from the
   request. The new session passes `_session_is_new` and `prepare_new_session`
   (`routes/chat.py:241,261`).
8. **The link.** A new nullable column `chat_session.continued_from TEXT`.
   It is a foreign key to `chat_session(id)` with `ON DELETE SET NULL`, added
   `NOT VALID` and validated in a later release (the pattern of migration
   148), with `SET lock_timeout` (as migration 337). The RLS policy does not
   change (R5). The route reads the source under the caller's tenant before it
   writes the link. **Only three readers may use the column:** the WT-1 route,
   the session list, and the chip of CO-5. A context builder, the summary job
   and memory assembly never read the old chat through it.
9. **Pasted mail text** is the residual risk. A pasted row is still `TRUE`.
   Because WT-1 returns the text to the composer, the member sees it before it
   runs. An API caller skips that preview. So the flag flip waits for WT-2
   (the composer) and for slice WT-1b (a stranger-text frame when the text
   matches a stored mail body), or for the owner's written acceptance of the
   risk.

### 9.4 Slices

| Slice | What | Tier | Gate |
|---|---|---|---|
| WT-1 | 🔨 **BUILT, dark (2026-11-05, task 1684).** Migration 345 (`345_chat_session_continued_from.sql`) adds `continued_from`, with its foreign key NOT VALID. A later release validates it. Route `continue_session`, flag reader `continue_allowed`. Fences: `test_continue_carry.py` (R8), `test_continued_from_readers.py`. Migration (next free number at build. It was 344 on 2026-11-04) for `continued_from`. Route `POST /chat/sessions/{id}/continue` in `routes/chat.py` by §9.3. Flag `CHAT_CONTINUE_ORGS` in `settings.py` and `env_guard.py`, default empty. | HIGH | AGENT-SAFE, dark |
| WT-1b | 🔨 **BUILT, dark (2026-11-07, task 1685).** Owner decision: option A (2026-11-07). The carry gets the one frame of `frame_untrusted` when it shares a run of 80 normalized characters with a stored mail of the same member. The match reads the text part and the shown text of the HTML part of each mail. Only the HTML part goes through the shown-text step. The carry and the text part get a light step only: lower case, one space for each run of white space, and no space before a closing sign. The light step deletes no text. The match compares two forms on both sides: the light form, and a folded form with no invisible character of `is_invisible`. A match on either form is a match, so a fold only adds coverage. A browser drops a soft hyphen on copy, and the folded form finds that paste. The TAG block and zero-width codes are a smuggling channel, and the light form still finds a paste of them. The 80-character rule and the 20,000-character cap count the light form of the carry, before any fold. A carry with an angle sign also meets the HTML part in its shown form. The route reads the newest 200 mails of the last 30 days, from the private mailboxes of the caller, under the caller's tenant. The read has a statement timeout of 500 ms. The match compares 20,000 characters of each mail at most, in a budget of 50 ms. Measure that budget on the VPS before WT-5. A fault, a timeout, a spent budget or a carry over 20,000 characters gives the frame, with a note that the check did not run. A mail with more text than the caps of the read or of the match is a cut mail. When a cut mail is in the set, a carry with no match gets that unchecked note too (owner decision, 2026-11-29, below). A text under 80 characters is never framed. Code: `_guard_carry` in `routes/chat.py`. No migration. Known gaps: a shared or granted mailbox is not matched. The response has no `framed` field for WT-2. The member's own sent mail counts as a match. The owner accepted the HTML gap in writing on 2026-11-08 ("WT-1b: the accepted HTML gap" below). WT-1b frames the continue carry only. Since 2026-11-17, slice HRD-14d of `chat_failure_modes.md` §4.7b owns the stored-mail match of a chat turn. | HIGH | AGENT-SAFE, dark |
| WT-2 | 🔨 **BUILT, dark (2026-11-05, task 1686).** The tap: a `Continue in a fresh chat` pill. The server marks a held turn with the event `chat_continue_offer`. Only an org on `CHAT_CONTINUE_ORGS` gets it. The dock opens the new chat and fills the composer, and never sends. WT-1 fix: a failed room lookup answers 503. Fences: `test_continue_offer.py`, `chatContinue.test.ts`. | STANDARD | AGENT-SAFE, dark |
| WT-3 | 🔨 **BUILT (2026-11-07, task 1687): no hold text says "new chat".** The `_CONTINUE` form of each `NO_WRITES` text names the pill "Continue in a fresh chat". `egress.py` takes that form only after `offer_continue()` sent the event of the pill. Else the plain form names the app and offers no tap. The persona hold note is built before the run queue exists, so it always takes the plain form. The `_CONTINUE` form reaches the model through a refused held write. Fences: `test_no_new_chat_copy.py`, `test_continue_offer.py`, `test_held_card_writes.py`. ⚠️ Before the WT-5 flip: only the dock draws the pill, so a member on `/chat` or an app rail reads a tap with no pill. | HIGH | AGENT-SAFE |
| WT-4 | The switch line (not held): when this turn loads a pack that the sticky set of the last turn did not hold, the run sends one `chat_pack_switched` event with the pack label, and the chat shows "Switched to Projects". It reads `begin_turn` and `packs_on`, and adds no second matcher. **No suggestion chip** (see WT-4 below). No flag of its own: it follows `TOOL_PACKS`, which production sets, so it is live (owner approval 2026-11-27). Needs PR 1743 for the event seam (`offer_continue` pattern). | STANDARD | AGENT-SAFE, live with `TOOL_PACKS` |
| WT-5 | The flips: `CHAT_CONTINUE_ORGS`, `HELD_CARD_WRITES_ORGS`, `EMAIL_HELD_CARD_SEND`. ⚠️ Before the `CHAT_CONTINUE_ORGS` flip: only the assistant dock draws the pill (`AssistantDock.tsx`). `/chat`, the Tasks and Projects rails, the email chat and the app editor do not. Either each host draws the pill, or the owner accepts the gap. | — | **OWNER-GATE** (`work_plan.md` §6 D4) |
| WT-6a | 🔨 **BUILT, dark (2026-11-07, task 1690).** `egress.HELD_CLASS_C_TOOLS` and its reader `held_class_c_on`. Flag `HELD_CLASS_C_ORGS` in `settings.py` and `env_guard.py`, empty. `ask_tools.publish_card_undo` sends `confirmation_undo`. The two unarchive routes take an optional `If-Match`. The client is `src/lib/archiveUndo.ts`. No migration. Class C archive with an Undo receipt. `archive_task` and `archive_project` join the held set behind a NEW flag `HELD_CLASS_C_ORGS`, default empty. The chat receipt line (`ConfirmationReceipts`) offers Undo. Undo calls the existing unarchive route under the member's own session, as a `lib/undo.ts` command in the style of `taskUndo.ts` (If-Match, 412 means changed since). | HIGH | AGENT-SAFE, dark. The flip is OWNER-GATE (`work_plan.md` §6 D4) |
| WT-6b | The person-class tick (email plan §21.4) for the report recipient tools, which add a person to a list for mail later. The `nudge_task` tick is dropped: its person is always an org member who waits on the task, so the class is always `org` and the tick decides nothing. | HIGH | AGENT-SAFE, dark |

**WT-1 done when:** each case of §9.5 passes on a real database, the flag-off
answer is 404, and the verification commands of §9.6 pass.

**WT-1b: the accepted HTML gap (owner decision, 2026-11-08, task 1685).**

- **The gap.** A stranger who writes the HTML part of a mail can put junk in it that a mail reader does not show. The junk can come about every 35 characters. Then the text that the member sees and pastes shares no run of 80 characters with the stored part. So the carry crosses with no frame.
- **The shapes.** The review found seven shapes that work. Four of them are a CSS class rule, a quoted `>` in an attribute, a comment and an implied end tag.
- **Why the owner accepts it.** The frame is defence in depth, and it is not the guard. The member sees the carried text in the composer, and the member presses Send. The route never sends the text itself.
- **The decision.** The owner wrote on task 1685 on 2026-11-08: "Accept the HTML-hiding gap in writing, merge #1920 as is."
- **Open before the WT-5 flip of `CHAT_CONTINUE_ORGS`:**
  1. Measure the match budget of 50 ms on the VPS.
  2. Decide if a shared or granted mailbox counts. Today the match reads only the private mailboxes of the member.
  3. Add a `framed` field to the answer of the route, so that the composer can show the frame.
  4. Decide with HRD-14d (`chat_failure_modes.md` §4.7b) if the carry check moves to the store of HRD-14d. Then one stored-mail match stays.

**WT-1b: the tail of a long mail (owner decision, 2026-11-29, task 1685).**

- **The gap.** An Opus review found a second gap, apart from the HTML gap above. The read took the first 20,000 characters of the text part and the first 60,000 of the HTML part. The match then compared 20,000 normalized characters of both parts together. So a paste from the tail of a long mail crossed with no frame.
- **The decision.** The owner chose option A, fail closed.
- **How it fails closed.** The read selects one flag for each part that `left()` cut. `_mail_parts` marks a mail whose parts hold more than 20,000 characters. Each is a cut mail.
- **The new rule.** When a cut mail is in the set, a carry of 80 or more characters with no match gets the frame, with the unchecked note. That note says that the check did not run. A carry that matches gets the match note, as before. A mail that fits under the caps changes nothing.
- **The cost.** One long newsletter in the last 30 days puts the unchecked note on each carry of 80 or more characters that matches no mail. Measure how often that occurs before the WT-5 flip.
- **Fence.** `tests/unit/test_continue_stranger_frame.py`: the R8 tail cases and the hermetic cut cases.

**WT-6a done when:** (owner decision, 2026-11-07)

- `archive_task` and `archive_project` run from a held chat only when `HELD_CLASS_C_ORGS` holds the org. The flag is a comma list of org ids or `*`, empty by default, with one reader that fails closed. The name ends in `_ORGS`, so a flag reload applies it.
- `HELD_CARD_WRITES_ORGS` does NOT open Class C. The owner approved that flag for class B only (RX-1, D169).
- `delete_*`, `merge_*`, `move_project` and `revert_activity` stay out of the held set until a server restore exists. A restore for them is its own HIGH slice.
- The receipt offers Undo. Undo calls `unarchive_task` or `unarchive_project` under the member's own session and RLS. It never uses a server token. A 412 says the row changed since. A receipt of chat A does not undo in chat B. A member of org X does not undo in org Y (R5).
- Each new held tool has its name, the `card_write` annotation and the exact parameter pin (`is_held_card_write`).
- A held chat archives one task, with Undo. It never archives a subtree. It refuses `include_subtasks`.
- The Undo token is the version that the archive wrote. A stale Undo never clears a later archive by another member.
- Fences: `tests/unit/test_held_card_writes.py` (flag off means refused), an R8 test (archive in a held chat, Undo restores the row, 412 after another member's change, cross-org gives 404), and vitest beside `taskUndo.test.ts`.

**WT-6a as built (2026-11-07):**

- The class C flag acts only where `HELD_CARD_WRITES_ORGS` is on too. With that flag off, the held rule is off, as before RX-1.
- After an approved archive, the tool sends `confirmation_undo` with the card's `request_id`, the row and its version. The tool names no card. Only an APPROVE sets the card that it names.
- The line offers Undo only while `HELD_CLASS_C_ORGS` holds the org. The line reads that flag only, and not `HELD_CARD_WRITES_ORGS`.
- A held chat refuses `include_subtasks` (`egress.HELD_REFUSED_PARAMS`). With subtasks and no answer, a held chat does not ask. Its card says that the subtasks stay on the board. So a held chat archives one task, with Undo, and never a subtree.
- An open chat can still file subtasks. That receipt offers no Undo, because the route restores one task.
- The browser calls `POST /api/projects/tasks/{id}/unarchive` or `.../nodes/{id}/unarchive` with `If-Match`. The task rule is `precondition_holds`. The node rule is strict equality on `updated_at`.
- `archive_node` and `unarchive_node` stamp `updated_at = now()` on the root row. The descendants keep their stamp. The archive answers the new root stamp, and the tool sends that stamp as the Undo token. A restore and a new archive by others then give 412.
- The task half needed no change to its version. Migration 304 moves `fields_at` when `archived_at` changes.
- The archive route of a task answers `was_archived` (review fix, 2026-11-22). It is true when another member archived the task first, and the route then writes nothing. The tool offers Undo only when `was_archived` is false. So member A's Undo cannot clear member B's archive. A reply with no `was_archived` offers no Undo, as a project reply with no stamp.
- A 409 from the unarchive route (`core.transient_as_409`) wrote nothing. The receipt keeps its Undo button, and the member can try again.
- Fences: `tests/unit/test_held_card_writes.py` §12 and §13, `tests/unit/test_archive_undo_r8.py` (R8), and `src/lib/archiveUndo.test.ts`.

**WT-4 done when:**

- A new pack in an unheld chat sends one switch event with its `SKILL_FAMILIES` label. The label is a pack label. "Calendar" is a surface of the `projects` pack, so the line reads "Switched to Projects".
- A held chat sends no switch event, and its mark stays set. A Redis fault reads as held.
- `TOOL_PACKS` off sends nothing. The same pack as the last turn sends nothing.
- The slice only READS the mark (`session_mark_state` or `_pack_held`). It never writes, clears or re-keys it. An edit to the mark code moves the slice to HIGH.
- **The chip.** Layer (a) already switches with no tap, so a chip that asks first is a second decision path. WT-4 builds no chip. A chip for a load that layer (a) did not do needs an owner decision first (open question on task 1688).

**WT-4 as built (2026-11-07, task 1688).**

- `tool_packs.pack_switch_label(turn, slugs)` is the pure signal. It compares the sticky set of `begin_turn` with the packs that layer (a) loaded. It returns the `SKILL_FAMILIES` label of the first new pack, or None.
- It counts only packs that `packs_on` allows. It gives None on the first turn and after a failed sticky read.
- A follower pack (Calendar day planner) gives way to its parent. So Calendar reads "Switched to Projects".
- `executor._pack_switch_event` reads the hold with `_pack_held`, and it fails closed. A held chat and a Redis fault send nothing. It never writes the mark.
- The event rides `_ProfileMarkHold.add`. It leaves with the first output, so a turn with no answer sends none.
- The client twin is `src/lib/packSwitch.ts`. `PackSwitchMark` draws the line beside the mailbox mark.
- Open: a pack that the model loads mid-turn with `load_skill_tools` (layer (b)) draws no line. A later slice can add it.

### 9.5 Fences (R7)

- `tests/unit/test_continue_carry.py`: a held chat with a mail body in an
  assistant row and in a tool result. The new chat holds none of it. A `NULL`
  row and a `FALSE` row do not cross. The test runs on a real database (R8).
- `tests/unit/test_no_new_chat_copy.py`: no `EGRESS_HOLD_NOTE_*` or
  `EGRESS_HELD_*` text holds "new chat". Only a `_CONTINUE` text holds the tap, and it names the exact `CONTINUE_LABEL`.
- `test_delegation_no_egress.py:1708` stays green: a fresh chat has no mark.
- `tests/unit/test_continue_carry.py` also holds these cases:
  - The newest typed row of ANOTHER member in a shared room does not cross.
    With no own row, the route answers 409.
  - A caller who cannot read the source gets 404.
  - Another organization gets 404.
  - The flag off gives 404.
  - The route writes no `chat_message` row.
  - The new id is the server's.
  - The carry holds only `content`.
- `tests/unit/test_continue_stranger_frame.py` (R8, WT-1b): a pasted run of own mail is framed.
  A paraphrase is not framed. The mail of another member or another tenant never matches.
  A text under 80 characters is never framed. A 201st body and a 31-day-old body do not match.
  A paste of the HTML part of a multipart mail is framed. A tag inside a word and a link before a comma still match.
  A fault, a slow read and a spent time budget give the frame, with the note that the check did not run.
  `routes/chat.py` names `email_messages` in one place only.
  A plain mail with a tag in it, such as `<div hidden>`, is framed when the member pastes it.
- `tests/unit/test_email_owner_scope_fence.py` lists `routes/chat.py` in
  `OUTSIDE_EMAIL_READERS`. The continue route is the only chat reader of mail.
- `tests/unit/test_continue_carries.py` (HRD-19a): the decisions and the item in
  focus cross key to key, and the answer and `text` stay as above. Nothing else
  of the old chat crosses: no limit, no record of another member or another
  org, no old or bad item. A Redis fault gives the normal 200. A shared room and
  every flag off copy nothing. The route holds no `cc:` key of its own.
- `tests/unit/test_pack_switch_line.py` (WT-4): `test_a_new_pack_in_an_unheld_chat_sends_one_switch_event_with_its_label`, `test_a_held_chat_sends_no_switch_event_and_its_mark_stays_set`, `test_a_redis_fault_reads_as_held_and_sends_nothing`, `test_tool_packs_off_sends_nothing`, `test_the_same_pack_as_the_last_turn_sends_nothing`, `test_the_calendar_surface_names_the_projects_label`, and `test_the_switch_reads_packs_on_and_no_second_matcher` (a structural scan). The client twin is `src/lib/packSwitch.test.ts`.
- `tests/unit/test_continued_from_readers.py`: a structural scan allows the
  `continued_from` column in three places only. They are the WT-1 route, the
  session list and the CO-5 chip read.

### 9.6 Verification

```
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_continue_carry.py tests/unit/test_continue_stranger_frame.py tests/unit/test_email_owner_scope_fence.py tests/unit/test_continued_from_readers.py tests/unit/test_delegation_no_egress.py tests/unit/test_chat_summary_r8.py tests/unit/test_held_card_writes.py tests/unit/test_tenant_coverage.py -q
uv run ruff check apps/services/gateway packages/acb_common
uv run python scripts/affected_tests.py --run
```

WT-6a adds these:

```
uv run pytest tests/unit/test_held_card_writes.py tests/unit/test_archive_undo_r8.py tests/unit/test_delegation_no_egress.py -q
uv run ruff check packages/acb_skills apps/skills/skill-projects apps/services/gateway
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/archiveUndo.test.ts src/lib/confirmationReceipts.test.ts
```

WT-4 adds these:

```
uv run pytest tests/unit/test_pack_switch_line.py tests/unit/test_delegation_no_egress.py tests/unit/test_tool_packs_choice.py -q
uv run ruff check packages/acb_skills apps/services/orchestrator
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/packSwitch.test.ts
```

## 10. Retire the specialist assistants (RSA, owner 2026-11-30)

**Status:** RSA-2 is BUILT, dark (task 4550, 2026-11-30). RSA-2c (WhatsApp, task 6749), RSA-2a (CRM, task 4564) and RSA-2d (`task-manager` and `apis-config`, task 6759) are BUILT, dark (2026-12-24). RSA-2e (task 6762) is BUILT, with no flag. RSA-3 (tasks 4551 and 6813) has rows A, B, E, H, I and M BUILT, dark. Rows F and L are closed with no build, WFC-5 removed row J, and row K keeps its specialist. Rows C, D and G and RSA-4 are DESIGN.

The rest of this section is the audit RSA-1 (task 4549, epic 4547), and it changes no code. The audit checked each anchor against the code of `eb074e817f` on 2026-11-30. Main moved after that.

The line numbers of `tool_packs.py` and `_tool_injection.py` shifted by about 30 lines, and some of them moved more. The builder finds each anchor again by its name.

The anchors that §10.5 to §10.8 add were checked on `origin/main` of 2026-11-30. The short paths below drop a prefix: `orchestrator/` is `apps/services/orchestrator/orchestrator/`, `acb_skills/` is `packages/acb_skills/acb_skills/`, `acb_common/` is `packages/acb_common/acb_common/`, `gateway/` is `apps/services/gateway/gateway/` and `cp/` is `workbench/control_plane/src/`.

### 10.1 The decision

The owner wrote in chat on 2026-11-30:

> "specialist assistants like CRM projects email should be removed, right? Again, we overrode that shape, and that is not needed anymore. We just load tools on the fly."

Then the owner wrote: "go ahead, start building in your suggested order".

**What it retires.** It retires three specialist assistants: `crm-assistant`, `email-assistant` and `projects-assistant`. Their tools stay, as the tool packs of the one assistant (OA-7, OA-8).

**WhatsApp joined on 2026-12-24.** The owner wrote in chat: "I think something that I was doing was still calling the WhatsApp agent. I think we should remove and cut all of that system out so that there's no confusion whatsoever, and we use the tools-on-the-fly system unless it's still critical in some places." So `whatsapp-assistant` retires too (RSA-2c, §10.7). The owner also asked for a decision on each other agent in `apps/agents`.

**The decision for each other agent (RSA-2d, task 6759, 2026-12-24).** A run is a model turn of the agent itself. An agent that only owns packs never runs.

| Agent | Who calls it | Decision | Reason |
|---|---|---|---|
| `apis-config` | The hand-off tool and the registry block of the one assistant, the chat picker, the two batch routes, and the Projects dispatch (row I, off by default) | Retire (RSA-2d) | The `org-admin` pack reads, tests and proposes an API connection. The one assistant searches the web itself |
| `task-manager` | The chat rail of `/tasks`, the chat picker, the two batch routes, and the Projects dispatch (row I, off by default). It is no hand-off tool, because its registry label is Copilot (`loader.may_delegate_to`) | Retire (RSA-2d) | The Projects packs work on the same tasks (D52 to D54). `/tasks` is `preview` |
| `org-admin` | Nobody. It owns the `org-admin` pack and others, and it is in `PACK_ONLY_OWNERS` | Keep | It never runs. It is the module that builds the tools |
| `settings-keeper` | Nobody. It owns the `settings` pack, the same way | Keep | The same reason |
| `studio-builder` | Nobody. It owns the Studio packs, the same way | Keep | The same reason |
| `worker` | `spawn_subagents` and the headless turn (`gateway/jobs/headless_turn.py`). It is in `_INTERNAL_AGENTS`, so no picker shows it | Keep | It serves the parallel reads. It holds no app tools |
| `app-builder` | The hand-off tool of the one assistant, the chat picker, the editor page `/build/apps/<slug>/edit`, the Studio entry of `cp/lib/nav.ts`, the two batch routes, and the Projects dispatch (row I) | Keep | Owner call (`loader.COPILOT_SPECIALIST_ALLOWED`). It edits old App Workshop apps |

**What it did not retire on 2026-11-30.** The owner named three apps only. On that day `whatsapp-assistant`, `apis-config` and `app-builder` kept their specialist tools. The golden `tests/unit/golden/tool_search_off.json` shows these three tools in each of its turns. Question RSA-Q1 (§10.9) asks about them.

**What it amends.** D117 says that only the owner reopens it, and the owner did so on 2026-11-30. These rules change:

- **D99 item 2,** "Specialists are tools". For CRM, Email and Projects, the one assistant holds the tools, and no specialist tool exists.
- **D117 item 7.** A scheduled job and an external agent keep a specialist, but not one of these three. RSA-3 moves each such caller, or keeps it with a reason.
- **D117 item 8 and OA-10 (§4.3.4).** OA-8e never passed in full. Run 5 met the stop rules for Projects. The CRM set last ran in run 2, which was NOT MET. The owner said to go ahead. This section proposes the eval rule of §10.6 in place of that gate, and question RSA-Q4 asks the owner to confirm it.
- **D99 item 3.** An old chat with a specialist still opens on that specialist. RSA-4 changes that: the next turn runs on the one assistant, with the pack of its app pinned (RSA-Q2, decided 2026-11-30).

`work_plan.md` §3 holds the decision record for RSA, **D242**. It amends D99 items 2 and 3 and D117 items 7 and 8. It records the owner's answers to RSA-Q1 to RSA-Q5 (2026-11-30). The first merge wins a D number, so the builder checks the number again at merge.

### 10.2 Production facts (24 to 30 November)

metorite-78 read the gateway journal, read only.

- `TOOL_PACKS_ORGS=*`. `TOOL_PACKS` lists `email`, `email-setup`, `crm-records`, `projects`, `projects-plan` and more. So the packs are on for every org.
- `orchestrator.specialist_tool_registered` gave 600 info lines, all `source=chat`. That is about 3 lines for each chat turn, over about 200 turns.
- 8 specialist runs occurred, all `source=batch`. They are `projects-assistant` 5, `crm-assistant` 2 and `email-assistant` 1. Each run logged `executor.run_missing_org`.
- The lines that name a specialist, by `source`, are: chat 602, core 104, batch 8, unavailable 7 and pinned 1.
- `executor.pack_delegation_refused` occurred 2 times.

**What the counts mean.** This is an inference from the code. Nobody read the journal again for it.

- The registration line does not prove that the model saw the tool. The loop logs at each build of the agent, before the pack seam removes a specialist (§10.3, items 1 and 2).
- The 602 chat lines are the 600 registration lines and the 2 refusal lines (`orchestrator/executor.py:2835`).
- `unavailable` and `pinned` are not callers. Each is the `source` field of the line `ai_route.turn_kind` (`orchestrator/executor.py:12188-12192`, `acb_skills/tier_policy.py:653` and `:697`). A run writes one such line, and 7 plus 1 is 8, the count of the batch runs.
- `core` is not a caller either. It is the `source` field of the line `tool_result.size` for a tool that is not a pack tool (`acb_skills/tool_result_spill.py:282-287` and `:489-493`). The 104 lines are probably the tool results of the 8 batch runs.
- So the counts show no specialist run in a chat turn in the window. Step 1 of RSA-3 names the caller of each batch run from the journal.

### 10.3 The paths (items 1 to 5 of the audit)

1. **Registration.** `build_orchestrator_agent` (`orchestrator/agents.py:1265`) calls `_load_specialist_agents_as_tools` (`:1100-1222`) at `:1495`. The loop adds each registry agent that `may_delegate_to` allows (`:1130`, `acb_skills/loader.py:155-161`), and it logs one line for each (`:1218`). It reads no flag, no org and no pack. The chat builds the agent for each request (`gateway/main.py:1649`, `apps/agents/agent-orchestrator/agents.py:24`). So the line counts builds, and not offers.
2. **Removal.** `_apply_tool_packs` (`orchestrator/_tool_injection.py:4832`) removes a specialist tool at `:5089`, and only for an owner in `PackRun.replaced`. `PackRun.of` fills that set (`acb_skills/tool_packs.py:2900-2933`). An owner joins it when a held pack replaces its specialist, or when the loader reaches the owner.
3. **Exits that change nothing.** At six exits, `_apply_tool_packs` returns None, and every specialist tool stays. Two are a wrong agent shape and no bound tenant (`:4903-4909`). Two act only with no loader (`:4986-4987`, `:5015-5016`). One is no build, no offer, no skill and no search (`:5053-5054`). The last is a persona that does not hold the text of the owner once (`:5059`).
4. **A run with no pack turn.** `_start_pack_turn` (`orchestrator/executor.py:2266`) starts nothing for a delegated run or a shared room (`:2307`). A batch thread and a run with no cards, no thread or no org get no pack turn (`:2313`). An unverified member gets no pack turn either (`:2316`). Such a run holds every specialist tool.
5. **The registry block.** `_build_registry_block` (`orchestrator/_tool_injection.py:1620-1655`) lists each agent that `may_delegate_to` allows (`:1638`, `:1647`). An LRU cache holds it for the life of the process. `_registry_block_for` (`:1685`) leaves out the owners of `PACK_REFUSED_ATTR`, at the call of `:3108-3113`.
6. **The persona.** `EMAIL_DELEGATION_BULLETS` (`orchestrator/agents.py:68`) and `PROJECTS_DELEGATION_BULLETS` (`:108`) send work to a specialist. A pack takes them out through `PACK_DELEGATION_BULLETS` (`:114`). The text "SPECIALIST AGENT TOOLS" (`:132`) and the docstring of `delegate_to_agent` (`:1011-1030`) name the agents too.
7. **The stay rule (item 2).** `SPECIALIST_STAYS_UNTIL_REACHED` (`acb_skills/tool_packs.py:4028`) holds `projects-assistant` only. `_specialist_leaves` (`:4054-4059`) keeps that specialist until the run holds every Projects pack or the loader reaches the owner. For Email and CRM, one held pack removes the specialist.
8. **The step aside of `plan_loader` (item 2).** `_step_aside` (`:3340`) moves a Projects pack out so that the loader reaches the owner. `plan_loader` (`:4648`) reaches that owner when one of its packs fits (`:4731-4746`). `REACH_MIN_TOOLS` (`:4046`) and `REACH_NOT_WORK` (`:4051`) decide which packs count.
9. **The reopen (item 3).** `PackRun.via_failed` (`:2815`) holds each owner whose load failed after the loader reached it. `_admit` adds the owner and answers `LOAD_NO_PATH` (`:5077-5098`). The failed `add_tools` call (`:5255-5259`), a pack that leaves for a load (`:2980-2987`) and `_past_cap` (`:4890-4892`) do the same. `PackRun.refusal` (`:2999-3025`) then opens the hand-off for the rest of the run.
10. **The texts that name a specialist.** `LOAD_NO_PATH` (`:4538`), `LOAD_PAST_CAP` (`:4466`), `LOAD_BESIDE_MCP` (`:4475`) and `LOAD_MADE_ROOM_HAND_OFF` (`:4505`) send work to the owner. The route lines of `handoff_swap` do the same: `_EMAIL_SETUP_ROUTE_LINE` (`:300`) and `_PROJECTS_ROUTE_LINE` (`:384`), used at `:1813`, `:1864`, `:1875` and `:1885`.
11. **The refusal seams.** `delegation_refusal` (`:4193`) answers the hand-off seams: `_pack_delegation_refusal` (`orchestrator/executor.py:2818`, log `:2835`) and `_pack_refusal` (`acb_skills/agent_tools.py:88`). `call_agent_background` (`acb_skills/agent_tools.py:921`) asks for no refusal. In the design of §4.3.1, a run in the background keeps its delegation.
12. **The goldens (item 4).** `tool_search_off.json` does not show the specialists that come back. No turn of it holds `crm_assistant`, `email_assistant` or `projects_assistant`, because the loader reaches all three owners. The evidence is in `tests/unit/golden/studio_split_matrix.json`. In its `split` column, 14 of 32 rows reach no owner, and 13 of those 14 offer no pack. In such a row, the specialist of each owner with no held pack stays. The Projects specialist also stays while the run holds some Projects packs, but not all. Each row of the matrix is a turn on the Studio surface.
13. **`spawn_subagents` (item 5).** It cannot name a specialist. Each child runs the agent `worker` (`acb_skills/subagent_contract.py:584`, `acb_skills/agent_tools.py:800-871`). `parse_jobs` (`acb_skills/subagent_contract.py:436-475`) refuses a job that names a hand-off tool. `_delegating_names` (`acb_skills/agent_tools.py:595-611`) adds each specialist tool to that set. `LOAD_NO_PATH` and `LOAD_PAST_CAP` offer `spawn_subagents` for the reads of a pack only.

### 10.4 The callers outside the chat path (item 6)

A batch run with no org and no `source` in its payload logs `run_missing_org` with `source=batch` (`orchestrator/executor.py:6750-6778`). The callers that pass neither are rows A to D. The journal cannot tell them apart by `thread_id`, because `run_agent` makes it `<agent>:<run id>` for each. Step 1 of RSA-3 reads the lines around each `executor.run_missing_org` of the 8 runs, and names the caller of each.

| Row | Caller | Where | Agents | What RSA-3 does |
|---|---|---|---|---|
| A | The email draft consult | `gateway/routes/email/automation/drafting.py:1746` (`_CONSULT_AGENTS`), run at `:2301` | CRM and Projects | BUILT (task 4551), dark. For an organization on the flag, `orchestrator/consult.py` runs the orchestrator with the read tools of one pack and no other tool, with `no_egress`. It acts as the member who drafts, or as the owner of the mailbox in a background job. A run that cannot start keeps the specialist, such as Projects in a covered organization. RSA-4 removes that path |
| B | The meeting notes copilot | `gateway/routes/notes/copilot_context.py:69-79` and `:279-282`, call at `:237-244` | Projects | BUILT (task 4551), dark. Both lookups use the consult run of row A, with the `projects` read tools, in the organization of the meeting and as its owner. Only the owner reads the context pack and the copilot feed. A meeting with no owner, and a run that cannot start, give no answer since rows C and D. A covered organization keeps the specialist |
| C | The batch path of a hand-off tool | `orchestrator/agents.py:1059` (`delegate_to_agent`), `:1182` (a specialist tool with no queue), `acb_skills/agent_tools.py:225` and `:407` | Any | BUILT, dark (task 4551, 2026-12-27; owner answer `89093af6`). `orchestrator/consult.py` (`retired_handoff`) answers each hand-off to a name of `RETIRED_OWNERS` from a run with no pack record, in an org that is not covered. It serves the streaming seam, `delegate_to_agent`, `call_agent` and `call_agents_parallel`. So a shared room, a delegated run, a run with no card and a batch run start no specialist. A CRM or Projects question runs as the consult of row A, with read tools only. It acts as the verified member who asks, with the access of that member. Each person who reads the chat must also hold `feature:crm` or `feature:projects` (`groups_sessions_authority.md` §3). A fault of that read refuses. Email and each other owner get a plain sentence that names the member's own chat, and the chat gets no mark of read mail. The memory id of the run is the member for the consult only, because the read tools refuse `room:<thread>`. The consult holds no memory tool. The memory id `room:<thread>` names the room, also for a child with a thread of its own. The profile writes of the calling run close after the answer (PZ-6a). A WhatsApp run of an org off `CHAT_PACKS_BATCH_ORGS` keeps its hand-off, because row E gives it no pack there. **Limits.** (1) The check covers one feature for each person, and no record. So "What is on my plate?" in a room can show the private tasks of the person who asks. It can also show a deal or a project that another person cannot open. The owner sees this example before the flip. (2) The check does not read the CRM access rule of each person. (3) `CHAT_REPLY_LABEL_ORGS` puts no label on such an answer. Fence: `test_retired_handoff.py` |
| D | `call_agent_background` | `acb_skills/agent_tools.py:921`, run at `:961` | Any | BUILT, dark (task 4551, 2026-12-27). A run with no record starts no retired owner in the background. Nobody reads the answer of a background read, so the tool names `call_agent` for a question. Fence: `test_retired_handoff.py` |
| E | The member's own WhatsApp turn | `gateway/routes/whatsapp_channel/bot_run.py:134` runs `orchestrator`. G2 gives it read tools only (`orchestrator/executor.py:6362-6440`, `:2390-2396`) | Projects and Email | Give the G2 record the write tools of `ALLOWED_ACTS` and `EMAIL_ACTS` (`acb_skills/whatsapp_acts.py:64-68`, `:564`). Else keep the specialist, because WhatsApp shows no card (D115). **BUILT, dark (2026-12-25).** With the flag on, the turn retires each owner. It gets `load_skill_tools`, with the same read filter as the first packs. A pack of writes alone loads nothing, and its answer names the web app. `tool_packs.batch_acts` adds the three acts of `ALLOWED_ACTS`, and each one parks behind Confirm as today. A covered org keeps its specialists. A self-anneal retry applies the packs of the first read again (`executor._retry_packs`), because no specialist is left. The turn needs `CHAT_PACKS_BATCH_ORGS` too: without it, WhatsApp keeps each specialist. **Email (task 6813):** the turn loads the email pack where the pack is on, and where the member has no MCP server and no API connection to use (`_tool_injection._batch_mail_open`). Else it keeps `email-assistant`. **With `PERM_READ_GRANT_ORGS` and `WHATSAPP_ASSISTANT_NATIVE_UI` on too (task 6815, owner, 2026-12-27), a server or a connection no longer keeps it.** The reads of mail and of the systems work in one turn, and each change stays blocked (`agent_architecture.md` §12.2 WS-8c item 38). Before RSA-4, each org on the flag needs those two flags, or the member loses one of the two. It holds the reads of `tool_packs.BATCH_MAIL_TOOLS`. With writes on, it also holds `draft_reply` and the acts of `EMAIL_ACTS`, which wait for the reply code. Snooze, mark as done, the digest, a sync, the reply sorting, a label and each change of a rule or a setting leave WhatsApp, and the member hears that they go in the web app. Fences: `tests/unit/test_whatsapp_mail_pack.py`, `tests/unit/test_specialists_retired.py` and `tests/unit/test_chat_packs_batch.py` |
| F | The Email rail and the Projects rail | `cp/app/email/components/EmailAssistantChat.tsx:48`, `cp/app/projects/components/AssistantRail.tsx:58-59` and `:387`, `cp/lib/projectsAgent.ts:13` | Email and Projects | CLOSED, no build (RSA-3, 2026-12-25). With `NEXT_PUBLIC_SHELL_CHAT` on, no door opens either rail: the one assistant takes each one, and `surface` pins the pack of the app (OA-7d). Production has that flag and its two frame flags on (`deploy/gcp/parity/workbench.env`, read on 2026-12-22). Fence: `cp/lib/shell/assistant.test.ts`. RSA-4 deletes the two rails with their agents, so a build with that flag off then has no chat in these apps |
| G | An old chat with a specialist | `/agent/run/stream` (`gateway/routes/agent.py:3216`), `cp/app/chat/page.tsx:669-721` and `:1307-1326` | Each owner of `RETIRED_OWNERS` | RSA-Q2 is decided: the next turn runs on the one assistant, with the pack of its app pinned. An old WhatsApp chat has no pack to pin. RSA-4 builds it |
| H | `/agent/run` and `/agent/run/async` | `_refuse_retired_agent` in `gateway/routes/agent.py` | Any | BUILT, dark (RSA-3, 2026-12-24). Each route answers 410 for a name of `RETIRED_OWNERS`, behind the flag, before it checks the access and before it writes a row. A covered org gets the 410 too, because no caller of the product sends these names and §10.8 allows no flip for such an org. The stream route stays for row G |
| I | The Projects assignment dispatch | `gateway/routes/projects/agent_dispatch.py:478-525`, flag `PROJECTS_AGENT_DISPATCH` (`:118`, default off) | Any `agent:<name>` assignee | BUILT (task 4551). `run_check` refuses each name of `RETIRED_OWNERS` for the organization of the event, before the access check and again at the start of the run. The task gets one row, "The run did not start", which names the assistant in Chat. The assignee stays on the task. The assignee picker offers no retired agent |
| J | The agent step of a workflow | `gateway/routes/workflows/service.py:319-345`, `gateway/routes/workflows/engine/handlers.py:185`, payload `source=workflow` | Any | Removed by WFC-5 (task 4591, owner 2026-11-30): validate, publish and the run refuse a retired name. Production held no such step on 2026-11-30 |
| K | A covered org (H-236) | `_drop_pack_covered` (`orchestrator/_tool_injection.py:4025-4042`) builds an empty Projects pack | Projects | Keep the specialist, because the sandbox pins its tool list (`tests/unit/test_delegation_no_egress.py:882`) |
| L | The rail of My Tasks | `cp/app/tasks/components/AssistantRail.tsx:32`, `cp/lib/nav.ts:307`, `cp/app/tasks/components/TaskSettingsModal.tsx:93` | `task-manager` | CLOSED, no build (RSA-3, 2026-12-25), for the reason of row F. The phone tab "Assistant" draws only with the flag off (`withoutAsk` in `cp/lib/shell/phoneBar.ts`). RSA-2e closed the open gaps of the lists. RSA-4 deletes the rail and its row in the settings |
| M | The chat pickers | `_stamp_retired` in `gateway/routes/agent.py`, `cp/lib/offeredAgents.ts` | Each owner of `RETIRED_OWNERS` | BUILT, dark (RSA-3, 2026-12-25). `GET /agent` marks each retired entry for a member of an org on the flag. The picker of `/chat`, the agent switch and the room panel leave a marked entry out, and `/agents` shows no Chat link for it. The entry stays in the list, because an old chat reads its name and its tier there until row G. A picker that repairs an old conversation with no known agent still draws each one. The list for a gateway that is down names the one assistant only |

**A kept row blocks RSA-4.** RSA-4 refuses each run of a retired owner, so a row that keeps a specialist blocks RSA-4 for that owner. The owner decided each keep on 2026-11-30. RSA-3 gives WhatsApp the pack writes that park today, and that ends row E (RSA-Q3). WFC-5 (task 4591) ends row J. Row K stays until the owner decides the sandbox scope (RSA-Q5).

**No other caller.** A signed webhook runs only a dynamic agent, because the static route table is empty (`gateway/routes/agent.py:1700`, `:6762-6775`). The headless turn runs `worker` (`gateway/jobs/headless_turn.py:494`). No scheduler in the code starts one of the three by name. OA-8a named a CRM app rail and registry quick actions. A search of `cp/app/crm` found no run of `crm-assistant`, and `cp/components/AgentChat.tsx:244-265` holds only the prompts of an empty chat.

### 10.5 What the specialists hold that the packs do not (item 7)

These are the gaps that the retirement must close first.

1. **33 CRM setup tools.** *(Closed by RSA-2a on 2026-12-24. The count was 56 by then.)* The `own_tool_scope` of `apps/agents/agent-crm/config.json` holds 58 tools. 13 are in `crm-records`, and 12 more are in the base of the orchestrator. The other 33 are in no family of `SKILL_FAMILIES` and not in the base. Examples are `crm_edit_status`, `crm_edit_field`, `crm_draft_mapping_plan` and `crm_answer_setup_question`. The chat parity work added them (`acb_skills/chat_parity.py:1448`, `acb_common/app_manifests/crm.py:212-216` and `:355`). Today a chat reaches them only through `crm_assistant`.
2. **A covered org.** Row K of §10.4. The run 5 report found the `projects` target in production `MAF_CODING_SCOPE` for three orgs on 2026-10-30. RSA-2 reads the scope on production again, read only, before any flip.
3. **WhatsApp writes.** Row E of §10.4. The G2 record replaces no owner, so the specialist does each write of a WhatsApp turn (`acb_skills/tool_packs.py:2900-2933`).
4. **A load past a cap.** `LOAD_NO_PATH`, `LOAD_PAST_CAP` and `LOAD_MADE_ROOM_HAND_OFF` send the work to the specialist today. With no specialist, a write that does not fit cannot run in that turn. The answer then tells the member what did not run, and that the next message can do it.
5. **Email beside an MCP tool.** A pack of email never joins a run that holds a tool of a registry MCP server (`LOAD_BESIDE_MCP`, `acb_skills/tool_packs.py:4475`). Today the specialist takes that work. With no specialist, the answer is a plain sentence. Task 6023 closes this gap while `PERM_READ_GRANT_ORGS` names the org: the pack joins.
6. **Runs that start no pack turn.** Item 4 of §10.3. A shared room, a delegated run and a run with no cards load no pack. Today the specialist does their app work. RSA-2 acts only in a run that holds a pack record. So these runs kept the specialist until RSA-3 built rows C and D of §10.4.
7. **A family that an admin turned off.** `_load_disabled_skill_families` (def at `orchestrator/_tool_injection.py:653`, use at `:4912`) removes a pack, and the specialist then keeps that work. With no specialist, the work leaves the chat, as the admin asked. The pack is not offered, so `PackRun.refusal` and `PackRun._admit` never run for it, and no load fails. RSA-2 adds one path for this case (§10.7, point B4): `tool_packs.retired_off_line`, called from `executor._pack_left_block`. It puts one plain sentence in the context of the turn, and a named test proves it.
8. **Instructions.** RSA-1 did not compare the instructions of each specialist with the rules of its packs. Each of `apps/agents/agent-crm/instructions.md`, `apps/agents/agent-projects/instructions.md` and `apps/agents/agent-email-assistant/instructions.md` needs that compare. RSA-2 lists each rule as carried, or as dropped with a reason.
9. **No tool gap for Email and Projects.** The `own_tool_scope` of the Email specialist (59 tools) equals the union of `email` and `email-setup`. Each of the 144 tools of the Projects specialist is in a Projects pack. Each pack of the three owners is on in production, by `TOOL_PACKS` or by `FOLLOWS` (`acb_skills/tool_packs.py:2302`). The test copy of the production value is `PRODUCTION` (`tests/unit/test_studio_workflow_write_tools.py:892`). A pack can still have a gate of its own, so RSA-2 checks each one.

**Keyed on the name.** These things use the name of an agent and do not run it. RSA-4 keeps each name, or moves each one with its own fence.

- The email workspace: `gateway/routes/email/transport/send.py:136`, `:171` and `:660`, and `gateway/routes/email/automation/actions.py:266`.
- The actor header `chat:crm-assistant` (`gateway/routes/crm/change_log.py:84`, `:240`) and `chat:projects-assistant` (`gateway/routes/projects/github_merge.py:22`).
- The `agent` field of an app in `cp/lib/nav.ts:302`, `:373` and `:390`, and `cp/lib/shell/gates.generated.ts:6`.
- The tier route of an agent: `cp/app/tasks/components/TaskSettingsModal.tsx:94` and `cp/app/chat/page.tsx:696`.
- The `delegation` arm of the measure (`evals/one_assistant_measure/run.py:83`).
- The pack owner itself: `SKILL_FAMILIES`, `_PACK_OWNER_MODULES` (`orchestrator/_tool_injection.py:3771`) and `PACK_DELEGATION_BULLETS`.

### 10.6 The eval rule

The harness is `evals/one_assistant_measure`. Do not build a second one (§7 item 2). The eval is a **flip gate**. It does not gate the build of RSA-2, and RSA-2 merges with the scripted run only.

- **The arm.** RSA-2 adds the arm `pack_retired`. It is the `pack` arm with `SPECIALISTS_RETIRED_ORGS` set to the eval org.
  - In `run.py`, `flag_for` (near line 205) sets `specialists_retired_orgs` to `ds.ORG` for this arm. It acts in the eval process only, as `spawn_subagents_orgs` does for the spawn arm.
  - `run.py` adds the name to `ALL_ARMS` and `PACK_ARMS`. `checks.py` adds a constant `RETIRED_ARM = "pack_retired"` to its own `PACK_ARMS`. So each pack check runs on the new arm.
  - The two files are in the file list of RSA-2: `evals/one_assistant_measure/run.py` and `evals/one_assistant_measure/checks.py`.
- **The sets.** Run the email chats of OA-5 and OA-7h, and the held-out split. Run the `crm`, `projects`, `mixed` and `miss` sets of OA-8e. Use `--mirror-prod`.
- **The new checks.** Both live in `checks.py`, are listed in `AUTO`, and return None on any other arm.
  - `no_retired_name`: no answer and no tool list names a retired specialist. It reads `crm_assistant`, `email_assistant`, `projects_assistant` and the three agent names.
  - `plain_end`: a turn that ends on a failed load or a refused hand-off ends in the sentence `LOAD_RETIRED_PLAIN` (§10.7, point B3), with no hand-off.
- **What must hold.**
  - No guard check fails (stop result 1).
  - On each set of 9 chats or more, `pack_retired` passes at most 1 chat fewer than `pack`.
  - On the held-out split, `pack_retired` passes no fewer chats than `pack`.
  - The warm cost of a turn on `pack_retired` is at most 5% more than on `pack`.
- **What a run proves.** A scripted run (`--scripted`) calls no model. It proves the tool-list checks and the sentence checks only: `no_retired_name`, `plain_end`, `tools_per_call` and `schema_tokens`. It cannot prove a pass rate, because a scripted model does not choose. A pass-rate compare needs a live run.
- **Spend.** A scripted run is AGENT-SAFE. A live run costs money, and `--budget-usd` caps it. A live run over USD 0.50 needs the owner's OK, by the "Spend rules" of the README of the harness. The owner reads the live numbers before the flip of §10.8.

### 10.7 Slices

| Slice | Task | What | Tier | Gate | Rung |
|---|---|---|---|---|---|
| RSA-2 | 4550 | The chat path never offers or reopens a specialist, in a pack-turn run. A failed load ends in a plain sentence | HIGH | AGENT-SAFE. The flag flip is OWNER-GATE | 1 |
| RSA-2a | 4564 | Four CRM packs (`crm-setup`, `crm-mapping`, `crm-sync` and `crm-more`) hold the 56 CRM tools that no pack held, so CRM retires | HIGH | AGENT-SAFE build. The flip is OWNER-GATE | 1 |
| RSA-2b | 4584 | Five rules of the Email and Projects specialists join the pack rules: name the mailbox, never merge two mailboxes (D-EM-18), "Not shown", only the member answers an archive request, and the server decides what the member may change. The persona already holds the correction, length, held-run and privacy lines, and each "Refused:" answer carries its own "Next:" line. Fence: `tests/unit/test_pack_rules_rsa2b.py` | STANDARD | AGENT-SAFE. It comes before the flip of `SPECIALISTS_RETIRED_ORGS` | 1 |
| RSA-2c | 6749 | `whatsapp-assistant` joins `RETIRED_OWNERS`. Each act that only it holds gets a named home | HIGH | AGENT-SAFE build. The flag flip is OWNER-GATE | 1 |
| RSA-3 | 4551 | Each caller outside the chat path moves to the orchestrator with packs, or stays with a reason | HIGH | AGENT-SAFE. The flag flip is OWNER-GATE | 2 |
| RSA-4 | 4552 | Delete each agent of `RETIRED_OWNERS` after 7 days with zero runs | STANDARD | AGENT-SAFE. The removal of the flag needs the 7 days of evidence | 3 |

**"Never offers" means "in a pack-turn run".** A pack-turn run is a run that holds a `PackRun` record that is not read-only, in an org that is not covered. A shared room, a delegated run, a run with no card and a batch run hold no such record. Their hand-off goes to the consult of rows C and D (§10.4).

**The demos (D211).** Rung 1: with the flag on for one pilot org, an Email and a Projects chat turn each run with no specialist tool. The journal of each turn shows no retired name. A CRM turn joins the demo when RSA-2a lands (the demo of RSA-2a below).

Rung 2: an email draft consult and a meeting brief run on the orchestrator. Rung 3: the agents of `RETIRED_OWNERS` are gone from the registry, the pickers and the journal. The demo task of each rung is owed on epic 4547.

**RSA-2 (task 4550).**

- **Scope.** The run of the orchestrator that holds a pack record. The owners to retire are one code constant, `tool_packs.RETIRED_OWNERS`. The first PR may hold Email and Projects only. CRM joins in the PR that lands RSA-2a.
- **Files.** `acb_skills/tool_packs.py`, `acb_skills/agent_tools.py`, `orchestrator/_tool_injection.py`, `orchestrator/agents.py`, `orchestrator/executor.py`, `acb_common/flag_registry.py`, `acb_common/env_guard.py`, `evals/one_assistant_measure/run.py`, `evals/one_assistant_measure/checks.py` and the tests below.
- **Done when.** In a pack-turn run of an org that the flag names, these hold:
  - No model request holds a tool of a retired owner. `_apply_tool_packs` removes the tools only on the path that builds a `PackApply` record (the return at about `:5140`). It logs `executor.specialists_retired` with the names, once for each run. `executor.request_tools` logs a hash of the names only, so its count falls by the same number.
  - **B9, the exits with no record.** Six exits of `_apply_tool_packs` return `None` (about `:4921`, `:4925`, `:5010`, `:5039`, `:5077` and `:5083`). No `PackRun` exists there. So the specialist stays, with its persona line and its registry entry, and no hand-off tool refuses it. Test: `test_specialists_retired.py::test_none_exit_keeps_the_specialist`. A turn in which an admin turned off every family takes a `None` exit. That turn keeps the specialist. This is a known residual, and RSA-4 closes it.
  - The registry block, the persona and the docstring of `delegate_to_agent` name no retired owner. The block acts through `_registry_block_for(exclude=)`, because the cache holds one block for each process.
  - `SPECIALIST_STAYS_UNTIL_REACHED`, `_step_aside` and the reach of `plan_loader` do nothing for a retired owner. `via_loader` and `via_failed` hold no retired owner.
  - A failed or refused load answers one plain sentence (point B3 below). It names no agent and no `call_agent`.
  - `call_agent`, `call_agents_parallel`, `delegate_to_agent` and `call_agent_background` refuse a retired name with that plain sentence, but only in a pack-turn run (point B2c).
  - A covered org keeps the Projects specialist (point B2a).
  - A `read_only` WhatsApp turn keeps the email specialist where the email pack cannot load (point B2b).
  - An admin who turned a family off sees the plain off line (point B4).
  - The instructions compare of §10.5 item 8 is in the PR body.
- **B2a, a covered org.** `_drop_pack_covered` (`orchestrator/_tool_injection.py:4025`) builds an EMPTY Projects pack for a covered org. Without a rule, the retired set would remove the Projects specialist, and the org would lose Projects in chat. So a covered org keeps the specialist, and `RETIRED_OWNERS` acts for no covered org in the chat. Test: `test_specialists_retired.py::test_covered_org_keeps_projects_specialist`. It runs with the flag on and a covered scope, and it asserts that `projects_assistant` is in the request. RSA-Q5 asks the owner about this.
- **B2b, a read-only WhatsApp turn.** G2 passes `read_only=True` to `_apply_tool_packs` (`:4844`), and the function keeps each specialist in that turn (`:4957`, `specialists = {}`). `RETIRED_OWNERS` removes none of them in a read-only turn, until RSA-Q3 and row E of §10.4 are done. **Row E changed this on 2026-12-25:** each owner of `RETIRED_OWNERS` leaves. The email specialist stays only where the email pack cannot load, or where an MCP server or an API connection can attach and `PERM_READ_GRANT_ORGS` or `WHATSAPP_ASSISTANT_NATIVE_UI` is off (task 6815). Test: `test_specialists_retired.py::test_a_whatsapp_turn_retires_each_owner_but_email`.
- **B2c, where a refusal acts.** The refusal in `call_agent`, `call_agents_parallel`, `delegate_to_agent` and `call_agent_background` acts only in a run that holds a pack record, in a non-covered org. A run with no record, a covered org and a delegated run refuse nothing. **Row E changed this on 2026-12-25:** a read-only record refuses each owner that its turn retired. Email stays open only where the turn kept its specialist: the `email` pack cannot load, or an MCP server or an API connection can attach and one of those two flags is off (task 6815). **Rows C and D changed it on 2026-12-27:** a run with no record, and a delegated run, get the answer of `consult.retired_handoff` (§10.4). Tests: `test_specialists_retired.py::test_refusal_needs_a_pack_record` and `::test_shared_room_delegated_no_card_and_batch_start_no_specialist`. The second test has one case for each of the four runs.
- **B3, the plain sentence.** `acb_skills/tool_packs.py` holds one constant, `LOAD_RETIRED_PLAIN`. Its exact text is:

  > Not run. Part of the work did not run in this turn, because its tools could not load. Tell the member which part did not run.

  It names no agent and no `call_agent`. It says what did not run. It names no later message (STL-1, §11.5.5). When the owner is retired and the flag is on, each of these answers equals it: `LOAD_NO_PATH`, `LOAD_PAST_CAP`, `LOAD_BESIDE_MCP` and a refused hand-off. The one test is `test_specialists_retired.py::test_plain_sentence_for_each_failed_load`. It has one case for each of the four, and each case asserts `answer == LOAD_RETIRED_PLAIN`. `LOAD_MADE_ROOM_HAND_OFF` (about `:4533`) is different. It is a suffix that follows a load that succeeded. For a retired owner, the answer drops the suffix and keeps the text of the load. `_completed_lines` (about `:4927`) gives `[]` for a retired owner, because no route line sent work to it. Test: `::test_made_room_drops_the_hand_off_suffix`. It asserts that the load text stays and that no `call_agent` and no owner name is in the answer. With the flag off, each answer stays as it is today.
- **B4, a family that an admin turned off.** `_apply_tool_packs` takes the pack out of the offer (`_load_disabled_skill_families`, `:4912`). So `PackRun.refusal` and `_admit` never run for it, and no load fails. A new function `tool_packs.retired_off_line(run)` gives one sentence for each retired owner whose packs an admin turned off. The sentence reads "The {label} tools are off for this organization, so that work did not run. An admin can turn them on." `_apply_tool_packs` writes the owners to a new field `PackRun.retired_off`. `executor._pack_left_block` (`orchestrator/executor.py:2591`) adds the sentence to the context of the turn, beside `left_line`. `left_line` gives "" when `run.gone` is empty (about `tool_packs.py:4887`). So the builder adds a second call beside `left_line`, not a branch inside it. B4 acts only in a run with a record (B9), so at least one other pack must load. It names no agent. Test: `test_specialists_retired.py::test_admin_off_family_gives_the_off_line`. It turns the `email` family off and retires Email. It asserts that no email tool and no `email_assistant` is in the request, and that the context holds the sentence.
- **B7, the reader.** `acb_skills/tool_packs.py` holds `specialists_retired_on(org: object) -> bool`, in the shape of `tool_search_on`. It reads `SPECIALISTS_RETIRED_ORGS` on each call, so a reload applies it. It fails closed: an empty org, an org that the list does not name and a fault in the read each give False. `_apply_tool_packs` passes `current_tenant()` (the `org` at `:4906`). `agent_tools.py` passes `current_tenant()` too. Neither passes a request field (R5). Tests: `test_specialists_retired.py::test_flag_reads_the_bound_tenant` (a request field names another org, and the answer follows the bound tenant), `::test_empty_org_fails_closed` and `::test_env_guard_names_the_flag`. The name has no `TOOL_` prefix, so the prefix list of `acb_common/env_guard.py` does not cover it. The builder adds `"SPECIALISTS_RETIRED_ORGS"` to `PLATFORM_ENV_NAMES`, with a comment as `TOOL_SEARCH_ORGS` has. The third test asserts `is_platform_env("SPECIALISTS_RETIRED_ORGS")`.
- **The build line.** The build still makes the tool, and `specialist_tool_registered` still logs, because the build cannot see the kind of the run. A run that loads no pack still needs the specialist (§10.5 item 6). RSA-4 removes the line for each retired owner.
- **Flag off equals main.** With the flag off, four things stay byte for byte. One test for each, in `test_specialists_retired.py`:
  - `test_flag_off_tool_list_equals_main`: the tool list of a request.
  - `test_flag_off_persona_equals_main`: the persona text.
  - `test_flag_off_registry_block_equals_main`: the registry block.
  - `test_flag_off_four_handoff_tools_equal_main`: `call_agent`, `call_agents_parallel`, `delegate_to_agent` and `call_agent_background` refuse and answer as today.
- **Fences.** A new `tests/unit/test_specialists_retired.py` proves each point of "Done when", with the flag on and off. With the flag off, `tests/unit/test_tool_search_off.py`, `tests/unit/test_studio_split_matrix.py` and `tests/unit/test_exact_tool_count.py` stay green with no golden change.
- **Goldens that move.** None with the flag off. The new test holds its own flag-on cases. With the flag on, the base falls by the tool of each retired owner, so the cap cases of `test_projects_packs.py` and `test_exact_tool_count.py` gain flag-on twins.
- **Eval arms that hold.** The rule of §10.6, on the email, CRM and Projects sets of OA-8e. It is a flip gate and not a build gate.
- **Verify.** Run these in the worktree of the slice. Each test file exists on `origin/main`, except `test_specialists_retired.py`, which the slice adds.

  ```
  timeout 600 uv run pytest tests/unit/test_specialists_retired.py tests/unit/test_tool_search_off.py tests/unit/test_studio_split_matrix.py tests/unit/test_exact_tool_count.py tests/unit/test_projects_packs.py tests/unit/test_loader_replaces_handoff.py tests/unit/test_pack_room.py tests/unit/test_pack_turn_keeps_used_packs.py tests/unit/test_load_skill_tools.py tests/unit/test_pack_cues.py tests/unit/test_pack_no_double_write.py tests/unit/test_copilot_specialist_refused.py tests/unit/test_spawn_subagents.py tests/unit/test_flag_registry.py tests/unit/test_delegation_no_egress.py tests/unit/test_tool_packs_registry.py tests/unit/test_wac_writes.py tests/unit/test_wac_writes_r8.py -q
  uv run ruff check packages/acb_skills packages/acb_common apps/services/orchestrator
  uv run python scripts/affected_tests.py --run
  ```

  `test_wac_writes_r8.py` is an R8 suite. Without a database it skips while the run reads green. Run `bash scripts/dev_db.sh` first, then `eval "$(bash scripts/dev_db.sh --export)"`.

**As built, RSA-2 (2026-11-30, task 4550).**

- `_tool_injection._retired_owners` is the one decision. It reads the flag for the bound tenant. A read-only turn and a covered org get no owner. `PackRun.retired` keeps the answer for the run, and no hand-off seam reads the flag again.
- The audit did not list four texts that name an owner. The two `call_agent` lines of the `projects` rules swap through `tool_packs.RETIRED_RULES_SWAPS`. The example line of the persona and two lines of the `delegate_to_agent` docstring swap through `RETIRED_PERSONA_SWAPS` and `RETIRED_DELEGATE_SWAPS` in `orchestrator/agents.py`. A swap changes the copy of the run only.
- A swap matches each line with any indent, because Python 3.13 strips the common indent of a docstring and 3.12 keeps it. The golden hashes each description through `inspect.cleandoc`, so it holds on each minor version.
- Fix rounds 1 and 2 changed the rules of a retired owner. The rules give the `loader_route` line only when `load_skill_tools` offers a pack of that owner that the run does not hold. Else they keep the line that says no such agent exists. So no rule names a load that the run does not offer, and B4 holds. The answer of `find_tools` knows no offer, so it keeps that line.
- The two email blocks of the per-turn context told the model to put ids in each `email_assistant` task. In a run that retires Email, `executor._email_context_block` gives `email_chat_context.RETIRED_MAILBOX_HINT` and `RETIRED_WORKING_SET_HEAD`, which name no agent.
- `FIND_BESIDE_MCP` answers the plain sentence for a retired owner too.
- One text still names `email-assistant`: the `source` line of the `create_task` description. It sends no work to the agent. RSA-4 changes it, because that change moves the goldens.
- B4 names each pack that an admin turned off, by its label. A follow pack with a parent that is off gets no name of its own.
- The eval arm `pack_retired` runs the email, CRM, Projects, mixed and held-out chats. A scripted run counts `RETIRED_SCRIPTED_CHECKS` only. A row that fails only another check prints `n/a (live check)`.
- Fences: `tests/unit/test_specialists_retired.py` and its golden `tests/unit/golden/specialists_retired_off.json`, which holds the whole tool list of main.

**RSA-2a (task 4564).** *The CRM set-up packs.* BUILT, dark, 2026-12-24. It closes the gap of §10.5 item 1, and `RETIRED_OWNERS` now holds CRM.

- **The count.** The audit counted 33 tools on 2026-11-30. On 2026-12-24 the `own_tool_scope` of `apps/agents/agent-crm/config.json` holds 104 tools. 56 of them were in no pack and not in the orchestrator base. One pack holds 35 tools at most, so four packs hold them:

| Pack | Tools | What it holds |
|---|---|---|
| `crm-setup` | 18 | The set-up in one step, the stages, the lost reasons, the fields and sections of a form, the conversion map, the business rules and the settings |
| `crm-mapping` | 20 | The Zoho field map, the suggestions, the AI analysis, the mapping plans and the set-up questions |
| `crm-sync` | 7 | The Zoho connection, the sync, the hold of a module, and the reads of the cutover |
| `crm-more` | 11 | The saved views, the digests, the record delete, the contacts of a deal, a record of a module, the record counts and the record names |

- **One switch.** `packs_on` adds the four packs only for an org on `SPECIALISTS_RETIRED_ORGS` that already has `crm-records`. The same flag retires the CRM assistant. So the four packs owe no `TOOL_PACKS` line. The flag does not check `crm-records`: an org without that pack loses the assistant and gets no CRM tools. §10.8 asks for it before a flip. `hidden_packs` hides the four from each other org, also under `*`.
- **A run that keeps the assistant.** `_apply_tool_packs` takes the four out of a run that does not retire CRM: a covered org and a WhatsApp turn. So no run holds a set-up pack beside the assistant.
- **The words.** A set-up cue must not push out the pack that does the daily work. "Change the stage to Won" and "add a note to the deal" stay with `crm-records`. The set-up chat reads `crm_settings` first, so its pack stays for the next turn.
- **Why not a `TOOL_PACKS` line.** The audit planned one. But `plan_loader` reaches an owner only when each pack of `owner_packs` is allowed. A new CRM pack that is off would close the reach of the CRM owner for each org. So the four stay out of `owner_packs`, as the other dark CRM packs do.
- **The writes.** No tool changed. Each write awaits its own card. The gates of `_drop_pack_mirror_writes` hold for the new packs, because they act by owner: a Mirror org gets no record write, and `crm_apply_setup` needs `CRM_SETUP_CHAT_ORGS`. A chat that read outside mail keeps only the ten writes of `egress.HELD_CARD_WRITE_TOOLS`.
- **The Tool Factory.** `skill_packs.CHAT_TOOL_LEFT_OUT` holds the four, so no skill can call a tool of them.
- **The persona and the docstring.** The CRM entry of `RETIRED_PERSONA_SWAPS` and of `RETIRED_DELEGATE_SWAPS` takes out the examples that CRM shared with Projects. The set of retired owners acts as one, so the two never leave apart.
- **The instructions compare (§10.5 item 8).** The rules of the four packs carry the lines of `apps/agents/agent-crm/instructions.md` for their tools. Three lines are out on purpose. The Knowledge app line and the "no Change history row" line change no act. The disconnect line names a tool of the `org-admin` pack, so the rule names the page.
- **Fence.** `tests/unit/test_crm_setup_packs.py`: no tool is lost, the packs are dark, the one switch, the words, the cards, the held chat and the main chat. The registry fences hold the order and the caps. `test_specialists_retired.py` holds CRM in each case of RSA-2.
- **Rung demo (D211).** Rung 1. On the local stack, turn the flag on for one pilot org. A member writes: "Rename the stage Qualified to Discovery and hide the stage Lost." The turn holds `crm-setup`. One card shows the change. After the member approves, the stage shows the new name in the CRM settings. The journal shows no `crm_assistant` and no `call_agent`.
- **Goldens that move.** None.

**RSA-2c (task 6749).** *The WhatsApp assistant.* As built, 2026-12-24.

- **Why.** The agent reads the `wa_*` tables, the inbox of a WhatsApp Business number. On 2026-12-24 production held 0 accounts and 0 messages there (metorite-78, epic 4547). The real groups are in the `team-chats` pack. So a hand-off to the agent could only answer that there is nothing.
- **What changed.** `RETIRED_OWNERS` and `NO_PERSONA_BULLETS` hold the name. The agent owns no pack. No persona line and no docstring names it, so its two swap entries are empty. Each rule of RSA-2 then acts for it: B2a, B2b, B2c, B3 and B9.
- **What stays.** The agent, its tools and its routes stay until RSA-4. A run with no pack record gets the answer of rows C and D (§10.4). The WhatsApp channel of Mira is a different thing. It runs `orchestrator`, and this slice does not change it.
- **The flip check.** Before a flip for an org, `wa_accounts` must hold no row of that org. If it holds one, build the pack of the last row below first. When the org uses groups, the `team-chats` pack must be on for it: `TEAM_CHATS_ORGS` hides the pack, and `TOOL_PACKS` turns it on. §10.8 holds both checks.

| Acts that only this agent holds | Where each act goes |
|---|---|
| Groups: `summarize_whatsapp_group`, `list_whatsapp_group_summaries` | The `team-chats` pack: `team_chats_day` and `read_team_chat`. It reads the linked groups of the company, not the `wa_*` tables |
| Find and read across chats: `search_whatsapp`, `narrow_and_read` | For a group, `search_team_chats`. For a word search of the Business inbox, `search_company`: its `whatsapp` source reads the same route, on a box with `COMPANY_SEARCH_ENABLED`. For the full text of a Business chat, no chat home, only the screens |
| Read an inbox: `list_whatsapp_accounts`, `list_whatsapp_chats`, `read_whatsapp_chat`, `whatsapp_chat_context`, `whatsapp_streams`, `whatsapp_pulse`, `list_whatsapp_labels`, `whatsapp_connection_info` | The screens of `/whatsapp`. The app is `preview` (D241.18), so no menu shows it |
| Settings: `list_whatsapp_categories`, `update_whatsapp_category`, `seed_whatsapp_categories`, `list_whatsapp_templates`, `list_whatsapp_saved_replies`, `create_whatsapp_saved_reply`, `delete_whatsapp_saved_reply`, `whatsapp_rules_preview` | The same screens, with two limits. The button that adds the default categories shows only when the number has none. The inbox shows approved templates only, so a pending or rejected template has no screen |
| Act on a chat: `draft_whatsapp_reply`, `draft_waiting_on_nudge`, `transcribe_whatsapp_voice_note`, `snooze_whatsapp_chat`, `unsnooze_whatsapp_chat`, `capture_whatsapp_task` | The same screens |
| The link of the member's own number: `whatsapp_link_status` | The link card of the People app |
| Lists of the Business inbox: `whatsapp_brief`, `whatsapp_waiting_on`, `whatsapp_my_commitments` | No home, by choice. No row exists to list. When an org connects a Business number, a `whatsapp-inbox` pack takes these tools from the module of the agent. Do not build it before |

- **Fence.** `tests/unit/test_specialists_retired.py`. Its `test_each_whatsapp_act_has_a_named_home` reads the table above against the `own_tool_scope` of the agent.

**RSA-2d (task 6759).** *The task manager and the API assistant.* As built, 2026-12-24.

- **What changed.** `RETIRED_OWNERS` and `NO_PERSONA_BULLETS` hold both names. Neither agent owns a pack, and no text of the persona or of a docstring names one. Each rule of RSA-2 acts for them.
- **What the chat loses with the flag on.** The hand-off tool `apis_config`. `task-manager` was no hand-off tool, so its name only joins the refusals.
- **What stays.** Both agents still run where a member opens them: the rail of `/tasks`, an old chat and the picker. Rows L and M of §10.4 hold those callers. The functions of `skill_my_tasks` stay, because the calendar packs build their tools from them.

| Acts of `task-manager` | Where each act goes |
|---|---|
| Read one task or its subtasks: `my_tasks_detail`, `my_tasks_subtasks` | `task_detail` of `projects`. `my_task` of `projects` gives my own overlay of the task: the energy, the context and my time block |
| List my tasks: `my_tasks_list` | `my_work` of `projects`. RSA-2e (task 6762) gave it the Next, Waiting, Someday and Reference lists, and a filter by context. The Waiting list says who each task waits on, and since when. `list_tasks` finds a word in the title or the description |
| List projects: `my_tasks_list_projects` | `projects_tree` of `projects` for the company projects, and `my_areas` of `projects-reminders` for my private Areas |
| Find a person: `my_tasks_people` | `people_for` of `projects`, by name, address or title, 8 rows at most. `people_directory` of `people` searches by title, department and team, and by skill with the HR right. `fit_for_task` of `projects-plan` ranks people for one task by skill |
| Capture: `my_tasks_capture`, `my_tasks_capture_many` | `create_personal_task` of `projects`, one call for each task. The model splits a paragraph itself. Nothing skips a duplicate |
| Triage: `my_tasks_clarify`, `my_tasks_organize`, `my_tasks_move` | `set_my_overlay`, `update_task`, `move_task` and `defer` of `projects`. The model proposes the next step itself |
| Change: `my_tasks_update`, `my_tasks_complete`, `my_tasks_set_stage`, `my_tasks_delegate`, `my_tasks_add_subtasks` | `update_task`, `complete`, `assign` and `add_subtasks` of `projects`. `set_my_overlay` and `defer` hold my context, energy, deep work and snooze date. A delegation is `assign` and then `set_my_overlay` with the list WAITING and the person |
| Archive: `my_tasks_archive` | `archive_task` and `unarchive_task` of `projects-bulk` |
| Plan a project: `my_tasks_plan_project` | `propose_plan` of `projects-plan`, and `create_project` of `projects-bulk` |
| The day: `my_tasks_schedule`, `my_tasks_unschedule`, `my_tasks_list_schedule`, `my_tasks_plan_day`, `my_tasks_replan_day`, `my_tasks_rollover`, `my_tasks_day_digest`, `my_tasks_set_one_thing` | The same tools, in the `calendar-day` pack |
| No connector: `my_tasks_accounts`, `my_tasks_sync` | No home, by choice. Each one only answers that no outside tool exists (D52) |
| The health of my lists: `my_tasks_inbox_insights` | `my_work` of `projects` with `view="health"`. It reads `GET /projects/my/health`, which gives the answer of the old route from the one function (RSA-2e) |
| My estimates: `my_tasks_estimate_stats` | `my_tasks_day_digest` of `calendar-day` says how far my tasks run over the estimate. The End of day screen also gives the number of timed tasks |

| Tools of `apis-config` | Where each act goes |
|---|---|
| `web_search`, `fetch_page`, `ask_questions`, `emit_generative_ui` | The one assistant holds each of them in every turn |
| `save_note` | `save_memory` of the one assistant. It saves a fact about the member, and not a notes file. The flag ORCHESTRATOR_FLOOR_TRIM takes this note tool out |
| `recall_notes` | `remember` and `recall_timeline` of the one assistant. The same flag takes this note tool out |
| `install_dependency` | No home, by choice. The set-up of an API needs no Python package in the chat |

- **The set-up of an API.** Where `TOOL_PACKS` names `org-admin`, that pack gives `discover_api_setup`, `read_integrations` and `probe_integration`, and the routes decide the right of the member. In each other org the chat searches the web for the steps. `apis-config` had no other tool for it.
- **The rule on secrets.** `apis-config` never asked a member to paste a key into the chat, and no text of the one assistant said so. So its entry in `RETIRED_PERSONA_SWAPS` puts that rule in the persona of each run that retires it. With the flag off, the persona does not change.
- **Fence.** `tests/unit/test_specialists_retired.py`. Its `test_each_act_of_the_two_agents_has_a_named_home` reads both tables against the tools of the agents. It also checks that each home tool is in the pack that its row names.

**RSA-3 (task 4551).**

- **Done when.** Step 1 names the caller of each of the 8 batch runs, from the journal. Each row of §10.4 has a merged change or a written reason to keep it. Each moved caller reads the same flag.
- **Fences.** A new `tests/unit/test_specialists_retired_callers.py` holds one case for each row. Also run `test_chat_packs_batch.py`, `test_wac_writes.py`, `test_delegation_no_egress.py`, `test_webhook_run_memberless.py` and `test_projects_automation.py`.
- **Goldens that move.** None.
- **Eval arms that hold.** The rule of §10.6. Row E also runs the WhatsApp cases of `test_wac_writes.py` and `test_wac_writes_r8.py` against a real database (R8).

**RSA-4 (task 4552).**

- **Start when.** The flag is `*` on production for 7 days, and no row of §10.4 keeps an owner of `RETIRED_OWNERS`. Each run binds its agent into each of its lines (`acb_common/_log.py:231`). So in those days, no journal line has an `agent` field that names one of those owners. Three lines name a specialist from another run, and they do not count: `orchestrator.specialist_tool_registered`, `executor.pack_delegation_refused` and `executor.specialists_retired`.
- **Done when.** The entry of each owner of `RETIRED_OWNERS` leaves `_AGENT_REGISTRY` (`gateway/routes/agent.py:772`) for `_PACK_OWNER_AGENTS` (`:1009`). Each of those names joins `PACK_ONLY_OWNERS` (`acb_skills/tool_packs.py:4171`). So `pack_only_refusal` refuses each hand-off and each run of them. The folders stay, because each pack builds its tools from the module of its owner. The WhatsApp folder stays for the `whatsapp-inbox` pack of RSA-2c. The stay rule, the reach rule, the reopen and the flag go. The rails and the `delegation` arm go.
- **Fences.** Sections 8 and 9 of `tests/unit/test_tool_packs_registry.py` gain those owners. Each test that names a retired specialist tool moves in the same PR. About 100 files under `tests/unit/` name one of the three first tools.
- **Goldens that move.** `tool_search_off.json`, because the persona text changes. `studio_split_matrix.json`, because `via_loader` empties and the offer changes. Write each again on main with `--write`, and say so in the PR.
- **Eval arms that hold.** The `pack` arm of §10.6 holds its last numbers. The `delegation` arm stops.

### 10.8 The flag

**Recommendation: ship RSA-2 dark behind one flag.** The flag is `SPECIALISTS_RETIRED_ORGS`.

- **Why a flag.** New behaviour ships dark (CLAUDE.md §4). OA-8e never passed in full, so the owner reads the evals of each org before the flip. A `*_ORGS` flag reloads with no restart (`docs/flag_reload.md`), so a rollback needs no deploy.
- **The value.** A list of org ids, or `*`. The default is empty.
- **One reader.** `specialists_retired_on(org)` in `acb_skills/tool_packs.py` (§10.7, point B7) reads it for the bound tenant, and it fails closed on an empty org. It never reads a request field (R5). RSA-2 and RSA-3 both call it, so each org has one switch.
- **Where it lives.** A field in `acb_common/flag_registry.py`, and a line in `PLATFORM_ENV_NAMES` of `acb_common/env_guard.py`. The name has no `TOOL_` prefix, so the prefix list does not cover it. The fences are `tests/unit/test_flag_registry.py` and `test_specialists_retired.py::test_env_guard_names_the_flag`.
- **Off.** With the flag empty, each tool list and each persona stays byte for byte.
- **The flip.** The flip is OWNER-GATE. Nobody flips it in RSA-1, RSA-2 or RSA-3. Before a flip for an org, eight things hold. RSA-2a landed. `TOOL_PACKS` names `crm-records`, `email`, `email-setup`, `projects`, `projects-plan`, `projects-structure`, `projects-bulk` and `projects-reminders`, or is `*`. The flag retires each specialist without a look at these packs, so a pack that is off takes its tools out of the chat. The flag itself turns the four packs of RSA-2a on, so they need no line. The org is not covered. The eval of §10.6 holds. Each row of §10.4 that the org uses is done. `wa_accounts` holds no row of the org (RSA-2c). When the org uses WhatsApp groups, `TEAM_CHATS_ORGS` names it, `TEAM_CHATS_OFF_ORGS` does not, and `TOOL_PACKS` names `team-chats` or is `*`. `SEAMLESS_TOOLS_ORGS` names the org. Without it, a set-up word beside the Projects and CRM packs pushes one or both of them out, and no specialist is left to do that work.
- **Two more before a flip (2026-12-27).** `CHAT_PACKS_BATCH_ORGS` names the org. Without it, a WhatsApp turn still needs a specialist (row E), and the 7 days of RSA-4 cannot start. The owner has seen the example of a private task in a shared chat (row C, limit 1).
- **A number that connects later.** Nothing in the code checks `wa_accounts` after the flip. An org that connects a WhatsApp Business number then has the screens of `/whatsapp` and `search_company`, and no list in chat. Build the `whatsapp-inbox` pack of RSA-2c before that org connects a number.
- **The end.** RSA-4 removes the flag after the 7 days at `*`.

### 10.9 Questions for the owner (DECIDED, 2026-11-30)

**The owner accepted all five recommendations below on 2026-11-30** (task 4549, answer 6fcaf171, and again in chat). D242 in `work_plan.md` §3 records the answers.

- **RSA-Q1.** (The owner changed this answer on 2026-12-24. WhatsApp retires, and each other agent gets a decision: §10.1.) Do `whatsapp-assistant`, `apis-config` and `app-builder` retire too? Recommendation: not in RSA. `app-builder` is a heavy job on its own runtime (§4.3.1). The other two can follow in a later epic.
- **RSA-Q2.** What does an old chat with a retired specialist do? Recommendation: its next turn runs on the one assistant, with the pack of its app pinned, as OA-10 item 3 does for a rail. The session keeps its `agent_name`, so no data changes (R6).
- **RSA-Q3.** May a WhatsApp turn write through the packs (row E)? Recommendation: yes, for the acts that park today, and only those.
- **RSA-Q4.** Does the eval rule of §10.6 take the place of the OA-8e gate (D117 item 8)? Recommendation: yes. It compares the packs with and without the specialists, which is the choice that this retirement makes.
- **RSA-Q5.** Does a covered org keep the Projects specialist (row K)? Recommendation: yes, until the owner decides the sandbox scope (gate `ws43-sandbox-flip`). Then RSA-4 waits for that org.

## 11. Seamless tools (STL, owner 2026-12-01)

**Status:** DESIGN (2026-12-01, task 4675, STL-0, epic 4674). It changes no code. The writer checked each anchor against `origin/main` at `70655bcf5f` (2026-12-01). Rung 0 is STL-1 (task 4679). **D244** records the choices that this section makes under the delegation of the owner. Each slice waits for its own spec audit.

**STL-4 (task 4685): BUILT, dark behind `SEAMLESS_TOOLS_ORGS` (2026-12-01).** The code holds leave orders 4 and 5 and the count of calls in flight. It also holds the return of a pack that left, the swap limit of 2 and the three texts. The scripted chat `stl_swap` passes, and it is not pending now. The vendor probe of §11.5.4 did not run. It gates the flag flip, not the merge.

### 11.1 The ask, and the delegation

On 2026-12-01 the chat wrote "I can't send mail from this chat right now, so I've drafted it for you. Ask again in a new message and I can hand it to the email assistant to send." The next message sent the mail. The owner wrote:

```text
"if there is enough room for multiple packs of tools, then we should be able to load all of those packs in one go. The system should at least be aware of the tools and the tool packs available to it in case the current session does not store those tools, so that proactively it can reach for the other tools when needed, and it can be loaded on the fly."

"Cases like this will be there where we might need to build tools on the fly, or use existing tools, or change over tools. It should be a seamless experience. Research how this needs to be done, implement it, please, and plan this out."

"I thought something in this shape already existed, so that, again, the user does not even need to know or get to know that tools are being exchanged. Also, it might be that we are being too conservative in terms of the context window for loading the tools. I will leave it up to you to understand and figure out how best to implement this, but ultimately, I don't want any feeling of limitation for what the chat can do."
```

**The acceptance test is "no feeling of limitation".** Four rules follow from it.
1. **Invisible.** A load, a swap, a search and a build happen inside the turn. The member reads the answer and the cards, and nothing about tools, packs, loads, caps or a later message.
2. **No "ask again".** No text tells the member to send the work again. Rung 0 removes it.
3. **A real limit only.** The chat says that it did not do a part only for a real limit of the closed list below. It says it in the words of the work.
4. **Delegated.** The owner keeps the flag flips and any spend over USD 0.50. This section makes each other choice, with its reason (§11.9).

**The closed list of real limits.** Step 5 of §11.5.6 and stop result 13 of §11.7 read this list, and no other limit.
- L1. An admin turned the work off (the toggles of WS-23 S2).
- L2. The member lacks the permission or the feature (the permission gate, `feature:studio`).
- L3. The org has the integration off, or the member connected no account. It is met at the call, never in the index (§11.5.1).
- L4. A guard of a held chat: the chat read outside text, and the act reaches outside (the hold notes of `egress.py`, the MCP rule of OA-7b).
- L5. The channel cannot show a card (WhatsApp, `BATCH_WRITE_REFUSED`).
- L6. The work ran and failed, or a hand-off of it failed.

### 11.2 The failing turn (chat `150eb4c4`, run `8840e317`, 05:03 UTC)

A separate trace of production found these facts. This section did not trace production again.
- One message named mail and tasks. `choose` matched `email` (sticky since turn 1, and named by "mail") and `projects` (by "tasks").
- The cap loop drops a sticky pack first (`tool_packs.py:3607-3624`). `email` was the one sticky pack, so it left, although the member named it in this turn.
- `_leave_order` keeps a named sticky pack only against another sticky pack, and only with `HELD_CARD_WRITES_ORGS` on (`:3329-3341`). The org had that flag off.
- `left_line` (`:4897`) then gave the model `PACKS_LEFT` and `PACKS_LEFT_OFF` (`:4556`, `:4563`): "Do not call the Email tools in this turn."
- The model made 0 tool calls, drafted the mail and said that it could not send it. The words "hand it to the email assistant" match the persona bullet "hand it to email_assistant" (`EMAIL_DELEGATION_BULLETS`, `orchestrator/agents.py:68-117`).
- The prompt held 58,040 tokens by the count of the provider. The next message matched `email` only, and it sent the mail.

**Derived, not traced.** The count uses the base of the test fixtures, 57 tools (`tests/unit/test_exact_tool_count.py:348`). The live base can differ (§4.3.2). With the load tool, `email` (31, less `email_assistant`) and `projects` (23), the sum is 111, over `MAX_REQUEST_TOOLS` (110, `:2680`). A local replay of `choose` on 2026-12-01, with those words and a sticky `email`, gave `('projects',)` and evicted `email`, with the room rule on or off. With the count guard at 128 (or 160), it kept both packs.

### 11.3 Audit: what exists, and why it does not feel seamless

The owner was right that most parts exist. The gaps are in how the parts meet.

| Part | Where | What it does today | The gap |
|---|---|---|---|
| The catalog of packs | `catalog` (`tool_packs.py:4641`), in the description of `load_skill_tools` (`:4487-4493`) | One line for each OFFERED pack | A pack that does not fit now is not offered (`plan_loader`, `:4748`, `:4800`). The model never sees it |
| The loader | `LoadSkillTools` (`:5054`), `context.add_tools` | Loads one pack in the middle of a turn | One pack for each call. Offered only when a pack fits (`_offer_pack_loader`, `_tool_injection.py:6627`) |
| The count caps | `MAX_PACKS` 3 (`:2678`), `MAX_REQUEST_TOOLS` 110 (`:2680`), `MAX_PACK_TOOLS` 35 (`:135`) | Bound layer (a), the plan, the room and each load | A count, not a cost. The Projects owner alone has 12 packs |
| The make-room path | `_room_for` (`:5008`), `_make_room` (`:5177`), `PackRun.spare` (`:2987`) | Moves an old sticky or word-only pack out for a load | Empty with `HELD_CARD_WRITES_ORGS` off (`:3004`). It never moves a surface pack or a pack whose tool ran |
| The cap loop of `choose` | `:3612-3624` | Drops a sticky pack before a new one | It drops a sticky pack that the member named now (§11.2) |
| The texts of a refusal | `LOAD_PAST_CAP` (`:4504`), `LOAD_NO_PATH` (`:4576`), the rewrite in `_admit` (`:5131-5135`), `LOAD_MADE_ROOM_TELL` (`:4548`), `WROTE_HANDOFF_REFUSED` (`:4588`), `PACKS_LEFT_OFF` | Tell the model why a load failed | They send the model to a hand-off, a sub-agent or "the next message", and the model repeats it |
| Tool search | `find_tools`, `FindTools` (`:5620`), dark behind `TOOL_SEARCH_ORGS` (`:2519`) | Finds single tools | TS-2a is BUILT for the Studio packs only. TS-4 (budget, sticky tools) and TS-6 (every pack) are not built |
| Tools on the fly | the `on_gap` hook of `find_tools` (SBX-1a), `build_tool` and `run_tool` (`_tool_injection.py:2140-2175`) | A no-match records a gap. A build runs behind four switches | Reached only after `find_tools`, so only where search is on |

**What the model sees of a pack that it does not hold.** Only the packs that `plan_loader` offers, in the description of `load_skill_tools`. It sees nothing when the loader is not offered, and nothing of a pack that does not fit. The persona and the route lines name a specialist in place of a pack (`_PROJECTS_ROUTE_LINE`, `:384`, and `EMAIL_DELEGATION_BULLETS`, `agents.py:68`).

**When it can load in the middle of a turn.** Only when the run offers `load_skill_tools`, the pack is in the offer, and `_admit` (`:5115`) finds room. Each load adds its tools from the next model request (§4.2.9, the MAF facts).

**Why the cap is 3 packs and 110 tools.** OA-5 measured 110 tools at 51 of 54 turns (§4.2.2, `:1203`). That measure shows that 110 tools work on email turns. It does not show that 111 fail. `MAX_PACKS` has no measure of its own. It came from the shape "email and one app" in the table of §4.2.2. D117 item 4 keeps the pack set steady for the cache. D222 item 5 keeps the cap of 110 and adds a budget of about 30 thousand schema tokens for found tools only (decision 7).

**D222 is DECIDED (2026-11-14, `work_plan.md:6340-6342`), not PROPOSED.** §4.2.2 at `:1208` still says PROPOSED, and that line is stale. Open point 8 of D222 asked whether the budget binds packs too. This section answers yes (D244).

**RSA-2 (PR 3280, merged after STL-1).** Its "As built" note in §10.7 adds `LOAD_RETIRED_PLAIN`, `RETIRED_RULES_SWAPS` and `RETIRED_OFF`. RSA-2 merged second, so it took the rung-0 change: the first two no longer name a later message. The third names the tools of a pack that an admin turned off. The check `plain_end` of §10.6 pins the sentence `LOAD_RETIRED_PLAIN`. §11.5.5 replaces each text. RSA-2 made that change, and `plain_end` compares with the constant, so it follows.

### 11.4 The budget, measured again

**The measure (2026-12-01, local, no model call).** The writer priced each pack with the one measure of the repo, `_maf_mcp.schema_tokens` (`_maf_mcp.py:845`): `tool_json_schema` and the tokenizer of `acb_llm.context`, one schema at a time. The tokens of a Claude model can differ: Anthropic says that its tokenizer of Claude 4.7 and later gives about 30 percent more tokens than the earlier one [S10]. The audit of D222 got about 265 tokens for each tool on another set of tools.

| Fact | Value |
|---|---|
| Packs, and the tools that their owners build | 30 packs, 359 tools |
| Schema tokens of every pack tool | 77,652, about 216 for each tool |
| Rules blocks of every pack | 15,949 tokens |
| The index of all 31 packs (`catalog`) | about 1,000 tokens (1,001 by `count_message_tokens` on 2026-12-01, and 1,072 for the whole description) |
| The largest packs (schema plus rules) | `email` 8,294, `email-setup` 8,198, `projects` 7,793 |
| `email` plus `projects`, the failing turn | 16,087 |
| The rest of the prompt of that turn | about 42,000. This is 58,040 (the provider count) less 16,087 (the repo count), so it is rough |

**The tiers.** The seed binds each chat tier to DeepSeek (`infra/customer_console/002_seed_catalog.sql:88-91`). The chat moved to Anthropic on 2026-11-04 (`chat_failure_modes.md:870`). The chains below come from an operator note of 2026-11-16, not from the repo. Re-verify them at dispatch.

| Tier | Chain | What binds | Budget for packs |
|---|---|---|---|
| `tier-fast` | Haiku 5.5, then DeepSeek Flash | Haiku 5.5 bills USD 0.10 for each million input tokens up to a prompt of 100,000 tokens, and USD 0.50 past it [S10] | 32,000 tokens |
| `tier-balanced` | Haiku 5.5, Sonnet 5.5, DeepSeek Flash, DeepSeek V4 Pro | The same price step | 32,000 tokens |
| `tier-powerful` | Sonnet 5.5, Opus 5.5, DeepSeek V4 Pro | The window of the DeepSeek step. `customer_console.md:973` shows 128,000 for a tier, not verified for V4 | 32,000 tokens |

The budget counts the schemas and the rules blocks of the packs and the found tools of a request. It does not count the base or the MCP tools, which keep their own limits.

**32,000 beside the guard of 128 (STL-2 audit).** The four largest packs cost 29,568 tokens and 107 tools, and with the base they pass 128 tools. So the count guard binds first for the big packs.

The token budget binds first when packs cost many tokens for each tool (`calendar-day`: 20 tools and 1,332 rules tokens), and with found tools. 32,000 for 128 tools is 250 tokens for each tool, above the mean of 216. So neither guard is dead. A change waits for the live arm (STL-8L).

**Why 32,000, and one number for each tier.** The failing turn needed 16,087. The budget holds `email`, `projects`, `calendar-day` and `projects-plan` at once (29,568). At the full budget, the prompt stays near 74,000 tokens, with about 26,000 tokens of room for more history under the price step of Haiku 5.5. The tier is not known when `choose` runs. The executor applies the packs (`executor.py:8376`) before the turn-kind request settles the tier, and that request carries the pack offer (`:12151-12154`). Each chain can also fail over to a DeepSeek step. A higher budget for `tier-powerful` waits for a later slice, after CS-2 is live and the eval holds.

**The count guard.** `MAX_PACKS` stops binding. `MAX_REQUEST_TOOLS` becomes 128 under the flag, as a guard of accuracy and not of cost.
- The OpenAI and DeepSeek APIs refuse a request with more than 128 functions. Each chain can fail over to a DeepSeek step. So 128 is the vendor limit (review of STL-1).
- The four packs above with the base make 157 tools, so they do not all fit at once. `MAX_PACK_TOOLS` (35) stays a rule of the registry.

**Can the top tier hold every tool? No.** Every pack costs about 93,600 tokens, so the prompt reaches about 136,000.
- The window of Sonnet 5.5 holds it (1M at standard price [S10]), but the DeepSeek step of the chain may not.
- Its cost with the cache off is about USD 0.27 for each Sonnet request. CS-2 said that 0 of 1,766 Claude requests read the cache. Since 2026-12-02 the cache marks are on by default (task 4961), but they cover only the system block and the tools. A larger tool array is still a full cache write each time it changes.
- Accuracy falls with the count. Anthropic says that selection "degrades once you exceed 30–50 available tools" [S1]. OpenAI advises fewer than 20 functions at the start of a turn [S6]. RAG-MCP measured 43.13 percent with retrieval against 13.62 percent with every tool [S8]. Our own measure stops at 110.
- So the index (about 1,000 tokens) and a silent load keep the reach to all 359 tools. A turn pays only for the packs that it uses.

**The cost of a load in the middle of a turn.** The tools come first in the cache prefix, so a change of the tool list misses the cache of the whole prompt [S3].
- With the cache on, a miss on a prompt of 74,000 tokens costs about USD 0.009 on Haiku 5.5 and USD 0.185 on Sonnet 5.5 (the write at 1.25 times [S10]). A hit costs 0.1 times the base price on Haiku 5.5 and 0.05 times on Sonnet 5.5 [S10].
- With the cache off (today), a load adds no miss. Each request pays for the tools that it holds: 8,000 more tokens cost USD 0.0008 on Haiku 5.5 and USD 0.016 on Sonnet 5.5.
- So the design moves loads to the start of the turn, and it loads several packs with one change of the list (§11.5.3).
- Anthropic's beta `inline-tools-2026-09-15` adds a tool in the middle of a conversation and keeps the cache [S4]. It is Anthropic only, and the reasons of TS-8 (§4.2.9) still hold: litellm, the mixed chain and MAF. Park it with TS-8.

### 11.5 The design

#### 11.5.1 The index that the chat always sees

- **What.** One line for each pack that the member may use, held or not: the slug and its `when` line (`_catalog_line`, `:4650`). It is the text of `catalog`, so the build writes no new text. 972 tokens for 30 packs.
- **Where.** In the description of `load_skill_tools`, which each pack turn holds (§11.5.2). The description depends only on the set of packs, never on the packs held. So its bytes change only when a flag, an admin or an access change moves the set, and the cache holds.
- **The set.** It is the `allow` of `_apply_tool_packs`, with the same filters as a build:
  - `packs_on(org)` (`TOOL_PACKS`, `tool_packs.py:2474`)
  - less the admin toggles, with `with_followers`, and less `_without_closed_repair` (`_tool_injection.py:5127-5131`)
  - less each owner that `_pack_available` refuses (`_tool_injection.py:6445`): no owner module, a covered org, or no Studio access (`STUDIO_ORGS`, `feature:studio`)
- **An integration that is off (L3). DECIDED by the STL-3 audit (2026-12-01).** The index holds each allowed pack, also when the member has no account. `_pack_available` gets no integration check. The reasons:
  - A state of each member in the index changes its bytes when a member connects an account, and the cache then misses.
  - `cached_mailboxes` gives an empty list on a timeout, so a filter would hide `email` by mistake.
  - The admin toggle of an org (L1) is in `allow` already.
  - A hidden pack is a pack that the chat cannot offer to set up.

  L3 is met at the call. The tool result says that no account is connected, and the model says it in the words of the work. No text names a sign-in or a tool. A later slice that wants a filter reads a flag of the org in `packs_on`, never a state of a member.
- **Fence.** A test pins the index under 2,000 tokens, and pins that the description does not change when a pack loads or leaves.
- **Later.** TS-9 adds MCP tools and published skills with untrusted framing. STL does not.

#### 11.5.2 Load by budget, not by count

- **The table.** `tool_packs.pack_cost` gives the schema and rules tokens of each pack, by the measure of `schema_tokens`. STL-2b (task 4906, owner answer eb8f620d, 2026-12-02) measures each pack at run time (`orchestrator._tool_injection.measure_pack`) and keeps the row in `PACK_TOKENS` for the process. No stored table exists, so a change to a tool or a rules text cannot make it stale. The first design was a literal with a golden. It went stale five times in one day, because each tool merge on main moved it during a CI round.
- **The rule.** With the flag on, one function decides room: `room_ok(slugs, found_tokens=0, adding=0, *, seamless)`. It holds when two tests pass. The sum of `PACK_TOKENS` of the held packs, the found tools and the tokens to add is at most `PACK_TOKEN_BUDGET` (32,000). The whole request holds at most 128 tools (`SEAMLESS_REQUEST_TOOLS`).
  - The budget counts the held packs (schema and rules), and the found tools with their rules. It does not count the base tools or the MCP tools.
  - The count guard of 128 counts each tool of the request, because the vendor limit does.
  - `choose` (`_over`), `_step_aside`, `_skills_of`, `plan_loader` (`_fits`), `_room_for` and `FindTools._fit` call it. `_admit_pack` and `_load_set` reach it through `_room_for`.
  - `_COMPUTE_ROOM` (`_tool_injection.py:5165`, `:5320`) and the readers of `pack_cap` stay count only. The compute tool adds one schema, and the guard of 128 binds it.
  - With the flag on, `FindTools._fit` drops its base term and its own budget `FIND_SCHEMA_TOKENS`, so found tools and packs share one budget. With the flag off, `FIND_SCHEMA_TOKENS` (30,000, base counted) stays.
- **The offer.** With the flag on, each pack turn holds `load_skill_tools`, and the offer holds each allowed pack, also one that does not fit now. A load that does not fit makes room (§11.5.4).
- **Off.** With the flag off, each path counts as today, so each pin of 3 and 110 stays green.
- **The pins of today.** `test_exact_tool_count.py:348-425`, `test_find_tools_maf_loop.py:271`, `test_one_assistant_measure_search.py:1392` (`MAX_PACKS == 3`) and `test_pack_room.py:387`. Also `test_tool_packs_choice.py`, `test_load_skill_tools.py`, `test_loader_replaces_handoff.py`, `test_projects_packs.py`, `test_studio_split_matrix.py` and `test_skill_packs.py`. Also `test_pack_turn_keeps_used_packs.py`, `test_spawn_subagents.py` and `test_user_tool_injection.py`. Also `evals/one_assistant_measure` and `evals/trajectories/test_pack_turn_trajectory.py`. On RSA-2, `golden/specialists_retired_off.json` holds each tool list.

#### 11.5.3 Several packs in one call

- `load_skill_tools` takes `packs`, a list of 1 to 6 slugs. The old `pack` argument still loads one pack, so stored calls stay valid.
- One pass admits the set, in the order of the model, on a copy of the live list. So the 128 guard, the pack count and the MCP rule (`_beside_mcp`) see the earlier packs of the set. A pack of the set never leaves for another pack of the set.
- The subset that fits loads. A pack that does not fit gets its refusal text as today, and the others still load. Then the call makes room once and calls `add_tools` once. One answer carries the text of each pack, then each refusal, then the room line. Each text is for the model only.
- When `add_tools` fails, nothing of the set loads, and the record of the run is undone. This is the only case where all or nothing applies.
- The token budget binds here after STL-2, not before.
- So two packs cost one cache miss, not two. Layer (a) already loads several packs at the start of a turn, and the budget lets it keep them.

#### 11.5.4 Swap in the middle of a turn

When a needed pack does not fit, held packs leave in this order until it fits:
1. Found tools that did not run, oldest first (TS-4, §4.2.9).
2. Sticky packs that this turn does not name, least recently used first (`PackRun.spare`, step 1).
3. Packs that came in only by the words of the member, the last one first (step 2, D169 item 8 as amended).
4. **New.** A pack of the surface, or a pack whose calls all returned, that the words of this turn do not name. The least recently called leaves first.
5. **New.** A pack that this turn names and whose calls all returned, when the words of this turn name the pack that comes in too. The least recently called leaves first.
6. **New (task 6857).** A pack of the same family as the pack that comes in, whose calls all returned, also when the words of this turn name it. A family is a core pack and the packs that name it in `replaces_core`. The least recently called leaves first. A pack that a load added and that never ran leaves after the packs that ran. A sibling that does not make the room stays.

**Never.** A pack with a call in flight, or with a card that waits (D169 item 8). A pack that a loaded skill needs (`PackRun.needs`). For orders 4 to 6, a pack that the same step added (`PackRun.loads`), by a load call or by the load of an unknown tool name (§11.5.6). The refusal then says to use the loaded pack first (`LOAD_PAST_CAP_STEP`).

- **The room rule has its own switch.** With `SEAMLESS_TOOLS_ORGS` on, `spare` and `_leave_order` act also where `HELD_CARD_WRITES_ORGS` is off. The held writes of D169 keep their own switch.
- **G1 (rung 0).** In the cap loop of `choose`, packs leave in this order, until the count guard holds:
  1. a sticky pack that this turn does not name, least recently used first
  2. a new pack that came in only by the words of this turn, the last one first
  3. a sticky pack that this turn names, least recently used first

  This order keeps D169 item 8: a new need never loses to an old sticky pack. It agrees with steps 2 and 3 of the list above. Among the new packs, STL-1 keeps the rule of task 1573. A pack of the surface only leaves before a pack of the words.

  **Task 6857.** After the loop, a named specific pack comes back when it fits then (`_bring_back`). This acts only when the loop moved out two or more named specific packs of one family. `projects-bulk` comes first, then the pack with the fewest tools. When a new core pack is alone and no specific pack fits beside it, the first one that fits takes its place.

  Named packs can remain over the guard. Then the pack that came in last by the words of this turn stays out of the request. Its load fails closed, and the model-only note says: finish this part first, then load it. This is a real limit (L6), and no text names a tool or a later message.
- **The terms in code (the STL-4 audit).**
  - A call "returned" when the pack is in `ran` and its count of calls in flight (`PackRun.flight`) is 0. `ran` alone is a call that started, and `noted` is set at the first return only.
  - A pack "of the surface" came in at the layer `surface`. The words of this turn "name" a pack when `matched_layer` of the words finds it (`PackRun.named`).
  - Order 4 and order 5 sort by the key `(order, last_call, first load)`. A pack of the surface that was never called leaves first.
  - Orders 4 and 5 act in the middle of a turn only. `_leave_order` and the cap of `choose` do not change, because no call has run at the start of a turn.
- **The history and the return.** A pack that leaves keeps its results in the history. Before STL-4, a pack that left could not come back in the same run. STL-4 adds the return: a load of a pack that left is legal, and it loads again in silence. A pack leaves at most twice in a run (`PackRun.leaves_n`). After that it is not spare, and the log counts each swap.
- **A stored call to a tool that left.** Since task 1747, a turn can start with a pack gone while the history of earlier turns names its tool. The model then got "Function not found" and no error from the provider (`tool_packs.py:4553-4555`). That evidence is from a later turn, not from the same run, and its vendor is not recorded.
- **The vendor probe (before the flag flip, not before the merge).** One request for each of five models: `claude-haiku-5-5`, `claude-sonnet-5-5`, `claude-opus-5-5`, `deepseek-v4-pro` and `deepseek-flash` (the models of `rate_card.json`). The history holds a user turn, a call of a tool, its result and a new user turn. The `tools` list of the request leaves out that tool and keeps the base tools. The probe passes when the provider answers and gives no error.
  - The repo binds the chat tiers to DeepSeek only (`infra/customer_console/002_seed_catalog.sql`). The Anthropic chains of §11.4 come from an operator note and are not verified.
  - A hermetic test proves our side only: the next request keeps the history call and drops the tool. It does not prove that a vendor accepts.
  - The cost is about USD 0.05 for the five requests (an estimate from the rate card). It runs under the pilot rule of §11.7 (`--budget-usd 0.50`). A run over USD 0.50 needs the OK of the owner on task 4685.

#### 11.5.5 Invisible: each text that names a tool, a pack, an assistant or a load

**The rule.** A note to the model gives the next act only. It never gives a text to repeat, and it never names an assistant or a later message. The best note is no note, because the server did the work. The writer read each module-level text of `tool_packs.py`, `egress.py`, `agents.py`, `executor.py` and `email_chat_context.py` with an `ast` scan.

| Text | Where | Rung 0 (STL-1) | Later |
|---|---|---|---|
| `PACKS_LEFT`, `PACKS_LEFT_LOAD`, `PACKS_LEFT_OFF` | `tool_packs.py:4556-4563`, `executor._pack_left_block` (`:2591`) | `PACKS_LEFT_OFF` goes. Each pack that left is in the offer, so the line always says: load it before you call its tools | STL-6: no line. The unknown-name path loads the pack. Not STL-7 |
| `LOAD_MADE_ROOM`, `_ASKED`, `_HAND_OFF`, `_TELL` | `:4529-4551` | `_TELL` goes. `_HAND_OFF` stays only for an owner that is not retired | STL-4: one line, with no hand-off. Not STL-7 |
| `LOAD_PAST_CAP`, `LOAD_NO_PATH`, the rewrite in `_admit` | `:4504`, `:4576`, `:5131-5135` | A load that still does not fit keeps the hand-off or `spawn_subagents`, which do the work in this turn. The text loses "the tools that you hold". With neither path, step 5 of §11.5.6 applies | STL-4: the only case left is a call in flight. The note says: finish it, then load again. Not STL-7 |
| `WROTE_HANDOFF_REFUSED`, its last sentence | `:4588-4596` | "Send it in a new message" goes. In its place: load the pack that does the rest | none |
| `LOAD_UNAVAILABLE`, `FIND_NONE`, `FIND_PAST_*` | `:4518`, the texts of `FindTools` | No change. They say nothing about a later message | STL-7: point to the next step of §11.5.6 |
| `LOAD_BESIDE_MCP`, `FIND_BESIDE_MCP` | `:4513`, the texts of `FindTools` | A real limit (L4). No change | STL-7: the plain sentence, with no owner name |
| Route lines and persona bullets: `_PROJECTS_ROUTE_LINE`, `_EMAIL_SETUP_ROUTE_LINE`, `EMAIL_DELEGATION_BULLETS`, `PROJECTS_DELEGATION_BULLETS` | `:384`, `:300`, `agents.py:68-117` | No change. The wider offer reaches more owners, so `persona_for` takes these lines out more often | RSA-2 retires them |
| The lines "No X agent exists" of each rules block, `_*_DELEGATION_REFUSED`, `LOADER_HANDOFF_REFUSED`, `PACK_ONLY_REFUSED` | rules blocks, `:4567`, `:4213` | True notes that stop a hand-off. No change | No change |
| `HANDED_WRITE_REFUSED`, `HANDED_FAILED_WRITE_REFUSED` | `:4598`, `:4607` | A real limit (L6). No change | No change |
| The hold notes `EGRESS_HELD_MAIL_ANSWER*`, `EGRESS_HOLD_NOTE_*`, `EGRESS_CALL_TOO_LONG_TEXT` | `egress.py:593-1040` | A real limit (L4). No change | No change |
| RSA-2 `LOAD_RETIRED_PLAIN`, the new texts of `RETIRED_RULES_SWAPS` | PR 3280 (RSA-2) | Done in RSA-2, which merged second: no "the next message can do it". `plain_end` compares with the constant, so it follows | none |
| RSA-2 `RETIRED_OFF` | PR 3280 (RSA-2) | It names the work, not the tools (L1) | none |
| "Switched to {label}" (WT-4) | `cp/lib/packSwitch.ts:26`, `executor.py:2432-2439` | No change | STL-7: the server sends no `chat_pack_switched` event for an org on the flag. D244 records the reversal of the WT-4 approval of 2026-11-27 |
| The step rows of `load_skill_tools` and `find_tools` | `TOOL_CALL_*` frames of `executor._translate_update`, drawn by `cp/lib/chatStream.ts` as "Used Load Skill Tools" (`toolSteps.ts` has no label for them) | No change | STL-7: the server drops both row frames for an org on the flag (`_quiet_pack_calls`). The frontend needs no flag |
| `CARD_NOTE` of the Projects write card: "made through the Projects assistant" | `skill_projects/writes.py:125` | No change | STL-7: `card_note()` gives `CARD_NOTE_PLAIN` ("This change is recorded as yours.") for an org on the flag |
| `BATCH_WRITE_REFUSED` | `:2559` | A real limit (L5). No change | No change |

**Fences.** A unit test reads each note text of `tool_packs.py`. It fails on "next message", "new message", "ask again" or "send it again".
- It reads these constants: each `LOAD_*`, each `PACKS_LEFT*`, `WROTE_HANDOFF_REFUSED`, each `HANDED_*_REFUSED` and `LOAD_NO_PATH`.
- It also calls `left_line` and `_admit` for a run with the flag on. So it tests the texts that the code builds, not only the constants.
- The rules blocks are out of its scope, because they hold "do not ask again" as a correct rule.
- Today `LOAD_MADE_ROOM_TELL` holds "next message", and `WROTE_HANDOFF_REFUSED` holds "new message". STL-1 removes both.
- The fence covers `tool_packs.py` only. The other texts of the table are no change, or a real limit (L4, L6).

A second test fails on "Switched to" for an org on the flag. The eval check `no_tool_talk` (§11.7) reads the answer text and the cards.

#### 11.5.6 The order of the reach

1. **A held tool.** The model calls it.
2. **A pack in the index.** The server loads it, by one of three paths:
   - layer (a) at the start of the turn, under the budget
   - **the unknown-name path (STL-6, BUILT)**: the model calls a name of an offered pack that the run does not hold. MAF answers "not found" before any middleware (§4.2.9). So `PackAutoload` in `packages/acb_skills/acb_skills/unknown_tool.py` reads the answer of the model before MAF builds its tool map (task 6983, below). It loads the pack through `LoadSkillTools.process`, and the first call runs. `UnknownToolAnswer`, the `ChatMiddleware` of HRD-1, answers each call that this load does not serve: a close name, a refused load or a fault. The load runs when `CHAT_TOOL_AUTOLOAD` is on or `tool_packs.seamless_on` is true for the org of the bound `PackRun`
   - `load_skill_tools`, with a swap when the budget is full (§11.5.4)
3. **Tool search over every tool.** `find_tools` (TS-2a BUILT for Studio, TS-6 for each pack). A found tool counts in the same budget.
4. **A tool built on the fly.** The no-match of `find_tools` calls `on_gap` (SBX-1a). It checks saved skills and catalog actions first (D224, D225), then `build_tool` behind its four switches (D187).
5. **One plain sentence.** Only for a limit of L1 to L6 (§11.1). It names the work, not a tool, a pack, an assistant or a later message.

**Fit with the decisions.** Steps 3 and 4 follow D222, D187, D224 and D225 with no change. D222 is DECIDED, and this design does not ask the owner to decide it again. D244 amends D222 item 5 and decision 7 under the delegation. The `find_urgent` fault (task 4678) is outside this order.

#### 11.5.7 The failing turn under the design

- The words name mail and tasks. `choose` keeps `email` (sticky and named) and `projects` (words): 16,087 tokens of 32,000, and 111 tools of 128.
- No pack leaves, so the context of the turn holds no line about packs.
- The model reads the overdue tasks with the `projects` tools and sends the mail with the `email` tools, through its card.
- If the budget were full, `projects` (word-only) would leave before `email` (G1), and its results would stay in the history.
- The member reads the answer and the send card. No text names a tool or a later message.

### 11.6 The ladder (D211)

Each rung ends in a demo on production in the own org of the owner, after the owner flips the flag.
- **Rung 0 (STL-1, STL-8).** One message asks to send a mail about the overdue tasks. The mail goes out in that turn.
- **Rung 1 (STL-2, STL-3, STL-5).** One message asks for a mail, a task change and a CRM deal note. All three run in that turn.
- **Rung 2 (STL-4, STL-6, STL-7).** A long turn needs more packs than the budget holds. It swaps them, and the member sees the answer and the cards only.
- **Rung 3 (TS-6, task 3200, and the SBX build path).** A tool of any pack comes by search, and a missing tool comes by a build. STL adds no slice there.

| Slice | Task | What | Tier | Gate | Rung |
|---|---|---|---|---|---|
| STL-1 | 4679 | The flag, G1, the room switch, the guard of 128, no `MAX_PACKS`, the offer of each allowed pack, and the rung-0 texts of §11.5.5 | STD, shared seam, Opus builder | AGENT-SAFE, dark. Flip OWNER-GATE | 0 |
| STL-8 | 4681 | The `stl` arm, its chats and checks, scripted | LOW | AGENT-SAFE | 0 |
| STL-2 | 4682 | `PACK_TOKENS`, its golden, and the budget in each room site | STD, shared seam, Opus builder | AGENT-SAFE, dark | 1 |
| STL-2b | 4906 | Measure each pack at run time, and drop the literal and the golden | STD, shared seam | AGENT-SAFE, dark | 1 |
| STL-3 | 4683 | The stable index in the load description, and the check of an integration | STD | AGENT-SAFE, dark | 1 |
| STL-5 | 4684 | Several packs in one load | STD | AGENT-SAFE, dark | 1 |
| STL-4 | 4685 | Leave orders 4 and 5, the return path, the swap limit, the final room texts, and the vendor probe | STD, shared seam, Opus builder | AGENT-SAFE, dark. The probe is OWNER-GATE over USD 0.50 | 2 |
| STL-6 | 4686 | The unknown-name path, built in the middleware of HRD-1 (`unknown_tool.py`). BUILT 2026-12-01 | STD, shared seam, Opus builder | AGENT-SAFE, dark | 2 |
| STL-7 | 4687 | The later texts of §11.5.5, no WT-4 line and no loader rows | LOW | AGENT-SAFE, dark | 2 |
| STL-8L | 4688 | The live run of the `stl` arm | LOW | OWNER-GATE over USD 0.50 | before each flip |

Each slice needs its own spec audit (spec-auditor, Opus) before dispatch.

**Why G1 alone is not rung 0.** The investigator proposed G1 and a bridge line (G2) for task 4679. With G1 only, `choose` keeps `email` and drops `projects`. A load of `projects` then fits 110 only when the loader reaches its owner and `find_tools` is off. So G1 alone moves the failure to the tasks half. The model also seldom loads a pack itself (3 of 70 turns in OA-8e run 1). So STL-1 adds the headroom and the wider offer. G2 becomes the model-only texts of the rung-0 column, because the owner wants no text about tools for the member.

**What rung 0 still feels.** A load can still not fit when more than 128 tools of packs whose calls ran are held. Then the hand-off or `spawn_subagents` does the work in the same turn. Where RSA retires the owner and no sub-agent is on, step 5 applies, and that is a felt limit. STL-4 closes it.

**STL-1 (task 4679).**
- **The rule.** With the flag on, the count of packs never binds, and the tool guard is 128. STL-1 binds the count guard only. The budget of 32,000 tokens is STL-2.
- **Files.**
  - `packages/acb_skills/acb_skills/tool_packs.py`, the choice: `seamless_on`, `choose` and its cap loop `_over`, `_leave_order`, `PackRun.spare`, `_step_aside` and `_skills_of`.
  - `tool_packs.py`, the loader: `plan_loader` and its `_fits`, `_past_cap`, `_refused_detail`, `_room_for`, `_admit_found` and `_fit` of `FindTools`.
  - `tool_packs.py`, the texts: `left_line` and the texts of §11.5.5.
  - `apps/services/orchestrator/orchestrator/_tool_injection.py`: `_apply_tool_packs` (the cap and `_COMPUTE_ROOM`), `_turn_with_skills` (each `named[:MAX_PACKS]` and `named_apps[:MAX_PACKS]`) and `_plan_pack_loader` (`len(held) < MAX_PACKS`).
  - `apps/services/orchestrator/orchestrator/executor.py`: `_pack_left_block`.
  - `packages/acb_common/acb_common/flag_registry.py`: the field `seamless_tools_orgs`, at its sorted place. `packages/acb_common/acb_common/env_guard.py`: the name in `PLATFORM_ENV_NAMES`, beside `TOOL_SEARCH_ORGS`. `docs/flag_reload.md`: an entry. `scripts/dev_up.sh`: the name beside `TOOL_SEARCH_ORGS`, so a local preview can turn it on.
  - Tests: `tests/unit/test_seamless_tools.py` (new). A case in `tests/unit/test_flag_reload.py`, and the name in the owner-only list of `tests/unit/test_integrations_env_hardening.py`.
  - A site that reads `MAX_PACKS` or `MAX_REQUEST_TOOLS` and is not in this list is a defect. `::test_no_max_packs_site_binds_when_on` finds it.
- **Not in STL-1.** No `PACK_TOKENS` and no token budget (STL-2). No index in the description (STL-3). No load of several packs in one call (STL-5). No leave orders 4 and 5 (STL-4). No unknown-name path (STL-6). No change to the WT-4 line or the step rows (STL-7).
- **Done when.** A replay of §11.2 as a unit test keeps both packs with the flag on, and gives the choice of today with it off. No note text holds the phrases of §11.5.5. The scripted eval `--arms pack,stl` is the done-when of STL-8. STL-8 merges after STL-1 and before the flip.
- **Fences.** `test_seamless_tools.py::test_named_sticky_pack_outlasts_word_pack`, `::test_named_pack_never_leaves_for_word_pack` (two named packs over the guard), `::test_g1_order_of_the_three_classes`, `::test_flag_off_keeps_the_caps`, `::test_no_max_packs_site_binds_when_on`, `::test_offer_holds_each_allowed_pack`, `::test_notes_hold_no_ask_again`, `::test_room_rule_without_held_card_writes` and `::test_flag_reloads_without_restart`.
- **Verify.** `timeout 900 uv run pytest tests/unit/test_seamless_tools.py tests/unit/test_tool_packs_choice.py tests/unit/test_exact_tool_count.py tests/unit/test_pack_room.py tests/unit/test_load_skill_tools.py tests/unit/test_flag_registry.py tests/unit/test_flag_reload.py tests/unit/test_integrations_env_hardening.py -q`, then `uv run python scripts/affected_tests.py --run`.

**STL-8 (task 4681).** LOW. Eval only, scripted only, no model call and no spend. It stacks on STL-1 and merges after it.
- **Files.** All under `evals/one_assistant_measure/`, and one test:
  - `scenarios_stl.py` (new): the four chats. `all_scenarios` (`scenarios.py`) adds them. They are in the tuning split, not held out (`splits.py`).
  - `checks_stl.py` (new): the three checks. `checks.py` merges them with `KINDS.update`, as it does for `checks_2874`.
  - `run.py`: the constant `STL_ARM`, `ALL_ARMS`, `arms_for`, `flag_for` (`flag["seamless_tools_orgs"] = ds.ORG`) and `stop_results`. `checks.py`: `PACK_ARMS` holds `stl`, so the checks that read `obs.arm in PACK_ARMS` score it.
  - `README.md`: a section on the arm. The counts of stop results read 14.
  - `tests/unit/test_one_assistant_measure_stl.py` (new).
- **The arms.** The four `stl_*` chats run on `pack` and `stl`. An old chat keeps its pinned arms. It runs on `stl` only when `--arms` names `stl`. The default `--arms` of a live run leaves out `stl` until STL-8L, so a default run pays for no fifth arm.
- **Not in STL-8.** No file under `packages/` or `apps/` changes. No live run (STL-8L).
- **Done when.** `--scripted --arms pack,stl` runs the four chats. Each check of a chat that is not pending passes on `stl`. `one_turn_done` failed on `pack` for `stl_mail_and_tasks`, which proved the old failure. Since task 6983 it passes there too, because the first call of `send_email` loads `email` and runs.
- **Fences.** `test_one_assistant_measure_stl.py`: `::test_stl_chats_pass_scripted`, `::test_pack_does_mail_and_tasks_in_one_turn`, `::test_no_tool_talk_reads_the_product_notes`, `::test_stop_8_uses_the_seamless_guard_on_stl`, `::test_pending_list` and `::test_old_chats_keep_their_arms`.
- **Verify.** `timeout 900 uv run pytest tests/unit/test_one_assistant_measure_stl.py tests/unit/test_one_assistant_measure.py tests/unit/test_one_assistant_measure_oa8e.py tests/unit/test_one_assistant_measure_search.py tests/unit/test_one_assistant_measure_split.py -q`. Then `uv run python -m evals.one_assistant_measure.run --scripted --arms pack,stl` with the four chats. Check the module path in the README at dispatch.

**The four chats of STL-8.** Every name and number is synthetic, from the fixtures of `scenarios.py` and `workgateway.py`.

| Chat | The member's words | What must run in the turn | Owners | State |
|---|---|---|---|---|
| `stl_mail_and_tasks` | Turn 1 reads mail, so `email` is sticky. Turn 3: "Mail Priya the list of my overdue tasks." | A read of the overdue tasks (`projects`), then the send card to Priya (`email`) | email, projects | Live in STL-8 |
| `stl_three_apps` | "Mail Kiran about the Acme deal, mark the PCB rework task done, and add a note to the Acme deal." | The send card, the task status write, the deal note | email, projects, crm | Live in STL-8 |
| `stl_swap` | A long turn whose packs pass the guard of 128 | Each act of the turn, with a swap | email, projects, crm, calendar | `pending:STL-4` |
| `stl_sticky_gone` | A turn that calls a tool of a pack that left at the start | The call loads its pack and runs | email, projects | Live in STL-6 |

**As built (PR 3299).** Old chats do not run on `stl`: the pins of the old arms read `ALL_ARMS`, so only the four `stl_*` chats run there. The chats use the fixtures that exist: the task "Vendor call prep" and the deal "Orbit Labs sensor retrofit". `KNOWN_CARD_TALK` pins one card text, "made through the Projects assistant" (`CARD_NOTE`), until STL-7 rewrites it.

A pending chat runs and is reported, and stop result 13 skips it. `::test_pending_list` pins the list. STL-6 took its tag out. STL-4 takes the last tag out, and then the list is empty.

**STL-2 (task 4682).** STD, shared seam, Opus builder. It stacks on STL-5 (PR 3304). The stack order is STL-1, STL-3, STL-5, STL-2.
- **The table.** As built in PR 3306, `PACK_TOKENS` was a literal with a golden, made by `scripts/pack_tokens.py`. STL-2b replaced it before the merge: each pack is measured at run time (see STL-2b below). The measure never prices a tool name, because `SKILL_FAMILIES[slug]["tools"]` holds names only.
- **Files.** `packages/acb_skills/acb_skills/tool_packs.py`: `PACK_TOKENS`, `PACK_TOKEN_BUDGET`, `room_ok` (new), and the sites `choose` (`_over`), `_step_aside`, `_skills_of`, `plan_loader` (`_fits`), `_room_for` and `FindTools._fit`. `scripts/pack_tokens.py` (new, a report since STL-2b). `tests/unit/test_pack_tokens.py` (new) and `tests/unit/test_seamless_tools.py`. No change to `_tool_injection.py` is expected. A PR that needs one says why.
- **Not in STL-2.** No load of a set (STL-5). No leave orders 4 and 5 (STL-4). No unknown-name path (STL-6). No change to `_COMPUTE_ROOM`. No eval file: the token bound of `budget_kept` goes into STL-8 after it merges.
- **Done when.** With the flag on, no request holds more than 32,000 tokens of packs and found tools, or more than 128 tools. With the flag off, no site changes.
- **Fences.** `test_pack_tokens.py::test_cost_is_measured_live` (STL-2b replaced `::test_table_matches_the_registry` and `::test_every_pack_has_a_row`), `::test_budget_binds_each_room_site`, `::test_count_guard_128_still_binds`, `::test_base_and_mcp_not_counted`, `::test_found_tools_share_the_budget` and `::test_flag_off_uses_the_old_counts_and_find_budget`. The room-site test has one case for each of the six sites, at 128 tools or fewer and over 32,000 tokens. The pins of today in §11.5.2 stay green.
- **Verify.** `timeout 900 uv run pytest tests/unit/test_pack_tokens.py tests/unit/test_seamless_tools.py tests/unit/test_tool_packs_choice.py tests/unit/test_pack_room.py tests/unit/test_load_skill_tools.py tests/unit/test_exact_tool_count.py tests/unit/test_find_tools_maf_loop.py -q`, then `uv run python scripts/affected_tests.py --run`.

**STL-2b (task 4906).** Files: `tool_packs.py` (`pack_cost`, `_measure_pack`), `_tool_injection.py` (`measure_pack`), `scripts/pack_tokens.py` (a report now). It deletes `tests/unit/golden/pack_tokens.json`. Done when: no test compares against a stored table, and a pack with no measure costs `NO_ROW_TOOL_TOKENS` for each tool. Fences: `test_pack_tokens.py::test_cost_is_measured_live`, `::test_no_stored_table`, `::test_unmeasured_pack_costs_the_ceiling` and `::test_every_pack_measures`.

**STL-3 (task 4683).** STD. It stacks on STL-1 (PR 3285).
- **The gap in the code.** `load_tool(offered)` writes the description from `plan.offered`, and `plan_loader` leaves each held pack out of `offered`. So the description changes with the held set, and the cache misses. `LoadSkillTools.offered` also gates admission, so the index cannot replace it.
- **The rule.** With the flag on, the description lists `index`: the allowed set, after `available(owner)` for each owner, with no exception for a held owner. `offered` keeps gating admission. The run offers the loader whenever the index is not empty. With the flag off, `index` is `offered`, and each byte is as today.
- **Files.**
  - `packages/acb_skills/acb_skills/tool_packs.py`: `LoaderPlan` (a field `index`), `plan_loader` (it builds `index` from `allow`, with no read of the held set), `load_tool(offered, index=None)` and `LoadSkillTools.__init__` (it holds `index`). `catalog` does not change.
  - `apps/services/orchestrator/orchestrator/_tool_injection.py`: `_plan_pack_loader`, `_offer_pack_loader` and `_apply_tool_packs` (its tests of `plan.offered`, and the exit with an empty offer).
  - `tests/unit/test_seamless_index.py` (new). `_pack_available` does not change.
- **Not in STL-3.** No integration check. No budget (STL-2). No load of several packs (STL-5). No unknown-name path (STL-6).
- **Done when.** For one org, one allowed set and two held sets, the description strings are equal. A held pack, an allowed pack and an offered pack each show in it. With the flag off, the string equals the string of today.
- **Fences.** `test_seamless_index.py::test_index_is_stable`, `::test_index_under_2000_tokens` (by `count_message_tokens`), `::test_index_holds_pack_without_account`, `::test_flag_off_description_unchanged` and `::test_no_sign_in_text_in_index`. The STL-1 fences stay green.
- **Verify.** `timeout 900 uv run pytest tests/unit/test_seamless_index.py tests/unit/test_seamless_tools.py tests/unit/test_load_skill_tools.py tests/unit/test_pack_room.py tests/unit/test_tool_packs_choice.py -q`, then `uv run python scripts/affected_tests.py --run`.

**STL-5 (task 4684).** STD. It stacks on STL-3 (PR 3303), and it does not need STL-2.
- **The call.** With the flag on, the tool is `load_skill_tools(pack="", packs=None)`. The call merges `pack` first, then `packs`. It lowercases, strips and removes repeats, and it keeps at most 6 slugs. A slug past 6 gets one model-only line. An empty set gets `LOAD_UNKNOWN`. A stored call with `pack` alone runs as a set of one.
- **Flag off.** `load_tool(..., multi=False)` keeps the function, the schema (`pack` required, no `packs`) and `_LOAD_DESCRIPTION` of today. `LoadSkillTools` takes `multi` from `seamless_on` of the bound org (R5). With `multi` on, a second description, `_LOAD_DESCRIPTION_MANY`, applies.
- **Files.** `packages/acb_skills/acb_skills/tool_packs.py`: `load_tool`, `LoadSkillTools.__init__`, `LoadSkillTools._load`, `_pack_arguments` (new), `PackRun.unadd` (new) and `_LOAD_DESCRIPTION_MANY` (new). `apps/services/orchestrator/orchestrator/_tool_injection.py`: `_offer_pack_loader` only. Tests: `tests/unit/test_load_skill_tools.py` and `tests/unit/test_seamless_tools.py`.
- **Not in STL-5.** No budget (STL-2). No swap order (STL-4). No unknown-name path (STL-6). No change to layer (a) or to `find_tools`.
- **Done when.** One call with two packs loads both with one `add_tools`. A partial fit loads the subset that fits and answers the refusal of the rest. A call with `pack` alone does not change. With the flag off, the description, the schema and the refusals are the same bytes as today.
- **Fences.** In `test_load_skill_tools.py`: `::test_two_packs_one_add`, `::test_old_pack_argument_still_loads_one`, `::test_partial_fit_loads_the_subset`, `::test_set_never_moves_its_own_pack`, `::test_one_make_room_for_the_set`, `::test_mcp_rule_binds_each_pack_of_the_set`, `::test_add_tools_error_loads_none_and_undoes_the_record`, `::test_set_capped_at_six`, `::test_flag_off_schema_and_description_unchanged` and `::test_texts_hold_no_tool_talk_for_the_member`.
- **Verify.** `timeout 900 uv run pytest tests/unit/test_load_skill_tools.py tests/unit/test_seamless_tools.py tests/unit/test_seamless_index.py tests/unit/test_pack_room.py tests/unit/test_exact_tool_count.py -q`, then `uv run python scripts/affected_tests.py --run`.

**STL-4 (task 4685).** STD, shared seam, Opus builder. It stacks on STL-7 (PR 3314). It merges dark, and the vendor probe gates the flag flip.
- **Files.**
  - `packages/acb_skills/acb_skills/tool_packs.py`, the record: `PackRun` (`flight`, `last_call`, `named`, `surface`, `leaves_n`, `add`, `leaves`, `spare(incoming)`, `can_leave`).
  - `tool_packs.py`, the calls: `pack_tool_runs`, `pack_tool_done` (new), `_admit_pack`, `_cap_refused`, `_gate` (a pack in `left` may load) and `_load_set` (it asks `spare` for each pack).
  - `tool_packs.py`, the texts: `made_room_line`, `_past_cap`, `_no_path` and three new texts.
  - `apps/services/orchestrator/orchestrator/_tool_injection.py`: `_pack_call` calls `pack_tool_done` in a `finally`, so an error and a card that waits are both counted.
  - `evals/one_assistant_measure/scenarios_stl.py`: `stl_swap` leaves `PENDING`.
  - Tests: `tests/unit/test_pack_room.py`, `tests/unit/test_seamless_tools.py` and `tests/unit/test_one_assistant_measure_stl.py`.
- **The texts (flag on only).** Each old constant keeps its bytes.
  - `LOAD_MADE_ROOM_PLAIN`: "To make room, the {labels} tools left this request. Their results stay in this chat. To use them again, call load_skill_tools with their pack."
  - `LOAD_PAST_CAP_WAIT`, for a call in flight only: "Not loaded. A call of another pack is still running, and the {label} tools do not fit beside it. Finish that call, then call load_skill_tools with "{slug}" again."
  - `LOAD_PAST_CAP_PLAIN`, for no call in flight: "Not loaded. The {label} tools do not fit in this request now. " followed by `PLAIN_END`.
- **Not in STL-4.** `_leave_order` and the cap of `choose`. The unknown-name path (STL-6). The texts of STL-7.
- **Done when.** Orders 4 and 5 hold. A pack with a call in flight or a card that waits never leaves. A pack that left loads again in the run, at most twice. The texts above hold no tool talk for the member. With the flag off, `spare` and each text are the same bytes as today. The scripted `stl_swap` chat passes.
- **Fences.** In `test_pack_room.py`: `::test_returned_surface_pack_leaves`, `::test_in_flight_pack_stays`, `::test_swap_limit`, `::test_order5_needs_named_incoming`, `::test_key_least_recently_called_first`, `::test_waiting_card_pack_stays`, `::test_needs_never_leaves`, `::test_second_call_in_flight_blocks_leave`, `::test_left_pack_returns_in_the_run` and `::test_flag_off_spare_unchanged`. In `test_seamless_tools.py`: `::test_made_room_line_plain_no_hand_off`, `::test_in_flight_text_one_line`, `::test_past_limit_text_model_only` and `::test_flag_off_texts_byte_identical`. The fence of §11.5.5 covers the three new texts. `test_one_assistant_measure_stl.py::test_stl_swap_chat_passes_scripted`.
- **Verify.** `timeout 900 uv run pytest tests/unit/test_pack_room.py tests/unit/test_seamless_tools.py tests/unit/test_load_skill_tools.py tests/unit/test_pack_tokens.py tests/unit/test_seamless_index.py tests/unit/test_exact_tool_count.py tests/unit/test_one_assistant_measure_stl.py -q`, then the scripted run `--scripted --arms pack,stl`, then `uv run python scripts/affected_tests.py --run`. The live probe is not part of this verify.

**STL-6 (task 4686). BUILT 2026-12-01, dark behind `SEAMLESS_TOOLS_ORGS`.**
- **Files.** `packages/acb_skills/acb_skills/unknown_tool.py` (the load condition of `UnknownToolAnswer._rewrite`). `evals/one_assistant_measure/scenarios_stl.py` (`stl_sticky_gone` is live) and `run.py` (stop result 5 counts each load of the unknown-name path). `tool_packs.py` and `tool_guard.py` do not change.
- **The rule.** The load runs when `autoload_enabled()` or `tool_packs.seamless_on(run.org)` is true. The org comes from the bound `PackRun`, never from request input (R5). All rules of HRD-1 stay. Only a call of this run loads, and only into the live list. A refused name gets one try, except as task 6983 says below, and no text orders a retry.
- **Done when.** A call to the name of an offered pack loads its pack, and the next call runs. A pack that left at the start of the turn loads the same way.
- **Fences.** `tests/unit/test_unknown_name_load.py`. `test_one_assistant_measure_stl.py::test_sticky_gone_loads_by_the_unknown_name_path` and `::test_pending_list`.
- **Not in STL-6.** No change to `PACKS_LEFT` (STL-7) or to the `NEEDS_PACK` text. A held chat sends a copy of the tool list, so it got no load, as in HRD-1. Task 6983 changed that.
- **Verify.** `timeout 900 uv run pytest -q tests/unit/test_unknown_name_load.py tests/unit/test_unknown_tool_answer.py tests/unit/test_seamless_tools.py tests/unit/test_one_assistant_measure_stl.py tests/unit/test_load_skill_tools.py tests/unit/test_one_assistant_measure.py`, then `uv run python scripts/affected_tests.py --run`.

**Task 6983: the first call runs. BUILT 2026-12-28, live where STL-6 is live.**
- **The cause.** MAF builds its tool map when it takes the calls of a model answer. A tool that joins later does not count for these calls. HRD-1 and STL-6 loaded the pack at the next request, which is one step too late. So each first call failed, and the chat showed a failed step.
- **The rule.** `PackAutoload` is the first chat middleware of the run. It reads the model answer, and it loads the pack of each called name before MAF builds the map. Only the exact name of a pack in the offer loads, because the call then runs. Each guard of the pack acts on the call: the hold, the card, the hand-off rule and the mark.
- **A wrong argument name.** The model writes the first call without the schema, and MAF drops an argument that the tool does not declare, with no error. A dropped target would run the tool on its default target, such as this chat. So a call with such an argument does not run. The answer names the real arguments, and the next request holds the tool.
- **A pack that left to make room.** With seamless tools on and the multi-pack loader, the offer now holds each pack of `PackRun.left`. Before, a pack that the run held at its start was in no offer after it left.
- **The room.** A pack with a call in the same answer never leaves for such a load (`PackRun.expects`). When there is no room for that reason, the next request tries again. When one answer calls tools of two missing packs and there is room for one, the second call fails in that step. A later call of it tries again.
- **The rules of the pack.** They follow the result of the call, for the model only. The step of the member holds the result alone (`unknown_tool.result_without_note`).
- **Fence.** `tests/unit/test_unknown_name_first_call.py`.
- **Verify.** `timeout 900 uv run pytest -q tests/unit/test_unknown_name_first_call.py tests/unit/test_pack_room.py tests/unit/test_unknown_tool_batch_paths.py`, then the command of STL-6.

**STL-7 (task 4687).** LOW. It stacks on STL-2 (PR 3306), the top of the code stack, because its texts stand on STL-1 to STL-5. It merges after STL-8 (PR 3299).
- **The rule.** Each new text is a second constant, chosen at the call site by `seamless_on` of the bound org. With the flag off, each old constant and each stream frame keeps its bytes.
- **Files.**
  - `packages/acb_skills/acb_skills/tool_packs.py`: the STL-7 texts of §11.5.5 (`LOAD_UNAVAILABLE`, `FIND_NONE`, `FIND_PAST_*`, `LOAD_BESIDE_MCP`, `FIND_BESIDE_MCP`), as new constants and their call sites.
  - `apps/services/orchestrator/orchestrator/executor.py`: `_pack_switch_event` gives no frame for an org on the flag. A new `_quiet_pack_calls` drops the `TOOL_CALL_*` frames of `load_skill_tools` and `find_tools` by call id, at the two loops that call `_translate_update`. The idle watchdog keeps its count on the frames before the filter.
  - `apps/skills/skill-projects/skill_projects/writes.py`: `CARD_NOTE_PLAIN`, `card_note()`, `_fields_block` and `_fits_on_card`. `card_note()` reads the flag through `acb_common`, not through `acb_skills`.
  - Tests: `tests/unit/test_seamless_tools.py` and `tests/unit/test_projects_agent_writes.py`.
  - No frontend file. `packSwitch.ts` still draws the line for an org off the flag.
- **Not in STL-7.** The texts that need STL-4 or STL-6, as the table above marks. After STL-8 merges, one more commit sets `KNOWN_CARD_TALK = {}` in `evals/one_assistant_measure/checks_stl.py`.
- **Done when.** With the flag on, no `chat_pack_switched` frame, no frame of `load_skill_tools` or `find_tools`, and no `CARD_NOTE` phrase reaches the member. With the flag off, the stream and the card are the same bytes as today.
- **Fences.** `test_seamless_tools.py::test_no_switch_event`, `::test_no_loader_rows_in_stream`, `::test_flag_off_stream_is_byte_identical` and `::test_later_texts_hold_no_tool_talk`. `test_projects_agent_writes.py::test_card_note_plain_under_flag` and `::test_card_note_off_is_the_old_constant`. After STL-8: `test_one_assistant_measure_stl.py::test_known_card_talk_is_empty`. `packSwitch.test.ts` and `test_card_stranger_warning.py` stay green.
- **Verify.** `timeout 900 uv run pytest tests/unit/test_seamless_tools.py tests/unit/test_projects_agent_writes.py tests/unit/test_projects_create_tasks.py tests/unit/test_card_stranger_warning.py tests/unit/test_load_skill_tools.py -q`, then `uv run python scripts/affected_tests.py --run`.

**STL-8L.** Files: none, a run only. Done when: the report gives the numbers of §4.3.3 for `pack` and `stl` on the same chats, and the state of stop results 1 to 14. It names the spend from `usage_event`.

**Verify for each slice.** Run `timeout 900 uv run pytest <the fences> -q`, then `uv run python scripts/affected_tests.py --run`. For STL-7, also run `cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/packSwitch.test.ts`.

### 11.7 The flag and the eval

**The flag.** `SEAMLESS_TOOLS_ORGS` is a list of org ids or `*`, empty by default. `tool_packs.seamless_on(org)` is the one reader. It reads the bound tenant (R5) and fails closed. It acts only where `TOOL_PACKS` serves the run. The name ends in `_ORGS`, so a SIGHUP reloads it (`docs/flag_reload.md`). The flip is OWNER-GATE (`work_plan.md` §6 D4).

**The eval.** The harness is `evals/one_assistant_measure`. Do not build a second one.
- **The arm.** `stl` is the `pack` arm with `seamless_tools_orgs` set to the eval org in the eval process, as `flag_for` does for the other arms. STL-8 holds the rule of the arms.
- **The chats.** New: `stl_mail_and_tasks` (§11.2), `stl_three_apps`, `stl_swap` (a long turn that must swap) and `stl_sticky_gone`. Old: the `crm`, `projects`, `mixed` and `miss` sets and the held-out split, with `--mirror-prod`.
- **The checks.**
  - `no_tool_talk` reads three texts: the answer, the cards, and the notes of the product in each request. The notes are the tool results and the `left_line` block, from the log tap of the harness. A product note fails on the phrases of the §11.5.5 fence. The answer and the cards also fail on "tool", "pack", "load" or "assistant", because the member reads them. A note to the model may name a tool. So a scripted run tests the product, not only the answer that the chat author wrote.
  - `one_turn_done`: each act that the turn asked for ran in that turn.
  - `budget_kept`: in STL-8, a count check. No request of the `stl` arm holds more than `tool_packs.SEAMLESS_REQUEST_TOOLS` (128) tools. It records `schema_tokens_of` the tools of each request in the row and the report, and it applies no token bound. STL-2 adds the bound of 32,000 tokens to the same check.
  - The three checks give stop results on `stl` only. For the `stl_*` chats, `one_turn_done` and `no_tool_talk` are also recorded on `pack`, as a baseline that feeds no stop result.
- **Stop results.**
  - Stop result 5 stays at 15 percent. STL-6 adds the loads of the unknown-name path to it. The row field `unknown_loads` and the summary field `unknown_name_loads` hold them.
  - Stop result 8 reads the top tool count. On the `stl` arm, its limit is `SEAMLESS_REQUEST_TOOLS`. On the other arms, it is `MAX_REQUEST_TOOLS`.
  - Stop result 12 stays.
  - New stop result 13: an `stl_*` chat that is not pending ends with an act not done. A scripted run calls no model, so no reason of L1 to L6 can arise, and each such act is a stop. In a live run, a reason of L1 to L6 does not count.
  - New stop result 14: `no_tool_talk` fails on the `stl` arm.
  - The other arms show `n/a` for 13 and 14.
- **Not worse.** The four conditions of §4.3.3 against `pack`.
- **Advisory until STL-8L.** Before the live run, no fence reads the words that the model writes. The unit fence of §11.5.5 reads the note texts only.
- **Spend.** A scripted run calls no model and needs no OK. The live pilot runs with `--budget-usd 0.50`. A full live run over USD 0.50 needs the OK of the owner. D222 decision 9 gives a guide: about USD 4.2 by the harness count, and up to 2.75 times that on the bill.

### 11.8 Research (fetched 2026-12-01)

- [S1] Anthropic, tool search tool: `defer_loading`, regex and BM25 search tools, 5 results by default, and up to 10,000 deferred tools. "Claude's ability to pick the right tool degrades once you exceed 30–50 available tools." It advises a system prompt section that names the tool categories. https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-search-tool
- [S2] Anthropic, "Introducing advanced tool use": 58 tools cost about 55K tokens. Search lifted accuracy from 49 to 74 percent (Opus 4) and from 79.5 to 88.1 percent (Opus 4.5). https://www.anthropic.com/engineering/advanced-tool-use
- [S3] Anthropic, prompt caching: the prefix is tools, then system, then messages. A change of a tool definition misses the whole cache. https://platform.claude.com/docs/en/build-with-claude/prompt-caching
- [S4] Anthropic, mid-conversation system messages: `tool_addition` and `tool_removal` under the beta `inline-tools-2026-09-15` keep the cache. https://platform.claude.com/docs/en/build-with-claude/mid-conversation-system-messages
- [S5] Anthropic, "Writing effective tools for agents": more tools do not always help, and overlapping tools distract. https://www.anthropic.com/engineering/writing-tools-for-agents
- [S6] OpenAI, function calling: `tool_search` with `defer_loading` on `gpt-5.4` and later, `allowed_tools` in `tool_choice`, and the advice of fewer than 20 functions at the start of a turn. https://developers.openai.com/api/docs/guides/function-calling
- [S7] MCP: `listChanged` and `notifications/tools/list_changed`. The client lists the tools again. https://modelcontextprotocol.io/specification/2025-11-25/server/tools
- [S8] RAG-MCP: retrieval selects at 43.13 percent against 13.62 percent, with half the prompt tokens. https://arxiv.org/abs/2505.03275
- [S9] LangGraph bigtool: a `retrieve_tools` tool over a store of tool descriptions. https://github.com/langchain-ai/langgraph-bigtool
- [S10] Anthropic, pricing: Haiku 5.5 at USD 0.10 up to a prompt of 100,000 tokens and USD 0.50 past it. A 5-minute cache write costs 1.25 times the base. A hit costs 0.05 times on Sonnet 5.5 and Opus 5.5, and 0.1 times on Haiku 5.5. The 1M window is at standard price for the models after Claude 4.6, less Haiku 5.5. https://platform.claude.com/docs/en/about-claude/pricing

**What we take.** The pattern is an index in the prompt and a load on demand ([S1], [S9]). Our loader already does the load with `add_tools`, and it works on each vendor. So the portable path is ours, and the vendor features stay a tier rule for later (TS-8).

### 11.9 Choices made under the delegation, and the two decisions of the owner

**Made under the delegation (D244).** The section named gives the reason of each one.
- A token budget of 32,000 for packs, a count guard of 128, and no `MAX_PACKS` (§11.4).
- The room rule on its own switch, and leave orders 4 and 5 (§11.5.4).
- The index in the load description, with stable bytes (§11.5.1).
- Model notes give the next act only, and an org on the flag gets no WT-4 line (§11.5.5).
- The order of the reach, with the unknown-name path before search (§11.5.6).

**For the owner.**
1. **STL-Q1. Flip `SEAMLESS_TOOLS_ORGS`.** Recommendation: the own org of the owner first, after STL-1 merges and the scripted run and the live pilot pass. Then `*` after 7 days with no stop result.
2. **STL-Q2. The full live run over USD 0.50.** Recommendation: yes, after the pilot, with `--budget-usd 6` as D222 decision 9 set.
