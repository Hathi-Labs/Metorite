# BRAIN-7

Tier: HIGH

Gate: AGENT-SAFE to build dark. The owner approves the flip of `GRAPH_STUDIO_ORGS` (D218). Part 2 after ONT-3e

Task: 6540

## What

**The graph.** Part 1: a relation field that points to a core record gives one edge, through the D128 graph writer. Part 2: ONT-3e binds `objects[].company_type`, in the order of D257 point 7. No second writer.

**Part 1, the write.** Built 2026-12-23, dark behind `GRAPH_STUDIO_ORGS` (default empty). No migration.

- The relation is `studio_relation` in `RELATIONS` of `acb_common/edge_vocabulary.py`. A core record reads it as the code `studio_record_of`.
- `STUDIO_FORMS` in `kb_entities/graph.py` holds one form for each target of `CORE_RELATION_TARGETS`. The nightly `graph.sweep` job runs them.
- A row holds two ids and no value. An id of another organization or of no record gives no row.
- A bare name that the same app declares as an object means that object, so it gives no row.

**Part 1, the read.** The `studio` source of `retrieval/sources.py` opens a `studio_record` through `studio/graph_records.py`.

- The rule is the rule of the door: the owner of a live app that is not paused, or a visible install. The version must declare a read of the object, and the row rules (C8a) must read the record.
- `shell.search` names the object. That is the author's yes to a find (C5a). BRAIN-6 changes the default, in `search.search_objects`.
- The member meets each connection that the version needs (I1a), as at the door.
- **Two open ends are not enough.** The link tells the value of one field. `visibility.shown_links` keeps it only while the record, as the member reads it now, names the other end (`LIVE_EVIDENCE`).
- The graph review routes answer 404 for such an edge.
- No source opens a `project`, so an edge to a project never shows.

**The flags.** To write, the slice needs `GRAPH_SWEEP_ORGS` too. To show, it needs `GRAPH_SEARCH_ORGS`, `STUDIO_ORGS`, `STUDIO_SEARCH_ORGS` and the Studio feature of the member. A viewer of an install also needs `PACKAGE_HOST_ORGS`. An object with `access` gives its links to the owner only, until `STUDIO_APP_ROLES_ORGS` also holds the organization.

**Limits.** The Studio forms of one sweep take at most 60 seconds, and each statement has a timeout. The order of the forms is fixed. So in an organization that uses all 60 seconds each night, the last targets never get their edges. The log line `graph.sweep.studio_skipped` shows it.

**Reads.** The whole read has 0.8 seconds. A new relation shows after the next sweep. Company search starts from a CRM record or a person, and never from a Studio hit.

**Part 2 waits.** The design is written (`company_model.md` §11.1.6). ONT-3e (task 5329) waits for the Rung 2 demo of WS-ONT (task 5306, D280). `company_types.py` (ONT-1a, task 5312) is not built (`company_model.md` §9). Part 2 adds no code before that.

## Done when

1. After the next sweep, a relation to a CRM record, a task, a project or a person gives one edge. A list field gives one edge for each id. A change moves the edge, and a delete removes it.
2. A second sweep writes 0 rows.
3. A member who may not read the record sees no edge. Another organization sees none.
4. A member who reads the record and not the field sees no edge.
5. A change after the sweep hides the old edge at once.
6. An app with no declared read of the object, or one whose `shell.search` does not name it, shows no edge.
7. An edge to a project never shows, because no source opens a project.
8. A graph review route answers 404 for such an edge.
9. With the flag off, the sweep writes no such edge and the source opens no record. The old rows stay in `kb_links`, and no member sees them.
10. A slow Studio form never stops the other forms of the sweep.

## Verify with

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_kg_studio_records.py tests/unit/test_kg_studio_records_r8.py \
  tests/unit/test_kg_links_writer.py tests/unit/test_kg_node_kinds.py \
  tests/unit/test_kg_entity_visibility.py tests/unit/test_flag_reload.py -p no:xdist -rs -q
```

A skip is not a pass.
