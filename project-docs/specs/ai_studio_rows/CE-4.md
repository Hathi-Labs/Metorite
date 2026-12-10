# CE-4

Tier: HIGH

Gate: AGENT-SAFE. After CE-3. Dark until SBX-9 (D127.2). Task 4793. Joins B5

## What

**A member module runs as a catalog action** (§3.7 layer 3, §6.6.2). The catalog serves a module of a published package as an action. The run goes through `run_tool` in the `tools` container, with no network but the door. The door holds each write for the member's card (§3.7, amended 2026-11-27)

## Done when

A button of a test app runs a module, and its proposed writes wait on one card. A version with code reaches nobody but its author before a holder of `studio:publish` approves it (§19.10 rule 7). The run reads as the viewer (§19.10 rule 8). Fence: `tests/unit/test_studio_module_action_r8.py`

## The split (audit of 2026-12-04, task 4793)

The audit gave NO-GO for the row as one slice. Most parts of the run do not exist on main yet:

- `run_tool` (`user_tool_build.py`) needs a chat turn, and it runs only a tool version. An app button has no chat turn.
- `approve_version` and `request_org_approval` (`packages_store.py`) refuse a version that holds a module.
- The fence of §19.10 rule 7, `tests/unit/test_studio_code_approval_r8.py`, does not exist.
- `sandbox_held` shows a card only in a chat.
- SBX-9 (task 3808) is an owner gate, and it is not done.

So the row splits into five slices. Each slice is HIGH, dark and AGENT-SAFE on a dev stack. Each one waits for the slice above it.

| Slice | Task | What | Needs |
|---|---|---|---|
| CE-4a | 5044 | Approve with code (§19.10 rule 7). A holder of `studio:publish` approves a module version. Before that, only its author reaches it. A module still runs nowhere. Fence: `tests/unit/test_studio_code_approval_r8.py` | CE-3 (merged) |
| CE-4b | 5045 | The catalog lists `module:<package>.<name>` for each module of an approved version, behind a new flag that is off. Nothing runs the row. R8 test | CE-4a |
| CE-4c | 5046 | A run entry with no chat turn, beside `run_tool` and not a copy of it, with a fake broker. The run reads as the viewer (§19.10 rule 8). The writes are held. It also holds the injection guard below. Fence: `tests/unit/test_studio_module_action_r8.py`. CE-4c-1 and CE-4c-2 are built, dark | CE-4b, a NOTE to gcp-sbx |
| CE-4d | 5047 | The held writes of a module run from an app reach the member's card. An approval runs the approved rows as the member, and a decline writes nothing. It splits into CE-4d-1 to CE-4d-4 (tasks 5208 to 5211). See "CE-4d decisions" | CE-4c (merged), owner answer e0fa9c3f |
| CE-4e | 5048 | The demo on the dev stack. A button of a test app runs a module, and its writes wait on the card | CE-4d |

Production waits for SBX-9 and the gates SBX-G1, SBX-G6, SBX-G8, SBX-G10, SBX-G11 and WS43-G1 to WS43-G5. BH-3 must be built, not waived (D227.5).

**The injection guard (CE-4c).** A build session reads the catalog through `studio_list_actions` (CE-3b-2). A workflow name in that answer can come from another member of the org. When a module can run, such a name could steer its code.

So in the build session, `studio_list_actions` shows a workflow name only when the member wrote it. For a row that another member wrote, it shows only the id. Fence: a scan in `tests/unit/test_user_tool_build_studio.py`.

The audit chose this guard over two others. A code review before the first run does not help, because §19.3 lets the author run a private version before any approval. A taint mark adds a second card and a new state.

**Drift (audit of 2026-12-04).**

1. "Done when" says "one card". §3.7, as amended on 2026-11-27 (task 3802), says that the door holds each row for the member's card. The gateway then runs each approved row one by one. B4b proposes one batch, all or none. The owner chose on 2026-12-04 (answer e0fa9c3f): one `app_requests` card, and the member approves each row. See "CE-4d decisions".
2. §6.6.1 says that `run_tool` serves both callers. The code binds `run_tool` to a chat turn and to a tool version.
3. §19.10 rule 7 names a fence that is "new with SBX-6". SBX-6a and SBX-6b merged, but the file does not exist.
4. §20.1 and §20.5 use "CE-4" for the Calendar event store. That is a second item with the same id.

## CE-4a decisions (audit of 2026-12-04, task 5044)

**Status.** **BUILT 2026-12-04, dark behind `STUDIO_CODE_APPROVAL_ORGS`** (task 5044). Checked against main `fb0ff9850` on 2026-12-04. The audit gave NO-GO for the bare row, because three choices were open. These decisions close them, and they bind the build. The slice is backend only, and it adds no migration.

The org install (`_org_gate`) passes the flag too, so with the flag on it asks for the approval of a version of modules.

**What exists.** The version states exist. Only the owner requests an approval. Another holder of `studio:publish` approves, but the owner and the publisher cannot (PKG-Q10). The route takes the right and the email from `UserContext` (R5).

**Amended 2026-12-07 (STU-CF-1a, owner "yes go", epic 5541).** PKG-Q10 has one exception. In the org install, the owner approves their own version, behind `STUDIO_SELF_INSTALL_ORGS`. A version of modules still needs `STUDIO_CODE_APPROVAL_ORGS` and its `files_sha256`, as here. `package_host.md` §6.2 holds the rules and the risk.

Reach is already private before an approval. An org install needs `approved` (`_org_gate`). A group install and a share of a code package need `approved` (`_approval_gate`). No version that is not a tool runs, because `_tool_files` gives no files. So CE-4a only lifts the refusal in `request_org_approval` and `approve_version`.

1. **Only a version of modules opens.** A version can hold screen files and modules together. A new predicate keeps the refusal (409 `SCREEN_REVIEW_WAITS`) for each version that holds any file outside `modules/`. Only a version whose files are all module files may be requested and approved. The screen lift stays with L1b.
2. **No blind approval.** For a version whose files are all module files, the approve body carries `files_sha256`. The approver reads it from the review reader (`tool_version_for_review`, `GET /approvals/{id}/versions/{n}`). The pattern is that of `consent_hash` in J6b-1. The store compares the hash under the `FOR UPDATE` lock of `_review_row`. A missing or wrong hash gives 409, and the store writes nothing. The route reads a capped body (`_raw_body`), because `_decide` reads no body today.

   Each other version approves as it does today, with no hash: a tool version, a manifest-only version. The approval page sends no hash, so a version of modules fails closed with no UI change. A file view in the approval page is a later slice, and it needs the owner preview (D145).
3. **Dark.** A new org flag, `STUDIO_CODE_APPROVAL_ORGS`, read as `code_approval_allowed` in `routes/studio/flags.py`, gates the lift. It is off by default. The route reads the flag, and it passes the result to `request_org_approval` and `approve_version` as an argument. The store reads no flag. With the flag off, a version of modules keeps the 409 of today.
4. **A module still runs nowhere.** `runnable_tool_files` gives no files after the approval too.

**Non-goals.** No screen lift (L1b), no run (CE-4c), no catalog row (CE-4b), no UI and no migration.

**Files.** `apps/services/gateway/gateway/studio/packages_store.py`, `apps/services/gateway/gateway/routes/studio/packages.py`, `apps/services/gateway/gateway/routes/studio/flags.py`, `packages/acb_common/acb_common/flag_registry.py` (sorted), `docs/flag_reload.md`, the new `tests/unit/test_studio_code_approval_r8.py`, and the tests that assert the old 409 (`test_studio_module_merge.py`, `test_studio_module_merge_r8.py`).

**Done when.** These tests pass on a real database (R8):

- With the flag on, a request and an approve of a version of modules move it to `pending`, then to `approved`.
- A version with a screen file, alone or beside modules, keeps 409 `SCREEN_REVIEW_WAITS`.
- With the flag off, a version of modules keeps the 409.
- A missing or wrong `files_sha256` gives 409, and nothing changes.
- A tool version still approves with no hash.
- A self-approval gives 403. Another org gives 404.
- `runnable_tool_files` gives no files after the approval.

**Verify.** Run `bash scripts/dev_db.sh`, then `eval "$(bash scripts/dev_db.sh --export)"`. Then:

```
timeout 1800 uv run pytest -q -rs tests/unit/test_studio_code_approval_r8.py tests/unit/test_studio_module_merge.py tests/unit/test_studio_module_merge_r8.py tests/unit/test_studio_package_approval.py tests/unit/test_studio_package_approval_r8.py tests/unit/test_studio_package_approval_routes.py tests/unit/test_studio_package_install.py tests/unit/test_studio_publish_install.py tests/unit/test_studio_code_right.py tests/unit/test_flag_registry.py
python3 scripts/ai_studio_rows.py check
```

No R8 test may skip.

**Drift.** The text of `SCREEN_REVIEW_WAITS`, the docstring of `approve_version` and the module docstring say that no reader shows the files. SBX-6c built that reader. G8.md decision 5 says that the reader reads the five tool files only, but the code reads every file. §19.10 rule 7 credits its fence to "SBX-6 and B8". CE-4a builds it.

## CE-4b decisions (audit of 2026-12-04, task 5045)

**Status.** **BUILT 2026-12-04, dark behind `STUDIO_MODULE_ACTIONS_ORGS`** (task 5045). Checked against main `0a54c0361e`, with CE-4a merged as `d66298b5b`, on 2026-12-04. The audit gave NO-GO for the bare row, because four choices were open. These decisions close them, and they bind the build. The slice is backend only, and it adds no migration.

**What exists.** `catalog_rows` (`routes/studio/actions.py`) feeds the door, the skill check, publish and the tool gap. A module row there would leak into each of them. The UI picker (`skillForm.ts` `pickableActions`) and the chat tool `studio_list_actions` read the default catalog answer. `package_rows` already builds rows for the route only, behind `?app=`.

1. **Opt in, never the default answer.** `GET /studio/actions?modules=true` returns only module rows, as `?app=` does for package rows. A call with both `modules` and `app` gets 422. The default answer does not change, so no UI renders a module row and no owner preview is needed (D145). `catalog_rows` gets no module row.
2. **Reach.** The route calls `reaching_installs(db, viewer=user.email)`, then `widest_per_app`. It keeps an install only when its `version` is set and its `review_status` is `approved`. It does not copy the reach SQL. The owner sees no row without an install.

   `INSTALLS_SQL` already drops a paused or archived package, a paused or archived install and an ended install. The reader adds no second filter. The widest install is chosen first, and the `approved` filter comes after. So a narrower approved install gives no row when the widest install is not approved. This is on purpose: it fails closed, and it matches the version that resolve serves to the viewer.
3. **The store reader.** A new `approved_module_names(db, member, pairs)` in `packages_store.py` reads the file paths of the chosen `(app_id, version)` pairs in one statement. It names the bound org on `apps` and on `app_versions`. A module counts only when `modules/<name>/tool.json` passes `is_module_path`. It returns at most 200 module rows, not packages, sorted by package id and then by name. The SQL reads `LIMIT 201`, and the answer carries `truncated: true` when a row was cut.
4. **The row.** `id` is `module:<package uuid>.<name>`, at most 84 characters. The row has `title` = the name, `source` = `module`, `class` = `B`, `app` = the package uuid, `version` = the version, and `runnable` = false. `input_schema`, `output_schema`, `connection` and `tool` are null. The row reads no text from `tool.json` or `SKILL.md`, because a model wrote them. So CE-4c gets no new injection surface.
5. **No run.** `runnable: false` marks the row. `module:` does not go into `_USES_RE`, because CE-4c owns that change. A fence shows that `catalog_rows` and `_skill_classes` hold no `module:` row.
6. **Dark.** A new org flag, `STUDIO_MODULE_ACTIONS_ORGS`, read as `module_actions_allowed` in `routes/studio/flags.py`, is off by default. It is separate from `STUDIO_CODE_APPROVAL_ORGS`, so an org can review code before a row shows. With the flag off, `?modules=true` answers `{"actions": []}`. The flag goes into `flag_registry.py` (sorted) and `docs/flag_reload.md`. The flag flip is OWNER-GATE (`enforcement-flip`).
7. **R5.** The org comes from the bound session, and the viewer from `user.email`. The route opens its session only after `package_rows` closes its own. RLS binds `package_install`, `apps` and `app_versions`.

**Non-goals.** No run, no `_USES_RE` change, no `catalog_rows` change, no UI, no chat tool change and no migration.

**Files.** `apps/services/gateway/gateway/routes/studio/actions.py`, `routes/studio/flags.py`, `studio/packages_store.py`, `packages/acb_common/acb_common/flag_registry.py`, `docs/flag_reload.md`, `tests/fences.json` and the new `tests/unit/test_studio_module_actions_r8.py`.

**Done when.** These tests pass on a real database (R8):

- With the flag on, an org install of an approved version of modules shows the row.
- No row shows for an install with no version, or for a `pending` or `auto` version.
- No row shows for another org, for a group that the viewer is not in, for a paused package or for a paused install.
- No row shows when the widest install of a package is not approved, even beside a narrower approved install.
- Past 200 module rows, the answer holds 200 rows and `truncated: true`.
- With the flag off, the answer is empty.
- The default answer holds no `module:` row.

**Verify.** Run `bash scripts/dev_db.sh`, then `eval "$(bash scripts/dev_db.sh --export)"`. Then:

```
timeout 1800 uv run pytest -q -rs tests/unit/test_studio_module_actions_r8.py tests/unit/test_studio_catalog.py tests/unit/test_studio_catalog_r8.py tests/unit/test_studio_code_approval_r8.py tests/unit/test_studio_route_gate.py tests/unit/test_flag_registry.py tests/unit/test_flag_reload.py tests/unit/test_flag_doc_sorted.py tests/unit/test_fence_lists.py
python3 scripts/ai_studio_rows.py check
```

No R8 test may skip. Drop a named file that does not exist, and say so.

**Drift.** The row named `module:<package>` but did not define `<package>`. It is the package uuid, as in `workflow:<uuid>`. "No row for a draft" means an install with no version. `tool.json` holds no name, so the title comes from the path. The catalog route is live on production under `STUDIO_ORGS`, so the new flag is the only dark switch.

## CE-4c decisions (audit of 2026-12-04, tasks 5141 and 5046)

**Status.** Checked against main `b74e1bafe` on 2026-12-04, with CE-4a and CE-4b merged. The audit gave NO-GO for the bare row. These decisions close it, and they bind the build. The flag flip is OWNER-GATE (`enforcement-flip`). Each slice is AGENT-SAFE.

**The split.** CE-4c-1 (task 5141) is the injection guard. CE-4c-2 (task 5046) is the run entry. Both edit `user_tool_build.py`, which the gcp-sbx lane owns. So each slice waits for an OK from gcp-sbx, and the two slices are built one after the other.

**The door.** A module row is not in `catalog_rows`, so `invoke.py` answers `not_in_catalog` for it. The run goes through the sandbox door, not through `invoke.py`.

### CE-4c-1, the injection guard

1. `_WORKFLOWS_SQL` in `routes/studio/actions.py` reads `owner_email`. The compare is in lower case on both sides.
2. `list_actions` takes `?names=own`. A `workflow:` row then shows its title only when its owner is `user.email`. Each other row shows its id as its title. No email goes onto the wire.
3. `studio_list_actions` in `studio_tools.py` takes `own_names: bool = False`, and `_read_catalog` sends the query. The build session in `user_tool_build.py` passes `own_names=True`.
4. `studio_list_actions` never asks for `?modules=true`, because the author picks the module name in the path.

**Done when.** A scan in `tests/unit/test_user_tool_build_studio.py` shows that the build session asks for own names. An R8 route test goes in `tests/unit/test_studio_catalog_r8.py`. It shows that the workflow of another member gives its id as the title. An own workflow keeps its title. The default answer does not change.

**Verify (CE-4c-1).** Run `bash scripts/dev_db.sh`, then `eval "$(bash scripts/dev_db.sh --export)"`. Then:

```
timeout 1800 uv run pytest -q -rs tests/unit/test_studio_catalog_r8.py tests/unit/test_studio_catalog.py tests/unit/test_user_tool_build_studio.py tests/unit/test_user_tool_build_studio_r8.py tests/unit/test_studio_module_actions_r8.py
```

### CE-4c-2, the run entry

**Status.** 🔨 BUILT 2026-12-04, dark (task 5046). `run_module` and `ToolBuild.show_cards` are in `user_tool_build.py`, and `runnable_module_files` is in `packages_store.py`. No route calls it. Fence: `tests/unit/test_studio_module_action_r8.py`.

1. **The entry.** `run_module(package_id, name, inputs)` sits beside `run_tool` in `user_tool_build.py`, and it is not a copy. It runs no `_chat_turn`. It reads the org, the member and the thread from `sb.read_tool_binding()`, as `start_run` does. It refuses when the binding org is not `current_tenant()` (R5). In CE-4c-2 only a test calls it. No route calls it, and `runnable` stays false until CE-4e.
2. **The files.** A new `runnable_module_files(db, member, package_id, name)` in `packages_store.py` reuses the reach of CE-4b. `runnable_tool_files` does not change. The entry checks the hash of the whole version. Then it maps `modules/<name>/*` to the five root names and runs `_check_files`.
3. **The viewer (§19.10 rule 8).** The capability is minted for the binding member, who is the viewer, never the author. Each read goes through the sandbox door as that member.
4. **Held writes with no card.** `ToolBuild` gets `show_cards: bool = True`. The watcher starts only when the run has a write scope and `show_cards` is true. `run_module` sets it to false. So each held row expires at the batch deadline, and nothing writes. The entry stores nothing new.
5. **The gate.** `STUDIO_MODULE_ACTIONS_ORGS` and `build_tool_open(org)`.
6. **The fences.** The `_scan_engine` fence in `test_user_tool_build.py` also accepts `run_module` as a caller of `start_run`. Nothing changes in `sandbox_broker.py` or `sandbox_held.py`.

7. **The meter (gcp-sbx, 2026-12-04 19:30 UTC).** gcp-sbx owns `user_tool_build.py`, and it gave its OK with three conditions:
   - **(a) One lease, metered.** `run_module` takes its container only through `start_run`. So the lease is `step.lease(broker.acquire_tool())` inside `sandbox_meter.metered_step("run", ...)`. A refusal returns `MeterRefused.text`. The run row waits for the record and takes `credits=step.billed`. `run_module` adds no second call of `acquire_tool`, so `test_every_lease_call_is_inside_metered_step` in `test_sandbox_metering.py` holds as it is. `start_run` gets a keyword `show_cards: bool = True`, and passes it to `ToolBuild`.
   - **(b) The member from the binding.** The member comes from the proven run binding only, never from an argument, or the meter refuses.
   - **(c) No held write runs.** With `show_cards` false, no held write runs. It expires. A test proves it (see Done when).

**Done when.** These tests pass with `FakeBroker` on a real database (R8), in the new `tests/unit/test_studio_module_action_r8.py`:

- The viewer runs an approved module. The mint and the run row name the viewer, not the author.
- With `show_cards` false, no watcher starts, and `watch_report` stays None.
- A recorder patched over `sandbox_held.watch_held`, `sandbox_held._act` and `ask_tools.request_confirmation` gets zero calls. `FakeBroker` cannot record a decision, because the watcher decides a held row, not the broker.
- The faked `mint` got a write scope, so the test is not empty. No row of the store changes.
- The run goes through `start_run`: one `acquire_tool` inside `metered_step("run")`, and the run row takes `step.billed`. `run_module` takes no member argument.
- The entry refuses with no install, with a version that is not approved, in another org and with the flag off.
- A bad hash runs nothing.

The expiry of a held row at the batch deadline is the behaviour of `sandbox_batch.py` today, and its own tests fence it. This slice proves only that no watcher approves a row. So it needs no real Redis and no call to the batch route. `user_tool_runs.writes_held` is not written by any code today, so it is not evidence.

**Verify (CE-4c-2).** Run `bash scripts/dev_db.sh`, then `eval "$(bash scripts/dev_db.sh --export)"`. Then:

```
timeout 1800 uv run pytest -q -rs tests/unit/test_studio_module_action_r8.py tests/unit/test_user_tool_build.py tests/unit/test_user_tool_build_studio.py tests/unit/test_user_tool_build_studio_r8.py tests/unit/test_studio_module_actions_r8.py tests/unit/test_sandbox_broker_seam.py tests/unit/test_sandbox_held_card.py tests/unit/test_studio_catalog.py tests/unit/test_sandbox_metering.py
python3 scripts/ai_studio_rows.py check
```

**Non-goals.** No card, no route, no change to `catalog_rows` or `_USES_RE`, no change to `runnable`, no migration and no UI.

**For CE-4d.** The held rows expire during the run. So the card of CE-4d must show while the run is still running.

**Drift.** §3.7 says that a module returns proposed writes. Since the amendment of 2026-11-27, a module returns no writes. Its writes wait in tenant Redis, and they expire at the deadline. CE-4b decision 4 says that a module row adds no injection surface, but the author picks the module name. So decision 4 of CE-4c-1 keeps module rows away from the chat.

## CE-4d decisions (audit of 2026-12-05, task 5047)

**Status.** Audited. CE-4d-1 is GO. CE-4d-2 and CE-4d-3 wait for the OK of gcp-sbx and for the owner question on task 5047. CE-4d-4 waits for the placement decision of metorite-78. Nothing is built.

**The owner decision (answer e0fa9c3f, 2026-12-04).** The card is one `app_requests` card, approved row by row:

- CE-4d reuses the approval store of B2c-2a and MCP-P1b-1 (`gateway/app_requests.py`, migration 342). It is the one approval seam for an app.
- One card lists every held row of one run. The member approves or declines each row.
- The gateway runs each approved row as the member, in order, as §3.7 (amended 2026-11-27) says.
- The all-or-none batch of B4b is not taken.

**The facts (Opus audit, re-derived from main 2b20b851e).**

- A held row lives in tenant Redis until the batch deadline. The deadline is at most `batch_wait_s`, about 300 seconds. One held batch has one decision key (`SET NX`).
- `app_requests` holds one call per request, and `decide` needs `status='awaiting'`. So "one card" is N requests in one group. The store has no group key yet.
- An approved row needs the live capability of the run (`issue_ticket`). The `finally` of `start_run` revokes the run phase. So the held rows cannot outlive the lease. The card must show while the run waits, and an answer must end the wait early.
- The meter bills the wall seconds of the lease. So by default the member pays for the time spent reading the card, at most about 300 seconds.

### The ladder

All four slices are dark. Three are HIGH and need Opus. CE-4d-4 is STANDARD. No slice needs a migration, and no slice adds a flag. A module card opens only when `STUDIO_MODULE_ACTIONS_ORGS`, `SANDBOX_DOOR_ORGS` and `APP_REQUESTS_ORGS` are all on. If any flag is off, no card opens, and the held rows expire.

| Slice | Task | What | gcp-sbx files | Needs |
|---|---|---|---|---|
| CE-4d-1 | 5208 | The store takes a held row | None | CE-4c |
| CE-4d-2 | 5209 | The gateway bridge: open and settle | `sandbox_batch.py` | CE-4d-1, gcp-sbx OK, owner question |
| CE-4d-3 | 5210 | The run side: the requests watcher | `user_tool_build.py`, `sandbox_held.py` or a new file | CE-4d-2, gcp-sbx OK |
| CE-4d-4 | 5211 | One grouped card in the UI | None | metorite-78 placement |

### CE-4d-1, the store takes a held row (task 5208)

1. `open_request` (`gateway/app_requests.py`, about :630) takes a keyword `expires_at`. The caller sets it to the batch deadline. It is never later than `REQUEST_TTL`.
2. `content_metadata.request` takes a `held` object, with `card_id` and `row_id`.
3. `_CAP_SQL` (about :508) counts one cap unit for each held card, not for each row. `OPEN_CAP` is 20, and a card holds up to `MAX_ROWS`, which is 25.
4. A held request uses source `studio`, app `studio`, the `via` value `studio:module`, and the package id as its subject. `SOURCES` (`acb_auth/app_requests.py`, about :63) already holds `studio`, and migration 342 already allows the `studio:` stamp.
5. A row larger than `MAX_CALL_BYTES` (32 KiB) fails closed. `ROW_CAP_BYTES` is 64 KiB, so the slice records this limit and does not raise it.

**Done when.** On a real database (R8): 25 rows of one card open under one cap unit. The expiry equals the deadline. An approve after the deadline gets 409. `tests/unit/test_app_requests_r8.py` stays green. Fence: a new R8 file in `r8.must_run`.

### CE-4d-2, the gateway bridge (task 5209)

1. `POST /sandbox/held/requests` sits beside `/held/card` (`sandbox_batch.py`, about :1079). It reuses `_open_cards` (about :1053), and it opens one request for each held row.
2. `POST /sandbox/held/settle` acts when every row of a card has an answer. It spends each approved row with a digest that it reads again from the Redis row. Then it calls `decide(card, ticked)` (about :492), or `decide(card, None)` when the member declines every row.
3. The batch handler, `_decisions` (about :445) and `_run_row` (about :540) do not change. `_decisions` sees the key and runs the ticked rows in order, each with its ticket.
4. The owner decides the deadline rule (open question 1).

**Done when.** On a real database and a real Redis (R8):

- Of three rows, the member approves rows 0 and 2 and declines row 1. Rows 0 and 2 write as the member. Row 1 gets `WRITE_REFUSED` and writes nothing.
- A Redis row edited after it opened fails the spend, and nothing runs.
- Another member gets 404. With a flag off, the route gets 404.
- At the deadline, the rule of open question 1 holds.

Fence: `tests/unit/test_studio_module_cards_r8.py`.

### CE-4d-3, the run side (task 5210)

1. With `show_cards` false, `ToolBuild` starts a requests watcher. The anchors are `user_tool_build.py` about :1193, and `run_module` about :2993. gcp-sbx decides where the watcher lives.
2. Each second, the watcher calls requests, then settle, until the last deadline.
3. A card answer ends the metered wait early. `test_every_lease_call_is_inside_metered_step` does not change.

**Done when.** With `FakeBroker`, the real gateway, a real database and a real Redis:

- The test approves through `POST /agent-access/requests/{id}/decision`.
- The batch returns before its deadline. The rows carry the `sandbox:` stamp.
- The meter step bills the real wait, or follows open question 2.
- In `test_studio_module_action_r8.py`, the zero-call recorder of CE-4c-2 now checks only `request_confirmation`.

### CE-4d-4, one grouped card (task 5211)

1. `AppRequestCard.tsx` and `WaitingRequests.tsx` group the requests by `held.card_id` into one card.
2. Each row has Approve and Decline. The card shows a countdown to the deadline.
3. It is a new screen state. Under D218 it merges dark, and the owner preview gates the flag flip.

**Done when.** A vitest test shows that three requests with one `card_id` render as one card with three rows, and that each row decides on its own. The captures are on task 5211 (visual-review: light mode, compact density, a changed accent and four widths).

### Open questions

**For the owner (asked on task 5047, 2026-12-05):**

1. At the deadline, some rows have an answer and some do not. Do the approved rows run, or nothing? The recommendation is nothing.
2. Does the meter bill the time that the member reads the card? The recommendation is yes, because the wait can never be longer than the deadline.

**For gcp-sbx (NOTE, 2026-12-05 03:55 UTC):**

1. The two routes go in `sandbox_batch.py`, or in a new module that uses its helpers.
2. The watcher goes in `sandbox_held.py`, or in a new file.
3. A member decision row in `app_requests` is proof equal to the thread check and `take_reply_answer` of `/held/act`.
4. The R8 tests of CE-4d-2 and CE-4d-3 need a real Redis.

**For metorite-78 (UX, delegated by the owner on 2026-11-27):** where the card shows during the 5 minutes. The candidates are the Integrations "needs you" list, the place beside the app button, and the bell.

**The rung (R10).** CE-4d-1 to CE-4d-4 all lead to one demo, CE-4e (task 5048). A button of a test app runs a module on the dev stack, and its writes wait on the member's card.

### Drift

1. The docstring of `sandbox_batch` says that only tests call `decide`. `/held/act` calls it too.
2. The decision route of `app_requests` also needs `AGENT_ACCESS_ENABLED`.
3. `REQUEST_TTL` is 24 hours, but a held row lives at most about 300 seconds. Decision 1 of CE-4d-1 closes this gap.
