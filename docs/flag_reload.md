# Flip a per-org flag with no restart

A flip of a per-org flag reloads the gateway. It does not restart it. A
restart ends the chat runs in flight, and members see "Gateway error 502"
for 10 to 25 s. Every other flag still needs a restart.

The code is `apps/services/gateway/gateway/flag_reload.py`. The fence is
`tests/unit/test_flag_reload.py`.

## The flags that reload

A reload applies only the `*_ORGS` and `*_MODES` fields of `Settings`. These
are the per-org rollout lists, such as `CRM_ORGS`, `TOOL_PACKS_ORGS`,
`AGENT_QUESTIONS_ORGS` and `DECIDE_FEATURE_MODES`. Each reader of them reads
the value again on each call.

`AGENTS_VIEW_ORGS` opens the member view of agents in Projects
(`agents_view.md` §6, AGA-6). Off, `GET /projects/agents/overview` answers
404. Its one reader is
`gateway.routes.projects.agent_summary.agents_view_allowed`. A reload applies
a change. The flip stays OWNER-GATE (`enforcement-flip`).

`AGENT_ACCOUNT_PRIVACY_ORGS` keeps the accounts of a machine for the person of
that machine (`metorite_forge.md` §14.2, FORGE-W10b). For a listed org,
`GET /agent-machines` gives `accounts`, `accounts_at` and the account names of
`last_switch` and `limits` only to the person of the machine. Each other
caller, also a holder of `data:org:read`, gets null for each, and still sees
the machine and its stop state. The `initial` of an account is person-only
with no flag.

`*` lists every org, and the default is empty. Empty means that only the
`initial` is person-only. The route still needs `AGENT_BOX_HEALTH_ORGS`. Its one reader is
`acb_auth.agent_oauth.account_privacy_allowed`, and only the gateway reads it.
A reload applies a change. The flip stays OWNER-GATE (`enforcement-flip`).

`AGENT_ANSWER_ADDRESSEE_ORGS` lets only the addressee answer an agent question
that names a person in `for` (`agent_coordination.md` §5.13.8, SW-121). `*`
lists every org, and the default is empty. It acts only where
`AGENT_QUESTIONS_ORGS` also names the org. Its one reader is
`gateway.routes.projects.filters.answer_addressee_only`. A reload applies a
change. The flip stays OWNER-GATE (`enforcement-flip`).

`AGENT_ANSWER_STAND_INS_ORGS` lets a stand-in, an admin that the addressee
chose, answer an addressed agent question for the addressee
(`agent_coordination.md` §5.13.8, SW-121a). `*` lists every org, and the
default is empty. It acts only where `AGENT_ANSWER_ADDRESSEE_ORGS` also names
the org. Empty means the routes `/projects/answer-stand-ins` answer 404 and
no stand-in answers. Its one reader is
`gateway.routes.projects.filters.answer_stand_ins_on`.

A reload applies a change to `AGENT_ANSWER_STAND_INS_ORGS`. Its flip stays
OWNER-GATE (`enforcement-flip`).

`AGENT_BLOCKER_NUDGE_ORGS` turns on the early nudge of EOS-5
(`agent_coordination.md` §3.3, task 5465). For a listed org, the sweep of
SW-10a sends one bell after 30 minutes of quiet when the task of the run
blocks an open task. Needs attention then lists such a run as a stalled row,
and it sorts the stalled rows by the open tasks they block. `*` lists every
org, and the default is empty. Empty means the sweep and the list do not
change. The sweep also needs `AGENT_RUN_SWEEP_ENABLED`. Its one reader is
`gateway.routes.projects.filters.blocker_nudge_allowed`. A reload applies a
change. The flip stays OWNER-GATE (`enforcement-flip`).

`AGENT_BOX_HEALTH_ORGS` turns on the box heartbeat of SW-77a for each org:
the MCP tool `report_box_health` and its route `POST /agent-box-health`. `*`
lists every org, and the default is empty. Empty means the edge does not list
the tool and the route answers 404. Its one reader is
`acb_auth.agent_oauth.box_health_allowed`. A reload applies a change on the
gateway, and the edge restarts through `scripts/flag_flip.py` (`EDGE_FLAGS`).
The flip stays OWNER-GATE (`enforcement-flip`).

`AGENT_BULK_RELEASE_ORGS` opens the release of a session on the Agents map
(`agent_coordination.md` SW-62 item 4, task 4137). For each listed org,
`POST /projects/agents/sessions/{node_id}/release` releases the open runs of
one session, and the `session=` read of the map says `can_release: true`. `*`
lists every org, and the default is empty. Empty means the route answers 404
and the view shows no button. The route also needs `AGENTS_VIEW_ORGS` and
`AGENT_MAP_ORGS`. Its one reader is
`gateway.routes.projects.agent_summary.agent_bulk_release_allowed`. A reload
applies a change. The flip stays OWNER-GATE (`enforcement-flip`), after the
owner preview.

`AGENT_CHAT_START_ORGS` lets a member start, see and stop a coding agent from
the chat (`metorite_forge.md` §11.5, FORGE-W4). For each listed org, the chat
tools `agent_places`, `start_agent`, `agent_sessions` and `stop_agent` work in
the member's own chat. Each start and each stop shows one card first. `*` lists
every org, and the default is empty. Empty means that no chat holds the tools,
and their pack is hidden. Its one reader is
`acb_common.agent_chat_start_flag.agent_chat_start_on`. Only the gateway reads
it. A reload applies a change. The flip stays OWNER-GATE (`enforcement-flip`).

`AGENT_CLAIM_SCOPE_MODES` sets the scope of an agent claim for each org
(`agent_coordination.md` SW-45). A mode is `off`, `warn` or `refuse`, and the
default is `off`. Its one reader is `acb_auth.agent_oauth.claim_scope_mode`.
The policy store does not read it until SW-46 (`agent_policies.FLAGS_NOT_YET`).
A reload applies a change. The flip stays OWNER-GATE (`enforcement-flip`).

`AGENT_DISPATCH_RECORD_ORGS` turns on the dispatch record of SW-108b-1 for
each org: the MCP tool `dispatch_task` and its route
`POST /projects/agent-runs/{run_id}/dispatches`. `*` lists every org, and the
default is empty. Empty means the edge does not list the tool and the route
answers 404. The route also needs `AGENT_MAP_ORGS`. Its one reader is
`acb_auth.agent_oauth.dispatch_record_allowed`. A reload applies a change on
the gateway, and the edge restarts through `scripts/flag_flip.py`
(`EDGE_FLAGS`). The flip stays OWNER-GATE (`enforcement-flip`).

`AGENT_DOOR_LIMIT_ENABLED` turns it on: the request counts of `/mcp` and of the
pairing poll on the agent edge (EA-7b, `external_agent_access.md` §15). Past a
limit of one source address, `/mcp` answers 429 with `Retry-After` and the poll
answers `slow_down`. A request with a live token does not stay in the count. The
default is off. Its one reader is `acb_auth.agent_oauth.door_limit_enabled`. It
is not a `*_ORGS` or `*_MODES` key, so a reload does NOT apply it. Set it in the
env file of the edge, then restart `acb-agent-edge`. The flip stays OWNER-GATE
(`enforcement-flip`).

`AGENT_ENV_GATE` sets what the import gate of an agent's `agents.py` does
with a process spawn whose `env=` is off the allowlist (task 691,
`box_hardening.md` §5 BH-1). `shadow` is the default. It rewrites only the
wrappers that the auto-sync of the loader wrote. Each other function stays as
it is, and the gate logs `loader.wrapper_would_refuse` with the path, the
function, the line and the reason.

`enforce` upgrades each known shape and turns off each other function. A
module-level spawn that no edit fits then fails the load. It is not a
`*_ORGS` or `*_MODES` key, so set the value in the env file of the gateway and
restart the unit. A flip to `enforce` is the grant `enforcement-flip`, after
the owner has read the shadow lines.

`AGENT_LENSES_ORGS` opens the new Agents view of Projects
(`agent_coordination.md` §5.12, AMR-1). For each listed org, the Agents canvas
draws the Board, Graph and List lenses, and a phone gets one level per screen.
`*` lists every org, and the default is empty. Empty means the canvas draws the
map of SW-103. The view reads the map of SW-102, so it also needs
`AGENTS_VIEW_ORGS` and `AGENT_MAP_ORGS`. Its one reader is
`gateway.agent_lenses_flag.agent_lenses_allowed`, and each shell read asks it.
`GET /auth/me/shell` serves the answer as `agent_lenses`, so a tab shows a
change at its next shell read. AMR-4: the map read asks the same reader on
each call. For a listed org it also answers `detail=summary` and `session=`
(`agent_coordination.md` §3.12.9). A reload applies a change. The flip stays
OWNER-GATE (`enforcement-flip`), after the owner preview.

`AGENT_LIMIT_ALERTS_ORGS` turns on the Claude limit of a machine for each org
(`agent_coordination.md` §3.12.20, LIMIT-1b). For a listed org, the machine
record keeps the `limits` of a report, and `GET /agent-machines` returns them.
A run that matches a limit reads `paused_limit`, and the sweep of SW-10a sends
it no `agent_quiet` nudge. Each incident sends one bell.

`*` lists every org, and the default is empty. Empty means each write sets the
three limit columns to NULL, and each field is absent or null. The route still
needs `AGENT_BOX_HEALTH_ORGS`. Its one reader is
`acb_auth.agent_oauth.limit_alerts_allowed`, and only the gateway reads it. A
reload applies a change. The flip stays OWNER-GATE (`enforcement-flip`).

`AGENT_MACHINE_STATE_ORGS` says which machine is down, resting or not in use
(`agent_coordination.md` §3.12.19, MCAP-6a). For a listed org, the map read
gets `machines` and `GET /agent-machines` gets `states`. A person there may set
a machine to "Not in use". `*` lists every org, and the default is empty. Empty
means that both reads are as before. The machines routes still need
`AGENT_BOX_HEALTH_ORGS`. Its one reader is
`acb_auth.agent_oauth.machine_state_allowed`, and only the gateway reads it. A
reload applies a change. The flip stays OWNER-GATE (`enforcement-flip`).

`AGENT_NOTICES_ORGS` turns on the notice channel of SW-64 for each org
(`agent_coordination.md` §3.11.1). For a listed org, the run's member, the app
lead and an owner or admin may post a steer or a pause through
`POST /projects/agent-runs/{run_id}/notices`. EOS-3 sends the same message to
each run of a target through `POST /projects/agent-notices`. The run's own agent then gets
the unread notices on five tool results. `*` lists every org, and the default
is empty. Empty means the two routes answer 404, and no answer carries `notices`
or `unread_notices`.

The one reader of `AGENT_NOTICES_ORGS` is
`gateway.routes.projects.filters.agent_notices_allowed`, and only the gateway
reads it. A reload applies a change. The flip stays OWNER-GATE
(`enforcement-flip`).

`AGENT_OAUTH_LIMIT_ENABLED` turns it on: the request counts of `/oauth/token`
and `/oauth/revoke` on the agent edge (EA-7a, `external_agent_access.md` §15).
The edge counts each request by its source address, and past a limit it answers
429 with `Retry-After`. The database part of both routes runs in one turn, and
a busy turn answers 503. An empty or unknown value is no boolean, so the edge
does not start. Its one reader is `acb_auth.agent_oauth.oauth_limit_enabled`. It is not a `*_ORGS` or `*_MODES`
key, so a reload does NOT apply it. Set it in the env file of the edge, then
restart `acb-agent-edge`. The flip stays OWNER-GATE (`enforcement-flip`).

`AGENT_PERSON_REVIEW_ORGS` lets a member record a review verdict for each org
(`software_factory.md` §5.3, SF-10c). A signed-in member sends the record to
`POST /projects/agent-runs/{run_id}/jobs`, under an open run of that member.
`*` lists every org, and the default is empty. Empty means a person's call
answers the one 404 before any read. The agent arm does not read it.

The route also needs `AGENT_MAP_ORGS`. Its one reader is
`gateway.routes.projects.agent_summary.agent_person_review_allowed`, and only
the gateway reads it. A reload applies a change. The flip stays OWNER-GATE
(`enforcement-flip`).

`AGENT_QUESTIONS_ORGS` changes who may answer an agent's question
(`external_agent_access.md` §12.8). A reload changes how the flip applies, and
it does not change who may flip it. The flip stays OWNER-GATE
(`enforcement-flip`).

`AGENT_READY_ORGS` turns on Ready on a board card for each org
(`metorite_forge.md` §11.6a, FORGE-W8). For a listed org, a list row gets
`agent_ready` when the newest run of its task completed and the viewer has not
seen that run. `POST /projects/agent-runs/{run_id}/seen` marks a run seen for
the caller. Off, the default, no row gets the key, no Ready statement runs, and
the route answers 404 and writes no row.

`*` lists every org. Its one reader is
`gateway.routes.projects.filters.agent_ready_allowed`, and only the gateway
reads it. A reload applies a change. The flip stays OWNER-GATE
(`enforcement-flip`).

`AGENT_UNUSED_SIGNIN_ORGS` ends the agent sign-ins that nobody uses, for each
org (`external_agent_access.md` §10.10, EA-20, task 7332). A sign-in with no use
for 27 days gets one notice in the bell of its member. A sign-in that was never
used gets it after 4 days. It ends 72 hours later at the earliest, and a use
keeps it. `*` lists every org, and the default is empty.
Off, the sweep opens no session for it, and the source `own_agents` reads
`absent`.

The sweep also needs `AGENT_RUN_SWEEP_ENABLED` and `AGENT_RUNS_ENABLED`. Its one
reader is `acb_auth.agent_oauth.unused_signins_allowed`, and only the gateway
reads it. A reload applies a change. An ended sign-in does not come back when the
flag goes off. A notice counts for 4 days. When you turn the flag off and on
again on the fourth day, a sign-in can end with a notice that the bell did not
show all the time. So leave the flag off for more than 4 days, or do not turn it
off. Run `scripts/agent_signin_report.py` before the flip. The flip
stays OWNER-GATE (`enforcement-flip`).

`AGENT_WRITE_CAP`, `AGENT_WRITE_ROW_CAP` and `AGENT_WRITE_WINDOW_S` set the
write cap of each agent connection (`external_agent_access.md` §9.2, MCP-G20
and MCP-G28a, D209). The cap has two counters. The defaults are 120 write
calls and 5000 changed rows in 600 s. One call of `update_tasks` is 1 call
and 1 row for each item. They are not `*_ORGS` or `*_MODES` keys, so a reload
does NOT apply them. The gateway counts the writes, and the agent edge names
the numbers in each write tool. Set both units to the same values. Then
restart `acb-gateway` and `acb-agent-edge`. A change stays OWNER-GATE
(`enforcement-flip`).

`AGENT_WRITE_FENCE_ORGS` turns on the write fence of SW-16b for each org
(`agent_coordination.md` SW-16b). `*` lists every org, and the default is
empty. On, a signed MCP agent session that holds a task changes only that
task and its subtasks. It comments only on their direct parents. Other task
writes get 403 `outside_write_fence`. Its one reader is
`gateway.routes.projects.write_fence.fence_on`. A reload applies a change.
The flip stays OWNER-GATE (`enforcement-flip`).

`AGENT_WRITE_MOVE_ROWS` (MCP-G28e, task 4124, default off) makes the row
counter of that cap bind on a bulk move. On, `POST /projects/tasks/move` costs
one row for each distinct task of its body, and its preview costs no row. It is
not a `*_ORGS` or `*_MODES` key, so a reload does NOT apply it. Restart
`acb-gateway`. It tightens a live cap, so a flip stays OWNER-GATE
(`enforcement-flip`).

`AI_ACCOUNTING_TIER_ORGS` sends a question about the books to `tier-powerful`
(`ai_tier_routing.md` §4.3b, task 7226). For each listed org, a turn that holds a
Business Central or Tally tool and asks for its figures starts on
`tier-powerful`. Each other turn keeps its tier. `AI_TIER_ROUTING` must also cover
the agent. Without it, this flag does nothing. `*` lists every org, and the default
is empty. Its one reader is
`acb_skills.tier_policy.accounting_tier_on`. Each run asks it at its start, so a
reload applies to the next run. Only the owner flips it, because it raises the
cost of such a turn.

`AI_TURN_KIND_NOWAIT_ORGS` stops the turn-kind wait of a delegated run
(`ai_tier_routing.md` §4.3, task 3592). For each listed org, a delegated run
asks no turn-kind question. It starts at once on the `chat` kind, and it does
not wait up to 3 s. A `plan`, `analysis` or `code` task then keeps the
agent's own tier. `*` lists every org, and the default is empty. Its one
reader is `acb_skills.tier_policy.turn_kind_nowait_on`. Each delegated run asks
it at its start, so a reload applies to the next run. A flip stays OWNER-GATE
(`enforcement-flip`).

`API_CHAT_ORGS` gives the chat of an org the shared API tools
(`api_connections.md` §2.4 and §4.2, API-4): `api_find_operations`,
`api_describe_operation` and `api_read`. The attach needs this flag AND
`API_CONNECTIONS_ORGS`. `*` lists every org, and the default is empty. Empty
attaches no API tool and no brief line. Its one reader is
`acb_common.api_connections_flag.api_chat_allowed`.

A reload applies a change, and each tool call reads both flags again. The flip
stays OWNER-GATE (`enforcement-flip`).

The org also needs `CONNECTED_SYSTEMS_ORGS`. The "Connected systems" block is
the only text that names a connection to the model, and the executor shows it
only for an org of that flag (`executor._connected_systems_block`). Without
it the attach adds no tool and logs `api.no_brief_block`.

`API_CONNECTIONS_ORGS` turns on the API connections of an org
(`api_connections.md` §4, D-API-8): the call routes, the connect flow and the
console. `*` lists every org, and the default is empty. Empty gives no org an
API connection. Its one reader is
`acb_common.api_connections_flag.api_connections_allowed`. A reload applies a
change.

Production holds `*` (owner, 2026-12-01). So the chat tools of API-4 need
`API_CHAT_ORGS` too. A flip stays OWNER-GATE (`enforcement-flip`).

`API_DISCOVERY_ORGS` lets the admins of an org connect an API template of
their own (`api_connections.md` §2.14, API-8a). The connect route
`POST /integrations/api/org/connect` also needs `API_CONNECTIONS_ORGS`. The
draft route `POST /integrations/api/org/draft` (S4a) reads the same two
flags. `*` lists every org, and the default is empty. Empty is the kill
switch: both routes answer 404, and the loader and `closed_list` read no org
row. Its one
reader is `acb_common.api_connections_flag.api_discovery_allowed`.

A reload applies a change to `API_DISCOVERY_ORGS`. The flip is owner-only
until the owner approves the walk of S6 (D218).

`API_RECONNECT_ORGS` makes a reconnect of Zoho Books one click
(`api_connections.md` §2.11, FLOW-4). The callback takes the organization of
the connection with no pick sheet, and the save keeps the grant of the
connection. The chat says what a connection needs, and it gives an admin the
link that opens the connect dialog (FLOW-5, `integrations_console.md`
§3.11.5). The bell of an admin holds one item for each such connection
(FLOW-6). The routes also need `API_CONNECTIONS_ORGS`. `*` lists every org,
and the default is empty. Empty keeps each consent as before. Its one reader
is `acb_common.api_connections_flag.api_reconnect_allowed`.

A reload applies a change at the next consent and the next chat message. ⚠️ The flip needs the console
half of FLOW-4 first, because the pick sheet must name the old organization.
The owner approves the flip after the preview (D218).

`APP_HOME_ORGS` lets the sidebar of each listed org open an app with a Home
on that Home (`navigation_shell.md` §4.6, D253, AH-1). `*` lists every org,
and the default is empty. Empty opens each app on its old first page. The
flag opens no data and no route. Its one reader is
`gateway.app_home_flag.app_home_allowed`, and each shell read asks it.
`GET /auth/me/shell` serves the answer as `app_home`, so a reload applies at
the next shell read. The flip is owner-only until the owner approves the
captures (D145, `work_plan.md` §6.0 D4).

`APP_LEAD_RUNS_ORGS` lets the lead of a project, or of a project above it,
Release and Resume an agent run on that project (`agent_coordination.md`
§3.10.2, SW-48). Its one reader is
`gateway.routes.projects.filters.app_lead_runs_allowed`. The flip stays
OWNER-GATE (`enforcement-flip`).

`ASSISTANT_PROFILE_CHAT_DELETES_ORGS` lets the chat tool `profile_delete`
delete parts of the assistant profile (`chat_parity.md` §6.2, PAR-14). It
forgets the whole profile, resets the interview or one area, or deletes the
chat summaries. Each delete shows ONE card that names the count, and only its
yes sends the route.

`*` lists every org, and the default is empty. Empty keeps each chat call of
the five routes a 422, as before PAR-14. Its one reader is
`acb_common.assistant_profile.chat_deletes_for`. A reload applies a change.
The flip stays OWNER-GATE (`enforcement-flip`).

`ASSISTANT_PROFILE_CONCERNS_ORGS` lets the offer card of the chat keep a
concern (`personalization.md` §20.1, PZ-54). A concern is what the member
worries about, or asks Metorite to watch, in the member's own words. Only the
member reads it.

`*` lists every org, and the default is empty. Empty writes no concern, and
every answer, prompt and tool list stays as before PZ-54. The offer also
needs `ASSISTANT_PROFILE_CARD_WRITES_ORGS` for the org. Its one reader is
`acb_common.assistant_profile.concerns_for`. A reload applies a change. The
flip stays OWNER-GATE (`enforcement-flip`).

`BC_CONNECTOR_ORGS` opens the Business Central kind of a local connector
(`integrations_console.md` §3.8.15.7, BC-OP-4a). Off for an org, a
`business-central` row does not run. No chat and no agent gets it as a tool,
because `outbound_guard.client_for` refuses it and the run read and the meta
read drop it. The run read does not check its health. An admin cannot look
up or approve a `business-central` pairing, and both routes answer 404. The
console still lists the row. The Tally kind does not change. `*` lists every
org, and the default is empty.

Its one reader is `acb_auth.connector_pairing.bc_connector_allowed`. Each
request asks it, so a reload applies at once in the gateway. The edge does not
read it, because the pairing start accepts each kind before it knows the org.
`LINK_CONNECTOR_ORGS` must also hold the org. Only the owner flips it
(`--owner-approved`), because a pairing sends the books of a customer's ERP to
the model vendors.

`CALENDAR_HEALTH_ORGS` turns on the hourly health check of the Calendar store
(`email_app_master_plan.md` §24.2b, DIG-6b, task 5257). For each listed org,
the one job of `MAIL_HEALTH_ORGS` also reads the rows that the calendar sync
wrote, for five classes of broken row. `*` lists every org, and the default is
empty. Empty reads no calendar row. Each Calendar class is `log`, so it files
no task until a canary reads it zero.

Its readers are `gateway.mail_health.calendar_health_orgs` and
`gateway.mail_health.calendar_org_enabled`. The seed and each job ask them, so
a reload applies at the next hour. A flip is `enforcement-flip`.

`CALENDAR_INVITES_ORGS` turns on invites from a connected inbox
(`calendar_events_reminders.md` §8.4, CE-16 and CE-17). For each listed org, a
mailed invite shows, and one event with one iCalendar UID shows once. The
Gmail and Outlook sync read the invite of each mail that they store while the
flag is on.
That includes the mails of a first import and of "Load older" (CE-16b, CE-16c). `*` lists
every org, and the default is empty. Empty shows no mailed invite and runs no
match. Its one reader is `gateway.calendar_sync.flags.invites_allowed`. A
reload applies a change. The flip stays OWNER-GATE (`enforcement-flip`).

`CALENDAR_MULTI_ACCOUNT_ORGS` lets a member connect several Google and Outlook
calendar accounts, at most 5 for each provider (`calendar_events_reminders.md`
§8.1a point 5, D267). The org also needs `CALENDAR_SYNC_READ`. `*` lists every
org, and the default is empty. Empty keeps the switch: a second account replaces
the first. Its one reader is
`gateway.calendar_sync.flags.multi_account_allowed`. A reload applies a change.
The flip is OWNER-GATE (`enforcement-flip`).

`CALENDAR_RSVP_ORGS` lets a member Accept, Maybe or Decline a synced Outlook
meeting from Metorite (`calendar_events_reminders.md` §8.4 rule 7, CE-19).
Microsoft then sends the reply to the organizer, a real person. The org also
needs `CALENDAR_SYNC_READ`. `*` lists every org, and the default is empty. Empty
shows no answer button, and the route answers 404. Its one reader is
`gateway.calendar_sync.flags.rsvp_allowed`. A reload applies a change. The flip
is OWNER-GATE (`enforcement-flip`).

`CALENDAR_SEND_INVITES_ORGS` lets a member make a meeting with guests in
Metorite (`calendar_events_reminders.md` §8.5, MEET-1). Google or Microsoft then
sends the invite to each guest, a real person, from the member's own account.
The org also needs `CALENDAR_EVENTS` and `CALENDAR_SYNC_READ`. `*` lists every
org, and the default is empty. Empty refuses guests, an account and a call, and
the Google connect asks no new scope. Its one reader is
`gateway.calendar_sync.flags.send_invites_allowed`. A reload applies a change.
The flip is OWNER-GATE (`enforcement-flip`).

`CHAT_ACT_RULES_ORGS` adds six rules about the acts of the chat to the email
tools (task 2874). `*` lists every org, and the default is empty. Its one reader
is `acb_skills.tool_packs._act_rules_on`. The rules are read when a run builds
its pack block, so a reload applies to the next run. A flip stays OWNER-GATE
(`enforcement-flip`).

`CHAT_CARD_PRECONDITION_ORGS` turns on the version check of a card
(`chat_failure_modes.md` §6 row HRD-10a). For each listed org, `update_task`
sends the `updated_at` of the read that the card shows as `If-Match`. A task
that changed while the card waited gets a 412, and the tool writes nothing. The
tool then answers "Changed since the card", with the old and new values of the
fields on the card. For a deal, the CRM tool `crm_update_record` does the
same (HRD-10c). The email tool `edit_draft` sends the digest of its read of
the draft as `expect_digest`, and a changed draft gets no save (HRD-10d-1).
`*` lists every org, and the default is empty.

Empty gives the PATCH of before, with no `If-Match`. Its one reader is
`acb_skills.ask_tools.card_precondition_on`. It reads the org from the run
binding, and a fault reads as off. The tool asks it at each call, so a reload
applies to the next call. A flip stays OWNER-GATE (`enforcement-flip`).

`CHAT_CARD_RECORD_ORGS` turns on the card record (`chat_organization.md`
§16.3, CO-17). For each listed org, a write card that a member approves leaves
one row in `chat_card_record`: the chat, the member, the card id, the outcome
key, the act kind and the link of the record made. The row holds no text of
the card. A declined card writes none. `*` lists every org, and the default is
empty. Empty means nothing is written.

Its one reader is `orchestrator.card_record.record_allowed`. The card gate asks
it on each approved card, so a reload applies at once. The flip stays
OWNER-GATE (`enforcement-flip`).

The same flag turns on the sent-mail record (task 3594). A send tool sets the
provider id, the approved addresses and the time on the row of its card. Each
later turn of the chat then gets one line for each of the last 5 sent mails,
in its run context. The run asks the flag at the start of each turn, so a
reload applies at the next turn.

`CHAT_CARD_REVISE_ORGS` turns on the revise of a mailbox card
(`chat_failure_modes.md` §4.3 row C7, task 3814). For each listed org, a
chat message of the member closes each card of the email assistant's
`_confirm_destructive` gate, such as "Save this new email in Drafts?". The
tool then tells the model how to read the message. A new draft of a chat
also updates the draft of the same email that the chat saved before, so
Drafts keeps one copy. `*` lists every org, and the default is empty. Empty
means each card and each draft save is as before.

Its one reader is `acb_skills.card_revise.card_revise_on`. The email tool asks
it at each card and each save, and the gateway asks it at each save of a
new-mail card. So a reload applies at once. A flip stays OWNER-GATE
(`enforcement-flip`).

`CHAT_CLAIM_CHECK_ORGS` turns on the claim check of an answer
(`chat_failure_modes.md` §6 row HRD-13). For each listed org, the run of the
orchestrator logs one line, `answer_claims.checked`, at its end. The line
counts the claims of acts and promises that no tool outcome of the run backs.
The check is shadow only, and it never changes the answer (D-HRD-6).

`*` lists every org, and the default is empty. Its one reader is
`acb_skills.answer_claims.claim_check_on`. The injection asks it at the start
of each run, so a reload applies to the next run. A flip stays OWNER-GATE
(`enforcement-flip`).

`CHAT_CONTINUE_ORGS` turns on "continue a held chat in a fresh chat"
(`one_assistant_context.md` §9, WT-1, WT-1b and WT-2). For each listed org,
`POST /chat/sessions/{id}/continue` answers, and a held turn offers the pill.
The carry gets the stranger frame when it matches a stored mail of the member.

`*` lists every org, and the default is empty. Empty means the route answers
404 and no pill shows. Its one reader is
`acb_common.chat_continue_flag.continue_allowed`, and it fails closed. The
route and the tool layer ask it at each call, so a reload applies at once. The
flip is WT-5, and it stays OWNER-GATE (`enforcement-flip`, owner-only).

`CHAT_DRAFT_CHOICE_ORGS` turns on the draft choice of the chat (`email_app_master_plan.md`
§18.13, tasks 3977 and 3978). For each listed org, a trash of a draft in the chat reads
Drafts first. Each matching draft is a row on the card, and the member picks. The answer
counts only a trash that the mail provider confirmed, and names each matching draft that
stays. `*` lists every org, and the default is empty. Empty means the card and the answer of
before.

The same flag turns on the question of task 3978 (§18.13.1). A member declines the card of
`edit_draft`, or discards a new-mail card, for a draft that the chat saved. The card then asks
"Keep the earlier draft, or delete it?". The question also needs `CHAT_CARD_REVISE_ORGS` for
the org, because only its record knows the chat's draft. The new-mail card also needs
`EMAIL_EDIT_CARD_ORGS`, which draws that card. With this flag on, each decline of the card of
`edit_draft` says that the draft is still in Drafts.

Its one reader is `acb_skills.draft_choice.draft_choice_on`. The email tool asks it at
each trash, before each new-mail card, in each `draft_reply` and in each `edit_draft`, so a
reload applies at once. A flip stays
OWNER-GATE (`enforcement-flip`).

`CHAT_EMPTY_CLOSE_ORGS` turns on the closing call of an empty native turn
(task 6369). For each listed org, a native run that did tool work and wrote
no text calls the model once more, with tools off. The member gets that answer,
and the "Say continue" line goes out only when the call fails. `*` lists every
org, and the default is empty. Its one reader is
`orchestrator.chat_empty_close.chat_empty_close_on`. The executor asks it at
the end of each such run, so a reload applies to the next run.

`CHAT_FOCUS_ORGS` turns on the item in focus of a chat
(`chat_failure_modes.md` §6 row HRD-11a). For each listed org, the chat keeps
the email or the Projects task that a tool call read or acted on last. The
per-turn context then shows its kind, its id and its link, with the rule for
"it", "this" and "mark it done". `*` lists every org, and the default is
empty. Empty gives each prompt of before, byte for byte.

Its one reader is `acb_skills.chat_focus.focus_on`. The executor asks it at
the start of each turn, and each write and each block ask it again. So a
reload applies to the next turn. A flip stays OWNER-GATE (`enforcement-flip`).

`CHAT_GLOSSARY_ORGS` turns on the glossary block in the chat
(`memory_architecture.md` §11.2 row MEM-10). For each listed org, the
per-turn context of the chat shows the member's own glossary terms of that
org, as data, after the guidance block. Only the verified member of a solo
room gets it. The chat reads the terms as the member, through the reader of
the Notes route, and the member needs `feature:notes`. The cap is 50 terms
and 2000 characters.

`*` lists every org, and the default is empty. Empty gives each prompt of
before, byte for byte.

Its one reader is `gateway.routes.notes.glossary.chat_glossary_allowed`. The
executor asks it at the start of each turn, and the block asks it again. So a
reload applies to the next turn. A flip stays OWNER-GATE (`enforcement-flip`).

`CHAT_GUIDANCE_ORGS` turns on the guidance of the task in focus in the chat
(`memory_architecture.md` §11.2 row MEM-11). For each listed org, the
per-turn context of the chat shows the guidance blocks of the task in focus,
nearest first, as data. The chat reads them as the member, through the reader
of the MCP edge. The task in focus needs `CHAT_FOCUS_ORGS`, and the read
needs `AGENT_GUIDANCE_ORGS`. `*` lists every org, and the default is empty.
Empty gives each prompt of before, byte for byte.

Its one reader is `gateway.routes.agent_guidance.chat_guidance_allowed`. The
executor asks it at the start of each turn, and the block asks it again. So a
reload applies to the next turn. A flip stays OWNER-GATE (`enforcement-flip`).

`CHAT_HANDOFF_GUARD_ORGS` turns on the hand-off guard of a chat turn
(task 6367). For each listed org, the specialist tools and
`delegate_to_agent` ask the cycle and depth rule of `call_agent`. The chain
of a turn starts at the root agent, so no sub-run calls `orchestrator` or
an ancestor. The depth counts the first hand-off.

`*` lists every org, and the default is empty. Empty gives each hand-off of
before. Its one reader is `acb_skills.agent_tools.handoff_guard_on`. Each
hand-off asks it, so a reload applies to the next hand-off. Aroh turns it on
in `deploy/gcp/env/app.env.template`.

`CHAT_JOIN_SHADOW_ORGS` turns on the shadow join log
(`chat_organization.md` §7, CO-4). For each listed org, the first message of
a new web chat with Mira writes one row of `chat_join_log`. The row holds the
outcome that §7.1 would take, as codes and ids only. The member sees nothing.
`*` lists every org, and the default is empty. Empty means the run route
schedules no match.

Its one reader is `gateway.chat_join_shadow.shadow_allowed`. The run route
asks it at each first message, so a reload applies to the next new chat. A
flip is the gate `enforcement-flip`.

`CHAT_LATE_APPROVE_ORGS` turns on the late-approve grant
(`chat_run_continuity.md` S2 item 8, HRD-22). For each listed org, a late
Approve of a parked plain card approves the same card once in the next run.
`*` lists every org, and the default is empty. Its one reader is
`acb_skills.late_approve.late_approve_on`, and the park, the late answer and
the card gate each ask it. So a reload applies at once, and an org that leaves
the list uses no grant. A flip stays OWNER-GATE (`enforcement-flip`).

It is also the kill switch of a late "Build it" in AI Studio (task 6012,
`ai_studio_rows/G16.md`). That has no flag of its own. An org that leaves the
list sees the plan card again after each late answer, as before.

`CHAT_LATE_FORWARD_DRAFT_SEND_ORGS` turns on the late Send of the forward card and
of the draft card (`email_app_master_plan.md` §18.9.2, task 5668). For each listed
org, the email tool records what the card sends before the card. A late `APPROVE`
of that parked card then sends the record once. It needs `CHAT_DURABLE_ASKS`, and
it does not need `CHAT_LATE_PLAIN_SEND_ORGS`. `*` lists every org, and the default
is empty. Empty means that both cards are as before.

Each of the two flags turns on the sent-mail mark (`transport/sent_mark.py`). The
one reader of this flag is `acb_skills.reply_card.late_forward_draft_send_on`. A
reload applies at once. The flip stays OWNER-GATE (`enforcement-flip`), because the
flag sends mail.

`CHAT_LATE_PLAIN_SEND_ORGS` turns on the late Send of the plain send card
(`email_app_master_plan.md` §18.9.2, task 6226). For each listed org, the email
tool records the exact mail of the plain card "Send this email?" before the
card. A late `APPROVE` of that parked card then sends the recorded mail once. It
also needs `CHAT_DURABLE_ASKS`. `*` lists every org, and the default is empty.
Empty means the card is as before: the tool records nothing, and a late
`APPROVE` takes the old path.

With this flag or `CHAT_LATE_FORWARD_DRAFT_SEND_ORGS` on, each send of the email app
also writes the member's sent-mail mark (`transport/sent_mark.py`). With both off, no
send path writes it.

Its one reader is `acb_skills.reply_card.late_plain_send_on`. The tool asks it
before each plain card. The gateway asks it at each record, at each send and at
each late `APPROVE`. So a reload applies at once. The flip stays OWNER-GATE
(`enforcement-flip`), because the flag sends mail.

`CHAT_MOVE_OFFER_ORGS` turns on the offer line of a new request
(`chat_organization.md` §7.4, CO-19b). For each listed org, the chat shows
"Looks like a new request · Start it in a new chat" above the message box. A
strict rule in the browser decides each offer, with no model call. A tap on
the line moves the message, as Ctrl+Shift+Enter does.

`*` lists every org, and the default is empty. The line also needs
`CHAT_MOVE_ORGS`, because it uses the move. Its one reader is
`acb_common.chat_continue_flag.move_offer_allowed`, and it fails closed.
`GET /auth/me/shell` asks it at each call, so a reload applies at once. A flip
stays OWNER-GATE (`enforcement-flip`).

`CHAT_MOVE_ORGS` turns on the move of a typed message to a new chat
(`chat_organization.md` §7.4, CO-19a). For each listed org,
`POST /chat/sessions/{id}/continue` takes the body `{"mode": "move"}`, and the
chat offers Ctrl+Shift+Enter and "Move to a new chat". The move carries nothing
from the old chat.

`*` lists every org, and the default is empty. Empty means a move answers 404
and the chat shows no move. Its one reader is
`acb_common.chat_continue_flag.move_allowed`, and it fails closed. The route and
`GET /auth/me/shell` ask it at each call, so a reload applies at once. A flip
stays OWNER-GATE (`enforcement-flip`).

`CHAT_NO_SHRINK_ORGS` turns on the guard of a chat save
(`chat_failure_modes.md` §6 row HRD-17e-1). For each listed org, a client
save that makes an agent row shorter before the fold seals it keeps the stored
text. The save logs one `chat_no_shrink_refused` line, with lengths and no
text. `*` lists every org, and the default is empty.

Its one reader is `gateway.chat_no_shrink.no_shrink_mode`, and each save asks
it. So a reload applies at the next save. A flip stays OWNER-GATE
(`enforcement-flip`). Do not flip it before the owner reads the counts of
`CHAT_NO_SHRINK_SHADOW_ORGS`.

`CHAT_NO_SHRINK_SHADOW_ORGS` turns on the shadow of the same guard. For each
listed org, the save is the save of before. A client save that makes an agent
row shorter before the seal logs one `chat_no_shrink_shadow` line, with
lengths and no text. An org in both lists enforces.

`*` lists every org, and the default is empty. It has the same reader. A flip
stays OWNER-GATE (`enforcement-flip`).

`CHAT_PACKS_BATCH_ORGS` gives the member's own WhatsApp turn of each listed
org the read tools of its packs (`chat_reach.md` G2, task 3494). The turn holds
no write tool, and the specialist of each pack stays. It acts only where
`TOOL_PACKS` gives a pack. `*` lists every org, and the default is empty.

Its one reader is `acb_skills.tool_packs.packs_batch_on`. The batch run asks it
at the start of each WhatsApp run, so a reload applies to the next run. Any
value other than empty is OWNER-ONLY (`work_plan.md` §6 D4).

`CHAT_PASTE_FRAME_ORGS` turns on the paste frame (`chat_failure_modes.md`
§4.7b, HRD-14b). For each listed org, a native chat run puts each pasted block
of 8 or more lines in ONE `PASTED TEXT` block, in a copy of each model
request. The saved row and the stored session stay raw. `*` lists every org,
and the default is empty. Its one reader is
`acb_skills.paste_frame.paste_frame_on`. The injection asks it at the start
of each run, so a reload applies to the next run. Only `*` lets the `/v1` trim
of a dev box restore a cut block, because that door binds no tenant. The flip
is HRD-14e, and it is owner-only (`work_plan.md` §6.0 D4).

`CHAT_PIN_ORGS` turns on the pin of a chat (`chat_organization.md` §18,
CO-11). For each listed org, a member may pin a chat, and the chat list shows a
Pinned group. `*` lists every org, and the default is empty. Empty means the
list sends no pin key, and PUT and DELETE `/chat/sessions/{id}/pin` answer
404.

Its one reader is `gateway.chat_session_member.pin_allowed`. The chat list,
the pin routes and `GET /auth/me/shell` ask it on each call. The shell read
gives the answer to the client as `chat_pin`. So a tab shows a change at its
next shell read. A reload applies a change. The flip stays OWNER-GATE
(`enforcement-flip`), after the owner preview.

`CHAT_PIN_TOOL_ORGS` gives the chat of each listed org the tool `pin_chat`
(`chat_organization.md` §18, CO-11b). The owner gave the tool its own flag on
2026-11-21 (task 3563). `*` lists every org, and the default is empty. Empty
means no chat holds the tool, and the tool count does not move. The tool acts
only for an org on the pin list too, because the pin routes answer 404 with
the pin off.

Its one reader is `gateway.chat_session_member.pin_tool_allowed`, and it asks
`pin_allowed` first. The build of the orchestrator asks it at the start of
each run, so a reload applies to the next run. Any value other than empty is
OWNER-GATE, and only the owner flips it. The tool joins each request, so the
flip takes the trade of the tool cap in §18.

`CHAT_PROGRESS_NOTICE_ORGS` turns on the line of a slow tool
(`chat_run_continuity.md` §4.11, HRD-6). For each listed org, a tool call that
runs past 6 s sends the member one line. A WhatsApp run of a listed org
also gets the long cap of 7 minutes, and its sweep waits 8 minutes
(`bot_run.long_reads_on`). `*` lists every org, and the default is empty. Its
one reader is `acb_skills.progress_notice.progress_notice_on`. The injection
asks it at the start of each run, so a reload applies to the next run. A
reload that takes an org off the list while a long WhatsApp run works gives
that run the short stale time. A flip stays OWNER-GATE (`enforcement-flip`).

`CHAT_REPLY_LABEL_ORGS` hides a reply from a person who joined the chat later
and who does not hold the access of its run (`groups_sessions_authority.md` §4,
task 6875). `*` lists every org, and the default is empty. Its one reader is
`gateway.routes.chat.reply_label_on`. The message read, the stored history of a
run, the chat list, the files of a chat, a mail attachment from a chat and
`query_history` ask it on each call, so a reload applies a change. The flip stays
OWNER-GATE (`enforcement-flip`), after the owner preview.

`CHAT_RESULT_SHRINK_ORGS` shrinks a large tool answer in the stored chat after
its turn ends (task 7228). The chat keeps the start of the answer and a handle, and
`read_tool_result` reads the rest for 4 hours. A restart of the gateway ends
the handles, and the model then calls the tool again. It acts only with
`MAF_NATIVE_SESSIONS` on. One `native_session.results_shrunk` line holds the count.

`*` lists every org, and the default is empty. Empty saves each answer whole.
Its one reader is `acb_skills.tool_result_spill.shrink_org_allowed`, on the
run's org. A reload applies a change. The flip stays OWNER-GATE
(`enforcement-flip`).

`CHAT_RESUME_ORGS` turns on the stored call of a card
(`chat_run_continuity.md` §4.12.4 item 1, RESUME-1a). For each listed org, the
row of a plain confirmation card of a listed write keeps the call that the
card guards. RESUME-2a: a late Approve of such a card then runs that call
once, in a new reply, with no member turn. RESUME-4a-2: a late decline
(`declined: true`) of such a card starts a short reply that runs no tool. The
model then says that nothing was done. This part is server only: no client
sends that request until RESUME-7. `*` lists every org, and the default is
empty. A flip stays OWNER-GATE (`enforcement-flip`).

RESUME-2b: when the parked turn is the last turn, the call goes on in the
same reply. For an org on both lists, a park keeps the stream of the run 24
hours (D-RES-7). The same flag turns on this case A, so it has two more
preconditions.

RESUME-5: the stop of a release parks each run that waits on a card
(`POST /internal/drain/park`). It parks only the runs of an org on both
lists, with `CHAT_DURABLE_ASKS` on. A wait reads the two lists when it starts, and
the park reads them again. So a reload applies to the next card, and a
removal also applies to a card that waits now.

⚠️ Do not add an org to `CHAT_RESUME_ORGS` before both of these merge:

1. RESUME-3b (task 3475), the chat side of the same reply.
2. RESUME-2d, the reconnect replay that obeys the history waterline and the
   label (`chat_run_continuity.md` §4.12.7). Before it,
   `GET /agent/run/{thread_id}/reconnect` replays a parked stream from `0-0`
   for 24 hours. It checks no waterline and no caps of the reader.

⚠️ RESUME-2a needs `CHAT_LATE_APPROVE_ORGS` for the same org too. Without it,
a late Approve takes the path of before. The SPENT mark stops the stored call
of a twin card from writing twice. Since task 3467, either flag writes that
mark. No client reads the answer `resumed` before RESUME-3, so do not add an
org to `CHAT_RESUME_ORGS` before RESUME-3 merges.

⚠️ Keep this order for each org (`chat_run_continuity.md` §4.12.4 item 2).
Put the org in `CHAT_LATE_APPROVE_ORGS` BEFORE you put it in
`CHAT_RESUME_ORGS`. Remove the org from `CHAT_LATE_APPROVE_ORGS` only
`chat_ask_ttl_hours` (168 h by default) after you remove it from
`CHAT_RESUME_ORGS`. A box that runs code from before task 3467 writes the mark
only under `CHAT_LATE_APPROVE_ORGS`. Without the order, an old card can then
write its act a second time.

Its one reader is `acb_skills.stored_call.chat_resume_on`. The card gate asks
it at each card, and the injection asks it at the start of each run. The late
answer route asks it at each late Approve, and the park asks it at each park.
So a reload applies to the next card, park and Approve. The call id applies
from the next run.

`CHAT_RUN_PHASE_ORGS` turns on the phase of a streamed run
(`chat_failure_modes.md` §6 row CS-3, CS-3a). For each listed org, a
streamed run sends the CUSTOM event `run_phase`: `gathering` when its setup
starts, and `asking` when the model request of a native run opens. No client
draws it yet, and no saved message keeps it. `*` lists every org, and the
default is empty. Its one reader is `acb_skills.run_phase.run_phase_on`. The
executor asks it once, right after `RUN_STARTED`, so a reload applies to the
next run. A flip stays OWNER-GATE (`enforcement-flip`).

`CHAT_SEARCH_ORGS` opens the past chats of `search_company`
(`find_engine.md` §3.1 rung 6, §6, HRD-21). For each listed org, the search
reads the member's own solo chats with Mira, and never the current chat. `*`
lists every org, and the default is empty. Empty gives the answer of before
HRD-21, byte for byte. That includes the 422 of an unknown app: `apps=chat`
gets it, and its list of keys has no `chat`.

The search never shows a chat that holds the egress mark: the mark of an
email-assistant run or another untrusted read. The SQL does not test the
mark. `egress.marked_sessions` drops each marked chat after the read. So a
chat that read mail with no mark can show (`find_engine.md` §6, limit 1).

Its one reader is
`gateway.retrieval.find.chat_search_named`, and each search asks it. A reload
applies a change. The flip waits for the owner's preview (task 3225).

`CHAT_SEND_ONCE_ORGS` turns on one run for each send
(`chat_failure_modes.md` §6 row HRD-17a). For each listed org, a send that
the browser sends again with the same `user_message_id` starts no second
run. The repeat replays the first run, or it answers that the run is final.
The same id with other words gets 409 `send_id_reused`.

`*` lists every org, and the default is empty. Empty makes no Redis call for
it. Its one reader is `orchestrator.send_once.send_once_on`. The run route
asks it at each send, so a reload applies to the next send. A flip stays
OWNER-GATE (`enforcement-flip`).

`CHAT_SPEND_LIMIT_ORGS` turns on the spend limit of one chat answer
(task 6367). For each listed org, the root run and each sub-run of one
chat answer add the USD of each model response to one sum. A workflow, a
batch run and a background run count nothing. At
`CHAT_SPEND_LIMIT_USD` (default 0.50) or above, each next request goes out
with `tool_choice` "none", so each run writes its closing answer.

`*` lists every org, and the default is empty. Its one reader is
`orchestrator.answer_limits.spend_limit_on`. Each run asks it, so a reload
applies to the next run. A reload does not apply `CHAT_SPEND_LIMIT_USD`. A
restart does.

`CHAT_STEP_LIMIT_ORGS` turns on the step limit of one chat answer (task 6367).
For each listed org, the root run and each sub-run of one chat answer count
their model requests in one count. A workflow, a batch run and a background
run count nothing. After `CHAT_STEP_LIMIT` (default 20) requests,
each next request goes out with `tool_choice` "none". A tool call that still
comes does not run.

`*` lists every org, and the default is empty. Its one reader is
`orchestrator.answer_limits.step_limit_on`. Each run asks it, so a reload
applies to the next run. A reload does not apply `CHAT_STEP_LIMIT`. A
restart does. Aroh turns it on in `deploy/gcp/env/app.env.template`.

`CHAT_STEP_NARRATION_ORGS` turns on the step lines of a long chat turn
(`projects_ai_chat.md` §24.13, task 5843). For each listed org, a web chat
run of the orchestrator reads one more rule. The rule asks for one short line
between the steps of a request of three or more steps. The run also sends the
CUSTOM event `step_narration`. The chat shows each line while the run works,
and folds the lines into the step trail after the answer.

`*` lists every org, and the default is empty. Empty gives the prompt and the
stream of before, byte for byte. Its one reader is
`acb_skills.step_narration.step_narration_on`. The executor asks it once,
right after `RUN_STARTED`, so a reload applies to the next run. A flip stays
OWNER-GATE (`enforcement-flip`).

`CHAT_TOPICS_ORGS` turns on the topics of the chat list
(`chat_organization.md` §6, CO-2a). For each listed org, `/chat/topics`
lists the company topics and the member's own topics. A member makes a
private topic, and an admin renames, hides or merges a company topic. `*`
lists every org, and the default is empty. Empty means each topic route
answers 404.

Its one reader is `gateway.chat_topic.topics_allowed`, and each topic route
asks it first. So a reload applies at the next request. The flip stays
OWNER-GATE (`enforcement-flip`), after the owner preview.

CO-2b adds three readers of the same flag. `PUT /chat/sessions/{id}/topic`
moves a chat, and answers 404 with the org off. The chat list sends
`topicId` and `topicName` only with the org on. `GET /auth/me/shell` gives
the answer to the client as `chat_topics`, so a tab shows a change at its
next shell read.

`CLAIM_GATE_ORGS` turns on the claim gate. For each listed org, the gateway
refuses an agent's claim, self-assign or run start on a new task with 422
`land_your_pr` while its member and label hold an open PR older than 48 hours
that no merger queued. The gate logs `claim.gate refused`. `*` lists every
org, and the default is empty. Its one reader is
`gateway.routes.projects.claim_gate.claim_gate_on`.

`CLAIM_GATE_SHADOW_ORGS` turns on the shadow of the claim gate
(`engineering_practice.md` §7b.2, LBB-2). For each listed org, an agent's
claim of a new task that the gate would refuse logs `claim.gate would_refuse`
with the PR numbers, and the claim goes on. `my_work` lists the
`land_your_pr` rows. `*` lists every org, and the default is empty. Its one
reader is `gateway.routes.projects.claim_gate.claim_gate_shadow_on`.

The three doors and the route of `my_work` ask the two readers at each call,
so a reload applies at the next request. With both lists empty, no claim
reads the query of the gate. Each flip is OWNER-GATE (`enforcement-flip`):
the shadow for Hathi Labs first, then the gate, then `*` (§7b.2 "The flip").

`COMPANY_MAP_ORGS` turns on the sales stretch of the Company map
(`proactive_agent.md` §13.10, MAP-2 and MAP-3). For each listed org,
`GET /crm/reports/company-map` and its `/records` answer. The page
`/company-map` then draws the map. `*` lists every org, and the default is
empty. Empty gives 404 on both routes, and the page says that the map is not on.

Its one reader is `gateway.routes.crm.flags.company_map_allowed`. Each request
asks it, so a reload applies a change. The routes only read, so the flip is
`enforcement-flip`.

`COMPUTE_RUN_ORGS` is the kill switch of the `compute` target of the sandbox
broker (`agent_sandbox.md` §0c rung 6a', SBX-18). It does not turn compute on.
Compute needs `compute:<org>` in `MAF_CODING_SCOPE`. That is a sealed owner
gate, and a change needs a restart. Never put `compute:*` there while
`SELF_SERVE_SIGNUP_ENABLED` is true. It is true on production today.

While it is true, a `compute:*` scope entry or a `*` in `COMPUTE_RUN_ORGS`
refuses compute for every org, also an org that the list names. This is
intended, and it is not a fault.

For each org in both lists, the broker runs Python over data that the chat
holds. The container has no network, no secret and no mount. `*` in this flag
lists every org, and the default is empty. Empty means the broker refuses
every compute run.

The one reader is `orchestrator.sandbox_broker.compute_enabled`.
The reaper asks it too, so a flip to off stops a running compute container at
the next tick. In production the broker also needs a remote gVisor backend. A
reload applies a change. The flip stays OWNER-GATE (`enforcement-flip`).

`CONNECTED_SYSTEMS_ORGS` turns on the "Connected systems" block of the chat
(`chat_connected_systems.md` §3.2, CSY-1). For each listed org, a chat that
attached an MCP server gets one block at the end of the per-turn context: the
brief of each attached server and the standing rule. `*` lists every org, and
the default is empty. Empty means the context keeps its bytes. Its one reader
is `orchestrator._maf_mcp.connected_systems_org_allowed`, which
`executor._connected_systems_block` asks on each turn, on the run's org. A
reload applies a change. The flip stays OWNER-GATE (`enforcement-flip`), after
the owner preview.

`CONNECTION_MODEL_ORGS` turns on the store of the semantic model of a
connection (`semantic_model.md` §10.4, SEM-12). For each listed org, the one
writer `gateway.connections.semantic_model` may write a draft, accept a part,
approve a version and read the approved version. `*` lists every org, and the
default is empty. Empty means each write refuses with "off", and the read
returns nothing.

It has two readers. `gateway.connections.semantic_model.connection_model_allowed`
gates the model. `decide_features.mode_for` gates the decide step of the
profiler, through the prefix `connection.` (SEM-13b). Both use the one rule
`decide_features.org_listed`, and
`test_connection_profiler.py::test_the_two_readers_of_connection_model_orgs_agree`
fences it.

Each reader takes the org of the bound tenant, on each call. So a
reload applies to the next call. A flip is the gate `enforcement-flip`.

`CONNECTOR_ANSWER_RULES_ORGS` adds two texts to the "Connected systems" block
(`chat_connected_systems.md` §3.9, task 7226). One says how to use an answer of a
connected system: a cut answer is a part, never a total. The other says which
tool of Business Central or Tally fits which question. `*` lists every org, and
the default is empty. Empty keeps the bytes of the block. The org also needs
`CONNECTED_SYSTEMS_ORGS`. Its one reader is
`orchestrator._maf_mcp.answer_rules_org_allowed`, on each turn. A reload applies a
change. The flip stays OWNER-GATE (`enforcement-flip`).

`CONNECTOR_HEALTH_ORGS` turns on the daily count of local connector answers
(`integrations_console.md` §3.8.15.9, task 7239). For each listed org, the box
adds one to a count in Redis for each call of a local connector. It keeps no
text, name or argument. `*` lists every org, and the default is empty. Its one
reader is `acb_common.connector_health.enabled`, on each call, so a reload
applies a change. The count of `not_connected` also needs
`CONNECTED_SYSTEMS_ORGS` for the org, because that flag finds the reason.

`CONNECT_GUIDE_ORGS` shows the guided connect dialogs of a local connector
(`integrations_console.md` §3.8.4, LCJ-1, task 5677). For a listed org, the
connections read sends `connect_guide: true`. The Add menu of Connections then
shows "Connect Tally" and "Connect Business Central (on-premises)". `*` lists
every org, and the default is empty. Empty sends `false`, and the Add menu does
not change. The entries also need `LINK_CONNECTOR_ORGS`.

The one reader of `CONNECT_GUIDE_ORGS` is
`gateway.routes.integrations_connections.connect_guide_allowed`, and only the
gateway reads it. A reload applies a change. The flip stays OWNER-GATE
(`enforcement-flip`), after the owner preview.

`CONNECT_SURFACES_ORGS` turns on the step "Connect your work" in the Get
started card of each listed org, and its panel (`onboarding.md` §12.4, OB-15a,
task 1356). The panel shows the state of each surface from the connection
registry, and it opens the connect page of the app. It connects nothing
itself. `*` lists every org, and the default is empty. Off, `GET /shell/connect`
answers 404 and the step is not in the list. Its one reader is
`gateway.connect_surfaces.surfaces_on`, and a reload applies at the next call.
The owner approves the flip (D218). The web build must have `NEXT_PUBLIC_MY_DAY`
and `NEXT_PUBLIC_GET_STARTED_CARD` first, because the card draws the panel. Set
`PROJECTS_IMPORT` and `NEXT_PUBLIC_PROJECTS_IMPORT` to the same value.

`CORE_EVENTS_ORGS` turns on the events of the core apps on the one event bus
(`ai_studio.md` §14 E12a). For each listed org, a person edit emits one
`people.person.updated` event after the commit. `*` lists every org, and the
default is empty. Its one reader is `gateway.core_events.core_events_allowed`,
and each emit asks it. A workflow that listens still needs its org on `WORKFLOW_UNATTENDED_ORGS`. A
reload applies a change, and the flip stays OWNER-GATE (`enforcement-flip`).

The CRM sends five more events through the same flag, after the commit.
They are `crm.lead.created`, `crm.deal.created`, `crm.deal.stage_changed`,
`crm.deal.won` and `crm.deal.lost` (`crm_complete.md` §7 4b). The journey-log
flag does not matter for them.

`CRM_BULK_EDIT_ORGS` turns on the bulk edit of the CRM (`crm_complete.md` §12,
slice 6c). For each listed org, a CRM admin of a Native CRM ticks rows of a list
and changes the owner or one field. `*` lists every org, and the default is
empty. Empty answers 404 on the bulk paths, and no list shows a checkbox. A run
then pauses, and the records that it changed stay.

Its one reader is `gateway.routes.crm.flags.bulk_edit_allowed`. Each route and
each batch asks it. A reload applies a change. A name in the list spends
nothing, so the flip is `enforcement-flip`. Flip it only after the release of
the bulk edit is final. An older gateway knows no bulk run, so after a roll back
it goes on with one as if it were the import of a file.

`CRM_COHORTS_ORGS` turns on "Leads by month" and "Which source pays" in the CRM
(`crm_complete.md` §7a, slice 5d). For each listed org, `GET /crm/reports/cohorts`
and `/sources` answer, and `GET /crm/mode` says `cohorts`. An org needs
`CRM_FUNNEL_ORGS` too. `*` lists every org, and the default is empty. Empty
gives 404 on each of the four routes.

Its one reader is `gateway.routes.crm.flags.cohorts_allowed`. Each request asks
it, so a reload applies a change. The routes only read, so the flip is
`enforcement-flip`.

`CRM_CORE_FILTER_WORDS_ORGS` turns on the filter words of the core CRM lists
(`crm_platform.md` §21, CRM-UI-1g, task 4622). For each listed org, the lists
of leads, deals, contacts and organizations take `custom.<key>.has`,
`.starts`, `.not`, `.empty`, `.from` and `.to`. The boards, the export, the
aggregate and the spreadsheet tool take them too. `*` lists every org, and the
default is empty. Empty keeps the 422 of a word and the SQL of every other
filter, byte for byte. A saved view then leaves out each word and names it in
`skipped_filters`.

Its one reader is `gateway.routes.crm.flags.core_filter_words_allowed`. The
list filters and the read of the saved views ask it on each call. A reload
applies a change. A name in the list spends nothing, so the flip is
`enforcement-flip`.

`CRM_EXPLORE_ORGS` turns on the Explore screen of the CRM (`crm_complete.md` §15,
slice 9a, task 6149). For each listed org, the Reports tab gets an Explore button.
A member picks a record kind, a measure, a group and the filters. The screen then
shows a chart with its table.
`*` lists every org, and the default is empty. Empty keeps the Reports tab as
before, and `GET /crm/mode` leaves out `explore`. The screen adds no route: it
reads `GET /crm/aggregate`, which every member of the CRM can read.

Its one reader is `gateway.routes.crm.flags.explore_allowed`. Each request of
`GET /crm/mode` asks it, so a reload applies a change. The screen only reads, so
the flip is `enforcement-flip`.

`CRM_FLOW_ORGS` turns on the flow chart and the cumulative flow of the CRM
(`crm_complete.md` §7a, slice 5c). For each listed org, the two charts show under
the funnel of the Reports tab. `*` lists every org, and the default is empty.
Empty gives 404 on the routes, and `GET /crm/mode` leaves out `flow`. The flag acts
only where `CRM_FUNNEL_ORGS` names the org too.

Its one reader is `gateway.routes.crm.flags.flow_allowed`. Each request asks it,
so a reload applies a change. The routes only read, so the flip is
`enforcement-flip`.

`CRM_FOLLOWUP_OWNER_ORGS` turns on the owner meaning of "my follow-up" in the
CRM (`crm_conversational.md` §6.1, item 4). For each listed org, My Day, its
feed kind `crm_followup_due` and the overdue count of the CRM Home count the
open follow-ups of the records that the member owns, and no longer the ones
that the member created. A record with no owner keeps its creator. `*` lists
every org, and the default is empty. Empty keeps the creator meaning, with
the same SQL as before.

Its one reader is `gateway.routes.crm.flags.followup_owner_allowed`. The two
reads of `routes/crm/activities` ask it on each call. A reload applies a
change. A name in the list spends nothing, so the flip is `enforcement-flip`.

`CRM_FORMS_ORGS` turns on the web forms of a Native CRM (`crm_conversational.md`
CRM-M10, CRM-FORMS S2). For each listed org, the `/crm/forms` routes list, save,
publish, pause, close and delete forms. `*` lists every org, and the default is
empty. Empty answers 404 on each route before any other check, and `GET /crm/mode`
leaves out `forms`. A form takes posts only while `PUBLIC_DOOR_ORGS` holds the org
too.

Its one reader is `gateway.routes.crm.flags.forms_allowed`. Each route asks it on
each call. A reload applies a change. The flip is the owner's act (CRM-M10
"Gate").

`CRM_FORM_DRAFT_ORGS` lets a live web form keep a draft (`crm_conversational.md`
CRM-M10 "WF-3c build notes", task 6092). For each listed org, a CRM admin saves
changes of a live form that visitors do not see, publishes them with Update, and
goes back to an old version. A direct change of a value that waits is then 409
`draft_pending`. `*` lists every org, and the default is empty. Empty
gives 404 on each route of it, runs no new statement, and keeps the chat as it
was. `GET /crm/mode` leaves out `form_draft`. It acts only where `CRM_FORMS_ORGS`
names the org too. A flip back hides a saved draft and deletes nothing.

Its one reader in the gateway is `gateway.routes.crm.flags.form_draft_allowed`.
Each route asks it on each call. `acb_skills.tool_packs` asks the same question
for the chat. A reload applies a change. The flip is the owner's act, after a
preview.

`CRM_FORM_KIT_ORGS` lets a web form ask more kinds of question
(`crm_conversational.md` CRM-M10 "WF-3d build notes", task 6093). For each listed
org, a member adds a choose-many question, a rating or a "show only if" rule. A
member also picks the look `picture` or a layout (WF-3e, task 6094). `*`
lists every org, and the default is empty. Empty gives 409 `kit_off` on a save
that adds one, and the editor draws as before. `GET /crm/mode` leaves out
`form_kit`. It acts only where `CRM_FORMS_ORGS` names the org too. A flip back
changes no form: one that holds them keeps its page, and it can still be saved.
But a waiting change of a live form that adds one then gets 409 `kit_off` on a
save and on Update. The way out is Discard, or the flag on again.

Its one reader is `gateway.routes.crm.flags.form_kit_allowed`. Each save asks it.
A reload applies a change. The flip is the owner's act. Flip it only after the
release is final, because an older gateway refuses a stored question of the kit
and drops a stored layout.

`CRM_FORM_LANDING_ORGS` lets a web form be a landing page (`crm_conversational.md`
CRM-M10 "WF-4 build notes", LP-1, task 5900). For each listed org, the public page
of a form that holds a landing page shows its parts around the form. `*` lists
every org, and the default is empty. Empty keeps each public page byte for byte.
A new landing page is then 409 `landing_off`, each form reads as a plain form, and
`GET /crm/mode` leaves out `form_landing`. An upload of a picture is 404 (LP-3).
It acts only where `CRM_FORMS_ORGS` names the org too. ⚠️ A flip back shows the
stored page of each live form at once, with no new approval.

Its one reader is `gateway.routes.crm.flags.form_landing_allowed`. The page, the
preview and each save ask it on each call. A reload applies a change. The flip is
the owner's act, and for named organizations only (`crm_conversational.md` "WF-4
build notes").

`CRM_FORM_RESULTS_ORGS` lets the Results tab of a web form count the answers that
became deals (`crm_conversational.md` CRM-M10, WF-5a, task 6091). For each listed
org, `GET /crm/forms/{id}/submissions?detail=1` adds `deals` and `won` to the
total and to each source tag. `*` lists every org, and the default is empty.
Empty runs no new query and keeps the body as before. It acts only where `CRM_FORMS_ORGS` names the org too.

Its one reader is `gateway.routes.crm.flags.form_results_allowed`. The route
asks it on each call. A reload applies a change.

`CRM_FORM_RETRY_ORGS` lets a CRM admin run a failed form answer again
(`crm_conversational.md` "UX-1b2", tasks 5568, 5567 and 6096). For each listed
org, the Results tab shows "Try again" on a failed answer. The bell names a failed
answer and a full form, the form editor shows its banners, and the public page
sends a post again after a 503. `*` lists every org, and the default is empty.
Empty gives 404 on the retry route, and no screen or page changes. It acts only
where `CRM_FORMS_ORGS` names the org too.

Its one reader is `gateway.routes.crm.flags.form_retry_allowed`. Each route, the
bell and the public page ask it on each call. A reload applies a change. The flip
is the owner's act, after a preview.

`CRM_FORM_STUDIO_ORGS` shows the start box and the four steps on the Forms tab
(`crm_conversational.md` CRM-M10, WF-3a, task 6089). For each listed org, the tab
offers a sentence box, six templates and a copy of a form. `*` lists every org,
and the default is empty. Empty keeps the Forms tab as it was, and `GET /crm/mode`
leaves out `form_studio`. The flag changes the screen only. It acts only where
`CRM_FORMS_ORGS` names the org too.

Its one reader is `gateway.routes.crm.flags.form_studio_allowed`. `GET /crm/mode`
asks it on each call. A reload applies a change. The flip is the owner's act,
after a preview.

`CRM_FUNNEL_ORGS` turns on the funnel of drop-offs of the CRM (`crm_complete.md`
§7, slice 4c). For each listed org, `GET /crm/reports/funnel/v2` and its
`/dropped` answer, and `GET /crm/mode` says `funnel`. `*` lists every org, and
the default is empty. Empty gives 404 on both routes.

Its one reader is `gateway.routes.crm.flags.funnel_allowed`. Each request asks
it, so a reload applies a change. The routes only read, so the flip is
`enforcement-flip`.

`CRM_HEALTH_ORGS` turns on the hourly health check of the CRM store
(`email_app_master_plan.md` §24.2a, DIG-6, task 5257). For each listed org,
the one job of `MAIL_HEALTH_ORGS` also reads the rows of the Zoho CRM sync for
five classes of broken row. `*` lists every org, and the default is empty.
Empty reads no CRM row. Each CRM class is `log`, so it files no task until a
canary reads it zero.

Its readers are `gateway.mail_health.crm_health_orgs` and
`gateway.mail_health.crm_org_enabled`. The seed and each job ask them, so a
reload applies at the next hour. A flip is `enforcement-flip`.

`CRM_IMPORT_ORGS` turns on the import of a file into the CRM
(`crm_complete.md` §12, slice 6a). For each listed org, a CRM admin of a Native
CRM imports a CSV or an Excel file in CRM settings. `*` lists every org, and
the default is empty. Empty answers 404 on the import paths. An import that
runs then pauses, and the records that it made stay.

Its one reader is `gateway.routes.crm.flags.import_allowed`. Each route and
each batch asks it. A reload applies a change. A name in the list spends
nothing, so the flip is `enforcement-flip`.

`CRM_JOURNEY_LOG_ORGS` turns on the journey log of the CRM (`crm_complete.md`
§7, slice 4a). For each listed org, a new lead or deal writes one `entered` row
with its first stage. A move of one also writes the pipeline, both stage ids and
the kind of the new stage. `*` lists every org, and the default is empty. Empty
writes the rows of before.

Its one reader is `gateway.routes.crm.flags.journey_log_allowed`. Each write asks
it. A reload applies a change. ⚠️ Flip it only after the release serves on every
box, because an older release shows an `entered` row as a stage move. A name in
the list spends nothing, so the flip is `enforcement-flip`.

`CRM_JOURNEY_STRIP_ORGS` turns on the journey strip of the CRM
(`crm_complete.md` §7a, slice 5a). For each listed org, the page of a lead or a
deal shows the stages that it went through, and the chat can say them. `*` lists
every org, and the default is empty. Empty gives 404 on both journey routes, and
`GET /crm/mode` leaves out `journey`.

Its one reader is `gateway.routes.crm.flags.journey_strip_allowed`. Each request
asks it, so a reload applies a change. The routes only read, so the flip is
`enforcement-flip`. It shows more when `CRM_JOURNEY_LOG_ORGS` is on too.

`CRM_LEAD_ASSIGN_ORGS` lets a CRM admin set the rules that give a new lead its
owner (`crm_complete.md` §16, slice 10b). For each listed org, CRM settings shows
"Who gets new leads". A typed, imported, mail, chat or form lead with no owner then
goes to the first rule that fits it. `*` lists every org, and the default is empty.
Empty answers 404 on the rule paths, and a new lead gets its owner as before. A flip
back keeps the stored rules and changes no lead.

Its one reader is `gateway.routes.crm.flags.lead_assign_allowed`. Each request asks
it, so a reload applies a change. It sends nothing, so the flip is `enforcement-flip`.

`CRM_LEAD_POINTS_ORGS` lets a member sort the Leads list by "Best first" and read
the points of each lead (`crm_complete.md` §12, slice 10c). For each listed org,
the sort key `best_first` works, a lead row says `lead_points`, and `GET /crm/mode`
says `lead_points`. `*` lists every org, and the default is empty. Empty answers as
before the slice: `best_first` is a 422, as for any unknown key.

Its one reader is `gateway.routes.crm.flags.lead_points_allowed`. Each request
asks it, so a reload applies a change. A name in the list spends nothing, so the
flip is `enforcement-flip`.

`CRM_MAP_ORGS` gives the four lists of the CRM (leads, contacts, companies and
deals) a third layout, Map, beside List and Board (`crm_complete.md` §18, slice
11d, task 6243). For each listed org that is also on `CRM_PLACES_ORGS`, the
layout switch offers Map, `GET /crm/map/{entity}` answers, and `GET /crm/mode`
says `map`. `*` lists every org, and the default is empty. Empty keeps each
answer as before: the route answers 404, `GET /crm/mode` leaves out `map`, and
`?layout=map` opens the list. A flip back deletes nothing.

Its one reader is `acb_common.maps_flag.crm_map_on`. The CRM asks it through
`gateway.routes.crm.flags.map_allowed`, and the tile and boundary routes of
`/maps` ask it through `acb_common.maps_flag.tiles_on` (STU-MAPS MAPS-1a D1).
Each request asks it, so a reload applies a change. A name in the list spends
nothing, so the flip is `enforcement-flip`. The owner sees a preview first (D145).

`CRM_MEETINGS_ORGS` turns on the meetings on the timeline of the CRM
(`crm_complete.md` §14, slice 8c). For each listed org, the timeline of a deal
and of a contact shows the past and next meetings. Each member sees only the
meetings that the Calendar lets that member see. `*` lists every org. The default is empty. Empty keeps the
answer of a timeline byte for byte.

Its one reader is `gateway.routes.crm.flags.meetings_allowed`. Each request asks
it, so a reload applies a change. The read changes nothing, so the flip is
`enforcement-flip`.

`CRM_MERGE_APP_LINKS_ORGS` lets a merge of two CRM records also move the links of the
Studio apps (`ai_studio_rows/BRAIN-12.md`, slice 12a). For each listed org, a relation
of an app record that names the record that goes then names the one that stays. `*`
lists every org, and the default is empty. Empty reads and writes no table of an app. An
org needs a place on `CRM_MERGE_ORGS` too. A save of an app record that still names the
merged record then saves the one that stayed (slice 12d). A link that no merge can
move shows the name of the one that stayed (slice 12b, with `STUDIO_CORE_NAMES_ORGS`). A flip back changes no record,
and an Undo still gives the links back.

Its one reader is `gateway.routes.crm.flags.app_links_allowed`. Each request asks it, so
a reload applies a change. The flip is `enforcement-flip`.

`CRM_MERGE_ORGS` lets a CRM admin find and merge duplicate records
(`crm_complete.md` §12, slice 6b). For each listed org, CRM settings shows
Duplicates. `*` lists every org, and the default is empty. Empty answers 404 on the
duplicates and on the merge. An org needs a place on `CRM_RECYCLE_BIN_ORGS` too,
because the record that goes waits in the bin. A flip back changes no record, and the
Change history still undoes an earlier merge.

Its one reader is `gateway.routes.crm.flags.merge_allowed`. Each request asks it, so
a reload applies a change. The flip is `enforcement-flip`.

`CRM_MIRROR_AGE_ORGS` turns on the age line of the CRM read tools
(`crm_platform.md` §18.11.2, CRM-Q30c). For each listed org, a read of one
module or core entity adds one line when its Zoho mirror is held, not
available in Zoho, or last read 2 hours ago or more. `*` lists every org, and
the default is empty. Empty keeps each answer byte for byte, and the tools
send no request for the age.

Its one reader is `gateway.routes.crm.flags.mirror_age_allowed`.
`GET /crm/sync/mirror-age` asks it, and the tools ask it through
`crm_tools.mirror_age_on`. A reload applies a change. A name in the list
spends nothing, so the flip is `enforcement-flip`.

`CRM_MIRROR_HISTORY_ORGS` opens the read of the old Zoho history of one Mirror
CRM (`docs/crm_zoho_history.md` §6). It holds organization ids, and `*` counts for
nothing. The default is empty, and then the command refuses. It needs
`CRM_MIRROR_JOURNEY_ORGS` too. Its one reader is
`gateway.routes.crm.flags.mirror_history_allowed`.

⚠️ A run spends the Zoho API credits of the customer. So the flip is the owner's,
for one customer at a time. `enforcement-flip` does not cover it.

`CRM_MIRROR_JOURNEY_ORGS` makes the Zoho sync keep the stage moves of the leads and
deals of a Mirror CRM (`crm_complete.md` §13, slice 7a). `*` lists every org, and
the default is empty. Empty writes no move. A listed org with 10 moves or more
reads them in the funnel, the flow and the journey strip (slice 7b,
`core.mirror_moves_since`). A flip back deletes nothing, and the sync writes no more
moves. The screens then give the 409 of before.

Its one reader is `gateway.routes.crm.flags.mirror_journey_allowed`. The sync asks
it for each lead and deal, so a reload applies a change. A name in the list spends
nothing, so the flip is `enforcement-flip`.

`CRM_MODULES_ORGS` lets a CRM admin make a module of the company
(`crm_conversational.md` CRM-M10, CRX-1a). For each listed org,
`POST /crm/modules` makes a module, and each CRM member reads and writes its
records. `*` lists every org, and the default is empty. Empty answers 404 on
those paths, and the stored modules stay.

Its one reader is `gateway.routes.crm.flags.modules_allowed`. Each route asks
it on each call. A reload applies a change. A name in the list spends nothing,
so the flip is `enforcement-flip`.

`CRM_MODULE_FIND_ORGS` turns on `q` across a module of the CRM
(`crm_platform.md` §18.17, CRM-Q34-7). For each listed org, `q` works on a
module list and on a module total. It finds each word in the record name, a
lookup name or a text value, and it marks a near spelling. `*` lists every org, and the
default is empty. Empty keeps the 422 of `q` on a module total, and the list
matches the record name only, byte for byte.

Its one reader is `gateway.routes.crm.flags.module_find_allowed`, and each
module read asks it. The chat tool asks the same reader for the line at the
read budget (task 3726). A reload applies a change. A name in the list spends
nothing, so the flip is `enforcement-flip`.

`CRM_MODULE_REREAD_ORGS` turns on the weekly full read of the generic modules
of the Zoho mirror (`crm_platform.md` §18.7, task 3869). For each listed org,
the sync reads each module that a cursor reads (Invoices, Quotes, a custom
module) again in full once in 7 days. Discovery also queues one full read of a
module whose stored pick-list values left the current options. `*` lists every
org, and the default is empty. Empty keeps the read of changes only, byte for
byte.

Its one reader is `gateway.routes.crm.flags.module_reread_allowed`. The re-read
rule of the engine and the drift check ask it on each run. A reload applies a
change. A full read spends Zoho API credits inside the budget of the sync run,
so the flip is `enforcement-flip`.

⚠️ Since task 3870 the same flag turns on the delete walk of that weekly read.
The sync deletes a mirror row that two complete weekly reads missed, with the
guards of the core walk. It deletes mirror rows only, never a Zoho record.

`CRM_PLACES_ORGS` gives each lead, contact and company of the CRM a place
(`crm_complete.md` §18, slice 11a, task 6240). For each listed org, the record
form and the record page show a Place group. A PIN code fills the district, the
state, the country and the point. A city fills the point, and a GSTIN fills the
state. The lists take a place filter, and `GET /crm/mode` says `places`. `*`
lists every org, and the default is empty. Empty keeps each answer as before:
`/crm/places/lookup` answers 404, and a place field or filter is left out. A
flip back deletes no place.

Its one reader is `gateway.routes.crm.flags.places_allowed`. Each request asks
it, so a reload applies a change. A name in the list spends nothing, so the flip
is `enforcement-flip`.

`CRM_PRICES_ORGS` lets the members read and change the prices of the catalog
products (`crm_complete.md` §16, slice 10f-1). For each listed org that is also on
`CRM_PRODUCTS_ORGS`, the `/crm/prices` routes answer, and `GET /crm/mode` says
`prices` in Native mode. `*` lists every org, and the default is empty. Empty
answers 404 on each `/crm/prices` route, and `GET /crm/mode` leaves out `prices`.

Its one reader is `gateway.routes.crm.flags.prices_allowed`. Each request asks
it, so a reload applies a change. A name in the list spends nothing, so the flip
is `enforcement-flip`. The owner approves the flip first (D218).

`CRM_PRODUCTS_ORGS` turns on the catalog product of the CRM
(`operations_apps.md` §5.1, OPM-1b). For each listed org, `GET /crm/products`
and `POST /crm/products` read and add products. `*` lists every org, and the
default is empty. Empty answers 404 on both routes, and makes no `apps` row of
the system package `crm`.

Its one reader is `gateway.routes.crm.flags.products_allowed`. Each route asks
it on each call. A reload applies a change. A name in the list spends nothing,
so the flip is `enforcement-flip`.

`CRM_QUOTES_ORGS` lets the members make a quote on a deal (`crm_complete.md` §16,
slice 10g-1). The org must also be on `CRM_PRODUCTS_ORGS` and `CRM_PRICES_ORGS`.
Then the routes `/crm/deals/{id}/quotes` and `/crm/quotes/{id}` answer, and
`GET /crm/mode` says `quotes` in Native mode. `*` lists every org, and the default
is empty. Empty answers 404 on each quote route. A flip back deletes no quote.
⚠️ It also lets each CRM member set the GST rate and the HSN code of a product, on the
Products tab (`PATCH /crm/products/{id}`, slice 10f-3). It also lets each one set the picture
of a product (`PUT /crm/products/{id}/picture`, slice OI-6b-5a).
The PDF of a quote also needs `ORG_DOCUMENT_DETAILS_ORGS` (409 without it).
The same list gives the chat the pack `crm-quotes` (slice 10g-4), for an org that also
has the pack `crm-records`. Empty takes the pack, its words and its tools out of the chat.

Its one reader is `gateway.routes.crm.flags.quotes_allowed`. Each request asks it,
so a reload applies a change. A name in the list spends nothing, so the flip is
`enforcement-flip`. The owner approves the flip first (D218). Name organizations,
and do not write `*`. A company that still makes its quotes in Odoo stays off.

`CRM_QUOTE_TAX_ORGS` makes each quote keep the state that sells and the place of supply
(`crm_complete.md` §16, slice 10g-6c). The org must also be on `CRM_QUOTES_ORGS`. A tax
sum needs GST on in the company details too (`ORG_DOCUMENT_DETAILS_ORGS`). Then the
answer of a quote holds `tax`. `*` lists every org, and the default is empty.
⚠️ A write and a first download read it. A quote that was there before the flip gets its
tax at its next save. After a flip back, a quote keeps its tax until its next save. Its
first download then asks for that save. A downloaded quote keeps its tax.

Its one reader is `gateway.routes.crm.flags.quote_tax_allowed`. A reload applies a
change. The flip is `enforcement-flip`, and an accountant checks the tax rule first.

`CRM_RECYCLE_BIN_ORGS` turns on the Recycle bin of the CRM (`crm_complete.md`
§12, slice 6d). For each listed org, a deleted record stays for 30 days, and a
CRM admin puts it back in CRM settings. `*` lists every org, and the default is
empty. Empty keeps nothing at a delete and answers 404 on the bin paths. The
records that the bin holds then still go after 30 days.

Its one reader is `gateway.routes.crm.flags.recycle_bin_allowed`. Each delete and
each route asks it. A reload applies a change. A name in the list spends nothing,
so the flip is `enforcement-flip`.

`CRM_RULE_FIELDS_ORGS` lets a business rule of the CRM name one field
(`crm_platform.md` §18.17.3, CRM-Q34-8, task 3702). For each listed org, the chat
proposes a rule with a module and a field. It then shows the rule in the field
list, the total and the refusal of that field. `*` lists every org, and the default
is empty. Empty answers as before the slice, and the stored rules stay. The org
also needs `CRM_ANSWER_FIRST_ORGS`.

Its one gateway reader is `gateway.routes.crm.flags.rule_fields_allowed`. The chat
tools ask `acb_skills.crm_tools.rule_fields_org_on`. Each request and each tool call
asks one, so a reload applies a change. A name in the list spends nothing, so the
flip is `enforcement-flip`.

`CRM_SAVED_FUNNELS_ORGS` lets a member save a funnel of the CRM and pin it to the
CRM Home (`crm_complete.md` §7a, slice 5e). For each listed org, `/crm/views` takes
the entity `funnel`, and `GET /crm/mode` says `saved_funnels`. `*` lists every org,
and the default is empty. Empty answers as before the slice. It acts only where
`CRM_FUNNEL_ORGS` names the org too. A flip back deletes nothing.

Its one reader is `gateway.routes.crm.flags.saved_funnels_allowed`. Each request
asks it, so a reload applies a change. The flip is `enforcement-flip`.

`CRM_SETUP_CHAT_ORGS` lets a CRM admin set up the CRM in a chat with Mira
(`crm_conversational.md` §15, slice SET-1a, task 6263). For each listed org,
`POST /crm/setup/apply` makes the pipelines and stages of one plan as one change
set. One Undo of the set reverses it for 7 days. `*` lists every org, and the
default is empty. Empty answers 404 on the two routes and on the read of a set,
and the chat run has no `crm_apply_setup`. It acts only where
`CRM_PIPELINES_ORGS` and `CRM_STAGE_EDIT_ORGS` name the org too. A flip back
deletes nothing.

Its one reader is `gateway.routes.crm.flags.setup_chat_allowed`. Each route asks
it on each call. A reload applies a change. A name in the list spends nothing, so
the flip is `enforcement-flip`.

`CRM_STAGE_EDIT_ORGS` lets a CRM admin edit the stages of each deal pipeline
(`crm_conversational.md` §8, CRM-M3c, task 2042). For each listed org, the board
of a pipeline shows the order of that pipeline. CRM settings adds, removes and
orders its stages. `*` lists every org, and the default is empty. Empty keeps the
Deal stages card, the board and each answer as before. It acts only where
`CRM_PIPELINES_ORGS` names the org too. A flip back deletes nothing.

Its one reader is `gateway.routes.crm.flags.stage_edit_allowed`. Each route asks
it on each call. A reload applies a change. A name in the list spends nothing, so
the flip is `enforcement-flip`.

`CRM_STAGE_RULES_ORGS` turns on the rules of a stage of the CRM (`crm_complete.md`
§15, slice 9d, task 6150). For each listed org, the stage editor gets a Needs
picker for a deal stage and for a lead status. A stage can then need a field that
the company made. A move into a stage with an empty needed field opens a dialog
that asks for each missing value. `*` lists every org, and the default is empty.
Empty keeps the stage editor, the move and each answer as before. A flip back
deletes no rule. The rules of a lead status and of a company field then stop
acting.

Its one reader is `gateway.routes.crm.flags.stage_rules_allowed`. Each request
asks it, so a reload applies a change. A name in the list spends nothing, so the
flip is `enforcement-flip`.

`CRM_STAGE_TIME_ORGS` turns on the time in a stage of the CRM
(`crm_complete.md` §7a, slice 5b). For each listed org, the stage of now on the
journey strip shows the usual time, the Reports tab lists each stage, and the chat
can say them. `*` lists every org, and the default is empty.

Its one reader is `gateway.routes.crm.flags.stage_time_allowed`. Each request asks
it, so a reload applies a change. It only reads, so the flip is `enforcement-flip`.
The strip needs `CRM_JOURNEY_STRIP_ORGS` too.

`CRM_TAGS_ORGS` turns on the tags of the CRM records (`crm_complete.md` §12,
slice 6e). For each listed org, a member of a Native CRM tags a record and
filters a list by a tag. `*` lists every org, and the default is empty. Empty
answers 404 on the tag paths, no screen shows a tag, and a list refuses a tag
filter by name. The stored tags stay.

Its one reader is `gateway.routes.crm.flags.tags_allowed`. A reload applies a
change. A name in the list spends nothing, so the flip is `enforcement-flip`.

`CRM_TARGETS_ORGS` turns on the targets of the CRM (`crm_complete.md` §15,
slice 9c). For each listed org with a Native CRM, a CRM admin sets a won amount
for a month or a quarter in CRM settings. The CRM Home and the Owners report show
"62% of target". `*` lists every org, and the default is empty. Empty answers 404
on each `/crm/targets` path, and the Home reads no target.

Its one reader is `gateway.routes.crm.flags.targets_allowed`. Each request asks
it, so a reload applies a change. A name in the list spends nothing, so the flip
is `enforcement-flip`.

`CRM_TASK_LINKS_ORGS` lets a task name a record of the CRM (`crm_complete.md` §14,
slice 8a). For each listed org, a member links a task to a lead, a deal, a contact
or a company, and the record shows its tasks. `*` lists every org, and the default
is empty. Empty keeps a CRM link on a task the plain URL of before, and answers 404
on the read of the tasks of a record. A flip back deletes no link, and it hides
each one.

Its one reader is `gateway.routes.crm.flags.task_links_allowed`. Each route asks it.
A reload applies a change. A name in the list spends nothing, so the flip is
`enforcement-flip`.

`CRM_TAX_ID_TERM_ORGS` turns on the tax id term of the CRM (`semantic_model.md`
§10.2, SEM-22). For each listed org, the open questions ask a CRM admin which
text field of the companies holds the tax id. The answer goes in the store of
the money terms. `*` lists every org, and the default is empty. Empty offers no
such question, and the read of the certified field returns None with no SQL.
The org also needs `CRM_QUESTIONS_ORGS`.

Its one reader is `gateway.routes.crm.flags.tax_id_term_allowed`. The questions
read and `routes/crm/questions.certified_tax_id_field` ask it on each call. A
reload applies a change. A name in the list spends nothing, so the flip is
`enforcement-flip`.

`CRM_TOUCH_ORGS` turns on the touch of a lead and a deal (`crm_complete.md` §5,
slice 2a). For each listed org, a web form keeps its tag, its utm keys, its page
and its referrer on the lead or the deal. A conversion copies them to the deal.
The card and the chat read show where the record came from. `*` lists every org,
and the default is empty. Empty writes the columns of before and shows no touch.

Its one reader is `gateway.routes.crm.flags.touch_allowed`. Each write and each
read of one record ask it. A reload applies a change. A name in the list spends
nothing, so the flip is `enforcement-flip`.

`CRM_VALUE_GROUPS_ORGS` turns on the value groups of the CRM
(`crm_complete.md` §5, slice 2b). For each listed org, a CRM admin puts the
lead sources that mean the same into a group. The Leads list, the board, the
totals and the chat then count each approved group as one source. `*` lists
every org, and the default is empty. Empty answers 404 on the group paths, and
the stored groups stay. A saved view that filters by a lead source opens with
no such filter then, and it says so. The view keeps the filter for later.

Its one reader is `gateway.routes.crm.flags.value_groups_allowed`. Each route
and each read asks it. A reload applies a change. A name in the list spends
nothing, so the flip is `enforcement-flip`. The button "Suggest groups" also
needs `crm.value_groups` in `DECIDE_FEATURE_MODES`, and the org in the list of
`CRM_DECIDE_ORGS`.

`DOMAIN_JOIN_ORGS` opens the join of a company by its mail domain
(`signin_and_joining.md` §4.2 and §7, SGN-3). For a listed org, an owner sees
"Who can join" on Settings, and the join of SGN-4 can list the company. `*`
lists every org, and the default is empty. Empty means that
`/admin/organization/domain-join` answers 404. A claim that is on then opens
the company to nobody. The one reader is `acb_common.domain_join_flag`.

A reload applies a change to `DOMAIN_JOIN_ORGS`. Turn `SIGNIN_LANDING_ENABLED`
on first, because the claim trusts the address of the session. SGN-4 must be
live first too. The flip stays OWNER-GATE (`enforcement-flip`), and it needs
the answer of the owner (`OWNER_ONLY_FLAGS`).

`EMAIL_APPROVAL_ASK_ORGS` turns on the approval mark of a Needs Reply thread
(`email_app_master_plan.md` §26, task 6425). For each listed org, the `decide`
request of the thread status also asks whether the mail asks the owner to
approve a thing. A decided status write then stores the answer in
`email_thread_status.approval_ask`. `*` lists every org, and the default is
empty. Empty keeps the request, the stored row and each route answer as
before, and no write names the column. The mark needs `email.thread_status`
in `on` of `DECIDE_FEATURE_MODES`.

⚠️ A switch-off does not clear the column. A mark from the time that the
flag was on stays on the row. It can be old when the flag goes on again. So
before you switch the flag on again for an org after a switch-off,
run this statement for that org. APR-5 owns this step.

    UPDATE email_thread_status SET approval_ask = NULL WHERE organization_id = '<org>';

Its one reader is
`gateway.routes.email.automation.approval_ask.approval_ask_on`. Each status
ask and each status write asks it, so a reload applies to the next one. A
flip stays OWNER-GATE (`enforcement-flip`).

`EMAIL_ATTACHMENT_TEXT_ORGS` stores the text of each file of new mail once
(`mail_intelligence.md` §5.1, MIQ-2, task 5656). For each listed org, a job
reads each file of the mail of the last 24 hours and writes its text to
`email_attachment_texts`. The text route of Email then answers from that row,
with no call to the mail provider. `*` lists every org, and the default is
empty. Empty queues no job, writes no row and keeps the route as before. Only
the storage meter reads the table then. The job also needs `JOB_QUEUE`. A switch-off keeps the stored rows, and
no read serves them.

The flag also opens the pass over the files of older mail (§5.2, MIQ-3, task
5657). An operator starts it with `scripts/backfill_email_attachment_texts.py`,
and no job does. A run for an org that the flag does not hold exits with 2.
⚠️ A run reads the flag at its start only. End the process to stop it.

While `EMAIL_INSIGHTS` is on, the facts job reads the stored text first too
(MIQ-9f, task 6481). A stored scan can then give facts, and each of those facts
says "check this". It costs up to 2 more model calls for a mail with one scan,
and up to 4 more for a mail with 3 scans. A total says how many of its facts
need a check. A scan that reads another figure than the text of its mail is in
no total, and the answer names it (MIQ-9k, `mail_intelligence.md` §5.1).

Its one reader is
`acb_common.email_attachment_text_flag.email_attachment_text_on`. Each sync
cycle, each job and each request ask it, so a reload applies to the next one.
A flip stays OWNER-GATE (`enforcement-flip`). It waits for Q-MIQ-1, the
MIQ-1 gain (R-MIQ-1), task 6595 (a scan in doubt) and the RELEASE of
task 6500.

`EMAIL_DEFAULT_RULES_ORGS` makes the default email rules run by default
(`email_app_master_plan.md` §12.3.13.7, task 5636, owner 2026-12-08). For
each listed org, a mailbox gets the preset rules once after its first sync, at
its next new mail. A Gmail mailbox with no settings row then reads Auto-run ON,
as Outlook and IMAP do. A stored choice still wins. `*` lists every org, and
the default is empty. Empty keeps the behaviour of before: no seed, and a Gmail
mailbox with no row reads OFF. The rules that a seed made stay, and so does an
ON that a settings save stored while the flag was on
(`email_app_master_plan.md` §12.3.13.7 point 4 holds the rollback).

Its one reader is `gateway.routes.email.automation.rules.default_rules_on`.
Each sync cycle asks it, so a reload applies to the next cycle. The flip
starts automatic writes in members' mailboxes. It stays OWNER-GATE
(`enforcement-flip`). After the flip, run
`scripts/seed_default_email_rules.py` once, first as a dry run.

`EMAIL_DRAFT_STALE_BODY_ORGS` keeps a stale draft body out of the chat card
and the send (task 6416). For each listed org, `/drafts/seal`, the held card
and a `/drafts/send` that uses the body read the body of the draft live from
the provider. They use that text, and they write no row. When that read
fails, the route sends nothing. `*` lists every org, and the default
is empty. Empty keeps the behaviour of before.

Its one reader is `gateway.routes.email.draft_body.draft_stale_body_on`. Each
seal and each send asks it, so a reload applies to the next one. A flip stays
OWNER-GATE (`enforcement-flip`).

`EMAIL_IMAP_THREADING_ORGS` turns on the threading of IMAP mail
(`email_app_master_plan.md` §25, task 5648). For each listed org, a new IMAP
mail takes the thread of its conversation from `References` and
`In-Reply-To`, and a parent that arrives late pulls its replies in. `*` lists
every org, and the default is empty. Empty keeps the thread of before: the
mail's own Message-ID. `scripts/rethread_imap_mail.py` refuses an org that the
flag does not list.

Its one reader is `email_ingestion.imap_threads.imap_threading_on`. Each
write of a mail asks it, so a reload applies to the next one. A flip stays
OWNER-GATE (`enforcement-flip`). The flag is one-way after the re-thread job:
with the flag empty again, a re-sync of a stored mail writes the thread of
before back, and the joined threads split.

`EMAIL_LARGE_ATTACHMENT_READ_ORGS` lets the text route of Email read a mail
attachment of more than 15 MB and at most 100 MB (task 6227). For each listed
org, the gateway writes the file to a temp file, and the confined child of
task 6072 reads it in chunks. One large read runs at a time, with no bytes
cache and no OCR. `*` lists every org, and the default is empty. Empty keeps
the 413 above 15 MB.

Its one reader is
`gateway.routes.email.transport.attachments.large_read_on`. Each request asks
it, so a reload applies to the next one. A flip stays OWNER-GATE
(`enforcement-flip`).

`EMAIL_MARK_DONE_ORGS` turns on "Mark done" in the Email app
(`email_app_master_plan.md` §6.6, task 3995). For each listed org, a Done by
hand writes a held status. No automated writer moves a held thread until a new
inbound message arrives. `*` lists every org, and the default is empty. Empty
keeps `POST /email/reply-zero/resolve` and each Reply Zero writer as before.

Its one reader is
`gateway.routes.email.automation.mark_done.mark_done_on`. Each request and
each job asks it, so a reload applies to the next one. A flip stays
OWNER-GATE (`enforcement-flip`).

`EMAIL_OWN_LABEL_ORGS` stops the label learner from learning a label change that
Metorite made (`email_app_master_plan.md` §6.6.1, task 6680). For each listed org,
a label write leaves a note in `email_own_label_changes`, and the next sync reads
it. `*` lists every org, and the default is empty. Empty reads and writes no note.

A flip off keeps the open notes. After a flip on again, each one can judge one
more sync, and then it ends. A label write from before a flip on has no note.

⚠️ Do not flip it before slice S2 of task 6680 is on production, and before the
ledger names migration 863. Before S2, a status write can still teach a false
exclude pattern.

Its one reader is
`gateway.routes.email.automation.own_labels.own_label_on`. Each label write and
each sync ask it, so a reload applies to the next one. A flip stays OWNER-GATE
(`enforcement-flip`).

`EMAIL_SAVE_ATTACHMENT_ORGS` gives `read_email_attachment` the argument
`save_file` (task 5624, FILES-1). For each listed org, `save_file` puts the
original file of one attachment of the member's own mail into the chat's input
folder, so the chat can zip it. `*` lists every org, and the default is empty.
Empty keeps the tool as before, and nothing saves.

Its one reader is `acb_skills.chat_inputs.save_attachment_on`. The tool list of
each run and each call ask it, so a reload applies at the next turn. A flip
stays OWNER-GATE.

`EMAIL_SEARCH_MEANING_ORGS` lets email search find a mail that holds no query
word but is near to the query (`mail_intelligence.md` §5.4, MIQ-5a, task 5690). For each listed org,
`GET /email/search` with `hybrid` and words adds the nearest mail of the
member's own mailboxes to the keyword hits, fused by rank. A hit that only the
meaning found carries `related: true`. `*` lists every org, and the default
is empty. Empty keeps the answer of before, byte for byte.

Its one reader is `acb_common.email_search_meaning_flag.email_search_meaning_on`.
Each search and each `query_inbox` call ask it, so a reload applies to the
next one. A flip stays OWNER-GATE (`enforcement-flip`), and it waits for the
MIQ-1 gain (R-MIQ-1).

`EMAIL_SIGNATURE_EARLIER_CUSTOM_ORGS` keeps the last pasted signatures of a
mailbox (`email_app_master_plan.md` §23.6, SG-3e, task 6757). A draft from
before an edit of the signature then goes out with one signature. `*` lists
every org, and the default is empty. Empty stores nothing, and the draft gets
a second signature, as before. It counts only where
`EMAIL_SIGNATURE_TEMPLATES_ORGS` also names the org. After a flip back to
empty, the stored entries stay until the next layout save of the mailbox.
§23.6 says how to delete them.

Its one reader is `gateway.routes.email.signature.earlier_custom_on`. Each save
and each send ask it, so a reload applies to the next one. A flip stays
OWNER-GATE (`enforcement-flip`).

`EMAIL_STALE_LABEL_ORGS` keeps an act of the member on a mail thread when a
sync brings the old label back (`email_app_master_plan.md` §6.6, task 6501).
For each listed org, such a label teaches the label learner nothing. That holds
when the sync started before the label push of the act ended. `*` lists every
org, and the default is empty. Empty keeps the learner as before.

With the flag off, no act reads or writes the two columns of the rule. An act
from before a flip on has no protection. A flip off and on again is safe: each
status write between the two ends the older act.

The same flag turns on the sweep of part 2b (`automation/label_sweep.py`). In
each sync cycle it sends a label again that the mail server refused.

⚠️ Do not flip it before part 2b of task 6501 is on production. §6.6 lists what
must be true first ("Before the flag goes on").

Its one reader is
`gateway.routes.email.automation.stale_labels.stale_label_on`. Each sync asks
it, so a reload applies to the next one. A flip stays OWNER-GATE
(`enforcement-flip`).

`EMAIL_THREAD_COUNTERPARTS_ORGS` resolves the customer of each mail thread
(`mail_intelligence.md` §6.2, MIQ-9a, task 5663). For each listed org, one job
for each mailbox and night writes `email_thread_counterparts`. `*` lists every
org, and the default is empty. Empty queues no job, opens no session and
writes no row. The job also needs `JOB_QUEUE`, and it reads the edges that
`GRAPH_SWEEP_ORGS` writes. A switch-off keeps the stored rows.

The switch also opens the customer of a fact in `GET /email/insights` and
`query_insights` (MIQ-9b, task 6456). Empty keeps that answer as before, byte
for byte, so no read serves the stored rows.

Its one reader is
`acb_common.email_thread_counterparts_flag.email_thread_counterparts_on`. Each
tick of the seed hook, each job and each read of the facts ask it, so a reload
applies to the next one. A flip stays OWNER-GATE (`enforcement-flip`). It waits for the linked share,
which `scripts/mail_counterpart_share.py` prints with no write.

`FIND_CLAIM_CHECK` turns on the "not found" check of a chat answer
(`find_engine.md` §5.5, FIND-7). Its values are `off`, `shadow` and `on`, and
the default is `off`. The flag is global, but the check acts only for an org
of `FIND_ORGS`, because pass 2 exists only there. It is not a `*_ORGS` or
`*_MODES` key, so a reload does NOT apply it. Set the value, then restart
`acb-gateway`. Its one reader is `acb_common.settings.find_claim_check_mode`.

In `shadow`, the first answer of a run that says a record does not exist
writes one `answer_check.claim` line. The outcome is `shadow_miss` when no
`search_company` answer of the turn shows pass 2, and `shadow_pass` when one
does. The line holds `mode`, `outcome`, `rule`, `searches`, `finds` and
`armed`, and no text. `armed` is true when a `search_company` or
`resolve_name` answer came before the claim, and false when only an app's
search tool ran, or none.

In `on`, the check holds an answer after the first result of any find tool
in the turn, an app's search tool too. Then a claim with no pass 2 gets one
more pass. That pass is the one retry of the run, which the number check of
`CRM_ANSWER_CHECK` spends too. A claim before any find result is not held,
and the line says `unheld_miss`. `shadow` is AGENT-SAFE, and `on` is an
`enforcement-flip` after 7 days of shadow (D-FIND-8).

`FIND_ORGS` turns on the new shape of a `search_company` hit
(`find_engine.md` §3.4, §3.5, §8, FIND-2). For each listed org, each hit says
how it matched (`matched_by`, `covers`, `of`), and the hit with the most of the
query's words comes first. `*` lists every org, and the default is empty. Empty
gives the answer of KR-ZERO, byte for byte. It acts only with `CONTEXT_RECENCY`
on.

The flag also opens the near spelling step of HRD-18b (`find_engine.md` §3.1
rung 3). On a miss, the best hit holds fewer than all the words (§3.3). Then
the search tries each word alone, and the near spelling of up to 3 words. The
near names come from rows that the member can open.

The flag also opens the related records of FIND-3 (`find_engine.md` §3.1
rung 4). The search follows the links of its first 5 hits that are a deal,
lead, contact, person or company. It shows at most 3 records for each hit,
in the answer key `related`. Each record is one that the member can open.

The flag also opens the honest zero, the explain mode and the log line of
FIND-4 (`find_engine.md` §3.6, §3.7). The answer names why the search skipped
each app. A zero answer adds at most 3 "Where else" lines from a closed list,
and no line names a record. No line says that a record does not exist.

`search_company(explain=true)` answers a trace of each step, with no record.
Each search writes one `search.company.ladder` log line. It holds counts,
times, `miss` and `explain`, and no word.

The flag also opens the sender near spelling of `GET /email/messages`, for a
caller that sends `near_sender`. Only `query_inbox` sends it. When
`from_email` finds no mail, the tool tries the near spelling of the sender and
names it. That part needs no `CONTEXT_RECENCY`.

The flag also opens the chat tool `resolve_name` and its route
`GET /search/names` (FIND-5, `find_engine.md` §5.2). The route gives each
person, contact, lead, company and mail sender that holds one name. An org
off the list gets 404. The orchestrator gives the tool only to an org on the
list, so the tool list of each other org does not change. That part needs no
`CONTEXT_RECENCY`. The next chat turn after a reload reads the change.

The flag also opens the family of FIND-6 (`find_engine.md` §5.3, §5.4). Each
find tool of the core list answers a failure as text, and that part needs no
`CONTEXT_RECENCY`. Two parts act only with `CONTEXT_RECENCY` on, because the
search runs its ladder only then. The persona ends its grounding paragraph
with the standing rule. A zero of `search_crm`, `query_inbox` and
`find_tasks` ends with a pointer to `search_company`. The next chat turn
after a reload reads the change.

Its one reader is `gateway.retrieval.find.find_allowed`, and each search
asks it. A reload applies a change. The flip is AGENT-SAFE under the
`enforcement-flip` grant, after the FIND-1 eval.

`FLEET_PLAYBOOK_ORGS` is the second flag of the fleet page and of the prompt
`run_my_fleet` (`orchestration_playbook.md` §6f, FLEET-10a). Both need
`PLAYBOOK_ORGS` too. `*` lists every org, and the default is empty. Its one
reader is `acb_auth.agent_oauth.fleet_playbook_allowed`, and only the edge
calls it. `scripts/flag_flip.py` writes the edge env and restarts the edge.
The flip is owner-only.

`FOCUS_LOG_ORGS` opens the focus-session log of My Day for an org
(`my_day_command_centre.md` §9.3). With the org off the list, each
`/projects/my/focus-sessions` route answers 404 before any database work. A
reload applies it. The flip stays OWNER-GATE (`enforcement-flip`).

`FOREMAN_MAP_ORGS` turns on the read of the Foreman screen for each org
(`metorite_forge.md` §4.2 and §14.2, FORGE-W12a). For a listed org, or for
each org with `*`, a Foreman reads the Agents map and the own machines of its
member (`GET /foreman/map`). Empty, the default, makes the edge door and the
gateway route answer 404 before any read. Its one reader is
`acb_auth.agent_oauth.foreman_map_allowed`, and a reload applies a change on
the gateway. The edge restarts through `scripts/flag_flip.py` (`EDGE_FLAGS`).
On, the token of a machine reads the titles of tasks, so the flip is owner-only
(`enforcement-flip`).

`FORGE_CLI_ORGS` puts the coding CLIs of each machine and their versions on
`GET /agent-machines`, `list_agent_machines` and the Machines panel
(`metorite_forge.md` §20.5, CLI-3a). Off, the default, the read and the panel
are as before. `*` lists every org. Its one reader is
`gateway.routes.projects.forge_checks.forge_cli_allowed`, and only the gateway
reads it. A reload applies a change. The flip stays OWNER-GATE
(`enforcement-flip`).

`FORGE_CLI_UPDATE_ORGS` lets an org admin ask a machine to update one coding
CLI (`metorite_forge.md` §20.6, CLI-3b). Off, the default, the route answers
404, a machine row gets no new key and no order goes to a machine. `*` lists
every org. The act also needs `FORGE_CLI_ORGS` and `AGENT_BOX_HEALTH_ORGS`. Its
one reader is `gateway.routes.projects.forge_checks.forge_cli_update_allowed`,
and only the gateway reads it. A reload applies a change. The flip stays
OWNER-GATE (`enforcement-flip`).

`FORGE_FIX_ORGS` turns on the fix of a bug for each org (`metorite_forge.md`
§9 rule B4 and §14.3, FORGE-12). For a listed org, an agent claim of a task
with an open start order of the kind `fix` must come from a box connection.
That connection holds `projects:read` and `projects:write` only. Its one pin
is the project of the task, and it has no personal tasks. Each child project
of that project is in its `left_out_projects`. Any other agent gets 403
`fix_needs_pinned_connection` on a claim, a start, a takeover or an activity.

The default of `FORGE_FIX_ORGS` is empty, and `*` lists every org. Empty
keeps the claim as before. Its one reader is
`gateway.routes.projects.forge_checks.forge_fix_allowed`, and only the
gateway reads it. A reload applies a change. The flip stays OWNER-GATE
(`enforcement-flip`).

`FORGE_LOG_ORGS` lets an admin of a listed org turn on the work log of agent
sessions (`metorite_forge.md` §23.5, SRV-5a). A Foreman then sends what its
agents said and one line for each step (`POST /foreman/log`). A person who can
open the task reads them (`GET /projects/agent-runs/{run_id}/log`). `*` lists
every org, and the default is empty. Empty means that each route answers 404 and
nothing is stored. The door also needs `AGENT_BOX_HEALTH_ORGS`.

The flag alone stores nothing: the setting of the org (`/admin/agent-work-log`)
is off by default. The one reader is `acb_auth.agent_oauth.forge_log_allowed`. A
reload applies a change on the gateway. The edge restarts through
`scripts/flag_flip.py` (`EDGE_FLAGS`). The flip stays OWNER-GATE
(`enforcement-flip`). The daily delete runs only while `JOB_QUEUE` is on.

`FORGE_ORGS` turns on the start order of Metorite Forge for each org
(`metorite_forge.md` §4 and §14.2, FORGE-3). For a listed org, a member orders
a start of a coding agent at one of their own seats through
`POST /projects/tasks/{task_id}/starts`, and reads the orders of a task
through the GET of the same path. A member also starts the lost jobs of an own
machine again, through `/projects/agent-seats/{connection_id}/lost-jobs`
(FORGE-10a). When a machine is silent and an answer waits, the member starts
that agent again through `/projects/agent-seats/silent-jobs` and
`/projects/agent-runs/{run_id}/restart-silent` (FORGE-4c). `*` lists every org, and the default is empty. Empty means each of
these routes answers 404 before any read. Its one reader is
`gateway.routes.projects.forge_checks.forge_allowed`, and only the gateway
reads it. A reload applies a change. The flip stays OWNER-GATE
(`enforcement-flip`), and FORGE-11 is the flip task.

`GET /agent-access/connections` asks `forge_allowed` too, and gives the answer
as `quick_start` (FORGE-9a). With it on, "Ask an agent" on one card needs no
text.

`FORGE_PLACES_ORGS` groups the "Where to run" picker for each listed org
(`metorite_forge.md` §19, CLD-1). A member of a listed org can also store a
Claude cloud place (CLD-3a), and start a task there with a prompt that they
send on claude.ai (CLD-3b). That record holds no credential and opens no run.
Off, the default, the read and the picker are as before, and
`/agent-access/cloud-places` answers 404. `*` lists every org. Its one reader is
`gateway.routes.projects.forge_checks.places_allowed`, and only the gateway
reads it. A reload applies a change. The flip stays OWNER-GATE
(`enforcement-flip`).

`FORGE_PLAYBOOK_ORGS` is the second flag of the topic `foreman` and of its text
in the prompt `set_up_agent_team` (`metorite_forge.md` §14.1, FORGE-2). It needs
`PLAYBOOK_ORGS` too. `*` lists every org, and the default is empty. Its one
reader is `acb_auth.agent_oauth.forge_playbook_allowed`, and only the edge
calls it. `scripts/flag_flip.py` writes the edge env and restarts the edge. A
reload applies a change.

`FORGE_READY_ORGS` shows a machine as ready only when an agent can start there
now (`metorite_forge.md` §21, FORGE-READY). For a listed org, each place of
`GET /agent-access/connections` gets `ready`, and `left` says what to do when it
is false. A start on a place that is not ready gets 409, and it writes no run. A
waiting start is taken only when the machine passes the same rule.

The default of `FORGE_READY_ORGS` is empty, and `*` lists every org. It needs
`FORGE_ORGS` too. Its one reader is
`gateway.routes.projects.forge_checks.forge_ready_allowed`, and only the gateway
reads it. A reload applies a change. The flip stays OWNER-GATE
(`enforcement-flip`). Before the flip, each Foreman in use must send
`takes_tasks`. Else it gets no order.

`FORGE_STEER_ORGS` turns on the reach of a live session for each org
(`metorite_forge.md` §11.9, FORGE-STEER). For a listed org, the program that
started a session reports how to reach it with `report_session_reach`. A member
then sees "Open session" on their own run. The gateway and the edge both read
it, so set it in both env files. The one reader is
`acb_auth.agent_oauth.forge_steer_allowed`, and the default is empty. A reload
applies a change. The flip stays OWNER-GATE (`enforcement-flip`).

`GITHUB_APP_ORGS` turns the Metorite GitHub App on for each named org
(`agent_coordination.md` SW-53). `GITHUB_APP_ENABLED` stays the master, and a
reload does not apply the master. With the master on, an empty list turns
every org off. Its one reader is
`gateway.connections.github_app.github_app_org_allowed`. The webhook, the
connect routes, the poll and `github.installation_of` ask it, so the lazy
readers follow the list too. A reload applies a change, and the flip stays
OWNER-GATE (`enforcement-flip`).

`GITHUB_WRITEBACK_ORGS` lets Metorite post one comment at each step of a
GitHub issue, and close the issue at Live (`software_factory.md` §4.3, SF-8a).
Empty is off, the default. Its one reader is
`gateway.github_writeback.writeback_org_listed`. The org must also pass
`GITHUB_APP_ORGS`, and the repo must opt in. Off, nothing queues a job, and the
handler of `github.writeback` sends nothing. A reload applies a change. The
flip is owner-only (`enforcement-flip`), because it writes to a third party.

`GRAPH_CONNECTION_ORGS` turns the Zoho Books customers of each listed org
into graph nodes (`knowledge_graph.md` §9, KG-20). Each night one job reads the
customers through `org_read`, and writes `books_customer` edges that hold ids
only. Its one reader is
`gateway.kb_entities.graph_connections.connection_allowed`. The job also needs
`GRAPH_SWEEP_ORGS` and `API_CONNECTIONS_ORGS`. A reload applies a change at the
next seed. The flip is AGENT-SAFE under the `enforcement-flip` grant, after
the owner sees the first live Zoho consent.

`GRAPH_KEYS_ORGS` turns on the exact keys of KG-21 in the graph sweep
(`knowledge_graph.md` §9). For each listed org, the sweep reads a phone in
E.164 form, and a number that 5 records or more share links nothing. Its
one reader is `gateway.kb_entities.graph.keys_allowed`. The sweep also needs
`GRAPH_SWEEP_ORGS`. A reload applies a change at the next sweep. The flip is
AGENT-SAFE under the `enforcement-flip` grant.

`GRAPH_NAME_MATCH_ORGS` turns on the name scorer of KG-22a in the graph sweep
(`knowledge_graph.md` §8). For each listed org, the sweep scores each
AMBIGUOUS set of an email by name, domain and company, with fixed weights.
The pick row stays AMBIGUOUS, and only its confidence takes the score, so
search shows no pick. `*` lists every org, and the default is empty.

Its one reader is `gateway.kb_entities.graph.name_match_allowed`. The sweep
also needs `GRAPH_SWEEP_ORGS`. A reload applies a change at the next sweep.
The owner approves the flip (D218.5).

`GRAPH_REVIEW_ORGS` opens the graph review routes of KG-23a
(`knowledge_graph.md` §8). For each listed org, a holder of `knowledge:manage`
reads the candidate sets of the AMBIGUOUS links, confirms one candidate, and
removes or restores a link. `*` lists every org, and the default is empty.
Empty answers 404 on each route. Its one reader is
`gateway.kb_entities.graph.review_allowed`. A reload applies a change at the
next request. The flip is AGENT-SAFE under the `enforcement-flip` grant. The
screen of KG-23b needs owner preview first.

`GRAPH_SEARCH_ORGS` adds the stored edges of `kb_links` to the related records
of `search_company` (`knowledge_graph.md` §9.1, CI-R1b). For each listed org,
the related step reads the edges of the best hits, and each app opens a
neighbour as the member. `*` lists every org, and the default is empty. Empty
reads no edge, and the answer is the one of FIND-3. It acts only with
`FIND_ORGS` and `CONTEXT_RECENCY` on. Its one reader is
`gateway.kb_entities.graph.search_allowed`. A reload applies a change. A name
in the list spends nothing, so the flip is `enforcement-flip`.

`GRAPH_STUDIO_ORGS` puts the Studio records of each listed org into the graph
(`knowledge_graph.md` §4.1, BRAIN-7). The nightly sweep writes one edge of ids
for each relation field that names a core record. Company search opens such a
record as the member. Its one reader is `gateway.kb_entities.graph.studio_allowed`.
The sweep also needs `GRAPH_SWEEP_ORGS`. A reload applies a change at the next
sweep and at the next search. The owner approves the flip.

`HOME_TOOLS_ORGS` gives the chat of each listed org the five Home tools
(`chat_parity.md` §6.4, PAR-8b, task 3903). They read the Home feed, Needs
you, the brief, the quick find and the Home settings. They change a Home card,
a Home setting and the default sidebar, and send a test notification. `*`
lists every org, and the default is empty. Empty means no chat holds the
tools, and the tool count does not move.

Its one reader is `acb_skills.home_tools.home_tools_on`. The build of the
orchestrator asks it at the start of each run, so a reload applies to the next
run. Any value other than empty is OWNER-GATE, and only the owner flips it.
The five tools join each request, so the flip takes the trade of the tool cap
in `chat_parity.md`, PAR-8b facts for the owner.

`INTEGRATIONS_CATALOG_ORGS` shows the new integrations catalog in the console
of each listed org (task 4701). `*` lists every org, and the default is empty.
Empty draws the catalog for no org. The flag opens no data and no route. Its
one reader is
`gateway.integrations_catalog_flag.integrations_catalog_allowed`, and each
shell read asks it. `GET /auth/me/shell` serves the answer as
`integrations_catalog`, so a reload applies at the next shell read. The flip
is owner-only until the owner approves the captures (D145, `work_plan.md` §6.0
D4).

`INTEGRATION_ACCESS_ORGS` opens the two admin routes that set who can use each
integration (`integrations_console.md` §3.9.4, ACC-1). Off,
`GET /admin/integration-access` and `PUT /admin/integration-access/{service}`
answer 404, and the console shows no control. `*` lists every org, and the
default is empty. The flag gates the routes only. The access read applies a
stored rule whatever the flag says. So when the flag goes off, no member gets
an integration back.

Its one reader is `gateway.routes.admin._common.integration_access_allowed`.
Each request asks it, so a reload applies at once. The flip waits for the
owner preview, and it stays OWNER-GATE (`enforcement-flip`).

`ITEM_CHAT_ORGS` opens the one chat of a My Day item
(`proactive_reach.md` §19.1, NDG-3). Empty, the default, is off, and
`POST /shell/feed/open-chat` answers 404. Its one reader is
`gateway.routes.shell.item_chat.item_chat_allowed`. A reload applies a change.
The flip stays OWNER-GATE (`enforcement-flip`).

`LINK_CONNECTOR_ORGS` opens the pairing of a local connector
(`integrations_console.md` §3.8.4, LNK-2). Off for an org, the approve form of
the console answers 404 for its admins. With the list empty, the two public
routes of the agent edge, `/connectors/pair/start` and `/connectors/pair/poll`,
answer 404 too. `*` lists every org, and the default is empty.

Its two readers are `acb_auth.connector_pairing.link_connector_allowed` and
`link_connector_any`. Each request asks them, so a reload applies at once in
the gateway. The edge reads its env file at start only. So the key is in
`EDGE_FLAGS`, and `scripts/flag_flip.py` writes it into the root `.env` and
`apps/services/agent_edge/.env`. Then it sends SIGHUP to the gateway and
restarts `acb-agent-edge`. The edge gate needs `agent_access_enabled` on too.
Only the owner flips it (`--owner-approved`), because a pairing gives a
program on a customer's machine read access to the books.

`MAIL_HEALTH_ORGS` turns on the hourly mail health check
(`email_app_master_plan.md` §24, DIG-2, task 5253). For each listed org, the
job reads each mailbox for six classes of broken row. It files one task for
each finding on the operator's board in My Email. `*` lists every org, and the
default is empty. Empty seeds no job, and a job that is already queued reads
nothing.

Its readers are `gateway.mail_health.health_orgs` and
`gateway.mail_health.org_enabled`. The seed and each job ask them, so a reload
applies at the next hour. The job also needs `MAIL_HEALTH_ORG_ID` and
`MAIL_HEALTH_PROJECT_ID`. They are not `*_ORGS` keys, so a change to them needs
a restart. With either one empty, the job files nothing. The owner answers
DIG-Q1 first. A flip stays OWNER-GATE (`enforcement-flip`).

`MAIL_SEARCH_BITS_ORGS` changes how the vector read of a large mailbox finds
its candidates (task 6214). For each listed org, the read computes the Hamming
distance of each vector of the mailbox, from the table `email_embedding_bits`.
It no longer uses the HNSW index of migration 733. `*` lists every org, and the
default is empty. Empty keeps the old read, with the same SQL text.

The flag turns on no read by itself. Company search and the Email search need
`MAIL_SEARCH_VECTOR_ORGS` too, and the Sent examples of a draft need
`MAIL_SENT_VECTOR_ORGS`. A scope of up to 5,000 vectors keeps the exact read.

Its one reader is `gateway.routes.email.transport.search.bits_read_allowed`.
Before a flip, run `scripts/backfill_email_embedding_bits.py` until its
`--count` mode reads `missing=0` for each org. The read does not find a mail
whose vector has no row in the table. The steps are in `find_engine.md` §3.2. A
reload applies a change. The flip stays OWNER-GATE (`enforcement-flip`).

`MAIL_SEARCH_INDEX_ORGS` turns on the keyword index of mail (`FS-5b`, task
5873, D264). For each listed org, a keyword read of `GET /email/messages` and
of `GET /email/search` gets its candidates from the function
`email_search_ids` of migration 670. That function reads the GIN index of
migration 671 as its owner. The route then reads the page with its own SQL,
as the app role, with one more clause on the ids. `*` lists every org, and
the default is empty. Empty keeps the old read, with the same SQL text.

Its one reader is `gateway.routes.email.transport.fts_index.index_allowed`. A
list of 1000 ids or more, or a call that fails, takes the old read. A read
with the ids takes no FS-2 window.

Apply migrations 670 and 671 before a flip. The role of the gateway must hold
EXECUTE on the function. A reload applies a change. The flip stays OWNER-GATE
(`enforcement-flip`).

`MAIL_SEARCH_VECTOR_ORGS` turns on the new vector read of company search
(task 6027). For each listed org, `semantic_messages` keeps the mailboxes,
the folders and the date inside the read. A scope of up to 5,000 vectors is
read exactly. A larger scope reads the HNSW index of migration 733 and
re-ranks its candidates by the exact distance. `*` lists every org, and the
default is empty. Empty keeps the old read, with the same SQL text.

Its one reader is `gateway.routes.email.transport.search.vector_read_allowed`.
Apply migration 733 before a flip. With no index, the read sorts the whole
scope, and company search names the meaning half `timed_out`. A reload
applies a change. The flip stays OWNER-GATE (`enforcement-flip`).

`MAIL_SEARCH_WINDOWS_ORGS` turns on the windowed full-text mail read of the
chat (`FS-2`, task 5829). For each listed org, `query_inbox` with `query` reads
mail in windows of `received_at`, newest first: 30 days, 90 days, 365 days,
then the rest. A read stops when the page is full or after about 12 s. The
answer then carries `total_exact` and `searched_back_to`, and the total of a
partial read means "at least". `*` lists every org, and the default is empty.
Empty keeps the old read.

Its one reader is `gateway.routes.email.transport.windows.windows_allowed`. Only
the chat sends `newest_first_budget_ms`, so the Mail UI list never changes. A
reload applies a change. The flip stays OWNER-GATE (`enforcement-flip`).

`MAIL_SENT_VECTOR_ORGS` moves the Sent examples of a draft to the vector read
of `MAIL_SEARCH_VECTOR_ORGS` (task 6178). For each listed org, `_read_sent_fewshot` reads the Sent mail of
the mailbox on the same two paths. A read that passes its limit gives no
examples, and the draft goes on. `*` lists every org, and the default is empty.
Empty keeps the old read, with the same SQL text.

Its one reader is `gateway.routes.email.transport.search.sent_vector_allowed`.
Apply migration 733 before a flip, and measure the read on the largest mailbox
first. A reload applies a change. The flip stays OWNER-GATE
(`enforcement-flip`).

`MAPS_ORGS` turns on the map of a Studio screen and of the chat (STU-MAPS
MAPS-1a D1, task 6249). For each listed org, the tile and boundary routes of
`/maps` answer, and the shell read says `studio_maps: true` when
`STUDIO_CODE_FIRST_ORGS` holds the org too. `*` lists every org, and the default
is empty. With it and `CRM_MAP_ORGS` both empty, each route of `/maps` answers
404.

Its readers are `acb_common.maps_flag.maps_on` and `tiles_on`. Each request asks
them, so a reload applies a change. The flip stays OWNER-GATE
(`enforcement-flip`), after the owner preview of MAPS-1a.

The path of the street map file, `MAPS_PMTILES_PATH`, is not a per-org list. A
change to it needs a restart.

`MAPS_PLACE_ORGS` turns on a place name on a map of the chat (STU-MAPS MAPS-3a
D1, task 6251). For each listed org that also has the tiles on, `POST
/maps/place` answers. The chat also holds the tool `map_place`, and `show_map`
and `map_route` take a city or a PIN code. `*` lists every org, and the default
is empty. Off, the route answers the one 404 body.

It also turns on the place search of a Studio screen (MAPS-3b, task 6452). The
shell read says `studio_maps_place: true` when `MAPS_ORGS` and
`STUDIO_CODE_FIRST_ORGS` hold the org too. It does not need `MAPS_ROUTE_ORGS`.

Its one reader is `acb_common.maps_flag.place_on`. Each request asks it, so a
reload applies a change. A place comes from the table of the gateway, and
nothing leaves Metorite. The flip stays OWNER-GATE (`enforcement-flip`). One
flip opens the chat and the screens, so the owner preview shows both.

`MAPS_ROUTE_ORGS` turns on the road route of a Studio screen, and the chat tool `map_route` (STU-MAPS MAPS-2
D1, task 6250). For each listed org that also has the tiles on, `POST
/maps/route` answers. The shell read says `studio_maps_route: true` when
`MAPS_ORGS` and `STUDIO_CODE_FIRST_ORGS` hold the org too. `*` lists every org,
and the default is empty. Off, the route answers the one 404 body.

Its one reader is `acb_common.maps_flag.route_on`. Each request asks it, so a
reload applies a change. A route sends the coordinates of its points to
openrouteservice (HeiGIT), a third party. So the flip is owner-only, and the
privacy notice names the processor first.

The key of the router, `MAPS_ORS_API_KEY`, is not a per-org list. It goes to the
box through the secrets drop (`app-env`), and a change needs a restart. On Aroh,
do not flip this flag by hand. The render writes `*` when Secret Manager holds a good
key, and else an empty list (`deploy/gcp/MAP_ROUTES.md`).

`MCP_CALL_PACE_ORGS` sets the pace of the chat's calls to each MCP server
(`chat_connected_systems.md` §3.5, task 7193). For each listed org, at most 4
calls of a run go to one server at the same time. A server that answered 429
gets one call at a time. A read that gets a 429 waits and goes again, inside a
cap, and a write goes out one time. A 429 of a call then ends no other call of
the turn.

`*` lists every org, and the default is empty. Empty keeps the path of main.
Its one reader is `orchestrator._mcp_busy.pace_org_allowed`, which
`attach_mcp_tools` asks on each turn, on the run's org. A reload applies a
change. The flip stays OWNER-GATE (`enforcement-flip`).

`MCP_CONNECT_RETRY_ORGS` changes how the chat connects its MCP servers
(`chat_connected_systems.md` §3.6, CSY-11). For each listed org, the servers
of a turn connect at the same time, 8 at a time in name order. The whole step
ends within 15 s. A timeout or a transport fault gets one more try in the
time left. A 401, a 403, a guard refusal and a Stop get no retry.

`*` lists every org, and the default is empty. Empty keeps the old path: one
server after another, 10 s each, and no retry. One `mcp.connect_retry` line
names the outcome of each retry.

Its one reader is `orchestrator._maf_mcp.connect_retry_org_allowed`, which
`attach_mcp_tools` asks on each turn, on the run's org. A reload applies a
change. The flip stays OWNER-GATE (`enforcement-flip`).

`MCP_FILE_UPLOAD_ORGS` lets an outside agent attach a file to a task
(`metorite_forge.md` §11.7, FORGE-W6): a PDF, an Office file, a ZIP, a text
file or an image. Off, the MCP edge hides `attach_task_file`, the upload door
`/files/upload` answers 404, and the gateway takes no such file of a signed
agent. A person's upload in the app does not read it. Its one reader is
`acb_auth.agent_oauth.file_upload_allowed`, and the gateway and the agent edge
both ask it. The edge reads its flags at start. So set the same value in the
env file of both units, reload `acb-gateway`, and restart `acb-agent-edge`.
`scripts/flag_flip.py` does all of that. Flip it only after the release that
installs the Caddyfile of this slice, because the old one refuses a file over
6 MiB. The flip stays OWNER-GATE (`enforcement-flip`).

`MCP_IMAGE_UPLOAD_ORGS` lets an outside agent upload an image to a task and
put images on a question (`external_agent_access.md` §12.9, CIV-14b). Off, the
upload of a signed agent answers 404 and `attachment_ids` answers 422, and the
MCP edge maps both to one fixed text (`tools.TEXT_IMAGES_OFF`). A person's upload
in the app does not read it. Its one reader is
`acb_auth.agent_oauth.image_upload_allowed`. The gateway asks it at each call,
so a reload applies a change there. The agent edge asks it too (CIV-14b fix
round 1). It hides `upload_task_image` for an org off the flag, and
`ask_on_task` checks it before a run starts. Since fix round 2, a body over
1 MiB of an org off the flag gets the 413 of the old cap, with no slot and no
read. The edge reads its flags at
start. So set the same value in the env file of both units, reload
`acb-gateway`, and restart `acb-agent-edge`. The flip stays OWNER-GATE
(`enforcement-flip`).

`MCP_LINK_LAZY_ORGS` attaches a `link` server from memory (task 7228). A `link`
server is a program on a customer's machine. The first attach is live, and the
process keeps its answers for 12 hours. A later turn sends nothing to the
program until the model calls one of its tools. That call connects first and
reads the live list, before the permission gate. A tool with another schema or
other hints does not run, and the program then attaches live for 1 hour. One `mcp.link_wake` line names the server, the result and the ms.

`*` lists every org, and the default is empty. Empty keeps the live attach of
each turn. Its one reader is `orchestrator._maf_mcp.link_lazy_org_allowed`, on
the run's org. A reload applies a change. The flip stays OWNER-GATE
(`enforcement-flip`).

`MCP_LIST_CACHE_ORGS` keeps the `tools/list` answer of each MCP server of a
chat in the memory of the process for 300 s (task 6410). The first load of a
later run of the same org and the same server config takes it, so the connect
waits for `initialize` only, and sends no ping and no list. A server with a skill pin
and a `link` row always read the live list. The cache key holds the org, so
one org never reads the list of another. One `mcp.list_cache` line names the
server, the hit and the ms of the connect.

`*` lists every org, and the default is empty. Empty keeps the old path, and
nothing reads or writes the cache. Its one reader is
`orchestrator._maf_mcp.list_cache_org_allowed`, which `attach_mcp_tools` asks
on each turn, on the run's org. A reload applies a change. The flip stays
OWNER-GATE (`enforcement-flip`).

`MCP_MAIL_PRECEDENCE_ORGS` turns on the precedence rule of a connected server
over a sticky mail pack (`chat_connected_systems.md` §3.4, CSY-4). For each
listed org, a turn whose words name an attachable MCP server evicts each sticky
mail pack, so the server attaches. It acts only when the chat's mail mark reads
set. `*` lists every org, and the default is empty. Empty keeps the choice of
main.

Its one reader is `acb_skills.egress.mcp_mail_precedence_on`, which
`tool_packs.choose` and `_tool_injection._with_server_words` ask on each turn,
on the run's org. A reload applies a change. Any value other than empty is
owner-only (`work_plan.md` §6 D4), and the §3a window does not open it.

`MCP_SERVER_HEALTH_ORGS` turns on the health of each MCP server
(`chat_connected_systems.md` §3.6 and §3.7, CSY-12). For each listed org, a
turn writes the last answer and each failed connect of a server in the tenant
Redis. After 3 failed turns in a row within 15 minutes, the breaker opens. A
turn then skips the connect for 2 minutes, and one turn tries it again. The
admin who connected the server gets one bell row for each outage.

`*` lists every org, and the default is empty. Empty reads and writes nothing
in Redis, and the Integrations row stays as before. The shell source is still
registered, so its `sources.mcp_health` reads `"absent"`. Its kind counts in
`MAX_KINDS` of the My Day settings in both states.

Its one reader is `acb_common.mcp_health.health_org_allowed`. The chat asks it
on the run's org, and the console and the bell ask it on the session's org. A
reload applies a change. The flip stays OWNER-GATE (`enforcement-flip`).

`MCP_TEST_STATE_ORGS` lets the Integrations console show the last Test of an
MCP row (`integrations_console.md` §7.2, INT-WALK-2). For a listed org, a
connected MCP row says "Not tested yet" until a Test passes, and "Test failed"
after a Test that failed. Off, the row says "Connected" from its status. The
Test stores its result with the flag on or off.

Its one reader is
`gateway.routes.integrations_connections.mcp_test_state_allowed`. A reload
applies a change. The flip stays OWNER-GATE (`enforcement-flip`).

`MCP_URL_MASK_ONLY_ORGS` keeps only the mask of an MCP server URL in
`provider_meta.url` (`integrations_console.md` §3.4, INT-SEC-1 release 2, task
5356). It acts only for an org that `MCP_URL_SEALED_ORGS` also lists. For such
an org, each writer of the URL writes the mask, `url_sealed: true` and a
random `url_ref`. The move of an old `mcp_servers` row also clears the URL of
that row. `*` lists every org, and the default is empty. Empty writes what
release 1 wrote.

The flag alone changes only the rows that a writer saves. A row that nobody
saves keeps its full URL in the meta until the strip runs. Do these steps in
this order for each org:

1. Turn on `MCP_URL_SEALED_ORGS` for the org.
2. Run `scripts/mcp_seal_urls.py --org <id> --apply`. It seals the URL of each row in its blob.
3. Turn on `MCP_URL_MASK_ONLY_ORGS` for the org.
4. Run `scripts/mcp_seal_urls.py --org <id> --strip --apply`. It writes the mask-only meta.

Each run without `--apply` is a dry run that only counts. The strip changes
only a row whose blob seals the URL. It skips each other row and counts it
by its kind. `not_sealed`: the blob seals no URL. `unreadable`: the blob does
not open. `mismatch`: the meta URL is not the sealed URL or its mask.

The strip seals the full OAuth `resource` of a row in the blob, and keeps
only its mask in the meta. It clears the URL of the old `mcp_servers` row
too.

After step 4, a skipped row still holds its full URL in the meta. Repair it
by its kind:

- A header row: an admin saves it again. The save writes the mask-only meta.
- An OAuth row with `not_sealed` or `unreadable`: the admin gives a new
  consent, then you do step 4 again. A new consent seals the URL, but
  `meta.url` stays full until the strip runs again.
- An OAuth row with `mismatch`: an admin saves it, then you do step 4 again.
  A new consent does not repair it, because the consent keeps the meta URL.
- A save alone never repairs an OAuth row. A save never changes the plain
  `resource`. A save of an OAuth row whose blob does not open keeps the full
  `meta.url`.

Two kinds of old `mcp_servers` row keep their URL after step 4:

- A row that the move never moves: a name that fails `NAME_RE`, or a
  transport that is not HTTP. If the registry holds no server of that name,
  no step clears its URL.
- The old row of a server that the strip skipped. The next read of the MCP
  servers of the org clears its URL. With both flags on, the move clears the
  URL of each old row whose name the registry holds.

Release 3 will drop the `mcp_servers` table. It is not built.

Its one reader is `gateway.connections.mcp.mcp_url_mask_only_listed`. A reload
applies a change. The flip stays OWNER-GATE (`enforcement-flip`), and so does
each run of the script on production.

`MCP_URL_SEALED_ORGS` seals the full URL of an MCP server in the encrypted
blob of its row (`integrations_console.md` §3.4, INT-SEC-1 release 1, task
4722). For a listed org, each writer of the URL seals it beside the headers or
the OAuth tokens, and still writes it to `provider_meta.url`. `*` lists every
org, and the default is empty. Empty writes what main wrote before. Each
reader prefers a sealed URL with the flag on or off.

Its one reader is `gateway.connections.mcp.mcp_url_sealed_allowed`. A reload
applies a change. The flip stays OWNER-GATE (`enforcement-flip`).

`MEMBER_ACTIONS_ORGS` turns on the act record of each listed org
(`personalization.md` §19.4, MM-1). The email send, reply, forward, mark done,
archive, snooze and label of a member then write one row of `member_action`.
A row holds no subject and no body. `*` lists every org, and the default is
empty. Empty writes no row.

Its one reader is `acb_common.member_actions.enabled_for`, which the writer
asks on each act, on the org of the session. A reload applies a change. Before
you add an org, turn on `JOB_QUEUE`, because the prune job deletes the rows
after 180 days. The profile must also be on for the org:
`ASSISTANT_PROFILE_ENABLED` on, and `ASSISTANT_PROFILE_ORGS` empty or with the
org in it. Without the profile, the member cannot see or turn off `learning`.

`MEMBER_USAGE_ORGS` turns on the usage report of Organisation for each listed
org (`launch_surface.md` §12, ORG-USAGE, D273). A holder of `admin:audit:read`
then sees the Usage tab, with the counts of each member for the last 7 days.
The report shows no message text and no title. `*` lists every org, and the
default is empty. Empty: `GET /admin/usage/members` answers 404, and the tab
does not draw.

Its one reader is `gateway.routes.admin._common.member_usage_allowed`, on the
org of the session. A reload applies a change. Only the owner flips it, by
gate `enforcement-flip`. Before the flip for a customer org, the org gives each
member the notice, and a person measures the read on production
(`launch_surface.md` §12.8, item (o), and §12.9, Q-USAGE-2).

`MY_DAY_CHAT_ORGS` turns on the chat source of My Day
(`chat_run_continuity.md` §8, WAIT-1a). For each listed org, a chat whose
question waits on a member shows as a card in the feed of that member. It also
needs `CHAT_DURABLE_ASKS`, and `MY_DAY_PROVIDERS` must list `chat`.

⚠️ The flag also opens Reach for these cards. `gateway/reach/loop.py` reads the
same feed, and `agent_asks` has the class `interrupt`. So a member with Reach on
(`REACH_ENABLED`, `REACH_ORGS` and `REACH_MEMBERS`) can get a WhatsApp message
for a chat question.

`*` lists every org, and the default is empty. Its one reader is
`acb_common.chat_continue_flag.my_day_chat_allowed`, and it fails closed. Each
read of the feed asks it, and the read cache keys on it. So a reload applies at
once. A flip stays OWNER-GATE (`enforcement-flip`).

`MY_DAY_LEARN_ORGS` lets the My Day feed of each listed org learn from the
member (`proactive_loop.md` §7.2, LOOP-4a). The feed reads the kind mutes of
the member, and it adds the affinity of each kind to the score. A needs card
goes to Later at worst, and the bell does not change. `*` lists every org, and
the default is empty. Empty gives the answer of before, byte for byte.

The flag also adds `why_seen` to each card of the feed answer (LOOP-4b). It is
a list of sentences that code writes, and My Day shows them under "Why am I
seeing this". A failed state read or learned read gives no `why_seen`.

The reach loop, the briefs and the chat brief read the same learned feed. So
a kind that the member mutes leaves them too. A muted needs card in Later is
no interrupt, and it is in no brief.

The flag also lowers a reach class for one member (LOOP-5,
`proactive_loop.md` §7.3). When the member marks 3 cards of a kind "Not
useful" in 30 days, that kind goes one class lower for that member only. So
an `interrupt` kind waits for the brief. The member's own requests and the
reminder kinds never move, and no path raises a class. The card stays in
the feed and in the brief.

Its one reader is `gateway.routes.shell.state.learn_allowed`, and each feed
read asks it. The read cache keys on the flag, so a flip misses at once. A
reload applies a change. The flip is `enforcement-flip`, and it waits for the
owner preview (D218).

`NEW_CHAT_ITEMS_ORGS` turns on the open items in a new chat
(`proactive_reach.md` §19.2, NDG-1). For each listed org, a new chat shows the
count and at most 3 items of the "Needs you" group of My Day. It calls no model.

The same list shows a chat question that got too old to answer, with "Ask again"
(NDG-2). That part also needs `CHAT_DURABLE_ASKS`, `MY_DAY_CHAT_ORGS`, and `chat`
in `MY_DAY_PROVIDERS`. Each feed read asks it, and the read cache keys on it.

⚠️ Read the limits of "Ask again" before a flip (`proactive_reach.md` §19.2). An
open question can leave My Day with no word, when the member settles another
card in the same chat. In a rare case, the item offers an act that already ran.
A second run always needs a new yes. WAIT-2 (task 7254) names the chat on the
card, and it comes first.

`*` lists every org, and the default is empty. Its one reader is
`acb_common.chat_continue_flag.new_chat_items_allowed`, and it fails closed.
`GET /auth/me/shell` asks it at each call, so a reload applies at once. A flip
stays OWNER-GATE (`enforcement-flip`).

`NOTES_AUTO_DISPATCH_ORGS` turns on the background dispatch of Notes action
items for each listed org (`note_taker_app.md`, task 4778 slice B2). After
notes generation, the confident drafts of a meeting dispatch in the org of
the meeting, under RLS. An email item becomes a mailbox draft only, and the
hold of task 4829 still applies.

`*` lists every org in `NOTES_AUTO_DISPATCH_ORGS`, and the default is
empty. Empty means `auto_dispatch` returns `flag: off` and reads no item.
Its one reader is `gateway.routes.notes.dispatch.auto_dispatch_allowed`. A
reload applies a change. The flip stays OWNER-GATE (`enforcement-flip`),
after the owner preview.

`OPS_APPS_ORGS` turns on the listings of the Operations apps
(`operations_apps.md` §11 and §13, OPM-1). For each listed org,
`GET /studio/templates` lists the `operations` listing, and
`POST /studio/packages/from-template` installs it. `*` lists every org, and the
default is empty. Empty leaves the listing out of the list, and an install of
it answers 422 `unknown_template`. A publish of a draft with its id answers 422
too. **A flip needs both flags.** The list, the install and the publish serve
the listing only to an org on `OPS_APPS_ORGS` and on `STUDIO_LOGIC_ORGS`
(OPM-1c). Its posting action is the logic module `ops_post_stock`.

Its one reader is `gateway.routes.studio.flags.ops_apps_allowed`. Each route
asks it on each call. A reload applies a change. A name in the list spends
nothing, so the flip is `enforcement-flip`.

`ORG_DOCUMENT_DETAILS_ORGS` turns on the company details form of each listed
org (`organization_identity.md` §4a, OI-6a, task 7092). A holder of
`admin:settings:manage` then sees the tab "Company details" of Organisation. The
form holds the addresses, the GSTINs, the bank and the terms that a quote
prints. `*` lists every org, and the default is empty. Empty:
`/settings/document-details` answers 404, and the tab does not draw. The saved
details stay when the flag goes off.

Its one reader is `gateway.document_details.details_allowed`, on the org of the
session. A reload applies a change. The flip is `enforcement-flip`, after the
owner preview.

`OWN_RECONNECT_ORGS` shows a row on My Day and in the bell for each own mailbox
or calendar that needs a new sign-in (`onboarding.md` §12.5, OB-16a, task 1357).
The row goes to the member who owns the account, and it opens the screen with
the Reconnect button. `*` lists every org, and the default is empty. Off, the
sources `own_mailboxes` and `own_calendars` read `absent` and send no SQL. The
calendar rows also need `CALENDAR_SYNC_READ`. Its one reader is
`gateway.own_reconnect.own_reconnect_on`, and a reload applies at the next call.
The owner approves the flip (D218).

`PACKAGE_HOST_ORGS` opens `GET /shell/manifest` (`package_host.md` §10). It
also selects the orgs where the daily expiry tick may delete installs
(PKG-10b). A reload that widens it to `*` widens the delete to every org at
the next tick. The owner must treat a change of this list as part of the
expiry decision. `PACKAGE_EXPIRY_ENABLED` does not reload. Only a restart
changes it.

`PERM_READ_GRANT_ORGS` turns on one grant at connection (PERM-1, task 5527,
`agent_architecture.md` §12.2 WS-8c item 34). For each listed org, a READ of a
granted MCP server or API connection runs with no card in a member's chat, also
after the chat read mail. A run that holds the email pack keeps each granted
server, and the answer names each call that did not run. "Always
confirm" on a server revokes its grant. `*` lists every org, and the default is
empty. Empty keeps each rule as it was.

Task 6815 (item 38): in the member's own WhatsApp turn, the reads of mail and of a
connected system work together. Each change stays blocked there. It needs
`WHATSAPP_ASSISTANT_NATIVE_UI`.

PERM-1b (item 35) extends the flag across the app. A platform read runs with no
card after the chat read outside content. A member's `no_egress` run that such
content holds keeps its platform reads. A covered run keeps its whole hold, and
each write and send keeps the card.

Task 6023 (item 36) adds the other direction. The mail pack loads in a chat that
holds a connected system. A chat that starts with mail keeps its systems whole.
In both, a proven read shows no card, and each other tool asks the card after mail.

Its one reader is `acb_skills.permission_policy.read_grant_on`. The MCP gate,
the injection and the answer of a held tool ask it at each call, on the run's
org. A reload applies a change. The flip is `enforcement-flip`, after the owner
approves the captures (D218).

`PLAIN_FLOW_ORGS` opens `POST /projects/my/guess`, the project that a typed
line most likely belongs to (`one_projects_app.md` §9f.5, D274). `*` lists every
org, and the default is empty. Empty means that the route answers 404 with no
SQL, and the screens keep the controls of today. Its one reader is
`gateway.routes.projects.flags.plain_flow_allowed`. The route makes no model
call and needs no other flag. A reload applies a change, and the flip stays
OWNER-GATE (`enforcement-flip`, task 6580).

`PROJECTS_DELETED_LOOKUP_ORGS` opens the lookup of deleted work
(`project_management_app.md` §3.8a.9, LOG-6). For each listed org, an admin
finds a deleted project or task, and reads who deleted it and how it was. `*`
lists every org, and the default is empty. Empty means that `GET /projects/deleted`
and `GET /projects/deleted/{kind}/{item_id}` answer 404. Its one reader is
`gateway.routes.projects.change_log.lookup_allowed`. A reload applies a change,
and the flip stays OWNER-GATE (`enforcement-flip`).

`PROJECTS_GOALS_ORGS` opens the Goals of Projects (`project_management_app.md`
§13.6a row WM-5). Its one reader is
`gateway.routes.projects.core.goals_allowed`. While the list does not hold the
org, a write that sends a Goal field gets 422 `goals_off`. A reload applies a
change, and the flip stays OWNER-GATE (`enforcement-flip`).

`PROJECTS_HISTORY_ORGS` opens the history of a project
(`project_management_app.md` §3.8a, LOG-1). For each listed org, the Overview
shows who made the project and who leads it, and the History dialog and the
chat list its changes. `*` lists every org, and the default is empty. Empty
means that `GET /projects/nodes/{project_id}/history` answers 404. Its one
reader is `gateway.routes.projects.project_history.history_allowed`. A reload
applies a change, and the flip stays OWNER-GATE (`enforcement-flip`).

`PROJECTS_PLAN_VIEW_ORGS` opens the plan door of Projects
(`project_management_app.md` §13.10.5, EM-2). For each listed org,
`POST /projects/plan/apply` saves milestones and tasks in one transaction,
`POST /projects/plan/undo` takes that save back, and
`GET /projects/nodes/{project_id}/plan` reads the plan. `*` lists every org, and
the default is empty. Its one reader is
`acb_common.plan_view_flag.plan_view_on`. The routes ask it through
`gateway.routes.projects.flags.plan_view_allowed`. While the list does not hold
the org, each of the three routes answers 404.

The flag also sets the word that a person reads (EM-6). On, the server says
"Milestone" for the system type "Epic", in the `label` of the type and in each
refusal. A milestone read then carries its state. Off, `label` equals `name` and
each text says "epic".

The chat reads the same flag (EM-5). On, `propose_plan` and `get_plan` take a
project, and the card of a plan is a form. Off, each tool and each text is the
one of before. A reload applies a change, and the flip stays OWNER-GATE
(`enforcement-flip`, EM-10).

**Set `PROJECTS_PLAN_VIEW_ORGS` and `EPIC_CONTRACT_ORGS` on together, for the
same organizations.** The outcome and the checks of a milestone need both. With
the plan flag alone, the plan door refuses an outcome or a check with a 404. The
chat then drafts none, and its card has no field for them. The one reader of
`EPIC_CONTRACT_ORGS` is `acb_common.epic_contract_flag.epic_contracts_on`.

`PROJECT_EDIT_CARD_ORGS` turns on the card of a new task that the member
edits (`projects_ai_chat.md` §32, EAC-1). For each listed org, the card of
`create_task` carries a form of its values, and the write takes the values
that the member approved. `*` lists every org, and the default is empty. Its
one reader is `acb_skills.task_card.task_edit_card_on`. The tool and the card
gate ask it at each card, so a reload applies to the next card. A flip stays
OWNER-GATE (`enforcement-flip`, EAC-7).

`PROJECT_MEMBERS_ORGS` turns on the members and the project admins of a
project (`one_projects_app.md` §9g, D-OP-18). For each listed org, a person
whom a grant names is a member, and a grant of the role `admin` makes a project
admin. A new project then starts members-only. `*` lists every org, and the
default is empty. Empty means that a stored role changes nothing. Do the dry run
of `scripts/project_members_switch.py` before a flip, and its `--apply` right
after it. Its one reader is
`gateway.routes.projects.flags.project_members_allowed`. A reload applies a
change, and the flip stays OWNER-GATE (`enforcement-flip`).

`PROVIDER_ALERT_ORGS` names the org whose admins hear when an AI vendor runs
out of credit or runs low (`customer_console.md` §6A.17b, AO-2). They get one
bell row and one phone push. Set it to the operator org id. The default is
empty, and empty sends nothing. The reader refuses `*`, because a customer's
admins must never get our vendor alerts. Its one reader is
`gateway.provider_alerts.alert_orgs`. The seed hook, the job and the bell
source ask it on each call, so a reload applies at the next 15-minute bucket.
It needs `JOB_QUEUE` on, and the deployment key needs `serve`. A flip stays
OWNER-GATE (`enforcement-flip`).

`PUBLIC_DOOR_ORGS` opens the one public door of an org (`crm_conversational.md`
CRM-M10, `ai_studio_rows/O1.md`, STU-O1): `GET /f/{token}` and
`POST /f/{token}/submit`. `*` lists every org, and the default is empty. The
door reads the list after the token resolves. An org off the list gets the same
flat 404 as a forged token. Its one reader is `gateway.public_door.door_allowed`,
and it reads the settings on each request, so a reload applies a change. The
flip is owner-only, because it opens a surface with no sign-in to the internet.

`GET /f/embed.js` (CRM-FORMS S6) reads no flag. It serves a static script and
binds no org.

`REACH_CARD_PUSH_ORGS` gives the interrupt cards of each listed org a web push
(`proactive_reach.md` §19.1, NDG-5, task 7007). `*` lists every org, and the
default is empty. Its one reader is `gateway.reach.flags.card_push_allowed`. The
loop of `reach/card_push.py` asks it on each tick, and the send asks it again. So
a reload applies at once, and a row that waits after a flip back sends nothing.
The first pass of a member after the flip sends nothing, and so does the first
pass after two days with no pass. The flip stays
OWNER-GATE (`enforcement-flip`), for each org.

`REACH_LINK_ORGS` puts the link of each item in a Reach message, and a last line
that names the words LATER and FEWER (`proactive_reach.md` §9.4 and §20.9, WN-4).
Empty, the default, keeps the text of before.
Its one reader is `gateway.reach.flags.links_allowed`. The loop asks it for each
message, so a reload applies at once. The flip stays OWNER-GATE
(`enforcement-flip`).

`REACH_PAUSE_ORGS` lets a member of each listed org pause the nudges
(`proactive_reach.md` §19.4, NDG-6, task 7008). The pause holds each push and
each WhatsApp message that Reach decides to send, for 24 hours at most. The
member's own reminders still come. `*` lists every org, and the default is
empty. Empty answers 404 on `PUT /reach/pause`, and the chat has no
`pause_nudges`. After a flip back, the held
items go as one batch at the end of each stored pause.

Its one reader is `gateway.reach.flags.pause_allowed`, and a reload applies at
the next call. After a pause, one push reaches a real person. So the owner
approves the flip, `enforcement-flip`.

`REACH_SETTINGS_ORGS` lets a member of each listed org change the Reach settings
(`proactive_reach.md` §20.4, WN-2, task 7153). They are the channel of each
group, the daily limit, quiet hours, the brief and "hide details". It also turns
on the rule that a card seen in My Day sends no WhatsApp interrupt. `*` lists
every org, and the default is empty. Empty answers 404 on `PUT /reach/settings`.
A stored setting still binds after a flip back, so a hidden subject stays hidden.

The flag also shows the page Settings, Notifications, and it gives the
orchestrator the chat tools `reach_get_preferences` and `reach_set_preferences`
(WN-3, task 7154). So set it on the gateway and on the orchestrator.

Its one reader is `gateway.reach.flags.settings_allowed`, and a reload applies at
the next call. The owner approves the flip, `enforcement-flip`.

`SALESFORCE_HEALTH_ORGS` turns on the hourly health check of the Salesforce
store (`email_app_master_plan.md` §24.2c, DIG-6d, task 5257). For each listed
org, the one job of `MAIL_HEALTH_ORGS` also reads the rows of the Salesforce
mirror and its run lock, for five classes of broken row. `*` lists every org,
and the default is empty. Empty reads no Salesforce row. Each Salesforce class
is `log`, so it files no task until a canary reads it zero.

Its readers are `gateway.mail_health.salesforce_health_orgs` and
`gateway.mail_health.salesforce_org_enabled`. The seed and each job ask them,
so a reload applies at the next hour. A flip is `enforcement-flip`.

`SALESFORCE_MIRROR_ORGS` opens the three routes of the Salesforce mirror
(`crm_connectors.md` §4.8, MIR-1b). Each route answers 404 unless both this
list and `API_CONNECTIONS_ORGS` hold the org. `*` lists every org, and the
default is empty. Its one reader is
`gateway.crm_sync.salesforce_mirror.mirror_allowed`, so a reload applies a
change. The flip is owner-only (`work_plan.md` §6 D4). A run reads the
records of a third party and spends the Salesforce API calls of the org.
The chat read tools of MIR-4 need it too, beside `API_CONNECTIONS_ORGS`,
`API_CHAT_ORGS` and `CONNECTED_SYSTEMS_ORGS`. Each call reads the four
lists again, so a reload closes the tools at the next call.

`SANDBOX_DOOR_API_ORGS` opens the one API read of the sandbox door,
`POST /connections/api/{name}/read` (`agent_sandbox.md` §12.2, SBX-2d). When
`SANDBOX_DOOR_ORGS` does not hold the org of the capability, the door answers
401, as for every pair. When this list does not hold that org, the door
answers 404 for the pair. `*` lists every org, and the default is empty.

The flag has two readers in `acb_common.api_connections_flag`.
`sandbox_door_api_allowed(org)` is the check of the door gate.
`sandbox_door_api_on()` tells the body cap of `SandboxDoorLimits` that the
list holds a value. A reload applies a change. The flip is OWNER-GATE
(`enforcement-flip`).

`SANDBOX_DOOR_ORGS` opens the sandbox door (`agent_sandbox.md` §12.2,
SBX-2). Empty, each request with a capability gets 401 before any read. `*`
lists every org, and it is allowed only while self-serve signup is off. Its
one reader is `acb_auth.sandbox_capabilities.door_orgs`. A reload applies a
change. The flip stays OWNER-GATE (`enforcement-flip`).

`SANDBOX_IDLE_EVICT_ORGS` frees the remote sandbox box for a second org
(`agent_sandbox.md` §0e). When only IDLE containers of org A hold
the box, a start of org B removes them, proves the box clean, and then
starts. The flag must name A and B both.

`*` lists every org, and the
default is empty. Empty means a start of B refuses as before. Its one reader
is `orchestrator.sandbox_broker.idle_evict_enabled`, and it reads the value
on each start. A reload applies a change to the gateway. Where the broker
runs as its own unit (BH-3), restart that unit, because its reload is not
proven. The flip stays OWNER-GATE (`enforcement-flip`).

`SEAMLESS_TOOLS_ORGS` lets the chat of each listed org load tool packs with
no count of packs and a guard of 128 tools (STL-1). It acts only where `TOOL_PACKS`
gives a pack. `*` lists every org, and the default is empty. Its one reader is
`acb_skills.tool_packs.seamless_on`. The apply of the tool packs asks it at
the start of each run, so a reload applies to the next run. Any value other
than empty is OWNER-ONLY (`work_plan.md` §6 D4).

`SEAT_WAITING_ORGS` gives a person with no free seat the waiting card at sign-in
(`signin_and_joining.md` §3.2, SGN-7). For each listed org, the landing answers
`seat-waiting` when the Console says `seat_cap_exceeded`, and it writes one row
that the admins of the org read. No session starts. `*` lists every org, and the
default is empty. Empty means that the person reads `AccessDenied` as before, and
no row is written. Write the id of the tenant org, never a slug.

Turn it on together with `SIGNIN_LANDING_ENABLED`, or before it. Without the
landing, `SEAT_WAITING_ORGS` changes nothing for a person, because the old
sign-in path knows no org. With the landing alone, a member with no seat,
in a full company, reads "Ask your admin for an invite". The one reader is
`acb_auth.seat_waiting.seat_waiting_allowed`. A reload applies a change. The flip
is owner-only (`work_plan.md` §6 D4): Ishaan for Aroh, the owner for Metorite.
Read the report of `signin_and_joining.md` §4.8 first.

`SECRET_STARTUP_CHECK` sets what a service does at start when a secret that
it needs is empty or public (task 574, `docs/secrets_drop.md` §6). `shadow`
is the default, and `enforce` refuses the start. It is not a `*_ORGS` or
`*_MODES` key, and a service reads it at start only. The gateway and the
agent edge read it, and each unit reads its own env file. Set the value in
that file, then restart the unit. A flip to `enforce` is the grant
`enforcement-flip`, and only after the shadow line of the unit reads
`unusable=0`.

`SEMANTIC_MODEL_ORGS` turns on the semantic kinds of the CRM plan
(`semantic_model.md` §3.4, SEM-7). For each listed org, the plan checks the
kinds `measure`, `join` and `query`, and `org_facts` serves the approved
ones. `*` lists every org, and the default is empty. Empty keeps each item of
these kinds as an unknown kind, and serves none.

The same flag turns on `query` on a module total (`semantic_model.md` §5.1,
SEM-1b). For each listed org, `GET /crm/aggregate` on a module takes one JSON
query of conditions and `any` groups. Off the list, a `query` is a 422 that
names `field_filters`, and each other answer stays byte for byte.

Its one reader is `gateway.routes.crm.flags.semantic_model_allowed`. Each
plan write, each facts read and each module total ask it. A reload applies a
change. The flip stays OWNER-GATE (`enforcement-flip`).

`SEQUENCE_MARKS_ORGS` lets an outside agent mark each number that its own run reserved
`used` or `released` (`mark_number`, `agent_coordination.md` SW-27c1). Off, the
mark route answers 404 for a signed agent, and the edge hides the tool. Its one
reader is `acb_auth.agent_oauth.sequence_marks_allowed`. The gateway asks it at
each call, so a reload applies a change there. The edge reads its flags at
start, so set the same value for both units and restart the agent edge. Any
value other than empty is gate `enforcement-flip`.

`SETUP_CHAT_ORGS` lets `home_read` serve the view `setup` in the chat of each
listed org (`onboarding.md`, OB-5, task 1346). The view names the open setup
steps and the page of each, and it writes nothing. `*` lists every org, and
the default is empty. It also needs `HOME_TOOLS_ORGS`. Its one reader is
`acb_skills.home_tools.setup_view_on`, and a reload applies at the next call.
The owner approves the flip (D218). The link `/?do=connect-work` of the view needs
a web build with `NEXT_PUBLIC_MY_DAY` and `NEXT_PUBLIC_GET_STARTED_CARD`. Without
them it opens a Home with no panel.

`SETUP_HEALTH_ORGS` opens the setup list of the company to the admins of each
listed org (`personalization.md` §18.15, SH-12, task 7114). `GET
/shell/setup/company` gives the items, and `PUT /shell/setup/company/{item_id}`
saves a snooze or "We do not use this" for the company. `*` lists every org, and
the default is empty. Off, both routes answer 404. The caller needs
`admin:members:read`. Its one reader is `gateway.setup_company.setup_health_on`,
and a reload applies at the next call. No screen reads the routes before SH-13.
The owner approves the flip (D218).

`SIMILAR_TASKS_ORGS` opens `GET /projects/search/similar` for each listed
org (`software_factory.md` §3.2, SF-2). The route answers the tasks most like
a text or a task. With the flag off, it answers 404 with no SQL and no embed
call. `*` lists every org, and the default is empty. The vector half also
needs `TASK_VECTORS_ORGS`.

Its one reader is
`gateway.routes.projects.flags.similar_tasks_allowed`. A reload applies a
change, and the flip stays OWNER-GATE (`enforcement-flip`).

`SPECIALISTS_RETIRED_ORGS` makes the chat of each listed org run with no
CRM, Email, Projects or WhatsApp specialist, no `task-manager` and no `apis-config`
in a pack-turn run, and it turns on
the four CRM set-up packs for an org that has `crm-records`
(`one_assistant_context.md` §10.7, RSA-2). `*` lists every org, and the default is empty. Its one reader
is `acb_skills.tool_packs.specialists_retired_on`. The apply of the tool packs
asks it at the start of each run, so a reload applies to the next run. The routes
`/agent/run` and `/agent/run/async` then answer 410 for a retired assistant (RSA-3).
An assignment of a Projects task to a retired agent starts no run. The draft consult of
Email and the lookups of the notes copilot run the one assistant with read tools only. A
hand-off in a shared chat, a delegated run or a batch run does the same for the CRM and
Projects, and it runs no other retired assistant. A WhatsApp run of an org off
`CHAT_PACKS_BATCH_ORGS` keeps its hand-off. A
WhatsApp turn of an org that `CHAT_PACKS_BATCH_ORGS` lists too loads the apps itself, with their read
tools and the acts that wait for Confirm or a reply code. It keeps the Email assistant in four cases: the email
pack is off, its module does not load, a covered org, or the member has an MCP server or an API
connection. A check of the last case that fails counts as yes. With `PERM_READ_GRANT_ORGS`
and `WHATSAPP_ASSISTANT_NATIVE_UI` on too, the last case does not keep it (task 6815). Any
value other than empty is OWNER-ONLY (`work_plan.md` §6 D4).

`STT_LIFECYCLE_ORGS` makes the meetings of each listed org ask the Console before
they spend on speech-to-text (task 6836, `customer_console.md` §6A.10d). `*` lists
every org, and the default lists none. A recording needs a clear yes, and its file
stays when the answer is no. The live captions of the browser and of the meeting
bot stop only for a closed org. The OWNER approves the flip. Before it, slice 2b must be live, and the owner needs the
count of the meeting owners that the Console does not resolve.

`STUDIO_APP_EXPORTS_ORGS` lets a Studio app read the records that another
Studio app exports (`ai_studio_rows/BRAIN-9.md`). For each listed org, an action
`app:<package uuid>.<object>.list` or `.get` reads the exported fields as the
member who uses the app. `*` lists every org, and the default is empty. Empty
means the catalog lists no export, and the door answers `not_in_catalog`. Its one
reader is `acb_auth.agent_oauth.studio_exports_allowed`, and each request asks
it. The gateway calls it through `routes.studio.flags.app_exports_allowed`. The
agent edge asks it too, so set the flag for both units (BRAIN-9d). Before the
flip, list each live version that holds `exports` for the owner. The flip opens
those exports at once, and an outside publish named none of them before it.

The same flag opens the copy of an export (`ai_studio_rows/BRAIN-9c.md`). With the flag off,
a member who does not own an app with such a read saves nothing in it.

The door also needs `STUDIO_ORGS`, and a member who does not own the
other app also needs `PACKAGE_HOST_ORGS`. A reload applies a change. The owner
approves the flip.

`STUDIO_APP_INDEX_ORGS` puts an index of Studio apps in each chat turn of Mira
(`ai_studio_rows/BRAIN-1.md`). The index holds the live apps that the member
owns and the apps installed for them. `GET /studio/packages?scope=seen` then
lists the installed apps too. `*` lists every org, and the default is empty, so
no turn runs the read. Its one reader is `acb_common.studio_flags.app_index_on`.

The read of `STUDIO_APP_INDEX_ORGS` also needs `STUDIO_ORGS` and the pack
`studio-more`. The installed half also needs `PACKAGE_HOST_ORGS`. A reload
applies a change, and the flip stays OWNER-GATE (`enforcement-flip`).

`STUDIO_APP_ROLES_ORGS` gives a member the roles of a Studio install
(`ai_studio_rows/SHARE-1a.md`, task 6550). For each listed org, the owner of an
app maps members and groups to roles with
`PUT /studio/packages/{id}/install/roles`. A member with a role that writes can
then create, change and delete records of the app. `*` lists every org, and the
default is empty. Empty means that each member who does not own the app only
reads it, and that both roles routes answer 404. Before the flip, read the
points for the owner in `ai_studio_rows/SHARE-1f.md`.

SHARE-1f (task 6600) adds two things for such a member. The member can upload a
file to a `file` field that the role writes, while `STUDIO_FILE_UPLOAD_ORGS`
holds the org too. The package read names what the member may do on each object
(`package.can`). The screens of the app then draw New, Edit and Delete for that
member. Each form leaves out the fields that the role does not set.

SHARE-1c-1 (task 6696) opens the chat for such a member, while
`APP_REQUESTS_ORGS` holds the org too. The member asks for a create, a change or
a delete, and a card opens. The approved card writes the record. The door tests
the roles again before the write. When the org leaves the flag, each ask is
refused again. An approved request then stays approved until it expires.

SHARE-1c-2a (task 6697) makes the chat tools name what such a member may change.
A write from the chat needs two more flags: `APP_REQUESTS_ORGS` with the org, and
`AGENT_ACCESS_ENABLED`. With one of them off, the chat holds no record write tool,
and the member makes the change in the app.

SHARE-1c-2b (task 7287) gives the pack of a shared app the write tools of the
role. `STUDIO_APP_SKILL_VIEWER_ORGS` must hold the org too. In a turn that names
an app of another member, Mira asks for a change only in the apps that the words
name. Do not flip the flag before SHARE-1c-2b is on production.

The org also needs `STUDIO_ORGS` and `PACKAGE_HOST_ORGS`. Its one reader is
`acb_common.studio_flags.app_roles_on`, and each call asks it. When you close
the flag, the stored maps stay and give no role. A reload applies a change, and
the flip stays OWNER-GATE (`enforcement-flip`).

⚠️ **Do not open it before SHARE-1b is on production** (task 6551). SHARE-1b
takes a leaver and an unshared person out of each map. It also keeps the address
of a writer from the workflow of another member.

`STUDIO_APP_SKILLS_ORGS` opens the skill of a live Studio app in the chat of
the member who owns the app (`ai_studio_rows/F10.md`, F10b-1). A turn that
names the app loads the pack of its skill and the record tools that it needs.
`*` lists every org, and the default is empty, so no turn reads an app skill.
Its one reader is `gateway.routes.studio.flags.app_skills_allowed`, and each
turn of a member with Studio asks it once. The read also needs `STUDIO_ORGS` and the tool pack
switches. A reload applies a change, and the flip stays OWNER-GATE
(`enforcement-flip`).

The flip of `STUDIO_APP_SKILLS_ORGS` also needs `APP_REQUESTS_ORGS` and
`AGENT_ACCESS_ENABLED`. With either off, `_drop_studio_writes_unless_requests`
drops `studio_record_create`. Then each of the five create-only templates fails
with `tool_absent` and gives no pack. They are `expense_claims`, `hiring`,
`purchase_requests`, `spares` and `support_desk`.

`STUDIO_APP_SKILL_VIEWER_ORGS` opens the skill of an installed Studio app in
the chat of a member who does not own the app (`ai_studio_rows/F10.md`,
F10b-3). The member must see an approved org install of the app. The pack then
reads only: the chat holds `studio_record_list` and no write tool of the app.
With `STUDIO_APP_ROLES_ORGS` on, the pack also holds the writes of the member's
role (SHARE-1c-2b).
`*` lists every org, and the default is empty, so no turn reads the skill of an
install. Its one reader is
`gateway.routes.studio.flags.app_skill_viewer_allowed`, and each turn of a
member with Studio asks it once.

The read of `STUDIO_APP_SKILL_VIEWER_ORGS` also needs `STUDIO_APP_SKILLS_ORGS`,
`PACKAGE_HOST_ORGS`, `STUDIO_ORGS` and the tool pack switches. A reload applies
a change, and the flip stays OWNER-GATE (`enforcement-flip`).

`STUDIO_ART_ORGS` opens the graphics of a Studio app (`ai_studio.md` §14,
Group ART, task 6523). For each listed org, the owner makes, uploads and deletes
icons, illustrations, banners and covers. Each new picture costs one picture,
and counts against the daily cap of the logo. `*` lists every org, and the
default is empty. Empty means that each asset route answers 404.
Its one reader is `gateway.routes.studio.flags.art_allowed`, which also needs
`STUDIO_ORGS`. Each request asks it. A reload applies a change, and the flip
stays OWNER-GATE (`enforcement-flip`).

`STUDIO_CHAT_RENDER_ORGS` lets Mira make the PDF of one Studio record from the
chat (`ai_studio_rows/BRAIN-3.md`). The member approves one card first. The door
then makes the PDF and writes it in a file field of the record. `*` lists every
org, and the default is empty. Empty means that the door opens no card for a
render, and the tool refuses `pdf_field`.

The one reader of `STUDIO_CHAT_RENDER_ORGS` is
`acb_common.studio_flags.chat_render_on`. The render also needs `STUDIO_ORGS`,
`STUDIO_DOCUMENTS_ORGS` and `APP_REQUESTS_ORGS`. A reload applies a change, and
the flip stays OWNER-GATE (`enforcement-flip`).

`STUDIO_CHAT_TOOLS_ORGS` opens the catalog source `tool` of AI Studio
(`ai_studio.md` §14 TOF-1a). For each listed org, `GET /studio/actions` serves
one `tool:<name>` row for each chat tool of the CRM, Email, Projects and
Calendar packs. A member can then put that tool in a skill. `*` lists every
org, and the default is empty. Its one reader is
`gateway.routes.studio.flags.chat_tools_allowed`, and each catalog read asks
it. The catalog also needs `STUDIO_ORGS`.

The flag also gates the skill load (TOF-1b). The run reads it once a turn,
through `_tool_injection._chat_tools_open`. For an org that the flag leaves
out, each skill with a `tool:` action fails to load with `chat_tools_off`. So
an operator who removes an org stops every such skill of that org at the next
turn. For a listed org, the skill brings the code pack of each such tool that
the run base does not hold.

A row runs nothing itself. A reload applies a change, and the flip stays
OWNER-GATE (`enforcement-flip`).

`STUDIO_CODE_APPROVAL_ORGS` opens the approval of a version of modules
(`ai_studio_rows/CE-4.md`, CE-4a). For each listed org, the owner may ask for
the approval of a version whose files are all module files. Another holder of
`studio:publish` approves it with the `files_sha256` of the review read. A
missing or wrong hash is 409, and nothing changes. A version with a screen
file keeps 409 `SCREEN_REVIEW_WAITS`, and no module runs after the approval.

`*` lists every org, and the default is empty. Empty means each version of
modules keeps the 409 of today. Its one reader is
`gateway.routes.studio.flags.code_approval_allowed`, and each request asks it.
The route also needs `STUDIO_ORGS` and `PACKAGE_HOST_ORGS`. A reload applies a
change, and the flip stays OWNER-GATE (`enforcement-flip`).

`STUDIO_CODE_FIRST_ORGS` makes Mira build a Studio app code first
(`ai_studio.md` §6.3, STU-CF-R2, task 5548). For each listed org, the
`studio-code` pack follows `studio` and has the Studio surface. So each Studio
turn of a code writer holds the code tools. A file save of a draft shows no
card there. The code right still decides who may save. `*` lists every org.
Each publish of Mira shows its own card with what changed, and an approved plan
card opens no publish there.

The default is empty. Empty means that the pack has no surface and follows no
pack. Only a `TOOL_PACKS` line turns it on, and each file save shows its card.
`ai_studio_rows/G16.md` lists each behaviour that the flag holds.

Its one reader is `acb_common.studio_flags.code_first_on`, and each turn and
each save ask it. A reload applies a change, and the flip stays OWNER-GATE
(`enforcement-flip`).

Flip it together with `STUDIO_REVISIONS_ORGS`, for the same orgs. The rules of
the pack tell the member that each file save writes a draft revision that they
can undo. Only `STUDIO_REVISIONS_ORGS` opens the save history and the revert.

This flag alone also puts the `purpose` of an installed app into its nav entry.
The store build flag can stay off. A flip back to off does not remove the
purposes that earlier installs wrote.

`STUDIO_CODE_OPEN_ORGS` opens code in Studio to each member of an org who
can use AI Studio (`ai_studio_rows/J7.md`, task 5540, D258). For each listed
org, each member who holds `feature:studio` may write code, until an admin
restricts code to named people in Studio settings. The pause switch still
stops all code. `*` lists every org, and the default is empty. Empty means the
code right is as before: the list decides, and an empty list is nobody.

The one reader of `STUDIO_CODE_OPEN_ORGS` is
`gateway.routes.studio.flags.code_open_allowed`, and each gate call asks it.
It also needs `STUDIO_ORGS`. A reload applies a change, and the flip stays
OWNER-GATE (`enforcement-flip`).

`STUDIO_CODE_SCREENS_ORGS` opens the custom screens of a viewer
(`ai_studio_rows/L1.md`, L1b). For each listed org, a viewer reads the screen
files of an approved installed version through
`GET /studio/packages/{id}/screen`. With `STUDIO_CODE_APPROVAL_ORGS` too, the
owner may ask for the approval of a version of screen and module files.
Another holder of `studio:publish` approves it with its `files_sha256`. The client cell also needs `NEXT_PUBLIC_STUDIO_CODE_SCREENS`.

`*` lists every org, and the default is empty. Empty means the route answers
404, and a version with a screen file keeps 409 `SCREEN_REVIEW_WAITS`. Its one
reader is `gateway.routes.studio.flags.code_screens_allowed`. A reload applies
a change, and the flip stays OWNER-GATE (`enforcement-flip`).

`STUDIO_CONNECTION_GATE_ORGS` makes the `connections` of a Studio app bind
(`ai_studio.md` §14 I1a). For each listed org, a missing connection makes the
install `needs_setup`, and the action door refuses each action with 409
`needs_connection`. Company search then reads no such app (BRAIN-6). `*` lists
every org, and the default is empty. Empty means the connections change nothing. Its one reader is
`acb_common.studio_flags.connection_gate_on`, and each call asks it. A reload
applies a change. A flip stays OWNER-GATE (`enforcement-flip`), after the
pre-check of the I1a row.

Since I9a, an `org` need also fails closed with a connected row in four cases. A name with no `as` is an `org` need, unless its connector is a `member` connector (mail, WhatsApp, the calendars and Drive). A `member` need is met only by a connected row of the viewer.

An `org` need fails in an org with no approved org install. It fails in a private install and in a group install. It fails in an org install of a version with `review_status` `auto`, which migration 114 sets by default. It fails for the owner of the app, who runs the draft.

Since I9b-1, a need that names `scopes` also fails closed when the connected row holds fewer scopes, or none. The GitHub App row writes empty scopes, and Zoho records the requested set. An unapproved `org` need always reads "an admin must approve this app", whatever the rows say.

Before a flip, count five things with read-only SQL. Count the active org installs whose version is not `approved`. Count the private and group installs whose version names a `connections` list. Count the connected rows of each provider, as org rows and as member rows. Count the connected rows of each provider whose `scopes` is empty. Count the versions whose `connections` name `scopes`, with the scope names of each.

`STUDIO_CONNECTION_READS_ORGS` lets an installed Studio app read a class A MCP
action live (`ai_studio_rows/CONN-1.md`, task 7421). The app must have an
approved org install. The read uses the org account that an admin approved for
that version. The credential stays in the gateway. `*` lists every org, and the
default is empty. Empty means each MCP action of a published app stays
`source_not_open`.

Its one reader is `acb_common.studio_flags.connection_reads_on`, and each call
asks it. The same flag opens the account part of `/studio/approvals` (CONN-2).
With it on, a member who does not own the app saves nothing in an app that
reads a connection. The door also needs `STUDIO_ORGS` and `PACKAGE_HOST_ORGS`. A reload
applies a change, and the flip stays OWNER-GATE (`enforcement-flip`).

The MCP edge asks the same reader for the topic `studio-app`. The part on a
connected server is absent for an org off the list. `scripts/flag_flip.py`
writes the edge env too, and it restarts the edge.

CONN-3 (task 7440): with `API_CONNECTIONS_ORGS` too, the same flag opens the
reads of an "Add API" connection (`ai_studio_rows/CONN-3.md`). Its reader is
`studio_flags.api_reads_on`. An API that the company added itself also needs
`API_DISCOVERY_ORGS`. ⚠️ `API_CONNECTIONS_ORGS` holds `*` on production, so a
flip of `STUDIO_CONNECTION_READS_ORGS` opens both kinds of read. The edge env
file does not hold `API_CONNECTIONS_ORGS`. Until it does, the guide of the edge
has no part on an API connection.

`STUDIO_CORE_NAMES_ORGS` lets the Studio action door name a relation to a CRM
record, a task, a person or a project (`ai_studio_rows/REL-R4a.md`,
`REL-R4c.md`). For each listed org, a get or a list answers the title of each
`crm.lead`, `crm.contact`, `crm.company` and `crm.deal` id in `names`
(REL-R4a). It also names each id of a relation to a bare `task`, `person`
or `project` that is no declared object of the app (REL-R4c-1, REL-R4c-2).
The door reads each title through the open reader of the owning app, as the
caller, after its own session closes.

`*` lists every org, and the default is empty. Empty means the door answer
stays the same as before REL-R4a.

Its one reader is `gateway.routes.studio.flags.core_names_allowed`, and each
request asks it. The door also needs `STUDIO_ORGS`. A reload applies a change,
and the flip stays OWNER-GATE (`enforcement-flip`).

`STUDIO_CORE_READS_ORGS` opens the core reads of a Studio app
(`ai_studio_rows/BRAIN-8a.md`). For each listed org, a package reads CRM records
and project tasks (`crm.<op>`, `projects.<op>`) as the member who uses it. `*`
lists every org, and the default is empty. Empty means the catalog lists none,
and the door answers as before. Its one reader is
`gateway.routes.studio.flags.core_reads_allowed`, and each request asks it. The
door also needs `STUDIO_ORGS` and `STUDIO_DOOR_OPS_ORGS`. A reload applies a
change. The owner approves the flip.

`STUDIO_CORE_WRITES_ORGS` opens the core writes of a Studio app
(`ai_studio_rows/BRAIN-8c.md`). For each listed org, a package asks to change a
CRM deal or to add a project task (`crm.update_deal`, `projects.create_task`).
The member who uses it approves a card each time, and the write runs as that
member. `*` lists every org, and the default is empty. Empty means the catalog
lists none, and the door answers as before. Its one reader is
`gateway.routes.studio.flags.core_writes_allowed`, and each request asks it. The
reader also needs `STUDIO_CORE_READS_ORGS`, `STUDIO_DOOR_OPS_ORGS` and
`APP_REQUESTS_ORGS`. A reload applies a change, and the flip stays OWNER-GATE
(`enforcement-flip`).

`STUDIO_DATA_HANDOVER_ORGS` opens the backup of the data of a Studio app
(`ai_studio.md` §6.9, STU-MCP S3a). For each listed org, the owner of an app may
back up its records and files. The MCP edge shows `studio_export_data`, which
gives the records and the files of that backup to the agent of the owner. `*`
lists every org, and the default is empty. Empty means that the edge hides the
tool, and that each backup route and the download door `GET /files/studio`
answer 404, to a person too.

Its one reader is `acb_auth.agent_oauth.studio_handover_allowed`, which
`gateway.routes.studio.flags.data_handover_allowed` calls. The reader also needs
`STUDIO_MCP_PUBLISH_ORGS`, and `flag_flip.py` refuses a flip that opens this flag
while the two files hold different values of that flag. A reload applies a change.
The answers leave out each sensitive field (SHARE-2), and `withheld` names it.
A flip to off deletes no backup: the daily loop deletes each one after its 30
days. The flip stays OWNER-GATE (`enforcement-flip`), and only the owner gives
it, because the records of an app then leave Metorite.

`STUDIO_DATA_MIGRATE_ORGS` opens the migration of the data of a Studio app
(`ai_studio.md` §6.9, STU-MCP S3b). For each listed org, the owner of an app may
stage records with the import route, and the MCP edge shows `studio_import_data`.
The publish route then takes `backup_id` and `remove_objects`, and so does
`studio_publish`: it migrates the records in the transaction of the publish.
`*` lists every org, and the default is empty. Empty means that the edge hides
the tool and the inputs, and each route answers 404, to a person too. Its one reader is
`acb_auth.agent_oauth.studio_migrate_allowed`, which
`gateway.routes.studio.flags.data_migrate_allowed` calls. It also needs
`STUDIO_DATA_HANDOVER_ORGS`, and `flag_flip.py` refuses a flip that opens this
flag while the two files hold different values of that one. S3c adds the restore:
the flag also opens the restore route, the Restore button of the page and
`studio_restore_data`. A reload applies a change. The flip stays OWNER-GATE
(`enforcement-flip`).

With `STUDIO_DATA_MIGRATE_ORGS` on, a plain publish also takes a safe change of a
published field (STU-MCP S3h): a new label, added options, and required to
optional. A system package never takes one.

`STUDIO_DOCUMENTS_ORGS` opens the render of the Studio action door
(`ai_studio_rows/D13c.md`). For each listed org, an `object:<name>.render`
action makes a PDF of one record and puts it in a `file` field of that record.
`*` lists every org, and the default is empty. Empty means each render gets
`source_not_open`, and the catalog lists no render row. Its one reader is
`gateway.routes.studio.flags.documents_allowed`, and each request asks it. The
door also needs `STUDIO_ORGS`. A reload applies a change, and the flip stays
OWNER-GATE (`enforcement-flip`).

`STUDIO_DOOR_OPS_ORGS` opens the door op of the Studio action door
(`ai_studio.md` §14 B2b-2). For each listed org, a class A `<app>.<op>`
action of a package runs that op of the app, as the caller. `*` lists every
org, and the default is empty. Its one reader is
`gateway.routes.studio.flags.door_ops_allowed`, and each request asks it. The
door also needs `STUDIO_ORGS`. A reload applies a change, and the flip stays
OWNER-GATE (`enforcement-flip`).

`STUDIO_FIELD_SENSITIVITY_ORGS` lets a publish of a Studio app declare how
sensitive a field is (`ai_studio_rows/SHARE-2.md`, task 6585). For each listed
org, a field takes `sensitivity` and a grant takes `reveal`. `*` lists every
org, and the default is empty. Empty means that a publish with a new
`sensitivity` or `reveal` is refused. Its one reader is
`acb_common.studio_flags.field_sensitivity_on`.

The object store asks it at each publish, and the build prompt at each turn. So a
reload applies to the next one.

⚠️ **It depends on `STUDIO_APP_ROLES_ORGS`.** With no roles, no grant gives a value to a
person, and only the owner reads it. So open the roles first, for the same orgs. The window
"Who can use this app" (SHARE-1g-2) must be on each box too. Mira sends the owner to
"the sharing of the app", and that window is the place.

A stored level binds with the flag on or off, and no publish without the flag
changes it. When you close the flag, each stored level stays. The flip stays
OWNER-GATE (`enforcement-flip`).

⚠️ **Do not open it before SHARE-2c-1 AND SHARE-2c-2 are on each box.** SHARE-2b
decides who may read a value, and SHARE-2c-1 decides where the value may go.
Code from before SHARE-2c-1 gives a value to the chat and the search. The screens
from before SHARE-2c-2 can title a card with a value, and a save there can clear a
hidden one. Code from before SHARE-2a ignores the level, and it drops a grant that
has `reveal`.

⚠️ **The second part of SHARE-2c-2 must be on each box too.** With it, these facts hold.

- A save of a view refuses a filter on a sensitive field. A view from before a raise KEEPS its
  value in the database, and each answer drops it. A new spec for such a view is refused until the
  member agrees to lose the filter.
- A publish refuses a filter, sort, group or measure over a `restricted` field in a view. A
  view of a draft from before the raise stops the publish that raises the level. Remove it first.
- The publish answer, the publish cards and the consent of an install name each role that can now
  read a sensitive field. They also name each level that goes down. An object that turns open shows its
  `personal` fields to every member who reaches the app, and they name that too.

⚠️ **SHARE-2c-2c must be on each box too.** It is built (task 6729). For an org on both lists, the build
prompt of Mira explains `sensitivity`, `reveal` and `access`, from her next turn. She marks a
salary or a bank account, and she says who can read it. She asks one question before she closes
an open object of a published app.

For each other org, her prompt does not change. An outside agent reads the same rules in its guide, with the flag on or off.

⚠️ **SHARE-2c-2d must be on each box too.** It is built (task 6729). The answer of `studio_publish`
to an outside agent names what the publish opened. An older box leaves the lists out.

⚠️ Each box needs a usable `STUDIO_DIRECT_KEY` too. Without one, no call has the
direct proof. The app then reads `[restricted]`, and an open object shows no
`personal` value.

⚠️ A PDF from before a raise keeps the old value. The owner still opens it. Make the
PDF again after the raise, and the new file replaces the old one.

`STUDIO_FILE_UPLOAD_ORGS` opens the upload of a file to a `file` field of a
Studio record (`ai_studio_rows/STU-FILE.md`). For each listed org, a member who
may write the object sends the bytes to
`POST /studio/packages/{id}/objects/{name}/files`. `*` lists every org, and the
default is empty. Empty means the route answers 404 with no session and no read
of the body. Its one reader is
`gateway.routes.studio.flags.file_upload_allowed`, and each request asks it.
A member who does not own the app needs a role that writes the object, so
`STUDIO_APP_ROLES_ORGS` must hold the org for that member.

The route also needs `STUDIO_ORGS` and the object store. With
`OBJECT_STORE_ENABLED` off, it answers 503 `files_off`. A reload applies a
change, and the flip stays OWNER-GATE (`enforcement-flip`). Do not flip it
before the bucket of MT-1g-2 exists and the sweep of removed files runs. The
switch of that sweep is `STUDIO_FILE_SWEEP_ENABLED` (task 5773). It does not
reload, and only a restart changes it.

`STUDIO_FOLDER_ORGS` opens the draft of a Studio app as a folder
(`ai_studio.md` §6.5, ONE-3). For each listed org, the owner of a draft reads it
with `GET /studio/packages/{id}/tree` and saves it with `PUT` on the same path.
The server splits and joins the folder in `acb_common.studio_folder`. `*` lists
every org, and the default is empty. Empty means both routes answer 404. Its one
reader is `acb_auth.agent_oauth.studio_folder_allowed`, which
`gateway.routes.studio.flags.folder_allowed` calls on each request.

The routes also need `STUDIO_ORGS`. STU-ONE-5 adds two check routes and the create route
`POST /studio/packages/tree`. The MCP edge hides `studio_pull`, `studio_check` and
`studio_push` for an org that the reader leaves out. A reload applies a change,
and the flip stays OWNER-GATE (`enforcement-flip`).

The edge reads only `apps/services/agent_edge/.env`, so it reads `STUDIO_ORGS`
from that file too. Before you open `STUDIO_FOLDER_ORGS`, copy the root value
into the edge env with `flag_flip.py STUDIO_ORGS --set <current value>`.
`flag_flip.py` refuses a `STUDIO_FOLDER_ORGS` flip that opens the flag while the
two files hold different `STUDIO_ORGS` values. A flip that closes the flag
always runs.

`STUDIO_INSTALL_WORDS_ORGS` makes the install card of Mira say the terms of
a Studio app in six plain rows (STU-UX-1, task 5592). The install dialog of the
app page says the same words while `NEXT_PUBLIC_STUDIO_INSTALL_WORDS` is on in
the web build. `*` lists every org, and the default is empty. Empty means that
the card lists the raw terms, as before. The approve card does not change.

Its one reader is `acb_common.studio_flags.install_words_on`, and each install
card asks it. A reload applies a change, and the flip stays OWNER-GATE
(`enforcement-flip`).

`STUDIO_LARGE_PUSH_ORGS` lets an outside agent check, push and pull a whole
Studio app as one zip (`ai_studio.md` §6.9, STU-CAP-2 slices B1 and B2). For each
listed org, `studio_push` and `studio_check` of the MCP edge take `zip`, and
`studio_pull` takes `as_zip`. `POST /files/studio-app` takes a zip, and
`GET /files/studio-app` gives one. `*` lists every org, and the default is
empty. Empty means that the three tools show the schemas of before and the two
doors answer 404. An organization off the list gets 403 at each door.

The one reader is `acb_auth.agent_oauth.studio_large_push_allowed`, which also
needs `STUDIO_MCP_PUBLISH_ORGS`. The edge reads both keys from its own env, so
`flag_flip.py` refuses a flip while the two files hold different
`STUDIO_MCP_PUBLISH_ORGS` values. That check compares the files only. So open
publishing for the organization first, as a step of the flip.

The gateway reads
the flag for one text only: the app kit names the zip push and the zip pull to a listed org. A
reload applies a change to the gateway, and `flag_flip.py` restarts the edge. The
flip stays OWNER-GATE (`enforcement-flip`), and only the owner gives it.

`STUDIO_LIVE_PREVIEW_ORGS` lets a preview of the Studio action door read a
class A MCP action live (`ai_studio.md` §14 I11a). For each listed org, a
`preview=1` call of an `mcp:<server>.<tool>` action calls that tool of the
org's server once, and the cut answer stays in the cache for 60 s. `*` lists
every org, and the default is empty. Empty means each MCP action of a preview
stays `source_not_open`. Its one reader is
`acb_common.studio_flags.live_preview_on`, and each call asks it. The door
also needs `STUDIO_ORGS`. A reload applies a change, and the flip stays
OWNER-GATE (`enforcement-flip`).

WS-STU I9c-1 (`ai_studio_rows/I9c.md`) reads the same flag. In a listed org,
the owner's preview of an own draft also counts a connected org row of
`mcp:<server>` as met. It needs the grant
`integrations:use:mcp-<server>`. That applies at the door check and at the
live read. Off, each such need of a draft stays `org_approval`.

WS-STU I9c-2 applies the same rule to the Studio connections read and ask
(`routes/studio/connections.py`). The owner's line of such a need reads `met`
and `ok`, and an ask of it answers `already_met`. The rule never offers
Connect on an unmet line (D10).

`STUDIO_LOGIC_ORGS` opens the logic module of the Studio action door
(`ai_studio.md` §14 B4a). For each listed org, a `logic:<name>` action of a
package runs a first-party module of the gateway. `*` lists every org, and the
default is empty. Its one reader is `gateway.routes.studio.flags.logic_allowed`,
and each request asks it. The registry of modules ships empty, so the flag opens
nothing until a module registers. A reload applies a change, and the flip stays
OWNER-GATE (`enforcement-flip`).

`STUDIO_LOGO_ORGS` opens the logo of a Studio app (`ai_studio.md` §14,
STU-LOGO, task 5588). For each listed org, the owner makes a logo or uploads
one. Each new logo costs one picture. `*` lists every org, and the default is
empty. Empty means that each logo route answers 404, and the run drops the
`studio-logo` pack and its tool. The shell read then says `studio_logo: false`,
so the bar of the Studio IDE shows no logo menu.

Its one reader is `gateway.routes.studio.flags.logo_allowed`, which also needs
`STUDIO_ORGS`. Each request and each run ask it. A reload applies a change, and
the flip stays OWNER-GATE (`enforcement-flip`).

`STUDIO_MCP_PUBLISH_ORGS` lets an outside agent publish the Studio app of its
member (`ai_studio.md` §6.9, STU-MCP S1). For each listed org, the MCP edge shows
`studio_publish`, and `POST /studio/packages/{id}/versions` answers a signed
agent. `*` lists every org, and the default is empty. Empty means that the edge
hides the tool and the route answers 404 to an agent. A person never meets this
flag.

It also opens `replace` of `studio_push` and `studio_check`, so an agent can
overwrite a draft of its member with a whole folder (STU-MCP S2). An agent whose
member can open an app and does not own it then reads the address of the owner.
Flip it together with `STUDIO_REVISIONS_ORGS`, because the member undoes an
overwrite in the history of Studio.

The one reader of `STUDIO_MCP_PUBLISH_ORGS` is
`acb_auth.agent_oauth.studio_publish_allowed`, which
`gateway.routes.studio.flags.mcp_publish_allowed` calls.

The reader also needs `STUDIO_FOLDER_ORGS`. The edge reads both keys from its own
env, so `flag_flip.py` refuses a flip that opens this flag while the two files
hold different `STUDIO_FOLDER_ORGS` values. The consent page
shows the switch "Publish your Studio apps" (`studio:release`) while the flag names
an org. The switch starts off. A connection from before the flip cannot publish
until its member signs in again and turns it on. A reload applies a change. The flip stays
OWNER-GATE (`enforcement-flip`), and only the owner gives it, because an agent
then changes apps that other members use.

`STUDIO_MODULE_ACTIONS_ORGS` opens the module rows of the Studio action
catalog (`ai_studio_rows/CE-4.md`, CE-4b). For each listed org,
`GET /studio/actions?modules=true` lists one `module:<package>.<name>` row for
each module of an approved version that reaches the member. The row is
`runnable: false`, and nothing runs it. The default answer never holds such a
row.

`*` lists every org, and the default is empty. Empty means the opt-in
answer is empty. Its one reader is
`gateway.routes.studio.flags.module_actions_allowed`, and each request asks it.
The route also needs `STUDIO_ORGS`. A reload applies a change, and the flip
stays OWNER-GATE (`enforcement-flip`).

`STUDIO_NUM_F8_ORGS` adds the float8 test to a number filter of the Studio
object query (`ai_studio.md` §14 C2c). For each listed org, the query tests
`studio_record_hot.v_num_f8` beside the exact `v_num` test, so the app role
can use the index. `*` lists every org, and the default is empty. Its one
reader is `acb_common.studio_flags.num_f8_allowed`, and each query asks
it. The query honours it for an org only after the backfill of migration 433 ends (`_warm_f8`), so the records are right at every step. Runbook: after a restore or any trigger work (`DISABLE TRIGGER`, `session_replication_role = replica`, `pg_restore --disable-triggers`), restart the gateway before you trust the flag, because a ready answer is cached for up to 600 seconds.
A reload applies a change, and the flip stays OWNER-GATE (`enforcement-flip`).

`STUDIO_PRESS_ORGS` opens the view check and the form event of the Studio
action door (`ai_studio_rows/E3.md` E3-2a). For each listed org, the door checks
a form submit with a `v2` direct proof against its view. A submit that commits
emits `studio.form.submitted`. `*` lists every org, and the default is empty.
Empty means the door ignores the view id, and the call stays a direct call as
before.

The one reader of `STUDIO_PRESS_ORGS` is
`gateway.routes.studio.flags.press_allowed`, and each request asks it. The door
also needs `STUDIO_ORGS`, and a workflow run also needs
`WORKFLOW_UNATTENDED_ORGS`. A reload applies a change, and the flip stays
OWNER-GATE (`enforcement-flip`).

`STUDIO_RECORD_SUMS_ORGS` opens two modes of the chat tool `studio_record_list`
(`ai_studio_rows/BRAIN-2.md`). Mira then counts, sums and groups the records of
a Studio app, and she opens one record by its id. The door runs each read as the
member. The door also sums a declared list, and it gives the names
of the groups (`ai_studio_rows/BRAIN-2b.md`). The name of a CRM customer also
needs `STUDIO_CORE_NAMES_ORGS`. Flip it only after both slices are on
production. `*` lists every org, and the default is empty, so a call with a new
argument reads nothing. Its one reader is `acb_common.studio_flags.record_sums_on`.
The modes also need `STUDIO_ORGS` and the pack `studio-more`. A reload applies a
change, and the flip stays OWNER-GATE (`enforcement-flip`).

`STUDIO_REVISIONS_ORGS` opens the save history of a Studio draft
(`ai_studio_rows/G17.md`, task 5293). For each listed org, the owner of a draft
reads its revisions, reads one revision, and reverts to a revision. `*` lists
every org, and the default is empty. Empty means each of the three routes
answers 404.

The one reader of `STUDIO_REVISIONS_ORGS` is
`gateway.routes.studio.flags.revisions_allowed`, and each request asks it. It
also needs `STUDIO_ORGS`. A reload applies a change, and the flip stays
OWNER-GATE (`enforcement-flip`).

`STUDIO_RUN_AS_CONSENT_ORGS` opens the consent of a named member
(`ai_studio_rows/B6c-3.md`, STU-B6c-3b). For each listed org, a member reads
`GET /studio/run-as/consent`. The Studio needs source gives that member a row
for each install that another person named them to run as. `*` lists every
org, and the default is empty. Empty means the route answers 404, and the
source gives no run-as row.

Its one reader is `gateway.routes.studio.flags.run_as_consent_allowed`, and
each request asks it. It also needs `STUDIO_ORGS` and `PACKAGE_HOST_ORGS`, and
the screen needs `NEXT_PUBLIC_STUDIO_RUN_AS_CONSENT`. A reload applies a
change, and the flip stays OWNER-GATE (`enforcement-flip`).

`STUDIO_SCREEN_CLICK_WRITES_ORGS` opens the click write of a custom screen
(`ai_studio_rows/L1.md` L1e, task 6191). For each listed org, a real click on
Save stores a create or an update at once, with no card. A delete still asks.
`*` lists every org, and the default is empty. Empty means each screen write
draws the card of L1c, and the action door refuses a call with the `click` key.

Its one reader is `gateway.routes.studio.flags.screen_click_writes_allowed`.
The shell read and each door call ask it, and it also needs `STUDIO_ORGS`. The
page reads the fact `studio_screen_click_writes` at the next shell read. A
reload applies a change, and the flip stays OWNER-GATE (`enforcement-flip`).

`STUDIO_SEARCH_DEFAULT_ORGS` lets company search read a Studio app that says
nothing about search (`ai_studio_rows/BRAIN-6.md`, task 6539). For each listed
org, an app with no `shell.search` key joins with its first 3 objects that have
a text field and a declared read. An empty list in the manifest still says no.

For `STUDIO_SEARCH_DEFAULT_ORGS`, `*` lists every org, and the default is
empty. Its one reader is
`gateway.routes.studio.flags.search_default_allowed`, and each search asks it.
The org must also be in `STUDIO_ORGS`, `STUDIO_SEARCH_ORGS` and
`STUDIO_FIELD_SENSITIVITY_ORGS`. A reload applies a change, and the flip stays
OWNER-GATE (`enforcement-flip`).

Before you flip `STUDIO_SEARCH_DEFAULT_ORGS`, each author publishes the
`sensitivity` of each personal field. A level also binds the installs of an
older version. An empty `shell.search` list works only for the installs that
take the new version.

`STUDIO_SEARCH_MEANING_ORGS` lets a publish opt an object of a Studio app in to
the search by meaning (`ai_studio_rows/BRAIN-10.md`, task 6771). The key is
`objects[].search`. With the org off the list, a publish with the key is
refused. `*` lists every org, and the default is empty.

The one reader of `STUDIO_SEARCH_MEANING_ORGS` is
`acb_common.studio_flags.search_meaning_on`, and each publish with the key asks
it. The org must also be in `STUDIO_ORGS`, `STUDIO_SEARCH_ORGS` and
`STUDIO_FIELD_SENSITIVITY_ORGS`. A reload applies a change, and the flip stays
OWNER-GATE (`enforcement-flip`). The section "Before the flip" of BRAIN-10 lists
the conditions. A raise of the level of a field deletes its vectors with the
flag on or off.

Company search asks it for each search (`gateway/studio/search_meaning.py`, task
6773). With the org off the list, a search reads no vector and makes no embed
for Studio.

The sweep of the vectors asks it too, each 120 seconds
(`gateway/studio/record_vectors.py`, task 6772). For a listed org, it sends the
text of each named field to the vendor of the embeddings. An org that leaves the
list, or one of the other three lists, sends nothing from the next tick. After 10
minutes it loses its vectors. A restart starts the 10 minutes again.

`STUDIO_SEARCH_ORGS` opens the `studio` source of company search
(`ai_studio.md` §14 C5a). For each listed org, `search_company` reads the
objects that a package names in `shell.search`, for the packages that the
member owns or has installed. `*` lists every org, and the default is empty.
Its one reader is `gateway.routes.studio.flags.search_allowed`, and each search
asks it. The source also needs `STUDIO_ORGS`. A reload applies a change, and
the flip stays OWNER-GATE (`enforcement-flip`).

`STUDIO_SELF_INSTALL_ORGS` opens the solo org install of a Studio app
(`package_host.md` §6.2, PKG-Q10, STU-CF-1a). For each listed org, the owner
of a package who holds `studio:publish` can install their own `auto` or
`pending` version for the whole org. The install must send the version and
the `files_sha256` of the consent read. The version then becomes `approved`,
with one `package.review` audit row that holds `source: self`.

A tool version takes no self move. A code version still needs
`STUDIO_CODE_APPROVAL_ORGS` and `STUDIO_CODE_SCREENS_ORGS`. An agent or a
sandbox call gets 403.

`*` lists every org, and the default is empty. Empty means that the org
install asks another holder of `studio:publish` for the approval, as before.
Its one reader is `gateway.routes.studio.flags.self_install_allowed`. The route
also needs `STUDIO_ORGS` and `PACKAGE_HOST_ORGS`. A reload applies a change,
and the flip stays OWNER-GATE (`enforcement-flip`).

`STUDIO_SHARED_TEXT_ASK_ORGS` adds a card before a Studio write of the chat
(`ai_studio_rows/SHARE-1c-5.md`, task 7316). For each listed org, a run that holds
text of an app or a skill of another member shows the card first. `*` lists every
org, and the default is empty. Empty means that each tool acts as before. Its one
reader is `acb_common.studio_flags.shared_text_ask_on`, and each decision asks it.
A reload applies a change, and a flip is complete for each run that starts after
it. The flip stays OWNER-GATE (`enforcement-flip`). Vijay decides it for Metorite,
and Ishaan decides it for Aroh. Each sees pictures of the cards first.

`STUDIO_SKILL_OFFER_ORGS` opens the card "Save this as a skill?" in the chat
(`ai_studio.md` §14 TOF-1d). For each listed org, a finished turn that passes
the rule of the offer draws the card, and Save makes a private draft skill. `*`
lists every org, and the default is empty. Empty means the chat draws no card
and reads no catalog for it. Its one reader is
`gateway.routes.studio.flags.skill_offer_allowed`, and each shell read asks it.
`GET /auth/me/shell` serves the answer to the chat as `skill_offer`. The offer
also needs `STUDIO_ORGS`, and it maps a chat tool to a catalog row only for an
org on `STUDIO_CHAT_TOOLS_ORGS`. A reload applies a change, and a tab shows it
at its next shell read. The flip stays OWNER-GATE (`enforcement-flip`), after
the owner preview.

`STUDIO_SKILL_REPAIR_ORGS` opens the record of skill runs
(`ai_studio_rows/F12.md`, TOF-3a F12b). For each listed org, a chat run that
loaded a saved skill writes one row in `studio_skill_runs` for each skill. A
test run writes one row for each test that failed with a fault of the skill.
`*` lists every org, and the default is empty. Empty means that no writer
writes a row. Its one reader is
`gateway.routes.studio.flags.skill_repair_allowed`.

Each writer of skill runs also needs `STUDIO_ORGS`. A reload applies a change. Any value other than empty is
OWNER-ONLY, because the repair of F12c spends credits.

`STUDIO_SKILL_TESTS_ORGS` opens the test run of a skill
(`ai_studio_rows/F4.md`, TOF-3b F4b). For each listed org, a member may call
`POST /studio/skills/{id}/tests/run`. Each test is a real model turn in a dry
run, so a run SPENDS CREDITS. `*` lists every org, and the default is empty.
Empty means the route answers 404 and runs nothing. Its one reader is
`gateway.routes.studio.flags.skill_tests_allowed`, and each request asks it.

The route also needs `STUDIO_ORGS`, and it refuses each run until the owner
sets `STUDIO_SKILL_TESTS_CAP_CREDITS`. That cap has no default, and it needs a
restart, because it is no `*_ORGS` key. A reload applies a change to this
flag. Any value other than empty is OWNER-ONLY, because it spends credits.

`STUDIO_TIMER_BELL_ORGS` opens the needs source `studio_timers`
(`ai_studio_rows/E9c.md`, E9c-1). For each listed org, the shell bell names a
Studio record whose timer ends soon to the member in the person field of the
timer. `*` lists every org, and the default is empty. Empty means the source
reads `absent` and sends no SQL. Its one reader is
`gateway.routes.studio.flags.timer_bell_allowed`, and it also needs
`STUDIO_ORGS`. A reload applies a change, and the flip stays OWNER-GATE
(`enforcement-flip`), after the owner preview.

`SUBAGENT_DATA_TOOLS_ORGS` lets a spawn job of each listed org name
`data_query` (`datasets.md` §9, DATA-3b-1). The worker attaches the tool
with the parent's org, member and folded check. `*` lists every org, and
the default is empty. Empty means that no job names a data tool.

The flag also needs `DATASETS_ORGS` and `SPAWN_SUBAGENTS_ORGS`. No value opens
`data_fetch` to a sub-agent. Its one reader is
`gateway.datasets.store.subagent_data_tools_allowed`. A reload applies a
change. Any value other than empty is OWNER-ONLY (`work_plan.md` §6 D4).

`TASK_VECTORS_ORGS` turns on the task vectors of each listed org
(`software_factory.md` §3.1, SF-1). A create, an edit or a move of a task
enqueues one `task.embed` job. The job keeps one vector of each open Bug or
Ticket task in `pm_task_vectors`. `*` lists every org, and the default is
empty.

Its one reader is
`gateway.routes.projects.flags.task_vectors_allowed`. A reload applies a
change, and the flip stays OWNER-GATE (`enforcement-flip`). The job also
needs `JOB_QUEUE`.

`TEAM_CHANNELS_ORGS` opens the three admin routes of the policy of a team
channel (`whatsapp_assistant_channel.md` §19.3, FO-43b). Off,
`GET`, `PUT` and `DELETE` on `/admin/team-channels/{channel_id}/policy`
answer 404 before any other check. `*` lists every org, and the default is
empty. The flag gates the routes only. The gate of a group write reads a
stored policy whatever the flag says.

Its one reader is `gateway.team_channels.flags.team_channels_allowed`. Each
request asks it, so a reload applies at once. The flip waits for the owner,
and it stays OWNER-GATE (`enforcement-flip`).

CH-TEAM-2b (task 6008) adds the workflow step `channel_post`. The step parks,
runs and posts only when `TEAM_CHANNELS_ORGS`, `DECISIONS_ORGS` and
`WORKFLOW_UNATTENDED_ORGS` all list the org
(`gateway.routes.workflows.channel_post.org_allowed`). Off, the catalog lists
no `channel_post` entry, and a publish, a rollback or a run with the step is
refused. The pause route `/admin/team-channel-posts/pause` answers 404 off the
flag. Each call asks the lists again, so a reload applies at once.

CH-TEAM-2c (task 6009) adds no flag. The level route
`/workflows/{id}/channel-posts/{node}/level` answers 404 while
`channel_post.org_allowed` refuses the org. The cap route
`/admin/team-channel-posts/level-cap` answers 404 off `TEAM_CHANNELS_ORGS`.
A run reads the level and the cap only for an org that the three lists open.
Each call asks the lists again, so a reload applies at once.

`TEAM_CHATS_CONNECT_ORGS` opens Connect WhatsApp for each listed org
(`team_chats.md` §7.12, D272). It needs `TEAM_CHATS_ORGS` too. On, an admin
connects the company number from the page Team chats, and the door
`/internal/team-chats/*` takes the messages of the linked groups. Off, the door
answers a signed 404 and changes nothing. `*` lists every org, and the default
is empty.

Its one reader is `gateway.team_channels.flags.team_chats_connect_allowed`.
Each request asks it, so a reload applies at once. Any value other than empty
is OWNER-ONLY (`work_plan.md` §6 D4).

`TEAM_CHATS_DAY_PUSH_ORGS` sends the morning push of the groups to each reader
in a listed org (`team_chats.md` §7.13.5, TC-9d). It needs `TEAM_CHATS_ORGS`,
`WEB_PUSH_ENABLED` and `CALENDAR_REMINDERS` too. The push holds the counts of
yesterday, and no text and no name. `*` lists every org, and the default is
empty.

Its one reader is `gateway.team_channels.flags.team_chats_day_push_allowed`. The
send step asks it again, so a reload also stops a push that is planned. Any
value other than empty is OWNER-ONLY (`work_plan.md` §6 D4).

`TEAM_CHATS_FILES_ORGS` keeps the photos and the files of a linked WhatsApp
group for each listed org (`team_chats.md` §7.15, FILES-1a). It needs
`TEAM_CHATS_ORGS` and `TEAM_CHATS_CONNECT_ORGS` too. Off, no file is asked for,
and the door of the files answers a signed 404. The files of before stay, and
the sweep of the removed files reads no flag. `*` lists every org, and the
default is empty. Never set `*` while `OBJECT_STORE_ENABLED` is off, because the
bytes then go to Postgres.

Its one reader is `gateway.team_channels.flags.team_chats_files_allowed`. The
gateway asks it again before it writes a file, so a reload applies at once. Any
value other than empty is OWNER-ONLY (`work_plan.md` §6 D4).

`TEAM_CHATS_OFF_ORGS` turns Team chats off for each listed org, also when
`TEAM_CHATS_ORGS` is `*` (task 6174). The org loses the page, the routes, the
chat packs, the insights and Connect WhatsApp. The data stays. `*` closes every
org, and the default is empty. Its one reader is
`gateway.team_channels.flags.team_chats_allowed`, and a reload applies a change.
An `--add` of one org id closes, so it needs no answer. To take an org off the list is
OWNER-ONLY (`work_plan.md` §6 D4), because it opens the history again.

`TEAM_CHATS_ORGS` opens Team chats for each listed org (`team_chats.md`,
D271). On, the org keeps the messages of a work group, and a named person
reads them. `*` lists every org, and the default is empty. Off, each route of
`/team-chats` answers 404 before any other check. The sweep of the old
messages reads no flag. TC-3a: a run of a listed org reads whether its chat
read a team chat. TC-3b: only a listed org has the chat pack `team-chats`, also
where `TOOL_PACKS` is `*`.

Its one reader is `gateway.team_channels.flags.team_chats_allowed`. A reload
applies a change. Any value other than empty is OWNER-ONLY (`work_plan.md` §6
D4), because the store holds the words of real people.

`TEAM_CHATS_REPLY_ORGS` lets Mira answer in a linked WhatsApp group, when a
person of the company tags her (`whatsapp_assistant_channel.md` §19.3, FO-71b).
It needs `TEAM_CHATS_ORGS` and `TEAM_CHATS_CONNECT_ORGS` too, and it needs no
`TEAM_CHANNELS_ORGS`. On, the gateway stores who tagged her. Off, it stores no
tag, so a later flip answers no old message. `*` lists every org, and the
default is empty.

Its one reader is `gateway.team_channels.flags.team_chats_reply_allowed`. A
reload applies a change. Any value other than empty is OWNER-ONLY
(`work_plan.md` §6 D4), because an answer reaches real people.

`TEAM_CHATS_VOICE_ORGS` turns the voice notes of a linked WhatsApp group into
text for each listed org (`team_chats.md` §7.11, TC-8b). It needs
`TEAM_CHATS_ORGS` and `TEAM_CHATS_CONNECT_ORGS` too. On, the audio goes to a
speech service, and the org pays with its AI credits. Off, no audio is asked
for, and the door of the audio answers a signed 404. `*` lists every org, and
the default is empty.

Its one reader is `gateway.team_channels.flags.team_chats_voice_allowed`. The
gateway asks it again before it stores the words, so a reload applies at once.
Any value other than empty is OWNER-ONLY (`work_plan.md` §6 D4).

`TODAY_RULE_ORGS` moves the Today chip of My work and its count to the one
Today rule (`my_day_command_centre.md` §9.2). A reload applies it, and the flip
stays OWNER-GATE (`enforcement-flip`).

`TOOL_FAILURE_LOG_ORGS` turns on the record of tool failures for each listed
org (`tool_failure_log.md` §6, TOF-2b). A capture site writes one row in the
org and adds one count to the platform rows of the failure store. `*` lists
every org, and the default is empty. Its one reader is
`acb_common.failure_log.failure_log_on`, and each record asks it. A reload
applies a change, and the flip stays OWNER-GATE (`enforcement-flip`). Flip
`TOOL_FAILURE_TASKS` with it and restart, or the event rows stay with no prune.

`TOOL_SEARCH_ORGS` gives the chat of each listed org the tool `find_tools`
(`one_assistant_context.md` §4.2.9, TS-2a). It acts only where `TOOL_PACKS`
gives a pack. `*` lists every org, and the default is empty. Its one reader is
`acb_skills.tool_packs.tool_search_on`. The apply of the tool packs asks it at
the start of each run, so a reload applies to the next run. Any value other
than empty is OWNER-ONLY (`work_plan.md` §6 D4), and the §3a window does not
open it.

`TOOL_TURN_BUDGET_ORGS` turns on the per-turn budget of a read tool
(`chat_failure_modes.md` §4 row B5, HRD-5). It covers `search_company`
and `find_tasks`. For each listed org, one of these tools may give
3 empty or refused answers in a turn. Its next call in that turn does not run.
The answer tells the chat to ask the member one question.

`*` lists every org for this flag,
and the default is empty. Its one reader is
`orchestrator.tool_turn_budget.tool_turn_budget_on`. A flip stays OWNER-GATE
(`enforcement-flip`).

`TRIAGE_VERDICT_ORGS` turns on the stored triage verdict of each listed org
(`software_factory.md` §3.3b, SF-3b). A capture of an intake item, and an
edit of its text, enqueue one `align.triage` job. Then the job writes the
verdict as one row in `pm_alignment_findings`. `*` lists every org, and the default is empty.

Its one reader is
`gateway.routes.projects.flags.triage_verdict_allowed`. A reload applies a
change. The job also needs `JOB_QUEUE`, and the model mode comes from
`projects_decide_orgs`. Any value other than empty is OWNER-ONLY, because the
job spends credits.

`USAGE_PRESENCE_ORGS` records which modules each member uses
(`operator_usage_analytics.md` §5.1 and §5.2, USG-2). For a listed org, the app
shell sends the module on the screen once a minute. One job for each hour
writes the daily totals. The rows hold ids, counts and keys of a closed list.
They hold no URL, no title and no name.

`*` lists every org for this flag, and the default is empty. Empty means that no
statement runs, and that `POST /usage/presence` answers `{"on": false}`. Write
the id of the tenant org, never a slug. The retention does not read the flag, so
old rows go when it is off too.

The capture itself needs `JOB_QUEUE`, and so do the totals and the retention.
With the queue off, the route answers `{"on": false}` for each org, because no
job would delete the old rows.

The one reader is `gateway.usage_presence.presence_allowed`. A reload applies a
change. A tab that read "off" records again after its next page load. The flip is
OWNER-ONLY, because the rows name people. The privacy notice of §9 comes first.

`USER_TOOL_DISABLED_ORGS` is the off switch of the `tools` target of the
sandbox broker (`agent_sandbox.md` §12.7, SBX-6a). It is a deny list, and it
opens nothing. The `tools` target still needs `tools:<org>` in
`MAF_CODING_SCOPE`. The default is empty, and empty disables no org. `*`
disables every org.

For a listed org, `build_tool` and `run_tool` refuse each new step. A step
that runs now finishes. The reaper stops an idle `tools` container of the org
at the next tick. While `SELF_SERVE_SIGNUP_ENABLED` is true, a `tools:*`
scope entry reads as off, and only a `tools:<org>` entry opens an org.

The one reader is `orchestrator.sandbox_broker.tools_enabled`. A reload
applies a change. The flip stays OWNER-GATE (`enforcement-flip`).

`USER_TOOL_INLINE_ORGS` turns on the inline build of a user tool for each
listed org (`agent_sandbox.md` §12.8, SBX-20b). `*` lists every org, and
the default is empty. It opens nothing alone. `build_tool` still needs its
switches, and `sandbox_broker.tools_enabled` still decides.

For a listed org, a `no_match` answer of `find_tools` tells the chat to
call `build_tool` now. In a session with no mark, the build shows no card
and uses the image packages only. A failed build writes a failure row.
A marked session still shows the build card.

Do not turn it on before the owner decides call O4 (task 3981). A web page or
an MCP result frames its text and does not mark the session. So a chat that read
an injected page can still build with no card. The build gives no new read
access, because the door reads as the member. The harm is model code that an
injection steered, kept as a private tool.

The one reader is `acb_skills.user_tool_build.inline_on`. It reads the
bound tenant only, and a fault reads as off. A reload applies a change.
The flip stays OWNER-GATE (`enforcement-flip`). Do not turn it on before
SBX-21 merges.

`USER_TOOL_SHARE_ORGS` is the share switch of the stored user tools
(`agent_sandbox.md` §12.7 decision 6, SBX-6b). It is an allow list. The
default is empty, and then only the owner of a tool runs it. For a listed
org, a member runs the version that their own private install or the widest
install that reaches them gives, when that version is approved.

While `SELF_SERVE_SIGNUP_ENABLED` is true, a `*` entry reads as off, and only
an explicit org entry opens an org. The one reader is
`gateway.studio.packages_store.tool_share_open`. A reload applies a change.
The flip is OWNER-ONLY (gate SBX-G7).

`WAITING_CHAT_ORGS` lets `home_read` serve the view `waiting` in the chat of each
listed org (`waiting_on_me.md` §8, AP-10b, task 2227). The view reads what waits
on the member, and it writes nothing. `*` lists every org, and the default is
empty. It also needs `HOME_TOOLS_ORGS`. The route needs `WAITING_ORGS`, and
without it the view says that waits are not on.

Its one reader is
`acb_skills.home_tools.waiting_view_on`, and a reload applies at the next call.
The owner approves the flip (D218).

`WAITING_ORGS` opens `GET /shell/waiting` and `GET /shell/waiting/count`
(`waiting_on_me.md` §7.3). Its one reader is
`gateway.routes.shell.waiting.waiting_allowed`. A reload applies a change. The
flip stays OWNER-GATE (`enforcement-flip`).

`WAIT_SHARE_ORGS` shows the wait share in the program strip of the Agents view
(`software_factory.md` §5.1, AMR-16). For a listed org, the summary read and the
tree read of the map add `wait_share`. It is the share of today's run time (UTC)
that waited on an ask to a person. `*` lists every org, and the default is empty.
Empty means the key is not in the answer. The read also needs
`AGENTS_VIEW_ORGS`, `AGENT_MAP_ORGS` and `AGENT_LENSES_ORGS`.

The one reader of `WAIT_SHARE_ORGS` is `gateway.wait_share_flag.wait_share_allowed`,
and only the gateway reads it. A reload applies a change. The flip stays
OWNER-GATE (`enforcement-flip`), after the owner preview.

`WHATSAPP_BOT_FILES_ORGS` lets Mira read a photo or a document that a member
sends to the bot number, for each listed org (`whatsapp_assistant_channel.md`
§20.2, FILES-5a). It needs the org on `WHATSAPP_ASSISTANT_ORGS`, and it needs
`WHATSAPP_ASSISTANT_NATIVE_UI`. On, the gateway keeps the file in the folder of
that chat, and the run can open it. A voice note becomes text through the speech
service of the org, and the org pays (§20.3, FILES-5b). No audio stays. Off, the
member gets one plain line, and nothing is stored. The files of before stay in
their chats. `*` lists every org, and the default is empty.

Its one reader is `gateway.routes.whatsapp_channel.flags.files_enabled`. The run
asks it again before the fetch, so a reload applies at once. Any value other
than empty is OWNER-ONLY (`work_plan.md` §6 D4), because the store holds the
files of real people, and a speech service gets their voice. Turn on `IMAGE_ANALYSIS_ORGS` for the org too, or Mira
reads the text in a photo and cannot see the picture.

`WHATSAPP_REAUTH_ORGS` stops the calls of a WhatsApp number whose token Meta
refuses (`whatsapp_message_manager.md` §12.4.2, WA-C4a). For each listed org,
error 190 marks the number `reauth_needed`. Its sends and its media fetch then
wait for a new token. `*` lists every org, and the default is empty. Empty
means that no number is marked, and the bell source `whatsapp_numbers` reads
`absent`. A new token clears a mark with the flag on or
off. The reconnect of a company number needs `WHATSAPP_BOTS_ORGS` too, and its
bell row shows without it. ⚠️ If the flag goes off while a company number is marked, the sweep spends
its three tries and the open media ends failed. Connect the number again first.
Its one reader is `gateway.routes.whatsapp.reauth.reauth_enabled`, and only the
gateway reads it, so the env file of the edge does not need it. A reload applies
a change. The flip stays OWNER-GATE (`enforcement-flip`), after the owner
preview of WA-C4b.

`WHATSAPP_TEAM_INVITE_ORGS` lets an admin of each listed org invite the team to link
WhatsApp (`proactive_reach.md` §20.7, WN-6, task 7157). It shows the section
"WhatsApp for the team" on the Members tab, and it gives the orchestrator the chat tools
`whatsapp_team` and `invite_to_whatsapp`. An invite is one bell row of the member for 7
days, and it sends no message. `*` lists every org, and the default is empty. Empty
answers 404 on `/admin/whatsapp-team`, and it hides each open invite. Set it on the
gateway and on the orchestrator. Also set `REACH_SETTINGS_ORGS`,
`WHATSAPP_ASSISTANT_ORGS` and the number of the WhatsApp chat first, or an invite
answers 409.

Its one reader is `gateway.routes.whatsapp_channel.flags.team_invite_on`, and a reload
applies at the next call. The owner approves the flip, `enforcement-flip`.

`WHATSAPP_TEAM_NUMBER_ORGS` lets the linked WhatsApp number of a company also
write to its own team (`team_chats.md` §7.12.8, WN-10, D286). It needs
`TEAM_CHATS_ORGS` and `TEAM_CHATS_CONNECT_ORGS` too. An admin of the org must
then turn "Send to the team" on. Off, nothing goes through the number, and its
door answers a signed 404. `*` lists every org, and the default is empty. The
sweep of the waiting messages visits only an org that the list names.

Its one reader is `gateway.team_channels.flags.team_number_allowed`. A reload
applies a change. Any value other than empty is OWNER-ONLY (`work_plan.md` §6
D4), because WhatsApp can block the number.

`WORKFLOW_HTTP_ALLOWLIST_ORGS` restricts the workflow step `http.request` to the
allowed hosts of the org (`workflows_app.md` §16.6, FO-62, task 4476). For each
listed org, a call to a host off the list fails with a reason. An empty list
refuses each host, so an admin fills the list before the flip. `*` lists every
org, and the default is empty. Empty lets a step call any public host. While the
flag lists any org, a call with no org is refused. Its one reader is
`gateway.routes.workflows.core.http_allowlist_on`, and each call asks it. A
reload applies a change, and the flip stays OWNER-GATE (`enforcement-flip`).

`WORKFLOW_STOP_ORGS` lets a disable stop a workflow run that is running
(`ai_studio_rows/J3c.md`, slice J3c-1). For each listed org, the engine starts
no new node after a disable, and the run ends `cancelled`. A resume of a paused
run of a disabled workflow starts nothing. `*` is not a wildcard. Its one
reader is `gateway.routes.workflows.stop_flag.stop_on`, and each run asks it.
A reload applies a change, and the flip stays OWNER-GATE (`enforcement-flip`).

`WORKFLOW_STUDIO_GATE_ORGS` turns on the authoring gate of `/workflows`
(`ai_studio.md` §14 J1-3). For each listed org, a workflow write needs
`feature:studio` on top of `feature:workflows`. `*` lists every org. Its one
reader is `gateway.routes.workflows.core.author_gate_on`, and each request
asks it. A reload applies a change, and the flip stays OWNER-GATE
(`enforcement-flip`).

`WORKFLOW_STUDIO_WRITE_ORGS` is the switch of a workflow that writes to a
Studio app (`ai_studio_rows/BRAIN-5.md`, tasks 6686, 6687 and 6689). For each
listed org, a run that a record change started may write one record, after the yes
of the owner of the workflow. The write can take values of the record that
changed (5d).

One workflow holds at most 5 open cards. One workflow
also starts at most 20 runs in 60 seconds from Studio record events, and at most
500 in a day. `*` lists every org, and the default is empty. Empty writes
nothing from an event run, and sets no limit on record events.

The write needs four more lists for the org: `AUTO_PARK_ORGS`, `DECISIONS_ORGS`,
`WORKFLOW_UNATTENDED_ORGS` and `STUDIO_ORGS`. `WORKFLOW_UNATTENDED_ORGS` takes no
`*`. With one of the other three off, the run stops with a plain reason and
nobody gets a card. With `WORKFLOW_UNATTENDED_ORGS` off, no event starts a run.
The scheduler process reads the answers, so `WORKFLOW_SCHEDULER_ENABLED` stays on.

The one reader of `WORKFLOW_STUDIO_WRITE_ORGS` is
`gateway.routes.workflows.core.studio_write_on`. Each record event, each card and
each write asks it. The catalog of the workflow editor asks it too, and then the
editor says what starts the step, and which other list stops it. So a flip to off also stops a write that waits on its card. A
reload applies a change, and the flip stays OWNER-GATE (`enforcement-flip`).

`ZOHO_BOOKS_HEALTH_ORGS` turns on the hourly health check of the Zoho Books
dataset store (`email_app_master_plan.md` §24.2d, DIG-6c, task 5480). For
each listed org, the one job of `MAIL_HEALTH_ORGS` also reads the fetched rows
of each Books connection, for five classes of broken row. `*` lists every
org, and the default is empty. Empty reads no dataset row. Each Books class is
`log`, so it files no task until a canary reads it zero.

Its readers are `gateway.mail_health.zoho_books_health_orgs` and
`gateway.mail_health.zoho_books_org_enabled`. The seed and each job ask them,
so a reload applies at the next hour. A flip is `enforcement-flip`.

A reload does NOT apply any other key. The log names each one under
`restart`. That includes:

- an on/off switch such as `CALENDAR_REMINDERS`, `JOB_QUEUE` or
  `WEB_PUSH_ENABLED`. A background loop decides at start whether it runs.
- a security gate such as `V1_ALLOW_CALLER_ENDPOINT_OVERRIDE`. A module
  copies it at import.
- each secret, URL, port and password, including `PGPASSWORD`.
- each `DB_` and `REDIS_` setting.

## The procedure

1. Make sure that the gateway has the reload. If `flag_reload` is not
   `true`, stop. A gateway without the handler ends on SIGHUP, and systemd
   then starts it again with no drain.

   ```bash
   curl -s http://127.0.0.1:8080/version
   ```

2. Make a backup of `/opt/acb/app/.env`. Then change one `*_ORGS` or
   `*_MODES` line.
3. Send SIGHUP to the main process only:

   ```bash
   sudo systemctl kill -s HUP --kill-whom=main acb-gateway
   ```

   ⚠️ Keep `--kill-whom=main`. Without it, systemd sends the signal to each
   process of the unit, and a child process of an agent ends on SIGHUP.

4. Read the result. The line names keys, never values.

   ```bash
   sudo journalctl -u acb-gateway -n 50 -o cat | grep flags.reload
   ```

   - `flags.reloaded applied=[...]`: those flags are live.
   - `restart=[...]`: those keys changed in the file and need a restart. Do
     the restart at a quiet time, and say why in the same message.
   - `flags.reload_refused`: the new settings did not validate. Nothing
     changed. Fix the line and send SIGHUP again.

5. Check that the process did not change
   (`systemctl show acb-gateway -p MainPID`). `flags_reloaded_at` in
   `/version` moves only when a flag was applied.

## How the reload keeps other keys as they are

The reload builds the new settings from the RUNNING settings plus the
applied flags. It does not read the environment or the env file again. So a
key that the file gained after the start stays dormant until a restart.

## Fences

- No module reads a reloadable flag at import.
- No start function of the gateway lifespan reads one. The fence resolves
  calls as Python does, three calls deep. A loop that a start function
  spawns reads its flags on each tick, so the fence does not enter it.
- No module keeps `get_settings()` in a module name, and no new cached
  function reads the settings.

The reload covers the gateway only. The workbench, the agent edge and the
customer console still read their flags at start.

## Flip with the tool, not by hand

Task 4086. Run `scripts/flag_flip.sh` on the box as `acb`, from `/opt/acb/app`:

    bash scripts/flag_flip.sh TOOL_PACKS_ORGS --add <org id> --task <n>
    bash scripts/flag_flip.sh DECIDE_FEATURE_MODES --add email.cold_check=shadow --task <n>
    bash scripts/flag_flip.sh CRM_ORGS --off --task <n> --dry-run

The tool refuses a name that is not in `acb_common/flag_registry.py`. It
refuses a flag in `OWNER_ONLY_FLAGS` without `--owner-approved <answer id>`.
`--off` and `--remove` need no answer id, because closing a flag is the safe
way. For `TEAM_CHATS_OFF_ORGS` it is the other way round. Only `--add <org id>`
closes there, and each other change needs the answer id. Each refusal comes before any write.

⚠️ **On Aroh, a flip lasts until the next render** (task 6346). The render of
the Aroh VM writes `.env` again at each boot and each `redeploy`, and the
parity overlay sets many flags to `*`. To close a flag for good on Aroh, change
`deploy/gcp/parity/` or the metadata key (`deploy/gcp/README.md` §5c).
`TEAM_CHATS_OFF_ORGS` has its own key, `aroh-team-chats-off-orgs`. Set it too,
or the company opens again (`docs/team_chats_runbook.md` §4). A rollback also
brings back the old flags, because it does no render.

`BC_CONNECTOR_ORGS` has its own key too, `aroh-bc-connector-orgs` (task 6632).
`AROH_BC_CONNECTOR_ORGS` in `gcp.prod.conf` holds the list of tenant org ids, and
it refuses `*`. Add an org only after a named yes for that org.

⚠️ A merge and a release do not change this list. Run `infra.sh configure
<live SHA>` before the release, as in `docs/team_chats_runbook.md` §4. Else the
old list stays, and an org that you took out stays open. After the release,
`infra.sh flags` must show `BC_CONNECTOR_ORGS n=<count>`.

`GITHUB_APP_ORGS` has its own key too, `aroh-github-app-orgs` (task 6868).
`AROH_GITHUB_APP_ORGS` in `gcp.prod.conf` holds the tenant org ids, `none` or
`all`. The same `infra.sh configure` rule binds it, or the next render writes the
old list again. `deploy/gcp/GITHUB_APP.md` §3 and §4 hold the steps.

The tool takes the deploy lock, because a release writes `.env` too. It writes
each env file in place, so the file keeps its inode. It writes the root `.env`.
For a flag in `EDGE_FLAGS`, it also writes `apps/services/agent_edge/.env`,
because the edge reads only that file.

Then the tool sends the SIGHUP above, and reads the gateway log after that
point. When the root `.env` changed, the `flags.reloaded` line must name the
key. When it did not change, a line that applies nothing proves that the
gateway loaded this value, at its start or at its last reload. For an edge flag, the tool restarts
`acb-agent-edge` when its process runs another value, and checks the new
process.

So the tool also repairs a hand edit. Run it with the value that the files
already hold. It then makes each service run that value. The chat-turn smoke
runs after the tool frees the deploy lock.

The tool prints the rollback commands. It appends one line to
`/opt/acb/acb-flag-flips.log`. Fence: `tests/unit/test_flag_flip.py`.
