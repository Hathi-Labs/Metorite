# BRAIN-10

Tier: HIGH

Gate: AGENT-SAFE to build dark. The flip is OWNER-GATE (`enforcement-flip`)

Task: 6543

Status: open. 10a is BUILT, dark behind `STUDIO_SEARCH_MEANING_ORGS`, 2026-12-27, migration 864. 10b and 10c are open. Audited at `22ad3fb656`. The build needs no part of C9 that is open. The flip waits for SHARE-2c-2c.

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
- It deletes the vectors of a field that is no longer opted in.
- It deletes all vectors of an organization whose flag goes off. The sweep then reads the table of vectors only, and no record.
- An app that is paused or archived keeps its rows. The sweep sends nothing for it, and 10c gives no hit from it. A pause can end soon, and a delete makes Metorite send the same text to the vendor again. The rows still count in the cap. A raise of a level, a delete of a record and a delete of the app still take them. When the app goes on, the compare finds each text that changed.
- A parked field keeps its row, because that row holds the failures. An app has no parked state.
- A log line holds ids and counts only.

## BRAIN-10c, the read

- `objects_store` gets one nearest read. It joins the row rule, the stored level and the md5 of the current text. It asks no field in `maybe_hidden()` of the viewer.
- `read_records_by_id` then reads the ids, with the surface `search`. An install shows the fields of its version only.
- The `studio` source gets `by_meaning`. It uses `_candidates`, the caps and the clock of C5a. The word hits stay when the vector is late.
- A distance limit stops a hit for words with no relation. The builder measures it and writes the number here.

## Limits

- Text past 2,000 characters is not found by meaning.
- Text that went to the vendor before a raise of the level cannot come back.
- A migration of an app embeds its records again.
- An edit is found by meaning after the next tick.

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
7. R8: a field that leaves `search.fields` loses its vectors. A paused or archived app sends nothing.
8. The daily cap, the vector cap, a Redis fault and an owner who left each send nothing. With the flag off, the sweep reads no record.

**10c**

9. R8 with fixed vectors: a paraphrase that shares no word with a record finds it. Words with no relation find nothing.
10. R8: a member with a row rule finds only the own records, also when 200 nearer records are closed.
11. R8: a match on a field that the role hides gives no hit. Red with one vector for a whole record.
12. R8: a stale vector, a paused app, an archived app, an uninstalled app and another org give no hit.
13. An embed that fails or is late keeps the word hits. One turn makes one embed call for all sources.
14. EXPLAIN on 50,000 vectors shows no scan of the whole table, and the read stays in its time.

## Before the flip (owner)

- The owner decides if an install must ask again when a version adds `search`, because the text goes to a vendor. The consent names no `search` now (`studio_consent.NO_REACH`).
- The publish dialog says when a version starts to send text to a vendor. `diffObjects` of `manifestDiff.ts` does not compare `search` now, so the dialog says nothing.
- The owner accepts a known limit. A publish drops a formula, and its target keeps the copied values at the level `normal`. A later raise of the source does not reach that target (SHARE-2a). With `search` on that target, the values also go to the vendor.

SHARE-2c-2c is on each box. `CONTEXT_RECENCY` is on. The owner approves the vendor cost, the storage and the text that leaves the box, for one named organization first.

## Paths

- 10a: `infra/postgres/<number>_studio_record_vectors.sql`, `infra/AGENTS.md`, `packages/acb_common/acb_common/studio_manifest.py`, `flag_registry.py`, `.env.example`, `docs/flag_reload.md`, `gateway/routes/studio/flags.py`, `gateway/studio/objects_store.py`, `workbench/control_plane/src/lib/studio/manifest.ts`
- 10b: new `gateway/studio/record_vectors.py`, `gateway/studio/objects_store.py` (the writer of a failure row), `gateway/studio/packages_store.py`, `gateway/main.py`
- 10c: `gateway/studio/objects_store.py`, `gateway/studio/search.py`, `gateway/retrieval/sources.py`, `gateway/retrieval/company.py`

## Verify with

```text
export METORITE_SCRATCH_SLOT=<slot>
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest -q tests/unit/test_studio_record_vectors.py tests/unit/test_studio_record_vectors_r8.py tests/unit/test_studio_search.py tests/unit/test_studio_search_r8.py tests/unit/test_studio_sensitivity.py tests/unit/test_studio_sensitivity_r8.py tests/unit/test_studio_row_rules.py tests/unit/test_studio_row_rules_r8.py tests/unit/test_studio_manifest.py tests/unit/test_studio_manifest_ts_parity.py tests/unit/test_studio_data_migrate_r8.py tests/unit/test_studio_data_backup_r8.py tests/unit/test_company_search_sources.py tests/unit/test_company_search_vector_read.py tests/unit/test_db_engine_seam.py tests/unit/test_tenant_policy_nullif.py tests/unit/test_flag_reload.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/studio
```

The first two files are new. A skipped R8 test is no pass.
