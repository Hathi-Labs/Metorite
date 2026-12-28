# SHARE-2c

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-2b. The flag goes on only after this part

## What

This row has five parts. **The flag goes on only when all five are on each box.**

- 🔨 **SHARE-2c-1 BUILT, dark (2026-12-23, PR 4904): the server.** The door, the chat, search, logic, the PDF, the graph, saved views and the fences.
- 🔨 **SHARE-2c-2a BUILT, dark (2026-12-23, PR 4921): the screens.** Titles, pickers, forms, the sheet and the page address. A save sends no value that the member did not see and did not type.
- 🔨 **SHARE-2c-2b BUILT, dark (2026-12-24, PR 4940): the views, the publish and the guide.** It refuses a saved view that filters on a sensitive field, and a view that filters on a `restricted` one. It repairs a cleared sheet cell that two fresh reads drop, and a prefilled create form.
- 🔨 **SHARE-2c-2c BUILT, dark (2026-12-25, task 6729): the words of Mira and five review points.** The build prompt explains `sensitivity`, `reveal` and `access`. It needs this flag and `STUDIO_APP_ROLES_ORGS`. Off the two flags, not one character of her prompt or of `studio_describe` changes. Two repairs of 2c-2c have no flag, and they are below.
- 🔨 **SHARE-2c-2d BUILT (2026-12-28, task 6729): the MCP answer of a plain publish.** The answer of `studio_publish` in `agent_edge` names `revealed`, `lowered` and `chat_readers`.
  - A plain publish holds a list only when it is not empty. A publish that migrates always holds the three keys, as before.
  - Each row holds names only, and no value. A name that fails its pattern is `untrusted_text`.
  - `tools/list` shows the three keys with the migration flag on or off. The description says what each one means, and that the agent tells the member.
  - It has no flag of its own. The gateway sends these lists only for an organization with sensitive fields, so `STUDIO_FIELD_SENSITIVITY_ORGS` keeps it dark.
  - A repeat of a plain publish names no list. A repeat of a publish that migrates gives the stored answer, with its lists.
  - `revealed` names no field that opens only for a member with two roles. The publish card of the page and of Mira says it, and the tool description says it for an agent.

**What a publish names (2c-2b).** It compares who can read each sensitive field before and after. So it names a new `reveal`, a `hide` that goes, and an object that turns open. A first publish with a `personal` field in an open object gets the line too. The stored levels count, because a manifest can leave a level out. A computed field opens only for a role that sees each value that fills it, as at the door.

**One rule of who sees a field (2c-2c).** `studio_sensitivity._needs` holds it. The publish cards, the sync, the install consent and the restore card (`reach`, BRAIN-4b) read it. So the restore card counts the hidden inputs of a computed field too.

**A member with two roles (2c-2c).** One role can show a part of the inputs of a computed field, and another role the rest. Then no line names the new right. So four places add one sentence: "A member with more than one role can read more." They are the publish dialog, the publish cards, the plan card and the install consent. In a list, the sentence takes the form of its neighbours.

`more_roles` decides when it shows:

- A field has needs. Some role must show the field, and some role each field that its formula reads. ONE role must read the whole source of each roll-up or lookup.
- A member did not read the field before when one old need holds none of the roles of that member.
- So for each old need, the rule takes all roles that are not in it. It leaves out each role that reads the field alone now, because that role has its own line.
- When these roles together fill each new need, the sentence shows.

More roles never show less, so no smaller set of roles can escape the rule. The rule is exact, and an equal app gives no sentence. The R8 test compares it with the door over each set of four roles.

**What a publish opens to the AI chat (task 6886, BUILT 2026-12-26).** An open object gives the value of a `personal` field in the app only. So its first `access` with a `reveal` gives the value to the AI chat of a role that read it in the app before. A `restricted` field that goes down to `personal` does the same for a role with a `reveal`. No line said so.

- **The rule.** `studio_sensitivity.chat_opened` compares the readers on the surface `chat` of both versions. It leaves out each right that a line of the app names already, so one new right gives one line. The role `+` is a member with more than one role who read the field in the app before. `chatOpenedOf` in `packageLevels.ts` is its twin, and `tests/fixtures/studio_readers_cases.json` binds the two.
- **The places.** The publish cards and the install consent read it through `widens`. The publish dialog reads the twin. The sync answer, the prepared version and the restore read it as `sync.chat_readers`, and so does the audit row. The plan card names each role whose AI chat reads a sensitive field. Over the MCP, a publish that migrates and `studio_restore_data` name it. A plain publish names it too (2c-2d).
- **The hash.** The consent hash of an install does not change, so no install asks again by itself. An update that opens a field to a chat now widens the install. So an update with no hash gets 409 `consent_changed`, as for each other line of `widens`.
- **Not here, by choice.** The first `access` also opens the field to the chat of the owner of the app. No line says so, because the owner makes that change and has the right to the field.
- **The flag.** It has no flag of its own. A line shows only for a field with a level, and `STUDIO_FIELD_SENSITIVITY_ORGS` gates a new level. So it is dark for an organization that was never on that list.
- **Tests.** `tests/unit/test_studio_readers_r8.py` compares it with the door on 180 random publishes (R8). `tests/unit/test_studio_data_restore_r8.py` holds `test_r8_a_restore_says_who_reads_a_sensitive_field_in_the_chat` (R8).

**What a publish closes (2c-2c).** A version can give `access` to an open object. Then the publish card, the publish dialog and the plan card say: "a person with no role for it no longer sees its records". The plan card compares with the live version.

The line shows only for an app with a level, so each other card stays the same. The install consent does not have it, because a loss asks for no new consent. The restore card said it before this slice.

**The limit of that line.** `closed_objects` matches an object by its name. A publish that migrates can move the records to an object with a new name. When that object has `access` and the old one was open, the line does not show. The change list still names the removed and the new record type.

**An open list and a salary (2c-2c).** Mira never closes a published open object in silence. She asks one question with two ways, also after the interview.

- **A new field.** She recommends a separate object, so the list stays open. That object has its own `access` and a relation to the person. A `unique` rule on the relation gives each person one record.
- **A field that the list already holds.** Its values stay in the list, and each member still reads them. A plain publish cannot drop the field. Only the close hides the values, and Mira says so before she asks.

**What the close hides.** For a person with no role, the store gives no record, no list, no filter and no history, on each surface. A role with no `reveal` reads the record with no salary, and its history has none. A chat, a PDF or another copy from before the close keeps the old value. Two R8 tests prove these ways at the door.

**What has no flag (2c-2c).** Two repairs reach each organization:

- The restore card no longer says that a role sees a computed field while an input stays hidden.
- With two apps of one manifest id, the plan shows no card, and Mira asks which app.

**The restore card has no sentence of two roles.** A restore changes only the draft. The publish card of that draft says it.

**An install of an older version (2c-2c).** Its levels are the fold of each version up to it (`levels_over`), so a dropped formula leaves its level. An install of the live version takes the stored levels for both sides. An older install always reads its versions, because a level that went down can be in no field now. That read comes before the org lock.

In a test, 200 versions of 135 KB took 0.6 seconds with no level, and 3.3 seconds with a level. One case still asks once too often. A version drops a formula and raises an input of it in one step, and the object holds no record.

**The plan card** reads the app that the chat is bound to. With no such app and two apps with one manifest id, it does not show, and Mira asks for the app.

**The words** are in `acb_common/studio_sensitive_rules.py`. The outside guide and Mira read that one text. The guide has no flag.

With no roles in the organization, no grant gives a value to a person, and only the owner reads it. So Mira says nothing of a level until both flags are on.

**A publish that migrates** lifts the records first. The sync gets the tables that held one (`held`), so no level goes down over them.

**What a stored view keeps.** A view from before a raise keeps its old value in the row. Each answer drops the condition. A new spec for such a view gets 409 for each value, so no guess tells the stored one.

**A rollback.** `packages_store.rollback` has no route, so no member meets it. A route that adds it must call the sync, and the sync names what the old version opens. A stored level stays.

**Two rules of 2c-1 have no flag.** A preview of an object write or a logic run needs the proof of a direct call. Without it, a caller finds a restricted value with many previews. A saved view drops a condition on a key that is no field.

**The surfaces.** `Viewer.surface`, the door, chat, search, logic, the PDF and the mark `[restricted]`.

The decisions are in [SHARE-2](SHARE-2.md). Verify: `uv run pytest tests/unit/test_studio_sensitivity.py tests/unit/test_studio_sensitivity_r8.py tests/unit/test_studio_row_rules.py tests/unit/test_studio_row_rules_r8.py tests/unit/test_studio_manifest.py tests/unit/test_studio_manifest_ts_parity.py tests/unit/test_studio_action_door.py tests/unit/test_flag_reload.py tests/unit/test_studio_readers_r8.py tests/unit/test_studio_sensitive_words.py tests/unit/test_studio_revision_tool.py tests/unit/test_studio_data_restore_r8.py tests/unit/test_studio_publish_card.py tests/unit/test_studio_backup_tool.py tests/unit/test_mcp_edge_studio_publish.py tests/unit/test_mcp_edge_studio_restore.py -q` on a database, and `npx vitest run src/lib/studio` in `workbench/control_plane`.

## Done when

R8: a test greps each chat path for the restricted value, also for the owner. A call with no direct proof gets no restricted value. A `Viewer` with no surface shows no sensitive value. Search, the PDF and a logic run hold none. Fence (R7): an AST test fails a `Viewer` that gets `app` outside the door and the CSV import
