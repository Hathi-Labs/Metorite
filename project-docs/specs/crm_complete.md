# CRM complete: the full CRM, rung by rung (WS-CX)

**Status: ACTIVE, 2026-12-10.** Epic 2732 (WS-CX), CRX-0 task 2733. Verified against
code on `origin/main` at `e486662823` on 2026-12-10. The owner approved the ladder
and Q1 to Q7 (all A) on 2026-12-09, and Q8 A, Q9 A and Q10 on 2026-12-10.
Q10: the Fracktal Works team works in Metorite. Zoho is a past record.
Rung 5 is ACTIVE by the owner's words of 2026-12-10: "make CRM fully featured".

Rung 11 (places and the map, §18) is ACTIVE by the owner's words of 2026-12-12
(task 6236). Slice 11f-1 is built, dark, on 2026-12-21.

Slice 10g-1, the store and the routes of a quote, is built, dark, on 2026-12-30 (task 7089). Slice 10g-2, the quotes on the deal, is built, dark, on 2026-12-30 (task 7295). Slice 10g-3, the quote as a PDF marked DRAFT, is built, dark, on 2026-12-30 (task 7296).
Slice 10g-4, the quotes in the chat, is built, dark, on 2026-12-31 (task 7297).
Slice 10g-5, the next version and a copy, is built, dark, on 2026-12-31 (task 7298).
Slice 10g-6a, the GST rate on each line, is built, dark, on 2027-01-01 (task 7507).
Slices 10g-6c and 10g-6d, the tax that a quote keeps and shows, are built, dark, on 2027-01-01 (tasks 7509 and 7510).
Slice 10g-7, the GST rate and the code of a product in the chat, is built, dark, on 2027-01-01 (task 7538).

This spec is the **single owner** of the rungs of the full CRM. Metorite holds
the state of each slice (D118). This spec holds the scope, the order and the
acceptance. The plan page `project-docs/research/crm_full_plan_2026-12/index.html`
is the **intent page** (D265 A). The evidence is in `evidence.md` beside it.

## 1. What this spec owns, and what it points to

| It owns | It points to, and never copies |
|---|---|
| The ladder of rungs 1 to 10 (§3) | Web forms, hosted page, consent, thank-you mail: `crm_conversational.md` CRM-M10 |
| The slices of rungs 1 to 10 (§4 to §7a, §12 to §16) | Many deal pipelines (CRM-M3) and lead pipelines (CRM-M4): `crm_conversational.md` |
| The journey log and the funnel (§7) | CRM events and automations: `crm_conversational.md` CRM-M14 |
| Value groups (§5) | The Native and Mirror modes, the tenant port: `crm_platform.md` |
| The gate and flip rules (§2, §8) | Salesforce and the other mirrors: `crm_connectors.md` |
| | The one record card frame: `one_record_card.md`. The as-built record: `crm_app.md` |

**Non-goals.**
- No second pipeline engine. No "Funnel" object (Q1 A: a funnel is a saved report over stages).
- No multi-touch attribution (Q3 A). No visitor tracking before a form (Q4 A, D246.4).
- No REST API or webhook product (Q6 A). Inbound only (D241.9).
- No Mirror-mode write in rungs 1 to 6.

**Decisions that bind.** Cite them. Do not reopen them.
- D205: blocks and seams. D206.4: CRM complete.
- D211 and D265: the ladder and the intent.
- D238: Studio boundaries. D241: front office.
- D246: forms. D266: forms are on for all organizations.
- D95: Native and Mirror.

## 2. Rules for every slice

1. **D265 A. One intent page and one Why line.** This feature has its intent page
   (the plan page). Each task carries a one-line Why and the link to that page.
2. **D265 B. A rung closes only after a live walk.** The walk runs on production with
   real data. The task comment holds what the walk saw, in words and counts. A green
   test does not close a rung.
3. **D265 C. Each dark item gets a dated flip task.** §8 lists them. A flag that
   stays off with no dated task is a defect.
4. **D265 D. State lives on the board only.** Do not write status into this file.
   The header holds dates and decisions, and the board holds the rest.
5. **R5, R6, R7, R8, R10** of `work_plan.md` §1 bind each slice. A new table is
   tenant-scoped. A migration is expand only. Each rule names its fence. SQL runs on
   a real Postgres. Each slice names its rung.
6. **Gate labels.** Each slice says **AGENT-SAFE** or **OWNER-GATE**. A builder refuses
   an OWNER-GATE act, says so, and hands it over with the exact words the owner must say.
7. **Verification commands** (all slices, from `engineering_practice.md` §1):
   `bash scripts/dev_db.sh` then `eval "$(bash scripts/dev_db.sh --export)"`,
   `uv run python scripts/affected_tests.py --run`, and in `workbench/control_plane`
   `npx tsc --noEmit && npx vitest run <files>`. Each slice names its own tests.
8. **Every anchor below is a hint.** Re-verify each file and line at dispatch.
   The code is the fact.

## 3. The ladder

| Rung | Name | Demo on production |
|---|---|---|
| 0 | Leaks and broken live features | Tasks 1827, 2313, 1444, 1570 on the CRM project. They outrank the ladder. |
| 1 | Fracktal's CRM tells the truth | In the Fracktal org, the Funnel report narrows from Zoho's real stage history. Win rate counts real won and lost deals. A converted lead opens its deal. The New lead form asks only for what a person types. |
| 2 | Website leads land with their source | The owner pastes one script line on the website and submits. The lead shows its form, tag, UTM and page. Source groups and filters. |
| 3 | Shape your funnels | The owner makes a "Website enquiries" lead pipeline that feeds "Machines", edits its stages, converts a lead and sees the deal land. |
| 4 | See where leads drop off | Reports, Funnel, "Website enquiries to Machines", 90 days. Click a drop and see the leads. The chat gives the same numbers. |
| 5 | See the whole journey | A journey strip on each record, a flow chart, cumulative flow, cohorts, source to revenue, saved funnels on the CRM Home. Adds the flow chart kind. The CRM read operations open on the door for the chat's scripts. |
| 6 | Bring your data, keep it clean | CSV and Excel import with a field map and dedupe (CRX-2), merge, bulk edit (task 2735), a recycle bin, tags. A first-run path for a new org. Slices: §12. |
| 7 | Keep your CRM | Mirror mode for any source with history. Salesforce on the CRM boards (MIR-3). Form leads written to Zoho or Salesforce (Q5 A). Reps see the copy (MIR-Q6). |
| 8 | The CRM inside Metorite | Door write operations, Studio charts over CRM data, tabs on the record card, workflow CRM steps, follow-ups in Tasks, meetings from Calendar, custom objects as Studio objects (task 2734). |
| 9 | Numbers you shape | An Explore builder over the aggregate route, tiles on the CRM Home, targets (task 2593), forecast categories, stage-exit rules, scheduled reports. |
| 10 | Sell more | Campaigns (M8), lead score, assignment rules, stuck deals (M7), WS-CH nudges, products and quotes with an accept link, the customer card (CRM-SIG), WhatsApp on the record, scopes (M6). |

Rung 5 has its slices in §7a (2026-12-11). Rung 6 has its slices in §12, and rungs 7 to 10 have theirs in §13 to §16
(cut 2026-12-11). The build order stays the ladder. Each slice checks its anchors again at dispatch, after the demo before it. Rungs 2 and 3 also run in parallel with rung 1, because they do not
read rung 1 data (§9).

## 4. Rung 1: Fracktal's CRM tells the truth

**Today (live walk, 2026-12-10, `evidence.md` report 4).** The Fracktal org is Native
since the one-off Zoho import of 11 October. It holds 575 deals and 18 recorded
moves. Win rate reads 100% because 513 closed deals have no `closed_at`. No lead
names its deal. The history still sits in Zoho while the Zoho account lives.

### 1a. Close-date fix, WS-26f f4. OWNER-GATE
- **Why:** Win/loss shows 12 won and 0 lost, because no imported deal has a close date.
- **A member can then:** read a true win rate for the last 90 days.
- **Today:** `routes/crm/stage_metadata.py:586` `POST /crm/import/zoho/stages`. Dry run by
  default. `?apply=true` writes. `reports.py:711` `_undated_closed` counts the gap.
- **Change:** none. Run it. Read the dry-run report first. It stops when Zoho has more than one pipeline (D-CRM-11).
- **Migration:** no. **Flag:** none. **Tier:** STANDARD, run by the owner act.
- **Fence:** `tests/unit/test_crm_stage_metadata.py`. **Done when:** `_undated_closed` falls to 0 or to the known no-date count, and Win/loss shows the lost count.
- **Owner says (on the task):** "Apply the close-date fix for the Fracktal org." The
  builder posts the dry-run counts first. The apply writes a live organization.

### 1b. Read Zoho history without replacing records. Task 5884. HIGH, OWNER-GATE. MERGED 2026-12-11 (#4386), dark
- **Why:** The Funnel has 18 moves for 575 deals. Zoho holds each deal's stage history.
- **A member can then:** see a funnel that narrows, and open a converted lead's deal.
- **Today:** the only Zoho button, "Connect Zoho", empties the CRM first (`StartOverDialog.tsx`, `cutover.py`). `crm_sources/base.py:216-300` has no history read. `routes/crm/import_zoho.py:188` reads times only. `ZOHO_READ_SCOPES` holds the deals read scope (`connection.py:146`).
- **Change:** one read-only route in `routes/crm/` with a dry run and `?apply=true`. It keeps every record. For each Zoho deal it reads `Stage_History`, one call per deal (about 575). It reads the converted leads and the deal each became. It matches by Zoho id (`crm_leads.zoho_id`, `crm_deals.ext_id`). It writes (a) move rows to `crm_status_changes` with the real Zoho times, `changed_by = 'zoho-history'`, `dwell_seconds` from consecutive times, and (b) `crm_deals.lead_id` with `crm_leads.converted_deal_id`. Names map from Zoho stage ids through the pipeline settings. It skips a row that exists with the same entity, stages and time, so a second run adds nothing. It sets no `closed_at` (1a does). It uses the read budget of the source seam and stops on a rate limit.
- **Migration:** no. **Flag:** none, because the route needs `admin:access:manage`. **Tier:** HIGH (a bulk write to a live org, a vendor call).
- **Fence:** `tests/unit/test_crm_zoho_history_r8.py` (new, R8): a re-run adds zero rows. An unknown stage id lands in the report and not in a guess. A Mirror org gets 409. No deal row is deleted.
- **Done when:** on the Fracktal org the dry run reports counts of deals read, rows to write and links to write. After the apply, the Funnel report shows more than 18 moves, and a converted lead opens its deal.
- **Owner says:** "Run the Zoho history read for the Fracktal org, after the dry run." It writes to a live org and calls the live Zoho account. The Zoho account must stay open until the run ends. The owner states the end date of that account (Q10 B asks for it).
- **As built:** `scripts/crm_zoho_history.py`, with the job in `routes/crm/zoho_history.py` and its statements in `pipeline.py`. The owner's steps are in `docs/crm_zoho_history.md`. Nobody ran it on a live org. Build notes:
  - It is an owner command and not a route, the same shape as 4a-b. A Mirror org is refused, so no 409 exists.
  - A Native org has no Zoho connection, because the switch revokes it. So `--server-account` uses the Zoho account of the server, the one of the import. The command refuses an account that holds none of the deals.
  - No live account confirmed the shape of a `Stage_History` row. A deal is skipped when a row has no stage or no zoned time. It is also skipped when the history ends on another stage than Zoho shows.
  - The import read Leads without `converted=both`, so Zoho hid the converted leads. A converted lead that is not in the CRM gets no link, and the report counts it.
  - It also writes one `entered` row for each deal it reads: the first stage, the first time, origin `zoho_history`. This departs from 4a-b rule 3, where that job writes the date. So the run needs `CRM_JOURNEY_LOG_ORGS`.
  - A Zoho move after `crm_settings.cutover_at` is left out and counted. With no switch, the limit is the `created_at` of the deal.
  - A linked lead leaves the open list. So the form match leaves out a lead with `converted_deal_id` too.
  - The links have no mark in the database. The apply writes them to a record file, and the undo reads it.

### 1c. The imported CRM reads clean. LOW, AGENT-SAFE. Task 6054. MERGED 2026-12-11 (#4340), live
- **Why:** The New lead form shows Zoho system fields as inputs. "No next step" is red on nearly every card.
- **A member can then:** add a lead with only the fields a person types, and see red only for what is late.
- **Today:** `workbench/control_plane/src/app/crm/components/` `QuickCreateModal.tsx`, `FieldsPanel.tsx`, `FieldsCard.tsx`, `RecordSheet.tsx`, `StartOverDialog.tsx`, `CrmHome.tsx`, `Reports.tsx`, `lib/board.ts` and `lib/boardShape.ts`.
- **Change:** hide Created By, Created Time, Last Activity Time, Full Name and Locked from forms and overviews. Show a person one way: one display name. "No next step" in muted text, red only when overdue. "Connect Zoho" and "Start over" in danger style. The Ask bar never covers a page end. The Dashboard tiles wrap at 390 px. The board opens on the first open stage on a phone.
- **Migration:** no. **Flag:** none. **Tier:** LOW. **Fence:** `crmUx0.test.ts`, `crmListPolish.test.ts` and a new `crmClean.test.ts` that lists the hidden keys.
- **Done when:** a capture at light mode, compact density and 390 px shows the form with no system field.
- **Note:** `workbench/control_plane/DESIGN_SYSTEM.md` binds. Look at it beside its neighbour.
- **As built:** `crmClean.test.ts` holds the fences. The rule for a system field reads the Zoho name, never the label: `isImportedSystemField` in `lib/fields.ts`. One owner name: `ownerName` in `lib/fields.ts`. Build note: in Native mode a stored colour that equals the hue of the stage name, or `gray`, reads as automatic, because no read tells a pick from a seed. An admin pick of that exact hue shows by kind. Mirror passes `ui_color` unchanged. The member name in the report of owners needs the server, so a Zoho-only owner still reads Unassigned there.

**Close of rung 1.** The live walk in the Fracktal org shows four things. The funnel
narrows. The win rate is true. A converted lead opens its deal. The form is clean.

### 1d. DEWiN. OWNER-GATE
Tasks 806 and 803 stay as planned for Shaurrya Tele (DEWiN), a Zoho mirror. They are not
in this spec's slices. The Fracktal switch is not needed (Q10).

## 5. Rung 2: website leads land with their source

D266 (2026-12-10) put `PUBLIC_DOOR_ORGS`, `CRM_FORMS_ORGS` and `CRM_FORMS_MAIL_ORGS`
on `*`. The plan page still says "two flips for your main org". That is stale. §8 asks
for the check of the flags and of the forms host. The Caddy line for PR 3739
(task 4938) and the real `GATEWAY_SESSION_SECRET` stay owner acts (§8).

### 2a. First and latest touch on the lead. Task 6055. HIGH (migration). MERGED 2026-12-11 (#4386), dark
- **Why:** A form lead keeps its UTM and page only on a back-office row. A deal has no lead source.
- **A member can then:** see where a lead came from at the top of its card, and group by it.
- **Today:** the submission holds `utm`, `page_url`, `referrer`, `tag` (`infra/postgres/612_crm_forms.sql:176-193`). `form_lead.py:233` `_insert_lead` copies none of it. `crm_leads.lead_source` is free text (`144_crm.sql:242`, `core.py:741`). `crm_deals` has no source column (`144_crm.sql:~311-331`), only `lead_id`. Convert (`pipeline.py:932` `_create_deal`) copies `source`, not `lead_source`.
- **Change:** add nullable `crm_leads.first_touch JSONB` and `latest_touch JSONB` (keys: form id, tag, utm keys, page, referrer, at) and nullable `crm_deals.lead_source TEXT` with `first_touch JSONB`. `_insert_lead` writes both touches and fills the existing `lead_source` from the form tag, only when the field is empty. A second submission by a known lead (the dedupe path, `form_lead.py:157`) updates `latest_touch` only. `_create_deal` copies the lead's source and first touch. The card shows the touch at the top. No second source field.
- **Migration:** yes, expand only: nullable columns, no default, no backfill (R6). **Flag:** `CRM_TOUCH_ORGS` (new, default OFF, writes only). **Tier:** HIGH (migration, and it writes lead rows from outside data).
- **Fence:** `tests/unit/test_crm_touch_r8.py` (new): first touch is write-once. Latest touch moves. Convert copies both. Old code that names none of the columns still inserts. The `utm` value is length-bound and stays outside data.
- **Done when:** a test form post makes a lead with its touch. The dedupe post moves only `latest_touch`. A convert gives the deal the source.
- **Not parallel with:** 3e and 4a-H1. All three edit `pipeline.py` `_create_deal`.
- **Built:** `routes/crm/touch.py` is the one builder and the one reader. `CRM_TOUCH_ORGS` gates the writes and the line on the card. The read of one lead or one deal answers `touch`, in plain words. No list, no board and no PATCH does. The full ZIP export leaves the columns out for an org off the flag.
- **Form to lead:** both touches and `lead_source` from the tag, when it is empty. A minimal lead and a retry keep them too. **Form to a known lead:** `latest_touch` only, and an older touch never replaces a newer one. The same answers again within 10 minutes write nothing, as before.
- **Form to a known contact:** no touch, because a contact has no column. **Form to deal:** `first_touch` and `lead_source` of the deal. A lead of the same person does not change (S7, B6). **Form to module:** no touch.
- **Convert:** the deal takes `lead_source` and `first_touch` of the lead.
- **Erase (DPDP):** a touch can hold personal data. The delete of a lead takes its touches, and it clears the copy on each of its deals. A delete that the Zoho sync brings does the same. The page and the referrer keep no query, and "…" replaces a path segment that holds an email, a phone number or a long random string. `lead_source` stays, because it is a plain field. UX-7c, the erase of one person, must also clear `crm_deals.first_touch` of a deal that a form made.
- **Not built:** a report that groups deals by `crm_deals.lead_source`. It goes with 2b.

### 2b. Value groups. HIGH (two tables). Task 6056. MERGED 2026-12-11 (#4386), dark
- **Why:** "Website", "WebSite Visit" and "Chat" are three values, so the chat cannot count website leads (Q9 A).
- **A member can then:** filter and group a report by source meaning, and the chat gives the same count each time.
- **Today:** no grouping. `routes/crm/aggregate.py` groups by raw value (`aggregate.py:293-355`). The semantic model holds the words of the org (`semantic_model.md`, D226). The builder reads it first and reuses its store if it holds value synonyms.
- **Change:** if the store does not exist, add `crm_value_groups` (organization, entity, field key, label, state `proposed` or `approved`) and `crm_value_group_members` (group, normalized value). Both tables are tenant-scoped (R5). One admin route reads the distinct values of a text field and asks the platform router for groups, through the decide tier (D93). The platform never calls a provider direct. An admin approves, renames or splits a group. A new value gets a suggested group when it arrives. The aggregate route, the filter bar and the chat read the approved groups, and make no AI call at question time. Lead source is the first field.
- **Migration:** yes, new tables only. **Flag:** `CRM_VALUE_GROUPS_ORGS` (new, default OFF). **Tier:** HIGH (two tables, a migration).
- **Fence:** `tests/unit/test_crm_value_groups_r8.py` (new): the same question gives the same count twice, an unapproved group never changes a count, one org never reads another's groups.
- **Done when:** on a seeded org the chat answers "how many website leads" with the approved group count.
- **As built:** `713_crm_value_groups.sql`, behind `CRM_VALUE_GROUPS_ORGS`. A model body may hold no value (D226), so the store is new. Lead source is a fixed column of a lead, and no reader read it before. `core.extra_filters` now takes it as `custom.lead_source`, and the total takes `group_field=lead_source`. So the list, the board, the export and the chat use one rule. A filter counts the same rows as the grouping shows. Case and spacing fold with no approval. A short form only picks a row for the word that a person asked, and it moves no value (`crm_platform.md` §18.16.6). It counts in a total only, so a list never widens the word. "Suggest groups" needs the decide feature `crm.value_groups` too, which starts off. It counts its requests on its own day key (15 for each company), and a dismissed suggestion does not come back.
- **A saved view:** it holds the id of the group (`group:<id>:<name>`) or one value (`value:<value>`), never a name alone. The screen sends these tokens, and a save by the chat is turned into one. So a rename, a delete or a new group never gives a saved view other leads. A group that is gone counts no lead, and its chip says "no longer a group". The Undo of a delete keeps the id (`POST /crm/value-groups/{id}/restore`).
- **Not built:** a suggestion for a new value when it arrives. An admin presses the button. A contact has no lead source column. The funnel of deals reads `crm_deals.lead_source` (2a), and no list or total of deals reads it.

### 2c. Submissions tab and Connect a website. Tasks 5012, 5015. LOW
`crm_conversational.md` records both as built on 2026-12-10, in review, no migration. The
plan page lists them as open, and that is stale. The slice is **verify and merge**. Done
when the Results tab counts entries by source tag on production and "Connected" shows.

### 2d. Bell labels. Task 5567. LOW
`lib/shell/myDay.ts` and `lib/shell/feed.ts` label a form row "New from a form". Waiting
mail rows (`crm_forms:mail_wait:<mailbox id>`) need their own label. Spec text:
`crm_conversational.md` UX-8. **Fence:** the shell tests in `src/lib/shell/`.

### 2e. The captures not yet taken
Dark mode, compact density, a Mirror org (DEWiN) and the form screens, on a dev box
(`scripts/dev_up.sh`). They feed 2a and 2c. AGENT-SAFE.

**Close of rung 2.** The owner pastes the script line, submits the form, and sees the
lead with its source and a bell notice. The Results tab counts that entry by tag.

## 6. Rung 3: shape your funnels

Today the stage editor is not merged (`PipelineSettings.tsx:546`). Rename, add and remove
a stage work (`pipelines.py:1096,1133,1232`). Create is behind `CRM_PIPELINES_ORGS`
(`flag_registry.py:1192`). The Fracktal org has it on.

### 3a. Tidy the stages. Task 6057. STANDARD, no migration. BUILT 2026-12-11
- **Why:** Re-Evaluate (Lost) is column 1. "Rejected" holds 602 leads and is not Lost.
- **A member can then:** see won and lost at the end of the board as drop targets, and fix lookalike stages in one click.
- **Today:** the stage order is the `position` of `crm_deal_statuses` and `crm_lead_statuses` (`144_crm.sql:185-206`), members in `crm_pipeline_stages` (`247:90`) and `crm_lead_pipeline_stages` (`386`). Board code: `KanbanBoard.tsx`, `lib/boardShape.ts`.
- **Change:** the board draws open stages in order, then won and lost apart. A setup check lists proposals ("Rejected holds 602 leads and is not marked Lost", "New Lead and New Leads look the same"). The admin decides each. A proposal writes through the existing stage routes, and each write goes to the change log with Undo (CRM-M1). The check never writes alone.
- **Flag:** none (reads and proposals). **Fence:** `tests/unit/test_crm_stage_card_order_r8.py` (extend) and `crmM3.test.ts`.
- **Done when:** the option "Won and Lost at the end" puts Won and Lost last on the Fracktal board. The phone opens on the first open stage. With the option off, the board shows the saved order.
- **Built:** the Board option "Won and Lost at the end" draws one narrow lane for the won and lost stages, for leads and deals. It is an option, off by default, because D137 holds. The owner decides the default.
- **Setup check:** `StageTidyCard.tsx` in CRM settings shows it, to an admin of a Native CRM. It writes only through `PATCH /crm/statuses/{kind}/{id}`. No route moves records in bulk, so two lookalike stages get "Rename one". No figure of a lead reads its status type, so a lead proposal claims no count change. A move into a lost status asks for a lost reason, on the record page too.
- **Fences:** `crmTidy3a.test.ts` and `crmX8b.test.ts`.
- **Owner says:** each applied fix on the Fracktal org writes a live org. The admin member of that org clicks it. A session does not click it.

### 3b. Colour by stage kind. STANDARD, no migration. Task 6054. MERGED 2026-12-11 (#4340), live
- **Why:** "Discovery Meeting Done" draws green as if won. Every report bar is the red accent.
- **A member can then:** read colour as open, won or lost.
- **Today:** `workbench/control_plane/src/app/crm/lib/board.ts` `stageAccent` passes the stage name to `statusAccent`, and `lib/statusAccent.ts:357` `resolveHue` reads words. `Reports.tsx` bars use the main accent.
- **Change:** when a stage has a `type`, the kind decides the hue and the name does not. Report bars use a neutral ramp. One vocabulary stays: `statusAccent.ts` (no second palette).
- **Fence:** `statusAccent.test.ts` and `crmUx3.test.ts` (extend): a name with "Done" and type `open` is not green.

### 3c. Chat stage edit. Task 4102 (CRM-M2j). STANDARD. Then 3d, the stage editor. Task 2042 (CRM-M3c). STANDARD
Spec: `crm_conversational.md` CRM-M3 and CRM-M2. 4102 comes first, because M3c waits on it
(`PipelineSettings.tsx:546-552`). Both edit `pipelines.py` and `PipelineSettings.tsx`. Run them in series.

### 3e. This lead pipeline feeds that deal pipeline, with the board picker. Tasks 2045 (CRM-M4b) and new. STANDARD. MERGED 2026-12-11 (#4382), live
- **Why:** The `feeds` link exists only at create time. Convert ignores it.
- **A member can then:** change which deal pipeline a lead pipeline feeds, and see a converted lead land there.
- **Today:** `crm_pipelines.feeds_pipeline_id` exists (migration 386). `pipelines.py:883` sets it at create. No PATCH sets it. `pipeline.py:932` `_create_deal` takes `body.pipeline_id` or the default and never reads `feeds`.
- **Change:** a PATCH on the lead pipeline sets or clears `feeds` (a deal pipeline of the org, the existing trigger guards it). Convert uses the feed when the caller names no pipeline. One rule for the `won` status in convert and in create (`crm_conversational.md` M4b note). The Leads board picks a pipeline. Chat twin: `crm_update_pipeline` (parity ceiling stays 0).
- **Migration:** no. **Flag:** `CRM_PIPELINES_ORGS`. **Tier:** STANDARD.
- **Fence:** `tests/unit/test_crm_lead_pipelines.py` and `crmM4.test.ts`: convert lands in the fed pipeline, an unfed lead still lands in the default.
- **Built:** `crm_conversational.md`, "Built as (CRM-M4b)". The chat twin is `crm_create_pipeline` with `change_feed`, because a chat turn holds at most 110 tools.

### 3f. Move a deal between pipelines. Task 2043 (CRM-M3d). STANDARD. OWNER-GATE (a rule)
It waits for the owner's change-history rule (§8). Spec: `crm_conversational.md` CRM-M3.
It must write a journey row (4a) when it ships. It does not start before 4a-H1.

### 3g. Reports and forecast for each pipeline. Task 2046 (CRM-M3f). STANDARD
Spec: `crm_conversational.md` CRM-M3. It adds `pipeline_id` to the forecast and the
Win/loss reads (`reports.py:424,617`). H3 (§7) reuses its pipeline filter. Build 3g first.

**Built (2026-12-11, task 2046, no migration, no flag).** The forecast, the Win/loss
report and the old funnel take an optional `pipeline_id` (`reports.py`). No value gives
the old answer. An id that the organization does not hold gives 404. A lead pipeline id
gives 422. A pipeline reads its own stages in the order that the board shows, with the win chance
of its membership row.

A pipeline also reads each stage that it does not list but that holds its deals.
A new read, `GET /crm/reports/lead-pipelines`, gives the leads and the conversions of
each lead pipeline in one query. The leads with no pipeline are one row, "Default list".
The Reports tab has one picker, with "All pipelines" first. The picker keeps its choice in
the link (`?pipeline=`).

The chat tool `crm_report` takes a `pipeline` name, and a new kind `lead-pipelines`.
The owner list and the weekly digest stay on all pipelines. H3 (§7) can reuse
`_deal_scope` and `_deal_stages`. Fence: `test_crm_reports_pipeline_r8.py` and
`reportPipeline.test.ts`.

**Close of rung 3.** The owner makes "Website enquiries" and points the form at it. The
owner feeds "Machines", edits stages and converts a lead. Then the owner reads the
forecast on the CRM Home.

## 7. Rung 4: see where leads drop off

### What the log is today (verified)
This is the log before 4a. The 4a section says what its migration adds.

`crm_status_changes` (`infra/postgres/144_crm.sql:461-474`, tenant key added by
`241_crm_tenancy.sql:104`, policy by `608`) has these columns, and no others:

| Column | Type | Meaning |
|---|---|---|
| `id` | UUID | key |
| `organization_id` | UUID | tenant, default from `app.tenant_id` |
| `entity_type` | TEXT | `lead` or `deal` (CHECK) |
| `entity_id` | UUID | the record. No foreign key. |
| `from_status` | TEXT | a stage **name**, NULL for a first change |
| `to_status` | TEXT | a stage **name** |
| `changed_by` | TEXT | member email |
| `changed_at` | TIMESTAMPTZ | default `now()` |
| `dwell_seconds` | BIGINT | time in `from_status`, NULL for a first change |

**One writer.** `pipeline.py:176` in `apply_status_transition` (`pipeline.py:123`). Two
callers reach it: `patch_record` (`records.py:548`) and `_stamp_converted` (`pipeline.py:993`).
`import_zoho.py` and `cutover.py` write no row. There is no row on create.

**Four places create a lead or a deal.** Re-verify them at dispatch with
`grep -rn "insert_row" routes/crm`. They are `records.py:486` (`create_record`: the UI,
the chat and `auto_lead.py:921`), `pipeline.py:932` (`_create_deal`, convert),
`form_lead.py:240` and `form_deal.py:329` (forms). The Zoho import (`import_zoho.py`) and
the mirror engine (`core.upsert_from_source`) also write records. They stay out of the
entry-row path. H1b covers the imported records.

**Five readers can reach a new row.**
- `reports.py:443-586` funnel: the visited set of `from_status`, `to_status` and the current stage.
- `aggregate.py:2577` dwell: it needs `from_status IS NOT NULL`.
- `home.py:362` Recent: it lists each row as a move.
- `activities.py:269` the record timeline: it lists each row as a stage change.
- `pipeline.py:114` `_dwell_since`: it takes the last `changed_at` of a lead.

### 4a. H1, the journey log. Task 6058. HIGH, migration, R8
- **Why:** The funnel counts names, not ids. A rename orphans history. A deal never logs its first stage.
- **A member can then:** nothing new alone. It lets H3 count by pipeline and by date.
- **Migration (expand only, next free number at build time, R1).** It adds these columns to `crm_status_changes`:
  - `event TEXT NOT NULL DEFAULT 'move'`. The constant default does not rewrite the table. A CHECK allows `move` or `entered`. It goes in NOT VALID and validates in a guarded block, as migration 359 does.
  - `pipeline_id`, `from_status_id` and `to_status_id`, all nullable UUID. They have no foreign key, so a deleted stage keeps its history.
  - `to_kind TEXT NULL`. It holds the `type` of the target stage when the row was written.
  - `origin TEXT NULL`. Its values are `live`, `backfill_current` and `zoho_history`.
  - A partial unique index on `(entity_type, entity_id) WHERE event = 'entered'`. A retried form post then makes one entry.
  - An index on `(organization_id, entity_type, pipeline_id, changed_at)`.

  It renames nothing and drops nothing. The file sets `lock_timeout` and uses `IF NOT EXISTS`.
- **How old code meets the new schema.** The deploy applies the migration first.
  Old code inserts with the old column list. So `event` takes `move` and every id column
  stays NULL. Nothing breaks.
  **The writers of the new rows ship OFF.** The flag `CRM_JOURNEY_LOG_ORGS` (new, default
  OFF) gates two writes. One is the id and kind columns on a move. The other is the entry
  row on create.
  The same release ships the reader changes, which are safe with no flag.
  `home.py:362` and `activities.py:269` read `event = 'move'` only.
  `reports.py` and `aggregate.py` read `event = 'move'` only too, so the flag changes no
  number of the old reports.
  `_dwell_since` keeps the newest row, so a lead's first dwell counts from its entry date.
  It skips the entry row of H1b, so the backfill changes no dwell.
  The flag flips only after the release serves on every box. So no old reader sees an
  `entered` row. This is the R6 two-step.
- **Change.** One helper `pipeline.record_entry(db, entity, row, *, actor, at=None, origin)`
  inserts the `entered` row with `ON CONFLICT DO NOTHING`, in the same session and the same
  transaction as the record insert. The insert of the entry runs in a savepoint, so a failed
  entry never loses the record. The four create paths call it right after the insert.
  `apply_status_transition` fills the id columns and `to_kind` on each move
  (`entity.status_table` rows are already loaded there). `pipeline_id` of a deal is its
  `pipeline_id`. For a lead it is `crm_leads.pipeline_id`, NULL for the default list.
- **What "row on create" touches:**
  - the four create paths above,
  - the `ENTITY_TYPES` map (`pipeline.py:93`),
  - the column map of `crm_status_changes` (`core.py:2749`, which names `changed_at` only),
  - the purge and reset lists (`core.py:3869`, `settings.py:176`),
  - the fixtures in `tests/unit/_crm_fakes.py`.

  A Mirror org gets no entry row.
- **Backfill rule (H1b below).** A job, not the migration.
- **Flag:** `CRM_JOURNEY_LOG_ORGS`. **Tier:** HIGH.
- **Fence:** `tests/unit/test_crm_journey_log_r8.py` (new, real Postgres). It has six cases.
  (1) Each create path makes exactly one `entered` row. A retried form post still makes one.
  (2) A move carries both ids, the pipeline and the kind.
  (3) A move on a deal with no `entered` row still works.
  (4) A stage rename keeps the history under the same id.
  (5) An insert with the OLD column list succeeds.
  (6) The Recent list and the timeline show no `entered` row as a move.
  A structural test `test_crm_entry_row_fence.py` fails when a new
  `INSERT INTO crm_leads` or `crm_deals` appears with no `record_entry` call near it, as
  `test_crm_upsert_from_source_fence.py` does for the mirror.
- **Done when:** four records each show one entry row with a pipeline id and a stage id.
  The four are a new lead, a new deal, a converted deal and a form lead.
  The existing reports give the same numbers as before.

**Build notes of 4a (task 6058, 2026-12-11).** The code is `record_entry` and `_move_ids`
in `routes/crm/pipeline.py`. The migration is the one `*_crm_journey_log.sql` file.

- **B1. The clock.** A live entry row takes the `created_at` of its record. So the first
  dwell of a lead reads the clock of before.
- **B2. The actor.** A form has no member, so its entry row says `system:form`. `changed_by`
  is NOT NULL, so an empty actor becomes `system`.
- **B3. The old funnel reads moves only.** An entry row holds the old name of a renamed
  stage, and a new stage can hold that name now. So the flip changes no number.
- **B4. A failed entry keeps its record.** `record_entry` runs in a savepoint of its own. It
  logs the id of the record and no personal data. H1b adds the missing entry.
- **B5. The Mirror rule is in the helper.** `record_entry` reads the mode itself. A caller
  that forgets the rule writes nothing.
- **B6. A move with no new stage writes no row.** A PATCH can set `pipeline_id` alone, as
  before. 3f owns the row of that act.
- **B7. A merged stage keeps its id in the log.** `merge_status_from_source` (Mirror mode
  only) deletes a stage row, and the log keeps the old id. So 4c falls back to the name
  for an id that names no stage, and not only for a NULL id.
- **B8. A module record has no stage.** A form can make one (WF-2c), and it gets no entry
  row. The fence passes it.
- **B9. A create through the API is live.** `POST /crm/leads` takes `source = 'import'`, as
  a chat import sends it. Such a record gets an entry row of today, with `origin = 'live'`.
- **B10. One writer.** A fence holds each INSERT into `crm_status_changes` in `pipeline.py`.
  So 1b and 4a-b write through that module. `record_entry` writes nothing while the flag is
  off for the org.

### 4a-b. H1b, entry rows for the records that exist. HIGH, OWNER-GATE for a live org. Task 6058. MERGED 2026-12-11 (#4386), dark
- **Why:** Without an entry row, a record that never moved is invisible to a cohort.
- **Rule (exact).** For each lead or deal with no `entered` row, insert one row.
  `from_status` is NULL. `to_status` is the current stage name. The ids and the kind come
  from the current stage. `changed_by` is `system:backfill` and `origin` is `backfill_current`.
  **`changed_at` is the creation date in the source system:**
  1. A native record (no `ext_source`, no `zoho_id`) takes `created_at`.
  2. An imported lead takes Zoho `Created_Time`, kept in `custom`. Verify the key for each org with a read-only SELECT first.
  3. An imported deal takes the first `Stage_History` time of task 5884. 1b writes that entry row itself, in the first stage, so this job gives the deal no row (see "As built"). Zoho returned no `Created_Time` for Deals on 2026-08-06 (`sync_zoho.py:415`).
  4. Otherwise the record gets **no row**. It counts as "undated" in the funnel footnote.
  **The import day is never a date.** If it were, every cohort would land on 11 October.
- **Zoho history rows** of 1b get `origin = 'zoho_history'` (matched by `changed_by = 'zoho-history'`) and their ids matched by stage name.
- **Q8 A.** A deal with no history counts through each earlier open stage as an estimate. The row carries no estimate. H3 computes it and labels it.
- **Run order.** 1b first. Then H1b. The job is idempotent (the partial unique index). It runs per org, in batches, and it reports counts.
- **Migration:** no. **Flag:** `CRM_JOURNEY_LOG_ORGS`. **Tier:** HIGH. **Fence:** the R8 test above plus `test_crm_journey_backfill_r8.py` (new): a record with `ext_source` never gets the import day, a second run adds zero.
- **Owner says:** "Run the journey backfill for the Fracktal org." It writes a live org. Dry run counts first.
- **As built:** `scripts/crm_journey_backfill.py`, with the job in `routes/crm/journey_backfill.py` and its statements in `pipeline.py`. The owner's steps are in `docs/crm_journey_backfill.md`. Nobody ran it on a live org. Build notes:
  - A record with `source = 'import'` and no id of its source gets no row. Rule 1 would give it the day of the import.
  - A `Created_Time` with no time zone, before 1990 or after today counts as undated.
  - This departs from rule 3. The job gives no row to an imported deal. Its first `zoho-history` move is the day that the deal left its first stage, and a deal in one stage has no move.
  - So 1b writes the entry of the deal: the first stage, the first time, origin `zoho_history`. The deal is undated until 1b ran.
  - The row of the backfill is no sign of life and no start of a dwell. A record with `source = 'import'` counts as imported in the funnel, and its live entry row (B9) still dates it.
  - The undo is `--undo`. It removes the rows of `system:backfill` only.

### 4b. H2, CRM events. Task 6060. STANDARD. MERGED 2026-12-11 (#4376), dark
- **Why:** Workflows hear one CRM event today, `crm.form.submitted`.
- **Today:** `core_events.py:47` holds it. `core_events.EMIT_SITES` and `catalog.EVENT_TOPICS` (workflows) list the topics. The bus is one in-process list (`ingestion/event_hooks.py:29-81`).
- **Change:** emit `crm.lead.created`, `crm.deal.created`, `crm.deal.stage_changed`, `crm.deal.won` and `crm.deal.lost` on the one bus, from the same helper that writes the log (4a). Ids only in the payload. Add each as a workflow trigger (CRM-M14 part 1). No second bus.
- **Migration:** no. **Flag:** `CORE_EVENTS_ORGS` (existing, check its value first) and `WORKFLOW_UNATTENDED_ORGS` (D266.3). **Tier:** STANDARD.
- **Fence:** `tests/unit/test_crm_events.py` (named in CRM-M14): it lists the five topics against `EMIT_SITES`.
- **Built:** the five topics are in `core_events.EMIT_SITES` and `catalog.EVENT_TOPICS`, with the labels "Lead made", "Deal made", "Deal changed stage", "Deal won" and "Deal lost". The payload holds ids and the actor kind (`member`, `form` or `system`). `routes/crm/record_events.py` (`Staged`) notes the event inside the transaction and sends it after the commit, from `records.create_record` (the manual and the `auto_lead` path, the second with the actor kind `system`, dark behind `CRM_AUTO_LEAD`), `records.patch_record` (through `apply_status_transition`), `pipeline.convert_lead` and the two form paths. A form post sends from the thank-you task, with `Made.new`. A deal that enters a Won or Lost stage sends `stage_changed` and then `won` or `lost`. A deal that is born in a Won stage sends `created` only. The events follow `CORE_EVENTS_ORGS` and not the journey-log flag. A Mirror org sends none. The gateway lists the five in the catalog only for an org on `CORE_EVENTS_ORGS`, and the editor hides them from a Mirror org. A stored row still shows. A stored `crm` row with no type hears the form event only. A deal made in a Won or Lost stage, and a deal that a lead convert makes, send `created` only, and the help says so. "Form submitted" stays behind the forms flag.
- **Loop guard:** no registered tool of a workflow writes a CRM record. An agent node writes one only when a person approves its card, and a run with no card writes nothing. But `http.request` takes any public host, so a step can post to a public form of the same org and make a lead. That loop is reachable. So `triggers._crm_event_storm` caps one workflow at 20 runs from the five record events in 60 seconds, and at 500 in a day. It leaves `crm.form.submitted` out, because its door has a limit. It counts `workflow_runs`, so it holds across workers, and a fault in the count skips the run. A skip writes one `cancelled` row for each window, with the reason. A rush can also skip runs: a workflow takes two runs at once and a process takes eight, and the door writes a `cancelled` row for the refusal too. `announce=False` keeps the tasks of a park and of a human step off the `pm.*` bus. `test_crm_events.py` goes red when a CRM write tool joins the registry. CRM-M14 adds the CRM write nodes, and each needs its own guard first.
- **Not built:** a filter on pipeline or stage (`RECORD_FILTER_KEYS` refuses other keys). Fences: `test_crm_events.py`, `test_crm_events_r8.py`, `test_workflows_triggers_r8.py`.
- **Parallel:** yes, it edits `core_events.py` and the workflow catalog, not the CRM routes. It reads the 4a helper, so it starts after 4a merges.

### 4c. H3, funnel route v2. Task 6059. HIGH, R8. MERGED 2026-12-11 (#4386), dark
- **Why:** The Funnel counts "reached any later stage", has no pipeline or date filter, and mixes Lost into the order.
- **A member can then:** read each step of one pipeline, or of a lead pipeline chained into a deal pipeline. The read takes a date range, a source group and an owner.
- **Today:** `reports.py:443` `GET /crm/reports/funnel` returns entered, advanced, percent forward and a median dwell for each stage. It reads names (`reports.py:469`). It has no filter.
- **Change:** a new route `GET /crm/reports/funnel/v2` (the old route stays until 4d, because the old screen calls it). 
  - Inputs: `pipeline` (one, or a chain `lead>deal` through `feeds_pipeline_id`), `from` and `to` (the `changed_at` of the entry row), `source` (a value group, 2b) and `owner`.
  - Output: open stages in `position` order, then Won and Lost apart.
  - Each step gives: entered, reached from the start, and moved from the step before. It gives a median only when five departures exist. It gives the record ids behind each drop.
  - A deal with no history counts by Q8 A and carries the label `estimated`. A switch returns recorded moves only.
  - It reads ids, and falls back to names for a row with no id. It reads `event = 'entered'` as the entry.
  - The chain joins a lead to its deal by `crm_deals.lead_id`.
  - It runs one aggregate query for each pipeline. It reads through `_tenant_session` and the rules of `access.py`.
- **Migration:** no. **Flag:** `CRM_FUNNEL_ORGS` (new, default OFF, on the route and the screen). **Tier:** HIGH (a number the owner decides on).
- **Fence:** `tests/unit/test_crm_funnel_v2_r8.py` (new, real Postgres): the funnel narrows by design. Lost never appears among the steps. A renamed stage keeps its count. A deal with no history is `estimated`. A Mirror org returns 409. The same inputs give the same counts. The old `/reports/funnel` answer does not change. The seeded fixture holds a rename and an orphan name.
- **Done when:** on a seeded org the route matches a hand count for a 3-stage pipeline. It also matches for a lead-to-deal chain. The `unmatched` tally is 0.

**Case for 4c: a deal that moved between pipelines.** The log reads stage NAMES. A deal that
moved from one pipeline to another carries its old moves for each stage name that both
pipelines share. The new funnel must read those moves by stage id, so a move is never counted
in the pipeline that the deal left. Task 2046 (3g) does not fix this for the old funnel.

**As built (4c).** The code is `routes/crm/funnel.py`. Its module docstring owns the rules of
the numbers, and `test_crm_funnel_v2_r8.py` holds one test for each rule. The same file
compares the route with a model of the rules over random data. These are the decisions.

- **C1. The order is the order of the board.** Both halves rank by the position of the
  organization (`crm_deal_statuses` and `crm_lead_statuses`), and never by the membership row.
  A stage that the pipeline does not list is a step while it holds a record.
- **C2. A step is a stage of type `open` or `ongoing`.** Lost and on hold are no step. A move
  into a stage on hold changes no count. The first step is the entry, so the first stage often
  shows the same count.
- **C3. A log row counts for the pipeline that it names.** Two pipelines can share one stage, so
  the stage id alone is not enough. That closes the case above.
- **C4. An id wins over a name.** The name decides for a row with no id, and for an id that names
  no stage (B7 of 4a). A name that is no stage of this funnel is `unmatched`.
- **C5. A chain with no feed goes to the default deal pipeline.** That is the feed rule of CRM-M4.
  The default lead list goes there too.
- **C6. A lead whose deal is in another deal pipeline reaches "Deal created" only.**
  `deals_elsewhere` counts these leads. Until 3e ships, a convert ignores the feed, so this
  count can be high for a lead pipeline that feeds another one than the default.
- **C7. A record of the backfill is an estimate.** Its one row holds the stage of that day. It
  gives a date, and no history.
- **C8. `GET /crm/mode` says `funnel: true`** for a Native CRM with the flag on. So the screen
  (4d) knows when to draw it.
- **C9. A backfill row takes no place in the order of the moves.** It holds the creation date
  and the stage of the backfill day. So the `from` of the first real move still counts.
- **C10. A move between pipelines is an estimate until 3f ships.** A PATCH of `pipeline_id` alone
  writes no row (B6). The next move names a `from` stage of this pipeline, and no row dates it.
  That stage does not count, and the record is an estimate. 3f owns the row. A record that left
  and came back, with no move in between, still reads as recorded.
- **C11. No nested-loop join.** The route sets `enable_nestloop` off for its transaction. With no
  fresh statistics, a chain over 100,000 log rows took 49 s, and it takes 0.4 s now.

#### The contract of 4c, for the screen (4d) and the chat (4f)

`GET /crm/reports/funnel/v2`, and `GET /crm/reports/funnel/v2/dropped` with the same inputs.

| Input | Value |
|---|---|
| `pipeline` | A lead pipeline id, a deal pipeline id, or `leads` (the default lead list). Needed |
| `chain` | `true`: go on into the deal pipeline that the lead pipeline feeds |
| `from`, `to` | `YYYY-MM-DD`, both inclusive, on the day that the record entered |
| `source` | A lead source, in any case and spacing. With the value groups on (2b), also the name or the token of a group: it counts what `custom.lead_source` counts in a total. A deal has the source of its lead. With no lead, or a lead with no source, it has its own: a deal form writes it (2a) |
| `owner` | An email address, or `me`. In a chain, the owner of the lead |
| `recorded_only` | `true`: leave the estimates out |
| `step`, `page` | `/dropped` only: the `key` of a step, and the page from 1. 50 records a page |

| Answer | When |
|---|---|
| 404 | The flag is off. Or the organization does not hold the pipeline. Or the funnel has no such step |
| 409 `mirror_mode_funnel` | A Mirror organization |
| 422 | A bad date, `chain` on a deal pipeline, or `/dropped` on the last step. `detail` is plain words |

**One worked example.** "Website" (Enquiry, Called) feeds "Machines" (Meet, Quote, Trial). Eight
leads entered. Two stopped at Enquiry and three at Called. Three became deals: one is still in
Meet, one was lost after Quote, and one was won. So 8 = 1 won + 2 + 3 + 0 + 1 + 1 + 0.

```json
{
  "pipeline": {"id": "…", "name": "Website", "kind": "lead"},
  "feeds": {"id": "…", "name": "Machines", "kind": "deal"},
  "date_from": null, "date_to": null, "zone": "UTC", "source_values": null,
  "recorded_only": false,
  "entered": 8, "won": 1,
  "estimated": 0, "estimates_left_out": 0, "undated": 0, "deals_elsewhere": 0,
  "unmatched": {"records": 0, "stages": []},
  "idle_after_days": 14,
  "steps": [
    {"key": "entry", "kind": "entry", "label": "Entered", "half": "lead", "stage_id": null,
     "reached": 8, "estimated": 0, "percent_of_previous": null, "percent_of_start": 100.0,
     "median_days": null, "median_samples": 0,
     "drop": {"records": 0, "lost": 0, "open": 0, "idle": 0, "estimated": 0, "reasons": []}},
    {"key": "<stage id>", "kind": "stage", "label": "Enquiry", "half": "lead",
     "stage_id": "<stage id>",
     "reached": 8, "estimated": 0, "percent_of_previous": 100.0, "percent_of_start": 100.0,
     "median_days": 0.0, "median_samples": 8,
     "drop": {"records": 2, "lost": 1, "open": 1, "idle": 1, "estimated": 0,
              "reasons": [{"label": "No budget", "records": 1, "attributed": true}]}},
    {"key": "<stage id>", "kind": "stage", "label": "Called", "half": "lead",
     "stage_id": "<stage id>",
     "reached": 6, "estimated": 0, "percent_of_previous": 75.0, "percent_of_start": 75.0,
     "median_days": 1.0, "median_samples": 5,
     "drop": {"records": 3, "lost": 1, "open": 2, "idle": 2, "estimated": 0,
              "reasons": [{"label": "Price", "records": 1, "attributed": true}]}},
    {"key": "deal_created", "kind": "deal_created", "label": "Deal created", "half": "deal",
     "stage_id": null,
     "reached": 3, "estimated": 0, "percent_of_previous": 50.0, "percent_of_start": 37.5,
     "median_days": null, "median_samples": 2,
     "drop": {"records": 0, "lost": 0, "open": 0, "idle": 0, "estimated": 0, "reasons": []}},
    "… Meet 3, Quote 2, Trial 1 …",
    {"key": "won", "kind": "won", "label": "Won", "half": "deal", "stage_id": null,
     "reached": 1, "estimated": 0, "percent_of_previous": 100.0, "percent_of_start": 12.5,
     "median_days": null, "median_samples": 1, "drop": null}
  ]
}
```

`GET /crm/reports/funnel/v2/dropped?pipeline=…&chain=true&step=<the id of Meet>` gives the one
record of that drop. `total` is always the `drop.records` of the step.

```json
{"step": "<stage id>", "label": "Meet", "total": 1, "page": 1, "page_size": 50,
 "rows": [{"id": "<lead id>", "kind": "lead", "name": "L6", "owner_email": "asha@x.test",
           "stage": "Meet", "state": "open", "lost_reason": null, "idle_days": 2,
           "idle": false, "estimated": false, "entered_at": "2026-10-01T12:00:00+00:00",
           "deal_id": "<deal id>", "deal_name": "X6"}]}
```

**How to draw it.** Bars: `reached`. "Step to step" is `percent_of_previous`, and "From start"
is `percent_of_start`. The line under a bar is its `drop`, and it is about the records that
stopped THERE. `idle_days` is null when no date gives it, so show "unknown" and not 0. A null
`median_days` has too few samples, so show nothing.

**Show the zone (4d).** The screen must show `zone` beside the two dates. A day of the window is
a day in that zone, and not in the zone of the browser.

**A source that no lead has.** `source_values` holds the stored lead sources that `source`
counted, for example `["WEBSITE", "Website"]`. It is null with no `source`. It is `[]` when no
lead of the CRM has that source, and the answer is 200 with zeros. Then the screen (4d) and the
chat (4f) must say "No lead has this source", and never "Nothing dropped".

### 4d. H4, the Funnel screen. Task 6059. STANDARD. MERGED 2026-12-11 (#4386), dark
`Reports.tsx:241` draws the old funnel. Behind `CRM_FUNNEL_ORGS`, a new screen replaces it.
It uses `ReportView` and the `funnel` chart kind (`src/lib/charts/kinds.mjs`).
The screen has a pipeline picker, a date range, a source picker and a drop-off list.
A click on a drop opens those leads with their lost reasons.
A footnote states the estimate and the undated count.

- **Fence:** `crmFunnel.test.ts` (new).
- **Done when:** the plan's mockup (`funnel-drop-off.png`) matches the live screen in structure, not in numbers.

### 4e. H5, the conversion strip on the board. Task 6059. STANDARD. MERGED 2026-12-11 (#4386), dark
A strip of conversion above the board, turned on in Board options. Same route as 4c.
`KanbanBoard.tsx` and `CrmViewBar.tsx`. **Fence:** `crmLeadBoard.test.ts` (extend).

### 4f. H6, chat tool `crm_funnel`. Task 6059. STANDARD. MERGED 2026-12-11 (#4386), dark
A chat twin on the same route as 4c in `apps/agents/agent-crm/agents.py` with a row in
`app_manifests/crm.py`. The parity ceiling stays 0 (`chat_parity.py:1823`). It answers
"where do website leads drop off?" with the numbers of 4c. **Fence:**
`tests/unit/test_crm_chat_parity.py` and a new `test_crm_funnel_tool.py`.

**As built (4d, 4e, 4f).**
- **4d.** The screen is `components/FunnelScreen.tsx`, with its words in `lib/funnel.ts`. It draws in
  the Reports tab, in place of the old funnel, only when `GET /crm/mode` says `funnel: true`. It does
  not use `ReportView`. That component draws a made report document with a PDF, and the screen is a
  live read. The bars are the `bg-primary` token. The `funnel` chart kind is an ECharts funnel with no
  room for a drop line under each bar. "Entered" and the first stage fold into one row when their
  counts match and no record stopped at "Entered". With the value groups
  on (2b), the source is a picker from `GET /crm/value-groups`: the groups, then the other sources. With
  the groups off, or when that read fails, it is a text box, because no other route lists the values.
  The pipeline at the top of the tab moves the Funnel card to the leads that lead into that pipeline, or
  to its deals. A pick in the card holds until the next pick at the top. A failed report read leaves the
  card on screen.
- **4e.** `components/ConversionStrip.tsx`, with `lib/funnelStrip.ts`. The choice is in the member's
  board shape (`conversionStrip`, off by default), and Board options shows it only with the flag. The
  Leads board reads the lead pipeline on show as a chain, else the default list, and the Deals board reads its pipeline. The window is
  the last 90 days. The read is cached under `crm:`. With the choice off, nothing draws.
- **4f.** `crm_funnel` is in the dark pack `crm-funnel`, with the same rules as `crm-modules`
  (`tool_packs.packs_on`, `hidden_packs`, `FOLLOWS`, `_tool_injection.FUNNEL_READS`). The tool reads the
  route and nothing else. A stage name and a source name are fenced. The manifest row of
  `/crm/reports/funnel/v2` is the tool. The row of `/dropped` stays exempt, because the chat says the
  numbers and the screen opens the records. The parity ceiling stays 0.

**Close of rung 4.** The owner's walk from §3 in the main org. The chat gives the same
numbers as the screen.

## 7a. Rung 5: see the whole journey

The six slices were cut on 2026-12-11 (task 6105), from the code of `origin/crm-funnel-screen`.
The owner asked for them on 2026-12-10: "make CRM fully featured".
The picture is `project-docs/research/crm_full_plan_2026-12/journey-flow-cumulative.png`.
Match its structure, and not its numbers.

**What exists already.** The journey log (4a), the funnel route with its rules (4c), the one
money rule (`reports.MoneyTotals`), the median of a stage (`GET /crm/aggregate/stage-dwell`),
saved views (`crm_views`), the CRM Home (`home.py`) and the chart kinds (`lib/charts/kinds.mjs`).
**What does not.** A chart of flow or of cumulative flow, a cohort, and a saved funnel.

**Rules of the rung.** Each read runs in `_tenant_session`, names `organization_id`, and gives
409 in Mirror mode. Each number is one of 4c, or says why it differs. A time that nothing
recorded says so in words. No slice needs a migration. A slice that finds that it needs one stops.

| Slice | Tier | Flag (new, default OFF) | Starts after |
|---|---|---|---|
| 5a. The journey strip. Task 6105 | HIGH | `CRM_JOURNEY_STRIP_ORGS` | 4c |
| 5b. Time in stage. Task 6112 | STANDARD | `CRM_STAGE_TIME_ORGS` | 5a |
| 5c. The flow chart and the cumulative flow. Task 6113 | HIGH | `CRM_FLOW_ORGS` | 4d |
| 5d. Cohorts and source to revenue. Task 6126 | HIGH | `CRM_COHORTS_ORGS` | 4d, 2a, 2b |
| 5e. Saved funnels on the CRM Home | STANDARD | `CRM_SAVED_FUNNELS_ORGS` | 4d |
| 5f. The CRM reads for the chat's scripts | HIGH | `SANDBOX_DOOR_ORGS` (exists) | 4c, 5a |

### 5a. The journey strip. Task 6105. HIGH, R8. MERGED 2026-12-11 (#4386), dark
- **Why:** The timeline lists moves one by one. No one sees the way of a deal from its first day as a lead.
- **A member can then:** open a lead or a deal, and read each stage, the time in it, the conversion and the end.
- **Today:** `activities._status_entries` lists moves. A deal inherits them from its lead, newest first.
- **Change:** `routes/crm/journey.py` gives `GET /crm/leads/{id}/journey` and `GET /crm/deals/{id}/journey`. Its module docstring owns the rules. `pipeline.stage_log` reads the log for it, the newest 500 rows. `activities._status_entries` still reads the moves for the timeline. The strip is at the top of the Overview tab (`JourneyStrip.tsx`, `lib/journey.ts`).
- **The time is honest.** Each item has `basis`: `recorded`, `estimated` or `unknown`, and a `note` in words. A backfill row and an import day are never a measured time.
- **Chat:** no new tool. The first page of `get_timeline` holds the same journey, and the tool says it. With the flag off, the timeline route sends the body of before.
- **Must not:** write to the log, compute a time in the browser, or show a record that the access rule hides.
- **Fences:** `test_crm_journey_strip_r8.py` (R8), `test_crm_journey_tool.py`, `crmJourney.test.ts`.
- **Done when:** a made-up deal that came from a lead shows one line of stages. The lead shows the same line.
- **Not built:** the mail counts of the picture, and the median (5b). 5d adds the first touch.
- **Owner question, with the default:** show one visit for each time that a deal goes back to a stage? Default: yes.

### 5b. Time in stage. Task 6112. STANDARD. MERGED 2026-12-11 (#4444), dark
- **Why:** "12 days" means nothing with no measure beside it.
- **A member can then:** see "median here is 9 days" on the stage of now, and a mark when a deal stays too long.
- **Today:** `aggregate.py` `GET /crm/aggregate/stage-dwell` gives the median of each deal stage, with samples. It gives none for leads, and it counts moves of all pipelines. The warning days are `max_dwell_days`, for each pipeline (CRM-M3b).
- **Change:** the read takes `entity` and `pipeline_id`. `routes/crm/stage_time.py` owns the rules: a stay counts when it ended and both days are recorded. A time of the Zoho history (1b) is recorded. The day of an import, and a row of the backfill, are not. The item of now in the journey holds the median from 5 stays up, and the warning days that a recorded time passed. The time-in-stage card in Reports lists each stage.
- **Chat:** no new tool. `get_timeline` says the median of the stage of now. `crm_stage_dwell` reads the same numbers, and takes `entity` and `pipeline`. With the flag off it reads the numbers of before.
- **Files:** `stage_time.py`, `aggregate.py`, `journey.py`, `JourneyStrip.tsx`, `StageTime.tsx`. **Fences:** `test_crm_stage_time_r8.py` (R8), `test_crm_stage_time_tool.py`, `crmStageTime.test.ts`.
- **Must not:** change the answer for a caller that sends no new input.
- **Done when:** the median on the strip equals the one of `stage-dwell` for the same stage and pipeline. The median of 4c is another number: the days from the step before.
- **Owner question, with the default:** the mark when there are no warning days? Default: no mark.

### 5c. The flow chart and the cumulative flow. Task 6113. HIGH, R8. MERGED 2026-12-11 (#4444), dark
- **Why:** The funnel shows one way. Leads end in three ways, and a queue grows with no one seeing it.
- **A member can then:** see source to lead outcome to deal outcome, with a count for each band. And see the records in each stage, week by week. A press on a band opens those records.
- **Today:** `lib/charts/kinds.mjs` has no `sankey` kind and `funnel.py` `_cohort` holds the cohort, the dates, the source and the owner.
- **Change:** `routes/crm/flow.py` gives `GET /crm/reports/flow` and `GET /crm/reports/cumulative`, and a `/records` route for each. Its module docstring owns the rules. The flow reads the cohort of 4c. The cumulative flow reads each board: its point of now counts by the stage of now, and a past point reads the log. The two cards stand under the funnel and use its choices (`FlowScreen.tsx`, `lib/flow.ts`). The chart has the kind `sankey`, which is an app kind (`APP_KINDS` in `lib/charts/kinds.mjs`), so the AI is not told about it. More than 6 sources fold into "Other sources".
- **The table:** it shows at all times, below each chart. Each count in it opens its records, so a keyboard needs no chart.
- **The lanes:** a Lost stage is in the table, and not in the chart. A chart of more than 8 stages folds the smallest into "Other stages".
- **Both flags:** an organization needs `CRM_FLOW_ORGS` and `CRM_FUNNEL_ORGS`.
- **Fences:** `test_crm_flow_r8.py` (R8): each column adds up to `entered` of 4c. The last week plus the "no date" line equals the board. `crmFlow.test.ts` and `charts.test.ts` hold the screen and the chart.
- **Must not:** draw a record with no date in a week. A line under the chart counts them. A backfill row is a start, and never a move.
- **Accessibility:** a table of the same numbers is one press away.
- **Done when:** the two charts match a hand count on a seeded org, at 1280 and at 390 px.
- **Owner question, with the default:** weeks or months? Default: weeks up to 26, then months.

### 5d. Cohorts and source to revenue. Task 6126. HIGH, R8 (money). MERGED 2026-12-11 (#4444), dark
- **Why:** "Which source pays?" has no answer.
- **A member can then:** read, for each month of entry, how many became a deal and were won, and after how long. And for each source: leads, deals, won and the won amount.
- **Today:** 2a stores the first and the latest touch. 2b groups the sources. `reports.MoneyTotals` never adds two currencies.
- **Change:** `GET /crm/reports/cohorts` and `GET /crm/reports/sources`, over the cohort of 4c. A switch picks the first or the latest touch (Q3 A). The strip of 5a gets its "First touch" cell.
- **Fence:** `test_crm_cohorts_r8.py` (new): the won amount equals the Win/loss report for the same deals.
- **Must not:** split the money of one deal over two touches, or add two currencies.
- **Done when:** the totals of the sources equal the totals of all leads, with "No source" as one row.
- **Built:** `routes/crm/cohorts.py`, and its module docstring owns the rules. `LeadReports.tsx` draws two cards under the Funnel: "Leads by month" and "Which source pays". Each card reads when it comes into view. A press on a number opens its records, 50 a page. The flag is `CRM_COHORTS_ORGS`, and an org needs `CRM_FUNNEL_ORGS` too. It did not wait for 5c, because it shares no code with the chart.
- **All the leads.** With no `pipeline`, the two reads count each lead of the CRM, and a deal in any pipeline counts. A deal with no lead has its own source, and it adds no lead.
- **Won has two meanings.** A month follows 4c: the lead once reached Won. A source follows Win/loss: the deal is in a Won stage now, because only that deal has won money.
- **The touch.** The first touch is `lead_source`. The latest touch is the tag of the last web form, when a later form has one. A form with no tag changes nothing. The switch says "Source" and "Last form", and it hides off `CRM_TOUCH_ORGS`.
- **Chat:** `crm_funnel` takes `by`: "source", "latest source" or "month". It refuses when `GET /crm/mode` has no `cohorts`.
- **Not built:** a source from a `utm_source` with no tag, and a picker of the pipeline on the cards.
- **Owner question, with the default:** which touch opens first? Default: the first touch.

### 5e. Saved funnels on the CRM Home. STANDARD. MERGED 2026-12-11 (#4444), dark
- **Why:** The owner picks the same pipeline, dates and source each Monday.
- **A member can then:** save a funnel with a name, share it, and pin it to the CRM Home as a tile with its numbers.
- **Today:** `crm_views` saves a list for a core entity or a module. Its `filters` is JSON. A tile of the Home has its own read (`home.py`).
- **Change:** a saved funnel is a saved view with `entity = 'funnel'` (Q1 A: no new object). `views.check_entity` learns the word, and `filters` holds the inputs of 4c. Check the CHECK of the column first. The tile calls 4c, and it links to the same funnel.
- **Files:** `views.py`, `home.py`, `FunnelScreen.tsx`, `lib/crmHome.ts`.
- **Must not:** store a number, or show a shared funnel to a member with no CRM access.
- **Done when:** a saved funnel opens with each choice back, and its tile shows the numbers of the screen.
- **Built as:** the rules are in `routes/crm/saved_funnels.py`, and `views.py` keeps the routes. A migration was needed: the CHECK of `crm_views.entity` refused the word, and a pin needs a place (`crm_views.pinned_by`). Two routes are new: `PUT` and `DELETE /crm/views/{id}/pin`. A dark org gets the 422 of an unknown entity.
- **The range is a word,** such as "Last 90 days", so a saved funnel moves with the day. `GET /crm/home` does not change: the Home reads `/crm/views?entity=funnel&pinned=true`. Each tile reads 4c when it comes into view, one tile after the other.
- **A replay of the ladder is safe.** 287 keeps a CHECK that takes a module already, so it never removes `funnel`. The ledger applies the edited 287 one more time, and it changes nothing.
- **A part that is gone** is said in words (`problems` of the list): the pipeline, the owner or the source group. With no pipeline, the screen shows no funnel.
- **Fences:** `test_crm_saved_funnels_r8.py` (R8), `crmSavedFunnels.test.ts`.
- **Not built:** a chat tool. The chat lists no saved funnel.
- **Owner question, with the default:** how many pins? Default: 4 for each member.

### 5f. The CRM reads for the chat's scripts. HIGH (the door), R8. MERGED 2026-12-11 (#4444), dark
- **Why:** A question that no report answers needs a script. The script can read records now, and not these reports.
- **A member can then:** ask "which of our lost deals stayed over 30 days in Proposal?", and the chat writes a script that answers it.
- **Before:** 34 CRM reads were on the sandbox door (`sandbox=True` in `app_manifests/crm.py`, SBX-2 and SBX-2b-1). The funnel of 4c, the lead pipelines, the journey routes of 5a and the aggregate route were not. The list is pinned by hand (`agent_sandbox.md` §12.2).
- **Change:** six rows join the list: the funnel, the list of one drop, the lead pipelines, the two journeys and the aggregate. So 40 CRM reads are on it. The journey rows and the list of a drop go from class X to A. The `off_door` reasons of the MCP door stay: MCP-P2a owns them.
- **The aggregate writes no row for a script:** for a person, a text filter keeps its spellings as a fact of the org. A door call skips that, and it takes no long read.
- **Dark:** each read keeps its own flag. An org off `CRM_FUNNEL_ORGS` or `CRM_JOURNEY_STRIP_ORGS` gets 404 at the door too.
- **Must not:** open a write, a setup read or a mail body. Each read keeps the access rule of the member who asks.
- **Fences:** `test_crm_door_reads_r8.py` (R8), the pinned list of SBX-2 (`test_sandbox_routes_coverage.py`), and `test_crm_ui_actions.py`.
- **Done when:** a script on the dev stack reads a journey as the member, and gets 403 as a member with no CRM access.
- **Owner question, with the default:** open it for which organizations? Default: none until the owner flips `SANDBOX_DOOR_ORGS`.

**Close of rung 5.** The owner opens a real deal and reads its way from the first day. Then the
owner opens the flow chart, presses a band, and pins the funnel to the CRM Home.

## 8. Owner acts and dated flip tasks

| Act or flip | Gate | The owner says | Rung |
|---|---|---|---|
| Close-date fix (1a) | OWNER-GATE, live org write | "Apply the close-date fix for the Fracktal org." | 1 |
| Zoho history read (1b) | OWNER-GATE, live org write and a vendor call | "Run the Zoho history read for the Fracktal org." Also: the end date of the Zoho account | 1 |
| Journey backfill (4a-b) | OWNER-GATE, live org write | "Run the journey backfill for the Fracktal org." | 4 |
| Apply a stage fix of 3a | The org's admin clicks it | none from the owner | 3 |
| Move a deal between pipelines (3f) | Owner rule | The change-history rule for 2043 (the owner's pick in the task) | 3 |
| Forms host, Caddy line for PR 3739 (task 4938) | Owner act | "Approve the Caddy line." Check D266 first | 2 |
| `GATEWAY_SESSION_SECRET` is real on the box | Owner act | "The secret is set." (no post is accepted with the default) | 2 |
| Thank-you mail | The mailbox owner, for each form (D266.2) | none new | 2 |

Flips need a dated line in `.claude/OWNER_GRANTS.md`. `enforcement-flip` runs to
2026-12-30. A flag that moves money or reaches a real person stays owner-only (§3a rule 3).

**Dated flip tasks (D265 C).** Each flag ships OFF. The builder makes one dated flip task
for each flag, in Backlog under epic 2732:
- `CRM_TOUCH_ORGS` (2a).
- `CRM_VALUE_GROUPS_ORGS` (2b). "Suggest groups" also needs `crm.value_groups=on` in `DECIDE_FEATURE_MODES`, and the org in `CRM_DECIDE_ORGS`.
- `CRM_JOURNEY_LOG_ORGS` (4a). It flips only after the release serves everywhere.
- `CRM_FUNNEL_ORGS` (4c to 4f).
- `CRM_JOURNEY_STRIP_ORGS` (5a). It shows more once `CRM_JOURNEY_LOG_ORGS` is on.
- `CRM_STAGE_TIME_ORGS` (5b).
- `CRM_SAVED_FUNNELS_ORGS` (5e).
- `CRM_FLOW_ORGS` (5c, 5d).
- `CORE_EVENTS_ORGS` and `WORKFLOW_UNATTENDED_ORGS` (4b). Check them first. D266.3 lists 16 ids, and task 5902 changes the `*` rule.
- `CRM_QUOTES_ORGS` with `CRM_QUOTE_TAX_ORGS` (10g, task 7463), after the owner preview. They flip only after 10j-1, 10j-3 and 10j-3b serve everywhere.
- `CRM_PRICE_LISTS_ORGS` (10k, task 7586), due 2027-01-22. It flips after 10k-1 to 10k-4 serve, and after `CRM_QUOTES_ORGS`.
- `CRM_PIPELINES_ORGS` and `APP_HOME_ORGS`, for each org where they are off.
- `CRM_TARGETS_ORGS` (9c). Before the flip, the owner decides one question: does the purge of a member delete the targets of that member? Today the purge keeps them with the address (`crm_member_targets` of `_PURGE_KEEPS`), as it keeps a deal of the member.

Each flip names the flag, the box and the evidence (§3a rule 2). All orgs are beta, so a
flip goes to `*` unless the slice says otherwise.

## 9. What runs in parallel

| Lane | Slices | Files they own |
|---|---|---|
| A, frontend clean-up | 1c, 3b, 2d, 2e | `components/*`, `lib/board.ts`, `statusAccent.ts`, `lib/shell/` |
| B, Zoho | 1a, then 1b | `stage_metadata.py`, a new history route, `crm_sources/zoho/` |
| C, capture | 2a, then 2b | `form_lead.py`, `form_deal.py`, `aggregate.py`, new tables |
| D, pipelines | 4102, 2042, 3a, then 2043 | `pipelines.py`, `PipelineSettings.tsx`, `KanbanBoard.tsx` |
| E, log and funnel | 4a, then 4a-b, 4c, then 4d to 4f | `pipeline.py`, `records.py`, `reports.py`, `home.py`, `activities.py` |
| F, events | 4b, after 4a | `core_events.py`, workflow catalog |

**Do not run together** (same file): 2a, 3e and 4a all edit `pipeline.py` `_create_deal`.
Order them 3e, then 2a, then 4a. 3a and 3d both edit `PipelineSettings.tsx` and the board
files. 3g (task 2046) comes before 4c. 4a-b needs 1b for the deal dates, so lane B
feeds lane E for the Fracktal org. Lane E may build and test 4a to 4c with seeded data before 1b runs.

## 10. Claims of the plan page that the code contradicts

1. Rung 2 flips "for your main org only": D266 set the three forms flags to `*` on 2026-12-10.
2. Tasks 5012 and 5015 as open work: `crm_conversational.md` records them built, in review.
3. "Feeds" as new work: `crm_pipelines.feeds_pipeline_id` exists (migration 386) and create sets it. Only the edit and the convert read are missing.
4. "Zoho's Created Time" as the date of every imported record: Zoho returned no `Created_Time` for Deals (`sync_zoho.py:415`). Deals take their date from the stage history.
5. "Rung 4 flips: `WORKFLOW_UNATTENDED_ORGS`": D266.3 lists 16 ids already.

## 11. Shell manifest

The CRM keeps the manifest of `crm_platform.md` and `app_manifests/crm.py`. This spec adds
no palette, bell, assistant rail or command handler. The new screens join the shell through
the existing CRM manifest (R9, D89).

## 12. Rung 6: bring your data, keep it clean

Epic 2735 (CRX-2). Two rules bind each slice. There is **one import path**: shape, plan,
dry run, approve, Undo. There is **one mapping engine** (`building_blocks.md`, "Import and
mapping"). The file reader and the header match are in `gateway/table_file.py`. The Studio
import (`studio/csv_import.py`) and the CRM import both use them. MIR-3 extends them.

### 6a. Import a CSV or Excel file. Task 6107. HIGH, migration. MERGED 2026-12-11 (#4444), dark
- **Why:** A company starts with a spreadsheet. Today it can type records one at a time, or connect Zoho.
- **A CRM admin can then:** pick a file, check the columns, see the duplicates, import 5,000 rows, and take the import back.
- **What existed:** an Excel export (`spreadsheet.py`, `export.py`), never an import. `import_zoho.py` reads the Zoho API, and it takes no file. The AI mapper (`crm_sync/map_pipeline.py`) maps Zoho fields, and it is dark. The Studio has a CSV planner of its own (2 MB, a batch of rows). Projects has a file import of its own source.
- **Change:** CRM settings, "Import data". The steps are: the file, the columns, the check, the import. The code is `routes/crm/imports.py` (routes and writer), `routes/crm/import_plan.py` (the plan, no database) and `gateway/table_file.py` (the reader).
- **Rules.**
  - **R1. The map.** A header matches a field by its name, then by what its values look like (email, web address). No model is called. The admin changes each pick.
  - **R2. Ask, never guess.** A date such as 03/04/2026, or a number such as 1,234, reads two ways. When no value of the file decides it, the import does not start until the admin picks. When one value decides it, the screen says how the file is read.
  - **R3. Duplicates show first.** A row is a duplicate with the same email, or (for a company) the same web domain or name. A phone alone joins nobody, because an office shares one. The same phone and the same name join, when the two emails do not differ. A row with no email and no phone matches by name and company. A later row of the same file counts too. The admin picks skip or update. An update never clears a value, and never moves a stage.
  - **R4. Safe to run twice.** The database holds the file, row by row. Each batch of 200 rows commits with its outcomes. A lost page or a restart loses nothing, and "Continue" goes on. `import_job.py` also goes on by itself, within a minute, for 24 hours. The start asks for an admin, and the resume does not ask again. Two imports of one company write in turns. A record that a person or a web form makes in the same moment can still be a second one, and 6b finds it.
  - **R5. One Undo.** The import is one row of the Change history. Its Undo deletes the records that the import made and puts back the values that it changed. It keeps a record that somebody worked on since, or that a deal, a note or a form entry names, and it says how many. The Undo works for 30 days. The Undo of a later import leaves the earlier import its own Undo.
  - **R6. Nothing comes from the file but values.** A tenant never does. An owner who is not a member is named in the report, and the record goes to the importer.
  - **R7. Silent.** An import sends no mail and no `crm.lead.created` event. So no automation and no bell hears an imported row. Records carry `source = 'import'`. A lead gets its entry row of today, with `origin = 'live'` (§7 B9).
  - **R8. The bad rows come back.** A download lists each row that was left out, with the reason. `csv_export.py` writes it, so a formula never runs.
- **Limits:** 20 MB, 10,000 rows, 200 columns. An Excel file that unpacks to more than 60 MB is refused.
- **Migration:** `716_crm_imports.sql`, two new tables (R6). **Flag:** `CRM_IMPORT_ORGS` (new, default OFF). **Tier:** HIGH (a bulk write, a file from outside).
- **Fence:** `tests/unit/test_crm_imports_r8.py`, `tests/unit/test_crm_import_plan.py`, `tests/unit/test_table_file.py`, `crmImport.test.ts`.
- **Done when:** on a seeded org an admin imports 5,000 leads, a second run of the same file makes no record, and Undo gives the old counts.
- **Not built:** deals (6a-2, the same path, with a pipeline and a stage for each row). The AI mapper for a header that no rule knows. A saved map for the next file. **Retention:** the rows of a file go after 30 days, and a draft after 7. A daily job deletes them, for each company.

### 6b. Duplicates and merge, with Undo. Task 6131. HIGH, migration. BUILT 2026-12-11 (branch `crm-merge-records`, awaiting merge)
- **Why:** An import, a form and a mail can each make the same person.
- **A CRM admin can then:** open a list of likely duplicates, pick the value of each field, merge two records, and undo it.
- **What exists:** a match on arrival only. `form_lead.find_match` and `form_deal.find_contact` (email, then phone), `_resolve_organization` in `pipeline.py` (name), and the matcher of 6a. No route merges two records. `merge_status_from_source` merges stages, not records.
- **Change:** one `GET /crm/duplicates/{entity}` that uses the matcher of 6a. One `POST /crm/{entity}/{id}/merge` that moves the timeline, the deals, the contacts of deals, the people, the form entries and the consents to the kept record. The record that goes is written to the recycle bin (6d), so Undo puts each moved row back.
- **The rules, as built:**
  - **R1. The stage log does not move.** The rows of `crm_status_changes` stay under the id of the record that goes. Each report joins that log to a live record, so the pair counts once. Two logs under one id make a stay in a stage that nobody made. This differs from the first text of this slice, which named the journey rows.
  - **R2. The kept record keeps its stage and its date.** Of two first visits, the older one stays. Of two latest visits, the newer one stays.
  - **R3. The Undo overwrites nothing.** A row that names another record now stays, and so does a value that changed since. The sentence of the Undo counts the rows and names the values. The Undo works while the bin holds the record, 30 days. It is one row of the Change history, and the result line and the Recycle bin offer it. The Undo of one of two merges into one record changes no value that the later merge set. The later merge then remembers the value from before both, so each order of the Undos ends at the first state. Between the two, the kept record holds its own old value where only the undone merge set it.
  - **R4. One matcher.** The list asks `import_plan.Index`, so it agrees with the import. It leaves out a converted lead, and a key that more than 50 records share. It leaves out a key that the matcher cannot use. One read compares at most 4,000 records, and it cuts no pair in two. The screen says when there are more, in an empty list too. On 50,000 made-up records the read takes 0.6 to 0.9 seconds.
  - **R5. One lock order:** the turn lock of the imports, then the two records in the order of their ids. A merge of a record that changed on the way gets 409.
  - **R6. A copy in Zoho** follows the rule of the delete, and the screen says so. A value of an added app does not move, and the screen says that too.
  - **R7. An erase of the kept record** takes its old values out of the bin row of the merge. An erase of the record that went takes its values out of the later merges too.
  - **R8. The bin follows a merge.** A deal in the bin that names a merged company, lead or person comes back with the one that stayed. The Undo of the merge gives it back.
  - **R9. The Change history holds no name** and no title of a record, because an erase does not reach it.
  - **R10. The mode of the CRM** does not end the Undo. A Mirror CRM refuses it, and a Native CRM takes it again.
  - **R11. The links of the Studio apps** move too, and the Undo gives them back. Dark behind `CRM_MERGE_APP_LINKS_ORGS` (`ai_studio_rows/BRAIN-12.md`, task 6846). When the bin removes a merge after 30 days, `crm_merged_ids` keeps its two ids and nothing else.
- **Migration:** `741_crm_merges.sql`, one nullable column on `crm_deleted_records`.
- **Fences:** `tests/unit/test_crm_merge_r8.py`, `crmMerge.test.ts`.
- **Not built:** a merge of deals. "These are not the same", which hides a pair for good. The chat has no tool (class X).
- **Acceptance (R8):** no timeline row is lost. The funnel counts the pair once. Undo gives both records back with their own rows. A record of another org gives 404. A Mirror org gives 409.
- **Flag:** `CRM_MERGE_ORGS`. **Files:** a new `routes/crm/merge.py`, `RecordSheet.tsx`. **After:** 6a and 6d.
- **Owner questions:** who may merge? Safe default, as built: a CRM admin only. May an admin hide a pair that is not the same, for good? It needs one small table.

### 6c. Bulk edit and bulk assign. Task 6130. HIGH, migration. MERGED 2026-12-11 (#4451), dark
- **Why:** An admin moves 200 leads of a person who left, one at a time.
- **A CRM admin can then:** tick rows of a list, or "Select all 214 leads of this filter". Then change the owner or one field, see how many will change, run it, and undo it.
- **What existed:** no route changed records in bulk. The list had no checkbox. `records.patch_record` is the one write, with its rules.
- **Change:** a checkbox column and a bar in `RecordList.tsx`, and one dialog (`BulkEdit.tsx`). `POST /crm/bulk?entity=` takes ids, or the query string of the list. `routes/crm/bulk_edit.py` owns the freeze, the count and the write of one record.
- **Rules.**
  - **R1. One mechanism with 6a.** A bulk edit is a row of `crm_import_runs` with `kind = 'bulk'`. The batches of 200, the job, the turn with an import and the Undo are the ones of the import.
  - **R2. The ids freeze at the count.** The filter goes through `records.list_query`, the one list builder. So the count is the list, and the run is the count. A record that enters the filter later does not change.
  - **R3. One write path.** Each record goes through `records.patch_record`. A stage, a status, a pipeline, a name, an email and a phone are no field here.
  - **R4. No silent skip.** The check counts the records that will change, that hold the value, and that are gone. The end names each record that a rule refused.
  - **R5. Quiet.** Nobody gets a message, and no automation starts. The dialog says so.
  - **R6. One Undo.** It keeps a value that somebody changed since, and it counts that record. It works for 30 days.
- **Limits:** 10,000 records for a filter, and 1,000 ticked rows. One value is necessary: a bulk edit clears no field.
- **Measured:** 1,000 records in 4.3 seconds, and the Undo in 1.7 seconds (a scratch database).
- **Migration:** `726_crm_bulk_edit.sql`, expand only (`kind`, and `deals` in the CHECK of `entity`). **Flag:** `CRM_BULK_EDIT_ORGS` (default OFF). With it off, each path is 404 and no list shows a checkbox. A Mirror org gets 409.
- **Fence:** `tests/unit/test_crm_bulk_edit_r8.py`, `crmBulk.test.ts`.
- **Owner question:** may each member edit in bulk? Built with the safe default: a CRM admin only. The cap follows 6a.
- **Not built:** a bulk edit of the company of a deal or a person, a bulk clear, a bulk stage move, and the bulk edit of a module of the company.

### 6d. Recycle bin. Task 6114. HIGH, migration. MERGED 2026-12-11 (#4451), dark
- **Why:** A delete was final. Its activities and links went with it (`records.delete_record`).
- **A member can then:** delete a record on its page, and press Undo. **A CRM admin can then:** open Recycle bin in CRM settings, and put a record back within 30 days.
- **What existed:** a hard delete that counts what it took. The Undo of the Change history covers settings, and no record. `crm_zoho_tombstones` is for the sync, and it holds no values.
- **Change:** `crm_deleted_records` (migration 727) holds the record, its timeline and its links as JSON, with who and when. `delete_record` writes it in the same transaction. A restore inserts the rows again with their ids. The code is `routes/crm/recycle.py`.
- **Rules.**
  - **R1. One transaction.** The copy is in the transaction of the delete. With the flag off, a delete runs no new SQL.
  - **R2. The same again.** The database copies each value (`to_jsonb`) and puts it back (`jsonb_populate_record`). So an amount or a time is exact. A column that came later takes its default, and one that went is ignored.
  - **R3. Nothing is overwritten.** A record with that id, or a link that names another record now, stays.
  - **R4. What is gone is named.** A stage or a pipeline that is gone gives the first stage, as in 6a. An owner who left gives the person who puts it back. A link to a record that is gone is dropped. When that record is in the bin too, the link comes back with it, in either order.
  - **R5. Who.** The list, and the delete for good, are for a CRM admin. A member puts back only what that member deleted.
  - **R6. The size.** One entry holds 2,000 timeline rows, 4 MB of them and 5,000 links at most, the newest first. The list says how many were left out. A record above 1 MB is not kept.
  - **R7. Silent.** A restore sends no event, so no automation and no bell hears it.
  - **R8. One daily job.** `import_job.py` removes a row after 30 days, also for a company off the flag.
- **What does not go to the bin.** The Undo of an import and the delete of a Mirror sync do not. A start over empties the bin. A record of a module of the company keeps its old values in the Studio. The bin does not keep the labels of the notes, or the values of an added app. Today's delete drops both.
- **Zoho.** A delete still leaves its note for Zoho. A restore takes back a note that Zoho has not heard. After that, the record comes back with no copy in Zoho.
- **Acceptance (R8):** restore gives the same id, the same timeline and the same links. A link to a record that is gone is dropped and named. A purge of the org takes the bin. The bin of one org never shows in another. Fence: `test_crm_recycle_r8.py`.
- **Flag:** `CRM_RECYCLE_BIN_ORGS`.
- **Owner question:** how long does a deleted record stay, for a request to erase a person? Safe default, as built: 30 days, and an admin can empty one record at once. The admin can do that after the flag goes off too, while the bin holds a record.

### 6e. Tags and saved lists. Task 6132. STANDARD, migration. BUILT 2026-12-11 (branch `crm-tags`, awaiting merge)
- **Built.** Code: `routes/crm/tags.py` and `RecordTags.tsx`. The rules:
  - **G1. One filter.** A tag filter has the key `~tag`, in the place of a custom field. `core.extra_filters` reads it. So the list, the board, the export, a total of the chat and the bulk edit count the same. A name that no tag has is a 422, and a deleted tag matches no record.
  - **G2. One tag for one name.** Two names that differ by case or spaces are one tag (`import_plan.fold`). A rename keeps the id. A company has 200 tags at most, and a record has 20.
  - **G3. Who.** Each member makes a tag and tags a record. A CRM admin renames, colours and deletes one. A delete asks first, with the count of the records.
  - **G4. Quiet.** A tag changes no column of a record. It starts no automation and sends nothing.
  - **G5. Import and bulk edit.** An import tags the records that it adds, and the ones that it updates. A bulk edit adds or removes one tag. Both use the one Undo.
  - **G6. The life of a record.** A link holds the id of its record with no foreign key. So a restore of 6d gets its tags back. A final delete calls `tags.forget`, and a merge of 6b calls `tags.copy`. The Undo of the merge takes off what it copied, but a tag that a later merge into the same record brought too stays.
- **Migration:** `740_crm_tags.sql`, expand only. **Flag:** `CRM_TAGS_ORGS` (default OFF, 404). A Mirror org reads its tags, each write is 409, and its screen shows none.
- **Fence:** `tests/unit/test_crm_tags_r8.py`, `crmTags.test.ts`.
- **Not built:** tags on a row of a list, and tags that move from a lead to its deal.
- **Why:** A team wants its own short lists, such as "Expo 2026".
- **A member can then:** tag a record, filter by a tag, and keep a fixed list of records.
- **What exists:** saved views (`crm_views`) hold a filter, and no chosen records. A form tag is the source of a lead, and no tag of a record. Projects has task tags of its own.
- **Change:** `crm_tags` and `crm_record_tags` (entity, record, tag). A tag filter in the one list builder (`core.extra_filters`), so the list, the board, the export and the chat agree. A saved list is a saved view with one tag filter. No second list object.
- **Acceptance:** a list, a board and an export with the tag count the same. The colour comes from `statusAccent.ts`. The import of 6a can put one tag on each record of a file.
- **Flag:** `CRM_TAGS_ORGS`. **Files:** `core.py`, `views.py`, `FilterBar.tsx`, `RecordSheet.tsx`. **Tier:** STANDARD.
- **Owner question:** may each member make a tag? Safe default: yes. An admin renames and deletes one.

**Order.** 6a, then 6d, then 6b and 6c, then 6e. 6b needs the bin of 6d for its Undo. **Dated flip tasks:**
one for each flag above, as §8 says. The first-run path for a new org is the empty state of the Leads list, which offers 6a.

## 13. Rung 7: keep your CRM

**Cut on 2026-12-11** from the code at `0720942bbc`, as §14 to §16. A member of a Zoho or Salesforce customer
uses our forms and funnels over the CRM that they keep. Each path below starts in
`apps/services/gateway/gateway/`. Each slice of §13 to §16 is one PR. Each migration number is taken at build time (R1).
Each slice needs its task before the build.

**What exists.** The Zoho mirror (`crm_sync/engine.py`) and its `list_stage_history` (`crm_sources/zoho/client.py:1001`).
One job for the history of a Native org (`routes/crm/zoho_history.py`). The Salesforce copy, for admins only, with no board.
**What does not.** Moves in a Mirror org, its funnel (409, `funnel.py:1089`), its forms (409, `forms.py:451`), and any write to an outside CRM.

| Slice | Tier | Flag (new ones default OFF) | OWNER? |
|---|---|---|---|
| 7a. The mirror keeps the moves. **BUILT, dark** | HIGH, R8 | `CRM_MIRROR_JOURNEY_ORGS`, `CRM_MIRROR_HISTORY_ORGS` | The flip and the first real run |
| 7b. Funnel and journey for a Mirror org. **BUILT, dark** | HIGH, R8 | `CRM_MIRROR_JOURNEY_ORGS` | No |
| 7c. Form leads go to their CRM | HIGH, migration, R8 | `CRM_MIRROR_LEADS_ORGS` | The consent and the first real write |
| 7d. Salesforce on the CRM boards (MIR-3) | HIGH | owned by `crm_connectors.md` | The flip |
| 7e. The sales team sees the Salesforce copy | HIGH | `SALESFORCE_MIRROR_ORGS` (exists) | **Yes.** The rule |

### 7a. The mirror keeps the moves. HIGH, R8. MERGED 2026-12-11 (#4483), dark

**Status: BUILT, dark** (2026-12-11, task 6145, branch `crm-mirror-journey`). The owner flips the flag, then starts the history job.
It needed no migration: `origin` has no CHECK, and the basis comes from it (`mirror` is `estimated`, `zoho_history` is `recorded`).

- **The sync:** a first sight is no move. Only a newer `Modified_Time` of Zoho makes one, so a full read or our own repair makes none. A rename of a stage takes its false moves back.
- **The history:** `scripts/crm_zoho_history.py --mirror` (`docs/crm_zoho_history.md` §6). It opens with `CRM_MIRROR_HISTORY_ORGS` too, for one customer. The recorded moves of a deal take the place of what the sync saw.
- **No screen changes:** the two reads of the log that a Mirror org has leave these rows out (`core.SHOWN_MOVES_SQL`). 7b removes that.

- **Why:** A Zoho customer has stage history, and our funnel cannot read it.
- **A member can then:** nothing new yet. 7b shows it. The done-when is a count.
- **What exists:** `crm_status_changes` with `origin` (migration 701). `pipeline.py:212` writes no entry row in Mirror mode, and the sync writes no move.
- **Change:** the sync writes one move row when the stage of a mirrored record changes, in the same transaction, with `origin = 'mirror'`. A second job reads the old history through `list_stage_history`. It re-uses the rules of `zoho_history.py`, with 200 deals for each run and the read budget of the source.
- **Acceptance (R8):** a sync twice adds one row for one move. A move of now has the basis `estimated`, because the poll saw it. A history row has `recorded`. A rate limit stops the job, and the next run goes on.
- **Files:** `crm_sync/engine.py`, `zoho_history.py`, `pipeline.py` (`stage_log`). **Fence:** `test_crm_mirror_journey_r8.py` (new).
- **Must not:** write to Zoho, or change a row of a Native org.
- **Owner question:** may the history job use the Zoho credits of the customer? Safe default: no. The moves of now need no extra call.

### 7b. Funnel and journey for a Mirror org. HIGH, R8

**Status: BUILT, dark** (2026-12-12, task 6189, branch `crm-mirror-funnel`). It needed no migration and no new flag.

The one gate is `core.refuse_unread_moves`. `GET /crm/mode` gives `funnel`, `flow` and `journey` by the same rule, and the chat tool reads that.
The funnel answer of a Mirror org holds `moves_from`: the first move of the sync, never of the Zoho history. The Funnel screen shows it in one line. A Native answer has no such key.

A Mirror record has no entry row, so it has no entry date (rule 1 of 4c). So the screen of a Mirror org opens at "All time", and the conversion strip of the board stays Native.
The cohorts (5d) stay Native until a Mirror record has an entry date. Their route gives a Mirror org the 409 of before, because each record is in no month.

Not in this slice: the record timeline and the old funnel (`GET /crm/reports/funnel`) still leave the rows of the mirror out (`core.SHOWN_MOVES_SQL`).

- **Why:** The funnel, the journey strip, the flow and the cohorts refuse a Mirror org.
- **A member can then:** see where their Zoho deals drop off, with a line that says from which day the moves count.
- **What exists:** one call of `refuse_in_mirror_mode` in each read (`funnel.py:1089`, `journey.py:457`). The rules of 4c.
- **Change:** one helper in `core.py` decides: Native reads, a Mirror org with the flag and 10 moves reads, and each other org gets the 409 of today. A Mirror org has no lead pipeline, so the chain starts at the Zoho lead statuses.
- **Acceptance (R8):** a Native org gets byte-equal answers. The sum of the steps equals the records of the board. The chat tool `crm_funnel` gives the same numbers.
- **Files:** `funnel.py`, `flow.py`, `cohorts.py`, `journey.py`, `FunnelScreen.tsx`. **Fence:** the R8 files of 4c to 5d, and `test_crm_mirror_funnel_r8.py` (new). **After:** 7a.
- **Owner question:** none.

### 7c. Form leads go to their CRM. HIGH, migration, R8 (Q5 A)
- **Why:** A company that keeps Zoho cannot use our web forms.
- **A member can then:** publish a form in a Mirror org. Each answer shows "Sent to Zoho", "Waiting" or "Could not send, because ...".
- **What exists:** the form refusal (`forms.py:451`, `public_form.py:832` and `:1341`). The retry on the job queue (`form_retry.py`). `ZOHO_READ_SCOPES` holds read scopes only (`connection.py:147`).
- **Change:** one write operation on `CrmSource`, `upsert_lead(values, dedupe)`, and one outbox column on the submission. Metorite keeps the answer first. The job sends it, at most once for each submission id. It re-uses the retry policy of `form_retry.py`. The old writer of `sync_zoho.py` is not used (CRM-Z11 deletes it).
- **Acceptance (R8):** a double of Zoho gets one lead for one post, also after a lost answer. No permission gives "Ask an admin to connect again", and no retry. A test post sends nothing.
- **OWNER:** a customer admin must accept a new Zoho scope (create leads), and the first real write reaches a third party. **The part without it:** the outbox, the status on the Submissions tab and the adapter, against the double. No live scope changes.
- **Files:** `crm_sources/base.py`, `crm_sources/zoho/`, `public_form.py`, `forms.py`, the Submissions tab. **Fence:** `test_crm_mirror_leads_r8.py` (new).
- **Owner question:** when the person is a Zoho lead already, do we change that lead? Safe default: no. We add a note to the submission, and a person decides.

### 7d. Salesforce on the CRM boards. HIGH. Task 4711 (MIR-3)
- **Owner of the slice:** `crm_connectors.md` §5 and §7. This row adds two facts and no second plan.
- **The mapping** joins the one import engine of §12 (shape, plan, dry run, approve, Undo).
- **The history:** `crm_sources/salesforce/objects.py:36` skips each object that ends in "History". MIR-3 opens two by name: `OpportunityHistory` and `LeadHistory`. Their rows feed 7a with `origin = 'mirror'`.
- **After:** 6a, 7a. **Later, one line:** HubSpot and Pipedrive, one adapter each (D206.5).

### 7e. The sales team sees the Salesforce copy. HIGH. **OWNER (a rule)**
- **Why:** Only an admin reads the copy (`crm_connectors.md` §4.7, MIR-Q6). A rep sees nothing.
- **Owner question:** may each member with CRM access read all the copied Salesforce records? Salesforce may hide some of them from that person. Safe default: no. Admins only, as today.
- **Without the answer:** nothing to build. 7d shows its boards to admins.

**Order.** 7a, then 7b. 7c is alone and can run in parallel with 7a: they share no file. 7d waits for rung 6.

**Close of rung 7:** a Mirror org opens its funnel, and a form answer shows "Sent to Zoho".

## 14. Rung 8: the CRM inside Metorite

**What exists already, so no slice.** Five `crm.*` events start a workflow (4b). A company makes its own modules (CRX-1a and CRX-1b, task 2734).
The chat's scripts read 40 CRM routes (5f), and some writes are on the same door (`sandbox_write` in `app_manifests/crm.py`).
A workflow can call a web address (`http.request`, `routes/workflows/tools.py:254`), with no stored key.

| Slice | Tier | Flag (new ones default OFF) | OWNER? |
|---|---|---|---|
| 8a. A task names its customer | HIGH, migration, R8 | `CRM_TASK_LINKS_ORGS` | No |
| 8b. A follow-up is a task. Task 663 | HIGH, R8 | `CRM_FOLLOWUP_TASKS_ORGS` | The place, with a safe default |
| 8c. Meetings on the record | STANDARD, R8 | `CRM_MEETINGS_ORGS` | No |
| 8d. Workflow steps that write the CRM (CRM-M14) | HIGH, R8 | `CRM_WORKFLOW_STEPS_ORGS` | No. The first rule asks each run |
| 8e. CRM reads for Studio apps and charts | HIGH | `STUDIO_DOOR_OPS_ORGS` (exists) | The flip |
| 8f. Tabs of a Studio app on a deal | HIGH | owned by `package_host.md` | No |
| 8g. "Send it to a web address", a ready workflow | LOW | `CORE_EVENTS_ORGS` (exists) | A stored key waits on task 4403 |

### 8a. A task names its customer. Task 6141. HIGH, migration, R8. MERGED 2026-12-11 (#4466), dark
- **Why:** A task about a deal did not know the deal. CRM-SIG-1 and the customer card wait on this link (`crm_conversational.md` §14.3).
- **A member can then:** link a task to a lead, a deal, a contact or a company, from the task or from the record. The record shows the task under "Tasks", on its Overview.
- **What existed:** `pm_task_refs`, whose CHECK allowed seven kinds. `task_references.md` owns it. No kind named a CRM record.
- **Change:** migration 730 gives the CHECK one more kind, `crm_record`, for the four CRM kinds of `HOST_RECORD_KINDS`. The code is `routes/crm/task_links.py`. `routes/projects/refs.py` stays the one writer.
- **Rules.**
  - **R1. No name is stored.** A link holds a kind and an id. The timeline line of the task holds no id of the record. The name is read when a member looks. So an erased person leaves no name on a task or in its timeline.
  - **R2. The name is for a member with the CRM.** Any other member sees "CRM deal". That member adds no link, and the refusal does not say if the record exists.
  - **R3. Only a person links.** An outside agent, a dispatched run and a script get the answer of an org off the flag. The chat of a member is that member.
  - **R4. The tasks are the tasks of Projects.** The list uses the read rule of Projects, and its bound comes after that rule. So no row and no count says that a hidden task exists. A member with no Projects sees no section.
  - **R4a. The unlink follows the list.** A caller to whom the list hides the link gets 404. A member with no CRM gets 403.
  - **R5. A deleted record leaves the task whole.** The task says "Deleted CRM deal". A record that comes back from the Recycle bin has its link again. There is no foreign key.
- **The chat.** `add_task_ref` takes `/crm?deal=<id>`, and `get_timeline` lists the tasks of the record. There is no new tool.
- **Acceptance (R8):** a member who cannot see the task sees no row and no count of hidden tasks. A record of another org gives 404. A deleted record leaves the task whole. The chat does both acts. Fences: `test_crm_task_links_r8.py`, `test_crm_task_links_tool.py` and `crmTaskLinks.test.ts`.
- **Flag:** `CRM_TASK_LINKS_ORGS`. Both a Native and a Mirror CRM can have it, because a link writes nothing in the CRM.

### 8b. A follow-up is a task. Task 663. HIGH, R8. After 8a
- **Why:** A member has two to-do lists. A CRM follow-up is not in Tasks.
- **A member can then:** add a follow-up on a deal, and find it in Tasks, My Day and the deal.
- **What exists:** a follow-up is a `crm_activities` row of type `task` with `due_at` (`activities.py:744`). My Day reads it (`crm_followup_due`).
- **Change:** a NEW follow-up makes one row in `pm_tasks` with the link of 8a, and no activity row. So there is no sync. The old rows stay, and both reads join in `my_due_activities`.
- **Acceptance (R8):** one follow-up shows once in My Day. Done in Tasks is done on the deal. The web form, the chat and the workflow use the one writer.
- **Files:** `activities.py`, `form_lead.py`, `routes/shell/feed.py`. **Fence:** `test_crm_followup_tasks_r8.py` (new), `test_feed_crm_kinds_r8.py`.
- **Owner question:** where do the follow-ups live? Safe default: one team project that a CRM admin picks in CRM settings. With no pick, follow-ups stay as today. A private project would hide them from the team.

### 8c. Meetings on the record. Task 6175. STANDARD, R8. BUILT 2026-12-11, dark (branch `crm-meetings`, awaiting merge)
- **Why:** A meeting with a customer does not show on the deal.
- **A member can then:** see the past and the next meetings of a deal, and open one.
- **What exists:** `calendar_entries.crm_deal_id` and `crm_contact_id` (migration 331), which `routes/tasks/entries.py:607` writes. No CRM code reads them.
- **Change:** one timeline source in `activities.py`, through the Calendar read rule of the viewer. A guest whose address is a contact of the record counts too.
- **Acceptance (R8):** a private entry of another member never shows, and no line counts it. The timeline stays one read for each page.
- **Files:** `activities.py`, `Timeline.tsx`. **Fence:** `test_crm_meetings_r8.py` (new).
- **Built:** `activities.py::_meeting_entries` calls `tasks/entries.py::read_record_entries`, which holds the Calendar rule (`_visible_ids`) once. Only a deal and a contact read it. A Mirror org reads none. An org off `CRM_MEETINGS_ORGS` gets the answer of before, byte for byte. A press on a line opens the Calendar at the day and hour of the meeting (`/calendar?date=&at=`).

### 8d. Workflow steps that write the CRM. HIGH, R8 (CRM-M14)
- **Why:** A rule can hear a won deal, and it can change nothing in the CRM.
- **A member can then:** make "when a form answer comes, set the owner and add a follow-up".
- **What exists:** the registry `register_tool` with three actions (`routes/workflows/tools.py:51`). The Action Broker and D131. The loop guard of 4b.
- **Change:** three actions: make a lead, move a stage, set a field. Each one calls `records.patch_record` or the create route as the owner of the workflow, with `actor_kind = 'workflow'`.
- **Acceptance (R8):** a publish with no approval step is refused. A step in a Mirror org fails with a sentence. A rule that its own event starts stops after one turn. Change history names the rule.
- **Files:** `routes/workflows/tools.py`, a new `routes/crm/workflow_steps.py`. **Fence:** `test_crm_workflow_steps_r8.py` (new).
- **Owner question:** may a trusted rule stop asking? Safe default: no. Each run asks (D131.4).

### 8e. CRM reads for Studio apps and charts. HIGH
- **Why:** A Studio chart cannot show CRM numbers. The CRM has no door op, and `APPS` holds Knowledge only (`app_manifests/__init__.py:65`).
- **A member can then:** put "deals won this month" on a Studio page, as the member who looks.
- **Change:** MCP-P2a (task 866, `external_agent_access.md` §19) adds `CRM` to `APPS` with read ops only: list, get, search, aggregate and the funnel. The `chart` and `stat` views of Studio then take such an op as their data.
- **Acceptance:** a member with no CRM access sees "You need CRM access". No write op opens. The token budget of the door tools stays under its test.
- **Files:** `app_manifests/crm.py`, `routes/studio/invoke.py`, the Studio chart view. **Fence:** `test_crm_ui_actions.py` and `test_sandbox_routes_coverage.py`.
- **Owner question:** which organizations? Safe default: none, until the owner flips `STUDIO_DOOR_OPS_ORGS`.

### 8f and 8g
- **8f, tabs of a Studio app on a deal.** PKG-14b (task 2321) and PKG-14d (task 4361) own it. It waits on the blockers B1 to B6 of task 2321. The CRM half is the tab bar of `RecordSheet.tsx`. Cut no second slot.
- **8g, "send it to a web address". LOW.** One workflow template: a `crm.*` event, then `http.request` with ids only. **Fence:** a template test. A key for the address waits on FO-62 (task 4403), so the first version reaches open addresses only.

**Order.** 8a, then 8b. 8c and 8d are free. **In parallel:** 8a with 8d. Do not run 8b and 8c together, because both edit `activities.py`. 8e after the owner of MCP-P2a agrees.

**Close of rung 8:** one follow-up and one meeting show in the deal and in My Day.

## 15. Rung 9: numbers you shape

**What exists.** One aggregate read with measures, group-by and filters (`aggregate.py:2030`).

The report view and its chart kinds (`lib/charts/kinds.mjs`).
Saved views with a pin (`crm_views`, 5e). The weekly digest (`crm_sync/digest.py`). **What does not.** A screen over the aggregate, a target, a scheduled report.

| Slice | Tier | Flag (new, default OFF) | OWNER? |
|---|---|---|---|
| 9a. Explore: build your own number | STANDARD | `CRM_EXPLORE_ORGS` | No |
| 9b. Your number on the CRM Home | STANDARD, migration | `CRM_EXPLORE_ORGS` | No |
| 9c. Targets. Task 2593 | HIGH, migration, R8 (money) | `CRM_TARGETS_ORGS` | Who sees them, with a safe default |
| 9d. Rules of a stage, on the screen | STANDARD, migration | `CRM_STAGE_RULES_ORGS` | No |
| 9e. A report each Monday | STANDARD, migration | `CRM_REPORT_SCHEDULE_ORGS` | Mail to people |

### 9a. Explore: build your own number. STANDARD
- **Why:** A question that no report answers needs a person who can write a script.
- **A member can then:** pick a record kind, a measure, a group and filters, and see a chart with its table.
- **What exists:** `GET /crm/aggregate`, the chat tool over it, the filter bar (`FilterBar.tsx`) and `ReportView`.
- **Change:** one screen under Reports. Each choice is a parameter of the route of today, so the link holds the report. A press on a bar opens the records (`GET /crm/<entity>` with the same filters).
- **Acceptance:** the screen and the chat give one number for one question. Two currencies never add up. A field that cannot group says why.
- **Files:** a new `ExploreScreen.tsx`, `lib/explore.ts`. No new route. **Fence:** `crmExplore.test.ts` (new): each choice maps to a parameter that `aggregate.py` takes.
- **Must not:** add a second query grammar or a second chart renderer.
- **Built (2026-12-12, task 6149, no migration, no route).** `ExploreScreen.tsx` opens from an "Explore" button on the Reports tab, for an org on `CRM_EXPLORE_ORGS`. `GET /crm/mode` then says `explore`. `lib/explore.ts` turns each choice into a parameter of `GET /crm/aggregate`. The filters come from `exportQuery`, the builder of the list. The choice is `ExploreChoice` in `lib/exploreUrl.ts`. It sits in the address as `x`, `xm`, `xf`, `xg`, `xgf` and `xb`. It holds keys, so 9b can store it as it is. The chart is `LiveChart`, with one chart for each currency. A press opens the list with the same filters. A date group narrows a date filter of the same kind and never replaces it. A deal report over two pipelines has a Pipeline picker, because the deals list shows one pipeline at a time. A row that the list cannot show as the bar counts it has no link and says why. The Reports tab reads nothing while Explore is open, and Back leaves no Explore filter in the address. **Left out, with the reason:** a week bucket, because the route has month, quarter and year. Also `weighted`, `min` and `max`. Also the modules of a company: a module aggregate refuses the list filters of the bar, so it needs its own filter map. Fence: `crmExplore.test.ts` and `test_crm_explore.py`.

### 9b. Your number on the CRM Home. STANDARD, migration. After 9a and 5e
- **A member can then:** save an Explore report with a name, share it, and pin it as a tile.
- **What exists:** 5e does this for a funnel: `saved_funnels.py`, `crm_views.pinned_by`, the CHECK of migration 717.
- **Change:** a second word in that CHECK, `report`. The tile code of 5e draws it, and the pin limit of 5e counts both kinds.
- **Acceptance (R8):** a tile equals its screen. A shared report of a member who left still opens. A field that is gone is said in words.
- **Files:** `saved_funnels.py`, `views.py`, `HomeFunnels.tsx`. **Fence:** `test_crm_saved_funnels_r8.py`.

### 9c. Targets. Task 2593. HIGH, migration, R8. Task 6151. BUILT 2026-12-12 (branch `crm-targets`, awaiting merge), dark
- **Why:** "Are we on plan?" has no answer.
- **A CRM admin can then:** set a won amount for a month or a quarter, for the company or one owner. A member sees "62% of target".
- **What exists:** won amounts in `reports.MoneyTotals`. No target anywhere in `routes/crm`.
- **Change:** `crm_targets` (period, owner or NULL, pipeline or NULL, amount, currency), one read and one admin write. The line shows on the CRM Home and in the Owners report.
- **Acceptance (R8):** the won side equals Win/loss for the same dates. A deal in another currency shows apart and adds nothing. Change history holds each edit, with Undo.
- **Files:** a new `routes/crm/targets.py`, `home.py`, `Reports.tsx`. **Fence:** `test_crm_targets_r8.py` (new).
- **Owner question:** may each member see the target of another person? Safe default: no. A member sees the company and their own line, and an admin sees all.
- **Built (2026-12-12).** Migration 774 adds `crm_targets`. `routes/crm/targets.py` holds `GET` and `PUT /crm/targets`, behind `CRM_TARGETS_ORGS`, Native only. `targets.VISIBLE_SQL` holds the safe default above. The won side is `reports.closed_in`, the read of Win/loss. A quarter is a calendar quarter, because the code holds no fiscal year. The days are days in the CRM zone. The sentence of the CRM Home says "62% of target, ₹X of ₹Y, this month", so the four number tiles stay. "By owner" shows a Target column, and CRM settings has "Targets". Each write is a Change history row with Undo. No chat tool. The flip is a dated task of §8.
- **Fix round (2026-12-12).** A write sends `expect`, the amount that the screen read. A newer amount gives 409 `changed_since`, and nothing changes. A write that asks for what the key holds now answers 200 before that check. So a retry after a lost answer never reads "Nothing was saved". The Undo of the screen is `POST /crm/targets/{change_id}/undo`, which runs the one Undo of the Change history. The undo of a pipeline create refuses while a target names that pipeline. Off the flag, the Change history knows no area `target`, and its rows have no Undo (`change_log.gated`).

### 9d. Rules of a stage, on the screen. STANDARD, migration
- **Why:** The rule "no Proposal without an amount" exists, and no screen sets it.
- **What exists:** `required_fields` of a deal stage, refused with 422 on entry (`pipeline.py:647`, `admin.py:190`). It takes a fixed list of deal columns. No `.tsx` file names it.
- **Change:** a "Needs" picker in the stage editor. Then the same rule for a lead stage and for the fields that a company made. The move dialog asks for the missing value.
- **Acceptance:** a drag with a missing value opens the dialog, and one save moves the deal. A bulk edit (6c) and an import (6a) never move a stage, so the rule does not stop them.
- **Files:** `PipelineStages.tsx`, `MoveModal.tsx`, `admin.py`, `pipeline.py`. **Fence:** a new case in the tests of `required_fields`.
- **Built (2026-12-12, task 6150, migration 762, dark behind `CRM_STAGE_RULES_ORGS`):** the code differed from "What exists". A box list of the four deal columns and `MoveModal` were live already, so the flag only adds. The Needs picker is in `PipelineSettings.tsx`, for a deal stage and a lead status. `pipeline.entry_rules` reads what a stage needs. A move with a missing value opens `MoveModal`, and one PATCH moves the record. A retired field is no rule. The lead list is email, phone, company, lead source and owner. ⚠️ An import still starts a new lead in the stage that its file names, and the rule does not stop it (D-CRM-13). That is an owner question. Fences: `test_crm_stage_rules.py`, `test_crm_stage_rules_r8.py` and `crmStageRules.test.ts`.

### 9e. A report each Monday. STANDARD, migration. After 9b
- **A member can then:** say "show me this report each Monday", and get it as a card in My Day.
- **What exists:** the job and the number check of the weekly digest (`crm_sync/digest.py`), and its My Day card. No second scheduler (`building_blocks.md`).
- **Change:** a saved report gets a day and the members who asked for it. The digest job reads it as that member and makes one card.
- **OWNER:** a mail to a person. **The part without it:** the My Day card, for the member who asked.
- **Files:** `digest.py`, `routes/shell/feed.py`. **Fence:** `test_crm_digest_r8.py`.

### 9f. The Company map, sales stretch. Tasks 5811 and 5812 (MAP-2, MAP-3). HIGH. BUILT 2026-12-12 (branch `company-map`, awaiting the preview)
- **Owner of the slice:** `proactive_agent.md` §13.10. It holds the rules, the definition of "not answered" and the deviations.
- **Built:** `GET /crm/reports/company-map` and its `/records` (`routes/crm/company_map.py`), over the records of 5d. The page `/company-map` is a `preview` pane. Both are dark behind `COMPANY_MAP_ORGS`. Fence: `test_crm_company_map_r8.py` (R8).

**Left out, with the reason.** Forecast categories (commit, best case): D-CRM-10 allows no second forecast word beside the stage. CRM-M5 (phases) owns the next step.

**Order.** 9a, then 9b, then 9e. **In parallel:** 9a with 9c, or 9a with 9d.

**Close of rung 9:** the owner builds one number, pins it and sees the target.

## 16. Rung 10: sell more

**What exists.** A stuck deal in My Day, built and dark (`aggregate.py:2755`, `MY_DAY_PROVIDERS`). A turn-by-turn owner for a web form only (`rr_cursor`).

A product list with no price (`app_manifests/crm_objects.py:66`). `wa_contacts.crm_contact_id` (migration 566). **What does not.** A score, an assignment rule, a price, a quote.

| Slice | Tier | Flag (new ones default OFF) | OWNER? |
|---|---|---|---|
| 10a. Stuck deals ask for action (CRM-M7) | STANDARD | `MY_DAY_PROVIDERS` (exists) | The flip |
| 10b. Who gets the new lead (task 6195, BUILT, dark) | HIGH, migration, R8 | `CRM_LEAD_ASSIGN_ORGS` | The flip |
| 10c. Which lead first | STANDARD | `CRM_LEAD_POINTS_ORGS` | No |
| 10d. The customer card (CRM-SIG-1, task 2435) | HIGH | owned by `crm_conversational.md` §14 | No |
| 10e. WhatsApp on the record | HIGH, R8 | `CRM_RECORD_WHATSAPP_ORGS` | Whose chats, with a safe default |
| 10f-1. Prices on products (CRX-3a), no cost. **Built, dark** | HIGH, R8 (money), no migration | `CRM_PRICES_ORGS` | Where the prices are, with a safe default |
| 10f-3. The GST rate and the HSN code of a product (task 7511). **Built, dark** | HIGH, R8, no migration | `CRM_QUOTES_ORGS` | The flip of 10g |
| 10f-2. The cost that named people read | HIGH, R8 (money) | `CRM_PRICES_ORGS` | No. It waits for C8b |
| 10g. A quote, as a draft (CRX-3b), slices 10g-1 to 10g-7. **10g-1 to 10g-5, 10g-6a to 10g-6d and 10g-7 built, dark** | HIGH, migration, R8 (money) | `CRM_QUOTES_ORGS` | The flip, and the questions of 10g |
| 10h. Send a quote, and "I accept" | HIGH | not named yet | **Yes.** Mail to a customer, a public page |
| 10i. Campaigns (CRM-M8) and scopes (CRM-M6) | HIGH | owned by `crm_conversational.md` | Scopes: the word of each org |
| 10j. Quote templates and optional lines (task 7200) | HIGH, migration, R8 | `CRM_QUOTES_ORGS` | No |
| 10k. Price lists (task 7201) | HIGH, migration, R8 (money) | `CRM_PRICE_LISTS_ORGS` | No |
| 10l. Product variants (task 7202) | HIGH, R8 (money) | `CRM_PRICES_ORGS` | No |
| 10m. Sales order and pro-forma (task 7203) | HIGH, migration, R8 | `CRM_QUOTES_ORGS` | No |
| 10n. GST invoice and advance (CRX-3c, task 7204) | HIGH, migration, R8 (money) | not named yet | **Yes.** Each part that takes money |

### 10a. Stuck deals ask for action. STANDARD (CRM-M7, first part)
- **Owner of the slice:** `crm_conversational.md` CRM-M7. It builds items 2 and 3 only: the p95 check of the provider, and the row "N deals wait too long" in My Day. The bell half of item 3 stays open for an owner decision.
- **A member can then:** open My Day and see "2 deals wait too long", with the next step.
- **Change:** items 5 to 8 of CRM-M7 wait. Item 1 (the Mirror guard) waits for 7a. **Fence:** `test_feed_crm_kinds_r8.py`.
- **Owner question:** none. The flip of `MY_DAY_PROVIDERS` is an owner act.
- **Status: BUILT 2026-12-12 (task 6194, branch `crm-stuck-deals`, in review, no migration, dark).** The `deals_waiting` row and the p95 test are in. The row is a My Day card only, because the `crm` provider is feed-only. It does not reach the bell, and that half of item 3 needs an owner decision. #1443 item 4 (the creator, not the deal owner) is still open and needs its own slice.

### 10b. Who gets the new lead. Task 6195. HIGH, migration, R8. BUILT 2026-12-12 (branch `crm-lead-assign`, dark, awaiting merge)
- **Built.** Code: `routes/crm/assign.py`, and its module docstring owns the rules. Settings shows "Who gets new leads" (`LeadAssignCard.tsx`). The rules:
  - **A1. One list for each lead list.** `crm_lead_assign_rules` holds the rules in order. NULL `pipeline_id` is the default lead list. A rule reads `lead_source` (case and spaces do not count), or `source` (how the lead came in), or nothing ("all other leads"). It gives the lead to one member, or to members in turn. A rule for all other leads is the last one.
  - **A2. One pick.** `assign.pick_owner` runs for a NEW lead only. `records.create_record` calls it for a typed lead, a chat lead and a mail lead. `public_form._Owner` calls it for a form lead, and the round robin of a form uses `assign.next_in_turn`. A rule member of a form choice (WF-2b) still wins.
  - **A3. The lock.** `pick_owner` locks the row of the rule (`FOR UPDATE`) and reads its cursor again. 9 leads at the same moment go 3, 3 and 3. A lead that fails rolls the move back. A save locks the rows of its list in `(position, id)` order before its DELETE, as a pick does.
  - **A4. Who wins.** An owner that the maker named wins, and so does an explicit null. A member who is not active gets none: a turn skips them, and a member rule falls through to the next rule. A member who is only a guest gets none either, and a save that names one is 422. With no rule that fits, the owner is the owner of before.
  - **A5. Why.** `crm_leads.owner_reason` holds "Rule 1: source Expo". The card shows it beside the owner. The chat reads it on the lead, and `create_lead` says it. A new owner clears it in `core.update_row`, so a patch, the chat, a bulk edit, an import and a merge all clear it.
  - **A6. A Mirror org.** A save is 409 `mirror_mode_settings`, because Zoho owns the owner. A read still answers. No lead is made there, so no pick runs.
- **Migration:** `760_crm_lead_assign.sql`, expand only. **Flag:** `CRM_LEAD_ASSIGN_ORGS` (default OFF, 404). Off, each new lead gets its owner as before, and its body is the body of before. **Flip task:** an owner act, after the preview.
- **Fence:** `tests/unit/test_crm_assign_r8.py` (R8), `crmLeadAssign.test.ts`.
- **Not built:** the import (`imports._make`) does not ask the rules yet. Its note "you are the owner" would then be wrong, so it needs its own words. A rule save writes no Change history row yet. `test_crm_change_history.py` holds the route in `PENDING`.
- **Why:** Only a web form shares leads in turn. An imported, typed or mail lead has no owner rule.
- **A CRM admin can then:** set rules in order, such as "source Expo goes to Priya" and "the rest in turn".
- **What exists:** the owner rule and the cursor of a form (`form_routing.py`, `public_form.py:177`).
- **Change:** one rule list for each lead pipeline, and one `pick_owner` that the form uses too. It moves the cursor under one lock. An owner that the maker set always wins.
- **Acceptance (R8):** 9 leads at the same moment go 3, 3 and 3. A member who left gets none. With no rule, the owner is as today. The card and the chat say why.
- **Files:** a new `routes/crm/assign.py`, `pipeline.py`, `form_routing.py`. **Fence:** `test_crm_assign_r8.py` (new). **Must not:** change the owner of a record that exists.

### 10c. Which lead first. STANDARD. **Built, dark (task 6190, 2026-12-12)**
- **Status:** built behind `CRM_LEAD_POINTS_ORGS`, default empty. `routes/crm/lead_points.py` holds the rule. The sort `best_first` is read in `records._list`, and the Leads list draws a "Best first" column. The admin points are one row of `org_settings` (key `crm_lead_points`), so no migration. The flag stays off until the owner approves the flip (D218).
- **Why:** 500 open leads are in the order of their date.
- **A member can then:** sort the Leads list by "Best first", and read the reason on each lead: "Asked for a quote, 2 days ago".
- **Change:** points by code, from five facts that exist: the source, a form answer, an open mail thread, the age and the next step. The admin changes the points. No model gives a number, and no person gets a score (`crm_conversational.md` §14.2).
- **Acceptance:** one lead gives one score each time, and the parts add up to it. A lead with no fact has no score, and not zero.
- **Files:** a new `routes/crm/lead_points.py`, `core.py` (the sort), `RecordList.tsx`. **Fence:** `test_crm_lead_points.py` (new).

### 10d. The customer card. HIGH. Task 2435 (CRM-SIG-1)
- `crm_conversational.md` §14.4 owns it, with its acceptance. It starts after 8a and 8c, which give it the tasks and the meetings. Its pre-call brief (CRM-SIG-2) follows.

### 10e. WhatsApp on the record. HIGH, R8
- **Why:** Much of a sale is on WhatsApp, and the deal shows none of it.
- **A member can then:** see the WhatsApp messages with a contact on the timeline, when they may read them.
- **What exists:** `wa_contacts.crm_contact_id`. The four CRM timelines read mail as the viewer (`activities.py:443`). Copy that shape.
- **Change:** one timeline source for the messages of the company number and of the member's own number. It matches by the link, then by the phone.
- **Acceptance (R8):** a member never sees a private chat of another member, and no line counts it. A group of D271 shows only to its named readers. The chat and its scripts follow the same rule.
- **Files:** `activities.py`, `routes/whatsapp/`, `Timeline.tsx`. **Fence:** `test_crm_whatsapp_timeline_r8.py` (new).
- **Owner question:** may the sales team see the chats of the company number on a deal? Safe default: no. A member sees their own chats only.

### 10f. Prices on products (CRX-3a). HIGH, R8
- **Flip: `CRM_PRICES_ORGS=*` on production since 2026-12-29 04:11 UTC (task 6207).** A Mirror org reads prices and cannot write one.
- **Status: 10f-1 BUILT 2026-12-12 (task 6199, branch `crm-prices`, dark, no migration). 10f-3 BUILT 2027-01-01 (task 7511, dark). 10f-2 waits for C8b.** The owner split 10f in two on 2026-12-12, because no seam yet lets named people read one field.
- **10f-1 (built).** The object `price` of the system package `crm`: product, amount, currency, valid from, valid to. It has no cost field and no `access` list, so each member who passes the CRM gates reads each price, as a product. `routes/crm/prices.py` holds four routes: the list of one product, a new price, a change, and the import of a price list. The flag is `CRM_PRICES_ORGS`, and the routes need `CRM_PRODUCTS_ORGS` too. The Products tab of the CRM shows while both are on. A price is a Studio record, so it needs no migration.
  - **The start-day rule.** A price has started when its start day is today or earlier, in UTC. A new price starts today or later (422 `price_in_past`). A change of a started price is 409 `price_started`, with no write. The member adds a new price in its place. The price of a day is the price with the latest start day on or before that day.
  - **Mirror.** Each write gives 409 `mirror_mode_create`, because Zoho owns the products of a Mirror org. The read works in each mode.
  - **The import.** `gateway/table_file.py` reads the file, and the cell rules of `import_plan.py` read each number and day. One bad row refuses the whole file and adds nothing.
  - **The chat tools.** The dark pack `crm-prices` holds `crm_list_products`, `crm_list_prices`, `crm_add_price` and `crm_change_price`. Each one sends the route of the Products tab, so each rule holds. Each write shows one card first. The import stays class X, because it is a file upload. A new product has no screen yet, so `POST /crm/products` stays class X.
  - **The flag and the room.** Only the prices routes ask for the object `price` (`packages_store.SYSTEM_WAIT_FOR_ROOM`). So no org off `CRM_PRICES_ORGS` gets it. A price takes 3 hot fields of the 96 of an org. An org with no room for them keeps each product and module route, and each price route answers 409 `catalog_no_room`.
  - **The Products tab.** It reads 50 products a page, by SKU, and says "1–50 of M". A search keeps the SKUs that hold its text. With the flag off, `?tab=products` goes to the default tab.
  - **Fences:** `test_crm_product_owner.py` (section 8), `test_crm_price_tools.py` and `test_crm_prices_r8.py`.
- **10f-3 (built 2027-01-01, task 7511, branch `product-gst-15dbf77e`, dark, no migration).** A member sets the GST rate and the HSN or SAC code of a product on the Products tab.
  - **The route.** `PATCH /crm/products/{id}` takes `updated_at` with `gst_rate`, `hsn_sac` or both. A null clears a field, and no rate is not the rate 0. A change of somebody else in between is 409 `product_changed`, with the product of now. The form then shows those values, and it keeps only what the member typed. Another id, and an id of another organization, is 404.
  - **Who.** Each member who can add a price can do it. A Mirror org gets 409, because Zoho owns its products.
  - **The flag.** The card and the route are dark behind `CRM_QUOTES_ORGS`, because only a quote reads the two fields on a screen. The tab itself is live. One thing changes there with no flag: the product buttons wait while a save or an import runs, so a save never lands under another product.
  - **A quote that exists keeps its own rate and code.** A new quote takes the new ones, and so does "Use today's price".
  - **Old rates.** The list still has 12% and 28%, with the words "old rate", because some goods have them.
  - **Limits.** The chat has no tool for it yet. It shows no history of the changes. A member cannot add a product on the screen.
  - **Fences:** `test_crm_quotes_r8.py` (`test_r8_the_gst_fields_…`) and `productTax.live.test.tsx`.
  - **The picture (task 7496).** The same tab and the same flag give a product one small picture. `organization_identity.md` §4a, OI-6b-5a, owns it.
- **10f-2 (open).** The cost, a field that only named people read (D263). It uses the `hide` grants of C8a (`studio_access.py`) on the object `price`. It waits for the role map of C8b (task 1416, after J2, task 1200). The chat and script paths need C8c to C8e. **Acceptance (R8):** a member with no right to the cost gets no cost from the screen, the export, the chat or a script.
- **The quote store of 10g needs only 10f-1.** A quote takes the price, and not the cost. The PDF of 10g-3 also needs OI-6a.
- **Why:** A quote needs a price that a person set, and not one that the AI wrote.
- **A member can then:** open Products, and read and change the price, the currency and the day it starts.
- **What exists:** the Studio object `product` with SKU, name, HSN code, GST rate and unit (`crm_objects.py:66`). D205.7: one source of price. FO-30 asks for a price for each currency and region.
- **Change:** one object `price` of the system package `crm`: product, amount, currency, from, to. The cost is a field that only named people read (D263). An Excel list comes in through `gateway/table_file.py` and the import of 6a.
- **Acceptance (R8):** a price of the past never changes. A member with no right to the cost gets no cost from the screen, the export, the chat or a script.
- **Files:** `crm_objects.py`, `products.py`, a Products screen. **Fence:** `test_crm_product_owner.py`, `test_crm_prices_r8.py` (new).
- **Owner question:** where is the price list today: Zoho Books, a spreadsheet, Drive or sent mail? Safe default: a person types the prices or uploads one Excel file. We connect nothing.

### 10g. A quote, as a draft (CRX-3b). Task 7089. HIGH, migration, R8. After 10f-1 and OI-6
- **Why:** This is step 4 of the plan page `project-docs/research/brand_and_proposals_2026-12/index.html`.
- **A member can then:** press Make a quote on a deal, change the lines, and download a PDF marked DRAFT.
- **Change:** `crm_quotes` and `crm_quote_lines`. Code takes each price from 10f and works out the tax and the total. The AI writes no number. A line with no price says "Needs a price", and the total waits. The quote opens on the deal screen, and it does not wait for the document editor (D280). The PDF comes from the one seam `gateway/pdf_render.py`. Its base is the record layout (`ai_studio_rows/D13a.md`), which holds a logo and a table of lines today.
- **Added on 2026-12-29 (D287).** Sections and notes between the lines. An invoice address and a delivery address. An expiry date, from the validity days of OI-6. The unit of each product.
- **The format.** The company details of OI-6a (`organization_identity.md`) fill the page: the addresses, the GSTIN, the bank and the terms. An admin turns the columns HSN, unit and discount off (OI-6b-1, `organization_identity.md` §4a). An admin also turns GST on and picks the GSTIN that sells (OI-6b-4). The page then names that address and the place of supply. An admin picks one of three layouts (OI-6b-2) and sets the number series of the quotes (OI-6b-3). There is no template designer.
- **One quote.** `crm_quotes` is the only quote of the product. The Studio template `quote_builder` stays a sample app. A mirrored Zoho quote stays read-only.
- **Acceptance (R8):** a hand count of 20 quotes equals the code, to the paisa. A quote of one customer never reads a file of another. A changed price asks before the next version.
- **Files:** `routes/crm/quotes.py`, `routes/crm/quote_money.py`, `RecordSheet.tsx`. **Fences:** `test_crm_quotes_r8.py`, `test_crm_quote_money.py`.
- **The tax (D280).** Code works out CGST and SGST, or IGST, from the place of supply. An admin confirms the tax settings, which Mira drafts from an uploaded old quotation. Code then works out that quotation again and shows each difference. An accountant can check the rules later, and that check blocks nothing. With no confirmed settings, the tax line says "Tax as applicable", with no tax sum.
- **Gate: mixed.** Each dark build is 🟢 AGENT-SAFE. The flip of `CRM_QUOTES_ORGS` is gate `enforcement-flip`, after the owner preview. A send to a customer is 10h.

| Slice | Task | What it gives | Tier | State |
|---|---|---|---|---|
| 10g-1 | 7089 | The store, the routes and the money rule. No screen | HIGH, migration, R8 | ◐ built 2026-12-30 on branch `crm-quotes-631522fc`, dark |
| 10g-2 | 7295 | Quotes on the deal screen. The screen makes a new `idem_key` for each press of "Make a quote", because the same key with another body gives the old quote (200) | HIGH, R8 | ◐ built 2026-12-30 on branch `crm-quote-screen-fff5af5d`, dark |
| 10g-3 | 7296 | The PDF marked DRAFT. It needs OI-6a. It adds `issued_at`, so a printed version never gives its number again (see below) | HIGH, migration, R8 | ◐ built 2026-12-30 on branch `crm-quote-pdf-2e912050`, dark |
| 10g-4 | 7297 | The chat makes and reads a quote | HIGH, R8 | ◐ built 2026-12-31 on branch `crm-quote-chat-405f6f1f`, dark |
| 10g-5 | 7298 | The next version, a duplicate, and a changed price that asks. A change of an issued version makes the next version | HIGH, R8 | ◐ built 2026-12-31 on branch `crm-quote-next-6190e382`, dark |
| 10g-6 | 7299 | The tax sums, in the four slices below. The audit of 2027-01-01 cut them | HIGH, R8 | ◐ |
| 10g-6a | 7507 | A line keeps the GST rate of its product. No sum | HIGH, migration, R8 | ◐ built 2027-01-01 on branch `quote-rate-4a245644`, dark |
| 10g-6b | 7508 | The tax rule alone, with 20 quotes counted by hand, and the cases that give no sum. After OI-6b-4 (task 7493) | HIGH (money) | ◐ built 2027-01-01 on branch `quote-tax-rule-81b10714`, dark |
| 10g-6c | 7509 | The quote keeps the state of the seller and the place of supply, never the GSTIN of the seller. Flag `CRM_QUOTE_TAX_ORGS` | HIGH, migration, R8 | ◐ built 2027-01-01 on branch `quote-tax-place-d6e57c39`, dark |
| 10g-6d | 7510 | The screen, the PDF, the chat and the CSV show one tax and one total | HIGH, R8 | ◐ built 2027-01-01 on branch `quote-tax-show-3874b9d1`, dark |

#### The number of a printed or sent version
A printed or sent version never gives its number again. A new quote takes the highest version of the deal and adds 1. So a deleted newest draft gives its number again. That is safe, because nobody printed it.
- **10g-3** adds the nullable column `crm_quotes.issued_at` (migration 916). The route that gives the PDF sets it after the layout, with the row of the quote locked, and before it gives the first byte. After that, a save and a delete are 409 `quote_issued`. The row stays, so its number stays taken.
- **10g-5** makes the next version from an issued one, or from a draft. The old one stays as it was. Its cases are in `test_crm_quote_next_r8.py`.
- **10h** sets `issued_at` before the mail goes out.
- **Fence:** each of these slices adds its case to `test_crm_quotes_r8.py`: print or send, delete, then a new quote.
- A deal that goes for good takes its issued quotes too. No later quote can have that deal.

#### The money contract of a quote
- Money is a whole number of minor units. A quantity has up to three decimals. No float is in the code. The API sends each amount as a decimal text.
- The server copies the price of the day into a line when a member adds it. A save keeps that price. Only `use_today_price` on the line changes it. From 10k-2, a quantity outside the range of its price list changes it too. That press also takes the name, the SKU, the HSN code, the GST rate and the unit of today.
- A line is price x quantity x (10000 - `discount_bp`) / 10000. Code rounds it one time, half up, to one minor unit. The subtotal is the sum of the rounded lines.
- With one missing price the subtotal is null and the state is `needs_price`. It is never 0. A quote with no product line has the state `empty`.
- The currency stays as it was at the create. There is no conversion. A sum of 10^12 units or more is 422.
- `tests/unit/_crm_quote_sums.py` holds the 20 quotes. A person can check the working beside each line. No code made the amounts of that file.

#### 10g-1, as built
- **Routes:** `GET` and `POST /crm/deals/{id}/quotes`, and `GET`, `PUT` and `DELETE /crm/quotes/{id}`. A body with a price, a tax or a total is 422. `PUT` replaces each line, and its `updated_at` must be the one of the read (409 `quote_changed`). One `idem_key` makes one quote.
- **The deal owns the quote.** Each route reads the deal first. A quote of a deal in the Recycle bin is 404, and a restore of the deal brings it back. A deal that goes for good takes its quotes: each path that calls `tags.forget` also calls `quotes.forget`.
- **No key to a record.** `deal_id` has no foreign key, as a tag has none. The table holds no total and no detail of the seller.
- **The flag.** `CRM_QUOTES_ORGS` needs `CRM_PRODUCTS_ORGS` and `CRM_PRICES_ORGS` too. `GET /crm/mode` says `quotes` for a Native org that has all three.
- **The day of a quote.** With no `quote_date` in the body, the server takes the day in UTC, as for a price. From 00:00 to 05:30 in India that is the day before. So 10g-2 always sends the local day of the member.
- **A copy before the start over.** The start over deletes the quotes. "Download a copy" then holds `quotes.csv` and `quote_lines.csv`, and the counts of the start over show the quotes. Both leave out a quote of a deal in the Recycle bin. An org with no quote gets the ZIP and the counts of before.
- **A very wide body.** More than 100 lines, or more than 30 keys in one object, is 422 before the model reads it. One answer names at most 100 errors.
- **For 10g-2:** the validity days of OI-6a fill `valid_until`, and the member can change it. "10g-2, as built" says how.

#### 10g-2, as built
- **Where.** The Overview of a deal has a "Quotes" section over the tasks. "Make a quote" makes a quote and opens it. The open quote takes the place of the Overview, with its save bar at the foot. It shows only while `GET /crm/mode` says `quotes`. Without that, no request goes out.
- **No sum in the browser.** `lib/quoteStore.ts` sends the product, the quantity and the discount. While a change is not saved, each old sum reads "Was ₹…". The totals then say that a save shows the new sums. A line with no price says "Needs a price", names Products, and the subtotal waits.
- **One press, one quote.** A press has one new `idem_key`. After an answer that is not clear, only "Try again" shows, and it sends the same press. A plain refusal ends the press. After a lost answer, a 401, 403, 404, 408 or 429 keeps the press. Only a refusal that proves that no quote came ends it. For a 401 and for a CRM that Zoho owns now, the words also say what to do next.
- **The day it ends.** The screen sends no `valid_until` for a new quote. The server fills it with the date plus the validity days (`document_details.usual_validity_days`). A member sees that day and no other detail. A fault of the details gives no day, and the quote still comes. An explicit null stays null.
- **A lost save.** The form then counts as not saved, and no word says that it worked. The next save gets the 409, reads the quote and finds its own lines in it. A version of another person asks the member: keep what I typed, or use the saved version. The second choice has an Undo.
- **A late answer.** An answer belongs to the form that asked. When the member closed that quote, the answer changes nothing on the screen, and the list reads again. The form also carries the id of its quote, so a save never sends the lines of another quote.
- **A line that comes back after a lost save.** The server dropped the line, so its old id is of no use. The screen stops, says that the line gets the price of today, and waits for the next save.
- **A failed read of the mode.** An open quote, or a new one with no clear answer, stays on the screen while that read fails or says no. The server still checks each write.
- **A removed line has an Undo. A delete of a quote asks first,** because no route brings the quote back.
- **The way out.** `lib/quoteGuard.ts` asks once before a move away from the deal. `useLeaveGuard` asks for a link and a reload. A change of account asks through the one dialog of `lib/accountQuestion.ts`. After "Leave", the browser asks nothing for 10 seconds (`LEAVE_MS`), and nothing at all once the account has left. An act that fails calls `takeBackLeave`, and the form asks again. New typed text brings the question back too, until the account has left. While the act runs, a move away from the deal still asks. After the account changed, no quote of that page can be made, saved or deleted (`accountHasLeft`).
- **⚠️ The limit of the guard.** The Back button of the browser asks nothing, as on each form with `useLeaveGuard`. A command of the command bar that opens another app asks nothing too. Both drop the unsaved lines. When a member loses the right to the CRM during an edit, the page closes and the typed lines go. That rule of the page is older than this form.
- **A low window.** At a height of 600 px or less (`short:` in `globals.css`), the stage row, the tabs, the form and the save bar share one scroller. While the box of a 409 shows, that limit is 840 px. 10g-3 raised the first limit by 20 px, the height of the line under "Download". Both limits come from measurements with each CRM flag on, at widths from 390 to 1440 px. Above them, three whole fields stay in view. A window about 844 px wide and 605 to 640 px high shows two.
- **Room for the form.** At a height of 740 px or less, an open quote hides the last touch and the tags of the deal. They come back with "All quotes".
- **⚠️ A late answer moves nothing under a member who types.** `lib/quotePlace.ts` holds the one rule. An answer moves the focus or the view only while the focus waits on Save, on its mark, or on nothing. In each other case the refused field keeps its mark, and the save bar says the reason. "Show the problem" goes to the field. When the save bar is off the screen, a toast says the reason and has the same button.
- **A quote opens only for a member who still waits for it.** "Make a quote" and a press on a row keep the list until the answer comes. The quote does not open when the member works in another control, has an open edit on the card, or went to another tab or deal. On the same deal, the list then says "Quote 2 is ready.", with "Open it", and a new quote has the mark "New". With an open edit, the words also say to save or cancel it first.
- **The message of a field goes away only by an edit of that field,** or by the next save. Either date clears the message of "Valid until", because the rule is about both. Each edit of a line clears the message of that whole line. A removed line takes its messages along, and its Undo brings them back.
- **The place in a long quote.** After the box of a 409, both choices bring the old line back. In one scroller that is the line of the last edit, because the member went to the foot for Save. When the saved version does not have the line, the title takes the focus.
- **A limit that is older than the quotes.** In a very low window with no open quote, the header of the card leaves little room for the Overview. This slice does not change that.
- **Each part of the card has its own key.** `RecordPage` draws the parts side by side, and two parts with one key leave old copies on the screen. The live tests of the quotes also run in the whole card with each record flag on.
- **The focus after a save** goes to the mark beside Save, whose live region says the result. Save is off then, and a button that is off drops the focus.
- **The product search reads the SKU only,** as the catalog does, and the box says so.
- **The chat.** 10g-4 built the list and the new quote. A change and a delete of a quote have no chat tool.
- **Fences:** `lib/quotes.test.ts` (no arithmetic on a sum), `lib/quoteStore.test.ts`, `lib/quoteGuard.test.ts`, `components/recordQuotes.live.test.tsx` (the rule of a late answer too) and `test_crm_quotes_r8.py`.

#### 10g-3, as built
**The interaction.** A member opens a priced, saved quote on a deal and presses "Download". The member gets an A4 PDF marked DRAFT. The quote then shows as text, with the day of the download.
- **Where.** `POST /crm/quotes/{id}/pdf` in `quotes.py`. `quote_document.py` makes the layout from the stored quote and the company details. The format `quote` of `gateway/pdf_render.py` draws it in the child process. The renderer computes no money: each amount is a text of `quote_money.py`. The format `record` draws as before.
- **The page.** The logo, the company, the two addresses, the dates, the lines, the subtotal, the terms, the bank details and the page number. Each page has the DRAFT mark. Each page with lines has the head of the table. An amount has the comma groups of the screen, in each currency. The tax line says "Tax as applicable", with no sum. The page shows no tax rate.
- **A member freezes only what they saw.** The request names the `updated_at` that the page shows. When the quote changed since then, the answer is 409 `quote_changed`. No file goes out and nothing is frozen. The screen offers "Load the new version".
- **One order.** The route reads the quote and lays the page out, with no lock and no connection. Then it locks the deal and the quote, and compares `updated_at` again. Only this last step waits for a lock, so a long write in one CRM holds no slot of the renderer. It sets `issued_at`, commits, and then sends the first byte.
- **A write during the layout.** A save gives 409 `quote_changed`, and a delete or the bin gives 404. The page is dropped. When another download issued the same content meanwhile, the page goes out. A failure sets nothing. A download of an issued quote writes nothing.
- **A downloaded quote does not change.** A save and a delete are 409 `quote_issued`, also when they waited for the last step of the download. The screen shows the quote as text. The list says "Downloaded" and offers no Delete.
- **The two caps.** A deal has at most 50 quotes that nobody downloaded, and at most 200 quotes.
- **The refusals.** 409 `quote_needs_price`, `quote_empty`, `company_details_missing` (no legal name) and `company_details_off`. 503 `company_details_unread` for a fault of the read. 422 `logo_type` for a GIF or a WebP logo. A fault of the renderer has its own status and the code `pdf_failed`. No answer and no log line holds a bank detail.
- **The letters.** The page draws Devanagari, Tamil and Arabic through the shaper of MuPDF, so the letters join. All text of a member is escaped. The page has no link. Its images are the logo of the organization, and the pictures of its products while an admin has their column on (`organization_identity.md` §4a, OI-6b-5b).
- **The screen.** With unsaved changes, "Download" asks for a save and sends nothing. The form is off while the page is made. A lost answer reads the quote again, because the download can have landed. After a lost save, the read also says if that save landed.
- **The ZIP export** reads all its files in one snapshot, and `quotes.csv` has the column `issued_at`.
- **⚠️ Limits.**
  - A second download prints the same lines. When the company details or the logo changed after the first one, the head and the terms change too.
  - Bold text in the three scripts is not bold. A copy of that text out of the PDF can give other characters, but the page looks right.
  - A quote of more than 300 pages is 413.
  - When the read of the logo fails, the page has no logo, and the version is still frozen. The next download has the logo.
  - A quote with many scripts used about 490 MB more memory in one measured case, for some seconds.
  - The SKU and the signatory are not on the page.
- **Fences:** `test_crm_quote_pdf_r8.py` (R8), `test_crm_quote_document.py`, `test_crm_quotes_r8.py`, `test_pdf_render.py`, `lib/quoteStore.test.ts` and `components/recordQuotes.live.test.tsx`.

**Verify with** the scratch databases up (`scripts/dev_db.sh`). A skip is not a pass.
`uv run pytest tests/unit/test_crm_quotes_r8.py tests/unit/test_crm_quote_pdf_r8.py tests/unit/test_crm_quote_document.py tests/unit/test_pdf_render.py tests/unit/test_crm_quote_money.py tests/unit/test_crm_recycle_r8.py tests/unit/test_crm_reset_r8.py tests/unit/test_org_purge_tenant.py tests/unit/test_tenant_coverage.py`

#### 10g-4, as built
- **The pack.** `crm-quotes` holds `crm_deal_quotes`, a read, and `crm_make_quote`, which shows one card. It follows `crm-records`. The run has it only for an org that `flags.quotes_allowed` lets in. A Mirror org and a held chat get no make tool.
- **No money in the request.** The make tool takes a deal, and a product and a quantity for each line. `currency` is the one of the deal when the member names none. Each other key of an item is refused before a card. So is a price in the text of a product or of a quantity.
- **⚠️ The card is what gets saved.** The tool sends the create with `dry_run`. The server works out the draft and its `seen`, and it writes no quote. The card shows that draft: the deal, the company, each line, each price, each sum and the days. After the yes, the tool sends the same body with `seen`. The server works out the draft again in the transaction of the write. With another `seen`, the answer is 409 `quote_not_as_shown`, and nothing is made. The tool then says so, and it shows no second card. The member asks again to see the new numbers.
- **What `seen` holds.** The deal, its name and its company. The currency, the two days, the two addresses, the state and the subtotal. The product, the SKU, the name, the unit, the HSN code, the GST rate, the quantity, the price, the discount and the sum of each line. It does not hold the id or the day of the price, so a new day with the same price is the same draft.
- **One request, one quote.** The `idem_key` comes from the chat, the deal, the currency and the lines. A second press, a retry and a replay of the chat find the quote that is there, with no second card. After an answer that is not clear, the tool sends the same request once more. After a second one, it says that the quote may be there. With no chat to name, only the two tries of one call share a key.
- **An older quote is never called new.** Two cards of one request can both get a yes. The first yes makes the quote (201). The late one gets that quote (200). The tool then says that nothing new was made, with the version and the subtotal of that quote. When it is not the quote of the card, the tool says that too. After a second try the tool cannot tell which try made the quote, so it says only that the quote is on the deal.
- **⚠️ A name never moves a number.** Each value of a customer or a product shows inside a fence, on one line, on the card and in each answer. A character that a person cannot see shows as its escape, as `\u202e` (`_quote_seen`). A joiner of a real word stays, by the rule of `acb_skills/hidden_text.py`: between two letters of one script that uses joiners, after a virama at a word end, or in an emoji. Beside a digit, a Latin letter or another script it shows as its escape. The name that an answer gives finds the same deal. The card sends `fenced`, so the screen draws a name with no marks.
- **The text of each card of each app (task 7408).** `ask_tools.request_confirmation` shows a hidden character of the title, the detail, the text and a row as one "�" (`hidden_text.hidden_marked`). The length stays the same, so no card loses its end. The quote card and the form cards show the escape, inside their own limit. A form shows the sign in each text that its answer does not send back (task 7477): the lines of a reply form, the earlier draft and the Studio plan. A value that the answer sends back never gets a sign, so a hidden character there gives no form. The plain card of a task or a plan then shows, and no mail card shows such an address: the gateway leaves a bad To or Cc off the reply and says so, and it refuses a mail with no good address to answer (`reply_card._showable`). The plain card shows the sign, but its Approve writes the value as it is. A CRM card whose text has « » marks sends `fenced=True`, and the screen hides the marks. A field label on a card loses a colon and a « » mark, and a label that is too long for a row is cut and shows whole before its value (`_card_line`). Fence: `tests/unit/test_card_hidden_characters.py`.
- **The line of the card.** The names come first, then the quantity, the price and the total, each with its word. The total is last, so a product name that reads like a line cannot stand in for it. A name on the card has at most 120 characters, and the end of a longer one is "…". An answer gives the whole name.
- **When the chat loads the pack.** The cue is wide. A quote, a quotation or a deal with a quote loads it. A known saying does not, as a quote for a homepage, a post or a slide, a quote from a named author, and the quote of the day. A deal, a count of things or a second "for" with a name wins over a saying. An extra load costs tokens, and a miss costs the answer.
- **The read.** It says if the deal has a quote, with the version, the day, the state and the subtotal of each. A downloaded quote and a replaced one are never "a draft": the words say why it does not change now, and name the newer version. The card, a repeated request and a late yes use the same words. A deal in the Recycle bin, a deal of another company and an id of nothing give one and the same answer.
- **A question, never a guess.** Only a whole name, a whole SKU or an id picks a deal or a product, and only when one row has it. A search by a deal name reads at most 500 matches. When there are more, it asks, and it says how many it read. Each other text gives the matches, the exact names first, at most 10, and the count of the rest.
- **The day.** The tool sends the local day of the member, as the screen does.
- **Limits.** One request takes at most 100 lines. A second equal quote in the same chat gives the first one, so the member adds it on the deal. A quote that does not fit on one card is refused, and that is at about 35 lines with short names. A search by name reads the first 500 products. The number of quotes on the card is not in `seen`, because it changes no money. A discount, an address, a note, a change and a delete are on the deal page only. The PDF is 10g-3.
- **Who and through what.** The transaction names the member and the channel `chat` (LOG-2), and `created_by` is the member.
- **Fence:** `test_crm_quote_tools.py`, with a database for its R8 part.

**Verify with** the scratch databases up (`scripts/dev_db.sh`). A skip is not a pass.
`uv run pytest tests/unit/test_crm_quote_tools.py tests/unit/test_crm_quotes_r8.py tests/unit/test_crm_quote_money.py tests/unit/test_crm_recycle_r8.py tests/unit/test_crm_reset_r8.py tests/unit/test_org_purge_tenant.py tests/unit/test_tenant_coverage.py`

#### 10g-5, as built
**The interaction.** A member opens a quote and presses "Make the next version". The dialog shows what changed in Products since that quote, old and new side by side. The member takes the new prices or keeps the old ones, and lands in the next version. The old version then says which one takes its place, and opens it.
- **Where.** `POST /crm/quotes/{id}/next` and `POST /crm/quotes/{id}/copy` in `quotes.py`, both through `_from_old`. The screen is `QuoteNext.tsx`, on the store `lib/quoteNext.ts`. No migration: `crm_quotes.replaces_id` came with 10g-1.
- **When a version is read-only.** Somebody downloaded it, or a newer version takes its place. `_still_draft` is the one check. A save and a delete are then 409 `quote_issued` or 409 `quote_replaced`. A first download of a replaced version is 409 `quote_replaced` too. A second download of an issued version works.
- **One next version.** A quote has at most one. A second press of another member gets 409 `quote_replaced`, which names the version that is there.
- **The way back.** The delete of a next version that nobody downloaded gives the old one its place back. An old draft can then change again.
- **What the next version takes.** The lines in their order, the notes, the discounts, the two addresses, the currency and both dates. Each line has a new id. When the last day is past, the new version has the day of today and the usual validity, and the dialog says so.
- **The question.** With `dry_run`, the server gives both drafts, `old` and `new`, and writes nothing. It compares the price, the name, the SKU, the unit, the HSN code and the GST rate of each line. A product that is gone, or that has no price today, has no price in `new`. It is never 0.
- **The yes.** The write names `seen`, the hash of both drafts, and `prices`, which is `old` or `new`. No body holds a price. When a price, a day, the deal or the old quote changed since the look, the answer is 409 `quote_not_as_shown`. Nothing is saved, and the screen shows the new numbers. An empty `seen` is a wrong hash too.
- **What the answer decides.** It takes or keeps each value of a line, and not the price only. When another value than the price changed, the buttons say "Use the new prices and details" and "Keep the old prices and details". An old name, SKU, unit, HSN code or GST rate has no mark in the new quote.
- **An old price is marked.** A line that keeps a price which is not the price of today keeps an earlier `price_day`. The answer then has `old_price`, and the screen says "Old price". It shows no day. Somebody can correct a price on the day of the quote, and then the old price was the price of no earlier day. "Use today's price" ends the mark, and it also takes the name, the SKU, the HSN code, the GST rate and the unit of today. The PDF does not show the mark.
- **A copy.** It takes the lines, the notes and the discounts to another deal, and asks the same question. It takes no address, no date and no `replaces_id`. The old quote stays as it is, so a downloaded or a replaced quote can be copied too. The same deal is 422 `copy_same_deal`.
- **A copy keeps its currency.** A deal in another currency is 409 `copy_other_currency`, at the look and at the write. The words tell the member to make a new quote on that deal. A deal with no currency takes the copy.
- **The day of the member.** `today` is at most one day away from the day of the server in UTC (422 `day_not_today`). A key that made a quote gives it on each day.
- **One press, one quote.** Each request of a press has one `idem_key`. After a lost answer, "Try again" looks first, and the look gives the quote that the key made. The page keeps such a press for each target, for one member and one organization. So a closed dialog, a closed card or another deal in between makes no second quote. The page keeps the press before the write goes out. When the card closes before the answer, the next card uses the same press and shows the quote. For a copy, the words then say that later changes are not in it. A reload, a sign-out and a change of the account or the organization drop the press. Two members at once get two numbers, from the lock of the deal.
- **The order of the locks.** The deal `FOR SHARE`, then the old quote `FOR UPDATE`, then the lock of the numbers. A copy does not lock the old quote.
- **The discount.** A quote with a discount above 10% needs an admin here too (422 `discount_needs_approval`).
- **The caps.** A replaced draft does not count for the 50 drafts, because nobody can delete it. It counts for the 200 quotes.
- **The chat.** Both routes have no chat tool, with the reason `_QUOTE_NEXT` in `app_manifests/crm.py`. A chat card has no place for the comparison.
- **The Sales map.** Its words now say that the map does not read the quotes of a deal. That is true with the flag off and on. The count did not change.
- **⚠️ Limits.**
  - A note can hold a name of the old buyer. A copy takes the note. The dialog says that the notes go along, and asks the member to read them.
  - The answer is for the whole quote, not for each line. A member can then press "Use today's price" on one line.
- **Fences:** `test_crm_quote_next_r8.py` (R8), `lib/quoteNext.test.ts`, `lib/quoteStore.test.ts` and `components/recordQuotes.live.test.tsx`.

#### 10g-6a, as built
Task 7507, 2027-01-01. Dark behind `CRM_QUOTES_ORGS`.
- **The column.** `crm_quote_lines.gst_bp` (migration 931) holds the GST rate of the product in basis points. So 18% is 1800. NULL is no rate, and never 0. A section and a note have none.
- **What fills it.** A new line, and "Use today's price". Each other save keeps the rate. A body that names a rate is 422.
- **The next version and a copy.** A rate that is not the one of the product now asks, as a changed price does. The word is `gst_bp`. A line with no rate asks too, when the product has one now. So no rate comes in that the member did not see, and no old HSN code gets the rate of a new one.
- **What a member sees.** "GST 18%" beside the HSN code of a line, on a draft and on a downloaded quote. A line with no rate shows nothing. The quote still says "Tax as applicable".
- **The copy of the data.** `quote_lines.csv` has the column `gst_bp`. The column `optional` of 10j-1 comes after it.
- **The chat.** The rate is in the hash `seen` of a draft. So a rate that changes while the card waits makes nothing. The chat then says that a detail of a product changed. The card shows no rate yet.
- **No backfill.** A customer can hold a page of an old quote, so an old line keeps no rate.
- **The deploy.** An old gateway that saves a draft in that window removes its rates. "Use today's price" gives a line the rate and the price of today, when the product has a price today. A browser tab from before the deploy shows a changed rate with no label, until a reload.
- **⚠️ Limits.** The Products tab sets the rate of a product (10f-3). The PDF and the words of the chat have no rate.
- **Acceptance, with its fence:**
  1. A new line has the rate of its product, in two organizations, and a save keeps it (`test_r8_a_line_keeps_the_gst_rate_of_its_day`).
  2. No rate is null, and a rate of 0 stays 0 (the same test).
  3. A body with a rate is 422 (`test_r8_a_line_with_a_price_a_tax_or_a_sum_is_422`).
  4. Each change of the rate asks, also from no rate to a rate (`test_r8_each_change_of_the_gst_rate_asks`).
  5. Each pinned rate converts with no float (`test_each_pinned_gst_rate_has_its_basis_points`).
  6. The PDF has no rate (`test_the_layout_never_reads_the_tax_rate_of_a_product`).
  7. The migration runs two times, and an INSERT of old code works (`test_r8_the_column_of_the_rate_runs_again_and_takes_an_old_insert`).
  8. The screen names each rate (`components/recordQuotes.live.test.tsx`).

#### 10g-6c, as built
Task 7509, 2027-01-01. Migration 933. Dark behind `CRM_QUOTE_TAX_ORGS`. It merges in one PR with 10g-6d, so no quote has a sum that its page does not show.

- **What a quote keeps.** `tax_seller_state`, `tax_place_state`, `tax_off` and `tax_at` of `crm_quotes`. No column holds a tax, a total or the GSTIN that sells.
- **When.** A create, a save, a next version and a copy each work the two states out again. The state that sells comes from the settings of that minute. The place comes from the addresses and the codes that the quote stores.
- **⚠️ The mark `tax_at`.** The two states count only while `tax_at = updated_at`. Old code runs beside the new column during a deploy. It can save a new address and leave the old place. Its save moves `updated_at` alone, so the quote then has no sum.
- **One caller of the rule.** `_tax_out` of `quotes.py` gives the key `tax` to the quote, the list and the draft. It holds `reason`, `rows`, `amount` and `total`. `quotes.csv` has the last two columns `tax` and `total`. A quote with no tax on record has no key `tax`.
- **`reason`.** It is null with a sum, or one of the reasons of `work_out`. A null place does not say why, so the screen reads the addresses and the codes of the quote for the detail (`taxWhy`).
- **The sum off.** A save takes `tax_off`. A save without it keeps the stored answer. The next version keeps it, because the buyer is the same. A copy does not.
- **A fault of the settings** gives `no_seller`, and the quote still saves.
- **The settings change later.** The quote keeps its tax. A download with another selling state, or with GST off, is 409 `quote_tax_changed`. The text says to save a draft again, or to make the next version. The screen has the button "Save the quote again". A quote with no sum downloads, because its page has no tax that could be wrong.
- **The seen draft.** The key `tax` is part of `seen`. So a tax that changes between the card and the yes is 409 `quote_not_as_shown`.
- **The flag.** A write and a first download read it. A quote from before the flip gets its tax at its next save. After a flip back, a quote keeps its tax until its next save, and its first download is 409 until that save. A downloaded quote keeps its tax, because a customer can hold the page.
- **Off the flag, two things are new.** `quotes.csv` has the two columns, and they are empty. A save takes `tax_off` and stores it.
- **Fence:** `test_crm_quote_tax_r8.py` (R8).
- **Verify with** the scratch databases up: `uv run pytest tests/unit/test_crm_quote_tax_r8.py tests/unit/test_crm_quotes_r8.py tests/unit/test_crm_quote_next_r8.py tests/unit/test_crm_quote_pdf_r8.py`.

#### 10g-6d, as built
Task 7510, 2027-01-01. It adds no flag. Each place draws the key `tax` of the gateway and works out nothing.

- **The quote on the deal.** `QuoteTotals.tsx` draws the subtotal, each tax and the total, for a draft and for a downloaded quote. With no sum it says "Tax as applicable" and why (`taxWhy` of `lib/quotes.ts`). On a draft it also says what the member does about it.
- **The tick.** "Work out the GST of this quote" is on a draft. Off is for an SEZ, or for reverse charge. It sends `tax_off`, and a save works the sum out.
- **The list** shows the total and the words "with tax" beside it. With no sum it shows the subtotal alone.
- **The next version and a copy** compare the two totals beside the two subtotals.
- **The PDF** prints each tax as "CGST 9% on 4,720.64" and then the total, in bold. It prints the place of supply of that sum. With no sum it gives no reason, because a customer reads the page. The cap of the rows is 22: two taxes for each of ten rates, the subtotal and the total.
- **The chat.** The read of the quotes and the card of a new quote give each tax and the total. ⚠️ A quote from the chat has no address, so it has no tax until a member adds one.
- **⚠️ Before the flip.** An accountant checks the rule. The owner sees the captures of task 7510. Flip `ORG_DOCUMENT_DETAILS_ORGS` with this flag, because its help text promises the GST.
- **Limits.** The name of a tax and the words of the page are English.
- **Fences:** `test_crm_quote_document.py`, `test_crm_quote_tax_r8.py` (R8), `test_crm_quote_tools.py`, `quotes.test.ts`, `quoteStore.test.ts` and `recordQuotes.live.test.tsx`.

#### 10g-7, as built
Task 7538, 2027-01-01. The GST rate and the HSN or SAC code of a product, in the chat. No migration and no new flag.

- **The read.** `crm_list_products` gives the rate and the code of each product, or says that it has none. No rate is not the rate 0.
- **The write.** `crm_set_product_tax` sets or clears one or both, with the route of the product page (10f-3). It is in the pack `crm-quotes`, because that route needs `CRM_QUOTES_ORGS`. It takes the whole SKU, the whole name or the id. With no new value it says the values of now.
- **One card.** The card shows the old and the new value of each field that changes. The write sends the `updated_at` of the read before the card. So a change of somebody else in between is 409 `product_changed`, and nothing is written.
- **The words of a bad value.** `GST_RATE_TEXT` and `HSN_SAC_TEXT` of `crm_objects.py` are the words of the route and of the tool. The tool refuses a bad value before the card, and the route checks it again.
- **The cue.** A GST rate, an HSN code or a SAC code loads the two packs `crm-prices` and `crm-quotes`. A GST number, a GST return, a payment and a reminder do not.
- **⚠️ The rules tell the model never to guess a rate or a code.** The member gives it.
- **Limits.** With an id or a name, the tool looks at the first 500 products. A Mirror org and a held chat get no write.
- **Fences:** `test_crm_product_tax_tool.py`, and `test_r8_the_chat_sets_the_gst_rate_with_the_route_of_the_screen` of `test_crm_prices_r8.py`.

#### The tax rule (10g-6b, as built)
Task 7508, 2027-01-01. `quote_tax.py` holds the rule alone, with no session. `quotes.py` and `quote_document.py` call it.

**The sum.** An amount is a whole number of paise, and a rate is basis points.
1. Lines with the same rate make one group. Its value T is the sum of the rounded amounts of its lines.
2. In one state: CGST = SGST = `(T x rate + 10000) // 20000`. The two are always equal, so an odd paisa is never split.
3. Between two states: IGST = `(T x rate + 5000) // 10000`.
4. The total is the subtotal plus each printed tax amount. No sum is rounded to a rupee.
5. A rate of 0 gives a tax of 0.00, and no rate gives no sum.

The two ways can differ by one paisa. For 3,703.62 at 18%, CGST and SGST give 666.66, and IGST gives 666.65. Both are correct. A quote is no tax invoice, so the rounding is a choice of this spec. The owner can change it.

**The place of supply.** `place_of_supply` is the one place of this rule. The page prints its answer too.
- Goods with one address: its state. A delivery address alone must have no name and no GSTIN, or the name of the invoice address.
- Goods with two addresses in one state: that state.
- Two states, and the goods go to the buyer: the state of the delivery address. The delivery address then has no GSTIN, and no name or the name of the invoice address.
- Two states with a GSTIN on each address: the state of the invoice address. The goods go to another person for the buyer.

In each other case the quote names no place:
- A line is a service (SAC 99), or it has no code. ⚠️ This is also so with one address. Work on a building, a room or a rent follows the building (IGST Act, section 12(3)), and no field of a quote names it. An accountant can confirm the services that follow the buyer.
- The delivery address has a name or a GSTIN that the invoice address does not have, and the invoice address has no state or another state.
- An address has a street or a PIN and no state. A name alone is no address.
- The delivery part has a name and no state, and the invoice address has a state.
- A GSTIN has the code 97, or an address with a GSTIN has no state or another state.

**No sum, and the reason.** `work_out` gives the first reason that is true. The quote then says "Tax as applicable".

| Reason | When |
|---|---|
| `off` | A member turned the sum off, for example for an SEZ buyer |
| `other_currency` | The currency is not INR |
| `no_seller` | GST is off, or the GSTIN that sells names no known state |
| `needs_price` | A product has no price, or the quote has no product |
| `no_place` | The quote does not settle the place of supply, for example because a line is a service |
| `union_territory` | The sale is inside one union territory with UTGST. The owner did not confirm its words |
| `no_rate` | A line has no GST rate |
| `old_rate` | A line has 12% or 28%. The GST Council removed most uses of both in September 2025. An accountant confirms them first |

- **Limits.** An accountant did not check this rule. The code cannot see these cases, and a member then turns the sum off (10g-6c): a buyer or a seller in an SEZ, and a supply with reverse charge. Cess has no place in it. Two GSTINs of one PAN count as two persons.
- **Fences:** `test_crm_quote_tax.py` with the 20 quotes of `_crm_quote_tax_sums.py`, counted by hand, `test_crm_quote_document.py` for the page, and `test_no_float_is_in_the_money_code`.
- **Verify with** `uv run pytest tests/unit/test_crm_quote_tax.py tests/unit/test_crm_quote_document.py tests/unit/test_crm_quote_money.py`, with no database.

**Verify with** the scratch databases up.
`uv run pytest tests/unit/test_crm_quote_next_r8.py tests/unit/test_crm_quotes_r8.py tests/unit/test_crm_quote_pdf_r8.py`

#### Questions that are open for the owner
Each default is in the code, or in the plan of its slice. Question 4 blocks the flip and not the build.
1. **A discount above 10%.** You said on 2026-12-10 that it asks you, and no approval step exists. Default: only a holder of `admin:access:manage` saves it. Each other member gets 422 `discount_needs_approval`, also for a line that an admin saved before.
2. **A price typed by hand.** Default: no. A member adds a missing price in Products.
3. **Who makes a quote?** Default: each member who passes the CRM gates.
4. **Which organizations get the flag?** D280 says all. D287 says one owner of the quotes for each company, and ODO-3 is not built. Default: named organizations only, and none that still quotes in Odoo.
5. **A Mirror organization.** Default: no quotes (409 `mirror_mode_quote`). This narrows D280.
6. **The bank details on a draft.** Each CRM member can then download them. Default: print them, as OI-6a plans.
7. **A contact who asks to be erased.** The name and the address of the buyer stay on a quote after the contact is erased. Default: they stay, as on a printed quote. The delete of a draft quote or of the deal removes them. A downloaded quote has no delete, so only the end of its deal removes them. A draft that a newer version replaced has no delete either, while that version is there.
8. **The next version of a draft.** Default: a draft that nobody downloaded can have a next version too, and it is then read-only.
9. **The last day of the old quote is past.** Default: the next version has the day of today and the usual validity. Else it keeps both dates of the old quote.
10. **A copy to the same deal.** Default: no. The member makes the next version, or a new quote.
11. **A copy to a deal in another currency.** Default: no (409 `copy_other_currency`). Code converts no price, so the member makes a new quote on that deal.

### 10h. Send a quote, and "I accept". Task 7090. HIGH. **OWNER**
- It sends mail to a customer and opens a public page. Both stay with the owner (CLAUDE.md §3a rule 3).
- **What exists for it:** the member's own mail draft, the public door (`gateway/public_door.py`) and the confirm card. **The part without the owner:** "Download" in 10g. The member sends the file from their own mail.
- The slices get cut after the owner sees 10g.
- A sent version never gives its number again. "The number of a printed or sent version" in 10g holds the rule.

### 10i. Campaigns and scopes
- **CRM-M8** (task 1436) and **CRM-M6** (task 1434) keep their slices in `crm_conversational.md`. CRM-M6 goes before a company with more than one sales team. The nudges of WS-CH get their own cut in SLH-0 (task 2770).

### 10j to 10n. From a quote to an invoice (D287)
The plan is `project-docs/research/odoo_sales_2026-12.md`. Each task holds its acceptance. Each slice needs its own audit before the build.
- **10j. Templates and optional lines.** A template holds lines and terms, and never a price. An optional line adds nothing to the total until a person chooses it. The slices and the rules stand in "The slices of 10j" below.
- **10k. Price lists.** Rules by product, quantity and dates. Code picks the price, and the quote line shows the rule. The standard price of 10f-1 stays the one price of a product with no list. The lists are two Studio objects beside it, in the same store. The slices and the rules stand in "The slices of 10k" below.
- **10l. Variants.** After 10k. A product with no options works as before.
- **10m. Order and pro-forma.** One order record for the CRM and for OPM-11 (`operations_apps.md`). A confirmed order is locked. The pro-forma says that it is not a tax invoice.
- **10n. Invoice.** The GST rules of `operations_apps.md` §9.1. The invoice takes off the advance. Online payment stays with the owner.
- **A company on Odoo.** 10m and 10n refuse a new order or invoice until its switch (`crm_connectors.md` §9, ODO-3).

**Order.** 10a, 10b and 10c first, then 8a feeds 10d. 10f-1, then 10g. 10f-2 after C8b. Then 10m, 10n and 10h. 10j to 10l come after 10g. **In parallel:** 10b with 10f, because they share no file.

### The slices of 10j. Audit of 2027-01-02 (task 7200)
Each slice is dark behind `CRM_QUOTES_ORGS`. None has a new flag or a part for the owner.

| Slice | Task | What it gives | Tier | State |
|---|---|---|---|---|
| 10j-1 | 7561 | An optional line in the store, the sums, the PDF, the CSV and the words of the chat | HIGH, migration, R8 | ☑ on main (PR 5691), dark |
| 10j-2 | 7562 | Optional lines on the quote screen | STANDARD, UI | ☑ on main (PR 5697), dark |
| 10j-3 | 7563 | The payment, delivery and warranty words of one quote | HIGH, migration, R8 | ☑ on main (PR 5697), dark |
| 10j-3b | 7569 | The own words of a quote on the quote screen | STANDARD, UI | ◐ built 2027-01-02 on branch `quote-templates-screen-c20c959a`, dark |
| 10j-4 | 7564 | The templates: the store, the routes, and a quote from a template | HIGH, migration, R8 | ◐ built 2027-01-02 on branch `quote-templates-screen-c20c959a`, dark |
| 10j-5 | 7565 | Templates on the screen | STANDARD, UI | ◐ built 2027-01-02 on branch `quote-templates-screen-c20c959a`, dark |

**An optional line (10j-1).**
- Only a product line can be optional. It has its own price and amount. It is in no subtotal, no tax, no place of supply and no total. `_sums` of `quotes.py` is the one place for the sums. `_tax_kept` and `_supply` leave it out of the place of supply.
- The PDF prints these lines in a second table after the totals, with the title "Optional items". Their numbers go on from the first table.
- A section whose products are all optional goes to that table with its notes. `_two_tables` and the screen have the same rule.
- A draft shows one list in its stored order, with a mark on each optional product. A downloaded quote shows the two tables of the PDF.
- A save with no `optional` key keeps the stored mark, because an older screen does not know it. The next version and a copy keep it too.
- The 10% rule, the limit of 100 lines and the size of a sum count these lines too. A download needs a price on each of them.
- A person chooses a line on a draft: a save with `optional: false` takes it in. The choice of a customer on a public page is 10h.
- ⚠️ **Before the flip.** A gateway of before 10j-1 writes the lines again with no mark, and the line then counts. So `CRM_QUOTES_ORGS` stays off until 10j-1 serves on production.

**The own words of a quote (10j-3).**
- `crm_quotes.terms` holds the payment terms, the delivery terms and the warranty. An empty one prints the words of the company.
- Only an admin changes them. A save with no `terms` key, or with the same words, passes for each member.
- The next version keeps them. A copy goes to another customer, so it starts with the words of the company.
- The bank details stay in the company details. A quote has no field for them.
- A member who makes a next version of an old version gets the words of that version back. An admin wrote them, so no gate stops it.
- The screen (10j-3b) shows the three words on a draft and on a downloaded quote. An empty one names the company details. An admin has a box for each, and another member reads the text.
- "Keep what I typed" after a 409 keeps a new term of the other member, when this member did not change that term. The box names each such term.
- An admin who loses the right keeps the boxes while one of them holds a changed word. So the admin can put the old word back and save the rest.
- ⚠️ **Before the flip.** A gateway of before 10j-3 makes a next version with no own words. And no screen shows the words before 10j-3b. So `CRM_QUOTES_ORGS` stays off until both serve on production.

**The templates (10j-4).**
- An admin saves a stored quote as a template, in `crm_quote_templates`. Each member sees the list and makes a quote from one.
- A template holds the lines, the days and the own words of the quote. It holds no price, tax rate, HSN code, unit, currency or address.
- A quote from a template goes through `_fill`, the one path to a price, so it gets the prices of that day. With `dry_run` and `seen`, the member sees the draft first.
- A quote has no link to its template. A change or a delete of a template changes no quote.
- A product that is gone is 409 `template_product_gone`, with the id, the SKU and the name of each one. The member sends these ids in `without_gone`. A product that went after that look is 409 again.
- A discount above 10% does not go into a template, also on an optional line. A member could not save a quote from it.
- A company has 50 templates at most. Two names that differ by case or spaces are one name.
- There is no editor for a template. An admin saves a quote over it.
- The start over keeps the templates. Each write is a row of the Change history, with no text of a line and with no Undo.
- A template holds 0 to 365 days. A quote with no last day, or with a later one, gives a template with the usual days of the company. The screen of 10j-5 says so.
- A line with a key that the code does not know is 409 `template_unreadable`. So a later slice ships the reader of a new key one release before its writer.
- A note, a section and the own words can hold the name of a customer, and a template carries them to each customer. So the screen of 10j-5 shows them to the admin before the save.
- The erase of a person does not read the templates. After such a request, an admin looks at each template, and deletes or replaces the one with the name. So the delete works in each mode of the CRM. `GET /crm/quote-templates/{id}` gives an admin the lines and the words.

**The templates on the screen (10j-5).**
- An open quote has "Save as a template" for an admin. The dialog takes a new name, or a template that the quote replaces. Unsaved changes ask for a save first.
- The dialog shows each section, note and own word that goes along, and the days. No check finds a customer name, so the admin reads them.
- The quotes of a deal have "From a template" when the company has a template. One press on a template makes and opens the quote. This path does not use `dry_run` or `seen`, as "Make a quote" does not.
- Each product that is gone shows by name, with "Make it without them". The press sends only the ids that the member saw.
- CRM settings has the section "Quote templates" for an admin. It reads, renames and deletes. A Mirror CRM has it only while a template exists, and it can then only read and delete. An organization with the quotes off has no section and sends no request.

**Fences:** `quoteTemplates.test.ts`, `recordQuotes.live.test.tsx`, `quoteStore.test.ts`, `test_crm_quote_optional_r8.py`, `test_crm_quote_terms_r8.py`, `test_crm_quote_templates_r8.py`, `test_crm_quote_document.py`, `test_crm_quote_tools.py`.

### The slices of 10k. Audit of 2027-01-02 (task 7201)
Each slice is dark behind `CRM_PRICE_LISTS_ORGS`, which also needs `CRM_QUOTES_ORGS`. The flag is new, because `CRM_PRICES_ORGS` is on for each organization since 2026-12-29.

| Slice | Task | What it gives | Tier | State |
|---|---|---|---|---|
| 10k-1 | 7581 | The lists, their prices, the import and the pick | HIGH, R8 (money), no SQL migration | ◐ built 2027-01-02 on branch `price-lists-94c7ddf2`, dark |
| 10k-2 | 7582 | A company has a list, and its quotes take the price of it | HIGH, migration, R8 (money) | ☐ after 10k-1 |
| 10k-3 | 7583 | Price lists on the screen | STANDARD, UI | ☐ after 10k-2 |
| 10k-4 | 7584 | The quote line says which price counts | STANDARD, UI | ☐ after 10k-2 |

**Demo of the rung.** An admin makes the list "Dealers" and gives it to a company. A member makes a quote of 100 pieces for that company. The line has the price of the list, and it says "Dealers, from 100".

**The store (10k-1).**
- A list is a Studio record of the object `price_list`, and a price in it is one of `price_rule`. Both belong to the system package `crm`.
- ⚠️ The object `price` does not change. A new field on it stops a gateway of the release before with 503.
- The two objects join an organization only when a price list route asks for them. They take 5 hot fields. With no room, only these routes answer 409 `catalog_no_room`.
- A price in a list has a product, a currency, an amount, a smallest quantity, a start day and a last day. A quantity of 0 is each quantity.
- A price is a fixed amount. There is no percentage, no list for a region and no list for all companies.
- A company has 50 lists at most. Two names that differ by case or spaces are one name.

**The pick (`price_pick.py`, pure).**
- The inputs are the list of the company, the product, the currency of the quote, the quantity and the UTC day.
- A price is live from its start day to its last day, both included. For each quantity, the live price with the newest start day counts.
- From these, the highest quantity that is at most the quantity of the line gives the price.
- With no such price, the standard price counts. With no standard price, the line needs a price.
- The answer has a range of quantities. Outside the range, a line needs a new pick.
- `_crm_price_list_sums.py` holds 21 lines that a person counted.

**The past never changes.**
- A new price starts today or later.
- A price that started before today changes only its last day, to today or later, while it has not ended.
- On its start day and before, a price can change, and an admin can delete it. So a typing mistake does not sell until midnight. A quote keeps its own copy of the price.
- A write reads the day after it holds the lock. So a write that waits over midnight changes no past day.

**The file.** A heading that the import does not know refuses the file, and so does a second heading of one column. A quantity column that drops out would sell one piece at the price of a hundred.

**Who does what.** Each CRM member reads the lists and their prices. Only an admin writes. A Mirror CRM reads, and each write is 409. Each write is a row of the Change history with no Undo. The chat has no tool for a list.

**The routes of 10k-1.** `GET` and `POST /crm/price-lists`, `PATCH /crm/price-lists/{id}`, `GET` and `POST /crm/price-lists/{id}/rules`, `POST /crm/price-lists/{id}/import`, `PATCH` and `DELETE /crm/price-rules/{id}`.

**The company and the quote (10k-2).**
- `crm_companies.price_list_id` is nullable (migration 945). Only an admin sets it, with `PUT /crm/organizations/{id}/price-list`, and `OrganizationIn` does not have it. The admin sends the list that the screen showed, and a change in between is 409 `company_list_changed`.

| Case | What a quote does |
|---|---|
| The company has a list | Each product line asks the pick |
| The company has no list, or the deal has no company | The standard price |
| The company is deleted | A stored line stays. A new line takes the standard price |
| Two companies merge | The kept company keeps its own list. The compare screen names the list that goes. A list that changes after that screen stops the merge (409 `changed_since`) |
| The deal gets another company | A stored line stays. The next version offers both prices, and the note `other_list` of the line names the list of the old one |
| The CRM is a Mirror | No quote. A write of the list is 409 |

- `PATCH /crm/price-lists/{id}` archives a list and brings it back. A list that a company uses cannot be archived (409 `list_in_use`). An archived list goes to no company (409 `list_archived`), and it gives no price. The lock of the store holds the two writes apart.
- An archived list still counts to the limit of 50, because it can come back.
- A quote line keeps `price_list_id`, `price_list`, `price_from_qty` and `price_to_qty`. Inside the range, a new quantity keeps the price. Outside it, the line gets the price of today, or 422 `no_price_today`.
- A copy of a quote to a company without that list gets the prices of today, in both answers. The note `lost_list` of the line names the list. So no dealer price goes to another company.
- A line whose product has no price for the new quantity keeps its old values, and the save is 422 `no_price_today`.
- The range also holds when the company lost its list, or when the flag is off. So one piece never keeps the price of a thousand.
- The 10% limit of a discount counts from the price of the list.
- A list that changes between the card and the yes is 409 `quote_not_as_shown`.
- The PDF and its file name never name the list. `quote_lines.csv` gets `price_list` and `price_from_qty` as its last columns.
- The start over keeps the lists. The purge of an organization deletes them.
- Files: `quotes.py`, `prices.py`, `price_lists.py`, `merge.py`, `quote_document.py` and the chat tools of the quotes. Fence: `test_crm_quote_lists_r8.py`.

**The screens.** 10k-3 changes `ProductsScreen.tsx`, `lib/prices.ts` and the company card. 10k-4 changes `QuoteEditor.tsx`, `QuoteIssued.tsx`, `QuoteNext.tsx` and `lib/quotes.ts`. The browser works out no price.

**Three defaults for the owner to see at the preview.** Each CRM member can read a dealer price. The 10% limit counts from the price of the list. A member who can move a deal to a dealer company gets the dealer prices, and a quote keeps them when the deal goes to another company.

**Commands.** `uv run pytest tests/unit/test_crm_price_pick.py tests/unit/test_crm_price_lists_r8.py tests/unit/test_crm_prices_r8.py tests/unit/test_crm_product_owner.py tests/unit/test_crm_own_modules_r8.py tests/unit/test_crm_mirror_readonly.py`. The R8 files need `scripts/dev_db.sh`.

**Close of rung 10:** a new lead gets an owner. The member opens the best lead and makes a draft quote.

## 17. What to build next, over rungs 7 to 10

1. **7a** (after rung 6). It is the lowest open rung, and 7b, 10a and 7d wait for it.
2. **8a.** 8b, 10d and the customer card wait for it. It can run beside 7a.
3. **7b.** It is the demo of rung 7.

The library slice AM-2a (`artifact_management.md` §11a) runs beside 7a, in its own lane. The owner put it in front of quotes.

**Where the code differs from the plan page.**
- "Stage-exit rules" are built as entry rules of a deal stage. Only the screen is missing (9d).
- "Custom objects as Studio objects" are built (CRX-1a and CRX-1b).
- "Send to a web address" exists as a workflow action. Only the stored key is missing (8g).
- "Forecast categories" meet D-CRM-10, so §15 leaves them out.

## 18. Rung 11: places and the map

**The owner approved it on 2026-12-12** (task 6236, in chat): "I love the maps.
Just ensure that it's properly woven into the UI/UX of the CRM application in the
best way possible." The intent page is
`project-docs/research/crm_map_2026-12/index.html`, and the working sample is
`prototype/index.html` beside it. The defaults of that page stand:
- our own hosted street map.
- a point at the middle of a PIN code or a city.
- the official outline of India.
- places only from what people type, PIN codes and GSTINs.

**What exists.** No place column on a lead, a contact or a company. A company has an
`address` JSON with `city`, `state` and `country`. A Zoho copy keeps `Mailing_City`
and other keys in `custom`.

Measured on production on 2026-12-12, in the largest CRM:
- leads: 0% have a city or a state.
- contacts: 6%.
- companies: 4%.
- deals: 522 of 575 name their company.

The layouts are `CrmLayout = "list" | "board"` (`lib/urlState.ts:122`). The chart
engine is ECharts 5.6 (`lib/charts/echarts.ts`), with no map series and no
geo component. The product has no map code.

**What does not exist.** A place on a record, a lookup from a PIN code to a point,
a moving map, and a map chart.

### 18.1 Rules that weave the map into the CRM

These bind every slice of this rung. A reviewer refuses a slice that breaks one.

1. **The map is a layout, not an app.** Leads, contacts, companies and deals get
   a third layout, `map`, beside `list` and `board`. It uses the same `CrmLayout` and
   the same address (`layout=map`). The rung adds no new nav entry, no new pane and no new app bar.
2. **One filter bar.** The map reads the filters of the list (`FilterBar`,
   `exportQuery`). A filter set on the list stays on the map, and the other way
   round. Place filters (country, state, city, "no place") join the same grammar.
3. **One record language.** The card of a pin shows the fields of the record list.
   These are the name, the stage pill, the value, the owner and the acts. A stage colour comes from
   `statusAccent.ts`. An owner colour or a source colour comes from `categorical.ts`
   (`hashSlot`). A bubble uses one colour family that gets darker as it holds more.
   It never uses green, amber or red, because those colours mean status.
4. **The same records everywhere.** A bubble, a region and the list behind them
   hold the same records with the same filters. Explore follows this rule too. The
   chat answers "how many in Karnataka" with the same count.
5. **One map part.** `src/components/ui/MapView.tsx` is the only file that imports
   the map engine (MapLibre). It takes the theme tokens. So the map follows light
   mode, dark mode, compact density and the accent. A region map in Reports, Explore
   or the chat is a chart kind in `kinds.mjs`. The one chart engine (ECharts) draws it.
6. **No place leaves the product.** The street map comes from our own server. A
   PIN code or a city becomes a point through a lookup table that ships with the
   app. A paid map service or an outside geocoder is an owner decision.
   **One exception, with the yes of the owner.** A hosted router gets the
   coordinates of the route points (`ai_studio_rows/STU-MAPS.md`, MAPS-2). The
   owner said yes on 2026-12-12 (Q-MAPS-4, answer `1ea555df`): hosted
   openrouteservice (HeiGIT), for coordinates only, until our own router (MAPS-6).
7. **The official outline of India.** Every map that shows India draws its outline
   from DataMeet `india-composite` (CC0). A basemap's own country lines are hidden.
   The map credits each source (DataMeet, Natural Earth, OpenStreetMap). The official
   outline draws to zoom 8. Above it, no border is drawn: the outline file is too
   coarse for a street zoom (STU-MAPS 11c).
8. **Records with no place are never lost.** Each map shows "N have no place" as a chip.
   The chip opens the list of those records, with "Fill them".
9. **Every state of the screen is drawn.** Each slice draws these states:
   - loading.
   - empty, with "No record has a place yet".
   - failed, with Try again.
   - a phone, where the list becomes a sheet.
   - a keyboard, where the in-view list is the accessible version of the map.

| Slice | Tier | Flag (new, default OFF) | OWNER? |
|---|---|---|---|
| 11a. A place on each record (task 6240) | HIGH, migration, R8 | `CRM_PLACES_ORGS` | No |
| 11b. Fill and tidy the places (task 6241) | STANDARD | `CRM_PLACES_ORGS` | No |
| 11c. The map part and our street map (task 6242) | HIGH (new dependency, deploy path) | none: its callers carry `CRM_MAP_ORGS` or `MAPS_ORGS` | No |
| 11d. The Map layout (task 6243) | STANDARD, BUILT 2026-12-13 (draft PR, dark, stacked on 11a) | `CRM_MAP_ORGS` | The flip, after a preview. `*` is safe only with MAPS-CAP live (`STU-MAPS.md` D6, task 6292) |
| 11e. The place on a record page (task 6244) | STANDARD | `CRM_MAP_ORGS` | No |
| 11f. States and countries (task 6245) | STANDARD. 11f-1 BUILT 2026-12-21 (dark) | `CRM_MAP_ORGS` | No |
| 11g. Places that need you (task 6246) | STANDARD | `CRM_MAP_ORGS` | Territories: who covers what |
| 11h. Places from Zoho, Books, Tally and mail (task 6247) | HIGH | not named yet | **Yes.** Each source |

### 11a. A place on each record. HIGH, migration, R8
- **A member can then:** type the PIN code of a lead, a contact or a company. The
  city, the district and the state then fill in. A deal shows the place of its company.
- **Change:**
  - Leads, contacts and companies get place columns: `country_code`, `state_code`, `city`,
    `pin`, `lat`, `lng`, `place_precision` (`pin`, `district`, `city`, `state` or `country`) and
    `place_source` (`typed`, `pin`, `gstin`, `form` or `import`). The migration is expand only.
  - A lookup table ships with the gateway as a data file: India's PIN codes with district,
    state and centre point, and the cities of the world, both from GeoNames (CC BY 4.0); and
    the state codes of a GSTIN. The table is reference data. It holds no tenant row. The India
    Post directory (GODL-India) needs a sign-in or an API key to download, so the build uses
    GeoNames, and it marks each GeoNames placeholder point (11a "Built").
  - The record form gets one Place group (country, state, city and PIN). A PIN fills the rest.
  - The list gets a Place column, and the filter grammar gets `place.country`,
    `place.state`, `place.city` and `place=none`.
- **Acceptance (R8):** a PIN fills the city, the state and the point. A GSTIN fills the state.
  A typed place wins over a filled one. Off the flag, every answer equals main's.
- **Files:** a new `routes/crm/places.py`, `records.py`, `core.py` (list params), the record form,
  `RecordList.tsx` and `FilterBar`. **Fence:** `test_crm_places_r8.py` (new).
- **Built (2026-12-13, dark behind `CRM_PLACES_ORGS`, migration 782).** `routes/crm/places.py`
  is the one writer, reader and filter of a place. It holds the rules, and they are as above.
  - The columns add `state_name` and `district`.
  - The PIN codes come from GeoNames (CC BY 4.0): the postal codes and the gazetteer of India.
    A placeholder point of GeoNames takes the point of its city (precision `city`), or the
    centre of its district (precision `district`). No row lies more than 50 km from the centre
    of its district. The record page shows "Near Gurugram" or "Approximate: Leh district" for
    such a point. The files and their credit are in `gateway/places_data`, and
    `THIRD_PARTY_NOTICES.md` holds the notice. The record page and the list footer show the
    credit.
  - A key that a body names with null is a typed clear. The column stays empty, and the
    source is `typed`. The order is typed, then a PIN of the same body, then a GSTIN. A state
    cleared beside a PIN stays empty on a later write. A place has one `place_source`, not
    one for each column. So a state cleared on a place with no PIN can take a GSTIN later.
  - The record page sends the four inputs as the screen shows them. The create form leaves an
    empty input out, unless a PIN would fill it. A state of India picked with no country
    sets the country to India on the screen.
  - A city gives a point only from the cities of its own state.
  - A GSTIN in a tax field of a record, or in the certified tax id of a company, fills an empty
    state. The GSTIN map holds the codes 01 to 38.
  - A Mirror CRM holds no place, as `GET /crm/mode` says. Slice 11h brings the places of Zoho.
  - A saved view keeps a place filter. A convert carries the place of the lead to its contact
    and company, and a merge keeps the place of the record that has one. Its Undo puts back
    the ten place columns as one unit, or none.
  - Follow-ups before the flip: the chat writes and filters a place, the CSV list gets a Place
    column, and the form gets the `?q=` city lookup.

### 11b. Fill and tidy the places. STANDARD
- **A member can then:** read "312 of 763 companies have a place" on the CRM Home.
  One press, after a preview, fills the state of each company that has a GSTIN.
- **Change:**
  - A "Places filled" line on the CRM Home.
  - A "Places" section in CRM settings, with the fill by GSTIN and the fill by PIN. Each
    fill shows its changes before it writes. Change history keeps each fill, with Undo.
  - Value groups (5a) tidy the spellings of a city, such as "Bangalore" and "Bengaluru".
  - A web form question "PIN code" fills the place of the new lead.
- **Files:** `home.py`, `settingsSections.ts`, `value_groups.py` and the form builder.
  **Fence:** `test_crm_places_fill_r8.py` (new).
- **Built, 11b-1 (task 6241, 2026-12-21, dark behind `CRM_PLACES_ORGS`, no migration).**
  - `GET /crm/home` adds `places_filled` for leads, contacts and companies, as `with_place`
    and `total`. It counts with the rule of `places.has_place`, so it agrees with `place=none`.
    The CRM Home draws "N of M companies have a place" under the places. Mirror mode and
    an org off the flag get no key. An overlaid slot is null.
  - The lead target of a web form offers `pin` ("PIN code"). `places.form_place` fills the
    place, with `place_source` = `form`. A PIN that the lookup does not take is kept and
    fills nothing. Off the flag, and for a Mirror CRM, the key is not offered. A live form
    that maps `pin` then treats it as a field that is gone.
  - **Not built:** 11b-2, the fill by GSTIN and by PIN in CRM settings, with preview and
    Undo. 11b-3, one spelling for each city through value groups.

### 11c. The map part and our street map. HIGH. BUILT 2026-12-13 (branch `stu-maps-11c`, awaiting review), dark
- **Built:** `ai_studio_rows/STU-MAPS.md`, section "Built (11c)", holds what the build added. The street
  map file is not on the box yet (`docs/street_map.md`, grant `deploy-write`).
- **Change:**
  - `src/components/ui/MapView.tsx` wraps MapLibre and loads it only on first use. It takes the
    theme tokens.
  - A conformance rule refuses any other import of the engine. Fence:
    `src/lib/theme/conformance.test.ts`.
  - The street map is one Protomaps file built from OpenStreetMap: the world at low zoom and India in
    full. The gateway reads the file and serves each tile at `/api/maps/tiles/{z}/{x}/{y}`
    (STU-MAPS MAPS-1a). No browser makes a range request.
  - `ai_studio_rows/STU-MAPS.md`, section "11c", holds the API of the part and the done-when of
    this slice. It is one API for the CRM and Studio, and 11c is the first part of that row.
  - The boundary files (DataMeet India states and outline, Natural Earth countries from India's point
    of view) ship as built files in `apps/services/gateway/gateway/maps/data/`, with their credit line.
    The gateway serves them (STU-MAPS MAPS-1a).
  - 11c has no flag of its own. Its callers carry `CRM_MAP_ORGS` (11d to 11g) or `MAPS_ORGS`
    (STU-MAPS MAPS-1a and MAPS-1b).
  - The part draws each state of rule 9 that is its own: loading, empty, and failed with Try again.
- **Acceptance:** the map draws in light, dark, compact and a changed accent. Its network
  calls reach only our own host. India's official outline is on top.
- **OWNER:** none for the build. The street map file is a deploy step (grant `deploy-write`).

### 11d. The Map layout. STANDARD
- **A member can then:** open Deals, press Map, see bubbles and pins, press a pin, read its
  card, and call or email from it. They can move the map and read the records in view beside it,
  and select the records in view for a bulk edit (6c).
- **Change:**
  - `CrmLayout` gains `map`.
  - One read gives the points of the filtered list: id, point, stage kind and owner. It uses the
    list's own query (`records.list_query`), so the records are the same.
  - The browser joins points into bubbles. Past 20,000 points the server sends bubbles for the view.
  - The view (centre and zoom) is in the address, so a link holds it.
  - The page has "Go to a place", and the chip "N have no place".
  - On a phone, the list becomes a bottom sheet.
- **Acceptance:** a bubble's count equals the list with the same filters and the same map view.
  Two currencies are never added. Off the flag, the layout is not offered.
- **Files:** `urlState.ts`, `page.tsx`, a new `components/MapLayout.tsx` and `lib/map.ts`.
  **Fence:** `crmMap.test.ts` (new) and `test_crm_map_points_r8.py` (new).
- **OWNER:** the flip, after a preview with captures.
- **Built (2026-12-13, dark behind `CRM_MAP_ORGS`, stacked on 11a, no migration).**
  - **The flag.** `CRM_MAP_ORGS` acts only with `CRM_PLACES_ORGS` (`flags.map_allowed`). `GET /crm/mode` says `map`. A `?layout=map` link opens the list off the flag (`withMap`).
  - **The read.** `routes/crm/map_points.py`: `GET /crm/map/{leads,deals,contacts,organizations}`. It takes the filters of the export (`ExportParams`) and builds its WHERE with `records.list_query`, so the map holds the records of the list. A point is a record with `lat` and `lng` both set. The answer holds `total`, `with_point`, `no_place` and `in_view`.
  - **A deal** takes the point of its company, else the point of its primary contact (`is_primary` first, then the lowest contact id). Each point says which one in `from`.
  - **Bubbles.** At most 20,000 points in view answer as points. Past that the answer holds bubbles on a grid of 60 px cells at the zoom of the request. The same predicate picks the bubbles and the points, so the counts add up to `in_view`. A bubble of deals keeps a total for each currency, never one sum.
  - **No place.** `unplaced=true` lists the records with no point (at most 200). A record with a state and no point counts here too, so this is not the filter `place=none`.
  - **Approximate.** A point is exact for the precision `pin`. A city, a state, a country or no precision is approximate: the pin draws hollow and its card says so.
  - **The screen.** `components/MapLayout.tsx` and `lib/map.ts`. The view is `?mv=lat,lng,zoom` (`urlState.ts`). "Go to a place" takes a PIN and a city from `GET /crm/places/lookup`, and a state from the DataMeet states file. "Select in view" ticks at most 1,000 records for the bulk edit of 6c.
  - **The map part.** `MapView` gained `bubbles` and `onBubbleClick` for the bubbles of the server, and `MapMarker.approximate` for the hollow pin.
  - **Fences.** `crmMap.test.ts`, `test_crm_map_points_r8.py` (R8), and `e2e/crm-map-layout.spec.ts` (the `maps.test` harness).
  - **Round 2 (2026-12-13).** A deal card takes the phone and the email of its primary contact, else of its company (`cardActs`), because a deal has neither. A contact takes its own point, else the point of its company (`from` says which, and the card says it). The box in view is worked out from the view of the address, so "N in view" and "Select in view" hold the view after a reload. A `reload` token reads the points again after a Refresh or a bulk edit, and a newer read stops an older one. A filter that matches no record says so, with Clear filters. The no-place list pages (`offset`). Pins, dots and card pills use the one stage colour of the list (`stageHue`). One money formatter (`mapMoney`). On a phone the sheet sits under the map, so the credit stays in view.
  - **Deferred.** The in-view list in bubble mode, the legend of the pin colours, WhatsApp on the card, "Fill them" on the no-place list, the Call and Email of the card as links (no call log), and the colour of a pin by owner or lead source on Leads and Deals.
- **Built, 11d-d (task 6316, dark behind `CRM_MAP_ORGS`, no migration).** A colour follows a
  person. It no longer comes from a hash of the email.
  - Each map point gives `owner_rank`, and a lead or a deal gives `source_rank`. The map read ranks
    the whole organization, so a filter or a move changes no colour.
  - Members rank by `app_user.created_at`. A disabled member keeps its place. A record owner who is
    not a member ranks after the members, by their oldest record. A source ranks by its oldest
    lead or deal.
  - Six ranks have a colour: the ramp slots cat-1, cat-2, cat-4, cat-6, cat-7 and cat-8 (`categorical.ts`, `PERSON_SLOTS`).
    The slots cat-3 and cat-5 are out, because they read as the green of "Won" and the red of "Lost".
  - Each rank past six is grey, and the legend folds them into "Other".
  - The dot of a row follows the chosen mode, so the list and the map agree. The chat map card
    uses the same rank for contacts and companies.
  - The ranks are on only with `CRM_MAP_ORGS`. Off it, `GET /crm/map/points` gives no rank and runs
    no rank query, and a card with no rank paints by the hash of the owner, as before.
  - **Limit:** the ranks count each member, not each member who sells. In a company with more than
    six members, a late member shows as "Other".
  - **Fences:** `crmMap.test.ts`, `test_crm_map_points_r8.py` and `e2e/crm-map-layout.spec.ts`.

### 11e. The place on a record page. STANDARD
- **A member can then:** read "Whitefield, Bengaluru, Karnataka 560066" under the name, with a
  small map, and press "Customers nearby".
- **Files:** `RecordSheet.tsx` and `RecordShell.tsx`. **Fence:** a case in `crmMap.test.ts`.
- **Follow-ups (CRX 11e-b, task 6317).**
  - Back and Forward now move the map to the view of the entry (`popStep`). The map waits until
    the page holds that entry, so it writes nothing over it.
  - `MapView` has a `still` prop for a map that is a picture. The record page has no CSS rule
    for the DOM of MapLibre.
  - **Fences:** `recordPlaceMap.test.tsx` (the `onNearby` chain of the sheet, `popStep`, the
    contact sheet), `e2e/crm-map-page.spec.ts` (Back) and `e2e/map-view.spec.ts` (`still`).

### 11f. States and countries. STANDARD
- **A member can then:**
  - Switch the map to "States and countries". Countries show at world zoom, and the
    states of India show at India zoom.
  - Draw any "by state" or "by country" number as a map in Reports and Explore.
  - Ask the chat "where did this quarter's leads come from?" and get the same map.
- **Change:** a `regionmap` kind in `kinds.mjs`, with ECharts `MapChart` and `GeoComponent`
  added to `echarts.ts`. The aggregate groups by `place.state` and `place.country`. A click on a
  region opens its list.
- **Fence:** `charts.test.ts` and `crmExplore.test.ts`, with the same records for a region and its
  list.
- **Decisions (spec audit, 2026-12-21):**
  1. A region groups by the same predicate as the list filter (`places._part_clause`): a state by
     `lower(state_name)`, a country by `country_code`. The ISO key of the boundary is for the fill
     only. So a state with a name and no code still counts. A state is a group only when
     `lower(state_name)` is exactly the lower-case DataMeet name of a state or union territory of
     India (`places_data.INDIA_STATES`, constants). Its label is that name. Every other value goes
     to the null group, "Other or no state": a code ("GA"), an alias ("Orissa") and a state of
     another country. So each state region equals its list by construction. Fix round, 2026-12-21.
  2. The place of a deal is the place of its company, the rule of the list filter. The map points
     take the company, else the contact. A region does not.
- **Acceptance:** the count of a region equals the count of the list with `place.state=<value>` or
  `place.country=<value>`, under the same filters. Off the flag, and for a Mirror CRM, every answer
  equals main's.
- **Built, 11f-1 (task 6245, 2026-12-21, dark behind `CRM_MAP_ORGS`, no migration).**
  - `GET /crm/aggregate` takes `group_by=state` and `group_by=country` for leads, contacts,
    companies and deals (`aggregate.PLACE_GROUPS`). Only on `flags.map_allowed`, and not for a
    Mirror CRM or an overlay. There, each is the unknown-group 422 of main, word for word.
  - A state group reads its DataMeet name ("Karnataka"). Any other stored state is in the null
    group, "Other or no state" (Decision 1). The list names no region past the first groups of an
    answer, so a line says how many records are in them.
  - The Map layout gets "States and countries" (`MapRegions.tsx`, `lib/mapRegions.ts`). Each region
    fills by its count on the one map part. The list beside the map names each region with its
    count, and it is the keyboard version. A press on a region opens its list, with the filters of
    the map and `place.state` or `place.country`.
  - **Fences.** `test_crm_aggregate_places_r8.py` (R8) and `crmMapRegions.test.ts`.
  - **Not built (11f-2):** the `regionmap` kind in `kinds.mjs`, the ECharts map, Explore, Reports and
    the chat.

### 11g. Places that need you. STANDARD
- **A member can then:**
  - Read "Gujarat: 88 leads and 2 won" at the top of "Where to look first".
  - Split the Company map by region.
  - Give the leads of a state to an owner, as a rule of 10b.
- **OWNER:** who covers which state. The safe default is no rule.

### 11h. Places from Zoho, Books, Tally and mail. HIGH
- **OWNER:** each source needs the owner's OK.
  - Read the addresses again from Zoho.
  - Take the customer addresses of Zoho Books or Tally.
  - Let Mira suggest a place from an email signature. A person then accepts it.

**Order.** 11a, then 11b and 11c side by side, then 11d (the demo of the rung), 11e, 11f and 11g.
11h waits for the owner.

**Close of rung 11:** the owner opens Deals and presses Map. The owner sees where
the customers are, and one press calls any of them.
