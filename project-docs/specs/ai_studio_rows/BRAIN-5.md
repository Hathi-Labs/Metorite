# BRAIN-5

**5a is 🔨 BUILT, dark behind `WORKFLOW_STUDIO_WRITE_ORGS` (2026-12-24, task 6686).** The default is empty, and the slice has no migration. 5b to 5e are open.

Tier: HIGH

Gate: AGENT-SAFE. The flip is OWNER-GATE

Task: 6538

## What

**A workflow writes a record in a Studio app.** So a record change in one app writes a record in another app. The `studio_write` node exists. The editor already offers the step to the owner of a workflow (`NodePalette.tsx`). Only the palette search and the workflow helper hide it, through `UNOFFERED_NODE_TYPES` in `routes/workflows/catalog.py`.

**The owner decided on 2026-12-23.**

- A workflow may write to a Studio app, and the owner of the workflow approves each write.
- The values of the record are in scope.
- "Approve once" is not built.

**One approval seam.** It is the park of `workflows/park.py`, and it exists. Only the owner of the workflow can answer it. A "no", or 7 days without an answer, cancels the run.

**One flag for 5a to 5e.** `WORKFLOW_STUDIO_WRITE_ORGS` is empty by default. It takes a comma list of organization ids, or `*`. Its one reader is `routes/workflows/core.studio_write_on`.

## Slices

| Slice | Task | Tier | What |
|---|---|---|---|
| **5a** | 6686 | HIGH | 🔨 BUILT, dark. The stop limit for record events |
| **5b** | 6687 | HIGH | A run that a record change started may write, after the yes of the owner. The values are fixed. One workflow has at most 5 open cards |
| **5c** | 6688 | STANDARD, UI | The builder offers the step to the owner of the workflow |
| **5d** | 6689 | HIGH | The step takes values of the record. The card shows the final values, and the approval binds them |
| **5e** | 6690 | HIGH | The workflow helper of Mira can add the step. It adds create actions only, never a delete |

## 5a, the stop limit

1. **The limit.** One workflow starts at most 20 runs in 60 seconds from Studio record events. In a day it starts at most 500. The events are `studio.record.created`, `updated` and `deleted`, in one count. The code extends `triggers._crm_event_storm`, the limit of the CRM events.
2. **The limit comes with the write right.** It holds only for an org on the flag. A loop needs a workflow that can write to a Studio app. Without the flag, the limit could skip real runs. A workflow can start on 600 real records in one day.
3. **The count.** It names the workflow and the organization. The CRM events and the record events of one workflow keep two counts, so the CRM limit does not change. A loop that goes through both kinds of event stops at the first full count.
4. **The skipped run.** A run over the limit writes one `cancelled` row with a plain reason. The minute limit writes one row in 60 seconds, and the day limit writes one row in an hour. Two events at the same instant can both write a row, as for CRM.
5. **A fault.** When the count cannot be read, the run does not start. The write of the record is committed before the event, so it never fails.
6. **The cost.** The count runs only for a workflow that the event starts, and only for an org on the flag. A record with no workflow adds no query.

**The events that 5a leaves out.**

- `studio.record.breached`. The timer scan starts this run (`scheduler.scan_due_timers`), and it does not use the event door. One pass takes at most 20 breaches for each trigger, and a breach that must wait stays due. A skip here would lose it. 5b must keep its write closed to a timer run, or give that run its own limit first.
- `studio.form.submitted`. One form that a member sends gives one event. No step of a workflow and no import emits it.
- The import of a list and each other batch write. They emit no record event (`routes/studio/csv_import.py`), so they start no workflow. A slice that adds the event gets this limit with it.

**What cuts a rush with the flag off.** One workflow has at most 2 live runs in one gateway process, and one process has at most 8. The next event starts no run, and one `cancelled` row for each minute says "a rush of events". A slow series is not cut.

## Gaps for 5b

- An event run already shows a card today, and after a yes the write is still refused.
- The owner of the workflow has left. Then the card goes to any approver, and the write cannot run. The run must fail with no card.
- A member switches the workflow off after the card. Then a yes still writes, unless `WORKFLOW_STOP_ORGS` lists the org. 5b checks the state at the write.

## Done when

A record change in app A writes one record in app B through a published workflow, and the audit row names the run. A write past the rights of the run is refused. Two workflows that start each other stop at a cap

**5a.** Fences: `test_workflows_triggers_r8.py` (R8), `test_crm_events.py` and `test_flag_reload.py`.
