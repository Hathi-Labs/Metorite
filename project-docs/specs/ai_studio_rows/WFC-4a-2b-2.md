# WFC-4a-2b-2

Tier: HIGH

Gate: AGENT-SAFE. After WFC-4a-2b-1. Opus builder, R8

## What

🔨 BUILT (2026-12-04, task 3339)

**The approval card names the record (task 3339).** Rung 3. The owner approval card of an update names the record by its title, from a read as the owner at the park, and not only by its id. A run whose record is gone ends with the code `record_gone` and plain words. `plan_workflow_write` refuses a step whose verb and record id disagree: an update with no record id, and a create that holds one. ⚠️ Until this row merges, do not list an org on all four flags of the unattended path (WFC-4a-2s) while a workflow of that org holds an update step

## Done when

The card shows the title of the record. A gone record ends the run with `record_gone`. A create with a record id and an update with none refuse at the park. R8 tests on a real database cover each case, with two orgs

## Decisions (audit, Opus, 2026-12-04, task 3339)

Verdict GO-NARROWED. Tier HIGH. No new flag: the path runs only for an org on all four unattended flags, and each new refusal moves a failure of today to the park. Demo: the owner sees `Let "Weekly check" change "Plant 4" in visit of "Visits"?` on the card.

1. `WorkflowWritePlan` gets `title`, `title_hidden` and `record_gone`. The title never enters `workflow_write_digest`.
2. `plan_workflow_write` refuses a create with a record id and an update with no UUID record id with `write_verb_mismatch`. It refuses each delete with `workflow_delete_refused`. Fix round: it raises `WorkflowPlanRefused` with the reason, and the park passes the reason on.
3. For an update, the plan reads the title with `objects_store.record_titles` and `_row_viewer(owner)` on the run's session. No answer makes the plan ask `objects_store.get_record` with the same viewer. A record that it reads keeps the card with the title hidden (fix round). Only a record that it does not read sets `record_gone`.
4. `park.py` adds `RECORD_GONE = "record_gone"`. The park refuses with it when the record is gone.
5. `service.py` treats `RECORD_GONE` as it treats `WRITE_UNRESOLVED`: the run fails, and no card is filed. The error says "The record that this step changes is gone. Nothing was written (record_gone)." Fix round: a delete and a verb mismatch take the same branch. Their errors are "This step deletes a record, and a workflow cannot delete. Nothing was written (workflow_delete_refused)." and "This step's action and its record do not match. Nothing was written (write_verb_mismatch)."
6. The question names the title: `Let "{name}" change "{title}" in {obj} of "{package}"?`. The detail reads `Record: {title} ({id})`. A title key with a secret word shows `(hidden)` and keeps the id. The clips of `park.py` still bind. Fix round: the title gets the room that the other parts leave. The question then stays within 140 characters and ends with the package name and "?".
7. A record deleted after the park ends the run with `record_gone`, not `not_found`, and writes nothing.
8. The engine refuses a delete. Before this row, only the editor refused it. A workflow delete needs a row of its own.
9. The title parity fence exists already (`tests/fixtures/studio_title_rule.json`). The park reuses `title_key_of` and adds no second rule.

## Verify

```
export METORITE_SCRATCH_SLOT=18; bash scripts/dev_db.sh; eval "$(bash scripts/dev_db.sh --export)"
uv run pytest -rs tests/unit/test_studio_workflow_write_r8.py tests/unit/test_auto_park.py tests/unit/test_studio_relation_names.py tests/unit/test_workflows_studio_write_owner_rule.py
```
