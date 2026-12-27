# E9c

Tier: HIGH. The audit of 2026-12-04 raised it from STD. The provider reads Studio records for a member through the row rules and `hide` (C8a), and it edits the shared needs registry of the bell and My Day

Gate: AGENT-SAFE. After E9a. The flip of `STUDIO_TIMER_BELL_ORGS` is OWNER-GATE `enforcement-flip`, after the owner preview (D218)

## What

🔨 BUILT, dark (2026-12-04, task 3123)

**The bell of a timer near its end** (task 3123). Design: a needs provider of the shell names each record whose timer ends soon, and the shell bell shows it (D89, R9: no bell of its own). **Not in this slice:** the pause clock (E9b) and working hours (E9d).

**Audit (Opus, 2026-12-04, on `21c2912503`).** Verdict GO-NARROWED: E9c-1 is the backend and the bell kind, dark behind a new flag. A first build of 2026-11-15 was lost, and its review findings P1 to P4 are in the decisions.

## E9c-1 — decisions

1. **The rule.** The timer rule gets two optional keys, `warn_before` and `person`. `warn_before` is an int of seconds, from 60 to 604800. A bool is refused. `person` is the key of a hot, single `person` field of the object. The recipient of a record is the address in that field. The two keys come together or not at all. A saved rule without them parses as before (R6). No migration.
2. **No re-arm.** `timer_print` and `crud._trigger_identity` do not change. A new `warn_before` or `person` does not re-arm a breach trigger.
3. **The flag.** `STUDIO_TIMER_BELL_ORGS` is new, empty by default. Its one reader is `routes/studio/flags.timer_bell_allowed(org)`. With the flag off, or the org off `STUDIO_ORGS`, the provider raises `SourceAbsent` and sends no SQL. The badge then counts nothing for it (P1 of the lost build).
4. **The source.** A new needs source `studio_timers` in `routes/shell/needs.py`, with the kind `timer_soon` and the app `studio`. It registers after `studio` and before `providers`. It has no signals.
5. **The kind.** `timer_soon` goes in `KIND_ORDER` right after `overdue`, oldest due first. It is not a yielding kind.
6. **The read.** `objects_store.timers_soon(db, viewer, *, limit, package_of)`. One read of the store lists the timers with a `person` key. When it finds none, the read ends (P2). That poll sends four statements. One reads the store. Three read no table: they read, set and restore the LOCAL `statement_timeout`. It reads at most `MAX_BELL_TIMERS = 10` timers, sorted by package, object and rule. Past that it sets `capped`. For each timer, one read finds the rows where the person value is the viewer, the due time is in `(now(), now() + warn_before]`, and no pause value is set. The DB clock decides.
7. **Visibility, fail-closed.** The read skips a package unless `access.member_package` resolves it. It skips a paused and an archived package, for the owner too (task 6798, `timer_bell.reach`). It skips an object when the viewer's scope does not read it, or when the due field or the person field may be hidden. It adds the row-rule SQL when the scope is row-bound. The title comes from `record_titles(viewer=)`, else "A record of <object label>". The item holds no field value. A new `gateway/studio/timer_bell.py` opens the tenant session, and `needs.py` writes no SQL.
7a. **An install viewer (review P1, 2026-12-04).** `member_package` gives the owner's draft or the `InstalledApp` of an install. An install viewer reads only the objects and fields of the installed version. The record doors of `invoke.py` do the same. The read skips an object that the version does not declare. It skips a timer when the version does not declare the due, person or pause field. The title takes only the keys of that version (`only_keys`). With no text field there, the title rule of REL-R1 takes the first field of the version.
8. **A pause.** A record in a pause shows no item.
9. **The time budget (P3).** The whole read runs under one `_time_limit` of `TIMER_BELL_TIMEOUT_MS = 1000`, less than the provider timeout. This includes the list and each package check. Before a package check, the read sets the LOCAL timeout to the time left, and never less than 50 ms. A timeout reads `failed`.
10. **`next_edge` (P4).** The earliest of two times: the due time of the first shown row, and the `due - warn_before` of the next record not yet in the window. Known limit: a record that leaves a pause, or a write that does not bump the feed version, waits for the feed cache TTL (600 s).
11. **The item.** Its id is `studio-timer:<pkg>:<object>:<rule>:<record>`. Its href is `/studio/package-preview?pkg=<pkg>&ro=<object>&rec=<record>`.
12. **The client.** `timer_soon` joins `NeedsKind`, `KIND_ORDER` and `KIND_LABELS` ("Timer ends soon") in `needs.ts`. `studio` joins `NeedsApp`. The client lines ship in the same PR as the server kind. `navigation_shell.md` §7.2 gets a row.
13. **Defaults taken by the lane, for the owner preview.** The row leaves the bell at the due time, because E9a owns the breach. `MAX_BELL_TIMERS` is 10.
14. **Known limits (review of 2026-12-04).** For an install viewer, the bell rule (`warn_before`, `person`, `pause`) comes from the draft row. So a draft edit can send a row that the live version would not send. The row still shows only the record id, the due value and the declared title, and the record doors show the same. The fallback title uses the draft label of the object, because the installed manifest holds no label. A timeout inside a package check skips the package and does not read `failed`. Each of these fails closed.

**Files.** `acb_common/studio_rules.py`, `acb_common/flag_registry.py`, `gateway/studio/objects_store.py`, `gateway/studio/timer_bell.py` (new), `gateway/routes/studio/flags.py`, `gateway/routes/shell/needs.py`, `workbench/control_plane/src/lib/shell/needs.ts`, `.env.example`, `docs/flag_reload.md`, `navigation_shell.md` §7.2.

## Done when

- With the flag on, the named member gets one `timer_soon` row for a record inside the window. After the due time, the record has no row.
- A member who is not named gets no row. A record outside a row rule gets no row. A record whose due or person field is hidden gets no row.
- A record in a pause gets no row. A record of org B never reaches a member of org A.
- With the flag off, the source reads `absent`, sends no statement and adds 0 to the badge.
- With no timer rule in the org, the read is one statement.
- `next_edge` is the earliest entry or exit time.
- Four captures and the owner preview come before the flip.

## Fences

- `test_studio_rules.py`: the parse, the fit and the old rule. It must fail when the pair check goes, when a `many` person field or a bool passes, and when `timer_print` changes.
- `test_shell_needs.py`: the flag off gives `absent` with no store call, and the registry order. A new test holds each server kind in the client `KIND_ORDER` of `needs.ts`, so it fails when the client line goes (the P1 class).
- `test_flag_reload.py`, `test_flag_registry.py` and `test_flag_doc_sorted.py` for the flag.
- `needs.test.ts` keeps a `timer_soon` row.
- R8 `test_shell_needs_r8.py` (`_DB_GATE`, `--must-run`): two orgs, a row rule, `hide`, a pause, the window edges, one statement with no timer, and a timeout that reads `failed`. It must fail when the row-rule SQL goes, when the person filter goes, and when the app clock replaces the DB clock.

## Verify

```
uv run pytest tests/unit/test_studio_rules.py tests/unit/test_shell_needs.py tests/unit/test_flag_reload.py tests/unit/test_flag_registry.py tests/unit/test_flag_doc_sorted.py tests/unit/test_workflows_timer_scan.py
export METORITE_SCRATCH_SLOT=18; bash scripts/dev_db.sh; eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_shell_needs_r8.py tests/unit/test_workflows_timer_r8.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/shell
```
