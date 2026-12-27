# SHARE-1e

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1a

## What

**A workflow of another member learns nothing about a record (task 6599, from SHARE-1b).** Today each workflow on a record event gets the address of the writer, the record id and the changed keys. The author of that workflow may not read the record. A write of the owner has this gap on production now.

**The rule.** The workflow of a member who does not own the app still starts. Its payload is an allow-list: `package_id`, `object`, `object_id`, `op`, `organization_id`, `view` and `action`. The owner gets the full payload. The author is the owner when `studio.access.member_package` returns a `Package` and not an `InstalledApp`.

**Where.** `routes/workflows/triggers.py::dispatch_event` makes the cut for each match, before `start_run`, through one helper. `_record_payload` builds one payload for all listeners, so it cannot make the cut. The rule covers the record events and the form events (`_emit_form_event`). The link from a run to its record stays, because it uses its own columns.

**The readers that take the cut (PR 4850).** Each reader gives the short payload when the member does not own the app. `runs._cut_for` asks the owner question, and `_RunCut` makes the cut.
- `GET /workflows/runs/{id}` cuts `trigger_payload`, `node_results` and `output`.
- `GET /workflows/runs/{id}/stream` cuts the stored replay, the past events and the live events.
- The chat tool `get_workflow_run` cuts the output, through `service.run_summary`.
- "Run again" (`safe_test.py`) copies the input that the member may read, through `runs.input_for`.

**Two rows that copy an event.** A safe test and the row of a skipped event hold no record link, and their `started_by` names no event. For these two rows the stored source `studio` or `studio.form` also asks the owner question. A safe test ran the draft, so each step output takes the cut.

**A trigger with a condition (BRAIN-5f).** The condition reads the full event. The workflow then gets the payload of its author. A fault of the owner question gives the short payload.

**The member of the chat tool.** It is the verified member of the run. A run with no member, or a chat that another person can read, gets the short output. When the cut hid something, the tool says so in one sentence. It names no person, no app and no record.

**What the cut covers.** The output of the trigger step is a copy of the payload. The graph that the run pinned names that step. When that graph cannot be read, the output of each step takes the cut.

A later step can hold a copy too, because an output step can answer `{{trigger}}`. A copy that equals the payload takes the cut, at any depth. The marks that `record_loss` adds to the stored payload after the run do not count. A live event over 8000 characters shows no preview, unless the payload hides nothing.

**The stream.** It reads the run row before its first event, also for a live run. So a run of another org gets `run not found`.

There is no flag, on purpose. The slice only takes data away.

**An old workflow of a member who does not own the app can fail with no error.** `resolve_value` keeps an unknown reference as literal text. So a step sends the text `{{trigger.record_id}}` in place of the id, and the run can still read as succeeded. A condition on `{{trigger.actor}}` compares that text, so its result can change. No template of Studio uses these references. SHARE-1f corrects the help text of the editor.

**Not here, a gap of row C8d:** a piece of the payload in a later step. One example is a text with `{{trigger.record_id}}` in it, or with the whole payload in it. Others are a copy with one more key, and the error of a step. Each reader still sees them on a run of the owner.

Verify: `uv run pytest tests/unit/test_workflows_triggers_r8.py tests/unit/test_studio_record_runs_read_r8.py tests/unit/test_workflows_record_condition_r8.py tests/unit/test_studio_form_submit_event.py -q` on a database, and the unit files of `triggers.py`, `runs.py` and `workflow_tools.py`.

## Done when

R8, two orgs. The owner gets the full payload. A viewer gets the allow-list, for a record event and for a form event. The run read gives a non-owner the same cut. The link to the record stays. A test goes red when the raw payload reaches a viewer
