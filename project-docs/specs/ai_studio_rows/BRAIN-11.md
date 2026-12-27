# BRAIN-11

Tier: HIGH. The provider reads Studio records for a member through the row rules, the hidden fields and the sensitivity levels. It also edits the shared My Day registry

Gate: AGENT-SAFE to build dark. After E9c-1, SHARE-2b and REL-R4a, which are on main. The owner adds `studio_late` to `MY_DAY_PROVIDERS` (OWNER-GATE `enforcement-flip`, D218)

Task: 6597

## What

**My Day shows a Studio record that is late and waits on the member, with the name of its customer.** Example: the card "Claim 42" says "5 days late. For Acme Ltd. Due on 20 Dec."

**No migration, no new manifest key and no new flag.**

1. **The opt-in is the bell timer of E9c-1.** The app opts in with a `timer` rule that has `person`, `warn_before` and `pause`. `field` is the due time. `person` names the member. `pause.in` names the stages in which nobody waits, such as closed and paid. A timer with no `pause` gives no card, because a closed record would stay late for all time.
2. **The source.** `studio_late` joins `REGISTRY` through `needs.register`. Its values are `needs=False`, `gated=True`, `features=("studio",)`, `app="studio"` and the kind `record_late`. It registers in `feed.py`, beside `idle_work`. The bell does not change. With `STUDIO_ORGS` off for the organization, it raises `SourceAbsent` and sends no SQL.
3. **The first read is one statement for all apps.** `objects_store.late_timers(db, viewer, *, limit)` answers the timers that hold a late record of the member. It starts from the hot row of the person field. A record counts when its due time is in `(now() - 90 days, now()]` by the DB clock and no pause value holds. With no such timer, the read ends there. It lists at most 200 timers, with no right checked yet, so its count never reaches the member. A full list writes one log line with a count.
4. **The app.** `app_index.live_apps` gives the apps of the member in one call. It leaves out a paused app, and each install that `visible_installs` does not show. The provider also drops an owned app with the status `archived`. The app must meet its connections (`invoke._needs_connection`), as at the door.
5. **The running version decides.** The rule comes from the published version for the owner, and from the installed version for a viewer. An older installed version with no such rule gives no card. The version must declare the object, a read action on it, and the due, person and pause fields.
6. **The rights stay in the store.** `objects_store.late_records` reads the timers of one object with `_view`, `maybe_hidden`, `check_rules_fit` and the row-rule SQL, as `timers_soon` does. Move the shared steps of `timers_soon` into one helper, and make no copy. The viewer comes from `row_viewer` with no surface, so no sensitive value leaves the store. A changed access gives no card. A hidden or sensitive pause field gives no card too, because the card would show when somebody closes the record. The bell does not check that field.
7. **The title and the link id.** `read_records_by_id` reads the found records once, as the same viewer. An install viewer gets only the fields of the installed version (`project_record`). The title is `record_title`, or "A record of <object label>".
8. **The linked name.** The link is the first relation field of the version that points to one CRM record or one task. The provider closes its session first. Then it asks the reader of the owning app, as the member. It uses `invoke.CORE_NAME_SOURCES`, `_core_source` and `_core_read`, so no second map exists. The read needs `STUDIO_CORE_NAMES_ORGS`. A record that the member cannot open gives no name, and the card does not say that a link exists.
9. **The card.** The id is `studio_late:<package>:<object>:<record>`. The id rule refuses a hyphen. A record with two late timers gives one card, for the oldest due time. The card goes in "Needs you". `feed_rank.BASE` gives it 42, and its reach class is `none`, so it sends no push. `classes.OFF_WHATSAPP` keeps it out of the WhatsApp brief. Its one act opens the record through `needs.timer_href`. The facts are `due_at` and `linked`.
10. **The words.** `feed.why` counts the days between the local due date and the local today, in the zone of the feed. The days and the customer come first, because a phone cuts the line. The same day reads "Late since 14:00 today." No model writes a word. The linked name stays out of `feed_decide.STATE_FACTS`. The chat of the member reads the line of the card through `home_read`, as untrusted text.
11. **The limits.** The app and the running version drop timers first. Then the source opens each object one time, for all its timers. An object that the member may not read takes no place. The source walks the records of at most 30 objects, and it stops after 10 that give a visible record. A log line counts the objects that the limit of 30 leaves out (task 6860). `capped` comes only from records that the member reads. The source gives at most 15 cards (`PER_APP`), with the oldest due time first, so a dismissed card makes room. One budget of 1,000 ms binds the statements of the store, and the outer limit is 200 ms longer. One limit of 500 ms binds the names. A fault or a timeout of the store gives no card. The source then reads `failed` in the answer. When only the names fail, the card stays and has no name.
12. **The cache.** The why key joins `cache.COUNTDOWN_WHY_KEYS`. So the card goes at most 60 seconds after somebody closes the record.

**The same record twice.** The bell shows a timer before its due time, and this source shows it after that time. The two conditions never hold together for one timer. No other My Day source and no Prepared Work slice reads a Studio record on 2026-12-25.

**Known limits.**

- The first read uses the rules of the newest publish. An install on an older version can miss a card when the newer rule names other fields.
- A record that turns late shows after at most 600 seconds, the life of the feed cache.
- A workflow of E9a can make a task for the same breach. The task and the record then give two cards.
- A record that is more than 90 days late gives no card.
- One slow app drops the cards of the other Studio apps, because all apps share one budget.
- Timers of one object with one person field and one pause share a walk. With 50,000 closed records of the member that were due in the last 90 days, ten such timers take 0.32 s of the 1.0 s (measured 2026-12-26, task 6860). Each other pause or person field adds one walk to each of the two reads. So three groups of timers over so many records reach the budget, and the source then reads `failed`.
- An app that the member cannot open can still make the first read slower.

## Not in scope

- **A `date` field (BRAIN-11b).** A timer takes a `datetime` field only. A date needs a change of `_fit_timer`, a refusal in the workflow scan, and the zone of the member in the SQL.
- A record with a person and no date. A person field with many members.
- The bell, a push, a mail or a WhatsApp message.
- The graph. It is one night old, it needs `GRAPH_STUDIO_ORGS`, and it needs the relation field as evidence.
- The name of a project, a person or a record of the same app.
- An act that changes the record from the card.

## Done when

1. A record that names Ana in `person`, 5 days late, gives Ana one card with "5 days late" first. Ben gets none. Without the person filter, the test is red.
2. A record in a pause value gives no card, and neither does a timer with no `pause`. Each test is red when its check goes.
3. A record that is due in one minute gives no card. The DB clock decides. The test is red when the app clock decides.
4. R8: a record outside the row rule of Ana gives no card. The test is red when the row-rule SQL goes.
5. R8: a hidden due, person or pause field gives no card. A hidden or sensitive title gives "A record of <label>". A hidden or sensitive relation gives no linked name. Each test is red when its check goes.
6. R8: Ana reads the company in the CRM, and the card names it. Cy holds the same role in the app, but the CRM refuses him. His card has no name and no id of the company. The test is red when the read runs as the owner of the app.
7. R8: a record of organization B gives no card to a member of another organization. The test runs on the app role, so RLS binds it.
8. R8: a paused app, an archived app, a draft with no published version and a removed install give no card. The owner of a paused app gets none too.
9. R8: an installed version 1 with no bell timer gives no card, also when version 2 has one. The test is red when the stored rule decides.
10. A member without `feature:studio` gets `absent`, and the provider does not run.
11. With `studio_late` not in `MY_DAY_PROVIDERS`, the feed answer equals the golden file, byte for byte. The bell answer is equal with the source on and off.
12. A record before its due time shows in the bell only. After that time it shows in My Day only. Two late timers of one record give one card. Eleven late timers in apps that Ana cannot open hide no card, and `capped` stays empty.
13. R8: 200 apps with a bell timer and no late record cost one table read. Give the object 200,000 records, and give Ana 50 of them. Each of the two reads then ends in 300 ms on the scratch database.
14. A store timeout gives `failed` and no card. A CRM fault gives the card with no name. Both leave the other cards in place. A test fails when `linked` joins `feed_decide.STATE_FACTS`.
15. Two members in Asia/Kolkata and America/New_York read the days of their own local dates.
16. `MAX_KINDS` is 43, and a member can mute `record_late`. `ops_logs.FEED_SOURCES` holds `studio_late`.
17. Four captures show the card: light, compact, a changed accent and mobile. The owner sees them before the flip.

## Paths

- `apps/services/gateway/gateway/studio/objects_store.py`: `late_timers`, `late_records` and the shared helper
- `apps/services/gateway/gateway/studio/late_records.py` (new): the session, the apps, the titles and the names. It writes no SQL
- `apps/services/gateway/gateway/routes/shell/feed.py`, `feed_rank.py`, `prefs.py` and `cache.py`
- `apps/services/gateway/gateway/reach/classes.py` and `reach/plan.py`, `brief/gather.py`, and `rules_of` in `package_host/viewer.py`
- `deploy/gcp/ops_logs.py`: one id in `FEED_SOURCES`
- `workbench/control_plane/src/lib/shell/feed.ts`: the label "Late"
- `apps/services/gateway/AGENTS.md` and `project-docs/specs/my_day_feed.md` §5: the new source and kind
- `tests/unit/test_feed_studio_late.py` (new) and `tests/unit/test_feed_studio_late_r8.py` (new, in `tests/fences.json`)

## Verify with

```
uv run pytest tests/unit/test_feed_studio_late.py tests/unit/test_shell_feed.py tests/unit/test_shell_needs.py tests/unit/test_feed_rank.py tests/unit/test_feed_fold_fingerprint.py tests/unit/test_my_day_prefs.py tests/unit/test_my_day_cache.py tests/unit/test_reach_plan.py tests/unit/test_aroh_my_day_followups.py tests/unit/test_feed_idle_work.py tests/unit/test_feed_agent_questions.py tests/unit/test_decisions_my_day.py tests/unit/test_kb_my_day.py tests/unit/test_ai_studio_rows.py
bash scripts/dev_db.sh; eval "$(bash scripts/dev_db.sh --export)"
uv run pytest -rs tests/unit/test_feed_studio_late_r8.py tests/unit/test_shell_needs_r8.py tests/unit/test_shell_feed_r8.py tests/unit/test_studio_core_names_r8.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/shell
```

The `_r8` files must report 0 skipped.
