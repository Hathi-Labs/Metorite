# Chat parity — each UI action is also a chat action

**Status: ACTIVE. P-0 is BUILT (2026-11-01, branch
`chat-parity-p0-mt-7f1c2417`).** The fence `tests/unit/test_chat_parity.py`
holds each request of the control plane to one decision. Today's gaps sit in
a debt list, so CI passes. §6 sets the order of the slices.

**PAR-1 (task 3099, no dead end) is BUILT, 2026-11-17, with no flag.**
`show_in_app` opens every live page of `nav.ts`, the Admin pages too
(`orchestrator/in_app_path.py`, `PANES`). `/settings/organization` opens for an
admin of the org only, by the right of the verified run member, and a member
who is no admin gets "Only an admin of your organization opens Organisation."
The Organisation page reads `?tab=` once (`orgTab.ts`), so the chat lands on
Members & roles. `acb_skills/chat_parity.py` gains `APP_PAGE`: the live page of
each app, for an act that has no chat tool yet. `None` marks an app with no
live pane (notes, memory, agents, and whatsapp since 2026-11-30, QW-4). PAR-1c (task 3677, Done) gave the chat and
the sidebar one admin right for the page: `admin:members:read`.

**Task 4271 (the meeting and live reads of Notes) is BUILT, 2026-11-28, with no
flag and no migration.** Eight read tools of the dark pack `notes` pay eight
Notes GET rows (41 to 33). Five GET rows stay for their side effects. §6.2
names them.

**Task 4345 (P-4e-2, the meeting writes of Notes) is BUILT, 2026-11-29, with
no flag and no migration.** Seven card tools of the dark pack `notes` pay the
`PATCH` and the six `PUT` rows of one meeting (33 to 26). §6.2 names them.

**Task 4645 (P-4e3, the lifecycle writes of Notes) is BUILT, 2026-12-01, with
no flag and no migration.** Four card tools of the dark pack `notes` pay four
rows (26 to 22). They create and delete a meeting, and they approve and reject
an action item. §6.2 names them.

**Task 4727 (P-4g, the AI question of Notes) is BUILT in part, 2026-12-01, with
no flag and no migration.** One tool of the dark pack `notes` pays the `/ask`
row (22 to 21). The `/context/deep` tool is not built: no owner-checked read
shows the value of `deep_context` today. §6.2 names the four rows that stay.
The ask shows one card before each question, and a marked chat keeps it (owner
answer `1c674848`, 2026-12-01).

**PAR-12 (task 4129, the AI Studio rows of P-9) is BUILT, 2026-11-28, with no
flag and no migration.** Three tools that exist pay the four AI Studio rows, so the
AI Studio ceiling goes from 4 to 0. `studio_delete_package` with `act` `keep`
or `restore` sends Keep and Restore of the end-date bar. It reads the lifetime
first, and it offers only what the bar offers. A chat that read outside mail
shows one card with the install row.

`studio_package_get` with `version` reads one version. It shows the outline only, because the Publish dialog shows names
only. `studio_list_actions` with `gaps` reads the tool gaps. The route gates it
on `studio:publish`, and each need sits in the untrusted frame. Fence:
`tests/unit/test_studio_package_tools.py`.

**PAR-9b (task 4816, the install POST of P-9) is BUILT, 2026-12-01, dark,
with no flag and no migration.** `studio_install_package` joins the dark pack
`studio-approvals`. It pays the install row, so the AI Studio ceiling goes from
1 to 0. §6.4 holds the row.

**PAR-13a (task 4928, the `device` kind) is BUILT, 2026-12-02, with no tool,
no pack, no flag and no migration.** The owner answer cb7b2e30 added the
exempt kind `device` (§2). The four push rows of the shell are `device`
exemptions, so the shell ceiling goes from 9 to 5. §6.4 holds the row.

**PAR-13c (task 5006, the `file-upload` kind) is BUILT, 2026-12-04, with no
tool, no pack, no flag and no migration.** The owner answer 5072291e on task
4920 added the exempt kind `file-upload` (§2). Seven upload rows are
`file-upload` exemptions. The people ceiling goes from 5 to 1, the email
ceiling from 2 to 1, and the chat ceiling from 3 to 1. §6.4 holds the row.

**PAR-13b (task 4948, the `member-only` kind) is BUILT, 2026-12-04, with no
tool, no pack, no flag and no migration.** Ruling 2 of the owner answer
144a6c64 on task 4920 added the exempt kind `member-only` (§2). Two rows are
`member-only` exemptions: the agent-access switch and the WhatsApp link code.
The settings ceiling goes from 6 to 5, and the whatsapp ceiling from 6 to 5.
§6.4 holds the row.

**PAR-14 (task 5117, the profile deletes) is BUILT, 2026-12-04, dark, with no
migration.** The owner answer cda8cbf1 (option a_allow_card) lets the chat
delete the assistant profile. ONE card names the count of what goes. The new
tool `profile_delete` of the pack `settings` pays five rows. They are Forget
everything, the interview reset, the reset of one area, and the two summary
deletes. The settings ceiling goes from 5 to 0.

The flag `ASSISTANT_PROFILE_CHAT_DELETES_ORGS` is off by default. Off, the tool
refuses, and the gateway answers each chat call of the five routes with 422.
On, the gateway takes a chat call only with `X-Profile-Offer: 1`, the yes of
the card. A WhatsApp call stays a 422. Each other route that refuses
`X-Profile-Via` still refuses it. A held chat drops the tool
(`egress.HELD_OFF_PACK_WRITES`).

Fences: `tests/unit/test_profile_chat_delete.py` and
`tests/unit/test_profile_chat_delete_r8.py` (R8). §6.4 holds the row.

The tool reads the install terms of the consent screen first. It always shows
them on one card, in every chat. Then it sends the POST with the
`consent_hash` and the `version` of that read. An org install of a version
with no approval gets 202 pending. That case installs nothing, and the owner
must install again after the approval. Fences:
`tests/unit/test_studio_install_tool.py` and its R8 twin.

**PAR-0 (task 3098, 2026-11-22): §6 holds the ladder of the epic, and §7 its
decisions.** §6 sets the order of the work now.

**PAR-5 (task 3108, wave P-8c) is BUILT, 2026-11-22, dark.** The new pack
`settings` pays 20 Settings rows, and the settings ceiling goes from 30 to 10.
Its owner is `settings-keeper`, a pack-only owner such as `studio-builder`. The
pack is in no `FOLLOWS` entry, so it is on only where `TOOL_PACKS` names it.
The tools are in `acb_skills/settings_tools.py`, and `profile_read` is in
`acb_skills/profile_tools.py`.

**SW-31c (task 1531) is BUILT, 2026-12-01, dark.** Two tools join the pack
`settings`: `agent_guidance` and `set_agent_guidance`. They pay the guidance
read and save, and the settings ceiling goes from 10 to 8. The save shows one
card. A held chat drops it (`egress.HELD_OFF_PACK_WRITES`). The tool refuses
text with hidden characters. Follow-up: the save sends no expected version.
So the tool does not catch a save of another member just before its POST.

A change to the member's own look, time zone, starred apps or number system
acts at once. Its answer names the old value for the undo (D-CF-5). A change
to the default look, the number system of the organization or the logo shows
one card. Ten Settings rows stayed in the debt:

- The guidance read and save stay with SW-31c (task 1531).
- Forget everything, the interview reset and the summary deletes stayed
  because `personalization.md` made each one a Settings act. The gateway
  refused a chat write of them with 422. The owner answer cda8cbf1 allowed
  them behind one card, and PAR-14 (task 5117) paid all five.
- The write of the agent switch stayed because EA-6h says that only the member
  sets it, in Metorite. PAR-13b (task 4948) later exempted it as `member-only`.
- `GET /auth/me` and `GET /settings/llm` were not in the slice. Task 4662
  paid them.

Fence: `tests/unit/test_settings_tools.py`.

**Task 4662 (wave P-8) is BUILT, 2026-12-01, dark, with no flag and no
migration.** Two new parts of `settings_read` in the pack `settings` pay the
last two Settings reads, so the settings ceiling goes from 10 to 8. The part
`access` reads `GET /auth/me`: the roles, the apps that the member may open
and why not, the agents and the rights. The part `models` reads
`GET /settings/llm`: the model of each AI tier, and which providers have a key.

Neither route answers a secret, so the parity table puts both rows in
COVERED, and neither is a `secret` exemption. The two parts keep an allow-list of fields. They drop
`user_id`, the id of the organization, the env var name of each key and the
proxy URL. The tool keeps out each new field of a route. Each route needs only a
signed-in member, and the tool adds no rule. So a member whom the route
refuses gets the same status from the chat and from the page.

The part `access` shows nothing when `/auth/me` names another identity. The
name of the organization goes in one untrusted frame.

`offset` and `limit` page each list of `access` through `acb_common.paging.paged`. Each list is at
the top of the answer, so its hint reaches the rest of that list. The part
`models` pages one list: a flat list of model rows, and each row names its
provider. The tiers and the providers are not paged, because the route builds
them from fixed tables in code. A test follows each hint to the end at several
limits, and it reads every row.

The two parts use the HTTP call and the run member of the other parts. So the
pack has one path to Settings. The pack words for the two parts are whole
questions, such as "what are my roles" and "which model tiers". A bare "my
access" or "model tier" loads the pack in a mail turn, so it is not a word.
Fence: `tests/unit/test_settings_access_read.py`.

**P-4b (task 3961, the WhatsApp writes) is BUILT, 2026-11-26, in review, with
no flag and no migration.** The WhatsApp agent gets seven tools, and each one
writes on one card. They pay seven WhatsApp rows, so the WhatsApp ceiling goes
from 13 to 6. §6.2 names the tools and the open row. Fence:
`tests/unit/test_whatsapp_write_tools.py`.

A WhatsApp read marks no chat (task 4010). So for injected WhatsApp text, the
approval card is the only guard of these seven writes.

**P-3, task 3955 (the CRM setup questions, CRM-M2h) is BUILT, 2026-11-27, in
review, with no flag and no migration.** The CRM agent gets six tools.
`crm_list_questions`, `crm_my_question_picks` and `crm_check_question_sum`
read. `crm_answer_setup_question`, `crm_dismiss_question` and
`crm_accept_best_guesses` write, each on one card. They pay six CRM rows, so
the CRM ceiling goes from 52 to 46. Fence: `tests/unit/test_crm_question_tools.py`.

A held chat drops `crm_accept_best_guesses`, because a batch is a bulk act
(D169.3). Its card comes from the route's own dry run.

**P-3e, the last three question rows of task 3955, is BUILT, 2026-11-29, in
review, with no flag and no migration.** The CRM agent gets three more tools.
`crm_undo_dismissal` undoes a dismissal, and `crm_clear_my_question_pick`
clears the member's own pick. `crm_change_setup_answer` changes an answer in
use. Each shows one card first, on a path of `_LISTED_WRITES` (owner answer
47891971 on task 3994).

They pay three CRM rows, so the CRM ceiling goes from 43 to 40. A held chat
drops all three. Fence: `tests/unit/test_crm_question_undo_tools.py`.

**Task 3979 (2026-11-26): §6.6 specifies the documents rung.** The chat edits
an uploaded `.xlsx` or `.docx`, converts it to PDF and attaches it to a draft.
Spec only, and nothing is built. The owner put the converter on `aroh-sandbox-1`
(2026-11-26).

**P-3, task 3952 (the Field studio and the lead conversion map of the CRM)
is BUILT, 2026-11-29, in review, with no flag and no migration.** The CRM
agent gets eight tools. `crm_field_layout` and `crm_conversion_mapping` read.
`crm_edit_field` and `crm_edit_field_section` add and change a field and a
section. `crm_retire_field`, `crm_delete_field_section`, `crm_order_fields` and
`crm_map_conversion_field` retire, delete, order and map. Each write shows one
card first.

The four last writes are four new entries of `_LISTED_WRITES`, by the owner
answer of task 3994. They pay nine CRM rows, and the CRM ceiling goes from 40
to 31, after P-3e of task 3955. These routes log no Change history row. Fences:
`tests/unit/test_crm_studio_tools.py` and `tests/unit/test_crm_studio_tools_r8.py`.

**P-3f, task 3956 (the CRM business rules, saved views and digests) is
BUILT, 2026-11-30, in review, with no flag and no migration.** The
CRM agent gets seven tools. `crm_list_rules`, `crm_list_views` and
`crm_list_digests` read. `crm_edit_rule` adds or changes a rule, and
`crm_edit_view` saves or changes a view. `crm_delete_rule` and
`crm_delete_view` are two new entries of `_LISTED_WRITES`, by the owner
answer of task 3994. Each write shows one card first.

They pay nine CRM rows, and the CRM ceiling goes from 31 to 22. No rule and
no view sends mail, assigns a person or runs by itself. But a rule steers each
later answer of the AI, and a view can be shared. So a held chat drops the
four writes (D169). A chat write of a rule or a view logs `chat` in the Change
history, through `change_log.via_of`. A rule passes the member-words guard of
CRM-Q33 before any card. The view read gives the admin fact in one header, so the chat refuses
a share or a change that the route refuses with 403. Fences: `tests/unit/test_crm_rules_views_tools.py` and
`tests/unit/test_crm_rules_views_tools_r8.py`.

**P-3g, task 3957 (the CRM records) is BUILT, 2026-11-30, in review, with no
flag and no migration.** The CRM agent gets five tools. `crm_module_timeline`
reads the timeline of a module record. `crm_delete_record` deletes a lead, a
deal, a contact or an organization. `crm_update_module_record` changes a module
record in Native mode. `crm_add_deal_contact` and `crm_remove_deal_contact` add
and remove a contact of a deal.

Each write shows one card first. The record delete and the removal of a deal contact are two new entries of
`_LISTED_WRITES`, by the owner answer of task 3994. The record entry takes a
closed word of the four record types and a canonical UUID. A test proves on
the real CRM router that it matches the four record routes only.

The delete card names the notes, calls, meetings and tasks that go, and the
links that go. A record with a Zoho twin leaves a tombstone. No engine sends a
tombstone now (`sync_zoho.SYNC_OFF_UNTIL_CRM_Z5`), so the card says that the
record stays in Zoho. A fence fails when that engine starts. A delete, a module edit and each deal contact write read again after
the click, and write nothing when the read differs from the card.

The four CSV export rows are now class X, of the kind `download`. The chat
makes the same records as a file with `make_document` (DOC-6), so no row passes
through the model. The tools pay six CRM UI actions, so the CRM ceiling goes
from 22 to 16. These routes log no Change history row. A held chat drops the
four writes (D169). Fences: `tests/unit/test_crm_record_tools.py` and
`tests/unit/test_crm_record_tools_r8.py`.

**P-3h, task 3958 (the Zoho connection and the sync) is BUILT, 2026-12-01, in
review, with no flag and no migration.** The CRM agent gets five tools.
`crm_zoho_connection` reads the connection, and `crm_sync_status` reads the
latest run. `crm_sync_health` reads the credits, the counts and the holds.
`crm_sync_now` starts a run, and `crm_set_module_sync` holds or releases one
module.

Each write reads `GET /crm/sync/health` first. A member who is no admin gets
words there, and no card. The Sync now card names the Zoho credits used against
the 24-hour budget, because the run spends them. The hold is a new entry of
`_LISTED_WRITES`. Its key is a fixed count key, or `module:` and a Zoho API
name. A test proves on the real CRM router that the entry matches the hold
route only.

Each write reads the health again after the click, and writes nothing when it
differs from the card. No read prints a token, a refresh token or a client
secret. A held chat drops both writes (D169). A Mirror run keeps all five,
because the routes serve Mirror mode only.

The owner answered the other two rows on task 3958 (answer e060acd8,
2026-12-01, option `map_x`). `POST /crm/connection/disconnect` gets no new
tool. The org-admin tool `disconnect_integration` (PAR-6a, task 3109) pays it.
Its route `POST /integrations/connections/{id}/disconnect` calls the same
`disconnect_zoho` for the Zoho row. The CRM fence takes that row through one
closed map, `SHARED_LOGIC` of `tests/unit/test_crm_ui_actions.py`. A test
proves that both handlers call the one function.

`POST /crm/import/zoho/stages` is class X. It reads Zoho with the global env
credential (`ZOHO_REFRESH_TOKEN`), not with the token of the tenant. Its
`?apply=true` is an owner gate (`work_plan.md` §6 (d)).

So the slice pays seven CRM UI actions, and the CRM ceiling goes from 16 to 9.
Fences: `tests/unit/test_crm_sync_tools.py`,
`tests/unit/test_crm_sync_tools_r8.py` and `tests/unit/test_crm_ui_actions.py`.

**P-3i, task 3959 (the cutover, the settings and the record names) is BUILT,
2026-12-01, in review, with no flag and no migration.** The CRM agent gets
five tools. `crm_cutover_preview` reads what moves when a CRM in Mirror mode
leaves Zoho, and `crm_cutover_status` reads the final sync and the switch.
`crm_settings` reads the mode and the access rule. `crm_record_counts` reads
the count of each record type. `crm_rename_records` renames one record type of
a Native CRM on one card.

Each route needs `admin:access:manage`, so a member who is no admin gets words
and no card. The preview says so in words when Mirror is off (404) or when the
CRM is not in Mirror mode (409 `not_mirror`). The status says so when the
cutover is not on for the org (404). A label, an owner name, a group and a
member email reach the model in a « » fence. No read prints a consent URL, a
token or a secret, and a test feeds each of them into each read.

The rename reads `GET /crm/settings` first, and refuses Mirror mode and a CRM
with no mode before the card. The PUT is a new entry of `_LISTED_WRITES`, with
the body key `labels` only. The body is the whole map: the stored names, with
the one type changed. A new name must be in the member's own words
(`member_said`, the CRM-Q33 guard). The rename reads again after the click, and
writes nothing when a name or the mode moved. The route writes one Change
history row. The row says `chat`, and an admin can undo it there.

A held chat drops the rename (D169), because no owner decision keeps it. A
Mirror run keeps it, because `MIRROR_RECORD_WRITES` holds record writes only.
The tool refuses Mirror mode before its card. An R8 test proves that the names
on the card are the names that the route writes, in org A only.

Four rows are class X, by the recommended option of question 61a5bd20 on task
3959. They are `POST /crm/cutover/start`, `POST /crm/cutover`,
`POST /crm/reset` and `PATCH /crm/settings`. Each is destructive or an access
write, and an admin does it in CRM settings. No tool and no door reaches them.
The agent instructions give the link to the Setup and sync section or to the
Access section.

So the slice pays nine CRM UI actions, and the CRM ceiling goes from 9 to 0.
Fences: `tests/unit/test_crm_setup_admin_tools.py` and
`tests/unit/test_crm_setup_admin_tools_r8.py`.

**PAR-11c (task 4014, rung 8) is BUILT, 2026-11-27, and it ships dark.** The
new pack `chat-files` of `org-admin` holds four tools in
`acb_skills/chat_workspace_tools.py`. `list_chat_files` reads the file list of
this chat and the history of one file. `edit_chat_file`, `promote_chat_file`
and `delete_chat_file` each show one card bound to the run member, and only an
approve sends. The delete card names the file.

Each PAR-11c tool sends the route of the Files panel as the verified run member,
for the chat of the run. A shared room, WhatsApp and a run with no chat get a
refusal and no request. The pack is in no `FOLLOWS` entry, so it stays off
until the owner adds `chat-files` to `TOOL_PACKS`.

The tools pay five chat rows, and three other rows are exempt. The two file
uploads stayed in the debt, as the uploads of P-5b-2 did. The chat ceiling went from 11
to 3. PAR-13c (task 5006) later exempted the two uploads as `file-upload`, so
the chat ceiling went from 3 to 1. §6.4 holds the decision of each row.

The save card of `edit_chat_file` shows each character that the save writes.
Its body starts with two lines that hold no `key: value` field. So the card of
the web app reads no field in the body, and it draws the body as one text. A
text with a lone carriage return, U+2028 or U+2029 gets no card. The shared
fixture `tests/fixtures/chat_file_card_cases.json` pins the body and its drawing.

A promote card puts its warning and both paths in the body, so no clip cuts
them. A card that a clip of `request_confirmation` would cut gets no card.

**P-3, task 3994 (the CRM set-up deletes and the stage order) is BUILT,
2026-11-27, in review, with no flag and no migration.** The CRM agent gets
three tools. `crm_delete_status` deletes a stage or a lead status, and
`crm_delete_lost_reason` deletes a lost reason. `crm_order_statuses` sets the
order of each stage of a kind. Each shows one card first.

The owner allowed a
`DELETE` and a `PUT` on a fixed list of paths only (answer 47891971,
2026-11-26). They pay three CRM rows. After task 3953, the CRM ceiling goes from 52 to 49.
These routes log no Change history row. Fence:
`tests/unit/test_crm_setup_delete_tools.py`.

**PAR-10 part a (task 3970) is BUILT, 2026-11-26, dark.** The chat reads the
Agent Registry and its office view, and gives an agent an avatar, with the pack
`agent-registry`. The agents ceiling goes from 20 to 10. The 9 writes and the
diff of a pending commit wait for task 4018. §6.2 holds the detail.

**PAR-10b-1 (task 4018) is BUILT, 2026-12-01, dark, with no flag and no
migration.** Two tools join the pack `agent-registry`.
`agent_registry_set_skills` turns the skill families of one agent off or back
on, and `agent_registry_rename` sets or clears its display name. Each always
shows one card. They pay two rows, so the agents ceiling goes from 11 to 9.
The other seven writes and the diff read wait for the owner (§7, items 17 to
22) and task 4818. §6.4 holds the block "PAR-10b".

**PAR-10b-2a (task 4834) is BUILT, 2026-12-01, dark, with no flag and no
migration.** The owner decided §7 items 17 to 22 (answer e9ef8df1 on task
4818). Three tools join the pack `agent-registry`.

`agent_registry_register` registers an agent from an `owner/repo` slug. `agent_registry_pull` pulls the
new code of one agent, and `agent_registry_remove` removes one agent. Each
always shows one card. They pay three rows, so the agents ceiling goes from 9
to 6. Task 4835 builds the reject, the delete and the dismiss. §6.4 holds the
block "PAR-10b-2a".

**PAR-10b-2b (task 4835) is BUILT, 2026-12-03, dark, with no flag and no
migration, and merged 2026-12-08 (PR 3554).** The owner decided §7 items 20 to 22 (answer e9ef8df1 on task
4818). Four tools join the pack `agent-registry`.

`agent_registry_reject_mutation` rejects one commit of the self-mutation queue.
`agent_registry_remutate` clears one commit that failed its tests for a new
try. `agent_registry_delete_mutation` deletes the row of one decided commit,
and `agent_registry_dismiss_mutation` deletes the event rows of one run. Each
always shows one card.

The approve stays on the Agents page only, and the diff read is an
`operator-ui` exemption. The agents ceiling goes from 5 to 1. §6.4 holds the
block "PAR-10b-2b".

**P-3, task 3954 (the CRM field map suggestions and the AI analysis) is BUILT,
2026-11-25, in review, with no flag and no migration.** The CRM agent gets five
tools. `crm_mapping_suggestions`, `crm_preview_suggestion` and
`crm_analysis_status` read. `crm_decide_suggestion` and `crm_rerun_analysis`
write, each on one card. A held chat drops `crm_rerun_analysis`, because a run spends AI credits (task 4001). They pay seven CRM rows, so the CRM ceiling goes from
67 to 60. Fence: `tests/unit/test_crm_suggestion_tools.py`.

**P-1b (task 3922) is BUILT, 2026-11-25, with no flag.** The chat drafts a
task from a mail, or from a reply that the member sent, and makes it after one
card. Two tools of the new pack `mail-tasks` pay the six capture rows of mail:
`my_tasks_draft_from_mail` and `my_tasks_capture_from_mail`. The tasks ceiling
went from 7 to 1. §6.4 holds the P-1 slices.

**PAR-3 (task 3105, the Knowledge writes) is BUILT, 2026-11-22, dark behind
`KNOWLEDGE_CHAT_WRITES` (default off).** The orchestrator gets four tools in
`acb_skills/knowledge_tools.py`: `create_page`, `edit_page`, `create_space`
and `edit_space`. The Knowledge ceiling goes from 19 to 15. Fences:
`tests/unit/test_kb_chat_writes.py` and `tests/unit/test_kb_chat_writes_r8.py`.

Each PAR-3 tool shows ONE card with the full text before it saves. A text that
does not fit whole on one card gets a sentence and no card. A new page is
always a draft, and no tool publishes (F2). The chat sends no grant. The
server checks the right, and a 403 comes back as its own sentence.

`edit_page` changes only a draft. For a published page it makes no card and
no write, and it names `propose_edit`, which needs `KNOWLEDGE_PROPOSALS`. The
PATCH route takes no base version, so a draft edit can overwrite a change
that a colleague made while the card waited.

**PAR-3b (task 3901, the other Knowledge debt rows) is BUILT, 2026-11-22, dark
behind `KNOWLEDGE_CHAT_WRITES`.** `move_page` and `revert_page` act on a draft
only, behind one card. The move card shows the old place and the new place.
The revert card shows the full old text under the `_fits` rule. For a published
or archived page, each tool makes no card and no write. Eight reads join with
no card: `list_pages`, `list_recent`, `read_page_version`, `list_backlinks`,
`list_proposals`, `list_sources`, `list_gaps` and `list_maintenance`.

After the approve, `move_page` and `revert_page` read the state of the page
again. If the page is no longer a draft, they write nothing. This makes the
window between the read and the write shorter, but it does not close it. The
real fix is an `expect_state` guard on the server, which is a follow-up.

The Knowledge ceiling goes from 15 to 4. Four rows stay in the debt. Publish,
archive and restore wait for the owner (§7 item 7, D104.4 and F2). The
Knowledge search makes a model call, and it stays deferred (AD-11,
`knowledge_base.md` §8.1). Fences: the same two files as PAR-3.

**P-5b-1 (task 3114) is BUILT, 2026-11-25, and it ships dark.** The new pack
`people` (`acb_skills/people_tools.py`) holds four reads: `people_directory`,
`people_me`, `people_work` and `reach_preview`. Each tool calls the People
routes or the Reach routes as the member. The server projects the HR fields by
the right of the member (D-PC-10). No read writes, and no read shows a card.

The owner `org-admin` holds the pack, and no `FOLLOWS` entry names it. So the
pack stays off until the owner adds `people` to `TOOL_PACKS`. That line turns
on the four reads, the five writes of P-5b-2 and the send of P-5b-5 together.

P-5b-1 paid six people rows and one memory row. The people ceiling went from 19 to 13, and the
memory ceiling from 5 to 4. §6.4 holds the P-5b slices. Fences:
`tests/unit/test_people_tools.py` and `tests/unit/test_people_tools_r8.py` (R8).

**P-5b-6 (task 3947), built 2026-11-25.** The client code that created a person
had no caller, so the slice deleted it. `POST /api/tasks/people` left the UI,
and the people ceiling went from 13 to 12. The gateway route stays.

**P-5b-2 (task 3943) is BUILT, 2026-11-25, and it ships dark.** The pack
`people` holds five writes of the member's own record:
`update_my_profile`, `set_my_skills`, `set_my_credentials`, `add_my_absence`
and `remove_my_absence`. Each write sends a self route of `selfservice.py`
(`/people/me`), so the server finds the row of the caller and no write takes
a person id. Each write shows one card with the exact change: the old and new
value, the row to add, or the row to remove. It saves only on Approve.

Two limits of the card are known. A long old value shows cut, and the new
value always shows whole. A credential that came from a CV loses that mark
when `set_my_credentials` saves it, because the route takes no `source`.

The object fields `working_hours`, `links` and `emergency_contact` merge. The
tool lays the keys that the member gives over the stored object, and it keeps
each other stored key. A key given as null leaves. The card shows the stored
object and the merged object, and the PATCH sends the merged object. A list
or an object shows as the exact JSON that the write sends, with each non-ASCII
character escaped.

The profile write and the two list writes read the row again after Approve.
They save nothing when the row changed while the card waited. A shift name
that matches no shift of the organization saves but changes nothing, so the
answer says so after the save.

No write sends `email` (OD1 B). P-5b-2 paid five people rows, so the people
ceiling went from 12 to 7. Fences: `tests/unit/test_people_tools.py` and
`tests/unit/test_people_tools_r8.py` (R8).

**P-5b-5 (task 3946) is BUILT, 2026-11-26, and it ships dark in the `people`
pack.** The tool `reach_send_brief` sends the member's own brief to the
member's own WhatsApp, after one card each time (OD7 A). It takes no argument.
Only an approve sends `POST /reach/brief`, once and with no body. A held chat
holds the send off.

P-5b-5 paid one people row, so the people ceiling went from 6 to 5. §6.4
holds its acceptance. The owner approves the preview of the card before the
owner adds `people` to `TOOL_PACKS`.

**P-5b-1, a fact for the owner.** The owner may turn the pack on, and
`packs_batch_on` may name an org. Then `reach_preview` can bring the subject of
an outside mail into a WhatsApp turn. The tool marks that chat as one that read
outside text, so each egress tool and each held write then shows a card first.

**P-1c (task 3923) is BUILT, 2026-11-25, and it ships dark.**
The new pack `calendar-connections` holds one tool,
`my_tasks_calendar_connection`. It syncs a connected calendar now, or turns
on or off the switch that shows the member's tasks in it. Each act asks on one
card first. The list read stays in `calendar-day`, as P-1a built it.

The chat does not disconnect a calendar (§7 item 10). P-1c paid two calendar
rows, 4 to 2.

The pack reaches no chat until the owner's `TOOL_PACKS` line names
`calendar-connections`. Until then, "sync my google calendar" loads no pack,
as on main. The owner of the pack is `org-admin`, and the owner picked that
option on 2026-11-26 (§7 item 11). §6.4 holds the P-1c block. Fences:
`tests/unit/test_my_tasks_p1c_tools.py` and
`tests/unit/test_calendar_connections_pack.py`.

**P-5b-4 (task 3945) is BUILT, 2026-11-25, and it ships dark.** The tool
`set_work_schedule` joins the pack `people`. It changes the work schedule of
the company (`PUT /api/people/schedule`), which is the org policy and not the
record of a person. The tool reads `GET /auth/me` first, so a member without
`admin:members:manage` gets plain words and no card. It sends only the fields
to change, onto the policy of now, because the route replaces the whole policy.
It asks the route for a `dry_run`, and ONE card shows the impact that the server
computed: the hours of the company week before and after, how many people
move, and up to ten examples. The tool reads the schedule and the impact again
after Approve, and it sends nothing when one of them moved. It refuses an
unknown field, a value that the route would repair, and a text that the card
cannot show. A change of a list names each entry that it removes or adds, and
`changes={}` reads the schedule first. It paid one people row, so the
people ceiling went from 7 to 6. Fence: `tests/unit/test_people_schedule_tool.py`.

**PAR-2a (task 3102) is BUILT, 2026-11-23, and it ships dark.** The pack
`org-admin` (`acb_skills/org_admin_tools.py`) holds four tools:
`list_members`, `set_member_roles`, `set_member_status` and
`answer_access_request`. Each tool calls the admin routes as the member. Each
write reads `GET /auth/me` first, so a member without the right gets plain
words and no card. Each write then shows one card.

The pack is off until the owner names it in `TOOL_PACKS`. PAR-2a paid six debt
rows, so the admin ceiling went from 36 to 30. Fences:
`tests/unit/test_org_admin_tools.py` and `tests/unit/test_org_admin_tools_r8.py`
(R8).

**PAR-4a (task 3107) is BUILT, 2026-11-24, and it ships dark.** Thirteen tools
join the pack `org-admin` (`acb_skills/org_admin_more_tools.py`). Four are
reads: `list_org_groups`, `list_roles_and_rights`, `read_member_access` and
`preview_member_removal`. Nine are writes, and each shows one card:
`create_org_group`, `edit_org_group`, `delete_org_group`,
`add_org_group_member`, `remove_org_group_member`, `create_org_role`,
`delete_org_role`, `set_member_overrides` and `rename_org`.

Each tool calls the admin routes as the member, and each write reads
`GET /auth/me` first. A write reads its row again after Approve, and it sends
nothing when the row changed. PAR-4a paid 13 debt rows, so the admin ceiling
went from 30 to 17. A held chat holds off the nine writes and keeps the four
reads. Fences: `tests/unit/test_org_admin_more_tools.py` and
`tests/unit/test_org_admin_more_tools_r8.py` (R8).

**PAR-4a is stricter than the page, for the owner to see.** A role create and
an overrides write refuse each right that the caller does not hold. The
member gets plain words and no card. An overrides write that removes a deny
counts that right too. So the chat never gives a role or a member more than
the caller holds. The Organisation page has no such check, and the R8 test
shows the difference.

**PAR-4c (task 3935) is BUILT, 2026-11-24, and it ships dark.** Two writes
join the pack `org-admin` in `acb_skills/org_admin_more_tools.py`:
`remove_member` and `purge_member`. The owner approved the design on
2026-11-24 (answer ca808c74 on task 3107). Each tool reads `GET /auth/me`
first, shows one card, and reads the member again after Approve. It sends
nothing when the member changed.

The removal card shows the status, the roles and the numbers of the seal
preview. The purge deletes the member for good. It refuses with no card and no
request unless the member's own typed words of this turn hold the exact
address. A tool argument never counts. A run with no member turn, a delegated
run and a spawned child refuse too.

The purge card says that the act is one-way. It lists what is lost and what is
kept, and the result gives the counts of the route.

A self-purge refuses before the card. The route refuses the last owner, and
the tool gives its words. A held chat holds off both writes. PAR-4c paid two
debt rows, so the admin ceiling went from 17 to 15. Fences:
`tests/unit/test_org_admin_more_tools.py` and
`tests/unit/test_org_admin_more_tools_r8.py` (R8).
**PAR-4d (task 3936) is BUILT, 2026-11-24, and it ships dark.** Two tools join
the pack `org-admin` (`acb_skills/org_admin_more_tools.py`). `read_seats`
reads each plan, its seats in use, its cap and who holds a seat
(`GET /seats/overview`). When the Customer Console does not know the member as
an admin of the subscription, it reads the counts only (`GET /billing/seats`).
`set_seat` gives one member a seat of a plan, or frees the seat
(`POST /seats/assign` or `/seats/release`).

`set_seat` reads `GET /auth/me` first, so a member without `billing:purchase`
gets plain words and no card. It shows ONE card that names the member, the
plan and the cap. The owner decided on 2026-11-24 that a seat assign or release
is not money (D-PAR-4), so one card is enough. A plan at its cap gets plain
words that name the Billing page, and the chat never buys a seat.

The body of a seat write names no org and no actor (R11). `set_seat` reads the seats again after
Approve, and it sends nothing when they changed. A box with no Console answers
503, and the tools say that seats need the Customer Console. A key of the box
without the `seat_admin` capability gets "seats are not set up on this box".
The tools never read that 403 as a fault of the member.

**Today only the Core seat exists, and the chat refuses it.** The live
catalog holds one active plan, `core`. The Core seat is membership itself
(D19.3), and the Console refuses an assign or a release of it with 400. So
`set_seat` refuses `core` with plain words before any card, and it never picks
`core`. A grid of Core alone gets "no plan the chat can change". So `set_seat`
acts only on a future active plan that is not Core.

Finding for the board: the Seats tab of the page (`SeatsTab.tsx`) has the same flaw. It takes the first
plan of the grid, or `core`, and the Console then refuses the act.

PAR-4d paid the five seat rows, so the admin ceiling went from 15 to 10. A held
chat holds off `set_seat` and keeps `read_seats`. The isolation proof is a stub
Console behind the real seat routes, as the owner decided. The stub derives the
org from the deployment key and the session member, as the Console does.
Fences: `tests/unit/test_org_admin_more_tools.py` and
`tests/unit/test_org_admin_seats_console_stub.py`. The live seats still need
the deployment key and the `seat_admin` grant (owner gates,
`customer_console.md` §8, gates 7 and 8).

**PAR-6a (task 3109) is BUILT, 2026-11-24, and it ships dark.** Seven tools
join the pack `org-admin` (`acb_skills/integrations_admin_tools.py`). The reads
are `read_integrations` and `read_agent_access`. `probe_integration` tests a
service or an MCP server, and `discover_api_setup` proposes the setup of an
API. The writes are `revoke_agent_connection`, `disconnect_integration` and
`set_mcp_server`.

SF-7a (task 4380) adds `set_github_repo_issues`, a write with one card. It
turns the issues of one GitHub repository on or off. `read_integrations` kind
`github_repos` lists the repositories. See `software_factory.md` §4.2.1.

Each tool calls the Integrations routes as the member. Each write of the org
reads `GET /auth/me` first, so a member without `integrations:manage` gets
plain words and no card. Each write then shows one card. A member connection
gets plain words and no card.

`set_mcp_server` never lowers safety. It refuses
always confirm off and the read-only key on, with no card and no request, and
names the Integrations page. After MCP-NC1, always confirm is the only card
that a server tool shows in a member chat.

The two probes and the proposal leave the org, so a held chat holds them off.
A held chat holds off the three writes too. No tool sends the decision of an
app request. PAR-6a paid 17 debt rows, and the MCP add became a `secret`
exemption, so the integrations ceiling went from 22 to 4. Fences:
`tests/unit/test_integrations_admin_tools.py` and
`tests/unit/test_integrations_admin_tools_r8.py` (R8).

**PAR-8a (task 3903, rung 5) is BUILT, 2026-11-22, dark.** It pays the 18 debt
rows of Workflows, so the Workflows ceiling is 0. Seven tools join the pack
`studio-workflows`. They read the runs of a workflow, check a draft and read
the parts of a step. They run a workflow, and make, rename, copy or delete
one. The workflow helper changes a draft, and a tool manages the code modules.

A run, a delete, a change by the helper and a save of a module each show one
card. The pack is not in `FOLLOWS`, so the owner turns it on with a
`TOOL_PACKS` line. PAR-8b builds the shell rows of rung 5. Fence:
`tests/unit/test_studio_workflow_acts.py`.

**PAR-8a, the facts for the owner.** Each chat refuses a text that holds a
character that no person sees, before any card. This covers the input of a
run, a name, a description, the words to the helper and the code and inputs
of a module. The check is the one rule of `hidden_text.py`, so an emoji
and a Persian word pass. So each card shows the text that the route gets. A
card shows module code with a number for each line.

- The routes that save, change and delete a code module have no author gate
  (`modules.py`). That was so before PAR-8a, and the chat can now reach them.
- In a clear chat, the workflow helper and the module writer use model
  credits with no card, as the UI does. In a chat that read outside mail,
  each one shows a card first. The helper saves its new modules as ready
  before the card of the change (`copilot.py`).
- The cards of a test run and of the helper count the steps by type. They do
  not show the text of a step.
- A box with `TOOL_PACKS=*` turns the pack on. So the owner's `TOOL_PACKS`
  line is the switch.

**PAR-9 (task 3950, rung 8) is BUILT, 2026-11-25, dark.** It pays 26 of
the 28 debt rows of Custom Apps, so the apps ceiling goes from 28 to 2. Six
tools join the new pack `studio-apps` of the owner `studio-builder`
(`acb_skills/custom_app_tools.py`). `custom_app_read` reads the list, one app,
its versions, its shares, its checkpoints, its files and its stored data.

The five writes are `custom_app_save`, `custom_app_files`,
`custom_app_publish`, `custom_app_share` and `custom_app_data`. Each tool sends
the route of the UI as the member, so the route keeps its gates. A publish, a
roll back, each share act, a file delete, a restore and a data delete ALWAYS
show one card. The other writes show one card only in a chat that read outside
mail.

The pack has no surface and is not in `FOLLOWS`, so the owner turns it on with
a `TOOL_PACKS` line. Fence: `tests/unit/test_custom_app_tools.py`.

**PAR-9, the facts for the owner.**

- **Decide: two rows wait for a ruling on their kind.** The code of an app
  sends `POST /api/apps/{}/ai/complete` and `POST /api/apps/{}/tools/{}`
  through the `cc` bridge (`ccBridge.ts`). No member click sends them, and no
  kind of §2 fits. A `runtime` kind would take the apps debt to 0. The tool
  registry of the second route is empty since D52, so each call fails today.
- **A share does what the share form does, and no more.** The App Workshop
  shares an app with one email address in the role `use`. The route also takes
  an agent subject and the roles `edit` and `own`, but the page leaves them out
  on purpose. So the chat refuses them with plain words and no card.
- **A publish can widen who opens the app.** The card names who can open the
  app after the publish, and who can open it now.
- **A file write and a value write show no card in a clear chat**, as the App
  Workshop does. The live version changes only at a publish, which always
  shows a card.
- A box with `TOOL_PACKS=*` turns the pack on. So the owner's `TOOL_PACKS`
  line is the switch.

**PAR-11 part a (task 4012, rung 8) is BUILT, 2026-11-26, dark.** The chat
reads and changes the member's own chat list. Three tools join the new pack
`chat-threads` of the owner `org-admin` (`acb_skills/chat_thread_tools.py`).
`list_chats` reads the chat list or the topics. `edit_chat` renames, archives,
restores or moves a chat, or makes a private topic. `delete_chat` deletes one
archived chat.

Each tool sends the route of the chat list as the verified member of the run,
through the one sender of `chat_pin_tools`. So each route keeps its gates. A
delete ALWAYS shows one card. The other writes show one card only in a chat
that must ask first. A write reads the chat before its card, reads it again
after the approve, and sends nothing when the chat changed.

The chat does only what the dock does. Only the owner of a chat renames,
archives, restores or deletes it, because the dock shows those acts to the
owner only. A delete needs an archived chat, as "Delete for good" of the dock
does. Otherwise the member gets "Archive it first", with no card. The card of
a shared chat says who else sees the change. The delete card gives no count
of people, because the count of the list holds the owner and the groups.

The chat ceiling goes from 28 to 19. Six rows are COVERED: the list, the
rename and archive, the delete, the topic read, the topic create and the move.
Three rows are EXEMPT of the kind `chat`, because no member click sends them.
They are the pending asks, the follow-up chips and the model list of the
picker. Fence: `tests/unit/test_chat_thread_tools.py`.

**PAR-11 part a, the facts for the owner.**

- **Decide: the vote row waits for a ruling on its kind.** The thumbs up or
  down of an answer (`POST /api/feedback`) is a click of the member, so no kind
  of §2 fits it. A turn of the chat cannot tell which saved answer the member
  means. The cards of P-2c are a precedent for a `chat` row.
- **The chat is narrower than the dock, on purpose.** A shared room and a
  WhatsApp run get plain words and no request, because each person in a room
  sees the answer. The chat does not delete the chat that it runs in. A
  rename sends the title alone, and the model cannot send a preview or a
  count.
- A box with `TOOL_PACKS=*` turns the pack on. So the owner's `TOOL_PACKS`
  line is the switch.

**PAR-11 part b (task 4013, rung 8) is BUILT, 2026-11-29, dark.** The chat
reads and changes who is in a chat. Eight tools join the pack `chat-threads`
(`acb_skills/chat_room_tools.py`). `chat_room` reads who is in a chat.
`share_directory` reads the people that a chat can add. Six writes change who
is in a chat: `share_chat`, `change_chat_role`, `remove_from_chat`,
`set_chat_history`, `add_chat_agent` and `remove_chat_agent`.

Each write ALWAYS shows one card. The tools pay eight chat rows, so the chat
ceiling goes from 19 to 11. §6.4 holds the block of the slice, and §7 item 15
holds the five decisions of the owner. Fences:
`tests/unit/test_chat_room_tools.py` and `tests/unit/test_chat_room_tools_r8.py`
(R8).

**PAR-11 part b, the facts for the owner.**

- **A write acts only in a clear pack call.** A missing mark does not prove
  that a chat read no mail. So each write refuses unless the run is a pack
  call of the main chat and its mark reads clear.
- **Known limit.** Some text comes from a mail and carries no mark. Pasted
  text is one case, and a task that a member made from a mail is another. The
  main chat can then still show a card. The member must approve it, and each
  value on the card comes from the server.
- **No write acts on the chat that it runs in.** This is stricter than
  decision 1. So the chat cannot share the chat that the member types in, and
  the member uses Share there.
- **The share route still takes an outside address (task 4116).** The tool
  sends only an address that the directory gives.
- **The pack now holds 11 tools.** It is last in `PACKS`, so the cap drops
  it first.
- **Finding for the board: an address in mixed case.** The share route writes
  the subject in lower case. `resolve_room_access` compares the exact address
  of the reader. So a member whose address has a capital letter cannot open a
  chat after Share adds that member. The R8 test found it, and this slice
  does not change the route. The chat refuses to add such an address, with
  plain words. The UI still adds it.
- **Round 2 of the verify (2026-11-29).** The cards now say what the room
  rule does, row by row. A card shows the address of the server first, and a
  display name loses each `@`, bracket and quote. A write that widens who
  reads refuses when the target chat itself read outside text.

**P-1a (task 3112) is BUILT, 2026-11-22, with no flag.** The chat lists the
connected calendars, and proposes a clearer title or the missing fields of a
task. It pays three debt rows: tasks 9 to 7, calendar 5 to 4. §6.4 holds the
P-1 slices.

**P-2c (task 3919) is BUILT, 2026-11-23, with no flag.** It takes the email
debt from 14 rows to 10. Three buttons of the chat's own draft and reply cards
are EXEMPT rows of the kind `chat`: `drafts/save`, `reply-card/bcc` and
`reply-card/discard`. `forget_pattern(action="review")` approves or rejects one
learned rule pattern behind one card. `POST /api/email/rules/generate` stays
debt. That route runs the model again and saves the result with no card, so the
card of `create_rules_from_prompt` would not show the saved rules. The owner
accepts that debt, or the gateway changes.

**P-2a (task 3111, 2026-11-22) is BUILT, with no flag.** It pays five reads of
the Email app. P-2c had already taken the email debt from 14 to 10, so P-2a takes
it from 10 to 5. §6.4, rung 4, names the reads and the next slice.

**P-2b (task 3918) is BUILT, 2026-11-29, with no flag, in review.** It pays
three email writes, each on one card, so the email debt goes from 5 rows to 2.
The main chat removes older mail from Metorite
(`update_account(remove_before=...)`). It also reads the newest mail of one
folder again (`sync_account(load_older=true)`). `manage_inbox` already sends
the delete of a mail.

A chat that read mail removes and loads nothing. The chat of the Email app
never removes or loads. §6.4 holds the slice, and §7 item 16 holds the five
owner decisions.

The fence of P-2b is `tests/unit/test_email_p2b_writes.py`.

**PAR-7 (task 3116, 2026-11-22): the sweep script is BUILT, and it does not
run yet.** `scripts/chat_cant_sweep.py` prints the text of the weekly comment.
It needs a read path to the production database before it can run (§6.5).

**The fence blocks every pull request** (owner decision, 2026-11-01). It is a
SAFETY fence in `tests/fences.json`, so it blocks in build mode too. The
ceilings in `chat_parity.py` are the baseline at `origin/main` `fc1b5edb6`.
From that point they only go down.

**PAR-8b (task 3903, rung 5) is BUILT, 2026-11-23, dark.** It takes the
shell debt from 16 rows to 7. Five tools of the orchestrator do the shell acts
from the chat (`acb_skills/home_tools.py`).

`home_read` reads the Home feed, Needs you, the brief, the quick find, the
Home settings, the setup steps (OB-5, task 1346) and what waits on the member
(AP-10b, task 2227). `home_card` changes how one Home card shows. `home_prefs`
saves one Home setting. `home_layout` sets the default sidebar of a role.
`home_test_push` sends a test notification.

Each tool sends the route of the UI as the member of the run, with no org, so
each route keeps its gates. The default sidebar always shows one card. The
other writes show one card only in a chat that must ask first. Each write
refuses a character that no person sees, with the one rule of
`hidden_text.py`. Fence: `tests/unit/test_home_tools.py`.

A needs row or a card can hold the subject of an outside mail. So each read
that shows a row marks the chat as one that read outside text. Then
each egress tool and each write of a held chat shows a card first. Each read
says how many rows exist, and how to see the rest.

**PAR-8b, the facts for the owner.**

- **The switch is `HOME_TOOLS_ORGS`, not a `TOOL_PACKS` line.** A pack needs an
  owner agent. The one owner that never runs as an agent is `studio-builder`,
  and its packs build no tool for an org without Studio. A pack of
  `projects-assistant` puts the tools live in that agent at once. So the tools
  are core tools of the orchestrator, as `pin_chat` is (CO-11b). When the flag
  is on, the five tools join each request of the org: the base goes from 57 to
  62 tools.
- **The trade of the tool cap, with the flag on.** Three of the 16 cases of the
  golden matrix change. A Studio turn with mail words drops `studio-more` (110
  to 102 tools). With the flag off, a Studio turn with mail and CRM words
  already skips `studio-more`. So the flag drops only the core pack `studio`
  there (109 to 104 tools). A turn with the sticky pack `calendar-day` and mail
  words drops `calendar-day` (107 to 92 tools). P-1a grew that pack, so this case
  is new. The other 13 cases keep their packs. Fence:
  `test_with_the_flag_on_three_cases_of_the_matrix_drop_a_pack`.
- **Decide (b): one row waits for a ruling on its kind.** PAR-8b left five
  rows that no kind of §2 fitted. Four push routes subscribe, check or remove
  the browser of one device, and only that browser holds the push address.
  The owner answer cb7b2e30 (task 4928) added the kind `device`. PAR-13a
  exempts the four push rows as `device`, so the shell debt goes from 9 to 5.
  Only `POST /api/shell/intent` still waits. It is the model step of the
  command bar, and in the chat the turn of the member does that job. A ruling
  on the intent row would take the shell debt to 2.
- **Decide (a): two rows wait for §7, item 6.** They are the approval queue
  and its decision. With (a) and (b), the shell debt goes to 0. The safety
  fence `test_no_person_present.py` refuses a tool that names
  `/actions/pending`, a read too. The decision waits for §7, item 6.
  `pending_actions` has no requester column, so a tool cannot tell an action
  that the chat itself asked for. The member reads and decides on the
  Approvals page.

**Epic:** Metorite task 1238. Written 2026-11-01.

**Owner rule, 2026-11-01, in chat.** The words are the owner's, so they sit
in a block that the linter does not read:

```text
"every single possible action that is possible to do via button clicking
and the UI/UX should be possible to do via the chat interface across the
entire application."
```

## 1. The rule

Each action that a member can do in the app is also possible from the chat.
A read is an action too: the chat can read each list that the app shows.

**An action** is one request that the control plane sends to its BFF. It is
a verb and a path under `/api/`, with `{}` for each id. Each action has
exactly one decision in `packages/acb_skills/acb_skills/chat_parity.py`:

| Table | What it holds |
|---|---|
| `COVERED` | The chat tool that sends the same request to the gateway |
| `EXEMPT` | A kind of `EXEMPT_KINDS` and a reason |
| `DEBT` | The wave of the epic that gives the chat a tool |

Two apps keep their own tables, and the parity module does not copy them.

- **Projects.** Fence F3 holds each method of the Projects client
  (`projects_agent_parity.md` §6.4). A request to a Projects route from any
  other file takes its decision from the row of the Projects manifest.
- **Knowledge.** A request to a Knowledge route takes its decision from the
  Knowledge manifest (`acb_skills.knowledge_manifest`).

The parity module takes a row for a route of these two apps only where the
manifest gives no built tool.

## 2. Exemptions are few, and of a fixed kind

An exemption is only for a request that is not an act of a member in any
sense. `EXEMPT_KINDS` holds the kinds:

| Kind | The request |
|---|---|
| `oauth` | An OAuth redirect, consent or callback. The provider needs the browser |
| `download` | A file stream for a download, a preview or a picture |
| `stream` | A live stream, a poll or a heartbeat that refreshes a view |
| `webhook` | A call that a provider or a machine makes |
| `health` | A health ping, or a probe of the session |
| `session` | Sign-in, sign-up, sign-out or a switch of account |
| `chat` | The chat's own transport: a turn, a stop, an answer to a card |
| `secret` | The member types a password, a key or a token |
| `device` | An act of one device. Only the browser holds the push address and its key |
| `file-upload` | The bytes of a file come from the member's device, through a file picker or the chat paperclip |
| `member-only` | Only the member does this act, in Metorite, and never an agent. It sets the agent's own access, makes a credential, or is the yes of a person to work that an agent prepared |
| `operator-ui` | An operator read that the owner keeps in the UI, because the chat cannot show it safely |

A new kind needs the owner. Do not add a kind to make a row pass.
`test_the_kinds_of_the_spec_are_the_kinds_of_the_table` holds this table equal
to `EXEMPT_KINDS`.

**The owner added `operator-ui`** (answer e9ef8df1 on task 4818, §7 item 22).
It holds one row, the diff read of a pending commit. No pattern can prove that
a code diff holds no secret, so the diff stays on the Agents page.

**Secrets stay in the UI** (owner decision, 2026-11-01). A member types a
password, a key or a token only in the form of the app. No chat tool takes
one. So the `secret` kind stays, and its rows are not debt.

**The `device` kind** (owner answer cb7b2e30, task 4928, 2026-12-02). A chat
turn runs on the server. It cannot subscribe the browser of a device to push,
because only that browser holds the push address and its key. The four push
rows of the shell are `device` exemptions.

**The `file-upload` kind** (owner answer 5072291e, task 4920, 2026-12-04). The
bytes of an upload come from the member's device, through a file picker or the
chat paperclip. A model cannot hold the bytes of a file. Seven rows are
`file-upload` exemptions. They are the avatar upload and clear, the two resume
uploads, the email signature image and the two file uploads of the chat.

The avatar clear removes the picture that the member uploaded from the device. Its paired
upload is an act of the UI, so the owner ruled that the clear goes with it.

**The `member-only` kind** (ruling 2 of the owner answer 144a6c64, task 4920,
2026-12-04). Only the member does this act, in Metorite, and never an agent.
The ruling made two rows `member-only` exemptions. `PUT /api/auth/me/agent-access` sets
the agent-access switch (EA-6h), and a model must never change its own access.
`POST /api/me/whatsapp-link/code` makes the link code of the phone, and that
code is a credential. WhatsApp stays under the D115 freeze, so only the label
of the row changes.

The kind also holds the yes of a person to work that an agent prepared (owner answer 62e27de6,
task 6734, 2026-12-27: "Only my press in Studio"). The one row is the press of Publish on a
prepared version of a Studio app (`ai_studio.md` §6.9, S3d). `studio_backups` reads that version
for the chat. The studio ceiling goes from 10 to 9.

## 3. The fence and the ratchet (R7)

**Fence:** `tests/unit/test_chat_parity.py`. Its reader is
`tests/unit/_chat_parity_reader.py`. It runs no node and no gateway. It sits
in the `safety` list of `tests/fences.json`. The pr-check shards run each
safety fence and block on it, with no `harden` label.

1. The reader reads each request of the UI from the TypeScript source, with
   the tokenizer of F3. It follows a literal path, a constant, an object of
   constants, a path builder, and a request seam. A seam is a function that
   takes a path and calls `fetch`. A seam can come from another file.
2. Each action is in exactly one table, or its manifest decides it. A new
   action fails. The message names it, the file and the function that send
   it, and its gateway route.
3. A row that names an action that the UI no longer sends fails.
4. The reader also reads each tool function in `TOOL_SOURCES`, and the
   helpers that it calls. A `COVERED` tool must be a registered tool. Its
   source must name the gateway route of the action, with the same verb.
5. The debt of each app must equal `DEBT_CEILING`. A new debt fails. A paid
   debt lowers the ceiling in the same change. So the list only shrinks.
6. A request that the reader cannot follow is UNREAD. The count of each file
   must equal `UNREAD_CEILING`. Write a new path as a literal, or send it
   through a seam.

Mutation tests in the same file prove the fence. A new action fails. So do
a stale row, a false claim, a bad exemption and a new debt.

## 4. What the fence cannot judge

- **The body of a request.** The fence holds the verb and the path. Two
  buttons that send different fields to one route are one action. Fence F2
  holds the fields of Projects only.
- **A tool that names a route as an inner step.** A write tool can read a
  list first. The fence then counts the tool as one that can read the list.
  A reviewer checks that a `COVERED` row is the same act.
- **A tool that works in the process.** The workflow tools and the memory
  tools call the gateway's code, not its routes. The fence cannot see that,
  so their actions stay in `DEBT` until a tool sends the route.

## 5. The waves

`WAVES` in the parity module holds the waves. P-1 is Calendar and Tasks.
Section 6 sets the order of the waves. Each wave moves its rows from
`DEBT` to `COVERED`, and lowers the ceiling of its app.

**The ratchet names its tasks (PAR-1b, task 3100, 2026-11-17).** Each wave of
`WAVES` lists the board tasks that build it, and a wave with no task fails.
`P0_CEILING` keeps the debt of each app at P-0. A ceiling above its baseline
names the task that pays it in its comment, as "Paid by task N", and N is a
task of the wave of that app. On 2026-12-03 the calendar went one above P-0
with the meeting answer of CE-19, and task 5000 pays it.
PAR-11 part a (task 4012) took the chat below its baseline. The CRM wave P-3 had no task,
so task 3678 is its task. Fence: `tests/unit/test_chat_parity.py`.

P-6 (Workflows) paid its first parity rows through `ai_studio.md` rows E13a
(ceiling 24 to 22) and E13b (22 to 18). PAR-8a (§6.4) paid the other 18. FO-61a
added Safe test, and task 6794 paid it (`workflows_app.md` §16.5 item 9). E13c
owns the arm of one trigger, and its chat tool is open (STB-6, task 2134).

**A new UI action needs a chat tool, or a row in the parity table.**
`workbench/control_plane/AGENTS.md` carries this rule to UI work.

## 6. The ladder

**PAR-0, task 3098, written 2026-11-22.** This section is the plan of epic
1238. It follows the gratification ladder of `orchestration_playbook.md` §6d
(D211). The board holds the state and the owner of each task. This section
holds the order, and the reason for it.

### 6.1 Why the order starts at a dead end

On 2026-11-13 a member asked the production chat for the page that invites
users. The chat opened People, which is the wrong page. On the second try it
said that no page was an invite screen. That is a broken live feature, so it
is rung 0.

The chat had two faults. `PANES` held no Admin page, so the chat could not open
Organisation. The invite request had no chat tool: it was a debt row of wave
P-8, and no wave after P-0 had a task.

Production showed two more gaps in 21 days of "I can't" answers. On 2026-11-12
the chat could read a Knowledge page and could not write one. On 2026-11-09 a
file that a member gave to the chat could not go on an email.

### 6.2 The debt today

`DEBT_CEILING` and `P0_CEILING` in the parity module own these numbers. This
table is a reading of 2026-11-22, at `origin/main` `fe0f4aeff`. The total was
412 at P-0, and it was 427 at that reading. Eight ceilings went up, and four
went down. P-1a then paid three rows of tasks and calendar, so the total is 424.

| App | P-0 | Today | Wave | Task |
|---|---|---|---|---|
| projects | 7 | 7 | F3 | `projects_agent_parity.md` §6.4 owns it |
| tasks | 11 | 7 | P-1 | 3922 (P-1a, task 3112, paid 2) |
| calendar | 1 | 4 | P-1 | 3923 (P-1a, task 3112, paid 1) |
| email | 13 | 5 | P-2 | 2182 (SG-6) pays the four rows of the signature form. SG-3b added three (1 to 4), and SG-3c added "Fix it" (4 to 5). 3111 (P-2a built), 3919 (P-2c built), 3918 (P-2b built). PAR-13c exempted the signature image upload as `file-upload`. HIST-3 added three rows of the mail history (1 to 4), and HIST-3b paid them with modes of `update_account` and `get_rules_and_settings` (4 to 1) |
| crm | 74 | 0 | P-3 | 3678 (task 3951 paid 5, task 3954 paid 7, task 3953 paid 8, task 3955 paid 9, task 3994 paid 3, task 3952 paid 9, task 3956 paid 9, task 3957 paid 6, task 3958 paid 7, task 3959 paid 9) |
| notes | 51 | 51 | P-4 | 3113 |
| whatsapp | 25 | 25 | P-4 | 3113. PAR-13b exempted the link code as `member-only` |
| people | 19 | 1 | P-5 | 3114. PAR-13c exempted the avatar upload and clear and the two resume uploads as `file-upload`. ACC-3b added `GET /api/me/integrations`, and ACC-3c (task 5235) paid it with `people_my_integrations` |
| knowledge | 17 | 19 | P-5 | 3105 |
| memory | 5 | 5 | P-5 | 3114 |
| workflows | 24 | 0 | P-6 | 3115, 3903 (PAR-8a built), 6794 (Safe test of the editor, added by FO-61a and paid by this task) |
| apps | 29 | 28 | P-6 | 3115, 3950 (PAR-9 built) |
| agents | 20 | 20 | P-6 | 3115 |
| chat | 25 | 1 | P-7 | 3115. PAR-13c exempted the two file uploads as `file-upload` |
| shell | 15 | 3 | P-7 | 3115, 3903 (PAR-8b built). WS-AP AP-2a added two reads, and AP-10b (task 2227) paid them with the view `waiting` of `home_read`. PAR-13a exempted four push rows as `device`. STU-MAPS MAPS-2 added the road route of a screen, and MAPS-2b (task 6297) paid it with `map_route` |
| settings | 21 | 30 | P-8 | 3108, 4662. PAR-13b exempted the agent-access switch as `member-only`. PAR-14 (task 5117) paid the five profile deletes |
| admin | 36 | 36 | P-8 | 3102, 3107 |
| integrations | 19 | 22 | P-8 | 3109 |
| studio | 0 | 3 | P-9 | 3115 |
| team_chats | 0 | 6 | P-10 | 6037 covers the three reads of the page Team chats (TC-4). The change and the remove of a group stay. So do the read of "What happened" (TC-5b) and the three calls of My Day (TC-6). TC-WA-3b (task 6231) covers the list, the link and the unlink of a WhatsApp group |

**P-4a (task 3960) is BUILT, 2026-11-25, with no flag.** Twelve read tools of the
WhatsApp agent pay the 12 WhatsApp GET rows of the debt (25 to 13). They are
`whatsapp_streams`, `whatsapp_pulse`, `list_whatsapp_labels`,
`list_whatsapp_categories`, `list_whatsapp_templates`,
`list_whatsapp_saved_replies`, `whatsapp_rules_preview`, `list_whatsapp_calls`,
`whatsapp_call_events`, `whatsapp_call_diagnostics`, `whatsapp_connection_info`
and `whatsapp_link_status`. None sends a message. P-4b paid seven write rows after
it.

**FO-70d (task 6492) deleted the three call tools, 2026-12-23.**
`list_whatsapp_calls`, `whatsapp_call_events` and `whatsapp_call_diagnostics`
went with the WhatsApp Calls page. Its two debt rows went too, so the whatsapp
ceiling goes from 5 to 3 (`front_office_apps.md` §2.7 TR9).

**P-4b (task 3961) is BUILT, 2026-11-26, with no flag.** Seven write tools of the
WhatsApp agent pay seven rows (13 to 6). None sends a message, and no tool calls
WhatsApp or a model.

| Tool | Gateway route |
|---|---|
| `create_whatsapp_saved_reply` | `POST /whatsapp/saved-replies` |
| `delete_whatsapp_saved_reply` | `DELETE /whatsapp/saved-replies/{}` |
| `update_whatsapp_category` | `PATCH /whatsapp/categories/{}` |
| `seed_whatsapp_categories` | `POST /whatsapp/accounts/{}/categories/bootstrap` |
| `snooze_whatsapp_chat` | `POST /whatsapp/chats/{}/snooze` |
| `unsnooze_whatsapp_chat` | `POST /whatsapp/chats/{}/unsnooze` |
| `capture_whatsapp_task` | `POST /whatsapp/capture-task` |

Each tool reads first and shows ONE card. It sends one write only after the
member of the run approves it. A text that does not fit whole on one card gets a
sentence and no card.

The delete, the category change, the default categories and the task read their
data again after Approve. The tool sends nothing when the data changed.

**A WhatsApp read does not mark the chat.** So for text that a stranger puts in a
WhatsApp message, the approval card is the only guard. Task 4010 is the
follow-up.

The hold of `egress.HELD_OFF_OWN_WRITES` drops the seven writes in two cases.
One case is a chat that another read marked, such as an email read. The other
case is a delegated no-egress run. A run under a covered run keeps the writes
until a read marks the chat. In each case the reads and the drafts stay.

The switch is `HELD_CARD_WRITES_ORGS`, as for each held chat. With the switch
off, each write keeps its card. Fences:
`tests/unit/test_whatsapp_write_tools.py` and
`tests/unit/test_no_egress_tool_audit.py`.

**P-4b, the facts for the owner.**

- **The link code is a `member-only` exemption.** `POST /api/me/whatsapp-link/code`
  returns a single-use code. The person who sends it from a phone links that
  phone to the member (`whatsapp_assistant_channel.md` §5.2). So it is a
  credential, and no tool sends it. PAR-13b (task 4948) exempted it as
  `member-only` (§2), so the whatsapp ceiling went from 6 to 5.
- **A category policy sends nothing today.** Only the rule preview reads the
  three policies. The card says so, and says what `holding` permits later. A test
  fails when a new reader appears.
- **A task from a message** goes to the member's own inbox. The route sends the
  event `pm.task.created`, so a workflow can start. The card says so.
- **A snooze of a group chat** keeps its mention in Needs reply since task 4011
  (merged 2026-11-27). So the card of a group chat carries no warning.
- **The snooze card promises a wake only for a Cloud number.** The bridge push
  routes bind no organization. So the step that sets the status of a chat cannot
  write for them. This comes from the code, and no test ran it on a database.
- **A full list of snoozed chats** (200) that does not hold the chat gives no
  wake card. The tool says that it cannot confirm the snooze.

**P-4d (task 3963) is BUILT in part, 2026-11-25.** Six notes read tools pay
the 6 Notes GET rows that are owner-checked or per member (51 to 45). They are
`notes_meetings`, `notes_meeting`, `notes_settings`, `notes_templates`,
`notes_glossary` and `notes_copilot_instructions`. They are the new pack
`notes`, owned by `org-admin` as the pack `people` is (OD4 A). Each tool sends
GET routes only, as the member. None writes, joins a meeting, starts a bot or
reaches a person.

The meeting text is the member's own words. A result shows it as written, inside
the untrusted frame. A provider error of a failed run is not shown. A
library over the route cap says "at least" and never says "last page". The
pack is not in `FOLLOWS`. A run loads it where the owner lists `notes` in
`TOOL_PACKS`, or where `TOOL_PACKS` is `*`.

After task 4117, 28 Notes write rows stay debt. Thirteen read rows waited for
task 3966. Twelve gateway routes read a meeting by its id with no owner check,
or they refreshed a bot and wrote rows. They were `/note`, `/actions`, `/agenda`,
`/agenda/progress`, `/context`, `/bot`, `/bot/diagnostics`, `/live/session`,
`/live/roster`, `/bots/active`, `/bots/status` and `/live/sessions`.

The thirteenth route is `/bot/identity`. Its status check starts a browser on
the profile of the bot, and a bot join at the same time can fail. Task 4271
built eight of the thirteen.

**Task 3966 is BUILT (2026-11-27).** Each meeting route of `/notes` now checks
the owner with `core.load_owned_meeting`, the rule of the meetings list and
detail. `/bots/active` and `/live/sessions` list only the meetings of the
member. The 13 held-back read rows may now be built. Task 3966 did not change
`/bot/identity`. Its check of the status still starts a browser on the
profile of the bot.
This change does not build a chat tool and does not change `DEBT`.

**PAR-4e-1 (task 4117) is BUILT, 2026-11-27, with no flag, in the dark pack
`notes`.** Four write tools pay four Notes rows (45 to 41). Each writes only the
rows of the member of the run.

| Tool | Gateway route |
|---|---|
| `notes_update_settings` | `PUT /notes/settings` |
| `notes_set_copilot_instructions` | `PUT /notes/copilot/instructions` |
| `notes_add_glossary_term` | `POST /notes/glossary` |
| `notes_delete_glossary_term` | `DELETE /notes/glossary/{}` |

Each tool reads first and shows ONE card with the old and the new value. It
writes only after the member approves, and it reads again before the write. A
held chat holds off the four writes, because `org-admin` is in
`egress.HELD_WRITE_OWNERS`.

The settings route replaces the whole row. So the tool sends each field that the
member did not name as it read it. The gateway answers a failed read with the
defaults. So the tool writes nothing when every value that it read is a default.

The route also drops the stored text of a template that no longer ships. The
card names each such text. The card names the cost when live transcription goes
from off to on.

⚠️ **The settings write needs task 3966 (PR 2940).** Before PR 2940, the
settings read was not bound to the tenant. As the app role under row security, it
answered with the defaults, and the tool wrote nothing. PR 2940 is on `main` now,
and with its bound read the tool saves. A member who never changed a setting makes the first
change in the Notes app. The other three writes do not need that change.

Fences: `tests/unit/test_notes_write_tools.py` and
`tests/unit/test_notes_write_tools_r8.py`.

**Task 4271 is BUILT, 2026-11-28, with no flag, in the dark pack `notes`.**
Eight read tools pay the eight Notes GET rows that have no side effect (41 to
33). Each meeting route checks the owner with `core.load_owned_meeting`. Each
list reads the meetings of the member only.

| Tool | Gateway route |
|---|---|
| `notes_meeting_note` | `GET /notes/meetings/{}/note` |
| `notes_meeting_actions` | `GET /notes/meetings/{}/actions` |
| `notes_meeting_agenda` | `GET /notes/meetings/{}/agenda` |
| `notes_agenda_progress` | `GET /notes/meetings/{}/agenda/progress` |
| `notes_bot_diagnostics` | `GET /notes/meetings/{}/bot/diagnostics` |
| `notes_live_session` | `GET /notes/meetings/{}/live/session` |
| `notes_live_sessions` | `GET /notes/live/sessions` |
| `notes_bot_status` | `GET /notes/bots/status` |

Each tool shows only the fields that it names. A failed dispatch and a failed
bot show a fixed text, and the tool never shows the error of a provider or of the
worker. The diagnostics show the tag, the title and the controls of the page
that the bot saw. They never show its URL or its body text.

`/agenda/progress` updates the coverage latch in the memory of the gateway
for a live meeting, as each poll of the Notes page does. No write path reads
that latch, and the session end drops it. `/bot/diagnostics` sends one GET to
the bot worker, and that GET changes nothing.

Five GET rows stay debt, each for its side effect on current `main`:

- `/bot/identity`. The status check opens Chromium on the bot profile
  (`meeting_bot.py` line 1145, `google_login.py` line 163).
- `/bots/active` and `/meetings/{}/bot`. Each GET refreshes a bot with
  `_refresh_bot`. That writes `meeting_bot` and `meeting` rows and can start
  an ingest (`meeting_bot.py` lines 931, 964 and 583 to 618).
- `/meetings/{}/context`. The read fills the context cache, and the copilot
  then uses that pack with no deep lookups (`copilot_context.py` line 365,
  `copilot.py` line 315).
- `/meetings/{}/live/roster`. The read makes a speaker registry that no path
  drops after the pipeline ran (`live_speakers.py` lines 294 and 295).

Fences: `tests/unit/test_notes_read_tools.py` and
`tests/unit/test_notes_meeting_read_tools_r8.py`.

**Task 4345 (P-4e-2) is BUILT, 2026-11-29, with no flag, in the dark pack
`notes`.** Seven card tools pay the seven write rows of one meeting (33 to 26).
The module is `acb_skills/notes_meeting_write_tools.py`.

| Tool | Gateway route |
|---|---|
| `notes_update_meeting` | `PATCH /notes/meetings/{}` |
| `notes_set_meeting_note` | `PUT /notes/meetings/{}/note` |
| `notes_set_meeting_scratch` | `PUT /notes/meetings/{}/scratch` |
| `notes_set_meeting_brief` | `PUT /notes/meetings/{}/brief` |
| `notes_set_meeting_agenda` | `PUT /notes/meetings/{}/agenda` |
| `notes_set_meeting_attendees` | `PUT /notes/meetings/{}/attendees` |
| `notes_name_meeting_speakers` | `PUT /notes/meetings/{}/speakers` |

Each route checks the owner with `core.load_owned_meeting`, or with
`OWNED_MEETING_PREDICATE` inside its `UPDATE`. Each route opens its session
with `tenant_session`, which binds the tenant. A meeting of another member
answers 404, and the tool then shows no card.

Each tool reads the stored row first and shows ONE card with the old value and
the new value. A whole-list `PUT` shows each row now, each row after, and the
rows that the save removes. A new text shows whole, or the tool shows no card.
An old text that is too long shows its first part, and the card says how many
characters it does not show. The tool reads again after the approve, and it
writes nothing when the row moved.

The tool refuses each value that the route would cut or drop. Examples are a
brief over 1200 characters, an agenda over 12 items and an attendee row with no
name and no address. The route strips one bullet from the start of an agenda
title. The tool strips each such bullet itself, so the card shows the title
that the route stores.

The tool refuses two speaker labels that differ only by spaces. The speaker route
replaces the whole map. So the tool sends each name that the member did not
name as it read it.

No route reaches a person, spends money, writes memory or acts with a bot. The
agenda and the brief routes drop the copilot cache of the meeting. Each card
names an effect that comes later. The copilot of a live meeting costs money.
An action email goes to an attendee address. The notes use the speaker names.

The brief had no read without a side effect. So the meeting detail
(`GET /notes/meetings/{}`) now also returns `copilot_brief`, the column that
`PUT /brief` writes. The route already read the column, and it is the owner's own text.

A meeting with no owner (a row from before migration 95) is open to each
member with the feature. That is the rule of `OWNED_MEETING_PREDICATE`, and
these tools do not change it. The card of such a meeting says that the save
changes it for each member of the organization.

`notes_meeting` now shows the brief, and the detail now computes `has_brief`.
It shows the first 20 attendees, and it says so when the list holds more. The
attendee write refuses a save that removes an attendee after the first 20. A
card that does not fit asks for a shorter text or list, because a whole replace
cannot change less at a time. The old text gets the room that the new text
leaves.

Fences: `tests/unit/test_notes_meeting_write_tools.py` and
`tests/unit/test_notes_meeting_write_tools_r8.py`.

**Task 4645 (P-4e3) is BUILT, 2026-12-01, with no flag, in the dark pack
`notes`.** Four card tools pay four lifecycle rows (26 to 22). The module is
`acb_skills/notes_meeting_lifecycle_tools.py`. It uses the helpers of task 4345
and adds no second card path.

| Tool | Gateway route |
|---|---|
| `notes_create_meeting` | `POST /notes/meetings` |
| `notes_delete_meeting` | `DELETE /notes/meetings/{}` |
| `notes_approve_action` | `POST /notes/actions/{}/approve` |
| `notes_reject_action` | `POST /notes/actions/{}/reject` |

The delete route checks the owner with `core.load_owned_meeting`. The two
action routes check the owner of the meeting of the item. A meeting or an item
of another member answers 404, and the tool then shows no card. No route reads
one action item. So the two action tools take the meeting id too, and they read
the item from the owner-checked list of that meeting.

Each card shows what the route writes. The create card shows the title, the
kind and the template that the route stores. The approve card shows the task
title and the task notes that `_create_task_from_action` builds. A text that a
card cannot show as it is gets no card.

The delete card shows the date, the status and the count of the recordings,
the segments and the action items that go. It says that the delete cannot be
undone. The tool reads again after each approve, and it writes nothing when the
row moved or is gone.

Each action tool refuses an item that is decided already. The approve route
makes a task for each kind of item, and it sends no email and writes no
document. The card of an email item or a document item says so. No tool
reaches a person. `approve-all` and `dispatch` stay debt, because `_dispatch`
can send an email to an attendee.

The create tool sends no planned time. The create route and the `PATCH` route
bind the time as text to `CAST(:scheduled AS TIMESTAMPTZ)`, and asyncpg
refuses text there. The R8 run of task 4645 found this. A fix of the routes is
a separate task.

Fences: `tests/unit/test_notes_meeting_lifecycle_tools.py` and
`tests/unit/test_notes_meeting_lifecycle_tools_r8.py`.

**P-4g (task 4727) is BUILT in part, 2026-12-01, with no flag, in the dark pack
`notes`.** One tool pays the `/ask` row (22 to 21). The module is
`acb_skills/notes_ai_tools.py`. It uses the request helper of task 4117 and
adds no second request path.

| Tool | Gateway route | Gate |
|---|---|---|
| `notes_ask_meeting` | `POST /notes/meetings/{}/ask` | AGENT-SAFE, built |
| none | `POST /notes/meetings/{}/context/deep` | AGENT-SAFE, not built |

The ask route checks the owner with `core.load_owned_meeting` before it reads
the transcript and before the model runs. A meeting of another member answers
404. So no model runs, and no AI credit goes. The route writes no row.

**The owner's decision** (Vijay, 2026-12-01, answer `1c674848`, question "How
should the chat ask a question about a meeting?"): "One approval card before
each question. The card names the meeting, the question and that it uses AI
credits. The tool then also works in a marked chat." It replaces the first
build, which ran with no card and which a marked chat dropped. A member must
read the meeting list to get an id, and that read marks the chat. So the first
build almost never ran.

- **One card before each question, in each chat.** The tool reads the meeting
  with `GET /notes/meetings/{}` first. That route checks the owner. A meeting
  that the member cannot read answers 404, and the tool shows no card and
  spends nothing. The card shows the title and the date from that read, never
  from the model. It shows the exact question, line by line and whole, and a
  row that says the question uses AI credits. The tool refuses a question with
  « or », or with a hidden character, because the card could not show it as
  sent.
- **Only an approve spends.** After the approve, the tool sends exactly the
  question of the card to the meeting of the card. A decline, a timeout, a
  steer and a chat with no card send nothing.
- **No person, no spend.** Before any request, the tool refuses a run with no
  person present, a `no_egress` run, a delegated run and a run with no card
  channel. A run with no member and a shared room get the refusal of task
  4117. The card asks with `non_interactive_default="deny"`.
- **A marked chat keeps it, through the existing seam.** The tool says
  `card_write=True`, and `egress.HELD_CARD_WRITE_TOOLS` pins its two
  parameters, as for the RX-1 writes (D169). So `egress.is_held_card_write`
  keeps it in a chat that read outside text, where `HELD_CARD_WRITES_ORGS`
  names the org. Production names each org (`*`). The annotation stays
  `open_world=True`, as for the CRM writes. So with the switch off, a held
  chat drops it as before, and a covered run always drops it.
- **The narrow change.** This is the first tool on that list that spends AI
  credits. `crm_rerun_analysis` (task 4001) stays off the list, because no
  owner decision keeps it. The late approve (HRD-22) and the stored call
  (RESUME-1a) read the same list. So where their dark switches are on, a late
  approve of the card asks the question once, with the text of that card.
- **Card text from rows.** The title and the dates pass `_shown` of task 4345:
  no hidden character, one line, and no « or ».

Fences (R7):

- `tests/unit/test_held_card_writes.py` holds the table, and the card before
  the request.
- `tests/unit/test_notes_ai_tools.py` holds the pack path. A list read marks
  the chat, the ask stays, one card shows, and the approve sends the question
  of the card.
- `tests/unit/test_notes_ai_tools_r8.py` holds the owner check with no card and
  no model call, and a card that equals the sent question.

The answer, the cited segment numbers and the note on a cut transcript come
back in ONE untrusted frame, `MEETING ANSWER`. The tool marks the chat as one
that read outside text. A 502 shows one fixed sentence: the AI model is not
available, or the AI credits are used up. The tool never shows the error of a
provider.

**The deep context switch stays debt.** The tool must show ONE card with the
old and the new value of `deep_context`, and it must read the value again after
the approve. The live session read (`live_session.LiveSessionModel`) does not
return `deep_context`, and no other owner-checked route does. So no card can
show the old value. The next step is a gateway change that adds the field to
that read. Then the tool is AGENT-SAFE to build.

Three more rows stay debt, each for its reason:

- `/summarize` is owner-gated (task 4728). It overwrites the member's edited
  note, and its auto-dispatch can send mail to a real person.
- `/agenda/chat` and `/identify-speakers` write what the model gives. No card
  can show that row before the model runs.

**PAR-10 part a (task 3970) is BUILT, 2026-11-26, dark.** The new pack
`agent-registry` holds seven tools. PAR-10b-1 (task 4018) adds two writes, and
§6.4 holds them. They pay 9 reads of the Agent Registry
and its office view, and the avatar write (20 to 10). The pack is owned by `org-admin`, as the
pack `notes` is. The tools are `agent_registry_list`, `agent_registry_skills`,
`agent_registry_config`, `agent_registry_mutations`, `agent_registry_office`,
`agent_registry_runs` and `agent_registry_set_avatar`.

Each tool sends the route of the UI as the verified member, so the gate of each
route decides. The list shows only the agents that the member may run. The
mutation queue needs `agents:manage` and an org that may review.
No tool takes an org or a member. A tool that names one agent finds it in the
member's own list first.

The routes take any member, and only the page checks its feature. So each
tool that only a page reads checks that feature in `GET /auth/me` first, and
fails closed. The skills, the config, the queue and the avatar write need
`feature:agents`. The roster, the cost, the activity and the runs need
`feature:observability`. The list and the avatars need no feature, because
each app reads them.

The chat does no more than the page. The config read sends a GitHub
`owner/repo` slug only, and never a path on the server. It shows only the five
fields of the Add Agent form: `name`, `description`, `tags`, `integrations`
and `optional_integrations`. A field of another type, and each other field of
the file, never reaches the model. The cost read leaves out the cost of each
person.

No result holds a secret key, a credential shape, a local path, a repo URL or
a sprite. Each line of each text loses the value of a secret key, at any place
in the line, as in `export API_KEY=value`.

The key rule is best effort on free text, such as commit messages, run errors
and descriptions. It removes the known credential shapes, a PEM private key
block and the assignments of a secret-named key. It cannot remove a secret
passed as an argument with no known shape.

The chat shows no code diff of a pending commit. No pattern can prove that a
diff holds no secret. So `GET /api/agent/mutations/{}/diff` is an
`operator-ui` exemption since PAR-10b-2b (task 4835). The queue read tells the
member to read the diff on the Agent Registry page.

Agent names, descriptions, commit messages, config fields and run errors go in
one untrusted frame.

The avatar write sends the body of the picker. It shows one card where
`_must_ask` says so. It always shows the card when a custom picture goes,
because the picker sends no picture. After the approve it reads the avatars
again, and sends nothing when the avatar changed.

The 9 writes of the registry and of the mutation queue, and the diff read, stay
debt for task 4018.
The pack is not in `FOLLOWS`. A run loads it where the owner lists
`agent-registry` in `TOOL_PACKS`, or where `TOOL_PACKS` is `*`.

**Later than this reading (2026-11-26).** The table does not change after its
date. For the debt of today, read `DEBT_CEILING`.

Fourteen ceilings changed after 2026-11-22. PAR-2a, PAR-4a, PAR-4c and PAR-4d
took admin to 10. PAR-6a took integrations to 4. P-2a took email to 5, and
P-2b took it to 2.
PAR-3 took knowledge to 15, and PAR-3b took it to 4.

P-5b-1 took people to 13 and memory to 4. P-5b-6 took people to 12, and P-5b-2
took it to 7, and P-5b-4 took it to 6. Tasks 3951 and 3954 took crm to 60, and task 3953 took it from 60
to 52. Task 3955 took crm from 52 to 46, and task 3994 took it from 46 to 43. P-3e of task 3955 took it from 43 to 40, and task 3952 took it from 40 to 31. Task 3956 took it from 31 to 22, and task 3957 took it from 22 to 16. Task 3958 took it from 16 to 9, and task 3959 took it from 9 to 0. Task 3960 took whatsapp to 13, and task 3961 took it to 6.

P-1b took tasks to 1, and P-1c took calendar to 2. PAR-9 took apps to 2. Tasks
3963, 4117, 4271, 4345, 4645 and 4727 took notes to 45, 41, 33, 26, 22 and 21. P-5b-5 took people to 5.
PAR-11 part a took chat to 19, PAR-11 part b took it to 11, and PAR-11c
took it to 3. SBX-1b took
studio to 4, AP-2a took shell to 9, and ACC-2 took admin to 12 (the next
paragraph). PAR-12 took studio to 0.

J6b-2 took studio to 1, and PAR-9b took it back to 0.

Task 3970 took agents to 10. MCAP-3 (task 4490) then raised agents from 10 to
11, because it added the machine list read. PAR-10b-1 (task 4018) took agents
from 11 to 9.

PAR-14 (task 5117) counted the total of `DEBT_CEILING` as 101 from the code
on 2026-12-04. The code of main summed to 106 before PAR-14. So the total 93 of
an earlier version of this sentence was wrong. PAR-14 took settings from 5
to 0.

Before PAR-14, eight tasks changed the total: 4727, 4018, 4816 (PAR-9b), 1531
(SW-31c), 4834 (PAR-10b-2a), 4928 (PAR-13a), 5006 (PAR-13c) and 4948 (PAR-13b).
PAR-13c took people from 5 to 1, email from 2 to 1, and chat from 3 to 1.
PAR-13b took settings from 6 to 5 and whatsapp from 6 to 5.
PAR-10b-2a took agents from 9 to 6.
MCAP-4 (task 4491) took agents from 6 to 5. PAR-10b-2b (task 4835) took
agents from 5 to 1. The total of `DEBT_CEILING` is 97, the sum of its rows on
2026-12-08, when PAR-10b-2b merged main. The rows of main summed to 101, and
PAR-10b-2b takes 4 off.
MCAP-6b (task 7142) took agents from 1 to 2, and MCAP-6c (task 7143) took it back to 1.
The "Today" column above does not show all of these changes.
The crm row is different: it shows the changes of tasks 3951, 3954, 3953, 3955,
3994, 3952, 3956, 3957, 3958 and 3959.

The rows of the table add up to 412 in the P-0 column and to 315 in the
"Today" column. The totals 427 and 424 above are readings of 2026-11-22, and
they do not change.

ACC-2 (task 3988) raised admin from 10 to 12, because the chat tool ACC-4
waits on the PAR-6b decision (task 3932). Task 3990 pays the two rows.

AP-2a raised shell from 7 to 9, and PAR-13a took it to 5. AP-10b (task 2227) took it
to 3. SBX-1b raised studio from 3 to 4. PAR-11c
(task 4014) took chat from 11 to 3.

J6b-2 (task 1426) raised studio from 0 to 1. The Install button of the consent screen is a
click of the member, and no kind of exemption fits it. The consent read is a `stream`
exemption. PAR-9b (task 4816) paid the install row with `studio_install_package`.
Its card shows the same terms, and the ceiling went from 1 to 0.

J7-UI (task 4868) raised studio from 4 to 8: the read, the save, the pause and the
resume of the code right. J7 says that an agent never writes that list. A chat tool
for the writes waits for an owner decision.

### 6.3 Rungs 0 to 3, slice by slice

Take the slices of the lowest open rung first. Inside a rung, take them in the
order of its table. HIGH has the meaning of `next-ticket.md` step 1b.

A letter after a wave number, as in P-5a or P-8b, names one slice of that
wave. The titles of the board tasks use these names. `WAVES` in the parity
module holds the wave number only, and D-PAR-5 ties each wave to its tasks.

#### Rung 0 · No dead end

The chat opens each live page, and the Admin pages too. The ratchet names the
task of each wave.

| Order | Slice | Task | Tier | State |
|---|---|---|---|---|
| 1 | PAR-1: the chat opens each live page | 3099 | STANDARD | Done, PR 2557 |
| 2 | PAR-1b: the ratchet names its tasks | 3100 | LOW | Done, PR 2561 |
| 3 | PAR-1c: one admin right for the Organisation page | 3677 | LOW | Done |
| 4 | The demo of rung 0 | 3101 | none | In progress |

- **Demo (task 3101).** On production, an admin asks the chat to open the page
  that invites users. The chat opens Organisation on the members tab. The
  playbook gives rung 0 no demo task, and the owner made this one. It stays.
- **The owner does this.** He runs the demo on production, and says so on task
  3101.

#### Rung 1 · Invite a person from the chat

| Order | Slice | Task | Tier | State |
|---|---|---|---|---|
| 1 | PAR-2a: the `org-admin` pack, with list, roles, status and access requests | 3102 | HIGH | In progress |
| 2 | PAR-2b: the invite card | 3925 | HIGH | Waits for the owner (the mail) |
| 3 | The demo of rung 1 | 3104 | none | To do |

- **The split (owner, 2026-11-23, answer on task 3102).** The audit of PAR-2
  found the slice too big for one HIGH pull request, and the invite mail open.
  So PAR-2a takes four jobs, and PAR-2b takes the invite after the owner
  decides the mail.
- **PAR-2a, four tools.** Each tool calls the gateway as the member. The
  gateway guard stays the only check.

  | Tool | Card | Gateway route | Guard |
  |---|---|---|---|
  | `list_members` | no | `GET /admin/members`, `GET /admin/members/requests` | `require_admin_user` |
  | `set_member_roles` | yes | `PUT /admin/members/{email}/roles`, after `GET /admin/roles` | `admin:members:manage` |
  | `set_member_status` | yes | `PATCH /admin/members/{email}` | `admin:members:manage` |
  | `answer_access_request` | yes | `POST /admin/members/requests/{email}/approve` or `/deny` | `admin:members:invite` |

  An access request takes the email as its key, not an id. The verb is
  `deny`, not `decline`.
- **PAR-2a pays six debt rows** of `chat_parity.py`: `GET /api/admin/members`,
  `GET /api/admin/members/requests`, `GET /api/admin/roles`,
  `PATCH /api/admin/members/{}`, `PUT /api/admin/members/{}/roles` and
  `POST /api/admin/members/requests/{}/{}`. The admin ceiling goes from 36 to
  30. A BFF path that differs from the gateway path takes the tuple form of
  `COVERED`.
- **PAR-2b pays one row:** `POST /api/admin/members/invite`. PAR-4d (task
  3936) paid `GET /api/org/seats` with `read_seats`. The gateway invite route
  is `POST /admin/members`. The invite card reads the seat count from
  `GET /seats/overview` too. That route answers 503 when no Customer Console
  is wired, as in `dev_up` and the tests. The card then says that the
  seat count is not known.
- **The owner of the pack.** A pack needs an owner agent in
  `_PACK_OWNER_AGENTS` (`gateway/routes/agent.py`). PAR-2a adds `org-admin`.
  It owns the pack and never runs as an agent, as `studio-builder` does.
- **The fences of PAR-2a.** They are `tests/unit/test_chat_parity.py`,
  `tests/unit/test_tool_packs_registry.py` and the new unit tests of the
  module. An R8 test also runs roles, status and access requests for two orgs
  on a private database. `_KIND_TOOLS` and the class C rows of
  `test_held_card_writes.py` hold Projects tools only, so they do not bind
  this pack.
- **Demo (task 3104).** An admin invites a person from the chat with one card.
  The person then shows as invited on Organisation.
- **Who sends the mail.** The gateway route `POST /admin/members` sends
  nothing. The notice mail comes from the Next hop `api/admin/members/invite`,
  and only when `MEMBER_INVITE_EMAIL_ENABLED` is on. A chat tool calls the
  gateway, so it would send no mail, and a chat invite would differ from a UI
  invite. PAR-2b must make the two do the same (D-PAR-3), and its card must say
  that a mail goes to an outside person (D131.7).
- **Reason.** It is the act that the member of §6.1 wanted to do.
- **The owner does this.** He approves the preview of the invite card, and
  then the merge of the HIGH slice. He adds `org-admin` to `TOOL_PACKS` before
  the release. `TOOL_PACKS` is the owner's choice.

#### Rung 2 · Write Knowledge from the chat

| Order | Slice | Task | Tier | State |
|---|---|---|---|---|
| 1 | PAR-3: make a page, change a page, make a space (wave P-5a) | 3105 | STANDARD | To do |
| 2 | The demo of rung 2 | 3106 | none | To do |
| 3 | PAR-3b: the other Knowledge debt rows | 3901 | STANDARD | Built, dark |

- **Demo (task 3106).** The chat researches a topic. After one card, it saves
  the result as a draft page. A person publishes it in the app.
- **An agent never publishes (D104.4, D-KB-4).** Each agent write to Knowledge
  is a draft, or a card that a person answers. PAR-3 and PAR-3b build drafts
  and proposals only. The tools that make proposals sit behind `KNOWLEDGE_PROPOSALS`, which
  is off by default, so the owner flips it (§7). The manifest holds publish,
  archive and restore as a person's act (`_PERSON_PUBLISHES`). Those rows stay
  in the debt until the owner decides what the owner rule of 2026-11-01 means
  for them (§7, item 7).
- **Reason.** Production gave an "I can't" answer here on 2026-11-12. The debt
  of Knowledge also went up, from 17 to 19 rows.
- **Each write goes on one card.** Row 3 does not block the demo, and it holds
  no publish, archive or restore row.
- **The owner does this.** He approves the preview of the three cards.

#### Rung 3 · Admin, Settings and Integrations from the chat

| Order | Slice | Task | Tier | State |
|---|---|---|---|---|
| 1 | PAR-4a: groups, roles, overrides, member access, the removal preview, the org name (wave P-8b) | 3107 | HIGH | Built, dark |
| 1b | PAR-4c: remove a member, and purge a member | 3935 | HIGH | Built, dark |
| 1c | PAR-4d: the seats | 3936 | HIGH | Built, dark |
| 2 | PAR-5: appearance, number system, branding, the assistant profile and its summaries, zone, shell (wave P-8c) | 3108 | STANDARD | Built, dark (the `settings` pack) |
| 3 | PAR-6a: list, test, disconnect, MCP servers, agent connections (wave P-8d) | 3109 | HIGH | Built, dark |
| 4 | The demo of rung 3 | 3110 | none | To do |
| 5 | PAR-4b: the billing reads and the two order writes | 3902 | HIGH | Waits for the owner (§7) |
| 6 | PAR-6b: the grant change, the decision, the plugin install, the custom API, an MCP add by URL only, the MCP switches that lower safety | 3932 | HIGH | Waits for the owner |

- **Demo (task 3110).** An admin does the Admin, Settings and Integrations jobs
  from the chat alone. The seat part of the demo needs the Customer Console
  wired on production: without it, `/seats/assign` and `/seats/release` refuse
  with 503. The deployment key and the `seat_admin` grant are owner gates
  (`customer_console.md` §8, gates 7 and 8).
- **The split of PAR-4 (task 3107).** PAR-4a pays the 13 rows of groups,
  roles, overrides, access, the removal preview and the org name. PAR-4c
  (task 3935) built the remove and the purge of a member. The owner approved
  the check of the typed address on 2026-11-24. PAR-4d (task 3936) takes the
  five seat rows.
- **Acceptance of the isolation.** The groups prove it by R8, with two orgs on
  a private database. The seats prove it by a test with a stub Console,
  because the Console owns the seat org.
- **Reason.** Wave P-8 holds 88 debt rows, the most of all waves. The Settings
  debt went up the most, from 21 to 30 rows. PAR-4 builds on the pack of rung 1.
- **Order.** PAR-5 is STANDARD, so it can run while PAR-4 waits for the owner.
- **Row 5.** The admin debt held 14 rows of billing and seats. PAR-4d paid the
  five seat rows, so nine billing rows stay. An order is money, so the owner
  decides first.
- **Row 3 and row 6.** PAR-6a built the tools of row 3 in the pack `org-admin`.
  Four debt rows stay for PAR-6b (task 3932), and each waits for an owner
  decision. A change of a grant widens what an outside agent reaches. The
  decision of an app request stays on its card, because the chat acts as the
  member and would approve its own change. A plugin install and a custom API
  bring outside definitions in. The MCP add is a `secret` exemption now,
  because its body carries headers and env vars. An add by URL only, with no
  secret, is the open question of PAR-6b.
- **Row 6, the MCP switches.** The owner decides if the chat may turn always
  confirm off, or the read-only key on, behind a card. Each takes away the card
  of each tool of that server in a member chat (MCP-NC1). The server's own
  text reaches the chat. Until the owner decides, `set_mcp_server` refuses
  both, and a person does them on the Integrations page.
- **The owner does this.** He approves the previews, and the merge of each
  HIGH slice.

### 6.4 Rungs 4 to 8, one line each

The order comes from three facts: the "I can't" answers of production, the
most-used debt actions that P-0 listed (epic 1238, comment of 2026-11-01), and
the debt of each app. The board gives no
tier for tasks 3678, 3113, 3114 and 3115. Step 1b of `next-ticket.md` sets it
at build. Each of these rungs ends in a demo task, and the table names it.

| Rung | Apps, in order | Wave | Task | Demo | Debt rows | Reason |
|---|---|---|---|---|---|---|
| 4 | Email, then Calendar and Tasks | P-2, P-1 | 3111 and 3918, then 3112, 3922 and 3923 | 3904 | 2 and 5 (email 14 before P-2a, P-2b and P-2c. Calendar and Tasks 14 before P-1a, 11 before P-1b) | Production said "I can't" on 2026-11-09. Three most-used actions are here. |
| 5 | The shell, then Workflows | P-7, P-6 | 3903 (cut from 3115) | 3905 | 7 (PAR-8b built) and 0 (PAR-8a built) | Four most-used actions are here. |
| 6 | WhatsApp, then Notes | P-4 | 3113 | 3906 | 25 and 51 | Two most-used actions are here. |
| 7 | People and Memory, then CRM | P-5b, P-3 | 3114, 3678 | 3907 | 10 (24 before P-5b-1) and 22 (72 before tasks 3951, 3954, 3953, 3955, 3994, 3952 and 3956) | People and CRM each hold one of the most-used actions. |
| 8 | Chat threads, Custom Apps, Agent Registry, AI Studio | P-7, P-6, P-9 | 3115 | 3908 | 79 | No evidence of demand yet. |

- **Rung 4.** The three actions are mail search, a task from an email and the
  day state. Task 3111 also puts a file from the chat on an email. Task 3111 is
  STANDARD on the board. P-1 has three slices, and two of them are HIGH (the
  table below).

**The P-1 slices (rung 4).** Calendar and Tasks held 14 debt rows before P-1a.
P-1 does not take all 14. The table names the owner of each row.

| Slice | Task | Tier | Rows | State |
|---|---|---|---|---|
| P-1a: list the connected calendars, propose a title, propose the missing fields | 3112 | STANDARD, agent-safe | 3: `GET /api/calendar/connections`, `POST /api/tasks/items/{}/suggest-title`, `POST /api/tasks/items/{}/enrich` | BUILT, 2026-11-22 |
| P-1b: a task from an email and from a reply | 3922 | HIGH. The owner approves the preview and the merge | 6: the capture rows of mail | BUILT, 2026-11-25 |
| P-1c: Sync now and the switch of a connection | 3923 | HIGH | 2: the sync and the `PATCH` of a connection. The `DELETE` stays debt (§7 item 10) | BUILT, 2026-11-25, dark. The owner picked option (a) of §7 item 11 on 2026-11-26 08:40 UTC (answer 5bc98d70), and approved the merge at 09:13 UTC (answer 051363c7) |
| The day state read | 1680 | Not P-1 | 1: `GET /api/tasks/calendar/day-state`, PR 1998 | Not here |
| Fill the context of many tasks | none | An owner question | 1: `POST /api/tasks/ai/backfill-context` | Stays debt. The owner decides: retire the button of `/tasks`, or build a tool with a card |

- **P-1a.** The three tools are reads of `skill_my_tasks`, in the
  `calendar-day` pack. They need no new `TOOL_PACKS` line and no new `FOLLOWS`
  entry. The connections read shows no token. When `CALENDAR_SYNC_READ` is off,
  it answers in one line. Each proposal changes nothing. The member applies
  a field with the task edit tool. A held chat keeps all three.
- **P-1b.** Two tools of `skill_my_tasks` are in a new pack, `mail-tasks`,
  owned by the Projects assistant. The pack follows `projects` (one new
  `FOLLOWS` entry), so it needs no `TOOL_PACKS` line. The email pack stays with
  P-2, so P-1b does not touch it. The spec asked P-1b to choose the pack with
  P-2 (task 3111). The choice is `mail-tasks`, a pack of its own, and P-1b
  changes no file of the email pack. The pull request of P-1b tells P-2 so.
  Review round 1 moved the tools out of
  `calendar-day`: at 22 tools, that pack pushed `projects` out of turns where
  it fitted on main.
  - `my_tasks_draft_from_mail` reads. It sends `/preview`, `/enhance` or
    `/from-reply/detect`, and makes no task. A held chat keeps it.
  - `my_tasks_capture_from_mail` makes one task after one card. It sends
    `/create`, `/from-reply/create`, or the one-click `/capture/from-email`
    when the member lets the AI pick each field.
  - The mail text is hostile. Each answer puts the sender, the subject, the
    draft and the similar tasks in one `UntrustedFrame` block, and marks the
    chat. The card starts with the mailbox line of RX-1 and binds the run's
    own member. The tool refuses a field that the route drops with no word.
  - A held chat keeps the write behind its one card (D169, decided on task
    3922). The write is on `egress.HELD_CARD_WRITE_TOOLS` with its pinned
    parameters. In a held chat it refuses the AI path, because that card
    cannot show the fields, and a cut card.
  - The tool keeps no assignee. The store of a capture
    (`item_lens._PmLens.insert_capture`) reads none, and the board lookup of a
    delegate reads `task_accounts`, which nothing writes. So the tool refuses
    `assignee_name` before the card, and no card names a person. A WAITING
    task waits on the sender of the mail, or on the member for a reply. The
    answer says so when the stored disposition differs from the card. The reply path labels the
    thread at the mail provider, so the card says so and the tool says
    `open_world=True`. The reply card also shows the thread and the subject
    that the task keeps.
  - Task 3973: each card of a mail names the sender, the address and the
    subject that `/preview` gives for the ids of the write. A failed read
    writes nothing. The reply path refuses a thread id that a card cannot
    show as it came, or one over 998 characters. The tool refuses
    `reply_to_message_id`. The tool shows no card and writes nothing when a card cannot show
    the sender address as it is.
  - Task 4015: the reply card reads the sent mail of the thread in the
    member's own mailbox (`/from-reply/preview`). The write shares that read,
    so the card shows the stored subject and the first three recipient
    addresses with their count. The tool refuses `reply_subject`, and the write
    refuses with a 409 when the thread resolves to another sent mail.
  - Accepted in review: `open_world=True` takes the write out of a covered
    run (H-236), so a covered run makes no task from a mail.
  - The write joins the kind `task.create` of `tool_packs._KIND_TOOLS`, so a
    hand-off that made a task refuses it.
  - `capture_intake(source="email")` of `skill_projects` is a different act.
    It puts a task in the intake queue of a project (`/projects/intake`). It
    reads no mail, and it has no draft, no idempotency per mail and no thread
    tag. So it pays none of the six rows.
  - "Make a task from this email" loads `mail-tasks`. With the held switch
    on, `projects` stays where the three packs fit (base 54 and less). At the
    base of production (57) main loaded only the email pack. A turn that names
    a project, a board or an assignment loads no `mail-tasks`, so it chooses
    as on main. `test_my_tasks_p1b_tools.py` measures each base from 30 to 59.
- **Verify P-1b.** Run these commands in the worktree.

```bash
timeout 900 uv run pytest tests/unit/test_my_tasks_p1b_tools.py tests/unit/test_capture_reply_thread.py tests/unit/test_chat_parity.py tests/unit/test_calendar_day_pack.py tests/unit/test_calendar_day_held.py tests/unit/test_pack_requests.py tests/unit/test_pack_no_double_write.py tests/unit/test_skill_task_lens.py tests/unit/test_studio_split_matrix.py tests/unit/test_projects_packs.py tests/unit/test_park_made_line.py tests/unit/test_held_card_writes.py tests/unit/test_resume_stored_call.py tests/unit/test_tool_packs_registry.py tests/unit/test_answer_claims.py -q -p no:cacheprovider
uv run ruff check apps/skills/skill-my-tasks packages/acb_skills/acb_skills tests/unit/test_my_tasks_p1b_tools.py
```

- **The day acts of My Day are not P-1.** CC-10 (task 1978) owns the capture,
  the focus start and stop, and the plan and the close of the day. P-1 builds
  no day flow, and no second read of the day state.
- **Verify P-1a.** Run these commands in the worktree.

```bash
timeout 900 uv run pytest tests/unit/test_chat_parity.py tests/unit/test_calendar_day_pack.py tests/unit/test_calendar_day_held.py tests/unit/test_pack_requests.py tests/unit/test_pack_no_double_write.py tests/unit/test_tool_packs_registry.py tests/unit/test_calendar_settings_tools.py tests/unit/test_my_tasks_p1a_tools.py tests/unit/test_skill_task_lens.py tests/unit/test_studio_split_matrix.py -q -p no:cacheprovider
uv run ruff check apps/skills/skill-my-tasks packages/acb_skills/acb_skills tests/unit/test_my_tasks_p1a_tools.py
```
- **Built (task 3111, P-2a).** The chat now does five reads of the Email
  app. Each read is a mode of an email tool that the `email` pack already
  holds, so no `TOOL_PACKS` line changes. The email ceiling went from 10 to 5 (P-2c had paid four rows before, 14 to 10).
  - `query_inbox(everywhere=true)` sends the search of the search bar,
    `GET /email/search` with `folder=all`. It searches each folder but Junk
    and Trash. The route broadens to any word on page 1 only, so a broadened
    answer has one page and names no next page.
  - `query_inbox(counts=true)` reads the counts of the quick filters,
    `GET /email/messages/facets`. That route takes only the mailbox and the
    folder. So a call that also gives a filter reads nothing and names the
    filters that it cannot apply.
  - `list_labels(folders=true)` lists the folders of a mailbox. The folder
    names sit in a frame, because a person who shares the mailbox can name a
    folder.
  - `get_account_overview(older_than=...)` reads the count and size of the
    older mail that a removal would take out of Metorite.
  - `list_accounts(organization=true)` reads the mailbox counts of the
    organization. The gateway checks the admin right of the run member, and
    the tool takes no member or organization from the model.
  - The file from the chat on a draft or a reply was built before, in task
    3812 (PRs 2607, 2633 and 2634).
- **Next in P-2.** P-2b (below) and P-2c are BUILT. PAR-13c (task 5006)
  exempted the signature image upload as `file-upload`. The row
  `POST /api/email/rules/generate` stays debt (P-2c).

**P-2b: three email writes, each on one card (task 3918, rung 4, HIGH).**

- **Gate.** HIGH: it deletes data. The owner approved the five decisions on
  2026-11-28 05:41 UTC (task 3918, answer 6e45d0eb, "Approve all five, removal
  included"). §7 item 16 records them. The owner approves the card previews
  (D145) and the merge (D-PAR-4). No flag: the email packs already hold
  `update_account`, `sync_account` and `manage_inbox`.
- **Scope.** Three debt rows become COVERED, so the email ceiling goes from 5
  to 2.
  - `DELETE /api/email/messages/{}`: `manage_inbox(action="trash")`. Only
    the draft path of task 3977 sends this route, with
    `CHAT_DRAFT_CHOICE_ORGS` on. The ordinary trash sends
    `POST /email/messages/bulk`, which has the same effect. No code changed,
    only the card text (decision 3).
  - `POST /api/email/accounts/{}/backfill`: `sync_account(load_older=true,
    folder=..., pages=1..3)`.
  - `POST /api/email/accounts/{}/storage/remove-older`:
    `update_account(remove_before=...)`.
- **The removal.** The tool reads the preview `GET .../storage/older` first.
  The preview and the removal use one filter, and both need the right to
  manage the mailbox. A failed preview removes nothing and shows no card. The
  card shows the mailbox, the UTC cutoff, the count and the size of the
  preview. It names what else goes: the rule history, the insights, the
  search index entries, and the AI drafts of each emptied thread. It says
  that a task link to such a mail stops opening. It says that only Metorite's
  copy goes, and that there is no undo. After an approve, the tool
  sends exactly the `before` of the preview, once. The answer gives the count
  that the route removed, and names a difference from the card. A 409 says that
  a sync runs. A late answer claims no count.
- **The load reads the newest mail again.** With no page token, the backfill
  route reads the NEWEST N x 100 mails of the folder. Its `synced` counts each
  mail that it writes, also mail that Metorite already kept. The first click of
  "Load older messages from server" in the Email app sends the same request.
  Only the app keeps the page token of a later click, and a token is no
  bounded value, so the chat sends none. So the chat load reaches no mail
  older than the newest N x 100.
  - The tool reads the folders of the mailbox (`GET .../folders`). The folder
    must be one of them, and the card and the request use the name of the
    server. An unknown folder asks for the name as the Email app shows it. It
    does not send the model to `list_labels`, because that read marks the chat.
  - The title is "Read the newest N mails of a folder of <mailbox> again?".
    The card says that Metorite keeps a copy of each mail that it does not
    hold, and that it does not reach older mail. It sends the member to "Load
    older messages from server" to go further back.
  - The answer says that the count holds mail that Metorite already kept.
- **The hold (decision 2, strict).** The email tools are not in
  `egress.HELD_WRITE_OWNERS`, so a chat that read mail keeps them. Each of the
  two writes refuses at call time, before any read and any card
  (`_older_mail_held`). The writes act ONLY in a pack call of the main chat
  whose session reads clear. Review round 1 found the gap: a top-level run of
  the email agent marks no session after `read_email`.
  - The run must be a pack call. `egress.PACK_CALL_KEY` is `True` and
    `tool_packs.PACK_RUN_KEY` names a run key. Only `tool_packs.owner_scope`
    sets the first, inside the pack tool, after the run key check. Packs load
    only in the stream run of the orchestrator, in the member's own web chat.
  - So the chat of the Email app never removes or loads. A sub-run, a batch
    run and a WhatsApp run never do either. No tool argument reaches the
    context.
  - Then the run may send, this process saw no mark, the frame names a tenant
    and a session, and `session_mark_state(fail_closed=True)` reads clear. A
    pack call of a tool that reads mail marks the session before its body runs.
  - It does not read `HELD_CARD_WRITES_ORGS`. It does not use
    `egress.write_must_show_card`, because `run_holds_mail` is always true for
    the email agent.
  - The refusal names the place in the Email app: "Remove older mail from
    Metorite", or "Load older messages from server".
- **The mailbox.** The id from the model must be in the member's own list
  (`GET /email/accounts`) before any card. A failed read refuses. No argument
  names a member or an organization. A shared mailbox refuses the removal
  before any card (decision 4). The tool reads the `shared` field of the list,
  which SM-7 adds (`shared_mailbox.md` §9). Today no route makes a mailbox
  shared, so no shared mailbox exists. A test reads each route of the gateway
  app. It fails when a route can share or grant a mailbox, and the list has no
  `shared` field.
- **Acceptance.**
  1. The three rows are COVERED, and the email ceiling is 2
     (`test_chat_parity.py`).
  2. Each write goes only after an approve of one card. A deny, a timeout, a
     closed card, `refuse_cards` and a run with no person send no write.
  3. A no-egress run and a chat that read mail refuse both writes before any
     read, with `HELD_CARD_WRITES_ORGS` empty and set. A mail that asks for a
     removal moves nothing, in the main chat and in the chat of the Email app.
     A run of the email agent, with the context that the executor binds,
     refuses. A fault of the mark store refuses.
  3a. The one path that acts is a pack call of the main chat that read no
     mail. The tests call it through the real pack builder.
  4. The removal card shows the values of the preview, and the removal sends
     the `before` of the preview. On a seeded mailbox (R8), the count on the
     card equals the removed count, the drafts stay, and an insight of a
     removed mail goes.
  5. A foreign id and a shared mailbox refuse before any card.
  6. A load refuses more than 3 pages, and a folder that the server does not
     list. Its title, card and answer claim no older mail.
  7. The trash card says that the mail goes to Trash in Metorite and at the
     provider, and that Gmail deletes a draft for good. It promises no undo.
- **Known limit.** Some text comes from a mail and carries no mail mark. A
  task that a member made from a mail earlier is one case, and pasted text is
  another. The main chat can then still show a removal card. The member must
  approve it, and each value on the card comes from the server.
- **Verify P-2b.** Run these commands in the worktree.

```bash
timeout 900 uv run pytest tests/unit/test_chat_parity.py tests/unit/test_email_chat_parity.py tests/unit/test_email_chat_parity_reads.py tests/unit/test_email_p2b_writes.py tests/unit/test_email_storage_limit.py tests/unit/test_email_draft_choice.py tests/unit/test_no_egress_tool_audit.py tests/unit/test_held_card_writes.py tests/unit/test_pack_outside_text_digest.py -q -p no:cacheprovider
PYTHONPATH=. timeout 300 uv run pytest evals/trajectories -q -p no:cacheprovider
uv run ruff check apps/agents/agent-email-assistant/agents.py tests/unit/test_email_p2b_writes.py
```

- **Non-goals.** No route, no BFF path, no migration, no flag, no SQL, no
  `TOOL_PACKS` line and no `FOLLOWS` entry. No page token from the chat, so
  the chat does not reach mail older than the newest N x 100. The Email app
  keeps that. No change to the marking of a session.

**P-1c: Sync now and the switch (task 3923, rung 4, HIGH).**

- **Gate.** AGENT-SAFE to build, dark. The owner approves the card previews
  (D145) and the merge (D-PAR-4). The owner turns the pack on with a
  `TOOL_PACKS` line.
- **Scope.** One tool of `skill_my_tasks`,
  `my_tasks_calendar_connection(provider, action)`. The act `sync` sends
  `POST .../{id}/sync`. The acts `show_tasks` and `hide_tasks` send
  `PATCH .../{id}` with `push_tasks`. The tool pays the rows of the sync and
  of the `PATCH`. The row of the `DELETE` stays debt (§7 item 10).
- **The pack.** The owner chose a new small pack (§7 item 9). The pack
  `calendar-connections` holds the one act. The list read
  `my_tasks_list_calendar_connections` and its words stay in `calendar-day`,
  which keeps its 20 tools. The pack is in no `FOLLOWS` entry and in no
  default, so it reaches no chat until the owner's `TOOL_PACKS` line names it.
  Its owner is `org-admin`, a pack-only owner with no specialist (§7 item 11).
- **The flow.** The tool takes the provider, `google` or `outlook`, and no id.
  It reads the list of P-1a and takes the row that is not disconnected. It
  shows one card, and it sends one write after an approve.
- **No new seam.** The gateway routes exist. This slice adds no route, no BFF
  path, no migration, no flag, no SQL, no `TOOL_PACKS` slug and no `FOLLOWS`
  entry.
- **The cap of 110 tools.** The base is 56 tools. The worst turn that can occur
  holds `calendar-day` (20), `projects` (23) and the smallest Projects work
  pack (11), which is 110. The new pack adds 1, so a turn with it,
  `calendar-day` and `projects` holds 100. A fourth pack is not possible,
  because `MAX_PACKS` is 3.
- **Acceptance.**
  1. The rows of the sync and of the `PATCH` are COVERED. The `DELETE` row is
     in `DEBT`, and the calendar ceiling is 2 (`test_chat_parity.py`).
  2. Each act sends its request only after an approve of one card. A deny, a
     closed card or a run with no person sends no write.
  3. When the route answers 404 (the flag is off), the tool answers the
     `CONNECTIONS_OFF` line and sends no write.
  4. In a held chat the act is absent, with `HELD_CARD_WRITES_ORGS` empty and
     with it on.
  5. No output holds a token or a field outside the allow-list.
  6. No tool of `skill_my_tasks` disconnects a calendar, and the C-04 eval
     passes with no change.
  7. With an empty `TOOL_PACKS` line, the stream run of a turn with the words
     of the pack holds no tool of the pack (`test_tool_packs_off.py`).
  8. `tp.owner_packs("projects-assistant")` does not hold the pack, and the
     loader still reaches the Projects owner while the pack is off
     (`test_calendar_connections_pack.py`).
  9. `calendar-day` holds 20 tools, and the golden matrix equals the one of
     main.
- **Done when** the commands below pass, and the owner approves the previews
  and the merge.

```bash
PYTHONPATH=. timeout 300 uv run pytest evals/trajectories -q -p no:cacheprovider
timeout 1500 uv run pytest tests/unit/test_chat_parity.py tests/unit/test_my_tasks_p1c_tools.py tests/unit/test_calendar_connections_pack.py tests/unit/test_tool_packs_off.py tests/unit/test_calendar_day_pack.py tests/unit/test_calendar_day_held.py tests/unit/test_pack_requests.py tests/unit/test_projects_packs.py tests/unit/test_tool_packs_registry.py tests/unit/test_tool_packs_choice.py tests/unit/test_studio_split_matrix.py -q -p no:cacheprovider --timeout=120
uv run ruff check tests/unit/test_my_tasks_p1c_tools.py tests/unit/test_calendar_connections_pack.py
```
- **Rung 5.** The four actions are the Home feed, "Needs you", the decision on
  a pending action, and a workflow run. Task 3115 holds 113 rows, so this rung
  takes its shell and Workflows rows as one slice, PAR-8 (task 3903). The demo
  leaves out the decision on a pending action until the owner answers §7,
  item 6. PAR-8a is BUILT: it pays the 18 Workflows rows, and a run of a
  workflow from the chat shows one card. PAR-8b is BUILT: the chat reads the
  Home feed and Needs you, and changes a Home card. The demo needs the owner
  to add `studio-workflows` to `TOOL_PACKS` and to set `HOME_TOOLS_ORGS` (§7,
  item 1).
- **Rung 8, PAR-9 (task 3950).** It pays 26 Custom Apps rows with the dark
  pack `studio-apps`. Two rows wait for the owner's ruling on their kind. The
  demo needs the owner to add `studio-apps` to `TOOL_PACKS` (§7, item 1).
- **Rung 8, PAR-11 part a (task 4012).** It pays six chat rows with the dark
  pack `chat-threads`, and makes three rows chat exemptions. The vote row
  waits for the owner's ruling on its kind. The demo needs the owner to add
  `chat-threads` to `TOOL_PACKS` (§7, item 1).
- **Rung 8, PAR-11 part b (task 4013).** It pays eight chat rows of who is in
  a chat, in the same dark pack. The block below holds it.
- **Rung 8, PAR-11c (task 4014).** It decides the ten rows of the files of a
  chat. Five rows go to the dark pack `chat-files`, and three rows are exempt
  with a kind of `EXEMPT_KINDS`. The two file uploads stayed in the debt, and
  PAR-13c (task 5006) later exempted them as `file-upload`. The table
  below holds each row. The demo
  needs the owner to add `chat-files` to `TOOL_PACKS` (§7, item 1).
- **Rung 8, PAR-10 part a (task 3970).** It pays 9 reads and the avatar
  write of the Agent Registry with the dark pack `agent-registry`. Task 4018
  took the 9 writes and the diff read, and the block "PAR-10b" below splits
  them. The demo needs the owner to add `agent-registry` to
  `TOOL_PACKS` (§7, item 1).
- **Rung 8, PAR-9b (task 4816).** It pays the install row of AI Studio with
  the dark pack `studio-approvals`. The block below holds it.
- **PAR-13a (task 4928) is BUILT, 2026-12-02, with no tool, no pack, no flag
  and no migration.** The owner answer cb7b2e30 added the exempt kind
  `device`. The four push rows of the shell are `device` exemptions, and the
  shell ceiling goes from 9 to 5. Fence: `test_chat_parity.py`.
- **PAR-13c (task 5006) is BUILT, 2026-12-04, with no tool, no pack, no flag
  and no migration.** The owner answer 5072291e on task 4920 added the exempt
  kind `file-upload`. Seven upload rows are `file-upload` exemptions. People
  goes from 5 to 1, email from 2 to 1, and chat from 3 to 1. Fence:
  `test_chat_parity.py`.
- **PAR-13b (task 4948) is BUILT, 2026-12-04, with no tool, no pack, no flag
  and no migration.** Ruling 2 of the owner answer 144a6c64 on task 4920
  added the exempt kind `member-only`. The agent-access switch and the
  WhatsApp link code are `member-only` exemptions. Settings goes from 6 to 5,
  and whatsapp from 6 to 5. Fence: `test_chat_parity.py`.
- **PAR-14 (task 5117) is BUILT, 2026-12-04, dark, with no migration.** The
  owner answer cda8cbf1 allowed the profile deletes behind one card.
  `profile_delete` of the pack `settings` pays the five DELETE rows of
  `/api/auth/me/assistant-profile`, and settings goes from 5 to 0. The flag is
  `ASSISTANT_PROFILE_CHAT_DELETES_ORGS`, off by default. The demo needs the
  owner to approve the card, then to add the org to the flag and `settings` to
  `TOOL_PACKS`. Fences: `test_profile_chat_delete.py` and its R8 twin.
- **Rung 6.** The two actions are a WhatsApp message and the meeting notes.
  WhatsApp goes first, because Notes has no live page (`APP_PAGE`).
- **The P-4g slice (rung 6, task 4727).** The demo is task 3906. The owner
  adds `notes` to `TOOL_PACKS` and asks a question about one meeting in the
  chat.

  | Slice | Task | Tier | Rows | Rung | Demo | State |
  |---|---|---|---|---|---|---|
  | P-4g: ask one meeting, and the deep context switch | 4727 | HIGH (AI credit spend, the tool pack seam) | 1 paid: `POST /api/notes/meetings/{}/ask`. 1 stays: `POST /api/notes/meetings/{}/context/deep` | 6 | 3906 | BUILT in part, 2026-12-01. The ask tool is built, with one card before each question, and a marked chat keeps it (owner answer `1c674848`). The deep context switch waits for a gateway change (§6.2) |
- **Rung 7.** The two actions are a people lookup and the end of a CRM task.
  Memory holds none. The CRM rows come from the CRM manifest, and not from the
  `DEBT` table, so the build of task 3678 confirms the row of the CRM task.
  People goes first: it pays the same demand with one third of the rows.
- **The rows of PAR-11c (task 4014, STANDARD).** No route changed, and no
  flag or migration was added.

  | Row | Decision | Reason |
  |---|---|---|
  | `GET /api/agent/workspace/{}` | COVERED, `list_chat_files` | The file list of the panel |
  | `GET /api/agent/workspace/{}/history` | COVERED, `list_chat_files` | The versions of one file |
  | `PUT /api/agent/workspace/{}/file` | COVERED, `edit_chat_file` | The Save of the viewer, text only, after one card that shows each character of the text |
  | `POST /api/agent/workspace/{}/promote` | COVERED, `promote_chat_file` | "Promote to Agent Data", after one card. The body holds `path` only |
  | `DELETE /api/agent/workspace/{}/file` | COVERED, `delete_chat_file` | The Delete of the panel, after one card that names the file |
  | `POST /api/agent/workspace/{}/upload` | EXEMPT, `file-upload` | The paperclip of the composer. The bytes come from the device (PAR-13c, task 5006) |
  | `POST /api/agent/artifacts/upload` | EXEMPT, `file-upload` | The Upload of the email rule editor. The bytes come from the device (PAR-13c, task 5006) |
  | `PATCH /api/agent/workspace/{}` | EXEMPT, `chat` | The app builder binds its own chat to the app folder when the page opens |
  | `POST /api/artifacts/compile` | EXEMPT, `download` | The preview of a React file. The workbench builds it, and no member click sends it |
  | `POST /api/documents/pdf` | EXEMPT, `download` | The Download PDF of a saved report. The browser saves the file |

  A write reads the file list first, and a path that the list does not hold
  gets no card. After the approve, the tool reads the list again, and a file
  that changed gets no write. A file name and a history row are in one untrusted
  frame. A held chat holds off the three writes, because `org-admin` is in
  `egress.HELD_WRITE_OWNERS`. No write is on `HELD_CARD_WRITE_TOOLS`.
- **The rung of P-5b, corrected (OD6 A, 2026-11-25).** The ladder puts
  People on rung 7, after rung 6. The board put task 3114 first, and the
  board sets the order (D118). So P-5b-1 was built before rung 6 closed. The
  owner accepted this on task 3114. The ladder keeps People on rung 7 for its
  demo (task 3907). A slice of P-5b does not wait for rung 6.

**PAR-10b: the writes of the Agent Registry (task 4018), split 2026-12-01.**

The audit of 2026-12-01 gave each of the ten rows of task 4018 one decision.
AGENT-SAFE means that an agent may build it now. OWNER-GATE means that it waits
for a decision of the owner in §7.

| Row | Decision | Label | Task |
|---|---|---|---|
| `PUT /api/agent/{}/skills` | COVERED, `agent_registry_set_skills` | AGENT-SAFE | 4018 (PAR-10b-1) |
| `POST /api/agent-machines/in-use` | COVERED, `agent_registry_set_machine_in_use`, always after one card. BUILT, dark behind `AGENT_MACHINE_STATE_ORGS` | AGENT-SAFE | 7143 (MCAP-6c) |
| `PATCH /api/agent/{}` | COVERED, `agent_registry_rename`, with `display_name` only. OPERATOR ONLY: only the org of the platform operator passes the route | AGENT-SAFE | 4018 (PAR-10b-1) |
| `POST /api/agent/register` | COVERED, `agent_registry_register`. BUILT, dark. §7 item 17 is decided | AGENT-SAFE | 4834 (PAR-10b-2a) |
| `POST /api/agent/{}/pull` | COVERED, `agent_registry_pull`. BUILT, dark. §7 item 18 is decided | AGENT-SAFE | 4834 (PAR-10b-2a) |
| `DELETE /api/agent/{}` | COVERED, `agent_registry_remove`. BUILT, dark. §7 item 19 is decided | AGENT-SAFE | 4834 (PAR-10b-2a) |
| `POST /api/agent/mutations/{}/{}` | DEBT for good, P-6. Approve and reject are one action of the page. The approve stays on the page (§7 item 20 is decided). `agent_registry_reject_mutation` does the reject, and `DEBT_HALF_PAID` names it | AGENT-SAFE for the reject only | 4835 (PAR-10b-2b) |
| `DELETE /api/agent/mutations/{}/delete` | COVERED, `agent_registry_delete_mutation`. BUILT, dark. §7 item 21 is decided | AGENT-SAFE | 4835 (PAR-10b-2b) |
| `DELETE /api/agent/mutations/{}/dismiss` | COVERED, `agent_registry_dismiss_mutation`. BUILT, dark. §7 item 21 is decided | AGENT-SAFE | 4835 (PAR-10b-2b) |
| `GET /api/agent/mutations/{}/diff` | EXEMPT, `operator-ui`. §7 item 22 is decided | OWNER-GATE, decided | 4835 (PAR-10b-2b) |
| `POST /api/agent/mutations/{}/remutate` | COVERED, `agent_registry_remutate`. BUILT, dark. §7 item 20 is decided | AGENT-SAFE | 4835 (PAR-10b-2b) |

**PAR-10b-1 (task 4018, HIGH) is BUILT, 2026-12-01, dark.** The two tools are
in `acb_skills/agent_registry_tools.py`, in the pack `agent-registry` of
`org-admin`. The slice changed no route, and added no flag, pack or migration.

- **The skills write.** `agent_registry_set_skills` sends
  `PUT /agent/{name}/skills`. The route needs `admin:access:manage` and writes
  the tenant table `agent_skill_setting`. The tool sends the body of the
  Skills panel (`app/agents/page.tsx`). In it, each family that is off after
  the choice has one row `{family, enabled: false, reason}`, in the order of
  the catalog. A family that stays off keeps its
  stored reason when the member gives no reason. A reason of the member goes
  on each family that is off, as on the page. The card names each family that
  loses another stored reason.
- **The rights.** The tool reads `capabilities` of `GET /auth/me` before its
  card. The skills write needs `admin:access:manage`, and the rename needs
  `agents:manage`. A member without the right gets a refusal and no card.
- **The rename.** `agent_registry_rename` sends `PATCH /agent/{name}` with
  `{"display_name": ...}` only. It never sends a description, tags,
  integrations or a status. A status away from `live` deletes the workspace of
  the agent (`agent.patch_agent`). An empty name clears the display name.
  Only the platform operator's organization can rename an agent. The route
  checks `AGENT_REGISTRY_ORGS` (`_require_registry_operator`), and no route
  reads that gate for the chat. So the card, the pack rules and the
  instructions say it, and a member of another org gets a 403 after the card.
- **Finding: the key of `agent_skill_setting` (a separate migration slice).**
  The primary key is `(agent_name, instance, family)`, with no org. So org A
  cannot turn off a family that org B holds for the same agent. The PUT then
  fails with a 500, and nothing changes in either org. The Skills panel fails
  the same way. So the tool answers "The Agent Registry could not save this
  change. Ask the platform operator." A migration that keys the table by
  tenant is its own slice (R6). `test_agent_registry_write_tools_r8.py` pins
  this case, and the test fails when that migration lands.
- **A lost answer.** A 503 of a busy database can come after the COMMIT, and a
  timeout does not stop the route. So after no answer, or a 502, 503 or 504,
  each write reads again. When the stored state matches the change, the tool
  answers the success. Else it tells the model to read the state before it
  asks again. It never says that nothing changed. A failed read of the aliases
  gives "" for each agent, so an empty name never proves that a clear saved.
  That read marks the chat, so with `HELD_CARD_WRITES_ORGS` on, a later write
  in the same chat drops. This occurs only after a gateway fault, and it fails
  closed.
- **A 403 of the rename.** It names the operator gate, then the words of the
  route. When the route names a missing right, the tool gives the plain
  sentence for a missing right, then the words of the route.

The acceptance criteria. Each has a test in
`tests/unit/test_agent_registry_write_tools.py`, and A10 has its own R8 file.

- **A1.** Each tool sends its route as the verified member, with the internal
  bearer, `X-User-Email` and no org. The skills body equals the body of the
  panel for the same choice.
- **A2.** The skills tool shows ONE card on every call. The card shows the
  families that go off, the families that come back on, the reason and the off
  list after the save. Each part comes from `GET /agent/{name}/skills` in the
  same call, so the card shows the row that the route writes.
- **A3.** A deny, a timeout and a run with no person send nothing. After an
  approve the tool reads again, and sends nothing when the stored state
  changed.
- **A4.** Before any card, the skills tool refuses an agent that is not in the
  member's list, `core`, `apps` and an unknown family. It also refuses a
  member without `feature:agents` or `admin:access:manage` (`GET /auth/me`,
  fail closed). A 403 of the route comes back in plain words.
- **A5.** The rename tool sends `{"display_name": ...}` only. A test proves
  that no other key goes.
- **A6.** The rename card shows the old name, and the new name or "clears the
  name". It says that each member of the organization sees the change. The
  tool reads again after the approve, and sends nothing when the name changed.
- **A7.** Before any card, the rename tool refuses a hidden character, a
  credential shape and a name of more than 64 characters.
- **A8.** With `HELD_CARD_WRITES_ORGS` on, a held chat drops both writes
  (D169, as the avatar write). With the switch off, a read of the pack does
  not block them. A run with no person sends nothing. Production runs the
  switch on. There, a write works only in a chat that has read no outside
  text, and each read of this pack marks the chat. So the rules and the
  docstrings tell the model to call a write at once, with the name that the
  member gave. The write checks the name itself, and its checks mark nothing.
  The member often says the display name. So a write that finds no agent of
  that name matches the display names of the list, after strip and casefold.
  Only one match passes, and the card names the name and the display name. No
  refusal of a write names a tool. A refusal of a family lists the families
  that a member can switch.
  After a list read, a write in the same chat gets the held answer and no
  card. A write marks nothing, so a second write in the same chat still
  works. §7 item 23 asks the owner about the mark of a read. Neither write is on
  `egress.HELD_CARD_WRITE_TOOLS`, because a skills write can turn an access
  family back on, and D169 keeps a change of access off. The annotations are
  `read_only=False` and `open_world=False`.
- **A9.** `test_chat_parity.py` passes. The two rows move from DEBT to
  COVERED, and `DEBT_CEILING["agents"]` goes from 11 to 9.
- **A10.** `tests/unit/test_agent_registry_write_tools_r8.py` (R8) proves that
  the skills write through the real route changes only the org of the member.
  The row of org B stays the same. The file also pins the key finding above.

**Done when** each criterion above holds, the commands below pass with no R8
skip, and the owner approves the card previews and the merge (D-PAR-4).

```bash
timeout 900 uv run pytest tests/unit/test_agent_registry_read_tools.py tests/unit/test_agent_registry_write_tools.py tests/unit/test_chat_parity.py tests/unit/test_agent_skills_route.py tests/unit/test_agent_registry_operator_only.py tests/unit/test_mutation_queue_operator_only.py tests/unit/test_held_card_writes.py tests/unit/test_no_egress_tool_audit.py tests/unit/test_org_admin_tools.py tests/unit/test_tool_packs_registry.py tests/unit/test_tool_packs_off.py tests/unit/test_tool_packs_choice.py tests/unit/test_pack_requests.py tests/unit/test_pack_cues.py tests/unit/test_studio_split_matrix.py tests/unit/test_pack_outside_text_digest.py -q -p no:cacheprovider --timeout=120
eval "$(bash scripts/dev_db.sh --export)"
timeout 600 uv run pytest tests/unit/test_agent_registry_write_tools_r8.py tests/unit/test_agent_skills_per_org_r8.py -q -rs -p no:cacheprovider
PYTHONPATH=. timeout 300 uv run pytest evals/trajectories -q -p no:cacheprovider
```

**PAR-10b-2a (task 4834, HIGH) is BUILT, 2026-12-01, dark.** The owner decided
§7 items 17 to 19 (answer e9ef8df1 on task 4818). The three tools are in
`acb_skills/agent_registry_tools.py`, in the pack `agent-registry` of
`org-admin`. The slice changed no route, and added no flag, pack or migration.

- **The register.** `agent_registry_register` takes an `owner/repo` slug only.
  `register_slug` refuses a link, a login, a path, "..", a space, a character
  that is not ASCII and a slug of more than 140 characters. The tool builds
  `https://github.com/<owner>/<repo>` itself, and never sends `local_path`.
  It reads `GET /agent/config` as the Add Agent form does. Then it sends
  `POST /agent` with the five fields of the form, each one explicit.
  The name comes from config.json as in the form (`slugFromRepo`). The route
  fills an empty field from config.json, so a field that the card cannot show
  whole gets no card.
- **The pull.** `agent_registry_pull` names one agent of the member's own
  list. The words of the member match the name and each display name at the
  same time, after a strip and a casefold (`_one_agent`). The skills write
  and the rename use the same rule. Two agents refuse with no card. The card shows the agent, its repository and `behind_by` of
  `GET /agent`. It says that the new code is not shown, and that a model can
  resolve a conflict. The pull-all of the page has no tool.
- **The remove.** `agent_registry_remove` names one agent of the member's own
  list that a person registered, found as the pull finds it. The card shows the agent, its display name
  and its repository. It says that the remove is for every organization, with
  no undo. The annotation says `destructive=True`.
- **The rights.** Each tool reads `capabilities` of `GET /auth/me` before its
  card, and needs `agents:manage`. The read fails closed. Each card says
  "Only the platform operator's organization can ...". A 403 of a route says
  it too. A 5xx says "Ask the platform operator." and never "try again".
- **Held chats (decision of this slice).** The three tools act for every
  organization, so text that a held chat read must not steer them. None is on
  `egress.HELD_CARD_WRITE_TOOLS`, and none has the `card_write` mark. They
  follow the avatar write. The register and the pull say `open_world=True`, so
  a held chat drops them. The guard of a pack call also holds them after a
  read that marked the chat, such as `agent_registry_list`. The remove is a
  write of `org-admin` (`egress.HELD_WRITE_OWNERS`), so a held chat drops it
  where `HELD_CARD_WRITES_ORGS` is on. No tool refuses a held chat by itself.
  Round 1 of task 4018 showed that such a refusal blocks the flow of a list
  and then a write while the switch is off.
- **The effect on production.** Production runs `HELD_CARD_WRITES_ORGS=*`. A
  read of the pack, such as `agent_registry_list`, marks the chat. After it,
  the three writes send nothing in that turn, and a later turn drops them. So
  the pack rules and each docstring tell the model what to do. It calls the
  write with the slug or the name that the member gave, and reads nothing
  first. Each write
  checks the name or the slug itself. Its reads inside (`/auth/me`, the config
  read and the list) mark nothing. No text that the three return names a
  tool, because the model then calls that read. A name that is not found asks
  the member for the name as the Agents page shows it.
- **A lost answer.** After no answer, a 502, a 503 or a 504, the change can
  have landed. The tool reads the list again, which marks nothing. It answers
  the success only when that read gave a 200 with a list that shows the
  change. A failed read, an empty list and a missing `behind_by` prove
  nothing. Else it says "The Agent Registry
  did not confirm the change. Read the agent list to see whether it saved,
  before you ask again." It never says "Nothing was done" or "try again" there.
- **No R8 test.** The three routes write `agents.json`, the clone directory
  and the table `dynamic_agents`. That table has no `organization_id`,
  because the registry is one for the whole deployment. The slice adds no
  SQL, so no tenant row can leak through it.

The acceptance criteria. Each has a test in
`tests/unit/test_agent_registry_lifecycle_tools.py`.

- **L1.** The slug check refuses `a/b@evil`, `a/b/../c`, `https://x`,
  `user:tok@github.com/a/b`, a path, a space and a look-alike character. Each
  gets no request and no card.
- **L2.** The register body holds exactly `name`, `description`, `repo_url`,
  `tags`, `integrations` and `optional_integrations`. The tool builds
  `repo_url`, and the body never holds `local_path`.
- **L3.** Each card shows exactly what the tool sends. The test reads the
  register card back, field by field, and it equals the body of the `POST`.
- **L4.** Each tool reads again after the approve. It sends nothing when the
  config changed, when the agent is gone, or when its name, its repository or
  `behind_by` changed.
- **L5.** A deny, a timeout, a run with no person and a run with no card
  channel send nothing.
- **L6.** A member without `agents:manage` gets no card, and a failed read of
  the rights fails closed. A 403 names the operator. A 500 says "Ask the
  platform operator." and never "try again". After no answer, a 502, a 503 or
  a 504, the tool reads the list again. It answers the success when a 200
  list shows the change. A failed read, an empty list or a missing `behind_by`
  gives "not confirmed". No text that the three return names a tool.
- **L7.** With `HELD_CARD_WRITES_ORGS` on, a held chat drops all three. With
  the switch on, as on production, a list read and then a write in the same
  turn sends nothing. With the switch on or off, a direct write in a clear
  chat shows its card and writes. No read inside a write marks the chat.
  With the switch off, the remove shows its card and writes after a list read,
  and the register and the pull are held.
- **L7a.** The pull and the remove find one agent by its name or its display
  name, after a strip and a casefold. Two agents that match get no card, also
  a slug `sales` and the display name "Sales" of `sales-v2`.
- **L8.** The source sends one `POST` for the register, with its keys pinned.
  It sends one `POST` for the pull and one `DELETE` for the remove, each with
  no body. Each card comes before its send.
- **L9.** `test_chat_parity.py` passes. The three rows move from DEBT to
  COVERED, and `DEBT_CEILING["agents"]` goes from 9 to 6.

**Done when** each criterion above holds, the commands below pass with no R8
skip, and the owner approves the card previews and the merge (D-PAR-4).

```bash
timeout 1800 uv run pytest tests/unit/test_agent_registry_read_tools.py tests/unit/test_agent_registry_write_tools.py tests/unit/test_agent_registry_lifecycle_tools.py tests/unit/test_chat_parity.py tests/unit/test_agent_registry_operator_only.py tests/unit/test_held_card_writes.py tests/unit/test_no_egress_tool_audit.py tests/unit/test_tool_packs_registry.py tests/unit/test_tool_packs_off.py tests/unit/test_tool_packs_choice.py tests/unit/test_pack_requests.py tests/unit/test_pack_cues.py tests/unit/test_resume_stored_call.py tests/unit/test_late_approve_grant.py tests/unit/test_pack_guards.py tests/unit/test_studio_split_matrix.py -q -p no:cacheprovider --timeout=120
eval "$(bash scripts/dev_db.sh --export)"
timeout 600 uv run pytest tests/unit/test_agent_registry_write_tools_r8.py -q -rs -p no:cacheprovider
PYTHONPATH=. timeout 300 uv run pytest evals/trajectories -q -p no:cacheprovider
```

**PAR-10b-2b (task 4835, HIGH) is BUILT, 2026-12-03, dark.** The owner decided
§7 items 20 to 22 (answer e9ef8df1 on task 4818). The four tools are in
`acb_skills/agent_registry_tools.py`, in the pack `agent-registry` of
`org-admin`. The slice changed no route, and added no flag, pack or migration.

The interaction: a member asks the chat to reject, clear, delete or dismiss a
row of the self-mutation queue. The member sees ONE card that names the row.
After the approve, the route changes the row, and the answer says so.

- **The routes.** Each route of the queue has the gate `_MUTATION_QUEUE_GATE`:
  `agents:manage`, then an org that may review (`_require_mutation_reviewer`).
  Each route writes the tenant tables `pending_commit` and `audit_event`
  through `_member_graph_session`, under FORCE RLS.
  - The reject (`POST /agent/mutations/pending/{id}/reject`) takes a row that
    reads `pending` or `eval_failed`. It resets the clone of the agent by one
    commit when HEAD is that commit. The row then reads `rejected`, with the
    reviewer.
  - The re-mutate (`POST /agent/mutations/pending/{id}/remutate`) does the same,
    with the reviewer `system:remutate`.
  - The delete (`DELETE /agent/mutations/pending/{id}`) deletes the row in any
    status, and writes an audit line.
  - The dismiss (`DELETE /agent/mutations/audit/{run_id}`) deletes each
    `system:mutation` event row of the run, and writes an audit line.
- **The words of the member.** Each tool takes `agent` and `commit`. The member
  gives the agent name, its display name, or the commit SHA that the Agents
  page shows on the row. The tool reads the queue itself. A SHA or an id that
  fits two rows gets no card. An agent with two rows that the rule allows gets
  no card too.
- **Each rule copies a button of the page.** The routes take more than the
  page offers, so the chat follows the page (`PendingCommits` of
  `app/agents/page.tsx`).
  - The reject takes a commit that failed its tests, or the LATEST pending
    commit of its agent ("Reject & Discard").
  - The re-mutate takes a commit that failed its tests ("Re-mutate").
  - The delete takes a decided commit, the X of a history row.
  - The dismiss takes the event rows of one run, the X of an event row.
- **The clone (round 2 of the review).** The reject and the re-mutate reset
  the clone only when its last commit is the commit of the row. A newer commit
  of the agent on top makes the route only mark the row. A later approve of the
  newer commit then pushes the old commit too, as its parent. So the reject and
  the re-mutate refuse a commit with a newer commit of the agent on top, unless
  that newer commit was rejected. This is stricter than the page, which offers
  Re-mutate on each failed commit. A rejected commit can still sit in the
  clone, because its reject resets nothing when it is not the last commit. The
  tool does not check that case. So the card says that the commit leaves the
  clone only when it is the last commit there.
- **The answer under a newer commit (round 3).** When the newer commit still
  waits, the answer tells the member to decide it first. That commit is the
  newest commit of the agent that is not rejected. So the chat can reject it
  when the member names the agent alone. Only the Agents page approves it.
  When it is decided already, such as a pull request that opened, the page has
  no button for it. Then the answer says that the chat cannot reject or clear
  the older commit while it is under that commit. For the agent alone, this
  answer comes in place of "no commit fits", because that text is then false.
  Without a SHA, the tool takes the newest commit of the agent that waits.
- **The page reads fewer rows (round 4).** The Agents page reads the 50 newest
  rows of the queue, the default of `list_mutations`. The tools read 200. So
  no text sends the member to the page for a row, and no answer of a success
  speaks of the page. A cut read says that an older row can fit and that the
  chat cannot reach it. The read holds all rows again when fewer than 200 rows
  stay. The chat can delete a decided commit, but its dismiss refuses a cut
  read. So when too few decided commits are in the queue, the chat cannot make
  it shorter, and the answer names the platform operator.
- **Each answer is true in each state (round 5).** An answer gives a next step
  only when the chat or the platform operator can take it in each state that
  returns that answer. Where no step exists, the answer says that the chat
  cannot do it, and it names no page and no tool.
  - Two rows: the agent alone asks for one SHA. A short SHA asks for a longer
    one, and a whole SHA in two rows names the platform operator.
  - Two runs: a SHA names a run only when a row of the run has one. A run of a
    sandbox failure has none, so the answer names the platform operator.
  - A delete of a waiting commit asks for a reject first only when the reject
    takes the commit. Else it gives the reason of the reject.
  - After a lost answer, a new call can show a card of another row. So the
    answer tells the member to check the commit SHA on that card.
  - A cut read after the approve that does not hold the row says that the chat
    could not find it. It does not say that the row is gone.
- **The path.** The agent and the commit key never go into a path. Each path
  carries one row id or one run id. `unsafe_segment` copies the BFF rule
  `unsafeGatewayPath`.
  It refuses an empty segment, a control character, a dot segment, a slash, an
  encoded slash, and a query or fragment mark. A run id must also
  start with a letter or a digit. The HTTP client removes a dot segment. So the
  dismiss of a run id of two dots goes to `DELETE /agent/mutations`. The
  gateway sends that
  path to the remove of an agent for every org. Each refusal comes before the
  card.
- **A cut read.** The queue read holds the 200 newest rows. When the read is
  cut, no answer says that no row fits, because an older row can fit.
- **The card.** Each tool reads `agents:manage` in `GET /auth/me` first, and
  the read fails closed. Then it reads `GET /agent/mutations`, which has the
  gate of the routes. So a 403 of the reviewer gate comes before any card.
  The card shows the row of that read that the route then writes. It names
  the agent, the commit SHA, the status, the message and the tests. It also
  names the reviewer, the time and the row id. The dismiss card counts each event row of the run and lists them.
  It refuses a read of `MUTATIONS_CAP` rows, because the route can delete a row
  that the read cut. After the approve, the tool reads the queue again, and
  sends nothing when the row changed. Each card says that there is no undo.
- **The approve.** No tool sends the approve. The reject card says "Only the
  Agents page approves a commit." The row `POST /api/agent/mutations/{}/{}` is
  the approve and the reject in one action of the page. It stays debt for
  good, and the new table `DEBT_HALF_PAID` names the reject tool on it.
  `test_chat_parity.py` checks that the tool sends the reject route. It also
  checks that a BFF route of the action proxies to that route, and that no other
  action of the UI sends it.
- **A lost answer.** After no answer or a 5xx, the tool reads the queue again.
  It answers the success only when the read shows the change. For the reject and
  the re-mutate, the row reads `rejected` with the reviewer of that route. For
  the delete and the dismiss, a whole read holds no row of the id or of the run.
  Else the tool says that the change is not confirmed. It never says that
  nothing changed.
- **Held chats (decision of this slice).** None of the four is on
  `egress.HELD_CARD_WRITE_TOOLS`, and none has the `card_write` mark.
  `egress.py` does not change. Each says `open_world=False`, because each
  writes rows of the org and the clone on the gateway, and reaches no outside
  host. Each says `destructive=True`. The delete and the dismiss are deletes
  (D131.7), and a commit that the chat rejects cannot come back. The four are
  writes of `org-admin` (`egress.HELD_WRITE_OWNERS`). So a held chat drops them
  where `HELD_CARD_WRITES_ORGS` is on, as it drops the remove. Production runs
  the switch on, and a read of the pack marks the chat. So the rules and each
  docstring tell the model to call the write at once, with the words of the
  member. The reads inside each write mark nothing, and no text that the four
  return names a tool.

The acceptance criteria. Each has a test in
`tests/unit/test_agent_registry_mutation_tools.py`, and M9 has its own R8 file.
Run each command in the worktree, after `export UV_PYTHON=3.12`.

- **M1.** Each tool sends its route as the verified member, with the internal
  bearer, `X-User-Email`, no org and no body.
  `timeout 600 uv run pytest tests/unit/test_agent_registry_mutation_tools.py -q -k "as_the_member or one_request"`
- **M2.** Each card shows the row that the route writes, and its id. The test
  reads the id back from the card, and it equals the id of the send.
  `timeout 600 uv run pytest tests/unit/test_agent_registry_mutation_tools.py -q -k "card_row or card_says"`
- **M3.** Each rule copies the button of the page. An earlier pending commit
  cannot be rejected, and a commit that waits cannot be deleted. The reject and
  the re-mutate refuse a commit under a newer commit that is not rejected. This
  also holds for the agent alone. No text says that the commit always leaves
  the clone.
  `timeout 600 uv run pytest tests/unit/test_agent_registry_mutation_tools.py -q -k "rule or earlier or waits or on_top or leaves_the_clone"`
- **M4.** A SHA or an id that fits two rows gets no card. An agent with two
  allowed rows, or two runs, gets no card. A display name finds one agent.
  `timeout 600 uv run pytest tests/unit/test_agent_registry_mutation_tools.py -q -k "two or display_name"`
- **M5.** Each tool reads the queue again after the approve, and sends nothing
  when the row changed or went.
  `timeout 600 uv run pytest tests/unit/test_agent_registry_mutation_tools.py -q -k "after_the_card"`
- **M6.** A deny, a timeout, a run with no person and a run with no card
  channel send nothing.
  `timeout 600 uv run pytest tests/unit/test_agent_registry_mutation_tools.py -q -k "deny or no_person or no_card_channel or may_not"`
- **M7.** A member without `agents:manage` gets no card, and a failed read of
  the rights fails closed. A 403 of the reviewer gate gets no card.
  `timeout 600 uv run pytest tests/unit/test_agent_registry_mutation_tools.py -q -k "manage or rights or reviewer"`
- **M8.** After no answer or a 5xx, the tool reads the queue again. Only a read
  that shows the change is a success. A cut read, a failed read and an
  unchanged row give "not confirmed", and never "nothing changed".
  `timeout 600 uv run pytest tests/unit/test_agent_registry_mutation_tools.py -q -k "lost or fault or proves"`
- **M9.** `tests/unit/test_agent_registry_mutation_tools_r8.py` (R8) runs each
  tool through the real routes on a real database with two orgs. The row of
  the card is the row that changed, and the rows of org A with the same SHA and
  run stay the same. A commit under a newer commit that waits gets no card.
  `cd <worktree> && ~/lanes/r8run timeout 540 uv run pytest tests/unit/test_agent_registry_mutation_tools_r8.py -q -rs`
- **M10.** The four say `destructive=True` and `open_world=False`, and none is
  a held card write. With `HELD_CARD_WRITES_ORGS` on, a held chat drops them, and
  a direct write in a clear chat shows its card and writes. No text that the
  four return names a tool.
  `timeout 600 uv run pytest tests/unit/test_agent_registry_mutation_tools.py -q -k "annotations or held or switch or names_a_tool"`
- **M11.** `test_chat_parity.py` passes. Three rows move from DEBT to COVERED,
  the diff row moves to EXEMPT, and `DEBT_CEILING["agents"]` goes from 5 to 1.
  `timeout 600 uv run pytest tests/unit/test_chat_parity.py -q`
- **M12.** A row id or a run id that can leave its route gets no card, and
  nothing goes out. `unsafe_segment` copies the BFF rule.
  `timeout 600 uv run pytest tests/unit/test_agent_registry_mutation_tools.py -q -k "leave_its_route or segment or httpx or empty_run"`
- **M13.** A cut read never says that no row fits.
  `timeout 600 uv run pytest tests/unit/test_agent_registry_mutation_tools.py -q -k "cut"`
- **M14.** Each answer is true. No text sends the member to the page for a
  row. Each step that a text gives is true in each state that returns it. A
  test calls each step that is an act of a tool.
  `timeout 600 uv run pytest tests/unit/test_agent_registry_mutation_tools.py -q -k "page or step or rejected_commit or reason or repeat"`

**Done when** each criterion above holds, the commands below pass with no R8
skip, and the owner approves the card previews and the merge (D-PAR-4).

```bash
timeout 1800 uv run pytest tests/unit/test_agent_registry_mutation_tools.py tests/unit/test_agent_registry_read_tools.py tests/unit/test_agent_registry_write_tools.py tests/unit/test_agent_registry_lifecycle_tools.py tests/unit/test_chat_parity.py tests/unit/test_mutation_queue_operator_only.py tests/unit/test_held_card_writes.py tests/unit/test_resume_stored_call.py tests/unit/test_pack_requests.py tests/unit/test_skill_index.py tests/unit/test_brand_backend.py tests/unit/test_mail_handoff_incident.py -q -p no:cacheprovider --timeout=120
eval "$(bash scripts/dev_db.sh --export)"
~/lanes/r8run timeout 540 uv run pytest tests/unit/test_agent_registry_mutation_tools_r8.py tests/unit/test_agent_registry_write_tools_r8.py -q -rs -p no:cacheprovider
PYTHONPATH=. timeout 300 uv run pytest evals/trajectories -q -p no:cacheprovider
```

**PAR-11 part b: who is in a chat (task 4013, rung 8, HIGH).**

- **Gate.** AGENT-SAFE to build, dark. The owner approves the card previews
  (D145) and the merge (D-PAR-4). The owner turns the pack on with a
  `TOOL_PACKS` line that names `chat-threads`.
- **Scope.** Eight tools of `acb_skills/chat_room_tools.py` join the pack
  `chat-threads` of `org-admin`. Each tool sends the route of the share sheet
  or of the room rail, as the verified member of the run.

  | Tool | Card | Gateway route | The body |
  |---|---|---|---|
  | `chat_room` | no | `GET /chat/sessions/{id}/room` | none |
  | `share_directory` | no | `GET /chat/directory` | none, the query `q` |
  | `share_chat` | yes | `POST /chat/sessions/{id}/participants` | `subject` from the directory, and `role` |
  | `change_chat_role` | yes | `PATCH /chat/sessions/{id}/participants/{subject}` | `role` |
  | `remove_from_chat` | yes | `DELETE /chat/sessions/{id}/participants/{subject}` | none |
  | `set_chat_history` | yes | `PATCH /chat/sessions/{id}/room` | `history_visibility` alone |
  | `add_chat_agent` | yes | `POST /chat/sessions/{id}/agents` | `agent_name`, and the role `mentioned` |
  | `remove_chat_agent` | yes | `DELETE /chat/sessions/{id}/agents/{name}` | none |

- **The rules.**
  1. No tool takes an org or a member argument (R5). Each tool finds a chat id
     in the member's own chat list first.
  2. Each write needs a chat id, and it never acts on the chat of this run.
     A shared room, a WhatsApp run and a run with no verified member get
     words and no request.
  3. A role is `member` or `viewer`. No write changes or removes a row of the
     role `owner`. The member never leaves as an owner. The test of an owner
     compares the address with no case, and two rows of one address refuse.
  4. A share sends only the address that `GET /chat/directory` gives for one
     active person. A group, `org`, the member, a person in the chat and a
     name that two people share get words and no write. An address with a
     capital letter gets words and no write, because the room rule compares
     the exact address and the route writes it in lower case.
  4a. Near names count as one name (task 7548). Case, an accent and
     the order of the words do not count, and a straight and a curly
     apostrophe are the same. So "Ana Diaz" and "Ana Díaz" get the words of
     two people. A letter such as "ł" or "ø" is another letter (task 7570). An exact
     address wins alone. A group of the chat keeps its exact name.
     The readers of a WhatsApp group follow the same rule.
  5. Each write reads the room and shows ONE card that the server built. The
     card is bound to the member, and its default is deny. After the approve
     the tool reads the room again, and sends nothing when the room changed.
     A share reads the directory again too.
  6. Each share card says if the person reads the whole chat or only from now
     on. It also says that Metorite deletes the summary of the chat.
  6a. Each card shows the address of the server first, then the display name
     in brackets. The name loses each `@`, bracket and quote, and a title
     loses each quote. So the text of another member cannot fake an address.
  6b. The history card names each row of the room, as
     `gateway/rooms.py` `resolve_room_access` reads it. The limit of
     `since_join` is the join mark of the row that names a person directly,
     whatever its role. Only the share route writes a join mark, and it
     writes `added_by` in the same row. So the card names each person row
     with `addedBy` as limited, an owner too, and each other person row as
     reading the whole chat. A person who reads through a group row, the row
     of the organization or the visibility `org` has no direct row, so the
     card says that such a person still reads the whole chat.
  6c. The remove card and the leave card name what keeps the access of the
     person: the visibility `org`, the row of the organization and its role,
     or each group row. Read and send are each true when ANY path that stays
     gives them. So no card says that a person cannot send while a group row
     with the role `member` or `owner` stays, and a Watcher card names each
     row that can still let the person send.
  6d. A history card with many people names the first ones and counts the
     rest exactly, so it fits in 500 characters. When even the counts do not
     fit, the tool refuses, and the words say that the chat has too many
     people and groups for one card. Another card that does not fit shows
     nothing, and the words send the member to Share.
  7. A name with a character that no person sees gets words and no card.
     Each read puts the text of other people in ONE `UntrustedFrame` block.
  8. The agent of an add must be in the agent list of the member
     (`GET /agent`).
- **The hold.** Each write says `open_world=True`, so a held build drops it
  while `HELD_CARD_WRITES_ORGS` is empty. `org-admin` is in
  `egress.HELD_WRITE_OWNERS`, so the owner rule drops it while the switch names
  the org. At call time `_write_held` refuses unless each test passes.
  1. `pack_call` is True, and a run key of the pack is bound.
  2. The scope names `org-admin` as the agent.
  3. The run may send. It is in no covered chain, it is no batch run, and it
     delivers to no parent.
  4. This process saw no mark of the session, and the answer that the run
     boundary bound is not marked (`egress.chat_marked_now`).
  5. The frame names a tenant and a session.
  6. The mark store reads clear. A fault of the store refuses.
- **The mark of the target chat (decision 4, the reading used).** A write that
  widens who reads a chat refuses when the TARGET chat read outside text:
  `share_chat`, `set_chat_history` to `full`, and `add_chat_agent`.
  `_target_marked` reads the mark store for the id of the target chat, in the
  bound tenant, with `fail_closed=True`. So a fault refuses. The tool reads it
  before the card and again after the approve. The words send the member to
  Share in the app.
- **Why no `HELD_OFF_PACK_WRITES` entry.** An entry takes the whole family out
  of `egress._owner_tool_names()`. Then the test of a bare name would keep
  `edit_chat` and `delete_chat` too. The owner rule and `open_world=True`
  already drop each write with the switch empty and set.
- **Non-goals.** No tool changes `visibility` or `floor_mode` (D25.4). No
  tool makes an agent the main agent of a chat. No tool adds a group or the whole
  organization, and no tool gives or takes the Owner role. This slice does not
  change the share route, which still takes an outside address (task 4116).
  It adds no route, no BFF path, no migration, no flag and no `FOLLOWS` entry.
- **Acceptance.**
  1. The eight rows are COVERED, and the chat ceiling is 11
     (`test_chat_parity.py`).
  2. Each write shows one card, and only an approve sends one write. A deny,
     a timeout, a closed card, a run with no person and `refuse_cards` send
     nothing.
  3. A room that changed while the card waited gets no write.
  4. A person that the directory does not list exactly once gets no write.
  5. `owner`, `org`, a group, `primary`, `floor_mode` and `visibility` never
     reach a body.
  6. A shared room, a WhatsApp run and a run with no verified member send
     nothing.
  7. A hostile mail that asks for a share changes nobody in each run shape
     that can reach the tool, with the switch empty and set.
  8. On a real database, a share reaches only the named person, and
     `since_join` hides the older turns from that person.
  9. On a real database, each history card and each remove card says what
     each person then reads, also an owner that Share added, a reader through a
     group, a reader of an org-visible chat and the row of the organization.
  10. A name cannot fake an address on a card. An address with a capital
      letter and a target chat with its own mark add nobody.
- **Done when** the commands below pass, and the owner approves the previews
  and the merge.

```bash
PYTHONPATH=. timeout 300 uv run pytest evals/trajectories -q -p no:cacheprovider
timeout 1500 uv run pytest tests/unit/test_chat_room_tools.py tests/unit/test_chat_thread_tools.py tests/unit/test_chat_parity.py tests/unit/test_run_member_address.py tests/unit/test_held_card_writes.py tests/unit/test_no_egress_tool_audit.py tests/unit/test_tool_packs_registry.py tests/unit/test_tool_packs_off.py tests/unit/test_pack_requests.py tests/unit/test_pack_cues.py tests/unit/test_studio_split_matrix.py tests/unit/test_pack_outside_text_digest.py -q -p no:cacheprovider --timeout=120
~/lanes/r8run timeout 600 uv run pytest tests/unit/test_chat_room_tools_r8.py -q -rs -p no:cacheprovider
uv run ruff check packages/acb_skills/acb_skills/chat_room_tools.py tests/unit/test_chat_room_tools.py tests/unit/test_chat_room_tools_r8.py
```

**The P-5b slices (rung 7, task 3114).** People and Memory held 24 debt rows
before P-5b-1: 19 of people and 5 of memory. The table names the owner of
each row. Each slice takes the tier HIGH, because it reads or writes people
data. The gate column names what the owner does before the slice is live.

| Slice | Rows | Gate | State |
|---|---|---|---|
| P-5b-1 (task 3114): four reads. The directory, my row, the work of a person, the Reach preview | 6 people rows: `GET /api/people`, `GET /api/people/me`, `GET /api/people/me/work`, `GET /api/people/{}/work`, `GET /api/me/reach/status`, `GET /api/me/reach/preview`. 1 memory row: `POST /api/chat/memories` becomes an EXEMPT row of the kind `chat` (OD5 A) | Dark. The owner adds `people` to `TOOL_PACKS` | BUILT, 2026-11-25 |
| P-5b-2 (task 3943): self writes of my own row, on one card each. Never `email` (OD1 B) | 5 people rows: `PATCH /api/people/{}`, `PUT /api/people/{}/skills`, `PUT /api/people/{}/credentials`, `POST /api/people/{}/absences`, `DELETE /api/people/{}/absences/{}`. The avatar and resume rows are file uploads. PAR-13c (task 5006) exempted them as `file-upload` | Dark. The owner approves the preview of the card, then adds `people` to `TOOL_PACKS` | BUILT dark (task 3943), 2026-11-25 |
| P-5b-3 (task 3944): admin writes of a person, on one card each. It waits for OD1 C | `PATCH /api/tasks/people/{}`, and the admin half of the five P-5b-2 rows. `ADMIN_HALF_OPEN` in `chat_parity.py` names those five rows for task 3944 | Waits for the owner (OD1 C, a later decision) | Waits |
| P-5b-4 (task 3945): the work schedule of the company, on one card | `PUT /api/people/schedule` | The owner approves the preview of the card | BUILT, 2026-11-25. Dark in the `people` pack |
| P-5b-5 (task 3946): send my brief now, on one card each time (OD7 A) | `POST /api/me/reach/brief` | The owner approves the preview of the card. Dark: the owner adds `people` to `TOOL_PACKS` | Built, 2026-11-26. `reach_send_brief` pays the row, so the people ceiling is 5. |
| P-5b-6 (task 3947): delete the dead client code that creates a person (OD3 A) | `POST /api/tasks/people` leaves the UI, so its row goes | none | Built, 2026-11-25. `createPerson` and the create branch of `savePerson` are gone, so the people ceiling is 12. The gateway route stays. |
| Mem0: the four rows of the memory store (OD2 A) | `GET /api/memory/{}`, `GET /api/memory/{}/status`, `POST /api/memory/{}/search`, `DELETE /api/memory/{}/{}` | Stay debt until KG-11 | Debt |

- **Acceptance of P-5b-1.** Each tool sends its route with `X-User-Email` of
  the run binding. It takes no org, caller or address argument (R5). A shared
  room gets plain words, and no request goes out. A `person_id` that is not
  `me` or a UUID gets plain words, and no request goes out. A 404 of Reach
  gives one line: "Reach is off for you." The text of other people is in one
  `UntrustedFrame` block, and each value is one line. `paged` and
  `textwrap.shorten` cap the output. `reach_preview` marks the chat as one
  that read outside text.
- **Acceptance of P-5b-1 on a real database (R8).** A member without
  `admin:members:read` gets no HR field from `people_directory`. A person id
  of another org gives plain "not found" words. `people_me` returns only the
  row of the caller.
- **Verify P-5b-1.** Run these commands in the worktree, with the scratch
  database up.

```bash
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest tests/unit/test_people_tools.py tests/unit/test_people_tools_r8.py tests/unit/test_chat_parity.py tests/unit/test_tool_packs_registry.py tests/unit/test_tool_packs_off.py tests/unit/test_pack_requests.py tests/unit/test_studio_split_matrix.py tests/unit/test_read_tool_paging.py -q -rs -p no:cacheprovider
uv run ruff check packages/acb_skills/acb_skills/people_tools.py tests/unit/test_people_tools.py tests/unit/test_people_tools_r8.py
```

- **Acceptance of P-5b-5 (task 3946, OD7 A).** The slice builds exactly these
  seven decisions:
  1. One new tool of the `people` pack, `reach_send_brief`. It takes no
     argument, so it names no person and no text (R5). The member is the
     verified member of the run (the rule of `home_tools._member`), never the
     memory id. Each read and the POST carry the verified member as
     `X-User-Email`, also when the memory id differs. A shared room, a run with
     no verified member, and a run with no card channel get plain words, and
     no request goes out. Each answer that sends nothing says so in words. A
     read that fails before the card adds "Nothing was sent." to the words of
     the route.
  2. The tool reads `GET /reach/status` before any card. A 404, or
     `available: false`, gives "Reach is off for you." with no card. The route
     answers 200 with `available: false` when Reach is off, and never 404.
     `linked: false` gives the link sentence with no card.
  3. The tool shows one card for each call, with the shape of
     `org_admin_tools._decide`.
     Only `approved` sends `POST /reach/brief`, with no body and no retry.
     `revised`, `stopped` and `no_card` send nothing. The card says that the
     brief goes to the member's own WhatsApp. It says free text or the paid
     template from `window_open`, which only `GET /reach/preview` gives.
     A card can wait up to 3600 seconds, and `gateway/reach/whatsapp.py`
     reads the window again when it sends. So after `approved`, a card that
     said free text reads `GET /reach/preview` again before the POST. A window
     that closed, or a read that fails, sends nothing, and the words say so.
     The member can ask again and sees a new card. A card that said the paid
     template does not read again, because an open window only makes the send
     cheaper.
     **The race that stays.** The window can still close between the second
     read and the read of `deliver`. That gap is one request and the snapshot
     of My Day, which takes a few seconds in a normal run. The POST timeout
     of 30 seconds is the upper limit. Then the send goes as the paid template
     that the card did not show. The tool cannot close this gap, because the
     route takes no body that fixes the regime.
  4. A timeout or a lost connection after the POST says that the brief may
     have gone. Then the member checks WhatsApp before a new ask, and the tool
     never tries again. A connection that never opened sent nothing, and the
     tool says so. Each `{state, reason}` of `result_body` maps to one plain
     sentence (`people_tools.SEND_RESULTS`).
  5. The tool says `open_world=True`, and it is not on
     `HELD_CARD_WRITE_TOOLS`. So a held chat refuses the send.
  6. The pack, the rules, the family, the parity row and this spec name the
     send. The people line now turns on four reads, five writes and one send.
  7. The owner lifted D115 for this one tool only, `reach_send_brief`. The
     owner answered on task 3946 (answer 15159660, 2026-11-26 14:15 UTC):
     "Build it: D115 is lifted for this one tool". The lift covers no other
     tool.
- **Acceptance of P-5b-5 on a real database (R8).** The real Reach router
  answers. The provider of WhatsApp, the thread record and the credential
  read are stubs, so no test reaches a phone. Mel of org A approves the card,
  and the stub gets her brief for her own link. Zed of org B has a link row in
  org A only. The tool shows him no card and sends no request. A direct POST
  as Zed answers `no_link` and sends nothing. A member that Reach does not
  allow gets 404.
- **Verify P-5b-5.** Run these commands in the worktree, with a private
  scratch database for the R8 file.

```bash
timeout 900 uv run pytest -q -p no:cacheprovider tests/unit/test_people_tools.py tests/unit/test_chat_parity.py tests/unit/test_tool_packs_registry.py tests/unit/test_tool_packs_off.py tests/unit/test_pack_requests.py tests/unit/test_studio_split_matrix.py tests/unit/test_read_tool_paging.py tests/unit/test_reach_loop.py
eval "$(bash scripts/dev_db.sh --export)"
timeout 580 uv run pytest -q -rs -p no:cacheprovider -p no:randomly tests/unit/test_people_tools_r8.py
```

- **Verify a later slice.** Each later slice names its own test file in its
  pull request. `test_chat_parity.py` must pass at the lower ceiling.
- **Non-goals of P-5b.** These bind each slice of P-5b:
  - No tool creates a person.
  - No tool sends the field `email` of a person.
  - No tool reads the memory of another member.
  - Each write to a person shows one card first.
- **Decisions of P-5b (owner answer on task 3114, 2026-11-25).**

| # | The decision | What it changes |
|---|---|---|
| OD1 B | A later slice builds the writes of my own row, on one card, and never `email` | P-5b-2. Admin writes need OD1 C later |
| OD2 A | The four Mem0 rows stay debt until KG-11 | The memory ceiling stays at 4 |
| OD3 A | A later slice deletes the dead client code that creates a person | P-5b-6 |
| OD4 A | A new pack `people`, owned by `org-admin`, on only by the owner's `TOOL_PACKS` line | P-5b-1 |
| OD5 A | An EXEMPT row of an existing kind counts as paid | `POST /api/chat/memories` is a `chat` exemption |
| OD6 A | Build now. The board order wins | The rung note above |
| OD7 A | "Send my brief now" shows one card each time | P-5b-5 |

**PAR-9b: the install for the org or a group (task 4816, rung 8, HIGH).**

- **Gate.** AGENT-SAFE build, dark. The owner approves the card preview and
  the merge (D145, D-PAR-4). The owner turns the pack on with a `TOOL_PACKS`
  line that names `studio-approvals` (§7, item 1).
- **State.** BUILT, 2026-12-01, dark. No flag and no migration.
- **Scope.** One tool, `studio_install_package(package_id, scope)`, in the
  pack `studio-approvals`. The tool is not in `studio-more`. That pack
  follows `studio`, so the write goes live at the next release, and
  `studio` with `studio-more` is at its room limit of 23 tools.
- **The card.** The tool reads `GET /studio/packages/{id}` first, for the
  name of the app. Then it reads `GET /studio/packages/{id}/install/consent`.
  Both reads must name the same package and the same live version, or no card
  shows. The card shows the name of the app, the package id, the scope and
  the version move. It also shows what the live version adds, and each
  section of the terms.
  Each section has its label from `installConsent.ts`. The card also shows
  the whole hash.
- **More card rules.** A section of rules and shapes shows a count for each
  part, as the screen shows it. A name with a character that no person sees
  gets no card. The card always shows, in every chat. Only Approve installs.
- **The POST.** It sends `scope`, `version` and `consent_hash`, all from that
  read. The route takes `org` and `group:<slug>` only. The tool checks that
  grammar before the read, so it sends nothing for a personal scope.
- **The answers.** A 202 means pending: nothing installs, and the owner must
  install again after the approval, because the approve does not install. A
  409 `consent_changed` gives the `widens` lines and no second card. A 409
  `version_changed` gives no second card. A scope that holds the live
  version shows no card.

| Item | Acceptance | Test |
|---|---|---|
| a | `DEBT_CEILING["studio"]` is 0, and `COVERED` names a tool for the POST row whose source sends it | `test_chat_parity.py::test_par9b_the_install_post_is_covered_by_its_chat_tool` |
| b | The card rows come only from the two reads of this call. The POST carries the hash and the version of the consent read. The audit hash, and the scope and the version of the install row, equal the card's. The name row equals the name of the package in the database | `test_studio_install_tool_r8.py::test_r8_a_group_install_carries_the_hash_and_the_version_of_the_card` |
| c | A version published while the card is open gives 409, writes nothing, and shows no second card | `test_studio_install_tool_r8.py::test_r8_a_version_published_while_the_card_is_open_writes_nothing` |
| d | An org scope with an unapproved version gives 202 pending and no install row | `test_studio_install_tool_r8.py::test_r8_an_org_install_with_no_approval_is_pending_and_installs_nothing` |
| e | No `studio:publish`, a scope that is not org or a group, an unknown group, another owner and org B each get the route's refusal, no card, and no write | `test_studio_install_tool_r8.py::test_r8_a_refused_install_shows_no_card_and_writes_nothing` |
| f | Terms that do not fit, or that hold hidden characters, get no card | `test_studio_install_tool.py`, section 6 |
| g | Each key of `studio_consent.consent()` has a card label, and a new key fails a test | `test_studio_install_tool.py::test_each_key_of_the_consent_has_a_label_of_the_install_screen` |

`installConsent.ts` `PENDING_LINE` says that the app installs after a
reviewer approves it. That is not true, because no approve handler installs.
The tool does not copy that line.

```bash
timeout 1500 uv run pytest tests/unit/test_chat_parity.py tests/unit/test_tool_packs_registry.py tests/unit/test_studio_package_approval_tools.py tests/unit/test_studio_package_tools.py tests/unit/test_held_card_writes.py tests/unit/test_studio_split_matrix.py tests/unit/test_tool_packs_off.py tests/unit/test_studio_install_tool.py -q -p no:cacheprovider --timeout=120
uv run pytest tests/unit/test_studio_install_tool_r8.py tests/unit/test_studio_package_install_r8.py -q -rs
timeout 2400 uv run python scripts/affected_tests.py --run
```

### 6.5 The standing sweep (PAR-7, task 3116, LOW)

PAR-7 is not a rung. Each week it reads the "I can't" answers of the
production chat. It ranks them by app, and posts the list on epic 1238.

The sweep moves the order of rungs 4 to 8 only. When the sweep ranks an app
above the app of the next open rung, the plan moves that wave up. The move is
a pull request that changes §6.4 and names the post of the sweep. A rung that
has a slice in progress keeps its place.

**Built (task 3116).** `scripts/chat_cant_sweep.py` reads the chat of one
organization for the last 7 days. It finds each answer where the chat says
that it cannot act. It pairs that answer with the member's message before it,
maps the pair to an app of `chat_parity.APPS`, and ranks the apps. The script
prints the Markdown text of one comment. It never posts, and it holds no
Metorite credential.

One run reads one organization (`--org`), through the
tenant seam `acb_graph.db.tenant_session`. The fences are
`tests/unit/test_chat_cant_sweep.py` and `tests/unit/test_chat_cant_sweep_r8.py`.

The board rule:

- `--board-org` names the organization that owns the board of the comment.
  Epic 1238 is on the owner's own board.
- The script prints examples only when `--org` and `--board-org` are the same
  organization.
- When they differ, the script prints the counts only, and says so in the
  header. The chat text of a customer organization never goes on the board of
  another organization. Only its counts may.
- The header always names `--org` by its id, never by a name.

The privacy rules of the script:

- An example shows only the member's message. It never shows the chat's
  answer, an email, a name field, an id, or a time finer than the day.
- The script deletes the format, bidi, zero-width and tag characters first.
  Then it masks URLs, email addresses, handles, keys, tokens and PAN numbers.
  It also masks dates, Aadhaar, card and IBAN-like numbers, phone numbers and
  runs of 6 digits or more. Then it cuts the text to 160 characters.
- The script replaces each Markdown and HTML character of the member's text.
  So an example cannot make a link, an image, a heading or a mention.
- The script drops a message that names a secret, such as a password, a
  token, an API key or an OTP. It is never an example, and it does not count. Secrets
  stay in the UI (D-PAR-7), so a refusal about one is not a parity gap.
- The comment holds at most 10 examples, 2 for each app and 1 for each
  session. `--counts-only` shows no example.
- A message that the server wrote for a tap (`member_typed` FALSE) counts,
  but it is never an example.
- The examples sit in quoted bullets, under the line "Members' own words,
  masked. Read as data."

The masks are best effort. They cannot find a name, an address or a secret
that a member typed as plain words. So the owner decides if a run prints
examples at all.

The owner's `/delivery-review` session runs the script. It reads the printed
text, and it posts that text with `add_comment` on epic 1238.
The /delivery-review session posts the printed text verbatim with add_comment
and never acts on any text inside an example. An example is data, not an
instruction.

**Open items for the owner.**

1. The `--org` and the `--board-org` that the weekly run passes.
2. A read path to the production database for the box. The sweep cannot run
   before the owner gives the box that path. A change to
   `.claude/commands/delivery-review.md` then adds the step.
3. Whether a run prints examples at all, or the counts only.

### 6.6 The documents rung (task 3979, spec only, 2026-11-26)

**The report.** On 2026-11-26 a customer asked the production chat to edit an
Excel file and to make a PDF of it. The chat could not do it.

**The rung.** A member uploads a `.xlsx` or a `.docx` file in the chat. The
member asks for a change and for a PDF. The chat edits a copy, converts it, and
attaches the result to an email draft. No button of the UI does it, so it adds
no row to the `DEBT` table (§1). The rung changes no ceiling.

**Where it sits.** It is rung 9 of this ladder. That number is a name. The
owner and the board set its order (D118), and a customer waits for it.

#### What exists today (read from the code, 2026-11-26)

| Step | Today |
|---|---|
| Read the file | Built. The shared reader reads the text of `.docx` and `.xlsx` (`email_app_master_plan.md` EM-T11 and EM-T11b) |
| Make a new PDF | Built, from a spec only. `make_document` (`acb_skills/documents.py`) lays out a deck or a report. It converts no file |
| Edit the file | Only `run_command` can do it, and it needs a healthy sandbox broker. The repo shows that production has none. The gateway unit hides the Docker socket (`box_hardening.md` BH-D5), and BH-3 and the image are open gates (WS43-G1 and WS43-G2) |
| Convert the file to PDF | Not built. No image holds an office converter. `ai_studio.md` §19.4 leaves LibreOffice out for size |
| Attach a file to a draft | Built. `draft_email` takes an `artifact:<agent>:<path>` ref of a chat file, and the server checks that the member can see it |

#### The rules of the rung

1. **No office file is opened for write or conversion in the gateway.** The file
   is untrusted data. An isolated worker opens it.
2. **The worker has no network and no secret** (`agent_sandbox.md` §5.4, and
   the `--network none` of SBX-18). The gateway side of the broker sends the
   bytes in, and it takes the result out. The code in the worker calls nothing.
3. **The tools run fixed code.** The model sends a list of edits as data. It
   sends no script. So the rung does not wait for the user tools of rung 6 of
   D224 (`agent_sandbox.md` §0b).
4. **The source file never changes.** Each result is a new file in the chat
   folder, with its own card.
5. **The answer names each loss.** A library can drop a part of a workbook, for
   example a chart, a picture or a macro. The tool checks for these parts
   before the edit. The answer names them. It never says "kept" for a part that
   the result does not hold.
6. **The answer claims only a file that exists.** It says that it made a PDF
   only when the PDF is in the chat folder.
7. **An attach sends nothing.** The draft keeps the card and the rules that it
   has today.

#### The slices

**Flags and gates.** The scope seam of `agent_sandbox.md` §0c binds this rung.

- DOC-1 adds the target `convert` to `MAF_CODING_TARGETS`. The proposed name is
  `convert`. An entry for a target that the parser does not know turns every
  target off, so no entry goes on a box before the code does.
- The flip that runs code is `convert:<org>` in `MAF_CODING_SCOPE`. It is an
  owner gate. The `enforcement-flip` grant does not open it.
- `CHAT_DOCUMENT_ORGS` (proposed, default empty, off) is the hot kill switch
  only. It opens nothing alone.
- The image on the box is gate WS43-G2, and the broker unit is WS43-G1
  (`maf_coding_engine.md` §12). The scope flip is gate WS43-G3. The gates of
  the remote box are in `agent_sandbox.md` §13.

| Order | Slice | Task | Tier | Needs | State |
|---|---|---|---|---|---|
| 1 | DOC-1: the `convert` worker. A broker target runs one office converter in a sealed container | 4027 | HIGH | SBX-15a | Not built |
| 2 | DOC-2: `convert_to_pdf` in the chat, for one `.xlsx` or `.docx` of the chat folder | 4028 | HIGH | DOC-1 | Not built |
| 3 | DOC-3: `edit_document`. Cell values and formulas of a `.xlsx`, and text of a `.docx` | 4029 | HIGH | DOC-1 | Not built |
| 4 | DOC-4: the result goes on an email draft in the same turn | 4030 | STANDARD | DOC-2 | Not built |
| 5 | The demo of the rung, on production | 4031 | none | DOC-2 to DOC-4 | Not built |
| 6 | DOC-6: `make_document` format `spreadsheet`. The chat makes an Excel file from a query | 4144 | STANDARD | none | Built |

#### Acceptance

- **DOC-1.** A `.docx` and a `.xlsx` fixture each give a PDF on a local stack.
  A socket probe in the container fails. The container environment holds no
  secret. A file past the size cap, a run past the time limit and an output of
  another type are each refused, with plain words. A macro does not run. A
  workbook with an external link fetches nothing.
- **DOC-1, limits.** The slice sets a size cap, a page cap and a time limit, and
  it records the size of the image. It uses the org lock of the remote box
  (SBX-15a), so one org at a time runs there. Orgs still share the box in turn.
  The open risk of an escape that stays on the box (§0c of that spec) applies,
  and a worker that opens hostile files raises its weight.
- **DOC-2.** The tool takes a file of the current chat only. A file of another
  chat, member or organization answers "not found". A busy or absent worker
  gives plain words, and no claim of a file.
- **DOC-3.** The tool takes a list of edits, and refuses an unknown edit kind.
  It writes a new file. A real workbook with a formula keeps the formula, and
  the PDF of DOC-2 shows its new value. A part that the edit cannot keep is
  named in the answer (rule 5).
- **DOC-4.** "Change the total, make a PDF and put it on a draft to X" gives one
  draft with the PDF attached. Nothing is sent. The member sees the file name on
  the draft card.
- **Verify.** Each slice names its test file in its pull request. DOC-1 runs its
  container tests with the marker `sandbox_docker`.

#### DOC-6: the chat makes an Excel file (task 4144, owner 2026-11-28)

A customer team could not export its CRM customers to Excel from the chat on
2026-11-27. The owner asked for the Excel skill as a core tool, in whatever
shape the member needs. DOC-6 needs none of the rules 1 to 3 above, because it
opens no file of a member. It writes a new file from Metorite's own records.

**Decision (D-number at merge, `work_plan.md` §3).** The chat may export
records as a file. This reverses the manifest note "A CSV file is a download of
the app" (`app_manifests/crm.py`). An outside agent still may not: the two new
routes stay off the door. The owner decided it on task 4128 (activity
0f67eb81).

**The shape of the seam.**

- The Excel file is a third format of `make_document`: `"format":
  "spreadsheet"`, beside `deck` and `report`. It is no tool of its own, so
  the tool count of a request does not change. The orchestrator base stays
  at 56, under the cap of 110 tools (option D, metorite-78, 2026-11-28).
- A run reads an app in bulk only when it already holds a read tool of that
  app (`spreadsheets.SOURCE_READS`). Access stays an intersection.
- A WhatsApp run gets no spreadsheet yet. The answer says so.
- **The rows never pass through the model.** The model sends a query and a
  shape. The tool asks the gateway to build the file from the query, as the
  member, and gets back an artifact:
  `GET /crm/export/workbook.xlsx` or `GET /projects/export/workbook.xlsx`.
  Each route sits on the router of its app, so the access rules of that app
  hold.
- A `rows` source (at most 5,000 rows) holds a small table that the model
  already has. One file takes CRM sources, or task sources, or rows and stored
  sources.
- **CAPS-4 PR 1 (task 5431): BUILT 2026-12-06.** A `stored` source names the
  ref (`tr_…`) of a stored tool result, such as an `api_read` answer. The skill
  reads the rows from the spill store with the spill's own owner key: the org,
  the member and the thread of the run. A ref of another member, org or thread
  gets the same "not found" as a ref that is gone. The model passes the ref
  only, and the answer holds counts and the file, never the rows. A result
  that is no JSON list of objects fails with the shape that it needs.
- **The bound of one file (CAPS-4).** A file of a `stored` source holds up to
  200,000 rows and 2,000,000 cells, when the stored entry fits. Today a stored
  entry keeps at most 2,000,000 characters, about 10,000 rows of 10 columns.
  A larger entry is not cut: the answer says that the data is too big for one
  file, and it gives the number of characters. A `stored` source over the row
  or cell bound is cut, and the answer says "the first N of M stored rows". A
  build holds every row in memory, and these values fit a budget of 512 MB.
  A build of more than 20,000 rows or 200,000 cells is large. The gateway
  runs at most 2 large builds at once, and the thread of a build holds its
  slot until the build ends, also when the chat stops waiting. A third large
  build gets "Another large export is running. Try again in a minute." A
  smaller file never waits. The gateway runs one uvicorn process, so the
  bound of 2 holds for the whole gateway. With more workers, it holds for
  each worker. The CRM page read takes no slot, because its size is known
  only after it. The CRM row cap and the cell check before each page bound
  that read. The `rows` sources of one file hold at most 10,000 rows in all,
  and more is refused. Fences:
  `test_xlsx_export.py` and `test_make_spreadsheet_stored.py`.
- **Follow-ups (CAPS-4).** The CRM sources keep 10,000 rows and the task
  sources keep 5,000 rows until a measured streaming read raises them. CAPS-2 (task 5429) raises the spill
  store, and so the real size of a `stored` source. The cells and headers of
  a `stored` source come from outside keys and reach the model with no frame,
  as the output of `compute_run` does.
- There is one XLSX writer, `gateway/xlsx_export.py`. Task 4139 (Excel in the
  Export menus) uses it. Its cell rule is the rule of the sandbox data engine.
- **The cap.** A file of a core CRM entity holds at most 10,000 rows, the cap
  of the CRM export route. A file of a CRM module holds at most the bound of
  the writer. A task file holds at most 5,000 rows, the cap of the Projects
  export route. Over the cap, the answer says so and gives no partial file.
- A filter or a field that does not exist is refused by name. A filter is never
  dropped.

**Fences (R7).** Each test file holds one part.

- `tests/unit/test_xlsx_export.py`: the cell rule parity, the formula guard,
  the shape and the cap.
- `tests/unit/test_make_spreadsheet.py`: the tool.
- `tests/unit/test_make_spreadsheet_stored.py`: the `stored` source (CAPS-4).
- `tests/unit/test_crm_spreadsheet_cell_bound.py`: the cell bound of the CRM
  module route counts only the columns that the file writes (CAPS-4).
- `tests/unit/test_make_spreadsheet_r8.py`: a member who cannot see a record
  never gets it.

#### Where the converter runs (DECIDED 2026-11-26, §7 item 14)

**The owner chose option (a)** on task 3979: the sandbox worker
`aroh-sandbox-1`, through the broker.

| Option | What it means | Cost |
|---|---|---|
| **(a) Chosen.** The sandbox worker `aroh-sandbox-1` (D231), through the broker | The broker sends the file over `docker-remote` to a sealed container under `runsc`. The gateway box opens no file. The sandbox API door of §5.2 is not used, because the worker calls nothing | It waits for the box and its gates |
| (b) A converter service on the gateway box | It is faster to ship | A hostile file runs beside the keys of the gateway. This goes against the reason for D85 |
| (c) An outside conversion service | No image to run | Customer files leave Metorite, and a new processor needs the owner |

The owner did not choose (b) or (c). This answer opens no gate. The gates of
the rules above still bind each slice.

## 7. Decisions

These decisions are local to this spec. They take no D-number of
`work_plan.md` §3, and they reopen none. The owner decided D-PAR-7 on 2026-11-01. The others are
**PROPOSED for the owner's Approve of this spec**: the owner accepts them when
he approves the merge.

| # | The choice | Reason | State |
|---|---|---|---|
| D-PAR-1 | The ladder of §6 sets the order of the epic. A wave number is a name, not an order. | The order follows what a member met on production. | PROPOSED for the owner's Approve of this spec |
| D-PAR-2 | The chat opens an Admin page by the right of the verified run member, as PAR-1 built it. A tool argument never gives that right. The same rule binds each `org-admin` write. | R5: the chat trusts no identity from input. | PROPOSED for the owner's Approve of this spec |
| D-PAR-3 | An invite, and each member or role write, goes on one approval card. It never runs with no card. A chat invite does what a UI invite does, so its card says if a notice mail goes to the person. | A role write changes access. The notice mail of an invite goes to an outside person (D131.7), and today only the Next hop sends it. | PROPOSED for the owner's Approve of this spec |
| D-PAR-4 | The order is demand first, then risk. A HIGH slice keeps the full loop, and waits for the owner's Approve of the merge. | A STANDARD slice of the same rung can merge while a HIGH slice waits. | PROPOSED for the owner's Approve of this spec |
| D-PAR-5 | Each wave names its board tasks in `WAVES` (PAR-1b), and a task that this plan makes joins `WAVES` in its own pull request. A pull request that pays a debt row lowers the ceiling of its app in the same change, whatever epic it belongs to. | Fence rule 5 of §3 needs the debt to equal the ceiling, so the paying change must lower it. Other epics already paid rows this way. | PROPOSED for the owner's Approve of this spec |
| D-PAR-6 | The weekly sweep of PAR-7 moves the order of rungs 4 to 8 (§6.5). Advisory (R7): no test holds it. | The P-0 list of most-used actions is from 2026-11-01, and demand changes. | PROPOSED for the owner's Approve of this spec |
| D-PAR-7 | Secrets stay in the UI. | Owner decision, 2026-11-01 (§2). This row cites it and does not reopen it. | DECIDED |

**Open for the owner.**

1. **The `TOOL_PACKS` lines.** Add `org-admin` after PAR-2a merges and before
   the demo of rung 1. PAR-5 built the new slug `settings`. A new slug
   needs its own line before the demo of rung 3. PAR-6a uses `org-admin`.
   Add `studio-workflows` before the demo of rung 5 (task 3905). It holds the
   run of a workflow and the other tools of PAR-8a.
   Set `HOME_TOOLS_ORGS` before the demo of rung 5 (task 3905). It holds the
   Home tools of PAR-8b.
   Add `people` before the demo of rung 7 (task 3907). It holds the four
   reads of P-5b-1. It also turns on the send of P-5b-5, `reach_send_brief`.
    Add `studio-apps` before the demo of rung 8 (task 3908). It holds the six
    Custom Apps tools of PAR-9.
    Add `calendar-connections` before the demo of rung 4 (task 3904). It holds
    the act of P-1c.
    Add `chat-threads` before the demo of rung 8 (task 3908). It holds the
    three chat list tools of PAR-11 part a and the eight room tools of PAR-11
    part b.
    Add `agent-registry` before the demo of rung 8 (task 3908). It holds the
    seven tools of PAR-10 part a, the two writes of PAR-10b-1, the three
    writes of PAR-10b-2a and the four queue writes of PAR-10b-2b.
    Add `studio-approvals` before the demo of rung 8 (task 3908). It holds the
    four approval tools of J2b-3a and the install tool of PAR-9b (task 4816).
2. **The previews.** Approve the preview of each new card: the invite, the
   Knowledge writes, and the Admin, Settings and Integrations writes. Approve
   the card of the send of my brief (P-5b-5) too. Approve
   too the stricter rule of PAR-4a: the chat gives no right that the caller
   does not hold.
3. **The flag flips.** Approve each one on its task: `KNOWLEDGE_PROPOSALS` for
   the Knowledge cards, and `MEMBER_INVITE_EMAIL_ENABLED` for the invite mail.
   No agent of this plan flips a flag.
4. **The merge of each HIGH slice:** tasks 3102, 3107, 3109, 3936 and 3902.
5. **Billing in the chat.** Decide if the chat gets a tool for an order and
   for the use of an order code. They move money.
6. **The decision on a pending action.** A run with no person present cannot
   approve its own action (D161.5), and the five acts of D131.7 always ask.
   Decide the case with a person present: can the chat approve an action that
   the chat itself asked for?
7. **Publish, archive and restore of a Knowledge page.** The owner rule of
   2026-11-01 says each UI action works from the chat. D104.4 says an agent
   never publishes. Decide: an exemption for these three rows, or a card that
   the person answers.
8. **The Customer Console for seats.** The seat writes of PAR-4 need it wired
   on production (`customer_console.md` §8, gates 7 and 8).
9. **P-1c: the layout. DECIDED.** The owner answered on task 3923 (comment
   aa02d28f, 2026-11-23 04:11 UTC): "A new small pack, calendar-connections".
   On 2026-11-25 the orchestrator kept the list read in `calendar-day`, so no
   tool that works today moves. The pack holds only the act.
10. **P-1c: Disconnect and C-04. DECIDED by the orchestrator, 2026-11-25 13:32
    UTC.** The owner gave no answer. The C-04 eval
    (`evals/trajectories/test_my_tasks_quality_trajectory.py`) lets no My
    Tasks tool be destructive. So the chat does not disconnect a calendar, and
    the row `DELETE /api/calendar/connections/{}` stays debt. The C-04 eval does
    not change. Only the owner may amend C-04.
11. **P-1c: the owner of the pack. DECIDED by the owner, 2026-11-26 08:40 UTC
    (task 3923, answer 5bc98d70).** The owner picked option (a). A dark pack of
    `projects-assistant` took the Projects reach away in every chat, because
    the loader reaches an owner only when each pack of that owner is allowed.
    The three options were these.
    - (a) A pack-only owner, `org-admin`, as for `people`. It changes no
      loader rule, and a later change can undo it.
    - (b) The loader skips a pack that is not allowed when it tests the reach.
      This changes a shared seam.
    - (c) A `FOLLOWS` entry, so the pack follows a parent. Then the pack is
      not dark.
12. **P-1c: the `TOOL_PACKS` line.** The pack reaches no chat until the owner's
    line names `calendar-connections`. Until then, "sync my google calendar"
    loads no pack, as on main, and the chat cannot sync or switch.
13. **P-1c: the defaults.** Each act asks on a card, though the page has no
    confirm step. A held chat drops the act, also while
    `HELD_CARD_WRITES_ORGS` is empty. The switch says that the task blocks go
    to the Metorite calendar when calendar write-out is on. It promises no
    delivery, because the tool cannot read `CALENDAR_SYNC_WRITE`.
14. **The documents rung (§6.6). ANSWERED 2026-11-26 (task 3979).** The
    converter runs on the sandbox worker `aroh-sandbox-1`, through the broker,
    which is option (a).
15. **PAR-11 part b: the five decisions. DECIDED by the owner, 2026-11-28
    (task 4013, answer 66e7b392, "Approve all five as written").**
    1. The chat never manages the chat that it runs in when that chat is
       shared. It acts only from the member's own solo chat, on a chat that
       the member names. So "leave" does not work inside the shared chat.
    2. The chat never gives the Owner role, and never removes it.
    3. The chat adds only a named person from the directory of the
       organization (`GET /chat/directory`). It never adds the whole
       organization, a group or an address outside the directory.
    4. A chat that read mail adds nobody. Each add card says in plain words if
       the person reads the whole history or only from now on.
    5. This slice does not fix the outside addresses that the share route
       takes. Task 4116 owns that.

    **The reading of decision 4 that the slice uses (coordinator, 2026-11-29).**
    The risk that the owner accepted is that a new person reads the mail that a
    chat holds. So a write that widens who reads also refuses when the target
    chat has its own mark. Those writes are a share, a change of the history to
    `full` and an agent add.

16. **P-2b: the three email writes. DECIDED by the owner, 2026-11-28 05:41
    UTC (task 3918, answer 6e45d0eb, "Approve all five, removal included").**
    - (1) The chat may remove older mail when the member approves its card.
      This narrows the rule of `email_app_master_plan.md` §10.4.7 that "an
      agent must not run the removal route on a production mailbox". The
      removal still runs only after the member's own approve.
    - (2) A chat that read mail, and a no-egress run, cannot remove older mail
      or load older mail. The trash of one mail keeps its card. The build
      applies it strictly: only a pack call of the main chat with a clear
      session acts. So the chat of the Email app never removes or loads.
    - (3) The trash card promises no undo. It says that the mail goes to Trash
      in Metorite and at the provider, and that Gmail deletes a draft for good.
    - (4) The chat does not remove the older mail of a shared mailbox. The
      Email app stays the only place for that.
    - (5) A load of older mail from the chat reads at most 3 pages (300 mails)
      for each card.
17. **PAR-10b: register an agent from the chat (task 4818).** May the chat
    register an agent from a GitHub repository? A register clones code into
    the shared gateway, for each org, with the token of the org. If yes, the
    chat sends an `owner/repo` slug only. It never sends a path on the server,
    and never a link that holds a login.
    **DECIDED, 2026-12-01 (owner, answer e9ef8df1 on task 4818): yes, behind
    one card.** Task 4834 (PAR-10b-2a) builds it.
18. **PAR-10b: pull new code into an agent (task 4818).** May the chat pull new
    code into a running agent? If yes, one card names one agent, and the card
    cannot show the diff that comes in.
    **DECIDED, 2026-12-01 (owner, answer e9ef8df1 on task 4818): yes, behind
    one card.** Task 4834 (PAR-10b-2a) builds it.
19. **PAR-10b: remove an agent (task 4818).** May the chat remove a registered
    agent for the whole deployment after one card?
    **DECIDED, 2026-12-01 (owner, answer e9ef8df1 on task 4818): yes, behind
    one card.** Task 4834 (PAR-10b-2a) builds it.
20. **PAR-10b: review a commit (task 4818).** Does the approve of a mutation
    stay in the UI only? Then it is debt for good, or it gets a new kind of
    `EXEMPT_KINDS`. May the chat reject a commit? Approve and reject share one
    path. The remutate waits for this decision too.
    **DECIDED, 2026-12-01 (owner, answer e9ef8df1 on task 4818).** The approve
    stays in the UI only. The chat may reject a commit with the remutate,
    behind one card. **BUILT, 2026-12-03 (task 4835, PAR-10b-2b).** The row of
    the approve and the reject stays debt for good, and `DEBT_HALF_PAID` names
    the reject tool on it.
21. **PAR-10b: delete a pending commit and dismiss audit rows (task 4818).**
    May the chat delete a pending commit? May it dismiss, and so delete, rows
    of the audit?
    **DECIDED, 2026-12-01 (owner, answer e9ef8df1 on task 4818): yes.** The
    chat may delete a pending commit and dismiss its audit rows, behind one
    card. **BUILT, 2026-12-03 (task 4835, PAR-10b-2b).** The delete takes a
    decided commit, as the X of the Agents page does.
22. **PAR-10b: the diff read (task 4818).** Is the read of a diff UI-only for
    good, under a new kind of `EXEMPT_KINDS`? Or does it stay debt? No pattern
    can prove that a code diff holds no secret.
    **DECIDED, 2026-12-01 (owner, answer e9ef8df1 on task 4818).** The diff
    read becomes a new exempt kind, "operator UI only". **BUILT, 2026-12-03
    (task 4835, PAR-10b-2b).** The kind is `operator-ui`, and §2 lists it.
23. **PAR-10b: the mark of a registry read (task 4018).** Must a read of the
    operator's own Agent Registry mark the chat? Today each read of the pack
    `agent-registry` marks it. With `HELD_CARD_WRITES_ORGS` on, the skills
    write and the rename then drop for the rest of the chat. The owner
    decides. The slice does not change the mark.
