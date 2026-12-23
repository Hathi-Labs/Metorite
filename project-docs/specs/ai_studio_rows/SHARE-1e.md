# SHARE-1e

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1a

## What

**A workflow of another member learns nothing about a record (task 6599, from SHARE-1b).** Today each workflow on a record event gets the address of the writer, the record id and the changed keys. The author of that workflow may not read the record. A write of the owner has this gap on production now.

**The rule.** The workflow of a member who does not own the app still starts. Its payload is an allow-list: `package_id`, `object`, `object_id`, `op`, `organization_id`, `view` and `action`. The owner gets the full payload. The author is the owner when `studio.access.member_package` returns a `Package` and not an `InstalledApp`.

**Where.** `routes/workflows/triggers.py::dispatch_event` makes the cut for each match, before `start_run`, through one helper. `_record_payload` builds one payload for all listeners, so it cannot make the cut. The rule covers the record events and the form events (`_emit_form_event`). The link from a run to its record stays, because it uses its own columns.

**The run read.** `GET /workflows/runs/{id}` gives `trigger_payload` to each holder of `feature:workflows`. It makes the same cut for a reader who does not own the app.

**The trigger step.** Its output is a copy of the payload, so it takes the same cut in `node_results`, in the run `output` and in `GET /workflows/runs/{id}/stream`. The graph that the run pinned names the trigger step. When that graph cannot be read, the output of each step takes the cut. The stream reads the run row before its first event, also for a live run. So a run of another org gets `run not found`.

There is no flag, on purpose. The slice only takes data away.

**Not here:** the outputs and the errors of the steps after the trigger stay a gap of row C8d. An outside effect: a `{{trigger.record_id}}` that a non-owner typed no longer resolves. No template of Studio uses one.

Verify: `uv run pytest tests/unit/test_workflows_triggers_r8.py tests/unit/test_studio_record_runs_read_r8.py tests/unit/test_studio_form_submit_event.py -q` on a database, and the unit files of `triggers.py` and `runs.py`.

## Done when

R8, two orgs. The owner gets the full payload. A viewer gets the allow-list, for a record event and for a form event. The run read gives a non-owner the same cut. The link to the record stays. A test goes red when the raw payload reaches a viewer
