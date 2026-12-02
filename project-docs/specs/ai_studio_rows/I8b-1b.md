# I8b-1b

Tier: HIGH

Gate: AGENT-SAFE. After I8b-1a. Rung 7, demo task 3167

## What

🔨 **BUILT, dark (2026-12-01), task 3276.** **The Needs-you item of an ask.** Backend only. No migration, no UI and no new flag. The table comes from I8b-1a (`integration_attention`, migration 449 at build).

**The source.** `_connection_asks` in `routes/shell/needs.py` is the needs source `integrations`. It registers right after `email` and before `studio`. Its gate is `feature:integrations` and the right `integrations:manage` (`permission`).

**The two flags.** The source raises `SourceAbsent` unless `STUDIO_ORGS` and `STUDIO_CONNECTION_GATE_ORGS` both hold the org. With either flag off, the source reads `absent` and sends no SQL.

**The rows.** The source reads `attention.open_asks(org)`, with the org from the session (R5). It groups the asks by provider, and it gives one row for each provider (dispatcher decision). The row has the id `integrations:ask:<provider>`, the app `integrations` and the kind `connection_ask`. `act` is null, and `href` is `setup_href_for(provider)`.

**The words.** The title is "Connect <provider label>". The detail gives the count of the askers and names no member (§8.2 rule 8). `at` is the oldest ask of the provider. The rows stop at 15. The source is `capped` past 15 rows or on a full read of 200 asks.

**The kind.** `connection_ask` sits in `KIND_ORDER` right after `approval`, the oldest first, and it yields to the member's own work (`YIELDING_KINDS`). Its feed base is 57, its group is `needs_you`, and its Reach class is `none`. It gives no feed signal. `MAX_KINDS` is now 33. `navigation_shell.md` §7.2 records the amendment.

**Files:** `routes/shell/needs.py`, `routes/shell/feed_rank.py`, `routes/shell/feed.py` (the why line), `reach/classes.py`, `routes/shell/prefs.py`, and one label in `FEED_KIND_LABELS` (`src/lib/shell/feed.ts`). `test_feed_task_kinds.py` demands a label for each kind.

**Fences:** `TestTheConnectionAskSource` in `tests/unit/test_shell_needs.py` and in `tests/unit/test_shell_needs_r8.py` (R8). The source lists in `test_shell_needs.py`, `test_shell_feed.py`, `test_shell_feed_r8.py`, `test_my_day_cache_r8.py` and `fixtures/my_day_feed_golden.json`. The tables in `test_feed_rank.py`, `test_feed_fold_fingerprint.py`, `test_kb_my_day.py`, `test_my_day_prefs.py` and `test_reach_plan.py`.

**Verify:** `uv run pytest tests/unit/test_shell_needs.py tests/unit/test_shell_needs_r8.py tests/unit/test_shell_feed.py tests/unit/test_feed_rank.py tests/unit/test_feed_fold_fingerprint.py tests/unit/test_kb_my_day.py tests/unit/test_my_day_prefs.py tests/unit/test_reach_plan.py -p no:xdist -rs`. Run `bash scripts/dev_db.sh` first, so the R8 class runs and does not skip.

**Trap 1: the badge counts a row that the client drops.** `isItem` in `needs.ts` drops a kind that is not in its `KIND_ORDER`, so the client shows no row. But the bell badge reads the `total` of the server, and that count holds the row. So an admin sees a badge with no row. **Closed by I8b-2 (2026-12-02, task 3298):** `connection_ask` is now in the `KIND_ORDER` of `needs.ts`, so the row shows. Do not put a real org on either flag before I8b-2 reaches production.

**Trap 2: the feed cache.** With `MY_DAY_CACHE` on, the `/shell/feed` cache can hold the row for up to 600 s after a connect, because a connect bumps no version. The acceptance holds on `GET /shell/needs`.

## Done when

An admin who holds `integrations:manage` gets one `connection_ask` row for each provider with an open ask, with the count of the askers. A member without the right gets the source `absent`. A connect removes the row at the next `GET /shell/needs`.

A withdraw by the last asker removes it too. With either flag off, the source is `absent` and sends no SQL. R8: an admin of org B gets no row for an ask of org A
