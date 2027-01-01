# BRAIN-5

**5a to 5e and 5d-2 are 🔨 BUILT, dark behind `WORKFLOW_STUDIO_WRITE_ORGS` (2026-12-25, tasks 6686 to 6690 and 6774).** The default is empty, and the six slices have no migration. 5d is the server part, and 5d-2 is the editor.

**5f-1 is 🔨 BUILT, dark behind the same flag (2026-12-25, task 6821).** It has no migration. **5f-2, the editor of the condition, is 🔨 BUILT, dark behind the same flag (2026-12-26, task 6847).**

**5f-3a is 🔨 BUILT, dark behind the same flag (2026-12-26, task 6855).** It has no migration. **5f-3b is 🔨 BUILT, dark behind the same flag (2026-12-28, task 6848).** It has no migration. **5f-3c is 🔨 BUILT, dark behind the same flag (2027-01-01, task 6856).** It has no migration.

**5g-1 is 🔨 BUILT, dark behind the same flag (2026-12-26, task 6882).** It has no migration. **5g-2, the picker of a link, is 🔨 BUILT, dark behind the same flag (2026-12-26, task 6883).** **5g-3, the link in the workflow helper, is 🔨 BUILT, dark behind the same flag (2026-12-27, task 6884).**

Tier: HIGH

Gate: AGENT-SAFE. The flip is OWNER-GATE

Task: 6538

## What

**A workflow writes a record in a Studio app.** So a record change in one app writes a record in another app. The `studio_write` node exists. The editor offers the step to the owner of a workflow (`NodePalette.tsx`). The search hides it, through `UNOFFERED_NODE_TYPES` in `routes/workflows/catalog.py`. 5c offers it to the search of the owner, and 5e to the workflow helper.

**The owner decided on 2026-12-23.**

- A workflow may write to a Studio app, and the owner of the workflow approves each write.
- The values of the record are in scope.
- "Approve once" is not built.

**One approval seam.** It is the park of `workflows/park.py`, and it exists. Only the owner of the workflow can answer its card. A "no", or 7 days without an answer, cancels the run.

**The other door of the gate.** The park needs `AUTO_PARK_ORGS` and `DECISIONS_ORGS`. With one of them off, a gate files a request with the action broker, and any approver can answer it. So a record write of 5b never uses that door. It is refused instead.

**One flag for 5a to 5e, with 5d-2.** `WORKFLOW_STUDIO_WRITE_ORGS` is empty by default. It takes a comma list of organization ids, or `*`. Its one reader is `routes/workflows/core.studio_write_on`.

## Slices

| Slice | Task | Tier | What |
|---|---|---|---|
| **5a** | 6686 | HIGH | 🔨 BUILT, dark. The stop limit for record events |
| **5b** | 6687 | HIGH | 🔨 BUILT, dark. A run that a record change started may write, after the yes of the owner. The values are fixed. One workflow has at most 5 open cards |
| **5c** | 6688 | STANDARD, UI | 🔨 BUILT, dark. The editor offers the step to the owner of the workflow for a record change |
| **5d** | 6689 | HIGH | 🔨 BUILT, dark. The step takes values of the record. The card shows the final values, and the approval binds them. Server only |
| **5d-2** | 6774 | STANDARD, UI | 🔨 BUILT, dark. The editor lets the owner pick a value of the record |
| **5e** | 6690 | HIGH | 🔨 BUILT, dark. The workflow helper of Mira can add the step. It adds create actions only, never a delete |
| **5f-1** | 6821 | HIGH | 🔨 BUILT, dark. A workflow starts only when one field of the record gets one value. Server only |
| **5f-2** | 6847 | STANDARD, UI | 🔨 BUILT, dark. The owner sets the condition in the trigger form, and the helper names it |
| **5f-3a** | 6855 | HIGH | 🔨 BUILT, dark. The owner is told of each match that ends with no card. Server only |
| **5f-3b** | 6848 | HIGH | 🔨 BUILT, dark. A match that finds no free place, comes in a rush or meets a paused workflow waits, and it starts later. Server only |
| **5f-3c** | 6856 | HIGH | 🔨 BUILT, dark. A start that a restart or a full gate cut off comes again, at most three times. One change gives at most one card. Server only |
| **5g-1** | 6882 | HIGH | 🔨 BUILT, dark. The step copies a link to a CRM record. The card names the record, and the yes writes exactly that one. Server only |
| **5g-2** | 6883 | STANDARD, UI | 🔨 BUILT, dark. The editor lets the owner pick a field that links to a CRM record |
| **5g-3** | 6884 | HIGH | 🔨 BUILT, dark. The workflow helper copies a link to a CRM record. Server only |

The flag flip waited for 5f-3b, and it still needs a test with a real model and the preview of the owner. Task 6850, the race of two first cards of one person, is on `main` (330ce52f66).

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
- The import of a list. It emits no record event (`routes/studio/csv_import.py`), so it starts no workflow. A slice that adds the event gets this limit with it.

**A known limit: a logic module can use up the limit in one call.** A logic module emits one event for each record that it writes (`_emit_logic_events` in `routes/studio/invoke.py`). One call that posts 25 ledger lines gives 25 `studio.record.created` events. So a workflow on that list loses real runs at 20 in a minute. One skipped row says so.

**What cuts a rush with the flag off.** One workflow has at most 2 live runs in one gateway process, and one process has at most 8. The next event starts no run, and one `cancelled` row for each minute says "a rush of events". A slow series is not cut.

## 5b, the write of a record change

`routes/workflows/record_write.py` holds the rules. It uses the approval of `park.py` and the writer of `invoke.run_workflow_write`. It adds no table and no flag.

**What a person sees.** A record changes in app A. The owner of the workflow gets one card, with the app, the action and each value. The owner says yes, and one record is written in app B.

1. **Who may start it.** Only a stored run that a record change started. Its run row names the record, and only the Studio record door sets that link. A webhook that copies the event name has no link. Webhook, API, manual, form, CRM and breach-timer runs end at the gate with a plain reason and no card. A schedule run does not come here, and it does not change.
2. **The card.** It shows the app, its version and the action. It names the record of an update. It shows each value with the label of its field. Each text of a person stays on one line, and a character that nobody can see shows as its code. So a title cannot make a false line. 5d adds the values of the record.
   - **Each field type** shows its text of `record_document.value_text`, the one text rule of the types. The card runs the check of the store on each value first. A value that the store does not take gets no card. So no card shows JSON.
   - **A related record** shows the title that the owner reads. A record that is gone and a record that the owner may not open show the same warning. A file shows its name. No card shows an id.
3. **A value that a card cannot show gets no card.** A field with a sensitivity level gets none, and so does a field with a secret word in its key. A card over 8000 characters is too long. The run stops and says why.
4. **The write asks again.** In the transaction of the write, the code checks each of these facts:
   - The flags are on, and the run is a run of a record change.
   - The workflow exists, it is published, and it is not paused.
   - The latest version has the same gate and the same write step.
   - The yes comes from the present owner of the workflow, who is an active member.
   - The owner has the right in the target app.
   - The app has the version of the card, and the values are the values of the card.

   Directly before that transaction, the code reads two more facts. The owner holds the right to use Studio (`_holds_studio`), and no connection of the workflow is missing.
5. **The locks.** The write locks the app first and then the workflow. So no publish, no pause of the app and no disable comes between the checks and the record.
6. **One write for one yes.** The write marks its pause row in its own transaction. The mark and the record commit together. A second yes, a second scan or a second process finds the mark and writes nothing.
7. **A restart.** A process can stop after the yes and before the write. At the start, `reconcile_orphaned_runs` puts that run back on its answered card, and the next scan writes once. It does this only when the write is the one step directly below the gate. Each other run fails as before.
8. **The rights.** The write goes through the action door as the owner of the workflow. Required fields, field rules and app rules hold. The run history names the reason and the field, never a value.
9. **At most 5 open cards for one workflow.** The count runs under a lock on the workflow row, so two events at one time cannot make 6. The event door skips the next events and writes one plain row in an hour. An answer frees one place. A card whose task the owner deleted holds no place. The next scan ends its run with a plain reason.
10. **A refusal is no failure.** A refused gate and a refused write end the run as `cancelled`, with the reason. So they never count for the auto-disable, and a working schedule of the same workflow stays on. A real fault still ends as `failed`, and 5 in a row switch the workflow off.
11. **The audit row** names the run, the step and the approver.
12. **A loop.** The write emits the record event, as each other write does, and the limit of 5a counts it. Each write needs a yes. So the owner sees one card after the other, and never two at one time. The loop stops at a no, at 7 days without an answer, or at the limit of 5a.

**The flags.** Each one must be on for the org. A run without one of them never writes.

| Flag | With it off |
|---|---|
| `WORKFLOW_STUDIO_WRITE_ORGS` | The run asks as on main, and after a yes the write is refused (`not_scheduled`) |
| `AUTO_PARK_ORGS` | The run stops with a plain reason, and nobody gets a card |
| `DECISIONS_ORGS` | The run stops with a plain reason, and nobody gets a card |
| `STUDIO_ORGS` | The run stops with a plain reason, and nobody gets a card |
| `WORKFLOW_UNATTENDED_ORGS` | No event starts a run, so no run row exists. An answered card waits |

The scheduler process must run too (`WORKFLOW_SCHEDULER_ENABLED`), because its scan reads the answer.

**The limits that stay.**

- A refusal between real faults starts the count of 5 again, as a skipped run does on main.
- Only a `failed` run sets a channel post back to "Ask each run" (`channel_post.set_back_on_failure`). A refused write in the same workflow ends as `cancelled`, so it does not do that.
- A refused write uses up its yes. The owner needs a new record change. This includes a write that finds the app busy.
- An open card of a schedule run counts for the 5 of an event run. The cap never refuses a schedule run.
- A trigger that a member removes after the card does not stop the write. Only the state of the workflow does.
- When the owner left before the event, no run starts, and only the log says so. When the owner left after the start, the run stops with a plain reason.
- Three facts have no lock. The right to use Studio and a missing connection are read directly before the write transaction, and the membership is read in it. A change in that instant comes too late for this write.
- A schedule run still writes after a disable, unless `WORKFLOW_STOP_ORGS` lists the org. 5b does not change schedule runs.
- A fixed relation to a record outside the app, as `crm.company`, shows a warning and no name. 5g-1 names a copied one.
- A dangling relation gets a warning on the card, and a yes writes it. The store takes such an id.
- The card does not check a required field. The write does, so a yes can end in a plain refusal.
- The card collapses white space, and a date and time shows no seconds.
- The card of an update shows the new values and no old value.
- The card shows no id. So two linked records with one title look the same, and a record with no title has no other mark.
- The card names at most 200 linked records of one field. It gives the count of the others, as "and 10 more linked records, not named here". The write keeps each one.
- The title of a linked record can change after the card. The yes binds the record and not its title.
- A rush of events can also leave a row "rush of events", next to the row of the cap.
- Runs that reach the gate at the same time each write a row of the cap.
- A card from before the flip never writes, because it does not name the version of the app.

## 5c, the editor

**What a person does.** The owner of the workflow opens the trigger and picks the app and the kind of record. The owner adds "Add a record" and picks the app and the values. Then the owner publishes. Each text says what starts the step, and what stops it.

1. **How the browser learns the flag.** `GET /workflows/catalog` carries `record_write` for an org on the flag, and the key is absent for each other org. It holds the cap of open cards. It also holds the sentence of the first other switch that is off. `record_write.py` owns both.
2. **The search.** The editor of the owner sends `record_write=true` to `GET /workflows/catalog/search`. The answer then holds "Add a record" and "Change a record". Each one drops the approval and the write.
3. **The workflow helper of Mira.** The chat tool and the Copilot send no `record_write`, and `node_types` holds no Studio write. The helper has its own offer (5e).
4. **The step.** The form says that a record change or a schedule starts it. It says that the owner approves each write, and that at most 5 cards of record changes wait. With another flag off, it says that the step cannot run yet, and why. It names no flag.
5. **No start.** With no schedule and no Studio record event, the form says that nothing starts the step.
6. **A value of the record.** A `{{` shows its message at the field at once. A stored one shows when the form opens. The owner takes a value of the record from a list, as 5d-2 says.
7. **A linked record.** The owner picks it by name, as in the app. The step stores `{"id": "<uuid>"}`. The form shows the name, and never the id. Another member reads "Linked item".
8. **A field that a card hides.** The card never shows a sensitive field or a secret name, so the run stops. The form says it at the field. The level comes with the app, and the secret names come in `record_write`.
9. **The approval.** Above a Studio write, its text says that the card is in My Tasks. The approvals inbox does not get this card.
10. **The trigger.** The owner picks the app and the kind of record by name. Another member keeps the text fields. The list holds the owned and the installed apps (`GET /studio/packages?scope=seen`), as `_author_may_hear` takes them. With no kind chosen, the panel says that each kind starts the workflow.
11. **The flag off.** Both answers have the bytes of `main`, and each screen is as before.

The offer is no security boundary. The save, the publish and the run keep their checks.

**The limits that stay.**

- The form names one switch at a time. With two of them off, the second shows after the first is on.
- With `STUDIO_APP_INDEX_ORGS` off, the picker lists the owned apps only. A stored installed app keeps its name.
- The editor does not say that `WORKFLOW_SCHEDULER_ENABLED` is off. Then an answered card waits.
- The local stack sets `WORKFLOW_UNATTENDED_ORGS` to `*`, and that list takes no `*`. So a local step always says that it cannot run yet.

## 5d, the values of the record

`engine/record_refs.py` holds the one form of a value, and it is pure. `routes/workflows/record_values.py` reads the record. The approval and the writer are those of 5b.

**What a person sees.** A record changes in app A. The owner of the workflow gets one card with the final values. Each value names its field and its app. The owner says yes, and app B holds exactly these values.

```json
{"package_id": "<app B>", "action": "add",
 "source": {"package_id": "<app A>", "object": "request"},
 "data": {"title": "{{trigger.record.need}}", "urgent": true}}
```

1. **The form.** A value is `{{trigger.record.<key>}}`, as a whole top-level value of `data`. No other root, no mix with text, no value in a line and no output of a step passes. A `record_id` is always fixed. The publish and the gate ask one function, `record_refs.problem`.
2. **The source.** The step names the app and the list in `source`. The run row must name the same app, and its record must be in that list. The payload of the event never names the record.
3. **The triggers.** Only a created record and an updated record give values. A deleted record gives none. A schedule run with a `{{` in its write step ends with a plain reason. It shows no card, with the flag on or off.
4. **The reader is the owner of the workflow.** The row rules and the hidden fields of that person hold, at the card and again at the write. The right to use Studio is read before the card. A record that the owner cannot open ends the run.
5. **The fields that a step may not take.** No step takes a field with a sensitivity level or with a secret word in its key. No step takes a computed, unknown or hidden field. The code refuses them before it reads the record. So a hidden value never reads as an empty one. The owner of the app gets the same refusal.
6. **The types.** Source and target have the same type and the same `many`. `COPIES` in `record_values.py` lists the 15 types that copy. A file, a person and each other type gets no card. 5g-1 copies a relation to a CRM record, and each other relation gets no card. The check of the target field must pass. Nothing converts.
7. **An empty value** leaves its field out, so an update clears nothing. The card says "(empty, not set)". An empty value for a required field gets no card. An update whose values are all empty gets no card.
8. **The card** shows each value, its field and its app. It says who can read the values after the write. The limit of 8000 characters stays, and nothing is cut.
9. **No stored value outside the card.** The write reads the record again in its own transaction and compares the digest. A difference writes nothing, and the run says that a value changed. The code resolves one time, so a `{{` inside a value stays text.
10. **No value in another place.** The question, the notification, the log, the audit row, the pause and the run hold none. A refusal names the key of a field. A fault of the database gives only its type. The change log of Projects keeps one private copy of the card for a year (D288).
11. **Money.** A money value holds its own currency, and a money field names none. So a create copies the amount with its currency, and the card shows it. An update stops when the record holds another currency now.

**The flag off.** The publish refuses each `{{`, as before. The one change is the schedule run of point 3. On `main`, such a run asks the owner to write the text `{{…}}` itself, and a yes writes that text. A publish refuses such a step there, so no stored workflow needs it.

**The limits that stay.**

- When a used value changes before the yes, nothing is written. A "created" trigger then makes no new card. An "updated" trigger makes one for the new change.
- A change of a field that the step does not take does not matter.
- The code reads the source record with no lock. A change in the instant of the write comes too late for this write.
- The target app must belong to the owner of the workflow, as in 5b. The source app can be an installed one.
- An installed app gives values only from a list that it shows, with a `list` or `get` action.
- The card shows no old value of an update.
- The card is a task of the owner, and it keeps its text. So its values stay readable there after a delete of the record, and after the owner loses the right to it. The change log keeps the card for a year, also after a delete of the card. That row is private, and no screen shows it.
- An installed app follows its installed version. When a newer version computes a field from a sensitive one, the store withholds the value. The card then says "(empty, not set)", and no value leaks.
- A value of another record, a value of a deleted record and a value of an AI step are not built.

## 5d-2, the value picker

`lib/recordValues.ts` holds the rules, and `RecordValues.tsx` draws them in the form of the step. The gateway still decides at the publish, at the card and at the write.

**What a person does.** The owner opens the step, and picks a field of the record beside a value. The form shows the field, the kind of record and the app in words. The first row of the list is "Fixed value". Where a stored value has no list, a button gives the fixed value back.

1. **One source of the rules.** `GET /workflows/catalog` sends them as `record_write.values`. They are the types that copy, the events with values, and the kinds of rule that compute a field. `record_values.offer` owns them. The secret names come from 5c. The tests of the gateway and of the editor read one file, `recordValues.json`.
2. **The list.** It holds only a field of the same type and the same `many`. It leaves out a computed field, a sensitive field and a secret name. A field that the member may not read is out too. A target field that a card hides gets no list. A target field that the app computes or fills gets none too.
3. **What the step stores.** `data` holds the whole value `{{trigger.record.<key>}}`, and `source` holds the app and the list. The step drops `source` with its last value. A new pick of the app or of the action drops both.
4. **One source for one step.** The trigger must name one app and one kind of record. With more than one such trigger, the owner chooses one of them. The first value then holds the source. The form names each other start that stops at the step.
5. **No list, and why.** A schedule, a deleted record, or a trigger with no app or no kind of record gives no list. The form says it.
6. **A stored value that the gateway refuses** shows its reason at its field. The form saves nothing until the owner repairs it. This also holds for a target field that a card hides.
7. **Who can read the values.** The form names the reader of a copied value: each person who can read the target app.
8. **The record of a change stays fixed.** No list is there, and the form says it for a stored `{{`.
9. **Another member** reads the choice as text. With the flag on, this view shows no id of an app or a record.
10. **"Try again".** When the read of an app fails, the form reads it again. A pick of the same app starts no read. With the flag off, the old text stays with no button.
11. **The flag off.** Each screen is as before.
12. **A field that no step sets.** The app computes the field, or fills it: an autonumber, an author or a time of creation. The app answer names a filled field with `fill`. The new record form shows the reason in place of the input. The change form does not offer the field. A value of the record that a step stored there shows the reason at its field, and blocks the save. In the new record form, the owner leaves it out. In the change form, the owner removes the field.

**The limits that stay.**

- The editor compares the types and not the options of a select. So a value that the target does not take stops at the card.
- The gateway names the unread fields of an installed app only for an org with `can` in the app answer. For each other org, the list can hold a field that the run then refuses.
- The editor does not say that a source app is paused or needs a connection. The run says it.
- A trigger with no kind of record can still give a stored value. The form shows that value and offers no new one.
- A value is one whole field. No text around it, and no value of a linked record.

## Done when

A record change in app A writes one record in app B through a published workflow, and the audit row names the run. A write past the rights of the run is refused. Two workflows that start each other stop at a cap

**5a.** Fences: `test_workflows_triggers_r8.py` (R8), `test_crm_events.py` and `test_flag_reload.py`.

**5b.** Fences: `test_studio_workflow_write_r8.py` (R8) and `test_auto_park.py`.

**5d.** Fence: `test_studio_workflow_write_values_r8.py` (R8 and hermetic).

**5d-2.** Fences: `recordValues.test.ts`, `StudioWriteForm.test.tsx`, `test_workflows_node_offer.py` and `test_studio_sensitivity.py`. `recordValues.json` holds a case for each field type as a target, and the two sides run it.

**5c.** Fences: `test_workflows_node_offer.py`, `NodePalette.test.tsx`, `StudioWriteForm.test.tsx`, `studioWrite.test.ts` and `eventTriggers.test.ts`.

## 5e, the workflow helper

`routes/workflows/record_offer.py` builds the offer and checks the answer. `copilot.py` calls it. The palette search, `UNOFFERED_NODE_TYPES` and the chat tool do not change.

**What a person does.** The owner of the workflow writes "add an order for each request" to the workflow helper, in the editor or in the chat. The helper adds the approval and the step with the values. The reply says which trigger the owner must add, and that the owner approves each write.

1. **Who gets it.** The offer exists for an org on the flag, and for the owner of the workflow only. For each other person, the prompt has the bytes of `main`.
2. **What it holds.** The lists of the live apps that the owner owns, each with its first plain create action. A draft, a paused app, an archived app and an installed app stay out. A list that only a logic module writes stays out. The offer has no update and no delete.
3. **The fields.** The code drops each field that a card hides, and each field that the store fills or computes. It drops each type that a step cannot copy. A link to a CRM record stays (5g-3). A list with such a field that is required is not offered.
4. **The names are data.** Each name goes through `record_write.shown` into one `UntrustedFrame` block. The offer holds no record, no app of another member and no name of a hidden field.
5. **The caps.** At most 10 apps, 20 lists, 30 fields of one list and 8,000 characters for the lists. The rules and the frame add less than 4,500, so the whole message holds at most 12,500. A list that does not fit is left out whole, and the message says that some are missing. Of a list with more fields, each required field stays.
   - **The order before the cut.** First come the lists and the apps that the last message names, then those of the messages before it. The code compares whole words, with a plural or without. Then come the lists and the apps of a stored Studio write and of its source. The newest apps come last.
   - **No list.** An owner with no list to offer gets one line, so the helper says why it cannot build the step.
   - **An option of a select** that the block would show in another form is left out. A copied value can still hold it. A list is not offered when a required select has no option left.
6. **The check.** The code checks each new or changed write against the offer:
   - The app, the action and each field are in the offer, and each required field has a value.
   - The source app, its list and its fields are in the offer. The two fields have the same type and the same `many`. Two links also have the same kind (5g-3).
   - Each fixed value passes `check_value` (a link takes none, 5g-3). The step has no `record_id`.
   - One approval stands directly above the step, and it clears this step only.
7. **A stored write.** A write with an equal `studio_write_prints` entry stays, for each member. Each member may take it out through the helper.
8. **A bad write.** The model gets one repair round. A write that is still bad gives no graph, and a plain reply replaces the words of the model. It says that the workflow did not change, because a new code module can stay in the library. The chat tool saves a graph that has issues, so an issue is not enough.
9. **The values of the record.** The check of the helper takes them for an org on the flag. So the helper can finish an edit of a workflow of 5d.
10. **The condition is in the trigger.** The event of a record change names the record and holds no value. So "only when the status is approved" is a condition of the trigger (5f), and the graph cannot hold it. The helper builds the step and names the condition that the owner adds (5f-2). With no condition, it says that each change of a request asks the owner. In a workflow with a Studio write, no other new or changed node may name `{{trigger.record.…}}`. A condition on the stage of a CRM deal stays possible.
11. **The shape.** The code gives the pair the labels, the approval message and the keys of `studioWritePair` in `studioWrite.ts`. A blank value goes out, and so does a `source` that no value uses.
12. **The trigger.** The graph cannot hold it, so the code adds the words to the reply. They name the app and the kind of record.

The offer is no security boundary. The save, the publish, the card and the write keep their checks.

**The limits that stay.**

- An installed app gives values in 5d, and the helper does not offer it. The owner picks it in the editor.
- A list with no create action, or with a required person, file or link that no step copies, is not offered as a source either.
- The helper never changes a stored write. The owner opens the step in the editor, or asks the helper to remove it.
- The order reads the names in the talk. With many apps, a list that no message names can be missing, and the helper then says so.
- The reply names the trigger also when the workflow has it. The helper does not read the triggers.
- The reply does not say that another switch of 5b is off. The form of the step says it.

**Fences**: `test_workflows_record_offer.py` and `test_workflows_record_offer_r8.py` (R8).

## 5f, the condition on the record

Verified against code on 2026-12-25. This section is slice 5f-1, task 6821. `routes/workflows/record_condition.py` holds the condition. The approval and the write are those of 5b.

**What a person gets.** The trigger says "Status becomes Approved". The owner of the workflow gets a card when a claim becomes approved. Each other edit of the claim starts nothing and takes no place.

```json
{"source": "studio", "event_type": "studio.record.updated",
 "filter": {"package_id": "<app A>", "object": "claim",
            "when": {"field": "status", "value": "Approved"}}}
```

1. **The shape.** `when` holds one field and one value. It needs the app, the list, and the event type of a created or an updated record. The types are `text`, `select`, `number`, `date` and `checkbox`.
2. **The meaning is "becomes".** Each of these facts must be true:
   - The history row of this write names the field, and its new value matches.
   - For an updated record, the row has an old value, and that value does not match.
   - The record holds the value now.
   - No later history row changed the same field. A later change has its own event, so a late event starts no second run.
3. **A missing fact starts nothing.** Examples are a write with no history row, another row, no old value, a fault and a timeout.
4. **The compare** is `studio_rules.guard_holds`, the compare of the state machine. No second one exists.
5. **The reader is the owner of the workflow**, through `record_values.open_source`, the reader of 5d. It refuses an unknown, sensitive, secret-named, computed or hidden field. The refusal comes before the read of the record. The owner of the app gets the same refusal.
6. **The order at the door.** First the trigger matches. Then the owner may hear the event, and the condition holds. Then come the pause, the limit of 5a, the cap of 5b and the start.
7. **Two triggers.** One true condition starts one run. A matching trigger with no condition starts the run at each change.
8. **The cost.** The reads of one event have their own sessions and one deadline of 1 second. The workflows of one owner share one read. A lost connection stops one workflow only.
9. **The history.** A change that does not match writes no row. A condition that cannot be read writes one plain row in 60 seconds. A paused workflow writes no such row. 5f-3a gives a row to a read that broke, when the write named the field or made the record.
10. **A match with no free place** writes one row for each change. The row holds the ids of the app, the record and the history row. The limit of 5a, the cap of 5b and a rush of runs give such a row. 5f-3a adds the pause and the faults and tells the owner. Since 5f-3b, such a match waits when its workflow may wait. A match that meets the cap at the gate has a run row with the same three ids.
11. **The write asks again**, in its own transaction and before the claim. The card does not ask. One enabled trigger must answer for the run:
   - Its condition became true in the change that started the run (`workflow_runs.change_id`).
   - Its field holds the value now, or the last change of the field is an earlier write of this same run. The history row names the run (`via_id`).

   Else the run ends as `cancelled` with `condition_gone`, and nothing is written. The condition of another trigger never lets an old card write. A trigger with no condition answers for the run when it matches the event.
12. **The save.** A new or changed condition needs the flag and the owner of the workflow. The field must pass rule 5, and the value must fit it. Else the answer is 422, or 403 for another member. A bad app id gives 422 too. A stored condition that did not change saves with the flag off too.
13. **A copy.** A copy for another owner takes a condition only when it passes the save check as that owner. Else the copy has no such trigger.
14. **No value in another place.** No log, run row, pause or skipped row holds the value.

**The flag off.** A stored condition starts nothing. A trigger with no condition behaves as before and sends the same number of statements, with the flag on or off.

### Acceptance

1. An edit of a pending claim starts no run and writes no row.
2. A change from pending to approved starts exactly one run. Another edit of an approved claim starts none.
3. Two fast changes start one run, also when the first event is late.
4. A record that is created with the value starts one run.
5. A claim that goes back before the yes gives no record, and the run says `condition_gone`. The same holds when the claim gets the value of another trigger of the workflow.
6. The save and the door refuse a sensitive, secret-named, computed or hidden field, for the app owner too.
7. A signed webhook with the source `studio` starts nothing on a trigger with a condition.
8. An event of one organization never reads a record of another one.
9. A lost connection in the reads does not stop a second workflow, and the deadline holds.
10. Each match with no free place has one row with the three ids.
11. A trigger with no condition sends the same number of statements as before.
12. A value can come, go and come back before the first event is read. Then the late event starts nothing, and the last one starts one run.
13. A run with two approved writes does its second write after its first one moved the field. A person who changes the field between them stops it.

### Commands

```bash
uv run pytest tests/unit/test_workflows_record_condition.py tests/unit/test_studio_record_trigger_filter.py -q
uv run pytest tests/unit/test_workflows_record_condition_r8.py tests/unit/test_workflows_triggers_r8.py -q
uv run pytest tests/unit/test_studio_workflow_write_r8.py tests/unit/test_studio_workflow_write_values_r8.py -q
uv run ruff check apps/services/gateway/gateway/routes/workflows tests/unit/test_workflows_record_condition.py
uv run mypy apps/services/gateway/gateway/routes/workflows/record_condition.py
```

The R8 files need the test database (`scripts/dev_db.sh`). A skip is no pass.

**The limits that stay.**

- An import emits no event, so it starts nothing. An import that changes the field again before the door reads can also end the start of the earlier change. A roll-up that changes a parent record emits none for the parent.
- When the owner edits or adds the condition while a card waits, that run ends as `condition_gone`. It is the safe side.
- The write check passes when no enabled trigger with a condition hears the event any more, or when one with no condition does. The run then has the rules of 5b.
- An owner with a row rule reads the history from the last change of a field of that rule. When such a field changes while a card waits, the run ends as `condition_gone`.
- More than one page of later history rows (`PAGE_MAX`) reads as "a later change". The door then starts nothing, and an earlier write of the run does not count.
- A trigger on `studio.record.created` only can lose a match. The record is created as approved, goes to pending, and comes back before the door reads the first event. The later change is an update, and this trigger does not hear it.
- A match that finds no free place at the door waits since 5f-3b. One that meets the cap at the gate waits since 5f-3c.
- A match of a paused workflow waits since 5f-3b, when its workflow may wait. Else it is lost, and the owner hears of it (5f-3a).
- A fault or a timeout can lose a match. Since 5f-3a, the row names the record, and the owner hears of it.
- The change that brings a record into the rows of an owner with a row rule shows no old value. So it starts nothing.
- A stored condition whose field changed its type or lost its option starts nothing, and the plain row says so.
- The code reads the record with no lock. A change in the instant of the write comes too late, as in 5d.
- Each member who reads the workflow reads the value in its trigger, as each other setting.

**Out of scope of 5f-1:** the editor and the helper (5f-2), the message to the owner (5f-3a), the later start (5f-3b) and the repeat (5f-3c). "Or", "is not", a second condition, money, a relation and a deleted record are out too. So is a scan of old records.

**Flag and migration.** The flag is `WORKFLOW_STUDIO_WRITE_ORGS`, read by `core.studio_write_on` only. No migration.

**Fences**: `test_workflows_record_condition.py` and `test_workflows_record_condition_r8.py` (R8).

## 5f-2, the editor of the condition

Task 6847. `lib/recordCondition.ts` holds the rules, and `StudioCondition.tsx` draws them in the trigger form. The gateway still decides at the save, at the door and at the write.

**What a person does.** The owner opens the trigger and picks the app and the kind of record. Under them, the form says "Starts on Each change". The owner picks a field, and then a value. The form then reads "Only when Status becomes Approved". A save stores it.

1. **One source of the rules.** `GET /workflows/catalog` sends the types and the events as `record_write.condition`, from `record_condition.offer`. The secret names and the kinds of rule that compute a field come from 5c and 5d-2. The closed fields come from `recordValues.sourceView`, the function of the value picker. So the editor holds no second list.
2. **The list** holds only a field with one value. The types are `text`, `select`, `number`, `date` and `checkbox`. A computed field, a sensitive field and a secret name are out. So is a field that the owner may not read.
3. **"Becomes" and "is".** For an updated record, the form says "becomes", and that a record that already has the value starts nothing. For a created record it says "is", and that this event does not hear a later change.
4. **A condition never leaves in silence.** A trigger that lost its condition would start at each change. So another app, another list or another event keeps the condition, and the form says why it does not fit. A field with no value yet does not save: the gateway answers 422.
5. **A stored condition that no longer fits** shows its reason and the button "Remove the condition". Examples are a lost field, a lost option, another type and a closed list. A condition that did not change still saves.
6. **Another member** reads one sentence with the key of the field. This view starts no read and has no control for the condition.
7. **The cards that wait.** A published workflow can have an approval card that waits. The form says that a new or changed condition ends such a card. After the yes, it writes nothing. A card whose change meets a condition of the workflow still writes. `refusal_at_write` reads the triggers as they are at the write. The sentence does not show when the event is off. It also does not show when another event hears the same change with no condition, because then each card writes.
8. **The helper.** `record_offer.py` tells the model to name the condition in its reply, with the label of the field and the value. The code adds one sentence about it to the reply. No tool and no key of the graph is new.
9. **The flag off.** The catalog has no `record_write`, so each screen is as before. A save that changes a trigger sends the stored condition back as it was.
10. **The focus.** After a choice and after Escape, the focus is on the button that opened the list. "Remove the condition" gives it to the list of fields.
11. **A save sends the triggers only when they changed.** The gateway replaces them as a whole, and it keeps them when the save has none. So an old tab does not remove a new condition with a change of the name. Another member can save the steps with no 403.
12. **A new event has a key of its own on the screen.** So its controls stay with it when another trigger leaves. No save sends the key.

**A repair of 5d-2.** "Fixed value" can take its own list off the screen, when the workflow has two sources. The focus then fell to the page. Now it goes to the control of the field.

**The limits that stay.**

- The gateway names the unread fields of an installed app only for an org with `can` in the app answer. For each other org, the list can hold a field that the save then refuses.
- The form does not say that the source app is paused. The save says it.
- The helper does not check the name or the value of the condition in the reply of the model. The owner picks both from the lists.
- The view of another member names the key of the field and not its label, because it starts no read.
- The date shows in the form of the browser.
- **The last save of a trigger wins.** The gateway has no version check for a workflow. When the owner changes a trigger in an old tab, that save replaces all triggers. A condition that was set after the tab was opened then goes, with no message.

**Fences**: `recordCondition.test.ts`, `StudioCondition.test.tsx`, `StudioCondition.live.test.tsx`, `saveKeepsDetail.test.ts`, `recordValues.test.ts`, `test_workflows_record_condition_r8.py`, `test_workflows_node_offer.py` and `test_workflows_record_offer.py`. `recordCondition.json` holds the cases, and the two sides run them.

## 5f-3a, the owner is told of each lost match

Verified against code on 2026-12-26. Task 6855. `routes/workflows/record_loss.py` holds it.

**What a person gets.** Twelve claims become approved while 5 cards wait. The owner gets one task: "12 record changes were not fully processed: Payments". It names each reason and its number.

1. **What a loss is.** A record change met the condition of a trigger, and it got no approval card. Each loss has one row with the ids of the workflow, the record and the change.

| Reason | Where the row comes from |
|---|---|
| 5 cards wait | A skipped row at the door, or the run row at the gate |
| The stop limit of 5a, or a rush | A skipped row |
| The read of the condition, or of the rights of the owner, broke or took too long | A skipped row, only when the write can have set the field of the condition |
| The workflow is paused, or its connections could not be checked | A skipped row at the door, or the run row at the gate |
| A fault in `start_run`, or a count of 5a that could not be read | A skipped row |
| The card was refused or could not be made | The run row. Its error gives the reason |
| The process stopped before the card | The run row. The sweep finds it |

2. **The mark of a match** is the `delivery_key` with the ids of the record and the change. The run and the skipped row of a match have it. So one change gives one row, also with two events at one time. A trigger with no condition has no key.
3. **The code of the reason** is `trigger_payload.not_started`.
   - **A read that broke.** An update counts when `changed` names the field. A create always counts, because the store fills a first state that the event does not name.
   - **The rights of the owner.** A fault counts as a read that broke. A real "no" stays silent, as in 5b, also when a later read breaks.
4. **A process that stopped** wrote no reason. Two kinds of rows count after 10 minutes: a run that the startup sweep failed before a card, and a run that is `paused` with no pending pause. The first pass that sees a paused run writes the time (`no_card_since`), because no column holds it. A later pause of the run gets a new time.
5. **The status stays.** The sweep ends no run, so an old process can still make its card. 5f-3c ends such a run and starts it again.
6. **The sweep** is `record_loss.scan`, in the org loop of `scan_due_waits`. One organization on the flag has one pass in 10 minutes for each process, and the first pass comes at once. No index holds these rows. A pass with no loss sends two statements in one session. One pass takes at most 20 seconds, with at most 5 seconds for one workflow. A fault stops one workflow or one organization only.
7. **The task.** `park.file_owner_report` files it for the present owner of the workflow. One workflow gives one task in 24 hours. The mark `told_at` and the task commit together, under a lock on the row of the workflow. A loss in those hours waits for the next task. An owner who is not an active member gets no task, and the rows wait.
   - **The app is asked again.** Before a task, the sweep asks if the present owner may read the app of each row. All reasons follow this one rule, because 5b tells a person nothing about a closed app.
   - **Yes:** the task counts the row. **A fault:** the row waits for a later pass, and the other rows go out now.
   - **No:** the row loses its reason and its `delivery_key`, so it is a plain row of 5f-1. It gets no `told_at`, so it starts no 24 hours. No later owner hears of it. When `PACKAGE_HOST_ORGS` is off for the organization, a "no" about the app is not known, because an install can open it again. The row waits then.
   - **Who sees what after a fault.** The door writes the row in the history of the workflow, with ids and no value. Only a person who may see that workflow sees it there. A person who may not read the app gets no task, whatever read broke at the door. When only the read about Studio broke, the door still asks for the app, and a closed app leaves no row.
   - **The advice of the task.** Another value and then the value again helps only a trigger for updated records. For a trigger for new records only, the task says to do the work by hand.
   - **The order.** The right to Studio is asked with no session open. The apps are read before the lock. A new owner in between waits for the next pass.
8. **One start that breaks** does not stop the other workflows of the same change. This holds with the flag off too.
9. **No value** of a record is in a row, a task or a log.

**What is no loss.** A field or an app that is closed to the owner keeps the plain row of 5f-1. A value that the change did not reach has no row.

**The limits that stay.**

- A stop between the commit of the record and its event, and a database that is down, leave no row (5f-4).
- A run that a second gateway started stays `running` when that gateway stops. The next start of the main gateway ends it, and the owner hears of it then.
- A run that fails in a step before its approval is no loss of this slice. The run history and the auto-disable show it.
- A loss of an owner who left waits for the next owner who may read the app. After 30 days, nobody hears of it. The workflow history keeps the row.
- When the read of the condition broke, nobody knows if the value was reached. The task says so.

**Out of scope:** a later start (5f-3b), and a new start after a restart (5f-3c).

```bash
uv run pytest tests/unit/test_workflows_record_loss.py tests/unit/test_workflows_record_loss_r8.py -q
uv run mypy apps/services/gateway/gateway/routes/workflows/record_loss.py
```

**Fences**: `test_workflows_record_loss.py` and `test_workflows_record_loss_r8.py` (R8).

## 5f-3b, a match with no free place waits

Verified against code on 2026-12-28. Task 6848. `routes/workflows/record_queue.py` holds it. It changes rows 1, 2 and 4 of the table of 5f-3a for a workflow that may wait.

**What a person gets.** Eight claims become approved in one minute. The owner gets 5 cards. The other 3 claims wait. When the owner answers a card, the oldest claim that waits gets its card in about one minute.

**The owner decided (task 6848, 2026-12-27).** A match of a paused workflow waits too, and its card comes after the repair. At most 100 changes of one workflow wait, for at most 30 days. At most 5 cards are open. The platform asks each record again before its card. Nothing is written without a yes.

1. **The row.** A waiting change is one row of `workflow_runs` with the status `queued` and `started_by` = `waiting:studio`. It has the ids of the app, the record and the change, and the `delivery_key` of 5f-3a. It holds no value of the record.
2. **Who may wait.** Each write of the workflow has its own approval, and each other step is a data step (`engine/safe.py`). So no loop can live in the line, because each turn needs a yes. Each other workflow keeps the lost row of 5f-3a.
3. **What waits at the door.** The place comes first and the stop limit of 5a second, so many real approvals at one time wait.

| At the door | Result |
|---|---|
| The workflow is paused, or its connections could not be checked | It waits |
| 5 places are taken, or another change waits already | It waits |
| `start_run` refuses, because two runs are live | It waits |
| A place is free, no other change waits, and the workflow is at the limit of 5a | It is lost, and the owner is told |
| 100 changes wait already, or the row could not be written | It is lost, and the owner is told |

4. **A taken place** is an open write card, or a record run that can still make a card. Such a run is live, also after a yes, or its card is not written yet. It holds its place for at most 1 hour. The hour begins at its start or at its last answer.
5. **The sweep** is `record_queue.scan`, in the org loop of `scan_due_waits`, after the answered cards. An organization off the flag has no statement, and its rows stay. The oldest change starts first. Each start counts for the limit of 5a.
6. **The question comes again**, with the code of the door, for the present owner:

| The answer | Result |
|---|---|
| The owner may read the app, and the value is still there | The run starts with the live version |
| The value or the record is gone, or a later change touched the field | The row ends as `cancelled`. No task |
| The trigger or the workflow was deleted | The row ends as `cancelled`. No task |
| A trigger with no condition hears the change now | The run starts, as at the door. No condition is asked |
| The live version may not wait (point 2), for example because it got a step that sends mail | The change does not start. It is a lost match, and the owner is told |
| A fault, or an app or a field that is closed to the owner | The row stays. The sweep asks again after 10 minutes, and the other rows go on |
| The workflow is paused, or it or its trigger is switched off | The row stays |

7. **One start.** `start_run` takes the waiting row with one UPDATE and writes no second row. Two sweeps at one time start it once. A refused start leaves the row in the line.
8. **The age.** After 30 days, the row is a lost match, and the owner is told.
9. **The history.** The waiting changes come after the runs, and the next one to start is the first. So they hide no card and no failure. The gallery does not take a waiting row as the last run.
10. **The time.** One pass takes at most 20 seconds for one organization and about 5 seconds for one workflow. The workflow that had its turn the longest ago comes first. Each question has a deadline of 3 seconds. The start has none, because a stop after its commit would leave a run with no task.

**The limits that stay.**

- Two events at the same instant can both find the last place. So can an event or a pass that comes after a yes and before the run goes on, for a workflow with two approvals. The gate counts again under its lock, and since 5f-3c the second run goes back into the line.
- `start_run` allows two live runs of a workflow. So 5 free places can take three passes.
- A row whose app is closed to the owner for 30 days becomes a loss. 5f-3a asks for the app again before it tells anybody.
- The time of the next question is in the memory of one process. A second process can ask sooner.

**Out of scope:** a full gate and a restart (5f-3c), and a limit for the whole organization. The card does not name the changes that wait.

```bash
uv run pytest tests/unit/test_workflows_record_queue.py tests/unit/test_workflows_record_queue_r8.py -q
uv run mypy apps/services/gateway/gateway/routes/workflows/record_queue.py
```

**Fences**: `test_workflows_record_queue.py` and `test_workflows_record_queue_r8.py` (R8).

## 5f-3c, a start that was cut off comes again

Task 6856. Design of 2027-01-01, with the corrections of its audit. `routes/workflows/record_again.py` holds it. AGENT-SAFE. The flip is OWNER-GATE.

**What a person gets.** A claim becomes approved, and the platform restarts in the same second. The owner still gets the card, in about three minutes. Without this slice, the owner gets a task about a lost change and does the work by hand.

1. **Which runs come again.** A run of a record change that met a condition, and that got no card yet. `record_queue.can_wait` must say yes for the version of the run: data steps and approved writes only. So nothing outside the run happened, and a second start repeats nothing. A run with any row in `workflow_run_pauses` never comes again, because a person may have seen its card.
2. **How it comes again.** One transaction locks the row of the workflow first. Then ONE UPDATE ends the old run as `cancelled`, with plain words of its own. It takes the `delivery_key` away and writes the mark `came_again`. Then an INSERT puts a new row of the same change into the line of 5f-3b. It has the key and the three ids. The sweep of 5f-3b asks each question again, and it starts the change. The history shows one row for each start.
   - **The exact conditions.** The run has a record link, the starter `event:studio` and a key `record:`. It has no `told_at`, no `not_started` and no pause row. The startup sweep takes `running` only. The gate and the scan take `paused` only. A run that the owner was told of never comes again.
   - **A conflict or a fault** rolls back both steps. The INSERT has no `ON CONFLICT`.
   - **The marks.** The new row takes the payload with no mark of `record_loss.MARKS`. Only `cuts` and `first_at` are written again. The engine gets a payload with no mark.
3. **A new row, not the old one.** A second gateway can still run the old start. Its run id then names an ended run. It can write no card and no status there, and it cannot touch the new start.
4. **The fence at the card.** `record_write.hold` locks the row of the workflow, and then it locks the row of its run. The run must be `paused`. If it is not, no card is made. So either the card exists and no new row comes, or the new row exists and no old card comes. A run that is still `running` there lost its own status to a database fault. It comes again as one cut. When it may not, it ends and the owner is told.
5. **The fence at the end of a start.** `service._finish_run` writes nothing to a run that came again. The guard is in the WHERE of its one UPDATE, and it does not ask the flag. The row must be `cancelled`, have a `package_id`, have no `delivery_key` and hold the mark. The mark alone never decides, because a member can type any payload. `runs.input_for` takes out each mark of `record_loss.MARKS`, for a run with a record link only.
6. **Three causes.**

| The cause | Who sees it | Result |
|---|---|---|
| 5 places are taken at the card, or the workflow is paused there | `record_write.hold` | Back in the line. It counts as no cut, and the number of cuts stays |
| The run is `running` when the gateway starts | `service.reconcile_orphaned_runs`, before it fails such runs | Back in the line. It counts as one cut |
| The run is `paused` with no pause row for 2 minutes | `record_queue.scan`. It writes the time itself in each pass (`no_card_since`) | Back in the line. It counts as one cut |

   - **The startup sweep cannot hang the gateway.** Each run comes again in a transaction of its own, with a `lock_timeout` of 2 seconds. The old step comes after that, in one transaction as before. All runs of one organization have 10 seconds together. A run that a fault, a lock or the deadline stops is failed by the old UPDATE, and the owner is told.
   - Both sweeps look at runs of the last 30 days, as 5f-3a does.
   - A run with no stored version, a broken version or a deleted workflow behaves as today.
   - A change that came back for a pause is asked again after 10 minutes.
7. **Three cuts.** The third cut does not come again. The run keeps the state of 5f-3a, and the owner is told.
8. **The 100 waiting changes.** A change that comes back was accepted before. So it goes into the line also when 100 changes wait. It is then among the oldest ones, because the line has the order of the changes.
9. **The 30 days.** The take of a waiting row writes `first_at` from the old `started_at`, when the row has no `first_at`. A run that came from the door uses its own `started_at`. A row that comes back takes `first_at` as `started_at`. So the age does not start again.
10. **A place for a run after a yes.** Such a run has an answered decision on its pending pause, or it is live with a resolved approval pause. It holds its place for at most 1 hour after the answer. Each run that the gate counts is a run that the door and the sweep count. So the two cannot send a change to and fro. The gate counts the cards and these runs in ONE statement, after its lock. Only the first card of a run that may wait uses the new count. Each other card counts open cards only, as today.
    - Today, the door and the sweep count such a run only after its resume, and the gate never counts it.
11. **A new version that may not wait.** The sweep asks the trigger first, as today. Then it loads the live version. A version that is missing leaves the row. If the version may wait, the rights and the condition follow as today. If it may not wait, the sweep asks only the condition, for the present owner. "No" ends the row with no task. "Yes", or a trigger with no condition, ends it with "new steps". A fault, or a field or an app that is closed to the owner, leaves the row. Today, a version with a task step gives "ask later" for 30 days, and then the wrong reason.
12. **The stop limit of 5a** counts each start, also the second one. The sweep waits at the limit, as in 5f-3b.
13. **The health of the workflow.** A cut that comes again is `cancelled`, so it is no failure for the auto-disable. It also ends a series of failures, as each cancelled run does.
14. **The flag.** An organization off `WORKFLOW_STUDIO_WRITE_ORGS` gets no new statement, and each run behaves as on `main`. No migration. ⚠️ The flag goes on only after the release with this slice is the only gateway.

**Done when**

1. Five cards are open, and a run reaches its card. It ends, its change waits, and no task is filed. After one answer, the change gets its card.
2. A run is `running` at the start of the gateway. Its change waits again, and then it gets one card. A run that is `paused` with no pause row does the same.
3. The third cut gives the owner one task, and no new start.
4. The old process goes on after the sweep took its run. It makes no card, writes no status, and ends no other run. This holds in both orders of the two transactions, on a real database. In the other order the card stays, and the change does not come again.
5. A run with two approvals gets its second card. This holds with four other cards, and with a new match between the yes and the second step. A cut after its first write does not come again.
6. A workflow with another step, such as a mail, behaves as today. The run fails, and the owner is told. With 4 open cards and one run after a yes, it gets its fifth card.
7. A timer run, a schedule run, a webhook run and a run with no condition behave as today. A manual run, a webhook run and a safe test with the marks in the payload end as today.
8. The new waiting row has the time of the first start, and its key is unique. A second event of the same change makes no row. A change that waited 29 days and was cut keeps its first time.
9. Off the flag, no statement of this slice goes out.
10. A live version with a task step ends the waiting change. The reason is "new steps", and the owner is told. When the value is gone, the change ends with no task. A missing version leaves the row.
11. Two sweeps and one free place start one change. The count in `record_queue.keep` comes after its lock.
12. A run that the owner was told of never comes again, in both orders of `_tell` and the new start.
13. A return for a full gate keeps the number of cuts, and the new row holds no `no_card_since`.
14. With a full line and no answer, ten sweeps make no new row.
15. A lock on the workflow at the start does not stop the gateway. The run fails, and the owner is told.

**The limits that stay.**

- A run that a second gateway started stays `running` when that gateway stops. The next start of the main gateway finds it.
- A cut between the yes and the write goes back on its card, as in 5b. This slice does not change it.
- A cut between the first write and the second card is no loss of 5f-3a. The run history shows it.
- The second card of a run can still lose its place to three things. They are a card of a schedule run, a run with no condition, and a yes that is older than one hour. The owner is then told, as today.
- The list of runs of a record shows both rows. A page walk can miss the waiting one when it starts in between. The gallery shows `cancelled` while the change waits.

**Verify with**

```bash
uv run pytest tests/unit/test_workflows_record_again_r8.py tests/unit/test_workflows_record_queue_r8.py tests/unit/test_workflows_record_loss_r8.py tests/unit/test_workflows_record_condition_r8.py -q
uv run pytest tests/unit/test_studio_workflow_write_r8.py tests/unit/test_workflows_safe_test_r8.py tests/unit/test_workflow_runs_record_link.py tests/unit/test_workflows_start_run_org_fence.py tests/unit/test_workflows_automation_health.py -q
uv run pytest tests/unit/test_workflows_record_queue.py tests/unit/test_workflows_record_loss.py tests/unit/test_workflows_engine.py tests/unit/test_deploy_pipeline.py -q
uv run mypy apps/services/gateway/gateway/routes/workflows/record_again.py
```

**Files**: `record_again.py` (new), `record_write.py` (`hold`, the counts), `record_queue.py`, `record_loss.py` (the marks), `runs.py` (`input_for`), `service.py` (`reconcile_orphaned_runs`, `_finish_run`, the take of a waiting row), `tests/fences.json`. **Fence**: `test_workflows_record_again_r8.py` (R8).

## 5g-1, a link to a CRM record

Verified against code on 2026-12-26. This section is slice 5g-1, task 6882. `routes/workflows/record_links.py` holds the rule of the kinds and the read of the CRM. `record_values.py` reads the record, as in 5d.

**What a person gets.** A claim gives its customer to the payment record. The card shows the name of the customer, and the yes writes exactly that customer.

```json
{"package_id": "<app B>", "action": "add",
 "source": {"package_id": "<app A>", "object": "claim"},
 "data": {"payer": "{{trigger.record.customer}}"}}
```

1. **The links.** A relation to `crm.lead`, `crm.contact`, `crm.company` or `crm.deal` copies. An older name counts as its new name, so `crm.account` copies to `crm.company`. The two fields have the same kind and the same `many`.
2. **Each other link gets no card.** Examples are a person, a task, a project, a product and a file. A lines field, an old target and a list of a Studio app are out too. The text is the one of 5d for two kinds of value.
3. **The reader is the owner of the workflow.** The code asks the open reader of the CRM as that person. So the feature, the switch of the CRM and its access rule hold. "Not found" and "not permitted" give one text.
4. **The place of the read.** `RecordValues.prepare` runs directly before the session of the card. It runs again directly before the transaction of the write. The CRM reader opens its own sessions, and no other session is open then. The read has a limit of 5 seconds.
5. **The refusals come first.** A sensitive, secret-named, computed or hidden field ends the run. The code then never asks the CRM. This holds for the source and for the target.
6. **The card** shows the name and the hint of each copied link, as `Acme` (`Company · Pumps`). It shows no id. A record with no name gets no card.
7. **All links or none.** One closed link stops the step. A step copies at most 100 links.
8. **The yes binds the id.** A new name of the same customer does not stop the write.
9. **The write asks again.** It reads the record in its own transaction. Another customer gives `record_values_changed`. A link that `prepare` did not open ends the run. So does a customer that the owner cannot open now.
10. **A fault is no refusal.** The run ends as `failed`, and nothing is written. No text says that the record is gone.
11. **No id and no name in another place.** The question, the notification, the log, the audit row and the run hold none. The card is a task of the owner, and it keeps its text, as in 5d.
12. **What a reader of app B learns.** The copied value is an id. The app names it only for a person who may open the CRM record.

### Acceptance

1. A claim with a customer gives a payment with the same id after the yes.
2. `crm.account` copies to `crm.company`. A contact does not copy to a company.
3. A `task` never copies, as a list of an app or as the core task. A list of app A never copies to app B.
4. Two customers with one name show a hint each, and the write keeps each id.
5. An owner without the CRM gets no card. The same holds for a customer of another organization, with the same text.
6. An owner who loses the CRM after the card writes nothing. The same holds for a customer that is deleted or merged. A renamed one is written.
7. In a list of 3 links with one closed link, nothing is written. 101 links give no card.
8. The CRM reader runs while no session is open.
9. No log, run row or audit row holds the id or the name.
10. 5g-2 gives the link to the editor, and 5g-3 gives it to the helper. A step with no link asks no CRM.

### Commands

```bash
uv run pytest tests/unit/test_studio_workflow_write_links_r8.py tests/unit/test_studio_workflow_write_values_r8.py -q
uv run pytest tests/unit/test_studio_workflow_write_r8.py tests/unit/test_workflows_node_offer.py tests/unit/test_workflows_record_offer.py -q
uv run mypy apps/services/gateway/gateway/routes/workflows/record_links.py
```

**The limits that stay.**

- A merge of two customers between `prepare` and the commit leaves the old id. A merge after the write does the same, and task 6846 owns the repair.
- The hint of a company is its industry. Two companies with one name and one industry look the same.
- A step that takes values reads the source record one time more, also when it copies no link.
- A refusal at the write of a closed link names no field.
- The CRM reader shows "(untitled)" for a record with no name. So a customer with that exact name gets no card.

**Out of scope:** a person. A person field can give access to a record, and the owner decides that.

**Flag and migration.** The flag is `WORKFLOW_STUDIO_WRITE_ORGS`, read by `core.studio_write_on` only. No migration.

**Fence**: `test_studio_workflow_write_links_r8.py` (R8 and hermetic).

## 5g-2, the picker of a link

Verified against code on 2026-12-26. This section is slice 5g-2, task 6883. `lib/recordValues.ts` holds the rule, and `RecordValues.tsx` draws it in the form of the step. The gateway still decides at the card and at the write.

**What a person does.** The owner opens the list beside "Payer". The list holds "Customer", and under it "The same company. The card shows the name." The owner picks it. The form then says "Customer (the same company)", and that the approval card shows the name of the company before the yes.

1. **One source of the rule.** `GET /workflows/catalog` sends it as `record_write.values.links`, from `record_links.offer`. The key holds the type, and the kind of each name that a field can hold, an older name too. So the editor holds no list of kinds and no list of older names. An old editor ignores the key. A new editor without the key offers no link.
2. **The list** holds a link when both fields link to the same kind and have the same `many`. The rules of 5d-2 for a computed, sensitive, secret-named or unread field stay the same.
3. **A stored link that no longer fits** shows its reason at its field. The form names the two kinds, or says that one field holds only one record. The form saves nothing until the owner repairs it.
4. **What the form says under a link.** The card shows the name before the yes. If the owner cannot open the record in the CRM, the step stops. The name shows only to a person who may open it in the CRM.
5. **What the step stores** is the value of 5d-2, `{{trigger.record.<key>}}`. It holds no id and no name.
6. **Another member** reads the text of 5d-2, with the key of the field. This view shows no id.
7. **The helper** offers the same links (5g-3).
8. **The flag off.** The catalog has no `record_write`, so each screen is as before.

**The limits that stay.**

- The form does not know if the CRM is on, or if the owner may open it. The run says it.
- The word of a kind, as "company", is a word of the editor. A new kind reads "CRM record" until the editor has a word for it.

**Fences**: `recordValues.test.ts`, `RecordLinks.live.test.tsx`, `test_workflows_node_offer.py` and `test_workflows_record_offer.py`. The `links` cases of `recordValues.json` hold the two sides equal. One R8 test in `test_studio_workflow_write_links_r8.py` joins 5f-3a and 5g-1. A closed customer before the card gives the owner one task, with no id and no name.

## 5g-3, the link in the workflow helper

Verified against code on 2026-12-27. This section is slice 5g-3, task 6884. The code is in `routes/workflows/record_offer.py`. The rule of the kinds stays in `record_links.py`.

**What a person does.** The owner writes "make a payment for each approved claim" to the helper. The helper adds the approval and the step, and the payer of the payment takes the customer of the claim. The reply says that the card shows the name of the customer.

1. **What the block says of a link.** It gives the key, the type `relation`, the kind, `many` and `required`. The kind is the one name of `record_links.link_kind`, so `crm.account` reads `crm.company`.
2. **Which link copies to which.** `record_links.fits` decides, as at the write. The block and the check hold no list of kinds. `COPIES` stays plain.
3. **A link takes a copied value only.** Each fixed value is a problem: an id, a name, an object, a list, or a reference inside an object. The problem names the key of the field, and never the value. So an id from the talk never goes into the step.
4. **A list with a required link** is in the block. The source list can have no such link, or the step can have no source. The answer then never passes. The rules tell the helper to say which link is missing and to return no graph.
5. **Each other link leaves no trace.** Examples are a sensitive, computed or filled link, and a lines field. A person, a file, a task and a list of the app leave none either. A required one takes its list with it.
6. **The reply.** For a link that the step fills, the code adds two sentences. The card shows the name of each linked record. If the owner cannot open one in the CRM, the step stops and adds nothing. The chat tool cuts a reply at 2,000 characters. So the code cuts the words of the model first, then long names, and never its own sentences.
7. **A stored write** with a link stays for each member, as in 5e.
8. **The flag off.** The helper gets no offer, so the prompt is as before. With the flag on and no link in a list, only the rules change.

**The limits that stay.**

- The helper does not know if the CRM is on, or if the owner may open it. The run says it.
- The offer is no security boundary. The card and the write ask the CRM as the owner (5g-1).
- The tests use a fake model. No test shows that a real model obeys the rules. The code refuses a wrong step.

**Fences**: `test_workflows_record_offer.py` runs the `links` cases of `recordValues.json` over the helper. The editor and the card run the same cases. One R8 test in `test_studio_workflow_write_links_r8.py` goes from the graph of the helper to the payment. It uses the real save, the real publish, the card and the write.
