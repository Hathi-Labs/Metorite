"""The per-org rollout flags of `Settings`, sorted by name, one block each.

CIV-HS slice 3 (task 3284, docs/merge_hotspots.md). Every `*_orgs` and `*_modes`
field of `Settings` lives HERE, and only here. A new flag goes at its sorted place.
Two flag PRs then edit different hunks, unless their names are neighbours. A flag
that is not a per-org list (a switch, a limit, a secret) stays in `settings.py`.

The reload code takes the names of these fields (`gateway.flag_reload.RELOADABLE`,
by the pattern `[a-z0-9_]+_(orgs|modes)`). `Settings` inherits them, so
`Settings.model_fields` holds each one, and each reader is unchanged.

Fence: tests/unit/test_flag_registry.py.
"""
from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class FlagRegistry(BaseSettings):
    """The `*_orgs` and `*_modes` fields. `Settings` extends this class."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ── Forms of address (WS-63 PZ-40, personalization.md §16.4) ────────────
    #
    # ADDRESS_FORMS_ORGS: a comma list of organization ids, or `*`. Empty: off,
    # the default. On, the name question of the interview offers "just my name"
    # first and then the forms that fit the member's language, and the profile
    # block tells the chat to use `address.name` exactly as written. The
    # profile switch must be on too. The one reader is
    # `acb_common.assistant_profile.address_forms_for`. A SIGHUP reload applies
    # a change (`gateway/flag_reload.py`). It calls no model.
    # Fences: tests/unit/test_honorifics.py.
    address_forms_orgs: str = ""

    # EA-10p (EA3-27, spec §10.6): the organizations that may connect an
    # agent while the flag is on. Ids with a comma between them, or `*` for
    # each organization. Empty allows none, so the default is fail-closed.
    # `acb_auth.agent_oauth.org_allowed` is the one reader. The gateway and
    # the edge both read it, so both units need the same value. 🔴 A change
    # on a box is gate `enforcement-flip`.
    agent_access_orgs: str = ""

    # ── Agents: the accounts of a machine, person only (FORGE-W10b, task 6154,
    #    metorite_forge.md §14.2) ─────────────────────────────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, `GET /agent-machines` gives `accounts`, `accounts_at`
    # and the account names of `last_switch` and `limits` only to the person
    # of the machine. Each other caller, also a holder of `data:org:read`,
    # gets null for each and still sees the machine and its stop state
    # (owner, answer c6f2201f, 2026-12-13). Off, only the `initial` of an
    # account is person-only, as it is always. The route still needs AGENT_BOX_HEALTH_ORGS.
    # The one reader is `acb_auth.agent_oauth.account_privacy_allowed`, and
    # only the gateway reads it. A SIGHUP reload applies a change. A flip is
    # OWNER-GATE (`enforcement-flip`). Fence:
    # tests/unit/test_agent_box_health_r8.py (TestTheAccountPrivacy).
    agent_account_privacy_orgs: str = ""

    # ── Who may answer an addressed question (WS-MCP SW-121, D249) ───────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. It acts only where `agent_questions_orgs` also names the
    # org. On, only the addressee answers a question whose `content.for` names
    # a person (403 `answer_addressee_only`), and `record_outside_decision`
    # refuses such a question with 409 `addressed_question`. Off, each rule
    # stays as it was. The one reader is
    # `gateway.routes.projects.filters.answer_addressee_only`. A SIGHUP reload
    # applies a change. A flip is OWNER-GATE (`enforcement-flip`).
    # Spec: agent_coordination.md §5.13.8. Fence: tests/unit/test_answer_addressee_r8.py.
    agent_answer_addressee_orgs: str = ""

    # ── Who may answer for the addressee (WS-MCP SW-121a, D249, Q24) ─────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. It acts only where `agent_answer_addressee_orgs` (and so
    # `agent_questions_orgs`) also names the org. On, the stand-in routes
    # `/projects/answer-stand-ins` answer, an active stand-in of the addressee
    # answers an addressed question (`answered_as: stand_in`), a stand-in who
    # is the run's member gets 403 `answer_own_run`, and a question that the
    # asker marks `giver_only` refuses a stand-in (403 `answer_giver_only`).
    # An agent sets `giver_only` through `ask_on_task` and the edge. SW-121g
    # (task 5459) builds that half. The key is live in the tool, and this flag
    # keeps its effect dark. The mark binds only
    # where the org keeps addressed questions for the addressee.
    # Off, the routes answer 404 and no stand-in has a right. The one reader
    # is `gateway.routes.projects.filters.answer_stand_ins_on`. A SIGHUP reload
    # applies a change. A flip is OWNER-GATE (`enforcement-flip`).
    # Spec: agent_coordination.md §5.13.8. Fence: tests/unit/test_answer_stand_ins_r8.py.
    agent_answer_stand_ins_orgs: str = ""

    # ── Agents: an early nudge for a quiet blocking run (EOS-5, task 5465,
    #    agent_coordination.md §3.3) ──────────────────────────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, the sweep of SW-10a sends ONE bell after 30 minutes of
    # quiet when the run's task blocks an open task, and Needs attention lists
    # such a run as a stalled row with the reason `quiet_blocking` and sorts
    # the stalled rows by the open tasks they block. Off, the sweep and the
    # wire do not change. The sweep also needs AGENT_RUN_SWEEP_ENABLED. The
    # one reader is `gateway.routes.projects.filters.blocker_nudge_allowed`.
    # A SIGHUP reload applies a change. A flip is OWNER-GATE
    # (`enforcement-flip`). Fences: tests/unit/test_agent_run_sweep_r8.py,
    # tests/unit/test_needs_attention_r8.py.
    agent_blocker_nudge_orgs: str = ""

    # ── Agents: the box heartbeat (WS-MCP SW-77a, agent_coordination.md SW-77a) ──
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, the edge does not list `report_box_health`, and
    # `POST /agent-box-health` answers 404, so no box writes its health. The
    # one reader is `acb_auth.agent_oauth.box_health_allowed`. The gateway and
    # the edge both read it, so both units need the same value. A SIGHUP
    # reload applies a change in the gateway. A flip is OWNER-GATE
    # (`enforcement-flip`). Fence: tests/unit/test_agent_box_health_r8.py.
    agent_box_health_orgs: str = ""

    # ── Agents: release the runs of a session (WS-MCP SW-62 item 4, task 4137) ──
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, `POST /projects/agents/sessions/{node_id}/release`
    # answers 404, and the `session=` read of the map says `can_release: false`,
    # so the Agents view shows no "Release all runs" button. The route also
    # needs AGENTS_VIEW_ORGS and AGENT_MAP_ORGS. The one reader is
    # `gateway.routes.projects.agent_summary.agent_bulk_release_allowed`. A
    # SIGHUP reload applies a change. A flip is OWNER-GATE (`enforcement-flip`).
    # Fence: tests/unit/test_agent_bulk_release_r8.py.
    agent_bulk_release_orgs: str = ""

    # EA-17c-1 (D-EA-13, spec §10.8): the organizations where a member may
    # change the grant of their own agent connection, through
    # `PATCH /agent-access/connections/{id}`. The same shape as
    # `agent_access_orgs`: ids with a comma between them, or `*`. Empty, the
    # default, keeps the route dark, so it answers 404. Only the gateway
    # reads it, at each call, so a SIGHUP reload applies a change
    # (`docs/flag_reload.md`). `acb_auth.agent_oauth.change_access_allowed`
    # is the one reader. 🔴 A change on a box is gate `enforcement-flip`.
    agent_change_access_orgs: str = ""

    # ── Start an agent from the chat (FORGE-W4, metorite_forge.md §11.5) ─────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, the chat tools `agent_places`, `start_agent`,
    # `agent_sessions`, `stop_agent`, `stopped_agents`, `restart_agents` and
    # `restart_silent_agent` work in the member's own chat. Each start and each stop shows one card first. Off, no chat holds the tools, and
    # their pack is hidden (`tool_packs.hidden_packs`). The one reader is
    # `acb_common.agent_chat_start_flag.agent_chat_start_on`. A SIGHUP reload
    # applies a change. A flip is OWNER-GATE (`enforcement-flip`).
    # Fence: tests/unit/test_start_agent_tool.py.
    agent_chat_start_orgs: str = ""

    # SW-45 (agent_coordination.md §3.10.1): the scope of an agent claim, for
    # each organization. `org=mode` pairs with a comma between them, for
    # example `<org id>=warn`. `*` names each organization, and an exact id
    # wins over `*`. A mode is `off`, `warn` or `refuse`. Empty, an unknown
    # mode and an unknown organization read as `off`, the default. Off, an
    # agent claims any task that it sees, and `my_work` has no `own_app_free`
    # rows. A SIGHUP reload applies a change (`docs/flag_reload.md`). The one
    # reader is `acb_auth.agent_oauth.claim_scope_mode`. The policy store does
    # not read it (`agent_policies.FLAGS_NOT_YET`) until SW-46 wires the key
    # `claim_scope_mode`. 🔴 A change on a box is gate `enforcement-flip`.
    # Fences: tests/unit/test_agent_claim_scope_r8.py and
    # test_agent_policies_r8.py::test_the_claim_scope_flag_is_not_read_by_the_store.
    agent_claim_scope_modes: str = ""

    # ── Agents: the dispatch record (WS-MCP SW-108b-1, agent_coordination.md
    #    §3.12.10, task 4152) ────────────────────────────────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, the edge does not list `dispatch_task`, and
    # `POST /projects/agent-runs/{run_id}/dispatches` answers 404 before any
    # read. The route also needs AGENT_MAP_ORGS. SW-108b-2 makes the claim
    # read the record under the same flag. The one reader is
    # `acb_auth.agent_oauth.dispatch_record_allowed`. The gateway and the edge
    # both read it, so both units need the same value. A SIGHUP reload applies
    # a change in the gateway. A flip is OWNER-GATE (`enforcement-flip`).
    # Fence: tests/unit/test_agent_run_dispatch_r8.py.
    agent_dispatch_record_orgs: str = ""

    # ── Guidance for agents (WS-MCP SW-31a, agent_coordination.md SW-31) ────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, the `/agent-guidance` routes answer 404 and the MCP
    # answers of `get_task_context`, `claim_task` and `my_work` carry no
    # `guidance` key. The one reader is
    # `gateway.routes.agent_guidance.guidance_allowed`. A SIGHUP reload applies
    # a change (`gateway/flag_reload.py`). Fence:
    # tests/unit/test_agent_guidance.py.
    agent_guidance_orgs: str = ""

    # ── Agents: the lenses of the Agents view (WS-MCP AMR-1, §5.12) ──
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, the Agents canvas of Projects draws the Board, Graph and
    # List lenses, and its phone view. Off, it draws the map of SW-103. It opens
    # no data: the map read still needs AGENTS_VIEW_ORGS and AGENT_MAP_ORGS.
    # AMR-4: on, the map read also answers `detail=summary` and `session=`,
    # through the same reach rule as the map.
    # The one reader is `gateway.agent_lenses_flag.agent_lenses_allowed`, and
    # `GET /auth/me/shell` serves the answer as `agent_lenses`. A SIGHUP reload
    # applies a change. A flip is OWNER-GATE (`enforcement-flip`).
    # Fence: tests/unit/test_auth_me_shell_r8.py.
    agent_lenses_orgs: str = ""

    # ── Agents: the Claude limit of a machine (LIMIT-1b, agent_coordination.md §3.12.20) ──
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, the machine record keeps the limit that a box reports,
    # `GET /agent-machines` returns it as `limits`, a run that matches it reads
    # `paused_limit`, the sweep of SW-10a sends no `agent_quiet` nudge for that
    # run, and one bell goes out for each incident. Off, each write sets the
    # three limit columns to NULL, and each field is absent or null. The route
    # still needs AGENT_BOX_HEALTH_ORGS. The one reader is
    # `acb_auth.agent_oauth.limit_alerts_allowed`, and only the gateway reads
    # it. A SIGHUP reload applies a change. A flip is OWNER-GATE
    # (`enforcement-flip`). Fence: tests/unit/test_agent_limit_alerts_r8.py.
    # FLEET-3 (task 5083) adds the kind `signed_out` under the same flag: a
    # lost Claude or Metorite sign-in of a lane, and the wire word `signed_out`.
    agent_limit_alerts_orgs: str = ""

    # ── Agents: the state of a machine (WS-MCP MCAP-6a, task 7136,
    #    agent_coordination.md §3.12.19) ────────────────────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, the map read gets `machines` and `GET /agent-machines`
    # gets `states`: which machine is down, resting or not in use. A person
    # may then set a machine to "Not in use". Off, both answers are as before,
    # and the write answers 404. The two machines routes still need
    # AGENT_BOX_HEALTH_ORGS. The one reader is
    # `acb_auth.agent_oauth.machine_state_allowed`, and only the gateway reads
    # it. A SIGHUP reload applies a change. A flip is OWNER-GATE
    # (`enforcement-flip`). Fence: tests/unit/test_machine_state_r8.py.
    agent_machine_state_orgs: str = ""

    # ── Agents: the map read (WS-MCP SW-102, agent_coordination.md §5.12) ──
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, `GET /projects/agents/overview?shape=map` answers
    # 404, and the plain overview does not change. The map also needs
    # AGENTS_VIEW_ORGS. The one reader is
    # `gateway.routes.projects.agent_summary.agent_map_allowed`. A SIGHUP
    # reload applies a change. A flip is OWNER-GATE (`enforcement-flip`).
    # Fence: tests/unit/test_agent_map_r8.py.
    # SF-10b: the flag guards `?shape=reviews` of the same route too, the
    # review-round read (software_factory.md §5.3). Off, it answers the same
    # 404. Fence: tests/unit/test_agent_review_read_r8.py.
    agent_map_orgs: str = ""

    # ── Agents: the notice channel (WS-MCP SW-64, task 5462,
    #    agent_coordination.md §3.11.1) ─────────────────────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, the run's member, the app lead of the task (with
    # APP_LEAD_RUNS_ORGS on) and an owner or admin who sees the run may post a
    # steer or a pause through `POST /projects/agent-runs/{run_id}/notices`,
    # or to each run of a target through `POST /projects/agent-notices` (EOS-3).
    # The run's own agent then gets the unread notices on the results of
    # post_agent_activity, claim_task, my_work, get_task_context and
    # ask_on_task. Off, the two routes answer 404, and no answer carries
    # `notices` or `unread_notices`. The one reader is
    # `gateway.routes.projects.filters.agent_notices_allowed`. Only the gateway
    # reads it: the edge passes on what the gateway sends. A SIGHUP reload
    # applies a change. A flip is OWNER-GATE (`enforcement-flip`).
    # Fence: tests/unit/test_agent_notices_r8.py.
    agent_notices_orgs: str = ""

    # ── Agents: a review record from a person (WS-SF SF-10c, task 4387,
    #    software_factory.md §5.3) ───────────────────────────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, a signed-in member records one review verdict through
    # `POST /projects/agent-runs/{run_id}/jobs` under an open run of that
    # member. Off, a person's call answers the one 404 of an unknown run,
    # before any read. The agent arm does not read it. The route also needs
    # AGENT_MAP_ORGS. The one reader is
    # `gateway.routes.projects.agent_summary.agent_person_review_allowed`. A
    # SIGHUP reload applies a change. A flip is OWNER-GATE (`enforcement-flip`).
    # Fence: tests/unit/test_agent_review_record_person_r8.py.
    agent_person_review_orgs: str = ""

    # ── The policy store of agent work (WS-MCP SW-94, agent_coordination.md
    #    §3.11.5 and SW-94) ───────────────────────────────────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, `POST /agent-policies` answers 404, and `policy_for`
    # and `policy_for_actor` give the shipped default under the master flag of
    # each key. The one reader is
    # `gateway.routes.agent_policies.policies_allowed`. A SIGHUP reload applies
    # a change (`gateway/flag_reload.py`). Fence:
    # tests/unit/test_agent_policies_r8.py.
    agent_policy_orgs: str = ""

    # SW-56 (agent_coordination.md SW-56): the organizations where the results
    # of `claim_task` and `my_work` carry the `protocol` block, up to six short
    # lines of fixed server text. The same shape as `agent_access_orgs`: ids
    # with a comma between them, or `*`. Empty, the default, leaves the key
    # out. Only the edge reads it, at each call, through
    # `acb_auth.agent_oauth.protocol_allowed`. 🔴 A change on a box is gate
    # `enforcement-flip`.
    agent_protocol_orgs: str = ""

    # ── Questions for me (WS-55 EA-18a, external_agent_access.md §12.8) ──────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, `GET /projects/agent-questions` answers 404, the
    # creator joins no `agent_question` audience, and any member who sees the
    # task may answer (D-EA-10 point 1). On, all five points of D-EA-14 apply.
    # The one reader is `gateway.routes.projects.filters.agent_questions_allowed`.
    # A SIGHUP reload applies a change. A flip is OWNER-GATE (`enforcement-flip`).
    # Fence: tests/unit/test_agent_questions_r8.py.
    agent_questions_orgs: str = ""

    # ── Metorite Forge: Ready on a board card (FORGE-W8, task 6065,
    #    metorite_forge.md §11.6a) ───────────────────────────────────────────
    #
    # A comma list of organization ids, or `*`. Empty, the default, is off:
    # no list row gets the key `agent_ready`, no Ready statement runs, and
    # `POST /projects/agent-runs/{run_id}/seen` answers 404 and writes no row.
    # On, each list row whose newest run completed and that the viewer has not
    # seen gets `agent_ready`, and the route marks a run seen for the caller.
    # The one reader is `gateway.routes.projects.filters.agent_ready_allowed`.
    # A SIGHUP reload applies a change. The flip is owner-only
    # (`enforcement-flip`). Fence: tests/unit/test_agent_ready_r8.py.
    agent_ready_orgs: str = ""

    # `agent_registry_orgs` (2026-10-11, found in the WS-54 IN-7 review) lists
    # the organization ids that may change the agent registry: register, pull,
    # delete and patch on `/agent`. Grammar of `crm_orgs`: ids with a comma
    # between them, or `*`. Default empty means NO organization (fail closed).
    # The registry is deployment-wide, a register clones a repo with the
    # operator's GITHUB_TOKEN, and its code runs inside the shared gateway. So
    # only the platform operator's organization belongs here. The one parse
    # is `acb_auth.agent_operator.registry_operator_orgs`.
    # ⚠️ Exactly ONE id also names the org that owns the deployment
    # `agents.json` (`_agents_file_org`), and the org of each agent run that a
    # signed webhook starts. With `*`, or with a second id, the file has no
    # owner and no webhook starts an agent (task 6833). Fences:
    # tests/unit/test_agent_registry_operator_only.py and
    # tests/unit/test_webhook_run_org.py.
    agent_registry_orgs: str = ""

    # SW-34a (agent_coordination.md SW-34a, external_agent_access.md §9.3): the
    # organizations where the edge serves MCP resources (`resources/list`,
    # `resources/templates/list`, `resources/read`). The same shape as
    # `agent_access_orgs`: ids with a comma between them, or `*`. Empty, the
    # default, keeps them dark: the list is empty and a read is not found.
    # `acb_auth.agent_oauth.resources_allowed` is the one reader, at each call.
    # 🔴 A change on a box is gate `enforcement-flip`.
    agent_resources_orgs: str = ""

    # ── The write fence of an agent session (WS-MCP SW-16b) ─────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, a signed MCP agent session that holds a task changes
    # only that task and its subtasks, and comments only on their direct
    # parents. Other task writes get 403 `outside_write_fence`, and nothing is
    # written. Off, each write rule stays as it was. The one reader is
    # `gateway.routes.projects.write_fence.fence_on`. A SIGHUP reload applies
    # a change. A flip is OWNER-GATE (`enforcement-flip`).
    # Spec: agent_coordination.md SW-16b. Fence: tests/unit/test_agent_write_fence_r8.py.
    agent_write_fence_orgs: str = ""

    # ── Agents: the member view in Projects (WS-AGA AGA-6) ──────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, every route of `agents_view.md` answers 404, today
    # `GET /projects/agents/overview` (AGA-7). The one reader is
    # `gateway.routes.projects.agent_summary.agents_view_allowed`. A SIGHUP
    # reload applies a change. A flip is OWNER-GATE (`enforcement-flip`).
    # Fence: tests/unit/test_agents_overview_r8.py.
    agents_view_orgs: str = ""

    # `AI_ACCOUNTING_TIER_ORGS` (task 7226, ai_tier_routing.md §4.3b): the orgs
    # whose chat takes `tier-powerful` for a question about the books of an
    # accounting connector (Business Central, Tally). A comma list of
    # organization ids, or `*`. Empty means OFF, the default. A turn with no
    # such tool, or with no such question, keeps its tier. The one reader is
    # `acb_skills.tier_policy.accounting_tier_on`, and it fails closed. A
    # SIGHUP reload applies a change. Only the owner flips it, because it
    # raises what the org pays for such a turn.
    # Fence: tests/unit/test_accounting_tier.py.
    ai_accounting_tier_orgs: str = ""

    # Chat speed (task 3592): the orgs whose DELEGATED runs ask no turn-kind
    # question. A comma list of organization ids, or `*`. Empty means OFF,
    # and a delegated run waits for the answer as before (up to 3 s). With
    # it on, the run starts at once on the `chat` kind, so a `plan`,
    # `analysis` or `code` task no longer raises its tier. The one reader is
    # `acb_skills.tier_policy.turn_kind_nowait_on`, and it fails closed.
    # Spec: ai_tier_routing.md §4.3. It reloads with no restart
    # (docs/flag_reload.md).
    #
    # 🔴 OWNER-GATE on production: it changes the tier that a delegated run
    # pays for. Fence: tests/unit/test_turn_kind_nowait.py.
    ai_turn_kind_nowait_orgs: str = ""

    # ── The trigger of the project alignment check (WS-ALN ALN-1, D160) ─────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. A task write of a listed org enqueues one `align.check`
    # job, and only while `job_queue` is on too. `prune` deletes no queued
    # row, so a queue with no worker would grow without a bound
    # (`project_alignment.md` §5 item 8). The one reader is
    # `gateway/align/trigger.py::jobs_enabled`. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). The handler of ALN-1 is a stub, so a
    # flip spends nothing, and it is gate `enforcement-flip`. Fence:
    # tests/unit/test_align_trigger.py.
    align_jobs_orgs: str = ""

    # `api_chat_orgs` (WS-API API-4, task 3790, 2026-12-01) lists the
    # organization ids whose chat holds the shared API tools
    # (`api_connections.md` §2.4, §4.2), in the grammar of `crm_orgs`. The
    # attach needs this flag AND `api_connections_orgs`, because production
    # holds `api_connections_orgs=*`. Default empty means NO organization.
    # The one reader is `acb_common.api_connections_flag.api_chat_allowed`. A
    # `*_ORGS` key, so a SIGHUP reload applies it (`docs/flag_reload.md`).
    # The flip is gate `enforcement-flip`. Fences:
    # tests/unit/test_api_chat_tools.py, tests/unit/test_flag_reload.py.
    api_chat_orgs: str = ""

    # `api_connections_orgs` (WS-API API-1, task 3787, D228, 2026-11-19)
    # lists the organization ids that may use an API connection in the chat
    # (`api_connections.md` §4, D-API-8), in the grammar of `crm_orgs`.
    # Default empty means NO organization. API-1 declares it, and the later
    # rung 1 slices read it. The one reader is
    # `acb_common.api_connections_flag.api_connections_allowed`. A `*_ORGS`
    # key, so a SIGHUP reload applies it (`docs/flag_reload.md`). The flip
    # waits for the rung 1 demo, and it is gate `enforcement-flip`. Fence:
    # tests/unit/test_api_templates.py.
    api_connections_orgs: str = ""

    # `api_discovery_orgs` (WS-API API-8a S3b, task 4833, 2026-12-02) lists
    # the organization ids whose admins may connect an API template of their
    # own (`api_connections.md` §2.14), in the grammar of `crm_orgs`, or `*`.
    # Default empty means NO organization: `POST
    # /integrations/api/org/connect` answers 404, and the loader and
    # `closed_list` read no org row, so a stored template loads as nothing.
    # The connect route also needs `api_connections_orgs`. The one reader is
    # `acb_common.api_connections_flag.api_discovery_allowed`. A `*_ORGS`
    # key, so a SIGHUP reload applies it (`docs/flag_reload.md`). It opens an
    # egress path to a host that an admin gives, so the flip is owner-only
    # until the owner approves the walk of S6 (D218, `work_plan.md` §6.0 D4).
    # Fences: tests/unit/test_api_org_templates.py,
    # tests/unit/test_flag_reload.py, tests/unit/test_flag_flip.py.
    api_discovery_orgs: str = ""

    # `api_reconnect_orgs` (WS-54 FLOW-4, task 5243, 2026-12-27) lists the
    # organization ids whose reconnect of Zoho Books takes the organization
    # of the row with no pick sheet and keeps the grant of the row
    # (`api_connections.md` §2.11), and whose chat gives an admin the link to
    # connect again (FLOW-5, `integrations_console.md` §3.11.5), in the grammar of `crm_orgs`, or `*`.
    # Default empty means NO organization: each consent works as before. The
    # routes also need `api_connections_orgs`. The one reader is
    # `acb_common.api_connections_flag.api_reconnect_allowed`. A `*_ORGS`
    # key, so a SIGHUP reload applies it (`docs/flag_reload.md`). The owner
    # approves the flip after the preview (D218). Fences:
    # tests/unit/test_api_connect_reconnect.py, tests/unit/test_flag_reload.py.
    api_reconnect_orgs: str = ""

    # ── App Home (navigation_shell.md §4.6, D253, AH-1 task 5128) ───────────
    #
    # `app_home_orgs` lists the organization ids whose sidebar opens an app
    # with a Home on that Home, in the grammar of `crm_orgs`, or `*`. Default
    # empty means NO organization, and each app opens on its old first page.
    # It opens no data and no route. The one reader is
    # `gateway.app_home_flag.app_home_allowed`, and `GET /auth/me/shell`
    # serves the answer as `app_home`. A `*_ORGS` key, so a SIGHUP reload
    # applies it (`docs/flag_reload.md`). The flip is the owner's, after the
    # owner approves the captures (D145, `work_plan.md` §6.0 D4). Fences:
    # tests/unit/test_auth_me_shell.py, tests/unit/test_flag_reload.py,
    # tests/unit/test_flag_flip.py.
    app_home_orgs: str = ""

    # ── The app lead acts on a teammate's run (WS-MCP SW-48) ────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default, and the rule of Release stays as it was. On, a lead of the
    # project of a run's task, or of an ancestor project, may Release and
    # Resume the run (agent_coordination.md §3.10.2, Q9). It never lets the
    # lead answer a question. The one reader is
    # `gateway.routes.projects.filters.app_lead_runs_allowed`. A SIGHUP reload
    # applies a change. A flip is OWNER-GATE (`enforcement-flip`).
    # Fence: tests/unit/test_agent_runs_r8.py.
    app_lead_runs_orgs: str = ""

    # ── The app roots of the app-owner map (WS-MCP SW-44) ───────────────────
    #
    # `org_id=root_project_id` pairs with a comma between pairs. A root is the
    # project whose direct children are the apps of the org, for example
    # "Metorite Application". An org may name more than one root. Empty means
    # off, the default: the Needs attention kind `no_lead` ("App project with
    # no lead") lists nothing. A pair with no `=`, or a root that is not a
    # UUID, names nothing. The one reader is
    # `gateway.routes.projects.needs_attention.app_roots_of`. A SIGHUP reload
    # applies a change (`gateway/flag_reload.py`). Only the owner writes the
    # value. Fence: tests/unit/test_needs_attention_r8.py.
    app_owner_root_orgs: str = ""

    # ── The app requests of agents (WS-MCP MCP-P1b-1) ──────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, the four request routes of `/agent-access` answer 404,
    # and Integrations, AI agents shows no list "Waiting for you". It is the
    # dark switch of the approval store, because `AGENT_ACCESS_ENABLED` is on in
    # production. The one reader is `gateway.app_requests.requests_allowed`.
    # A SIGHUP reload applies a change. Only the owner flips it, under a dated
    # `enforcement-flip` grant, after MCP-P1b-2 or STU-B2c-2 can ask. Fence:
    # tests/unit/test_app_requests_r8.py.
    app_requests_orgs: str = ""

    # ── The briefing at the start of a chat (WS-63 PZ-34, D142) ─────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. It opens the block of PZ-34: the newest summaries of the
    # member's other private chats and their tasks that are due
    # (`personalization.md` §15.4). The profile switch (`enabled_for`) must be
    # on for the org too. The one reader is
    # `acb_common.assistant_profile.briefing_for`. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). It calls no model. Fences:
    # tests/unit/test_executor_briefing_block.py, tests/unit/test_chat_summary.py.
    assistant_briefing_orgs: str = ""

    # ── A summary of each private chat (WS-63 PZ-33, D142) ──────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. It opens the summary job of PZ-33b and the Settings
    # section of PZ-35 (`personalization.md` §15.8). PZ-33a adds no caller.
    # The profile switch (`enabled_for`) must be on for the org too. The one
    # reader is `acb_common.assistant_profile.chat_summary_for`. A SIGHUP
    # reload applies a change (`gateway/flag_reload.py`). ⚠️ The job spends
    # the org's AI credits with no request of the member, so the production
    # flip is owner-only (D-PZ-35, `work_plan.md` §6 D4). Fence:
    # tests/unit/test_chat_summary.py.
    assistant_chat_summary_orgs: str = ""

    # ── The card writes of the assistant profile (WS-63 PZ-32) ──────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On for an org, the web chat may ask a card for a profile
    # value that the member did not type (D-PZ-21), and the assistant may
    # offer once in a chat to keep a fact that the member said in passing
    # (D-PZ-22). Off, the typed-words rule refuses such a value, an offer
    # asks nothing, and the persona has no offer line. The one reader is
    # `acb_common.assistant_profile.card_writes_for`. A SIGHUP reload applies
    # a change (`gateway/flag_reload.py`). Fence:
    # tests/unit/test_profile_pz32.py.
    assistant_profile_card_writes_orgs: str = ""

    # ── The chat deletes of the assistant profile (PAR-14, task 5117) ───────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On for an org, the chat tool `profile_delete` may forget
    # the whole profile, reset the interview or one area, and delete the chat
    # summaries or one summary, each after ONE card that names the count. The
    # gateway then takes `X-Profile-Via: chat` on those five DELETE routes
    # only with the yes of the card. Off, the tool refuses, and each route
    # answers a chat call with 422 as before. The one reader is
    # `acb_common.assistant_profile.chat_deletes_for`. A SIGHUP reload
    # applies a change (`gateway/flag_reload.py`). Fence:
    # tests/unit/test_profile_chat_delete.py.
    assistant_profile_chat_deletes_orgs: str = ""

    # ── The concerns of the member profile (WS-63 PZ-54, D235.1) ────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On for an org, the offer card of D-PZ-22 may keep a fact of
    # the kind `concern`: what the member worries about, or asks Metorite to
    # watch (`personalization.md` §20.1). The offer needs
    # `assistant_profile_card_writes_orgs` too. Off, no path writes a concern,
    # and every answer, prompt and tool list is as before PZ-54. Only the
    # member reads a concern. The one reader is
    # `acb_common.assistant_profile.concerns_for`. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). Fences:
    # tests/unit/test_profile_concern.py,
    # tests/unit/test_assistant_profile_concern_r8.py.
    assistant_profile_concerns_orgs: str = ""

    assistant_profile_orgs: str = ""

    # ── The authority page of a project (WS-ALN ALN-4) ───────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, the three authority routes answer 404 and the three
    # chat tools make no card. The one reader is
    # `gateway.routes.projects.authorities.authority_pins_allowed`. A SIGHUP
    # reload applies a change. A flip needs a D145 preview of the chat cards
    # (ALN-4b). Fence: tests/unit/test_project_authorities_r8.py.
    authority_pins_orgs: str = ""

    # ── Park and ask (WS-AUTO AUTO-7b, proactive_agent.md §4.2) ─────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, the approval gate of a workflow run with no person
    # present asks the workflow's owner through ONE decision, instead of a
    # broker proposal. `decisions_orgs` must list the org too. Off, the gate
    # files the broker proposal of AUTO-7a, byte for byte. The one reader is
    # `gateway.routes.workflows.park.park_allowed`. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). Fence: tests/unit/test_auto_park.py.
    # ⚠️ The wait scan settles a parked gate only for an org on
    # `workflow_unattended_orgs`. If the org leaves that list, a yes resumes
    # nothing and no expiry ends the run, until the org is on it again.
    auto_park_orgs: str = ""

    # ── Local connectors: the Business Central kind (BC-OP-4a, task 5607) ──
    #
    # BC_CONNECTOR_ORGS (integrations_console.md §3.8.15.7): a comma list of
    # organization ids, or `*` for each one. Empty means off, the default.
    # Off for an org, a `business-central` row does not run. No chat and no
    # agent gets it as a tool: `outbound_guard.client_for` refuses it, and the
    # run read and the meta read drop it. The run read does not check its
    # health. The lookup and the approve of such a pairing answer 404. The
    # console still lists the row.
    # The Tally kind does not change. `LINK_CONNECTOR_ORGS` stays the gate of
    # every kind. The one reader is
    # `acb_auth.connector_pairing.bc_connector_allowed`, and each request
    # asks it, so a SIGHUP reload applies a change. The edge does not read it.
    # A flip sends the books of a customer's ERP to the model vendors, so
    # only the owner flips it (§3.8.15.7). Fences:
    # tests/unit/test_connector_pairing.py,
    # tests/unit/test_connector_link_transport.py.
    bc_connector_orgs: str = ""

    brief_orgs: str = ""

    # `CALENDAR_HEALTH_ORGS` (DIG-6b, task 5257, email_app_master_plan.md
    # §24.2b) lists the organization ids whose Calendar store the hourly
    # health check reads, with a comma between ids, or `*`. Empty: off, the
    # default. Off, the job reads no calendar row. The job is the one DIG-2
    # job of `gateway.mail_health`, and the one reader is
    # `gateway.mail_health.calendar_health_orgs`. A SIGHUP reload applies a
    # change. Each Calendar class is `log` until a canary reads it zero, so it
    # files no task. A flip on a box is gate `enforcement-flip`. Fences:
    # tests/unit/test_calendar_health_r8.py,
    # tests/unit/test_data_health_coverage.py.
    calendar_health_orgs: str = ""

    # ── Calendar: invites from a connected inbox (WS-CAL CE-16, CE-17) ──────
    #
    # CALENDAR_INVITES_ORGS: a comma list of organization ids, or `*`. Empty:
    # off, the default. Off, no mailed invite is read or shown, and no UID match
    # runs between a mailed invite and a synced event. On, one event with one
    # UID shows once, and the synced copy wins. The one reader is
    # `gateway.calendar_sync.flags.invites_allowed`. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). A flip on a box is gate
    # `enforcement-flip`. Fence: tests/unit/test_calendar_uid_match_r8.py.
    calendar_invites_orgs: str = ""

    # CALENDAR_MULTI_ACCOUNT_ORGS: a comma list of organization ids, or `*`.
    # Empty: off, the default. On, a member can connect up to 5 Google and 5
    # Outlook calendar accounts (D267, CE-10i, calendar_events_reminders.md
    # §8.1a point 5). Off, a second account replaces the first. It also needs
    # CALENDAR_SYNC_READ. The one reader is
    # `gateway.calendar_sync.flags.multi_account_allowed`. A SIGHUP reload
    # applies a change (`gateway/flag_reload.py`). The flip is OWNER-GATE
    # (`enforcement-flip`). Fence:
    # tests/unit/test_calendar_multi_account_r8.py.
    calendar_multi_account_orgs: str = ""

    # CALENDAR_RSVP_ORGS: a comma list of organization ids, or `*`. Empty: off,
    # the default. On, the member can Accept, Maybe or Decline a synced Outlook
    # meeting from Metorite, and Microsoft sends the reply to the organizer, a
    # real person. That path also needs CALENDAR_SYNC_READ (`rsvp_allowed`).
    # CE-19b: with CALENDAR_INVITES_ORGS too, a mailed invite takes my answer,
    # and one reply mail goes from my mailbox (`mail_rsvp_allowed`). Both
    # readers are in `gateway.calendar_sync.flags`. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). The flip is OWNER-GATE
    # (`enforcement-flip`). Fence: tests/unit/test_calendar_rsvp_reply.py and
    # tests/unit/test_calendar_rsvp_itip.py.
    calendar_rsvp_orgs: str = ""

    # CALENDAR_SEND_INVITES_ORGS: a comma list of organization ids, or `*`.
    # Empty: off, the default. On, a member can make a meeting with guests in
    # Metorite, and Google or Microsoft sends the invite to each guest, a real
    # person, from the member's own account (MEET-1, calendar_events_reminders.md
    # §8.5). The Google connect also asks `calendar.events.owned` for a listed
    # org. A send also needs CALENDAR_EVENTS and CALENDAR_SYNC_READ. The one
    # reader is `gateway.calendar_sync.flags.send_invites_allowed`. A SIGHUP
    # reload applies a change (`gateway/flag_reload.py`). The flip is OWNER-GATE
    # (`enforcement-flip`): an invite reaches a real person. Fence:
    # tests/unit/test_calendar_sync_write.py.
    calendar_send_invites_orgs: str = ""

    # ── Celebrations (WS-63 PZ-43, personalization.md §16.6) ────────────────
    #
    # CELEBRATIONS_ORGS: a comma list of organization ids, or `*`. Empty: off,
    # the default. On, the member can set a birthday (no year), festival picks
    # and the work-anniversary switch, and the first chat reply of a day on
    # which one falls opens with one wish. The profile switch must be on too.
    # The one reader is `acb_common.celebrations.celebrations_for`. A SIGHUP
    # reload applies a change (`gateway/flag_reload.py`). It calls no model.
    # Fences: tests/unit/test_celebrations.py.
    celebrations_orgs: str = ""

    # ── Keep the act, and no promise with no act (task 2874) ────────────────
    #
    # CHAT_ACT_RULES_ORGS: a comma list of organization ids, or `*`. Empty:
    # off, the default, and the rules of the email pack are byte-identical.
    # On, the pack adds six rules about the acts of the chat. It is prompt
    # text only, and it changes no tool and no card. The one reader is
    # `acb_skills.tool_packs._act_rules_on`. A SIGHUP reload applies a change
    # (`gateway/flag_reload.py`). Fence: tests/unit/test_email_act_rules.py.
    chat_act_rules_orgs: str = ""

    # ── A card checks that its object did not change (HRD-10a) ──────────────
    #
    # CHAT_CARD_PRECONDITION_ORGS: a comma list of organization ids, or `*`.
    # Empty: off, the default, and `update_task` sends the PATCH of before,
    # with no `If-Match`. On, `update_task` sends the `updated_at` that it
    # read before the card as `If-Match`. A task that changed while the card
    # waited gets a 412, the tool writes nothing, and the tool answers with
    # the HRD-7 text "Changed since the card" and the old and new values
    # (owner decision A, 2026-11-16). HRD-10c: the CRM `crm_update_record`
    # does the same for a deal. The one reader is
    # `acb_skills.ask_tools.card_precondition_on`. It reads the org from the
    # run binding and fails closed. A SIGHUP reload applies a change
    # (`gateway/flag_reload.py`). It calls no model.
    # Fences: tests/unit/test_card_precondition.py,
    # tests/unit/test_crm_card_precondition.py.
    chat_card_precondition_orgs: str = ""

    # ── The card record (chat_organization.md §16.3, WS-CO CO-17) ───────────
    #
    # `chat_card_record_orgs` lists the organization ids where a write card
    # that a member approved leaves one row in `chat_card_record`: the chat,
    # the member, the card id, the outcome key, the act kind and the link of
    # the record made. No text of the card. Empty means off: nothing is
    # written. The one reader is `orchestrator.card_record.record_allowed`,
    # and it fails closed. The name ends in `_orgs`, so a SIGHUP applies a
    # change with no restart (`docs/flag_reload.md`). A value other than
    # empty on a box is the gate `enforcement-flip`.
    # Fences: tests/unit/test_card_record.py, tests/unit/test_card_record_r8.py.
    chat_card_record_orgs: str = ""

    # ── A chat message closes a mailbox card, one draft per email (task 3814) ──
    #
    # CHAT_CARD_REVISE_ORGS: a comma list of organization ids, or `*`. Empty
    # is off, the default, and then each card and each draft save is as
    # before. On, a chat message closes each card of the email agent's
    # `_confirm_destructive` gate (`close_on_steer`), and the tool answers
    # with the closed text of its act. A new draft of a chat then updates the
    # draft of the same email that the chat saved before. The one reader is
    # `acb_skills.card_revise.card_revise_on`. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). A production flip is gate
    # `enforcement-flip`. Fence: tests/unit/test_card_revise.py.
    chat_card_revise_orgs: str = ""

    # ── The claim check of an answer (HRD-13, chat_failure_modes.md §4.4) ───
    #
    # CHAT_CLAIM_CHECK_ORGS: a comma list of organization ids, or `*`. Empty:
    # off, the default, and the orchestrator's run is as before. On, the run
    # of the orchestrator gets ONE provider that reads the whole run at its
    # end and logs ONE line, `answer_claims.checked`, with counts only. It is
    # shadow only and never changes the answer (D-HRD-6). The one reader is
    # `acb_skills.answer_claims.claim_check_on`. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). It calls no model.
    # Fence: tests/unit/test_answer_claims.py.
    chat_claim_check_orgs: str = ""

    # ── Continue a held chat in a fresh chat (one_assistant_context.md §9, WT-1) ─
    #
    # `chat_continue_orgs` lists the organization ids where
    # `POST /chat/sessions/{id}/continue` answers, or `*` for each one. Empty
    # means off, and the route answers 404 for each caller. The one reader is
    # `acb_common.chat_continue_flag.continue_allowed`, and it fails closed. The name
    # ends in `_orgs`, so a SIGHUP applies a change with no restart
    # (`docs/flag_reload.md`).
    #
    # 🔴 OWNER-ONLY on a box: any value other than empty (`work_plan.md` §6
    # D4, slice WT-5). The flip also waits for WT-1b and WT-2 (§9.3 item 9).
    # Fence: tests/unit/test_continue_carry.py.
    chat_continue_orgs: str = ""

    # ── The chat asks which draft (tasks 3977 and 3978) ──
    #
    # CHAT_DRAFT_CHOICE_ORGS: a comma list of organization ids, or `*`. Empty
    # is off, the default, and then each card and each trash is as before. On,
    # `manage_inbox(action="trash")` on a draft reads Drafts, shows each
    # matching draft as an unticked row, and the answer counts what left Drafts
    # and names what stays. The one reader is
    # `acb_skills.draft_choice.draft_choice_on`. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). A production flip is gate
    # `enforcement-flip`. Fence: tests/unit/test_email_draft_choice.py.
    chat_draft_choice_orgs: str = ""

    # ── The closing call of an empty native turn (task 6369) ────────────────
    #
    # CHAT_EMPTY_CLOSE_ORGS: a comma list of organization ids, or `*`. Empty:
    # off, the default, and each run is as before. On, a native run that did
    # tool work and wrote no text calls the model ONE more time, with tools
    # off, to write the answer from the tool results. The "Say continue" line
    # goes out only when that call fails, times out or is empty. It calls the
    # model once in each such turn. The one reader is
    # `orchestrator.chat_empty_close.chat_empty_close_on`. A SIGHUP reload
    # applies a change (`gateway/flag_reload.py`). Aroh turns it on (Ishaan,
    # 2026-12-17). Fence: tests/unit/test_native_no_text_close.py.
    chat_empty_close_orgs: str = ""

    # ── The item in focus of a chat (HRD-11a, chat_failure_modes.md §6) ─────
    #
    # CHAT_FOCUS_ORGS: a comma list of organization ids, or `*`. Empty: off,
    # the default, and each turn keeps the bytes of its prompt. On, the chat
    # keeps the email or the Projects task that a tool call read or acted on
    # last, for each chat and member, in tenant Redis. The per-turn context of
    # the orchestrator then shows its kind, its id and its link, after the
    # OA-4 block, with the rule for "it", "this" and "mark it done". A shared
    # room, a WhatsApp run and a delegated run read and write nothing. The one
    # reader is `acb_skills.chat_focus.focus_on`. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). It calls no model.
    # Fence: tests/unit/test_focus_item.py.
    chat_focus_orgs: str = ""

    # ── The chat reads the glossary (MEM-10, memory_architecture.md §11.2) ──
    #
    # CHAT_GLOSSARY_ORGS: a comma list of organization ids, or `*`. Empty: off,
    # the default, and each turn keeps the bytes of its prompt. On, the
    # per-turn context of the orchestrator shows the member's own glossary
    # terms of the run's org, as data, after the guidance block. Only the
    # verified member of a solo room gets it. The read is the reader of the
    # Notes route (`glossary.read_glossary_terms`), as the member, with
    # `feature:notes`. The cap is 50 terms and 2000 characters. The one reader
    # is `gateway.routes.notes.glossary.chat_glossary_allowed`. A SIGHUP reload
    # applies a change (`gateway/flag_reload.py`). It calls no model.
    # Fence: tests/unit/test_chat_glossary_block.py.
    chat_glossary_orgs: str = ""

    # ── The chat reads guidance (MEM-11, memory_architecture.md §11.2) ──────
    #
    # CHAT_GUIDANCE_ORGS: a comma list of organization ids, or `*`. Empty: off,
    # the default, and each turn keeps the bytes of its prompt. On, the
    # per-turn context of the orchestrator shows the guidance blocks of the
    # task in focus (CHAT_FOCUS_ORGS), nearest first, as data, after the focus
    # block. The read is the reader of the MCP edge
    # (`agent_guidance.read_task_guidance`), as the member, so it also needs
    # AGENT_GUIDANCE_ORGS. The one reader is
    # `gateway.routes.agent_guidance.chat_guidance_allowed`. A SIGHUP reload
    # applies a change (`gateway/flag_reload.py`). It calls no model.
    # Fence: tests/unit/test_chat_reads_guidance.py.
    chat_guidance_orgs: str = ""

    # ── The hand-off guard of one chat turn (task 6367, Aroh) ───────────────
    #
    # CHAT_HANDOFF_GUARD_ORGS: a comma list of organization ids, or `*`.
    # Empty: off, the default, and each hand-off is as before. On, the
    # specialist tools and `delegate_to_agent` ask the cycle and depth rule of
    # `call_agent` too, and the chain of each turn starts at the root agent.
    # So no sub-run calls `orchestrator` or an ancestor, and the depth counts
    # the first hop. The one reader is
    # `acb_skills.agent_tools.handoff_guard_on`. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). It calls no model.
    # Fence: tests/unit/test_chat_runaway.py.
    chat_handoff_guard_orgs: str = ""

    # ── The shadow join log (chat_organization.md §7, WS-CO CO-4) ──────────
    #
    # `chat_join_shadow_orgs` lists the organization ids where the first
    # message of a new chat writes one row of the shadow join log: the outcome
    # (join, carry, ask or clean) that §7.1 would take. Or `*` for each one.
    # Empty means off, and the run route schedules nothing. The member sees
    # nothing in either case. The one reader is
    # `gateway.chat_join_shadow.shadow_allowed`, and it fails closed. The name
    # ends in `_orgs`, so a SIGHUP applies a change with no restart
    # (`docs/flag_reload.md`). A value other than empty on a box is the gate
    # `enforcement-flip`.
    # Fences: tests/unit/test_chat_join_shadow.py,
    # tests/unit/test_chat_join_shadow_r8.py.
    chat_join_shadow_orgs: str = ""

    # ── A late approve acts once (HRD-22, chat_run_continuity.md S2 item 8) ──
    #
    # CHAT_LATE_APPROVE_ORGS: a comma list of organization ids, or `*`. Empty
    # is off, the default, and then each card and each message is as before.
    # On, a late Approve of a parked plain confirmation card is the member's
    # own consent: the new run's gate approves the SAME card once, in the same
    # thread, for the same member, within 30 minutes, with no new card. It
    # needs CHAT_DURABLE_ASKS. The one reader is
    # `acb_skills.late_approve.late_approve_on`. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). A production flip is gate
    # `enforcement-flip`. Fences: tests/unit/test_late_approve_grant.py and
    # tests/unit/test_late_approve_grant_r8.py.
    chat_late_approve_orgs: str = ""

    # ── A late Approve of a forward or draft card (task 5668, email §18.9.2) ─
    #
    # CHAT_LATE_FORWARD_DRAFT_SEND_ORGS: a comma list of organization ids, or
    # `*`. Empty: off, the default, and the cards "Forward this email?" and
    # "Send this draft?" are as before. On, the tool records what the card
    # sends before the card (`POST /email/send-card/*`), and a late APPROVE of
    # the parked card sends that record once (`late_card.act_parked_card`).
    # On, each send of the email app writes the member's sent-mail mark, as
    # with CHAT_LATE_PLAIN_SEND_ORGS. It needs `CHAT_DURABLE_ASKS`, and it does
    # not need CHAT_LATE_PLAIN_SEND_ORGS. The one reader is
    # `acb_skills.reply_card.late_forward_draft_send_on`, and it fails closed.
    # A SIGHUP applies a change with no restart. A value on a box is the gate
    # `enforcement-flip`: it sends mail.
    # Fences: tests/unit/test_late_forward_draft_send.py,
    # tests/unit/test_late_forward_draft_send_r8.py.
    chat_late_forward_draft_send_orgs: str = ""

    # ── A late Approve of the plain send card (task 6226, email §18.9.2) ─────
    #
    # CHAT_LATE_PLAIN_SEND_ORGS: a comma list of organization ids, or `*`.
    # Empty: off, the default, and the plain "Send this email?" card of a new
    # mail is as before: the tool records nothing, and a late bare APPROVE
    # takes the old path. On, the tool records the card's exact mail before
    # the card (`POST /email/new-card/plain`), and a late APPROVE of the
    # parked card sends that record once (`late_card.act_parked_card`). On,
    # each send of the email app writes the member's sent-mail mark first
    # (`gateway/routes/email/transport/sent_mark.py`). It
    # also needs `CHAT_DURABLE_ASKS`. The one reader is
    # `acb_skills.reply_card.late_plain_send_on`, and it fails closed. The name
    # ends in `_orgs`, so a SIGHUP applies a change with no restart. A value
    # on a box is the gate `enforcement-flip`: it sends mail.
    # Fences: tests/unit/test_late_plain_card_send.py,
    # tests/unit/test_late_plain_card_send_r8.py.
    chat_late_plain_send_orgs: str = ""

    # ── Offer the move of a new request (chat_organization.md §7.4, CO-19b) ──
    #
    # `chat_move_offer_orgs` lists the organization ids where the chat shows
    # the line "Looks like a new request · Start it in a new chat" above the
    # message box, or `*` for each one. Empty means off. A strict rule in the
    # browser decides each offer, with no model call (owner, 2026-12-11). The
    # line uses the move, so `/auth/me/shell` says `chat_move_offer` only when
    # `chat_move_orgs` (below) holds the org too. The one reader is
    # `acb_common.chat_continue_flag.move_offer_allowed`, and it fails closed.
    # The name ends in `_orgs`, so a SIGHUP applies a change with no restart.
    # A flip on a box is gate `enforcement-flip`.
    # Fence: tests/unit/test_continue_move.py.
    chat_move_offer_orgs: str = ""

    # ── Move a typed message to a new chat (chat_organization.md §7.4, CO-19a) ─
    #
    # `chat_move_orgs` lists the organization ids where
    # `POST /chat/sessions/{id}/continue` takes the body `{"mode": "move"}`,
    # or `*` for each one. Empty means off, and a move answers 404. The move
    # carries nothing from the old chat: the browser sends the member's words
    # and files to the new chat. The one reader is
    # `acb_common.chat_continue_flag.move_allowed`, and it fails closed. The
    # name ends in `_orgs`, so a SIGHUP applies a change with no restart
    # (`docs/flag_reload.md`). A flip on a box is gate `enforcement-flip`.
    # Fence: tests/unit/test_continue_move.py.
    chat_move_orgs: str = ""

    # ── No shrink before the seal (HRD-17e-1, chat_failure_modes.md §6) ─────
    #
    # Two comma lists of organization ids, or `*`. Each is empty by default,
    # and then each chat save runs the upsert of before, byte for byte.
    # CHAT_NO_SHRINK_SHADOW_ORGS only logs: the save is the save of before,
    # and a client write that makes an agent row shorter before the fold
    # seals it logs one `chat_no_shrink_shadow` line, with lengths and no
    # text. CHAT_NO_SHRINK_ORGS enforces: such a write keeps the stored text,
    # and logs `chat_no_shrink_refused`. An org in both lists enforces. The
    # one reader is `gateway.chat_no_shrink.no_shrink_mode`. A SIGHUP reload
    # applies a change (`gateway/flag_reload.py`). A production flip is gate
    # `enforcement-flip`, and the enforce flip waits for the shadow counts.
    # Fences: tests/unit/test_chat_upsert_no_shrink.py and
    # tests/unit/test_chat_upsert_no_shrink_r8.py.
    chat_no_shrink_orgs: str = ""

    chat_no_shrink_shadow_orgs: str = ""

    # ── The read packs of a WhatsApp turn (chat_reach.md G2, task 3494) ─────
    #
    # `chat_packs_batch_orgs` lists the organization ids, or `*` for each one.
    # Empty means off, and a WhatsApp run is then byte-identical to a run with
    # no pack code. With the org named, the member's own WhatsApp turn of the
    # orchestrator holds the READ tools of the packs that its words or its
    # sticky packs choose. It holds no write tool, and the specialist stays.
    # It acts only where the tool pack flags give a pack. The one reader is
    # `acb_skills.tool_packs.packs_batch_on`, and it fails closed. A SIGHUP
    # reload applies a change (docs/flag_reload.md).
    #
    # 🔴 OWNER-ONLY on a box: any value other than empty (`work_plan.md` §6
    # D4), as for the pack flags. Fence: tests/unit/test_chat_packs_batch.py.
    chat_packs_batch_orgs: str = ""

    # ── A paste is framed as data (HRD-14b, chat_failure_modes.md §4.7b) ──
    #
    # CHAT_PASTE_FRAME_ORGS: a comma list of organization ids, or `*`. Empty
    # is off, the default. Off, no run gets the paste frame, and each model
    # request is byte for byte as before. On, a native chat run puts each
    # block of 8 or more lines of a member turn in ONE `PASTED TEXT` block,
    # in a copy of the request only. The `chat_message` row and the stored
    # session stay raw. Only `*` lets the `/v1` trim restore a cut block,
    # because that door binds no tenant. The one reader is
    # `acb_skills.paste_frame.paste_frame_on`. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). The flip is HRD-14e, owner-only
    # (`work_plan.md` §6.0 D4). Fence: tests/unit/test_paste_frame_seam.py.
    chat_paste_frame_orgs: str = ""

    # ── Pin a chat (chat_organization.md §18, WS-CO CO-11) ─────────────────
    #
    # `chat_pin_orgs` lists the organization ids where a member may pin a
    # chat, or `*` for each one. Empty means off: the chat list sends no pin
    # key, the shell read says `chat_pin: false`, and PUT and DELETE
    # `/chat/sessions/{id}/pin` answer 404. The one reader is
    # `gateway.chat_session_member.pin_allowed`, and it fails closed. The name
    # ends in `_orgs`, so a SIGHUP applies a change with no restart
    # (`docs/flag_reload.md`). A value other than empty on a box is the gate
    # `enforcement-flip`, after the owner preview.
    # Fences: tests/unit/test_chat_pin.py, tests/unit/test_chat_pin_r8.py.
    chat_pin_orgs: str = ""

    # ── Pin a chat from the chat (chat_organization.md §18, WS-CO CO-11b) ──
    #
    # `chat_pin_tool_orgs` lists the organization ids where the orchestrator
    # holds the tool `pin_chat`, or `*` for each one. The owner gave the tool
    # its own flag on 2026-11-21 (task 3563). So the pin of the chat list can
    # turn on with no change to the tool list. Empty means off: no chat holds
    # the tool, and the tool count does not move. The one reader is
    # `gateway.chat_session_member.pin_tool_allowed`. It is true only when
    # `chat_pin_orgs` holds the org too, because the routes answer 404 with
    # the pin off. It fails closed. The name ends in `_orgs`, so a SIGHUP
    # applies a change at the next run (`docs/flag_reload.md`).
    #
    # 🔴 OWNER-GATE: any value other than empty on a box. Only the owner flips
    # it, because the tool joins each request and moves the tool cap trade of
    # chat_organization.md §18.
    # Fences: tests/unit/test_chat_pin_tool.py, tests/unit/test_flag_reload.py.
    chat_pin_tool_orgs: str = ""

    # ── The line of a slow tool (HRD-6, chat_failure_modes.md §4 row B6) ────
    #
    # CHAT_PROGRESS_NOTICE_ORGS: a comma list of organization ids, or `*`.
    # Empty: off, the default, and each run sends the bytes that it sent
    # before. On, a tool call that runs for more than 6 s gets ONE line for the
    # member ("This is a large read. It can take a few minutes …" for a read,
    # "This is taking longer than usual. Please wait." for any other tool), on
    # the web chat and as WhatsApp's early message. A WhatsApp run of a listed
    # org also gets the long cap (`bot_run.run_timeout_for`). The one reader is
    # `acb_skills.progress_notice.progress_notice_on`. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). It calls no model.
    # Fence: tests/unit/test_progress_notice.py.
    chat_progress_notice_orgs: str = ""

    # ── Hide a reply from a later reader (groups_sessions_authority.md §4) ──
    #
    # `chat_reply_label_orgs` (task 6875) lists the organization ids where a
    # person who joined a chat later sees a notice in place of a reply that a
    # run made with access they do not hold, or `*` for each one. Empty means
    # off: the reply shows in full. Each new reply of a shared chat stores its
    # label in both states. The one reader is
    # `gateway.routes.chat.reply_label_on`. A `*_ORGS` key, so a SIGHUP reload
    # applies it (`docs/flag_reload.md`). The flip is the owner's act, after a
    # preview, because people then see less.
    # Fences: tests/unit/test_reply_label_r8.py, tests/unit/test_flag_reload.py.
    chat_reply_label_orgs: str = ""

    # `CHAT_RESULT_SHRINK_ORGS` (task 7228) lists the organization ids whose
    # stored chat session keeps a large tool answer as its first lines and a
    # handle, after the turn ends. `read_tool_result` reads the rest for 4 h.
    # Comma list, `*` for all, empty (default) for none. The reader is
    # `acb_skills.tool_result_spill.shrink_org_allowed`, on the run's org.
    # A reload of the gateway applies a change. A flip on a box is gate
    # `enforcement-flip`. Fence: tests/unit/test_session_result_shrink.py.
    chat_result_shrink_orgs: str = ""

    # ── A card stores its call (RESUME-1a, chat_run_continuity.md §4.12.4) ──
    #
    # CHAT_RESUME_ORGS: a comma list of organization ids, or `*`. Empty is
    # off, the default. Off, no card stores a call, `stored_call` stays NULL
    # and each row is as before. On, the row of a plain confirmation card of
    # a listed write keeps the call that the card guards (`stored_call`). No
    # route reads it yet: RESUME-2 runs it on a late Approve. It needs
    # CHAT_DURABLE_ASKS. The one reader is
    # `acb_skills.stored_call.chat_resume_on`. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). A production flip is gate
    # `enforcement-flip`. Fences: tests/unit/test_resume_stored_call.py and
    # tests/unit/test_resume_stored_call_r8.py.
    chat_resume_orgs: str = ""

    # ── The phase of a streamed run (CS-3a, chat_failure_modes.md §6) ───────
    #
    # CHAT_RUN_PHASE_ORGS: a comma list of organization ids, or `*`. Empty:
    # off, the default, and each run sends the bytes that it sent before. On,
    # a streamed run sends the CUSTOM event `run_phase` twice at most:
    # `gathering` when its setup starts, and `asking` when the model request
    # of a native run opens. No client draws it yet. The one reader is
    # `acb_skills.run_phase.run_phase_on`. A SIGHUP reload applies a change
    # (`gateway/flag_reload.py`). It calls no model.
    # Fence: tests/unit/test_run_phase_event.py.
    chat_run_phase_orgs: str = ""

    # WS-FIND HRD-21: CHAT_SEARCH_ORGS lists the org ids where company search
    # reads the member's own past chats (the `chat` source, rung 6). `*`
    # opens every org. Empty opens none, and the answer is the one of before
    # HRD-21, byte for byte: `apps=chat` and each other unknown app get the
    # 422 of before, whose list of keys has no `chat`. Reader: `gateway.retrieval.find.
    # chat_search_named`. A SIGHUP reload applies a change
    # (docs/flag_reload.md). The flip waits for the owner's preview. Spec:
    # find_engine.md sections 6 and 8.
    chat_search_orgs: str = ""

    # ── One send runs once (HRD-17a, chat_failure_modes.md §6) ─────────────
    #
    # CHAT_SEND_ONCE_ORGS: a comma list of organization ids, or `*`. Empty:
    # off, the default, and the run route makes no Redis call for it. On, a
    # send that the browser sends again with the same `user_message_id`
    # starts no second run. It replays the first run, or answers that the
    # run is final. The same id with other words gets 409 `send_id_reused`.
    # The key is per org, thread, member and id, in tenant Redis. The one
    # reader is `orchestrator.send_once.send_once_on`. A SIGHUP reload
    # applies a change (`gateway/flag_reload.py`). It calls no model.
    # Fence: tests/unit/test_send_once.py.
    chat_send_once_orgs: str = ""

    # ── The spend limit of one chat answer (task 6367, Aroh) ────────────────
    #
    # CHAT_SPEND_LIMIT_ORGS: a comma list of organization ids, or `*`. Empty:
    # off, the default, and each run is as before. On, the root run and each
    # sub-run of one chat answer add the USD of each model response to one
    # sum. A workflow, a batch run and a background run count nothing.
    # At `CHAT_SPEND_LIMIT_USD` (settings.py) or above, each next model
    # request of the answer goes out with `tool_choice` "none", so each run
    # writes its closing answer. The one reader is
    # `orchestrator.answer_limits.spend_limit_on`. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). Fence: tests/unit/test_chat_runaway.py.
    chat_spend_limit_orgs: str = ""

    # ── The step limit of one chat answer (task 6367, Aroh) ─────────────────
    #
    # CHAT_STEP_LIMIT_ORGS: a comma list of organization ids, or `*`. Empty:
    # off, the default, and each run is as before. On, the root run and each
    # sub-run of one chat answer count their model requests in one count. A
    # workflow, a batch run and a background run count nothing. After
    # `CHAT_STEP_LIMIT` (settings.py) requests, each next request goes out
    # with `tool_choice` "none", and a tool call that still comes does not
    # run. The one reader is `orchestrator.answer_limits.step_limit_on`. A
    # SIGHUP reload applies a change (`gateway/flag_reload.py`).
    # Fence: tests/unit/test_chat_runaway.py.
    chat_step_limit_orgs: str = ""

    # ── The step lines of a long chat turn (task 5843, projects_ai_chat.md §24.13)
    #
    # CHAT_STEP_NARRATION_ORGS: a comma list of organization ids, or `*`.
    # Empty: off, the default, and each run sends the bytes and the prompt
    # that it sent before. On, a web chat run of the orchestrator reads one
    # more rule (`acb_llm.voice.STEP_NARRATION_RULE`): in a request of three or
    # more steps, one short line between the steps. The run also sends the
    # CUSTOM event `step_narration`, and the chat shows each line while the
    # run works and folds the lines into the step trail after the answer.
    # The one reader is `acb_skills.step_narration.step_narration_on`. A
    # SIGHUP reload applies a change (`gateway/flag_reload.py`). A production
    # flip is gate `enforcement-flip`. Fence: tests/unit/test_step_narration.py.
    chat_step_narration_orgs: str = ""

    # ── The topics of the chat list (chat_organization.md §6, WS-CO CO-2a) ─
    #
    # `chat_topics_orgs` lists the organization ids where the routes of
    # `/chat/topics` answer, or `*` for each one. Empty means off, and each
    # route answers 404. The one reader is `gateway.chat_topic.topics_allowed`,
    # and it fails closed. The name ends in `_orgs`, so a SIGHUP applies a
    # change with no restart (`docs/flag_reload.md`). A value other than empty
    # on a box is the gate `enforcement-flip`, after the owner preview.
    # Fences: tests/unit/test_chat_topic.py, tests/unit/test_chat_topic_r8.py.
    chat_topics_orgs: str = ""

    # ── Voice input in the chat (projects_ai_chat.md §31, VOX-1) ────────────
    #
    # `chat_voice_orgs` lists the organization ids whose chat composer shows the
    # mic, or `*` for each one. Empty means off, and `/chat/transcribe` answers
    # 404 for each caller. The one reader is
    # `acb_common.chat_voice_flag.voice_allowed`, and it fails closed. The name
    # ends in `_orgs`, so a SIGHUP applies a change with no restart
    # (`docs/flag_reload.md`).
    #
    # Each clip draws AI credits through the Console's `tier-stt` door, so a
    # value other than empty on a box is an `enforcement-flip`. A real clip and
    # its usage row must be proven first (§31.5 VOX-1, Done when 4).
    # Fence: tests/unit/test_chat_transcribe.py.
    chat_voice_orgs: str = ""

    claim_gate_orgs: str = ""

    # LBB-2 (engineering_practice.md §7b.2): the claim gate of "land before
    # build". Two comma lists of organization ids, or `*` for each one. Empty
    # means off, the default. `claim_gate_shadow_orgs` logs
    # `claim.gate would_refuse` and refuses nothing. `claim_gate_orgs` refuses
    # an agent's claim of a new task with 422 `land_your_pr` while the agent's
    # member and label hold an open PR older than 48 hours that no merger has
    # queued. Either list shows the `land_your_pr` rows of `my_work`. With both
    # empty, no claim, assignee or run start reads the gate's query. The one
    # reader of each is in `gateway.routes.projects.claim_gate`
    # (`claim_gate_on` and `claim_gate_shadow_on`). The names end in `_orgs`,
    # so a SIGHUP reload applies a change (`docs/flag_reload.md`).
    # 🔴 A change on a box is gate `enforcement-flip`. Fences:
    # tests/unit/test_claim_gate_r8.py and tests/unit/test_flag_reload.py.
    claim_gate_shadow_orgs: str = ""

    # `company_map_orgs` (MAP-2 and MAP-3, tasks 5811 and 5812, 2026-12-12)
    # lists the organization ids that get the sales stretch of the Company map
    # (`proactive_agent.md` §13.10), in the grammar of `crm_orgs`. Default
    # empty means NO organization: `GET /crm/reports/company-map` and its
    # `/records` answer 404, and the page `/company-map` says that the map is
    # not on. The one reader is `gateway.routes.crm.flags.company_map_allowed`.
    # A `*_ORGS` key, so a SIGHUP reload applies it (`docs/flag_reload.md`).
    # The routes read only, so a flip on a box is gate `enforcement-flip`.
    # Fence: tests/unit/test_crm_company_map_r8.py.
    company_map_orgs: str = ""

    # SBX-18 (agent_sandbox.md 0c, rung 6a'): the `compute` target runs Python
    # over data the chat holds, with no network, secret, mount or write. It
    # needs `compute:<org>` in MAF_CODING_SCOPE (sealed, restart) AND the org
    # here. This is the hot kill switch: a `*_orgs` list ("" off, "*" all, else
    # org ids), so SIGHUP reloads it (docs/flag_reload.md). Its caps count apart from the
    # `sandbox_max_*` caps. A flip on production is the gate `enforcement-flip`.
    # Production also needs a remote gVisor backend. Fence SBX-F26:
    # tests/unit/test_sandbox_broker_compute.py.
    compute_run_orgs: str = ""

    # ── Local connectors: the guided connect dialogs (WS-LNK LCJ-1, task 5677,
    #    integrations_console.md §3.8.4) ──────────────────────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, the connections read sends `connect_guide: true`, and
    # the Add menu of Connections shows "Connect Tally" and "Connect Business
    # Central (on-premises)". Off, the key is false and the Add menu does not
    # change. It opens no route and no data: the pairing still needs
    # LINK_CONNECTOR_ORGS. The one reader is
    # `gateway.routes.integrations_connections.connect_guide_allowed`. A SIGHUP
    # reload applies a change. A flip is OWNER-GATE (`enforcement-flip`), after
    # the owner preview. Fence: tests/unit/test_connect_guide_flag.py.
    connect_guide_orgs: str = ""

    # ── "Connect your work" (onboarding.md §12.4 OB-15a, task 1356) ─────────
    #
    # `connect_surfaces_orgs` lists the organization ids whose Get started card
    # has the step "Connect your work" and its panel, or `*` for each one. The
    # panel reads states and opens the connect page of each app. It connects
    # nothing itself. Empty means off: the route answers 404 and the step is
    # not in the list. The one reader is `gateway.connect_surfaces.surfaces_on`.
    # A SIGHUP applies a change at the next call.
    #
    # The owner approves the flip (D218). Fence: tests/unit/test_connect_surfaces.py.
    connect_surfaces_orgs: str = ""

    # ── Connected systems in chat (WS-CSY, chat_connected_systems.md §3.2) ──
    #
    # `CONNECTED_SYSTEMS_ORGS` lists the organization ids whose chat gets the
    # "Connected systems" block: the brief of each attached MCP server and the
    # standing rule. Comma list, `*` for all, empty (default) for none. With no
    # server attached, or the flag off, the context keeps its bytes. The reader
    # is `orchestrator._maf_mcp.connected_systems_org_allowed`, per call, on the
    # run's org. A reload of the gateway applies a change. Flip: `enforcement-flip`.
    # Fence: tests/unit/test_connected_systems_block.py.
    connected_systems_orgs: str = ""

    # `connection_model_orgs` (WS-SEM SEM-12, task 3742, 2026-11-19) lists
    # the organization ids that may write and read the semantic model of a
    # connection (`semantic_model.md` §10.4), in the grammar of `crm_orgs`,
    # or `*`. Default empty means NO organization: each write
    # function of `gateway.connections.semantic_model` refuses with "off",
    # and `read_approved` returns None. It has two readers:
    # `gateway.connections.semantic_model.connection_model_allowed` (the
    # model) and `decide_features.mode_for` through the prefix `connection.`
    # (the decide step of the profiler, SEM-13b). Both use the one rule
    # `decide_features.org_listed`, and the fence is
    # `test_connection_profiler.py::test_the_two_readers_of_connection_model_orgs_agree`.
    # Both fail closed, and both take the org of the bound tenant, never of
    # the request. A `*_ORGS` key, so a SIGHUP reload applies it
    # (`docs/flag_reload.md`). A name in the list spends nothing, so a flip
    # on a box is gate `enforcement-flip`. Fences:
    # tests/unit/test_connection_semantic_model_r8.py,
    # tests/unit/test_flag_reload.py.
    connection_model_orgs: str = ""

    # `CONNECTOR_ANSWER_RULES_ORGS` (task 7226, chat_connected_systems.md §3.9)
    # lists the organization ids whose "Connected systems" block also says how
    # to use an answer (a cut answer is a part), and which tool of an accounting
    # connector fits which question. Comma list, `*` for all, empty (default)
    # for none. It needs `CONNECTED_SYSTEMS_ORGS`. Off, the block keeps its
    # bytes. The one reader is `orchestrator._maf_mcp.answer_rules_org_allowed`.
    # A SIGHUP reload applies a change. Flip: `enforcement-flip`.
    # Fence: tests/unit/test_connector_answer_rules.py.
    connector_answer_rules_orgs: str = ""

    # CONNECTOR_HEALTH_ORGS (task 7239, integrations_console.md §3.8.15.9): a
    # comma list of organization ids, or `*`. Empty means off, the default. On,
    # the box counts each answer of a local connector by one closed word, for
    # each India day, in Redis. It keeps no text, name or argument. The one
    # reader is `acb_common.connector_health.enabled`, on each call, so a
    # SIGHUP reload applies a change. Fence:
    # tests/unit/test_connector_health.py.
    connector_health_orgs: str = ""

    # STU-E12a: CORE_EVENTS_ORGS lists the org ids where a core app emits its
    # events on the one event bus (`people.person.updated` first). `*` opens
    # every org. Empty opens none. Reader:
    # `gateway.core_events.core_events_allowed`. A SIGHUP reload applies a
    # change (docs/flag_reload.md). A flip in production is the gate
    # `enforcement-flip`. Spec: ai_studio.md section 14 E12a.
    core_events_orgs: str = ""

    # `crm_answer_first_orgs` (WS-53 CRM-Q33, 2026-10-18) lists the
    # organization ids whose chat answers first and clarifies over time
    # (`crm_platform.md` §18.15), in the grammar of `crm_orgs`. Default empty
    # means NO organization (fail closed). An org needs a place on
    # `crm_questions_orgs` too. Off the list, the chat asks before it answers
    # (CRM-Q32-8), and the business rules, the WhatsApp question and the
    # evidence of GST stay off. The one reader is
    # `gateway.routes.crm.flags`. A name in the list spends nothing, so a
    # flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_answer_first.py.
    crm_answer_first_orgs: str = ""

    # `crm_bulk_edit_orgs` (CRX rung 6c, task 6130, 2026-12-11) lists the
    # organization ids whose CRM admins may change the owner or one field of
    # many records at once (`crm_complete.md` §12 6c), in the grammar of
    # `crm_orgs`. Default empty means NO organization (fail closed): each
    # `/crm/bulk` path answers 404, and no list shows a checkbox. The one reader
    # is `gateway.routes.crm.flags.bulk_edit_allowed`. A `*_ORGS` key, so a
    # SIGHUP reload applies it (`docs/flag_reload.md`). A name in the list spends
    # nothing, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_bulk_edit_r8.py.
    crm_bulk_edit_orgs: str = ""

    # `crm_catalogue_orgs` (WS-53 CRM-Q31-1, 2026-10-17) lists the
    # organization ids that get the CRM catalogue for the AI
    # (`crm_platform.md` §18.13.4), in the grammar of `crm_orgs`. Default
    # empty means NO organization (fail closed). An org outside the list gets
    # 404 `catalogue_off` from `GET /crm/catalogue` in each mode, no key word
    # in the aggregate, and the old answer of `crm_list_modules`. The one
    # reader is `gateway.routes.crm.flags`. A name in the list spends
    # nothing, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_catalogue.py.
    crm_catalogue_orgs: str = ""

    # `crm_cohorts_orgs` (CRX rung 5d, task 6126, 2026-12-11) lists the
    # organization ids whose CRM gets "Leads by month" and the report of the
    # sources (`crm_complete.md` §7a, 5d), in the grammar of `crm_orgs`. An org needs
    # `crm_funnel_orgs` too. Default empty means NO organization:
    # `GET /crm/reports/cohorts`, `/sources` and their `/records` answer 404,
    # and `GET /crm/mode` leaves out `cohorts`. The one reader is
    # `gateway.routes.crm.flags.cohorts_allowed`. A `*_ORGS` key, so a SIGHUP
    # reload applies it (`docs/flag_reload.md`). The routes read only, so a
    # flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_cohorts_r8.py.
    crm_cohorts_orgs: str = ""

    # `crm_core_filter_words_orgs` (WS-53 CRM-UI-1g, task 4622, 2026-11-30)
    # lists the organization ids whose core CRM lists take the filter words
    # `custom.<key>.has`, `.starts`, `.not`, `.empty`, `.from` and `.to`
    # (`crm_platform.md` §21). The grammar is the one of `crm_orgs`. Default
    # empty means NO organization (fail closed): a word is the 422 of before,
    # every other filter builds the SQL of before, and a saved view leaves
    # out each word. The one reader is
    # `gateway.routes.crm.flags.core_filter_words_allowed`. A name in the list
    # spends nothing, so a flip on a box is gate `enforcement-flip`. Fences:
    # tests/unit/test_crm_filter_words.py, tests/unit/test_crm_filter_ops_r8.py.
    crm_core_filter_words_orgs: str = ""

    # `crm_cutover_orgs` (WS-53 CRM-Z10b, 2026-10-28) lists the organization
    # ids that may switch from the Zoho mirror to Native mode
    # (`crm_platform.md` §3.4), in the grammar of `crm_orgs`. Default empty
    # means NO organization (fail closed): the three switch routes answer
    # 404. An org also needs a place on `crm_mirror_orgs`. The one reader is
    # `gateway.routes.crm.flags`. 🔴 A name on a production box is the
    # owner's production run (CRM-Z10-run). Fence:
    # tests/unit/test_crm_cutover_switch_r8.py.
    crm_cutover_orgs: str = ""

    # ── The CRM's `decide` org list (WS-53 CRM-Q26) ─────────────────────────
    #
    # `crm_decide_orgs` lists the organization ids that may run a `crm.*`
    # feature (today `crm.note_labels`) in a mode other than `off`, in the
    # grammar of `decide_feature_orgs`. For a `crm.` feature, `mode_for` reads
    # it and NOT `decide_feature_orgs`, so a mode change never starts every
    # CRM org at once (`crm_platform.md` §18.11.2 item 2). Default empty: no
    # organization. The one reader is `gateway/decide_features.py`.
    #
    # 🔴 OWNER-GATE on a box: a value in the list starts real Router calls,
    # billed to the org (`work_plan.md` §6). Fence:
    # tests/unit/test_crm_note_labels.py.
    crm_decide_orgs: str = ""

    # `crm_digest_orgs` (WS-53 CRM-Q28, 2026-10-17) lists the organization
    # ids that get the weekly CRM digest on the powerful tier
    # (`crm_platform.md` §18.11.2), in the grammar of `crm_orgs`. Default
    # empty means NO organization (fail closed). An org outside the list gets
    # no digest step after a sync run, and no model call. The one reader is
    # `gateway.routes.crm.flags`. 🔴 OWNER-GATE on a box: each digest spends
    # the org's credits (`work_plan.md` §6). The grant `enforcement-flip`
    # does not cover it. Fence: tests/unit/test_crm_digest.py.
    crm_digest_orgs: str = ""

    # `crm_explore_orgs` (CRX rung 9a, task 6149, 2026-12-12) lists the
    # organization ids whose CRM gets the "Explore" screen under Reports: a
    # member picks a record kind, a measure, a group and the filters, and sees
    # a chart with its table (`crm_complete.md` §15, 9a), in the grammar of
    # `crm_orgs`. Default empty means NO organization: `GET /crm/mode` leaves
    # out `explore`, and the screen does not show. It adds no route. The
    # screen reads `GET /crm/aggregate`, which every member of the CRM can
    # read. The one reader is `gateway.routes.crm.flags.explore_allowed`. A
    # `*_ORGS` key, so a SIGHUP reload applies it (`docs/flag_reload.md`). The
    # screen reads only, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_explore.py and the vitest file crmExplore.test.ts.
    crm_explore_orgs: str = ""

    # `crm_field_studio_orgs` (WS-53 CRM-C4a, 2026-10-13) lists the
    # organization ids that may use the field studio of a Native CRM, in the
    # grammar of `crm_orgs`. Default empty means NO organization (fail
    # closed): each studio route answers 404. The one reader is
    # `gateway.routes.crm.flags`. 🔴 A flip on a box is gate
    # `enforcement-flip`. Fence: tests/unit/test_crm_field_studio_r8.py.
    crm_field_studio_orgs: str = ""

    # `crm_fill_rank_orgs` (WS-53 CRM-Q17a-1, 2026-10-16) lists the
    # organization ids that get the fill rank and the source labels of the
    # mirror (`crm_platform.md` §18.9.3), in the grammar of `crm_orgs`.
    # Default empty means NO organization (fail closed). An org outside the
    # list gets no fill work in the sync, and the CRM routes serve it no
    # `fill`, `distinct`, `empty_columns` or `labels`. The one reader is
    # `gateway.routes.crm.flags`. 🔴 A flip on a box is gate
    # `enforcement-flip`. Fence: tests/unit/test_crm_fill_rank_r8.py.
    crm_fill_rank_orgs: str = ""

    # `crm_flow_orgs` (CRX rung 5c, task 6113, 2026-12-11) lists the organization
    # ids whose CRM shows the flow chart and the cumulative flow under the funnel
    # (`crm_complete.md` §7a, 5c), in the grammar of `crm_orgs`. Default empty
    # means NO organization: `GET /crm/reports/flow`, `/crm/reports/cumulative`
    # and their `/records` answer 404, and `GET /crm/mode` leaves out `flow`. It
    # acts only where `crm_funnel_orgs` names the org too. The one reader is
    # `gateway.routes.crm.flags.flow_allowed`. A `*_ORGS` key, so a SIGHUP reload
    # applies it (`docs/flag_reload.md`). The routes read only, so a flip on a box
    # is gate `enforcement-flip`. Fence: tests/unit/test_crm_flow_r8.py.
    crm_flow_orgs: str = ""

    # `crm_followup_owner_orgs` (#1443 item 4, task 6198, 2026-12-12) lists the
    # organization ids whose "my follow-up" means the owner of the record and
    # not the creator of the activity, in the grammar of `crm_orgs`, or `*`.
    # It changes My Day, its feed kind `crm_followup_due` and the overdue count
    # of the CRM Home. The activity has no assignee, so the record owner is the
    # only owner, and a record with no owner keeps the creator. Default empty
    # means NO organization: every read keeps the creator and the bytes of
    # before. The one reader is `gateway.routes.crm.flags.followup_owner_allowed`.
    # A `*_ORGS` key, so a SIGHUP reload applies it (`docs/flag_reload.md`). A
    # name in the list spends nothing, so a flip on a box is gate
    # `enforcement-flip`. Fence: tests/unit/test_crm_followup_owner_r8.py.
    crm_followup_owner_orgs: str = ""

    # `crm_form_draft_orgs` (CRM-FORMS WF-3c, task 6092, 2026-12-11) lists the
    # organization ids whose live web forms keep a draft and old versions
    # (`crm_conversational.md` CRM-M10), in the grammar of `crm_orgs`, or `*`.
    # Default empty means NO organization: each route of it answers 404, no new
    # statement runs, the chat gets no new tool, and `GET /crm/mode` leaves out
    # `form_draft`. It acts only while `crm_forms_orgs` holds the org too. The
    # one reader of the gateway is `gateway.routes.crm.flags.form_draft_allowed`.
    # A `*_ORGS` key, so a SIGHUP reload applies it (`docs/flag_reload.md`). The
    # flip is the owner's act, after a preview. Fences:
    # tests/unit/test_crm_forms.py, tests/unit/test_crm_form_versions_r8.py,
    # tests/unit/test_crm_form_draft_tools.py, tests/unit/test_flag_reload.py.
    crm_form_draft_orgs: str = ""

    # `crm_form_kit_orgs` (CRM-FORMS WF-3d, task 6093, 2026-12-11) lists the
    # organization ids whose members may put a choose-many question, a rating
    # or a "show only if" rule in a web form (`crm_conversational.md`
    # CRM-M10), the look `picture` or a layout (WF-3e, task 6094), in the
    # grammar of `crm_orgs`, or `*`. Default empty means NO organization: a
    # save that adds one is 409, the editor draws as before, and `GET
    # /crm/mode` leaves out `form_kit`. It acts only while `crm_forms_orgs`
    # holds the org too. The one reader is
    # `gateway.routes.crm.flags.form_kit_allowed`. A `*_ORGS` key, so a SIGHUP
    # reload applies it (`docs/flag_reload.md`). The flip is the owner's act,
    # after the release is final: an older gateway refuses a stored type.
    # Fences: tests/unit/test_crm_form_kit.py, tests/unit/test_flag_reload.py.
    crm_form_kit_orgs: str = ""

    # `crm_form_landing_orgs` (CRM-FORMS WF-4 LP-1, task 5900, 2026-12-10)
    # lists the organization ids whose web forms may be a landing page
    # (`crm_conversational.md` CRM-M10, "WF-4 build notes"), in the grammar of
    # `crm_orgs`, or `*`. Default empty means NO organization: each public
    # page is the plain form, byte for byte, a new landing page is 409
    # `landing_off`, and `GET /crm/mode` leaves out `form_landing`. It acts only
    # while `crm_forms_orgs` holds the org too. The one reader is
    # `gateway.routes.crm.flags.form_landing_allowed`. A `*_ORGS` key, so a
    # SIGHUP reload applies it (`docs/flag_reload.md`). Each landing page is
    # public and all organizations share one host, so the flip is the owner's
    # act, for named organizations only. Fences:
    # tests/unit/test_crm_form_landing.py, tests/unit/test_flag_reload.py.
    crm_form_landing_orgs: str = ""

    # `crm_form_results_orgs` (CRM-FORMS WF-5a, task 6091, 2026-12-11) lists
    # the organization ids whose Results tab of a web form counts the answers
    # that became deals and won deals (`crm_conversational.md` CRM-M10), in the
    # grammar of `crm_orgs`, or `*`. Default empty means NO organization: the
    # submissions route runs no new query, and its body is as before. It acts only while
    # `crm_forms_orgs` holds the org too. The one reader is
    # `gateway.routes.crm.flags.form_results_allowed`. A `*_ORGS` key, so a
    # SIGHUP reload applies it (`docs/flag_reload.md`). Fences:
    # tests/unit/test_crm_forms.py, tests/unit/test_crm_forms_r8.py,
    # tests/unit/test_flag_reload.py.
    crm_form_results_orgs: str = ""

    # `crm_form_retry_orgs` (CRM-FORMS UX-1b2, tasks 5568, 5567 and 6096,
    # 2026-12-11) lists the organization ids whose CRM admin may run a failed
    # form answer again (`crm_conversational.md` "UX-1b2"), in the grammar of
    # `crm_orgs`, or `*`. For those orgs the bell names a failed answer and a
    # full form, the editor shows the banners of FX-7 to FX-11, and the public
    # page sends a post again after a 503. Default empty means NO
    # organization: the retry route answers 404 and the page keeps its bytes.
    # It acts only while `crm_forms_orgs` holds the org too. The one reader is
    # `gateway.routes.crm.flags.form_retry_allowed`. A `*_ORGS` key, so a
    # SIGHUP reload applies it (`docs/flag_reload.md`). The flip is the owner's
    # act, after a preview. Fences: tests/unit/test_crm_form_again.py,
    # tests/unit/test_flag_reload.py.
    crm_form_retry_orgs: str = ""

    # `crm_form_studio_orgs` (CRM-FORMS WF-3a, task 6089, 2026-12-11) lists the
    # organization ids whose Forms tab shows the start box and the four steps
    # (`crm_conversational.md` CRM-M10), in the grammar of `crm_orgs`, or `*`.
    # Default empty means NO organization: the Forms tab draws as before, and
    # `GET /crm/mode` leaves out `form_studio`. It changes the screen only, and
    # it acts only while `crm_forms_orgs` holds the org too. The one reader is
    # `gateway.routes.crm.flags.form_studio_allowed`. A `*_ORGS` key, so a
    # SIGHUP reload applies it (`docs/flag_reload.md`). The flip is the owner's
    # act, after a preview. Fences: tests/unit/test_crm_forms.py,
    # tests/unit/test_flag_reload.py.
    crm_form_studio_orgs: str = ""

    # `crm_forms_mail_orgs` (CRM-FORMS S13, tasks 5348 to 5351, 2026-12-05)
    # lists the organization ids whose web forms may queue and send the
    # thank-you mail (`crm_conversational.md` CRM-M12, "S13 build notes"),
    # in the grammar of `crm_orgs`, or `*`. Default empty means NO
    # organization: no form queues a mail. The one reader is
    # `gateway.routes.crm.flags.forms_mail_allowed` (S13b). The opt-out door
    # (`mail_optout`) never reads it, so a link in a sent mail works when the
    # flag is off (B7). A
    # `*_ORGS` key, so a SIGHUP reload applies it. A flip sends mail to a real
    # person, so it is owner-only (CLAUDE.md §3a rule 3, work_plan.md §6.1).
    # Fences: tests/unit/test_crm_suppression.py, tests/unit/test_flag_flip.py,
    # tests/unit/test_crm_thank_you_queue.py.
    crm_forms_mail_orgs: str = ""

    # `crm_forms_orgs` (CRM-FORMS S2, task 4936, 2026-12-04) lists the
    # organization ids whose Native CRM has web forms (`crm_conversational.md`
    # CRM-M10), in the grammar of `crm_orgs`, or `*`. Default empty means NO
    # organization: each `/crm/forms` route answers 404 before any other
    # check, and `GET /crm/mode` leaves out `forms`. A form takes posts only
    # while `public_door_orgs` holds the org too. The one reader is
    # `gateway.routes.crm.flags.forms_allowed`. A `*_ORGS` key, so a SIGHUP
    # reload applies it (`docs/flag_reload.md`). The flip is the owner's act
    # (CRM-M10 "Gate"). Fences: tests/unit/test_crm_forms.py,
    # tests/unit/test_flag_reload.py.
    crm_forms_orgs: str = ""

    # `crm_funnel_orgs` (CRX rung 4c, task 6059, 2026-12-11) lists the
    # organization ids whose CRM gets the funnel of drop-offs
    # (`crm_complete.md` §7, 4c), in the grammar of `crm_orgs`. Default empty
    # means NO organization: `GET /crm/reports/funnel/v2` and its `/dropped`
    # answer 404, and `GET /crm/mode` leaves out `funnel`. The old funnel
    # report needs no flag. The one reader is
    # `gateway.routes.crm.flags.funnel_allowed`. A `*_ORGS` key, so a SIGHUP
    # reload applies it (`docs/flag_reload.md`). The routes read only, so a
    # flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_funnel_v2_r8.py.
    crm_funnel_orgs: str = ""

    # `CRM_HEALTH_ORGS` (DIG-6, task 5257, email_app_master_plan.md §24.2a)
    # lists the organization ids whose CRM store the hourly health check
    # reads, with a comma between ids, or `*`. Empty: off, the default. Off,
    # the job reads no CRM row. The job is the one DIG-2 job of
    # `gateway.mail_health`, and the one reader is
    # `gateway.mail_health.crm_health_orgs`. A SIGHUP reload applies a change.
    # Each CRM class is `log` until a canary reads it zero, so it files no
    # task. A flip on a box is gate `enforcement-flip`. Fences:
    # tests/unit/test_crm_health_r8.py, tests/unit/test_data_health_coverage.py.
    crm_health_orgs: str = ""

    # `crm_import_orgs` (CRX rung 6a, task 2735, 2026-12-11) lists the
    # organization ids whose CRM admins may import a CSV or an Excel file
    # (`crm_complete.md` §12 6a), in the grammar of `crm_orgs`. Default empty
    # means NO organization (fail closed): each `/crm/imports` path answers
    # 404, and `GET /crm/mode` leaves out `imports`. The one reader is
    # `gateway.routes.crm.flags.import_allowed`. A `*_ORGS` key, so a SIGHUP
    # reload applies it (`docs/flag_reload.md`). A name in the list spends
    # nothing, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_imports_r8.py.
    crm_import_orgs: str = ""

    # `crm_journey_log_orgs` (CRX rung 4a, task 6058, 2026-12-11) lists the
    # organization ids whose CRM writes the journey log
    # (`crm_complete.md` §7, 4a), in the grammar of `crm_orgs`. Default empty
    # means NO organization: a new lead or deal writes no `entered` row, and
    # a move writes the seven columns of before. The one reader is
    # `gateway.routes.crm.flags.journey_log_allowed`. A `*_ORGS` key, so a
    # SIGHUP reload applies it (`docs/flag_reload.md`). 🔴 Flip it only after
    # the release serves on every box, because an older release shows an
    # `entered` row as a stage move. A name in the list spends nothing, so a
    # flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_journey_log_r8.py.
    crm_journey_log_orgs: str = ""

    # `crm_journey_strip_orgs` (CRX rung 5a, task 6105, 2026-12-11) lists the
    # organization ids whose CRM shows the journey strip of a lead and of a deal
    # (`crm_complete.md` §7a, 5a), in the grammar of `crm_orgs`. Default empty
    # means NO organization: `GET /crm/leads/{id}/journey` and the one of a deal
    # answer 404, `GET /crm/mode` leaves out `journey`, and a timeline holds no
    # journey. The one reader is `gateway.routes.crm.flags.journey_strip_allowed`.
    # A `*_ORGS` key, so a SIGHUP reload applies it (`docs/flag_reload.md`). The
    # routes read only, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_journey_strip_r8.py.
    crm_journey_strip_orgs: str = ""

    # `crm_lead_assign_orgs` (CRX rung 10b, task 6195, 2026-12-12) lists the
    # organization ids whose CRM admins set the rules that give a new lead its
    # owner (`crm_complete.md` §16 10b), in the grammar of `crm_orgs`, or `*`.
    # Default empty means NO organization (fail closed): each
    # `/crm/lead-assign` path answers 404, `GET /crm/mode` leaves out
    # `lead_assign`, and a new lead gets its owner as before. The stored rules
    # stay. The one reader is `gateway.routes.crm.flags.lead_assign_allowed`.
    # A `*_ORGS` key, so a SIGHUP reload applies it (`docs/flag_reload.md`). A
    # name in the list spends nothing and sends nothing, so a flip on a box is
    # gate `enforcement-flip`. Fence: tests/unit/test_crm_assign_r8.py.
    crm_lead_assign_orgs: str = ""

    # `crm_lead_points_orgs` (CRX rung 10c, task 6190, 2026-12-11) lists the
    # organization ids whose members sort the Leads list by "Best first" and
    # read the points of each lead (`crm_complete.md` 10c), in the grammar of
    # `crm_orgs`. Default empty means NO organization (fail closed): the sort
    # key `best_first` is a 422 as for any unknown key, a lead row has no
    # `lead_points`, and `GET /crm/mode` leaves out `lead_points`. The one
    # reader is `gateway.routes.crm.flags.lead_points_allowed`. A `*_ORGS` key,
    # so a SIGHUP reload applies it (`docs/flag_reload.md`). A name in the list
    # spends nothing, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_lead_points.py.
    crm_lead_points_orgs: str = ""

    # `crm_long_read_orgs` (WS-53 CRM-Q25e part 5, task 2985 HRD-6,
    # 2026-11-13) lists the organization ids whose CRM totals may take a
    # long read of up to 180 s (`crm_platform.md` §18.11, CRM-Q25e), in the
    # grammar of `crm_orgs`. Default empty means NO organization: a total
    # that runs past 10 s answers 503 `aggregate_timeout`, as before, and
    # the chat tool makes no second call. The one reader is
    # `gateway.routes.crm.flags`. A `*_ORGS` key, so a SIGHUP reload applies
    # it (`docs/flag_reload.md`). A name in the list spends nothing, so a
    # flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_large_reads.py.
    crm_long_read_orgs: str = ""

    # `crm_map_orgs` (CRX rung 11d, task 6243, 2026-12-13) lists the
    # organization ids that get the Map layout beside List and Board on the
    # four lists (`crm_complete.md` §18, 11d), in the grammar of `crm_orgs`. An
    # org needs `crm_places_orgs` too, because a map has nothing to draw with
    # no place. Default empty means NO organization: `GET /crm/mode` leaves out
    # `map`, `GET /crm/map/{entity}` answers 404, and no layout is offered. The
    # one reader of the field is `acb_common.maps_flag.crm_map_on`, and the CRM
    # asks it through `gateway.routes.crm.flags.map_allowed`. A `*_ORGS` key, so
    # a SIGHUP reload applies it (`docs/flag_reload.md`). A name in the list
    # spends nothing, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_map_points_r8.py. The tile routes of `/maps` also
    # open for a listed org (`acb_common.maps_flag.tiles_on`, STU-MAPS MAPS-1a).
    crm_map_orgs: str = ""

    # `crm_meetings_orgs` (CRX rung 8c, task 6175, 2026-12-11) lists the
    # organization ids whose CRM timeline of a deal and of a contact holds the
    # meetings of the Calendar (`crm_complete.md` §14, 8c), in the grammar of
    # `crm_orgs`. Default empty means NO organization: the answer of a timeline
    # is the one of before, byte for byte. The one reader is
    # `gateway.routes.crm.flags.meetings_allowed`. A `*_ORGS` key, so a SIGHUP
    # reload applies it (`docs/flag_reload.md`). The read spends nothing, so a
    # flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_meetings_r8.py.
    crm_meetings_orgs: str = ""

    # `crm_merge_app_links_orgs` (BRAIN-12a, task 6846, 2026-12-29) lists the
    # organization ids where a merge of two CRM records also moves the links of
    # the Studio apps to the kept record (`ai_studio_rows/BRAIN-12.md`), in the
    # grammar of `crm_orgs`. Default empty means NO organization: the merge runs
    # no statement on a Studio table. It needs `crm_merge_orgs` too. A save of
    # an app record that names the merged record follows the merge too (BRAIN-12d,
    # task 7258), and an old link shows the name of the kept one (BRAIN-12b, task
    # 7256). The Undo reads no flag. The one reader is `gateway.routes.crm.flags.app_links_allowed`.
    # A `*_ORGS` key, so a SIGHUP reload applies it (`docs/flag_reload.md`). A
    # merge then writes records of the apps, so a flip on a box is gate
    # `enforcement-flip`. Fence: tests/unit/test_crm_merge_studio_links_r8.py.
    crm_merge_app_links_orgs: str = ""

    # `crm_merge_orgs` (CRX rung 6b, task 6131, 2026-12-11) lists the
    # organization ids whose admins merge duplicate records (`crm_complete.md`
    # §12 6b), in the grammar of `crm_orgs`. Default empty means NO organization
    # (fail closed): the duplicates and the merge answer 404. It needs
    # `crm_recycle_bin_orgs` too. The one reader is
    # `gateway.routes.crm.flags.merge_allowed`. A `*_ORGS` key, so a SIGHUP
    # reload applies it (`docs/flag_reload.md`). A name in the list spends
    # nothing, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_merge_r8.py.
    crm_merge_orgs: str = ""

    # `crm_mirror_age_orgs` (WS-53 CRM-Q30c, task 3868, 2026-11-22) lists the
    # organization ids whose CRM read tools say how old the Zoho mirror of a
    # module is, in the grammar of `crm_orgs`. Default empty means NO
    # organization: `GET /crm/sync/mirror-age` answers an empty list and
    # sends no SQL, and the tools send no request for it. The one reader is
    # `gateway.routes.crm.flags`. A `*_ORGS` key, so a SIGHUP reload applies
    # it (`docs/flag_reload.md`). A name in the list spends nothing, so a
    # flip on a box is gate `enforcement-flip`. Fences:
    # tests/unit/test_crm_mirror_age.py, tests/unit/test_crm_mirror_age_note.py.
    crm_mirror_age_orgs: str = ""

    # `crm_mirror_history_orgs` (CRX rung 7a, task 6145, 2026-12-11) lists the
    # Mirror organizations whose old Zoho stage history the owner lets us read
    # (`crm_complete.md` §13 7a). Organization ids with a comma between them, and
    # `*` counts for nothing. Default empty means NO organization (fail closed):
    # `scripts/crm_zoho_history.py --mirror` refuses. The one reader is
    # `gateway.routes.crm.flags.mirror_history_allowed`. A run spends the API
    # credits of the customer, so the flip is owner-only. Fence:
    # tests/unit/test_crm_mirror_journey_r8.py.
    crm_mirror_history_orgs: str = ""

    # `crm_mirror_journey_orgs` (CRX rung 7a, task 6145, 2026-12-11) lists the
    # organization ids whose Zoho mirror keeps the stage moves of its leads and
    # deals (`crm_complete.md` §13 7a), in the grammar of `crm_orgs`. Default
    # empty means NO organization (fail closed): the sync writes no move. The
    # one reader is `gateway.routes.crm.flags.mirror_journey_allowed`. A `*_ORGS`
    # key, so a SIGHUP reload applies it (`docs/flag_reload.md`). A name in the
    # list spends nothing, so a flip on a box is gate `enforcement-flip`. CRX 7b
    # (task 6189): a listed Mirror org with 10 moves reads its funnel, flow and
    # journey strip (`core.mirror_moves_since`). Fences:
    # tests/unit/test_crm_mirror_journey_r8.py, tests/unit/test_crm_mirror_funnel_r8.py.
    crm_mirror_journey_orgs: str = ""

    # `crm_mirror_orgs` (WS-53 CRM-L2, 2026-10-11) lists the organization ids
    # that may use the mirror, in the grammar of `crm_orgs`: ids with a comma
    # between them, or `*`. Default empty means NO organization (fail closed).
    # The CRM is live for each organization, and the Zoho mirror is not. An
    # organization outside the list gets 404 on the mirror routes, and the
    # sync loop skips it. The one reader is `gateway.routes.crm.flags`.
    crm_mirror_orgs: str = ""

    # `crm_module_find_orgs` (WS-53 CRM-Q34-6, task 3699, 2026-11-18) lists
    # the organization ids whose chat may find a field by its words, in one
    # module or in each mirrored module, in the grammar of `crm_orgs`.
    # Default empty means NO organization: `GET /crm/fields-search` answers
    # 404 `module_find_off` and sends no SQL, and `crm_list_fields` ignores
    # its `query` and answers as before. The one reader is
    # `gateway.routes.crm.flags`. A `*_ORGS` key, so a SIGHUP reload applies
    # it (`docs/flag_reload.md`). A name in the list spends nothing, so a
    # flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_fields_search.py.
    crm_module_find_orgs: str = ""

    # `crm_module_reread_orgs` (WS-53 task 3869, 2026-11-22) lists the
    # organization ids whose Zoho mirror reads each generic module again in
    # full once in 7 days, and queues one full read of a module whose stored
    # pick-list values left the current options (`crm_platform.md` §18.7),
    # in the grammar of `crm_orgs`. Default empty means NO organization: a
    # generic module that a cursor reads takes its changes only, as before,
    # and discovery runs no drift check. The one reader is
    # `gateway.routes.crm.flags`. A `*_ORGS` key, so a SIGHUP reload applies
    # it (`docs/flag_reload.md`). A full read spends Zoho API credits inside
    # the budget of the sync run, so a flip on a box is gate
    # `enforcement-flip`. Fence: tests/unit/test_crm_module_reread.py.
    crm_module_reread_orgs: str = ""

    # `crm_modules_orgs` (CRX-1a, task 2734, 2026-12-10) lists the
    # organization ids that may make CRM modules of their own, each one a
    # Studio object of the system package `crm` (`crm_conversational.md`
    # CRM-M10). The grammar is the one of `crm_orgs`. Default empty means NO
    # organization (fail closed): `POST /crm/modules` and each path of a
    # module of the org answer 404. The stored modules stay. The one reader
    # is `gateway.routes.crm.flags.modules_allowed`. A name in the list
    # spends nothing, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_own_modules_r8.py.
    crm_modules_orgs: str = ""

    # `crm_note_search_orgs` (WS-53 CRM-Q27, 2026-10-16) lists the
    # organization ids that get search of CRM note text by meaning
    # (`crm_platform.md` §18.11.2), in the grammar of `crm_orgs`. Default
    # empty means NO organization (fail closed). An org outside the list gets
    # no embed step after a sync run, and `GET /crm/notes/search` answers it
    # `degraded` with no embed call. The one reader is
    # `gateway.routes.crm.flags`. 🔴 OWNER-GATE on a box: each embed request
    # costs vendor money that no credit row pays (`work_plan.md` §6). The
    # grant `enforcement-flip` does not cover it. Fence:
    # tests/unit/test_crm_note_vectors.py.
    crm_note_search_orgs: str = ""

    crm_orgs: str = ""

    # `crm_pipelines_orgs` (WS-CRM CRM-M3a, 2026-11-07) lists the
    # organization ids whose admins may create a deal pipeline, from CRM
    # settings and from the chat (`crm_conversational.md` §8 CRM-M3). The
    # grammar is the one of `crm_orgs`. Default empty means NO organization
    # (fail closed): the create route answers 404, the button does not
    # show, and the chat tool leaves the run. The one reader is
    # `gateway.routes.crm.flags`. 🔴 A flip on a box is gate
    # `enforcement-flip`. Fence: tests/unit/test_crm_pipelines_native.py.
    crm_pipelines_orgs: str = ""

    # `crm_places_orgs` (CRX rung 11a, task 6240, 2026-12-12) lists the
    # organization ids whose leads, contacts and companies get a place
    # (`crm_complete.md` §18, 11a), in the grammar of `crm_orgs`. On the list,
    # a write takes a PIN, a city, a state and a country, and fills the rest
    # from the lookup files of `gateway/places_data`. A read of a record holds
    # `place`, and the lists take `place.country`, `place.state`,
    # `place.city` and `place=none`. Default empty means NO organization:
    # `GET /crm/mode` leaves out `places`, `/crm/places/lookup` answers 404,
    # and a place field or filter is left out as before. The one reader is
    # `gateway.routes.crm.flags.places_allowed`. A `*_ORGS` key, so a SIGHUP
    # reload applies it (`docs/flag_reload.md`). A name in the list spends
    # nothing, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_places_r8.py.
    crm_places_orgs: str = ""

    # `crm_prices_orgs` (CRX rung 10f-1, task 6199, 2026-12-12) lists the
    # organization ids whose members read and change the prices of the catalog
    # products (`crm_complete.md` 10f), in the grammar of `crm_orgs`. Default
    # empty means NO organization (fail closed): each `/crm/prices` path
    # answers 404, and `GET /crm/mode` leaves out `prices`. The one reader is
    # `gateway.routes.crm.flags.prices_allowed`. A `*_ORGS` key, so a SIGHUP
    # reload applies it (`docs/flag_reload.md`). A name in the list spends
    # nothing, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_product_owner.py and tests/unit/test_crm_prices_r8.py.
    crm_prices_orgs: str = ""

    # `crm_products_orgs` (WS-OPS OPM-1b, task 4609, 2026-12-01) lists the
    # organization ids that get the catalog product, a Studio object of the
    # system package `crm` (`operations_apps.md` §5.1). The grammar is the
    # one of `crm_orgs`. Default empty means NO organization (fail closed):
    # `GET /crm/products` and `POST /crm/products` answer 404, and no `apps`
    # row of the system package is made. The one reader is
    # `gateway.routes.crm.flags.products_allowed`. A name in the list spends
    # nothing, so a flip on a box is gate `enforcement-flip`. Fences:
    # tests/unit/test_crm_product_owner.py, tests/unit/test_crm_product_r8.py.
    crm_products_orgs: str = ""

    # `crm_questions_orgs` (WS-53 CRM-Q32-1, 2026-10-18) lists the
    # organization ids that get the open questions of the CRM
    # (`crm_platform.md` §18.14.3), in the grammar of `crm_orgs`. Default
    # empty means NO organization (fail closed). An org needs a place on
    # `crm_catalogue_orgs` too. An org outside gets 404 `questions_off` from
    # `GET /crm/questions` and `PUT /crm/catalogue/{module}`, no questions
    # step after a sync run, no My Day card and no CRM facts. The one reader
    # is `gateway.routes.crm.flags`. A name in the list spends nothing, so a
    # flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_questions.py.
    crm_questions_orgs: str = ""

    # `crm_quote_tax_orgs` (CRX rung 10g-6c, task 7509, 2027-01-01) lists the
    # organization ids whose quotes keep the state that sells and the place of supply
    # (`crm_complete.md` 10g), in the grammar of `crm_orgs`. An org needs a place on
    # `crm_quotes_orgs` too, and a tax sum also needs `org_document_details_orgs` with
    # GST on. Default empty means NO organization (fail closed): the columns stay NULL,
    # and no answer holds `tax`. A write and a first download read it. The one reader is
    # `gateway.routes.crm.flags.quote_tax_allowed`. A `*_ORGS` key, so a SIGHUP reload
    # applies it (`docs/flag_reload.md`). A wrong tax costs a customer money, so an
    # accountant checks the rule before the flip, and a flip is gate `enforcement-flip`.
    # Fence: tests/unit/test_crm_quote_tax_r8.py.
    crm_quote_tax_orgs: str = ""

    # `crm_quotes_orgs` (CRX rung 10g-1, task 7089, 2026-12-30) lists the
    # organization ids whose members make a quote on a deal (`crm_complete.md`
    # 10g), in the grammar of `crm_orgs`. An org needs a place on
    # `crm_prices_orgs` and `crm_products_orgs` too. Default empty means NO
    # organization (fail closed): each quote path answers 404, and
    # `GET /crm/mode` leaves out `quotes`. CRX 10g-4 (task 7297): the chat pack
    # `crm-quotes` needs it too. CRX 10f-3 (task 7511): it also opens the GST rate and
    # the HSN code of a product to each CRM member, and its picture (OI-6b-5a, task
    # 7496). The one reader is
    # `gateway.routes.crm.flags.quotes_allowed`. A `*_ORGS` key, so a SIGHUP
    # reload applies it (`docs/flag_reload.md`). A name in the list spends
    # nothing, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_quotes_r8.py.
    crm_quotes_orgs: str = ""

    # `crm_recycle_bin_orgs` (CRX rung 6d, task 6114, 2026-12-11) lists the
    # organization ids with a Recycle bin of the CRM (`crm_complete.md` §12 6d),
    # in the grammar of `crm_orgs`. Default empty means NO organization (fail
    # closed): a delete keeps nothing, each `/crm/recycle` path answers 404, and
    # `GET /crm/mode` leaves out `recycle`. The one reader is
    # `gateway.routes.crm.flags.recycle_bin_allowed`. A `*_ORGS` key, so a SIGHUP
    # reload applies it (`docs/flag_reload.md`). A name in the list spends
    # nothing, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_recycle_r8.py.
    crm_recycle_bin_orgs: str = ""

    # `crm_rule_fields_orgs` (WS-53 CRM-Q34-8, task 3702, 2026-12-22) lists the
    # organization ids whose business rules may name one field
    # (`crm_platform.md` §18.17.3), in the grammar of `crm_orgs`. Default empty
    # means NO organization (fail closed). An org needs a place on
    # `crm_answer_first_orgs` too. Off the list, a proposal takes no field and
    # each route answers as before. The gateway reader is
    # `gateway.routes.crm.flags.rule_fields_allowed`, and the run side is
    # `acb_skills.crm_tools.rule_fields_org_on`. A name in the list spends
    # nothing, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_rule_fields_r8.py.
    crm_rule_fields_orgs: str = ""

    # `crm_saved_funnels_orgs` (CRX rung 5e, 2026-12-11) lists the organization
    # ids whose members save a funnel and pin it to the CRM Home
    # (`crm_complete.md` §7a, 5e), in the grammar of `crm_orgs`. Default empty
    # means NO organization: `/crm/views` refuses the entity `funnel`, the pin
    # routes answer 404, and `GET /crm/mode` leaves out `saved_funnels`. It
    # needs `crm_funnel_orgs` too. The one reader is
    # `gateway.routes.crm.flags.saved_funnels_allowed`. A `*_ORGS` key, so a
    # SIGHUP reload applies it (`docs/flag_reload.md`). A flip on a box is gate
    # `enforcement-flip`. Fence: tests/unit/test_crm_saved_funnels_r8.py.
    crm_saved_funnels_orgs: str = ""

    # `crm_setup_chat_orgs` (CRM-SET SET-1a, task 6263, 2026-12-12) lists the
    # organization ids whose admins set up the CRM in a chat with Mira
    # (`crm_conversational.md` §15), in the grammar of `crm_orgs`. Default
    # empty means NO organization: `POST /crm/setup/apply`, the Undo of a
    # change set and its read answer 404, and the chat run drops
    # `crm_apply_setup`. It acts only while `crm_pipelines_orgs` and
    # `crm_stage_edit_orgs` hold the org too. The one reader is
    # `gateway.routes.crm.flags.setup_chat_allowed`. A `*_ORGS` key, so a SIGHUP
    # reload applies it (`docs/flag_reload.md`). A name in the list spends
    # nothing, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_setup_change_set.py.
    crm_setup_chat_orgs: str = ""

    # `crm_stage_edit_orgs` (CRM-M3c, task 2042, 2026-12-11) lists the
    # organization ids whose admins edit the stages of each deal pipeline
    # (`crm_conversational.md` §8 "Built as (CRM-M3c)"), in the grammar of
    # `crm_orgs`. Default empty means NO organization: the Deal stages card of
    # two pipelines reads only, the board keeps the org-wide stage order, and
    # the order route answers 404. It acts only while `crm_pipelines_orgs`
    # holds the org too. The one reader is
    # `gateway.routes.crm.flags.stage_edit_allowed`. A `*_ORGS` key, so a
    # SIGHUP reload applies it (`docs/flag_reload.md`). A name in the list
    # spends nothing, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_stage_edit.py.
    crm_stage_edit_orgs: str = ""

    # `crm_stage_rules_orgs` (CRX rung 9d, task 6150, 2026-12-12) lists the
    # organization ids whose CRM gets the rules of a stage on the screen
    # (`crm_complete.md` §15, 9d), in the grammar of `crm_orgs`. On the list,
    # the stage editor gets a "Needs" picker for a deal stage and a lead
    # status, a stage may need a field that the company made (`custom.<key>`),
    # and the move dialog asks for each missing value. Default empty means NO
    # organization: `GET /crm/mode` leaves out `stage_rules`, a lead status
    # refuses `required_fields`, and a deal stage needs its plain deal columns
    # only, as before. The one reader is
    # `gateway.routes.crm.flags.stage_rules_allowed`. A `*_ORGS` key, so a
    # SIGHUP reload applies it (`docs/flag_reload.md`). A name in the list
    # spends nothing, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_stage_rules.py and test_crm_stage_rules_r8.py.
    crm_stage_rules_orgs: str = ""

    # `crm_stage_time_orgs` (CRX rung 5b, task 6112, 2026-12-11) lists the
    # organization ids that get the time in a stage from recorded stays
    # (`crm_complete.md` §7a, 5b), in the grammar of `crm_orgs`. Default empty
    # means NO organization: `GET /crm/aggregate/stage-dwell` with `entity` or
    # `pipeline_id` answers 404, a journey holds no usual time, and
    # `GET /crm/mode` leaves out `stage_time`. The one reader is
    # `gateway.routes.crm.flags.stage_time_allowed`. A `*_ORGS` key, so a SIGHUP
    # reload applies it (`docs/flag_reload.md`). It reads only, so a flip on a
    # box is gate `enforcement-flip`. Fence: tests/unit/test_crm_stage_time_r8.py.
    crm_stage_time_orgs: str = ""

    # `crm_tags_orgs` (CRX rung 6e, task 6132, 2026-12-11) lists the
    # organization ids whose members may tag the records of their CRM
    # (`crm_complete.md` §12), in the grammar of `crm_orgs`, or `*`. Default
    # empty means NO organization (fail closed): each tag path answers 404 and
    # a list refuses a tag filter. The one reader is
    # `gateway.routes.crm.flags.tags_allowed`. A `*_ORGS` key, so a SIGHUP
    # reload applies it (`docs/flag_reload.md`). A name in the list spends
    # nothing, so the flip is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_tags_r8.py.
    crm_tags_orgs: str = ""

    # `crm_targets_orgs` (CRX rung 9c, task 6151, 2026-12-12) lists the
    # organization ids whose CRM admins set a won amount for a month or a
    # quarter, and whose members see "62% of target" (`crm_complete.md` §15
    # 9c), in the grammar of `crm_orgs`. Default empty means NO organization:
    # each `/crm/targets` path answers 404, `GET /crm/mode` leaves out
    # `targets`, and `GET /crm/home` leaves out `targets` and reads no target.
    # The one reader is `gateway.routes.crm.flags.targets_allowed`. A `*_ORGS`
    # key, so a SIGHUP reload applies it (`docs/flag_reload.md`). A name in the
    # list spends nothing, so a flip on a box is gate `enforcement-flip`.
    # Fence: tests/unit/test_crm_targets_r8.py.
    crm_targets_orgs: str = ""

    # `crm_task_links_orgs` (CRX rung 8a, task 6141, 2026-12-11) lists the
    # organization ids whose tasks may name a CRM record (`crm_complete.md` §14
    # 8a), in the grammar of `crm_orgs`. Default empty means NO organization
    # (fail closed): a CRM link on a task is the plain URL of before, each
    # `/crm/.../tasks` path answers 404, and `GET /crm/mode` leaves out
    # `task_links`. The one reader is `gateway.routes.crm.flags.task_links_allowed`.
    # A `*_ORGS` key, so a SIGHUP reload applies it (`docs/flag_reload.md`). A name
    # in the list spends nothing, so a flip on a box is gate `enforcement-flip`.
    # Fence: tests/unit/test_crm_task_links_r8.py.
    crm_task_links_orgs: str = ""

    # `crm_tax_id_term_orgs` (WS-SEM SEM-22, task 4247, 2026-11-29) lists the
    # organization ids whose CRM admin may certify one text field of the
    # companies as the identifier term `tax_id` (`semantic_model.md` §10.2).
    # The grammar is the one of `crm_orgs`. Default empty means NO
    # organization (fail closed): the open questions offer no tax id
    # question, and `routes/crm/questions.certified_tax_id_field` returns
    # None with no SQL. An org also needs `crm_questions_orgs`. The one reader
    # is `gateway.routes.crm.flags.tax_id_term_allowed`. A name in the list
    # spends nothing, so a flip on a box is gate `enforcement-flip`. Fences:
    # tests/unit/test_crm_tax_id_term.py, tests/unit/test_crm_tax_id_term_r8.py.
    crm_tax_id_term_orgs: str = ""

    # `crm_touch_orgs` (CRX rung 2a, task 6055, 2026-12-11) lists the
    # organization ids whose CRM keeps where a lead came from
    # (`crm_complete.md` §5, 2a), in the grammar of `crm_orgs`. Default empty
    # means NO organization: a form lead, a form deal and a conversion write
    # the columns of before, and no record read holds `touch`. The one reader
    # is `gateway.routes.crm.flags.touch_allowed`. A `*_ORGS` key, so a SIGHUP
    # reload applies it (`docs/flag_reload.md`). A name in the list spends
    # nothing, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_touch_r8.py.
    crm_touch_orgs: str = ""

    # `crm_value_groups_orgs` (CRX rung 2b, task 6056, 2026-12-11) lists the
    # organization ids that group the values of a CRM field, the lead source
    # first (`crm_complete.md` §5 2b), in the grammar of `crm_orgs`. Default
    # empty means NO organization (fail closed): each `/crm/value-groups`
    # path answers 404, and no list, total or chat reads a group. The stored
    # groups stay. The one reader is
    # `gateway.routes.crm.flags.value_groups_allowed`. A name in the list
    # spends nothing, so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_value_groups_r8.py.
    crm_value_groups_orgs: str = ""

    # ── The dataset store (WS-DATA DATA-2a, task 5408, datasets.md §5) ──────
    #
    # `datasets_orgs` lists the organization ids whose runs may keep a
    # dataset, in the grammar of `crm_orgs`, or `*`. Default empty means NO
    # organization (fail closed): each write of the store refuses with `off`
    # and opens no session, and each read returns nothing. The sweep, the
    # member purge and the disconnect delete do not read it, so a set never
    # outlives its life when the flag goes off. The one reader is
    # `gateway.datasets.store.datasets_allowed`. A `*_ORGS` key, so a SIGHUP
    # reload applies it (`docs/flag_reload.md`). The flip waits for the
    # measurement of D247.3 (datasets.md §5.1), and it is gate
    # `enforcement-flip`. Fences: tests/unit/test_datasets_store.py,
    # tests/unit/test_datasets_r8.py.
    datasets_orgs: str = ""

    # ── The per-feature `decide` modes (WS-17 EM-T5, CP-13e) ────────────────
    #
    # `decide_feature_modes` holds `feature=mode` pairs with a comma between
    # pairs, for example `email.cold_check=shadow`. A mode is `off`, `shadow`
    # or `on`. An unknown feature or mode resolves to `off`. EM-T5 refuses `on`
    # and resolves it to `off`. `decide_feature_orgs` lists the organization
    # ids that may run a mode other than `off`, with a comma between ids. An
    # empty list allows no organization. The one reader is
    # `gateway/decide_features.py`.
    #
    # 🔴 OWNER-GATE on a box (H-166): any value other than empty.
    # Fence: tests/unit/test_email_decide_shadow.py.
    decide_feature_modes: str = ""

    decide_feature_orgs: str = ""

    # ── One person decides (WS-ALN ALN-2a, project_alignment.md §3.2) ───────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, the decision routes answer 404, no decision is asked
    # and no bell row is written, so nothing reaches a member. The one reader
    # is `gateway.routes.projects.decisions.decisions_allowed`. A SIGHUP
    # reload applies a change (`gateway/flag_reload.py`). Fence:
    # tests/unit/test_decisions.py.
    decisions_orgs: str = ""

    # ── Join a company by its mail domain (WS-SGN SGN-3, signin_and_joining.md
    #    §4.2 and §7) ─────────────────────────────────────────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, an owner sees "Who can join" on Settings, and the join
    # of SGN-4 can list the company. Off, `/admin/organization/domain-join`
    # answers 404, and a claim that is on opens the company to nobody. `*` also
    # works while signup is on: a new company is the first user of the join.
    # ⚠️ Two conditions before a flip on a box. `SIGNIN_LANDING_ENABLED` is on
    # first, because the claim trusts the address of the session, and only the
    # landing proves it. SGN-4 is live first, or the control promises a join
    # that does not work. The one reader is `acb_common.domain_join_flag`. A
    # SIGHUP reload applies a change. It decides who becomes a member, so only
    # the owner flips it, and Ishaan for Aroh.
    # Fences: tests/unit/test_organization_domain_route.py and
    # tests/unit/test_flag_reload.py.
    domain_join_orgs: str = ""

    # RX-5: DUE_PUSH_ORGS lists the org ids whose members get the morning
    # summary push of due tasks. `*` opens every org. Empty opens none. It
    # reaches a real person, so a flip in production is the owner's. Reader:
    # `gateway.reach.flags.due_push_allowed`. Spec:
    # calendar_events_reminders.md section 5.11.
    due_push_orgs: str = ""

    # ── The approval mark of Needs Reply (email_app_master_plan.md §26.5) ───
    #
    # `email_approval_ask_orgs` lists the organization ids whose thread status
    # ask also asks whether the mail asks the owner for an approval, or `*`
    # for each one. Empty means off, the default: the `decide` request, the
    # stored row and each route answer stay as before, and no write names the
    # column `email_thread_status.approval_ask`. A mark stored while the flag
    # was on stays: clear it before a switch back on (docs/flag_reload.md).
    # The mark needs
    # `email.thread_status` in `on`. The one reader is
    # `gateway.routes.email.automation.approval_ask.approval_ask_on`, and it
    # fails closed. The name ends in `_orgs`, so a SIGHUP applies a change
    # with no restart. A value on a box is an `enforcement-flip`: name the flag
    # and the box in the same message.
    # Fence: tests/unit/test_email_approval_ask_r8.py.
    email_approval_ask_orgs: str = ""

    # ── The stored text of mail attachments (MIQ-2, task 5656) ──────────────
    #
    # `email_attachment_text_orgs` lists the organization ids whose new mail
    # gets the text of each file stored once, in `email_attachment_texts`
    # (mail_intelligence.md §5.1). The text route reads the stored text first.
    # `*` lists each org. Empty means off, the default: no job and no row, and
    # the route is as before. Only the storage meter reads the empty table.
    # The job also needs `JOB_QUEUE`. The flag also opens the operator script
    # `scripts/backfill_email_attachment_texts.py`, the pass over the files of
    # older mail (§5.2, MIQ-3), which reads it at its start only. The facts
    # job reads the stored text first too (MIQ-9f), so a scan gives facts.
    # The one reader is
    # `acb_common.email_attachment_text_flag.email_attachment_text_on`, and it
    # fails closed. The name ends in `_orgs`, so a SIGHUP applies a change
    # with no restart. A value on a box is an `enforcement-flip`, and it
    # waits for Q-MIQ-1, the MIQ-1 gain (R-MIQ-1), task 6595 (a wrong total
    # from a scan) and the RELEASE of task 6500. Fence:
    # tests/unit/test_email_attachment_texts_r8.py.
    email_attachment_text_orgs: str = ""

    # ── The default rules run by default (task 5636, §12.3.13.7) ────────────
    #
    # `email_default_rules_orgs` lists the organization ids whose mailboxes
    # get the preset rules once after the first sync, and whose Gmail
    # mailboxes with no settings row read Auto-run ON (owner 2026-12-08). `*`
    # lists each one. Empty means off, the default: no new seed, and a Gmail
    # mailbox with no row reads OFF. Rules that a seed made stay. The
    # one reader is `gateway.routes.email.automation.rules.default_rules_on`,
    # and it fails closed. The name ends in `_orgs`, so a SIGHUP applies a
    # change with no restart. A value on a box is an `enforcement-flip`: it
    # starts automatic writes in members' mailboxes.
    # Fence: tests/unit/test_email_default_rules.py.
    email_default_rules_orgs: str = ""

    # ── The body of an unsent draft (task 6224 PR 2) ───────────────────────
    #
    # `email_draft_live_body_orgs` lists the organization ids, or `*` for each
    # one. Empty means off, the default, and the open of a mail behaves as
    # before. On, the open reads the body of a draft from the provider at each
    # open (a stored draft body goes stale), and an open that fetched HTML and
    # no text makes the text from the HTML. The one reader is
    # `gateway.routes.email.draft_body.draft_live_body_on`, and it fails
    # closed. The name ends in `_orgs`, so a SIGHUP applies a change with no
    # restart. A value on a box is an `enforcement-flip`.
    # Fence: tests/unit/test_email_draft_body.py.
    email_draft_live_body_orgs: str = ""

    # ── A stored draft body that an edit made stale (task 6416) ─────────────
    #
    # `email_draft_stale_body_orgs` lists the organization ids, or `*` for each
    # one. Empty means off, the default, and the seal and the send of a draft
    # behave as before. On, `/drafts/seal`, the held card and a `/drafts/send`
    # that uses the body read the body of the draft live from the provider
    # and use it. They write no row. A failed read sends nothing. The one
    # reader is `gateway.routes.email.draft_body.draft_stale_body_on`, and it
    # fails closed.
    # The name ends in `_orgs`, so a SIGHUP applies a change with no restart.
    # A value on a box is an `enforcement-flip`.
    # Fence: tests/unit/test_email_draft_stale_body.py.
    email_draft_stale_body_orgs: str = ""

    # ── The one email card of a new mail (email_app_master_plan.md §18.10) ──
    #
    # `email_edit_card_orgs` lists the organization ids whose chat shows a new
    # mail on the ONE email card that the member edits, or `*` for each one.
    # Empty means off, and a new mail shows the cards of before: the plain send
    # card, and the rows card of a held chat. The one reader is
    # `acb_skills.reply_card.edit_card_on`, and it fails closed. The name ends
    # in `_orgs`, so a SIGHUP applies a change with no restart.
    #
    # A value on a box is an `enforcement-flip`: it changes the card of a send.
    # Name the flag and the box in the same message.
    # Fence: tests/unit/test_email_new_mail_card.py.
    email_edit_card_orgs: str = ""

    # ── IMAP threading (email_app_master_plan.md §25, task 5648) ────────────
    #
    # `email_imap_threading_orgs` lists the organization ids whose IMAP mail
    # takes the thread of its conversation, or `*` for each one. Empty means
    # off, the default: a new IMAP mail keeps its own Message-ID as its
    # thread, as before, and `scripts/rethread_imap_mail.py` refuses the org.
    # The one reader is `email_ingestion.imap_threads.imap_threading_on`, and
    # it fails closed. The name ends in `_orgs`, so a SIGHUP applies a change
    # with no restart. A value on a box is an `enforcement-flip`: name the flag
    # and the box in the same message.
    # Fence: tests/unit/test_imap_threading.py.
    email_imap_threading_orgs: str = ""

    email_insights_orgs: str = ""

    # ── The text of a large mail attachment (task 6227) ─────────────────────
    #
    # `email_large_attachment_read_orgs` lists the organization ids whose
    # email text route reads a file of more than 15 MB and at most 100 MB, or
    # `*` for each one. Empty means off, the default: the route answers 413
    # above 15 MB, as before. On, the file goes to a temp file, and the
    # confined child of task 6072 reads it in chunks. One large read runs at a
    # time, with no bytes cache and no OCR, within 50 s of the start of the
    # route. Only a request of the route reads a large file. The reply drafter
    # keeps the 413 above 15 MB. The one reader is
    # `gateway.routes.email.transport.attachments.large_read_on`, and it fails
    # closed. The name ends in `_orgs`, so a SIGHUP applies a change with no
    # restart. A value on a box is an `enforcement-flip`.
    # Fence: tests/unit/test_email_attachment_large_read.py.
    email_large_attachment_read_orgs: str = ""

    # ── Mark done in Email (email_app_master_plan.md §6.6, task 3995) ───────
    #
    # `email_mark_done_orgs` lists the organization ids whose Email app shows
    # "Mark done", or `*` for each one. Empty means off, the default:
    # `POST /email/reply-zero/resolve` and each Reply Zero writer behave as
    # before. On, a Done by hand writes a held status that no automated writer
    # moves until a new inbound message arrives. The one reader is
    # `gateway.routes.email.automation.mark_done.mark_done_on`, and it fails
    # closed. The name ends in `_orgs`, so a SIGHUP applies a change with no
    # restart. A value on a box is an `enforcement-flip`: name the flag and the
    # box in the same message.
    # Fence: tests/unit/test_email_mark_done_r8.py.
    email_mark_done_orgs: str = ""

    # ── A label change of Metorite teaches nothing (task 6680) ──────────────
    #
    # `email_own_label_orgs` lists the organization ids whose label writes
    # leave a note, so the label learner does not take them for an act of the
    # member (email_app_master_plan.md §6.6.1), or `*` for each one. Empty
    # means off, the default: no note is read or written, and each statement
    # is the one of before. The one reader is
    # `gateway.routes.email.automation.own_labels.own_label_on`, and it fails
    # closed. The name ends in `_orgs`, so a SIGHUP applies a change with no
    # restart. A value on a box is an `enforcement-flip`, and it waits for
    # slice S2. Fences: tests/unit/test_email_own_labels.py and
    # tests/unit/test_email_own_labels_r8.py.
    email_own_label_orgs: str = ""

    # ── The chat keeps the original file of an email (FILES-1, task 5624) ───
    #
    # `email_save_attachment_orgs` lists the organization ids whose
    # `read_email_attachment` also takes `save_file`, or `*`. Empty is off, the
    # default: the tool is as before, and nothing saves. On, `save_file` puts
    # the bytes of one attachment of the member's own mail into the chat's input
    # folder. The one reader is `acb_skills.chat_inputs.save_attachment_on`.
    # The name ends in `_orgs`, so a SIGHUP applies a change with no restart
    # (`docs/flag_reload.md`). A production flip is gate `enforcement-flip`.
    # Fence: tests/unit/test_email_save_attachment.py.
    email_save_attachment_orgs: str = ""

    # ── Email search finds by meaning (MIQ-5a, task 5690) ───────────────────
    #
    # `email_search_meaning_orgs` lists the organization ids whose
    # `GET /email/search` with `hybrid` and words adds the nearest mail by
    # meaning of the member's own mailboxes to the keyword hits, fused by
    # rank. A hit that only the meaning found carries `related: true`. `*`
    # lists each org. Empty means off, the default: the answer is the one of
    # before, byte for byte. The one reader is
    # `acb_common.email_search_meaning_flag.email_search_meaning_on`, and it
    # fails closed. The name ends in `_orgs`, so a SIGHUP applies a change
    # with no restart. A value on a box is an `enforcement-flip`, and it
    # waits for the MIQ-1 gain (R-MIQ-1). Fence:
    # tests/unit/test_email_search_meaning_r8.py.
    email_search_meaning_orgs: str = ""

    # ── A draft from before an edit of a pasted signature (WS-17 SG-3e) ──────
    #
    # `email_signature_earlier_custom_orgs` lists the organization ids whose
    # mailboxes keep the last pasted signatures, or `*` for each one. A draft
    # with an old one then goes out with one signature. Empty means off, the
    # default: nothing stores or reads a pasted entry, and the draft gets a
    # second signature, as before. It counts only where
    # `email_signature_templates_orgs` also names the org. The one reader is
    # `gateway.routes.email.signature.earlier_custom_on`, and it fails closed.
    # The name ends in `_orgs`, so a SIGHUP applies a change with no restart.
    # A value on a box is an `enforcement-flip`.
    # Fence: tests/unit/test_email_signature_resolver.py section 14.
    email_signature_earlier_custom_orgs: str = ""

    # ── Email signature layouts (WS-17 SG-2, email_app_master_plan.md §23.5) ─
    #
    # `email_signature_templates_orgs` lists the organization ids whose
    # mailboxes may use a layout signature, or `*` for each one. Empty means
    # off, the default: the resolver gives the `custom` signature, which is
    # the behaviour of before, and `POST /email/signature/preview` answers
    # 404. The one reader is `gateway.routes.email.signature.templates_on`,
    # and it fails closed. The name ends in `_orgs`, so a SIGHUP applies a
    # change with no restart. A value on a box is an `enforcement-flip`: name
    # the flag and the box in the same message.
    # Fence: tests/unit/test_email_signature_resolver.py.
    email_signature_templates_orgs: str = ""

    # ── A label that a sync brings back late (task 6501) ────────────────────
    #
    # `email_stale_label_orgs` lists the organization ids whose label learner
    # leaves alone an old label that a sync read before the label push of the
    # member's own act ended, or `*` for each one. Empty means off, the
    # default: the learner acts as before. Then no act reads or writes the
    # columns of the rule. The same list turns on the sweep that sends a
    # refused label again (`automation/label_sweep.py`). The one reader is
    # `gateway.routes.email.automation.stale_labels.stale_label_on`, and it
    # fails closed. The name ends in `_orgs`, so a SIGHUP applies a change with
    # no restart. A value on a box is an `enforcement-flip`.
    # Fence: tests/unit/test_email_mark_done_r8.py, sections 9 to 11.
    email_stale_label_orgs: str = ""

    # ── The counterpart of each mail thread (MIQ-9a, task 5663) ─────────────
    #
    # `email_thread_counterparts_orgs` lists the organization ids whose mail
    # threads get their outside party and its CRM company resolved each night,
    # in `email_thread_counterparts` (mail_intelligence.md §6.2). `*` lists
    # each org. Empty means off, the default: no job, no session and no row.
    # The job also needs `JOB_QUEUE`, and it reads the edges that
    # `GRAPH_SWEEP_ORGS` writes. MIQ-9b (task 6456): the same list opens the
    # customer of a fact in `GET /email/insights`. The one reader is
    # `acb_common.email_thread_counterparts_flag.email_thread_counterparts_on`,
    # and it fails closed. The name ends in `_orgs`, so a SIGHUP applies a
    # change with no restart. A value on a box is an `enforcement-flip`, and it
    # waits for the linked share on the task. Fence:
    # tests/unit/test_mail_counterpart_link_r8.py.
    email_thread_counterparts_orgs: str = ""

    # ── The contract of an epic (SP-8a, project_management_app.md §13.3) ────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, `GET` and `PUT /projects/tasks/{id}/epic-contract`
    # answer 404, `get_task` carries `epic_contract: null`, a create with a
    # contract makes no task, and the chat tool makes no card. The one reader
    # is `acb_common.epic_contract_flag.epic_contracts_on`. A SIGHUP reload
    # applies a change. Set it on together with `projects_plan_view_orgs`: with
    # that flag alone, the plan card of the chat takes no outcome and no check
    # (EM-5). Fences: tests/unit/test_epic_contract_r8.py and
    # tests/unit/test_milestone_chat.py.
    epic_contract_orgs: str = ""

    # WS-FIND FIND-2: FIND_ORGS lists the org ids where each hit of
    # `search_company` says how it matched (`matched_by`, `covers`, `of`), and
    # the hit with the most words comes first. `*` opens every org. Empty
    # opens none, and the answer is the one of KR-ZERO, byte for byte. It acts
    # only with CONTEXT_RECENCY on. It also opens the chat tool `resolve_name`
    # and its route `GET /search/names` (FIND-5). Reader: `gateway.retrieval.
    # find.find_allowed`. A SIGHUP reload applies a change (docs/flag_reload.md).
    # Spec: find_engine.md section 8.
    find_orgs: str = ""

    # FLEET-10a (task 5091, `orchestration_playbook.md` §6f): the second flag
    # of the fleet page (the topic `fleet`) and of the prompt `run_my_fleet`.
    # Both need PLAYBOOK_ORGS too. It exists because PLAYBOOK_ORGS can already
    # be open, so that flag alone would not keep the text dark. Ids with a
    # comma between them, or `*`. Empty, the default, keeps both dark. The one
    # reader is `acb_auth.agent_oauth.fleet_playbook_allowed`, and only the
    # edge calls it. The flip is owner-only.
    # Fence: tests/unit/test_mcp_edge_prompts.py, tests/unit/test_flag_reload.py.
    fleet_playbook_orgs: str = ""

    # WS-MDC CC-5a: FOCUS_LOG_ORGS lists the org ids that may use the
    # focus-session log (/projects/my/focus-sessions). `*` opens every org.
    # Empty opens none, and each route then answers 404 before any database
    # work. Reader: `gateway.routes.projects.flags.focus_log_allowed`. A flip
    # on a box is gate `enforcement-flip`. Spec: my_day_command_centre.md
    # section 9.3.
    focus_log_orgs: str = ""

    # ── Metorite Forge: the read of the Foreman screen (FORGE-W12a, task 6204,
    #    metorite_forge.md §4.2 and §14.2) ─────────────────────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, a Foreman with a `box:runner` token reads the Agents map
    # of its member and the member's own machines through `GET /foreman/map`.
    # Off, the edge door and the gateway route answer the one 404 before any
    # read. The one reader is `acb_auth.agent_oauth.foreman_map_allowed`. The
    # gateway and the edge both read it, so both units need the same value. A
    # SIGHUP reload applies a change in the gateway. On, the token of a machine
    # reads task titles (a widening of Q18), so the flip is owner-only
    # (`enforcement-flip`). Fence: tests/unit/test_foreman_map_door.py.
    foreman_map_orgs: str = ""

    # ── Metorite Forge: the CLI versions on the machine row (CLI-3a, task
    #    6676, metorite_forge.md §20.5) ──────────────────────────────────────
    #
    # A comma list of organization ids, or `*`. Empty, the default, is off:
    # `GET /agent-machines` and `list_agent_machines` answer as before. On,
    # each row also has `clis`: each CLI that the Foreman of the machine
    # reported, with its version. It adds no reader of a row. The one reader
    # is `gateway.routes.projects.forge_checks.forge_cli_allowed`. A SIGHUP
    # reload applies a change. The flip is owner-only (`enforcement-flip`).
    # Fence: tests/unit/test_forge_cli_versions.py.
    forge_cli_orgs: str = ""

    # ── Metorite Forge: "Update now" for a coding CLI (CLI-3b, task 6654,
    #    metorite_forge.md §20.6) ────────────────────────────────────────────
    #
    # A comma list of organization ids, or `*`. Empty, the default, is off:
    # `POST /agent-machines/{id}/cli-update` answers 404, a machine row gets no
    # new key, and no update order goes to a machine. On, an org admin can ask
    # a machine whose person agreed to update one coding CLI. That starts a
    # program on the machine, so it is not the flag of the read above. The act
    # needs `forge_cli_orgs` and `agent_box_health_orgs` too. The one reader is
    # `gateway.routes.projects.forge_checks.forge_cli_update_allowed`. A SIGHUP
    # reload applies a change. The flip is owner-only (`enforcement-flip`).
    # Fences: tests/unit/test_forge_cli_update.py and
    # tests/unit/test_forge_cli_update_r8.py.
    forge_cli_update_orgs: str = ""

    # ── Metorite Forge: the fix of a bug (FORGE-12, task 5965,
    #    metorite_forge.md §9 rule B4 and §14.3) ─────────────────────────────
    #
    # The flag of rung 3. A comma list of organization ids, or `*`. Empty, the
    # default, keeps the claim as before. On, an agent claim of a task with an
    # open start order of the kind `fix` must come from a box connection with
    # `projects:read` and `projects:write` only. Its one pin is the project of
    # the task, and it has no personal tasks. Else the claim is 403
    # `fix_needs_pinned_connection`. The one reader is
    # `gateway.routes.projects.forge_checks.forge_fix_allowed`. A SIGHUP
    # reload applies a change. The flip is owner-only (`enforcement-flip`).
    # Fence: tests/unit/test_forge_fix_r8.py.
    forge_fix_orgs: str = ""

    # ── Metorite Forge: the work log of an agent session (SRV-5a, task 7391,
    #    metorite_forge.md §23.5) ──────────────────────────────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, an admin of the org may turn the work log on
    # (`/admin/agent-work-log`). A Foreman then sends what its agents said and
    # one line for each step, and a person who can open the task reads them.
    # Off, the edge door and each gateway route answer 404, and nothing is
    # stored. The one reader is `acb_auth.agent_oauth.forge_log_allowed`. The
    # gateway and the edge both read it, so both units need the same value. A
    # SIGHUP reload applies a change in the gateway. On, text of a session can
    # leave its machine, so the flip is owner-only (`enforcement-flip`). Measure
    # the table before a flip to `*`. Fence: tests/unit/test_forge_log_r8.py.
    forge_log_orgs: str = ""

    # ── Metorite Forge: the start order (FORGE-3, task 5956,
    #    metorite_forge.md §4 and §14.2) ─────────────────────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, a member orders a start of a coding agent at one of
    # their own seats through `POST /projects/tasks/{task_id}/starts`, and
    # reads the orders of a task through the GET of the same path. Off, both
    # routes answer 404 before any read. Later Forge slices (FORGE-4 to
    # FORGE-10) read the same flag. The one reader is
    # `gateway.routes.projects.forge_checks.forge_allowed`. A SIGHUP reload
    # applies a change. On, a machine of a member starts a process, so the
    # flip is owner-only (FORGE-11, `enforcement-flip`).
    # Fence: tests/unit/test_forge_starts_r8.py.
    forge_orgs: str = ""

    # ── Metorite Forge: the place picker (CLD-1, task 6560,
    #    metorite_forge.md §19) ──────────────────────────────────────────────
    #
    # A comma list of organization ids, or `*`. Empty, the default, is off:
    # `GET /agent-access/connections` gives each place as before. On, each
    # place also has `group`, `kind`, `state` and `price`, and the picker
    # draws one heading for each group. CLD-3a: the same read then has the key
    # `cloud_places`, and a member adds or removes the record of a Claude
    # cloud place (`/agent-access/cloud-places`, else 404). The record holds
    # no credential, and it opens no run. The one reader is
    # `gateway.routes.projects.forge_checks.places_allowed`. A SIGHUP reload
    # applies a change. The flip is owner-only (`enforcement-flip`).
    # Fences: tests/unit/test_agent_place.py, tests/unit/test_cloud_places_r8.py.
    forge_places_orgs: str = ""

    # FORGE-2 (task 5953, `metorite_forge.md` section 14.1): the second flag of
    # the topic `foreman` and of its text in the prompt `set_up_agent_team`.
    # It needs PLAYBOOK_ORGS too, as FLEET_PLAYBOOK_ORGS does. Ids with a comma
    # between them, or `*`. Empty, the default, keeps the topic dark. The one
    # reader is `acb_auth.agent_oauth.forge_playbook_allowed`, and only the
    # edge calls it. A SIGHUP reload applies a change (docs/flag_reload.md).
    # Fence: tests/unit/test_mcp_edge_prompts.py, tests/unit/test_flag_reload.py.
    forge_playbook_orgs: str = ""

    # ── Metorite Forge: ready places (FORGE-READY, task 7330,
    #    metorite_forge.md §21) ──────────────────────────────────────────────
    #
    # A comma list of organization ids, or `*`. Empty, the default, is off. On,
    # `GET /agent-access/connections` says for each place if an agent can start
    # there now, and what to do when it cannot. A start on any other place is
    # 409, and a waiting start is taken only when the machine passes the same
    # rule. It needs `forge_orgs` too. The one reader is
    # `gateway.routes.projects.forge_checks.forge_ready_allowed`. A SIGHUP
    # reload applies a change. The flip is owner-only (`enforcement-flip`), and
    # it needs one machine whose Foreman sends `takes_tasks` (§21.9).
    # Fences: tests/unit/test_agent_place_ready.py, tests/unit/test_forge_ready_r8.py.
    forge_ready_orgs: str = ""

    # FORGE-STEER (task 6524, `metorite_forge.md` section 11.9): a member opens
    # the live session of their own run from the task card, and messages it in
    # one box. Ids with a comma between them, or `*`. Empty, the default, is
    # off: `report_session_reach` hides, `POST .../agent-runs/{id}/reach`
    # answers 404, and no run read carries `reach` or `steers`. The one reader
    # is `acb_auth.agent_oauth.forge_steer_allowed`. A SIGHUP reload applies a
    # change (docs/flag_reload.md). Fence: tests/unit/test_agent_reach_r8.py.
    forge_steer_orgs: str = ""

    # ── The App for each organization (WS-MCP SW-53, agent_coordination.md) ─
    #
    # A comma list of organization ids, or `*` for each one. The master
    # `github_app_enabled` comes first: off means off for every org. With the
    # master on, an org that the list does not name is off. An EMPTY list
    # turns every org off (fail closed). Off for an org: a webhook delivery
    # for its installation answers 202 and writes nothing, the connect routes
    # answer 404, and the reconcile poll skips it. The one reader is
    # `gateway.connections.github_app.github_app_org_allowed`. A SIGHUP reload
    # applies a change. A flip is OWNER-GATE (`enforcement-flip`).
    # Fence: tests/unit/test_github_webhook_r8.py.
    github_app_orgs: str = ""

    # ── The write-back to GitHub issues (WS-SF SF-8a, software_factory.md §4.3) ─
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default (fail closed). The org must also pass
    # `github_app.github_app_org_allowed`, and the repo must opt in. Off for
    # an org: `github_writeback.enqueue_step` queues no job, and the handler
    # of `github.writeback` sends nothing. The one reader is
    # `gateway.github_writeback.writeback_org_listed`. A SIGHUP reload applies
    # a change. On, Metorite posts comments on issues of a third party, so a
    # flip is owner-only (CLAUDE.md §3a rule 3, `enforcement-flip`).
    # Fence: tests/unit/test_github_writeback.py.
    github_writeback_orgs: str = ""

    # WS-KG KG-20 (knowledge_graph.md §9). The organization ids whose Zoho
    # Books customers become graph nodes. A nightly job reads the customers
    # through `api_org_read.org_read` and writes `books_customer` edges of ids
    # only. `*` is each org. Empty, the default, means no organization: the
    # seed hook enqueues no job, and no call goes out. It needs
    # `graph_sweep_orgs` and `api_connections_orgs` too. The one reader is
    # `gateway.kb_entities.graph_connections.connection_allowed`. It calls no
    # model, and it spends at most the org read share of the connection.
    # AGENT-SAFE: a flip is gate `enforcement-flip`, after the owner sees the
    # first live Zoho consent. Fence: tests/unit/test_kg_connection_nodes_r8.py.
    graph_connection_orgs: str = ""
    # WS-KG KG-21 (knowledge_graph.md §9). The organization ids whose graph
    # sweep reads a phone in E.164 form: a national number takes the calling
    # code of the org's own WhatsApp numbers, and a number that 5 records or
    # more share links nothing. `*` is each org. Empty, the default, keeps
    # the KG-5 phone form, so the sweep writes what it wrote before. It needs
    # `graph_sweep_orgs` too. The one reader is
    # `gateway.kb_entities.graph.keys_allowed`. It calls no model. AGENT-SAFE:
    # a flip is gate `enforcement-flip`. Fences:
    # tests/unit/test_kg_links_writer.py, test_kg_resolve_r8.py.
    graph_keys_orgs: str = ""
    # WS-KG KG-22a (knowledge_graph.md §8 and §9, KG-V1 of semantic_model.md
    # §15.8). The organization ids whose nightly graph sweep also scores the
    # AMBIGUOUS sets of an email by name, domain and company, with fixed
    # weights. The pick row stays AMBIGUOUS, and only its confidence takes the
    # score, so search shows no pick. `*` is each org. Empty, the default,
    # means no organization, and the next sweep sets each pick back to 1/n. It
    # needs `graph_sweep_orgs` too. The one reader is
    # `gateway.kb_entities.graph.name_match_allowed`. It calls no model and
    # spends nothing. AGENT-SAFE dark: the owner approves the flip (D218.5).
    # Fences: tests/unit/test_kg_match_probabilistic.py,
    # test_kg_match_probabilistic_r8.py.
    graph_name_match_orgs: str = ""
    # WS-KG KG-23a (knowledge_graph.md §8 and §9). The organization ids whose
    # holders of `knowledge:manage` reach the graph review routes: the
    # candidate sets of AMBIGUOUS rows, confirm and unconfirm, remove and
    # restore. `*` is each org. Empty, the default, means no organization:
    # each route answers 404. The one reader is
    # `gateway.kb_entities.graph.review_allowed`. It calls no model and spends
    # nothing. AGENT-SAFE: a flip is gate `enforcement-flip`, and the screen
    # of KG-23b needs owner preview first. Fences:
    # tests/unit/test_kg_link_confirm.py, test_kg_link_confirm_r8.py.
    graph_review_orgs: str = ""
    # WS-KG CI-R1b (knowledge_graph.md §8 and §9.1). The organization ids
    # whose company search also reads the stored edges of `kb_links` in the
    # related step, each neighbour opened again as the member. `*` is each org.
    # Empty, the default, means no organization: no edge is read, and the
    # answer is the one of FIND-3. It acts only with FIND_ORGS and
    # CONTEXT_RECENCY on. It calls no model and spends nothing. The one reader
    # is `gateway.kb_entities.graph.search_allowed`. A SIGHUP reload applies a
    # change. A flip is gate `enforcement-flip`.
    # Fences: tests/unit/test_find_stored_edges.py, test_find_stored_edges_r8.py.
    graph_search_orgs: str = ""
    # WS-STU BRAIN-7 (ai_studio.md §14, knowledge_graph.md §4.1). The
    # organization ids whose nightly graph sweep writes a `studio_relation`
    # edge from a relation field of a Studio record to the core record that it
    # names, and whose company search opens such a record as the member. `*` is
    # each org. Empty, the default, means no organization: no edge, no read. It
    # needs `graph_sweep_orgs` to write, and `graph_search_orgs`, `studio_orgs`
    # and `studio_search_orgs` to show. The one reader is
    # `gateway.kb_entities.graph.studio_allowed`. It calls no model and spends
    # nothing. AGENT-SAFE dark: the owner approves the flip (D218.5). Fences:
    # tests/unit/test_kg_studio_records.py, test_kg_studio_records_r8.py.
    graph_studio_orgs: str = ""

    # WS-KG KG-4 (knowledge_graph.md §4.1 and §8). The organization ids whose
    # records the graph sweep joins each night, in the grammar of
    # `knowledge_orgs`. `*` is each org. Empty, the default, means no
    # organization: the seed hook enqueues no job and the job writes no edge.
    # The one reader is `gateway.kb_entities.graph.sweep_allowed`. It calls no
    # model and spends nothing. AGENT-SAFE: a flip is gate `enforcement-flip`.
    # Fences: tests/unit/test_kg_links_writer.py, test_kg_links_r8.py.
    graph_sweep_orgs: str = ""

    # WS-OB GD-5a: GUIDE_ORGS lists the org ids whose members see the entries
    # of the guide's tour (the welcome button and the account menu row). `*`
    # opens every org. Empty opens none. Reader: `acb_common.guide_flags.
    # guide_allowed`, returned as `guide` from GET /auth/me/shell. Spec:
    # assistant_guide.md section 7.
    guide_orgs: str = ""

    # ── The headless turn (WS-AUTO AUTO-8a, proactive_agent.md §4.4) ────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, a job of kind `auto.turn` runs one capped turn with no
    # person present. It is the on switch and the kill switch: the turn reads
    # it again before each round. The one reader is
    # `gateway.jobs.headless_turn.headless_allowed`. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). A turn spends the member's AI credits,
    # so only the owner flips it. Fence: tests/unit/test_headless_turn.py.
    headless_turn_orgs: str = ""

    # ── The held card writes of a chat that read outside mail (WS-67 RX-1) ──
    #
    # `held_card_writes_orgs` lists the organization ids where a held chat keeps
    # the writes that a card shows (`work_plan.md`, the decision of RX-1), or
    # `*` for each one. Empty means off, and a held chat then works as it did
    # before the slice. The one reader is `egress.held_card_writes_on`, and it
    # fails closed. It is the kill switch of the decision: the name ends in
    # `_orgs`, so a SIGHUP applies a change with no restart (`docs/flag_reload.md`).
    #
    # A value on a box is an `enforcement-flip`. It moves what a chat that read
    # mail may write, so name the flag and the box in the same message.
    # Fence: tests/unit/test_held_card_writes.py.
    held_card_writes_orgs: str = ""

    # ── The class C archive of a held chat (one_assistant_context.md §9.4 WT-6a) ─
    #
    # `held_class_c_orgs` lists the organization ids where a held chat also
    # keeps `archive_task` and `archive_project`, or `*` for each one. The
    # receipt of each archive offers Undo. Empty means off, and a held chat
    # refuses both, as before. Keeping the tool in a held chat needs
    # `held_card_writes_orgs` too: that flag alone never opens class C (owner,
    # 2026-11-07). The Undo line needs this flag only, so an open chat of the org
    # also shows it.
    # The one reader is `egress.held_class_c_on`, and it fails closed. The name
    # ends in `_orgs`, so a SIGHUP applies a change with no restart.
    #
    # 🔴 OWNER-ONLY on a box: any value other than empty (`work_plan.md` §6 D4).
    # Fence: tests/unit/test_held_card_writes.py.
    held_class_c_orgs: str = ""

    # ── Home and the shell from the chat (chat_parity.md §6.4, PAR-8b) ──────
    #
    # `home_tools_orgs` lists the organization ids where the orchestrator
    # holds the five Home tools of `acb_skills.home_tools`, or `*` for each
    # one. They read the Home feed, Needs you, the brief, the quick find and
    # the Home settings. They change a Home card, a Home
    # setting and the default sidebar, and they send a test notification.
    # Empty means off: no chat holds them, and the tool count does not move.
    # The one reader is `acb_skills.home_tools.home_tools_on`, and it fails
    # closed. The name ends in `_orgs`, so a SIGHUP applies a change at the
    # next run (`docs/flag_reload.md`).
    #
    # 🔴 OWNER-GATE: any value other than empty on a box. Only the owner flips
    # it, because the five tools join each request and move the tool cap.
    # Fence: tests/unit/test_home_tools.py.
    home_tools_orgs: str = ""

    # ── Image analysis in the chat (WS-VOX VOX-3, projects_ai_chat.md §31) ──
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On for an org, the chat tool `analyze_image` sends an image
    # that a member attached to the model of `tier-vision` through the Console,
    # and each call draws AI credits. Off, the tool answers one sentence and
    # calls no model. The one reader is
    # `acb_common.assistant_profile.image_analysis_for`. A SIGHUP reload applies
    # a change (`gateway/flag_reload.py`). ⚠️ The flip on production spends
    # credits, so it is an owner step (§31.6 Q4). Fence:
    # tests/unit/test_attachment_analyze_image.py.
    image_analysis_orgs: str = ""

    # `integration_access_orgs` (WS-54 ACC-1, task 3987, 2026-11-26) lists
    # the organization ids whose admins may read and set who can use each
    # integration (`integrations_console.md` §3.9.4), in the grammar of
    # `crm_orgs`, or `*`. Default empty means NO organization: both routes
    # of `routes/admin/integration_access.py` answer 404. It gates the two
    # routes only. The resolver applies a stored rule whatever the flag
    # says, so a flag change never widens access. The one reader is
    # `gateway.routes.admin._common.integration_access_allowed`, and it takes
    # the org of the session. A `*_ORGS` key, so a SIGHUP reload applies it
    # (`docs/flag_reload.md`). The flip waits for the owner preview, and it
    # is gate `enforcement-flip`. Fences:
    # tests/unit/test_integration_access_rules.py,
    # tests/unit/test_flag_reload.py.
    integration_access_orgs: str = ""

    # `integrations_catalog_orgs` (task 4701, 2026-12-01) lists the
    # organization ids whose console draws the new integrations catalog, in the
    # grammar of `crm_orgs`, or `*`. Default empty means NO organization. It
    # opens no data and no route: each integrations route keeps its own gate.
    # The one reader is
    # `gateway.integrations_catalog_flag.integrations_catalog_allowed`, and
    # `GET /auth/me/shell` serves the answer as `integrations_catalog`. A
    # `*_ORGS` key, so a SIGHUP reload applies it (`docs/flag_reload.md`). The
    # flip is owner-only until the owner approves the captures of the catalog
    # (D145, `work_plan.md` §6.0 D4). Fences:
    # tests/unit/test_auth_me_shell.py, tests/unit/test_flag_reload.py,
    # tests/unit/test_flag_flip.py.
    integrations_catalog_orgs: str = ""

    # `item_chat_orgs` (WS-59 NDG-3, task 7005, 2026-12-29) lists the
    # organization ids whose My Day items open their own chat, or `*`
    # (`proactive_reach.md` §19.1, D276). Empty, the default, is off, and
    # `POST /shell/feed/open-chat` answers 404. The one reader is
    # `gateway.routes.shell.item_chat.item_chat_allowed`. A SIGHUP reload
    # applies a change. A flip is OWNER-GATE (`enforcement-flip`).
    # Fence: tests/unit/test_item_chat_r8.py.
    item_chat_orgs: str = ""

    knowledge_orgs: str = ""

    # ── Local connectors: the pairing (WS-LNK LNK-2, integrations_console.md §3.8.4) ──
    #
    # LINK_CONNECTOR_ORGS: a comma list of organization ids, or `*` for each
    # one. Empty means off, the default. Off for an org, the approve and
    # lookup routes of `routes/integrations_connectors.py` answer 404 for its
    # admins. With the list empty, the two public routes of the agent edge
    # (`/connectors/pair/start` and `/connectors/pair/poll`) answer 404 too.
    # `acb_auth.connector_pairing.link_connector_allowed` and
    # `link_connector_any` are the one readers. The gateway and the edge both
    # read it, so both units need the same value. It is in `EDGE_FLAGS` of
    # `scripts/flag_flip.py`: a flip writes both env files, sends SIGHUP to
    # the gateway and restarts the edge (`docs/flag_reload.md`). A pairing gives a program
    # on a customer's machine read access to the books, and its answers go to
    # the model vendors, so only the owner flips it (LNK-Q2). Fences:
    # tests/unit/test_connector_pairing.py, tests/unit/test_flag_flip.py.
    link_connector_orgs: str = ""

    # ── MCP servers on native MAF agents (WS-8c, agent_architecture.md §12.2) ─
    #
    # `MAF_MCP_ORGS` lists the organization ids whose native MAF agents get
    # the MCP servers of their org, with a comma between ids. `*` allows each
    # organization. An empty list, the default, allows none, and then a native
    # agent reads no MCP server of the registry (WS-54 IN-4). The
    # one reader is `orchestrator._maf_mcp.maf_mcp_org_allowed`, and the org it
    # checks is the run binding, never request input. `env_guard` refuses each
    # `MAF_*` name on each Integrations write. Restart the gateway after a
    # change.
    #
    # 🔴 A flip on a box is gate `enforcement-flip`. Name the org and the box.
    # Fence: tests/unit/test_maf_mcp_injection.py.
    maf_mcp_orgs: str = ""

    # ── Mail health check (DIG-2, email_app_master_plan.md §24.3, D254) ─────
    #
    # `MAIL_HEALTH_ORGS` lists the organization ids whose mail the hourly
    # health check reads, with a comma between ids, or `*`. Empty: off, the
    # default. Off, the seed enqueues nothing and no statement reads mail. A
    # finding files one task in the operator project of `mail_health_org_id`
    # and `mail_health_project_id` (settings.py). The one reader is
    # `gateway.mail_health.health_orgs`. A SIGHUP reload applies a change.
    # 🔴 The flip waits for the owner's answer to DIG-Q1 (§24.10), and a flip on
    # a box is gate `enforcement-flip`. Fence: tests/unit/test_mail_health_r8.py.
    mail_health_orgs: str = ""

    # `MAIL_SEARCH_BITS_ORGS` (task 6214) lists the organization ids whose
    # vector read of a scope of more than 5,000 vectors computes the Hamming
    # distance of each vector of the mailboxes, from `email_embedding_bits`,
    # in place of the HNSW index of migration 733. `*` opens every org.
    # Empty: off, the default, and the read sends the SQL of before. It
    # changes only a read that `mail_search_vector_orgs` or
    # `mail_sent_vector_orgs` turned on. The one reader is
    # `gateway.routes.email.transport.search.bits_read_allowed`. A SIGHUP
    # reload applies a change. 🔴 A flip on a box is gate `enforcement-flip`,
    # and it needs `scripts/backfill_email_embedding_bits.py --count` at 0
    # first: a vector with no row is a mail that the read cannot find. Fences:
    # tests/unit/test_email_vector_bits_read.py and
    # tests/unit/test_email_embedding_bits_r8.py.
    mail_search_bits_orgs: str = ""

    # `MAIL_SEARCH_INDEX_ORGS` (FS-5b, task 5873, D264) lists the organization
    # ids whose keyword mail read (`GET /email/messages` with `query`, and the
    # text query of `GET /email/search`) takes its candidates from the GIN
    # index of migration 671, through the SECURITY DEFINER function
    # `email_search_ids` of migration 670. `*` opens every org. Empty: off,
    # the default, and each read sends the SQL of before. A list that reaches
    # the cap, or a call that fails, takes the old read. The one reader is
    # `gateway.routes.email.transport.fts_index.index_allowed`. A SIGHUP
    # reload applies a change. 🔴 A flip on a box is gate `enforcement-flip`,
    # and it needs migrations 670 and 671 applied first. Fences:
    # tests/unit/test_email_search_ids_source.py and
    # tests/unit/test_email_search_ids_r8.py.
    mail_search_index_orgs: str = ""

    # `MAIL_SEARCH_VECTOR_ORGS` (task 6027) lists the organization ids whose
    # vector read of company search (`semantic_messages`) keeps the whole
    # scope inside the read and takes one of two paths: an exact read of a
    # scope of up to 5,000 vectors, or the binary-quantized HNSW index of
    # migration 733 for a larger one. `*` opens every org. Empty: off, the
    # default, and the read sends the SQL of before. The one reader is
    # `gateway.routes.email.transport.search.vector_read_allowed`. A SIGHUP
    # reload applies a change. 🔴 A flip on a box is gate `enforcement-flip`,
    # and it needs migration 733 applied first. Fences:
    # tests/unit/test_company_search_vector_read.py and
    # tests/unit/test_company_search_vector_read_r8.py.
    mail_search_vector_orgs: str = ""

    # `MAIL_SEARCH_WINDOWS_ORGS` (FS-2, task 5829) lists the organization ids
    # whose chat full-text mail read goes in windows of `received_at`, newest
    # first (one month, three months, one year, then the rest), within a time budget. `*`
    # opens every org. Empty: off, the default, and the read is the old one.
    # Only the chat's `query_inbox` asks for it (`newest_first_budget_ms`), so
    # the Mail UI list never changes. The one reader is
    # `gateway.routes.email.transport.windows.windows_allowed`. A SIGHUP reload
    # applies a change. Fences: tests/unit/test_email_search_windows.py and
    # tests/unit/test_email_search_windows_r8.py.
    mail_search_windows_orgs: str = ""

    # `MAIL_SENT_VECTOR_ORGS` (task 6178) lists the organization ids whose
    # drafts find their "how I write" Sent examples with the vector read of
    # company search (`nearest_sent`), or `*`. Empty: off, the default, and
    # the read sends the SQL of before. The one reader is
    # `gateway.routes.email.transport.search.sent_vector_allowed`. A SIGHUP
    # reload applies a change. 🔴 A flip on a box is gate `enforcement-flip`,
    # and it needs migration 733 applied first. Fence:
    # tests/unit/test_email_sent_vector_read_r8.py.
    mail_sent_vector_orgs: str = ""

    # `maps_orgs` (STU-MAPS MAPS-1a D1, task 6249) lists the organization ids
    # whose Studio screens and chat may draw a map, with a comma between ids,
    # or `*`. Default empty means NO organization. With it and with
    # `crm_map_orgs` empty, the tile and boundary routes of `/maps` answer the
    # one 404 body. The readers are `acb_common.maps_flag.maps_on` and
    # `tiles_on`. The shell fact `studio_maps` also needs
    # `studio_code_first_orgs`. A SIGHUP reload applies a change
    # (`docs/flag_reload.md`). A tile spends nothing, so a flip on a box is
    # gate `enforcement-flip`. Fences: tests/unit/test_maps_routes.py and
    # tests/unit/test_auth_me_shell.py.
    maps_orgs: str = ""

    # `maps_place_orgs` (STU-MAPS MAPS-3a D1, task 6251) lists the organization
    # ids whose chat and whose Studio screens take a place name, with a comma
    # between ids, or `*`. The shell fact `studio_maps_place` (MAPS-3b, task
    # 6452) also needs `maps_orgs` and `studio_code_first_orgs`. Default empty means NO organization. The one reader is
    # `acb_common.maps_flag.place_on`, which also needs `tiles_on`. Off,
    # `POST /maps/place` answers the one 404 body, and `map_place` is absent. A
    # name reads the table of the gateway, and nothing leaves Metorite, so a flip
    # on a box is gate `enforcement-flip`. A SIGHUP reload applies a change
    # (`docs/flag_reload.md`). Fences: tests/unit/test_maps_place.py and
    # tests/unit/test_maps_pack_dark.py.
    maps_place_orgs: str = ""

    # `maps_route_orgs` (STU-MAPS MAPS-2 D1, task 6250) lists the organization
    # ids whose Studio screens may ask for a road route, with a comma between
    # ids, or `*`. Default empty means NO organization. A route sends the
    # coordinates of its points to a third party (openrouteservice of HeiGIT,
    # Q-MAPS-4), so a flip on a box is owner-only. The one reader is
    # `acb_common.maps_flag.route_on`, which also needs `tiles_on`. Off,
    # `POST /maps/route` answers the one 404 body. The shell fact
    # `studio_maps_route` also needs `maps_orgs` and `studio_code_first_orgs`.
    # A SIGHUP reload applies a change (`docs/flag_reload.md`). Fences:
    # tests/unit/test_maps_route.py and tests/unit/test_auth_me_shell.py.
    maps_route_orgs: str = ""

    # `MCP_CALL_PACE_ORGS` (task 7193, chat_connected_systems.md §3.5) lists
    # the organization ids whose chat limits its calls to each MCP server. A
    # read that gets a 429 waits and goes again, inside a cap, and a write goes
    # out one time. A 429 then ends no other call of the turn. Comma list, `*`
    # for all, empty (default) for none. Empty keeps the path of main. The
    # reader is `orchestrator._mcp_busy.pace_org_allowed`, on the run's org. A
    # reload of the gateway applies a change. A flip on a box is gate
    # `enforcement-flip`. Fence: tests/unit/test_mcp_call_pace.py.
    mcp_call_pace_orgs: str = ""

    # `MCP_CONNECT_RETRY_ORGS` (CSY-11, chat_connected_systems.md §3.6) lists
    # the organization ids whose chat connects the MCP servers of a turn at
    # the same time, 8 at a time in name order, within 15 s for the whole
    # step. A timeout or a transport fault gets one more try in the time left. A 401, a 403, a guard refusal
    # and a Stop get none. Comma list, `*` for all, empty (default) for none.
    # Empty keeps the path of main: one server after another, 10 s each, no
    # retry. The reader is `orchestrator._maf_mcp.connect_retry_org_allowed`,
    # on the run's org. A reload of the gateway applies a change. A flip on a
    # box is gate `enforcement-flip`. Fence:
    # tests/unit/test_maf_mcp_connect_retry.py.
    mcp_connect_retry_orgs: str = ""

    # FORGE-W6 (metorite_forge.md §11.7): the organizations where an outside
    # agent may attach a file to a task (`attach_task_file`): a PDF, an Office
    # file, a ZIP, a text file or an image, of at most 10 MB. The same shape as
    # `agent_access_orgs`: ids with a comma between them, or `*`. Empty, the
    # default, keeps it dark: the edge hides the tool, its upload door answers
    # 404, and the upload route takes no such file of a signed agent. The
    # gateway reads it at each call, so a SIGHUP reload applies a change there.
    # The edge reads its flags at start, so a flip sets the same value in both
    # env files and restarts the edge (`docs/flag_reload.md`).
    # `acb_auth.agent_oauth.file_upload_allowed` is the one reader. 🔴 A change
    # on a box is gate `enforcement-flip`.
    mcp_file_upload_orgs: str = ""

    # CIV-14b (external_agent_access.md §12.9): the organizations where an
    # outside agent may upload an image to a task (`upload_task_image`) and
    # put up to 4 images on a question or an activity (`attachment_ids`). The
    # same shape as `agent_access_orgs`: ids with a comma between them, or
    # `*`. Empty, the default, keeps both dark: for a signed agent the upload
    # answers 404 and `attachment_ids` answers 422. The gateway reads it at
    # each call, so a SIGHUP reload applies a change there. The edge reads it
    # too, to hide the tool, and the edge reads its flags at start
    # (`docs/flag_reload.md`). `acb_auth.agent_oauth.image_upload_allowed` is
    # the one reader. 🔴 A change on a box is gate `enforcement-flip`.
    mcp_image_upload_orgs: str = ""

    # `MCP_LINK_LAZY_ORGS` (task 7228) lists the organization ids whose chat
    # attaches a `link` server (a program on a customer's machine) from memory.
    # The first attach is live, and its answers stay in the process for 12 h.
    # A later turn sends nothing down the link until the model calls a tool of
    # the program. That call first connects and reads the live list, before the
    # permission gate. A tool that changed does not run. The key holds the org.
    # Comma list, `*` for all, empty (default) for none. The reader is
    # `orchestrator._maf_mcp.link_lazy_org_allowed`, on the run's org. A reload
    # of the gateway applies a change. A flip on a box is gate
    # `enforcement-flip`. Fence: tests/unit/test_mcp_link_lazy.py.
    mcp_link_lazy_orgs: str = ""

    # `MCP_LIST_CACHE_ORGS` (task 6410, Aroh chat speed) lists the organization
    # ids whose chat keeps the `tools/list` answer of each MCP server in the
    # memory of the process for 300 s. The first load of a later run of the
    # same org and the same server config takes it, so the connect waits for
    # `initialize` only, and sends no ping and no list. A server with a skill pin and a `link` row always read
    # the live list. The cache key holds the org. Comma list, `*` for all,
    # empty (default) for none. Empty keeps the path of main. The reader is
    # `orchestrator._maf_mcp.list_cache_org_allowed`, on the run's org. A
    # reload of the gateway applies a change. A flip on a box is gate
    # `enforcement-flip`. Fence: tests/unit/test_mcp_attach_fast.py.
    mcp_list_cache_orgs: str = ""

    # `MCP_MAIL_PRECEDENCE_ORGS` (CSY-4, chat_connected_systems.md §3.4) lists
    # the organization ids where a turn whose words name a connected server
    # evicts a sticky mail pack, so the server attaches. It acts only when the
    # chat's mail mark reads set. Comma list, `*` for all, empty (default) for
    # none. Empty keeps the choice of main. The reader is
    # `acb_skills.egress.mcp_mail_precedence_on`, on the run's org. A reload of
    # the gateway applies a change. Any non-empty value is OWNER-ONLY
    # (work_plan.md §6 D4). Fence: tests/unit/test_pack_choose_server_words.py.
    mcp_mail_precedence_orgs: str = ""

    # `MCP_OAUTH_OWN_CLIENT_ORGS` (WS-54 IN-8e, task 4595,
    # integrations_console.md §3.6.12) lists the organization ids whose admin
    # may connect an MCP server with the org's own OAuth client, such as a
    # Salesforce External Client App. Comma list, `*` for all, empty (default)
    # for none. `MCP_OAUTH_ENABLED` must be on too. Off: the start ignores a
    # body, and `GET /integrations/mcp/{name}/oauth/client` answers 404. The
    # one reader is `gateway.connections.mcp_oauth.own_client_allowed`. A
    # SIGHUP reload applies a change. A flip is OWNER-ONLY (work_plan.md §6
    # D4), because it sends a customer's app secret to a third party. Fence:
    # tests/unit/test_mcp_oauth_own_client.py.
    mcp_oauth_own_client_orgs: str = ""

    # `MCP_SERVER_HEALTH_ORGS` (CSY-12, task 5300, chat_connected_systems.md
    # §3.6 and §3.7) lists the organization ids where the chat keeps the health
    # of each MCP server in the tenant Redis: the last answer, the last failed
    # turn and its reason, and the failed turns in a row. After 3 failed turns
    # in a row within 15 minutes, the turn skips the connect for 2 minutes, and
    # the admin who connected the server gets ONE bell row. Comma list, `*` for
    # all, empty (default) for none. Empty writes and reads no health. The
    # shell source stays registered, so it reads `absent` in both states.
    # The one reader is `acb_common.mcp_health.health_org_allowed`, on the
    # run's org or the session's org. A SIGHUP reload applies a change. A flip
    # on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_mcp_server_health.py.
    mcp_server_health_orgs: str = ""

    # `MCP_TEST_STATE_ORGS` (INT-WALK-2, task 5187, integrations_console.md
    # §3.5) lists the organization ids where the console says "Not tested
    # yet" or "Test failed" on an MCP row, from the last Test that the row
    # stores. Comma list, `*` for all, empty (default) for none. Off, the row
    # says "Connected" from its status, as before. The Test writes its result
    # with the flag on or off. The one reader is
    # `gateway.routes.integrations_connections.mcp_test_state_allowed`, and
    # `GET /integrations/connections` serves it as `test_state` on each MCP
    # row. A SIGHUP
    # reload applies a change. A flip is gate `enforcement-flip`. Fence:
    # tests/unit/test_mcp_last_test.py.
    mcp_test_state_orgs: str = ""

    # `MCP_URL_MASK_ONLY_ORGS` (INT-SEC-1 release 2, task 5356,
    # integrations_console.md §3.4) lists the organization ids where each
    # writer of an MCP server URL keeps only its mask in `provider_meta.url`.
    # The full URL then lives in the encrypted blob only. It acts only for an
    # org that `MCP_URL_SEALED_ORGS` also lists. Comma list, `*` for all,
    # empty (default) for none. Off, each write is the write of release 1.
    # The one reader is `gateway.connections.mcp.mcp_url_mask_only_listed`. A
    # SIGHUP reload applies a change. A flip is gate `enforcement-flip`.
    # Fence: tests/unit/test_mcp_url_mask_only_r8.py.
    mcp_url_mask_only_orgs: str = ""

    # `MCP_URL_SEALED_ORGS` (INT-SEC-1 release 1, task 4722,
    # integrations_console.md §3.4) lists the organization ids where each
    # writer of an MCP server URL also seals the full URL in the encrypted
    # blob of the row. Comma list, `*` for all, empty (default) for none.
    # Release 1 still writes the URL to `provider_meta.url` too. Off, each
    # write is the write of before. Each reader prefers a sealed URL with the
    # flag on or off. The one reader is
    # `gateway.connections.mcp.mcp_url_sealed_allowed`. A SIGHUP reload
    # applies a change. A flip is gate `enforcement-flip`. Fence:
    # tests/unit/test_mcp_url_sealed_r8.py.
    mcp_url_sealed_orgs: str = ""

    # MM-1: MEMBER_ACTIONS_ORGS lists the org ids where the act record
    # (`member_action`) takes rows. `*` opens every org. Empty opens none, and
    # the writer then records nothing. A SIGHUP reload applies a change
    # (`docs/flag_reload.md`). The one reader is
    # `acb_common.member_actions.enabled_for`. Spec: personalization.md
    # section 19.4. Fence: tests/unit/test_member_action_writer.py.
    member_actions_orgs: str = ""

    # ── The usage report of Organisation (ORG-USAGE, D273) ──────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, `GET /admin/usage/members` answers 404 and the Usage
    # tab does not draw. On, a holder of `admin:audit:read` reads the counts of
    # each member. Only the owner flips it: it shows the usage of real people
    # to their admins, and the DPDP notice binds the flip (launch_surface.md
    # §12.9, Q-USAGE-2). The one reader is
    # `gateway.routes.admin._common.member_usage_allowed`. A SIGHUP reload
    # applies a change. Spec: launch_surface.md §12.7. Fence:
    # tests/unit/test_org_usage_r8.py.
    member_usage_orgs: str = ""

    # ── Member code runs on the box (WS-STU STU-Q15a) ──────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, a code module of Module Studio runs for no org: the
    # two test routes answer 403 `module_runs_off`, a workflow module node
    # fails with the same message, and `/studio` shows no Module Studio tab.
    # D127.2 keeps member code off the box, and the runner is not a sandbox
    # (`ai_studio.md` §12 STU-Q15). The one reader is
    # `gateway.module_runs.module_runs_allowed`. A SIGHUP reload applies a
    # change. Only the owner flips it, after the owner answers STU-Q15.
    # Fence: tests/unit/test_module_runs_off.py.
    module_run_orgs: str = ""

    # ── A chat question on My Day (chat_run_continuity.md §8, WAIT-1a) ──────
    #
    # MY_DAY_CHAT_ORGS: a comma list of organization ids, or `*`. Empty: off,
    # the default. On, the feed of My Day shows a card for each chat whose
    # question waits on the member. It also needs CHAT_DURABLE_ASKS, and
    # MY_DAY_PROVIDERS must list `chat`. The one reader is
    # `acb_common.chat_continue_flag.my_day_chat_allowed`, which fails closed.
    # `feed._chat` and the read cache of My Day ask it. A SIGHUP reload applies
    # a change. A flip is gate `enforcement-flip`. It also opens Reach for
    # these cards: `reach/loop.py` reads the same feed, and `agent_asks` has the
    # class `interrupt`, so a member with Reach on can get a WhatsApp message.
    # Fences:
    # tests/unit/test_feed_people_chat_kinds.py, tests/unit/test_flag_reload.py.
    my_day_chat_orgs: str = ""

    # ── My Day's `decide` org list and ceiling (WS-58 MD-6a-1) ──────────────
    #
    # `my_day_decide_orgs` lists the organization ids that may run a
    # `my_day.*` feature in a mode other than `off`, in the grammar of
    # `decide_feature_orgs`. For a `my_day.` feature, `mode_for` reads it and
    # NOT `decide_feature_orgs`, so email keeps its `*` (`my_day_feed.md`
    # §10.9 item 5). Default empty: no organization.
    # `my_day_decide_org_daily_calls` is the ceiling of `decide` calls for one
    # organization in one day. 0 sets no ceiling, and the member cap of 60
    # still binds (§9.1 rule 8, §10.9 item 6). The readers are
    # `gateway/decide_features.py` (the list) and
    # `gateway/routes/shell/feed_decide.py` (the ceiling).
    #
    # 🔴 OWNER-GATE on a box: a value in the list starts real Router calls,
    # billed to the org. Fence: tests/unit/test_feed_decide.py.
    my_day_decide_orgs: str = ""

    # ── My Day learns from the member (WS-58 MD-9, LOOP-4a) ─────────────────
    #
    # `my_day_learn_orgs` lists the organization ids whose feed reads the
    # member's own acts: the `affinity` term of each kind, and the kind mutes
    # of `user_settings.my_day_prefs` (`my_day_feed.md` §6.6, §7,
    # `proactive_loop.md` §7.2). `*` lists every organization. Default empty:
    # the feed answers the same bytes as before. The one reader is
    # `gateway/routes/shell/state.py` (`learn_allowed`), on each call, so a
    # flag reload applies a change.
    #
    # The flip is `enforcement-flip`, after the owner preview (D218).
    # Fence: tests/unit/test_my_day_state.py.
    my_day_learn_orgs: str = ""

    # SW-68a (agent_coordination.md SW-68): the organizations where `my_work`
    # (MCP and chat) ranks the tasks under an epic by the plan engine. Comma
    # list of organization ids, or `*`. Empty: off, and `my_work` keeps its old
    # order. Only the gateway route reads it, so a SIGHUP reload of the gateway
    # applies a change. The edge reads no flag. With the flag off, the edge still
    # makes one plan read (under its 2 second limit), and the answer is the
    # input order.
    # The one reader is `acb_auth.agent_oauth.plan_order_allowed`. Fence:
    # tests/unit/test_my_work_plan_order_r8.py.
    my_work_plan_order_orgs: str = ""

    # ── Open items in a new chat (proactive_reach.md §19.2, NDG-1) ─────────
    #
    # NEW_CHAT_ITEMS_ORGS: a comma list of organization ids, or `*`. Empty:
    # off, the default. On, the empty state of a new chat shows the count and
    # at most 3 items of the "Needs you" group of My Day. It reads
    # `GET /shell/feed` and calls no model. It also shows a chat question that
    # got too old, with "Ask again" (NDG-2), where the `chat` source of My Day
    # is on. The one reader is
    # `acb_common.chat_continue_flag.new_chat_items_allowed`, which fails
    # closed, and `GET /auth/me/shell` asks it. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). A flip is gate `enforcement-flip`.
    # Fences: tests/unit/test_auth_me_shell.py, tests/unit/test_flag_reload.py.
    new_chat_items_orgs: str = ""

    # ── Notes: the background dispatch of action items (task 4778 slice B2) ──
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, `notes.dispatch.auto_dispatch` returns at once with
    # `flag: off`. It reads no action item and no settings, and it makes no
    # task, no document and no mailbox call. On, the confident drafts of a
    # meeting dispatch after notes generation, in the org of the meeting,
    # under RLS. An email item becomes a mailbox draft only. The one reader is
    # `gateway.routes.notes.dispatch.auto_dispatch_allowed`. A SIGHUP reload
    # applies a change. A flip is OWNER-GATE (`enforcement-flip`), after the
    # owner preview. Fence: tests/unit/test_notes_auto_dispatch_flag_r8.py.
    notes_auto_dispatch_orgs: str = ""

    # `ops_apps_orgs` (WS-OPS OPM-1, task 2825, 2026-12-01) lists the
    # organization ids that get the listings of the Operations apps
    # (`operations_apps.md` §11 and §13), in the grammar of `studio_orgs`.
    # Default empty means NO organization (fail closed): `GET /studio/templates`
    # leaves out each id of `studio_templates.OPS_TEMPLATE_IDS`, and
    # `POST /studio/packages/from-template` answers 422 `unknown_template` for
    # it. A publish of a draft with that id answers 422 too. OPM-1c: the routes
    # serve the listing only to an org on this AND `studio_logic_orgs`, so a
    # flip turns on both. The one reader is
    # `gateway.routes.studio.flags.ops_apps_allowed`. A
    # name in the list spends nothing, so a flip on a box is gate
    # `enforcement-flip`. Fences: tests/unit/test_ops_listings.py,
    # tests/unit/test_ops_listings_r8.py.
    ops_apps_orgs: str = ""

    # ── The company details for documents (OI-6a, task 7092) ────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, `GET` and `PUT /settings/document-details` answer 404,
    # and Organisation shows no "Company details" tab. On, a holder of
    # `admin:settings:manage` reads and changes the details that a quote prints:
    # the addresses, the GSTINs, the bank and the terms. A flip on a box is gate
    # `enforcement-flip`. A SIGHUP reload applies a change. The one reader is
    # `gateway.document_details.details_allowed`. Spec:
    # organization_identity.md §4a. Fences: tests/unit/test_org_document_details.py
    # and tests/unit/test_org_document_details_r8.py.
    org_document_details_orgs: str = ""

    # ── Outlook all-mail webhook (WS-17, task 1966) ─────────────────────────
    #
    # `outlook_all_mail_webhook_orgs` lists the organization ids whose Outlook
    # push subscription watches ALL mail (`/me/messages`), so mail that a rule
    # files into a user folder arrives at once and not at the next poll. Empty
    # means off, and the subscription watches the Inbox only. The reader is
    # `gateway.routes.email.transport.sync._all_mail_webhook_on`. The name ends
    # in `_orgs`, so a SIGHUP applies a change with no restart.
    # Fence: tests/unit/test_outlook_all_mail_webhook.py.
    outlook_all_mail_webhook_orgs: str = ""

    # ── Reconnect on My Day (onboarding.md §12.5 OB-16a, task 1357) ─────────
    #
    # `own_reconnect_orgs` lists the organization ids whose members get a row on
    # My Day and in the bell for each own mailbox or calendar that needs a new
    # sign-in, or `*` for each one. Empty means off: the two needs sources read
    # `absent` and send no SQL. The one reader is
    # `gateway.own_reconnect.own_reconnect_on`. A SIGHUP applies a change at the
    # next call. The owner approves the flip (D218).
    # Fence: tests/unit/test_own_reconnect.py.
    own_reconnect_orgs: str = ""

    # WS-PKG PKG-5b: PACKAGE_HOST_ORGS lists the org ids that may read the
    # resolved shell manifest (GET /shell/manifest). `*` opens every org.
    # Empty opens none. Reader:
    # `gateway.package_host.flags.package_host_allowed`. Spec:
    # package_host.md section 10.
    package_host_orgs: str = ""

    # ── One grant at connection: reads with no card (PERM-1, task 5527) ──────
    #
    # PERM_READ_GRANT_ORGS: a comma list of organization ids, or `*`. Empty: off,
    # the default. On, in a member's chat, a READ of a granted MCP server or API
    # connection runs with no card, also after the chat read an untrusted
    # answer. A run that holds the email pack keeps each granted server, and
    # the answer names each call that did not run.
    # "Always confirm" on a server revokes its grant. Off, each rule stays as
    # it was, byte for byte. The one reader is
    # `acb_skills.permission_policy.read_grant_on`, on the run's org. A SIGHUP
    # reload applies a change. A flip is gate `enforcement-flip`, after the
    # preview of D218. Spec: agent_architecture.md §12.2 WS-8c item 34.
    # PERM-1b (item 35): a platform read runs with no card too, and a member's
    # no_egress run that outside content holds keeps its platform reads. A
    # covered run keeps its whole hold. Fence: test_perm_read_grant_wide.py.
    # Fence: tests/unit/test_perm_read_grant.py.
    perm_read_grant_orgs: str = ""

    # ── The plain flow of a capture (WS-64 PF-2, D274) ──────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, `POST /projects/my/guess` names the project that a typed
    # line most likely belongs to (`one_projects_app.md` §9f.5). Off, the route
    # answers 404 with no SQL, and the screens keep the controls of today. The
    # one reader is `gateway.routes.projects.flags.plain_flow_allowed`. It
    # needs no other flag. A SIGHUP reload applies a change
    # (`gateway/flag_reload.py`). A flip is OWNER-GATE (`enforcement-flip`).
    # Fence: tests/unit/test_projects_guess_r8.py.
    plain_flow_orgs: str = ""

    # PB-2 (D186, `orchestration_playbook.md` §5, §7): the organizations where
    # the edge lists the playbook prompts (`set_up_agent_team`, `plan_slices`,
    # `write_brief`, `review_my_fleet`, `run_retro`, `choose_topology`,
    # `factory_protocol`, `run_my_fleet`). The same shape as
    # `agent_access_orgs`: ids with a comma between them, or `*`. Empty, the
    # default, keeps them dark. The edge and the gateway read it, at each call, through
    # `acb_auth.agent_oauth.playbook_allowed`. 🔴 A change on a box is gate
    # `enforcement-flip`.
    playbook_orgs: str = ""

    # ── The mode of a proactive nudge kind (LOOP-9, proactive_loop.md §7.6) ──
    #
    # `proactive_kind_modes` holds `kind=mode` pairs with a comma between
    # pairs, for example `metric_moved=shadow`. A mode is `off`, `shadow` or
    # `on`. A kind with no pair, an unknown mode and a kind that nobody
    # declared are `off`. In `shadow`, the findings of the kind reach no member.
    # `proactive_kind_orgs` lists the organization ids that may run a mode
    # other than `off`, with a comma between ids, and `*` means every one.
    # Empty means none. The one reader is `kind_mode` in `routes/shell/finding_contract.py`.
    # The flip to `on` is the owner's, and a kind that spends credits is
    # always the owner's (CLAUDE.md §3a rule 3).
    # Fence: tests/unit/test_finding_shadow.py.
    proactive_kind_modes: str = ""

    proactive_kind_orgs: str = ""

    # ── The card of a new task that the member edits (projects_ai_chat.md §32) ──
    #
    # `project_edit_card_orgs` lists the organization ids whose chat shows the
    # card of `create_task` as a form that the member edits before Approve, or
    # `*` for each one (EAC-1). Empty means off, and the card is the card of
    # before. The one reader is `acb_skills.task_card.task_edit_card_on`, and
    # it fails closed. The name ends in `_orgs`, so a SIGHUP applies a change
    # with no restart.
    #
    # A value on a box is an `enforcement-flip` (EAC-7): it changes what a card
    # writes. Name the flag and the box in the same message.
    # Fence: tests/unit/test_task_edit_card_answer.py.
    project_edit_card_orgs: str = ""

    # ── The members of a project (WS-64 PJM-1, D-OP-18) ─────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, an email grant or a `group:` grant on a project makes a
    # member, who deletes and moves any task there and changes its statuses.
    # A grant of the role `admin` makes a project admin. Off, a stored role
    # changes nothing. The one reader is
    # `gateway.routes.projects.flags.project_members_allowed`. A SIGHUP reload
    # applies a change (`gateway/flag_reload.py`). A flip is OWNER-GATE
    # (`enforcement-flip`). Fence: tests/unit/test_project_members_r8.py.
    project_members_orgs: str = ""

    # ── The rules of a project (WS-ALN ALN-5a) ──────────────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, each `/project-rules` route answers 404 and no rule
    # row is written. The one reader is
    # `gateway.routes.project_rules.project_rules_allowed`. A SIGHUP reload
    # applies a change (`gateway/flag_reload.py`). Only the owner writes the
    # value. Fence: tests/unit/test_project_rules.py.
    project_rules_orgs: str = ""

    # ── The Projects `decide` org list (DEC-1) ──────────────────────────────
    #
    # `projects_decide_orgs` lists the organization ids that may run a
    # `projects.*` feature (today `projects.align`) in a mode other than
    # `off`, in the grammar of `decide_feature_orgs`. For a `projects.` feature
    # `mode_for` reads it and NOT `decide_feature_orgs`, so a mode change never
    # starts every Projects org at once. Default empty: no organization. A
    # `*_ORGS` field, so it reloads with no restart (`docs/flag_reload.md`).
    # The one reader is `gateway/decide_features.py`.
    #
    # 🔴 OWNER-GATE on a box: a value in the list starts real Router calls,
    # billed to the org (`work_plan.md` §6). Fence:
    # tests/unit/test_decide_seam.py.
    projects_decide_orgs: str = ""

    # ── Deleted work (WS-39 LOG-6, project_management_app.md §3.8a.9) ──────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, `GET /projects/deleted` and `GET /projects/deleted/
    # {kind}/{item_id}` answer 404, and the chat tool says that the feature is
    # off. On, an admin of the org looks up deleted projects and tasks. The one
    # reader is `gateway.routes.projects.change_log.lookup_allowed`. A SIGHUP
    # reload applies a change. The flip is gate `enforcement-flip`. Fence:
    # tests/unit/test_deleted_work_r8.py.
    projects_deleted_lookup_orgs: str = ""

    # ── The Goals of Projects (WS-39 WM-5, task 984) ───────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, a task write or a type write that sends a Goal field
    # gets 422 `goals_off`, and `GET /projects/tasks/{id}` adds no roll-up to
    # a Goal. The one reader is
    # `gateway.routes.projects.core.goals_allowed`. A SIGHUP reload applies a
    # change (`gateway/flag_reload.py`). A flip is OWNER-GATE
    # (`enforcement-flip`). Fence: tests/unit/test_goal_rollup_r8.py.
    projects_goals_orgs: str = ""

    # ── Project history (WS-39 LOG-1, project_management_app.md §3.8a) ─────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, the history route answers 404, the project tree
    # carries no `history` key, so the line and the menu entry do not draw,
    # and the chat tool says that the feature is off. The one reader is
    # `gateway.routes.projects.project_history.history_allowed`. A SIGHUP
    # reload applies a change. The flip is gate `enforcement-flip`. Fence:
    # tests/unit/test_project_history_r8.py.
    projects_history_orgs: str = ""

    # ── The plan of a project (WS-39 EM-2, project_management_app.md §13.10.5)
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, `POST /projects/plan/apply`, `POST /projects/plan/undo`
    # and `GET /projects/nodes/{project_id}/plan` answer 404 with no SQL. The
    # one reader is `acb_common.plan_view_flag.plan_view_on`. A SIGHUP reload
    # applies a change (`gateway/flag_reload.py`). Set it on together with
    # `epic_contract_orgs`, for the same orgs: a milestone has its outcome and
    # its checks only with both. A flip is OWNER-GATE (`enforcement-flip`, EM-10).
    # Fence: tests/unit/test_projects_plan_apply_r8.py.
    projects_plan_view_orgs: str = ""

    # ── The cycles of Projects (WS-39 SP-1, D195) ───────────────────────────
    #
    # The flag `PROJECTS_SPRINTS` of the board, as a per-org list
    # (project_management_app.md §13.2a). A comma list of organization ids,
    # or `*` for each one. Empty means off, the default. Off, each cycle route
    # of `/projects` answers 404 and no cycle row is written. The one reader
    # is `gateway.routes.projects.cycles.sprints_allowed`. A SIGHUP reload
    # applies a change (`gateway/flag_reload.py`). Only the owner writes the
    # value. Fence: tests/unit/test_sprint_store_r8.py.
    projects_sprints_orgs: str = ""

    # ── The templates of Projects (WS-39 TPL-1a, task 18) ──────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, each `/projects/templates` route answers 404 and no
    # template row is written. The one reader is
    # `gateway.routes.projects.templates.templates_allowed`. A SIGHUP reload
    # applies a change (`gateway/flag_reload.py`). Only the owner writes the
    # value. Fence: tests/unit/test_pm_templates_r8.py.
    projects_templates_orgs: str = ""

    # ── Project updates with health (WS-39 LP-1a, project_management_app.md §14.2a)
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, the two update routes answer 404, the two MCP tools
    # say that the feature is off, and the web line does not draw. The one
    # reader is `gateway.routes.projects.updates.updates_allowed`. A SIGHUP
    # reload applies a change. Fence: tests/unit/test_pm_project_updates_r8.py.
    projects_updates_orgs: str = ""

    # AO-2: PROVIDER_ALERT_ORGS lists the org ids whose admins hear when an AI
    # vendor account runs out or runs low: one bell row and one phone push.
    # Set it to the operator org (HathiLabs). Empty sends nothing, the
    # default. `*` is refused, because a customer's admins must never get our
    # vendor alerts. A SIGHUP reload applies a change. Reader:
    # `gateway.provider_alerts.alert_orgs`. Spec: customer_console.md
    # section 6A.17b. Fence: tests/unit/test_provider_alerts.py.
    provider_alert_orgs: str = ""

    # `public_door_orgs` (CRM-FORMS S1, STU-O1, task 1506, 2026-12-02) lists
    # the organization ids whose public doors answer (`/f/{token}` and
    # `/f/{token}/submit`, crm_conversational.md CRM-M10, ai_studio_rows/O1.md),
    # in the grammar of `crm_orgs`, or `*`. Default empty means NO
    # organization: the door checks the list AFTER the token resolves, and
    # an org off the list gets the same flat 404 as a forged token. The one
    # reader is `gateway.public_door.door_allowed`. A `*_ORGS` key, so a
    # SIGHUP reload applies it (`docs/flag_reload.md`). It opens a surface
    # with no sign-in to the internet for the org, so the flip is owner-only.
    # Fences: tests/unit/test_public_door.py, tests/unit/test_flag_reload.py.
    public_door_orgs: str = ""

    # PUSH-ASK (task 4960): PUSH_INTERRUPTS_ORGS lists the org ids whose
    # members get a web push for each bell row of an interrupt kind: an agent
    # question, a decision, an assignment and a mention. It also opens the
    # desktop chat card and the "Turn on" of the account switcher. `*` opens
    # every org. Empty opens none, the default. It reaches a real person, so a
    # production flip is the owner's. Reader:
    # `gateway.push.flags.interrupts_allowed`. A SIGHUP reload applies a
    # change. Spec: calendar_events_reminders.md section 10.5. Fence:
    # tests/unit/test_interrupt_push.py.
    push_interrupts_orgs: str = ""

    # OB-8: PUSH_PROMPT_ORGS lists the org ids whose phone members see the
    # chat sheet that asks them to turn on push. `*` opens every org. Empty
    # opens none. Reader: `gateway.push.flags.prompt_allowed`. Spec:
    # calendar_events_reminders.md section 10.4.
    push_prompt_orgs: str = ""

    # NDG-5 (task 7007): REACH_CARD_PUSH_ORGS lists the org ids whose interrupt
    # cards of My Day send a web push. `*` opens every org. Empty opens none, the
    # default. WEB_PUSH_ENABLED and CALENDAR_REMINDERS must be on too. It reaches a
    # real person, so a flip in production is the owner's, for each org. Reader:
    # `gateway.reach.flags.card_push_allowed`. A SIGHUP reload applies a change.
    # Spec: proactive_reach.md section 19.1. Fence:
    # tests/unit/test_reach_card_push_r8.py.
    reach_card_push_orgs: str = ""

    # `reach_link_orgs` (WS-59 WN-4, task 7155, 2026-12-29) lists the
    # organization ids whose Reach messages link each item, or `*`
    # (`proactive_reach.md` §9.4). Empty, the default, keeps the text of before.
    # Reader: `gateway.reach.flags.links_allowed`. A SIGHUP reload applies a
    # change. It changes what a real person gets, so a flip is OWNER-GATE.
    # Fence: tests/unit/test_reach_open_link.py.
    reach_link_orgs: str = ""

    reach_orgs: str = ""

    # NDG-6 (task 7008): REACH_PAUSE_ORGS lists the org ids whose members can
    # pause Reach, from the chat header, the menu of the Chat row and the chat.
    # `*` opens every org. Empty opens none, the default. A pause only holds
    # messages back. After it, one push says what waits, so a flip in
    # production is the owner's. Reader: `gateway.reach.flags.pause_allowed`.
    # A SIGHUP reload applies a change. Spec: proactive_reach.md section 19.4.
    # Fence: tests/unit/test_reach_pause_r8.py.
    reach_pause_orgs: str = ""

    # WN-2 (task 7153): REACH_SETTINGS_ORGS lists the org ids whose members can
    # change the Reach settings: the channel of each group, the limit, quiet
    # hours, the brief and "hide details". It also turns on the rule that a card
    # seen in My Day sends no WhatsApp interrupt. `*` opens every org. Empty opens
    # none, the default. A stored setting binds after a flip back too. Reader:
    # `gateway.reach.flags.settings_allowed`. A SIGHUP reload applies a change.
    # Spec: proactive_reach.md section 20.4. Fence: test_reach_settings_r8.py.
    reach_settings_orgs: str = ""

    # `salesforce_health_orgs` (DIG-6d, task 5257, email_app_master_plan.md
    # §24.2c) lists the organization ids whose Salesforce store the hourly
    # health check reads, with a comma between ids, or `*`. Empty: off, the
    # default. Off, the job reads no Salesforce row. The job is the one DIG-2
    # job of `gateway.mail_health`, and the one reader is
    # `gateway.mail_health.salesforce_health_orgs`. A SIGHUP reload applies a
    # change. Each Salesforce class is `log` until a canary reads it zero, so
    # it files no task. A flip on a box is gate `enforcement-flip`. Fences:
    # tests/unit/test_salesforce_health_r8.py,
    # tests/unit/test_data_health_coverage.py.
    salesforce_health_orgs: str = ""

    # `salesforce_mirror_orgs` (WS-MIR MIR-1b, task 4706, 2026-12-01) lists
    # the organization ids whose admins may start, read and delete the
    # Salesforce mirror (`crm_connectors.md` §4.8), in the grammar of
    # `crm_orgs`. Default empty means NO organization: each route of the
    # mirror answers 404. A route also needs `api_connections_orgs`. The one
    # reader is `gateway.crm_sync.salesforce_mirror.mirror_allowed`. A
    # `*_ORGS` key, so a SIGHUP reload applies it (`docs/flag_reload.md`).
    # The flip is owner-only: a run reads a third party's records into
    # Metorite and spends the org's Salesforce API calls (`work_plan.md` §6
    # D4). MIR-4 (task 4709): the chat read tools of the copy need it too,
    # beside `api_connections_orgs`, `api_chat_orgs` and
    # `connected_systems_orgs`. So a flip on an org with those three opens
    # the chat read to admins at once (`crm_connectors.md` §8, MIR-Q9).
    # Fences: tests/unit/test_salesforce_mirror_r8.py,
    # tests/unit/test_mirror_chat_tools.py.
    salesforce_mirror_orgs: str = ""

    # SBX-2d (agent_sandbox.md 12.2, the slice SBX-2d, task 3993): the orgs
    # whose capabilities may read an API connection through the sandbox door,
    # `POST /connections/api/{name}/read`. A `*_orgs` list ("" off, "*" all,
    # else org ids), so SIGHUP reloads it (docs/flag_reload.md). When
    # `sandbox_door_orgs` does not hold the org of the capability row, the
    # door answers 401, as for every pair. When this list does not hold it,
    # the door answers 404 for that pair. `api_connections_orgs` alone cannot
    # keep the read dark, because production holds `*`. Its two readers are in
    # `acb_common.api_connections_flag`: `sandbox_door_api_allowed(org)` (the
    # door gate) and `sandbox_door_api_on()` (the body cap). A flip is
    # `enforcement-flip`. Fence: tests/unit/test_sandbox_door_api.py.
    sandbox_door_api_orgs: str = ""

    # SBX-2 (agent_sandbox.md 12.2 decision 4): the hot kill switch of the
    # sandbox door. A `*_orgs` list ("" off, "*" all, else org ids), so SIGHUP
    # reloads it (docs/flag_reload.md). Empty, each request with a capability
    # gets 401 before any read. `*` counts as empty while
    # SELF_SERVE_SIGNUP_ENABLED is on. Its one reader is
    # `acb_auth.sandbox_capabilities.door_orgs`. A flip is `enforcement-flip`.
    sandbox_door_orgs: str = ""

    # SBX-MULTI (agent_sandbox.md §0e, D227 item 6): on the remote
    # backend, a start of a listed org removes the IDLE containers of another
    # listed org that hold the box, then starts. Both orgs must be listed. A
    # `*_orgs` list ("" off, "*" all, else org ids), so SIGHUP reloads it
    # (docs/flag_reload.md). Its one reader is
    # `orchestrator.sandbox_broker.idle_evict_enabled`. A flip on production
    # is the gate `enforcement-flip`. Fence SBX-F21:
    # tests/unit/test_sandbox_remote_backend.py.
    sandbox_idle_evict_orgs: str = ""

    # ── Seamless tools of the one assistant (STL-1, task 4679, D244) ────────
    #
    # `seamless_tools_orgs` lists the organization ids whose chat chooses and
    # loads tool packs with no count of packs and a guard of 128 tools
    # (`one_assistant_context.md` §11), or `*` for each one. Empty means off,
    # and each run counts as before: at most 3 packs and 110 tools. The one
    # reader is `acb_common.seamless_tools_flag.seamless_tools_on`, and it
    # fails closed. Its callers: `acb_skills.tool_packs.seamless_on` (the
    # packs, the loader texts and the stream, where the tool pack flags give a
    # pack) and `skill_projects.writes.card_note` (STL-7). A SIGHUP reload
    # applies a change (docs/flag_reload.md).
    #
    # 🔴 OWNER-ONLY on a box: any value other than empty (`work_plan.md` §6
    # D4). A wider tool list moves what the chat can do and spends model
    # tokens.
    # Fence: tests/unit/test_seamless_tools.py.
    seamless_tools_orgs: str = ""

    # ── Sign-in: a person with no free seat waits (WS-SGN SGN-7, task 6620,
    #    signin_and_joining.md §3.2 and §4.5) ───────────────────────────────
    #
    # A comma list of TENANT organization ids, or `*` for each one. Never a
    # slug. Empty means off, the default. On, a sign-in with no free seat gives
    # the code `seat-waiting`, the person reads the waiting card, and the
    # gateway writes one row that the admins of the org read. Off, that person
    # reads `AccessDenied` as before, and no row is written.
    #
    # It acts on the landing path only, so it does nothing alone. Turn it on
    # with `SIGNIN_LANDING_ENABLED`, or before it. The one reader is `acb_auth.seat_waiting.seat_waiting_allowed`,
    # and only the gateway reads it. A SIGHUP reload applies a change
    # (docs/flag_reload.md). 🔴 OWNER-ONLY on a box: it changes what a real
    # person reads at sign-in. Read the report of §4.8 before the first flip.
    # Fence: tests/unit/test_seat_waiting_r8.py.
    seat_waiting_orgs: str = ""

    # `semantic_model_orgs` (WS-SEM SEM-7, task 3737, 2026-11-18) lists the
    # organization ids whose CRM plan takes the semantic kinds `measure`,
    # `join` and `query`, in the grammar of `crm_orgs`. Default empty means
    # NO organization: a plan keeps an item of these kinds as an unknown
    # kind, no check runs on it, and `org_facts` serves none. The one reader
    # is `gateway.routes.crm.flags`. A `*_ORGS` key, so a SIGHUP reload
    # applies it (`docs/flag_reload.md`). A name in the list spends nothing,
    # so a flip on a box is gate `enforcement-flip`. Fence:
    # tests/unit/test_crm_plan_kinds_semantic.py.
    semantic_model_orgs: str = ""

    # SW-27c1 (agent_coordination.md SW-27, task 3938): the organizations where
    # an outside agent may mark a number of a project sequence `used` or
    # `released` (`mark_number`). The same shape as `agent_access_orgs`: ids
    # with a comma between them, or `*`. Empty, the default, keeps it dark:
    # the edge hides the tool, and the mark route answers 404 for a signed
    # agent. `acb_auth.agent_oauth.sequence_marks_allowed` is the one reader.
    # 🔴 A change on a box is gate `enforcement-flip`.
    sequence_marks_orgs: str = ""

    # ── The setup steps in the chat (onboarding.md OB-5, task 1346) ─────────
    #
    # `setup_chat_orgs` lists the organization ids where `home_read` serves the
    # view `setup`, or `*` for each one. The view names the open setup steps and
    # the page of each. It writes nothing. It also needs `home_tools_orgs`.
    # Empty means off. The one reader is `acb_skills.home_tools.setup_view_on`,
    # and it fails closed. A SIGHUP applies a change at the next call.
    #
    # The owner approves the flip (D218). Fence: tests/unit/test_home_tools.py.
    setup_chat_orgs: str = ""

    # ── The company setup list (personalization.md §18.15, SH-12, task 7114) ─
    #
    # `setup_health_orgs` lists the organization ids whose admins read the list
    # of what the company has not set up, and snooze an item for the company, or
    # `*` for each one. Empty means off: `GET` and `PUT /shell/setup/company`
    # answer 404. The one reader is `gateway.setup_company.setup_health_on`. A
    # SIGHUP applies a change at the next call.
    #
    # The owner approves the flip (D218). Fence: tests/unit/test_setup_company.py.
    setup_health_orgs: str = ""

    # ── Similar tasks (WS-SF SF-2, task 4308, software_factory.md §3.2) ─────
    #
    # SIMILAR_TASKS_ORGS: a comma list of organization ids, or `*` for each
    # one. Empty means off, the default. On, `GET /projects/search/similar`
    # answers the tasks most like a text or a task: the same capture source,
    # the SF-1 vector and the plain-text search, inside the member's
    # visibility. Off, the route answers 404 with no SQL and no embed call.
    # The flag gates the route, not the read. The vector half also needs
    # TASK_VECTORS_ORGS. The one reader is
    # `gateway.routes.projects.flags.similar_tasks_allowed`. A SIGHUP reload
    # applies a change (`gateway/flag_reload.py`). A flip on a box is gate
    # `enforcement-flip`. Fences: tests/unit/test_similar_tasks.py and
    # tests/unit/test_similar_tasks_r8.py.
    similar_tasks_orgs: str = ""

    # ── Dynamic sub-agents of the one assistant (WS-67 OA-9b, D117) ─────────
    #
    # `spawn_subagents_orgs` lists the organization ids whose main assistant
    # holds `spawn_subagents`, or `*` for each one. Empty means off. The one
    # reader is `acb_skills.subagent_contract.spawn_subagents_on`, and it fails
    # closed. A child only reads, but it runs model calls at the org's cost.
    #
    # 🔴 OWNER-ONLY on a box: any value other than empty (`work_plan.md` §6
    # D4). The dev-phase window does not open it.
    # Fence: tests/unit/test_spawn_subagents.py.
    spawn_subagents_orgs: str = ""

    # ── Retire the specialist assistants (RSA-2, one_assistant_context.md §10.8) ──
    #
    # `specialists_retired_orgs` lists the organization ids, or `*` for each
    # one, whose chat runs with no specialist of `tool_packs.RETIRED_OWNERS`
    # in a pack-turn run: CRM, Email, Projects and WhatsApp, `task-manager`
    # and `apis-config`. It also turns
    # on the four CRM set-up packs for an org that has `crm-records` (RSA-2a),
    # and `/agent/run` and `/agent/run/async` then refuse those six (RSA-3).
    # Empty means off, the default, and each tool list and persona is then byte for byte as before. The one
    # reader is `acb_skills.tool_packs.specialists_retired_on`, and it fails
    # closed. It reads the setting on each call, so a SIGHUP reload applies a
    # change (docs/flag_reload.md).
    #
    # 🔴 OWNER-ONLY on a box: any value other than empty (`work_plan.md` §6
    # D4). The owner reads the evals of §10.6 for each org before a flip.
    # Fence: tests/unit/test_specialists_retired.py.
    specialists_retired_orgs: str = ""

    # ── A nested "filters" object in a spreadsheet source (task 6390) ──────
    #
    # `spreadsheet_nested_filters_orgs` lists the organization ids, or `*` for
    # each one, whose `make_document` format "spreadsheet" lifts a "filters"
    # object of a "crm" or "tasks" source into the source. Gemini sends
    # {"type": "crm", "module": "deals", "filters": {"owner": "me"}}, and the
    # export refuses the key "filters". A key that the source already names
    # wins. Empty means off, the default, and the spec is then byte for byte
    # as before. Aroh turns it on in deploy/gcp/env/app.env.template. The one
    # reader is `acb_skills.spreadsheets.nested_filters_on`, and it fails
    # closed. A SIGHUP reload applies a change (docs/flag_reload.md). It calls
    # no model and spends nothing.
    # Fence: tests/unit/test_spreadsheet_nested_filters.py.
    spreadsheet_nested_filters_orgs: str = ""

    # ── The status-set guard in chat (WS-42 PST-4, projects_settings.md §7.1) ──
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, the chat tools `create_status`, `update_status` and
    # `delete_status` refuse to change a status set that the project shares,
    # unless the member says so, and they send a `slot` and never a raw
    # `position`. The one reader is `gateway.routes.projects.admin.
    # status_set_guard_allowed`. It returns `guard_on` on the status-set read,
    # and the tools read that. A SIGHUP reload applies a change. A flip is
    # OWNER-GATE (`enforcement-flip`).
    # Fence: tests/unit/test_projects_status_chat.py.
    status_set_guard_orgs: str = ""

    # Task 6836: STT_LIFECYCLE_ORGS lists the org ids whose meetings ask the
    # Console before they spend on speech-to-text. `*` lists every org. Empty,
    # the default, asks nothing. On, a recording needs a clear yes, and the
    # live captions of the browser and of the meeting bot stop only on a clear
    # "closed". Reader:
    # `gateway.routes.notes.stt_gate.lifecycle_gate_on`. A SIGHUP reload applies
    # a change (docs/flag_reload.md). A flip is OWNER-GATE (`enforcement-flip`).
    # Fence: tests/unit/test_notes_stt_gate_r8.py. Spec: customer_console.md
    # §6A.10d.
    stt_lifecycle_orgs: str = ""

    # STU BRAIN-9a (task 6542): STUDIO_APP_EXPORTS_ORGS lists the org ids where
    # a Studio app reads the records that another Studio app exports
    # (`app:<package uuid>.<object>.list` and `.get`), as the member who uses
    # it. `*` opens every org. Empty, the default, opens none: the catalog
    # holds no export, and the door answers `not_in_catalog`. Reader:
    # `acb_auth.agent_oauth.studio_exports_allowed`, for the gateway (through
    # `routes.studio.flags.app_exports_allowed`) and the agent edge. A SIGHUP reload applies
    # a change (docs/flag_reload.md). The OWNER approves the flip. An app that
    # declares such a read saves no record for a member who is not its owner,
    # unless the other app allows a copy (BRAIN-9c, `viewer.core_app`). Fences: tests/unit/test_studio_exports.py
    # and its R8 half. Spec: ai_studio_rows/BRAIN-9.md.
    studio_app_exports_orgs: str = ""

    # WS-STU BRAIN-1 (task 6533): STUDIO_APP_INDEX_ORGS lists the org ids where
    # each chat turn of Mira holds the index of the Studio apps that the member
    # can open, and where the package list shows the installed apps. `*` opens
    # every org. Empty opens none, and then no turn runs the read. Reader:
    # `acb_common.studio_flags.app_index_on`. The read also needs STUDIO_ORGS
    # and the pack `studio-more`, and its installed half needs
    # PACKAGE_HOST_ORGS. A SIGHUP reload applies a change (docs/flag_reload.md).
    # A flip in production is the gate `enforcement-flip`. Spec:
    # ai_studio_rows/BRAIN-1.md.
    studio_app_index_orgs: str = ""

    # SHARE-1a (task 6550): STUDIO_APP_ROLES_ORGS lists the org ids where a
    # Studio app gives a member the roles of its install. The owner maps
    # members and groups to roles (`/studio/packages/{id}/install/roles`), and
    # a role that writes opens the direct create, update and delete of the
    # action door, and the upload of a file (SHARE-1f). The package read then
    # answers `can`, the verbs of the member for each object. `*` opens every
    # org. Empty opens none: each member who does not own the app only reads
    # it, and both routes answer 404. Reader:
    # `acb_common.studio_flags.app_roles_on`. A SIGHUP reload applies a change
    # (docs/flag_reload.md). A flip in production is the gate
    # `enforcement-flip`. Spec: ai_studio_rows/SHARE-1a.md.
    studio_app_roles_orgs: str = ""

    # WS-STU F10b-3: STUDIO_APP_SKILL_VIEWER_ORGS lists the org ids where the
    # skill of an installed Studio app loads in the chat of a member who does
    # not own the app. The member must see an approved org install of the
    # app. The pack then reads only: the chat holds studio_record_list and no
    # write tool of the app. `*` opens every org. Empty opens none, and no
    # turn reads the skill of an install. Reader:
    # `gateway.routes.studio.flags.app_skill_viewer_allowed`. The read also
    # needs STUDIO_APP_SKILLS_ORGS, PACKAGE_HOST_ORGS, STUDIO_ORGS and the
    # tool pack switches. A member of another team writes the skill text, so
    # this flag stays apart from STUDIO_APP_SKILLS_ORGS. A SIGHUP reload
    # applies a change (docs/flag_reload.md). A flip in production is the
    # gate `enforcement-flip`. Spec: ai_studio_rows/F10.md, F10b-3.
    studio_app_skill_viewer_orgs: str = ""

    # WS-STU F10b-1: STUDIO_APP_SKILLS_ORGS lists the org ids where the skill
    # of a live Studio app loads in the chat of the member who owns the app.
    # A turn that names the app gets the pack of its skill and the record
    # tools that it needs. `*` opens every org. Empty opens none, and no turn
    # reads an app skill. Reader:
    # `gateway.routes.studio.flags.app_skills_allowed`. The read also needs
    # STUDIO_ORGS and the tool pack switches. A SIGHUP reload applies a
    # change (docs/flag_reload.md). A flip in production is the gate
    # `enforcement-flip`. The flip also needs APP_REQUESTS_ORGS and
    # AGENT_ACCESS_ENABLED. With either off, the Studio filter drops
    # studio_record_create. Then each of the five create-only templates
    # (expense_claims, hiring, purchase_requests, spares, support_desk) fails
    # with tool_absent and gives no pack. Spec: ai_studio_rows/F10.md, F10b-1.
    studio_app_skills_orgs: str = ""

    # STU-ART (task 6523): STUDIO_ART_ORGS lists the org ids where the graphics
    # of a Studio app are made, uploaded and deleted. Each make buys one
    # picture. `*` opens every org. Empty opens none: the asset routes answer
    # 404, and a save may not add the `assets` key. Reader:
    # `gateway.routes.studio.flags.art_allowed`, which also needs STUDIO_ORGS.
    # A SIGHUP reload applies a change (docs/flag_reload.md). A flip in
    # production is the gate `enforcement-flip`. Spec: ai_studio.md section 14,
    # Group ART.
    studio_art_orgs: str = ""

    # WS-STU BRAIN-3 (task 6535): STUDIO_CHAT_RENDER_ORGS lists the org ids
    # where Mira makes the PDF of one Studio record from the chat, after one
    # approval card. `*` opens every org. Empty opens none: the action door
    # answers 403 approval_required to `ask=1` of a render, and the tool
    # refuses `pdf_field`. It also needs STUDIO_DOCUMENTS_ORGS and
    # APP_REQUESTS_ORGS. Reader: `acb_common.studio_flags.chat_render_on`. A
    # SIGHUP reload applies a change (docs/flag_reload.md). A flip in
    # production is the gate `enforcement-flip`. Spec: ai_studio_rows/BRAIN-3.md.
    studio_chat_render_orgs: str = ""

    # TOF-1a: STUDIO_CHAT_TOOLS_ORGS lists the org ids where the Studio
    # action catalog serves one `tool:<name>` row for each chat tool of the
    # CRM, Email, Projects and Calendar packs. `*` opens every org. Empty
    # opens none, and the catalog then has no such row. TOF-1b: it also gates
    # the skill load. For an org that it leaves out, each skill with a
    # `tool:` action fails to load with `chat_tools_off`. Reader:
    # `gateway.routes.studio.flags.chat_tools_allowed`. A SIGHUP reload
    # applies a change (docs/flag_reload.md). A flip in production is the
    # gate `enforcement-flip`. Spec: ai_studio.md section 14 TOF-1a, TOF-1b.
    studio_chat_tools_orgs: str = ""

    # STU-CE-4a (task 5044): STUDIO_CODE_APPROVAL_ORGS lists the org ids where
    # the owner may ask, and another holder of studio:publish may approve, a
    # version whose files are all module files (`modules/<name>/<file>`). The
    # approve must carry the `files_sha256` of the review read. `*` opens
    # every org. Empty opens none, and such a version keeps the 409
    # SCREEN_REVIEW_WAITS. No module runs after the approval either. Reader:
    # `gateway.routes.studio.flags.code_approval_allowed`. A SIGHUP reload
    # applies a change (docs/flag_reload.md). A flip in production is the
    # gate `enforcement-flip`. Spec: ai_studio_rows/CE-4.md, CE-4a.
    studio_code_approval_orgs: str = ""

    # STU-CF-R2 (task 5548), dark by STU-LAND (task 5554):
    # STUDIO_CODE_FIRST_ORGS lists the org ids where Mira builds code first.
    # There the `studio-code` pack follows `studio` and has the Studio
    # surface, so each Studio turn of a code writer holds the code tools, and
    # a file save of a draft shows no card (owner Q5, 2026-12-07). `*` opens
    # every org. Empty opens none: the pack is on only by a line of the pack list,
    # and each file save shows its card, as before. The code right still
    # gates each save. Reader: `acb_common.studio_flags.code_first_on`. A
    # SIGHUP reload applies a change (docs/flag_reload.md). A flip in
    # production is the gate `enforcement-flip`. Spec: ai_studio.md section
    # 6.3. This flag alone also puts the `purpose` of an installed app into
    # its nav entry, with the store build flag off. A flip back to off does
    # not remove the purposes that installs wrote.
    studio_code_first_orgs: str = ""

    # Task 5540, D258: STUDIO_CODE_OPEN_ORGS lists the org ids where each
    # member who holds feature:studio writes code in Studio, until an admin
    # restricts code to named people in Studio settings. The pause switch
    # still stops all code. `*` opens every org. Empty opens none, and the
    # code right is as before: the list decides, and an empty list is
    # nobody. Reader: `gateway.routes.studio.flags.code_open_allowed`, which
    # also needs STUDIO_ORGS. A SIGHUP reload applies a change
    # (docs/flag_reload.md). A flip in production is the gate
    # `enforcement-flip`. Spec: ai_studio_rows/J7.md.
    studio_code_open_orgs: str = ""

    # STU-L1b (task 4877): STUDIO_CODE_SCREENS_ORGS lists the org ids where a
    # viewer reads the screen files of an approved installed version
    # (`GET /studio/packages/{id}/screen`), and where the approve of a version
    # of screen and module files opens. That approve also needs
    # STUDIO_CODE_APPROVAL_ORGS and the `files_sha256` of the review read.
    # `*` opens every org. Empty opens none: the route answers 404, and a
    # version with a screen file keeps the 409 SCREEN_REVIEW_WAITS. The client
    # cell also needs NEXT_PUBLIC_STUDIO_CODE_SCREENS. Reader:
    # `gateway.routes.studio.flags.code_screens_allowed`. A SIGHUP reload
    # applies a change (docs/flag_reload.md). A flip in production is the
    # gate `enforcement-flip`. Spec: ai_studio_rows/L1.md, L1b.
    studio_code_screens_orgs: str = ""

    # STU-I1a: STUDIO_CONNECTION_GATE_ORGS lists the org ids where the
    # `connections` of a Studio manifest bind. A missing connection then makes
    # the install `needs_setup`, and the action door refuses each action with
    # 409 `needs_connection`. `*` opens every org. Empty opens none, and
    # `connections` then changes nothing, as before I1a. Reader:
    # `acb_common.studio_flags.connection_gate_on`. A SIGHUP reload applies a
    # change (docs/flag_reload.md). A flip in production is the gate
    # `enforcement-flip`, after the pre-check of ai_studio.md section 14 I1a.
    studio_connection_gate_orgs: str = ""

    # STU-CONN-1 (task 7421): STUDIO_CONNECTION_READS_ORGS lists the org ids
    # where an INSTALLED Studio app reads a class A `mcp:` action live. The
    # read uses the org account that an admin approved for the version, and
    # the credential never reaches the app. `*` opens every org. Empty opens
    # none, and the door then answers `source_not_open` for each `mcp:` action
    # of a published app, as before CONN-1. It is not STUDIO_LIVE_PREVIEW_ORGS,
    # which opens the preview of a draft only. Reader:
    # `acb_common.studio_flags.connection_reads_on`. A SIGHUP reload applies a
    # change (docs/flag_reload.md). acb-agent-edge reads it too, for one part of
    # the topic `studio-app`, from its own env file. A flip in production is the
    # gate `enforcement-flip`. Spec: ai_studio_rows/CONN-1.md and CONN-2.md.
    # CONN-3 (task 7440): with API_CONNECTIONS_ORGS too, it opens the reads of
    # an "Add API" connection (`studio_flags.api_reads_on`).
    studio_connection_reads_orgs: str = ""

    # STU-REL-R4a (task 3385): STUDIO_CORE_NAMES_ORGS lists the org ids where
    # the Studio action door names a relation to a CRM record (`crm.lead`,
    # `crm.contact`, `crm.company`, `crm.deal`, and the alias `crm.account`).
    # The door reads the title through the open reader of the CRM, as the
    # caller, after its own session closes. `*` opens every org. Empty opens
    # none, and the answer of the door is the same as before REL-R4a. Reader:
    # `gateway.routes.studio.flags.core_names_allowed`, which also needs
    # STUDIO_ORGS. A SIGHUP reload applies a change (docs/flag_reload.md). A
    # flip in production is the gate `enforcement-flip`. Spec:
    # ai_studio_rows/REL-R4a.md.
    studio_core_names_orgs: str = ""

    # STU BRAIN-8a (task 6541): STUDIO_CORE_READS_ORGS lists the org ids where
    # a Studio app reads CRM records and project tasks (`crm.<op>` and
    # `projects.<op>`), as the member who uses it. `*` opens every org. Empty,
    # the default, opens none, and the catalog and the door answer as before.
    # The door also needs STUDIO_DOOR_OPS_ORGS. Reader:
    # `gateway.routes.studio.flags.core_reads_allowed`. A SIGHUP reload applies
    # a change (docs/flag_reload.md). The OWNER approves the flip. An app
    # that declares one saves no record for a member who is not its owner
    # (owner answer of 2026-12-23, `studio_manifest.outside_reads`).
    # Fences: tests/unit/test_studio_core_reads.py and its R8 half.
    studio_core_reads_orgs: str = ""

    # STU BRAIN-8c (task 6612): STUDIO_CORE_WRITES_ORGS lists the org ids where
    # a Studio app asks to change a CRM deal or to add a project task
    # (`crm.update_deal`, `projects.create_task`), as the member who uses it.
    # The member approves a card each time. `*` opens every org. Empty, the
    # default, opens none, and the catalog and the door answer as before. Its
    # reader also needs STUDIO_CORE_READS_ORGS, STUDIO_DOOR_OPS_ORGS and
    # APP_REQUESTS_ORGS. Reader: `gateway.routes.studio.flags.core_writes_allowed`.
    # A SIGHUP reload applies a change (docs/flag_reload.md). The OWNER approves
    # the flip, and reads the accepted risk of ai_studio_rows/BRAIN-8c.md first.
    # Fences: tests/unit/test_studio_core_writes.py and its R8 half.
    studio_core_writes_orgs: str = ""

    # STU-MCP S3a (task 6507): STUDIO_DATA_HANDOVER_ORGS lists the org ids where
    # the owner of a Studio app may back up its records and files, and where an
    # outside agent of that owner reads the records with `studio_export_data`.
    # `*` opens every org. Empty opens none: the edge hides the tool, and each
    # backup route answers 404. Reader: `acb_auth.agent_oauth.studio_handover_allowed`,
    # which also needs STUDIO_MCP_PUBLISH_ORGS. A SIGHUP reload applies a
    # change. A flip in production is the gate `enforcement-flip` and OWNER-ONLY:
    # the records of an app then leave Metorite. Spec: ai_studio.md section 6.9.
    studio_data_handover_orgs: str = ""

    # STU-MCP S3b (task 6508): STUDIO_DATA_MIGRATE_ORGS lists the org ids where
    # the owner of a Studio app, or an outside agent of that owner, stages records
    # with `studio_import_data`, migrates the data of the app, and puts the app back
    # to a backup with `studio_restore_data`. `*` opens every org. Empty opens none:
    # the edge hides both tools, and the import and the restore routes answer 404. Reader: `acb_auth.agent_oauth.studio_migrate_allowed`, which also needs
    # STUDIO_DATA_HANDOVER_ORGS. A SIGHUP reload applies a change. A flip in
    # production is the gate `enforcement-flip` and OWNER-ONLY.
    # Spec: ai_studio.md section 6.9.
    studio_data_migrate_orgs: str = ""

    # STU-D13c: STUDIO_DOCUMENTS_ORGS lists the org ids where the Studio action
    # door runs the render of one record into a PDF in its `file` field
    # (`object:<name>.render`). `*` opens every org. Empty opens none, and the
    # door answers `source_not_open` for each render. Reader:
    # `gateway.routes.studio.flags.documents_allowed`. A SIGHUP reload applies
    # a change (docs/flag_reload.md). A flip in production is the gate
    # `enforcement-flip`. Spec: ai_studio_rows/D13c.md.
    studio_documents_orgs: str = ""

    # STU-B2b-2b: STUDIO_DOOR_OPS_ORGS lists the org ids where the Studio
    # action door runs a class A door op (`<app>.<op>`) of another app, as the
    # caller. `*` opens every org. Empty opens none. Reader:
    # `gateway.routes.studio.flags.door_ops_allowed`. A SIGHUP reload applies
    # a change (docs/flag_reload.md). A flip in production is the gate
    # `enforcement-flip`. Spec: ai_studio.md section 14 B2b-2.
    studio_door_ops_orgs: str = ""

    # SHARE-2a (task 6585): STUDIO_FIELD_SENSITIVITY_ORGS lists the org ids
    # where a publish may give a field a new `sensitivity`, or a grant a new
    # `reveal`. `*` opens every org. Empty opens none, and such a publish is
    # refused. A stored level binds with the flag on or off. DO NOT open it
    # before SHARE-2c-1 and SHARE-2c-2a to 2d are on each box: older code
    # gives a value to the chat and the search, or titles a card with it.
    # It depends on STUDIO_APP_ROLES_ORGS: with no roles, no grant gives a value
    # to a person, and Mira says nothing of a level (`sensitive_words_on`).
    # Reader: `acb_common.studio_flags.field_sensitivity_on`. A SIGHUP reload
    # applies a change (docs/flag_reload.md). A flip in production is the gate
    # `enforcement-flip`. Spec: ai_studio_rows/SHARE-2.md.
    studio_field_sensitivity_orgs: str = ""

    # STU-FILE (task 5770): STUDIO_FILE_UPLOAD_ORGS lists the org ids where a
    # member uploads a file to a `file` field of a Studio record
    # (POST /studio/packages/{id}/objects/{name}/files). A member who does not
    # own the app also needs a role of STUDIO_APP_ROLES_ORGS that writes the
    # object. `*` opens every org.
    # Empty opens none, and the route answers 404 with no session and no body
    # read. The route also needs the object store: with OBJECT_STORE_ENABLED
    # off it answers 503 `files_off`. Reader:
    # `gateway.routes.studio.flags.file_upload_allowed`, which also needs
    # STUDIO_ORGS. A SIGHUP reload applies a change (docs/flag_reload.md). A
    # flip in production is the gate `enforcement-flip`, after MT-1g-2 (the
    # bucket) and the sweep of removed files (task 5773). Spec:
    # ai_studio_rows/STU-FILE.md.
    studio_file_upload_orgs: str = ""

    # STU-ONE-3: STUDIO_FOLDER_ORGS lists the org ids where the owner of a
    # Studio draft reads and saves it as a folder (GET and PUT
    # /studio/packages/{id}/tree). `*` opens every org. Empty opens none, and
    # both routes answer 404. Reader: `acb_auth.agent_oauth.studio_folder_allowed`,
    # which also needs STUDIO_ORGS. `gateway.routes.studio.flags.folder_allowed`
    # calls it, and STU-ONE-5 adds the two check routes, the create route and
    # the three Studio tools of the MCP edge. A SIGHUP reload applies a change
    # (docs/flag_reload.md). A flip in production is the gate
    # `enforcement-flip`. Spec: ai_studio.md section 6.5.
    studio_folder_orgs: str = ""

    # STU-UX-1 (task 5592), dark by STU-LAND (task 5554):
    # STUDIO_INSTALL_WORDS_ORGS lists the org ids where the install card of
    # Mira says the terms of an app in six plain rows, as the install dialog
    # of NEXT_PUBLIC_STUDIO_INSTALL_WORDS does. `*` opens every org. Empty
    # opens none: the card lists the raw terms, as before. The approve card
    # does not change. Reader: `acb_common.studio_flags.install_words_on`. A
    # SIGHUP reload applies a change (docs/flag_reload.md). A flip in
    # production is the gate `enforcement-flip`. Spec: ai_studio.md section
    # 14 J6.
    studio_install_words_orgs: str = ""

    # STU-CAP-2 slice B1 (task 7360): STUDIO_LARGE_PUSH_ORGS lists the org ids
    # where an outside agent may check and push a whole Studio app as one zip,
    # through a one-time upload link of the MCP edge. Slice B2: `studio_pull`
    # gives the app as one zip there too. `*` opens every org. Empty opens none:
    # the three tools take no zip, and `POST` and `GET /files/studio-app` answer
    # 404. Reader: `acb_auth.agent_oauth.studio_large_push_allowed`, which also
    # needs STUDIO_MCP_PUBLISH_ORGS. A SIGHUP reload applies a change to the
    # gateway, and the edge takes a restart (`scripts/flag_flip.py`). A flip in
    # production is the gate `enforcement-flip` and OWNER-ONLY. Spec:
    # ai_studio.md section 6.9.
    studio_large_push_orgs: str = ""

    # STU-I11a: STUDIO_LIVE_PREVIEW_ORGS lists the org ids where a preview of
    # the Studio action door reads a class A `mcp:` action live. The read
    # calls the MCP server of the org once, through the pinned client, and
    # caches the cut answer for 60 s. `*` opens every org. Empty opens none,
    # and the door then answers `source_not_open` for each `mcp:` action, as
    # before I11a. Reader: `acb_common.studio_flags.live_preview_on`. A
    # SIGHUP reload applies a change (docs/flag_reload.md). A flip in
    # production is the gate `enforcement-flip`. Spec: ai_studio.md section
    # 14 I11a.
    studio_live_preview_orgs: str = ""

    # STU-B4a: STUDIO_LOGIC_ORGS lists the org ids where the Studio action
    # door runs a first-party logic module (`logic:<name>`). `*` opens every
    # org. Empty opens none. Reader: `gateway.routes.studio.flags.
    # logic_allowed`. A SIGHUP reload applies a change (docs/flag_reload.md).
    # A flip in production is the gate `enforcement-flip`. Spec: ai_studio.md
    # section 14 B4a.
    studio_logic_orgs: str = ""

    # STU-LOGO (task 5588), dark by STU-LAND (task 5554): STUDIO_LOGO_ORGS
    # lists the org ids where the logo of a Studio app is made or uploaded.
    # Each make buys one picture. `*` opens every org. Empty opens none: the
    # logo routes answer 404, and the run drops the `studio-logo` pack and its
    # tool. The shell read says `studio_logo: false`, so the IDE bar shows no
    # logo menu. Reader: `gateway.routes.studio.flags.logo_allowed`, which also
    # needs STUDIO_ORGS. A SIGHUP reload applies a change
    # (docs/flag_reload.md). A flip in production is the gate
    # `enforcement-flip`. Spec: ai_studio.md section 14, Group LOGO.
    studio_logo_orgs: str = ""

    # STU-MCP S1 (task 6505): STUDIO_MCP_PUBLISH_ORGS lists the org ids where an
    # outside agent (a member's own coding agent on the MCP edge) may publish a
    # Studio app of that member with `studio_publish`. `*` opens every org.
    # Empty opens none: the edge hides the tool, and POST
    # /studio/packages/{id}/versions answers 404 to an outside agent. A person is
    # never behind it. Reader: `acb_auth.agent_oauth.studio_publish_allowed`, which
    # also needs STUDIO_FOLDER_ORGS and STUDIO_ORGS. A SIGHUP reload applies a
    # change. A flip in production is the gate `enforcement-flip` and OWNER-ONLY:
    # an agent then changes an app that other members use. Spec: ai_studio.md
    # section 6.9.
    studio_mcp_publish_orgs: str = ""

    # STU-CE-4b (task 5045): STUDIO_MODULE_ACTIONS_ORGS lists the org ids where
    # `GET /studio/actions?modules=true` lists one `module:<package>.<name>`
    # row for each module of an approved version that reaches the member.
    # `*` opens every org. Empty opens none, and the answer is empty. The
    # default answer never holds such a row, and nothing runs one. Reader:
    # `gateway.routes.studio.flags.module_actions_allowed`. A SIGHUP reload
    # applies a change (docs/flag_reload.md). A flip in production is the
    # gate `enforcement-flip`. Spec: ai_studio_rows/CE-4.md, CE-4b.
    studio_module_actions_orgs: str = ""

    # STU-C2c: STUDIO_NUM_F8_ORGS lists the org ids where a number filter of
    # the Studio object query adds a float8 test on `studio_record_hot.
    # v_num_f8`, so the app role can use its index (`numeric` comparisons are
    # not LEAKPROOF). `*` opens every org. Empty opens none, and the SQL is
    # then the same as before. The query honours it for an org only after the
    # backfill (`scripts/backfill_studio_num_f8.py`) ends, so the records are
    # right at every step.
    # Reader: `acb_common.studio_flags.num_f8_allowed`. A SIGHUP reload
    # applies a change (docs/flag_reload.md). Spec: ai_studio.md section 14 C2c.
    studio_num_f8_orgs: str = ""

    # STU-B1: STUDIO_ORGS lists the org ids that may read the AI Studio
    # action catalog (GET /studio/actions). `*` opens every org. Empty opens
    # none. Reader: `gateway.routes.studio.flags.studio_allowed`. Spec:
    # ai_studio.md section 3.2.
    studio_orgs: str = ""

    # STU-E3-2a: STUDIO_PRESS_ORGS lists the org ids where the Studio action
    # door checks a form submit against its view and emits
    # `studio.form.submitted` after the commit. The view id comes signed in a
    # v2 direct proof. `*` opens every org. Empty opens none, and the door
    # ignores the view id. Reader: `gateway.routes.studio.flags.press_allowed`,
    # which also needs STUDIO_ORGS. A run also needs WORKFLOW_UNATTENDED_ORGS.
    # A SIGHUP reload applies a change (docs/flag_reload.md). A flip in
    # production is the gate `enforcement-flip`. Spec: ai_studio_rows/E3.md.
    studio_press_orgs: str = ""

    # WS-STU BRAIN-2 (task 6534): STUDIO_RECORD_SUMS_ORGS lists the org ids
    # where the chat tool studio_record_list also counts, sums and groups the
    # records of a Studio app, and opens one record. `*` opens every org. Empty
    # opens none, and a call with a new argument reads nothing. Reader:
    # `acb_common.studio_flags.record_sums_on`. The tool also needs STUDIO_ORGS
    # and the pack `studio-more`. BRAIN-2b: the action door reads it too, and a
    # declared list then answers a sum. A SIGHUP reload applies a change
    # (docs/flag_reload.md). A flip in production is the gate
    # `enforcement-flip`. Spec: ai_studio_rows/BRAIN-2.md and BRAIN-2b.md.
    studio_record_sums_orgs: str = ""

    # STU-J10: STUDIO_RESIDENCY_ORGS lists the org ids whose health data
    # stays in India. `*` opens every org. Empty opens none (no change for
    # any org). It only adds refusals: a listed org's health app may use a
    # store or a vendor only when `acb_common.studio_residency` records the
    # region as India. NO CALLER READS IT YET: the guard `require_path` is not
    # wired into any send path, so flipping it changes nothing today.
    # Reader: `acb_common.studio_residency.residency_on`.
    # The flip is the owner's (`enforcement-flip`). Spec: ai_studio.md J10.
    studio_residency_orgs: str = ""

    # G17 routes (task 5293): STUDIO_REVISIONS_ORGS lists the org ids where
    # the owner of a Studio draft reads its save history and reverts to a
    # revision (GET .../revisions, GET .../revisions/{seq} and POST
    # .../revisions/{seq}/revert). `*` opens every org. Empty opens none, and
    # each of the three routes answers 404. Reader:
    # `gateway.routes.studio.flags.revisions_allowed`, which also needs
    # STUDIO_ORGS. A SIGHUP reload applies a change (docs/flag_reload.md). A
    # flip in production is the gate `enforcement-flip`. Spec:
    # ai_studio_rows/G17.md.
    studio_revisions_orgs: str = ""

    # STU-B6c-3b: STUDIO_RUN_AS_CONSENT_ORGS lists the org ids where a member
    # reads the installs that name them in `run_as` (GET
    # /studio/run-as/consent), and gets the run-as rows of the Studio needs
    # source. `*` opens every org. Empty opens none. It also needs STUDIO_ORGS
    # and PACKAGE_HOST_ORGS. Reader:
    # `gateway.routes.studio.flags.run_as_consent_allowed`. A SIGHUP reload
    # applies a change (docs/flag_reload.md). A flip in production is the gate
    # `enforcement-flip`. Spec: ai_studio_rows/B6c-3.md.
    studio_run_as_consent_orgs: str = ""

    # STU-L1e (task 6191): STUDIO_SCREEN_CLICK_WRITES_ORGS lists the org ids
    # where a real click on Save in a custom screen stores a create or an
    # update at once, with no card. A delete still asks. `*` opens every org.
    # Empty opens none, and each screen write draws the card of L1c. It also
    # needs STUDIO_ORGS. Reader:
    # `gateway.routes.studio.flags.screen_click_writes_allowed`, for the shell
    # fact `studio_screen_click_writes` and for the `click` key of the action
    # door. A SIGHUP reload applies a change (docs/flag_reload.md). A flip in
    # production is the gate `enforcement-flip`. Spec: ai_studio_rows/L1.md L1e.
    studio_screen_click_writes_orgs: str = ""

    # BRAIN-6 (task 6539): STUDIO_SEARCH_DEFAULT_ORGS lists the org ids where
    # company search also reads an app whose manifest has no `shell.search` key:
    # its first 3 objects with a text field and a declared read. An empty list in
    # the manifest still says no. `*` opens every org. Empty opens none, and the
    # search answers as before. It also needs STUDIO_SEARCH_ORGS and
    # STUDIO_FIELD_SENSITIVITY_ORGS. Reader:
    # `gateway.routes.studio.flags.search_default_allowed`. A SIGHUP reload
    # applies a change (docs/flag_reload.md). A flip in production is the gate
    # `enforcement-flip`. Spec: ai_studio_rows/BRAIN-6.md.
    studio_search_default_orgs: str = ""

    # BRAIN-10a (task 6771): STUDIO_SEARCH_MEANING_ORGS lists the org ids where
    # a publish may opt an object in to the search by meaning (`search` of an
    # object). The text of each named field then goes to the vendor of the
    # embeddings. `*` opens every org. Empty opens none, and a publish with the
    # key is refused. It also needs STUDIO_ORGS, STUDIO_SEARCH_ORGS and
    # STUDIO_FIELD_SENSITIVITY_ORGS. Reader:
    # `acb_common.studio_flags.search_meaning_on`. A SIGHUP reload applies a
    # change (docs/flag_reload.md). A flip in production is the gate
    # `enforcement-flip`. Spec: ai_studio_rows/BRAIN-10.md.
    studio_search_meaning_orgs: str = ""

    # STU-C5a: STUDIO_SEARCH_ORGS lists the org ids where company search reads
    # the objects that an app names in `shell.search`, for the packages that the
    # member owns or has installed. `*` opens every org. Empty opens none, and
    # the source then runs no query. Reader:
    # `gateway.routes.studio.flags.search_allowed`. A SIGHUP reload applies a
    # change (docs/flag_reload.md). Spec: ai_studio.md section 14 C5.
    studio_search_orgs: str = ""

    # STU-CF-1a (task 5543): STUDIO_SELF_INSTALL_ORGS lists the org ids where
    # the owner of a Studio package, with studio:publish, approves their own
    # `auto` or `pending` version in the org install. The install must carry
    # the version and the `files_sha256` of the consent read. A tool version
    # takes no self move, and a code version still needs
    # STUDIO_CODE_APPROVAL_ORGS and STUDIO_CODE_SCREENS_ORGS. An agent or a
    # sandbox call is refused. `*` opens every org. Empty opens none, and the
    # org install asks another holder for the approval, as before. Reader:
    # `gateway.routes.studio.flags.self_install_allowed`. A SIGHUP reload
    # applies a change (docs/flag_reload.md). A flip in production is the
    # gate `enforcement-flip`. Spec: package_host.md section 6.2, PKG-Q10.
    studio_self_install_orgs: str = ""

    # SHARE-1c-5 (task 7316): STUDIO_SHARED_TEXT_ASK_ORGS lists the org ids
    # where a chat run that holds text of an app or a skill of another member
    # shows a card before a Studio write. `*` opens every org. Empty opens
    # none, and each tool acts as it did before. Each decision asks
    # the flag, and a flip is complete for each run that starts after it.
    # Reader: `acb_common.studio_flags.shared_text_ask_on`. A SIGHUP
    # reload applies a change (docs/flag_reload.md). A flip in production is
    # the gate `enforcement-flip`. The owner sees pictures of the cards first.
    # Spec: ai_studio_rows/SHARE-1c-5.md.
    studio_shared_text_ask_orgs: str = ""

    # TOF-1d: STUDIO_SKILL_OFFER_ORGS lists the org ids where the chat draws
    # the card "Save this as a skill?" after a finished turn (STU-F6a). `*`
    # opens every org. Empty opens none: the chat draws no card and reads no
    # catalog for it. Reader: `gateway.routes.studio.flags.skill_offer_allowed`.
    # `GET /auth/me/shell` serves it as `skill_offer`, and it also needs
    # STUDIO_ORGS. A SIGHUP reload applies a change (docs/flag_reload.md). A
    # flip in production is the gate `enforcement-flip`, after the owner
    # preview. Spec: ai_studio.md section 14 TOF-1d.
    studio_skill_offer_orgs: str = ""

    # TOF-3a F12b: STUDIO_SKILL_REPAIR_ORGS lists the org ids where a chat run
    # that loaded a saved skill writes one row of the run in the store of
    # skill runs, and a test run writes one row for each test that
    # failed with a fault of the skill. F12c adds the repair routes behind it.
    # `*` opens every org. Empty opens none: no writer writes a row. Reader:
    # `gateway.routes.studio.flags.skill_repair_allowed`, and each writer also
    # needs STUDIO_ORGS. A SIGHUP reload applies a change (docs/flag_reload.md).
    # A flip is OWNER-ONLY, because a repair spends credits. Spec:
    # ai_studio_rows/F12.md.
    studio_skill_repair_orgs: str = ""

    # TOF-3b F4b: STUDIO_SKILL_TESTS_ORGS lists the org ids where a member may
    # run the tests of a skill (`POST /studio/skills/{id}/tests/run`). Each
    # test is a real model turn in a dry run, so it SPENDS CREDITS. `*` opens
    # every org. Empty opens none, and the route answers 404. Reader:
    # `gateway.routes.studio.flags.skill_tests_allowed`. A SIGHUP reload
    # applies a change (docs/flag_reload.md). A flip is OWNER-ONLY, because it
    # spends credits. Spec: ai_studio_rows/F4.md.
    studio_skill_tests_orgs: str = ""

    # STU-E9c-1: STUDIO_TIMER_BELL_ORGS lists the org ids where the shell bell
    # names a Studio record whose timer ends soon, to the member that the
    # person field of the timer names. `*` opens every org. Empty opens none:
    # the needs source `studio_timers` reads `absent` and sends no SQL.
    # Reader: `gateway.routes.studio.flags.timer_bell_allowed`, and it also
    # needs STUDIO_ORGS. A SIGHUP reload applies a change (docs/flag_reload.md).
    # A flip in production is the gate `enforcement-flip`, after the owner
    # preview. Spec: ai_studio_rows/E9c.md.
    studio_timer_bell_orgs: str = ""

    # ── The data tools of a sub-agent (WS-DATA DATA-3b-1, task 5416) ────────
    #
    # `subagent_data_tools_orgs` lists the organization ids, or `*` for each
    # one, whose spawn job may name `data_query`. Empty means off, the default.
    # The worker then attaches `data_query` with the parent's org, member and
    # folded check. It also needs DATASETS_ORGS and SPAWN_SUBAGENTS_ORGS. No
    # value opens `data_fetch` to a sub-agent. The one reader is
    # `gateway.datasets.store.subagent_data_tools_allowed`, and a SIGHUP reload
    # applies a change (`docs/flag_reload.md`).
    #
    # 🔴 OWNER-ONLY on a box: any value other than empty (`work_plan.md` §6
    # D4). It moves which tools a sub-agent holds.
    # Fences: tests/unit/test_spawn_api_tools.py,
    # tests/unit/test_data_query_r8.py (R8), tests/unit/test_flag_reload.py.
    subagent_data_tools_orgs: str = ""

    # ── Task vectors (WS-SF SF-1, task 4307, software_factory.md §3.1) ──────
    #
    # TASK_VECTORS_ORGS: a comma list of organization ids, or `*` for each one.
    # Empty means off, the default. On, a create, an edit or a move of a task
    # enqueues one `task.embed` job, and the job keeps one vector of the title
    # and the description of each open Bug or Ticket task in `pm_task_vectors`.
    # The daily prune removes a row 90 days after its task closed. Off, no job,
    # no SQL and no embed call. The one reader is
    # `gateway.routes.projects.flags.task_vectors_allowed`. A SIGHUP reload
    # applies a change (`gateway/flag_reload.py`). A flip on a box is gate
    # `enforcement-flip`. Fences: tests/unit/test_task_vectors.py and
    # tests/unit/test_task_vectors_r8.py.
    task_vectors_orgs: str = ""

    # ── Team channel policies (WS-47 FO-43b, task 5512) ─────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, the three routes of
    # `routes/admin/team_channel_policy.py` answer 404 before any other check.
    # The flag gates the routes only. The gate of a group write reads a stored
    # policy whatever the flag says, so a flag change never frees a bound
    # group. The one reader is `gateway.team_channels.flags.team_channels_allowed`,
    # and it takes the org of the session. A SIGHUP reload applies a change
    # (`docs/flag_reload.md`). Only the owner approves the flip (D-CHT-6), and
    # it is gate `enforcement-flip`. Spec: `whatsapp_assistant_channel.md`
    # §19.3 FO-43b. Fences: tests/unit/test_team_channel_policy_r8.py,
    # tests/unit/test_flag_reload.py.
    team_channels_orgs: str = ""

    # ── Connect WhatsApp from the app (D272, TC-WA-1, task 4485) ────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, and with TEAM_CHATS_ORGS on too, an admin of the org may
    # connect the company's WhatsApp number from the page Team chats, and the
    # door `/internal/team-chats/*` takes the messages of the org's linked
    # groups. Off, the door answers a signed 404 and changes nothing. The one
    # reader is `gateway.team_channels.flags.team_chats_connect_allowed`, and
    # it takes the org of the session or of the signed header. A SIGHUP reload
    # applies a change (`docs/flag_reload.md`). Only the owner flips it
    # (`work_plan.md` §6 D4). Fences: tests/unit/test_wa_connect_r8.py,
    # tests/unit/test_flag_reload.py.
    team_chats_connect_orgs: str = ""

    # ── The morning push of the groups (TC-9d, task 6328) ───────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, and with TEAM_CHATS_ORGS and WEB_PUSH_ENABLED on too, a
    # member who reads a group gets one push on a working morning, with the
    # counts of yesterday. It holds no text and no name. The one reader is
    # `gateway.team_channels.flags.team_chats_day_push_allowed`. A SIGHUP
    # reload applies a change (`docs/flag_reload.md`). Only the owner flips it,
    # because it reaches a real person (`work_plan.md` §6 D4). Fences:
    # tests/unit/test_team_chats_day_push_r8.py, tests/unit/test_flag_reload.py.
    team_chats_day_push_orgs: str = ""

    # ── The photos and the files of a linked group (FILES-1a, task 6748) ────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, and with TEAM_CHATS_ORGS and TEAM_CHATS_CONNECT_ORGS on
    # too, the gateway asks the link service for each photo and file of a
    # linked group, and keeps it. Off, no file is asked for, and the door of
    # the files answers a signed 404. The one reader is
    # `gateway.team_channels.flags.team_chats_files_allowed`. A SIGHUP reload
    # applies a change (`docs/flag_reload.md`). Only the owner flips it
    # (`work_plan.md` §6 D4). Never `*` while OBJECT_STORE_ENABLED is off,
    # because the bytes then go to Postgres. Fences:
    # tests/unit/test_team_chats_files_r8.py, tests/unit/test_flag_reload.py.
    team_chats_files_orgs: str = ""

    # ── Team chats off for one company (TC-L8, task 6174) ───────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty closes no
    # org, the default. An org on this list has no Team chats and no Connect
    # WhatsApp, also when TEAM_CHATS_ORGS is `*`. The data stays. The one
    # reader is `gateway.team_channels.flags.team_chats_allowed`. A SIGHUP
    # reload applies a change (`docs/flag_reload.md`). Only the owner takes an
    # org OFF this list, because that opens the history again (`work_plan.md`
    # §6 D4). An `--add` closes, so it needs no answer. Fences:
    # tests/unit/test_team_chats_off_orgs.py, tests/unit/test_flag_reload.py.
    team_chats_off_orgs: str = ""

    # ── Team chats (D271, TC-2a, task 6036) ─────────────────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, the org may keep the messages of a work group, and a
    # named person may read and search them (`team_chats.md`). Off, each route
    # and each chat tool of team chats is closed. The one reader is
    # `gateway.team_channels.flags.team_chats_allowed`, and it takes the org
    # of the session. A SIGHUP reload applies a change
    # (`docs/flag_reload.md`). Only the owner flips it (`work_plan.md` §6 D4),
    # because it stores the words of real people and a model reads them.
    # Fences: tests/unit/test_team_chats_r8.py, tests/unit/test_flag_reload.py.
    team_chats_orgs: str = ""

    # ── Mira answers in a linked group (FO-71b, task 6168) ──────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, and with TEAM_CHATS_ORGS and TEAM_CHATS_CONNECT_ORGS on
    # too, the gateway notes who tagged Mira in a linked WhatsApp group, and
    # Mira may answer there. Off, no tag is stored. It needs no
    # TEAM_CHANNELS_ORGS. The one reader is
    # `gateway.team_channels.flags.team_chats_reply_allowed`. A SIGHUP reload
    # applies a change (`docs/flag_reload.md`). Only the owner flips it
    # (`work_plan.md` §6 D4), because an answer reaches real people. Fences:
    # tests/unit/test_wac_group_tag.py, tests/unit/test_flag_reload.py.
    team_chats_reply_orgs: str = ""

    # ── The voice notes of a linked group (TC-8b, task 6464) ────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, and with TEAM_CHATS_ORGS and TEAM_CHATS_CONNECT_ORGS on
    # too, the gateway asks the link service for the audio of a voice note of
    # a linked group, and a speech service turns it into text. The org pays.
    # Off, no audio is asked for and the door of the audio answers a signed
    # 404. The one reader is
    # `gateway.team_channels.flags.team_chats_voice_allowed`. A SIGHUP reload
    # applies a change (`docs/flag_reload.md`). Only the owner flips it
    # (`work_plan.md` §6 D4). Fences: tests/unit/test_team_chats_voice_r8.py,
    # tests/unit/test_flag_reload.py.
    team_chats_voice_orgs: str = ""

    # ── The teams of Projects (WS-39 T-1, task 2532) ────────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, `GET /projects/teams` answers 404, and so does a read
    # of `/projects` that sends a `team` value. The one reader is
    # `gateway.routes.projects.team_scope.teams_allowed`. A SIGHUP reload
    # applies a change (`gateway/flag_reload.py`). Only the owner writes the
    # value. Fence: tests/unit/test_teams_read_model_r8.py.
    teams_orgs: str = ""

    # ── One Today rule (my_day_command_centre.md §9.2, WS-MDC CC-2) ─────────
    #
    # `today_rule_orgs` lists the organization ids where the Today chip of My
    # work and its count read the one Today predicate, or `*` for each one.
    # Empty means off, and the chip and its count keep the old rule. The read
    # (`GET /projects/my/today?with_tasks=true`) answers with the flag off. A
    # mark or a clear of today's focus answers 403 `today_focus_off`
    # (`personal.check_focus_on`) until the flag holds the org. The one reader is
    # `gateway.routes.projects.today_rule.today_rule_allowed`, and it fails
    # closed. The name ends in `_orgs`, so a SIGHUP applies a change with no
    # restart (`docs/flag_reload.md`).
    #
    # 🔴 OWNER-ONLY on a box: any value other than empty is gate
    # `enforcement-flip` (`work_plan.md` §6 D4).
    # Fence: tests/unit/test_today_rule_r8.py.
    today_rule_orgs: str = ""

    tool_failure_log_orgs: str = ""

    tool_packs_orgs: str = ""

    # ── Tool search of the one assistant (WS-67 TS-2a, D222) ────────────────
    #
    # `tool_search_orgs` lists the organization ids whose chat holds
    # `find_tools`, or `*` for each one. Empty means off, and the run is then
    # byte-identical to a run with no search. The one reader is
    # `acb_skills.tool_packs.tool_search_on`, and it fails closed. It acts
    # only where the tool pack flags give a pack. A SIGHUP reload applies a
    # change (docs/flag_reload.md).
    #
    # 🔴 OWNER-ONLY on a box: any value other than empty (`work_plan.md` §6
    # D4). The dev-phase window does not open it, because a found tool moves
    # what the chat can do and spends model tokens.
    # Fence: tests/unit/test_tool_search_off.py.
    tool_search_orgs: str = ""

    # ── The per-turn budget of a read tool (HRD-5, chat_failure_modes.md B5) ─
    #
    # TOOL_TURN_BUDGET_ORGS: a comma list of organization ids, or `*`. Empty:
    # off, the default, and each run is as before. On, the next call to a read
    # tool in a turn does not run after 6 empty or refused answers from that
    # tool. Its answer is "Stop. You tried: ..." and tells the chat to ask the
    # member one question. A write tool is never counted or stopped. The one
    # reader is `orchestrator.tool_turn_budget.tool_turn_budget_on`. A SIGHUP
    # reload applies a change (`gateway/flag_reload.py`). It calls no model.
    # Fence: tests/unit/test_tool_turn_budget.py.
    tool_turn_budget_orgs: str = ""

    # ── The stored triage verdict (WS-SF SF-3b, task 4384) ─────────────────
    #
    # TRIAGE_VERDICT_ORGS: a comma list of organization ids, or `*` for each
    # one. Empty means off, the default. On, a capture of an intake item and an
    # edit of its text enqueue one `align.triage` job. The job stores one
    # verdict row in `pm_alignment_findings` (software_factory.md §3.3b). Off,
    # no SQL, no job and no model call. The model mode comes from
    # `projects_decide_orgs`. The one reader is
    # `gateway.routes.projects.flags.triage_verdict_allowed`. A SIGHUP reload
    # applies a change (`gateway/flag_reload.py`). A flip is OWNER-ONLY,
    # because the job spends credits. Fences:
    # tests/unit/test_alignment_findings.py and
    # tests/unit/test_alignment_findings_r8.py.
    triage_verdict_orgs: str = ""

    # ── Aroh Usage: which modules a member uses (USG-2, task 7035,
    #    operator_usage_analytics.md §5.1 and §8) ────────────────────────────
    #
    # A comma list of TENANT organization ids, or `*` for each one. Never a
    # slug. Empty means off, the default. On, the app shell records the module
    # on the screen once a minute (`usage_minute`), and one job for each hour
    # writes the daily totals (`usage_day`). The capture and the job both need
    # JOB_QUEUE, because no prune runs without it. The rows hold ids, counts and keys of a closed list, and no tenant text. Off,
    # no statement runs, and `POST /usage/presence` answers `{"on": false}`.
    # The retention runs with the flag on and off. The one reader is
    # `gateway.usage_presence.presence_allowed`, and only the gateway reads it.
    # A SIGHUP reload applies a change (docs/flag_reload.md). 🔴 OWNER-ONLY on a
    # box: it records named people, so the notice of §9 comes first. Task 7039
    # is the dated flip task.
    # Fences: tests/unit/test_usage_presence.py, tests/unit/test_usage_totals_r8.py.
    usage_presence_orgs: str = ""

    # ── Aroh Usage: the push to the Customer Console (USG-3, task 7036,
    #    operator_usage_analytics.md §5.3 and §8) ───────────────────────────
    #
    # A comma list of TENANT organization ids, or `*` for each one. Never a
    # slug. Empty means off, the default. On, one job for each hour sends the
    # daily totals of each person that changed to the Customer Console, on the
    # deployment key of the box. The box must hold CUSTOMER_CONSOLE_URL and
    # CUSTOMER_CONSOLE_DEPLOYMENT_KEY, and it needs JOB_QUEUE. The rows hold
    # counts and keys of a closed list, and each one names a person by address.
    # Off, no totals go. ⚠️ The forget of a purged person goes with the flag on
    # and off, because the Console holds the rows until then. The one reader is
    # `gateway.usage_push.push_allowed`, and only the gateway reads it. A SIGHUP
    # reload applies a change (docs/flag_reload.md). 🔴 OWNER-ONLY on a box: it
    # moves named people to another plane. Task 7039 is the dated flip task.
    # Fences: tests/unit/test_usage_push.py, tests/unit/test_usage_push_r8.py.
    usage_push_orgs: str = ""

    # ── The off switch of the user tools (SBX-6a, agent_sandbox.md §12.7) ──
    #
    # A DENY list: the organization ids whose `tools` target is off, or `*`
    # for each one. Empty, the default, disables nothing. It opens nothing:
    # the tools target still needs `tools:<org>` in MAF_CODING_SCOPE. Both
    # sides compare in lower case. Listed, `build_tool` and `run_tool` refuse
    # each new step, and the reaper stops an idle tools container. A running
    # step finishes. The one reader is
    # `orchestrator.sandbox_broker.tools_enabled`. A SIGHUP reload applies a
    # change (`docs/flag_reload.md`). 🔴 A change on a box is gate
    # `enforcement-flip`. Fences: tests/unit/test_sandbox_scope_all_orgs.py,
    # tests/unit/test_sandbox_broker_tools.py and tests/unit/test_flag_reload.py.
    user_tool_disabled_orgs: str = ""

    # ── The inline build of a user tool (SBX-20b, agent_sandbox.md §12.8) ──
    #
    # USER_TOOL_INLINE_ORGS: a comma list of organization ids, or `*` for
    # each one. Empty, the default, is off. On for an org, a `no_match`
    # answer of `find_tools` tells the chat to call `build_tool` now. The
    # build then shows no card in a session with no mark, takes the image
    # packages only, and writes a failure row when it fails. It opens
    # nothing alone: `build_tool_open` and `sandbox_broker.tools_enabled`
    # still decide. The one reader is `acb_skills.user_tool_build.inline_on`,
    # and it reads the bound tenant only. A SIGHUP reload applies a change
    # (`docs/flag_reload.md`). 🔴 A change on a box is gate
    # `enforcement-flip`, and it must not turn on before SBX-21 merges.
    # 🔴 It also must not turn on before the owner decides call O4 (task 3981):
    # the card is skipped when the session has no mark, but a web page or an MCP
    # result frames its text and does not mark the session. So an injected
    # page can steer an inline build with no card.
    # Fences: tests/unit/test_user_tool_inline_build.py and
    # tests/unit/test_flag_reload.py.
    user_tool_inline_orgs: str = ""

    # ── The share switch of the user tools (SBX-6b, agent_sandbox.md §12.7) ──
    #
    # An ALLOW list: the organization ids whose members may run a stored tool
    # of another member, or `*` for each one. Empty, the default, opens no
    # org, and then only the owner runs a tool. While
    # SELF_SERVE_SIGNUP_ENABLED is true, a `*` entry reads as off, and only
    # an explicit org entry opens an org. On, a member runs the version that
    # their own private install (the repair pin) or the widest install that
    # reaches them gives, when that version is approved. The one reader is
    # `gateway.studio.packages_store.tool_share_open`. A SIGHUP reload
    # applies a change (`docs/flag_reload.md`). 🔴 A flip is OWNER-ONLY,
    # gate SBX-G7. Fences: tests/unit/test_user_tool_review_r8.py and
    # tests/unit/test_flag_reload.py.
    user_tool_share_orgs: str = ""

    # ── Agents: the wait share in the program strip (WS-MCP AMR-16, task 4299,
    #    software_factory.md §5.1) ───────────────────────────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, the summary read and the tree read of the Agents map
    # (`detail=summary`, `detail=tree`) add `wait_share`: the share of the run
    # time of today (UTC) that waited on an ask to a person. Off, the key is
    # not in the answer. The read still needs AGENTS_VIEW_ORGS, AGENT_MAP_ORGS
    # and AGENT_LENSES_ORGS. The one reader is
    # `gateway.wait_share_flag.wait_share_allowed`. A SIGHUP reload applies a
    # change. A flip is OWNER-GATE (`enforcement-flip`).
    # Fence: tests/unit/test_agent_map_wait_share_r8.py.
    wait_share_orgs: str = ""

    # ── What waits on you, in the chat (WS-AP AP-10b, task 2227) ────────────
    #
    # `waiting_chat_orgs` lists the organization ids where `home_read` serves the
    # view `waiting`, or `*` for each one. The view reads `GET /shell/waiting` as
    # the member and writes nothing. It also needs `home_tools_orgs`, and the
    # route needs `waiting_orgs`. Empty means off. The one reader is
    # `acb_skills.home_tools.waiting_view_on`, and it fails closed. A SIGHUP
    # applies a change at the next call.
    #
    # The owner approves the flip (D218). Fence: tests/unit/test_home_tools.py.
    waiting_chat_orgs: str = ""

    # ── Waiting: what waits on you (WS-AP AP-1a) ────────────────────────────
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. Off, `GET /shell/waiting` and `GET /shell/waiting/count`
    # answer 404. The one reader is
    # `gateway.routes.shell.waiting.waiting_allowed`. A SIGHUP reload applies
    # a change. A flip is OWNER-GATE (`enforcement-flip`).
    # Fence: tests/unit/test_waiting_seam_r8.py.
    waiting_orgs: str = ""

    # ── Web research (WS-WEB, D148, `web_research.md` §3.2 and §11) ─────────
    #
    # `web_research_orgs` lists the organization ids whose `fetch_page` reads
    # an HTML page with the local reader (Trafilatura, WEB-2), or `*` for each
    # one. Empty means off, and then `fetch_page` reads as WEB-1 did. The one
    # reader is `acb_skills.web_tools.web_research_on`, and it fails closed.
    # The tool reads it on each call. Any value on a box is a dark flag flip
    # (`work_plan.md` §6 D4).
    # Fence: tests/unit/test_web_readers.py.
    web_research_orgs: str = ""

    whatsapp_assistant_orgs: str = ""

    whatsapp_assistant_writes_orgs: str = ""

    # ── WhatsApp: a photo or a document from a member (FILES-5a, task 6803,
    # whatsapp_assistant_channel.md §20.2) ──
    #
    # WHATSAPP_BOT_FILES_ORGS: a comma list of organization ids, or `*`. Empty
    # is off, the default. On, a linked member of the org sends a photo or a
    # document to the bot number, the gateway keeps it in the folder of that
    # chat, and the run gets `read_attachment` and `analyze_image`. Off, the
    # member gets one plain line and nothing is stored. It needs the org on
    # WHATSAPP_ASSISTANT_ORGS, and WHATSAPP_ASSISTANT_NATIVE_UI. The one reader
    # is `gateway.routes.whatsapp_channel.flags.files_enabled`. A SIGHUP reload
    # applies a change (`gateway/flag_reload.py`). The flip is owner-only, and
    # only the owner flips it: it stores the files of real people and sends
    # them to a model (`work_plan.md` §6 D4). Fences:
    # tests/unit/test_wac_files.py and tests/unit/test_wac_files_r8.py.
    # FILES-5b (task 6804, §20.3): the same flag turns a voice note into text.
    # A speech service gets the audio, and the org pays. No audio stays. Fences:
    # tests/unit/test_wac_voice.py and tests/unit/test_wac_voice_r8.py.
    whatsapp_bot_files_orgs: str = ""

    # ── WhatsApp bots: the org numbers (WS-WB WB-1a, whatsapp_bots.md §8) ──
    #
    # WHATSAPP_BOTS_ORGS: a comma list of organization ids, or `*` for each
    # one. Empty means off, the default. Off, the webhook writes nothing for
    # an org number of the org, logs one line and answers 200. On, it writes
    # one `wa_event` row and the message rows of each event, in one bound
    # transaction. A member number and the bot number never read it. The one
    # reader is `gateway.routes.whatsapp.org_events.bots_enabled`. A SIGHUP
    # reload applies a change (`gateway/flag_reload.py`). Only the owner
    # flips it on production, because after WB-5 it sends to outside people
    # (Q-WB-5, work_plan.md §6 D4). The §3a window does not open it.
    # Fence: tests/unit/test_wa_event_pipeline_r8.py.
    whatsapp_bots_orgs: str = ""

    # ── WhatsApp: a message starts a workflow (WS-WB WB-46a, whatsapp_bots.md
    # §14.3 WB-46) ──
    #
    # WHATSAPP_CHANNEL_EVENTS_ORGS: a comma list of organization ids, or `*`.
    # Empty is off, the default. Off, the hand-over consumer makes no
    # `dispatch_event` call, and the workflow catalog serves no
    # `channel.message` topic, byte for byte as before. On, rule 5a of
    # `routes/whatsapp/org_handover.py` starts each published workflow of
    # the org with the event trigger `whatsapp` / `channel.message`, with
    # four ids and no text. A run that waits at "Wait for a message" goes on
    # with the next message of the same chat. The step is in the editor only
    # for an org on this flag. A run also needs the org on WHATSAPP_BOTS_ORGS
    # and on WORKFLOW_UNATTENDED_ORGS. The one reader is
    # `gateway.routes.whatsapp.org_events.channel_events_enabled`. A SIGHUP
    # reload applies a change (`gateway/flag_reload.py`). The flip is
    # owner-only, and only the owner flips it: the input of an outside person
    # starts a workflow of the org (`work_plan.md` §6 D4). Fence:
    # tests/unit/test_channel_events_r8.py.
    whatsapp_channel_events_orgs: str = ""

    # ── WhatsApp: a forward is not an order (WS-WB WB-45, whatsapp_bots.md
    # §14.3) ──
    #
    # WHATSAPP_FORWARD_GUARD_ORGS: a comma list of organization ids, or `*`.
    # Empty is off, the default. Off, a forwarded message of the bot chat runs
    # as before, byte for byte. On, the run of a forwarded turn gets the text
    # in one `FORWARDED MESSAGE` block of an UntrustedFrame, runs with writes
    # off and with `no_egress`, and settles no act and no CRM ask. The one
    # reader is `gateway.routes.whatsapp_channel.flags.forward_guard_on`. A
    # SIGHUP reload applies a change (`gateway/flag_reload.py`). The flip is
    # owner-only, and only the owner flips it: it moves the trust boundary of
    # a forwarded message (`work_plan.md` §6 D4). Fence:
    # tests/unit/test_wa_forward_path.py.
    whatsapp_forward_guard_orgs: str = ""

    # ── WhatsApp: the read-back of a team group (FO-74, task 5107,
    # front_office_apps.md §2.7, D250) ──
    #
    # WHATSAPP_GROUP_READBACK_ORGS: a comma list of organization ids, or `*`.
    # Empty is off, the default. Off, `whatsapp_channel/readback.py` reads no
    # group message, starts no voice transcription and gives the tag run no
    # window. On, a tag run gets the messages of its own group since the last
    # answer of the bot, and `read_earlier_group_messages` pages back. The one
    # reader is `gateway.routes.whatsapp_channel.flags.group_readback_on`. A
    # SIGHUP reload applies a change (`gateway/flag_reload.py`). The flip is
    # owner-only, and only the owner flips it: it sends group text to a model
    # and spends `tier-stt` credits (`work_plan.md` §6 D4). Fences:
    # tests/unit/test_team_channel_readback.py and
    # tests/unit/test_team_channel_readback_r8.py.
    whatsapp_group_readback_orgs: str = ""

    # ── WhatsApp: a number whose token Meta refuses (WA-C4a, task 664,
    # whatsapp_message_manager.md §12.4.2) ──
    #
    # WHATSAPP_REAUTH_ORGS: a comma list of organization ids, or `*`. Empty is
    # off, the default. On, error 190 on a stored token marks the number
    # `reauth_needed`, and its calls stop until a new token is saved. Off, no
    # number is marked and each path acts as before. A new token clears the
    # mark also when the flag is off, so a flip back leaves no number stuck.
    # The one reader is `gateway.routes.whatsapp.reauth.reauth_enabled`, and
    # only the gateway reads it. A SIGHUP reload applies a change
    # (`gateway/flag_reload.py`). A flip on a box is gate `enforcement-flip`
    # (`work_plan.md` §6 D4). Fences: tests/unit/test_wa_reauth.py and
    # tests/unit/test_wa_reauth_r8.py.
    whatsapp_reauth_orgs: str = ""

    # WN-6 (task 7157): WHATSAPP_TEAM_INVITE_ORGS lists the org ids where an admin
    # can invite the team to link WhatsApp, on the Members tab and from the chat.
    # An invite is one bell row for the member, for 7 days. It sends no mail, no
    # push and no WhatsApp message. `*` opens every org. Empty opens none, the
    # default. The flip is the owner's. Reader: `gateway.routes.whatsapp_channel.
    # flags.team_invite_on`. A SIGHUP reload applies a change. Spec:
    # proactive_reach.md section 20.7. Fence: test_whatsapp_team_r8.py.
    whatsapp_team_invite_orgs: str = ""

    # ── The company number writes to its own team (WN-10, task 7171, D286) ──
    #
    # A comma list of organization ids, or `*` for each one. Empty means off,
    # the default. On, and with TEAM_CHATS_ORGS and TEAM_CHATS_CONNECT_ORGS on
    # too, an admin may turn "Send to the team" on for the linked WhatsApp
    # number of the org. A member who links the phone to that number then gets
    # the nudges there, and can ask the assistant. Off, the gateway sends
    # nothing through the number, and its door answers a signed 404. The one
    # reader is `gateway.team_channels.flags.team_number_allowed`. A SIGHUP
    # reload applies a change (`docs/flag_reload.md`). Only the owner flips it
    # (`work_plan.md` §6 D4), because WhatsApp can block the number. Fences:
    # tests/unit/test_wa_direct.py, tests/unit/test_flag_reload.py.
    whatsapp_team_number_orgs: str = ""

    # FO-62 (workflows_app.md section 16.6, task 4476): the orgs whose workflow
    # step `http.request` calls only a host on the list of the org. An empty
    # list refuses each host, so an admin fills the list before the flip. `*`
    # is every org. While the flag lists any org, a call with no org is refused.
    # Empty, the default, lets a step call any public host. The one reader is
    # `gateway.routes.workflows.core.http_allowlist_on`. A flip is gate
    # `enforcement-flip`, and a SIGHUP reload applies it. Fence:
    # tests/unit/test_workflows_http_allow_list_r8.py.
    workflow_http_allowlist_orgs: str = ""

    # STU-J3c-1 (ai_studio_rows/J3c.md): the orgs where a disable stops a
    # workflow run that is running. The engine starts no new node, and a
    # resume of a paused run of a disabled workflow starts nothing. Empty, the
    # default, keeps the rule before J3c, and there is no `*`. The one reader
    # is `gateway.routes.workflows.stop_flag.stop_on`. A flip is gate
    # `enforcement-flip`, and a SIGHUP reload applies it. Fences:
    # tests/unit/test_workflows_engine.py, test_workflow_stop_r8.py.
    workflow_stop_orgs: str = ""

    # STU-J1-3 (ai_studio.md section 14 J1-3): the orgs where a workflow write
    # needs `feature:studio` on top of `feature:workflows`. A write is a
    # create, a duplicate, an edit, a delete, a Copilot turn or a test run of
    # the draft. `*` is every org. Empty, the default, keeps the rule before
    # J1-3. The one reader is
    # `gateway.routes.workflows.core.author_gate_on`. A flip is gate
    # `enforcement-flip`, and a SIGHUP reload applies it. Fences:
    # tests/unit/test_workflows_author_gate.py, test_workflows_author_gate_r8.py.
    workflow_studio_gate_orgs: str = ""

    # BRAIN-5 (ai_studio_rows/BRAIN-5.md, tasks 6686 and 6687): the orgs where a
    # workflow may write to a Studio app after the yes of its owner. BRAIN-5b
    # opens the write of a run that a record change started, and it needs
    # AUTO_PARK_ORGS, DECISIONS_ORGS, WORKFLOW_UNATTENDED_ORGS and STUDIO_ORGS.
    # BRAIN-5a is the stop limit: one workflow starts at most 20 runs in 60
    # seconds, and 500 in a day, from Studio record events. `*` is every org.
    # Empty, the default, has no write and no limit. The one reader is
    # `gateway.routes.workflows.core.studio_write_on`. A flip is gate
    # `enforcement-flip`, and a SIGHUP reload applies it. Fences:
    # tests/unit/test_workflows_triggers_r8.py, test_crm_events.py,
    # test_studio_workflow_write_r8.py.
    workflow_studio_write_orgs: str = ""

    # H-328 part (b): the orgs whose UNATTENDED workflow runs may start. A
    # schedule tick, a matured wait and the startup sweep act only for an org
    # in this comma list. Empty, the default, means no org, and there is no
    # `*`. The one reader is `gateway.routes.workflows.unattended`. A run can
    # send mail or WhatsApp and spend credits, so a flip is the owner's. Fence:
    # tests/unit/test_workflows_unattended_flag.py.
    workflow_unattended_orgs: str = ""

    # `zoho_books_health_orgs` (DIG-6c, task 5480, email_app_master_plan.md
    # §24.2d) lists the organization ids whose Zoho Books dataset rows the
    # hourly health check reads, with a comma between ids, or `*`. Empty: off,
    # the default. Off, the job reads no dataset row. The job is the one DIG-2
    # job of `gateway.mail_health`, and the one reader is
    # `gateway.mail_health.zoho_books_health_orgs`. A SIGHUP reload applies a
    # change. Each Books class is `log` until a canary reads it zero, so it
    # files no task. A flip on a box is gate `enforcement-flip`. Fences:
    # tests/unit/test_zoho_books_health_r8.py,
    # tests/unit/test_data_health_coverage.py.
    zoho_books_health_orgs: str = ""


#: Task 4086. The flags whose flip stays the owner's in every window
#: (CLAUDE.md §3a rule 3): a flip moves money or credits, reaches a real person
#: or a third party, or changes who may act as whom. `scripts/flag_flip.py`
#: refuses each one without `--owner-approved <answer id>`. A comment above
#: that says owner-only, "only the owner", billed, credits, "pays",
#: "real person", "vendor money", "does not cover" or H-166 puts its flag
#: here. Fence:
#: tests/unit/test_flag_flip.py scans those comments and fails on a flag that
#: is missing here.
#: The names sit in ONE string on purpose. Each "only reader" fence (such as
#: test_headless_turn.py) counts a string constant that equals its flag name,
#: and this list reads no flag.
OWNER_ONLY_FLAGS: frozenset[str] = frozenset("""
    agent_access_orgs
    agent_change_access_orgs
    agent_ready_orgs
    forge_places_orgs
    ai_accounting_tier_orgs
    ai_turn_kind_nowait_orgs
    api_discovery_orgs
    api_reconnect_orgs
    app_home_orgs
    app_owner_root_orgs
    app_requests_orgs
    assistant_chat_summary_orgs
    bc_connector_orgs
    connector_health_orgs
    calendar_multi_account_orgs
    calendar_rsvp_orgs
    calendar_send_invites_orgs
    chat_continue_orgs
    chat_packs_batch_orgs
    chat_paste_frame_orgs
    chat_pin_tool_orgs
    chat_reply_label_orgs
    chat_voice_orgs
    connect_surfaces_orgs
    crm_cutover_orgs
    crm_decide_orgs
    crm_digest_orgs
    crm_form_draft_orgs
    crm_form_kit_orgs
    crm_form_landing_orgs
    crm_form_retry_orgs
    crm_form_studio_orgs
    crm_forms_mail_orgs
    crm_forms_orgs
    crm_mirror_history_orgs
    crm_module_reread_orgs
    crm_note_search_orgs
    decide_feature_modes
    domain_join_orgs
    due_push_orgs
    fleet_playbook_orgs
    foreman_map_orgs
    forge_cli_orgs
    forge_cli_update_orgs
    forge_fix_orgs
    forge_log_orgs
    forge_orgs
    forge_playbook_orgs
    forge_ready_orgs
    forge_steer_orgs
    github_app_orgs
    github_writeback_orgs
    headless_turn_orgs
    held_class_c_orgs
    home_tools_orgs
    image_analysis_orgs
    integration_access_orgs
    link_connector_orgs
    integrations_catalog_orgs
    item_chat_orgs
    maps_route_orgs
    mcp_mail_precedence_orgs
    mcp_oauth_own_client_orgs
    member_usage_orgs
    module_run_orgs
    my_day_decide_orgs
    outlook_all_mail_webhook_orgs
    own_reconnect_orgs
    proactive_kind_modes
    project_members_orgs
    project_rules_orgs
    projects_decide_orgs
    projects_plan_view_orgs
    projects_sprints_orgs
    projects_templates_orgs
    provider_alert_orgs
    public_door_orgs
    push_interrupts_orgs
    reach_card_push_orgs
    reach_link_orgs
    reach_pause_orgs
    reach_settings_orgs
    salesforce_mirror_orgs
    seamless_tools_orgs
    seat_waiting_orgs
    setup_chat_orgs
    setup_health_orgs
    spawn_subagents_orgs
    specialists_retired_orgs
    studio_mcp_publish_orgs
    studio_large_push_orgs
    studio_data_handover_orgs
    studio_data_migrate_orgs
    studio_residency_orgs
    studio_skill_repair_orgs
    studio_skill_tests_orgs
    subagent_data_tools_orgs
    team_channels_orgs
    team_chats_connect_orgs
    team_chats_day_push_orgs
    team_chats_files_orgs
    team_chats_off_orgs
    team_chats_orgs
    team_chats_reply_orgs
    team_chats_voice_orgs
    teams_orgs
    today_rule_orgs
    tool_search_orgs
    triage_verdict_orgs
    usage_presence_orgs
    usage_push_orgs
    user_tool_share_orgs
    waiting_chat_orgs
    whatsapp_assistant_orgs
    whatsapp_assistant_writes_orgs
    whatsapp_bot_files_orgs
    whatsapp_bots_orgs
    whatsapp_channel_events_orgs
    whatsapp_forward_guard_orgs
    whatsapp_group_readback_orgs
    whatsapp_team_invite_orgs
    whatsapp_team_number_orgs
    workflow_unattended_orgs
""".split())  # noqa: SIM905 (one string on purpose, see above)


#: Task 6239. The flags whose reader does NOT take ``*``: it drops the entry,
#: so a ``*`` lists no org. ``scripts/flag_flip.py`` refuses ``*`` for each.
#: The names sit in ONE string, as in OWNER_ONLY_FLAGS, so no "only reader"
#: fence counts them. Fence (R7):
#: tests/unit/test_flag_flip.py::test_each_reader_that_drops_or_gates_star_is_on_its_list.
NO_WILDCARD_FLAGS: frozenset[str] = frozenset("""
    brief_orgs
    provider_alert_orgs
    workflow_stop_orgs
    workflow_unattended_orgs
""".split())  # noqa: SIM905 (one string on purpose)

#: Task 6239. The flags whose reader takes ``*`` only while
#: ``SELF_SERVE_SIGNUP_ENABLED`` is not ``true``. While signup is on, a ``*``
#: reads as empty (off), because a stranger could sign up. ``flag_flip.py``
#: refuses ``*`` for each while the box env has signup on. Same fence.
WILDCARD_OFF_UNDER_SIGNUP: frozenset[str] = frozenset("""
    compute_run_orgs
    sandbox_door_orgs
    user_tool_share_orgs
""".split())  # noqa: SIM905 (one string on purpose)
