# J3b

Tier: HIGH

Gate: AGENT-SAFE. **The owner decided on 2026-11-11 (task 1201, the recommended defaults).** The cap is 500 credits for each run and for each build. The run cap is the per-run ceiling of the Console (WS-31). A build is one chat session that edits one draft. The cap stays inert until `CUSTOMER_CONSOLE_SPEND_GATE` is on. A cap flip is gate `enforcement-flip`. **J3b-1 (metering fence) is built in this PR.** `test_studio_model_calls_metered.py` fails when a Studio model call skips the metered seam. **J3b-2 is specified below.** The owner chose option A on 2026-12-02 (answer `de82f03d`): a new `X-CC-Build` header and a nullable `usage_event.build_id` column

Status: **J3b-1 is BUILT.** **J3b-2a is BUILT, dark (2026-12-02, task 1201, PR 3568).** Migration `040_usage_build.sql` adds the column. The cap stays inert until the spend gate is on. **J3b-2b is BUILT, dark (2026-12-04, task 1201, PR 3573):** the `credit_cap` code and its words, the single-question `ask` decide tool carries `build_id`, and the gateway `/v1/embeddings` route forwards `X-CC-Build`.

## What

**The credit caps.** A cap for each build and each run, and a `usage_event` row for each model call (§9 item 6)

## Done when

A build stops at its cap. Each model call writes one `usage_event` row

## J3b-2 — the build key and the build cap

Verified against `origin/main` `186a9faa64` on 2026-12-02. **Owner decisions:** 2026-11-11 (task 1201) and 2026-12-02 (task 1201, answer `de82f03d`, option A).

### What is built today

- **The run key.** `acb_llm.attribution.attribution_headers` sends `X-CC-Run` from the `run_id` of the run context (`packages/acb_llm/acb_llm/attribution.py`). The chat route sets that `run_id` once for each turn (`routes/agent.py`, `run_id = req.run_id or str(uuid.uuid4())`). The executor binds it with `bind_run_context` (`orchestrator/executor.py`, the stream path).
- **The two hops.** `gateway/routes/v1_compat.py` forwards `X-CC-Run` on the stream hop and on the buffered hop. `acb_auth.console_resolve._attribution_headers` writes it on the request to the Console.
- **The Console.** `customer_console/auth.py` reads `X-CC-Run` into `Caller.run_id` on both arms. `main._spend_refusal` sums `store.run_spend` for `(organization_id, run_id)` and compares the sum with `credits.RunCeiling` (500 credits). At the ceiling it answers 403 with `reason: run_ceiling_exceeded`. Then `_record_refusal` writes one `usage_event` row with that reason.
- **The gate.** `_spend_refusal` runs only when `CUSTOMER_CONSOLE_SPEND_GATE` is on. With the gate off, the Console refuses nothing and records each call.
- **What the chat shows today.** `acb_llm.run_errors.classify_status` maps each 403 to `permission`. The chat shows "Not allowed. ... Ask an admin of your organization." The member cannot tell a cap from a missing right.
- **What is missing.** A chat build has many turns, so it has many run ids. No key joins the turns of one build. So no sum can stop a build at 500 credits.

### Slices

- **J3b-2a — the build key, the column and the cap (HIGH). 🔨 BUILT, dark (2026-12-02).** Decisions 1 to 8. No UI. Rung 2, demo: the Console's usage rows of a Studio session share one `build_id`.
- **J3b-2b — the `credit_cap` message (STANDARD).** Decision 9. It needs J3b-2a. The code and its words land in one PR, because `tests/unit/test_run_errors.py` fails when the two lists disagree.

### Decisions

1. **The header.** The new header is `X-CC-Build`. It does not reuse `X-CC-Run` (owner, option A). `acb_llm.attribution.BUILD` and `acb_auth.console_resolve.BUILD_HEADER` both name it. A test pins the two spellings.
2. **The value.** The build key is `b-` and the first 32 hex characters of `sha256(<tenant org id> + "\x1f" + <chat session id>)`. The tenant org id comes from the bound tenant of the run. The session id is the `thread_id` that the chat route already checked: the room check, `refuse_run_of_another_org` and `assert_can_run_agent_in_session`. The key never names a session, and two orgs never share a key.
3. **Tenant safety (R5).** The executor derives the key on the server. It never reads a build id from the request body, the page facts or a header from the browser. The browser cannot reach `/v1`, because `/v1` needs the LLM key of the box. A new session is a new build by the owner's definition, so a member who opens a new chat starts a new cap.
4. **Where the gateway sets it.** `acb_llm.attribution.build_scope(key)` sets a `ContextVar`, as `run_ceiling_scope` does. It is not a run-context key, so no request can set it, and the key reaches no log line. The executor stream path opens the scope after `_apply_pack_turn`, next to `_derive_ctx(**_pack_apply.context())`. It opens the scope only when two things are true: `"studio"` is in `_pack_apply.record.slugs`, and `await _studio_member_open()` (`_tool_injection.py`) is true. The slug alone is not proof, because `_drop_pack_unless_studio` loads it as an empty pack for an org that is not on `STUDIO_ORGS`. The generator resets the scope in its `finally`, with the fallback of `run_ceiling_scope`. `attribution_headers` adds `X-CC-Build` when the scope is set. So `attributed_openai` and `attributed_copilot_provider` carry it with no other change. `routed.run_attribution` adds `build_id` too, for an in-process routed call. It adds the key only when it has a value. Two callers pass that dict as keyword arguments into `acb_llm.decide` (`decide_tools._decide_attribution` and `gateway/decide_features.py`). So `acb_llm.decide` gets `build_id=None` and passes it to `decide_on_console`. All five `console_resolve` helpers take `build_id`: chat, stream, decide, embeddings and transcribe.
5. **The column and the index.** A new Console migration, `infra/customer_console/<NNN>_usage_build.sql`. NNN is the next free number at build time (R1). On 2026-12-02 open PR #1793 holds 039, so this slice books 040. `premerge.sh` and lane-merge renumber at merge. The file does three things:
   - `ALTER TABLE usage_event ADD COLUMN IF NOT EXISTS build_id TEXT`. Nullable, no default, expand only (R6). Old code writes no value, and each old row reads NULL.
   - `CREATE INDEX IF NOT EXISTS usage_event_build_idx ON usage_event (organization_id, build_id) WHERE build_id IS NOT NULL`. This is the shape of `usage_event_run_idx` (migration 003).
   - It widens the CHECK `usage_event_refusal_reason_known` (migration 020) to admit `build_cap_exceeded`. A guarded `DO $$` block drops and adds it. The guard skips the block when `pg_get_constraintdef` of the CHECK already holds `build_cap_exceeded`. The ladder has no ledger and replays each file on each deploy, so an unguarded block scans `usage_event` under ACCESS EXCLUSIVE at each release. A wider CHECK admits each old row. A later migration that widens this CHECK must keep `build_cap_exceeded` in its list.
   The Console plane has no RLS by design (`001_customer_console.sql`). So this file adds no policy. Tenant safety is the `organization_id` clause of decision 6.
6. **The sum and the check.** A new `store.build_spend(conn, *, org_id, build_id)` returns `COALESCE(SUM(billed_credits), 0)` `WHERE organization_id = :org AND build_id = :build`. `org_id` is the org that the credential resolved (`Caller.organization_id`), never a header. A new `credits.BuildCap` holds `max_credits = Decimal(500)`. `credits.decide_build_cap(spent, cap)` refuses when `spent >= max_credits`. `_spend_refusal` asks in this order: the balance, then the run ceiling, then the build cap. At the cap it answers 403 with `{"reason": "build_cap_exceeded", "build_id", "spent_credits", "cap_credits"}`. `_REFUSAL_REASONS` gets the new slug. No header can raise or lower the build cap in this slice.
7. **Each call writes one row.** `Caller` gets `build_id`. `organization_from_key` and the deployment arm of `organization_from_key_or_deployment` read `x_cc_build`. The three writers of `store.record_usage` pass it: the served call, `_record_refusal` and `POST /usage/record` (`UsageRequest.build_id`). A refused call writes its row with the build id. The Console refuses a value that does not match `b-[0-9a-f]{32}` with 400 `build_id_invalid`. It parses the header at the point where `_run_ceiling_of` parses `X-CC-Run`, after the credential checks. The 400 holds with the gate off. It never drops a bad value, because the call would then pass with no cap.
8. **Gate off: record only.** With `CUSTOMER_CONSOLE_SPEND_GATE` off, the Console refuses nothing except a malformed header. It writes `build_id` on each row. This slice adds no flag. The owner flips the cap with the spend gate, and that flip is gate `enforcement-flip`. ⚠️ The flip also turns on the balance gate and the run ceiling. The build cap cannot go live alone.
9. **The message (J3b-2b).** `RUN_ERROR_CODES` gets `credit_cap` (append only). `run_errors._code_of` reads the body of a 403 (`exc.body`, then `detail.reason`). The code is `credit_cap` when the reason is `build_cap_exceeded`. RUN-CEIL-1 (task 4718) gave `run_ceiling_exceeded` the code `answer_cap`. Each other 403 stays `permission`. `workbench/control_plane/src/lib/runErrors.ts` gets the words, with `retry: false`. Proposed copy, for the design review: title "Credit cap reached". Body: "This build used its 500 credits, so Mira stopped. Your draft is saved. An admin can see the spend in Settings, Billing." A Copilot SDK call that gives no body stays `permission`.

### Non-goals

- A header that lowers the build cap.
- A cap on the coding engine session of D245 (`acb_skills/user_tool_build.py`) when it runs in a task of its own. That session keeps the run ceiling only. The "build session" of `ai_studio.md` §6.6 is that engine, not the build key of this slice.
- A cap on an app run (`routes/apps/runtime.py`). The run ceiling covers it.
- A new flag. A spend page for one build.

### Known limits

- **A turn that loads `studio` in the middle of the turn binds no key for that turn.** A `ContextVar` set in a tool task does not flow back to the agent loop. The pack is sticky, so the next turn binds the key. The run ceiling covers that first turn.
- **One session that edits two drafts is one build.** The owner's definition says one session edits one draft.
- **Parallel calls can pass the cap by the cost of the calls in flight.** The build sum takes no lock, as with the run ceiling. The cap is a tripwire, not a budget.
- **The index build takes a lock.** A plain `CREATE INDEX` on `usage_event` blocks inserts while it scans. The test ladder runs each file in a transaction, so `CONCURRENTLY` fails there. Production runs `psql -f` with no `-1`. Migration 003 made the same choice. Count the `usage_event` rows in production before the release.
- **A member can start a new cap with a new session.** The route accepts a new `thread_id`. The owner's definition accepts this.
- **A holder of the LLM key of the box can send any `X-CC-Build`.** The mutation sandbox and the agents hold it. The key still stays inside their own org.
- **The run key stays client-chosen.** `routes/agent.py` takes `req.run_id` from the client. The build key avoids this by derivation on the server. This slice does not change the run key.

### Files

**J3b-2a:**

- `infra/customer_console/<NNN>_usage_build.sql` (new)
- `apps/services/customer_console/customer_console/credits.py`: `BuildCap`, `decide_build_cap`, `BUILD_ID_INVALID`, `parse_build_id`
- `apps/services/customer_console/customer_console/store.py`: `build_spend`, and `build_id` in `record_usage`
- `apps/services/customer_console/customer_console/auth.py`: `Caller.build_id`, `x_cc_build` on both arms
- `apps/services/customer_console/customer_console/main.py`: `_spend_refusal`, `_REFUSAL_REASONS`, the `record_usage` calls, `UsageRequest`, `POST /usage/record`
- `packages/acb_llm/acb_llm/attribution.py`: `BUILD`, `build_scope`, `build_key`, `attribution_headers`
- `packages/acb_llm/acb_llm/routed.py`: `run_attribution`
- `packages/acb_auth/acb_auth/console_resolve.py`: `BUILD_HEADER`, `_attribution_headers`, the `build_id` argument of each Console call
- `apps/services/gateway/gateway/routes/v1_compat.py`: both hops forward `x-cc-build`
- `apps/services/orchestrator/orchestrator/executor.py`: the stream path opens `build_scope` after `_apply_pack_turn`
- `packages/acb_llm/acb_llm/decide.py`: `decide(..., build_id=None)`
- `project-docs/specs/ai_metering_and_analytics.md` §8.1: a row for the slug `build_cap_exceeded`

**J3b-2b:**

- `packages/acb_llm/acb_llm/run_errors.py`
- `workbench/control_plane/src/lib/runErrors.ts`
- `packages/acb_skills/acb_skills/decide_tools.py`: gap 1 of the J3b-2a review, `_attribution()` adds `build_id` when the build scope holds one
- `apps/services/gateway/gateway/main.py` and `kb_index/embed.py`: gap 2 of the J3b-2a review, `/v1/embeddings` forwards the raw `X-CC-Build` as `build_id`

### Done when

- **J3b-2a.**
  - A Studio turn sends `X-CC-Build`. A chat turn without the `studio` pack sends no `X-CC-Build`.
  - An org that is not on `STUDIO_ORGS` sends no `X-CC-Build`.
  - A call that passes `run_attribution()` into `acb_llm.decide` inside the build scope does not raise.
  - A second run on the same task carries no key.
  - Two turns of one session send the same key. A second session sends a different key.
  - With the gate on, a build at 499.99 credits passes, and a build at 500 gets 403 `build_cap_exceeded`. The provider is not called.
  - The refusal writes exactly one `usage_event` row with `build_id` and `refusal_reason = 'build_cap_exceeded'`.
  - With the gate off, the same call passes and its row has `build_id`.
  - Org B, with the same build id, sees none of the spend of org A.
  - A bad `X-CC-Build` gets 400 `build_id_invalid` and writes no row.
  - The migration applies two times with no error. The run ceiling and its tests do not change.
- **J3b-2b.** At the build cap, the Studio chat shows the `credit_cap` card, and a retry does not start. Since RUN-CEIL-1 (task 4718), a run ceiling refusal shows the `answer_cap` notice (`chat_failure_modes.md` §4.8b). Each other 403 still shows `permission`.

### Fences (R7)

- **New, hermetic: `tests/unit/test_build_key_header.py`.**
  - Both packages spell the header one way.
  - `build_key` uses the bound tenant and the thread id, and gives the same key for the same pair.
  - The scope stamps each request and ends with its block. A Copilot provider gets the key.
  - The builder omits `None`, and both hops forward the raw value.
  - `test_only_the_executor_binds_the_build_scope`: an allow-list of the one caller of `build_scope`, in the shape of `_BINDERS` in `test_run_ceiling_header.py`.
- **R8, real Postgres: `tests/unit/test_customer_console_sql.py::TestBuildSpend`.**
  - The sum is 0 with no row.
  - The sum is per org, and a refused row does not change it.
  - The column is nullable, and the index is in `pg_indexes`.
  - The CHECK admits `build_cap_exceeded` and refuses a slug that it does not know.
- **R8, real Postgres: `tests/unit/test_customer_console_router.py::TestTheBuildCap`.** The HTTP cases of "Done when".
- **Hermetic: `tests/unit/test_customer_console_credits.py::TestTheBuildCap`.** `decide_build_cap` at 499.9999, 500 and 500.0001. `parse_build_id` refuses an empty value, a value in upper case, a value that is too long and a full-width digit.
- **J3b-2b: `tests/unit/test_run_errors.py`.** The two lists agree. A 403 of the build cap gives `credit_cap`, and one of the run ceiling gives `answer_cap`. A 403 with no body gives `permission`.
- **Stay green with no edit:** `tests/unit/test_studio_model_calls_metered.py`, `tests/unit/test_run_ceiling_header.py`, `tests/unit/test_usage_attribution.py`.

**Mutations (verify red first, R8: money and tenancy).** Run each one by hand, and record it in the docstring of the fence:

- Remove `organization_id = :org` from `build_spend`: the org B case goes red.
- Change `>=` to `>` in `decide_build_cap`: the case at 500 goes red.
- Call the build check with the gate off: the gate-off case goes red.
- Derive the key from the request body: the hermetic derive case goes red.
- Drop `build_id` from `_record_refusal`: the refusal row case goes red.

### Verify with

```text
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest tests/unit/test_customer_console_sql.py tests/unit/test_customer_console_router.py -p no:xdist
timeout 600 uv run pytest tests/unit/test_build_key_header.py tests/unit/test_customer_console_credits.py tests/unit/test_run_ceiling_header.py tests/unit/test_studio_model_calls_metered.py tests/unit/test_usage_attribution.py
timeout 600 uv run pytest tests/unit/test_system_one_tool.py tests/unit/test_shell_intent.py tests/unit/test_kb_embed_sweep.py
timeout 600 uv run pytest tests/unit/test_run_errors.py
uv run python scripts/affected_tests.py --run
```

**Gate.** AGENT-SAFE to build. The flip of `CUSTOMER_CONSOLE_SPEND_GATE` is OWNER-GATE (`enforcement-flip`).
