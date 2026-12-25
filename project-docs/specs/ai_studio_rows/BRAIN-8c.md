# BRAIN-8c

Tier: HIGH

Gate: AGENT-SAFE to build dark. The flip is OWNER-GATE (`enforcement-flip`)

Task: 6612. Depends on BRAIN-8a and BRAIN-8b

## What

**A Studio app asks to change a CRM deal or to add a project task. The member approves a card each time, and the write runs as the member.**

Two actions, and no other:

| Action | Route | Class |
|---|---|---|
| `crm.update_deal` | `PATCH /crm/deals/{record_id}`, with `If-Match` | B |
| `projects.create_task` | `POST /projects/tasks` | B |

- **Who.** Each member who can use the app may ask, whatever the role of the member in the app is. The owner decided this on 2026-12-23 (task 6612). The answer is option A: "Yes, with an approval card each time". The card and the access of the member in the CRM or in Projects decide.
- **Card only.** No call writes directly, no click writes, and one card holds one change.
- **The ask reads first.** The door reads the deal or the project as the member, with no session open. A refusal of the CRM or of Projects goes to the caller, and no card opens.
- **The card** has a title that the server writes. Under the mark "Text from the app. Check it." it shows the name of the deal or of the project. It shows each old value and each new value. A stage and a lost reason show by name. A new value is never cut. A long old value is cut with words that say so. An amount shows its currency, also when the call names no currency.
- **The place of a new task.** Two projects can have one name, so an app could name a double of a known project. The card shows each parent, one on each line. It says if the project is a personal project or a shared project. It shows the lead, and who made the project and when. A parent that the member cannot open is said, and it is never named. A path that is too long says that it has more levels.
- **What the app does by itself.** A move to a won or lost stage has the line "This closes the deal and can start automations." The card then never says that the member can undo it. Each other stage move has a note about automations. A deal with no probability takes the one of the stage, and a note says so. A new task can start automations, and a delete does not stop them. A note says so.
- **Who asks.** The line under the title is "An app asks for this change." The owner of the app writes its name, so the name is a row under the mark. It is on one line and has at most 60 characters.
- **The end of a card.** A card with the state `refused` or `unknown` has no line about undo or about an effect.
- **The words of a value.** An amount has the money format of the CRM, with no rounding. An importance shows as the flag of Projects, "Important" or "Not flagged". A time shows in the zone of the member, with the year and the name of the zone.
- **No card for a change that can never run.** The ask refuses a time with no zone, because the app would store it as UTC. It refuses a date that is no date, a blank name and a currency that is not three letters. It refuses a lost stage with no reason, and a stage that the pipeline of the deal does not list. It refuses an archived project, a folder and a space. Each number has a range: probability 0 to 100, importance 0 to 3, an estimate from 0, and an amount of two decimals below 10^12. The args schema of each action says these rules.
- **One limit for the reads.** The reads behind one card have 20 seconds in all. Past that, the ask gives 503 and no card opens.
- **The screen gets no sentence of the CRM or of Projects.** Such a sentence can name a record. The card of the host shows it. The frame of the screen gets a fixed sentence of ours. A refused ask opens no card, so the screen gets the fixed sentence only.
- **The spend goes first.** The door spends the approval and commits. Then it sends the write, with no session open. Then it records the result. So one approval sends at most one write.
- **A refusal is not a success.** When the CRM or Projects refuses the write, the state of the request is `refused`. A deal that moved after the card gives 412.
- **An unknown result is said as unknown.** A timeout or a fault of the app gives the code `result_unknown` and the state `unknown`. Nothing sends the write again. The second try of an object write after a lost answer (task 6499) never applies to a core write. A call with no answer can still write later, also when the request still reads `approved`. So the page then says that the result is not known, and never that the change did not run.
- **The answer** holds the id of the record and `updated_at`, and no other value. The PATCH of a deal answers the whole deal, so the door drops the rest.
- **The keys.** A deal takes `name`, `status_id`, `amount`, `currency`, `probability`, `expected_close_date`, `lost_reason_id`, `lost_note`, `next_step` and `description`. A task takes `project_id`, `title`, `description`, `importance`, `estimate_mins`, `start_date` and `due_at`. Each other key is refused at the ask. A null value is refused too, because the call builder drops it.
- **Dark.** `STUDIO_CORE_WRITES_ORGS` is empty by default. It also needs `STUDIO_CORE_READS_ORGS`, `STUDIO_DOOR_OPS_ORGS` and `APP_REQUESTS_ORGS`.

**The rule of the store of the app does not change.** An app that reads the core saves no record in its own store for a member who is not its owner (BRAIN-8a, BRAIN-8b).

## Accepted risk

An app can put the text of a deal into a new task. The owner of the app can perhaps read the project of that task, and not the deal. With option A, the owner accepted this risk on 2026-12-23. So the card of a new task shows the project by name, and the whole title and description. A text that the card cannot show whole is refused, and it is never cut. A core write can also carry a sensitive value (SHARE-2c) from the store of the app, and Projects does not know its level. The member sees the whole text on the card.

## Not in scope

- A delete, a lead, a contact, an organization, or a change of a task that exists.
- Assignees, a Check (`check_text`), a Goal, an epic contract, tags and custom fields.
- A null value that clears a field.
- A chat tool, a skill, a workflow, and the MCP door (task 866 keeps that one).
- More than one change on one card.
- A refusal at the ask for a stage that needs other fields, or for a deal with no pipeline whose new stage is not in the default one. The CRM refuses these after Approve, and the state is `refused`.

## Paths

- `packages/acb_common/acb_common/app_manifests/base.py`, `__init__.py`, `crm.py`, `projects.py`: the mark `studio_write` and the view `STUDIO_WRITE_APPS`. The view is never in `APPS` or `STUDIO_APPS`.
- `apps/services/gateway/gateway/routes/studio/core_write.py`: the keys, the card, the send and the answer.
- `apps/services/gateway/gateway/routes/studio/invoke.py`, `door_op.py`, `actions.py`, `flags.py`, `skills.py`: the checks, the order, the one loopback and the catalog.
- `apps/services/gateway/gateway/app_requests.py`, `packages/acb_auth/acb_auth/app_requests.py`: the card data, and the states `refused` and `unknown` after a spend.
- `workbench/control_plane/src/lib/studio/`, `src/lib/appRequest.ts`, `src/components/AppRequestCard.tsx`, `src/components/studio/`: the ask of a screen, the card and the words.
- No migration. The request is JSON in `content_metadata`.

## Done when

| # | Point | Fence |
|---|---|---|
| 1 | Exactly two write pairs exist | `test_studio_core_writes.py` |
| 2 | `APPS`, the MCP scopes and the ten reads do not change | `test_studio_core_writes.py`, `test_studio_core_reads.py` |
| 3 | An ask writes nothing in the CRM or in Projects | `test_studio_core_writes_r8.py` |
| 4 | An approved request writes one time, as the member | `test_studio_core_writes_r8.py` |
| 5 | The card shows the name of the deal, old and new values, and the stage or the project by name | `AppRequestCard.test.ts`, `test_studio_core_writes_r8.py` |
| 6 | A name from a record is a marked value, and never the title | `AppRequestCard.test.ts`, `test_studio_core_writes_r8.py` |
| 7 | A deal that moved after the card gives 412, and the state is `refused` | `test_studio_core_writes_r8.py` |
| 8 | A member with no CRM right gets the 403 of the CRM, and no card opens | `test_studio_core_writes_r8.py` |
| 9 | Only the named keys pass | `test_studio_core_writes.py` |
| 10 | A preview, an outside agent, a workflow and a run with no person write nothing | `test_studio_core_writes_r8.py` |
| 11 | A click never writes to the CRM | `ccBridge.test.ts`, `test_studio_core_writes_r8.py` |
| 12 | The answer holds the id and the stamp only | `test_studio_core_writes_r8.py` |
| 13 | With the flag off, the catalog and the door answer as before | `test_flag_registry.py`, `test_flag_reload.py`, `test_studio_core_writes_r8.py` |
| 14 | The audit row holds the op and the request id, and no value | `test_studio_core_writes_r8.py` |
| 15 | A viewer with the CRM right moves a deal after the card. A viewer with no right gets the refusal and no card. A member with no install gets the 404 | `test_studio_core_writes_r8.py` |
| 16 | A timeout or a 5xx says that the result is not known, and nothing sends the write again | `test_studio_core_writes_r8.py`, `screenAskModel.test.ts` |
| 17 | Two projects of one name give two different cards | `test_studio_core_writes_r8.py`, `AppRequestCard.test.ts` |
| 18 | A move to a won or lost stage says what it does, and never that the member can undo it | `test_studio_core_writes_r8.py` |
| 19 | A change that can never run opens no card: a date, a range, a lost reason, an archived project, a folder, a space | `test_studio_core_writes.py`, `test_studio_core_writes_r8.py` |
| 20 | The frame of a screen gets no sentence of the CRM or of Projects | `realDoor.coreWrites.test.ts`, `screenAskModel.test.ts` |
| 21 | Half of a surrogate pair gets a 422 at the ask, for a core write and for an object write | `test_studio_core_writes_r8.py`, `test_studio_action_door_r8.py` |
| 22 | An amount shows the currency of the deal, in the money format of the CRM | `test_studio_core_writes_r8.py`, `AppRequestCard.test.ts` |
| 23 | A time with no zone opens no card, and a time shows in the zone of the member | `test_studio_core_writes.py`, `AppRequestCard.test.ts` |
| 24 | Slow reads end in 503 with no card | `test_studio_core_writes.py`, `test_studio_core_writes_r8.py` |
| 25 | The card names the app that asks, only under the mark. A refused or unknown change promises no effect. An importance shows as a word | `AppRequestCard.test.ts` |
| 26 | Each module of the chain imports first in a fresh process | `test_studio_core_writes.py` |
| 27 | A stage of another pipeline opens no card | `test_studio_core_writes_r8.py` |
| 28 | A project that moved, or that has another name or lead, gives a new card at the next ask. An old approval adds no task there, and it stays unspent | `test_studio_core_writes_r8.py` |
| 29 | After a lost answer, no refusal reads as "not saved" unless the request says so | `screenAskModel.test.ts` |
| 30 | With the roles of an app on (`can`), a core write of a member who does not own the app still opens the card, and the screen counts it | `memberCan.test.ts` |

## Verify with

```
uv run pytest tests/unit/test_studio_core_writes.py tests/unit/test_studio_core_writes_r8.py
uv run pytest tests/unit/test_studio_core_reads.py tests/unit/test_studio_core_reads_r8.py tests/unit/test_studio_door_op_r8.py tests/unit/test_studio_workflow_write_r8.py tests/unit/test_app_requests_r8.py tests/unit/test_flag_registry.py tests/unit/test_flag_reload.py
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/lib/studio src/components src/app/build/apps/lib
```

The R8 suites need a database (`scripts/dev_db.sh`). Without one they skip, and a skip is not a pass.

## Flip note

The flip is the act of the owner. Do these steps for one organization first.

1. Tell the owner the accepted risk above, in the words of that section.
2. Check that `STUDIO_CORE_READS_ORGS`, `STUDIO_DOOR_OPS_ORGS` and `APP_REQUESTS_ORGS` hold the organization. Check that `AGENT_ACCESS_ENABLED` is on. Without it, the page cannot read the request, so no card shows.
3. Set `STUDIO_CORE_WRITES_ORGS` to that organization. A reload applies it with no restart.
4. Move one test deal and add one test task through the card. Read the two audit rows.
5. To stop, take the organization out of the flag. A request that is open then runs nothing.
