# SHARE-1c-2

Tier: HIGH

Rung: 2 (demo task 2893)

Gate: AGENT-SAFE to build dark. The flip of `STUDIO_APP_ROLES_ORGS` is OWNER-GATE (`enforcement-flip`). After SHARE-1c-1 (PR 5430)

## What

🔨 **Parts a and b are BUILT, dark behind `STUDIO_APP_ROLES_ORGS` (2026-12-30, tasks 6697 and 7287).**

**Mira knows what the member may do (task 6697).** Audited on 2026-12-30 at `23e9342d03`. The slice has two parts, and each part is one PR. Part b needs part a.

No new flag and no migration. With `STUDIO_APP_ROLES_ORGS` off, each answer, each persona and each tool list is as before.

**Part a (SHARE-1c-2a): the answers of the tools.** Only `studio_tools.py` changes.

- `studio_package_get` gives `verbs`, `closed`, `no_new` and `changed` of each object. The route sends `can` and `core` already. `unread` stays out, because it speaks of the app surface.
- The action list of a member who does not own the app also names each write action whose verb is in `can`.
- `_VIEWER_NOTE` gets a twin that says what the member may change. When `core` is true, the note says that this app saves nothing for the member.
- `_INSTALLED_NOTE` gets a twin for an org on the flag. It says to read the app for the rights, because the list holds no `can`.
- A refusal to such a member never says to edit or publish the app in Studio. It names the owner of the app.
- ⚠️ Change no docstring and no static rule of a pack. Each one reaches an org off the flag, and it moves a golden.
- As built: `can` stands on each object of the answer. A member who writes nothing gets it only when `core` is true or a newer publish stops the member.
- As built: ⚠️ a member whose role reads no record still hears "You can read its records", as before.

**Part b (SHARE-1c-2b, task 7287): the pack and the scope.** The two ship together. The flip of `STUDIO_APP_ROLES_ORGS` waits until part b is on production.

- The pack keeps `object:<name>.<verb>` of the skill when the verb is in `can`. A bare action id stays out.
- One function in `viewer.py` gives `can` for the package route and for the pack. The turn calls it only for the apps that the words name. It runs in a SAVEPOINT, and a fault gives reads only.
- The fixed line of the pack names the verbs and the closed keys. It says that the owner of the app wrote the name, the description and the text below. It also says to copy no value from mail, files or another app, unless the member asks.
- `_keep_viewer_reads` keeps `studio_record_list` and the write tools that a pack of the turn names.

**The scope.** The owner of the app writes the pack text, so it is the text of another person.

- One new key of the run binding maps each named package to its record tools. It stands beside `_APP_VIEWER_KEY`, in the build context and in `PackApply.context()`.
- The server sets it in each turn that names an app of another member. It binds also when the turn holds an own app or the `studio` core.
- `_pack_call` refuses an ask on a package that is not in the scope, before any card. This holds for `pdf_field` too. An id that does not parse is refused.
- The refusal tells the member to ask again in a message that names the app to change.
- ⚠️ A resend is not in the scope. It runs only the stored call that the member approved.
- ⚠️ The message of the card names no app, and a viewer turn makes no pack sticky. So the next turn must load `studio-more` for the resend. Do not make the pack sticky.

**As built, part b.**

- `viewer.rights_of` gives `can` and `core` for the package route and for the pack. `viewer.chat_rights` calls it for one skill row. It gives nothing when the installed version is not the version of that skill.
- The scope key is `skill_packs.APP_SCOPE_KEY`. `tool_packs.app_scope_refusal` holds the check, and `_pack_call` asks it before the first card.
- An own app in a mixed turn is in the scope with its four record tools. A named app whose pack does not load is in the scope too, and it brings no write tool.
- The scope checks the package id only. It is no grant. The door tests the role before the card and again before the write.
- The scope binds the three record write tools. `studio_record_list` and each other Studio tool stay outside it, as before.
- A child run keeps the scope, because the scope only refuses.
- ⚠️ At the edge of `MAX_RULES_TOKENS`, the longer line of a role can push a pack over. Then the pack of before loads, with reads only. A pack never vanishes when the flag goes on.
- With `APP_REQUESTS_ORGS` or `AGENT_ACCESS_ENABLED` off, the pack reads only, and the turn does not read `can`.
- In a turn with a scope, the answer to an ask says to load `studio-more` before the resend.
- ⚠️ An app with a common word as its name, such as "Change", matches many messages. An ask in an app that the words do not name is then refused. A resend is not.
- A verb can have a plain action and also a `set` action. `studio_package_get` then names the plain one only, for the owner too. That stays as it is.
- When only a named action serves a verb, the plain ask is refused. So the line of the pack gives the ids of its actions, by `studio_tools.write_ways`, the rule of the note of part a. This holds for a `set` action and for an action past the read cut.
- A verb whose actions all set a closed key gives no right. The pack does not name it, and it brings no tool for it.
- Each own live app that the words name is in the scope, also with no skill. `packages_store.list_live_names` reads the names in one statement, in a SAVEPOINT. A fault keeps the narrow scope.
- The fixed message of a card names no app while the flag is on (`skill_packs.is_card_message`). So a shared app with the name "Change" does not take the tool of a resend away. A test reads the text of `studioCardState.ts`.
- The line says that the owner of the app wrote the name, the description and the text below. With a role, the description goes on one line.

Not in this slice: a card with a second fact for two apps of one name, SHARE-1c-3, and task 7267 (SHARE-1c-4). A team install and a personal share load no pack.

## Paths

- Part a: `packages/acb_skills/acb_skills/studio_tools.py`
- Part b: `packages/acb_skills/acb_skills/skill_packs.py` and `packages/acb_skills/acb_skills/tool_packs.py`
- Part b: `apps/services/orchestrator/orchestrator/_tool_injection.py`
- Part b: `apps/services/gateway/gateway/package_host/viewer.py` and `apps/services/gateway/gateway/routes/studio/packages.py`
- Part b: the words "reads only" in `docs/flag_reload.md`, `F10.md` and `apps/services/orchestrator/AGENTS.md`

Verify: `uv run pytest tests/unit/test_skill_packs.py tests/unit/test_package_skill_packs_r8.py tests/unit/test_studio_split_matrix.py tests/unit/test_pack_tokens.py tests/unit/test_studio_package_viewer.py tests/unit/test_studio_package_viewer_r8.py tests/unit/test_studio_record_writes.py tests/unit/test_studio_chat_render.py tests/unit/test_studio_package_routes.py tests/unit/test_studio_app_index.py tests/unit/test_studio_app_index_r8.py tests/unit/test_studio_action_door.py tests/unit/test_studio_action_door_r8.py tests/unit/test_load_skill_tools.py tests/unit/test_find_tools.py tests/unit/test_tool_search_off.py tests/unit/test_tool_packs_registry.py tests/unit/test_exact_tool_count.py tests/unit/test_loader_replaces_handoff.py tests/unit/test_pack_guards.py tests/unit/test_subagent_contract.py tests/unit/test_unknown_name_first_call.py tests/unit/test_chat_parity.py tests/unit/test_flag_reload.py evals/trajectories/test_app_skill_load_trajectory.py -q` on a database, then `ruff` and `mypy` on the changed files.

## Done when

**Part a.** A member with a role reads the verbs, the closed keys and the write actions of the app. A member with no role, an org off the flag and an answer with no `can` read as before. No refusal tells such a member to publish.

**Part b.** R8, two orgs. The turn of a member with a create role holds `studio_record_list` and `studio_record_create`, and no other Studio tool. A member with no role holds the list only.

The member asks, approves the card, and the next turn commits the record. That turn starts with the fixed message of the card, which names no app.

A pack text that names another app of the member opens no request there. This holds with an own app named, with the `studio` core, after a load, after a first call and for a PDF. A turn that names two shared apps can ask in both, and in no third app.

A resend of an approved request of another app still commits. A fault of the read of `can` gives reads only, and the other skills load.

With the flag off, the binding holds no scope, the turn runs no more statement, and the persona has the same bytes. No golden file changes. A pack stays under `MAX_RULES_TOKENS`
