# BRAIN-6

🔨 **BUILT, dark behind `STUDIO_SEARCH_DEFAULT_ORGS` (2026-12-23, task 6539).** The default is empty, and the slice has no migration.

Tier: HIGH

Gate: AGENT-SAFE, flip OWNER-GATE. After C9

Task: 6539

## What

**Search, part 1.** An app joins the `studio` search source (C5a) with no `shell.search` in its manifest. The code is `gateway/studio/search.py`, and `retrieval/sources.py` only hands it the time of the route.

1. **The flag.** `STUDIO_SEARCH_DEFAULT_ORGS` has one reader, `routes/studio/flags.search_default_allowed`. The org also needs `STUDIO_ORGS`, `STUDIO_SEARCH_ORGS` and `STUDIO_FIELD_SENSITIVITY_ORGS`. With it off, the search answers as before.
2. **Who joins.** An app whose manifest has no `shell.search` key. An empty list is the author's no. A value that is not a list gives no hit.
3. **The objects.** The first 3 objects of the manifest that have a single `text` field and a declared `list` or `get`. The owner needs the declared read too. An object with `notes_of` is left out. A draft save gives an object with no action its default actions, and a read is one of them.
4. **The fields.** The single `text` and `email` fields of the object, at most 4. No `longText`, no `richText` and no file name. The title is the first of these values that is not empty.
5. **The order.** An app with a list takes its place first, by the caps of C5a. The other apps take only the places that are left, and they answer after it. At most half of the places that are left are kept for installs, and never more than 4.
6. **The version.** An install reads the objects and the fields of its installed version.
7. **A sensitive field.** The store refuses the filter and leaves the value out, for the owner too (SHARE-2c-1). The choice of the objects and of the fields never reads the level. So a level changes no hit of the other fields. Known limit: a member who reads the value in the app can search for it. The miss then tells that member that the field is sensitive. It tells no value.
8. **The graph.** `search_objects` does not change, and BRAIN-7 asks only it. So the graph opens no record of an app that says nothing.

9. **The connections (I1a).** With `STUDIO_CONNECTION_GATE_ORGS` on, the search reads no app whose connection the member does not have. `invoke.connected_apps` asks the one rule of the door, before the caps. **This also repairs C5a.** Before, the search showed such an app with a list, and the door refused each of its actions. All apps share one read of the connections and one read of the approved accounts.
10. **The time.** The route hands over its time (`Source.timed`, `budget_s`). The search uses 80 % of it, at most 1.2 s. So the search stops before the route cancels it. Slow default apps cost no hit of an app with a list. The apps with a list are read first. Known limit: a database stall longer than the spare 20 % still loses the answer of the source.
11. **The worst case.** Ten apps with no hit give 120 page reads, for 3 objects of 4 fields each. That is 1,020 SQL statements and 1,080 savepoint commands. The session adds fewer than 15 more. The caps give C5a the same worst case. On a slow database, the clock stops the reads before that number. A zero answer asks again for each word, inside its share.

## Not in scope

- A link to a record. A hit opens the app, as in C5a.
- A text index. The search reads at query time.
- Long text (`longText` and `richText`) and file names.
- The graph.

## Before the flip

`STUDIO_FIELD_SENSITIVITY_ORGS` must be on first, and it waits for SHARE-2c-2. An app that is live now can hold a personal field with no `sensitivity`. The default shows that field to each member who reads the record. So its author must publish the level of the field. The level is stored with the field and not with the version, so it also binds each install of an older version.

An empty `shell.search` list is no protection for such a field. The search reads the manifest of the installed version, so the list works only for the installs that take the new version.

## Done when

An app with no `shell.search` gives a hit. A field with a sensitivity gives no hit and no snippet. An empty list gives no hit

## Verify with

```text
export METORITE_SCRATCH_SLOT=<slot>
eval "$(bash scripts/dev_db.sh --export)"
timeout 900 uv run pytest -q tests/unit/test_studio_search.py tests/unit/test_studio_search_r8.py tests/unit/test_kg_studio_records_r8.py tests/unit/test_flag_reload.py
```

Fences (R7): `test_studio_search.py`, `test_studio_search_r8.py` (R8, two orgs, and the count of the statements) and `test_kg_studio_records_r8.py` (R8, the graph).
