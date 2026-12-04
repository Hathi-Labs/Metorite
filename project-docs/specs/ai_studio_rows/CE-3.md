# CE-3

Tier: HIGH

Gate: AGENT-SAFE. After G8 (the draft file store), G17 (revisions) and J7 (the code right). Dark: `tools:<org>` in `MAF_CODING_SCOPE` and `STUDIO_ORGS`. The run on production waits for SBX-9 and its gates (§6.6.7). Task 4792. Joins G7 (task 1192) and CA-14 (task 1042)

## What

**One engine builds a module into a Studio package** (§6.6.1, D245.1, D245.2, D245.8). `build_tool` gets a Studio form. It takes a target package, its draft hash (`based_on`) and a module name, beside the gap row of a chat build. `build_tool` stays the only caller of `start_build` (the SBX-F12 scan).

The session (`_build_session`) runs on `coding_harness_agent` in the `tools` container. It works in `pkg/`, with the five files of `PACKAGE_FILES`. It keeps the same package check and the same smoke command. It also gets read-only catalog tools (`studio_describe`, `studio_list_actions`).

After a good smoke run, the engine writes the checked copy under `modules/<name>/`. That copy becomes a new draft revision of the package (G8, G17). The org and the member come from `read_tool_binding` (R5). The gate is `sandbox_broker.tools_enabled(org)` (SBX-6a, task 4799). The slice never calls `maf_coding_scope_allows` for the `tools` target itself. gcp-sbx owns the sandbox path, so the slice sends a NOTE first.

## Done when

A test build with the fake model writes the five files of a module under `modules/<name>/` into the draft of a package. A failed smoke run writes nothing. A stale `based_on` writes nothing. The engine refuses a package of another member or org (R5). No member code runs on the box.

Fence: `tests/unit/test_user_tool_build_studio.py`. A live model check runs on metorite-home.

## The split (audit of 2026-12-02, task 4792)

The audit gave NO-GO for the row as one slice. CE-3a touches no sandbox code, so it goes first. CE-3b waits for CE-3a and gets its own audit. The audit of 2026-12-04 split CE-3b into CE-3b-1 and CE-3b-2, and added CE-3c.

| Slice | Task | What | Tier | Rung | Needs |
|---|---|---|---|---|---|
| CE-3a | 4957 | The store side. The path rule takes `modules/<name>/<file>`, with its browser twin. A store function merges a checked module into the draft under `based_on`. A member save keeps each module as it is. Publish keeps a module as inert source. R8 tests | HIGH | 3 | G8a, G8b-1, G17b (all merged) |
| CE-3b-1 | 4958 | The Studio form of `build_tool`, and a build with the fake model that calls the CE-3a store function after a good smoke run. The fence `tests/unit/test_user_tool_build_studio.py` | HIGH | 3 | CE-3a, a NOTE to gcp-sbx, and the audit of 2026-12-04 |
| CE-3b-2 | 5020 | The read-only catalog tools of the session (`studio_describe`, `studio_list_actions`) | HIGH | 3 | CE-3b-1 |
| CE-3c | 5021 | A store follow-up. `revert_to_revision` and `rollback` skip the module check, and the `modules/` prefix check is case-sensitive. BUILT (2026-12-04) | HIGH | 3 | CE-3a |

## CE-3a, the store side

**Decisions.** The audit of 2026-12-02 gave the facts. These rules bind the build.

1. **The path rule.** `check_file_paths` (`packages_store.py`) takes one more shape: `modules/<name>/<file>`, at depth 3 exactly. `<name>` matches `[a-z][a-z0-9_]{0,39}`. `<file>` is one of the five names of `PACKAGE_FILES` (`user_tool_build.py`). The store refuses every other path under `modules/`, a `.ts` or `.tsx` file too (review of 2026-12-02). So a module folder holds only checked files. `<name>` is not a Windows device name (`con`, `nul`, `com1` and the like). Every other path keeps the G8a rules, so it ends in `.ts` or `.tsx`. A `tool.json` at the top level stays refused. The browser twin `filePaths.ts` and the shared cases `tests/fixtures/studio_file_path_cases.json` change in the same slice. Without them, a page save of a draft that holds a module fails.
2. **The merge.** A new store function writes the five files of one module into the draft. It goes through `save_draft_files` with `author=MIRA_AUTHOR`, so the save writes a G17b revision. It merges: every other entry of the draft stays byte-equal. `based_on` is `draft_files_sha256`, and None stands for a draft with no files. A stale `based_on` writes nothing. The code-right gate of the store applies (§6.6.4, D245.6). The caller reads `members_holding_studio` first, outside the session, as `_persist` does. The function joins the caller scan in `test_studio_code_right.py`.
3. **The size cap.** `MAX_FILES_BYTES` binds the whole draft, with the module in it. A merge past the cap writes nothing. A module can be smaller than `PACKAGE_MAX_BYTES` and still fail here, when the draft holds UI files.
4. **A member save.** A member PUT (the route, the Files tab or the G16a tool) must carry each `modules/` entry byte-equal. If it changes, adds or drops one, the store refuses it and writes nothing. An empty map does not clear a draft that holds a module. So no module skips its smoke test (D245.8). The Files tab shows a module file read only. It refuses an edit, a rename and a delete of it before the save. On a 409 `module_read_only`, it keeps the member edit. "Clear all" keeps the module files.
5. **Publish.** Publish copies a module into the version as inert source. `runnable_tool_files` runs no module before CE-4. `holds_screen_files` counts a module as a screen file. So approve and request fail closed, as for a screen today. The merge refuses a package whose live version is a tool version.
6. **R5.** The org comes from the seam session, and the member from the caller. The store row lock refuses a package of another member or org.

**Non-goals.** No sandbox code, no `build_tool` change and no session change (CE-3b). No module run (CE-4). No delete of a module. No UI change other than the path twin and the read-only module file in the Files tab. No migration.

**Files.** `apps/services/gateway/gateway/studio/packages_store.py`, `apps/services/gateway/gateway/routes/studio/packages.py` (the 409 map), `workbench/control_plane/src/lib/studio/filePaths.ts`, `draftFiles.ts`, `draftFilesState.ts`, `FilesTab.tsx`, `tests/fixtures/studio_file_path_cases.json`, `tests/unit/test_studio_code_right.py`, and the tests below.

**Done when.** A merge with a fresh `based_on` writes the five files under `modules/<name>/` and one `mira` revision, and keeps every other file. A stale `based_on`, a bad name, a sixth file or a draft past the cap writes nothing. A member save that changes a module is refused. A publish holds the module, and nothing runs it. R8.

**Verify.** Run `bash scripts/dev_db.sh`, then `eval "$(bash scripts/dev_db.sh --export)"`. Then:

```
timeout 1500 uv run pytest -q -rs tests/unit/test_studio_draft_files.py tests/unit/test_studio_draft_files_r8.py tests/unit/test_studio_publish_files.py tests/unit/test_studio_publish_files_r8.py tests/unit/test_studio_draft_revisions_r8.py tests/unit/test_studio_draft_revisions_files_r8.py tests/unit/test_studio_file_path_cases.py tests/unit/test_studio_code_right.py tests/unit/test_studio_packages_store.py
cd workbench/control_plane && timeout 600 npx vitest run src/lib/studio/filePaths.test.ts
python3 scripts/ai_studio_rows.py check
```

No R8 test may skip.

## CE-3b, open points for its audit

The audit of CE-3b decides these five points before a build. The audit of 2026-12-04 decided them. The next section holds the answers.

1. Does a Studio build show a card to the member, as a chat build does?
2. Does a Studio build make a first run with `inputs`?
3. Does `_package_refusal` apply to the Studio form?
4. The gate. `build_tool_open` reads four switches: `tools_enabled`, `user_tool_find_enabled`, the door orgs and egress. Does the Studio form use all four?
5. How `studio_describe` and `studio_list_actions` join `SESSION_TOOLS` read only.

**Drift that the audit found.** The Gate line above names `tools_enabled` as the gate, but the code reads `build_tool_open`. It also names `STUDIO_ORGS` as a dark switch, but `G16.md` says `STUDIO_ORGS=*` is live on production. So `tools:<org>` in `MAF_CODING_SCOPE` (SBX-G1, an owner flip) is the only dark switch of a Studio build.

## CE-3b-1 decisions (audit of 2026-12-04)

**Decisions.** The audit of 2026-12-04 decided the five open points. These rules bind the build of task 4958.

- **a. The card: yes.** A Studio build shows `request_confirmation` with a Studio title, the package, the module, the read scopes and `CARD_PYPI`. The SBX-F12 scan (`_starts_after_the_card` in `tests/unit/test_user_tool_build.py`) needs the card before `start_build`. A Studio build is never inline.
- **b. The first run: no.** D245.8: a Studio build writes after a good smoke run. It does not use `_persist_refusal`, because that function refuses an empty `run_token`. A smoke-only twin keeps the same member check and the same `refusal_marked` read.
- **c. `_package_refusal`: yes.** The host package check must pass before the store write.
- **d. The gate.** The Studio form reads all four switches of `build_tool_open`, the same four as `_tool_injection._build_gate_open`. The code right (J7) is a fifth check, before the card. `_tool_injection` does not change.
- **e. The catalog tools: not in this slice.** CE-3b-2 (task 5020) adds them.

**The arguments.** `build_tool` gets three keyword arguments: `package_id`, `based_on` and `module`. Exactly one of `gap_id` and `package_id` is set, or the tool refuses.

**The inputs.** `inputs` is optional in the schema, and a Studio build does not read it. A tool build still refuses a call with no `inputs` object (§12.6 decision 11), so its fence `test_the_inputs_rule` stays as it is. The docstring tells the model to get `based_on` from `studio_files` with no path. That tool answers `"empty"` (`EMPTY_DRAFT`) for a draft with no files, and the build reads that as None.

**R5.** The org, the member and the thread come from `_chat_turn` and `_member_refusal`, never from a model argument. The build asks `members_holding_studio([member], org)` before it opens a session, and passes `studio_held`.

**The checks before the card.** The package must exist and be the member's. The member must hold the code right, and `based_on` must be fresh. A package whose live version is a stored tool refuses with `TOOL_MODULE_REFUSED_TEXT` (review of 2026-12-04), and the merge keeps its own refusal. The build checks the draft again after the card. So no stale call starts a build of 600 s.

**The seam.** `start_build` gets an `app_id` keyword for the `user_tool_runs` row. The store calls use the seam of `_persist`: `gateway.studio.packages_store` in `tenant_session(org)`. The slice adds no seam.

**After a good smoke run.** The engine closes the build first. Then it calls `merge_module_files` in `tenant_session(org)`, with the checked copy of the round that passed. Each outcome maps to one fixed model text:

- `DraftChanged`: "The draft changed during the build. Nothing was written. Read the files again for a new based_on."
- None: no package of the member has this id.
- `ToolPublishRefused`: `TOOL_MODULE_REFUSED_TEXT`.
- `CodeRefused`: the `ERROR_CODES` text of `code_off` or `code_paused`.
- `FilesLimitExceeded` or `PackageStoreError`: the cap text.

A failed smoke run and a stale `based_on` write nothing.

**The fences.**

- The new `tests/unit/test_user_tool_build_studio.py` uses a fake model and a fake broker. Its R8 part, `tests/unit/test_user_tool_build_studio_r8.py`, runs the real store merge on a scratch database. The R8 part is a file of its own, as each R8 suite of the repo is. `tests/fences.json` names it in `must_run`, beside the CE-3a R8 file.
- The SBX-F27 scan (`test_user_tool_inline_build.py`) takes the one Studio `start_build` in the body of `if _studio_form(...)`, beside its card. That start names `app_id` and no `image_only`. Each other start still takes `image_only=inline`.
- `test_only_the_merge_writes_a_module` (`tests/unit/test_studio_code_right.py`) lets `user_tool_build.py` call the merge, as the one caller outside the store.
- The SBX-F12 scan stays green, so `build_tool` stays the only caller of `start_build`. The review of 2026-12-04 made the scan pair each start with its own nearest card. The stop `if <answer> is not True:` on that answer must sit between them. So the Studio stop never covers the chat start.

**Non-goals.** No catalog tools, no store change, no `_tool_injection` change, no UI, no migration, no module run and no broker change.

**The risk.** The new keyword arguments change the schema of `build_tool` in each chat turn. The build checks the injection tests and the schema tests, and it changes a golden only when the golden records the schema on purpose.

**Files.** `packages/acb_skills/acb_skills/user_tool_build.py`, `tests/unit/test_user_tool_build_studio.py`, `tests/unit/test_user_tool_build_studio_r8.py`, `tests/unit/test_studio_code_right.py`, `tests/unit/test_user_tool_inline_build.py`, `tests/fences.json`, and this row.

**Verify.** Run `bash scripts/dev_db.sh`, then `eval "$(bash scripts/dev_db.sh --export)"`. Then:

```
timeout 1800 uv run pytest -q -rs tests/unit/test_user_tool_build_studio.py tests/unit/test_user_tool_build_studio_r8.py tests/unit/test_user_tool_build.py tests/unit/test_user_tool_inline_build.py tests/unit/test_sandbox_scope_all_orgs.py tests/unit/test_user_tool_injection.py tests/unit/test_studio_code_right.py tests/unit/test_studio_module_merge_r8.py tests/unit/test_fence_lists.py
python3 scripts/ai_studio_rows.py check
timeout 600 uv run pytest -q tests/unit/test_doc_names_resolve.py
```

No R8 test may skip.

## CE-3b-2 decisions

**Scope.** Task 5020. The build session of a Studio build gets two read-only tools: `studio_describe` and `studio_list_actions`. They are thin wrappers in `_session_tools` (`user_tool_build.py`), with the names of the chat tools, and both names join `SESSION_TOOLS`. Only a Studio build (`ToolBuild.app_id` set) gets the two tools. A plain tool build keeps `run_command` and `smoke_test` only.

**The arguments.** `studio_describe` passes `part` and `need` only. `studio_list_actions` passes `query`, `offset`, `limit` and `app`. It always sends `gaps=False` and `for_skill=False`. MAF drops each argument that the schema does not name, so the model cannot send an org, a member, `gaps` or `for_skill`.

**R5, the binding.** Each call runs as the member of the build. The org, the member and the thread of `_chat_turn` must equal those of the `ToolBuild`, and `_member_refusal` must pass. The member that the chat tools send (`studio_tools._current_user_email`) must also be the member of the build. If one check fails, the tool refuses and reads nothing.

The chat tools call the gateway as that member. So the route applies the checks of the chat: `STUDIO_ORGS`, the member's own packages and the `?app=` filter.

**The framing.** Each answer is fenced as data with `_result_text`, the frame of the first run (§6.4). The limit is `STUDIO_READ_MAX`, so a whole `studio_describe` part fits. The slice adds no second frame.

**The cap.** One build makes at most `STUDIO_READS_MAX` (12) catalog reads, across both tools. `ToolBuild.studio_reads` counts them for each build. A read past the cap answers a fixed text and reads nothing (review of CE-3b-2).

**Read only.** Neither wrapper can reach a write path. Fence: `test_user_tool_build_studio.py`, the read-only scan and its non-vacuity twin. The scan reads the wrapper bodies and each function of `studio_tools` that the two chat tools reach. The `gaps` branch is skipped, because the wrapper sends `gaps=False`.

**Non-goals.** No write tool, no store change, no `_tool_injection` change, no broker or sandbox change, no UI and no migration.

**Files.** `packages/acb_skills/acb_skills/user_tool_build.py`, `tests/unit/test_user_tool_build_studio.py`, `tests/unit/test_user_tool_build_studio_r8.py`, `tests/unit/test_user_tool_build.py` (the list of `SESSION_TOOLS`), `packages/acb_skills/AGENTS.md`, the CE-3 line of `ai_studio.md` §14, and this row.

**Done when.** A Studio build session with a fake model calls both tools and gets a framed read with the member's data. Another member's package is not visible through `studio_list_actions`, and the model cannot turn on `gaps` or `for_skill`. A plain tool build has neither tool. The read-only scan is green, and its twin proves that it can fail. R8: one case runs the wrapper against the real catalog route.

**Verify.** Run `bash scripts/dev_db.sh`, then `eval "$(bash scripts/dev_db.sh --export)"`. Then:

```
timeout 1800 uv run pytest -q -rs tests/unit/test_user_tool_build_studio.py tests/unit/test_user_tool_build_studio_r8.py tests/unit/test_user_tool_build.py tests/unit/test_user_tool_inline_build.py tests/unit/test_sandbox_scope_all_orgs.py tests/unit/test_user_tool_injection.py tests/unit/test_studio_code_right.py tests/unit/test_fence_lists.py tests/unit/test_doc_names_resolve.py tests/unit/test_studio_builder_tools.py tests/unit/test_studio_describe.py
python3 scripts/ai_studio_rows.py check
```

No R8 test may skip.

## CE-3c decisions (audit of 2026-12-04)

**Decisions.** The audit of 2026-12-04 gave GO-NARROWED for task 5021. These rules bind the build. The tier is HIGH, because the slice changes the shared package store. It adds no migration.

1. **Rule B: a revert and a rollback restore the module set of their target.** Only `merge_module_files` writes a module. So the history holds only modules that passed a smoke run (D245.8). D245.6 promises a one-step undo of a Studio build. `revert_to_revision` and `rollback` (`packages_store.py`) both call ONE new helper before any write. The helper does two checks:
   - a. When the restored map holds a module and the live version is a tool version, the helper raises `ToolPublishRefused` with `TOOL_MODULE_REFUSED_TEXT`. It uses the tool-version test of `merge_module_files`.
   - b. The helper runs `check_file_paths` on the restored map. A rollback reads the files of its target in Python on both author paths, before any write and under the existing row lock. The write stays one SQL statement (`_DRAFT_FILES_ROLLBACK_SQL`). So the store refuses a version from before CE-3a that holds `modules/x/a.ts`, and writes nothing.
   - c. `code_refusal` still runs when the restored map holds a module. The revert and the rollback call it as they do today.

   Everything else in G17 and G17b stays as it is: the revision rows, `restores`, the hashes and the lock order.
2. **Rule C: the case of `modules/`.** In `check_file_paths` and its twin `filePaths.ts`, a path whose first segment is `modules` in any case must pass `is_module_path`. Otherwise the check refuses it with `MODULE_PATH_TEXT`. The check does not normalise the path. `is_module_path` keeps `MODULES_DIR` exact, so the check refuses `Modules/x/main.py`. The shared fixture `tests/fixtures/studio_file_path_cases.json` changes the sentence of "a module folder in the wrong case". It adds `Modules/x.ts`, `MODULES/count/helper.ts` and `Modules/count/helper.ts`.
3. **The fence (R7).** `tests/unit/test_studio_code_right.py::test_only_listed_scopes_write_draft_files` holds three rules. Only `_write_draft_files`, `revert_to_revision`, `rollback` and the new helper name `_DRAFT_FILES_UPDATE_SQL` or `_DRAFT_FILES_ROLLBACK_SQL`. No other `_*_SQL` constant of the store holds both `UPDATE apps SET` and `draft_files`. No other file under `apps/` or `packages/` names the two constants. A twin test proves that the fence fails on a synthetic source. `test_only_the_merge_writes_a_module` stays green.

**Non-goals.** No route, no UI, no module delete and no module run (CE-4). No migration, and no change to `user_tool_build.py`.

**What is live (review of 2026-12-04).** Rule B is dark, because no route calls `revert_to_revision` or `rollback`. Rule C is live on each save, because it has no flag and `STUDIO_ORGS=*` is live. The save checks the whole map, and a publish checks the stored draft again. So a draft that holds a key such as `Modules/x.ts` fails its next save and its next publish. The member must rename the file first.

**Files.** `apps/services/gateway/gateway/studio/packages_store.py`, `workbench/control_plane/src/lib/studio/filePaths.ts`, `tests/fixtures/studio_file_path_cases.json`, `tests/unit/test_studio_code_right.py`, the R8 tests below, the hermetic tests whose call order changes, and this row.

**Done when.** These tests pass on a real database (R8):

- A revert to the revision before a merge drops the module. The new revision holds that file set.
- A revert to a revision that holds a module brings the module back.
- A rollback to a version that holds a module restores it.
- The store refuses a rollback to a version row from before CE-3a with `modules/x/a.ts`. The draft and the revision count do not change.
- The store refuses a revert that adds a module under a live tool version, and writes nothing.
- The save path refuses `Modules/x.ts`.
- The fence fails on a writer that is not in the list.

**Verify.** Run `bash scripts/dev_db.sh`, then `eval "$(bash scripts/dev_db.sh --export)"`. Then:

```
timeout 1800 uv run pytest -q -rs tests/unit/test_studio_code_right.py tests/unit/test_studio_file_path_cases.py tests/unit/test_studio_packages_store.py tests/unit/test_studio_draft_revisions.py tests/unit/test_studio_draft_revisions_r8.py tests/unit/test_studio_draft_revisions_files_r8.py tests/unit/test_studio_draft_files.py tests/unit/test_studio_draft_files_r8.py tests/unit/test_studio_publish_files.py tests/unit/test_studio_publish_files_r8.py tests/unit/test_app_versions_files_r8.py tests/unit/test_studio_packages_versions_r8.py tests/unit/test_studio_module_merge.py tests/unit/test_studio_module_merge_r8.py tests/unit/test_user_tool_build_studio_r8.py tests/unit/test_fence_lists.py tests/unit/test_sort_fence_lists.py
cd workbench/control_plane && timeout 600 npx vitest run src/lib/studio/ && timeout 600 npx tsc --noEmit
python3 scripts/ai_studio_rows.py check
```

No R8 test may skip.

**Before merge: production count.** Rule C refuses a stored path that the old rule took. So before the merge, an operator runs this read-only count on the production tenant database. The role must bypass RLS, or the count reads 0 for each table. A count above 0 names the stored drafts, versions and revisions that a save, a revert or a rollback now refuses.

The production count must read 0 before the merge, and the PR names it. A count on scratch slot 14 is not evidence, because that database holds no member data.

```sql
WITH paths AS (
  SELECT 'apps.draft_files' AS src, k
  FROM apps a, jsonb_object_keys(a.draft_files) AS k
  WHERE jsonb_typeof(a.draft_files) = 'object'
  UNION ALL
  SELECT 'app_versions.files', k
  FROM app_versions v, jsonb_object_keys(v.files) AS k
  WHERE jsonb_typeof(v.files) = 'object'
  UNION ALL
  SELECT 'studio_draft_revisions.files', k
  FROM studio_draft_revisions r, jsonb_object_keys(r.files) AS k
  WHERE jsonb_typeof(r.files) = 'object'
)
SELECT src, count(*) AS bad_paths
FROM paths
WHERE lower(split_part(k, '/', 1)) = 'modules'
  AND NOT (k ~ '^modules/[a-z][a-z0-9_]{0,39}/(SKILL\.md|tool\.json|main\.py|requirements\.lock|smoke\.json)$'
           AND split_part(k, '/', 2) !~ '^(con|prn|aux|nul|com[1-9]|lpt[1-9])$')
GROUP BY src
UNION ALL
SELECT 'total', count(*)
FROM paths
WHERE lower(split_part(k, '/', 1)) = 'modules'
  AND NOT (k ~ '^modules/[a-z][a-z0-9_]{0,39}/(SKILL\.md|tool\.json|main\.py|requirements\.lock|smoke\.json)$'
           AND split_part(k, '/', 2) !~ '^(con|prn|aux|nul|com[1-9]|lpt[1-9])$');
```

A revision keeps its files in `studio_draft_revisions.files` (jsonb), beside `files_sha256`. The manifest column holds no files. The count ran on scratch slot 14 on 2026-12-04, and it gave `total | 0`. The owner ran it on production on 2026-12-04, and it gave `total = 0` (answer a2b3e9c0 on task 5021).
