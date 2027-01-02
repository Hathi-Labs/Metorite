# BRAIN-10

Tier: HIGH

Gate: AGENT-SAFE to build dark. The flip is OWNER-GATE (`enforcement-flip`)

Task: 6543

Status: BUILT, dark behind `STUDIO_SEARCH_MEANING_ORGS`. 10a and 10b are of 2026-12-27, and 10c is of 2026-12-28. 10a has migration 864, 10b has none, and 10c has migration 885. Audited at `22ad3fb656`. SHARE-2c-2c is merged, so the flip waits for the owner (task 7449).

## What

**Search by meaning over Studio records.** An author opts in for each object. A vector only chooses record ids. The one reader of the store then decides what the member sees.

| Slice | What | Rung demo |
|---|---|---|
| BRAIN-10a (task 6771) | The manifest key, the table, and the delete on a raise | None. It is dark |
| BRAIN-10b (task 6772) | The sweep and its caps | The vector count of a test organization |
| BRAIN-10c (task 6773) | The read in company search | A paraphrase finds a record |

- **The opt-in.** `objects[].search` takes `fields` (1 to 4 keys) and `semantic: true`. The object must also be in `shell.search`. Each field is a single `text`, `longText` or `richText` field with the level `normal`.
- **The flag.** `STUDIO_SEARCH_MEANING_ORGS` is empty by default. It also needs `STUDIO_ORGS`, `STUDIO_SEARCH_ORGS` and `STUDIO_FIELD_SENSITIVITY_ORGS`. With it off, a publish with the key is refused, and no embed goes out.
- **The cost.** An embed draws 0 credits (D19.2). Metorite pays the vendor, and the text of the field goes to the vendor.

## BRAIN-10a, the store

- `studio_record_vectors` has one row for each record and field: the org, the object, the record, `field_key`, `content_md5`, `embedding vector(1536)`, `embedded_at`, `failures` and `failed_at`. It holds no text. It cascades from the record by `(organization_id, object_id, id)`. FORCE RLS, with the NULLIF policy of migration 608. Expand only.
- `set_field_level` deletes the vectors of a field whose level goes above `normal`. It deletes after the update of the spec, in the same transaction, with the flag on or off.
- The vector write locks the field row with `FOR SHARE`. It writes only when the level is `normal` and the md5 is the one that was read. An unknown level counts as `restricted`.

**BUILT, 2026-12-27 (task 6771).** What 10b must know:

- `objects_store.write_record_vector` is the writer. It has no caller yet. It answers False when the level, the text or the record is not the one that was read. `StoreBusy` means that a publish holds the field, or that a purge holds the organization.
- True does not mean current. An edit that is open during the write commits its new text after it. Only the compare of `content_md5` with the md5 of the text now shows a stale vector.
- The writer locks the organization, then the field, and then the record. A purge of the organization uses the same order.
- One vector goes in one transaction, with no lock before it and a commit after it. Then no publish, migration, purge or record write can deadlock with it.
- The md5 is `md5(data ->> key)` over the whole text, also past the cut at 2,000 characters.
- The table takes a row of a failure with no vector. 10b builds the writer of that row in `objects_store.py`. It takes the same locks in the same order.
- A migration and a restore write a level with no call of `set_field_level`. Both take the records out first, so the cascade deletes the vectors.
- A restore with the flag off is not refused. The old version keeps `search`, less each field that has a level now. So the sweep asks the flag, and not the manifest alone.
- The install consent does not name `search` of an object (`studio_consent.NO_REACH`). See "Before the flip".
- The browser twin is `draftProblems.ts`. It does not know the flag and the stored levels. The server checks both.

## BRAIN-10b, the sweep

- One tick each 120 s. It reads the live version of each app that is not paused or archived. No session is open during a call.
- The compare runs in SQL: `content_md5 IS DISTINCT FROM md5(data ->> key)`. The md5 is of the full text, before the cut at 2,000 characters. With `<>`, a text that is gone gives NULL, and the old vector stays.
- When no text is left, the sweep deletes the row and makes no call.
- It embeds through `kb_index.embed.embed`, as the owner of the app. An owner who left, or a `system:` owner, gives no call. A field is cut at 2,000 characters.
- The caps for an organization are 400 requests a day and 50,000 vectors. Redis counts each request before it goes out. A Redis fault sends nothing.
- Three failures park a field for 7 days, or until its text changes. An outage counts no failure.
- A Redis command has 2 seconds, a read 5 seconds and a delete 0.8 seconds.
- It deletes the vectors of a field that is no longer opted in.
- A parked field keeps its row, because that row holds the failures. An app has no parked state.
- A log line holds ids and counts only.

**Three rules of the review of 10a (2026-12-27).**

1. **A stale row goes, also in a paused app.** The delete runs in SQL, with no vendor call. So a text that a member erased or changed leaves no vector.
2. **An archived app loses its rows**, so it cannot fill the cap. A paused app keeps its current rows, because a pause can end soon. The sweep sends nothing for it, and 10c gives no hit from it. Its rows count in the cap.
3. **An organization that leaves the flag waits 10 minutes, and then it loses all its vectors.** Nothing goes to the vendor from the first tick. The sweep then reads the table of vectors only, and no record.
   - The time is in the memory of the process. A short mistake then costs no new embed of each record.
   - A Redis fault changes nothing, because Redis does not hold the time.
   - A restart starts the wait again. So the rows go 10 minutes and one tick after the last restart.
   - A key in Redis can end early, or a fault can stop its write. The memory can only make the wait longer, and that is the safe side.

**BUILT, 2026-12-27 (task 6772).** `gateway/studio/record_vectors.py`. What 10c must know:

- **The live version decides which texts have a vector**, for an owner and for each install. The store has one set of records for an app. An install of an older version can name a field with no vector, and 10c must still show the fields of its own version only.
- `objects_store.vector_fields` gives the fields that may have a vector by the stored type and level. `record_vectors.opted_in` reads the yes of a manifest. It needs `shell.search` and `search.semantic`.
- A row with no vector is a failure. Read `embedding IS NOT NULL`.
- A stale row can live for one tick or more, so the read of 10c joins the md5 of the text of now. A vector is of the first 2,000 characters, after the spaces at the two ends go.
- An organization can have rows for 10 minutes or more after it leaves the flag. So 10c asks `search_meaning_on` before it reads.
- The text is read right before each call, in one statement with the level, the live version, the owner and the state of the app. The flag is read after it. A raise that commits after that read cannot call the text back.
- One tick reads 20,000 records and 20,000 rows of vectors of an organization. Each object has a cursor. An organization below 20,000 rows loses each stale row in the next tick. At 50,000 rows, a stale row goes after 3 ticks at most. Both are true only when no compare is late.
- The compare reads 5,000 rows in each transaction. A delete that is late stops after 0.8 seconds. So the record delete of a member waits for the sweep for less than 1 second. The other organizations go on.
- A late compare, delete by field or scan is tried again with a quarter of its size, 3 times in a tick. The memory of the process keeps the size for the next tick. After 3 good steps the size grows again. A late delete stops no later step.
- Each text is found by its full key (`objects_store._text_of`). A plain join let the planner open each record of the organization for 64 texts. 10c must read its texts in the same way.
- One tick sends 512 texts of an organization at most, in 16 requests at most. The objects and the organizations take turns. With 8 busy objects or fewer, each object sends 64 texts or more in a tick. With more, some objects wait for a later tick. The embed of all organizations stops after 5 minutes, and the next tick goes on.
- After a request with no vector at all, the sweep asks for the vector of the fixed word `hello`. With an answer, the sweep halves the request until it finds the bad text. Each of these requests counts in the cap too.
- No answer can be a refusal of one owner. So that owner waits 15 minutes, and the next owner goes on. After two owners in a row with no answer, each owner of the organization waits 15 minutes. So an outage of a whole day costs 384 requests at most, below the cap.
- The count comes before the read of the texts, because the level must be read right before the call. A read that is late also makes the owner wait 15 minutes. So it does not use the day cap.
- A lease in Redis keeps a second process out of the embed of an organization. It ends after 10 minutes when a process dies.
- A Redis with no answer in 2 seconds is a fault. Nothing goes out, and the embed of all organizations stops for this tick. The erase does not use Redis. Redis can have done the command. Then the count is one too high, or the lease stays for 10 minutes. Both are on the safe side.
- A request of fewer than 64 texts waits until 10 minutes after the last small one of the same owner in the organization. A full request goes at once, and so does the first small one. So a busy owner makes 144 small requests a day at most, and three busy owners can reach the cap of 400.
- After the cap, the organization has no scan until midnight UTC. The erase goes on, and the word search finds the new texts.
- The memory of the process holds these times. After a restart, each owner can send one small request at once. An organization at the cap has one more scan. Redis holds the count, so the cap stays.

## BRAIN-10c, the read

- `objects_store` gets one nearest read. It joins the row rule, the stored level and the md5 of the current text. It asks no field in `maybe_hidden()` of the viewer.
- `read_records_by_id` then reads the ids, with the surface `search`. An install shows the fields of its version only.
- The `studio` source gets `by_meaning`. It uses `_candidates`, the caps and the clock of C5a. The word hits stay when the vector is late.
- A distance limit stops a hit for words with no relation. The builder measures it and writes the number here.

**BUILT, 2026-12-28 (task 6773).** `gateway/studio/search_meaning.py` and `objects_store.nearest_records`.

- **Two steps.** Migration 885 adds `studio_record_vectors.bits`, which Postgres computes from the vector. The read ranks each vector of one object by its bits. Then it takes the exact distance of the nearest 100 rows only (`NEAREST_ROWS`), and it compares their md5 with the text of now.
- **Why the bits.** Production took 0.81 s to read 5,000 vectors of mail, and an organization can hold 50,000 here. On a test database, 50,000 vectors of one object took 444 ms with the exact distance alone and 29 ms with the bits. The bits read 2,500 pages, and the vectors 320,000.
- The real read ran on 25,000 vectors of one object, with a warm cache. The time was 28 milliseconds for an owner. It was 70 milliseconds for a member with a row rule on half of the records. Nobody measured it on a cold cache.
- **The rights.** The row rule and the stored level are inside the ranking. So closed records take no place of an open one. The viewer has the surface `search`. No key of `maybe_hidden()` is asked.
- **Two yeses.** The version that the member runs must opt the object in. The sweep keeps vectors only for what the live version opts in. After a live version leaves the search, an older install has hits for some time. They stop when the next ticks delete the rows.
- **The apps are read two times**, before and after the wait for the vector. A pause, a raise of a level or a flip of the flag in the wait gives no hit.
- **An archived app gives no hit to its owner.** The search by words still finds its records, as before.
- **One late object** removes its own hits only. Several late ones can leave no time for the next. One nearest read takes at most half of the time left. The read of the values has its own 0.3 s. The log line says `timeout`.
- **A long text is never the title of a hit.** It is the snippet, which company search cuts.
- **The order.** The hits of all apps are in the order of the distance, with at most 5 of one app. Company search joins them with the word hits by rank, as for Email.
- **The distance limit is 0.70** (`MAX_DISTANCE`). It is the floor of 0.30 of Email, which has the same model. ⚠️ Nobody has measured it on Studio texts, because that needs calls to the vendor. See "Before the flip".

## Limits

- Text past 2,000 characters is not found by meaning.
- Text that went to the vendor before a raise of the level cannot come back.
- A migration of an app embeds its records again.
- The bits are an approximation. In a mailbox of 57,366 vectors, the 80 nearest by the bits held 119 of the 120 exact hits (`find_engine.md` §3.2).
- The bits rank before the md5 test. So after a bulk edit, 100 stale rows that are nearer can hide the good ones until the sweep runs.
- With the flag on, each company search starts the one embed of the turn, also for a member with no vector in Studio. It costs one small call. Email and Knowledge share it.
- A late read of one Studio object shows in the log only when another object answered. Company search then says that the search by meaning ran (BRAIN-10e).
- The first edit after a quiet time is found by meaning after the next tick. The next edits wait for about 12 minutes at most.
- An organization with more than 20,000 records in the search waits longer. The cursor of an object stays while its texts wait, so each page can take 12 minutes. The objects of one owner share one small request and take turns.
- So with one busy object of three pages, an edit can wait for about 36 minutes. With two busy objects of one owner, a test measured 58 minutes. More objects or late scans make it longer.
- Two refused owners in a row also hold the other owners for 15 minutes. The next try starts at another object, so each owner gets a turn.

## Not in scope

- A `personal` or `restricted` field, a file, or a relation title.
- An app that says nothing (BRAIN-6), the graph, an answer with a number, and chunks of long text.

## Done when

**10a**
1. A publish refuses `semantic` on a sensitive field, a wrong type, an object outside `shell.search`, and with the flag off. The Python and TypeScript twins agree.
2. R8, two orgs: a raise deletes the vectors of that field only. A formula target that takes a level loses its vectors too. Red without the delete.
3. R8: a vector write that starts before a raise and ends after it leaves no row. Red without `FOR SHARE`.
4. R8: another org reads and writes no vector.

**10b**

5. R8 with a fake door that keeps each text: no sensitive value reaches it, also for an unknown level. Red without the level test.
6. R8: an edit, a derived write, a migration and a restore each end with the vector of the new text. A delete leaves none.
7. R8: a field that leaves `search.fields` loses its vectors, and so does an archived app. A paused app loses its stale rows only. Neither app sends anything.
8. The daily cap, the vector cap, a Redis fault and an owner who left each send nothing. With the flag off, the sweep reads no record, and it deletes the vectors after 10 minutes.

**10c**

9. R8 with fixed vectors: a paraphrase that shares no word with a record finds it. Words with no relation find nothing.
10. R8: a member with a row rule finds only the own records, also when 200 nearer records are closed.
11. R8: a match on a field that the role hides gives no hit. Red with one vector for a whole record.
12. R8: a stale vector, a paused app, an archived app, an uninstalled app and another org give no hit.
13. An embed that fails or is late keeps the word hits. One turn makes one embed call for all sources.
14. EXPLAIN on 50,000 vectors shows no scan of the whole table, and the read stays in its time.

## Before the flip (owner)

- The owner decides if an install must ask again when a version adds `search`, because the text goes to a vendor. The consent names no `search` now (`studio_consent.NO_REACH`).
- **The publish dialog names it (BRAIN-10f, task 7451, 2027-01-01).** `diffSent` of `manifestDiff.ts` gives one line for each record type, with each field whose text starts or stops to go to an outside AI service. No cut of the list in the dialog hides a start. The change bar of the IDE shows the same line, but it shows three lines first and the rest behind "Show all".
- **Each other door names it too (BRAIN-10g, task 7452, 2027-01-01).** `record_vectors.newly_sent` compares `opted_in` of the live version and of the new one, and gives `sync.sent`: each object and field whose text starts to go out. A publish, a prepared version and a restore answer it, and their audit rows hold it. The dialogs, the chat and the MCP edge say it in the words of BRAIN-10f. No flag of the edge hides it. The answer names a start only, and not a stop.
- **The chat names it before the approval (BRAIN-10h, task 7478, 2027-01-01).** The publish card has one row for each record type whose text starts to go out, first in the group of the access. The card of the member holds every row. The text for the model counts rows when the card is too big for it. An organization off `STUDIO_CODE_FIRST_ORGS` approves a plan card and gets no publish card. That card starts with one line for each record type, and the line names each field (`sent_lines`). When the card with these lines does not fit whole, no card shows. The card of a save, of a held publish and of an approval by another holder has the same lines. The card of a reject has none, because a reject sends nothing. These lines name what goes out with this version, also when it went out before. The rule is now `acb_common.studio_search_text`, because the chat cannot import the gateway.
- **The approvals page names it too (BRAIN-10i, task 7545, 2027-01-01).** A version on `/studio/approvals` shows one sentence for each record type whose text goes out, above the summary. Each sentence names each field, and no cap cuts the list. It also names text that went out before, because the approver agrees to the whole version. A field shows its key and not its label, because the author writes the label. The rule is `sentSentences` of `approvalsModel.ts`, with the words of BRAIN-10f.
- The owner accepts a known limit. A publish drops a formula, and its target keeps the copied values at the level `normal`. A later raise of the source does not reach that target (SHARE-2a). With `search` on that target, the values also go to the vendor.

- **The word `timed_out` is repaired (BRAIN-10d, task 7288, 2026-12-30).** A slow embed that no source asked for gives `meaning: ran`, and an embed that failed still gives `failed`. The embed still stops with the answer, so the next equal search pays for it again.
- **A silent fault is repaired (BRAIN-10e, task 7381, 2026-12-31).** When a fault or the clock stops each read of Studio, company search answers `failed` or `timed_out`, unless another source answered. When one object answered, a fault of another object shows in the log only.
- **Measure the distance limit.** On the first organization, run about 20 known questions and 20 questions with no relation. Then set `MAX_DISTANCE`.

SHARE-2c-2c is on each box. `CONTEXT_RECENCY` is on. The owner approves the vendor cost, the storage and the text that leaves the box, for one named organization first.

## Paths

- 10a: `infra/postgres/<number>_studio_record_vectors.sql`, `infra/AGENTS.md`, `packages/acb_common/acb_common/studio_manifest.py`, `flag_registry.py`, `.env.example`, `docs/flag_reload.md`, `gateway/routes/studio/flags.py`, `gateway/studio/objects_store.py`, `workbench/control_plane/src/lib/studio/manifest.ts`
- 10b: new `gateway/studio/record_vectors.py`, `gateway/studio/objects_store.py` (the writer of a failure row), `gateway/studio/packages_store.py`, `gateway/main.py`
- 10c: `infra/postgres/885_studio_record_vector_bits.sql`, new `gateway/studio/search_meaning.py`, `gateway/studio/objects_store.py`, `gateway/studio/search.py`, `gateway/retrieval/sources.py`, `gateway/retrieval/company.py`

## Verify with

```text
export METORITE_SCRATCH_SLOT=<slot>
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest -q tests/unit/test_studio_record_vectors.py tests/unit/test_studio_record_vectors_r8.py tests/unit/test_studio_vector_sweep.py tests/unit/test_studio_vector_sweep_r8.py tests/unit/test_studio_search_meaning.py tests/unit/test_studio_search_meaning_r8.py tests/unit/test_studio_search.py tests/unit/test_studio_search_r8.py tests/unit/test_studio_sensitivity.py tests/unit/test_studio_sensitivity_r8.py tests/unit/test_studio_row_rules.py tests/unit/test_studio_row_rules_r8.py tests/unit/test_studio_manifest.py tests/unit/test_studio_manifest_ts_parity.py tests/unit/test_studio_data_migrate_r8.py tests/unit/test_studio_data_backup_r8.py tests/unit/test_company_search_sources.py tests/unit/test_company_search_vector_read.py tests/unit/test_db_engine_seam.py tests/unit/test_tenant_policy_nullif.py tests/unit/test_flag_reload.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/studio
```

The first six files are new. A skipped R8 test is no pass.
